"""Pure-Python chord quality and scale brightness calculations.

No Qt imports. Computes Stradella button voicings, Sethares sensory roughness,
Parncutt-style root clarity, minimal voice-leading distance, and scale
brightness. Expensive functions are memoized so GUI redraws stay fast.
"""

from functools import lru_cache
import itertools
import math
import re
from typing import NamedTuple


NOTE_NAMES = ("C", "C#", "D", "Eb", "E", "F", "F#", "G", "G#", "A", "Bb", "B")
_LETTER_PC = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
_PITCH_RE = re.compile(r"^([A-G])(#{1,2}|b{1,2})?$")

# Stradella chord button intervals above the button's column pitch class.
# Note: the 7th button omits the 5th (R, M3, m7); dim plays R, m3, M6.
BUTTON_INTERVALS = {
    "maj": (0, 4, 7),
    "min": (0, 3, 7),
    "sev": (0, 4, 10),
    "dim": (0, 3, 9),
}

BASS_LOW_MIDI = 40   # E2-D#3 (40..51)
CHORD_LOW_MIDI = 52  # E3-D#4 (52..63)

# Parncutt-style virtual-root weights by interval above candidate root.
ROOT_WEIGHTS = {0: 10, 7: 5, 4: 3, 10: 2, 2: 1}

# Roughness color stops (cool -> warm), matching the approved mockup.
ROUGHNESS_STOPS = (
    (0.00, (0x07, 0x56, 0xB3)),
    (0.30, (0x08, 0x7E, 0x91)),
    (0.50, (0x8A, 0x65, 0x00)),
    (0.72, (0xCF, 0x4B, 0x00)),
    (1.00, (0xBD, 0x10, 0x28)),
)


class RootClarity(NamedTuple):
    implied_root: int
    tied_roots: tuple[int, ...]
    support: int
    runner_up_support: int
    margin: int
    ambiguous: bool


def parse_pitch_class(name: str) -> int | None:
    """Return pitch class 0..11 for a note name (plain or HTML), or None."""
    if not isinstance(name, str):
        return None
    text = (
        name.replace("<sup>#</sup>", "#")
        .replace("<sup>♭</sup>", "b")
        .replace("♯", "#")
        .replace("♭", "b")
    )
    text = re.sub(r"<[^>]+>", "", text).strip()
    if not text:
        return None
    if "/" in text:
        text = text.split("/", 1)[0].strip()
    match = _PITCH_RE.fullmatch(text)
    if not match:
        return None
    letter = match.group(1)
    marks = match.group(2) or ""
    acc = marks.count("#") - marks.count("b")
    return (_LETTER_PC[letter] + acc) % 12


def fold_midi(pc: int, low: int) -> int:
    """Fold pitch class pc (0..11) into [low, low + 11]."""
    return low + (pc - low) % 12


def first_required_buttons(resolved_tooltip: str) -> str:
    """Return the first recipe line with parenthesized optional buttons removed."""
    if not resolved_tooltip:
        return ""
    first_line = ""
    for line in resolved_tooltip.splitlines():
        line = line.strip()
        if line:
            first_line = line
            break
    if not first_line:
        return ""
    required = [
        tok.strip()
        for tok in first_line.split(" + ")
        if tok.strip() and not tok.strip().startswith("(")
    ]
    return " + ".join(required)


@lru_cache(maxsize=1024)
def voicing_from_resolved(resolved_tooltip: str) -> tuple[int, ...]:
    """Convert a resolved Nydana tooltip string into sounding MIDI notes.

    Uses the first recipe line and omits optional parenthesized buttons.
    Bass/counterbass notes fold into MIDI 40..51; chord reeds into 52..63.
    """
    required = first_required_buttons(resolved_tooltip)
    if not required:
        return ()
    notes: list[int] = []
    for button in required.split(" + "):
        parts = button.rsplit(" ", 1)
        if len(parts) != 2:
            return ()
        note_str, kind = parts
        pc = parse_pitch_class(note_str)
        if pc is None:
            return ()
        if kind in ("bass", "counterbass"):
            notes.append(fold_midi(pc, BASS_LOW_MIDI))
        elif kind in BUTTON_INTERVALS:
            for iv in BUTTON_INTERVALS[kind]:
                notes.append(fold_midi((pc + iv) % 12, CHORD_LOW_MIDI))
        else:
            return ()
    return tuple(notes)


