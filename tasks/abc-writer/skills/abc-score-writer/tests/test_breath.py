#!/usr/bin/env python3
"""0.2.8 WP3: middle-weighted syllable split and the breath error text."""

from __future__ import annotations

import contextlib
import io
import os
import re
import sys
import unittest
from fractions import Fraction

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(BASE, "scripts")
sys.path.insert(0, SCRIPTS)
from compile_abc import CompileError, ensure_breath  # noqa: E402
from compile_abc import compile_blueprint  # noqa: E402
from intake_lyrics import bar_syllable_ranges  # noqa: E402
from validate_and_inspect import print_auto_breath  # noqa: E402

RANGE_RE = re.compile(r"@L:(\d+)-(\d+)$")


def sizes(line_id: str, count: int, bars: int, reserve: int = 0) -> list[int]:
    out = []
    for rng in bar_syllable_ranges(line_id, count, bars, reserve):
        m = RANGE_RE.search(rng)
        assert m, rng
        lo, hi = int(m.group(1)), int(m.group(2))
        out.append(hi - lo + 1)
    return out


class SyllableSplitTests(unittest.TestCase):
    def test_eighteen_over_four_is_middle_weighted(self):
        self.assertEqual(sizes("L", 18, 4), [4, 5, 5, 4])

    def test_last_bar_never_takes_the_extra_syllable(self):
        for count in range(1, 41):
            for bars in range(1, min(count, 8) + 1):
                got = sizes("L", count, bars)
                self.assertEqual(sum(got), count, (count, bars, got))
                if bars > 1:
                    self.assertLessEqual(got[-1], max(got[:-1]),
                                         (count, bars, got))

    def test_count_smaller_than_bars_uses_one_bar_per_syllable(self):
        self.assertEqual(sizes("L", 3, 8), [1, 1, 1])


