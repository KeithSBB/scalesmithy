'''
The utils module contains utility functions
'''


import logging
import math
from enum import Enum

from PyQt6 import sip
from PyQt6.QtCore import Qt, QPointF, QLineF, QRectF, QTimer
from PyQt6.QtGui import (
    QFont, QFontInfo, QFontDatabase, QBrush, QPen, QTransform, QColor,
    QTextCharFormat, QTextCursor, QTextDocument,
)
from PyQt6.QtWidgets import (
    QApplication, QGraphicsTextItem, QGraphicsRectItem, QGraphicsLineItem,
    QGraphicsEllipseItem, QGraphicsItem, QDialog, QListWidget, QVBoxLayout,
)

logger = logging.getLogger(__name__)

NOTE_NAME_COLOR = QColor("#1565c0")
_SCENE_MARGIN = 6.0
_ORNAMENT_W = 93.75
_ORNAMENT_H = 91.75
_TABLE_FLOOR = 360.0  # keep the table above the top note ring
_TABLE_MAX_WIDTH = 560.0
# Notes stay on a shared ring just outside the interval labels, with a
# small tangential slide only when a wide name would hit an interval or
# the scene edge.
_NOTE_MAX_TANG = 60.0
_TABLE_TOP_MARGIN = 32.0



def Cumulative(lists):
    cu_list = []
    length = len(lists)
    cu_list = [sum(lists[0:x:1]) for x in range(0, length + 1)]
    return cu_list[1:]


def angleOfLine(line):
    dx = line.p2().x() - line.p1().x()
    dy = line.p2().y() - line.p1().y()
    return math.atan2(dy, dx)


def quadrantAngleOfLine(line):
    dx = line.p2().x() - line.p1().x()
    dy = line.p2().y() - line.p1().y()
    if dx == 0:
        rst = math.pi / 2
    else:
        rst = math.fabs(math.atan(dy / dx))
    return rst


class Pos(Enum):
    LEFT_CENTER = 1
    CENTER = 2
    RIGHT_CENTER = 3
    RADIAL_IN = 4
    RADIAL_OUT = 5


def refresh_text_item(item):
    """Recompute cached width, height and bounding rect after a font or text change."""
    if hasattr(item, "refreshMetrics"):
        item.refreshMetrics()
        return
    item.adjustSize()
    item.width = item.document().idealWidth()
    item.height = item.document().size().height()
    item.rect = QGraphicsTextItem.boundingRect(item)


def text_scene_rect(item, pad=2.0):
    """Unshrunk scene bounding rect of a text item, with a little padding."""
    br = QGraphicsTextItem.boundingRect(item)
    rect = item.mapToScene(br).boundingRect()
    return rect.adjusted(-pad, -pad, pad, pad)


def _family_has_bold(family):
    if not family:
        return False
    try:
        styles = [s.lower() for s in QFontDatabase.styles(family)]
    except Exception:
        return False
    return any("bold" in s or s in ("black", "heavy") for s in styles)


def bold_app_font(base):
    """Bold version of the app font, or a bold-capable fallback if it has no bold face.

    QFont('[bold]') is a placeholder. On some machines it substitutes a family
    with no real bold (or a very light display face), so setBold() does nothing
    visible. Prefer the resolved family when it has a Bold style; otherwise use
    a sturdy serif/sans that is commonly installed (Liberation, DejaVu, Noto).
    """
    point = base.pointSize() if base.pointSize() > 0 else 14
    raw = base.family() or ""
    resolved = QFontInfo(base).family() or ""
    families = []
    # The placeholder name '[bold]' is not a real family; skip a lucky
    # substitute if we can use a known bold-capable workhorse instead.
    if raw != "[bold]" and _family_has_bold(resolved):
        families.append(resolved)
    elif raw != "[bold]" and _family_has_bold(raw):
        families.append(raw)
    families.extend([
        "Liberation Serif", "DejaVu Serif", "Noto Serif",
        "Liberation Sans", "DejaVu Sans", "Noto Sans",
    ])
    seen = set()
    for family in families:
        if not family or family in seen:
            continue
        seen.add(family)
        font = QFont(family)
        font.setPointSize(point)
        font.setBold(True)
        font.setWeight(QFont.Weight.Bold)
        if "Bold" in QFontDatabase.styles(family):
            font.setStyleName("Bold")
        info = QFontInfo(font)
        if info.bold() or info.weight() >= int(QFont.Weight.Bold):
            font.setFamily(info.family())
            return font
    font = QFont(base)
    font.setPointSize(point)
    font.setBold(True)
    font.setWeight(QFont.Weight.Bold)
    return font


def style_note_label(item):
    """Apply a real bold face and color the note #1565c0."""
    font = bold_app_font(item.font())
    item.setFont(font)
    item.document().setDefaultFont(font)
    item.setDefaultTextColor(NOTE_NAME_COLOR)
    fmt = QTextCharFormat()
    fmt.setFont(font)
    fmt.setFontFamilies([font.family()])
    fmt.setFontWeight(QFont.Weight.Bold)
    fmt.setForeground(NOTE_NAME_COLOR)
    cursor = item.textCursor()
    cursor.select(QTextCursor.SelectionType.Document)
    cursor.setCharFormat(fmt)
    cursor.clearSelection()
    item.setTextCursor(cursor)
    refresh_text_item(item)
    item.setZValue(10)