def voicing_from_recipe(recipes, root_name: str, resolver=None) -> tuple[int, ...]:
    """Resolve raw Nydana recipe(s) for root_name and return sounding MIDI notes."""
    if isinstance(recipes, str):
        first = recipes
    else:
        first = next((r for r in recipes if r), "")
    if not first:
        return ()
    if resolver is None:
        from musicalclasses import resolve_nydana_tooltip
        resolver = resolve_nydana_tooltip
    resolved = resolver([first], root_name)
    return voicing_from_resolved(resolved)


@lru_cache(maxsize=4096)
def _roughness_cached(midis: tuple[int, ...], internal: bool) -> float:
    parts: list[tuple[int, float, float]] = []
    for idx, m in enumerate(midis):
        f = 261.63 * (2.0 ** ((m - 60) / 12.0))
        for k in range(6):
            parts.append((idx, f * (k + 1), 0.88 ** k))
    b1, b2, s1, s2, dstar = 3.5, 5.75, 0.0207, 18.96, 0.24
    total = 0.0
    n = len(parts)
    for p in range(n - 1):
        i, f1, a1 = parts[p]
        for q in range(p + 1, n):
            j, f2, a2 = parts[q]
            if not internal and i == j:
                continue
            fmin = f1 if f1 < f2 else f2
            s = dstar / (s1 * fmin + s2)
            x = s * abs(f2 - f1)
            amin = a1 if a1 < a2 else a2
            total += amin * (math.exp(-b1 * x) - math.exp(-b2 * x))
    return total


def sethares_roughness(midis, internal: bool = True) -> float:
    """Compute Sethares sensory roughness for a collection of MIDI note numbers."""
    key = tuple(sorted(int(m) for m in midis))
    if not key:
        return 0.0
    return _roughness_cached(key, bool(internal))


@lru_cache(maxsize=4096)
def _root_clarity_cached(unique_pcs: tuple[int, ...], named_root_pc: int) -> RootClarity:
    if not unique_pcs:
        return RootClarity(named_root_pc, (named_root_pc,), 0, 0, 0, True)
    scores = [
        sum(ROOT_WEIGHTS.get((p - r) % 12, 0) for p in unique_pcs)
        for r in range(12)
    ]
    order = sorted(range(12), key=lambda r: (-scores[r], r))
    top = scores[order[0]]
    runner = scores[order[1]]
    tied = tuple(r for r in range(12) if scores[r] == top)
    margin = top - runner
    ambiguous = (len(tied) > 1) or (order[0] != named_root_pc)
    return RootClarity(
        implied_root=order[0],
        tied_roots=tied,
        support=top,
        runner_up_support=runner,
        margin=margin,
        ambiguous=ambiguous,
    )


def root_clarity(pcs, named_root_pc: int) -> RootClarity:
    """Compute Parncutt-style root clarity and ambiguity for pitch classes."""
    unique = tuple(sorted({int(p) % 12 for p in pcs}))
    return _root_clarity_cached(unique, int(named_root_pc) % 12)


def _pc_dist(a: int, b: int) -> int:
    d = abs(a - b) % 12
    return d if d <= 6 else 12 - d


def _min_assignment(aa: tuple[int, ...], bb: tuple[int, ...]) -> int:
    """Minimum-cost bijection between equal-length pitch-class tuples."""
    n = len(aa)
    full = 1 << n
    dp = [10**9] * full
    dp[0] = 0
    for mask in range(full - 1):
        i = mask.bit_count()
        base = dp[mask]
        ai = aa[i]
        for j in range(n):
            bit = 1 << j
            if not (mask & bit):
                nxt = mask | bit
                cost = base + _pc_dist(ai, bb[j])
                if cost < dp[nxt]:
                    dp[nxt] = cost
    return dp[full - 1]


def _padded_multisets(pcs: tuple[int, ...], n: int):
    missing = n - len(pcs)
    if missing <= 0:
        yield pcs
        return
    seen: set[tuple[int, ...]] = set()
    for extra in itertools.combinations_with_replacement(pcs, missing):
        v = tuple(sorted(pcs + extra))
        if v not in seen:
            seen.add(v)
            yield v


