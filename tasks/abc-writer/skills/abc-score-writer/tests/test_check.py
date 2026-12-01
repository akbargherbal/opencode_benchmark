#!/usr/bin/env python3
"""0.2.8 WP7: `compile_abc.py --check` is a dry run.

It reports every per-bar fill problem in one pass and the craft/variety card
without writing an ABC file or calling abc2midi.
"""

from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
import tempfile
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(BASE, "scripts")
ASSETS = os.path.join(BASE, "assets")
SKELETON = os.path.join(ASSETS, "example_blueprint_skeleton.json")
FILL = os.path.join(ASSETS, "example_fill.json")
INTAKE = os.path.join(ASSETS, "example_intake.json")

sys.path.insert(0, SCRIPTS)
from craft_checks import analyse_craft  # noqa: E402


def run(args):
    return subprocess.run([sys.executable] + args, capture_output=True,
                          text=True, cwd=BASE)


def check(*extra):
    return run([os.path.join(SCRIPTS, "compile_abc.py"),
                "--skeleton", SKELETON, "--fill", FILL,
                "--intake", INTAKE, "--check", *extra])


class CheckTests(unittest.TestCase):
    def test_check_reports_style_without_writing_abc(self):
        out = os.path.join(tempfile.mkdtemp(prefix="abc_check_"), "song.abc")
        p = check("-o", out)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("CHECK OK", p.stdout)
        self.assertIn("CRAFT", p.stdout)
        self.assertIn("VARIETY rhythm variety", p.stdout)
        self.assertFalse(os.path.exists(out), "--check must not write ABC")

    def test_check_collects_more_than_one_bar_error(self):
        fill = json.load(open(FILL, encoding="utf-8"))
        bad = copy.deepcopy(fill)
        rows = bad["fill"]["intro"]
        rows[0][0] = "1:1"                 # sums to 1 of 2 beats
        rows[1][0] = "1:1 b2:1 1:1"        # sums to 3 of 2 beats
        path = os.path.join(tempfile.mkdtemp(prefix="abc_badfill_"), "fill.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(bad, f)
        p = run([os.path.join(SCRIPTS, "compile_abc.py"),
                 "--skeleton", SKELETON, "--fill", path,
                 "--intake", INTAKE, "--check"])
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn("CHECK FAILED", p.stdout)
        self.assertIn("bar_sum in intro bar 1", p.stdout)
        self.assertIn("bar_sum in intro bar 2", p.stdout)

    def test_check_json_has_craft_and_variety(self):
        p = check("--json")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        data = json.loads(p.stdout)
        self.assertTrue(data["ok"])
        self.assertIn("metrics", data["craft"])
        self.assertIn("rhythm_variety_whole", data["variety"]["metrics"])


class HoldBandTests(unittest.TestCase):
    def craft(self, band=None, melismatic_ceiling=None):
        events = ([{"type": "note", "dur": 1.0, "midi": 60}]
                  + [{"type": "note", "dur": 0.5, "midi": 62}
                     for _ in range(7)])
        bars = [{"events": events, "beats": 4.0}]
        # 0.2.13 measures holds in seconds: at 60 BPM one beat is one second,
        # so the single 1-beat note stays a long note (1 of 8 = 12.5%).
        meta = {"tempo": 60}
        if band is not None:
            meta["hold_band"] = band
        thresholds = (None if melismatic_ceiling is None else
                      {"long_note_share_max_melismatic": melismatic_ceiling})
        return analyse_craft(bars, [], {"tonic_pc": 2},
                             {"meta": meta}, thresholds)

    def test_default_ceiling_flags_twelve_percent(self):
        flags = [f for f in self.craft()["flags"] if "held" in f]
        self.assertEqual(len(flags), 1)
        self.assertIn("active ceiling is 10%", flags[0])

    def test_melismatic_band_uses_its_own_ceiling(self):
        flags = [f for f in self.craft("melismatic", 0.15)["flags"]
                 if "held" in f]
        self.assertEqual(flags, [])
        flagged = [f for f in self.craft("melismatic", 0.10)["flags"]
                   if "held" in f]
        self.assertEqual(len(flagged), 1)
        self.assertIn("melismatic", flagged[0])
        self.assertIn("active ceiling is 10%", flagged[0])

    def test_shipped_bands_are_equal(self):
        thresholds = json.load(open(
            os.path.join(ASSETS, "craft_thresholds.json"), encoding="utf-8"))
        th = thresholds["thresholds"]
        self.assertEqual(th["long_note_share_max_melismatic"],
                         th["long_note_share_max"])


class InfoCountTests(unittest.TestCase):
    def craft(self, durations, tempo=74, line_map=True, sections=True):
        bars = [{"events": [{"type": "note", "dur": d, "midi": 60}],
                 "beats": 4.0} for d in durations]
        report = {"meta": {"tempo": tempo}}
        if line_map:
            report["line_map"] = [
                {"line": f"L{i}", "section": "verse_1", "kind": "verse",
                 "start_bar": i + 1, "end_bar": i + 1, "bars": 1,
                 "notes": 1, "role": "sadr", "cadence_pc": 2}
                for i in range(len(durations))]
        if sections:
            report["sections"] = [{"id": "verse_1", "kind": "verse",
                                   "bars": len(durations), "start_bar": 1}]
        sec_views = ([{"label": "verse_1", "bars": len(durations),
                       "start_bar": 1}] if sections else [])
        return analyse_craft(bars, sec_views, {"tonic_pc": 2}, report)

    def test_held_and_unheld_line_ends_are_counted(self):
        # At 60 BPM one beat is one second, so the hold threshold is 1 beat.
        cm = self.craft([0.5, 1.0, 2.0], tempo=60)["metrics"]
        self.assertEqual(cm["line_ends_not_held"], 1)
        self.assertEqual(cm["section_end_not_held"], 0)
        cm = self.craft([1.0, 0.5], tempo=60)["metrics"]
        self.assertEqual(cm["line_ends_not_held"], 1)
        self.assertEqual(cm["section_end_not_held"], 1)

    def test_very_short_notes_depend_on_tempo(self):
        slow = self.craft([0.25, 0.5], tempo=74)["metrics"]
        fast = self.craft([0.25, 0.5], tempo=120)["metrics"]
        self.assertEqual(slow["very_short_notes"], 0)
        self.assertEqual(fast["very_short_notes"], 1)
        self.assertEqual(fast["very_short_bars"], [1])

    def test_info_counts_are_not_flags(self):
        got = self.craft([0.125, 0.25], tempo=74)
        self.assertGreater(got["metrics"]["very_short_notes"], 0)
        self.assertEqual([f for f in got["flags"] if "short" in f
                          or "held" in f], [])


if __name__ == "__main__":
    unittest.main()
