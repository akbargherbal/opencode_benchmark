#!/usr/bin/env python3
"""Read a style + sectioned-lyrics prompt and return a compact structural brief.

It does not compose.  It gives the model:
  * the style tags and maqam hint,
  * one stable id per lyric line (for @id references in the Blueprint),
  * a syllable count and syllable tokens per line,
  * an estimated bar budget per line/section,
  * the relevant corpus defaults.

Arabic syllabification uses the short-vowel marks when the text has tashkeel.
Unvocalized text falls back to a consonant/vowel-density estimate and is marked
``estimated: true``.

Usage:
    python3 scripts/intake_lyrics.py --in prompt.txt -o intake.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from abc_common import (  # noqa: E402
    DEFAULT_TARGETS, degree_to_midi, load_json, midi_to_name, parse_key,
    pace_fix, VOCAL_FORWARD_INS_UNDER_VOCAL,
)
from compile_abc import CompileError, validate_chord  # noqa: E402
from lyric_duration import (  # noqa: E402
    arabic_letters, duration_budget,
)

# Arabic short vowels and related marks.
FATHA = "\u064E"
DAMMA = "\u064F"
KASRA = "\u0650"
TANWIN = "\u064B\u064C\u064D"
SHADDA = "\u0651"
SUKUN = "\u0652"
VOWEL_MARKS = set(FATHA + DAMMA + KASRA + TANWIN)
ALL_MARKS = set(VOWEL_MARKS | {SHADDA, SUKUN, "\u0670", "\u0653", "\u0654", "\u0655"})
DIACRITIC_RANGE = "\u064B-\u065F\u0670"
ARABIC_LETTER_RE = re.compile(r"[\u0621-\u064A\u066E-\u06D3\u06FA-\u06FF]")
WORD_RE = re.compile(r"[\u0621-\u064A\u066E-\u06D3\u06FA-\u06FF" + DIACRITIC_RANGE + r"\u0640]+")

HEADER_RE = re.compile(r"^\s*\[([^\]|]+?)(?:\s*\|\s*([^\]]*))?\]\s*$")
# A brief may carry the reference score after the words.  Stop at the first
# ABC header or "SCORE n:" marker instead of reading the score as lyrics.
STOP_RE = re.compile(r"^\s*(?:X:|SCORE\b|V:|M:|L:|Q:|K:|%)", re.I)
MAQAM_TONIC = {
    "kurd": ("D", "m"), "hijaz": ("D", "m"), "nahawand": ("D", "m"),
    "bayati": ("D", "m"), "saba": ("D", "m"), "huzam": ("E", "m"),
    "rast": ("C", ""), "ajam": ("Bb", ""), "jiharkah": ("F", ""),
}

# Optional phrase seeds.  The bank is read by this script, never pasted into
# the agent's context.  Seeds only add stdout lines; they never touch the
# intake JSON or the skeleton.
MAQAM_MODE_HINT = {
    "kurd": "kurd-like",
    "hijaz": "hijaz-like",
    "rast": "rast-like",
    "nahawand": "nahawand-like",
    "bayati": "bayati-like",
}
SEED_MAX_BYTES = 400
SEED_MAX_PHRASES = 3
SEED_MAX_PHRASE_BYTES = 130

KIND_MAP = {
    "intro": "intro", "opening": "intro",
    "verse": "verse", "v": "verse",
    "chorus": "chorus", "refrain": "chorus",
    "interlude": "interlude", "break": "interlude", "instrumental": "interlude",
    "bridge": "bridge",
    "pre-chorus": "pre-chorus", "prechorus": "pre-chorus", "pre chorus": "pre-chorus",
    "outro": "outro", "ending": "outro", "coda": "outro",
    "end": "outro", "the end": "outro", "finale": "outro",
    "silence": "silence",
}


def strip_marks_for_count(text: str) -> str:
    return "".join(ch for ch in text if ch not in ALL_MARKS)


def _has_vowel(chunk: str) -> bool:
    return any(ch in VOWEL_MARKS for ch in chunk)


def _clean_chunk(chunk: str) -> str:
    # Keep letters and marks, drop punctuation and Latin characters.
    return "".join(ch for ch in chunk if ARABIC_LETTER_RE.match(ch) or ch in ALL_MARKS)


def syllabify_word(word: str) -> tuple[list[str], bool]:
    """Split one Arabic word into syllable-like chunks.

    Returns (chunks, estimated).  With tashkeel the chunks are faithful enough
    for alignment counting.  Without tashkeel the result is an estimate.
    """
    word = unicodedata.normalize("NFC", word)
    word = word.replace("\u0640", "")  # tatweel
    word = "".join(ch for ch in word if ch not in "\u06D6\u06D7\u06D8\u06D9\u06DA\u06DB\u06DC\u06DD\u06DE\u06DF\u06E0\u06E1\u06E2\u06E3\u06E4\u06E5\u06E6\u06E7\u06E8\u06E9\u06EA\u06EB\u06EC\u06ED")
    if not word:
        return [], False

    has_tashkeel = any(ch in VOWEL_MARKS for ch in word) or SUKUN in word or SHADDA in word
    if not has_tashkeel:
        # Unvocalized fallback: long vowels and consonant clusters.
        letters = [ch for ch in word if ARABIC_LETTER_RE.match(ch)]
        if not letters:
            return [], False
        long_vowels = sum(1 for ch in letters if ch in "اوىي")
        clusters = 0
        for a, b in zip(letters, letters[1:]):
            if a not in "اوىي" and b not in "اوىي":
                clusters += 1
        estimate = max(1, 1 + long_vowels + clusters // 2)
        estimate = min(estimate, max(1, len(letters) // 2 + 1))
        return [strip_marks_for_count(word)] * estimate, True

    # Each regex match ends at one diacritic.  A chunk may begin with a
    # diacritic when a shadda and its vowel were separated; merge those.
    pattern = re.compile(rf"[^{DIACRITIC_RANGE}]*[{DIACRITIC_RANGE}]")
    raw = []
    pos = 0
    for m in pattern.finditer(word):
        raw.append(m.group())
        pos = m.end()
    if pos < len(word):
        raw.append(word[pos:])

    chunks: list[str] = []
    for chunk in raw:
        chunk = _clean_chunk(chunk)
        if not chunk:
            continue
        if chunk[0] in ALL_MARKS and chunks:
            chunks[-1] += chunk
            continue
        if chunks and not _has_vowel(chunk):
            # A coda (sukun) belongs to the previous syllable.  An initial
            # alef/wasla chunk is kept because it is the first nucleus.
            chunks[-1] += chunk
        else:
            chunks.append(chunk)

    # A chunk that is only an initial alef/wasla is a syllable; a chunk that
    # is only a consonant with sukun at word start is not useful on its own.
    fixed = []
    for i, ch in enumerate(chunks):
        letters = [c for c in ch if ARABIC_LETTER_RE.match(c)]
        if not letters:
            continue
        if i == 0 and not _has_vowel(ch) and letters[0] not in "اأإآٱ":
            # Rare: word starts with a closed consonant cluster.  Attach it to
            # the next chunk if one exists.
            if len(chunks) > 1:
                chunks[1] = ch + chunks[1]
                continue
        fixed.append(ch)
    return fixed or [strip_marks_for_count(word)], False


def syllabify_line(text: str) -> tuple[list[str], int, bool]:
    """Return (syllable tokens, count, estimated) for a lyric line."""
    words = WORD_RE.findall(text)
    tokens = []
    estimated = False
    for word in words:
        chunks, est = syllabify_word(word)
        tokens.extend(chunks)
        estimated = estimated or est
    if not tokens:
        # Latin or mixed text: fall back to word count, marked estimated.
        latin = re.findall(r"[A-Za-z]+", text)
        tokens = latin
        estimated = True
    return tokens, len(tokens), estimated


def parse_style(block: str, profile: dict | None,
                target: dict | None = None) -> dict:
    raw = " ".join(line.strip() for line in block.splitlines() if line.strip())
    tags = [t.strip(" .") for t in re.split(r",|\n", raw) if t.strip(" .")]
    maqam = None
    mood = None
    tempo_hint = None
    mm = re.search(r"maqam\s+([A-Za-z\u0600-\u06FF-]+)", raw, re.I)
    if mm:
        maqam = mm.group(1).strip()
    mm = re.search(r"mood\s*[:=]\s*[\"“]([^\"”]+)[\"”]", raw, re.I)
    if mm:
        mood = mm.group(1).strip()
    mm = re.search(r"\b(\d{2,3})\s*(?:bpm|beats per minute)\b", raw, re.I)
    if mm:
        tempo_hint = int(mm.group(1))
    style = {
        "raw": raw,
        "tags": tags,
        "maqam": maqam,
        "mood": mood,
        "tempo_hint": tempo_hint,
        "vocal_tags": [],
        "instrument_tags": [],
        "mood_tags": [],
    }
    if maqam:
        low = maqam.lower().replace(" ", "")
        for name, (tonic, mode) in MAQAM_TONIC.items():
            if low.startswith(name):
                style["suggested_key"] = tonic + mode
                break
    vocal_words = ("vocal", "belting", "operatic", "melisma", "tarab", "enunciation",
                   "delivery", "backing", "singer", "chant", "male", "female")
    inst_words = ("guitar", "bass", "drum", "orchestr", "symphonic", "metal", "piano",
                  "strings", "oud", "qanun", "ney", "percussion", "synth")
    for tag in tags:
        low = tag.lower()
        if any(w in low for w in vocal_words):
            style["vocal_tags"].append(tag)
        if any(w in low for w in inst_words):
            style["instrument_tags"].append(tag)
    if mood:
        style["mood_tags"] = [m.strip() for m in re.split(r"[,/]", mood) if m.strip()]
    # A vocal-forward brief asks for a sparse mix under the singer.
    style["vocal_forward"] = bool(re.search(
        r"vocal[\s-]*forward|voice[\s-]*led|voice[\s-]*forward|clean mix",
        raw, re.I))
    # The LoRA target profile, not the all-style corpus, sets the default pace.
    # A tempo in the brief still wins.
    target_defaults = (target or {}).get("defaults") or {}
    tempo = style["tempo_hint"]
    if tempo is None:
        tempo = target_defaults.get("tempo")
    if tempo is None and profile:
        tempo = int(profile["tempos"]["percentiles"]["p50"] or 90)
    if tempo is not None:
        style["tempo_default"] = int(tempo)
    style["meter_default"] = target_defaults.get("meter") or "4/4"
    return style


def slugify(name: str) -> str:
    s = unicodedata.normalize("NFKD", name)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = s.lower().strip()
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    return s or "section"


def known_kind(name: str) -> str | None:
    """Section kind for a recognised header name, or None if unknown."""
    low = name.lower().strip()
    for key, kind in KIND_MAP.items():
        if low == key or low.startswith(key + " ") or low.startswith(key + "-"):
            return kind
    if low.startswith("verse"):
        return "verse"
    if low.startswith("chorus"):
        return "chorus"
    return None


def normalize_kind(name: str) -> str:
    return known_kind(name) or "verse"


def line_length_outliers(records: list[dict], distance: int = 4,
                         limit: int = 6) -> list[dict]:
    """Lines at least `distance` syllables from the median, capped at `limit`."""
    counts = sorted(int(r.get("count") or 0) for r in records)
    if not counts:
        return []
    mid = len(counts) // 2
    med = (counts[mid] if len(counts) % 2
           else (counts[mid - 1] + counts[mid]) / 2)
    out = []
    for rec in records:
        count = int(rec.get("count") or 0)
        if abs(count - med) >= distance:
            out.append({"id": rec["id"], "count": count, "median": med})
    return out[:limit]


def normalized_lyric_text(text: str) -> str:
    """Text identity for the reuse hint: tashkeel stripped, spacing collapsed."""
    text = unicodedata.normalize("NFC", text or "")
    text = "".join(ch for ch in text if ch not in ALL_MARKS)
    return re.sub(r"\s+", " ", text).strip()


def est_bars_for(syllables: int, tempo: int | None = None, role: str | None = None) -> int:
    """Structural budget: one hemistich is four bars, one bayt is eight.

    A very short line (eight syllables or fewer) gets two bars, the other
    convention the corpus uses.  Tempo is kept in the signature for callers
    that already pass it, but it does not change the budget: the bar count
    keeps whole-bayt rules intact, and the meter and tempo set the pace.  With
    the target profile's default 2/4 at about 74 BPM, four bars are about
    6.5 seconds, which puts a 14-16 syllable line in the LoRA band.
    """
    return 2 if syllables <= 8 else 4


def _section_total_bars(sec: dict) -> int:
    """Bars a section contributes, including its instrumental head/tail."""
    return (int(sec.get("est_bars") or 0)
            + int(sec.get("instrumental_before") or 0)
            + int(sec.get("instrumental_after") or 0))


def _skeleton_bar_count(skeleton: dict) -> int:
    """Compiled bar count, counting a same_as section at its source's length."""
    by_id = {s.get("id"): s for s in skeleton.get("sections") or []}
    total = 0
    for sec in skeleton.get("sections") or []:
        if sec.get("same_as"):
            total += len((by_id.get(sec["same_as"]) or {}).get("bars") or [])
        else:
            total += len(sec.get("bars") or [])
    return total


