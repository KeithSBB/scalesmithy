"""Overlap and Letter-layout checks for the Double Harmonic Major repros."""
import math

from PyQt6.QtCore import QRectF
from PyQt6.QtWidgets import QApplication, QGraphicsEllipseItem, QGraphicsTextItem

from musicalclasses import ChordLevel, Scale
from test_find_scale import qapp, window  # noqa: F401
from shapely.geometry import Point, box as shp_box

from utils import (
    NOTE_NAME_COLOR, text_scene_rect,
    _as_xy, _interval_slot_index, _label_region_for_group, _scale_polygon,
)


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


def _setup_eight_step_with_dh_ref(window, stradella=True):
    """Keith's t42u case: Eight step I primary, DH Major Lydian #2 #6 ref, key A."""
    window.showStradella = stradella
    pri = "Eight step scale"
    window.primaryScale.deleteGraphicItems()
    window.primaryScale = Scale(pri, window.scales[pri], window.scene)
    window.primaryScale.mode = "I"
    window.primaryScale.key = "A"
    window.chordNameLevel = ChordLevel.ADV_ACCORD
    window.chorder.level = ChordLevel.ADV_ACCORD
    window.drawChromCircle(centerPt=window.scaleCenterPt)
    window.clearRef()
    ref_name = "Double Harmonic Major"
    window.refScale = Scale(ref_name, window.scales[ref_name], window.scene)
    window.refScale.mode = "Lydian #2 #6"
    window.refScale.key = "A"
    window.drawScale()
    window.drawTitle()


def _item_box(item):
    r = text_scene_rect(item, pad=0)
    return shp_box(r.left(), r.top(), r.right(), r.bottom())


def _outside_region(item, poly):
    if poly is None or poly.is_empty:
        return True
    return not poly.covers(_item_box(item))


def test_eight_step_ref_labels_stay_inside(window):
    """Ref chords stay in the red polygon and their kite; notes miss intervals."""
    _setup_eight_step_with_dh_ref(window, stradella=True)
    assert _overlaps(window) == 0

    center_xy = _as_xy(window.scaleCenterPt)
    ref_groups = list(window.refScale.labelGroups or [])
    ref_verts, ref_poly = _scale_polygon(ref_groups)
    assert ref_poly is not None and not ref_poly.is_empty

    escaped = []
    for i, group in enumerate(ref_groups):
        kite = _label_region_for_group(i, ref_groups, center_xy)
        for item in (group.get("items") or [])[1:]:
            if not item.isVisible():
                continue
            name = item.toPlainText().replace("\n", " ")
            if _outside_region(item, ref_poly):
                escaped.append((name, "ref-polygon"))
            if _outside_region(item, kite):
                escaped.append((name, "kite"))
    assert escaped == [], f"ref labels outside their region: {escaped}"

    pri_groups = list(window.primaryScale.labelGroups or [])
    pri_escaped = []
    for i, group in enumerate(pri_groups):
        band = _label_region_for_group(
            i, pri_groups, center_xy, ref_poly=ref_poly, ref_verts=ref_verts,
        )
        for item in (group.get("items") or [])[1:]:
            if not item.isVisible():
                continue
            if _outside_region(item, band):
                pri_escaped.append(item.toPlainText().replace("\n", " "))
    assert pri_escaped == [], f"primary labels outside their band: {pri_escaped}"

    # Notes must not sit on interval names.
    notes = [it for it in _visible_texts(window) if _is_note(it)]
    intervals = []
    for it in getattr(window, "chromeCircleGraphics", []) or []:
        if isinstance(it, QGraphicsTextItem) and it.isVisible():
            intervals.append(it)
    hits = []
    for note in notes:
        nr = text_scene_rect(note, pad=0)
        for iv in intervals:
            if nr.intersects(text_scene_rect(iv, pad=0)):
                hits.append((note.toPlainText().strip(),
                             iv.toPlainText().replace("\n", " ")))
    assert hits == [], f"notes overlap intervals: {hits}"


def _outer_node(window, group, radius=300.0):
    """The chromatic-circle node for this slot (not a ref vertex at r=200)."""
    center = window.scaleCenterPt
    angle = group["angle"]
    return (
        center.x() + radius * math.cos(angle),
        center.y() + radius * math.sin(angle),
    )


def _iter_visible_note_groups(window):
    groups = list(getattr(window.primaryScale, "labelGroups", []) or [])
    ref = getattr(window, "refScale", None)
    if ref is not None:
        groups.extend(getattr(ref, "labelGroups", []) or [])
    for group in groups:
        items = group.get("items") or []
        if items and items[0].isVisible():
            yield group, items[0]


