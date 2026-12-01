"""Offscreen proof for Edit -> Find Scale.

Drives FindScaleDlg and MainWindow.findScale with QT_QPA_PLATFORM=offscreen.
The scale table spells Phrygian as 'Phrygain'; assertions use that stored name.
"""

import os
import sys
import tempfile
import types

import pytest

os.environ["QT_QPA_PLATFORM"] = "offscreen"
_HOME = tempfile.mkdtemp(prefix="scalesmithy-find-scale-")
os.environ["HOME"] = _HOME
os.environ["XDG_CONFIG_HOME"] = os.path.join(_HOME, ".config")

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(REPO)
if REPO not in sys.path:
    sys.path.insert(0, REPO)

_SAVED_ARGV = sys.argv[:]
sys.argv = ["scalesmithy"]

# utils.py imports `self` from poetry.console.commands. Stub it so this
# harness can load the app without editing that module.
try:
    from poetry.console.commands import self as _poetry_self  # noqa: F401
except Exception:
    _poetry = types.ModuleType("poetry")
    _console = types.ModuleType("poetry.console")
    _commands = types.ModuleType("poetry.console.commands")
    _commands.self = None
    _poetry.console = _console
    _console.commands = _commands
    sys.modules["poetry"] = _poetry
    sys.modules["poetry.console"] = _console
    sys.modules["poetry.console.commands"] = _commands

from PyQt6.QtCore import QPoint, QSettings, QSize, QTimer
from PyQt6.QtWidgets import QApplication

from musicalclasses import ChordSymbol, Scale, flat, sharp
import scalesmithy

sys.argv = _SAVED_ARGV


def enharmonic(sharp_letter, flat_letter):
    return sharp_letter + sharp + "/" + flat_letter + flat


C_SHARP = enharmonic("C", "D")
D_SHARP = enharmonic("D", "E")
F_SHARP = enharmonic("F", "G")
G_SHARP = enharmonic("G", "A")
A_SHARP = enharmonic("A", "B")

IONIAN = [0, 2, 4, 5, 7, 9, 11, 12]

# text, family, mode, plain key typed by the user, stored key, notes, positions
CASES = [
    ("D E F G A B C", "Diatonic", "Dorian", "D", "D",
     ["D", "E", "F", "G", "A", "B", "C"],
     [0, 2, 3, 5, 7, 9, 10, 12]),
    ("E F G A B C D", "Diatonic", "Phrygain", "E", "E",
     ["E", "F", "G", "A", "B", "C", "D"],
     [0, 1, 3, 5, 7, 8, 10, 12]),
    ("G A B C D E F", "Diatonic", "Mixolydian", "G", "G",
     ["G", "A", "B", "C", "D", "E", "F"],
     [0, 2, 4, 5, 7, 9, 10, 12]),
    ("A B C D E F G", "Diatonic", "Aeolian - Natural Minor", "A", "A",
     ["A", "B", "C", "D", "E", "F", "G"],
     [0, 2, 3, 5, 7, 8, 10, 12]),
    ("C D E F# G# A#", "Whole Tone", "Whole Tone", "C", "C",
     ["C", "D", "E", F_SHARP, G_SHARP, A_SHARP],
     [0, 2, 4, 6, 8, 10, 12]),
    ("Db Eb F Gb Ab Bb C", "Diatonic", "Ionian - Major", "Db", C_SHARP,
     [C_SHARP, D_SHARP, "F", F_SHARP, G_SHARP, A_SHARP, "C"],
     IONIAN),
    ("F# G# A# B C# D# F", "Diatonic", "Ionian - Major", "F#", F_SHARP,
     [F_SHARP, G_SHARP, A_SHARP, "B", C_SHARP, D_SHARP, "F"],
     IONIAN),
    ("D, E, F, G, A, B, C", "Diatonic", "Dorian", "D", "D",
     ["D", "E", "F", "G", "A", "B", "C"],
     [0, 2, 3, 5, 7, 9, 10, 12]),
    ("D,E,F,G,A,B,C", "Diatonic", "Dorian", "D", "D",
     ["D", "E", "F", "G", "A", "B", "C"],
     [0, 2, 3, 5, 7, 9, 10, 12]),
    ("C, D, E, F, G, A, B", "Diatonic", "Ionian - Major", "C", "C",
     ["C", "D", "E", "F", "G", "A", "B"],
     IONIAN),
]


