"""Unit and GUI integration tests for the chord-quality indicator."""

import subprocess
import sys
import pytest

import chordquality as cq
from musicalclasses import resolve_nydana_tooltip


def test_chordquality_has_no_qt_import():
    code = (
        "import sys, chordquality; "
        "qt = [m for m in sys.modules if m.startswith('PyQt')]; "
        "assert not qt, f'Unexpected Qt imports: {qt}'"
    )
    res = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=True,
    )
    assert res.returncode == 0


def test_g7_stradella_voicing_omits_fifth():
    resolved = resolve_nydana_tooltip(["R, sev, (maj)", "R, dim+1, (maj)"], "G")
    assert cq.first_required_buttons(resolved) == "G bass + G sev"
    midis = cq.voicing_from_resolved(resolved)
    assert midis == (43, 55, 59, 53)
    pcs = {m % 12 for m in midis}
    assert pcs == {7, 11, 5}  # G, B, F
    assert 2 not in pcs       # no D (the 5th)


def test_cmaj7_resolves_to_c_bass_plus_e_min():
    resolved = resolve_nydana_tooltip(["R, min+4, (maj)", "R_, min-4"], "C")
    assert cq.first_required_buttons(resolved) == "C bass + E min"
    midis = cq.voicing_from_resolved(resolved)
    assert midis == (48, 52, 55, 59)
    assert {m % 12 for m in midis} == {0, 4, 7, 11}


def test_bdim_is_ambiguous():
    resolved = resolve_nydana_tooltip(["R, dim", "R, dim-3", "R_, dim+1"], "B")
    midis = cq.voicing_from_resolved(resolved)
    assert midis == (47, 59, 62, 56)  # B2, B3, D4, G#3
    clarity = cq.root_clarity([m % 12 for m in midis], 11)
    assert clarity.ambiguous is True
    assert clarity.margin == 0
    assert clarity.tied_roots == (2, 4, 8, 11)  # D, E, G#, B


def test_c_major_roughness_and_voice_leading_match_mockup():
    specs = [
        ("C", 0, ["R, maj"]),
        ("Dm", 2, ["R, min"]),
        ("Em", 4, ["R, min"]),
        ("F", 5, ["R, maj"]),
        ("G", 7, ["R, maj"]),
        ("Am", 9, ["R, min"]),
        ("Bdim", 11, ["R, dim"]),
        ("G7", 7, ["R, sev, (maj)"]),
        ("Cmaj7", 0, ["R, min+4, (maj)"]),
    ]
    entries = []
    for name, root_pc, recipes in specs:
        resolved = resolve_nydana_tooltip(recipes, cq.NOTE_NAMES[root_pc])
        entries.append({"name": name, "root_pc": root_pc, "resolved_tooltip": resolved})

    analyzed = {r["name"]: r for r in cq.analyze_chords(entries)}
    assert analyzed["G"]["roughness_norm"] == pytest.approx(0.0, abs=1e-6)
    assert analyzed["Cmaj7"]["roughness_norm"] == pytest.approx(1.0, abs=1e-6)
    assert analyzed["G7"]["roughness_raw"] == pytest.approx(2.8730, abs=1e-3)
    assert analyzed["Cmaj7"]["roughness_raw"] == pytest.approx(2.8874, abs=1e-3)

    g7_pcs = analyzed["G7"]["pcs"]
    expected_vl = {
        "G7": 0, "Em": 1, "C": 2, "Cmaj7": 2,
        "F": 3, "G": 3, "Am": 4, "Bdim": 4, "Dm": 5,
    }
    for name, expected in expected_vl.items():
        assert cq.voice_leading_distance(g7_pcs, analyzed[name]["pcs"]) == expected


def test_scale_brightness():
    assert cq.scale_brightness([0, 2, 4, 5, 7, 9, 11, 12]) == 38
    assert cq.scale_brightness([0, 2, 3, 5, 7, 8, 11, 12]) == 36
    assert cq.brightness_range([2, 2, 1, 2, 2, 2, 1]) == (33, 39)


def test_gui_indicator_off_on_and_click_selection():
    from PyQt6.QtCore import QSettings, Qt, QPointF
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication
    import scalesmithy
    from musicalclasses import ChordLevel, Scale

    app = QApplication.instance() or QApplication([])
    settings = QSettings("santabayanian", "ScaleSmithy")
    old_val = settings.value("chords/showChordIndicator", None)
    try:
        settings.remove("chords/showChordIndicator")
        args = type("Args", (), {"loglevel": ["WARNING"]})()
        win = scalesmithy.MainWindow(args)
        win._defer_layout = False
        win.show()
        app.processEvents()
        assert win.showChordIndicator is False

        win.chordNameLevel = ChordLevel.BASIC_ACCORD
        win.chorder.level = ChordLevel.BASIC_ACCORD
        win.primaryScale.deleteGraphicItems()
        win.primaryScale = Scale("Diatonic", win.scales["Diatonic"], win.scene)
        win.primaryScale.mode = "Ionian - Major"
        win.primaryScale.key = "C"
        win.drawScale()
        win.flushLabelLayout()
        win.fitViewToScene()
        app.processEvents()

        off_count = len(win.scene.items())
        assert win.chordIndicator._overlay_items == []

        # Enable indicator
        win.showChordIndicator = True
        win.chordIndicator.refresh()
        assert len(win.chordIndicator._overlay_items) > 0
        assert len(win.scene.items()) > off_count

        # Click G7 pill via the real view viewport -> selects G7
        g7_entry = next(
            e for e in win.chordIndicator._entries
            if not e["is_ref"] and e["slot"] == 7 and e["plain_text"] == "7"
        )
        vp_pt = win.view.mapFromScene(g7_entry["pill_rect"].center())
        QTest.mouseClick(win.view.viewport(), Qt.MouseButton.LeftButton, pos=vp_pt)
        app.processEvents()
        assert win.chordIndicator._selected_key == g7_entry["key"]

        # Click G7 again -> deselects
        QTest.mouseClick(win.view.viewport(), Qt.MouseButton.LeftButton, pos=vp_pt)
        app.processEvents()
        assert win.chordIndicator._selected_key is None

        # Select again, then click empty center -> deselects
        QTest.mouseClick(win.view.viewport(), Qt.MouseButton.LeftButton, pos=vp_pt)
        app.processEvents()
        assert win.chordIndicator._selected_key == g7_entry["key"]
        empty_pt = win.view.mapFromScene(QPointF(0.0, 0.0))
        QTest.mouseClick(win.view.viewport(), Qt.MouseButton.LeftButton, pos=empty_pt)
        app.processEvents()
        assert win.chordIndicator._selected_key is None

        # Pref dialog reflects and persists setting
        dlg = scalesmithy.PrefEditorDlg(win, win.chorder.level, win.chorder.symbology, win.rootPos)
        assert dlg.showIndicatorChkBox.isChecked() is True
        win.writeSettings()
        assert settings.value("chords/showChordIndicator") in (True, "true")

        # Turn off -> overlay cleared, scene item count restored
        win.showChordIndicator = False
        win.chordIndicator.refresh()
        assert win.chordIndicator._overlay_items == []
        assert len(win.scene.items()) == off_count

        win.close()
        app.processEvents()
    finally:
        if old_val is None:
            settings.remove("chords/showChordIndicator")
        else:
            settings.setValue("chords/showChordIndicator", old_val)