def _section_records(sec: dict, line_by_id: dict) -> list[dict]:
    return [line_by_id[x] for x in sec.get("lines") or [] if x in line_by_id]


def _shared_sections(sections: list[dict]) -> tuple[list[dict], dict[str, list]]:
    """Split sections into primaries and the copies build_skeleton marks same_as.

    A later section with the same name, kind and line count copies the first
    one's bars at compile time, so its own bar budget is not counted twice.
    """
    seen: dict[str, dict] = {}
    primaries: list[dict] = []
    followers: dict[str, list[dict]] = {}
    for sec in sections:
        base = str(sec.get("name") or sec.get("key") or "").strip().lower()
        n_lines = len(sec.get("lines") or [])
        src = seen.get(base)
        if src and src["kind"] == sec.get("kind") and src["n"] == n_lines:
            followers.setdefault(src["key"], []).append(sec)
            continue
        seen[base] = {"key": sec["key"], "kind": sec.get("kind"), "n": n_lines}
        primaries.append(sec)
    return primaries, followers


def _sync_followers(followers: dict[str, list[dict]],
                    primaries: list[dict]) -> None:
    by_key = {s["key"]: s for s in primaries}
    for src_key, copies in followers.items():
        src = by_key.get(src_key)
        if not src:
            continue
        for sec in copies:
            sec["est_bars"] = int(src.get("est_bars") or 0)
            sec["instrumental_before"] = int(src.get("instrumental_before") or 0)
            sec["instrumental_after"] = int(src.get("instrumental_after") or 0)


