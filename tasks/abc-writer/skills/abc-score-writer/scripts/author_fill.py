#!/usr/bin/env python3
"""Turn lyric-line degree strings into a Fill JSON skeleton.

Input is a small JSON object mapping an intake line id to one `voc` string::

    {"verse_1.L1": "1:.5 b2:.5 1:1", "verse_1.L2": "b3:1 2:1"}

The script finds the skeleton bars that own each line through its ``@line``
``syl`` references, cuts the string at the bar lines, and writes one
``[voc, ins]`` row per bar in section order.  It is a mechanical helper, not a
composer: it does not choose pitches.

Usage::

    python3 scripts/author_fill.py --skeleton blueprint_skeleton.json \\
        --lines lines.json --out fill.json [--merge old_fill.json] [--breath]

``--merge`` keeps the existing ``ins``/``ch``/``syl`` and meta, replacing only
the ``voc`` cells for the supplied lines.  ``--breath`` reserves the compiler's
trailing breath in each line's last bar (a half bar, capped at two beats).
A note that crosses a bar line is an error naming the bar; a bar that carries
two lyric lines is out of scope for v1 and points to hand-written rows.
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import re
import sys
from fractions import Fraction

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from compile_abc import bar_beats, parse_meter  # noqa: E402

LINE_RE = re.compile(r"@([^:\s]+):")


class FillError(Exception):
    pass


def load_json(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def dur_of(token: str) -> Fraction:
    text = token.strip()
    if text.startswith("r:"):
        text = text[2:]
    elif text.startswith("(") and text.endswith(")"):
        parts = text[1:-1].split()
        return sum((dur_of(p) for p in parts), Fraction(0))
    else:
        text = text.rsplit(":", 1)[-1]
    text = text.rstrip("~")
    if "/" in text:
        a, b = text.split("/", 1)
        return Fraction(int(a), int(b))
    return Fraction(text).limit_denominator(64)


def split_units(text: str) -> list[str]:
    """Split on spaces outside parentheses; keep groups as one unit."""
    units: list[str] = []
    buf: list[str] = []
    depth = 0
    for ch in text or "":
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        if ch.isspace() and depth == 0:
            if buf:
                units.append("".join(buf))
                buf = []
            continue
        buf.append(ch)
    if buf:
        units.append("".join(buf))
    return units


def fmt_beats(value: Fraction) -> str:
    if value.denominator == 1:
        return str(value.numerator)
    return f"{value.numerator}/{value.denominator}"


def line_bars(skeleton: dict) -> dict[str, list[tuple[str, int, int]]]:
    """Map line id to (section id, bar index, bar beats), in skeleton order."""
    out: dict[str, list[tuple[str, int, int]]] = {}
    for sec in skeleton.get("sections") or []:
        sec_meter = parse_meter(sec.get("meter") or skeleton["meta"].get("meter", "4/4"))
        for bi, bar in enumerate(sec.get("bars") or []):
            syl = bar.get("syl")
            if not syl:
                continue
            refs = LINE_RE.findall(str(syl))
            if not refs:
                raise FillError(
                    f"{sec['id']} bar {bi + 1} has literal syl; author_fill "
                    f"needs @line references from intake")
            ids = list(dict.fromkeys(refs))
            if len(ids) > 1:
                raise FillError(
                    f"{sec['id']} bar {bi + 1} carries lines {', '.join(ids)}; "
                    f"hand-write this row")
            meter = parse_meter(bar["meter"]) if bar.get("meter") else sec_meter
            out.setdefault(ids[0], []).append(
                (sec["id"], bi, int(bar_beats(meter))))
    return out


def cut_line(text: str, bars: list[tuple[str, int, int]],
             breath: int = 0) -> list[str]:
    units = split_units(text)
    if not units:
        raise FillError("empty voc line")
    out = [[] for _ in bars]
    bi = 0
    pos = Fraction(0)
    for unit in units:
        dur = dur_of(unit)
        if dur <= 0:
            out[bi].append(unit)
            continue
        while dur > 0:
            if bi >= len(bars):
                raise FillError(
                    f"line needs more than {len(bars)} bars; the last note "
                    f"falls after {bars[-1][0]} bar {bars[-1][1] + 1}")
            cap = Fraction(bars[bi][2])
            room = cap - pos
            if dur <= room:
                out[bi].append(unit)
                pos += dur
                dur = Fraction(0)
                if pos == cap:
                    bi += 1
                    pos = Fraction(0)
                break
            if unit.startswith("r:"):
                # Rests are safe to split at a bar line.
                out[bi].append("r:" + fmt_beats(room))
                dur -= room
                bi += 1
                pos = Fraction(0)
                continue
            raise FillError(
                f"note crosses {bars[bi][0]} bar {bars[bi][1] + 1}; "
                f"shorten it or split it with a tie (~)")
    if bi < len(bars) and pos:
        raise FillError(
            f"{bars[bi][0]} bar {bars[bi][1] + 1} is short by "
            f"{fmt_beats(Fraction(bars[bi][2]) - pos)} beats")
    if bi < len(bars):
        raise FillError(
            f"line stops before {bars[bi][0]} bar {bars[bi][1] + 1}")
    if breath:
        last = len(out) - 1
        cap = Fraction(bars[last][2])
        required = min(Fraction(breath), cap / 2)
        trailing = Fraction(0)
        for unit in reversed(out[last]):
            if unit.startswith("r:"):
                trailing += dur_of(unit)
            else:
                break
        if trailing < required:
            need = required - trailing
            missing = need
            # Shorten a trailing simple note to make room.
            for i in range(len(out[last]) - 1, -1, -1):
                unit = out[last][i]
                if unit.startswith("r:"):
                    continue
                if unit.startswith("("):
                    raise FillError(
                        f"{bars[last][0]} bar {bars[last][1] + 1} ends in a "
                        f"group; split the last note or drop --breath")
                token, dur_text = unit.rsplit(":", 1)
                have = dur_of(unit)
                room = dur_of(unit) - Fraction(1, 4)
                take = min(need, room)
                if take <= 0:
                    continue
                new = have - take
                out[last][i] = f"{token}:{fmt_beats(new)}"
                need -= take
                if need <= 0:
                    break
            if need > 0:
                raise FillError(
                    f"{bars[last][0]} bar {bars[last][1] + 1} has no room for "
                    f"a {fmt_beats(required)}-beat breath")
            out[last].append("r:" + fmt_beats(missing if trailing else required))
        total = sum((dur_of(u) for u in out[last]), Fraction(0))
        if total < cap:
            out[last].append("r:" + fmt_beats(cap - total))
    return [" ".join(units) if units else "rest" for units in out]


def load_merge(path: str | None) -> dict:
    if not path:
        return {"meta": {}, "motifs": {}, "fill": {}}
    data = load_json(path)
    out = copy.deepcopy(data)
    out.setdefault("meta", {})
    out.setdefault("motifs", {})
    out.setdefault("fill", {})
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--skeleton", required=True)
    ap.add_argument("--lines", required=True,
                    help="JSON {line id: degree string} (voc only)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--merge", default=None,
                    help="keep ins/ch/syl and meta from this Fill")
    ap.add_argument("--breath", action="store_true",
                    help="reserve the compiler's trailing breath per line")
    args = ap.parse_args()

    skeleton = load_json(args.skeleton)
    lines = load_json(args.lines)
    if not isinstance(lines, dict):
        print("lines JSON must be an object {line id: degree string}",
              file=sys.stderr)
        return 2
    owners = line_bars(skeleton)
    unknown = sorted(set(lines) - set(owners))
    if unknown:
        print(f"unknown line id(s): {', '.join(unknown)}", file=sys.stderr)
        return 2
    fill = load_merge(args.merge)
    missing = sorted(set(owners) - set(lines))
    if missing and not args.merge:
        print(f"no voc line for {', '.join(missing)}; pass --merge or add "
              f"the line", file=sys.stderr)
        return 2

    for line_id, text in lines.items():
        bars = owners[line_id]
        try:
            cells = cut_line(str(text), bars, 2 if args.breath else 0)
        except FillError as exc:
            print(f"{line_id}: {exc}", file=sys.stderr)
            return 2
        for (sec_id, bi, _beats), voc in zip(bars, cells):
            rows = fill["fill"].setdefault(sec_id, [])
            while len(rows) <= bi:
                rows.append(["rest", "rest"])
            row = rows[bi]
            if isinstance(row, dict):
                row["voc"] = voc
            elif isinstance(row, list):
                if row:
                    row[0] = voc
                else:
                    row.extend([voc, "rest"])
            else:
                rows[bi] = [voc, "rest"]

    # Every skeleton bar needs a row so the compiler sees a complete Fill.
    for sec in skeleton.get("sections") or []:
        if sec.get("same_as"):
            continue
        rows = fill["fill"].get(sec["id"])
        if rows is None:
            rows = fill["fill"][sec["id"]] = []
        while len(rows) < len(sec.get("bars") or []):
            rows.append(["rest", "rest"])

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(fill, f, ensure_ascii=False, indent=1)
        f.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