def _find_dialog():
    for widget in QApplication.topLevelWidgets():
        if isinstance(widget, scalesmithy.FindScaleDlg) and widget.isVisible():
            return widget
    return None


def drive_find_scale(window, interact):
    """Open Find Scale and run interact(dialog) inside its modal loop."""
    state = {"error": None, "done": False}

    def kick():
        dlg = _find_dialog()
        if dlg is None:
            state["error"] = AssertionError("Find Scale dialog was not shown")
            return
        try:
            interact(dlg)
        except Exception as exc:
            state["error"] = exc
        if dlg.isVisible():
            dlg.reject()

    def abort():
        if state["done"]:
            return
        dlg = _find_dialog()
        if dlg is not None and dlg.isVisible():
            if state["error"] is None:
                state["error"] = TimeoutError("Find Scale dialog stayed open")
            dlg.reject()

    QTimer.singleShot(0, kick)
    QTimer.singleShot(3000, abort)
    window.findScale()
    state["done"] = True
    if state["error"] is not None:
        raise state["error"]


def apply_notes(window, text, family, mode, plain_key):
    def interact(dlg):
        assert dlg.setScaleBtn.isEnabled() is False
        dlg.noteEditBox.setText(text)
        assert dlg.found is False
        assert dlg.setScaleBtn.isEnabled() is False
        dlg.findBtn.click()
        assert dlg.found, f"{text!r} -> {dlg.scaleFamlabel.text()} / {dlg.modelabel.text()}"
        assert dlg.scalefamily == family
        assert dlg.mode == mode
        assert dlg.key == plain_key
        assert dlg.modelabel.text() == mode
        assert dlg.setScaleBtn.isEnabled() is True
        dlg.setScaleBtn.click()

    drive_find_scale(window, interact)


def checked_modes(window):
    return [action.text() for action in window.mode_menu.actions() if action.isChecked()]


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    settings = QSettings("santabayanian", "ScaleSmithy")
    settings.beginGroup("MainWindow")
    settings.setValue("pos", QPoint(200, 200))
    settings.setValue("size", QSize(850, 1100))
    settings.setValue("showStradella", "true")
    settings.endGroup()
    settings.beginGroup("chords")
    settings.setValue("chordsymbology", ChordSymbol.COMMON)
    settings.endGroup()
    settings.sync()
    return app


@pytest.fixture()
def window(qapp):
    win = scalesmithy.MainWindow(scalesmithy.args)
    # Don't let closeEvent rewrite the shared test settings.
    win.closeEvent = lambda event: event.accept()
    # Tests assert positions immediately, so don't defer layout to a timer.
    win._defer_layout = False
    win.flushLabelLayout()
    yield win
    win.close()


@pytest.mark.parametrize(
        "plain,stored",
        [
            ("C#", C_SHARP), ("Db", C_SHARP),
            ("D#", D_SHARP), ("Eb", D_SHARP),
            ("F#", F_SHARP), ("Gb", F_SHARP),
            ("G#", G_SHARP), ("Ab", G_SHARP),
            ("A#", A_SHARP), ("Bb", A_SHARP),
            ("C", "C"), ("D", "D"), ("E", "E"), ("F", "F"),
            ("G", "G"), ("A", "A"), ("B", "B"),
            ("none", "none"),
            (F_SHARP, F_SHARP),
        ],
)
def test_canonical_key_maps_plain_names(plain, stored):
    assert Scale.canonicalKey(plain) == stored


def test_window_opens_on_ionian(window):
    assert window.primaryScale.mode == "Ionian - Major"
    assert window.primaryScale.modeIndx == 0
    assert window.modeGI.toPlainText() == "Ionian - Major"
    assert checked_modes(window) == ["Ionian - Major"]


