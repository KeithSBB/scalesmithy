"""Resolve Nydana Stradella recipes to named buttons for a chord's root."""

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from musicalclasses import resolve_nydana_tooltip


def test_c9_over_d():
    assert resolve_nydana_tooltip('R+2, maj-2, dim-1', 'C') == (
        'D bass + C maj + G dim'
    )


def test_cmaj7():
    assert resolve_nydana_tooltip(
        ['R, min+4, (maj)', 'R_, min-4'], 'C'
    ) == 'C bass + E min + (C maj)\nC counterbass + E min'


def test_cm7():
    assert resolve_nydana_tooltip(
        ['R, maj-3, (min)', 'R_, maj+1'], 'C'
    ) == 'C bass + Eb maj + (C min)\nC counterbass + Eb maj'


def test_g7_m9():
    assert resolve_nydana_tooltip(
        ['R, maj, dim-2', 'R, sev, dim-2'], 'G'
    ) == 'G bass + G maj + F dim\nG bass + G sev + F dim'


def test_c_aug():
    assert resolve_nydana_tooltip('R-4, sev+4', 'C') == 'Ab bass + C sev'


def test_e_aug():
    assert resolve_nydana_tooltip('R-4, sev+4', 'E') == 'C bass + E sev'


def test_aug_without_key():
    assert resolve_nydana_tooltip('R-4, sev+4', 'I') == 'R-4, sev+4'
