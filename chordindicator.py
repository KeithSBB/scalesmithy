"""Qt graphics overlay and legend popup for the ScaleSmithy chord-quality indicator.

Kept separate from scalesmithy.py, utils.py, and musicalclasses.py so that
turning the preference off leaves drawing untouched and zero-overhead.
"""

import math
from pathlib import Path
from PyQt6.QtCore import QEvent, QObject, QPointF, QRectF, QSize, Qt
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QTransform,
)
from PyQt6.QtWidgets import (
    QDialog,
    QFileDialog,
    QGraphicsEllipseItem,
    QGraphicsLineItem,
    QGraphicsPathItem,
    QGraphicsRectItem,
    QGraphicsSimpleTextItem,
    QHBoxLayout,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

try:
    from PyQt6.QtSvg import QSvgGenerator
    _HAS_SVG = True
except ImportError:
    QSvgGenerator = None
    _HAS_SVG = False

import scalesmithy_data
from chordquality import (
    NOTE_NAMES,
    ROUGHNESS_STOPS,
    analyze_chords,
    brightness_range,
    clarity_alpha,
    parse_pitch_class,
    scale_brightness,
    voice_leading_distance,
)
from musicalclasses import resolve_nydana_tooltip
from utils import GraphicsTextItemDropDown


# Shared visual style constants — used by both the scene overlay and the legend popup.
_PURPLE = (98, 84, 154)
_GOLD = QColor(240, 168, 0)
_RED = QColor(214, 39, 40)
_VL_MAX_DISTANCE = 3

_BRIGHTNESS_STOPS = (
    (0.0, QColor("#455a7a")),
    (0.5, QColor("#d9cfc2")),
    (1.0, QColor("#f5ca55")),
)

# Distinct color, width, and line style per voice-leading distance (1 / 2 / 3 semitones).
VL_STYLES = {
    1: {
        "color": QColor("#d98200"),
        "glow": QColor(240, 168, 0, 62),
        "badge_bg": QColor("#fff6dc"),
        "width": 4.0,
        "pen_style": Qt.PenStyle.SolidLine,
        "dash": None,
        "label": "1 semitone (thick solid)",
    },
    2: {
        "color": QColor("#187d9c"),
        "glow": QColor(24, 125, 156, 40),
        "badge_bg": QColor("#e6f5fa"),
        "width": 2.6,
        "pen_style": Qt.PenStyle.DashLine,
        "dash": [5.5, 3.5],
        "label": "2 semitones (medium dashed)",
    },
    3: {
        "color": QColor("#7b66a8"),
        "glow": QColor(123, 102, 168, 30),
        "badge_bg": QColor("#f1eef8"),
        "width": 1.8,
        "pen_style": Qt.PenStyle.DotLine,
        "dash": [1.5, 2.8],
        "label": "3 semitones (thin dotted)",
    },
}

# Top-left clear area of the Letter scene (-420..420, -543..544, Y-up):
# below the top-left corner ornament (y > 452) and outside the circle (r ~ 365).
_GAUGE_RECT = QRectF(-410.0, 348.0, 188.0, 98.0)


def _vl_style(distance: int) -> dict:
    if distance <= 1:
        return VL_STYLES[1]
    if distance == 2:
        return VL_STYLES[2]
    return VL_STYLES[3]


def _make_vl_pen(style: dict, alpha: int = 225) -> QPen:
    col = QColor(style["color"])
    col.setAlpha(alpha)
    pen = QPen(col, style["width"], style["pen_style"], Qt.PenCapStyle.RoundCap)
    if style["dash"]:
        pen.setDashPattern(style["dash"])
    return pen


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


def _load_corner_pixmap() -> QPixmap:
    try:
        return QPixmap(str(scalesmithy_data.path("resources", "corners.png")))
    except Exception:
        return QPixmap()


def _font(family: str, size: float, bold: bool = False) -> QFont:
    f = QFont(family)
    f.setPointSizeF(float(size))
    if bold:
        f.setBold(True)
    return f


def paint_legend(painter: QPainter, rect: QRectF, corner_pm: QPixmap | None = None):
    """Draw the chord-quality indicator legend onto painter within rect.

    Uses the exact same style constants as ChordIndicatorOverlay so the
    legend and on-canvas indicator never drift.
    """
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

    w, h = rect.width(), rect.height()
    x0, y0 = rect.left(), rect.top()

    # Crisp white card background with subtle warm border
    painter.fillRect(rect, QColor("#ffffff"))
    painter.setPen(QPen(QColor("#ded8ce"), 1.0))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRect(rect.adjusted(0.5, 0.5, -0.5, -0.5))

    # Ornamental corner flourishes matching the main ScaleSmithy canvas
    pm = corner_pm if corner_pm is not None else _load_corner_pixmap()
    if not pm.isNull():
        cw, ch = 58.0, 56.0
        # Top-left, top-right, bottom-left, bottom-right
        corners = [
            (x0 + 6, y0 + 6, -1, 1),
            (x0 + w - 6, y0 + 6, 1, 1),
            (x0 + 6, y0 + h - 6, -1, -1),
            (x0 + w - 6, y0 + h - 6, 1, -1),
        ]
        for cx, cy, sx, sy in corners:
            painter.save()
            painter.translate(cx, cy)
            painter.scale(sx, sy)
            painter.drawPixmap(QRectF(-cw, 0.0, cw, ch), pm, QRectF(pm.rect()))
            painter.restore()

    serif = "Georgia"
    sans = "Sans Serif"

    # Header block
    title_font = _font(serif, 17, True)
    painter.setFont(title_font)
    painter.setPen(QColor("#1f1d1a"))
    painter.drawText(QRectF(x0 + 70, y0 + 16, w - 140, 28), Qt.AlignmentFlag.AlignCenter, "Chord Quality Indicator")

    # Classic hairline rule under heading (like the Family/Mode table)
    painter.setPen(QPen(QColor("#444444"), 0.9))
    painter.drawLine(QPointF(x0 + 135, y0 + 48), QPointF(x0 + w - 135, y0 + 48))

    sub_font = _font(sans, 9)
    painter.setFont(sub_font)
    painter.setPen(QColor("#66625c"))
    painter.drawText(
        QRectF(x0 + 70, y0 + 52, w - 140, 18),
        Qt.AlignmentFlag.AlignCenter,
        "Stradella voicings  ·  Sethares roughness  ·  root clarity  ·  voice leading",
    )

    # 2x2 card grid
    margin_x = 34.0
    gap = 16.0
    card_w = (w - 2 * margin_x - gap) / 2.0
    top_y = y0 + 82.0
    row1_h = 154.0
    row2_h = 198.0

    cards = [
        QRectF(x0 + margin_x, top_y, card_w, row1_h),
        QRectF(x0 + margin_x + card_w + gap, top_y, card_w, row1_h),
        QRectF(x0 + margin_x, top_y + row1_h + gap, card_w, row2_h),
        QRectF(x0 + margin_x + card_w + gap, top_y + row1_h + gap, card_w, row2_h),
    ]

    for cr in cards:
        cp = QPainterPath()
        cp.addRoundedRect(cr, 9.0, 9.0)
        painter.fillPath(cp, QColor("#faf9f6"))
        painter.setPen(QPen(QColor("#e3dfd7"), 0.9))
        painter.drawPath(cp)

    def draw_card_title(cr: QRectF, title: str):
        painter.setFont(_font(serif, 11.5, True))
        painter.setPen(QColor("#23201c"))
        painter.drawText(QRectF(cr.left() + 14, cr.top() + 11, cr.width() - 28, 22),
                         Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, title)

    body_font = _font(sans, 8.6)
    small_font = _font(sans, 8.0)

    # --- Card 1: Text Color · Roughness ---
    c1 = cards[0]
    draw_card_title(c1, "Text Color · Roughness")
    bar_r = QRectF(c1.left() + 16, c1.top() + 44, c1.width() - 32, 16)
    grad = QLinearGradient(bar_r.left(), bar_r.top(), bar_r.right(), bar_r.top())
    for stop, (r, g, b) in ROUGHNESS_STOPS:
        grad.setColorAt(stop, QColor(r, g, b))
    bp = QPainterPath()
    bp.addRoundedRect(bar_r, 6.0, 6.0)
    painter.fillPath(bp, QBrush(grad))
    painter.setPen(QPen(QColor(0, 0, 0, 28), 0.7))
    painter.drawPath(bp)

    painter.setFont(small_font)
    painter.setPen(QColor("#444444"))
    painter.drawText(QRectF(bar_r.left(), bar_r.bottom() + 4, 110, 16),
                     Qt.AlignmentFlag.AlignLeft, "0  smoother")
    painter.drawText(QRectF(bar_r.right() - 110, bar_r.bottom() + 4, 110, 16),
                     Qt.AlignmentFlag.AlignRight, "1  rougher")

    painter.setFont(body_font)
    painter.setPen(QColor("#55524d"))
    painter.drawText(
        QRectF(c1.left() + 16, bar_r.bottom() + 26, c1.width() - 32, 56),
        Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextWordWrap,
        "Sethares sensory roughness normalized across the chords shown (6 harmonic partials over Stradella reed voicings).",
    )

    # --- Card 2: Pill Shading · Root Clarity ---
    c2 = cards[1]
    draw_card_title(c2, "Pill Shading · Root Clarity")
    pill_y = c2.top() + 44
    pill_h = 28.0
    samples = [
        ("clear", clarity_alpha(8, 8), False, 76.0),
        ("weak", clarity_alpha(2, 8), False, 74.0),
        ("ambiguous", clarity_alpha(0, 8), True, 102.0),
    ]
    px = c2.left() + 16
    for label, alpha, dashed, pw in samples:
        pr = QRectF(px, pill_y, pw, pill_h)
        pp = QPainterPath()
        pp.addRoundedRect(pr, 9.0, 9.0)
        painter.fillPath(pp, QColor(255, 255, 255, 240))
        painter.fillPath(pp, QColor(_PURPLE[0], _PURPLE[1], _PURPLE[2], int(round(alpha * 255))))
        if dashed:
            pen = QPen(QColor("#222222"), 1.35, Qt.PenStyle.DashLine)
            pen.setDashPattern([3.0, 2.0])
        else:
            pen = QPen(QColor("#8f86b3"), 0.85)
        painter.setPen(pen)
        painter.drawPath(pp)
        painter.setFont(_font(sans, 9.5, True))
        painter.setPen(QColor("#222222"))
        painter.drawText(pr, Qt.AlignmentFlag.AlignCenter, label)
        px += pw + 10.0

    painter.setFont(body_font)
    painter.setPen(QColor("#55524d"))
    painter.drawText(
        QRectF(c2.left() + 16, pill_y + pill_h + 14, c2.width() - 32, 62),
        Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextWordWrap,
        "Darker fill means a stronger lead for the named root. Dashed outline means tied roots or another implied root wins (as in Bdim).",
    )

    # --- Card 3: Voice-Leading Lines ---
    c3 = cards[2]
    draw_card_title(c3, "Voice-Leading Lines")
    ly = c3.top() + 46
    for dist in (1, 2, 3):
        st = VL_STYLES[dist]
        x_start = c3.left() + 18
        x_end = x_start + 64
        path = QPainterPath(QPointF(x_start, ly + 8))
        path.quadTo(QPointF((x_start + x_end) / 2.0, ly + 2), QPointF(x_end, ly + 8))

        # Soft glow + crisp styled stroke (same as canvas)
        gpen = QPen(st["glow"], st["width"] + 4.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        painter.setPen(gpen)
        painter.drawPath(path)
        painter.setPen(_make_vl_pen(st, alpha=230))
        painter.drawPath(path)

        # Matching badge chip
        br = QRectF(x_end + 10, ly + 0.5, 16, 16)
        bp2 = QPainterPath()
        bp2.addRoundedRect(br, 8.0, 8.0)
        painter.fillPath(bp2, st["badge_bg"])
        painter.setPen(QPen(st["color"], 1.1))
        painter.drawPath(bp2)
        painter.setFont(_font(sans, 8.0, True))
        painter.setPen(QColor("#222222"))
        painter.drawText(br, Qt.AlignmentFlag.AlignCenter, str(dist))

        painter.setFont(_font(sans, 8.8))
        painter.setPen(QColor("#333333"))
        painter.drawText(QRectF(br.right() + 9, ly - 1, c3.right() - br.right() - 18, 20),
                         Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, st["label"])
        ly += 30.0

    painter.setFont(body_font)
    painter.setPen(QColor("#55524d"))
    painter.drawText(
        QRectF(c3.left() + 16, ly + 6, c3.width() - 32, 42),
        Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextWordWrap,
        "Connects the selected chord to neighbors ≤ 3 semitones away. Corner badges show exact motion.",
    )

    # --- Card 4: Scale Brightness & Controls ---
    c4 = cards[3]
    draw_card_title(c4, "Brightness Gauge & Controls")
    gx0 = c4.left() + 16
    gx1 = c4.right() - 16
    gy = c4.top() + 46

    painter.setFont(small_font)
    painter.setPen(QColor("#222222"))
    painter.drawText(QRectF(gx0, gy - 4, 150, 14), Qt.AlignmentFlag.AlignLeft, "Primary  (sum of intervals)")
    painter.setFont(_font(sans, 8.0, True))
    painter.drawText(QRectF(gx1 - 50, gy - 4, 50, 14), Qt.AlignmentFlag.AlignRight, "38")

    bbar = QRectF(gx0, gy + 14, gx1 - gx0, 9)
    bgrad = QLinearGradient(bbar.left(), bbar.top(), bbar.right(), bbar.top())
    for stop, col in _BRIGHTNESS_STOPS:
        bgrad.setColorAt(stop, col)
    bbp = QPainterPath()
    bbp.addRoundedRect(bbar, 4.5, 4.5)
    painter.fillPath(bbp, QBrush(bgrad))

    # Sample marker dot near bright end
    mx = gx0 + (gx1 - gx0) * 0.83
    painter.setPen(QPen(QColor("#111111"), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    painter.drawLine(QPointF(mx, bbar.top() - 3), QPointF(mx, bbar.bottom() + 3))
    painter.setBrush(QColor("white"))
    painter.setPen(QPen(QColor("#111111"), 1.5))
    painter.drawEllipse(QPointF(mx, bbar.center().y()), 3.5, 3.5)

    painter.setFont(_font(sans, 7.6))
    painter.setPen(QColor("#666666"))
    painter.drawText(QRectF(gx0, bbar.bottom() + 4, 90, 14), Qt.AlignmentFlag.AlignLeft, "darker")
    painter.drawText(QRectF(gx1 - 90, bbar.bottom() + 4, 90, 14), Qt.AlignmentFlag.AlignRight, "brighter")

    # Controls divider + key
    div_y = bbar.bottom() + 26
    painter.setPen(QPen(QColor("#e0dcd4"), 0.8))
    painter.drawLine(QPointF(gx0, div_y), QPointF(gx1, div_y))

    ctrl_y = div_y + 10
    for bold_txt, desc_txt in (
        ("Right-click chord:", "select / deselect for voice leading"),
        ("Left-click chord:", "open drop-down (All chords)"),
        ("Click empty space:", "clear selection"),
    ):
        painter.setFont(_font(sans, 8.3, True))
        painter.setPen(QColor("#23201c"))
        painter.drawText(QRectF(gx0, ctrl_y, 116, 18), Qt.AlignmentFlag.AlignLeft, bold_txt)
        painter.setFont(_font(sans, 8.3))
        painter.setPen(QColor("#55524d"))
        painter.drawText(QRectF(gx0 + 114, ctrl_y, gx1 - gx0 - 114, 18), Qt.AlignmentFlag.AlignLeft, desc_txt)
        ctrl_y += 19.0

    # Footer note
    painter.setFont(_font(sans, 7.8))
    painter.setPen(QColor("#77726a"))
    painter.drawText(
        QRectF(x0 + 72, y0 + h - 32, w - 144, 22),
        Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
        "Stradella reeds folded to MIDI 52–63 (bass 40–51)  ·  first recipe, optional buttons omitted  ·  7th button omits the 5th.",
    )
    painter.restore()


class ChordLegendWidget(QWidget):
    """Canvas widget rendering the chord-quality indicator legend."""

    LOGICAL_SIZE = QSize(744, 512)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._corner_pm = _load_corner_pixmap()
        self.setFixedSize(self.LOGICAL_SIZE)

    def paintEvent(self, event):
        painter = QPainter(self)
        paint_legend(painter, QRectF(0, 0, self.width(), self.height()), self._corner_pm)
        painter.end()

    def save_image(self, path: str) -> bool:
        """Save the legend as a crisp 2x PNG or vector SVG."""
        out = Path(path)
        suffix = out.suffix.lower()
        w, h = self.LOGICAL_SIZE.width(), self.LOGICAL_SIZE.height()
        if suffix == ".svg" and _HAS_SVG and QSvgGenerator is not None:
            gen = QSvgGenerator()
            gen.setFileName(str(out))
            gen.setSize(QSize(w, h))
            gen.setViewBox(QRectF(0, 0, w, h))
            gen.setResolution(96)
            gen.setTitle("ScaleSmithy Chord Quality Indicator Legend")
            painter = QPainter(gen)
            paint_legend(painter, QRectF(0, 0, w, h), self._corner_pm)
            painter.end()
            return out.exists() and out.stat().st_size > 0

        # Default: crisp 2x PNG
        scale = 2
        img = QImage(w * scale, h * scale, QImage.Format.Format_ARGB32)
        img.fill(Qt.GlobalColor.white)
        painter = QPainter(img)
        painter.scale(scale, scale)
        paint_legend(painter, QRectF(0, 0, w, h), self._corner_pm)
        painter.end()
        return bool(img.save(str(out), "PNG"))


class ChordIndicatorLegendDialog(QDialog):
    """Non-modal popup displaying the chord-quality indicator legend."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Chord Indicator Legend")
        self.setModal(False)

        self.legendWidget = ChordLegendWidget(self)

        save_btn = QPushButton("Save image…", self)
        save_btn.clicked.connect(self._on_save_image)
        close_btn = QPushButton("Close", self)
        close_btn.clicked.connect(self.close)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        btn_row.addWidget(save_btn)
        btn_row.addWidget(close_btn)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 10)
        layout.setSpacing(8)
        layout.addWidget(self.legendWidget)
        layout.addLayout(btn_row)
        self.setFixedSize(self.sizeHint())

    def save_image(self, path: str) -> bool:
        return self.legendWidget.save_image(path)

    def _on_save_image(self):
        filt = "PNG Image (*.png);;SVG Vector (*.svg)" if _HAS_SVG else "PNG Image (*.png)"
        path, selected_filter = QFileDialog.getSaveFileName(
            self, "Save Legend Image", "chord-indicator-legend.png", filt
        )
        if not path:
            return
        if not Path(path).suffix:
            path += ".svg" if "SVG" in selected_filter else ".png"
        self.save_image(path)


class ChordIndicatorOverlay(QObject):
    """Manages chord-quality pills, voice-leading lines, and brightness gauge."""

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self._overlay_items = []
        self._text_originals = {}
        self._applied_tooltips = {}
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
        """Remove all indicator graphics and restore untouched chord text items."""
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
                    # Only restore tooltip if it still holds the indicator's enriched text;
                    # if GraphicsTextItemDropDown updated the tooltip to a newly picked chord,
                    # preserve the new chord's tooltip!
                    applied = self._applied_tooltips.get(text_item)
                    if applied is None or text_item.toolTip() == applied:
                        text_item.setToolTip(orig_tip)
                except RuntimeError:
                    pass
        self._text_originals = {}
        self._applied_tooltips = {}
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

        vl_map = {}
        if selected_entry is not None:
            for entry in analyzed:
                if entry["key"] == selected_entry["key"]:
                    vl_map[entry["key"]] = 0
                else:
                    vl_map[entry["key"]] = voice_leading_distance(
                        selected_entry["pcs"], entry["pcs"]
                    )

        if selected_entry is not None:
            self._draw_vl_lines(scene, selected_entry, analyzed, vl_map)

        for entry in analyzed:
            is_sel = selected_entry is not None and entry["key"] == selected_entry["key"]
            vl_dist = vl_map.get(entry["key"]) if selected_entry is not None else None
            self._draw_chord_pill(scene, entry, is_sel, vl_dist)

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

                for chord_idx, chord_item in enumerate(items[1:]):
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
                    # Key by (is_ref, slot, chord_idx) so selection follows a dropdown item
                    # even when the user switches to a different chord in its list.
                    entries.append({
                        "item": chord_item,
                        "is_ref": is_ref,
                        "slot": slot,
                        "chord_idx": chord_idx,
                        "root_pc": root_pc,
                        "note_text": note_text or fallback_root,
                        "plain_text": plain,
                        "resolved_tooltip": resolved,
                        "orig_tooltip": orig_tip,
                        "rect": rect,
                        "center": rect.center(),
                        "key": (is_ref, slot, chord_idx),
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

        base_path = QPainterPath()
        base_path.addRoundedRect(pill_rect, radius, radius)
        base_item = QGraphicsPathItem(base_path)
        base_item.setPen(QPen(Qt.PenStyle.NoPen))
        base_item.setBrush(QBrush(QColor(255, 255, 255, 240)))
        base_item.setZValue(9.0)
        scene.addItem(base_item)
        self._overlay_items.append(base_item)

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

        if vl_dist is not None and not selected:
            badge_text = str(vl_dist)
            bw = 13.0 if len(badge_text) == 1 else 17.0
            bh = 13.0
            bx = pill_rect.right() - bw * 0.45
            by = pill_rect.bottom() - bh * 0.45
            badge_rect = QRectF(bx, by, bw, bh)
            bp = QPainterPath()
            bp.addRoundedRect(badge_rect, bh / 2.0, bh / 2.0)
            badge_item = QGraphicsPathItem(bp)
            is_near = vl_dist <= _VL_MAX_DISTANCE
            if is_near:
                st = _vl_style(vl_dist)
                badge_item.setBrush(QBrush(st["badge_bg"]))
                badge_item.setPen(QPen(st["color"], 1.1))
            else:
                badge_item.setBrush(QBrush(QColor("white")))
                badge_item.setPen(QPen(QColor("#999999"), 0.9))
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
        lines.append("Right-click chord to toggle voice-leading lines (≤3 semitones)")
        enriched = "\n".join(lines)
        item.setToolTip(enriched)
        self._applied_tooltips[item] = enriched

    def _draw_vl_lines(self, scene, selected: dict, analyzed: list[dict], vl_map: dict):
        p0 = selected["center"]
        sel_rect = selected.get("pill_rect") or selected["rect"]
        rx = max(sel_rect.width() * 0.42, 8.0)
        ry = max(sel_rect.height() * 0.42, 6.0)

        neighbors = []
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
            ang = math.atan2(dy, dx)
            neighbors.append((ang, dist, d, entry))

        if not neighbors:
            return

        # Sort by angle and group rays within 28 degrees so nearby rays fan apart cleanly.
        neighbors.sort(key=lambda t: (t[0], t[1]))
        clusters: list[list] = []
        thresh = math.radians(28.0)
        for item in neighbors:
            if not clusters or (item[0] - clusters[-1][-1][0]) > thresh:
                clusters.append([item])
            else:
                clusters[-1].append(item)
        # Merge wrap-around cluster across -pi / +pi if needed
        if len(clusters) > 1 and (clusters[0][0][0] + 2 * math.pi - clusters[-1][-1][0]) <= thresh:
            clusters[0] = clusters.pop() + clusters[0]

        # Draw 3-semitone lines behind 2-semitone behind 1-semitone so closest stays sharpest.
        draw_specs = []
        for cluster in clusters:
            m = len(cluster)
            for rank, (ang, dist, d, entry) in enumerate(cluster):
                offset_idx = rank - (m - 1) / 2.0
                # Fan launch points along the selected pill edge perpendicular to ray direction
                ux, uy = math.cos(ang), math.sin(ang)
                nx, ny = -uy, ux
                launch_spread = offset_idx * 5.0
                start = QPointF(
                    p0.x() + ux * rx * 0.55 + nx * launch_spread,
                    p0.y() + uy * ry * 0.55 + ny * launch_spread,
                )
                end = entry["center"]

                # Distinct quadratic bend per neighbor in the angular cluster so rays don't stack
                if m == 1:
                    bend = min(18.0, dist * 0.06)
                else:
                    bend = offset_idx * max(26.0, min(48.0, dist * 0.14))
                    # Add slight distance-based stagger if offset_idx is 0 (middle of odd cluster)
                    if abs(offset_idx) < 1e-6:
                        bend = (10.0 if (rank % 2 == 0) else -10.0)

                mid = QPointF((start.x() + end.x()) / 2.0, (start.y() + end.y()) / 2.0)
                ctrl = QPointF(mid.x() + nx * bend, mid.y() + ny * bend)
                draw_specs.append((d, start, ctrl, end))

        draw_specs.sort(key=lambda s: -s[0])  # 3 first, then 2, then 1 on top
        for d, start, ctrl, end in draw_specs:
            st = _vl_style(d)
            path = QPainterPath(start)
            path.quadTo(ctrl, end)

            glow_item = QGraphicsPathItem(path)
            glow_pen = QPen(st["glow"], st["width"] + 4.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            glow_item.setPen(glow_pen)
            glow_item.setZValue(5.5 + (3 - d) * 0.2)
            scene.addItem(glow_item)
            self._overlay_items.append(glow_item)

            core_item = QGraphicsPathItem(path)
            core_item.setPen(_make_vl_pen(st, alpha=225))
            core_item.setZValue(6.5 + (3 - d) * 0.2)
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
        top_y = r.top() + r.height()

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
            for stop, col in _BRIGHTNESS_STOPS:
                grad.setColorAt(stop, col)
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

    def _hit_entry(self, pos: QPointF):
        for entry in self._entries:
            pr = entry.get("pill_rect") or entry.get("rect")
            if pr is not None and pr.contains(pos):
                return entry
        return None

    def eventFilter(self, obj, event):
        if not getattr(self.window, "showChordIndicator", False):
            return super().eventFilter(obj, event)

        etype = event.type()
        if etype == QEvent.Type.GraphicsSceneContextMenu:
            # Suppress any default context menu on right-click while indicator is active.
            event.accept()
            return True

        if etype == QEvent.Type.GraphicsSceneMousePress:
            btn = event.button()
            pos = event.scenePos()
            hit = self._hit_entry(pos)

            if btn == Qt.MouseButton.RightButton:
                if hit is not None:
                    if self._selected_key == hit["key"]:
                        self._selected_key = None
                    else:
                        self._selected_key = hit["key"]
                    self.refresh()
                    return True
                if self._selected_key is not None:
                    self._selected_key = None
                    self.refresh()
                    return True
                return True

            if btn == Qt.MouseButton.LeftButton:
                # Left-click NEVER selects a chord (leaves GraphicsTextItemDropDown untouched).
                if hit is None and self._selected_key is not None:
                    self._selected_key = None
                    self.refresh()
                return False

        return super().eventFilter(obj, event)
