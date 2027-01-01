"""Qt graphics overlay for the ScaleSmithy chord-quality indicator.

Kept separate from scalesmithy.py, utils.py, and musicalclasses.py so that
turning the preference off leaves drawing untouched and zero-overhead.
"""

import math
from PyQt6.QtCore import QEvent, QObject, QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QLinearGradient,
    QPainterPath,
    QPen,
    QTransform,
)
from PyQt6.QtWidgets import (
    QGraphicsEllipseItem,
    QGraphicsLineItem,
    QGraphicsPathItem,
    QGraphicsRectItem,
    QGraphicsSimpleTextItem,
)

from chordquality import (
    NOTE_NAMES,
    analyze_chords,
    brightness_range,
    parse_pitch_class,
    scale_brightness,
    voice_leading_distance,
)
from musicalclasses import resolve_nydana_tooltip
from utils import GraphicsTextItemDropDown


_PURPLE = (98, 84, 154)
_GOLD = QColor(240, 168, 0)
_RED = QColor(214, 39, 40)
_VL_MAX_DISTANCE = 3

# Top-left clear area of the Letter scene (-420..420, -543..544, Y-up):
# below the top-left corner ornament (y > 452) and outside the circle (r ~ 365).
_GAUGE_RECT = QRectF(-410.0, 348.0, 188.0, 98.0)


def _item_alive(item) -> bool:
    if item is None:
        return False
    try:
        item.pos()
        return True
    except RuntimeError:
        return False


def _item_scene(item):
    scene = getattr(item, "scene", None)
    return scene() if callable(scene) else scene


def _label_scene_rect(item) -> QRectF:
    """Scene-space bounding box of a chord GraphicsTextItem."""
    return item.mapToScene(item.boundingRect()).boundingRect()


def _unflipped_text(scene, text: str, x: float, y: float, size: float,
                    color: QColor, bold: bool = False,
                    align: str = "left", z: float = 12.0) -> QGraphicsSimpleTextItem:
    """Add right-side-up text in ScaleSmithy's Y-flipped view at scene (x, y)."""
    item = QGraphicsSimpleTextItem(text)
    font = QFont("Sans Serif")
    font.setPointSizeF(size)
    font.setBold(bold)
    item.setFont(font)
    item.setBrush(QBrush(color))
    item.setTransform(QTransform().scale(1, -1))
    br = item.boundingRect()
    # With scale(1, -1), local y=0 sits at scene y and text extends downward (negative scene y).
    # Center vertically around scene y:
    py = y + br.height() / 2.0
    if align == "center":
        px = x - br.width() / 2.0
    elif align == "right":
        px = x - br.width()
    else:
        px = x
    item.setPos(px, py)
    item.setZValue(z)
    scene.addItem(item)
    return item


