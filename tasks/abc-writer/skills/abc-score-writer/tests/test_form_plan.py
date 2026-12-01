#!/usr/bin/env python3
"""0.2.6 W2: a form plan can put the target form into the skeleton."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(BASE, "scripts")
FORM = os.path.join(BASE, "tests", "fixtures", "form", "goldfish_form.json")
LYRICS = os.path.join(BASE, "tests", "fixtures", "target", "lyrics_only.txt")
sys.path.insert(0, os.path.join(BASE, "tests"))
from test_intake_kinds import make_fill, _dur, _syl_count  # noqa: E402


def run(args, check=False):
    p = subprocess.run([sys.executable] + args, capture_output=True,
                       text=True, cwd=BASE)
    if check and p.returncode != 0:
        raise AssertionError(f"{args}\n{p.stdout}\n{p.stderr}")
    return p


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def meter_bars_fill(skeleton):
    """The shared mechanical fill, respecting per-bar meter changes."""
    fill = make_fill(skeleton)
    for sec in skeleton["sections"]:
        rows = fill["fill"][sec["id"]]
        for i, bar in enumerate(sec["bars"]):
            if not bar.get("meter") or not bar.get("syl"):
                continue
            num, den = (int(x) for x in bar["meter"].split("/"))
            beats = num * 4 / den
            n = _syl_count(bar["syl"])
            unit = 0.0625
            while unit * 2 <= beats / n + 1e-9:
                unit *= 2
            durs = [0.0] * n
            remaining = beats
            k = 0
            while remaining > 1e-9:
                durs[k % n] += unit
                remaining -= unit
                k += 1
            rows[i][0] = " ".join(f"1:{_dur(d)}" for d in durs)
    return fill


class FormPlanTests(unittest.TestCase):
    def test_form_plan_reaches_compiler(self):
        tmp = tempfile.mkdtemp(prefix="abc_form_")
        intake = os.path.join(tmp, "intake.json")
        skel = os.path.join(tmp, "skel.json")
        run([os.path.join(SCRIPTS, "intake_lyrics.py"), "--in", LYRICS,
             "-o", intake, "--skeleton", skel, "--form-plan", FORM], check=True)
        skeleton = load(skel)
        lengths = {s["id"]: len(s["bars"]) for s in skeleton["sections"]}
        self.assertEqual(lengths, {"intro": 17, "verse_1": 40, "chorus": 24,
                                   "bridge": 9, "chorus_2": 42})
        intro = skeleton["sections"][0]
        self.assertTrue(all("syl" not in b for b in intro["bars"][:4]))
        bridge = [s for s in skeleton["sections"] if s["id"] == "bridge"][0]
        self.assertEqual(bridge["bars"][4]["meter"], "1/4")

        fill = os.path.join(tmp, "fill.json")
        with open(fill, "w", encoding="utf-8") as f:
            json.dump(meter_bars_fill(skeleton), f)
        abc = os.path.join(tmp, "song.abc")
        rep = os.path.join(tmp, "song.report.json")
        p = run([os.path.join(SCRIPTS, "compile_abc.py"), "--skeleton", skel,
                 "--fill", fill, "-o", abc, "--report", rep,
                 "--intake", intake, "--strict"])
        self.assertEqual(p.returncode, 0, p.stdout)
        report = load(rep)
        self.assertEqual(report["bars"], 132)
        self.assertEqual([s["kind"] for s in report["sections"]],
                         ["intro", "verse", "chorus", "bridge", "chorus"])
        text = open(abc, encoding="utf-8").read()
        self.assertIn("[M:1/4]", text)

        # A recomposed final chorus carries its own lyric lines, not the
        # source chorus's syl references.
        final = [s for s in skeleton["sections"] if s["id"] == "chorus_2"][0]
        refs = " ".join(str(b.get("syl")) for b in final["bars"])
        self.assertIn("@chorus_2.L1", refs)
        self.assertNotIn("@chorus.L1", refs)
        self.assertNotIn("chorus_2.L1", p.stdout)

    def test_intake_prints_target_form(self):
        tmp = tempfile.mkdtemp(prefix="abc_form_print_")
        out = os.path.join(tmp, "intake.json")
        p = run([os.path.join(SCRIPTS, "intake_lyrics.py"), "--in", LYRICS,
                 "-o", out])
        self.assertIn("target form (n=1, measured)", p.stdout)
        self.assertIn("intro 17", p.stdout)
        self.assertNotIn("fill only voc/ins", p.stdout)

    def test_six_bar_verse_names_the_interlude_route(self):
        bp = {
            "meta": {"key": "Dm", "meter": "4/4", "tempo": 84},
            "sections": [{"id": "verse_1", "kind": "verse",
                          "bars": [{"ch": "Dm"} for _ in range(6)]}],
        }
        path = os.path.join(tempfile.mkdtemp(prefix="abc_verse_hint_"), "bp.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(bp, f)
        p = run([os.path.join(SCRIPTS, "compile_abc.py"), path,
                 "-o", os.path.join(os.path.dirname(path), "x.abc"),
                 "--intake", os.path.join(BASE, "assets", "example_intake.json")])
        self.assertEqual(p.returncode, 1)
        self.assertIn("bad_verse_bars", p.stdout)
        self.assertIn("interlude", p.stdout)

    def test_six_bar_interlude_with_syl_compiles(self):
        tmp = tempfile.mkdtemp(prefix="abc_interlude_")
        intake = os.path.join(tmp, "intake.json")
        skeleton = os.path.join(tmp, "skeleton.json")
        p = run([os.path.join(SCRIPTS, "intake_lyrics.py"),
                 "--in", os.path.join(BASE, "tests", "prompts", "short_kurd.txt"),
                 "-o", intake, "--skeleton", skeleton])
        self.assertEqual(p.returncode, 0, p.stderr)
        refs = ["@verse_1.L1:1-1", "@verse_1.L1:2-2", "@verse_1.L2:1-1",
                "@verse_1.L2:2-2", "@verse_2.L1:1-1", "@verse_2.L1:2-2"]
        bp = {"meta": {"key": "Dm", "meter": "2/4", "tempo": 74},
              "sections": [{"id": "break", "kind": "interlude",
                            "bars": [{"ch": "Dm", "syl": ref,
                                      "voc": "1:2", "ins": "rest"}
                                     for ref in refs]}]}
        bp_path = os.path.join(tmp, "bp.json")
        with open(bp_path, "w", encoding="utf-8") as f:
            json.dump(bp, f)
        p = run([os.path.join(SCRIPTS, "compile_abc.py"), bp_path,
                 "-o", os.path.join(tmp, "song.abc"), "--intake", intake,
                 "--strict"])
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertNotIn("bad_verse_bars", p.stdout)

    def test_plan_vocal_bars_and_pickup_are_honoured(self):
        tmp = tempfile.mkdtemp(prefix="abc_form_pickup_")
        plan = {"schema": "form_plan/1", "sections": [
            {"id": "intro", "kind": "intro", "source": "intro",
             "instrumental_before": 1, "pickup": 1, "vocal_bars": 4,
             "instrumental_after": 1}]}
        plan_path = os.path.join(tmp, "plan.json")
        with open(plan_path, "w", encoding="utf-8") as f:
            json.dump(plan, f)
        intake = os.path.join(tmp, "intake.json")
        skel = os.path.join(tmp, "skel.json")
        run([os.path.join(SCRIPTS, "intake_lyrics.py"), "--in", LYRICS,
             "-o", intake, "--skeleton", skel, "--form-plan", plan_path],
            check=True)
        sec = load(skel)["sections"][0]
        self.assertEqual(len(sec["bars"]), 7)
        self.assertTrue(all("syl" not in b for b in sec["bars"][:2]))
        self.assertEqual(sum(1 for b in sec["bars"] if "syl" in b), 4)
        self.assertTrue(all("syl" not in b for b in sec["bars"][-1:]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
