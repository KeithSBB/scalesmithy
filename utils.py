'''
The utils module contains utility functions
'''


import logging
import math
import random
from enum import Enum

from shapely import contains_xy
from shapely.geometry import LineString, Point, Polygon
from shapely.geometry import box as shp_box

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
# Notes and interval names sit as a symmetric pair just outside the
# node: same radius, opposite sides of the radial, equal |offset|.
_NODE_RADIUS = 10.0
_NOTE_GAP = 4.0
_INTERVAL_LABELS = (
    "Root", "min 2nd", "Maj 2nd", "min 3rd", "Maj 3rd",
    "Perfect\n 4th", "Tritone", "Perfect\n 5th",
    "Min 6th", "Maj 6th", "min 7th", "Maj 7th",
)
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


def _interval_items(chrome_items):
    return [
        item for item in (chrome_items or [])
        if isinstance(item, QGraphicsTextItem) and _visible(item)
    ]


def _interval_slot_index(item):
    text = item.toPlainText()
    compact = text.replace("\n", " ").strip()
    for i, name in enumerate(_INTERVAL_LABELS):
        if text == name or compact == name.replace("\n", " ").strip():
            return i
    return None


def _label_wh(item):
    br = QGraphicsTextItem.boundingRect(item)
    return br.width(), br.height()


def _item_angle(item, center):
    if hasattr(item, "centerPos"):
        c = item.centerPos()
    else:
        c = text_scene_rect(item, pad=0).center()
    return math.atan2(c.y() - center.y(), c.x() - center.x())


def _ang_diff(a, b):
    d = abs(a - b) % (2.0 * math.pi)
    return min(d, 2.0 * math.pi - d)


def _point_to_rect_dist(px, py, rect):
    qx = min(max(px, rect.left()), rect.right())
    qy = min(max(py, rect.top()), rect.bottom())
    return math.hypot(px - qx, py - qy)


def _place_symmetric_note_and_interval(
        note, interval, angle, center, chrome_radius,
        node_items, reserved_rects, scene_rect, placed_rects):
    """Place a note and its interval equally far from the node.

    Rule, used at every slot that has both labels:
    - Both box centers sit at the same radius R, just outside the circle.
    - The note is clockwise of the node's radial; the interval is
      counter-clockwise (scene +y is visually up, so clockwise matches
      what the user sees).
    - They share one |tangential offset| D.

    Distances are measured from the node center to each label's box
    center, and are equal by construction:

        dist = hypot(R - chrome_radius, D)

    R and D are chosen to make that shared distance as small as
    possible while still clearing the node, the circle, each other,
    and the rest of the drawing.
    """
    ux, uy = math.cos(angle), math.sin(angle)
    # Clockwise and counter-clockwise unit perpendiculars.
    cw_x, cw_y = uy, -ux
    ccw_x, ccw_y = -uy, ux
    fat_reserved = [r.adjusted(-4, -4, 4, 4) for r in reserved_rects]
    other = list(placed_rects)
    cx, cy = center.x(), center.y()
    node_x = cx + chrome_radius * ux
    node_y = cy + chrome_radius * uy
    node_clear = _NODE_RADIUS + 2.0
    circle_clear = chrome_radius + 2.0

    def apply(radius, tang):
        note.setCenterPos(QPointF(
            cx + ux * radius + cw_x * tang,
            cy + uy * radius + cw_y * tang,
        ))
        interval.setCenterPos(QPointF(
            cx + ux * radius + ccw_x * tang,
            cy + uy * radius + ccw_y * tang,
        ))
        note_pad = text_scene_rect(note, pad=2)
        int_pad = text_scene_rect(interval, pad=2)
        if note_pad.intersects(int_pad):
            return False
        note_box = text_scene_rect(note, pad=0)
        int_box = text_scene_rect(interval, pad=0)
        for box in (note_box, int_box):
            if _point_to_rect_dist(node_x, node_y, box) < node_clear:
                return False
            if _point_to_rect_dist(cx, cy, box) < circle_clear:
                return False
        if not _fits(note, other, node_items, [], fat_reserved, scene_rect):
            return False
        if not _fits(interval, other + [note_pad], node_items, [], fat_reserved, scene_rect):
            return False
        return True

    # Search tight seats first: the shared distance from the node
    # center to each box center is hypot(R - chrome_radius, D).
    # Keep the pair inside this slot's 30-degree wedge.
    best = None
    radius_min = chrome_radius + 6.0
    radius_max = chrome_radius + 80.0
    radius = radius_min
    while radius <= radius_max + 0.01:
        tang_max = min(40.0, radius * math.tan(math.radians(12.0)))
        tang = 6.0
        while tang <= tang_max + 0.01:
            dist = math.hypot(radius - chrome_radius, tang)
            if best is None or dist < best[0] - 1e-6:
                if apply(radius, tang):
                    best = (dist, radius, tang)
            tang += 2.0
        radius += 2.0

    if best is not None:
        apply(best[1], best[2])
        return (
            text_scene_rect(note, pad=2),
            text_scene_rect(interval, pad=2),
            True,
        )
    # Last resort: a modest seat on the ring, still symmetric.
    fallback_r = chrome_radius + _NODE_RADIUS + 20.0
    fallback_d = min(24.0, fallback_r * math.tan(math.radians(12.0)))
    apply(fallback_r, fallback_d)
    return (
        text_scene_rect(note, pad=2),
        text_scene_rect(interval, pad=2),
        False,
    )


