#!/usr/bin/env python3
"""Four prosodic checks that the generic corpus bands cannot see.

The corpus has no lyrics, so it cannot tell whether a tune follows the words.
These checks look for the defects that make a score sound like scalar noodling
instead of a sung bayt:

* a shatr/bayt with the wrong number of bars,
* no breath after a hemistich,
* the sadr and ajuz closing on the same degree (or the sadr closing on 1),
* too many long notes, so the line drags instead of moving with the words.

Everything is advisory.  Thresholds are provisional and live in
``assets/craft_thresholds.json``; the target bands come from
``assets/target_profile.json`` (the LoRA transcriptions, not the corpus).
"""

from __future__ import annotations

import os
import statistics

DEFAULTS = {
    "long_note_seconds": 1.0,
    "long_note_share_max": 0.10,
    "long_note_share_max_melismatic": 0.10,
    "verse_bars_mod": 4,
    "line_bars_allowed": [2, 4],
    "bayt_bars": 8,
    "breath_rest_min": 0.5,
    "phrase_break_beats": 1.5,
    "min_phrase_notes": 2,
    "verse_register_range_min": 12,
    "rhythm_variety_min": 0.28,
    "contour_overlap_max": 0.80,
    "very_short_note_seconds": 0.15,
}


def load_thresholds(path: str | None = None) -> dict:
    out = dict(DEFAULTS)
    if path and os.path.exists(path):
        try:
            import json
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            for key, value in (data.get("thresholds", data) or {}).items():
                if key in out:
                    out[key] = value
        except Exception:
            pass
    return out


def _lead_rest(events) -> float:
    total = 0.0
    for ev in events:
        if ev["type"] == "note":
            break
        total += float(ev["dur"])
    return total


def _trail_rest(events) -> float:
    total = 0.0
    for ev in reversed(events):
        if ev["type"] == "note":
            break
        total += float(ev["dur"])
    return total


def verse_phrase_medians(v_bars: list[dict], break_beats: float = 1.5,
                         min_notes: int = 2) -> list[float]:
    """Median pitch of each sung verse phrase, split at rests >= break_beats."""
    phrases: list[tuple[str, list[int]]] = []
    current: list[int] = []
    section = None
    rest = 0.0

    def flush():
        nonlocal current
        if len(current) >= min_notes:
            phrases.append((section or "", current))
        current = []

    for bar in v_bars:
        if not current:
            section = bar.get("section")
        for ev in bar["events"]:
            if ev["type"] == "note":
                if rest >= break_beats and current:
                    flush()
                rest = 0.0
                current.append(ev["midi"])
            else:
                rest += float(ev["dur"])
                if rest >= break_beats and current:
                    flush()
    flush()
    return [statistics.median(notes) for label, notes in phrases
            if label.lower().startswith("verse")]


def derive_line_map(v_bars: list[dict], tonic_pc: int) -> list[dict]:
    """Recover per-source-line stats for an ABC with no compiler report."""
    groups: dict[tuple, list[tuple[int, dict]]] = {}
    for bi, bar in enumerate(v_bars):
        groups.setdefault((bar.get("section"), bar.get("line")), []).append((bi, bar))
    out = []
    for (section, line), hits in groups.items():
        bars = [bar for _, bar in hits]
        notes = [ev for bar in bars for ev in bar["events"] if ev["type"] == "note"]
        if not notes:
            continue
        label = (section or "").lower()
        kind = next((k for k in ("verse", "chorus", "intro", "outro")
                     if label.startswith(k)), "other")
        out.append({
            "line": f"line_{line}",
            "section": section,
            "kind": kind,
            "role": None,
            "bars": len({bi for bi, _ in hits}),
            "notes": len(notes),
            "median": statistics.median(ev["midi"] for ev in notes),
            "cadence_pc": (notes[-1]["midi"] - tonic_pc) % 12,
            "lead_rest": _lead_rest(bars[0]["events"]),
            "end_rest": _trail_rest(bars[-1]["events"]),
        })
    out.sort(key=lambda r: r.get("start_bar", 0))
    return out