def _item_scene(item):
    """Return the scene for an item, even if it shadows QGraphicsItem.scene()."""
    scene = getattr(item, "scene", None)
    if callable(scene):
        scene = scene()
    return scene


def _item_alive(item):
    try:
        return item is not None and _item_scene(item) is not None
    except RuntimeError:
        return False


def _visible(item):
    return _item_alive(item) and item.isVisible()


def _is_small_ellipse(item):
    if not isinstance(item, QGraphicsEllipseItem) or not _visible(item):
        return False
    r = item.boundingRect()
    return max(r.width(), r.height()) <= 24


def _corner_rects(scene):
    r = scene.sceneRect()
    w, h = _ORNAMENT_W, _ORNAMENT_H
    return [
        QRectF(r.left(), r.bottom() - h, w, h),
        QRectF(r.right() - w, r.bottom() - h, w, h),
        QRectF(r.left(), r.top(), w, h),
        QRectF(r.right() - w, r.top(), w, h),
    ]


def _scene_safe_rect(scene):
    return scene.sceneRect().adjusted(_SCENE_MARGIN, _SCENE_MARGIN, -_SCENE_MARGIN, -_SCENE_MARGIN)


def _clear_leaders(scale):
    if scale is None:
        return
    kept = []
    for item in list(getattr(scale, "graphicItems", []) or []):
        if getattr(item, "is_leader", False):
            if _item_alive(item):
                _item_scene(item).removeItem(item)
        else:
            kept.append(item)
    scale.graphicItems = kept


def _collect_from(*groups):
    items = []
    for group in groups:
        if not group:
            continue
        items.extend(group)
    return items


def _fits(item, text_rects, node_items, line_items, reserved_rects, scene_rect, ignore=None):
    rect = text_scene_rect(item, pad=2)
    if not scene_rect.contains(rect):
        return False
    for reserved in reserved_rects:
        if rect.intersects(reserved):
            return False
    for other in text_rects:
        if rect.intersects(other):
            return False
    for other in node_items:
        if other is ignore or not _visible(other):
            continue
        if item.collidesWithItem(other):
            return False
    for other in line_items:
        if other is ignore or not _visible(other):
            continue
        if item.collidesWithItem(other):
            return False
    return True


def _interval_outer_radius(center, angle, chrome_radius, chrome_items):
    """Outward extent of the interval label on this slot's radial only."""
    ux, uy = math.cos(angle), math.sin(angle)
    outer = chrome_radius + 16
    slot_cos = math.cos(math.radians(18))
    for item in chrome_items or []:
        if not isinstance(item, QGraphicsTextItem) or not _visible(item):
            continue
        rect = text_scene_rect(item, pad=0)
        mid = rect.center()
        mx, my = mid.x() - center.x(), mid.y() - center.y()
        dist = math.hypot(mx, my)
        if dist < 1 or (mx * ux + my * uy) / dist < slot_cos:
            continue
        for corner in (rect.topLeft(), rect.topRight(), rect.bottomLeft(), rect.bottomRight()):
            dx = corner.x() - center.x()
            dy = corner.y() - center.y()
            proj = dx * ux + dy * uy
            if proj > 0:
                outer = max(outer, proj)
    return outer


def _note_ring_radius(center, chrome_radius, chrome_items, groups, scene_rect):
    """One radius just outside every interval label, capped to stay in-scene."""
    ring = chrome_radius + 16 + 6
    for item in chrome_items or []:
        if not isinstance(item, QGraphicsTextItem) or not _visible(item):
            continue
        rect = text_scene_rect(item, pad=0)
        for corner in (rect.topLeft(), rect.topRight(), rect.bottomLeft(), rect.bottomRight()):
            ring = max(ring, math.hypot(corner.x() - center.x(), corner.y() - center.y()))
    ring += 4
    max_half = 16.0
    for group in groups or []:
        if group.get("is_ref"):
            continue
        items = group.get("items") or []
        if not items:
            continue
        br = QGraphicsTextItem.boundingRect(items[0])
        max_half = max(max_half, br.width() / 2.0)
    half_w = min(center.x() - scene_rect.left(), scene_rect.right() - center.x())
    cap = half_w - max_half - 4
    if cap > chrome_radius + 20:
        ring = min(ring, cap)
    return ring