class BreathErrorTests(unittest.TestCase):
    def test_error_names_section_bar_and_groups(self):
        events = [{"type": "note", "dur": Fraction(1, 4), "midi": 60}
                  for _ in range(8)]
        with self.assertRaises(CompileError) as ctx:
            ensure_breath(events, 1.0, "verse_1", 3)
        msg = str(ctx.exception)
        self.assertIn("verse_1 bar 3", msg)
        self.assertIn("8 vocal groups", msg)
        self.assertIn("move a syllable to a neighbouring bar", msg)
        self.assertNotIn("shorten an earlier note", msg)
        self.assertEqual(ctx.exception.code, "breath_space")
        self.assertEqual(ctx.exception.section, "verse_1")
        self.assertEqual(ctx.exception.bar, 3)

    def test_shortening_reports_the_freed_beats(self):
        events = [{"type": "note", "dur": Fraction(2), "midi": 60}]
        freed = ensure_breath(events, 1.0, "verse_1", 1)
        self.assertEqual(freed, Fraction(1))
        self.assertEqual(events[0]["dur"], Fraction(1))

    def test_auto_breath_is_printed_as_info(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            print_auto_breath({"auto_breath": [
                {"section": "verse_1", "bar": 4, "beats": 0.25,
                 "required": 1.0}]})
        self.assertIn("INFO compiler shortened verse_1 bar 4 by 0.25 beats",
                      buf.getvalue())


def old_bar_syllable_ranges(line_id: str, count: int, bars: int) -> list[str]:
    """Frozen 0.2.8 splitter, for the reserve=0 property test."""
    bars = max(1, min(bars, count))
    base, rem = divmod(count, bars)
    sizes = [base] * bars
    if rem:
        order = (list(range(bars - 1)) if bars > 1 else [0])
        center = (bars - 1) / 2
        order.sort(key=lambda i: (abs(i - center), i))
        for i in order[:rem]:
            sizes[i] += 1
    out, start = [], 1
    for n in sizes:
        if n:
            out.append(f"@{line_id}:{start}-{start + n - 1}")
            start += n
    return out


def tiny_blueprint(breath=None, meter="2/4", voc="1:1 1:1"):
    meta = {"key": "Dm", "meter": meter, "tempo": 74}
    if breath is not None:
        meta["breath_beats"] = breath
    return {"meta": meta, "sections": [{"id": "break", "kind": "interlude",
            "bars": [{"ch": "Dm", "syl": "@L1:1-2", "voc": voc, "ins": "rest"},
                     {"ch": "Dm", "syl": "@L2:1-2", "voc": voc,
                      "ins": "rest"}]}]}


TINY_INTAKE = {"lines": [
    {"id": "L1", "role": "sadr", "syllables": ["a", "b"], "text": "a b"},
    {"id": "L2", "role": "ajuz", "syllables": ["c", "d"], "text": "c d"},
]}


class BreathBeatsTests(unittest.TestCase):
    def compile(self, bp):
        return compile_blueprint(bp, TINY_INTAKE)

    def test_unset_keeps_the_0_2_8_shortening(self):
        bp = tiny_blueprint(voc="1:.25 1:.25 1:.25 1:.25")
        result = self.compile(bp)
        self.assertFalse(result["ok"])
        self.assertEqual(result["errors"][0]["code"], "breath_space")
        self.assertIn("r:1", result["errors"][0]["msg"])

    def test_explicit_breath_fits_a_bar_the_default_cannot(self):
        bp = tiny_blueprint(breath=0.75)
        result = self.compile(bp)
        self.assertTrue(result["ok"], result.get("errors"))
        self.assertEqual(result["report"]["meta"]["breath_beats"], 0.75)
        self.assertEqual(result["report"]["auto_breath"][0]["required"], 0.75)

    def test_short_breath_is_clamped_and_warned(self):
        bp = tiny_blueprint(breath=0.25, meter="4/4", voc="1:2 1:2")
        result = self.compile(bp)
        self.assertTrue(result["ok"], result.get("errors"))
        self.assertEqual(result["report"]["auto_breath"][0]["required"], 0.5)
        self.assertEqual(result["report"]["warnings"][0]["code"],
                         "breath_clamped")

    def test_four_four_explicit_breath_holds_both_roles(self):
        bp = tiny_blueprint(breath=1.0, meter="4/4", voc="1:2 1:2")
        result = self.compile(bp)
        self.assertTrue(result["ok"], result.get("errors"))
        ends = [x["end_rest"] for x in result["report"]["line_map"]]
        self.assertEqual(ends, [1.0, 1.0])

    def test_printer_names_the_active_breath_only_when_set(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            print_auto_breath({"breath_beats": 0.75, "auto_breath": []})
        self.assertIn("INFO breath 0.75 beats (meta.breath_beats; "
                      "v0.2.8 default 1)", buf.getvalue())
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            print_auto_breath({"auto_breath": []})
        self.assertNotIn("INFO breath", buf.getvalue())


class CadenceReserveTests(unittest.TestCase):
    def test_zero_matches_the_frozen_0_2_8_split(self):
        for count in range(1, 31):
            for bars in range(1, min(count, 8) + 1):
                self.assertEqual(
                    bar_syllable_ranges("L", count, bars, 0),
                    old_bar_syllable_ranges("L", count, bars),
                    (count, bars))

    def test_reserve_keeps_contiguous_ranges(self):
        for count in range(3, 31):
            for bars in range(2, min(count, 8) + 1):
                for reserve in (1, 2):
                    got = bar_syllable_ranges("L", count, bars, reserve)
                    nums = [tuple(map(int, (r.split(":")[1]).split("-")))
                            for r in got]
                    self.assertEqual(nums[0][0], 1, (count, bars, reserve))
                    self.assertEqual(nums[-1][1], count, (count, bars, reserve))
                    self.assertEqual([cur for prev, cur in zip(nums, nums[1:])
                                      if prev[1] + 1 != cur[0]], [],
                                     (count, bars, reserve))

    def test_reserve_one_shrinks_only_a_multi_syllable_last_bar(self):
        self.assertEqual(sizes("L", 4, 2, 1), [3, 1])
        self.assertEqual(sizes("L", 2, 2, 1), [1, 1])

    def test_skeleton_with_reserve_two_compiles(self):
        import json
        import os
        import subprocess
        import tempfile
        tmp = tempfile.mkdtemp(prefix="abc_reserve_")
        prompt = os.path.join(BASE, "assets", "example_prompt.txt")
        skel = os.path.join(tmp, "skel.json")
        p = subprocess.run(
            [sys.executable, os.path.join(SCRIPTS, "intake_lyrics.py"),
             "--in", prompt, "-o", os.path.join(tmp, "intake.json"),
             "--skeleton", skel, "--cadence-reserve", "2",
             "--generic-progression"],
            capture_output=True, text=True, cwd=BASE)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("CADENCE last bar of each line gives up 2", p.stdout)
        skeleton = json.load(open(skel, encoding="utf-8"))
        m = re.match(r"(\d+)/(\d+)", skeleton["meta"]["meter"])
        beats = int(m.group(1)) * 4 // int(m.group(2))

        def row(bar):
            n = 0
            for rng in re.findall(r"@[^:]+:(\d+)-(\d+)", str(bar.get("syl") or "")):
                n += int(rng[1]) - int(rng[0]) + 1
            notes = ["1:.25"] * n
            rest = beats - n * 0.25
            if rest > 0:
                notes.append(f"r:{rest:g}")
            return [" ".join(notes), "rest"]

        fill = {"meta": {}, "motifs": {}, "fill": {
            sec["id"]: [row(bar) for bar in sec["bars"]]
            for sec in skeleton["sections"] if not sec.get("same_as")}}
        fpath = os.path.join(tmp, "fill.json")
        with open(fpath, "w", encoding="utf-8") as f:
            json.dump(fill, f)
        p = subprocess.run(
            [sys.executable, os.path.join(SCRIPTS, "compile_abc.py"),
             "--check", "--skeleton", skel, "--fill", fpath,
             "--intake", os.path.join(tmp, "intake.json")],
            capture_output=True, text=True, cwd=BASE)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertNotIn("syl_mismatch", p.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