def analyse_craft(v_bars: list[dict], sections: list[dict], key_info: dict,
                  compiler_report: dict | None = None,
                  thresholds: dict | None = None,
                  target: dict | None = None,
                  tempo: float | None = None) -> dict:
    th = dict(DEFAULTS)
    if thresholds:
        th.update({k: v for k, v in thresholds.items() if k in th})
    target_metrics = (target or {}).get("metrics") or {}
    target_span_min = (target_metrics.get("vocal_span") or {}).get("min")

    flags: list[str] = []

    def flag(msg: str) -> None:
        if msg not in flags:
            flags.append(msg)

    # A beat is whatever the transcriber's tempo says: one beat is 0.5 s at
    # 120 BPM but 0.75 s at 80 BPM, so a beat count is not comparable across
    # files.  Convert every note to seconds at the score tempo first.
    tempo = float(tempo or ((compiler_report or {}).get("meta") or {}).get("tempo") or 90)
    long_limit = float(th["long_note_seconds"])

    def is_long(ev: dict) -> bool:
        return (ev["type"] == "note"
                and float(ev["dur"]) * 60.0 / tempo >= long_limit)

    note_count = sum(1 for bar in v_bars for ev in bar["events"] if ev["type"] == "note")
    long_count = sum(1 for bar in v_bars for ev in bar["events"] if is_long(ev))
    long_share = long_count / note_count if note_count else None
    long_bars = [bi + 1 for bi, bar in enumerate(v_bars)
                 if any(is_long(ev) for ev in bar["events"])]
    hold_band = str(((compiler_report or {}).get("meta") or {})
                    .get("hold_band") or "").lower()
    ceiling = float(th["long_note_share_max_melismatic"]
                    if hold_band == "melismatic"
                    else th["long_note_share_max"])
    if long_share is not None and long_share > ceiling:
        where = f"; {_compact_bars(long_bars)}" if long_bars else ""
        flag(f"{long_share:.0%} of vocal notes are held for "
             f"{long_limit:.1f} s or more; "
             f"the active ceiling is {ceiling:.0%}"
             + (" (melismatic)" if hold_band == "melismatic" else "")
             + "; keep long notes for cadences"
             + f"{where}")

    # A rest that fills half a 2/4 bar is a real breath even though it is only
    # one beat.  Scale the phrase break to the bar; 4/4 stays at 1.5 beats.
    bar_beats = float(v_bars[0]["beats"]) if v_bars else 4.0
    break_beats = max(0.5, min(float(th["phrase_break_beats"]), bar_beats * 0.5))
    verse_medians = verse_phrase_medians(v_bars, break_beats,
                                         int(th["min_phrase_notes"]))
    register_range = (max(verse_medians) - min(verse_medians)
                      if len(verse_medians) >= 2 else None)
    # The target's high, narrow-median verse is valid.  Only flag a verse whose
    # actual range is narrower than the target's observed minimum.  Without a
    # profile, fall back to the old phrase-median heuristic.
    verse_bars = []
    for sec in sections:
        lab = str(sec.get("label") or "").lower()
        if lab.startswith("verse"):
            start = int(sec.get("start_bar", 1)) - 1
            verse_bars.extend(v_bars[start:start + int(sec.get("bars", 0))])
    verse_pitches = [ev["midi"] for b in verse_bars for ev in b["events"]
                     if ev["type"] == "note"]
    verse_actual_range = (max(verse_pitches) - min(verse_pitches)
                          if verse_pitches else None)
    if target_span_min is not None and verse_actual_range is not None:
        if verse_actual_range < target_span_min:
            flag(f"register flat: verse range {verse_actual_range:.0f} st is below "
                 f"the target's {target_span_min:.0f} st; widen the verse")
    elif (register_range is not None
          and register_range < th["verse_register_range_min"]):
        flag(f"register flat: verse line medians span {register_range:.0f} st; "
             f"lift the ajuz 4-7 semitones")

    line_map = None
    craft_sections = sections
    if compiler_report and isinstance(compiler_report.get("line_map"), list):
        line_map = compiler_report["line_map"]
        secs = compiler_report.get("sections")
        if isinstance(secs, list) and secs:
            craft_sections = [{"id": s.get("id"),
                               "label": s.get("kind") or s.get("id"),
                               "bars": s.get("bars", 0),
                               "start_bar": s.get("start_bar")} for s in secs]
    if not line_map:
        line_map = derive_line_map(v_bars, key_info["tonic_pc"])
    lyric_lines = [r for r in line_map if r.get("notes")]

    verse_bars_off_grid = []
    for sec in craft_sections:
        if sec["label"].lower().startswith("verse"):
            if int(sec["bars"]) % int(th["verse_bars_mod"]) != 0:
                if compiler_report:
                    flag(f"verse has {sec['bars']} bars, not whole bayts; "
                         f"one shatr is 4 bars and one bayt is 8")
                else:
                    # An external ABC's source lines and meter breaks do not
                    # give a verse map, so this is a measurement, not a flag.
                    verse_bars_off_grid.append({
                        "section": sec.get("id") or sec.get("label"),
                        "bars": int(sec["bars"])})

    allowed = [int(x) for x in th["line_bars_allowed"]]
    bad_lengths = sorted({int(r["bars"]) for r in lyric_lines
                          if str(r.get("kind") or "").lower() in ("verse", "chorus")
                          and int(r["bars"]) not in allowed})
    # Source-line breaks in an external ABC are a transcription artefact; they
    # do not tell us how many bars a hemistich was meant to take.  Only judge
    # them when the compiler report carries the real line map.  The measured
    # lengths stay in metrics["line_lengths"] for every score.
    if bad_lengths and compiler_report:
        flag(f"lyric line lengths {bad_lengths} bars are outside {allowed}; "
             f"a hemistich should be 2 or 4 bars")

    breath_misses = 0
    cadence_misses = 0
    role_entries = [r for r in lyric_lines if r.get("role")]
    by_section: dict[str, list[dict]] = {}
    for r in role_entries:
        by_section.setdefault(r["section"], []).append(r)
    for entries in by_section.values():
        for i, r in enumerate(entries):
            nxt = entries[i + 1] if i + 1 < len(entries) else None
            gap = max(float(r.get("end_rest") or 0),
                      float(nxt.get("lead_rest") or 0) if nxt else 0)
            if gap < float(th["breath_rest_min"]):
                breath_misses += 1
                flag(f"no breath after {r['line']}; end the hemistich with "
                     f"at least r:{th['breath_rest_min']}")
        for i in range(0, len(entries) - 1, 2):
            a, b = entries[i], entries[i + 1]
            if a.get("role") == "sadr" and a.get("cadence_pc") == 0:
                cadence_misses += 1
                flag(f"sadr {a['line']} cadences on degree 1; save that for "
                     f"the ajuz or the section end")
            if b.get("role") == "ajuz" and b.get("cadence_pc") not in (0, 7):
                cadence_misses += 1
                flag(f"ajuz {b['line']} does not settle on degree 5 or 1")
            if (a.get("role") == "sadr" and b.get("role") == "ajuz"
                    and a.get("cadence_pc") == b.get("cadence_pc")):
                cadence_misses += 1
                flag(f"bayt {i // 2 + 1} in {entries[0]['section']} ends both "
                     f"halves on the same degree; vary the ajuz cadence")

    # Pair lines into bayts and check the 8-bar budget.  A bridge or a section
    # with a metric break is not an 8-bar bayt, and an external ABC's source
    # line breaks are not a reliable line map.
    if compiler_report:
        for sec in craft_sections:
            sec_id = sec.get("id") or sec.get("label")
            label = str(sec.get("label") or "").lower()
            if label.startswith(("intro", "outro", "interlude", "bridge")):
                continue
            if (sec.get("meter_changes") or sec.get("metric_break")
                    or sec.get("meter") not in (None, "", compiler_report.get("meta", {}).get("meter"))):
                continue
            entries = [r for r in lyric_lines if r.get("section") == sec_id]
            for i in range(0, len(entries) - 1, 2):
                total = int(entries[i]["bars"]) + int(entries[i + 1]["bars"])
                if total != int(th["bayt_bars"]):
                    flag(f"bayt {i // 2 + 1} in {sec['label']} spans {total} bars; "
                         f"sadr {entries[i]['bars']} + ajuz {entries[i + 1]['bars']} "
                         f"should be {th['bayt_bars']}")

    # 0.2.12: informational end-hold and very-short-note counts.  These are
    # measurements only: no threshold, no flag and no effect on ok/--strict.
    def last_note_dur(bar: dict) -> float | None:
        last = None
        for ev in bar.get("events") or []:
            if ev["type"] == "note":
                last = float(ev["dur"])
        return last

    lines_for_holds = _lines_for(v_bars, sections, compiler_report)
    line_ends_not_held = 0
    for line in lines_for_holds:
        if not line["bars"]:
            continue
        dur = last_note_dur(line["bars"][-1])
        if dur is not None and dur * 60.0 / tempo < long_limit:
            line_ends_not_held += 1
    section_end_not_held = 0
    for sec in craft_sections:
        start = int(sec.get("start_bar") or 0) - 1
        count = int(sec.get("bars") or 0)
        if start < 0 or count <= 0:
            continue
        last_bar = v_bars[start + count - 1] if start + count <= len(v_bars) else None
        if last_bar is None:
            continue
        dur = last_note_dur(last_bar)
        if dur is not None and dur * 60.0 / tempo < long_limit:
            section_end_not_held += 1
    short_limit = float(th["very_short_note_seconds"])
    very_short_bars = sorted({bi + 1 for bi, bar in enumerate(v_bars)
                              for ev in bar.get("events") or []
                              if ev["type"] == "note"
                              and float(ev["dur"]) * 60.0 / tempo < short_limit})
    very_short_notes = sum(1 for bar in v_bars
                           for ev in bar.get("events") or []
                           if ev["type"] == "note"
                           and float(ev["dur"]) * 60.0 / tempo < short_limit)

    metrics = {
        "line_ends_not_held": line_ends_not_held,
        "section_end_not_held": section_end_not_held,
        "very_short_notes": very_short_notes,
        "very_short_bars": very_short_bars,
        "verse_bars_off_grid": verse_bars_off_grid,
        "long_note_share": round(long_share, 2) if long_share is not None else None,
        "long_note_bars": long_bars,
        "verse_register_range": (round(register_range, 1)
                                  if register_range is not None else None),
        "verse_actual_range": (round(verse_actual_range, 1)
                               if verse_actual_range is not None else None),
        "line_lengths": [int(r["bars"]) for r in lyric_lines
                         if str(r.get("kind") or "").lower() in ("verse", "chorus")],
        "breath_misses": breath_misses,
        "cadence_misses": cadence_misses,
        "lines": len(lyric_lines),
    }
    return {"status": "provisional", "thresholds": th,
            "metrics": metrics, "flags": flags}


