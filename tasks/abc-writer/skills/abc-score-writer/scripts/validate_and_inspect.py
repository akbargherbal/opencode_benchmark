#!/usr/bin/env python3
"""Validate one two-voice ABC file and print a compact musical inspection.

This is the single source of truth: it runs abc2midi, parses every error and
warning from stdout/stderr, re-checks bar sums and voice alignment, and
measures the musical result.  It never edits the score.

Usage:
    python3 scripts/validate_and_inspect.py song.abc \
        --report song.report.json --validation song.validation.abc \
        --profile assets/corpus_profile.json
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from collections import Counter, defaultdict
from statistics import median

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from abc_common import (  # noqa: E402
    bar_has_notes, bar_rest_beats, bar_total_beats, dump_json, load_json,
    midi_to_name, pace_fix, parse_abc, scan_unrepresentable, targets_edited,
)
from craft_checks import analyse_craft, analyse_variety, load_thresholds  # noqa: E402


# Pitch classes relative to the tonic for a 12-tone approximation of each maqam.
MAQAM_DEGREES = {
    "kurd": {0, 1, 3, 5, 7, 8, 10},
    "nahawand": {0, 2, 3, 5, 7, 8, 10},
    "hijaz": {0, 1, 4, 5, 7, 8, 10},
    "bayati": {0, 1, 3, 5, 7, 8, 10},
    "rast": {0, 2, 4, 5, 7, 9, 10},
    "saba": {0, 1, 3, 6, 7, 8, 10},
    "huzam": {0, 1, 4, 5, 7, 8, 11},
    "ajam": {0, 2, 4, 5, 7, 9, 11},
}


def find_abc2midi(explicit: str | None = None) -> str | None:
    candidates = [
        explicit,
        os.environ.get("ABC2MIDI"),
        shutil.which("abc2midi"),
        os.path.expanduser("~/.local/bin/abc2midi"),
        "/tmp/opencode/abcmidi/root/usr/bin/abc2midi",
        "/usr/bin/abc2midi",
        "/usr/local/bin/abc2midi",
    ]
    for c in candidates:
        if c and os.path.exists(c) and os.access(c, os.X_OK):
            return c
    return None


def run_abc2midi(binary: str, path: str) -> dict:
    try:
        p = subprocess.run(
            [binary, path, "-o", os.devnull],
            capture_output=True, text=True, timeout=60,
        )
    except Exception as exc:
        return {"available": True, "error": str(exc), "errors": [], "warnings": [],
                "exit": None}
    out = (p.stdout or "") + "\n" + (p.stderr or "")
    errs, warns = [], []
    for line in out.splitlines():
        s = line.strip()
        if not s:
            continue
        if re.search(r"\berror\b", s, re.I):
            errs.append(s)
        elif re.search(r"\bwarning\b", s, re.I):
            warns.append(s)
    version = next((l.strip() for l in out.splitlines() if re.search(r"abc2midi", l, re.I)), "")
    return {
        "available": True,
        "version": version,
        "exit": p.returncode,
        "errors": errs,
        "warnings": warns,
        "stdout": out.strip(),
    }


def longest_vocal_run(bars: list[dict], tempo: int) -> dict:
    """Longest run of vocal notes without a rest of at least 0.5 beat."""
    run = 0.0
    best = 0.0
    notes = 0
    for bar in bars:
        for ev in bar["events"]:
            if ev["type"] == "note":
                run += float(ev["dur"])
                notes += 1
                best = max(best, run)
            else:
                if float(ev["dur"]) >= 0.5:
                    run = 0.0
                    notes = 0
                else:
                    run += float(ev["dur"])
    seconds = best * 60.0 / max(1, tempo)
    return {"beats": round(best, 2), "seconds": round(seconds, 2), "notes": notes}


def sung_span_seconds(bars: list[dict], tempo: int) -> float:
    """First vocal note onset to last vocal note end, in seconds."""
    position = 0.0
    first = None
    last = None
    for bar in bars:
        for ev in bar["events"]:
            dur = float(ev["dur"])
            if ev["type"] == "note":
                if first is None:
                    first = position
                last = position + dur
            position += dur
    if first is None or last is None:
        return 0.0
    return (last - first) * 60.0 / max(1, tempo)


def parse_w_melisma(path: str) -> dict | None:
    """Fallback melisma count from a validation ABC with w: lines."""
    try:
        lines = open(path, encoding="utf-8", errors="replace").read().splitlines()
    except Exception:
        return None
    notes = 0
    syl = 0
    saw = False
    pending_notes = 0
    for line in lines:
        s = line.strip()
        if not s or s.startswith(("%", "X:", "T:", "M:", "L:", "Q:", "V:", "K:")):
            if s.startswith("V:"):
                pending_notes = 0
            continue
        if s.startswith("w:"):
            toks = s[2:].split()
            syl += sum(1 for t in toks if t not in ("*", "_"))
            notes += pending_notes
            saw = True
            pending_notes = 0
            continue
        # A music line.  Strip chords and count note letters, not rests.
        music = re.sub(r'"[^"]*"', "", s)
        # A tied continuation (`F8-F2`) is the same sung note, not a new onset.
        n = 0
        tied = False
        for m in re.finditer(r"(?:\^\^|\^|__|_|=)?[A-Ga-g][,']*\d*(?:/\d+)?(-)?", music):
            if not tied:
                n += 1
            tied = bool(m.group(1))
        pending_notes += n
    if not saw or not syl:
        return None
    return {"notes": notes, "syllables": syl, "rate": notes / syl, "source": "w:"}


def novelty_report(abc_path: str, bank_path: str | None = None) -> dict | None:
    """Advisory corpus-novelty line, or None.

    The novelty check is optional and must never break inspection: a missing
    asset, a corrupt bank, an unknown maqam, or any exception means skip with
    no error and no extra output.  The bank header carries the threshold; no
    threshold is hardcoded here.
    """
    try:
        import novelty_check
        if bank_path is None:
            bank_path = os.path.join(
                os.path.dirname(os.path.abspath(__file__)), "..", "assets",
                "corpus_fingerprints.bin")
        line = novelty_check.check(abc_path, bank_path)
        if "status=close" in line:
            status = "close"
        elif "status=ok" in line:
            status = "ok"
        else:
            status = None
        return {"line": line, "status": status}
    except Exception:
        return None


def format_comparison(value, edge) -> tuple[str, str]:
    """Format a target comparison so equal 2-decimal strings never mislead.

    ``rest 0.23 < 0.23`` happened because 0.2296 and 0.2300 both round to
    ``0.23``.  Pass/fail still uses the full floats; only the display gains
    decimals until the two strings differ.
    """
    if isinstance(value, float) or isinstance(edge, float):
        v, e = float(value), float(edge)
        for places in (2, 3, 4, 6):
            value_txt, edge_txt = f"{v:.{places}f}", f"{e:.{places}f}"
            if value_txt != edge_txt:
                return value_txt, edge_txt
        return f"{v:.6f}", f"{e:.6f}"
    return str(value), str(edge)


def compact_bars(nums: list[int], cap: int = 6) -> str:
    """One-word bar list for a compact flag: `bars=3,7,11,+4`."""
    text = ",".join(str(n) for n in nums[:cap])
    if len(nums) > cap:
        text += f",+{len(nums) - cap}"
    return f"bars={text}"


def format_bars(nums: list[int], cap: int = 6) -> str:
    """Short bar list for a flag: `3, 7, 11` (+ `, +4 more`)."""
    shown = ", ".join(str(n) for n in nums[:cap])
    if len(nums) > cap:
        shown += f", +{len(nums) - cap} more"
    return shown


def motion_locations(v_bars: list[dict]) -> dict:
    """Per-bar counts of step/leap/repeat moves for flag locations.

    Moves are counted across bar and section boundaries, matching the global
    step/repeat/rest ratios; each move is charged to the bar holding its
    second note.  Bars with no repeated pitch and bars with no rest are also
    returned, because those are the bars to patch when repeat/rest flags fire.
    """
    seq = []
    for bi, bar in enumerate(v_bars):
        for ev in bar["events"]:
            if ev["type"] == "note":
                seq.append((bi + 1, int(ev["midi"])))
    counts = {"step": {}, "leap": {}, "repeat": {}}
    for (_, a), (bar_no, b) in zip(seq, seq[1:]):
        d = abs(b - a)
        key = "repeat" if d == 0 else "step" if d <= 2 else "leap"
        counts[key][bar_no] = counts.get(key, {}).get(bar_no, 0) + 1
    has_repeat = set(counts["repeat"])
    no_repeat = [bi + 1 for bi, bar in enumerate(v_bars)
                 if any(ev["type"] == "note" for ev in bar["events"])
                 and bi + 1 not in has_repeat]
    no_rest = [bi + 1 for bi, bar in enumerate(v_bars)
               if any(ev["type"] == "note" for ev in bar["events"])
               and all(ev["type"] != "rest" for ev in bar["events"])]
    return {"counts": counts, "no_repeat": no_repeat, "no_rest": no_rest}


def top_bars(counts: dict[int, int], cap: int = 6) -> list[int]:
    return [bar for bar, _ in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
            if bar][:cap]


def build_report(abc_path: str, validation: str | None, report_path: str | None,
                 profile_path: str | None, abc2midi_path: str | None,
                 strict: bool = False, craft_thresholds_path: str | None = None,
                 novelty_bank: str | None = None,
                 target_profile_path: str | None = None) -> dict:
    parsed = parse_abc(abc_path)
    hdr = parsed["header"]
    v_bars = parsed["voices"].get("Vocal", [])
    i_bars = parsed["voices"].get("Ins", [])
    if not v_bars:
        # Some external files may use another voice name; take the first two.
        names = list(parsed["voices"].keys())
        if len(names) >= 2:
            v_bars, i_bars = parsed["voices"][names[0]], parsed["voices"][names[1]]
    errors: list[str] = []
    warnings: list[str] = []
    if not v_bars or not i_bars:
        errors.append("expected two voices (Vocal and Ins)")
    if len(v_bars) != len(i_bars):
        errors.append(f"voice bar counts differ: {len(v_bars)} vocal vs {len(i_bars)} ins")

    total_bars = min(len(v_bars), len(i_bars))
    for idx, (bv, bi) in enumerate(zip(v_bars, i_bars)):
        if not bv.get("sum_ok", True):
            errors.append(f"bar {idx+1}: vocal sums to {bv.get('sum')} (needs {bv['beats']})")
        if not bi.get("sum_ok", True):
            errors.append(f"bar {idx+1}: instrument sums to {bi.get('sum')} (needs {bi['beats']})")

    v_notes = [ev for b in v_bars for ev in b["events"] if ev["type"] == "note"]
    i_notes = [ev for b in i_bars for ev in b["events"] if ev["type"] == "note"]
    pitches = [ev["midi"] for ev in v_notes]
    low = min(pitches) if pitches else None
    high = max(pitches) if pitches else None
    span = (high - low) if pitches else 0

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

    total_beats = sum((bar_total_beats(b) for b in v_bars), 0)
    rest_beats = sum((bar_rest_beats(b) for b in v_bars), 0)
    total_beats = float(total_beats) or 1.0
    rest_ratio = float(rest_beats) / total_beats
    onset = len(v_notes) / total_beats

    bars_with_vocal = sum(1 for b in v_bars if bar_has_notes(b))
    bars_with_ins = sum(1 for b in i_bars if bar_has_notes(b))
    vocal_silent = [b for b in v_bars if not bar_has_notes(b)]
    call_num = 0
    for bv, bi in zip(v_bars, i_bars):
        if not bar_has_notes(bv) and bar_has_notes(bi):
            call_num += 1
    call_ratio = call_num / len(vocal_silent) if vocal_silent else None
    under_vocal = sum(1 for bv, bi in zip(v_bars, i_bars)
                      if bar_has_notes(bv) and bar_has_notes(bi))
    under_ratio = under_vocal / bars_with_vocal if bars_with_vocal else None

    # Sections by contiguous label.
    sec_bars = []
    last = object()
    for i, b in enumerate(v_bars):
        label = b.get("section") or "unlabelled"
        if label != last:
            sec_bars.append({"label": label, "start": i, "bars": []})
            last = label
        sec_bars[-1]["bars"].append(b)
    sections = []
    for sb in sec_bars:
        notes = [ev for b in sb["bars"] for ev in b["events"] if ev["type"] == "note"]
        ps = [ev["midi"] for ev in notes]
        ins = [ev for b in i_bars[sb["start"]:sb["start"] + len(sb["bars"])]
               for ev in b["events"] if ev["type"] == "note"]
        sections.append({
            "label": sb["label"],
            "start_bar": sb["start"] + 1,
            "bars": len(sb["bars"]),
            "vocal_notes": len(notes),
            "median": round(median(ps), 2) if ps else None,
            "low": min(ps) if ps else None,
            "high": max(ps) if ps else None,
            "ins_notes": len(ins),
            "bars_with_vocal": sum(1 for b in sb["bars"] if bar_has_notes(b)),
        })

    def median_for(label: str):
        vals = []
        for s in sections:
            lab = s["label"].lower()
            if not (lab == label or lab.startswith(label + "_") or lab.startswith(label + " ")):
                continue
            for b in v_bars[s["start_bar"] - 1:s["start_bar"] - 1 + s["bars"]]:
                vals.extend(ev["midi"] for ev in b["events"] if ev["type"] == "note")
        return median(vals) if vals else None

    verse_med = median_for("verse")
    chorus_med = median_for("chorus")
    lift = (chorus_med - verse_med) if verse_med is not None and chorus_med is not None else None

    def peak_for(label: str):
        vals = []
        for s in sections:
            lab = s["label"].lower()
            if not (lab == label or lab.startswith(label + "_") or lab.startswith(label + " ")):
                continue
            for b in v_bars[s["start_bar"] - 1:s["start_bar"] - 1 + s["bars"]]:
                vals.extend(ev["midi"] for ev in b["events"] if ev["type"] == "note")
        return max(vals) if vals else None

    def density_for(label: str):
        notes = beats = 0
        for s in sections:
            lab = s["label"].lower()
            if not (lab == label or lab.startswith(label + "_") or lab.startswith(label + " ")):
                continue
            for b in v_bars[s["start_bar"] - 1:s["start_bar"] - 1 + s["bars"]]:
                beats += float(b.get("beats", 0))
                notes += sum(1 for ev in b["events"] if ev["type"] == "note")
        return (notes / beats) if beats else None

    verse_peak = peak_for("verse")
    chorus_peak = peak_for("chorus")
    verse_density = density_for("verse")
    chorus_density = density_for("chorus")

    # Chord changes per bar (first chord in each bar).
    chord_seq = [b["chords"][0] for b in v_bars if b["chords"]]
    changes = sum(1 for a, b in zip(chord_seq, chord_seq[1:]) if a != b)
    chord_changes = changes / total_bars if total_bars else None
    qualities = Counter()
    for ch in chord_seq:
        m = re.match(r"^[A-G][#b]?([^/]*)", ch)
        qualities[(m.group(1) if m else ch) or "maj"] += 1

    # Rhythm variety.
    dur_counts = Counter()
    for ev in v_notes:
        dur_counts[float(ev["dur"])] += 1
    dominant_dur = (max(dur_counts.values()) / len(v_notes)) if v_notes else None

    run = longest_vocal_run(v_bars, hdr["Q"])

    # Melisma from the compiler report first, then from w:.
    melisma = None
    alignment = None
    targets = {}
    intake_targets = {}
    auto_breath = []
    breath_beats = None
    maqam = None
    comp_report = None
    accepted_flags = []
    if report_path and os.path.exists(report_path):
        try:
            comp_report = load_json(report_path)
        except Exception:
            comp_report = None
    if comp_report:
        melisma = comp_report.get("melisma_rate")
        alignment = comp_report.get("alignment")
        by_start = {int(s["start_bar"]): s for s in (comp_report.get("sections") or [])
                    if s.get("start_bar") is not None}
        for sec in sections:
            rs = by_start.get(sec["start_bar"])
            if rs:
                sec["id"] = rs.get("id")
                sec["same_as"] = rs.get("same_as")
        targets = (comp_report.get("meta") or {}).get("targets") or {}
        intake_targets = (comp_report.get("meta") or {}).get("intake_targets") or {}
        maqam = (comp_report.get("meta") or {}).get("maqam")
        accepted_flags = (comp_report.get("meta") or {}).get("flag_exceptions") or []
        auto_breath = comp_report.get("auto_breath") or []
        breath_beats = (comp_report.get("meta") or {}).get("breath_beats")
        if melisma is not None:
            melisma = {"rate": melisma, "notes": comp_report.get("vocal_notes"),
                       "syllables": comp_report.get("syllables"), "source": "report"}
    if melisma is None and validation and os.path.exists(validation):
        melisma = parse_w_melisma(validation)

    # Prosodic craft checks.  The compiler report supplies the lyric-line map
    # when the score came from a Blueprint; an external ABC falls back to its
    # own source-line breaks.
    craft_path = craft_thresholds_path or os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "..", "assets", "craft_thresholds.json")
    craft_th = load_thresholds(craft_path)
    # The LoRA target profile, when present, is the source of the pace,
    # long-note ceiling, and whole-song rhythm-variety bands.  Regenerating
    # target_profile.json updates the inspector without editing this file.
    target_path = target_profile_path or os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "..", "assets",
        "target_profile.json")
    target = None
    if target_path and os.path.exists(target_path):
        try:
            target = load_json(target_path)
        except Exception:
            target = None
    if target:
        bands = target.get("bands") or {}
        if (bands.get("long_note_share_max") or {}).get("max") is not None:
            craft_th["long_note_share_max"] = bands["long_note_share_max"]["max"]
        if (bands.get("rhythm_variety_min") or {}).get("min") is not None:
            craft_th["rhythm_variety_min"] = bands["rhythm_variety_min"]["min"]
    # External ABCs have no report meta; the header tempo still drives the
    # very-short-note count.  Passed as a separate arg so the presence of a
    # report does not change any other craft decision.
    craft = analyse_craft(v_bars, sections, hdr["key"], comp_report,
                          craft_th, target, tempo=hdr.get("Q"))
    # Variety signals: flags only, never part of ok/hard_fail or the craft gate.
    variety = analyse_variety(v_bars, i_bars, sections, hdr["key"], comp_report, craft_th)

    def is_accepted(text: str) -> bool:
        for item in accepted_flags:
            key = str((item or {}).get("flag") or "")
            if key and key.lower() in text.lower():
                return True
        return False

    if craft.get("flags"):
        craft["flags"] = [f for f in craft["flags"] if not is_accepted(f)]
    variety["flags"] = [f for f in variety.get("flags", []) if not is_accepted(f)]

    # Pace: sung seconds per lyric line and syllables per second of the sung
    # span.  A compiled score carries the syllable count.  An external ABC can
    # carry w: lines.  Failing both, estimate syllables from the note count
    # and the target's most melismatic notes-per-syllable ratio, and estimate
    # lines from the target's average syllables per line.  Mark it "estimated" so a
    # reader knows it is a shape check, not a count of the words in front of it.
    span_seconds = sung_span_seconds(v_bars, hdr["Q"])
    total_minutes = float(total_beats) * 60.0 / max(1, hdr["Q"]) / 60.0
    syllable_count = None
    lyric_lines = None
    pace_source = None
    if comp_report:
        if comp_report.get("syllables"):
            syllable_count = int(comp_report["syllables"])
            pace_source = "report"
        lm = comp_report.get("line_map")
        if isinstance(lm, list) and lm:
            lyric_lines = len(lm)
    if syllable_count is None and melisma and melisma.get("syllables"):
        syllable_count = int(melisma["syllables"])
        pace_source = "w:"
    if syllable_count is None and target and v_notes:
        # Use the most melismatic target ratio, so a bare ABC with a few extra
        # notes per syllable is not falsely reported as too fast.
        nps = ((target.get("metrics") or {}).get("notes_per_syllable") or {}).get("max")
        if not nps:
            nps = ((target.get("metrics") or {}).get("notes_per_syllable") or {}).get("median")
        lyrics = target.get("lyrics") or {}
        if nps:
            syllable_count = max(1, round(len(v_notes) / float(nps)))
            pace_source = "estimated"
            if lyrics.get("lines") and lyrics.get("syllables"):
                per_line = float(lyrics["syllables"]) / float(lyrics["lines"])
                if per_line:
                    lyric_lines = max(1, round(syllable_count / per_line))
    pace = {
        "sung_seconds": round(span_seconds, 2),
        "total_minutes": round(total_minutes, 2),
        "syllables": syllable_count,
        "lyric_lines": lyric_lines,
        "seconds_per_line": (round(span_seconds / lyric_lines, 2)
                             if lyric_lines and span_seconds else None),
        "syllables_per_second": (round(syllable_count / span_seconds, 2)
                                 if syllable_count and span_seconds else None),
        "source": pace_source,
        "band": (target or {}).get("bands", {}).get("syllables_per_second"),
        "line_band": (target or {}).get("bands", {}).get("seconds_per_lyric_line"),
    }
    pace_flags: list[str] = []
    pace_band = pace["band"] or {}
    # syl/s uses a syllable count that is only estimated when there are no
    # lyrics, so an estimate never raises a pace flag.  The value stays in the
    # JSON and under --verbose.
    if (pace.get("source") != "estimated"
            and pace["syllables_per_second"] is not None
            and pace_band.get("min") is not None
            and not (pace_band["min"] <= pace["syllables_per_second"] <= pace_band["max"])):
        pace_flags.append(
            f"{pace['syllables_per_second']:.2f} syl/s is outside "
            f"{pace_band['min']}-{pace_band['max']}; {pace['seconds_per_line']} s/line, "
            f"{pace['total_minutes']} min"
        )
    # seconds_per_lyric_line is a hard gate only when the line count is known
    # from the compiler report or a w: line.  For a bare-ABC estimate it is
    # context: a short excerpt or an instrumental intro changes the ratio.
    line_band = pace.get("line_band") or {}
    if (pace["seconds_per_line"] is not None
            and pace.get("source") in ("report", "w:")
            and line_band.get("min") is not None
            and not (line_band["min"] <= pace["seconds_per_line"] <= line_band["max"])):
        advice = ""
        if line_band.get("min") is not None and pace["seconds_per_line"] < line_band["min"]:
            fix = pace_fix(pace["seconds_per_line"], hdr["Q"], hdr["M"],
                           line_band["min"])
            if fix:
                advice = f"; {fix}"
        pace_flags.append(
            f"{pace['seconds_per_line']} s/line is outside "
            f"{line_band['min']}-{line_band['max']} ({pace['source']} lyric lines)"
            + advice
        )

    # Lyric duration cap (arabmaqamrock): 0.371 s per Arabic letter is a
    # maximum, not an exact length.  A shorter score is fine; only an overrun
    # beyond the 10% phrase tolerance is flagged.  A bare ABC has no cap.
    duration = None
    duration_flags: list[str] = []
    if comp_report and comp_report.get("duration"):
        duration = dict(comp_report["duration"])
        cap_s = float(duration.get("cap_seconds") or 0)
        if cap_s > 0:
            actual_s = float(total_beats) * 60.0 / max(1, hdr["Q"])
            deviation = actual_s / cap_s - 1.0
            duration.update({
                "actual_seconds": round(actual_s, 2),
                "actual_minutes": round(actual_s / 60.0, 2),
                "deviation": round(deviation, 3),
                "ok": deviation <= 0.10,
            })
            if not duration["ok"]:
                duration_flags.append(
                    f"{actual_s:.0f} s ({actual_s / 60.0:.1f} min) exceeds "
                    f"lyric cap {cap_s:.0f} s ({deviation:+.0%}); trim the "
                    f"form, not the tempo"
                )

    # If the file has no compiler report, a modal key still tells us the
    # intended family.  Dphr is the ABC spelling of the Kurd/Phrygian scale.
    if not maqam:
        kraw = hdr["K"].lower()
        if "phr" in kraw:
            maqam = "kurd"
        elif "hij" in kraw:
            maqam = "hijaz"
        elif "sab" in kraw:
            maqam = "saba"

    maqam_fit = None
    maqam_expected = None
    if maqam and pitches:
        key = re.sub(r"[^a-z]", "", str(maqam).lower())
        expected = MAQAM_DEGREES.get(key)
        if expected:
            tonic = hdr["key"]["tonic_pc"]
            pcs = [(p - tonic) % 12 for p in pitches]
            maqam_fit = sum(1 for pc in pcs if pc in expected) / len(pcs)
            maqam_expected = sorted(expected)

    profile = None
    if profile_path and os.path.exists(profile_path):
        try:
            profile = load_json(profile_path)
        except Exception:
            profile = None

    def band(key):
        return ((profile or {}).get("percentiles") or {}).get(key)

    def outside(value, b):
        if value is None or not b:
            return None
        if b.get("p10") is not None and value < b["p10"]:
            return "low"
        if b.get("p90") is not None and value > b["p90"]:
            return "high"
        return None

    metrics = {
        "bars": total_bars,
        "tempo": hdr["Q"],
        "meter": f"{hdr['M'][0]}/{hdr['M'][1]}",
        "key": hdr["K"].split()[0],
        "vocal_notes": len(v_notes),
        "ins_notes": len(i_notes),
        "range": {"low": low, "high": high, "span": span,
                  "low_name": midi_to_name(low) if low is not None else None,
                  "high_name": midi_to_name(high) if high is not None else None},
        "step_ratio": steps / moves,
        "leap_ratio": leaps / moves,
        "repeat_ratio": reps / moves,
        "onsets_per_beat": onset,
        "rest_ratio": rest_ratio,
        "bars_with_vocal": bars_with_vocal,
        "bars_with_ins": bars_with_ins,
        "vocal_active_ratio": bars_with_vocal / total_bars if total_bars else None,
        "ins_active_ratio": bars_with_ins / total_bars if total_bars else None,
        "call_response": call_ratio,
        "ins_under_vocal": under_ratio,
        "chorus_lift": lift,
        "verse_median": round(verse_med, 2) if verse_med is not None else None,
        "chorus_median": round(chorus_med, 2) if chorus_med is not None else None,
        "verse_peak": verse_peak,
        "chorus_peak": chorus_peak,
        "verse_density": round(verse_density, 3) if verse_density is not None else None,
        "chorus_density": round(chorus_density, 3) if chorus_density is not None else None,
        "chord_changes_per_bar": chord_changes,
        "chord_distinct": len(set(chord_seq)),
        "dominant_duration_share": dominant_dur,
        "longest_vocal_run": run,
        "melisma": melisma,
        "alignment": alignment,
        "maqam": maqam,
        "maqam_fit": maqam_fit,
        "maqam_expected": maqam_expected,
        "targets": targets,
        "sections": sections,
        "craft": craft,
        "pace": pace,
        "pace_flags": pace_flags,
        "duration": duration,
        "duration_flags": duration_flags,
        "chord_qualities": dict(qualities.most_common(10)),
    }

    # Band notes and diagnostics.  Corpus bands are all-style and do not
    # describe the LoRA target; they are information, printed only with
    # --verbose, never listed among things to fix.
    flags = []
    band_flags = []
    diags = []
    bands = {
        "vocal_span": band("vocal_span"),
        "step_ratio": band("step_ratio"),
        "leap_ratio": band("leap_ratio"),
        "repeat_ratio": band("repeat_ratio"),
        "onsets_per_beat": band("onsets_per_beat"),
        "rest_ratio": band("rest_ratio"),
        "vocal_active_ratio": band("vocal_active_bars"),
        "ins_active_ratio": band("ins_active_bars"),
        "call_response": band("ins_in_vocal_gaps"),
        "chorus_lift": band("chorus_lift_semitones"),
        "chord_changes_per_bar": band("chord_changes_per_bar"),
    }
    metrics["bands"] = bands
    for key, value in (
        ("vocal_span", span), ("step_ratio", metrics["step_ratio"]),
        ("leap_ratio", metrics["leap_ratio"]), ("repeat_ratio", metrics["repeat_ratio"]),
        ("onsets_per_beat", onset), ("rest_ratio", rest_ratio),
        ("vocal_active_ratio", metrics["vocal_active_ratio"]),
        ("ins_active_ratio", metrics["ins_active_ratio"]),
        ("call_response", call_ratio), ("chorus_lift", lift),
        ("chord_changes_per_bar", chord_changes),
    ):
        side = outside(value, bands.get(key))
        if side:
            word = "below" if side == "low" else "above"
            if isinstance(value, float):
                band_flags.append(f"{key} {value:.2f} is {word} the corpus p10-p90 band")
            else:
                band_flags.append(f"{key} {value} is {word} the corpus band")
    metrics["band_flags"] = band_flags

    # Target comparison.  The LoRA profile, not the corpus, is the source of
    # truth for range, motion, harmony and Ins density.  These deltas are
    # actionable on the default card; corpus BAND notes stay verbose-only.
    target_compare: list[dict] = []
    flag_locations: dict = {}
    if target:
        tbands = target.get("bands") or {}
        motion = motion_locations(v_bars)

        def compare(label: str, value, band: dict | None, *,
                    actionable: bool = True, where: str = "") -> None:
            if value is None or not band:
                return
            lo, hi = band.get("min"), band.get("max")
            side = None
            edge = None
            if lo is not None and value < lo:
                side, edge = "below", lo
            elif hi is not None and value > hi:
                side, edge = "above", hi
            if side is None:
                return
            value_txt, edge_txt = format_comparison(value, edge)
            target_compare.append({
                "metric": label,
                "value": round(value, 3) if isinstance(value, float) else value,
                "side": side,
                "edge": edge,
                "band": band,
                "actionable": bool(actionable),
                "text": (f"{label} {value_txt} "
                         f"{'<' if side == 'below' else '>'} {edge_txt}"
                         + (f"; {where}" if where else "")),
            })

        def motion_where(key: str) -> str:
            return compact_bars(top_bars(motion["counts"].get(key, {})))

        # Range, leap, Ins, chords and contour bands came from four takes of one
        # poem, so they stay measured but advisory: shown under --verbose and
        # in target_compare, never on the default card.
        compare("range", span, tbands.get("vocal_span_max"), actionable=False)
        compare("step", metrics["step_ratio"], tbands.get("step_ratio_max"),
                where=motion_where("step"))
        compare("leap", metrics["leap_ratio"], tbands.get("leap_ratio_max"),
                actionable=False, where=motion_where("leap"))
        compare("repeat", metrics["repeat_ratio"], tbands.get("repeat_ratio_min"),
                where=compact_bars(motion["no_repeat"]))
        compare("rest", metrics["rest_ratio"], tbands.get("rest_ratio_min"),
                where=compact_bars(motion["no_rest"]))
        compare("onsets", onset, tbands.get("onsets_per_beat_max"))
        compare("ins_active", metrics["ins_active_ratio"],
                tbands.get("ins_active_max"))
        compare("ins_under_vocal", metrics["ins_under_vocal"],
                tbands.get("ins_under_vocal_max"), actionable=False)
        compare("call_response", call_ratio, tbands.get("call_response_min"))
        compare("chords", metrics["chord_distinct"],
                tbands.get("chord_distinct_min"), actionable=False)
        whole = ((variety.get("metrics") or {})
                 .get("rhythm_variety_whole") or {})
        whole_ratio = whole.get("ratio")
        flag_locations = {
            "step": top_bars(motion["counts"].get("step", {}), 1000),
            "leap": top_bars(motion["counts"].get("leap", {}), 1000),
            "repeat": motion["no_repeat"],
            "rest": motion["no_rest"],
            "long_note": (craft.get("metrics") or {}).get("long_note_bars", []),
            "rhythm_variety": whole.get("shared_bars_all", []),
            "very_short_notes": (craft.get("metrics") or {}).get("very_short_bars", []),
        }
        where = compact_bars(whole.get("shared_bars", []))
        compare("rhythm_variety", whole_ratio, tbands.get("rhythm_variety_min"),
                where=where)
        overlaps = [v["mean"] for v in ((variety.get("metrics") or {})
                    .get("contour_overlap") or {}).values()]
        if overlaps:
            compare("contour", round(sum(overlaps) / len(overlaps), 3),
                    tbands.get("contour_overlap_max"), actionable=False)
        compare("syl/s", pace.get("syllables_per_second"),
                tbands.get("syllables_per_second"),
                actionable=pace.get("source") in ("report", "w:"))
        compare("s/line", pace.get("seconds_per_line"),
                tbands.get("seconds_per_lyric_line"),
                actionable=pace.get("source") in ("report", "w:"))
    metrics["target_compare"] = target_compare
    metrics["flag_locations"] = flag_locations
    metrics["target_loaded"] = bool(target)
    actionable_deltas = [d for d in target_compare if d["actionable"]]
    metrics["target_deltas"] = [
        d["text"] for d in actionable_deltas if not is_accepted(d["text"])]
    metrics["accepted_flags"] = accepted_flags
    metrics["auto_breath"] = auto_breath
    if breath_beats is not None:
        metrics["breath_beats"] = breath_beats
    if accepted_flags:
        flags.append("ACCEPTED " + ", ".join(str((x or {}).get("flag")) for x in accepted_flags))

    # Tamper evidence: a target that differs from the values intake wrote (or
    # from DEFAULT_TARGETS when intake recorded none), or was added/deleted, is
    # named.  Edited targets are still honoured below.
    edited = targets_edited(targets, intake_targets)
    metrics["targets_edited"] = edited
    for item in edited:
        old_v = "none" if item["default"] is None else item["default"]
        flags.append(f"TARGET edited: {item['key']} {old_v} -> {item['value']}")

    if targets:
        if "melisma" in targets and melisma:
            ok = melisma["rate"] >= targets["melisma"]
            metrics["targets"]["melisma_ok"] = ok
            if not ok:
                flags.append(f"melisma {melisma['rate']:.2f} < target {targets['melisma']}")
        if "chorus_lift" in targets and lift is not None:
            ok = lift >= targets["chorus_lift"]
            metrics["targets"]["chorus_lift_ok"] = ok
            if not ok:
                flags.append(f"chorus lift {lift:+.0f} < target {targets['chorus_lift']}")
        if "call_response" in targets and call_ratio is not None:
            ok = call_ratio >= targets["call_response"]
            metrics["targets"]["call_response_ok"] = ok
            if not ok:
                flags.append(f"call-response {call_ratio:.2f} < target {targets['call_response']}")
        if "ins_under_vocal" in targets and under_ratio is not None:
            ok = under_ratio <= targets["ins_under_vocal"]
            metrics["targets"]["ins_under_vocal_ok"] = ok
            if not ok:
                flags.append(
                    f"ins-under-vocal share {under_ratio:.2f} > target "
                    f"{targets['ins_under_vocal']} (share of sung bars where "
                    f"the instrument also plays; vocal-forward mix)")
        if "vocal_span" in targets:
            ok = span <= targets["vocal_span"]
            metrics["targets"]["vocal_span_ok"] = ok
            if not ok:
                flags.append(f"vocal span {span} > target {targets['vocal_span']}")
        if "max_phrase_seconds" in targets:
            ok = run["seconds"] <= targets["max_phrase_seconds"]
            metrics["targets"]["max_phrase_ok"] = ok
            if not ok:
                flags.append(f"longest vocal run {run['seconds']}s > target {targets['max_phrase_seconds']}s")
        if "dominant_duration" in targets and dominant_dur is not None:
            ok = dominant_dur <= targets["dominant_duration"]
            metrics["targets"]["dominant_duration_ok"] = ok
            if not ok:
                flags.append(f"dominant duration share {dominant_dur:.2f} > target {targets['dominant_duration']}")
        if "maqam_fit" in targets and maqam_fit is not None:
            ok = maqam_fit >= targets["maqam_fit"]
            metrics["targets"]["maqam_fit_ok"] = ok
            if not ok:
                flags.append(f"maqam fit {maqam_fit:.2f} < target {targets['maqam_fit']}")

    if span > 24:
        diags.append(f"vocal span {span} st is wide; bring the extreme into the same singer's range")
    if run["seconds"] > 12:
        diags.append(f"longest vocal run {run['seconds']}s; add r: at a hemistich")
    if call_ratio is not None and call_ratio < 0.5:
        diags.append(f"Ins answers only {call_ratio:.0%} of vocal gaps; add gap riffs")
    if bars_with_vocal and under_ratio == 0:
        diags.append("Ins never sounds under the vocal; add a sustained root or muted riff in some vocal bars")
    if lift is not None and lift <= 0:
        # A flat median is fine when the chorus lifts by peak or density (the
        # target's final chorus reaches D6 and is denser than the verse).
        peak_lift = (verse_peak is not None and chorus_peak is not None
                     and chorus_peak > verse_peak)
        dense = (verse_density is not None and chorus_density is not None
                 and chorus_density > verse_density)
        if not (peak_lift or dense):
            diags.append("chorus is not above the verse; lift the chorus register "
                         "by peak, tessitura or density")
    if maqam_fit is not None and maqam_fit < 0.8:
        diags.append(f"maqam fit {maqam_fit:.0%} for {maqam}; expected pitch classes "
                     f"{maqam_expected} from the tonic (0-11)")

    diags = [d for d in diags if not is_accepted(d)]

    # Representability guard: durations abcjs cannot draw.  The compiler splits
    # them, so this should never fire; it protects against regressions and
    # against hand-edited ABC.
    try:
        with open(abc_path, encoding="utf-8", errors="replace") as fh:
            unrep = scan_unrepresentable(fh.read())
    except OSError:
        unrep = []
    metrics["unrepresentable"] = unrep
    seen_tokens: set = set()
    for item in unrep:
        if item["token"] not in seen_tokens:
            seen_tokens.add(item["token"])
            errors.append(f"DURATION unrepresentable: {item['token']}")

    # abc2midi.
    binary = find_abc2midi(abc2midi_path)
    if binary:
        midi = run_abc2midi(binary, abc_path)
        metrics["abc2midi"] = midi
        if midi.get("errors") or midi.get("warnings"):
            errors.extend(midi.get("errors", []))
            warnings.extend(midi.get("warnings", []))
    else:
        metrics["abc2midi"] = {"available": False}
        errors.append("abc2midi not found; set ABC2MIDI or pass --abc2midi")

    # abc2midi exits 0 even on errors, and a track-length warning is a real
    # voice-alignment problem. Treat both as hard failures.
    hard_fail = bool(errors) or bool(warnings)
    # Hard gates are bar sums, range, syllables, grid, bad_*, abc2midi and
    # structural phrase limits.  Tessitura lift, Ins density and other style
    # targets are reported but never hard-fail a build.
    STYLE_TARGET_KEYS = {"chorus_lift", "call_response", "ins_under_vocal"}
    target_fail = any(
        k.endswith("_ok") and v is False
        and k[:-3] not in STYLE_TARGET_KEYS
        for k, v in metrics.get("targets", {}).items()
    )
    if strict and target_fail:
        hard_fail = True
    # CRAFT is advisory by default.  A Blueprint can opt in to a hard gate by
    # declaring meta.targets.craft = true and compiling/validating --strict.
    if strict and targets.get("craft") and craft.get("flags"):
        hard_fail = True

    metrics["variety"] = variety["metrics"]
    metrics["variety_flags"] = variety["flags"]
    # The ABC section marker carries the kind, not the section id, so two
    # choruses look like one long section to the parser.  When a compile report
    # is available, identify bar-for-bar copies from its section ids.
    if comp_report and comp_report.get("sections"):
        seen_sigs: dict[tuple, str] = {}
        reported_repeats: list[dict] = []
        for rs in comp_report["sections"]:
            start = int(rs.get("start_bar") or 0) - 1
            bars = v_bars[start:start + int(rs.get("bars") or 0)]
            if not bars:
                continue
            sig = tuple(tuple((e["type"], e.get("midi"), float(e["dur"]))
                              for e in b["events"]) for b in bars)
            sid = rs.get("id") or rs.get("kind")
            if sig in seen_sigs:
                reported_repeats.append({
                    "section": sid, "source": seen_sigs[sig],
                    "id": sid, "source_id": seen_sigs[sig],
                    "bars": len(bars),
                })
            else:
                seen_sigs[sig] = sid
        metrics["variety"]["verbatim_repeats"] = reported_repeats
    metrics["errors"] = errors
    metrics["warnings"] = warnings
    metrics["flags"] = flags
    metrics["diagnostics"] = diags
    metrics["ok"] = not hard_fail
    # Advisory only: never changes ok/hard_fail and never raises.
    metrics["novelty"] = novelty_report(abc_path, novelty_bank)
    return metrics


def fmt_band(value: float, b: dict | None, nd: int = 0) -> str:
    if b is None:
        return f"{value:.{nd}f}" if isinstance(value, float) else str(value)
    return (f"{value:.{nd}f} (p50 {b['p50']:.{nd}f}, p90 {b['p90']:.{nd}f})"
            if isinstance(value, float) else f"{value} (p50 {b['p50']}, p90 {b['p90']})")


def _num(value, fmt="{:.2f}") -> str:
    if value is None:
        return "n/a"
    return fmt.format(value) if isinstance(value, float) else str(value)


def print_repeats(m: dict) -> None:
    """Name repeated sections by id, with the legal way to vary the copy."""
    for item in (m.get("variety") or {}).get("verbatim_repeats") or []:
        section = item.get("id") or item["section"]
        source = item.get("source_id") or item["source"]
        print(f"INFO {section} is bar-for-bar identical to {source} "
              f"({item['bars']} bars); --recompose {section} at intake gives "
              f"it its own bars and syl, then write different voc/ins rows "
              f"for them")


def print_info_counts(m: dict) -> None:
    """0.2.12 measured counts only; never flags and never a gate."""
    craft = m.get("craft") or {}
    cm = craft.get("metrics") or {}
    for key, text in (("line_ends_not_held", "line ends not held"),
                      ("section_end_not_held", "section ends not held")):
        if cm.get(key):
            print(f"INFO {text}: {cm[key]}")
    short = cm.get("very_short_notes") or 0
    if short:
        limit = (craft.get("thresholds") or {}).get(
            "very_short_note_seconds", 0.15)
        print(f"INFO very short notes (<{limit} s): {short}")


def print_auto_breath(m: dict) -> None:
    """Show every bar where the compiler shortened notes to make a breath."""
    bb = m.get("breath_beats")
    if bb is not None:
        try:
            shown = f"{float(bb):g}"
        except (TypeError, ValueError):
            shown = str(bb)
        print(f"INFO breath {shown} beats (meta.breath_beats; "
              "v0.2.8 default 1)")
    items = m.get("auto_breath") or []
    for item in items[:6]:
        required = item.get("required", item.get("beats"))
        print(f"INFO compiler shortened {item['section']} bar {item['bar']} by "
              f"{item['beats']:g} beats to fit a {required:g}-beat breath")
    if len(items) > 6:
        print(f"INFO ... {len(items) - 6} more auto-breath bars")


def print_compact(m: dict, path: str) -> None:
    """One line on success; only failing flags on failure."""
    craft = m.get("craft") or {}
    cflags = craft.get("flags") or []
    errors = m.get("errors") or []
    warnings = m.get("warnings") or []
    target_flags = [f for f in (m.get("flags") or []) if "corpus" not in f]
    # 0.2.12: style flags are advisory on the card.  Only target tampering
    # and the lyric DURATION budget are fix-me flags; measured values, bands
    # and accepted exceptions all stay in the JSON.
    fixme = ([f for f in target_flags if f.startswith("TARGET edited")]
             + (m.get("duration_flags") or []))
    target_deltas = m.get("target_deltas") or []
    vflags = m.get("variety_flags") or []
    pflags = m.get("pace_flags") or []
    dflags = m.get("duration_flags") or []
    am = m.get("abc2midi") or {}
    nov = m.get("novelty") or {}
    # Compact cards stay quiet unless the score is close to the corpus.
    nov_line = nov.get("line") if nov.get("status") == "close" else None
    if m.get("ok") and not fixme:
        midi = ("abc2midi OK" if am.get("available") and not errors and not warnings
                else f"abc2midi {len(errors)} errors, {len(warnings)} warnings")
        print(f"OK {m['bars']} bars {m['meter']} {m['key']} {m['tempo']} BPM "
              f"| {midi} | CRAFT OK"
              + (" | TARGET matches profile"
                 if m.get("target_loaded") and not target_deltas else ""))
        if target_deltas:
            print("TARGET " + "; ".join(target_deltas[:3]))
        for label, items in (("CRAFT (info)", cflags),
                             ("TARGET (info)", target_flags),
                             ("VARIETY (info)", vflags),
                             ("PACE (info)", pflags)):
            if items:
                print(label + " " + "; ".join(items[:4]))
        print_repeats(m)
        print_auto_breath(m)
        print_info_counts(m)
        if nov_line:
            print(nov_line)
        return
    print(f"FILE {path}")
    if am.get("available") and (am.get("errors") or am.get("warnings")):
        print(f"abc2midi {len(am.get('errors', []))} errors, "
              f"{len(am.get('warnings', []))} warnings")
    if errors:
        print("ERRORS")
        for e in errors[:10]:
            print("  " + e)
    if warnings:
        print("WARNINGS")
        for w in warnings[:8]:
            print("  " + w)
    if cflags:
        print("CRAFT FLAGS " + "; ".join(cflags[:8]))
    if target_flags:
        print("TARGET FLAGS " + "; ".join(target_flags[:8]))
    if target_deltas:
        print("TARGET " + "; ".join(target_deltas[:3]))
    if vflags:
        print("VARIETY FLAGS " + "; ".join(vflags[:4]))
    if pflags:
        print("PACE " + "; ".join(pflags[:2]))
    if dflags:
        print("DURATION " + "; ".join(dflags[:2]))
    print_repeats(m)
    print_info_counts(m)
    if nov_line:
        print(nov_line)


def print_verbose(m: dict, path: str) -> None:
    """Full card, including corpus bands and every diagnostic."""
    print(f"FILE {path}")
    am = m.get("abc2midi", {})
    if am.get("available"):
        print(f"abc2midi {am.get('version','')}: {len(am.get('errors', []))} errors, "
              f"{len(am.get('warnings', []))} warnings")
    else:
        print("abc2midi: NOT FOUND")
    print(f"FORM {m['bars']} bars  {m['meter']}  {m['key']}  {m['tempo']} BPM  "
          f"| " + " ".join(f"{s['label']} {s['bars']}" for s in m["sections"]))
    pace = m.get("pace") or {}
    if pace.get("syllables_per_second") is not None:
        band = pace.get("band") or {}
        band_text = (f"  band {band.get('min')}-{band.get('max')}"
                     if band.get("min") is not None else "")
        print(f"PACE {pace['seconds_per_line']} s/line  "
              f"{pace['syllables_per_second']} syl/s  "
              f"{pace['total_minutes']} min  "
              f"(syllables from {pace['source']}){band_text}")
    duration = m.get("duration") or {}
    if duration.get("actual_seconds") is not None:
        dev = float(duration.get("deviation") or 0)
        dev_text = f"{abs(dev):.0%} under" if dev < 0 else f"{dev:+.0%} over"
        print(f"DURATION {duration['actual_seconds']} s "
              f"({duration['actual_minutes']} min) vs lyric cap "
              f"{duration.get('cap_seconds')} s "
              f"({duration.get('cap_minutes')} min), {dev_text}; "
              f"p95 {duration.get('p95_seconds')} s")
    rng = m["range"]
    print(f"VOCAL range {rng['low_name']}-{rng['high_name']} ({rng['span']} st; "
          f"p50 {m['bands']['vocal_span']['p50'] if m['bands'].get('vocal_span') else '?'}, "
          f"p90 {m['bands']['vocal_span']['p90'] if m['bands'].get('vocal_span') else '?'})"
          f"  onsets {m['onsets_per_beat']:.2f}/beat  rest {m['rest_ratio']:.2f}")
    if m.get("maqam_fit") is not None:
        print(f"MAQAM {m.get('maqam')} fit {m['maqam_fit']:.0%}  "
              f"expected pc {m.get('maqam_expected')}")
    print(f"MOTION step {m['step_ratio']:.2f}  leap {m['leap_ratio']:.2f}  "
          f"repeat {m['repeat_ratio']:.2f}  dominant dur {m['dominant_duration_share']:.2f}"
          if m['dominant_duration_share'] is not None else
          f"MOTION step {m['step_ratio']:.2f}  leap {m['leap_ratio']:.2f}  repeat {m['repeat_ratio']:.2f}")
    if m.get("chorus_lift") is not None:
        cb = m["bands"].get("chorus_lift") or {}
        print(f"REGISTER verse {m.get('verse_median')}  chorus {m.get('chorus_median')}  "
              f"lift {m['chorus_lift']:+.0f} st  "
              f"(p50 {cb.get('p50', '?')}, p90 {cb.get('p90', '?')})")
    if m.get("call_response") is not None:
        print(f"INS active {m['bars_with_ins']}/{m['bars']} bars  "
              f"under-vocal {(m.get('ins_under_vocal') or 0):.2f}  "
              f"call-response {m['call_response']:.2f}")
    else:
        print(f"INS active {m['bars_with_ins']}/{m['bars']} bars")
    mel = m.get("melisma")
    if mel:
        tgt = m.get("targets", {}).get("melisma")
        print(f"MELISMA {mel['rate']:.2f} notes/syl ({mel.get('notes')} notes / "
              f"{mel.get('syllables')} syl)" + (f"  target {tgt} {'OK' if mel['rate'] >= tgt else 'LOW'}" if tgt else ""))
    print(f"PHRASE longest {m['longest_vocal_run']['seconds']}s  |  "
          f"CHORDS {m['chord_changes_per_bar']:.2f}/bar  "
          f"{', '.join(list(m['chord_qualities'])[:6])}")
    if m["sections"]:
        print("SECTIONS " + " | ".join(
            f"{s['label']} {s['bars']}b med {s['median']} ({s['vocal_notes']}n, ins {s['ins_notes']})"
            for s in m["sections"]))
    craft = m.get("craft") or {}
    cm = craft.get("metrics") or {}
    if cm:
        print(f"CRAFT long-notes {_num(cm.get('long_note_share'))}  "
              f"register-range {_num(cm.get('verse_register_range'), '{:.0f}')}  "
              f"line-lengths {cm.get('line_lengths')}  "
              f"breath-misses {cm.get('breath_misses')}  "
              f"cadence-misses {cm.get('cadence_misses')}")
        print("CRAFT FLAGS " + "; ".join(craft["flags"][:8]) if craft.get("flags") else "CRAFT OK")
    var = m.get("variety") or {}
    if var:
        rv = " ".join(f"{k} {v['ratio']:.2f}" for k, v in (var.get("rhythm_variety") or {}).items())
        co = " ".join(f"{k} {v['mean']:.2f}" for k, v in (var.get("contour_overlap") or {}).items())
        cv = var.get("cadence_variety") or {}
        print(f"VARIETY rhythm {rv or 'n/a'}  contour-overlap {co or 'n/a'}  "
              f"cadence {cv.get('distinct', 'n/a')} distinct (top share {cv.get('top_share', 'n/a')})  "
              f"ins {var.get('ins_variety')}  chords {var.get('chord_variety')}")
    if m.get("variety_flags"):
        print("VARIETY FLAGS " + "; ".join(m["variety_flags"][:6]))
    if m.get("target_compare"):
        print("TARGET (profile) " + "; ".join(
            d["text"] + ("" if d["actionable"] else " (info)")
            for d in m["target_compare"][:14]))
    if m.get("flag_locations"):
        print("LOCATIONS (full) " + " | ".join(
            f"{k}: {format_bars(v, 1000) or 'none'}"
            for k, v in m["flag_locations"].items()))
    if m.get("band_flags"):
        print("BAND (info) " + "; ".join(m["band_flags"][:10]))
    if m["flags"]:
        print("FLAGS " + "; ".join(m["flags"][:10]))
    if m["diagnostics"]:
        print("DIAGS " + "; ".join(m["diagnostics"][:8]))
    if m["errors"]:
        print("ERRORS")
        for e in m["errors"][:10]:
            print("  " + e)
    if m["warnings"]:
        print("WARNINGS")
        for w in m["warnings"][:8]:
            print("  " + w)
    print_auto_breath(m)
    print_info_counts(m)
    nov = m.get("novelty") or {}
    if nov.get("line"):
        print(nov["line"])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("abc")
    ap.add_argument("--report", default=None)
    ap.add_argument("--validation", default=None)
    ap.add_argument("--profile", default=None)
    ap.add_argument("--abc2midi", default=None)
    ap.add_argument("--craft-thresholds", default=None,
                    help="craft_thresholds.json (default: ../assets/craft_thresholds.json)")
    ap.add_argument("--target-profile", default=None,
                    help="target_profile.json (default: ../assets/target_profile.json)")
    ap.add_argument("--novelty-bank", default=None,
                    help="corpus_fingerprints.bin (default: ../assets/corpus_fingerprints.bin)")
    ap.add_argument("--strict", action="store_true",
                    help="exit 1 when a declared target fails")
    ap.add_argument("--verbose", action="store_true",
                    help="print the full card, including corpus bands")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--pretty", action="store_true")
    args = ap.parse_args()

    profile = args.profile or os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "..", "assets", "corpus_profile.json")
    try:
        r = build_report(args.abc, args.validation, args.report, profile,
                         args.abc2midi, strict=args.strict,
                         craft_thresholds_path=args.craft_thresholds,
                         novelty_bank=args.novelty_bank,
                         target_profile_path=args.target_profile)
    except Exception as exc:
        print(json.dumps({"ok": False, "errors": [f"parse: {exc}"]}))
        return 2

    if args.json:
        print(dump_json(r, None, pretty=args.pretty))
    elif args.verbose:
        print_verbose(r, args.abc)
    else:
        print_compact(r, args.abc)
    return 0 if r.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
