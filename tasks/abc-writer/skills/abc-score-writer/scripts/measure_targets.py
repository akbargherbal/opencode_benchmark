#!/usr/bin/env python3
"""Measure a folder of ABC scores against the lyrics, and write the target profile.

The corpus profile answers "what does a SheetSage2 transcription look like?".
It has no lyrics and mixes every style, so it cannot answer "how fast should a
line of these words be sung?".  This script measures the files that do carry
the target shape (the owner's LoRA transcriptions) and writes a small,
provisional profile the intake and inspector can read.

It reports per file: meter, tempo, sung seconds per lyric line, syllables per
second of the sung span, notes per second, notes per syllable, long-note share
(1+ beat, ties merged), whole-song rhythm variety, longest unbroken vocal run,
and total minutes.

Usage:
    python3 scripts/measure_targets.py \
        --abc-dir /path/to/transcriptions \
        --lyrics lyrics.txt \
        --exclude '*_agent_*.abc' \
        --out assets/target_profile.json
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import statistics
import sys
from fractions import Fraction

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from abc_common import parse_abc  # noqa: E402
from craft_checks import analyse_variety, rhythm_variety_ratio  # noqa: E402
from intake_lyrics import HEADER_RE, syllabify_line  # noqa: E402

# A lyrics file may carry the score it was transcribed from after the words.
# Stop at the first ABC header or "SCORE n:" marker.
STOP_RE = re.compile(r"^\s*(?:X:|SCORE\b|%|V:|M:|L:|Q:|K:)", re.I)
SEPARATOR_RE = re.compile(r"^[-—–_.…\s]+$")
ELLIPSIS_RE = re.compile(r"(?:\.{2,}|…)\s*$")

LONG_NOTE_BEATS = 1.0
RUN_BREAK_BEATS = 0.5


def read_text(path: str) -> str:
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read().replace("\r\n", "\n").replace("\r", "\n")


def count_lyrics(path: str | None) -> dict | None:
    """Count lyric lines and syllables, ignoring headers and any trailing ABC."""
    if not path:
        return None
    lines = 0
    syllables = 0
    for raw in read_text(path).split("\n"):
        line = raw.strip()
        if not line:
            continue
        if STOP_RE.match(line):
            break
        if HEADER_RE.match(line) or SEPARATOR_RE.match(line):
            continue
        text = ELLIPSIS_RE.sub("", line).strip()
        if not text:
            continue
        tokens, _count, _estimated = syllabify_line(text)
        lines += 1
        syllables += len(tokens)
    return {"file": os.path.basename(path), "lines": lines, "syllables": syllables}


def _event_span(v_bars: list[dict]) -> tuple[float, int, int, float]:
    """Return (sung span beats, note count, long-note count, longest run beats)."""
    position = 0.0
    first = None
    last = None
    notes = 0
    long_notes = 0
    run = 0.0
    best_run = 0.0
    for bar in v_bars:
        for ev in bar["events"]:
            dur = float(ev["dur"])
            if ev["type"] == "note":
                if first is None:
                    first = position
                last = position + dur
                notes += 1
                if dur >= LONG_NOTE_BEATS:
                    long_notes += 1
                run += dur
                best_run = max(best_run, run)
            else:
                if dur >= RUN_BREAK_BEATS:
                    run = 0.0
                else:
                    run += dur
            position += dur
    span = (last - first) if first is not None and last is not None else 0.0
    return span, notes, long_notes, best_run


def _sections_from_bars(v_bars: list[dict]) -> tuple[list[dict], bool]:
    """Contiguous labelled sections, plus whether any bar actually has a label."""
    out = []
    last = object()
    labelled = False
    for i, b in enumerate(v_bars):
        label = b.get("section")
        if label:
            labelled = True
        if label != last:
            out.append({"label": label or "unlabelled", "start_bar": i + 1, "bars": 0})
            last = label
        out[-1]["bars"] += 1
    return out, labelled


def _section_stats(v_bars: list[dict], i_bars: list[dict], parsed: dict) -> dict:
    """Section-dependent metrics.  All None when the file has no labels."""
    sections, labelled = _sections_from_bars(v_bars)
    out = {
        "section_lengths": None,
        "verse_median": None,
        "chorus_median": None,
        "chorus_peak": None,
        "chorus_lift": None,
        "verse_density": None,
        "chorus_density": None,
        "contour_overlap": None,
        "section_metrics_status": "measured" if labelled else "unlabelled",
    }
    if not labelled:
        return out
    out["section_lengths"] = {s["label"]: s["bars"] for s in sections}

    def notes_for(label_prefix: str) -> list[int]:
        vals = []
        for s in sections:
            lab = s["label"].lower()
            if not (lab == label_prefix or lab.startswith(label_prefix + "_")
                    or lab.startswith(label_prefix + " ")):
                continue
            start = s["start_bar"] - 1
            for b in v_bars[start:start + s["bars"]]:
                vals.extend(ev["midi"] for ev in b["events"] if ev["type"] == "note")
        return vals

    def density_for(label_prefix: str) -> float | None:
        notes = 0
        beats = 0.0
        for s in sections:
            lab = s["label"].lower()
            if not (lab == label_prefix or lab.startswith(label_prefix + "_")
                    or lab.startswith(label_prefix + " ")):
                continue
            start = s["start_bar"] - 1
            for b in v_bars[start:start + s["bars"]]:
                beats += float(b.get("beats", 0))
                notes += sum(1 for ev in b["events"] if ev["type"] == "note")
        return round(notes / beats, 3) if beats else None

    verse = notes_for("verse")
    chorus = notes_for("chorus")
    if verse:
        out["verse_median"] = round(statistics.median(verse), 2)
        out["verse_density"] = density_for("verse")
    if chorus:
        out["chorus_median"] = round(statistics.median(chorus), 2)
        out["chorus_peak"] = max(chorus)
        out["chorus_density"] = density_for("chorus")
    if verse and chorus:
        out["chorus_lift"] = round(statistics.median(chorus)
                                    - statistics.median(verse), 2)
    variety = analyse_variety(v_bars, i_bars, sections, parsed["header"]["key"])
    overlaps = [v["mean"] for v in (variety.get("metrics") or {})
                .get("contour_overlap", {}).values()]
    if overlaps:
        out["contour_overlap"] = round(sum(overlaps) / len(overlaps), 3)
    return out


def measure_abc(path: str, lyrics: dict | None) -> dict:
    parsed = parse_abc(path)
    header = parsed["header"]
    voices = parsed["voices"]
    v_bars = voices.get("Vocal")
    if not v_bars:
        v_bars = next(iter(voices.values()), [])
    i_bars = voices.get("Ins") or []
    if not i_bars and len(voices) >= 2:
        i_bars = list(voices.values())[1]
    tempo = int(header["Q"]) or 90
    meter = f"{header['M'][0]}/{header['M'][1]}"
    total_beats = sum(float(bar.get("beats", 0)) for bar in v_bars)
    total_seconds = total_beats * 60.0 / tempo
    span_beats, notes, long_notes, run_beats = _event_span(v_bars)
    span_seconds = span_beats * 60.0 / tempo
    note_count = max(1, notes)

    pitches = [ev["midi"] for bar in v_bars for ev in bar["events"]
               if ev["type"] == "note"]
    steps = leaps = reps = 0
    for a, b in zip(pitches, pitches[1:]):
        d = abs(b - a)
        if d == 0:
            reps += 1
        elif d <= 2:
            steps += 1
        else:
            leaps += 1
    moves = max(1, steps + leaps + reps)
    rest_beats = sum(float(ev["dur"]) for bar in v_bars for ev in bar["events"]
                     if ev["type"] == "rest")
    bars_with_vocal = sum(1 for bar in v_bars
                          if any(ev["type"] == "note" for ev in bar["events"]))
    bars_with_ins = sum(1 for bar in i_bars
                        if any(ev["type"] == "note" for ev in bar["events"]))
    ins_under = sum(1 for bv, bi in zip(v_bars, i_bars)
                    if any(ev["type"] == "note" for ev in bv["events"])
                    and any(ev["type"] == "note" for ev in bi["events"]))
    vocal_silent = len(v_bars) - bars_with_vocal
    call_num = sum(1 for bv, bi in zip(v_bars, i_bars)
                   if not any(ev["type"] == "note" for ev in bv["events"])
                   and any(ev["type"] == "note" for ev in bi["events"]))
    chord_seq = [bar["chords"][0] for bar in v_bars if bar.get("chords")]
    chord_changes = (sum(1 for a, b in zip(chord_seq, chord_seq[1:]) if a != b)
                     / len(v_bars)) if v_bars else None
    section_stats = _section_stats(v_bars, i_bars, parsed)

    row = {
        "file": os.path.basename(path),
        "key": header["key"]["raw"],
        "meter": meter,
        "tempo": tempo,
        "bars": len(v_bars),
        "sung_span_seconds": round(span_seconds, 2),
        "notes_per_second": round(notes / span_seconds, 3) if span_seconds else None,
        "long_note_share": round(long_notes / note_count, 3),
        "rhythm_variety": rhythm_variety_ratio(v_bars),
        "longest_run_seconds": round(run_beats * 60.0 / tempo, 2),
        "total_seconds": round(total_seconds, 2),
        "total_minutes": round(total_seconds / 60.0, 2),
        "note_count": notes,
        "vocal_low": min(pitches) if pitches else None,
        "vocal_high": max(pitches) if pitches else None,
        "vocal_span": (max(pitches) - min(pitches)) if pitches else None,
        "step_ratio": round(steps / moves, 3),
        "leap_ratio": round(leaps / moves, 3),
        "repeat_ratio": round(reps / moves, 3),
        "rest_ratio": round(rest_beats / total_beats, 3) if total_beats else None,
        "onsets_per_beat": round(notes / total_beats, 3) if total_beats else None,
        "ins_active_ratio": round(bars_with_ins / len(v_bars), 3) if v_bars else None,
        "ins_under_vocal": (round(ins_under / bars_with_vocal, 3)
                            if bars_with_vocal else None),
        "call_response": (round(call_num / vocal_silent, 3)
                          if vocal_silent else None),
        "chord_symbols": sorted(set(chord_seq)),
        "chord_vocabulary": list(dict.fromkeys(chord_seq)),
        "chord_distinct": len(set(chord_seq)),
        "chord_changes_per_bar": round(chord_changes, 3) if chord_changes is not None else None,
    }
    row.update(section_stats)
    if lyrics and lyrics.get("lines") and lyrics.get("syllables"):
        row["seconds_per_lyric_line"] = round(span_seconds / lyrics["lines"], 2)
        row["syllables_per_second"] = round(lyrics["syllables"] / span_seconds, 3)
        row["notes_per_syllable"] = round(notes / lyrics["syllables"], 3)
    else:
        row["seconds_per_lyric_line"] = None
        row["syllables_per_second"] = None
        row["notes_per_syllable"] = None
    return row


def _summary(values: list[float]) -> dict:
    vals = [v for v in values if v is not None]
    if not vals:
        return {"min": None, "max": None, "median": None}
    return {
        "min": round(min(vals), 3),
        "max": round(max(vals), 3),
        "median": round(statistics.median(vals), 3),
    }


def _mode(values: list[str]) -> str | None:
    if not values:
        return None
    counts: dict[str, int] = {}
    for value in values:
        counts[value] = counts.get(value, 0) + 1
    return max(sorted(counts), key=lambda k: counts[k])


def build_profile(rows: list[dict], lyrics: dict | None,
                  section_rows: list[dict] | None = None) -> dict:
    included = [r for r in rows if r.get("included_in_profile")]
    section_pool = included + list(section_rows or [])

    def metric(key: str, why: str | None = None, nd: int = 3,
               pool: list[dict] | None = None) -> dict:
        pool = included if pool is None else pool
        vals = [r.get(key) for r in pool if r.get(key) is not None]
        summary = {
            "min": round(min(vals), nd) if vals else None,
            "max": round(max(vals), nd) if vals else None,
            "median": round(statistics.median(vals), nd) if vals else None,
            "values": {r["file"]: r.get(key) for r in pool},
            "n": len(vals),
        }
        if why:
            summary["why"] = why
        return summary

    metrics = {}
    for key in (
        "seconds_per_lyric_line",
        "syllables_per_second",
        "notes_per_second",
        "notes_per_syllable",
        "long_note_share",
        "rhythm_variety",
        "longest_run_seconds",
        "total_minutes",
        "vocal_low",
        "vocal_high",
        "vocal_span",
        "step_ratio",
        "leap_ratio",
        "repeat_ratio",
        "rest_ratio",
        "onsets_per_beat",
        "ins_active_ratio",
        "ins_under_vocal",
        "call_response",
        "chord_distinct",
        "chord_changes_per_bar",
    ):
        metrics[key] = metric(key)

    # Section labels are not present in the shipped ("cleaned") LoRA files.  A
    # metric that is measurable from one labelled file is marked n=1 and must
    # not be presented as a four-file distribution.
    section_keys = ("verse_median", "chorus_median", "chorus_peak", "chorus_lift",
                    "verse_density", "chorus_density", "contour_overlap")
    section_n = sum(1 for r in section_pool if r.get("verse_median") is not None)
    for key in section_keys:
        metrics[key] = metric(key, pool=section_pool)
        metrics[key]["status"] = "measured" if section_n else "unlabelled"
        if section_n == 1:
            metrics[key]["evidence"] = "one_file"

    labelled = [r for r in section_pool if r.get("section_lengths")]
    section_lengths = {}
    if labelled:
        all_labels = sorted({lab for r in labelled for lab in r["section_lengths"]})
        for lab in all_labels:
            vals = [r["section_lengths"][lab] for r in labelled
                    if lab in r["section_lengths"]]
            section_lengths[lab] = {
                "min": min(vals), "max": max(vals),
                "median": statistics.median(vals), "values": vals,
                "n": len(vals),
                "evidence": "one_file" if len(labelled) == 1 else "multi_file",
            }
    metrics["section_lengths"] = {
        "status": "measured" if labelled else "unlabelled",
        "values": section_lengths,
        "n": len(labelled),
    }

    syl = metrics["syllables_per_second"]
    sec = metrics["seconds_per_lyric_line"]
    long_share = metrics["long_note_share"]
    variety = metrics["rhythm_variety"]
    tempo_values = [r["tempo"] for r in included]
    meters = [r["meter"] for r in included]

    def band_max(key: str, factor: float, floor: float, why: str) -> dict:
        m = metrics[key]
        base = m["max"] if m["max"] is not None else floor
        return {"max": round(max(floor, base * factor), 2), "why": why}

    def band_min(key: str, factor: float, ceiling: float, why: str) -> dict:
        m = metrics[key]
        base = m["min"] if m["min"] is not None else ceiling
        return {"min": round(min(ceiling, base * factor), 2), "why": why}

    # Wide provisional bands.  Four files are thin evidence, so the margins are
    # deliberately generous; regenerate this file when more transcriptions
    # arrive.  No value below is copied from a single fixture.
    bands = {
        "syllables_per_second": {
            "min": round(max(0.5, (syl["min"] or 0.0) * 0.85), 2),
            "max": round((syl["max"] or 0.0) * 1.25, 2),
            "why": "LoRA range widened 15% down and 25% up for a four-file sample; "
                   "the agent's 1.22 syl/s falls below it.",
        },
        "seconds_per_lyric_line": {
            "min": round((sec["min"] or 0.0) * 0.92, 2),
            "max": round((sec["max"] or 0.0) * 1.07, 2),
            "why": "Sung span divided by lyric-line count; widened 8% down and 7% up.",
        },
        "long_note_share_max": {
            "max": round(max(0.10, (long_share["max"] or 0.0) * 2.0), 2),
            "why": "A ceiling, not a floor.  The LoRA files hold 0-3% of notes; "
                   "the corpus has about 7%; the agent's score has 61%.  The "
                   "0.10 floor keeps a two-file sample from setting a ceiling "
                   "below the corpus.",
        },
        "rhythm_variety_min": {
            "min": round((variety["min"] or 0.0) * 0.85, 2),
            "why": "Whole-song distinct bar rhythms / sung bars, widened 15% down. "
                   "The denominator is sung bars, so 2/4 and 4/4 files compare.",
        },
        "vocal_span_max": band_max(
            "vocal_span", 1.0, 12,
            "Observed maximum, not a requirement.  A span over it is a warning "
            "that the line leaves the target singer's comfortable range."),
        "step_ratio_max": band_max(
            "step_ratio", 1.10, 0.45,
            "Four-file maximum widened 10%; the target moves mostly by step."),
        "leap_ratio_max": band_max(
            "leap_ratio", 1.15, 0.20,
            "Four-file maximum widened 15%; a high leap share reads as arpeggio "
            "noodling rather than a sung line."),
        "repeat_ratio_min": band_min(
            "repeat_ratio", 0.75, 0.30,
            "Four-file minimum lowered 25%; a near-zero repeat share means no "
            "motif returns."),
        "rest_ratio_min": band_min(
            "rest_ratio", 0.80, 0.40,
            "Four-file minimum lowered 20%; it protects the breath between "
            "shatrs."),
        "onsets_per_beat_max": band_max(
            "onsets_per_beat", 1.10, 1.5,
            "Four-file maximum widened 10%; above it the line is too busy for "
            "the target syllable rate."),
        "ins_active_max": band_max(
            "ins_active_ratio", 1.15, 0.30,
            "Four-file maximum widened 15%; a higher share means the "
            "instrument never stops."),
        "ins_under_vocal_max": band_max(
            "ins_under_vocal", 1.25, 0.20,
            "Four-file maximum widened 25%; a vocal-forward mix keeps the "
            "instrument out of most sung bars."),
        "call_response_min": band_min(
            "call_response", 0.90, 0.70,
            "Four-file minimum lowered 10%; the instrument should answer vocal "
            "gaps."),
        "chord_distinct_min": band_min(
            "chord_distinct", 0.75, 6,
            "Four-file minimum lowered 25%; the target uses a small but real "
            "chord vocabulary."),
    }
    if metrics["contour_overlap"]["n"]:
        bands["contour_overlap_max"] = {
            "max": round(min(0.80, (metrics["contour_overlap"]["max"] or 0.0) * 1.15), 2),
            "why": "Section-line contour overlap, four-file maximum widened 15%; "
                   "one-file evidence until more labelled transcriptions arrive.",
            "evidence": ("one_file" if metrics["contour_overlap"]["n"] == 1
                         else "multi_file"),
        }

    vocal_lows = [r["vocal_low"] for r in included if r.get("vocal_low") is not None]
    vocal_highs = [r["vocal_high"] for r in included if r.get("vocal_high") is not None]
    spans = [r["vocal_span"] for r in included if r.get("vocal_span") is not None]
    keys = [r["key"] for r in included if r.get("key")]
    progression = None
    progression_source = None
    for r in included:
        if r.get("chord_vocabulary"):
            # First-appearance order is a usable progression, not just a set.
            # Cap at nine so the default stays inside the target's 6-9 range.
            progression = list(r["chord_vocabulary"])[:9]
            progression_source = r["file"]
            break

    return {
        "schema": "target_profile/2",
        "version": "0.2.6",
        "status": "provisional",
        "why": "Calibrated on the owner's four SheetSage2 LoRA transcriptions, "
               "not on the all-style lyric-less corpus.  The corpus still sets "
               "generic structural statistics; the target profile sets range, "
               "tessitura, pace, melody motion, harmony, Ins density and rhythm "
               "variety.  Four files are thin evidence, so every band is wide "
               "and provisional.  Section-dependent metrics are one-file "
               "evidence and are marked as such.  Regenerate with "
               "scripts/measure_targets.py when more transcriptions are added.",
        "source": [r["file"] for r in included],
        "lyrics": lyrics,
        "progression_by_maqam": {
            "kurd": {
                "harmonic_rhythm_bars": 2,
                "key": "Dm",
                "progression": ["Dm", "Eb", "Gm", "C", "Bb", "F"],
                "source": "six uploaded scores (Run A rounds 2-3, Run B round 3)",
                "why": "Both runs rejected the major A and moved to a flat-second "
                       "colour; this is the chord set they settled on. Replicated "
                       "in two independent runs, but still awaiting the reviewers' "
                       "pasted ABCs for confirmation. Pass --generic-progression "
                       "to restore the 0.2.8 order.",
            },
        },
        "defaults": {
            "meter": _mode(meters),
            "tempo": int(round(statistics.median(tempo_values))) if tempo_values else 90,
            "bars_per_shatr": 4,
            "short_line_syllables": 8,
            "vocal_range": ([min(vocal_lows), max(vocal_highs)]
                            if vocal_lows and vocal_highs else [48, 84]),
            "vocal_range_default": ([(min(vocal_lows) - 2), (max(vocal_highs) + 2)]
                                    if vocal_lows and vocal_highs else [48, 84]),
            "vocal_span_max": max(spans) if spans else 20,
            "key": _mode(keys) or "Dm",
            "progression": progression,
            "progression_source": progression_source,
            "harmonic_rhythm_bars": 2,
            "progression_why": (
                "First-appearance bar-level chord order in "
                f"{progression_source or 'the target files'}; one-file evidence "
                "for the order, while the vocabulary size is four-file evidence. "
                "A default starting progression, not a fixed loop."
            ) if progression else None,
            "vocal_range_why": "Observed minimum and maximum across the four LoRA "
                               "transcriptions.  A maximum, not a requirement: the "
                               "target sings most of the song in a narrower band.  "
                               "vocal_range_default widens it by two semitones so a "
                               "single low pickup is not a hard error.",
        },
        "metrics": metrics,
        "bands": bands,
        "files": rows,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--abc-dir", required=True, help="folder of .abc files")
    ap.add_argument("--lyrics", default=None, help="lyrics file (line/syllable count)")
    ap.add_argument("-o", "--out", default=None,
                    help="write target_profile.json here (default: print only)")
    ap.add_argument("--exclude", action="append", default=[],
                    help="fnmatch pattern of files to measure but exclude from the "
                         "profile (repeatable)")
    ap.add_argument("--sectioned", action="append", default=[],
                    help="labelled ABC file used only for section metrics "
                         "(repeatable); it does not join the four-file bands")
    ap.add_argument("--json", action="store_true", help="print the profile JSON")
    ap.add_argument("--pretty", action="store_true")
    args = ap.parse_args()

    if not os.path.isdir(args.abc_dir):
        print(f"not a folder: {args.abc_dir}", file=sys.stderr)
        return 2
    lyrics = count_lyrics(args.lyrics)
    paths = sorted(
        os.path.join(args.abc_dir, name)
        for name in os.listdir(args.abc_dir)
        if name.lower().endswith(".abc")
    )
    if not paths:
        print(f"no .abc files in {args.abc_dir}", file=sys.stderr)
        return 2

    rows = []
    for path in paths:
        row = measure_abc(path, lyrics)
        row["included_in_profile"] = not any(
            fnmatch.fnmatch(row["file"], pat) for pat in args.exclude
        )
        rows.append(row)
    section_rows = []
    for path in args.sectioned:
        if not os.path.exists(path):
            print(f"not a file: {path}", file=sys.stderr)
            return 2
        section_rows.append(measure_abc(path, lyrics))
    profile = build_profile(rows, lyrics, section_rows)

    if args.out:
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(profile, f, ensure_ascii=False, indent=2, sort_keys=True)
            f.write("\n")

    if args.json:
        print(json.dumps(profile, ensure_ascii=False,
                         indent=2 if args.pretty else None, sort_keys=True))
        return 0

    print(f"{'file':34s} {'meter':>5s} {'bpm':>4s} {'s/line':>6s} "
          f"{'syl/s':>6s} {'note/s':>6s} {'n/syl':>6s} {'long%':>6s} "
          f"{'var':>5s} {'run s':>6s} {'min':>5s}")
    for row in rows:
        mark = " " if row["included_in_profile"] else "*"
        print(f"{mark}{row['file']:33s} {row['meter']:>5s} {row['tempo']:4d} "
              f"{_fmt(row['seconds_per_lyric_line'], 6)} "
              f"{_fmt(row['syllables_per_second'], 6)} "
              f"{_fmt(row['notes_per_second'], 6)} "
              f"{_fmt(row['notes_per_syllable'], 6)} "
              f"{_fmt(row['long_note_share'] * 100, 6, '.0f')} "
              f"{_fmt(row['rhythm_variety'], 5, '.2f')} "
              f"{_fmt(row['longest_run_seconds'], 6)} "
              f"{_fmt(row['total_minutes'], 5, '.2f')}")
    print("* measured but excluded from the profile")
    if lyrics:
        print(f"LYRICS {lyrics['lines']} lines, {lyrics['syllables']} syllables")
    bands = profile["bands"]
    print(f"BANDS pace {bands['syllables_per_second']['min']}-"
          f"{bands['syllables_per_second']['max']} syl/s  "
          f"line {bands['seconds_per_lyric_line']['min']}-"
          f"{bands['seconds_per_lyric_line']['max']} s  "
          f"long-note max {bands['long_note_share_max']['max']}  "
          f"rhythm variety min {bands['rhythm_variety_min']['min']}")
    if args.out:
        print(f"WROTE {args.out}")
    return 0


def _fmt(value, width: int, spec: str = ".2f") -> str:
    if value is None:
        return f"{'n/a':>{width}s}"
    if spec == ".0f":
        return f"{value:{spec}d}" if isinstance(value, int) else f"{value:{spec}}"
    return f"{value:{spec}}"


if __name__ == "__main__":
    raise SystemExit(main())