def _refresh_section_bars(sections: list[dict], line_by_id: dict) -> None:
    for sec in sections:
        recs = _section_records(sec, line_by_id)
        if recs:
            sec["est_bars"] = sum(int(r.get("est_bars") or 0) for r in recs)


def fit_sections_to_bars(sections: list[dict], line_by_id: dict,
                         cap_bars: int) -> dict:
    """Keep the form under the lyric duration cap.

    The 0.371 s/letter figure is a ceiling, not a length to hit: a shorter form
    is fine and is left untouched.  Only a form that runs past the cap is
    trimmed, first by dropping instrumental bars, then by narrowing an
    intro/outro/bridge line from four bars to two.  Verse and chorus lines stay
    at four bars so the shatr and bayt rules hold, and a same_as copy follows
    its source.
    """
    primaries, followers = _shared_sections(sections)
    # A same_as copy is still a real section in the compiled score, so it
    # counts toward the total; it just follows its source's length.
    before = sum(_section_total_bars(s) for s in sections)
    over = before - int(cap_bars)
    summary = {
        "bars_before": before,
        "cap_bars": int(cap_bars),
        "trimmed": 0,
        "over": 0,
    }
    if not primaries or over <= 0:
        return summary
    # One phrase of slack is inside the inspector's 10% tolerance; trimming a
    # good form that close to the cap is worse than the tiny overshoot.
    need = over
    if need <= max(4, int(round(before * 0.10))):
        return summary
    for sec in primaries:
        for field in ("instrumental_after", "instrumental_before"):
            have = int(sec.get(field) or 0)
            take = min(have, need)
            if take:
                sec[field] = have - take
                need -= take
            if need <= 0:
                break
        if need <= 0:
            break
    if need > 0:
        for sec in reversed(primaries):
            if sec.get("lines"):
                continue
            minimum = 1 if sec.get("kind") == "silence" else 2
            have = int(sec.get("est_bars") or 0)
            take = min(max(0, have - minimum), need)
            if take:
                sec["est_bars"] = have - take
                need -= take
            if need <= 0:
                break
    if need > 0:
        flexible = []
        for sec in primaries:
            if (sec.get("kind") in ("verse", "chorus")
                    or sec["key"] in followers):
                continue
            for rec in _section_records(sec, line_by_id):
                if int(rec.get("est_bars") or 0) == 4:
                    flexible.append((sec, rec))
        flexible.sort(key=lambda pair: (
            int(pair[1].get("letters") or 0), str(pair[1].get("id") or "")))
        for _sec, rec in flexible:
            if need < 2:
                break
            rec["est_bars"] = 2
            need -= 2
        if flexible:
            _refresh_section_bars(primaries, line_by_id)
    summary["trimmed"] = over - max(0, need)
    summary["over"] = max(0, need)
    _sync_followers(followers, primaries)
    return summary


def load_phrase_bank(path: str) -> dict | None:
    """Load a phrase_bank/2 file, or None on any failure (skip silently)."""
    try:
        bank = load_json(path)
    except Exception:
        return None
    if not isinstance(bank, dict) or bank.get("schema") != "phrase_bank/2":
        return None
    if not isinstance(bank.get("phrases"), list):
        return None
    return bank


def _stable_choice(candidates: list[dict], line_id: str) -> dict | None:
    """Deterministic pick: sort by id, then a stable hash of the line id."""
    candidates = sorted(candidates, key=lambda p: str(p.get("id")))
    if not candidates:
        return None
    digest = hashlib.sha256(line_id.encode("utf-8")).digest()
    return candidates[int.from_bytes(digest[:8], "big") % len(candidates)]


def seed_for_line(rec: dict, phrases: list[dict],
                  maqam: str | None) -> tuple[dict, bool] | None:
    """Pick one optional seed for a lyric line, or None.

    Returns (phrase, mode_any).  Only 8-beat lines are seeded: the bank has 45
    eight-beat phrases and 3 sixteen-beat ones, and a 16-beat shatr must not be
    offered a mismatched 8-beat phrase.  The budget is bars x 4 because the
    skeleton is 4/4.
    """
    role = rec.get("role")
    budget = int(rec.get("est_bars") or 0) * 4
    if budget != 8:
        return None
    candidates = [
        p for p in phrases
        if p.get("cadence_class") == role
        and int(p.get("beats") or 0) == budget
        and p.get("fits_seed_budget", True)
        and int(p.get("phrase_bytes") or 0) <= SEED_MAX_PHRASE_BYTES
    ]
    if not candidates:
        return None
    mode_hint = MAQAM_MODE_HINT.get((maqam or "").lower())
    mode_any = False
    if mode_hint:
        matched = [p for p in candidates if p.get("mode_hint") == mode_hint]
        if matched:
            candidates = matched
        else:
            mode_any = True
    else:
        mode_any = True
    preferred = [p for p in candidates if p.get("register") in ("mid", "high")]
    if preferred:
        candidates = preferred
    phrase = _stable_choice(candidates, str(rec.get("id")))
    if phrase is None:
        return None
    return phrase, mode_any


def build_seed_block(out: dict, phrases: list[dict], limit: int) -> list[str]:
    """At most `limit` (cap 3) SEED lines, whole block <= 400 UTF-8 bytes."""
    limit = max(0, min(int(limit), SEED_MAX_PHRASES))
    if not limit or not phrases:
        return []
    maqam = ((out.get("style") or {}).get("maqam") or "").lower()
    lines: list[str] = []
    total = 0
    for rec in out.get("lines") or []:
        if len(lines) >= limit:
            break
        got = seed_for_line(rec, phrases, maqam)
        if not got:
            continue
        phrase, mode_any = got
        tag = " mode=any" if mode_any else ""
        line = (f"SEED {phrase['id']} {rec['role']} {int(phrase['beats'])}b"
                f"{tag} {phrase['phrase']}")
        size = len(line.encode("utf-8")) + 1
        if total + size > SEED_MAX_BYTES:
            break
        lines.append(line)
        total += size
    return lines