@lru_cache(maxsize=8192)
def _vl_cached(a: tuple[int, ...], b: tuple[int, ...]) -> int:
    if not a or not b:
        return 0
    if a == b:
        return 0
    n = max(len(a), len(b))
    best = 10**9
    for aa in _padded_multisets(a, n):
        for bb in _padded_multisets(b, n):
            d = _min_assignment(aa, bb)
            if d < best:
                best = d
    return best


def voice_leading_distance(pcs_a, pcs_b) -> int:
    """Smallest total semitone motion between two pitch-class sets (Tymoczko)."""
    a = tuple(sorted({int(p) % 12 for p in pcs_a}))
    b = tuple(sorted({int(p) % 12 for p in pcs_b}))
    if a > b:
        a, b = b, a
    return _vl_cached(a, b)


def scale_brightness(semitone_positions) -> int:
    """Sum of scale intervals above the root (excluding the octave 12)."""
    return sum(sorted({int(p) for p in semitone_positions if 0 <= int(p) < 12}))


def brightness_range(step_intervals, extra_values=()) -> tuple[int, int]:
    """Return (lo, hi) brightness across all modes of step_intervals and extras."""
    steps = [int(s) for s in step_intervals if int(s) > 0]
    vals: list[int] = [int(v) for v in extra_values]
    n = len(steps)
    for rot in range(n):
        pos = 0
        positions = [0]
        for s in steps[rot:] + steps[:rot]:
            pos += s
            if pos < 12:
                positions.append(pos)
        vals.append(scale_brightness(positions))
    if not vals:
        return (33, 39)
    lo, hi = min(vals), max(vals)
    if lo == hi:
        return (lo - 1, hi + 1)
    return (lo, hi)


def roughness_rgb(norm: float) -> tuple[int, int, int]:
    """Map normalized roughness in [0, 1] to an RGB triple (cool -> warm)."""
    t = 0.0 if norm < 0.0 else (1.0 if norm > 1.0 else float(norm))
    stops = ROUGHNESS_STOPS
    for idx in range(len(stops) - 1):
        t0, c0 = stops[idx]
        t1, c1 = stops[idx + 1]
        if t <= t1:
            u = 0.0 if t1 == t0 else (t - t0) / (t1 - t0)
            return (
                int(round(c0[0] + u * (c1[0] - c0[0]))),
                int(round(c0[1] + u * (c1[1] - c0[1]))),
                int(round(c0[2] + u * (c1[2] - c0[2]))),
            )
    return stops[-1][1]


def clarity_alpha(margin: int, max_margin: int) -> float:
    """Pill fill opacity for root clarity margin (higher = clearer root)."""
    if max_margin <= 0:
        return 0.04
    ratio = max(0.0, min(1.0, margin / max_margin))
    return 0.04 + 0.34 * ratio


def analyze_chords(entries) -> list[dict]:
    """Analyze a sequence of chord descriptors into roughness, clarity, and styling.

    Each entry must provide 'resolved_tooltip' and 'root_pc' (0..11).
    Any extra keys on the entry dict are preserved in the returned dicts.
    """
    results: list[dict] = []
    for entry in entries:
        midis = voicing_from_resolved(entry.get("resolved_tooltip", ""))
        if not midis:
            continue
        pcs = tuple(sorted({m % 12 for m in midis}))
        raw = sethares_roughness(midis)
        clarity = root_clarity(pcs, entry["root_pc"])
        out = dict(entry)
        out["midi"] = midis
        out["pcs"] = pcs
        out["roughness_raw"] = raw
        out["clarity"] = clarity
        results.append(out)

    if not results:
        return results

    lo = min(r["roughness_raw"] for r in results)
    hi = max(r["roughness_raw"] for r in results)
    max_margin = max((r["clarity"].margin for r in results), default=0)
    span = hi - lo

    for r in results:
        norm = 0.5 if span <= 1e-9 else (r["roughness_raw"] - lo) / span
        r["roughness_norm"] = norm
        r["rgb"] = roughness_rgb(norm)
        r["alpha"] = clarity_alpha(r["clarity"].margin, max_margin)
    return results
