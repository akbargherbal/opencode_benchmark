#!/usr/bin/env python3
"""0.2.10 T1: author_fill.py turns line strings into Fill rows."""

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
SKELETON = os.path.join(ASSETS, "example_blueprint_skeleton.json")
FILL = os.path.join(ASSETS, "example_fill.json")
INTAKE = os.path.join(ASSETS, "example_intake.json")


def run(args):
    return subprocess.run([sys.executable] + args, capture_output=True,
                          text=True, cwd=BASE)


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def line_strings(fill, skeleton):
    """Rebuild each line's voc string from the bars its syl ranges own."""
    out = {}
    for sec in skeleton["sections"]:
        rows = fill["fill"].get(sec["id"]) or []
        current = None
        parts = []
        for bar, row in zip(sec["bars"], rows):
            syl = str(bar.get("syl") or "")
            if "@" not in syl:
                if current:
                    out[current] = " ".join(parts)
                current, parts = None, []
                continue
            line = syl.split("@", 1)[1].rsplit(":", 1)[0]
            if line != current:
                if current:
                    out[current] = " ".join(parts)
                current, parts = line, []
            parts.append(row[0])
        if current:
            out[current] = " ".join(parts)
    return out


class AuthorFillTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="abc_author_fill_")

    def path(self, name):
        return os.path.join(self.tmp, name)

    def author(self, lines, *extra):
        lines_path = self.path("lines.json")
        with open(lines_path, "w", encoding="utf-8") as f:
            json.dump(lines, f)
        return run([os.path.join(SCRIPTS, "author_fill.py"),
                    "--skeleton", SKELETON, "--lines", lines_path,
                    "--out", self.path("fill.json")] + list(extra))

    def test_verse_1_roundtrip_equals_the_original_rows(self):
        fill = load(FILL)
        skeleton = load(SKELETON)
        lines = {k: v for k, v in line_strings(fill, skeleton).items()
                 if k.startswith("verse_1.")}
        p = self.author(lines, "--merge", FILL)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        got = load(self.path("fill.json"))
        self.assertEqual(got["fill"], fill["fill"])

    def test_bar_crossing_note_names_the_bar(self):
        p = self.author({"verse_1.L1": "1:3 1:1 1:2 1:2"},
                        "--merge", FILL)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("note crosses verse_1 bar 1", p.stderr)

    def test_output_passes_the_compiler_check(self):
        fill = load(FILL)
        skeleton = load(SKELETON)
        lines = {k: v for k, v in line_strings(fill, skeleton).items()
                 if not k.startswith(("intro.", "interlude."))}
        p = self.author(lines, "--merge", FILL)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        p = run([os.path.join(SCRIPTS, "compile_abc.py"), "--check",
                 "--skeleton", SKELETON, "--fill", self.path("fill.json"),
                 "--intake", INTAKE])
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("CHECK OK", p.stdout)

    def test_bar_with_two_lines_is_rejected(self):
        skeleton = load(SKELETON)
        skeleton["sections"][1]["bars"][0]["syl"] = (
            "@verse_1.L1:1-1 @verse_1.L2:1-1")
        path = self.path("two_lines.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(skeleton, f)
        lines_path = self.path("lines.json")
        with open(lines_path, "w", encoding="utf-8") as f:
            json.dump({"verse_1.L1": "1:1", "verse_1.L2": "1:1"}, f)
        p = run([os.path.join(SCRIPTS, "author_fill.py"),
                 "--skeleton", path, "--lines", lines_path,
                 "--out", self.path("out.json"), "--merge", FILL])
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("carries lines", p.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
