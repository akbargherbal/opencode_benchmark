#!/usr/bin/env python3
"""0.2.8 WP8: flags name the bars responsible, with full lists under --verbose."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(BASE, "scripts")
ASSETS = os.path.join(BASE, "assets")
BEAR = os.path.join(BASE, "tests", "fixtures", "target", "agent",
                    "bear_agent_4-4_93bpm.abc")
EXAMPLE = os.path.join(ASSETS, "example_song.abc")


def run(args):
    return subprocess.run([sys.executable] + args, capture_output=True,
                          text=True, cwd=BASE)


def inspect(path, *extra):
    p = run([os.path.join(SCRIPTS, "validate_and_inspect.py"), path, "--json",
             *extra])
    return json.loads(p.stdout)


class FlagLocationTests(unittest.TestCase):
    def test_rhythm_and_long_note_flags_name_bars(self):
        data = inspect(BEAR)
        deltas = {d["metric"]: d["text"] for d in data["target_compare"]}
        self.assertIn("bars", deltas["rhythm_variety"])
        # 0.2.13: the bear's 1-beat notes are under 1 s at 93 BPM, so the
        # long-note flag is gone; the responsible bars stay in flag_locations.
        self.assertEqual([f for f in data["craft"]["flags"] if "held" in f], [])
        self.assertGreater(len(data["flag_locations"]["long_note"]), 0)
        self.assertTrue(any("bars=" in f for f in data["variety_flags"]))

    def test_step_and_repeat_deltas_name_bars(self):
        data = inspect(EXAMPLE)
        deltas = {d["metric"]: d["text"] for d in data["target_compare"]}
        self.assertIn("bars", deltas["step"])
        self.assertIn("bars", deltas["repeat"])
        compact = deltas["step"].split("bars=", 1)[1].split(";")[0]
        self.assertLessEqual(len(compact.split(",")), 7)

    def test_json_carries_full_locations_and_verbose_prints_them(self):
        data = inspect(BEAR)
        locs = data["flag_locations"]
        self.assertIn("rhythm_variety", locs)
        self.assertIn("long_note", locs)
        self.assertGreater(len(locs["rhythm_variety"]), 0)
        verbose = run([os.path.join(SCRIPTS, "validate_and_inspect.py"),
                       BEAR, "--verbose"]).stdout
        self.assertIn("LOCATIONS (full)", verbose)


class VeryShortLocationTests(unittest.TestCase):
    def short_abc(self):
        tmp = tempfile.mkdtemp(prefix="abc_short_notes_")
        path = os.path.join(tmp, "song.abc")
        body = ("D " * 16 + "|\n") * 8
        with open(path, "w", encoding="utf-8") as f:
            f.write("X:1\nM:4/4\nL:1/16\nQ:1/4=180\nK:Dm\n"
                    "V: Vocal\n% verse\n" + body
                    + "V: Ins\n" + ("z16|\n" * 8))
        return path

    def held_abc(self):
        tmp = tempfile.mkdtemp(prefix="abc_held_notes_")
        path = os.path.join(tmp, "song.abc")
        # 0.2.13 measures holds in seconds: at 74 BPM two beats are 1.62 s,
        # so these line ends really are held for 1 s or more.
        body = ("D8 D8|\n") * 8
        with open(path, "w", encoding="utf-8") as f:
            f.write("X:1\nM:4/4\nL:1/16\nQ:1/4=74\nK:Dm\n"
                    "V: Vocal\n% verse\n" + body
                    + "V: Ins\n" + ("z16|\n" * 8))
        return path

    def test_very_short_notes_name_their_bars(self):
        path = self.short_abc()
        data = inspect(path)
        self.assertIn("very_short_notes", data["flag_locations"])
        self.assertEqual(len(data["flag_locations"]["very_short_notes"]), 8)
        self.assertGreater(data["craft"]["metrics"]["very_short_notes"], 0)
        card = run([os.path.join(SCRIPTS, "validate_and_inspect.py"),
                    path]).stdout
        self.assertIn("INFO very short notes", card)
        self.assertNotIn("CRAFT FLAGS", card)  # info only, never a flag

    def test_no_info_line_when_there_are_no_hits(self):
        path = self.held_abc()
        data = inspect(path)
        self.assertEqual(data["craft"]["metrics"]["very_short_notes"], 0)
        card = run([os.path.join(SCRIPTS, "validate_and_inspect.py"),
                    path]).stdout
        self.assertNotIn("INFO very short notes", card)
        self.assertNotIn("INFO line ends not held", card)
        self.assertNotIn("INFO section ends not held", card)


if __name__ == "__main__":
    unittest.main()