def _place_note_outside(item, group, center, chrome_radius, chrome_items,
                        text_rects, node_items, reserved_rects, scene_rect,
                        ring_r=None):
    angle = group["angle"]
    ux, uy = math.cos(angle), math.sin(angle)
    px, py = -uy, ux
    slot_outer = _interval_outer_radius(center, angle, chrome_radius, chrome_items)
    if ring_r is None:
        ring_r = slot_outer + 4
    # Inner edge of the name sits just outside the shared ring (and this slot).
    half_h = item.document().size().height() / 2.0
    base_r = max(ring_r, slot_outer + 4) + half_h
    tangs = (0, 6, -6, 12, -12, 18, -18, 24, -24, 32, -32, 40, -40, 50, -50, 60, -60)
    candidates = []
    # Stay on the ring. Step inward only so a wide label can clear the
    # scene edge; never walk out into the table or the bottom margin.
    for dr in range(0, -40, -2):
        for tang in tangs:
            if abs(tang) > _NOTE_MAX_TANG:
                continue
            radius = base_r + dr
            if radius < chrome_radius + 8:
                continue
            cx = center.x() + ux * radius + px * tang
            cy = center.y() + uy * radius + py * tang
            cost = 4 * abs(dr) + abs(tang)
            candidates.append((cost, cx, cy))
    candidates.sort()
    for _, cx, cy in candidates:
        item.setCenterPos(QPointF(cx, cy))
        if _fits(item, text_rects, node_items, [], reserved_rects, scene_rect):
            text_rects.append(text_scene_rect(item, pad=2))
            return
    # Last resort still respects the table, interval text, and the scene.
    # Never pick a reserved (table/corner) hit if a clear-of-table option exists.
    best = None
    for cost, cx, cy in candidates:
        item.setCenterPos(QPointF(cx, cy))
        rect = text_scene_rect(item, pad=2)
        if not scene_rect.contains(rect):
            continue
        reserved_hit = any(rect.intersects(r) for r in reserved_rects)
        text_hit = any(rect.intersects(r) for r in text_rects)
        score = cost + (10000 if reserved_hit else 0) + (1000 if text_hit else 0)
        if best is None or score < best[0]:
            best = (score, cx, cy)
    if best is not None and best[0] < 10000:
        item.setCenterPos(QPointF(best[1], best[2]))
    else:
        radius = base_r
        placed = False
        while radius >= chrome_radius + 8:
            item.setCenterPos(QPointF(center.x() + ux * radius, center.y() + uy * radius))
            rect = text_scene_rect(item, pad=2)
            if scene_rect.contains(rect) and not any(rect.intersects(r) for r in reserved_rects):
                placed = True
                break
            radius -= 4
        if not placed:
            item.setCenterPos(QPointF(center.x() + ux * base_r, center.y() + uy * base_r))
    text_rects.append(text_scene_rect(item, pad=2))


def _place_chord(item, group, text_rects, node_items, line_items, reserved_rects,
                 scene_rect, ref_rs=None):
    vtx = group["vtx"]
    angle = group["angle"]
    rs = group["rs"]
    center = group["center"]
    ux, uy = math.cos(angle), math.sin(angle)
    px, py = -uy, ux
    node_clear = 14
    is_ref = bool(group.get("is_ref"))
    # 0.72*rs walked primary labels into the ref polygon and ref labels
    # into the middle of the disk. Keep each cluster near its own node.
    max_in = 72
    min_r = 0.0
    max_r = rs - 6
    if is_ref:
        min_r = max(rs * 0.45, rs - node_clear - max_in)
        max_r = rs - 6
    elif ref_rs:
        min_r = ref_rs + 8
        max_in = min(max_in, max(24, int(rs - node_clear - min_r)))
    tangs = (0, 6, -6, 12, -12, 18, -18, 24, -24, 32, -32, 42, -42, 54, -54, 66, -66, 78, -78)
    candidates = []
    for inward in range(0, max(4, max_in + 4), 4):
        for tang in tangs:
            cx = vtx.x() - ux * (node_clear + inward) + px * tang
            cy = vtx.y() - uy * (node_clear + inward) + py * tang
            r = math.hypot(cx - center.x(), cy - center.y())
            if r < min_r or r > max_r:
                continue
            cost = inward * inward + 1.4 * tang * tang
            candidates.append((cost, cx, cy))
    candidates.sort()
    for _, cx, cy in candidates:
        item.setCenterPos(QPointF(cx, cy))
        if _fits(item, text_rects, node_items, line_items, reserved_rects, scene_rect):
            text_rects.append(text_scene_rect(item, pad=2))
            return _maybe_leader(item, group)
    # Last resort: stay in the scale's band and pick the least overlap,
    # never the old node_clear+20 dump that could land on a sibling label.
    best = None
    for cost, cx, cy in candidates:
        item.setCenterPos(QPointF(cx, cy))
        rect = text_scene_rect(item, pad=2)
        if not scene_rect.contains(rect):
            continue
        reserved_hit = any(rect.intersects(r) for r in reserved_rects)
        overlap = 0.0
        for other in text_rects:
            if rect.intersects(other):
                inter = rect.intersected(other)
                overlap += inter.width() * inter.height()
        score = overlap * 100.0 + cost + (100000 if reserved_hit else 0)
        if best is None or score < best[0]:
            best = (score, cx, cy)
    if best is not None:
        item.setCenterPos(QPointF(best[1], best[2]))
    else:
        target = min(max_r, max(min_r, rs - node_clear - 20))
        item.setCenterPos(QPointF(center.x() + ux * target, center.y() + uy * target))
    text_rects.append(text_scene_rect(item, pad=2))
    return _maybe_leader(item, group)