def _place_interval_on_radial(
        item, angle, center, chrome_radius,
        node_items, reserved_rects, scene_rect, placed_rects):
    """An interval with no note stays on the radial, just outside the node."""
    ux, uy = math.cos(angle), math.sin(angle)
    fat_reserved = [r.adjusted(-4, -4, 4, 4) for r in reserved_rects]
    cx, cy = center.x(), center.y()
    node_x = cx + chrome_radius * ux
    node_y = cy + chrome_radius * uy
    node_clear = _NODE_RADIUS + 2.0
    circle_clear = chrome_radius + 2.0
    radius = chrome_radius + 6.0
    fallback = radius
    while radius <= chrome_radius + 80.0:
        item.setCenterPos(QPointF(cx + ux * radius, cy + uy * radius))
        box = text_scene_rect(item, pad=0)
        if (_point_to_rect_dist(node_x, node_y, box) >= node_clear
                and _point_to_rect_dist(cx, cy, box) >= circle_clear
                and _fits(item, placed_rects, node_items, [], fat_reserved, scene_rect)):
            return text_scene_rect(item, pad=2)
        radius += 2.0
    item.setCenterPos(QPointF(cx + ux * (chrome_radius + 24.0),
                              cy + uy * (chrome_radius + 24.0)))
    return text_scene_rect(item, pad=2)


def _chromatic_note_name(scale, slot):
    """Note spelling at a chromatic slot, using this scale's key."""
    if scale is None or slot is None:
        return None
    key = getattr(scale, "key", None)
    all_keys = getattr(type(scale), "allKeys", None)
    canonical = getattr(type(scale), "canonicalKey", None)
    if not key or key in ("none", "None") or not all_keys or canonical is None:
        return None
    chrom = list(all_keys[1:])
    if not chrom:
        return None
    try:
        offset = chrom.index(canonical(key))
    except (ValueError, TypeError):
        return None
    return chrom[(int(slot) + offset) % len(chrom)]


def _note_groups_for_layout(primary, primary_groups, ref_groups):
    """Show one blue note per slot in the primary or the ref (the union).

    Primary notes are kept. A ref note is shown only when that slot
    is not already in the primary. Spelling comes from the primary
    key, since the two scales are aligned by design.
    """
    used = set()
    note_groups = []
    for group in primary_groups:
        items = group.get("items") or []
        if not items or not _item_alive(items[0]):
            continue
        note = items[0]
        note.setVisible(True)
        style_note_label(note)
        used.add(group.get("slot"))
        note_groups.append(group)
    for group in ref_groups:
        items = group.get("items") or []
        if not items or not _item_alive(items[0]):
            continue
        note = items[0]
        slot = group.get("slot")
        if slot in used:
            note.setVisible(False)
            continue
        name = _chromatic_note_name(primary, slot)
        if name:
            note.setHtml(f"<p>{name} </p>")
            refresh_text_item(note)
        note.setVisible(True)
        style_note_label(note)
        used.add(slot)
        note_groups.append(group)
    return note_groups


def _place_notes_and_intervals(
        note_groups, interval_items, center, chrome_radius,
        node_items, reserved_rects, scene_rect):
    """Pair each note with its slot's interval and place them symmetrically."""
    placed = []
    failed = []
    by_slot = {}
    leftover = []
    for item in interval_items or []:
        idx = _interval_slot_index(item)
        if idx is None or idx in by_slot:
            leftover.append(item)
        else:
            by_slot[idx] = item
    pairs = []
    unpaired_notes = []
    for group in note_groups:
        items = group.get("items") or []
        if not items or not _visible(items[0]):
            continue
        note = items[0]
        angle = group["angle"]
        slot = group.get("slot")
        interval = by_slot.pop(slot, None) if slot is not None else None
        if interval is None:
            unpaired_notes.append((note, angle))
        else:
            pairs.append((note, interval, angle, group))
    leftover.extend(by_slot.values())

    for note, interval, angle, group in pairs:
        note_rect, int_rect, ok = _place_symmetric_note_and_interval(
            note, interval, angle, center, chrome_radius,
            node_items, reserved_rects, scene_rect, placed,
        )
        placed.append(note_rect)
        placed.append(int_rect)
        if not ok:
            name = note.toPlainText().replace("\n", " ").strip()
            iname = interval.toPlainText().replace("\n", " ").strip()
            failed.append(f"{name}/{iname}")
            logger.warning(
                "Could not keep %s and %s equidistant from their node "
                "without overlapping something else.",
                name, iname,
            )

    for note, angle in unpaired_notes:
        placed.append(_place_interval_on_radial(
            note, angle, center, chrome_radius,
            node_items, reserved_rects, scene_rect, placed,
        ))

    for item in leftover:
        placed.append(_place_interval_on_radial(
            item, _item_angle(item, center), center, chrome_radius,
            node_items, reserved_rects, scene_rect, placed,
        ))
    return placed, failed


