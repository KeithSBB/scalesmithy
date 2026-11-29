"""Offscreen sweep of the scale-family draw path.

Selecting a family calls Scale.drawScale. With chord level All, a degree whose
pitch set matches nothing in the chord catalog used to hand an empty popup list
to the dropdown and raise IndexError.
"""
import importlib
import json
import os
import sys
import types
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

# utils.py imports poetry.console.commands.self and does not use it.
# Stub that module when Poetry is not installed so this sweep can import.
try:
    importlib.import_module("poetry.console.commands.self")
except ModuleNotFoundError:
    def _stub(name):
        module = types.ModuleType(name)
        sys.modules[name] = module
        return module

    _poetry = _stub("poetry")
    _console = _stub("poetry.console")
    _commands = _stub("poetry.console.commands")
    _self_cmd = _stub("poetry.console.commands.self")
    _poetry.console = _console
    _console.commands = _commands
    _commands.self = _self_cmd

from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QPen
from PyQt6.QtWidgets import QApplication, QGraphicsScene

from musicalclasses import ChordLevel, ChordSymbol, Chorder, Scale
from utils import GraphicsTextItemDropDown

REPO = Path(__file__).resolve().parents[1]
SAVED_SCALES = REPO / "scalesmithy_data" / "SavedScales"
# Reported crash was the last family-menu entry, the 8-note scale. Draw those first.
EIGHT_NOTE_FIRST = ("Diminished", "Eight step scale", "UAP")


def _families():
    families = {}
    for path in sorted(SAVED_SCALES.glob("*.json")):
        with path.open() as handle:
            loaded = json.load(handle)
        for name, spec in loaded.items():
            if name in families and families[name] != spec:
                raise AssertionError(f"{name} differs between SavedScales files")
            families[name] = spec
    ordered = [name for name in EIGHT_NOTE_FIRST if name in families]
    ordered += [name for name in families if name not in ordered]
    return ordered, families


def _degrees_with_chords(scale, chorder):
    count = 0
    for deg, semi in enumerate(scale.noteSemitonePositions):
        if semi >= 12:
            continue
        rel = scale.getModeDegRelPositions(scale.modeIndx, deg + 1)
        names, _hover = chorder.getChordNames(scale.notes[deg], rel)
        if len(names) > 1:
            count += 1
    return count


def test_family_menu_draw_sweep():
    """Every SavedScales family, mode, key, chord level, and symbol draws."""
    app = QApplication.instance() or QApplication([])
    assert app is not None
    scene = QGraphicsScene()
    pen = QPen(Qt.GlobalColor.black)
    center = QPointF(0, 20)
    names, families = _families()
    assert "Eight step scale" in names
    assert len(families["Eight step scale"][0]) == 8

    crashes = []
    mismatches = []
    draws = 0
    for name in names:
        spec = families[name]
        for symbol in ChordSymbol:
            chorder = Chorder(scene, symbol, ChordLevel.OFF)
            for mode in spec[1]:
                for key in Scale.allKeys:
                    scale = Scale(name, spec, scene)
                    scale.mode = mode
                    scale.key = key
                    for level in ChordLevel:
                        chorder.chordLevel = level
                        draws += 1
                        label = f"{name} | {mode} | {key} | {level.name} | {symbol.name}"
                        try:
                            scale.drawScale(center, 300, 180.0, pen, level, chorder)
                        except Exception as exc:
                            crashes.append(f"{label} | {type(exc).__name__}: {exc}")
                        else:
                            dropdowns = sum(
                                isinstance(item, GraphicsTextItemDropDown)
                                for item in scale.graphicItems
                            )
                            if level == ChordLevel.ALL:
                                expected = _degrees_with_chords(scale, chorder)
                            else:
                                expected = 0
                            if dropdowns != expected:
                                mismatches.append(
                                    f"{label} | dropdowns={dropdowns} expected={expected}"
                                )
                        finally:
                            scale.deleteGraphicItems()
                            scene.clear()

    assert draws > 0
    assert not crashes, "drawScale crashed:\n" + "\n".join(crashes)
    assert not mismatches, "dropdown count mismatch:\n" + "\n".join(mismatches)