def _maybe_leader(item, group):
    vtx = group["vtx"]
    center = group["center"]
    c = item.centerPos()
    if math.hypot(c.x() - vtx.x(), c.y() - vtx.y()) < 36:
        return None
    ux, uy = math.cos(group["angle"]), math.sin(group["angle"])
    off = abs((c.x() - center.x()) * uy - (c.y() - center.y()) * ux)
    if off < 14:
        return None
    rect = text_scene_rect(item, pad=0)
    px = min(max(vtx.x(), rect.left()), rect.right())
    py = min(max(vtx.y(), rect.top()), rect.bottom())
    if math.hypot(px - vtx.x(), py - vtx.y()) < 8:
        return None
    pen = QPen(item.defaultTextColor())
    pen.setWidthF(0.8)
    pen.setStyle(Qt.PenStyle.DashLine)
    leader = QGraphicsLineItem(QLineF(vtx, QPointF(px, py)))
    leader.setPen(pen)
    leader.setZValue(1)
    leader.is_leader = True
    _item_scene(item).addItem(leader)
    scale = group.get("scale")
    if scale is not None:
        scale.graphicItems.append(leader)
    return leader


def layout_scale_labels(scene, primary, ref=None, chrome_items=None,
                        title_items=None, extra_items=None, center=None,
                        chrome_radius=300):
    """Place primary note names outside the circle and pack chord labels.

    Notes are one per slot, taken from the primary scale, in bold blue.
    Chord labels from both scales are placed by a greedy bounding-box pass.
    """
    _clear_leaders(primary)
    _clear_leaders(ref)

    groups = list(getattr(primary, "labelGroups", []) or [])
    if ref is not None:
        groups.extend(getattr(ref, "labelGroups", []) or [])

    if center is None:
        if groups:
            center = groups[0]["center"]
        else:
            center = QPointF(0, -40)

    for group in groups:
        items = [it for it in group.get("items", []) if _item_alive(it)]
        group["items"] = items
        for item in items:
            item.setZValue(10)
        if not items:
            continue
        note = items[0]
        if group.get("is_ref"):
            note.setVisible(False)
        else:
            note.setVisible(True)
            style_note_label(note)

    scene_rect = _scene_safe_rect(scene)
    reserved = _corner_rects(scene)
    title_union = QRectF()
    for item in title_items or []:
        if not _visible(item):
            continue
        if isinstance(item, QGraphicsTextItem):
            r = text_scene_rect(item, pad=2)
        else:
            r = item.sceneBoundingRect().adjusted(-2, -2, 2, 2)
        title_union = r if title_union.isNull() else title_union.united(r)
    if not title_union.isNull():
        reserved.append(title_union.adjusted(-4, -4, 4, 4))
    all_items = _collect_from(
        chrome_items,
        getattr(primary, "graphicItems", None),
        getattr(ref, "graphicItems", None) if ref is not None else None,
        title_items,
        extra_items,
    )
    node_items = [it for it in all_items if _is_small_ellipse(it)]
    line_items = [
        it for it in all_items
        if isinstance(it, QGraphicsLineItem) and _visible(it) and not getattr(it, "is_leader", False)
    ]

    movable = set()
    for group in groups:
        movable.update(group.get("items", []))
    text_rects = []
    for item in all_items:
        if not isinstance(item, QGraphicsTextItem) or not _visible(item):
            continue
        if item in movable:
            continue
        text_rects.append(text_scene_rect(item, pad=2))

    ref_rs = None
    if ref is not None:
        for group in getattr(ref, "labelGroups", []) or []:
            if group.get("rs"):
                ref_rs = group["rs"]
                break
        if ref_rs is None:
            ref_rs = 200.0

    ring_r = _note_ring_radius(center, chrome_radius, chrome_items, groups, scene_rect)

    for group in groups:
        items = group.get("items") or []
        if group.get("is_ref") or not items:
            continue
        _place_note_outside(
            items[0], group, center, chrome_radius, chrome_items,
            text_rects, node_items, reserved, scene_rect,
            ring_r=ring_r,
        )

    for group in groups:
        chords = [it for it in (group.get("items") or [])[1:] if _visible(it)]
        # Place wide labels first so a compact cluster can form around them.
        chords.sort(key=lambda it: -QGraphicsTextItem.boundingRect(it).width())
        for item in chords:
            refresh_text_item(item)
            _place_chord(
                item, group, text_rects, node_items, line_items, reserved,
                scene_rect, ref_rs=ref_rs,
            )


def _text_box(text, font, wrap_width=None):
    doc = QTextDocument()
    doc.setDocumentMargin(0)
    doc.setDefaultFont(font)
    doc.setPlainText(text or "")
    if wrap_width is not None:
        doc.setTextWidth(wrap_width)
    else:
        doc.setTextWidth(-1)
    return doc.idealWidth(), doc.size().height()