def _chord_root(degree: str, key_info: dict) -> str:
    midi, _letter, _norm = degree_to_midi(degree, key_info)
    name = midi_to_name(midi, prefer_flats=key_info["prefer_flats"])
    return re.sub(r"-?\d+$", "", name)


def chord_loop(key: str) -> list[str]:
    """A corpus-common one-chord-per-bar loop: i-iv-VI-V or I-vi-IV-V."""
    info = parse_key(key)
    if info["minor"]:
        specs = [("1", "m"), ("4", "m"), ("b6", ""), ("5", "")]
    else:
        specs = [("1", ""), ("6", "m"), ("4", ""), ("5", "")]
    return [_chord_root(deg, info) + quality for deg, quality in specs]


def _transpose_root(root: str, semitones: int, prefer_flats: bool) -> str:
    pc = (parse_key(root)["tonic_pc"] + semitones) % 12
    return re.sub(r"-?\d+$", "", midi_to_name(60 + pc, prefer_flats=prefer_flats))


def transpose_chord(symbol: str, semitones: int, prefer_flats: bool) -> str:
    """Transpose a chord root (and slash bass) by semitones, keeping quality."""
    if not semitones:
        return symbol
    m = re.match(r"^([A-G][#b]?)(.*)$", symbol)
    if not m:
        return symbol
    root, rest = m.group(1), m.group(2)
    if "/" in rest:
        quality, bass = rest.split("/", 1)
        return (_transpose_root(root, semitones, prefer_flats) + quality + "/"
                + _transpose_root(bass, semitones, prefer_flats))
    return _transpose_root(root, semitones, prefer_flats) + rest


def resolve_progression(target: dict | None, key: str,
                        progression: list[str] | None = None,
                        harmonic_rhythm: int | None = None,
                        maqam: str | None = None,
                        generic: bool = False,
                        ) -> tuple[list[str], int, str]:
    """Choose the skeleton's starting progression.

    An explicit ``--progression`` wins.  Otherwise a maqam-specific chord order
    is used when the profile has one (Kurd today); every other maqam keeps the
    first-appearance order.  ``generic=True`` restores that order, so the 0.2.8
    output stays reachable.  If the profile is missing, fall back to the old
    four-chord loop, clearly labelled.
    """
    fallback = chord_loop(key)
    if progression:
        return progression, max(1, int(harmonic_rhythm or 2)), "explicit"
    defaults = (target or {}).get("defaults") or {}
    by_maqam = ((target or {}).get("progression_by_maqam") or {})
    entry = None
    if not generic and maqam:
        entry = by_maqam.get(str(maqam).lower())
    prog = None
    source = None
    rhythm_default = None
    if entry:
        prog = entry.get("progression")
        source = entry.get("source")
        rhythm_default = entry.get("harmonic_rhythm_bars")
    if not prog:
        prog = defaults.get("progression")
        source = defaults.get("progression_source")
        rhythm_default = defaults.get("harmonic_rhythm_bars")
    if prog:
        src_key = ((entry or {}).get("key")
                   or defaults.get("key") or "Dm")
        try:
            semitones = (parse_key(key)["tonic_pc"]
                         - parse_key(src_key)["tonic_pc"]) % 12
            prefer_flats = parse_key(key)["prefer_flats"]
        except Exception:
            semitones, prefer_flats = 0, True
        prog = [transpose_chord(str(ch), semitones, prefer_flats) for ch in prog]
        rhythm = max(1, int(harmonic_rhythm or rhythm_default or 2))
        return prog, rhythm, f"target:{source or 'target profile'}"
    return fallback, max(1, int(harmonic_rhythm or 1)), "fallback"


def bar_syllable_ranges(line_id: str, count: int, bars: int,
                        reserve: int = 0) -> list[str]:
    """Split a line's syllables over its bars, middle-weighted.

    The last bar of a line carries the breath, so it should not also take the
    extra syllable when another bar can.  18 syllables over 4 bars becomes
    ``4/5/5/4``, not ``5/4/4/5``.  ``reserve`` moves syllables off that last
    bar into the earlier ones; zero is the 0.2.8 result.
    """
    bars = max(1, min(bars, count))
    base, rem = divmod(count, bars)
    sizes = [base] * bars
    if rem:
        # Fill extras from the middle outward, never the last bar unless it is
        # the only bar.  rem < bars, so the last bar is always avoidable.
        order = (list(range(bars - 1)) if bars > 1 else [0])
        center = (bars - 1) / 2
        order.sort(key=lambda i: (abs(i - center), i))
        for i in order[:rem]:
            sizes[i] += 1
    if reserve and bars > 1:
        give = min(int(reserve), max(0, sizes[-1] - 1))
        if give:
            sizes[-1] -= give
            order = list(range(bars - 1))
            center = (bars - 1) / 2
            order.sort(key=lambda i: (abs(i - center), i))
            for n in range(give):
                sizes[order[n % len(order)]] += 1
    out, start = [], 1
    for n in sizes:
        if n:
            out.append(f"@{line_id}:{start}-{start + n - 1}")
            start += n
    return out