class ChordIndicatorOverlay(QObject):
    """Manages chord-quality pills, voice-leading lines, and brightness gauge."""

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self._overlay_items = []
        self._text_originals = {}
        self._entries = []
        self._selected_key = None
        self._filter_installed = False

    def clear_selection(self):
        self._selected_key = None

    def select_chord(self, label_text: str, is_ref: bool = False) -> bool:
        """Select a displayed chord by its plain text (primarily for tests/scripting)."""
        target = label_text.strip()
        for entry in self._entries:
            if entry["is_ref"] == is_ref and entry["plain_text"] == target:
                self._selected_key = entry["key"]
                self.refresh()
                return True
        return False

    def clear(self):
        """Remove all indicator graphics and restore chord text items."""
        scene = getattr(self.window, "scene", None)
        for item in self._overlay_items:
            if _item_alive(item):
                sc = _item_scene(item) or scene
                if sc is not None:
                    try:
                        sc.removeItem(item)
                    except RuntimeError:
                        pass
        self._overlay_items = []

        for text_item, (orig_color, orig_tip) in self._text_originals.items():
            if _item_alive(text_item):
                try:
                    text_item.setDefaultTextColor(orig_color)
                    text_item.setToolTip(orig_tip)
                except RuntimeError:
                    pass
        self._text_originals = {}
        self._entries = []

    def _ensure_filter(self, enabled: bool):
        scene = getattr(self.window, "scene", None)
        if scene is None:
            return
        if enabled and not self._filter_installed:
            scene.installEventFilter(self)
            self._filter_installed = True
        elif not enabled and self._filter_installed:
            scene.removeEventFilter(self)
            self._filter_installed = False

    def refresh(self):
        """Redraw the indicator overlay if enabled; clear it if disabled."""
        enabled = bool(getattr(self.window, "showChordIndicator", False))
        self._ensure_filter(enabled)
        if not enabled:
            if self._overlay_items or self._text_originals:
                self.clear()
            self._selected_key = None
            return

        self.clear()
        scene = getattr(self.window, "scene", None)
        if scene is None:
            return

        raw_entries = self._collect_chord_entries()
        analyzed = analyze_chords(raw_entries)
        self._entries = analyzed

        selected_entry = None
        if self._selected_key is not None:
            for entry in analyzed:
                if entry["key"] == self._selected_key:
                    selected_entry = entry
                    break
            if selected_entry is None:
                self._selected_key = None

        # Compute voice-leading distances if a chord is selected.
        vl_map = {}
        if selected_entry is not None:
            for entry in analyzed:
                if entry["key"] == selected_entry["key"]:
                    vl_map[entry["key"]] = 0
                else:
                    vl_map[entry["key"]] = voice_leading_distance(
                        selected_entry["pcs"], entry["pcs"]
                    )

        # Draw voice-leading glow lines first (behind pills).
        if selected_entry is not None:
            self._draw_vl_lines(scene, selected_entry, analyzed, vl_map)

        # Draw pills and color/tooltip each chord text item.
        for entry in analyzed:
            is_sel = selected_entry is not None and entry["key"] == selected_entry["key"]
            vl_dist = vl_map.get(entry["key"]) if selected_entry is not None else None
            self._draw_chord_pill(scene, entry, is_sel, vl_dist)

        # Draw the compact scale brightness gauge.
        self._draw_brightness_gauge(scene)

    def _collect_chord_entries(self) -> list[dict]:
        entries = []
        scales = [(getattr(self.window, "primaryScale", None), False)]
        ref = getattr(self.window, "refScale", None)
        if ref is not None:
            scales.append((ref, True))

        for scale, is_ref in scales:
            if scale is None:
                continue
            for group in getattr(scale, "labelGroups", None) or []:
                items = group.get("items") or []
                if len(items) < 2:
                    continue
                note_item = items[0]
                note_text = note_item.toPlainText().strip() if _item_alive(note_item) else ""
                slot = int(group.get("slot", 0)) % 12
                root_pc = parse_pitch_class(note_text)
                if root_pc is None:
                    root_pc = slot
                fallback_root = NOTE_NAMES[root_pc]

                for chord_item in items[1:]:
                    if not _item_alive(chord_item) or not chord_item.isVisible():
                        continue
                    orig_color = QColor(chord_item.defaultTextColor())
                    orig_tip = chord_item.toolTip() or ""
                    self._text_originals[chord_item] = (orig_color, orig_tip)

                    resolved = orig_tip
                    if resolved and "bass" not in resolved and "counterbass" not in resolved:
                        first_line = resolved.splitlines()[0].strip()
                        resolved = resolve_nydana_tooltip([first_line], fallback_root)

                    rect = _label_scene_rect(chord_item)
                    plain = chord_item.toPlainText().strip()
                    entries.append({
                        "item": chord_item,
                        "is_ref": is_ref,
                        "slot": slot,
                        "root_pc": root_pc,
                        "note_text": note_text or fallback_root,
                        "plain_text": plain,
                        "resolved_tooltip": resolved,
                        "orig_tooltip": orig_tip,
                        "rect": rect,
                        "center": rect.center(),
                        "key": (is_ref, slot, plain),
                    })
        return entries

    def _draw_chord_pill(self, scene, entry: dict, selected: bool, vl_dist):
        item = entry["item"]
        r, g, b = entry["rgb"]
        item.setDefaultTextColor(QColor(r, g, b))
        item.setZValue(12.0)

        rect = entry["rect"]
        pad_x = 2.5
        pad_y = 0.5
        pill_rect = QRectF(
            rect.left() - pad_x,
            rect.top() - pad_y,
            rect.width() + 2 * pad_x,
            rect.height() + 2 * pad_y,
        )
        entry["pill_rect"] = pill_rect
        radius = min(pill_rect.height() / 2.0, 7.0)

        # Selected warm gold halo behind pill.
        if selected:
            for extra, alpha in ((8.5, 28), (5.0, 48), (2.5, 82)):
                halo_r = pill_rect.adjusted(-extra, -extra, extra, extra)
                hp = QPainterPath()
                hp.addRoundedRect(halo_r, radius + extra * 0.45, radius + extra * 0.45)
                halo_item = QGraphicsPathItem(hp)
                halo_item.setPen(QPen(Qt.PenStyle.NoPen))
                glow = QColor(_GOLD)
                glow.setAlpha(alpha)
                halo_item.setBrush(QBrush(glow))
                halo_item.setZValue(8.0)
                scene.addItem(halo_item)
                self._overlay_items.append(halo_item)

        # White backing so grid/lines don't show through the translucent tint.
        base_path = QPainterPath()
        base_path.addRoundedRect(pill_rect, radius, radius)
        base_item = QGraphicsPathItem(base_path)
        base_item.setPen(QPen(Qt.PenStyle.NoPen))
        base_item.setBrush(QBrush(QColor(255, 255, 255, 240)))
        base_item.setZValue(9.0)
        scene.addItem(base_item)
        self._overlay_items.append(base_item)

        # Purple clarity-tinted pill with solid or dashed border.
        clarity = entry["clarity"]
        pill_path = QPainterPath()
        pill_path.addRoundedRect(pill_rect, radius, radius)
        pill_item = QGraphicsPathItem(pill_path)
        fill = QColor(_PURPLE[0], _PURPLE[1], _PURPLE[2], int(round(entry["alpha"] * 255)))
        pill_item.setBrush(QBrush(fill))

        if selected:
            pen = QPen(QColor("#222222"), 1.8)
        elif clarity.ambiguous:
            pen = QPen(QColor("#222222"), 1.3, Qt.PenStyle.DashLine)
            pen.setDashPattern([3.0, 2.0])
        else:
            pen = QPen(QColor("#8f86b3"), 0.8)
        pill_item.setPen(pen)
        pill_item.setZValue(10.0)
        scene.addItem(pill_item)
        self._overlay_items.append(pill_item)

        # Compact VL distance badge tucked at top-right corner of non-selected pills.
        if vl_dist is not None and not selected:
            badge_text = str(vl_dist)
            bw = 13.0 if len(badge_text) == 1 else 17.0
            bh = 13.0
            # In Y-up scene coordinates, visual top is pill_rect.bottom().
            bx = pill_rect.right() - bw * 0.45
            by = pill_rect.bottom() - bh * 0.45
            badge_rect = QRectF(bx, by, bw, bh)
            bp = QPainterPath()
            bp.addRoundedRect(badge_rect, bh / 2.0, bh / 2.0)
            badge_item = QGraphicsPathItem(bp)
            is_near = vl_dist <= _VL_MAX_DISTANCE
            badge_item.setBrush(QBrush(QColor("#fff8e1") if is_near else QColor("white")))
            badge_item.setPen(QPen(_GOLD if is_near else QColor("#999999"), 1.0))
            badge_item.setZValue(13.0)
            scene.addItem(badge_item)
            self._overlay_items.append(badge_item)

            b_txt = _unflipped_text(
                scene, badge_text,
                badge_rect.center().x(), badge_rect.center().y(),
                7.2, QColor("#222222") if is_near else QColor("#555555"),
                bold=is_near, align="center", z=14.0,
            )
            self._overlay_items.append(b_txt)

        # Enrich tooltip with indicator details + mini legend.
        implied_names = "/".join(NOTE_NAMES[p] for p in clarity.tied_roots)
        if len(clarity.tied_roots) > 1:
            clarity_desc = f"ambiguous (tie: {implied_names})"
        elif clarity.ambiguous:
            clarity_desc = f"ambiguous (implies {implied_names}, margin {clarity.margin})"
        else:
            clarity_desc = f"clear root {implied_names} (margin {clarity.margin})"

        lines = []
        if entry["orig_tooltip"]:
            lines.append(entry["orig_tooltip"])
            lines.append("---")
        lines.append(
            f"Roughness: {entry['roughness_raw']:.2f} "
            f"({int(round(entry['roughness_norm'] * 100))}% — blue smooth, red rough)"
        )
        lines.append(f"Root clarity: {clarity_desc} (darker fill = clearer, dashed = ambiguous)")
        if vl_dist is not None and not selected:
            lines.append(f"Voice leading from selected: {vl_dist} semitone{'s' if vl_dist != 1 else ''}")
        lines.append("Click chord to toggle voice-leading lines (<=3 semitones)")
        item.setToolTip("\n".join(lines))

    def _draw_vl_lines(self, scene, selected: dict, analyzed: list[dict], vl_map: dict):
        p0 = selected["center"]
        for entry in analyzed:
            if entry["key"] == selected["key"]:
                continue
            d = vl_map.get(entry["key"], 99)
            if d > _VL_MAX_DISTANCE:
                continue
            p1 = entry["center"]
            dx = p1.x() - p0.x()
            dy = p1.y() - p0.y()
            dist = math.hypot(dx, dy)
            if dist < 1e-3:
                continue
            # Slight quadratic bend so overlapping lines separate visually.
            bend = min(22.0, dist * 0.08)
            mid = QPointF((p0.x() + p1.x()) / 2.0, (p0.y() + p1.y()) / 2.0)
            ctrl = QPointF(mid.x() - (dy / dist) * bend, mid.y() + (dx / dist) * bend)

            path = QPainterPath(p0)
            path.quadTo(ctrl, p1)

            # Thickness by closeness: 0/1 -> 4.6, 2 -> 2.8, 3 -> 1.7.
            core_w = 4.6 if d <= 1 else (2.8 if d == 2 else 1.7)

            # Soft outer glow stroke.
            glow_item = QGraphicsPathItem(path)
            glow_col = QColor(_GOLD)
            glow_col.setAlpha(65)
            glow_pen = QPen(glow_col, core_w + 5.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            glow_item.setPen(glow_pen)
            glow_item.setZValue(6.0)
            scene.addItem(glow_item)
            self._overlay_items.append(glow_item)

            # Crisp gold core stroke.
            core_item = QGraphicsPathItem(path)
            core_col = QColor(_GOLD)
            core_col.setAlpha(215)
            core_pen = QPen(core_col, core_w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            core_item.setPen(core_pen)
            core_item.setZValue(7.0)
            scene.addItem(core_item)
            self._overlay_items.append(core_item)

    def _draw_brightness_gauge(self, scene):
        primary = getattr(self.window, "primaryScale", None)
        if primary is None:
            return
        ref = getattr(self.window, "refScale", None)

        pri_val = scale_brightness(primary.noteSemitonePositions)
        ref_val = scale_brightness(ref.noteSemitonePositions) if ref is not None else None
        extras = [pri_val] + ([ref_val] if ref_val is not None else [])
        lo, hi = brightness_range(primary.firstModeIntervals, extra_values=extras)

        # Panel box (compact height when no ref scale).
        r = QRectF(_GAUGE_RECT)
        if ref is None:
            r = QRectF(r.left(), r.top() + 30.0, r.width(), r.height() - 30.0)

        panel_path = QPainterPath()
        panel_path.addRoundedRect(r, 7.0, 7.0)
        panel_item = QGraphicsPathItem(panel_path)
        panel_item.setBrush(QBrush(QColor("#fafafa")))
        panel_item.setPen(QPen(QColor("#dddddd"), 0.9))
        panel_item.setZValue(5.0)
        scene.addItem(panel_item)
        self._overlay_items.append(panel_item)

        gx0 = r.left() + 10.0
        gx1 = r.right() - 10.0
        top_y = r.top() + r.height()  # highest Y (visual top in Y-up scene)

        self._overlay_items.append(
            _unflipped_text(scene, "Scale brightness", gx0, top_y - 12.0, 9.0, QColor("#222222"), bold=True, z=11.0)
        )

        def gx(val: int) -> float:
            return gx0 + ((val - lo) / (hi - lo)) * (gx1 - gx0)

        def draw_row(row_y: float, label: str, val: int, color: QColor, delta=None):
            short_lbl = label if len(label) <= 20 else label[:19] + "…"
            self._overlay_items.append(
                _unflipped_text(scene, short_lbl, gx0, row_y, 7.8, color, z=11.0)
            )
            val_txt = f"{val}" if delta is None else f"{val} ({delta:+d})"
            self._overlay_items.append(
                _unflipped_text(scene, val_txt, gx1, row_y, 7.8, color, bold=True, align="right", z=11.0)
            )

            bar_y = row_y - 12.0
            bar_h = 6.0
            grad = QLinearGradient(gx0, bar_y, gx1, bar_y)
            grad.setColorAt(0.0, QColor("#455a7a"))
            grad.setColorAt(0.5, QColor("#d9cfc2"))
            grad.setColorAt(1.0, QColor("#f5ca55"))
            bar = QGraphicsRectItem(gx0, bar_y - bar_h / 2.0, gx1 - gx0, bar_h)
            bar.setPen(QPen(Qt.PenStyle.NoPen))
            bar.setBrush(QBrush(grad))
            bar.setZValue(9.0)
            scene.addItem(bar)
            self._overlay_items.append(bar)

            mx = gx(val)
            tick = QGraphicsLineItem(mx, bar_y - 5.5, mx, bar_y + 5.5)
            tick.setPen(QPen(color, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            tick.setZValue(10.0)
            scene.addItem(tick)
            self._overlay_items.append(tick)

            dot = QGraphicsEllipseItem(mx - 3.0, bar_y - 3.0, 6.0, 6.0)
            dot.setBrush(QBrush(QColor("white")))
            dot.setPen(QPen(color, 1.5))
            dot.setZValue(11.0)
            scene.addItem(dot)
            self._overlay_items.append(dot)

        pri_name = f"Pri: {primary.mode.split(' - ')[0]}"
        draw_row(top_y - 28.0, pri_name, pri_val, QColor("#111111"))

        if ref is not None and ref_val is not None:
            ref_name = f"Ref: {ref.mode.split(' - ')[0]}"
            draw_row(top_y - 58.0, ref_name, ref_val, _RED, delta=ref_val - pri_val)

        foot_y = r.top() + 10.0
        self._overlay_items.append(
            _unflipped_text(scene, f"{lo} darker", gx0, foot_y, 7.2, QColor("#666666"), z=11.0)
        )
        self._overlay_items.append(
            _unflipped_text(scene, f"brighter {hi}", gx1, foot_y, 7.2, QColor("#666666"), align="right", z=11.0)
        )

    def eventFilter(self, obj, event):
        if (
            event.type() == QEvent.Type.GraphicsSceneMousePress
            and event.button() == Qt.MouseButton.LeftButton
            and getattr(self.window, "showChordIndicator", False)
        ):
            pos = event.scenePos()
            hit = None
            for entry in self._entries:
                pr = entry.get("pill_rect") or entry.get("rect")
                if pr is not None and pr.contains(pos):
                    hit = entry
                    break

            if hit is not None:
                is_dropdown = isinstance(hit["item"], GraphicsTextItemDropDown)
                if is_dropdown:
                    # Let GraphicsTextItemDropDown open its ChordDig popup normally,
                    # then highlight this chord slot once the event unwinds.
                    key = hit["key"]
                    self._selected_key = key
                    QTimer.singleShot(0, self.refresh)
                    return False

                if self._selected_key == hit["key"]:
                    self._selected_key = None
                else:
                    self._selected_key = hit["key"]
                self.refresh()
                return True

            if self._selected_key is not None:
                self._selected_key = None
                self.refresh()
                # Do not consume so normal clicks (e.g. scaleEditMode nodes) still work.
                return False

        return super().eventFilter(obj, event)