def _as_xy(pt):
    if hasattr(pt, "x"):
        return (float(pt.x()), float(pt.y()))
    return (float(pt[0]), float(pt[1]))


def _mid_xy(a, b):
    ax, ay = _as_xy(a)
    bx, by = _as_xy(b)
    return ((ax + bx) / 2.0, (ay + by) / 2.0)


def _clean_polygon(coords):
    if not coords or len(coords) < 3:
        return None
    cleaned = [coords[0]]
    for p in coords[1:]:
        if math.hypot(p[0] - cleaned[-1][0], p[1] - cleaned[-1][1]) > 1e-6:
            cleaned.append(p)
    if len(cleaned) >= 2 and math.hypot(
            cleaned[0][0] - cleaned[-1][0], cleaned[0][1] - cleaned[-1][1]) < 1e-6:
        cleaned = cleaned[:-1]
    if len(cleaned) < 3:
        return None
    poly = Polygon(cleaned)
    if not poly.is_valid:
        poly = poly.buffer(0)
    if poly.is_empty:
        return None
    if poly.geom_type == "MultiPolygon":
        poly = max(poly.geoms, key=lambda g: g.area)
    if poly.geom_type != "Polygon" or poly.is_empty:
        return None
    if not poly.exterior.is_ccw:
        poly = Polygon(list(poly.exterior.coords)[::-1])
    return poly


def _scale_polygon(groups):
    verts = [_as_xy(g["vtx"]) for g in groups]
    if len(verts) < 3:
        return verts, None
    return verts, _clean_polygon(verts)


def _collect_points(geom, acc):
    if geom is None or geom.is_empty:
        return
    t = geom.geom_type
    if t == "Point":
        acc.append(geom)
    elif t == "MultiPoint":
        acc.extend(list(geom.geoms))
    elif t in ("LineString", "LinearRing"):
        acc.append(Point(geom.coords[0]))
        acc.append(Point(geom.coords[-1]))
    elif hasattr(geom, "geoms"):
        for sub in geom.geoms:
            _collect_points(sub, acc)


def _first_hit_toward_center(mx, my, cx, cy, ref_poly):
    line = LineString([(mx, my), (cx, cy)])
    pts = []
    _collect_points(line.intersection(ref_poly.boundary), pts)
    if not pts:
        _collect_points(line.intersection(ref_poly), pts)
    if not pts:
        return None
    origin = Point(mx, my)
    return min(pts, key=lambda p: origin.distance(p))


def _verts_along_shorter_arc(ref_poly, p0, p1, ref_verts):
    ring = ref_poly.exterior
    d0 = ring.project(p0)
    d1 = ring.project(p1)
    length = ring.length
    if length <= 1e-9:
        return []
    len_fwd = (d1 - d0) % length
    len_bwd = (d0 - d1) % length
    forward = len_fwd <= len_bwd
    arc_len = len_fwd if forward else len_bwd
    found = []
    for v in ref_verts:
        dv = ring.project(Point(v))
        on = ((dv - d0) % length) if forward else ((d0 - dv) % length)
        if 1e-6 < on < arc_len - 1e-6:
            found.append((on, v))
    found.sort()
    return [v for _, v in found]


def _kite_to_center(vtx, mid_prev, mid_next, center):
    return _clean_polygon([vtx, mid_next, center, mid_prev])


def _label_region_for_group(index, groups, center_xy, ref_poly=None, ref_verts=None):
    """Build the label region polygon for one scale-degree node.

    No ref, or a ref-scale node: kite from the vertex through the two
    edge midpoints to the circle center.

    Primary node with a ref scale present: the same midpoints, then the
    inward radials to where they meet the ref polygon, plus any ref
    vertices on the shorter boundary arc between those hits.
    """
    n = len(groups)
    if n == 0:
        return None
    verts = [_as_xy(g["vtx"]) for g in groups]
    v = verts[index]
    mid_next = _mid_xy(v, verts[(index + 1) % n])
    mid_prev = _mid_xy(v, verts[(index - 1) % n])
    if ref_poly is None:
        return _kite_to_center(v, mid_prev, mid_next, center_xy)
    i_next = _first_hit_toward_center(
        mid_next[0], mid_next[1], center_xy[0], center_xy[1], ref_poly)
    i_prev = _first_hit_toward_center(
        mid_prev[0], mid_prev[1], center_xy[0], center_xy[1], ref_poly)
    if i_next is None or i_prev is None:
        return _kite_to_center(v, mid_prev, mid_next, center_xy)
    between = _verts_along_shorter_arc(
        ref_poly, i_next, i_prev, ref_verts or [])
    coords = [v, mid_next, (i_next.x, i_next.y)]
    coords.extend(between)
    coords.append((i_prev.x, i_prev.y))
    coords.append(mid_prev)
    poly = _clean_polygon(coords)
    return poly if poly is not None else _kite_to_center(v, mid_prev, mid_next, center_xy)


