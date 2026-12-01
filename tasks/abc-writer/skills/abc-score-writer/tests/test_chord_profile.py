#!/usr/bin/env python3
"""0.2.6 W4: the skeleton starts from the target's chord vocabulary."""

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
PROMPT = os.path.join(BASE, "tests", "sample_prompt.txt")


def run(args):
    return subprocess.run([sys.executable] + args, capture_output=True,
                          text=True, cwd=BASE)


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def chords(skeleton):
    return [bar.get("ch") for sec in skeleton["sections"]
            for bar in sec.get("bars", []) if bar.get("ch")]


class ChordProfileTests(unittest.TestCase):
    def _skeleton(self, *extra):
        tmp = tempfile.mkdtemp(prefix="abc_chords_")
        skel = os.path.join(tmp, "skel.json")
        p = run([os.path.join(SCRIPTS, "intake_lyrics.py"),
                 "--in", PROMPT, "-o", os.path.join(tmp, "intake.json"),
                 "--skeleton", skel] + list(extra))
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        return load(skel), p.stdout

    def test_default_uses_maqam_progression_and_two_bar_rhythm(self):
        profile = load(os.path.join(ASSETS, "target_profile.json"))
        expected = profile["progression_by_maqam"]["kurd"]["progression"]
        self.assertGreaterEqual(len(expected), 6)
        self.assertLessEqual(len(expected), 9)
        skeleton, stdout = self._skeleton()
        got = chords(skeleton)
        self.assertTrue(set(got) <= set(expected), (set(got), set(expected)))
        self.assertIn("Eb", got)
        self.assertNotIn("A", got)
        self.assertNotIn("Am7", got)
        self.assertGreaterEqual(len(set(got)), 6)
        # The default harmonic rhythm is two bars per chord.
        intro = skeleton["sections"][0]["bars"]
        self.assertEqual(intro[0]["ch"], intro[1]["ch"])
        self.assertIn("target chords", stdout)

    def test_generic_progression_restores_the_old_order(self):
        profile = load(os.path.join(ASSETS, "target_profile.json"))
        expected = profile["defaults"]["progression"]
        skeleton, stdout = self._skeleton("--generic-progression")
        got = chords(skeleton)
        self.assertTrue(set(got) <= set(expected), (set(got), set(expected)))
        self.assertIn("target chords", stdout)

    def test_non_kurd_maqam_keeps_the_generic_order(self):
        tmp = tempfile.mkdtemp(prefix="abc_chords_bayati_")
        skel = os.path.join(tmp, "skel.json")
        p = run([os.path.join(SCRIPTS, "intake_lyrics.py"),
                 "--in", os.path.join(BASE, "tests", "prompts",
                                      "short_bayati.txt"),
                 "-o", os.path.join(tmp, "intake.json"), "--skeleton", skel])
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        profile = load(os.path.join(ASSETS, "target_profile.json"))
        got = chords(load(skel))
        self.assertTrue(set(got) <= set(profile["defaults"]["progression"]))
        self.assertNotIn("Eb", got)

    def test_explicit_progression_and_rhythm_win(self):
        prog = ["Dm", "C", "Bb", "Gm"]
        skeleton, stdout = self._skeleton(
            "--progression", " ".join(prog), "--harmonic-rhythm", "1")
        intro = skeleton["sections"][0]["bars"]
        self.assertEqual([b["ch"] for b in intro[:4]], prog)
        self.assertIn("from --progression", stdout)

    def test_bad_progression_is_rejected(self):
        tmp = tempfile.mkdtemp(prefix="abc_badprog_")
        p = run([os.path.join(SCRIPTS, "intake_lyrics.py"),
                 "--in", PROMPT, "-o", os.path.join(tmp, "intake.json"),
                 "--progression", "Hm"])
        self.assertEqual(p.returncode, 2)
        self.assertIn("bad progression", p.stderr)

    def test_missing_profile_falls_back_to_the_old_loop(self):
        skeleton, stdout = self._skeleton(
            "--target-profile", os.path.join(tempfile.gettempdir(),
                                             "no-such-profile.json"))
        intro = skeleton["sections"][0]["bars"]
        self.assertEqual([b["ch"] for b in intro[:4]],
                         ["Dm", "Gm", "Bb", "A"])
        self.assertIn("fallback loop", stdout)

    def test_profile_carries_progression_defaults(self):
        profile = load(os.path.join(ASSETS, "target_profile.json"))
        defaults = profile["defaults"]
        self.assertEqual(defaults["key"], "Dm")
        self.assertEqual(defaults["harmonic_rhythm_bars"], 2)
        self.assertEqual(defaults["progression"][0], "Dm")
        self.assertEqual(defaults["progression_source"],
                         "goldfish_lora_2-4_74bpm.abc")
        self.assertIn("one-file", defaults["progression_why"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
