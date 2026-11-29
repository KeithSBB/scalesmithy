"""Chord picker is transient for the main window and created on click.

Draw time must not create a ChordDig top-level. A left click opens one dialog
parented to the main window, raised and active, and choosing a row updates the
chord label. Closing it without a choice leaves the label alone.

Run offscreen:
  QT_QPA_PLATFORM=offscreen python3 tests/test_chord_popup_stacking.py

Run on the X display of a window manager (xfwm4/openbox) started under Xvfb:
  QT_QPA_PLATFORM=xcb DISPLAY=:99 python3 tests/test_chord_popup_stacking.py
"""
import importlib
import json
import os
import subprocess
import sys
import types
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

try:
    importlib.import_module("poetry.console.commands.self")
except ModuleNotFoundError:
    def _stub(name):
        module = types.ModuleType(name)
        sys.modules[name] = module
        return module

    poetry = _stub("poetry")
    console = _stub("poetry.console")
    commands = _stub("poetry.console.commands")
    self_cmd = _stub("poetry.console.commands.self")
    poetry.console = console
    console.commands = commands
    commands.self = self_cmd

from PyQt6.QtCore import QT_VERSION_STR, PYQT_VERSION_STR, QPointF, Qt, QTimer
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QGraphicsScene, QGraphicsView, QMainWindow

from utils import ChordDig, GraphicsTextItemDropDown, drawText


CHORDS = [
    ["C", "C major triad"],
    ["Cmaj7", "C major seventh"],
    ["Cmin", "C minor triad"],
]
SELECT_ROW = 1


class LayoutStub:
    def __init__(self):
        self.calls = 0

    def layoutGrphTxtItems(self):
        self.calls += 1


def _chord_dialogs(app):
    return [widget for widget in app.allWidgets() if isinstance(widget, ChordDig)]


def _xprop(args):
    return subprocess.check_output(["xprop", *args], text=True, stderr=subprocess.STDOUT).strip()


def _stacking_ids():
    raw = _xprop(["-root", "_NET_CLIENT_LIST_STACKING"])
    ids = []
    if "window id #" in raw:
        tail = raw.split("window id #", 1)[1]
        for part in tail.replace(",", " ").split():
            if part.startswith("0x"):
                ids.append(int(part, 16))
    return raw, ids


def _active_xid():
    raw = _xprop(["-root", "_NET_ACTIVE_WINDOW"])
    xid = None
    if "window id #" in raw:
        token = raw.split("window id #", 1)[1].strip().split()[0].strip(",")
        if token.startswith("0x"):
            xid = int(token, 16)
    return raw, xid


