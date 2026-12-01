#!/usr/bin/env python3
"""v0.2.13 gate: the sixteen user-rated good scores must show a clean card.

"Clean" is defined in docs/PLAN_v0.2.13.md section 2. The files are the
must-pass set: s00 plus g01-g15 in tests/fixtures/good/. They were rated 8/10
or better by the user, so a style warning on any of them is a false alarm.

Run: python3 -m unittest tests.test_must_pass_set -v
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(BASE, "scripts")
FIXTURES = os.path.join(BASE, "tests", "fixtures", "good")
GOOD = ["s00"] + [f"g{i:02d}" for i in range(1, 16)]

STYLE_LINE = re.compile(
    r"(CRAFT|TARGET|VARIETY|PACE) \(info\)|TARGET |DURATION|"
    r"CRAFT FLAGS|TARGET FLAGS|VARIETY FLAGS|PACE ")


def run(args):
    return subprocess.run([sys.executable] + args, capture_output=True,
                          text=True, cwd=BASE)


def inspect(path):
    """Run the inspector three ways, as tests/test_roundtrip.py::_inspect does."""
    binary = os.environ.get("ABC2MIDI") or shutil.which("abc2midi")
    extra = ["--abc2midi", binary] if binary else []
    plain = run([os.path.join(SCRIPTS, "validate_and_inspect.py"), path,
                 "--json"] + extra)
    strict = run([os.path.join(SCRIPTS, "validate_and_inspect.py"), path,
                  "--json", "--strict"] + extra)
    card = run([os.path.join(SCRIPTS, "validate_and_inspect.py"), path] + extra)
    try:
        data = json.loads(plain.stdout)
    except json.JSONDecodeError:
        data = {}
    return data, plain.returncode, strict.returncode, card.stdout


class MustPassSetTests(unittest.TestCase):
    def test_good_scores_have_a_clean_card(self):
        for label in GOOD:
            with self.subTest(label=label):
                path = os.path.join(FIXTURES, f"{label}.abc")
                self.assertTrue(os.path.isfile(path), path)
                data, rc, rc_strict, card = inspect(path)
                self.assertEqual(rc, 0, f"{label}: inspect exit {rc}\n{card}")
                self.assertEqual(rc_strict, 0,
                                 f"{label}: --strict exit {rc_strict}\n{card}")
                self.assertTrue(data.get("ok"), f"{label}: ok is false")
                midi = data.get("abc2midi") or {}
                self.assertFalse(midi.get("errors") or midi.get("warnings"),
                                 f"{label}: abc2midi errors/warnings")
                self.assertEqual((data.get("craft") or {}).get("flags"), [],
                                 f"{label}: craft flags")
                for key in ("variety_flags", "pace_flags", "target_deltas",
                            "flags", "errors", "warnings"):
                    self.assertEqual(data.get(key), [], f"{label}: {key}")
                lines = card.splitlines()
                first = lines[0] if lines else ""
                self.assertIn("CRAFT OK", first, f"{label}: first line {first!r}")
                self.assertIn("TARGET matches profile", first,
                              f"{label}: first line {first!r}")
                later = [ln for ln in lines[1:] if STYLE_LINE.match(ln)]
                self.assertFalse(later, f"{label}: style line(s) on card {later}")


if __name__ == "__main__":
    unittest.main()
