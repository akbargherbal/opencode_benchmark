#!/usr/bin/env python3
"""v0.2.13: separate the 16 good fixtures from the 6 weak ones.

Fixtures 07-score.txt, 11-score.txt and 16-score.txt were retired by the
user, so they take no part in this test.

The two measures are the real defect the user named:
  step_ratio   share of vocal moves of a whole step or less (walking a scale)
  repeat_ratio share of vocal moves that repeat the pitch (no motif returns)

The test reads the fixtures and the shipped bands at run time; no values are
hard-coded here. It asserts:
  (a) the good and weak groups do not overlap on either measure;
  (b) each band sits strictly inside its gap;
  (c) no good score shows a step or repeat entry on the default card;
  (d) every weak score shows both entries.

Run: python3 -m unittest tests.test_separation -v
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(BASE, "scripts")
FIXTURES = os.path.join(BASE, "tests", "fixtures")
PROFILE = os.path.join(BASE, "assets", "target_profile.json")
GOOD = ["s00"] + [f"g{i:02d}" for i in range(1, 16)]
WEAK = [f"a{i:02d}" for i in range(1, 7)]


def measure(label: str) -> dict:
    group = "good" if label in GOOD else "weak"
    path = os.path.join(FIXTURES, group, f"{label}.abc")
    p = subprocess.run(
        [sys.executable, os.path.join(SCRIPTS, "validate_and_inspect.py"),
         path, "--json"],
        capture_output=True, text=True, cwd=BASE)
    if p.returncode != 0:
        raise AssertionError(f"{label}: inspect exited {p.returncode}\n{p.stdout}")
    return json.loads(p.stdout)


class SeparationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.good = {label: measure(label) for label in GOOD}
        cls.weak = {label: measure(label) for label in WEAK}
        with open(PROFILE, encoding="utf-8") as f:
            cls.bands = json.load(f)["bands"]

    def good_step_max(self):
        return max(d["step_ratio"] for d in self.good.values())

    def weak_step_min(self):
        return min(d["step_ratio"] for d in self.weak.values())

    def good_repeat_min(self):
        return min(d["repeat_ratio"] for d in self.good.values())

    def weak_repeat_max(self):
        return max(d["repeat_ratio"] for d in self.weak.values())

    def test_groups_do_not_overlap(self):
        with self.subTest(measure="step"):
            self.assertLess(self.good_step_max(), self.weak_step_min())
        with self.subTest(measure="repeat"):
            self.assertLess(self.weak_repeat_max(), self.good_repeat_min())

    def test_bands_sit_inside_the_gaps(self):
        step_max = self.bands["step_ratio_max"]["max"]
        repeat_min = self.bands["repeat_ratio_min"]["min"]
        self.assertLess(self.good_step_max(), step_max)
        self.assertLess(step_max, self.weak_step_min())
        self.assertLess(self.weak_repeat_max(), repeat_min)
        self.assertLess(repeat_min, self.good_repeat_min())

    def test_no_good_score_is_flagged_for_step_or_repeat(self):
        flagged = {label: [d for d in data.get("target_deltas") or []
                           if d.startswith(("step ", "repeat "))]
                   for label, data in self.good.items()}
        self.assertEqual({k: v for k, v in flagged.items() if v}, {})

    def test_every_weak_score_is_flagged_for_both(self):
        missing = {label: [m for m in ("step", "repeat")
                           if not any(d.startswith(m + " ")
                                      for d in data.get("target_deltas") or [])]
                   for label, data in self.weak.items()}
        self.assertEqual({k: v for k, v in missing.items() if v}, {})


if __name__ == "__main__":
    unittest.main()
