"""MIDI settings and playback. Run with QT_QPA_PLATFORM=offscreen."""
import json
import os
import sys
import time
import types
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_argv = sys.argv
sys.argv = [sys.argv[0]]

# utils.py imports poetry at module level. That import is removed on
# fix/install-and-launcher; stub it here so these tests can import today.
if "poetry.console.commands" not in sys.modules:
    try:
        import poetry.console.commands  # noqa: F401
    except ModuleNotFoundError:
        _poetry = types.ModuleType("poetry")
        _console = types.ModuleType("poetry.console")
        _commands = types.ModuleType("poetry.console.commands")
        _commands.self = None
        _poetry.console = _console
        _console.commands = _commands
        sys.modules["poetry"] = _poetry
        sys.modules["poetry.console"] = _console
        sys.modules["poetry.console.commands"] = _commands

import rtmidi
import pytest
from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import (
    QApplication, QGraphicsScene, QMessageBox, QPushButton, QWidget,
)

import musicalclasses
from musicalclasses import MidiPattern, Scale
import scalesmithy
from scalesmithy import MidiSettingsDlg

sys.argv = _argv

DIATONIC = [[2, 2, 1, 2, 2, 2, 1], ["Ionian"]]
FIXTURE = Path(__file__).parent / "fixtures" / "midi_sequence_before.json"
PATTERNS = {
    "LINEAR_UP": MidiPattern.LINEAR_UP,
    "LINEAR_DOWN": MidiPattern.LINEAR_DOWN,
    "PATTERN_UP": MidiPattern.PATTERN_UP,
    "PATTERN_DOWN": MidiPattern.PATTERN_DOWN,
    "ARPEGGIO_UP": MidiPattern.ARPEGGIO_UP,
    "ARPEGGIO_DOWN": MidiPattern.ARPEGGIO_DOWN,
    "ALL": (
        MidiPattern.LINEAR_UP | MidiPattern.LINEAR_DOWN | MidiPattern.PATTERN_UP
        | MidiPattern.PATTERN_DOWN | MidiPattern.ARPEGGIO_UP | MidiPattern.ARPEGGIO_DOWN
    ),
}


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def scene(qapp):
    return QGraphicsScene()


@pytest.fixture
def boxes(monkeypatch):
    found = []

    def fake_exec(self, *args, **kwargs):
        found.append((self.windowTitle(), self.text()))
        return 0

    monkeypatch.setattr(QMessageBox, "exec", fake_exec)
    return found


class RecPort:
    def __init__(self, fail=False):
        self.fail = fail
        self.messages = []
        self.times = []
        self.closed = False

    def send(self, msg):
        if self.fail:
            raise OSError("port vanished")
        self.times.append(time.perf_counter())
        self.messages.append(_view(msg))

    def close(self):
        self.closed = True


def _view(msg):
    info = {"type": msg.type}
    for key in ("note", "velocity", "program", "channel", "time"):
        if hasattr(msg, key):
            try:
                info[key] = getattr(msg, key)
            except AttributeError:
                pass
    return info


@pytest.fixture
def midi_out(monkeypatch):
    ports = {}

    def open_output(name, *args, **kwargs):
        if name == "MISSING":
            raise OSError(f"unknown port {name!r}")
        port = RecPort(fail=(name == "VANISH"))
        ports[name] = port
        return port

    monkeypatch.setattr(musicalclasses.mido, "open_output", open_output)
    return ports


class Parent(QWidget):
    def __init__(self):
        super().__init__()
        self.midiPortName = "Port B"
        self.midiProgNum = 0
        self.midiNumOctaves = 1
        self.midiTempo = 120
        self.midiPattern = MidiPattern.LINEAR_UP

    def playSynth(self):
        pass


def _scale(scene, key="C"):
    scale = Scale("Diatonic", DIATONIC, scene)
    if key is not None:
        scale.key = key
    return scale


def _refresh_button(dlg):
    for button in dlg.findChildren(QPushButton):
        if button.text() == "Refesh Ports":
            return button
    raise AssertionError("refresh button missing")


def test_enumeration_failure_opens_dialog(qapp, monkeypatch):
    def raise_enum():
        raise rtmidi.SystemError(
            "MidiInAlsa::initialize: error creating ALSA sequencer client object."
        )

    monkeypatch.setattr(scalesmithy.mido, "get_output_names", raise_enum)
    parent = Parent()
    opened = {}

    def open_dlg():
        opened["dlg"] = MidiSettingsDlg(parent)

    button = QPushButton()
    button.clicked.connect(open_dlg)
    button.click()
    dlg = opened["dlg"]
    assert dlg.outputPortsbox.count() == 0
    assert parent.midiPortName == "Port B"
    assert "could not be listed" in dlg.portMessage.text()
    assert "sequencer" in dlg.portMessage.text()
    _refresh_button(dlg).click()
    assert dlg.outputPortsbox.count() == 0
    assert parent.midiPortName == "Port B"
    print("PROOF enumeration: dialog open, empty ports, saved name kept")


