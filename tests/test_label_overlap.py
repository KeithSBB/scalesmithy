"""Overlap check for the Double Harmonic Major / Lydian #2 #6 / F# repro."""
from PyQt6.QtWidgets import QGraphicsEllipseItem, QGraphicsTextItem

from musicalclasses import ChordLevel, Scale
from scalesmithy import RootPosition
from test_find_scale import qapp, window  # noqa: F401
from utils import text_scene_rect


def _setup_repro(window, with_ref=False):
    window.rootPos = RootPosition.R12
    window.angOffset = float(RootPosition.R12.value)
    name = "Double Harmonic Major"
    window.primaryScale.deleteGraphicItems()
    window.primaryScale = Scale(name, window.scales[name], window.scene)
    window.primaryScale.mode = "Lydian #2 #6"
    window.primaryScale.key = "F#"
    window.chordNameLevel = ChordLevel.ADV_ACCORD
    window.chorder.level = ChordLevel.ADV_ACCORD
    window.drawChromCircle(centerPt=window.scaleCenterPt)
    window.clearRef()
    window.drawScale()
    window.drawTitle()
    if with_ref:
        window.setRef()


def _overlaps(window):
    texts = [i for i in window.scene.items()
             if isinstance(i, QGraphicsTextItem) and i.isVisible()]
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


def test_repro_labels_do_not_overlap(window):
    _setup_repro(window, with_ref=False)
    assert _overlaps(window) == 0
    _setup_repro(window, with_ref=True)
    assert _overlaps(window) == 0