@pytest.mark.parametrize("case", CASES, ids=[case[0] for case in CASES])
def test_find_scale_applies_found_mode_and_key(window, case):
    text, family, mode, plain_key, stored_key, notes, positions = case
    apply_notes(window, text, family, mode, plain_key)

    scale = window.primaryScale
    assert scale.name == family
    assert scale.mode == mode
    assert scale.modeIndx == scale.modes.index(mode)
    assert scale.key == stored_key
    assert scale.notes == notes
    assert scale.noteSemitonePositions == positions
    assert window.currentMode == mode
    assert window.modeGI.toPlainText() == mode
    assert window.scaleFamilyGI.toPlainText() == family
    assert checked_modes(window) == [mode]


def test_editing_notes_disables_set_until_find(window):
    def interact(dlg):
        dlg.noteEditBox.setText("D E F G A B C")
        dlg.findBtn.click()
        assert dlg.found is True
        assert dlg.setScaleBtn.isEnabled() is True
        dlg.noteEditBox.setText("D E F G A B")
        assert dlg.found is False
        assert dlg.setScaleBtn.isEnabled() is False
        dlg.noteEditBox.setText("D E F G A B C")
        dlg.findBtn.click()
        dlg.setScaleBtn.click()

    drive_find_scale(window, interact)
    assert window.primaryScale.mode == "Dorian"
    assert window.primaryScale.notes == ["D", "E", "F", "G", "A", "B", "C"]


def test_set_before_find_leaves_scene_and_scale(window):
    window.primaryScale.mode = "Lydian"
    window.primaryScale.key = "G"
    window.drawScale()
    window.drawTitle()
    scale = window.primaryScale
    title = window.modeGI
    graphics = list(scale.graphicItems)
    scene_count = len(window.scene.items())
    notes = list(scale.notes)

    def interact(dlg):
        assert dlg.setScaleBtn.isEnabled() is False
        assert dlg.found is False
        dlg.setScaleBtn.click()
        assert dlg.isVisible()
        assert dlg.found is False
        dlg.accept()

    drive_find_scale(window, interact)

    assert window.primaryScale is scale
    assert window.primaryScale.mode == "Lydian"
    assert window.primaryScale.key == "G"
    assert window.primaryScale.notes == notes
    assert window.modeGI is title
    assert title.toPlainText() == "Lydian"
    assert list(window.primaryScale.graphicItems) == graphics
    assert len(window.scene.items()) == scene_count


def test_unmatched_notes_do_not_clear_scene(window):
    scale = window.primaryScale
    scene_count = len(window.scene.items())

    def interact(dlg):
        dlg.noteEditBox.setText("C D E")
        dlg.findBtn.click()
        assert dlg.found is False
        assert dlg.modelabel.text() == "Not Found"
        assert dlg.setScaleBtn.isEnabled() is False
        dlg.setScaleBtn.click()
        assert dlg.isVisible()
        dlg.accept()

    drive_find_scale(window, interact)
    assert window.primaryScale is scale
    assert window.primaryScale.mode == "Ionian - Major"
    assert len(window.scene.items()) == scene_count


def test_db_and_trailing_comma_do_not_raise(window):
    def interact(dlg):
        dlg.noteEditBox.setText("Db")
        dlg.findBtn.click()
        assert dlg.key == "Db"
        assert dlg.found is False
        assert dlg.setScaleBtn.isEnabled() is False

        dlg.noteEditBox.setText("C,")
        dlg.findBtn.click()
        assert dlg.key == "C"
        assert dlg.found is False
        assert dlg.setScaleBtn.isEnabled() is False

        dlg.noteEditBox.setText("   ")
        dlg.findBtn.click()
        assert dlg.found is False
        assert dlg.key == ""
        assert dlg.setScaleBtn.isEnabled() is False
        dlg.reject()

    drive_find_scale(window, interact)
    assert window.primaryScale.mode == "Ionian - Major"


def test_mode_menu_still_changes_mode(window):
    apply_notes(window, "D E F G A B C", "Diatonic", "Dorian", "D")
    assert checked_modes(window) == ["Dorian"]
    ionian = next(action for action in window.mode_menu.actions()
                  if action.text() == "Ionian - Major")
    ionian.trigger()
    assert window.primaryScale.mode == "Ionian - Major"
    assert window.primaryScale.key == "D"
    assert window.primaryScale.notes[2] == F_SHARP
    assert checked_modes(window) == ["Ionian - Major"]
    assert window.modeGI.toPlainText() == "Ionian - Major"