def _label_size(item):
    br = QGraphicsTextItem.boundingRect(item)
    return br.width(), br.height()


def _pack_block(items, ncols, gap=2.0):
    """Pack labels into an axis-aligned block. Offsets are from the block center."""
    if not items:
        return [], 0.0, 0.0
    sizes = [_label_size(it) for it in items]
    n = len(items)
    ncols = max(1, min(int(ncols), n))
    nrows = int(math.ceil(n / ncols))
    rows = []
    i = 0
    for _r in range(nrows):
        row = []
        for _c in range(ncols):
            if i < n:
                row.append((items[i], sizes[i]))
                i += 1
        rows.append(row)
    col_w = [0.0] * ncols
    row_h = [0.0] * nrows
    for r, row in enumerate(rows):
        for c, (_it, (w, h)) in enumerate(row):
            col_w[c] = max(col_w[c], w)
            row_h[r] = max(row_h[r], h)
    width = sum(col_w) + gap * (ncols - 1)
    height = sum(row_h) + gap * (nrows - 1)
    placements = []
    y = height / 2.0
    for r, row in enumerate(rows):
        x = -width / 2.0
        for c, (it, (w, h)) in enumerate(row):
            placements.append((it, x + col_w[c] / 2.0, y - row_h[r] / 2.0))
            x += col_w[c] + gap
        y -= row_h[r] + gap
    return placements, width, height


_SA_OVERLAP = 1_000_000.0
# Containment is a hard constraint, not a softer alternative to overlaps.
_SA_OUTSIDE = 5_000_000.0
_SA_DIST = 1.0
_SA_NODE_CLEAR = 16.0
_SA_STEPS = 800


def _block_rects(placements, bx, by):
    rects = []
    for item, dx, dy in placements:
        w, h = _label_size(item)
        cx, cy = bx + dx, by + dy
        rects.append((item, QRectF(cx - w / 2.0, cy - h / 2.0, w, h)))
    return rects


def _make_inside_fn(region):
    """Fast point-in-region test. Avoids building shapely Point objects."""
    if region is None or getattr(region, "is_empty", False):
        return lambda x, y: False
    minx, miny, maxx, maxy = region.bounds
    convex = False
    coords = None
    sign = 1
    if getattr(region, "geom_type", None) == "Polygon":
        try:
            hull = region.convex_hull
            convex = abs(hull.area - region.area) <= 1e-4 * max(region.area, 1.0)
        except Exception:
            convex = False
        if convex:
            coords = list(region.exterior.coords)
            area2 = 0.0
            for i in range(len(coords) - 1):
                area2 += coords[i][0] * coords[i + 1][1] - coords[i + 1][0] * coords[i][1]
            sign = 1 if area2 > 0 else -1

    if convex and coords:

        def inside(x, y, _c=coords, _s=sign, _minx=minx, _miny=miny, _maxx=maxx, _maxy=maxy):
            if x < _minx or x > _maxx or y < _miny or y > _maxy:
                return False
            for i in range(len(_c) - 1):
                x1, y1 = _c[i]
                x2, y2 = _c[i + 1]
                if _s * ((x2 - x1) * (y - y1) - (y2 - y1) * (x - x1)) < -1e-9:
                    return False
            return True

        return inside

    def inside(x, y, _p=region, _minx=minx, _miny=miny, _maxx=maxx, _maxy=maxy):
        if x < _minx or x > _maxx or y < _miny or y > _maxy:
            return False
        return bool(contains_xy(_p, x, y))

    return inside


def _block_inside_fn(block):
    fn = block.get("_inside")
    if fn is None:
        fn = _make_inside_fn(block.get("poly"))
        block["_inside"] = fn
    return fn


def _full_block_inside(placements, x, y, region, inside_fn=None):
    if inside_fn is None:
        if region is None or getattr(region, "is_empty", False):
            return False
        inside_fn = _make_inside_fn(region)
    for _item, rect in _block_rects(placements, x, y):
        for px, py in _rect_corners(rect):
            if not inside_fn(px, py):
                return False
    return True


def _initial_block_pos(block, center_xy, region, node_clear=_SA_NODE_CLEAR):
    """Place the whole block inside the region, just inward of the vertex."""
    vx, vy = _as_xy(block["vtx"])
    cx, cy = center_xy
    dx, dy = cx - vx, cy - vy
    length = math.hypot(dx, dy) or 1.0
    ux, uy = dx / length, dy / length
    half = 0.5 * (abs(ux) * block["width"] + abs(uy) * block["height"])
    start = max(node_clear + half, node_clear + 8)
    inside_fn = _make_inside_fn(region)
    for step in range(int(round(start)), max(int(length) - 4, int(start) + 1), 3):
        x = vx + ux * step
        y = vy + uy * step
        if _full_block_inside(block["placements"], x, y, region, inside_fn):
            return x, y, True
    # Fall back to a point on the radial; the anneal / a 1-col reflow may fix it.
    x = vx + ux * min(start, length * 0.55)
    y = vy + uy * min(start, length * 0.55)
    return x, y, _full_block_inside(block["placements"], x, y, region, inside_fn)