def test_real_alsa_enumeration_does_not_abort(qapp):
    parent = Parent()
    opened = {}
    button = QPushButton()
    button.clicked.connect(lambda: opened.setdefault("dlg", MidiSettingsDlg(parent)))
    button.click()
    dlg = opened["dlg"]
    assert dlg.outputPortsbox.count() == 0
    text = dlg.portMessage.text()
    assert "could not be listed" in text
    assert "ALSA" in text or "sequencer" in text
    print("PROOF real enumeration:", text.splitlines()[-1])


def test_refresh_keeps_saved_port(qapp, monkeypatch):
    monkeypatch.setattr(scalesmithy.mido, "get_output_names", lambda: ["Port A", "Port B", "Port C"])
    parent = Parent()
    dlg = MidiSettingsDlg(parent)
    assert dlg.outputPortsbox.currentText() == "Port B"
    seen = []
    dlg.outputPortsbox.currentTextChanged.connect(seen.append)
    _refresh_button(dlg).click()
    assert seen == []
    assert dlg.outputPortsbox.currentText() == "Port B"
    assert parent.midiPortName == "Port B"
    print("PROOF refresh: selection stayed Port B, currentTextChanged not emitted")


def test_refresh_does_not_replace_missing_saved_port(qapp, monkeypatch):
    names = {"ports": ["Port A", "Port B"]}

    def names_fn():
        return list(names["ports"])

    monkeypatch.setattr(scalesmithy.mido, "get_output_names", names_fn)
    parent = Parent()
    dlg = MidiSettingsDlg(parent)
    names["ports"] = ["Port A"]
    dlg.refeshPorts()
    assert parent.midiPortName == "Port B"
    assert dlg.outputPortsbox.currentText() == ""
    assert "not available" in dlg.portMessage.text()


def test_empty_tempo_does_not_abort(qapp, monkeypatch):
    monkeypatch.setattr(scalesmithy.mido, "get_output_names", lambda: ["Port A"])
    parent = Parent()
    parent.midiTempo = 0
    dlg = MidiSettingsDlg(parent)
    assert dlg.tempoBox.minimum() == 1
    assert dlg.tempoBox.value() >= 1
    assert parent.midiTempo >= 1
    dlg.tempoBox.lineEdit().setText("")
    dlg.tempoBox.interpretText()
    qapp.processEvents()
    assert parent.midiTempo >= 1

    button = QPushButton()
    button.clicked.connect(lambda: dlg.newTempo(""))
    button.click()
    button2 = QPushButton()
    button2.clicked.connect(lambda: dlg.newTempo(0))
    button2.click()
    assert parent.midiTempo >= 1
    print("PROOF tempo: empty and 0 rejected, value", parent.midiTempo)


def test_pattern_none_is_zero_and_not_ored_in(qapp, monkeypatch):
    monkeypatch.setattr(scalesmithy.mido, "get_output_names", lambda: ["Port A"])
    assert MidiPattern.NONE.value == 0
    assert (MidiPattern.NONE | MidiPattern.LINEAR_UP) == MidiPattern.LINEAR_UP
    assert (MidiPattern.NONE | MidiPattern.LINEAR_UP).value == 2
    parent = Parent()
    parent.midiPattern = MidiPattern.NONE
    dlg = MidiSettingsDlg(parent)
    dlg.linUpChkbox.setChecked(True)
    assert parent.midiPattern == MidiPattern.LINEAR_UP
    assert parent.midiPattern.value == 2
    dlg.linUpChkbox.setChecked(False)
    assert parent.midiPattern == MidiPattern.LINEAR_UP
    print("PROOF pattern: linear up value", parent.midiPattern.value)


def test_default_key_sentinel_plays_without_keyerror(qapp, scene, boxes, midi_out):
    source = Path(scalesmithy.__file__).read_text()
    assert '_qsetting(self.settings, "CurrentKey", "None")' in source
    for label in ("none", "None"):
        boxes.clear()
        midi_out.clear()
        scale = _scale(scene, key=label)
        assert scale.key is None
        scale.playScale("OUT", 0, 120, 1, MidiPattern.LINEAR_UP)
        assert boxes == [("MIDI Play ERROR", "You must select a key note for the scale root first")]
        assert midi_out["OUT"].closed
        assert midi_out["OUT"].messages == []
    print("PROOF default key: none/None ask for a key, port closed, no KeyError")