def _open_picker(app, window, view, item, choose_row):
    """Click a dropdown and return the dialog snapshot taken while it is up."""
    view.centerOn(item)
    QTest.qWait(30)
    view_pos = view.mapFromScene(item.sceneBoundingRect().center())
    hit = view.itemAt(view_pos)
    assert hit is item, f"click missed the chord symbol, hit {hit!r} at {view_pos}"

    snapshot = {}
    errors = []

    def inspect():
        try:
            dialogs = [dialog for dialog in _chord_dialogs(app) if dialog.isVisible()]
            assert len(dialogs) == 1, f"expected one chord dialog, saw {len(dialogs)}"
            dialog = dialogs[0]
            handle = dialog.windowHandle()
            transient = handle.transientParent() if handle is not None else None
            parent = dialog.parentWidget()
            active = app.activeWindow()
            snapshot.update(
                {
                    "title": dialog.windowTitle(),
                    "parentIsMain": parent is window,
                    "transientIsMain": transient is not None and transient is window.windowHandle(),
                    "transientTitle": transient.title() if transient is not None else None,
                    "activeIsDialog": active is dialog,
                    "activeTitle": active.windowTitle() if active is not None else None,
                    "modality": dialog.windowModality().name,
                    "dialogWinId": int(dialog.winId()),
                    "mainWinId": int(window.winId()),
                }
            )
            assert parent is window, "chord dialog parent is not the main window"
            assert dialog.isWindow()
            assert dialog.windowTitle() == "Chords"
            assert transient is window.windowHandle(), "transientParent is not the main window"
            # Headless Weston never reports keyboard activation for any surface, including
            # the main window. X11 and offscreen do, and there the dialog must be active.
            if app.platformName() == "wayland" and active is None:
                snapshot["activationUnsupported"] = True
            else:
                assert active is dialog, f"active window is {snapshot['activeTitle']!r}, not the chord dialog"
            assert dialog.windowModality().name == "ApplicationModal"

            if app.platformName() == "xcb":
                dialog_id = int(dialog.winId())
                main_id = int(window.winId())
                transient_raw = _xprop(["-id", str(dialog_id), "WM_TRANSIENT_FOR"])
                snapshot["xTransientFor"] = transient_raw
                assert f"{main_id:#x}" in transient_raw, transient_raw
                try:
                    stacking_raw, stacking_ids = _stacking_ids()
                    active_raw, active_xid = _active_xid()
                except subprocess.CalledProcessError as exc:
                    stacking_raw, stacking_ids = str(exc), []
                    active_raw, active_xid = str(exc), None
                managed = dialog_id in stacking_ids and main_id in stacking_ids
                above = stacking_ids.index(dialog_id) > stacking_ids.index(main_id) if managed else None
                snapshot.update(
                    {
                        "stackingRaw": stacking_raw,
                        "stackingIds": stacking_ids,
                        "dialogAboveMain": above,
                        "activeRaw": active_raw,
                        "activeXid": active_xid,
                    }
                )
                # Bare Xvfb has no EWMH window manager. Stacking is checked when one is running.
                if managed:
                    assert above, f"dialog is not above the main window: {stacking_raw}"
                    assert active_xid == dialog_id, active_raw
                    subprocess.run(
                        ["xdotool", "windowraise", str(main_id)],
                        check=False,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                    QTest.qWait(150)
                    _, raised_ids = _stacking_ids()
                    _, raised_active = _active_xid()
                    still_above = (
                        dialog_id in raised_ids
                        and main_id in raised_ids
                        and raised_ids.index(dialog_id) > raised_ids.index(main_id)
                    )
                    snapshot["afterRaiseMain"] = {
                        "dialogAboveMain": still_above,
                        "activeIsDialog": raised_active == dialog_id,
                        "visible": dialog.isVisible(),
                    }
                    assert dialog.isVisible()
                    assert still_above, "raising the main window buried the chord dialog"

            if choose_row is None:
                dialog.reject()
                return
            list_item = dialog.listWidget.item(choose_row)
            rect = dialog.listWidget.visualItemRect(list_item)
            assert rect.isValid() and not rect.isEmpty()
            QTest.mouseClick(
                dialog.listWidget.viewport(),
                Qt.MouseButton.LeftButton,
                Qt.KeyboardModifier.NoModifier,
                rect.center(),
            )
        except Exception as exc:
            errors.append(exc)
            for dialog in _chord_dialogs(app):
                if dialog.isVisible():
                    dialog.reject()

    def failsafe():
        if not snapshot and not errors:
            errors.append(AssertionError("chord dialog did not appear"))
        for dialog in _chord_dialogs(app):
            if dialog.isVisible():
                dialog.reject()

    QTimer.singleShot(200, inspect)
    QTimer.singleShot(2500, failsafe)
    QTest.mouseClick(
        view.viewport(),
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        view_pos,
    )
    if errors:
        raise errors[0]
    assert snapshot, "chord dialog was not observed"
    return snapshot


def test_chord_popup_stacks_above_main_window():
    app = QApplication.instance() or QApplication([])
    window = QMainWindow()
    window.setWindowTitle("Scale Smithy")
    scene = QGraphicsScene()
    scene.setSceneRect(-400, -400, 800, 800)
    view = QGraphicsView(scene)
    window.setCentralWidget(view)
    window.resize(900, 700)

    dropdowns = []
    layouts = []
    for index in range(7):
        item = drawText(scene, QPointF(0, -240 + index * 80), [row[:] for row in CHORDS], size=16)
        assert isinstance(item, GraphicsTextItemDropDown)
        stub = LayoutStub()
        item.polycont = stub
        layouts.append(stub)
        dropdowns.append(item)

    assert _chord_dialogs(app) == [], "drawing the scale created chord dialogs"
    drawn_windows = [widget.windowTitle() for widget in app.allWidgets() if widget.isWindow()]
    assert "Chords" not in drawn_windows
    assert "Documentation" not in drawn_windows

    window.show()
    QTest.qWaitForWindowExposed(window, 1000)

    dismissed = _open_picker(app, window, view, dropdowns[0], choose_row=None)
    assert dropdowns[0].toPlainText() == "C"
    assert layouts[0].calls == 0

    chosen = _open_picker(app, window, view, dropdowns[0], choose_row=SELECT_ROW)
    assert dropdowns[0].toPlainText() == CHORDS[SELECT_ROW][0]
    assert dropdowns[0].toolTip() == CHORDS[SELECT_ROW][1]
    assert layouts[0].calls == 1
    for other in dropdowns[1:]:
        assert other.toPlainText() == "C"

    QTest.qWait(0)
    app.processEvents()
    leftover = _chord_dialogs(app)
    assert leftover == [], f"chord dialogs still alive after close: {leftover}"

    report = {
        "platform": app.platformName(),
        "qt": QT_VERSION_STR,
        "pyqt": PYQT_VERSION_STR,
        "drawTimeChordDialogs": 0,
        "dismissed": dismissed,
        "chosen": chosen,
        "label": dropdowns[0].toPlainText(),
    }
    out_path = os.environ.get("PROOF_OUT")
    if out_path:
        Path(out_path).write_text(json.dumps(report, indent=2) + "\n")
    else:
        print(json.dumps(report, indent=2))
    window.close()
    return report


if __name__ == "__main__":
    test_chord_popup_stacks_above_main_window()
