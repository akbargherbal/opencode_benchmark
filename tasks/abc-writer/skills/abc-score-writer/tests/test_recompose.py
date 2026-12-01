#!/usr/bin/env python3
"""0.2.8 WP6: a legal path to a recomposed final chorus."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(BASE, "scripts")
sys.path.insert(0, SCRIPTS)
from abc_common import parse_abc  # noqa: E402

PROMPT = """Maqam Kurd, 74 BPM
[Verse 1]
اعْتَضْتُ FROM وَجْهِ خِلِّي بَعْدَ فُرْقَتِهِ كَأْسًا
يُجَرَّعُ مِنْهَا مَا أُجَرَّعُهُ...
[Chorus]
مَا كُنْتُ أَحْسَبُ أَنَّ الدَّهْرَ يَفْجَعُنِي بِهِ
وَلَا أَنَّ بِي الْأَيَّامَ تَفْجَعُهُ...
[Chorus]
مَا كُنْتُ أَحْسَبُ أَنَّ الدَّهْرَ يَفْجَعُنِي بِهِ
وَلَا أَنَّ بِي الْأَيَّامَ تَفْجَعُهُ...
""".replace("FROM ", "")


def run(args):
    return subprocess.run([sys.executable] + args, capture_output=True,
                          text=True, cwd=BASE)


def syl_count(rng: str | None) -> int:
    if not rng:
        return 0
    parts = re.findall(r":(\d+)-(\d+)", rng)
    return sum(int(b) - int(a) + 1 for a, b in parts)


def fill_for(skeleton: dict, sections: list[str], shifted: set[str] | None = None) -> dict:
    shifted = shifted or set()
    rows = {}
    for sec in skeleton["sections"]:
        if sec["id"] not in sections:
            continue
        out = []
        bar_specs = sec.get("bars") or [{"syl": s} for s in sec.get("syl") or []]
        for bar in bar_specs:
            n = syl_count(bar.get("syl"))
            notes = (["1:.5", "b2:.5", "1:.5", "b3:.5", "4:.5", "b3:.5"]
                     if sec["id"] not in shifted else
                     ["5:.5", "4:.5", "b3:.5", "b2:.5", "1:.5", "b2:.5"])
            groups = notes[:max(1, n)]
            voc = " ".join(groups)
            if len(groups) < 4:
                voc += f" r:{2 - 0.5 * len(groups):g}"
            out.append([voc, "rest"])
        rows[sec["id"]] = out
    return {"meta": {}, "motifs": {}, "fill": rows}


class RecomposeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="abc_recompose_")
        self.prompt = os.path.join(self.tmp, "prompt.txt")
        with open(self.prompt, "w", encoding="utf-8") as f:
            f.write(PROMPT)

    def intake(self, skeleton_name: str, *extra: str):
        skel = os.path.join(self.tmp, skeleton_name)
        intake = os.path.join(self.tmp, "intake.json")
        p = run([os.path.join(SCRIPTS, "intake_lyrics.py"), "--in", self.prompt,
                 "-o", intake, "--skeleton", skel, *extra])
        self.assertEqual(p.returncode, 0, p.stderr)
        return skel, intake, json.load(open(skel, encoding="utf-8"))

    def compile(self, skel, intake, fill, name: str):
        abc = os.path.join(self.tmp, name + ".abc")
        rep = os.path.join(self.tmp, name + ".report.json")
        fill_path = os.path.join(self.tmp, name + ".fill.json")
        with open(fill_path, "w", encoding="utf-8") as f:
            json.dump(fill, f)
        p = run([os.path.join(SCRIPTS, "compile_abc.py"),
                 "--skeleton", skel, "--fill", fill_path, "-o", abc,
                 "--intake", intake, "--report", rep, "--strict"])
        return p, abc, rep

    def test_recompose_option_emits_an_ordinary_section(self):
        plain, _, plain_skel = self.intake("plain.json")
        self.assertEqual(next(s for s in plain_skel["sections"]
                              if s["id"] == "chorus_2").get("same_as"), "chorus")

        recomposed, intake, skel = self.intake("recomposed.json", "--recompose", "chorus_2")
        c2 = next(s for s in skel["sections"] if s["id"] == "chorus_2")
        self.assertNotIn("same_as", c2)
        self.assertEqual(len(c2["bars"]), 8)

        sections = ["verse_1", "chorus", "chorus_2"]
        fill = fill_for(skel, sections, shifted={"chorus_2"})
        p, abc, rep = self.compile(recomposed, intake, fill, "recomposed")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        report = json.load(open(rep, encoding="utf-8"))
        secs = {s["id"]: s for s in report["sections"]}
        self.assertIsNone(secs["chorus_2"].get("same_as"))

        parsed = parse_abc(abc)
        v = parsed["voices"]["Vocal"]
        a = v[secs["chorus"]["start_bar"] - 1:secs["chorus"]["start_bar"] + 7]
        b = v[secs["chorus_2"]["start_bar"] - 1:secs["chorus_2"]["start_bar"] + 7]
        sig = lambda bars: [(e["type"], e.get("midi"), float(e["dur"]))
                            for bar in bars for e in bar["events"]]
        self.assertNotEqual(sig(a), sig(b))

    def test_filling_an_untouched_same_as_section_is_still_an_error(self):
        plain, intake, _ = self.intake("plain2.json")
        fill = fill_for(json.load(open(plain, encoding="utf-8")),
                        ["verse_1", "chorus", "chorus_2"])
        p, _, _ = self.compile(plain, intake, fill, "bad")
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("uses same_as", p.stdout + p.stderr)

    def test_repeat_info_uses_section_ids(self):
        plain, intake, skel = self.intake("plain3.json")
        fill = fill_for(skel, ["verse_1", "chorus"])
        p, abc, rep = self.compile(plain, intake, fill, "ids")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        p = run([os.path.join(SCRIPTS, "validate_and_inspect.py"), abc,
                 "--report", rep])
        out = p.stdout
        self.assertIn("INFO chorus_2 is bar-for-bar identical to chorus", out)
        self.assertIn("--recompose chorus_2", out)
        self.assertIn("write different voc/ins rows", out)
        self.assertNotIn("INFO chorus is bar-for-bar identical to chorus", out)


if __name__ == "__main__":
    unittest.main(verbosity=2)
