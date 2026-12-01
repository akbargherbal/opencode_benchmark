#!/usr/bin/env python3
"""0.2.14: out.zip packaging with ordered prefixes."""
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(BASE, "scripts", "package_out.py")
FILES = {"intake": "intake.json", "skeleton": "blueprint_skeleton.json",
         "fill": "fill.json", "abc": "song.abc",
         "report": "song.report.json", "validation": "song.validation.abc"}
EXPECTED = ["01_intake.json", "02_blueprint_skeleton.json", "03_fill.json",
            "04_song.abc", "05_song.report.json", "06_song.validation.abc"]


def make(tmp, skip=()):
    args = []
    for opt, name in FILES.items():
        if opt in skip:
            continue
        path = os.path.join(tmp, name)
        with open(path, "w") as f:
            f.write("x")
        args += ["--" + opt, path]
    return args


class PackageOut(unittest.TestCase):
    def run_script(self, args, out):
        return subprocess.run([sys.executable, SCRIPT, *args, "-o", out],
                              capture_output=True, text=True)

    def test_ordered_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "out.zip")
            p = self.run_script(make(tmp), out)
            self.assertEqual(p.returncode, 0, p.stderr)
            with zipfile.ZipFile(out) as z:
                self.assertEqual(z.namelist(), EXPECTED)

    def test_form_plan_is_slot_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            plan = os.path.join(tmp, "plan.json")
            open(plan, "w").write("x")
            out = os.path.join(tmp, "out.zip")
            p = self.run_script(make(tmp) + ["--form-plan", plan], out)
            self.assertEqual(p.returncode, 0, p.stderr)
            with zipfile.ZipFile(out) as z:
                self.assertEqual(z.namelist(), ["00_form_plan.json"] + EXPECTED)

    def test_missing_required_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "out.zip")
            p = self.run_script(make(tmp, skip=("report",)), out)
            self.assertNotEqual(p.returncode, 0)
            self.assertFalse(os.path.exists(out))


if __name__ == "__main__":
    unittest.main()