def _table_font(size, bold=False):
    font = QFont("[bold]")
    font.setPointSize(size)
    font.setBold(bold)
    if bold:
        font.setWeight(QFont.Weight.Bold)
    return font


def draw_family_mode_table(scene, family, mode, ref_family=None, ref_mode=None, size=16):
    """Draw a horizontally centered Family/Mode table at the top of the scene.

    Returns (items, primary_family_item, primary_mode_item).
    """
    rows = [("Family", "Mode", Qt.GlobalColor.black, True)]
    rows.append((family, mode, Qt.GlobalColor.black, False))
    if ref_family:
        rows.append((ref_family, ref_mode, Qt.GlobalColor.red, False))

    last = None
    for try_size in (size, 15, 14, 13, 12, 11, 10):
        items, family_gi, mode_gi, bounds = _try_family_mode_table(scene, rows, try_size)
        last = (items, family_gi, mode_gi)
        if bounds.width() <= _TABLE_MAX_WIDTH + 1 and bounds.top() >= _TABLE_FLOOR:
            return items, family_gi, mode_gi
        for item in items:
            if _item_alive(item):
                _item_scene(item).removeItem(item)
    return last


def _set_unshrunk_center(item, pt):
    br = QGraphicsTextItem.boundingRect(item)
    item.setPos(pt - item.xfm.map(br.center()))


def _try_family_mode_table(scene, rows, size):
    header_font = _table_font(size, bold=True)
    body_font = _table_font(size, bold=False)
    gap = 24
    fam_w = 0
    mode_w = 0
    fonts = []
    for left, right, _color, is_header in rows:
        font = header_font if is_header else body_font
        fonts.append(font)
        fam_w = max(fam_w, _text_box(left, font)[0])
        mode_w = max(mode_w, _text_box(right, font)[0])
    total = fam_w + mode_w + gap
    wrapped = total > _TABLE_MAX_WIDTH
    if wrapped:
        wrap_budget = _TABLE_MAX_WIDTH - gap
        share = fam_w / (fam_w + mode_w) if (fam_w + mode_w) else 0.5
        fam_w = max(120, wrap_budget * share)
        mode_w = wrap_budget - fam_w
        total = fam_w + mode_w + gap

    table_left = -total / 2
    fam_cx = table_left + fam_w / 2
    mode_cx = table_left + fam_w + gap + mode_w / 2

    items = []
    family_gi = None
    mode_gi = None
    # Sit the table at the visual top of the scene (scene +y is up).
    y_top = scene.sceneRect().bottom() - _TABLE_TOP_MARGIN
    underline_y = None
    for i, (left_text, right_text, color, is_header) in enumerate(rows):
        font = fonts[i]
        fam_wrap = fam_w if wrapped else None
        mode_wrap = mode_w if wrapped else None
        left_item = _make_cell(scene, QPointF(fam_cx, 0), left_text, font, QColor(color), fam_wrap)
        right_item = _make_cell(scene, QPointF(mode_cx, 0), right_text, font, QColor(color), mode_wrap)
        union = text_scene_rect(left_item, pad=0).united(text_scene_rect(right_item, pad=0))
        # Scene y grows downward in Qt, but the view flips it: larger y is visually higher.
        shift = y_top - union.bottom()
        left_item.moveBy(0, shift)
        right_item.moveBy(0, shift)
        union.translate(0, shift)
        items.extend([left_item, right_item])
        if i == 1:
            family_gi = left_item
            mode_gi = right_item
        if i == 0:
            underline_y = union.top() - 2
            y_top = underline_y - 6
        else:
            y_top = union.top() - 8
    if underline_y is not None:
        pen = QPen(QColor(Qt.GlobalColor.black))
        pen.setWidthF(1)
        line = QGraphicsLineItem(QLineF(QPointF(table_left, underline_y),
                                        QPointF(table_left + total, underline_y)))
        line.setPen(pen)
        line.setZValue(9)
        scene.addItem(line)
        items.append(line)
    bounds = QRectF()
    for item in items:
        if isinstance(item, QGraphicsTextItem):
            r = text_scene_rect(item, pad=0)
        else:
            r = item.sceneBoundingRect()
        bounds = r if bounds.isNull() else bounds.united(r)
    # Scene +y is visually up. Keep every cell fully below the top edge.
    scene_rect = scene.sceneRect()
    max_top = scene_rect.bottom() - _TABLE_TOP_MARGIN
    if not bounds.isNull() and bounds.bottom() > max_top:
        shift = max_top - bounds.bottom()
        for item in items:
            item.moveBy(0, shift)
        bounds.translate(0, shift)
    return items, family_gi, mode_gi, bounds


def _make_cell(scene, pt, text, font, color, wrap_width=None):
    # GraphicsTextItem is defined later in this module; this runs at call time.
    item = GraphicsTextItem(scene, text, font, color)
    item.document().setDocumentMargin(0)
    scene.addItem(item)
    if wrap_width is not None:
        item.setTextWidth(wrap_width)
        item.document().setTextWidth(wrap_width)
    else:
        # Do not call adjustSize(); Qt's adjustSize assigns a wrap width
        # that can break a long family name onto two lines.
        item.setTextWidth(-1)
        item.document().setTextWidth(-1)
    _set_unshrunk_center(item, pt)
    item.setZValue(10)
    return item

