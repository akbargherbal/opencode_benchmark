#!/usr/bin/env python3
"""Lyric-driven duration cap: Arabic letter count -> bar ceiling -> trimmed form."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(BASE, "scripts")
LYRICS = os.path.join(BASE, "tests", "fixtures", "target", "lyrics_only.txt")
FORM = os.path.join(BASE, "tests", "fixtures", "form", "goldfish_form.json")
sys.path.insert(0, SCRIPTS)
sys.path.insert(0, os.path.join(BASE, "tests"))

from intake_lyrics import (  # noqa: E402
    _section_total_bars, _skeleton_bar_count, fit_sections_to_bars,
)
from lyric_duration import (  # noqa: E402
    arabic_letters, bars_for_seconds, beats_per_bar, cap_seconds,
    duration_budget, p95_seconds,
)
from test_intake_kinds import make_fill  # noqa: E402


def run(args, check=False):
    p = subprocess.run([sys.executable] + args, capture_output=True,
                       text=True, cwd=BASE)
    if check and p.returncode != 0:
        raise AssertionError(f"{args}\n{p.stdout}\n{p.stderr}")
    return p


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


class DurationHelpersTests(unittest.TestCase):
    def test_arabic_letters_excludes_marks_and_other_scripts(self):
        # Three letters; the fatha, Latin, digits and punctuation do not count.
        self.assertEqual(arabic_letters("غَدَا A1،!"), 3)
        self.assertEqual(arabic_letters("— ... 123"), 0)
        with open(LYRICS, encoding="utf-8") as f:
            self.assertEqual(arabic_letters(f.read()), 571)

    def test_cap_and_p95(self):
        self.assertAlmostEqual(cap_seconds(571), 211.84, places=2)
        self.assertAlmostEqual(p95_seconds(571), 289.59, places=2)
        self.assertAlmostEqual(p95_seconds(571, 0.90), 279.77, places=2)

    def test_beats_and_bars_for_seconds(self):
        self.assertEqual(beats_per_bar("2/4"), 2)
        self.assertEqual(beats_per_bar("4/4"), 4)
        self.assertEqual(beats_per_bar("6/8"), 3)
        self.assertEqual(beats_per_bar(""), 4)
        self.assertEqual(bars_for_seconds(211.84, 74, "2/4"), 132)
        self.assertEqual(bars_for_seconds(240, 120, "4/4"), 120)

    def test_budget_fixture(self):
        b = duration_budget(571, 74, "2/4")
        self.assertEqual(b["letters"], 571)
        self.assertEqual(b["cap_seconds"], 211.84)
        self.assertEqual(b["cap_bars"], 132)
        self.assertEqual(b["p95_seconds"], 289.59)
        self.assertEqual(b["p95_bars"], 180)
        self.assertEqual(b["seconds_per_letter"], 0.371)
        self.assertEqual(b["p95_quantile"], 0.95)


class FitTests(unittest.TestCase):
    def setUp(self):
        self.lines = {
            "intro.L1": {"id": "intro.L1", "letters": 21, "est_bars": 4},
            "intro.L2": {"id": "intro.L2", "letters": 19, "est_bars": 4},
            "verse.L1": {"id": "verse.L1", "letters": 25, "est_bars": 4},
            "verse.L2": {"id": "verse.L2", "letters": 23, "est_bars": 4},
            "chorus.L1": {"id": "chorus.L1", "letters": 19, "est_bars": 4},
            "chorus.L2": {"id": "chorus.L2", "letters": 18, "est_bars": 4},
            "reprise.L1": {"id": "reprise.L1", "letters": 19, "est_bars": 4},
            "reprise.L2": {"id": "reprise.L2", "letters": 18, "est_bars": 4},
        }

        def sec(key, name, kind, line_ids, est_bars=None):
            return {
                "key": key, "name": name, "kind": kind, "lines": line_ids,
                "est_bars": (sum(self.lines[x]["est_bars"] for x in line_ids)
                             if est_bars is None else est_bars),
                "instrumental_before": 0, "instrumental_after": 0,
            }

        self.sections = [
            sec("intro", "Intro", "intro", ["intro.L1", "intro.L2"]),
            sec("verse_1", "Verse 1", "verse", ["verse.L1", "verse.L2"]),
            sec("chorus", "Chorus", "chorus", ["chorus.L1", "chorus.L2"]),
            sec("chorus_2", "Chorus", "chorus", ["reprise.L1", "reprise.L2"]),
            sec("interlude", "Interlude", "interlude", [], 4),
            sec("end", "End", "outro", [], 4),
        ]
        self.assertEqual(sum(_section_total_bars(s) for s in self.sections), 40)

    def test_under_cap_is_untouched(self):
        fit = fit_sections_to_bars(self.sections, self.lines, 48)
        self.assertEqual(fit["trimmed"], 0)
        self.assertEqual(fit["over"], 0)
        self.assertEqual(sum(_section_total_bars(s) for s in self.sections), 40)
        self.assertTrue(all(r["est_bars"] == 4 for r in self.lines.values()))

    def test_over_cap_is_trimmed_without_breaking_rules(self):
        fit = fit_sections_to_bars(self.sections, self.lines, 32)
        self.assertEqual(fit["bars_before"], 40)
        self.assertEqual(fit["trimmed"], 8)
        self.assertEqual(fit["over"], 0)
        self.assertEqual(sum(_section_total_bars(s) for s in self.sections), 32)

        by_id = {s["key"]: s for s in self.sections}
        self.assertEqual(by_id["verse_1"]["est_bars"] % 8, 0)
        self.assertEqual(by_id["chorus"]["est_bars"],
                         by_id["chorus_2"]["est_bars"])
        self.assertEqual(by_id["interlude"]["est_bars"], 2)
        self.assertEqual(by_id["end"]["est_bars"], 2)
        for rec in self.lines.values():
            self.assertIn(rec["est_bars"], (2, 4))

    def test_small_overshoot_is_left_alone(self):
        fit = fit_sections_to_bars(self.sections, self.lines, 38)
        self.assertEqual(fit["trimmed"], 0)
        self.assertEqual(fit["over"], 0)
        self.assertEqual(sum(_section_total_bars(s) for s in self.sections), 40)


class IntakeTests(unittest.TestCase):
    def _intake(self, *extra):
        tmp = tempfile.mkdtemp(prefix="abc_duration_")
        out = os.path.join(tmp, "intake.json")
        skel = os.path.join(tmp, "skeleton.json")
        p = run([os.path.join(SCRIPTS, "intake_lyrics.py"), "--in", LYRICS,
                 "-o", out, "--skeleton", skel, *extra], check=True)
        return p, load(out), load(skel), tmp

    def test_auto_fit_fixture(self):
        p, data, skel, _tmp = self._intake()
        self.assertIn("DURATION letters=571", p.stdout)
        self.assertIn("cap=212 s", p.stdout)
        self.assertIn("p95=290 s", p.stdout)
        d = data["duration"]
        self.assertEqual(d["fit"], "auto")
        self.assertEqual(d["cap_bars"], 132)
        self.assertEqual(d["skeleton_bars"], 116)
        self.assertEqual(d["bars_delta"], -16)  # 16 bars under the cap
        self.assertEqual(d["trimmed"], 0)
        self.assertEqual(d["over"], 0)
        self.assertEqual(_skeleton_bar_count(skel), 116)
        self.assertTrue(all(r["est_bars"] in (2, 4) for r in data["lines"]))
        for sec in data["sections"]:
            if sec["kind"] == "verse":
                self.assertEqual(sec["est_bars"] % 8, 0)

    def test_form_plan_is_authoritative(self):
        p, data, skel, _tmp = self._intake("--form-plan", FORM)
        self.assertEqual(data["duration"]["fit"], "form_plan")
        self.assertIn("[form plan]", p.stdout)
        self.assertEqual(_skeleton_bar_count(skel), 132)
        self.assertEqual(data["duration"]["skeleton_bars"], 132)

    def test_no_fit_switch(self):
        p, data, skel, _tmp = self._intake("--no-fit-duration")
        self.assertEqual(data["duration"]["fit"], "off")
        self.assertIn("[duration cap off]", p.stdout)
        self.assertEqual(_skeleton_bar_count(skel), 116)

    def test_compiled_score_reports_under_cap(self):
        _p, _data, skel, tmp = self._intake()
        self.assertEqual(_skeleton_bar_count(skel), 116)
        out = os.path.join(tmp, "intake.json")
        skel_path = os.path.join(tmp, "skeleton.json")
        fill_path = os.path.join(tmp, "fill.json")
        with open(fill_path, "w", encoding="utf-8") as f:
            json.dump(make_fill(skel), f)
        abc = os.path.join(tmp, "score.abc")
        report = os.path.join(tmp, "report.json")
        run([os.path.join(SCRIPTS, "compile_abc.py"),
             "--skeleton", skel_path, "--fill", fill_path,
             "--intake", out, "-o", abc, "--report", report, "--strict"],
            check=True)
        rep = load(report)
        self.assertEqual(rep["duration"]["cap_seconds"], 211.84)
        v = run([os.path.join(SCRIPTS, "validate_and_inspect.py"), abc,
                 "--report", report, "--verbose"], check=True)
        duration_lines = [x for x in v.stdout.splitlines()
                          if x.startswith("DURATION")]
        self.assertEqual(len(duration_lines), 1)
        self.assertIn("vs lyric cap 211.84 s", duration_lines[0])
        self.assertIn("under", duration_lines[0])
        self.assertIn("p95 289.59 s", duration_lines[0])

    def test_over_cap_is_flagged(self):
        _p, _data, skel, tmp = self._intake()
        out = os.path.join(tmp, "intake.json")
        skel_path = os.path.join(tmp, "skeleton.json")
        fill_path = os.path.join(tmp, "fill.json")
        with open(fill_path, "w", encoding="utf-8") as f:
            json.dump(make_fill(skel), f)
        abc = os.path.join(tmp, "score.abc")
        report = os.path.join(tmp, "report.json")
        run([os.path.join(SCRIPTS, "compile_abc.py"),
             "--skeleton", skel_path, "--fill", fill_path,
             "--intake", out, "-o", abc, "--report", report, "--strict"],
            check=True)
        rep = load(report)
        rep["duration"]["cap_seconds"] = 30.0  # force a 6x overrun
        tight = os.path.join(tmp, "tight.json")
        with open(tight, "w", encoding="utf-8") as f:
            json.dump(rep, f)
        v = run([os.path.join(SCRIPTS, "validate_and_inspect.py"), abc,
                 "--report", tight], check=True)
        flags = [x for x in v.stdout.splitlines() if x.startswith("DURATION")]
        self.assertEqual(len(flags), 1)
        self.assertIn("exceeds lyric cap 30 s", flags[0])
        self.assertIn("trim the form, not the tempo", flags[0])


if __name__ == "__main__":
    unittest.main()