def _rect_corners(rect):
    return (
        (rect.left(), rect.top()),
        (rect.right(), rect.top()),
        (rect.left(), rect.bottom()),
        (rect.right(), rect.bottom()),
    )


def _chord_cost(blocks, obstacles, edge_lines=None):
    total = 0.0
    overlap = 0.0
    outside = 0.0
    all_rects = []
    for block in blocks:
        vx, vy = _as_xy(block["vtx"])
        region = block.get("poly")
        rects = _block_rects(block["placements"], block["x"], block["y"])
        for _item, rect in rects:
            if region is not None:
                inside_fn = _block_inside_fn(block)
                n_out = 0
                for px, py in _rect_corners(rect):
                    if not inside_fn(px, py):
                        n_out += 1
                if n_out:
                    hit = _SA_OUTSIDE * n_out
                    total += hit
                    outside += hit
            total += _SA_DIST * math.hypot(rect.center().x() - vx, rect.center().y() - vy)
            all_rects.append(rect)
            for obs in obstacles:
                if rect.intersects(obs):
                    inter = rect.intersected(obs)
                    hit = _SA_OVERLAP * (inter.width() * inter.height() + 1.0)
                    total += hit
                    overlap += hit
            if edge_lines and rect.width() > 2 and rect.height() > 2:
                inner = rect.adjusted(1.5, 1.5, -1.5, -1.5)
                sb = shp_box(inner.left(), inner.top(), inner.right(), inner.bottom())
                env = (inner.left() - 1, inner.top() - 1, inner.right() + 1, inner.bottom() + 1)
                for line in edge_lines:
                    minx, miny, maxx, maxy = line.bounds
                    if maxx < env[0] or minx > env[2] or maxy < env[1] or miny > env[3]:
                        continue
                    if line.intersects(sb):
                        total += _SA_OVERLAP
                        overlap += _SA_OVERLAP
        block["_rects"] = rects
    for i, ra in enumerate(all_rects):
        for rb in all_rects[i + 1:]:
            if ra.intersects(rb):
                inter = ra.intersected(rb)
                hit = _SA_OVERLAP * (inter.width() * inter.height() + 1.0)
                total += hit
                overlap += hit
    return total, overlap, outside


def _rebuild_block(block, ncols=None, order=None):
    items = list(order) if order is not None else list(block["order"])
    ncols = block["ncols"] if ncols is None else ncols
    placements, width, height = _pack_block(items, ncols)
    block["order"] = items
    block["ncols"] = max(1, min(ncols, len(items) or 1))
    block["placements"] = placements
    block["width"] = width
    block["height"] = height
    return block


def _block_hits(placements, x, y, obstacles, edge_lines=None, extra_rects=None):
    for _item, rect in _block_rects(placements, x, y):
        for obs in obstacles:
            if rect.intersects(obs):
                return True
        if extra_rects:
            for other in extra_rects:
                if rect.intersects(other):
                    return True
        if edge_lines:
            if rect.width() <= 2 or rect.height() <= 2:
                continue
            inner = rect.adjusted(1.5, 1.5, -1.5, -1.5)
            sb = shp_box(inner.left(), inner.top(), inner.right(), inner.bottom())
            env = (inner.left() - 1, inner.top() - 1, inner.right() + 1, inner.bottom() + 1)
            for line in edge_lines:
                minx, miny, maxx, maxy = line.bounds
                if maxx < env[0] or minx > env[2] or maxy < env[1] or miny > env[3]:
                    continue
                if line.intersects(sb):
                    return True
    return False


def _search_inside_block(block, center_xy, obstacles, edge_lines, extra_rects):
    """Walk inward from the vertex until the whole block sits in the region.

    Start close to the vertex. A start offset of half the block size skipped
    the tight seats that actually fit, leaving only blocked inward leftovers.
    """
    region = block.get("poly")
    inside_fn = _block_inside_fn(block)
    vx, vy = _as_xy(block["vtx"])
    cx, cy = center_xy
    dx, dy = cx - vx, cy - vy
    length = math.hypot(dx, dy) or 1.0
    ux, uy = dx / length, dy / length
    px, py = -uy, ux
    n = len(block["items"])
    col_choices = (2, 1) if n >= 3 else ((2, 1) if n == 2 else (1,))
    best = None
    def _try(step, tang, ncols, best):
        x = vx + ux * step + px * tang
        y = vy + uy * step + py * tang
        if not _full_block_inside(block["placements"], x, y, region, inside_fn):
            return best, False
        if _block_hits(block["placements"], x, y, obstacles, edge_lines, extra_rects):
            return best, False
        score = step + 0.35 * abs(tang) + (6 if ncols == 1 and n >= 3 else 0)
        if best is None or score < best[0]:
            return (score, x, y, ncols), True
        return best, True

    for ncols in col_choices:
        _rebuild_block(block, ncols=ncols)
        start = 8
        found_step = None
        for step in range(start, max(start + 1, int(length) - 4), 4):
            found_at_step = False
            for tang in range(0, 33, 4):
                for signed in ((0,) if tang == 0 else (tang, -tang)):
                    best, hit = _try(step, signed, ncols, best)
                    found_at_step = found_at_step or hit
            if found_at_step:
                found_step = step
                break
        if found_step is not None:
            # Refine around the first coarse hit.
            for step in range(max(start, found_step - 3), found_step + 4):
                for tang in range(0, 33, 2):
                    for signed in ((0,) if tang == 0 else (tang, -tang)):
                        best, _hit = _try(step, signed, ncols, best)
        if best is not None and best[3] == 2:
            break
    if best is None:
        return False
    _score, x, y, ncols = best
    _rebuild_block(block, ncols=ncols)
    block["x"], block["y"] = x, y
    return True


