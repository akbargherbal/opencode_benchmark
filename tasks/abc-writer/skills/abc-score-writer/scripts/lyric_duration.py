#!/usr/bin/env python3
"""Lyric-driven duration ceiling, ported from the arabmaqamrock project.

The score length is bounded by the words, not by a fixed form.  `N` is the
number of Arabic letters in the lyrics: consonants and long vowels, excluding
diacritics, punctuation, spaces, section headers and Latin text.

Two limits come from the maqamrock work:

* **Natural cap** -- ``0.371 s`` of sung vocal per Arabic letter.  This is the
  pace of the control take whose score matched its lyrics.  It is a *maximum*,
  not an exact duration to hit: a shorter song is fine, a longer one is not.
* **p95 bound** -- ``111.1 + 0.3126 * N`` seconds.  A looser upper bound from
  the corpus fit, reported for headroom, not used to size the skeleton.

The bar ceiling converts the natural cap at the score's tempo and meter,
rounded to a four-bar phrase.  `arabmaqamrock` states the 4/4 form as
``bars = seconds * BPM / 240``; the beat form below is the same rule for any
meter.
"""
from __future__ import annotations

import re
import unicodedata

# Maximum sung seconds per Arabic letter (arabmaqamrock control take, 0.371).
NATURAL_SECONDS_PER_LETTER = 0.371

# p95 fit from arabmaqamrock/duration_cap.py: seconds = a + b * N_letters.
CAP_COEFFS = {
    0.90: (105.1, 0.3059),
    0.95: (111.1, 0.3126),
    0.975: (122.9, 0.3081),
}
DEFAULT_CAP_QUANTILE = 0.95
BARS_PER_PHRASE = 4


def arabic_letters(text: str) -> int:
    """Count Arabic letters: Unicode category Lo in the Arabic block.

    Diacritics (Mn), Arabic-Indic digits (Nd), tatweel (Lm) and punctuation are
    not letters.  This is the same rule as arabmaqamrock/duration_cap.py.
    """
    return sum(
        1 for ch in text
        if 0x0600 <= ord(ch) <= 0x06FF
        and unicodedata.category(ch) == "Lo"
    )


def cap_seconds(n_letters: int) -> float:
    """Maximum song seconds at the maqamrock natural pace (0.371 s/letter)."""
    return NATURAL_SECONDS_PER_LETTER * max(0, int(n_letters))


def p95_seconds(n_letters: int,
                quantile: float = DEFAULT_CAP_QUANTILE) -> float:
    """Looser upper bound from the arabmaqamrock quantile fit."""
    a, b = CAP_COEFFS[float(quantile)]
    return a + b * max(0, int(n_letters))


def beats_per_bar(meter: str) -> float:
    """Quarter-note beats in one bar, e.g. 2/4 -> 2, 4/4 -> 4, 6/8 -> 3."""
    m = re.match(r"\s*(\d+)\s*/\s*(\d+)\s*$", str(meter or ""))
    if not m:
        return 4.0
    num, den = int(m.group(1)), int(m.group(2))
    return num * 4.0 / den if den else 4.0


def bars_for_seconds(seconds: float, tempo: float, meter: str,
                     round_to: int = BARS_PER_PHRASE) -> int:
    """Convert a duration to bars at a tempo/meter, rounded to a phrase."""
    bpb = beats_per_bar(meter)
    raw = max(0.0, float(seconds)) * max(1.0, float(tempo)) / 60.0 / bpb
    step = max(1, int(round_to))
    return max(step, int(round(raw / step)) * step)


def duration_budget(n_letters: int, tempo: float, meter: str,
                    quantile: float = DEFAULT_CAP_QUANTILE) -> dict:
    """Return the natural cap and the looser p95 bound for a lyric letter count."""
    n = max(0, int(n_letters))
    limit_s = cap_seconds(n)
    p95_s = p95_seconds(n, quantile)
    return {
        "letters": n,
        "cap_seconds": round(limit_s, 2),
        "cap_minutes": round(limit_s / 60.0, 2),
        "cap_bars": bars_for_seconds(limit_s, tempo, meter),
        "p95_seconds": round(p95_s, 2),
        "p95_minutes": round(p95_s / 60.0, 2),
        "p95_bars": bars_for_seconds(p95_s, tempo, meter),
        "p95_quantile": float(quantile),
        "tempo": int(tempo),
        "meter": str(meter),
        "seconds_per_letter": NATURAL_SECONDS_PER_LETTER,
        "source": (
            "arabmaqamrock: natural cap 0.371 s/letter (maximum); "
            "p95 upper bound 111.1 + 0.3126*N"
        ),
    }