# ---------------------------------------------------------------------------
# Template and sameness signals (0.2.4).  Instrumentation, not a quality claim:
# these measure variety, they do not prove excellence, and they never gate a
# build.  Only rhythm_variety and contour_overlap produce flags, and the
# thresholds are provisional.
# ---------------------------------------------------------------------------

VARIETY_KINDS = ("verse", "chorus")


def _kind_of(label: str) -> str | None:
    low = (label or "").lower()
    for kind in ("verse", "chorus", "intro", "outro", "interlude", "bridge",
                 "pre-chorus"):
        if low == kind or low.startswith(kind + "_") or low.startswith(kind + " "):
            return kind
    return low or None


def _rhythm(bar: dict) -> tuple:
    """Pitch-free bar pattern: the sequence of note and rest durations."""
    return tuple((ev["type"][0], float(ev["dur"])) for ev in bar["events"])


def rhythm_variety_ratio(bars: list[dict]) -> float | None:
    """Distinct sung-bar rhythms divided by sung bars.

    A bar is "sung" when it contains a note.  The denominator is sung bars,
    not beats, so a 2/4 song and a 4/4 song with the same amount of variety
    produce comparable ratios; the pattern itself is in quarter-note beats and
    therefore still reflects the meter (a 2/4 bar has fewer slots than 4/4).
    """
    sung = [b for b in bars if any(ev["type"] == "note" for ev in b["events"])]
    if not sung:
        return None
    return round(len({_rhythm(b) for b in sung}) / len(sung), 3)