def _anneal_chord_blocks(blocks, obstacles, edge_lines=None, rng=None, steps=400):
    """Light polish from a feasible start. Never accept a move that leaves the region."""
    if not blocks:
        return 0.0, 0.0, 0.0
    rng = rng or random.Random(42)
    current, current_overlap, current_outside = _chord_cost(blocks, obstacles, edge_lines)
    best_cost = current
    best_overlap, best_outside = current_overlap, current_outside
    best_snap = [(b["x"], b["y"], b["ncols"], list(b["order"])) for b in blocks]
    temperature = 24.0
    for _step in range(steps):
        if best_overlap == 0 and best_outside == 0 and _step >= 40:
            break
        gi = rng.randrange(len(blocks))
        block = blocks[gi]
        saved = (block["x"], block["y"], block["ncols"], list(block["order"]),
                 list(block["placements"]), block["width"], block["height"])
        u = rng.random()
        if u < 0.8 or len(block["order"]) < 2:
            sigma = max(0.8, temperature * 0.5)
            block["x"] += rng.gauss(0.0, sigma)
            block["y"] += rng.gauss(0.0, sigma)
        elif u < 0.9:
            _rebuild_block(block, ncols=1 if block["ncols"] != 1 else 2)
        else:
            order = list(block["order"])
            i, j = rng.sample(range(len(order)), 2)
            order[i], order[j] = order[j], order[i]
            _rebuild_block(block, order=order)
        if not _full_block_inside(block["placements"], block["x"], block["y"], block.get("poly"), _block_inside_fn(block)):
            block["x"], block["y"], block["ncols"], order, plats, w, h = saved
            block["order"] = order
            block["placements"] = plats
            block["width"] = w
            block["height"] = h
            temperature *= 0.99
            continue
        new_cost, new_overlap, new_outside = _chord_cost(blocks, obstacles, edge_lines)
        delta = new_cost - current
        if delta <= 0 or rng.random() < math.exp(-delta / max(temperature, 1e-6)):
            current, current_overlap, current_outside = new_cost, new_overlap, new_outside
            if current < best_cost:
                best_cost, best_overlap, best_outside = current, current_overlap, current_outside
                best_snap = [(b["x"], b["y"], b["ncols"], list(b["order"])) for b in blocks]
        else:
            block["x"], block["y"], block["ncols"], order, plats, w, h = saved
            block["order"] = order
            block["placements"] = plats
            block["width"] = w
            block["height"] = h
        temperature *= 0.99
    for block, snap in zip(blocks, best_snap):
        x, y, ncols, order = snap
        block["x"], block["y"] = x, y
        _rebuild_block(block, ncols=ncols, order=order)
    return _chord_cost(blocks, obstacles, edge_lines)


def _set_chord_font_size(items, size):
    for item in items:
        font = item.font()
        font.setPointSize(size)
        item.setFont(font)
        refresh_text_item(item)


def _place_one_block(spec, obstacles, edge_lines, placed_rects, sizes=(14, 12, 10)):
    """Search a contained seat, shrinking only this group's font if needed."""
    items = list(spec["items"])
    poly = spec["poly"]
    block = {
        "items": items,
        "order": list(items),
        "ncols": 2 if len(items) >= 3 else 1,
        "poly": poly,
        "inset": poly,
        "vtx": spec["vtx"],
        "group": spec["group"],
        "font_size": sizes[0],
    }
    for size in sizes:
        _set_chord_font_size(items, size)
        block["font_size"] = size
        _rebuild_block(block)
        if _search_inside_block(
                block, spec["center_xy"], obstacles, edge_lines, placed_rects):
            return block, True
        # Space taken by a sibling may be the only problem at this size.
        if placed_rects and _search_inside_block(
                block, spec["center_xy"], obstacles, edge_lines, None):
            return block, True
    x, y, _ok = _initial_block_pos(block, spec["center_xy"], poly)
    block["x"], block["y"] = x, y
    return block, False