class GraphicsTextItem(QGraphicsTextItem):
    def __init__(self, scene,  text, font, tcolor, parent=None):
        super().__init__( parent)
        self.scene = scene
        self.xfm = QTransform()
        self.xfm.scale(1, -1)
        self.setTransform(self.xfm )
        self.setFont(font)
        self.setDefaultTextColor(tcolor)
        if text[0] == '<':
            self.setHtml(text)
        else:
            self.setPlainText(text)
        self._polycont = None
        self.width = self.document().idealWidth()
        self.height = self.document().size().height()
        # Use the real glyph box. A shrunk rect is also the paint clip, so
        # cutting 7 px and shifting y clipped the tops of Family/Mode and notes.
        self.rect = super().boundingRect()
        self.rectItem = None
        self._ring = None
        self._col = None
        self.debugBoundingRect()

    def boundingRect(self):
        return self.rect

    @property
    def polycont(self):
        return self._polycont

    @polycont.setter
    def polycont(self, val):
        self._polycont = val

    @property
    def ring(self):
        return self._ring
    @ring.setter
    def ring(self, val):
        self._ring = val
    @property
    def col(self):
        return self._col

    @col.setter
    def col(self, val):
        self._col = val

    def xboundingRect(self):
        return self.xfm.mapRect(self.boundingRect())

    def debugBoundingRect(self):
        if logger.getEffectiveLevel() == logging.DEBUG:
            if self.rectItem is None:
                self.rectItem = QGraphicsRectItem(self.xboundingRect())
                self.rectItem.setParentItem(self.parentItem())
                self.rectItem.setPen(QPen(Qt.GlobalColor.darkCyan))
                self.rectItem.setPos(self.pos())
                self.scene.addItem(self.rectItem)
            else:
                self.rectItem.setPos(self.pos())

    def __del__(self):
        if logger.getEffectiveLevel() == logging.DEBUG:
            if self.rectItem is not None:
                self.scene.removeItem(self.rectItem )
                logger.debug(f"Removed rectItem for {self.toPlainText()}")
                sip.delete( self.rectItem)
                self.scene.update()

    def getPoints(self ):
        return [self.pos() + self.xfm.map(self.boundingRect().bottomLeft()),
                self.pos() + self.xfm.map(self.boundingRect().bottomRight()),
                self.pos() + self.xfm.map(self.boundingRect().topRight()),
                self.pos() + self.xfm.map(self.boundingRect().topLeft())]

    def centerPos(self):
        return self.pos() + self.xfm.map(self.boundingRect().center())

    def setCenterPos(self, pos):
        self.setPos(pos - self.xfm.map(self.boundingRect().center()))
        self.debugBoundingRect()

    def refreshMetrics(self):
        self.adjustSize()
        self.width = self.document().idealWidth()
        self.height = self.document().size().height()
        self.rect = QGraphicsTextItem.boundingRect(self)
        self.debugBoundingRect()

    # def pos(self):
    #     return self.xfm.map(super().pos() ) - self.boundingRect().bottomLeft()


    def centerToEdgeTowardsRefPt(self, refPt):
        '''
        This method calculates the length from the center to the boundingrect edge
        along the line from the center to refPt
        :param refPt: QPointF
        :return: float
        method used:  the bounding Rect center Pt, width and height are known.
        the rect is always aligned with the x and y axis.  The line from centerPt
        to refPt forms a right triangle with centerPt (A), perpendicular to the horizontal or vertical edge(B)
        and the intersection of the line with an edge (C). Knowns:
        angle (a) B-A-C from line direction
        side A-B
        A-B =R*sin(90 - a), or R = (A-B) / sin(90 - a) = (A-B) / cos(a)
        '''

        if self == refPt:
            raise Exception("Same Point, cannot calculate distance to self")
        # Calculate angle of line from center to refPt
        line = QLineF(self.centerPos(), refPt)
        if line.length() == 0:
            logger.debug(f"{self.toPlainText()} has the same position as refPt")
            raise Exception("Same location, refPt must be different than self.centerPos()")
        ang = quadrantAngleOfLine(line)
        rect = self.xboundingRect()
        angToRectCorner = math.fabs(math.atan(rect.height() / rect.width()))

        if  ang > angToRectCorner:
            rst = (rect.height() / 2) / math.sin(ang)
        else:
            rst = (rect.width() / 2) / math.cos(ang)

        return math.fabs(rst)

    def getMaxMinDistances(self,  refPt):
        x1 = self.pos().x()
        y1 = self.pos().y()
        x2 = x1 + self.width
        y2 = y1 - self.height
        rectVerts = [QPointF(x1, y1)]
        rectVerts.append(QPointF(x1, y2))
        rectVerts.append(QPointF(x2, y1))
        rectVerts.append(QPointF(x2, y2))
        dists = []
        for apt in rectVerts:
            dists.append(QLineF(apt, refPt).length())
        dists.append(QLineF(refPt, self.centerPos()).length() - self.centerToEdgeTowardsRefPt(refPt))
        return (max(dists), min(dists))

    def moveBy(self, dx, dy):
        super().moveBy(dx, dy)
        self.debugBoundingRect()


