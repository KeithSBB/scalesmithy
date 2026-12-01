"""Overlap and Letter-layout checks for the Double Harmonic Major repros."""
import math

from PyQt6.QtCore import QRectF
from PyQt6.QtWidgets import QApplication, QGraphicsEllipseItem, QGraphicsTextItem

from musicalclasses import ChordLevel, Scale
from test_find_scale import qapp, window  # noqa: F401
from utils import NOTE_NAME_COLOR, text_scene_rect


def _setup_repro(window, with_ref=False, key="F#"):
    # Match the official repro: no Stradella bass overlay.
    window.showStradella = False
    name = "Double Harmonic Major"
    window.primaryScale.deleteGraphicItems()
    window.primaryScale = Scale(name, window.scales[name], window.scene)
    window.primaryScale.mode = "Lydian #2 #6"
    window.primaryScale.key = key
    window.chordNameLevel = ChordLevel.ADV_ACCORD
    window.chorder.level = ChordLevel.ADV_ACCORD
    window.drawChromCircle(centerPt=window.scaleCenterPt)
    window.clearRef()
    window.drawScale()
    window.drawTitle()
    if with_ref:
        window.setRef()


def _visible_texts(window):
    return [i for i in window.scene.items()
            if isinstance(i, QGraphicsTextItem) and i.isVisible()]


def _overlaps(window):
    texts = _visible_texts(window)
    count = 0
    for i, a in enumerate(texts):
        ra = text_scene_rect(a, pad=0)
        for b in texts[i + 1:]:
            if ra.intersects(text_scene_rect(b, pad=0)):
                count += 1
        for node in window.scene.items():
            if not isinstance(node, QGraphicsEllipseItem) or not node.isVisible():
                continue
            br = node.boundingRect()
            if max(br.width(), br.height()) <= 24 and a.collidesWithItem(node):
                count += 1
    return count


def _is_note(item):
    return item.defaultTextColor() == NOTE_NAME_COLOR


def _table_union(window):
    union = QRectF()
    for item in getattr(window, "titleItems", []) or []:
        if isinstance(item, QGraphicsTextItem) and item.isVisible():
            r = text_scene_rect(item, pad=0)
            union = r if union.isNull() else union.united(r)
    return union


def test_repro_labels_do_not_overlap(window):
    _setup_repro(window, with_ref=False, key="F#")
    assert _overlaps(window) == 0
    _setup_repro(window, with_ref=True, key="F#")
    assert _overlaps(window) == 0


def test_keith_key_a_ref_fits_letter_layout(window):
    """Key A + same-scale ref: the case from Keith's 850x1000 screenshot."""
    _setup_repro(window, with_ref=True, key="A")
    assert _overlaps(window) == 0

    scene_rect = window.scene.sceneRect()
    # US Letter portrait aspect (8.5 x 11), within 1%.
    assert abs((scene_rect.width() / scene_rect.height()) - (8.5 / 11.0)) < 0.01

    for item in _visible_texts(window):
        unshrunk = QGraphicsTextItem.boundingRect(item)
        # A shrunk boundingRect clips glyph tops (Family/Mode, notes, etc.).
        assert item.boundingRect().adjusted(-0.5, -0.5, 0.5, 0.5).contains(unshrunk)
        assert scene_rect.contains(text_scene_rect(item, pad=0))

    table = _table_union(window)
    assert not table.isNull()
    assert scene_rect.contains(table)

    center = window.scaleCenterPt
    notes = [it for it in _visible_texts(window) if _is_note(it)]
    assert notes
    radii = []
    for item in notes:
        rect = text_scene_rect(item, pad=0)
        assert not rect.intersects(table.adjusted(-8, -8, 8, 8))
        c = item.centerPos() if hasattr(item, "centerPos") else rect.center()
        radii.append(math.hypot(c.x() - center.x(), c.y() - center.y()))
        # Stay outside the chromatic circle, not out in the margins.
        # Two-line interval names (Perfect 4th/5th) sit a little farther out
        # than a single-line name, so the ring is compact, not identical.
        assert 300 + 8 <= radii[-1] <= 300 + 120
    assert max(radii) - min(radii) < 55

    ref_rs = 200.0
    for group in getattr(window.primaryScale, "labelGroups", []) or []:
        for item in (group.get("items") or [])[1:]:
            if not item.isVisible():
                continue
            c = item.centerPos() if hasattr(item, "centerPos") else text_scene_rect(item, pad=0).center()
            r = math.hypot(c.x() - center.x(), c.y() - center.y())
            assert r >= ref_rs, f"primary {item.toPlainText()!r} inside ref at r={r:.1f}"

    # A slightly short Letter-like window must still show the table, not clip it.
    window.resize(850, 1000)
    window.show()
    QApplication.processEvents()
    visible = window.view.mapToScene(window.view.viewport().rect()).boundingRect()
    assert visible.contains(table)