def _place_chords_annealed(group_specs, obstacles, edge_lines):
    """Place each node's chord labels inside its region, close to the vertex."""
    all_items = []
    for spec in group_specs:
        all_items.extend(spec["items"])
    if not all_items:
        return

    rng = random.Random(42)
    # Larger / more crowded groups first, so they claim space near their vertex.
    ordered_specs = sorted(group_specs, key=lambda s: -len(s["items"]))
    blocks = []
    placed_rects = []
    failed_names = []
    for spec in ordered_specs:
        block, ok = _place_one_block(spec, obstacles, edge_lines, placed_rects)
        if not ok:
            failed_names.append(
                "/".join(it.toPlainText().replace("\n", " ") for it in spec["items"])
            )
        blocks.append(block)
        if ok:
            placed_rects.extend(
                rect for _it, rect in _block_rects(block["placements"], block["x"], block["y"])
            )
    cost, overlap, outside = _chord_cost(blocks, obstacles, edge_lines)
    if overlap or outside:
        cost, overlap, outside = _anneal_chord_blocks(
            blocks, obstacles, edge_lines=edge_lines, rng=rng, steps=200,
        )
    if overlap or outside or failed_names:
        logger.warning(
            "Chord labels could not all be placed inside their node "
            "regions without overlap (overlap=%.0f, outside=%.0f, "
            "cost=%.0f, failed=%s). Keeping the best arrangement found.",
            overlap, outside, cost, failed_names or "none",
        )
    for block in blocks:
        for item, dx, dy in block["placements"]:
            item.setCenterPos(QPointF(block["x"] + dx, block["y"] + dy))
        for item, _dx, _dy in block["placements"]:
            _maybe_leader(item, block["group"])


def _maybe_leader(item, group):
    vtx = group["vtx"]
    center = group["center"]
    c = item.centerPos()
    if math.hypot(c.x() - vtx.x(), c.y() - vtx.y()) < 70:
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


_LAYOUT_CACHE_MAX = 24
_layout_runs = 0


def _layout_snapshot(primary_groups, ref_groups, interval_items):
    snap = {"notes": [], "chords": [], "intervals": []}
    for is_ref, groups in ((False, primary_groups), (True, ref_groups)):
        for i, group in enumerate(groups):
            items = group.get("items") or []
            if items and _visible(items[0]):
                c = items[0].centerPos()
                snap["notes"].append((is_ref, i, items[0].toPlainText(), c.x(), c.y()))
    for i, group in enumerate(primary_groups):
        items = group.get("items") or []
        for item in items[1:]:
            if not _visible(item):
                continue
            c = item.centerPos()
            snap["chords"].append(
                (False, i, item.toPlainText(), c.x(), c.y(), item.font().pointSize())
            )
    for i, group in enumerate(ref_groups):
        items = group.get("items") or []
        for item in items[1:]:
            if not _visible(item):
                continue
            c = item.centerPos()
            snap["chords"].append(
                (True, i, item.toPlainText(), c.x(), c.y(), item.font().pointSize())
            )
    for item in interval_items or []:
        if not _visible(item):
            continue
        c = item.centerPos() if hasattr(item, "centerPos") else text_scene_rect(item, pad=0).center()
        snap["intervals"].append((item.toPlainText(), c.x(), c.y()))
    return snap


def _apply_layout_snapshot(snap, primary_groups, ref_groups, interval_items):
    if snap is None:
        return False

    def _apply_notes():
        expected = list(snap.get("notes") or [])
        got = []
        for is_ref, groups in ((False, primary_groups), (True, ref_groups)):
            for i, group in enumerate(groups):
                items = group.get("items") or []
                if items and _visible(items[0]):
                    got.append((is_ref, i, items[0].toPlainText(), items[0]))
        if [(r, i, txt) for r, i, txt, _it in got] != [(r, i, txt) for r, i, txt, _x, _y in expected]:
            return False
        for (_r, _i, _txt, item), (_r2, _i2, _t2, x, y) in zip(got, expected):
            item.setCenterPos(QPointF(x, y))
        return True

    def _apply_chords(is_ref, groups):
        expected = [row for row in (snap.get("chords") or []) if row[0] is is_ref]
        got = []
        for i, group in enumerate(groups):
            items = group.get("items") or []
            for item in items[1:]:
                if _visible(item):
                    got.append((i, item.toPlainText(), item, group))
        if [(i, txt) for i, txt, _it, _g in got] != [(i, txt) for _ref, i, txt, _x, _y, _sz in expected]:
            return False
        for (_i, _txt, item, group), (_r, _i2, _t2, x, y, size) in zip(got, expected):
            if item.font().pointSize() != size:
                font = item.font()
                font.setPointSize(size)
                item.setFont(font)
                refresh_text_item(item)
            item.setCenterPos(QPointF(x, y))
            _maybe_leader(item, group)
        return True

    def _apply_intervals():
        expected = list(snap.get("intervals") or [])
        items = [it for it in (interval_items or []) if _visible(it)]
        if [it.toPlainText() for it in items] != [txt for txt, _x, _y in expected]:
            return False
        for item, (_txt, x, y) in zip(items, expected):
            item.setCenterPos(QPointF(x, y))
        return True

    if not _apply_notes():
        return False
    if not _apply_chords(False, primary_groups):
        return False
    if not _apply_chords(True, ref_groups):
        return False
    if not _apply_intervals():
        return False
    return True