def _full(bar: dict) -> tuple:
    return tuple((ev["type"][0], float(ev["dur"]), ev.get("midi")) for ev in bar["events"])


def _contour_grams(bars: list[dict]) -> set:
    pitches = [ev["midi"] for bar in bars for ev in bar["events"] if ev["type"] == "note"]
    signs = []
    for a, b in zip(pitches, pitches[1:]):
        signs.append("u" if b > a else "d" if b < a else "s")
    return {tuple(signs[i:i + 3]) for i in range(len(signs) - 2)}


def _compact_bars(nums: list[int], cap: int = 6) -> str:
    text = ",".join(str(n) for n in nums[:cap])
    if len(nums) > cap:
        text += f",+{len(nums) - cap}"
    return f"bars={text}"


def _line_name_list(names: list[str], cap: int = 4) -> str:
    if len(names) <= cap:
        return ", ".join(names)
    return f"{names[0]}..{names[-1]} ({len(names)} lines)"


def _lines_for(v_bars: list[dict], sections: list[dict],
               compiler_report: dict | None) -> list[dict]:
    """[{name, kind, section, bars:[bar,...]}] for verse/chorus lines.

    With a compiler report the lines are the lyric lines (`verse_1.L1`).
    Without one, each verse/chorus section is cut into four-bar chunks.
    """
    lines: list[dict] = []
    lm = (compiler_report or {}).get("line_map")
    if isinstance(lm, list) and lm:
        for r in lm:
            kind = _kind_of(str(r.get("kind") or ""))
            if kind not in VARIETY_KINDS or not r.get("start_bar") or not r.get("end_bar"):
                continue
            lines.append({"name": r["line"], "kind": kind, "section": r.get("section"),
                          "start": int(r["start_bar"]) - 1,
                          "bars": v_bars[int(r["start_bar"]) - 1:int(r["end_bar"])]})
        if lines:
            return lines
    for sec in sections:
        kind = _kind_of(sec["label"])
        if kind not in VARIETY_KINDS:
            continue
        start = int(sec["start_bar"]) - 1
        count = int(sec["bars"])
        for off in range(0, count, 4):
            chunk = v_bars[start + off:start + min(count, off + 4)]
            lines.append({"name": f"{sec['label']}@bar{start + off + 1}", "kind": kind,
                          "section": sec["label"], "start": start + off, "bars": chunk})
    return lines


