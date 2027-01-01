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
    assert pcs == {7, 11, 5}
    assert 2 not in pcs


def test_cmaj7_resolves_to_c_bass_plus_e_min():
    resolved = resolve_nydana_tooltip(["R, min+4, (maj)", "R_, min-4"], "C")
    assert cq.first_required_buttons(resolved) == "C bass + E min"
    midis = cq.voicing_from_resolved(resolved)
    assert midis == (48, 52, 55, 59)
    assert {m % 12 for m in midis} == {0, 4, 7, 11}


def test_bdim_is_ambiguous():
    resolved = resolve_nydana_tooltip(["R, dim", "R, dim-3", "R_, dim+1"], "B")
    midis = cq.voicing_from_resolved(resolved)
    assert midis == (47, 59, 62, 56)
    clarity = cq.root_clarity([m % 12 for m in midis], 11)
    assert clarity.ambiguous is True
    assert clarity.margin == 0
    assert clarity.tied_roots == (2, 4, 8, 11)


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


def test_gui_right_click_selects_and_left_click_does_not():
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
        assert win.legend_action.isEnabled() is False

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

        win.showChordIndicator = True
        win.legend_action.setEnabled(True)
        win.chordIndicator.refresh()
        assert len(win.chordIndicator._overlay_items) > 0
        assert len(win.scene.items()) > off_count

        g7_entry = next(
            e for e in win.chordIndicator._entries
            if not e["is_ref"] and e["slot"] == 7 and e["plain_text"] == "7"
        )
        vp_pt = win.view.mapFromScene(g7_entry["pill_rect"].center())

        # Left-click must NOT select
        QTest.mouseClick(win.view.viewport(), Qt.MouseButton.LeftButton, pos=vp_pt)
        app.processEvents()
        assert win.chordIndicator._selected_key is None

        # Right-click selects G7
        QTest.mouseClick(win.view.viewport(), Qt.MouseButton.RightButton, pos=vp_pt)
        app.processEvents()
        assert win.chordIndicator._selected_key == g7_entry["key"]

        # Right-click again deselects
        QTest.mouseClick(win.view.viewport(), Qt.MouseButton.RightButton, pos=vp_pt)
        app.processEvents()
        assert win.chordIndicator._selected_key is None

        # Select again, then click empty center -> deselects
        QTest.mouseClick(win.view.viewport(), Qt.MouseButton.RightButton, pos=vp_pt)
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


def test_dropdown_chord_change_updates_indicator_and_keeps_selection():
    from PyQt6.QtCore import QSettings, Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication
    import scalesmithy
    from musicalclasses import ChordLevel, Scale
    from utils import GraphicsTextItemDropDown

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

        win.chordNameLevel = ChordLevel.ALL
        win.chorder.level = ChordLevel.ALL
        win.showChordIndicator = True
        win.primaryScale.deleteGraphicItems()
        win.primaryScale = Scale("Diatonic", win.scales["Diatonic"], win.scene)
        win.primaryScale.mode = "Ionian - Major"
        win.primaryScale.key = "C"
        win.drawScale()
        win.flushLabelLayout()
        win.fitViewToScene()
        app.processEvents()

        # Find the C degree dropdown item (slot 0)
        c_entry = next(
            e for e in win.chordIndicator._entries
            if not e["is_ref"] and e["slot"] == 0
        )
        dd_item = c_entry["item"]
        assert isinstance(dd_item, GraphicsTextItemDropDown)
        initial_text = c_entry["plain_text"]
        initial_midi = c_entry["midi"]
        assert initial_text == "maj"

        # Right-click to select C chord (does NOT open dropdown)
        vp_pt = win.view.mapFromScene(c_entry["pill_rect"].center())
        QTest.mouseClick(win.view.viewport(), Qt.MouseButton.RightButton, pos=vp_pt)
        app.processEvents()
        assert win.chordIndicator._selected_key == c_entry["key"]
        assert getattr(dd_item, "chrddlg", None) is None

        # Simulate picking "maj7" from the dropdown (exact same sequence as mousePressEvent)
        maj7_idx = next(i for i, pair in enumerate(dd_item.textlist) if pair[0] == "maj7")
        dd_item.setPlainText(dd_item.textlist[maj7_idx][0])
        dd_item.adjustSize()
        dd_item.setToolTip(dd_item.textlist[maj7_idx][1])
        win.layoutScaleLabels()
        win.flushLabelLayout()
        app.processEvents()

        updated_c = next(
            e for e in win.chordIndicator._entries
            if not e["is_ref"] and e["slot"] == 0
        )
        assert updated_c["plain_text"] == "maj7"
        assert updated_c["midi"] == (48, 52, 55, 59)  # C bass + E min
        assert updated_c["midi"] != initial_midi
        # Selection stays attached to the updated C chord
        assert win.chordIndicator._selected_key == updated_c["key"]

        win.close()
        app.processEvents()
    finally:
        if old_val is None:
            settings.remove("chords/showChordIndicator")
        else:
            settings.setValue("chords/showChordIndicator", old_val)


def test_legend_dialog_opens_and_saves_png_and_svg(tmp_path):
    from PyQt6.QtGui import QImage
    from PyQt6.QtWidgets import QApplication
    from chordindicator import ChordIndicatorLegendDialog, _HAS_SVG

    app = QApplication.instance() or QApplication([])
    dlg = ChordIndicatorLegendDialog()
    dlg.show()
    app.processEvents()
    assert dlg.isModal() is False

    png_path = tmp_path / "legend.png"
    assert dlg.save_image(str(png_path)) is True
    assert png_path.exists() and png_path.stat().st_size > 1000
    img = QImage(str(png_path))
    assert not img.isNull()
    assert img.width() == dlg.legendWidget.LOGICAL_SIZE.width() * 2
    assert img.height() == dlg.legendWidget.LOGICAL_SIZE.height() * 2

    if _HAS_SVG:
        svg_path = tmp_path / "legend.svg"
        assert dlg.save_image(str(svg_path)) is True
        assert svg_path.exists() and "<svg" in svg_path.read_text(encoding="utf-8")

    dlg.close()
    app.processEvents()