class ChordDig(QDialog):
    """Chord list for one scale degree.

    The main window is the parent so this dialog is transient for it and the
    window manager keeps it above that window. It is created when a chord
    symbol is clicked, not while the scale is drawn.
    """

    def __init__(self, items, parent=None):
        super().__init__(parent)
        self.index = 0
        self.setWindowTitle("Chords")
        self.listWidget = QListWidget(self)
        self.listWidget.addItems(items)
        self.listWidget.itemClicked.connect(self.accept)
        self.setLayout(QVBoxLayout())
        self.layout().addWidget(self.listWidget)

    def showEvent(self, event):
        super().showEvent(event)
        # Map can finish after showEvent on X11/Wayland. Present again once
        # the dialog is on screen so it is raised and becomes the active window.
        self._present()
        QTimer.singleShot(0, self._present)

    def _present(self):
        if not self.isVisible():
            return
        handle = self.windowHandle()
        parent = self.parentWidget()
        if handle is not None and parent is not None and handle.transientParent() is None:
            parent_handle = parent.windowHandle()
            if parent_handle is not None:
                handle.setTransientParent(parent_handle)
        self.raise_()
        self.activateWindow()

    def accept(self, item):
        self.index = self.listWidget.row(item)
        self.done(1)


class GraphicsTextItemDropDown(GraphicsTextItem):
    def __init__(self, scene,  textlist, font, tcolor,  parent=None):
        '''
        
        :param scene: 
        :param textlist: A list of 2-element lists where [0] is graphic text list and [1] is hover text list
        :param font: 
        :param tcolor: 
        :param parent: 
        '''

        self.textlist = textlist
        text = self.textlist[0][0]
        logger.debug(f"textlist is {textlist}")
        super().__init__( scene,  text, font, tcolor, parent=None)
        self.setToolTip(self.textlist[0][1])

        self.setFlags(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable | QGraphicsItem.GraphicsItemFlag.ItemIsFocusable )
        logger.debug(f"chords are {[i[0] for i in self.textlist]}")

    def _ownerWindow(self):
        scene = self.scene
        if scene is not None:
            for view in scene.views():
                window = view.window()
                if window is not None:
                    return window
        app = QApplication.instance()
        if app is not None:
            return app.activeWindow()
        return None

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            print("Left mouse button clicked on text item")
            dialog = ChordDig([i[0] for i in self.textlist], self._ownerWindow())
            self.chrddlg = dialog
            try:
                if dialog.exec():
                    logger.debug(f"chord index is {dialog.index}")
                    text = self.textlist[dialog.index][0]
                    if text[0] == '<':
                        self.setHtml(text)
                    else:
                        self.setPlainText(text)
                    self.__del__()
                    self.rectItem = None

                    self.adjustSize()
                    self.width = self.document().idealWidth()
                    self.height = self.document().size().height()
                    super().boundingRect().setWidth(self.width)
                    self.rect = super().boundingRect()
                    self.debugBoundingRect()
                    self.setToolTip(self.textlist[dialog.index][1])
                    window = self._ownerWindow()
                    if window is not None and hasattr(window, "layoutScaleLabels"):
                        window.layoutScaleLabels()
                    elif getattr(self, "polycont", None) is not None:
                        self.polycont.layoutGrphTxtItems()
            finally:
                dialog.deleteLater()
                self.chrddlg = None

        elif event.button() == Qt.MouseButton.RightButton:
            print("Right mouse button clicked on text item")
        super().mousePressEvent(event)