def test_port_closed_on_error_paths(qapp, scene, boxes, midi_out):
    scale = _scale(scene, "C")
    scale.playScale("MISSING", 0, 120, 1, MidiPattern.LINEAR_UP)
    assert boxes[-1][0] == "MIDI Port ERROR"
    assert "unknown port" in boxes[-1][1]
    assert "MISSING" not in midi_out

    boxes.clear()
    scale.playScale("OUT", 0, 0, 1, MidiPattern.LINEAR_UP)
    assert boxes[-1][0] == "MIDI Tempo ERROR"
    assert midi_out["OUT"].closed
    assert midi_out["OUT"].messages == []

    boxes.clear()
    scale.playScale("OUT", 0, "", 1, MidiPattern.LINEAR_UP)
    assert boxes[-1][0] == "MIDI Tempo ERROR"
    assert midi_out["OUT"].closed

    boxes.clear()
    scale._key = None
    scale.playScale("OUT", 0, 120, 1, MidiPattern.LINEAR_UP)
    assert boxes[-1][0] == "MIDI Play ERROR"
    assert midi_out["OUT"].closed
    assert midi_out["OUT"].messages == []

    boxes.clear()
    scale.key = "C"
    scale.playScale("VANISH", 0, 120, 1, MidiPattern.LINEAR_UP)
    player = scale._midiAlerts.latest
    assert player.wait(2000)
    assert boxes == []
    qapp.processEvents()
    assert midi_out["VANISH"].closed
    assert boxes[-1][0] == "MIDI Port ERROR"
    assert "disconnected" in boxes[-1][1]

    boxes.clear()
    scale._key = "nope"
    scale.playScale("OUT", 0, 120, 1, MidiPattern.LINEAR_UP)
    player = scale._midiAlerts.latest
    assert player.wait(2000)
    qapp.processEvents()
    assert midi_out["OUT"].closed
    assert boxes[-1][0] == "MIDI Play ERROR"
    print("PROOF ports closed on missing, tempo 0, no key, vanished send, bad key")


def test_note_sequence_matches_blocking_playback(qapp, scene, boxes, midi_out, monkeypatch):
    sleeps = []

    def fake_sleep(duration):
        sleeps.append(duration)

    monkeypatch.setattr(musicalclasses.time, "sleep", fake_sleep)
    expected = json.loads(FIXTURE.read_text())
    for name, pattern in PATTERNS.items():
        sleeps.clear()
        midi_out.clear()
        scale = _scale(scene, "C")
        scale.playScale("SEQ", 3, 120, 1, pattern)
        player = scale._midiAlerts.latest
        assert player.wait(2000)
        port = midi_out["SEQ"]
        assert port.closed
        assert port.messages == expected[name]["messages"]
        assert sleeps == expected[name]["sleeps"]
        assert expected[name]["error"] is None
    print("PROOF sequence: all patterns match the pre-fix capture")


def test_playback_lets_gui_timer_run(qapp, scene, boxes, midi_out):
    scale = _scale(scene, "C")
    ticks = []
    timer = QTimer()
    timer.timeout.connect(lambda: ticks.append(time.perf_counter()))
    timer.start(50)
    t0 = time.perf_counter()
    scale.playScale("OUT", 0, 400, 1, MidiPattern.LINEAR_UP)
    returned = time.perf_counter() - t0
    port = midi_out["OUT"]
    assert returned < 0.3
    deadline = time.perf_counter() + 3
    while not port.closed and time.perf_counter() < deadline:
        qapp.processEvents()
        time.sleep(0.01)
    timer.stop()
    qapp.processEvents()
    assert port.closed
    assert len(ticks) >= 3
    ons = [t for t, msg in zip(port.times, port.messages) if msg["type"] == "note_on"]
    deltas = [b - a for a, b in zip(ons, ons[1:])]
    assert len(ons) == 8
    assert deltas
    assert all(abs(d - 0.15) < 0.05 for d in deltas)
    print(
        f"PROOF timer: ticks={len(ticks)} return_s={returned:.3f} "
        f"onset_deltas={[round(d, 4) for d in deltas]}"
    )


def test_excepthook_catches_slot_exception(qapp, monkeypatch, caplog):
    import logging
    previous = sys.excepthook
    shown = []

    def critical(parent, title, text, *args, **kwargs):
        shown.append((title, text))
        return QMessageBox.StandardButton.Ok

    monkeypatch.setattr(QMessageBox, "critical", critical)
    scalesmithy.install_excepthook()
    try:
        button = QPushButton()

        def boom():
            raise RuntimeError("injected slot failure")

        button.clicked.connect(boom)
        with caplog.at_level(logging.ERROR):
            button.click()
    finally:
        sys.excepthook = previous
    assert shown == [("Unexpected error", "RuntimeError: injected slot failure")]
    assert "injected slot failure" in caplog.text
    assert "Traceback" in caplog.text
    print("PROOF excepthook: dialog shown, traceback logged, process alive")
