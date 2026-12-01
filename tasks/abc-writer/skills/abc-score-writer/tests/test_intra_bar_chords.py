#!/usr/bin/env python3
"""0.2.6 W4: two chord symbols can share one bar."""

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


def run(args, check=False):
    p = subprocess.run([sys.executable] + args, capture_output=True,
                       text=True, cwd=BASE)
    if check and p.returncode != 0:
        raise AssertionError(p.stdout + p.stderr)
    return p


class IntraBarChordTests(unittest.TestCase):
    def test_two_chords_in_one_bar(self):
        tmp = tempfile.mkdtemp(prefix="abc_chords_")
        skeleton = json.load(open(os.path.join(ASSETS, "example_blueprint_skeleton.json"),
                                  encoding="utf-8"))
        bar = skeleton["sections"][1]["bars"][0]
        bar["ch"] = [{"beat": 0, "symbol": "Dm"}, {"beat": 1, "symbol": "Bb"}]
        fill = json.load(open(os.path.join(ASSETS, "example_fill.json"), encoding="utf-8"))
        skel_path = os.path.join(tmp, "skel.json")
        fill_path = os.path.join(tmp, "fill.json")
        with open(skel_path, "w", encoding="utf-8") as f:
            json.dump(skeleton, f)
        with open(fill_path, "w", encoding="utf-8") as f:
            json.dump(fill, f)
        abc = os.path.join(tmp, "song.abc")
        p = run([os.path.join(SCRIPTS, "compile_abc.py"), "--skeleton", skel_path,
                 "--fill", fill_path, "-o", abc,
                 "--intake", os.path.join(ASSETS, "example_intake.json"),
                 "--strict"])
        self.assertEqual(p.returncode, 0, p.stdout)
        lines = open(abc, encoding="utf-8").read().splitlines()
        music = "\n".join(l for l in lines if l.startswith('"'))
        self.assertIn('"Dm"', music)
        self.assertIn('"Bb"', music)
        self.assertTrue(any('"Dm"' in l and '"Bb"' in l for l in music.splitlines()))

    def test_chord_off_event_boundary_is_rejected(self):
        tmp = tempfile.mkdtemp(prefix="abc_chords_bad_")
        skeleton = json.load(open(os.path.join(ASSETS, "example_blueprint_skeleton.json"),
                                  encoding="utf-8"))
        skeleton["sections"][1]["bars"][0]["ch"] = [
            {"beat": 0.125, "symbol": "Dm"}]
        fill = json.load(open(os.path.join(ASSETS, "example_fill.json"), encoding="utf-8"))
        paths = []
        for name, data in (("skel.json", skeleton), ("fill.json", fill)):
            path = os.path.join(tmp, name)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f)
            paths.append(path)
        p = run([os.path.join(SCRIPTS, "compile_abc.py"),
                 "--skeleton", paths[0], "--fill", paths[1],
                 "-o", os.path.join(tmp, "x.abc")])
        self.assertIn("bad_chord", p.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