def drawText(scene, pt, text, size=10, position=Pos.CENTER, refPt=QPointF(0,0), pen=QPen(Qt.GlobalColor.black), txtWidth=None):
    ''' drawText draws text relative to the position of the bounding box.  x, y define where that
    boundary box position will be located.
    '''
    font = QFont('[bold]')
    tcolor = pen.color()
    # print(QFontInfo(font).family())
    font.setPointSize(size)
    if isinstance(text, list):
        strItem = GraphicsTextItemDropDown(scene, text, font, tcolor)
    else:
        strItem = GraphicsTextItem(scene, text, font, tcolor)
    #strItem.setToolTip("This is the hover text")

    #DEBUG
    # pen = QPen(Qt.GlobalColor.red)
    # drawCircle(scene, pt, 5, pen)
    #strItem.setDefaultTextColor(tcolor)
    #strItem.setFont(font)

    # if text[:3] == '<p>':
    #     strItem.setHtml(text)
    # else:
    #     strItem.setPlainText(text)

    fm = strItem.font()

    if txtWidth is not None:
        if txtWidth > 0:
            strItem.setTextWidth(txtWidth)


    xoffset = 0
    yoffset = 0

    if position == Pos.CENTER:
        pass
        # xoffset = strItem.boundingRect().center().x()
        # yoffset = strItem.boundingRect().center().y()
    elif position == Pos.LEFT_CENTER:
        xoffset = strItem.boundingRect().center().x()
        yoffset = 0
    elif position == Pos.RIGHT_CENTER:
        xoffset = - strItem.boundingRect().center().x()
        yoffset = 0
    elif position == Pos.RADIAL_IN:
        # For radial in the bounding Rect is used to position the text so that the
        # rect fits within the centered at refPt circle at point pt on the circle
        strItem.setCenterPos(pt)
        maxDist, minDist = strItem.getMaxMinDistances(refPt)
        refLine = QLineF(refPt, pt)
        refDist = refLine.length()
        logger.debug(f"refLine length is {refDist}, maxDist is {maxDist}, minDist is {minDist}")
        delta = refDist - maxDist
        ang = math.atan2(pt.y()-refPt.y(), pt.x()-refPt.x())
        xoffset = delta * math.cos(ang)
        yoffset = delta * math.sin(ang)

    elif position == Pos.RADIAL_OUT:
        # For radial out the bounding Rect is used to position the text so that the
        # rect fits outside the centered at refPt circle at point pt on the circle
        # ==================

        strItem.setCenterPos(pt)
        maxDist, minDist = strItem.getMaxMinDistances(refPt)
        refLine = QLineF(refPt, pt)
        refDist = refLine.length()
        logger.debug(f"refLine length is {refDist}, maxDist is {maxDist}, minDist is {minDist}")
        delta = refDist - minDist
        ang = angleOfLine(refLine)
        xoffset = delta * math.cos(ang)
        yoffset = delta * math.sin(ang)
        logger.debug(f"QLineF center to refpt angle is {math.degrees(ang)}")
        logger.debug(f"x: {xoffset} is applied to {pt.x()}")
        logger.debug(f"y: {yoffset} is applied to {pt.y()}")


    newPt = QPointF(pt.x() + xoffset, pt.y() + yoffset)

    strItem.setCenterPos(newPt)

    scene.addItem(strItem)





    return strItem


def drawCircle(scene, cpt, d, pen, brush=None, noteId=None, acceptMousebuttons=False):
    x = cpt.x() - d / 2
    y = cpt.y() - d / 2
    # x, y w h  (x,y are the lower left corner)
    ellipse = CircleGraphicsItem(x, y, d, noteId=noteId, acceptMousebuttons=acceptMousebuttons)
    ellipse.setPen(pen)
    if brush:
        ellipse.setBrush(brush)
    scene.addItem(ellipse)
    return ellipse


def drawLine(scene, pt1, pt2, pen=None):
    if not pen:
        pen = Pens.black

    aline = QLineF(pt1, pt2)

    # Draw the line
    alineItem = QGraphicsLineItem(aline)
    alineItem.setPen(pen)
    scene.addItem(alineItem)
    return alineItem


class Brushes:
    def __init__(self):
        self.none = QBrush(Qt.BrushStyle.NoBrush)
        self.white = QBrush(Qt.GlobalColor.white)
        self.black = QBrush(Qt.GlobalColor.black)
        self.red = QBrush(Qt.GlobalColor.red)
        self.blue = QBrush(Qt.GlobalColor.blue)
        self.green = QBrush(Qt.GlobalColor.green)


class Pens:
    def __init__(self):
        self.black = QPen(Qt.GlobalColor.black)
        self.black.setWidth(3)
        self.lightGray = QPen(Qt.GlobalColor.lightGray)
        self.lightGray.setWidth(3)
        self.red = QPen(Qt.GlobalColor.red)
        self.red.setWidth(3)
        self.blue = QPen(Qt.GlobalColor.blue)
        self.blue.setWidth(3)
        self.green = QPen(Qt.GlobalColor.green)
        self.green.setWidth(3)


class CircleGraphicsItem(QGraphicsEllipseItem):
    def __init__(self, x, y, d, noteId=None, acceptMousebuttons=False, parent=None):
        super().__init__(x, y, d, d, parent)
        self.setAcceptHoverEvents(False)
        self.brushes = Brushes()
        self.noteId = noteId
        self.setSelectable(acceptMousebuttons)
        self.isSelected = False

    def setSelectable(self, state):
        if state:
            self.setAcceptedMouseButtons(Qt.MouseButton.AllButtons)
        else:
            self.setAcceptedMouseButtons(Qt.MouseButton.NoButton)

    def setSelectedState(self, state):
        if state:
            self.setBrush(self.brushes.green)
            self.isSelected = True
        else:
            self.setBrush(self.brushes.white)
            self.isSelected = False

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            print("Left mouse button pressed on item")
            currentBrush = self.brush()
            if currentBrush.color() == Qt.GlobalColor.white:
                self.setBrush(self.brushes.green)
                self.isSelected = True
            else:
                self.setBrush(self.brushes.white)
                self.isSelected = False
        elif event.button() == Qt.MouseButton.RightButton:
            print("Right mouse button pressed on item")
        else:
            print("Middle mouse button pressed on item")

        # Call the default implementation to propagate the event
        super().mousePressEvent(event)