def build_plan_sections(out: dict, plan: dict, key: str,
                        loop: list[str], rhythm: int = 1,
                        recompose: set[str] | None = None,
                        reserve: int = 0) -> list[dict]:
    """Build Blueprint sections from a form_plan/1 document.

    The plan names the section order, bar budget, instrumental bars and any
    copy/tag structure.  Lyric lines come from the prompt's matching section;
    syllables are spread over the plan's vocal bars, not a fixed 4 per line.
    """
    rhythm = max(1, int(rhythm))
    recompose = recompose or set()
    line_by_id = {r["id"]: r for r in out.get("lines") or []}
    source_sections = out.get("sections") or []
    by_name = {s["key"]: s for s in source_sections}
    built: dict[str, dict] = {}
    sections: list[dict] = []

    for pos, p in enumerate(plan.get("sections") or []):
        sid = str(p.get("id") or f"section_{pos + 1}")
        kind = p.get("kind") or normalize_kind(p.get("source") or sid)
        src = by_name.get(p.get("source") or "")
        if src is None:
            src = next((s for s in source_sections if s["kind"] == kind), None)
        recs = [line_by_id[x] for x in (src["lines"] if src else [])]

        total_bars = int(p.get("bars") or 0)
        before = max(0, int(p.get("instrumental_before") or 0))
        # `pickup` is an extra leading instrumental bar (an anacrusis
        # placeholder).  It is added to the instrumental lead-in.
        before += max(0, int(p.get("pickup") or 0))
        after = max(0, int(p.get("instrumental_after") or 0))
        plan_vocal = max(0, int(p.get("vocal_bars") or 0))
        if total_bars <= 0:
            vocal_bars = plan_vocal or max(4, sum(r["est_bars"] for r in recs))
            total_bars = before + after + vocal_bars
        else:
            vocal_bars = max(0, total_bars - before - after)

        # Split the vocal bars across the lyric lines by syllable share.
        allocations: list[tuple[dict, int]] = []
        if recs and vocal_bars:
            total_syl = sum(r["count"] for r in recs) or 1
            remaining = vocal_bars
            for i, rec in enumerate(recs):
                if i == len(recs) - 1:
                    n = remaining
                else:
                    n = max(1, round(vocal_bars * rec["count"] / total_syl))
                    n = min(n, remaining - (len(recs) - i - 1))
                allocations.append((rec, n))
                remaining -= n

        bars: list[dict] = []

        def chord_at(index: int) -> str:
            return loop[(index // rhythm) % len(loop)]

        for _ in range(before):
            bars.append({"ch": chord_at(len(bars))})
        for rec, nbars in allocations:
            for rng in bar_syllable_ranges(rec["id"], rec["count"], nbars,
                                           reserve):
                bar = {"ch": chord_at(len(bars)), "syl": rng}
                bars.append(bar)
        while len(bars) < total_bars:
            bars.append({"ch": chord_at(len(bars))})
        # A plan may ask for one bar in a different meter (the reference has a
        # 1/4 bar inside a 2/4 bridge).
        for change in p.get("meter_changes") or []:
            at = int(change.get("bar") or 0) - 1
            if 0 <= at < len(bars) and change.get("meter"):
                bars[at]["meter"] = change["meter"]
        if p.get("metric_break"):
            at = int(p["metric_break"].get("bar") or 0) - 1
            if 0 <= at < len(bars) and p["metric_break"].get("meter"):
                bars[at]["meter"] = p["metric_break"]["meter"]

        entry = {"id": sid, "kind": kind, "bars": bars}
        if p.get("cues"):
            entry["cues"] = p["cues"]
        if p.get("copy_from") and sid not in recompose and not p.get("recompose"):
            src_id = str(p["copy_from"])
            src_sec = built.get(src_id)
            if src_sec:
                src_len = len(src_sec["bars"])
                tag_from = int(p.get("tag_from_bar") or (total_bars + 1))
                for i in range(min(total_bars, len(bars))):
                    # Bars before the tag copy the source one-for-one; the tag
                    # wraps the source's bars so the model has a concrete
                    # starting point it can override.  The target section's
                    # own syl/meter win: a recomposed final chorus must be able
                    # to carry its own words, not the source's line references.
                    j = i if i < tag_from - 1 and i < src_len else i % src_len
                    source_bar = src_sec["bars"][j]
                    copied = {"from": src_id, "take": [j]}
                    if bars[i].get("meter"):
                        copied["meter"] = bars[i]["meter"]
                    if bars[i].get("syl") is not None:
                        copied["syl"] = bars[i]["syl"]
                    elif source_bar.get("syl") is not None:
                        copied["syl"] = source_bar["syl"]
                    bars[i] = copied
        sections.append(entry)
        built[sid] = entry
    return sections


def build_skeleton(out: dict, target: dict | None = None,
                   form_plan: dict | None = None,
                   loop: list[str] | None = None,
                   rhythm: int = 1,
                   recompose: set[str] | None = None,
                   generic_progression: bool = False,
                   cadence_reserve: int = 0,
                   ins_under_vocal: float | None = None) -> dict:
    """Fill the mechanical parts: sections, bars, ch, and syl ranges."""
    recompose = recompose or set()
    style = out.get("style") or {}
    key = style.get("suggested_key") or "Dm"
    if loop is None:
        loop, rhythm, _ = resolve_progression(
            target, key, maqam=style.get("maqam"),
            generic=generic_progression)
    rhythm = max(1, int(rhythm))
    targets = dict(DEFAULT_TARGETS)
    vocal_range = None
    if target:
        defaults = target.get("defaults") or {}
        bands = target.get("bands") or {}
        if defaults.get("vocal_span_max") is not None:
            targets["vocal_span"] = int(defaults["vocal_span_max"])
        if (bands.get("call_response_min") or {}).get("min") is not None:
            targets["call_response"] = bands["call_response_min"]["min"]
        if style.get("vocal_forward"):
            targets["ins_under_vocal"] = VOCAL_FORWARD_INS_UNDER_VOCAL
        if defaults.get("vocal_range_default") or defaults.get("vocal_range"):
            vocal_range = list(defaults.get("vocal_range_default")
                               or defaults["vocal_range"])
    if ins_under_vocal is not None:
        # Write provenance too: a value only in meta.targets would be seen as
        # an owner edit and reported as TARGET edited by the inspector.
        targets["ins_under_vocal"] = ins_under_vocal
    meta = {
        "key": key,
        "maqam": (style.get("maqam") or "").lower() or None,
        "meter": style.get("meter_default") or "4/4",
        "tempo": style.get("tempo_default") or style.get("tempo_hint") or 90,
        "vocal_octave": 0,
        "targets": targets,
        # Provenance: what intake itself wrote.  The inspector compares
        # meta.targets against this plus DEFAULT_TARGETS, so the skill's own
        # vocal-forward cap is not mistaken for an owner edit.
        "intake_targets": dict(targets),
    }
    if vocal_range:
        meta["vocal_range"] = vocal_range
    if meta["maqam"] is None:
        meta.pop("maqam")

    if form_plan:
        sections = build_plan_sections(out, form_plan, key, loop, rhythm,
                                       recompose, cadence_reserve)
        return {"meta": meta, "motifs": {}, "sections": sections}

    line_by_id = {r["id"]: r for r in out.get("lines") or []}
    sections = []
    used_sources = {}
    for sec in out.get("sections") or []:
        # Only exact repeated names (Chorus, Chorus) share music.  Verse 1 and
        # Verse 2 are different verses even though both are "verse" sections.
        base = sec["name"].strip().lower()
        sec_lines = [line_by_id[x] for x in sec["lines"] if x in line_by_id]
        source = used_sources.get(base)
        if (source and source["kind"] == sec["kind"]
                and source["line_count"] == len(sec_lines)
                and sec["key"] not in recompose):
            entry = {
                "id": sec["key"],
                "kind": sec["kind"],
                "same_as": source["id"],
            }
            if sec_lines:
                entry["syl"] = [
                    rng
                    for rec in sec_lines
                    for rng in bar_syllable_ranges(rec["id"], rec["count"],
                                                   rec["est_bars"], cadence_reserve)
                ]
            sections.append(entry)
            continue

        bars = []
        if sec_lines:
            # The duration fit pads the intro head and outro tail with
            # instrumental bars.  Lyric lines keep their 2/4-bar budget.
            for _ in range(int(sec.get("instrumental_before") or 0)):
                idx = len(bars)
                bars.append({"ch": loop[(idx // rhythm) % len(loop)]})
            for rec in sec_lines:
                ranges = bar_syllable_ranges(rec["id"], rec["count"],
                                             rec["est_bars"], cadence_reserve)
                for rng in ranges:
                    idx = len(bars)
                    bars.append({"ch": loop[(idx // rhythm) % len(loop)], "syl": rng})
            for _ in range(int(sec.get("instrumental_after") or 0)):
                idx = len(bars)
                bars.append({"ch": loop[(idx // rhythm) % len(loop)]})
        else:
            total = max(1, _section_total_bars(sec))
            for i in range(total):
                bars.append({"ch": loop[(i // rhythm) % len(loop)]})
        if bars and sec["kind"] == "outro":
            tonic = re.sub(r"-?\d+$", "",
                           midi_to_name(parse_key(key)["tonic_midi"],
                                        prefer_flats=parse_key(key)["prefer_flats"]))
            bars[-1]["ch"] = tonic + ("m" if parse_key(key)["minor"] else "")
        sections.append({
            "id": sec["key"],
            "kind": sec["kind"],
            "bars": bars,
        })
        used_sources[base] = {"id": sec["key"], "kind": sec["kind"],
                              "line_count": len(sec_lines)}

    return {"meta": meta, "motifs": {}, "sections": sections}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--in", dest="inp", required=True, help="prompt file, or - for stdin")
    ap.add_argument("-o", "--out", default="intake.json")
    ap.add_argument("--profile", default=None,
                    help="corpus_profile.json (default: ../assets/corpus_profile.json)")
    ap.add_argument("--target-profile", default=None,
                    help="target_profile.json (default: ../assets/target_profile.json)")
    ap.add_argument("--skeleton", default=None,
                    help="write the mechanical Blueprint skeleton here "
                         "(default: blueprint_skeleton.json beside -o)")
    ap.add_argument("--form-plan", default=None,
                    help="form_plan/1 JSON: section order, bar budgets, "
                         "instrumental bars and copy/tag structure")
    ap.add_argument("--recompose", action="append", default=[], metavar="SECTION_ID",
                    help="emit a normal (bars + syl) section instead of same_as "
                         "for this section id; repeat or comma-separate ids")
    ap.add_argument("--progression", default=None,
                    help="space/comma-separated chord symbols for the skeleton, "
                         "e.g. \"Dm C Bb Gm Am F A Gm7\" (default: target profile)")
    ap.add_argument("--harmonic-rhythm", type=int, default=None,
                    help="bars per chord (default: profile, 2; explicit "
                         "progression default: 2)")
    ap.add_argument("--generic-progression", action="store_true",
                    help="use the profile's generic first-appearance order, "
                         "not the maqam-specific one (restores 0.2.8)")
    ap.add_argument("--cadence-reserve", type=int, default=0, metavar="N",
                    help="move N syllables (0-2, default 0) off each line's "
                         "last bar to leave room for the breath")
    ap.add_argument("--ins-under-vocal", type=float, default=None, metavar="X",
                    help="vocal-forward ins-under-vocal cap, clamped 0.05-0.5")
    ap.add_argument("--no-fit-duration", action="store_true",
                    help="keep the header-derived skeleton; do not trim it "
                         "to the lyric duration cap")
    ap.add_argument("--seeds", type=int, default=0,
                    help="print at most N optional phrase seeds (0=off, cap 3)")
    ap.add_argument("--phrase-bank", default=None,
                    help="phrase_bank.json (default: ../assets/phrase_bank.json)")
    ap.add_argument("--json", action="store_true", help="print full JSON to stdout")
    ap.add_argument("--pretty", action="store_true")
    args = ap.parse_args()

    if args.inp == "-":
        text = sys.stdin.read()
    else:
        with open(args.inp, encoding="utf-8") as f:
            text = f.read()
    text = text.replace("\r\n", "\n").replace("\r", "\n")

    profile_path = args.profile or os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "..", "assets", "corpus_profile.json")
    profile = None
    if os.path.exists(profile_path):
        try:
            profile = load_json(profile_path)
        except Exception:
            profile = None

    target_path = args.target_profile or os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "..", "assets",
        "target_profile.json")
    target = None
    if os.path.exists(target_path):
        try:
            target = load_json(target_path)
        except Exception:
            target = None

    form_plan = None
    if args.form_plan:
        try:
            form_plan = load_json(args.form_plan)
        except Exception as exc:
            print(f"bad form plan {args.form_plan}: {exc}", file=sys.stderr)
            return 2
        if form_plan.get("schema") not in (None, "form_plan/1"):
            print(f"unsupported form plan schema: {form_plan.get('schema')}",
                  file=sys.stderr)
            return 2

    recompose = {s.strip() for arg in args.recompose
                 for s in arg.split(",") if s.strip()}
    if form_plan:
        recompose |= {str(p.get("id")) for p in form_plan.get("sections") or []
                      if p.get("recompose") and p.get("id")}

    progression = None
    if args.progression:
        tokens = [t for t in re.split(r"[\s,]+", args.progression.strip()) if t]
        try:
            progression = [validate_chord(t) for t in tokens]
        except CompileError as exc:
            print(f"bad progression: {exc}", file=sys.stderr)
            return 2
        if not progression:
            print("bad progression: no chord symbols", file=sys.stderr)
            return 2
    if args.harmonic_rhythm is not None and args.harmonic_rhythm < 1:
        print("bad --harmonic-rhythm: must be 1 or more bars per chord",
              file=sys.stderr)
        return 2

    lines = text.split("\n")
    first_header = None
    for i, line in enumerate(lines):
        if HEADER_RE.match(line):
            first_header = i
            break
    style_block = "\n".join(lines[:first_header] if first_header is not None else [])
    style = parse_style(style_block, profile, target)
    tempo = style.get("tempo_default") or style.get("tempo_hint") or 90

    sections = []
    line_records = []
    current = None
    seen_slugs: dict[str, int] = {}

    def start_section(name: str, cues: str):
        nonlocal current
        base = slugify(name)
        seen_slugs[base] = seen_slugs.get(base, 0) + 1
        key = base if seen_slugs[base] == 1 else f"{base}_{seen_slugs[base]}"
        current = {
            "index": len(sections),
            "name": name.strip(),
            "key": key,
            "kind": normalize_kind(name),
            "_unknown_kind": known_kind(name) is None,
            "cues": (cues or "").strip(),
            "lines": [],
            "couplets": 0,
            "syllables": 0,
            "est_bars": 0,
            "instrumental_before": 0,
            "instrumental_after": 0,
        }
        sections.append(current)

    for raw_line in lines[(first_header or 0):] if first_header is not None else []:
        line = raw_line.strip()
        if not line:
            continue
        if STOP_RE.match(line):
            break
        hm = HEADER_RE.match(line)
        if hm:
            start_section(hm.group(1), hm.group(2) or "")
            continue
        if current is None:
            start_section("Verse", "")
        # Ignore pure separators, but keep the lyric text itself.
        if re.fullmatch(r"[-—–_.…\s]+", line):
            continue
        # A trailing ellipsis is the transcriber's usual mark for the second
        # half of a bayt.  Capture it before stripping punctuation.
        ellipsis = bool(re.search(r"(?:\.{2,}|…)\s*$", line))
        text_line = re.sub(r"(?:\.{2,}|…)\s*$", "", line).strip()
        if not text_line:
            continue
        tokens, count, estimated = syllabify_line(text_line)
        idx = len(current["lines"]) + 1
        line_id = f"{current['key']}.L{idx}"
        rec = {
            "id": line_id,
            "section": current["key"],
            "section_name": current["name"],
            "index": idx,
            "text": text_line,
            "syllables": tokens,
            "count": count,
            "letters": arabic_letters(text_line),
            "estimated": estimated,
            "ellipsis": ellipsis,
            "role": None,
            "bayt": (idx + 1) // 2,
            "est_bars": est_bars_for(count, tempo),
        }
        current["lines"].append(line_id)
        current["syllables"] += count
        current["est_bars"] += rec["est_bars"]
        line_records.append(rec)

    # An unknown header with no lyric lines (e.g. [End], [Fin]) is not a
    # verse: the compiler would demand whole bayts of it.  Last -> outro,
    # otherwise interlude.  Sections with lyric lines keep the verse default.
    for pos, sec in enumerate(sections):
        if sec.pop("_unknown_kind", False) and not sec["lines"]:
            sec["kind"] = "outro" if pos == len(sections) - 1 else "interlude"

    for sec in sections:
        sec["line_count"] = len(sec["lines"])
        sec["couplets"] = sec["line_count"] // 2
        # Prefer the ellipsis mark; if the section has none, alternate.  Either
        # way a bayt is a sadr followed by an ajuz, never two lines of the
        # same role.
        sec_records = [r for r in line_records if r["section"] == sec["key"]]
        has_ellipsis = any(r.get("ellipsis") for r in sec_records)
        for pos, rec in enumerate(sec_records):
            if has_ellipsis:
                rec["role"] = "ajuz" if rec.get("ellipsis") else "sadr"
            else:
                rec["role"] = "sadr" if pos % 2 == 0 else "ajuz"
            rec["bayt"] = pos // 2 + 1
            rec["est_bars"] = est_bars_for(rec["count"], tempo, rec["role"])
        sec["est_bars"] = sum(r["est_bars"] for r in sec_records)
        if sec["kind"] in ("intro", "outro", "interlude"):
            empty_bars = {"interlude": 2, "silence": 1}.get(sec["kind"], 4)
            if sec["lines"]:
                # A short intro/outro still wants four bars; make up the
                # difference with instrumental bars so the section's budget
                # matches the bars the skeleton actually builds.
                deficit = max(0, 4 - sec["est_bars"])
                sec["instrumental_after"] += deficit
                sec["est_bars"] += deficit
            else:
                sec["est_bars"] = empty_bars
        if sec["kind"] in ("chorus", "verse") and sec["est_bars"] < 4:
            sec["est_bars"] = 4
        sec["bayts"] = sum(1 for r in sec_records if r["role"] == "ajuz")

    # The score length is capped by the words (arabmaqamrock): N Arabic
    # letters at 0.371 sung seconds per letter, converted to bars at this
    # meter and tempo.  A shorter form is fine; an explicit plan is left alone.
    meter_text = style.get("meter_default") or "4/4"
    letters_total = sum(int(r.get("letters") or 0) for r in line_records)
    budget = duration_budget(letters_total, tempo, meter_text)
    fit_mode = "form_plan" if form_plan else (
        "off" if args.no_fit_duration else "auto")
    bars_before = sum(_section_total_bars(s) for s in sections)
    line_by_id = {r["id"]: r for r in line_records}
    if fit_mode == "auto" and letters_total:
        fit = fit_sections_to_bars(sections, line_by_id, budget["cap_bars"])
    else:
        fit = {"bars_before": bars_before, "cap_bars": budget["cap_bars"],
               "trimmed": 0, "over": 0}
    budget.update({
        "fit": fit_mode,
        "skeleton_bars_before": fit["bars_before"],
        "skeleton_bars": sum(_section_total_bars(s) for s in sections),
        "trimmed": fit["trimmed"],
        "over": fit["over"],
    })

    totals = {
        "lines": len(line_records),
        "bayts": sum(1 for r in line_records if r["role"] == "ajuz"),
        "syllables": sum(r["count"] for r in line_records),
        "letters": letters_total,
        "est_bars": sum(_section_total_bars(s) for s in sections),
        "sections": len(sections),
        "estimated_lines": sum(1 for r in line_records if r["estimated"]),
    }
    reference = {}
    if profile:
        p = profile["percentiles"]
        reference = {
            "tempo_p50": profile["tempos"]["percentiles"]["p50"],
            "bars_per_song_p50": p["bars_per_song"]["p50"],
            "vocal_span_p50": p["vocal_span"]["p50"],
            "onsets_per_beat_p50": p["onsets_per_beat"]["p50"],
            "rest_ratio_p50": p["rest_ratio"]["p50"],
            "chorus_lift_p50": p["chorus_lift_semitones"]["p50"],
            "section_lengths_p50": {
                k: v["p50"] for k, v in profile["sections"]["lengths"].items()
            },
            "top_forms": [f["form"] for f in profile["sections"]["forms"][:4]],
        }
    target_reference = {}
    if target:
        lengths = ((target.get("metrics") or {}).get("section_lengths") or {})
        if lengths.get("values"):
            target_reference = {
                "form": {k: v.get("median") for k, v in lengths["values"].items()},
                "status": lengths.get("status"),
                "n": lengths.get("n"),
                "source": target.get("source"),
            }

    out = {
        "style": style,
        "sections": sections,
        "lines": line_records,
        "totals": totals,
        "duration": budget,
        "reference": reference,
        "target_reference": target_reference,
    }
    outliers = line_length_outliers(line_records)
    if outliers:
        out["outliers"] = outliers
    if form_plan:
        out["form_plan"] = form_plan

    skeleton_path = args.skeleton or os.path.join(
        os.path.dirname(os.path.abspath(args.out)), "blueprint_skeleton.json")
    key = style.get("suggested_key") or "Dm"
    loop, rhythm, progression_source = resolve_progression(
        target, key, progression, args.harmonic_rhythm,
        maqam=style.get("maqam"), generic=args.generic_progression)
    if not 0 <= args.cadence_reserve <= 2:
        ap.error("--cadence-reserve must be 0, 1 or 2")
    ins_cap = None
    if args.ins_under_vocal is not None:
        ins_cap = min(0.5, max(0.05, args.ins_under_vocal))
    skeleton = build_skeleton(out, target, form_plan, loop=loop, rhythm=rhythm,
                              recompose=recompose,
                              generic_progression=args.generic_progression,
                              cadence_reserve=args.cadence_reserve,
                              ins_under_vocal=ins_cap)
    actual_bars = _skeleton_bar_count(skeleton)
    totals["est_bars"] = actual_bars
    budget["skeleton_bars"] = actual_bars
    budget["bars_delta"] = actual_bars - int(budget["cap_bars"])
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2, sort_keys=False)
        f.write("\n")
    with open(skeleton_path, "w", encoding="utf-8") as f:
        # The skeleton is machine-read; compact JSON keeps the agent's context
        # small while staying valid and easy to diff by section.
        json.dump(skeleton, f, ensure_ascii=False, separators=(",", ":"))
        f.write("\n")

    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=2 if args.pretty else None))
        return 0

    print(f"STYLE maqam={style.get('maqam')} mood={style.get('mood')!r} tempo={tempo}")
    print(f"SECTIONS {totals['sections']}  LINES {totals['lines']}  "
          f"BAYTS {totals['bayts']}  SYLLABLES {totals['syllables']}  "
          f"EST_BARS {totals['est_bars']}")
    fit_note = ""
    if fit_mode == "form_plan":
        fit_note = "  [form plan]"
    elif fit_mode == "off":
        fit_note = "  [duration cap off]"
    elif budget["over"]:
        fit_note = f"  [over cap by {budget['over']} bars]"
    elif budget["trimmed"]:
        fit_note = f"  [trimmed {budget['trimmed']} bars]"
    print(f"DURATION letters={budget['letters']}  "
          f"cap={budget['cap_seconds']:.0f} s "
          f"({budget['cap_minutes']:.1f} min)  "
          f"p95={budget['p95_seconds']:.0f} s  "
          f"bars={budget['skeleton_bars']} "
          f"(cap {budget['cap_bars']}, was "
          f"{budget['skeleton_bars_before']}){fit_note}")
    print(f"SKELETON {skeleton_path}  (fill voc/ins/ch/syl; ch is a starting progression)")
    if progression_source.startswith("target:"):
        src = progression_source.split(":", 1)[1]
        print(f"CHORDS {len(loop)} target chords, {rhythm}-bar rhythm (from {src})")
    elif progression_source == "explicit":
        print(f"CHORDS {len(loop)} chords from --progression, {rhythm}-bar rhythm")
    else:
        print("CHORDS fallback loop (target profile missing); pass --progression "
              "or --target-profile")
    if args.cadence_reserve:
        print(f"CADENCE last bar of each line gives up {args.cadence_reserve} "
              "syllable(s)")
    for sec in sections:
        total_bars = _section_total_bars(sec)
        pad = total_bars - int(sec["est_bars"])
        pad_text = f" (+{pad} inst)" if pad else ""
        print(f"\n[{sec['name']}] key={sec['key']} kind={sec['kind']} "
              f"lines={sec['line_count']} bayts={sec['bayts']} syl={sec['syllables']} "
              f"bars~{total_bars}{pad_text}")
        if sec["cues"]:
            print(f"  cues: {sec['cues']}")
        for lid in sec["lines"]:
            r = next(x for x in line_records if x["id"] == lid)
            est = " estimated" if r["estimated"] else ""
            print(f"  {r['id']:18s} {r['role']:4s} bayt {r['bayt']} "
                  f"{r['count']:3d} syl  ~{r['est_bars']} bars{est}  {r['text'][:60]}")
    for item in outliers:
        print(f"INFO outlier {item['id']} {item['count']} syl vs median "
              f"{item['median']:g}")
    same_as = {str(s.get("id")) for s in skeleton.get("sections") or []
               if s.get("same_as")}
    seen_text: dict[str, dict] = {}
    hints: list[str] = []
    for rec in line_records:
        key = normalized_lyric_text(rec.get("text") or "")
        if not key:
            continue
        first = seen_text.get(key)
        if first is None:
            seen_text[key] = rec
        elif first["section"] != rec["section"] and rec["section"] not in same_as:
            hints.append(f"REUSE HINT {rec['id']} repeats {first['id']}")
    for line in hints[:6]:
        print(line)
    meter_text = skeleton["meta"].get("meter", "4/4")
    mm = re.match(r"(\d+)/(\d+)", str(meter_text))
    beats_per_bar = (int(mm.group(1)) * 4 / int(mm.group(2))) if mm else 4.0
    total_seconds = totals["est_bars"] * beats_per_bar * 60.0 / max(1, tempo)
    line_seconds = total_seconds / totals["lines"] if totals["lines"] else None
    syl_per_second = (totals["syllables"] / total_seconds
                      if total_seconds and totals["syllables"] else None)
    print(f"\nPACE meter={meter_text} tempo={tempo}  "
          f"~{line_seconds:.1f} s/line  ~{total_seconds:.0f} s "
          f"({total_seconds / 60.0:.1f} min)  "
          f"{syl_per_second:.2f} syl/s")
    if target:
        bands = target.get("bands") or {}
        pace = bands.get("syllables_per_second") or {}
        if pace.get("min") is not None:
            print(f"  target pace {pace['min']}-{pace['max']} syl/s "
                  f"(provisional, from {', '.join(target.get('source') or [])})")
        line_band = bands.get("seconds_per_lyric_line") or {}
        if (line_seconds is not None and line_band.get("min") is not None
                and line_seconds < line_band["min"]):
            advice = pace_fix(line_seconds, tempo,
                              (int(mm.group(1)), int(mm.group(2))),
                              line_band["min"])
            print(f"  PACE {line_seconds:.2f} s/line is below the "
                  f"{line_band['min']}-{line_band.get('max')} band: {advice}")
        if target_reference.get("form"):
            form = " ".join(f"{k} {v}" for k, v in target_reference["form"].items())
            print(f"  target form (n={target_reference.get('n')}, "
                  f"{target_reference.get('status')}): {form}")
            print("  pass --form-plan to use a form other than the prompt's headers")
    if reference:
        print(f"\nREFERENCE tempo p50={reference['tempo_p50']}  "
              f"bars p50={reference['bars_per_song_p50']}  "
              f"span p50={reference['vocal_span_p50']}  "
              f"onsets/beat p50={reference['onsets_per_beat_p50']}  "
              f"lift p50={reference['chorus_lift_p50']}")
        print("  section p50: " + ", ".join(f"{k} {v}" for k, v in reference["section_lengths_p50"].items()))
    if args.seeds > 0:
        bank_path = args.phrase_bank or os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "..", "assets",
            "phrase_bank.json")
        bank = load_phrase_bank(bank_path)
        if bank:
            for line in build_seed_block(out, bank.get("phrases") or [], args.seeds):
                print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