def analyse_variety(v_bars: list[dict], i_bars: list[dict], sections: list[dict],
                    key_info: dict, compiler_report: dict | None = None,
                    thresholds: dict | None = None) -> dict:
    th = dict(DEFAULTS)
    if thresholds:
        th.update({k: v for k, v in thresholds.items() if k in th})
    flags: list[str] = []

    lines = _lines_for(v_bars, sections, compiler_report)

    # Exact repeats (a repeated chorus) are one piece of music, counted once.
    seen_secs: set = set()
    seen_any: dict[tuple, tuple[str | None, str | None]] = {}
    verbatim_repeats: list[dict] = []
    dup_ranges: list[tuple[int, int]] = []
    rhythm_by_kind: dict[str, dict] = {}
    for sec in sections:
        kind = _kind_of(sec["label"])
        start = int(sec["start_bar"]) - 1
        bars = v_bars[start:start + int(sec["bars"])]
        full_sig = tuple(_full(b) for b in bars)
        if bars:
            if full_sig in seen_any:
                verbatim_repeats.append({
                    "section": sec["label"],
                    "source": seen_any[full_sig][0],
                    "id": sec.get("id"),
                    "source_id": seen_any[full_sig][1],
                    "bars": len(bars),
                })
            else:
                seen_any[full_sig] = (sec["label"], sec.get("id"))
        sig = (kind, full_sig)
        if kind not in VARIETY_KINDS:
            continue
        if sig in seen_secs:
            dup_ranges.append((start, start + len(bars)))
            continue
        seen_secs.add(sig)
        sung = [b for b in bars if any(ev["type"] == "note" for ev in b["events"])]
        slot = rhythm_by_kind.setdefault(kind, {"patterns": set(), "bars": 0})
        slot["bars"] += len(sung)
        slot["patterns"].update(_rhythm(b) for b in sung)
    rhythm_variety = {k: {"distinct": len(v["patterns"]), "bars": v["bars"],
                          "ratio": round(len(v["patterns"]) / v["bars"], 3)}
                      for k, v in rhythm_by_kind.items() if v["bars"]}

    # Whole-song ratio: repeated sections are counted once, like the per-kind
    # ratios above, so a copied chorus is not rewarded for adding variety.
    keep = [i for i in range(len(v_bars))
            if not any(lo <= i < hi for lo, hi in dup_ranges)]
    sung_all = [v_bars[i] for i in keep
                if any(ev["type"] == "note" for ev in v_bars[i]["events"])]
    whole_ratio = (round(len({_rhythm(b) for b in sung_all}) / len(sung_all), 3)
                   if sung_all else None)
    pattern_counts: dict[tuple, int] = {}
    for bar in sung_all:
        pat = _rhythm(bar)
        pattern_counts[pat] = pattern_counts.get(pat, 0) + 1
    shared_patterns = {p for p, count in pattern_counts.items() if count > 1}
    shared_bars = [i + 1 for i in keep
                   if any(ev["type"] == "note" for ev in v_bars[i]["events"])
                   and _rhythm(v_bars[i]) in shared_patterns]
    rhythm_whole = {"distinct": len({_rhythm(b) for b in sung_all}),
                    "bars": len(sung_all), "ratio": whole_ratio,
                    "shared_bars": shared_bars[:6],
                    "shared_bars_all": shared_bars,
                    "shared_bars_total": len(shared_bars)}

    # Lines inside a repeated section are the same music; keep the first copy.
    # Identical lines inside one section are NOT merged: that is the template.
    uniq = [ln for ln in lines
            if not any(lo <= ln["start"] < hi for lo, hi in dup_ranges)]

    for kind, info in rhythm_variety.items():
        if info["ratio"] < float(th["rhythm_variety_min"]):
            owners: dict[tuple, list[str]] = {}
            for ln in uniq:
                if ln["kind"] != kind:
                    continue
                for pat in {_rhythm(b) for b in ln["bars"]}:
                    owners.setdefault(pat, []).append(ln["name"])
            shared = []
            for names in owners.values():
                if len(names) > 1:
                    for n in names:
                        if n not in shared:
                            shared.append(n)
            order = [ln["name"] for ln in uniq if ln["name"] in shared]
            who = _line_name_list(order) if order else kind
            flags.append(f"{kind} rhythm variety {info['ratio']:.2f} < "
                         f"{th['rhythm_variety_min']}: {who} share rhythm patterns "
                         f"({info['distinct']} patterns in {info['bars']} bars; "
                         f"distinct (type, duration) bar patterns / sung bars, "
                         f"pitch ignored)")

    if (whole_ratio is not None
            and whole_ratio < float(th["rhythm_variety_min"])):
        where = f"; {_compact_bars(rhythm_whole['shared_bars'])}" \
            if rhythm_whole["shared_bars"] else ""
        flags.append(f"whole-song rhythm variety {whole_ratio:.2f} < "
                     f"{th['rhythm_variety_min']}: the song shares rhythm patterns"
                     f"{where} ({rhythm_whole['distinct']} patterns in "
                     f"{rhythm_whole['bars']} sung bars; distinct (type, duration) "
                     f"bar patterns / sung bars, pitch ignored)")

    contour_overlap: dict[str, dict] = {}
    for kind in VARIETY_KINDS:
        grams = [(ln["name"], _contour_grams(ln["bars"])) for ln in uniq if ln["kind"] == kind]
        grams = [(n, g) for n, g in grams if g]
        pairs = []
        for i in range(len(grams)):
            for j in range(i + 1, len(grams)):
                union = grams[i][1] | grams[j][1]
                pairs.append((len(grams[i][1] & grams[j][1]) / len(union),
                              grams[i][0], grams[j][0]))
        if not pairs:
            continue
        mean = sum(p[0] for p in pairs) / len(pairs)
        contour_overlap[kind] = {"mean": round(mean, 3), "lines": len(grams)}
        if mean > float(th["contour_overlap_max"]):
            involved = []
            for score, a, b in pairs:
                if score > float(th["contour_overlap_max"]):
                    for n in (a, b):
                        if n not in involved:
                            involved.append(n)
            order = [n for n, _ in grams if n in involved] or [n for n, _ in grams]
            flags.append(f"{kind} contour overlap {mean:.2f} > {th['contour_overlap_max']}: "
                         f"{_line_name_list(order)} repeat one contour")

    # Information only: no flags below this line.
    tonic = key_info["tonic_pc"]
    finals = []
    for ln in uniq:
        if ln["kind"] != "verse":
            continue
        notes = [ev for b in ln["bars"] for ev in b["events"] if ev["type"] == "note"]
        if notes:
            finals.append((notes[-1]["midi"] - tonic) % 12)
    cadence_variety = None
    if finals:
        top = max(set(finals), key=finals.count)
        cadence_variety = {"distinct": len(set(finals)), "lines": len(finals),
                           "top_degree_pc": top,
                           "top_share": round(finals.count(top) / len(finals), 3)}

    ins_by_kind: dict[str, set] = {}
    seen_ins: set = set()
    for sec in sections:
        kind = _kind_of(sec["label"])
        start = int(sec["start_bar"]) - 1
        bars = i_bars[start:start + int(sec["bars"])]
        sig = (kind, tuple(_full(b) for b in bars))
        if sig in seen_ins:
            continue
        seen_ins.add(sig)
        ins_by_kind.setdefault(kind, set()).update(_full(b) for b in bars if any(
            ev["type"] == "note" for ev in b["events"]))
    ins_variety = {k: len(v) for k, v in ins_by_kind.items() if v}

    chord_seq = [b["chords"][0] for b in v_bars if b.get("chords")]
    changes = sum(1 for a, b in zip(chord_seq, chord_seq[1:]) if a != b)
    chord_variety = {"distinct": len(set(chord_seq)),
                     "changes_per_bar": round(changes / len(v_bars), 3) if v_bars else None}

    return {
        "status": "provisional",
        "metrics": {
            "rhythm_variety": rhythm_variety,
            "rhythm_variety_whole": rhythm_whole,
            "verbatim_repeats": verbatim_repeats,
            "contour_overlap": contour_overlap,
            "cadence_variety": cadence_variety,
            "ins_variety": ins_variety,
            "chord_variety": chord_variety,
        },
        "flags": flags,
    }
