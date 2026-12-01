#!/usr/bin/env python3
"""0.2.4 W2: lyric-less and unknown sections must not default to `verse`."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(BASE, "scripts")
sys.path.insert(0, SCRIPTS)
from abc_common import parse_key  # noqa: E402


def run(args):
    return subprocess.run([sys.executable] + args, capture_output=True,
                          text=True, cwd=BASE)


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _syl_count(ref):
    """Syllable count of an `@line:a-b` reference."""
    rng = ref.rsplit(":", 1)[1]
    a, b = rng.split("-")
    return int(b) - int(a) + 1


def _split_beats(n, beats):
    """n note durations (in beats) that add up to the bar, power-of-two units."""
    unit = 0.0625
    while unit * 2 <= beats / n + 1e-9:
        unit *= 2
    durs = [0.0] * n
    remaining = beats
    i = 0
    while remaining > 1e-9:
        durs[i % n] += unit
        remaining -= unit
        i += 1
    return durs


def _line_of(ref):
    return ref.rsplit(":", 1)[0]


def make_fill(skeleton):
    """A mechanical placeholder fill: short notes, one or more per syllable."""
    num, den = (int(x) for x in skeleton["meta"].get("meter", "4/4").split("/"))
    beats = num * 4 / den
    breath = min(2.0, beats * 0.5)
    fill = {}
    for sec in skeleton["sections"]:
        if "same_as" in sec:
            continue
        rows = []
        bars = sec["bars"]
        for i, bar in enumerate(bars):
            nxt = bars[i + 1].get("syl") if i + 1 < len(bars) else None
            line_end = bool(bar.get("syl")) and (
                nxt is None or _line_of(nxt) != _line_of(bar["syl"]))
            if bar.get("syl"):
                n = _syl_count(bar["syl"])
                room = beats - (breath if line_end else 0)
                durs = _split_beats(n, room)
                voc = " ".join("1:%s" % _dur(d) for d in durs)
                if line_end and room < beats:
                    voc += " r:%s" % _dur(beats - room)
            else:
                voc = "rest"
            rows.append([voc, "rest"])
        fill[sec["id"]] = rows
    return {"meta": {}, "motifs": {}, "fill": fill}


def _dur(beats):
    """ABC length for a duration in beats (L:1/4 = one beat)."""
    for den in (1, 2, 4, 8, 16, 32):
        units = beats * den
        if abs(units - round(units)) < 1e-9:
            return str(int(round(units))) if den == 1 else f"{int(round(units))}/{den}"
    return str(beats)


class IntakeKindTests(unittest.TestCase):
    def _intake(self, text):
        tmp = tempfile.mkdtemp(prefix="abc_kinds_")
        prompt = os.path.join(tmp, "prompt.txt")
        with open(prompt, "w", encoding="utf-8") as f:
            f.write(text)
        intake = os.path.join(tmp, "intake.json")
        skel = os.path.join(tmp, "skel.json")
        p = run([os.path.join(SCRIPTS, "intake_lyrics.py"), "--in", prompt,
                 "-o", intake, "--skeleton", skel])
        self.assertEqual(p.returncode, 0, p.stderr)
        return tmp, load(intake), load(skel), intake, skel

    def _prompt(self):
        with open(os.path.join(BASE, "tests", "sample_prompt.txt"),
                  encoding="utf-8") as f:
            return f.read().rstrip("\n")

    def test_end_header_is_outro_and_compiles_without_edits(self):
        tmp, data, skel, intake, skel_path = self._intake(
            self._prompt() + "\n\n[End]\n")
        last = data["sections"][-1]
        self.assertEqual(last["name"], "End")
        self.assertEqual(last["kind"], "outro")
        fill_path = os.path.join(tmp, "fill.json")
        with open(fill_path, "w", encoding="utf-8") as f:
            json.dump(make_fill(skel), f)
        abc = os.path.join(tmp, "song.abc")
        p = run([os.path.join(SCRIPTS, "compile_abc.py"),
                 "--skeleton", skel_path, "--fill", fill_path, "-o", abc,
                 "--intake", intake, "--strict"])
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertNotIn("bad_verse_bars", p.stdout)

    def test_end_last_chord_is_tonic(self):
        _, data, skel, _, _ = self._intake(self._prompt() + "\n\n[End]\n")
        sec = skel["sections"][-1]
        self.assertEqual(sec["kind"], "outro")
        key = skel["meta"]["key"]
        self.assertTrue(parse_key(key)["minor"])
        self.assertEqual(sec["bars"][-1]["ch"], key[:-1] + "m"
                         if key.endswith("m") else key)

    def test_unknown_last_section_without_lines_is_outro(self):
        _, data, skel, _, _ = self._intake(self._prompt() + "\n\n[Fin]\n")
        self.assertEqual(data["sections"][-1]["kind"], "outro")

    def test_unknown_middle_section_without_lines_is_interlude(self):
        text = self._prompt() + "\n\n[Fin]\n\n[Verse 9]\nكلمة كلمة\n"
        _, data, _, _, _ = self._intake(text)
        fin = [s for s in data["sections"] if s["name"] == "Fin"][0]
        self.assertEqual(fin["kind"], "interlude")

    def test_unknown_section_with_lines_stays_verse(self):
        text = self._prompt() + "\n\n[Whatever]\nاعْتَضْتُ مِنْ وَجْهِ خِلِّي\nيُجَرَّعُ مِنْهَا\n"
        _, data, _, _, _ = self._intake(text)
        self.assertEqual(data["sections"][-1]["kind"], "verse")

    def test_line_length_outlier_prints_info_and_json_key(self):
        words = " ".join(["kalima"] * 11)
        long_line = " ".join(["kalima"] * 18)
        text = ("Maqam Kurd\n[Verse 1]\n"
                + "\n".join([words] * 5) + "\n" + long_line + "...\n")
        _, data, skel, _, _ = self._intake(text)
        self.assertIn("outliers", data)
        self.assertEqual(len(data["outliers"]), 1)
        self.assertEqual(data["outliers"][0]["count"], 18)
        self.assertEqual(len(skel["sections"][0]["bars"]), 24)  # 6 lines x 4 bars

    def test_uniform_line_lengths_print_no_outlier(self):
        words = " ".join(["kalima"] * 11)
        text = ("Maqam Kurd\n[Verse 1]\n" + "\n".join([words] * 6) + "\n")
        tmp = tempfile.mkdtemp(prefix="abc_uniform_")
        prompt = os.path.join(tmp, "prompt.txt")
        with open(prompt, "w", encoding="utf-8") as f:
            f.write(text)
        p = run([os.path.join(SCRIPTS, "intake_lyrics.py"), "--in", prompt,
                 "-o", os.path.join(tmp, "intake.json"),
                 "--skeleton", os.path.join(tmp, "skel.json")])
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertNotIn("outlier", p.stdout)
        self.assertNotIn("outliers", load(os.path.join(tmp, "intake.json")))

    def test_reuse_hint_for_repeated_line_under_different_headers(self):
        line = " ".join(["kalima"] * 11)
        text = ("Maqam Kurd\n[Verse 1]\n" + line + "\n[Chorus 2]\n"
                + line + "\n")
        tmp = tempfile.mkdtemp(prefix="abc_reuse_")
        prompt = os.path.join(tmp, "prompt.txt")
        with open(prompt, "w", encoding="utf-8") as f:
            f.write(text)
        p = run([os.path.join(SCRIPTS, "intake_lyrics.py"), "--in", prompt,
                 "-o", os.path.join(tmp, "intake.json"),
                 "--skeleton", os.path.join(tmp, "skel.json")])
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("REUSE HINT chorus_2.L1 repeats verse_1.L1", p.stdout)

    def test_no_reuse_hint_without_exact_repeats(self):
        text = ("Maqam Kurd\n[Verse 1]\n" + " ".join(["kalima"] * 11)
                + "\n[Refrain]\n" + " ".join(["shams"] * 11) + "\n")
        tmp = tempfile.mkdtemp(prefix="abc_reuse_none_")
        prompt = os.path.join(tmp, "prompt.txt")
        with open(prompt, "w", encoding="utf-8") as f:
            f.write(text)
        p = run([os.path.join(SCRIPTS, "intake_lyrics.py"), "--in", prompt,
                 "-o", os.path.join(tmp, "intake.json"),
                 "--skeleton", os.path.join(tmp, "skel.json")])
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertNotIn("REUSE HINT", p.stdout)

    def test_verse_header_unchanged(self):
        _, data, _, _, _ = self._intake(self._prompt())
        kinds = {s["name"]: s["kind"] for s in data["sections"]}
        self.assertEqual(kinds["Verse 1"], "verse")
        self.assertEqual(kinds["Chorus"], "chorus")
        self.assertEqual(kinds["Verse 2"], "verse")
        for s in data["sections"]:
            self.assertNotIn("_unknown_kind", s)


if __name__ == "__main__":
    unittest.main(verbosity=2)