def _paired_note_interval_distances(window):
    """Node-center to box-center distances for each note / interval pair."""
    intervals = [
        it for it in getattr(window, "chromeCircleGraphics", []) or []
        if isinstance(it, QGraphicsTextItem) and it.isVisible()
    ]
    by_slot = {}
    for item in intervals:
        idx = _interval_slot_index(item)
        if idx is not None and idx not in by_slot:
            by_slot[idx] = item
    rows = []
    for group, note in _iter_visible_note_groups(window):
        slot = group.get("slot")
        iv = by_slot.get(slot)
        if iv is None:
            continue
        nx, ny = _outer_node(window, group)
        nc = note.centerPos() if hasattr(note, "centerPos") else text_scene_rect(note, pad=0).center()
        ic = iv.centerPos() if hasattr(iv, "centerPos") else text_scene_rect(iv, pad=0).center()
        d_note = math.hypot(nc.x() - nx, nc.y() - ny)
        d_int = math.hypot(ic.x() - nx, ic.y() - ny)
        rows.append((
            note.toPlainText().replace("\n", " ").strip(),
            iv.toPlainText().replace("\n", " ").strip(),
            d_note, d_int,
        ))
    return rows


def test_note_and_interval_equidistant_from_node(window):
    """Each note and its interval are equally far from the node (box centers)."""
    _setup_eight_step_with_dh_ref(window, stradella=True)
    rows = _paired_note_interval_distances(window)
    assert rows
    unequal = [
        (name, iname, d_note, d_int)
        for name, iname, d_note, d_int in rows
        if abs(d_note - d_int) > 1.0
    ]
    assert unequal == [], f"unequal node distances: {unequal}"


def _setup_harmonic_major_phrygain_dorian(window, stradella=True):
    """Keith's t46u case: Harmonic Major Phrygain b4 + Diatonic Dorian, key A."""
    window.showStradella = stradella
    if window.refScale:
        window.refScale.deleteGraphicItems()
        window.refScale = None
    pri = "Harmonic Major"
    window.primaryScale.deleteGraphicItems()
    window.primaryScale = Scale(pri, window.scales[pri], window.scene)
    window.primaryScale.mode = "Phrygain b4"
    window.primaryScale.key = "A"
    window.chordNameLevel = ChordLevel.ADV_ACCORD
    window.chorder.level = ChordLevel.ADV_ACCORD
    window.drawChromCircle(centerPt=window.scaleCenterPt)
    window.refScale = Scale("Diatonic", window.scales["Diatonic"], window.scene)
    window.refScale.mode = "Dorian"
    window.refScale.key = "A"
    window.drawScale()
    window.drawTitle()


def test_unique_ref_notes_are_shown_in_blue(window):
    """Unique ref slots get a blue note, same rule as primary notes."""
    _setup_harmonic_major_phrygain_dorian(window, stradella=True)
    assert _overlaps(window) == 0

    pri_slots = {g.get("slot") for g in (window.primaryScale.labelGroups or [])}
    ref_slots = {g.get("slot") for g in (window.refScale.labelGroups or [])}
    union = pri_slots | ref_slots
    unique = ref_slots - pri_slots
    assert unique, "this case should have ref-only slots"

    visible_slots = {g.get("slot") for g, note in _iter_visible_note_groups(window) if _is_note(note)}
    assert visible_slots == union, f"visible note slots {visible_slots} != union {union}"

    # Unique ref notes use primary-key spelling and stay on the note ring.
    center = window.scaleCenterPt
    scene_rect = window.scene.sceneRect()
    unique_names = []
    for group, note in _iter_visible_note_groups(window):
        if group.get("slot") not in unique:
            continue
        assert _is_note(note)
        unique_names.append(note.toPlainText().replace("\n", " ").strip())
        rect = text_scene_rect(note, pad=0)
        assert scene_rect.contains(rect)
        c = note.centerPos() if hasattr(note, "centerPos") else rect.center()
        r = math.hypot(c.x() - center.x(), c.y() - center.y())
        assert 300 + 8 <= r <= 300 + 120, f"{unique_names[-1]!r} r={r:.1f}"
    assert unique_names

    rows = _paired_note_interval_distances(window)
    assert len(rows) >= len(union)
    unequal = [
        (name, iname, d_note, d_int)
        for name, iname, d_note, d_int in rows
        if abs(d_note - d_int) > 1.0
    ]
    assert unequal == [], f"unequal node distances: {unequal}"