def _store_layout_cache(cache, cache_key, cache_order, snap):
    if cache is None or cache_key is None:
        return
    cache[cache_key] = snap
    if cache_order is not None:
        if cache_key in cache_order:
            cache_order.remove(cache_key)
        cache_order.append(cache_key)
        while len(cache_order) > _LAYOUT_CACHE_MAX:
            old = cache_order.pop(0)
            cache.pop(old, None)
    elif len(cache) > _LAYOUT_CACHE_MAX:
        # dicts stay insertion-ordered; drop the oldest key.
        try:
            del cache[next(iter(cache))]
        except Exception:
            pass


def layout_scale_labels(scene, primary, ref=None, chrome_items=None,
                        title_items=None, extra_items=None, center=None,
                        chrome_radius=300, cache=None, cache_key=None,
                        cache_order=None):
    """Place note names outside the circle and pack chord labels.

    Notes are one per slot, in bold blue, for every degree in the
    primary or the reference scale (the union). Each note and its
    interval sit equally far from the node, on opposite sides of
    the radial. Chord labels are packed into a compact block inside
    each node's region polygon and placed by simulated annealing,
    as close to the scale vertex as possible.
    """
    _clear_leaders(primary)
    _clear_leaders(ref)

    primary_groups = list(getattr(primary, "labelGroups", []) or [])
    ref_groups = list(getattr(ref, "labelGroups", []) or []) if ref is not None else []
    groups = primary_groups + ref_groups

    if center is None:
        if groups:
            center = groups[0]["center"]
        else:
            center = QPointF(0, 0)
    center_xy = _as_xy(center)

    for group in groups:
        items = [it for it in group.get("items", []) if _item_alive(it)]
        group["items"] = items
        for item in items:
            item.setZValue(10)

    note_groups = _note_groups_for_layout(primary, primary_groups, ref_groups)

    global _layout_runs
    _layout_runs += 1
    interval_items_early = _interval_items(chrome_items)
    if cache is not None and cache_key is not None and cache_key in cache:
        if _apply_layout_snapshot(cache[cache_key], primary_groups, ref_groups, interval_items_early):
            return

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
    interval_items = _interval_items(chrome_items)
    interval_set = set(interval_items)
    text_rects = []
    obstacle_rects = list(reserved)
    for item in all_items:
        if not _visible(item):
            continue
        if isinstance(item, QGraphicsTextItem):
            if item in movable or item in interval_set:
                continue
            r = text_scene_rect(item, pad=2)
            text_rects.append(r)
            obstacle_rects.append(r)
        elif isinstance(item, QGraphicsEllipseItem):
            br = item.sceneBoundingRect()
            # Nodes (~10-20) and Stradella buttons (~46), not the big rings.
            if 1 < max(br.width(), br.height()) <= 56:
                obstacle_rects.append(br.adjusted(-1, -1, 1, 1))

    edge_lines = []
    for line in line_items:
        try:
            sl = line.line()
            p1, p2 = line.mapToScene(sl.p1()), line.mapToScene(sl.p2())
            edge_lines.append(LineString([(p1.x(), p1.y()), (p2.x(), p2.y())]))
        except Exception:
            continue

    outer_rects, _failed_pairs = _place_notes_and_intervals(
        note_groups, interval_items, center, chrome_radius,
        node_items, reserved, scene_rect,
    )
    obstacle_rects.extend(outer_rects)
    text_rects.extend(outer_rects)

    _ref_verts, ref_poly = _scale_polygon(ref_groups) if ref_groups else ([], None)

    group_specs = []
    for index, group in enumerate(primary_groups):
        chords = [it for it in (group.get("items") or [])[1:] if _visible(it)]
        if not chords:
            continue
        poly = _label_region_for_group(
            index, primary_groups, center_xy,
            ref_poly=ref_poly, ref_verts=_ref_verts,
        )
        group_specs.append({
            "items": chords,
            "poly": poly,
            "vtx": group["vtx"],
            "center_xy": center_xy,
            "group": group,
        })
    for index, group in enumerate(ref_groups):
        chords = [it for it in (group.get("items") or [])[1:] if _visible(it)]
        if not chords:
            continue
        # Ref regions go to the circle center (rule 1), clipped to the
        # red scale polygon so a label cannot sit outside the shape.
        poly = _label_region_for_group(index, ref_groups, center_xy)
        if poly is not None and ref_poly is not None:
            clipped = poly.intersection(ref_poly)
            if clipped is not None and not clipped.is_empty:
                if clipped.geom_type == "MultiPolygon":
                    clipped = max(clipped.geoms, key=lambda g: g.area)
                poly = clipped
        group_specs.append({
            "items": chords,
            "poly": poly,
            "vtx": group["vtx"],
            "center_xy": center_xy,
            "group": group,
        })

    _place_chords_annealed(group_specs, obstacle_rects, edge_lines)
    _store_layout_cache(
        cache, cache_key, cache_order,
        _layout_snapshot(primary_groups, ref_groups, interval_items),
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



