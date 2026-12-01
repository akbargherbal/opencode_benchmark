#!/usr/bin/env python3
"""0.2.4 W3: target provenance and tamper evidence."""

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
sys.path.insert(0, SCRIPTS)
from abc_common import DEFAULT_TARGETS, targets_edited  # noqa: E402


def run(args):
    return subprocess.run([sys.executable] + args, capture_output=True,
                          text=True, cwd=BASE)


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


class TargetTests(unittest.TestCase):
    def _compile_and_inspect(self, meta_edit=None):
        tmp = tempfile.mkdtemp(prefix="abc_targets_")
        fill = load(os.path.join(ASSETS, "example_fill.json"))
        if meta_edit:
            fill["meta"] = {"targets": meta_edit}
        fill_path = os.path.join(tmp, "fill.json")
        with open(fill_path, "w", encoding="utf-8") as f:
            json.dump(fill, f)
        abc = os.path.join(tmp, "song.abc")
        rep = os.path.join(tmp, "song.report.json")
        val = os.path.join(tmp, "song.validation.abc")
        p = run([os.path.join(SCRIPTS, "compile_abc.py"),
                 "--skeleton", os.path.join(ASSETS, "example_blueprint_skeleton.json"),
                 "--fill", fill_path, "-o", abc, "--report", rep,
                 "--validation-out", val,
                 "--intake", os.path.join(ASSETS, "example_intake.json"),
                 "--strict"])
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        p = run([os.path.join(SCRIPTS, "validate_and_inspect.py"), abc,
                 "--report", rep, "--validation", val, "--json"])
        return json.loads(p.stdout), load(rep)

    def test_default_has_no_melisma_target(self):
        self.assertNotIn("melisma", DEFAULT_TARGETS)
        data, report = self._compile_and_inspect()
        self.assertNotIn("melisma", report["meta"]["targets"])
        self.assertFalse(any("melisma" in f and "target" in f for f in data["flags"]))
        self.assertIsNotNone(data["melisma"])  # still computed and visible

    def test_intake_skeleton_uses_defaults(self):
        tmp = tempfile.mkdtemp(prefix="abc_targets_")
        skel = os.path.join(tmp, "skel.json")
        p = run([os.path.join(SCRIPTS, "intake_lyrics.py"),
                 "--in", os.path.join(ASSETS, "example_prompt.txt"),
                 "-o", os.path.join(tmp, "intake.json"), "--skeleton", skel])
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(load(skel)["meta"]["targets"], DEFAULT_TARGETS)
        self.assertEqual(load(os.path.join(ASSETS, "example_blueprint_skeleton.json"))
                         ["meta"]["targets"], DEFAULT_TARGETS)

    def test_unedited_run_has_no_target_edited(self):
        data, _ = self._compile_and_inspect()
        self.assertEqual(data["targets_edited"], [])
        self.assertFalse(any(f.startswith("TARGET edited") for f in data["flags"]))

    def test_edited_vocal_span_is_flagged_and_honoured(self):
        data, _ = self._compile_and_inspect({"vocal_span": 26})
        self.assertIn("TARGET edited: vocal_span 24 -> 26", data["flags"])
        self.assertEqual(data["targets_edited"],
                         [{"key": "vocal_span", "default": 24, "value": 26}])

    def test_explicit_melisma_is_added_flagged_and_honoured(self):
        data, _ = self._compile_and_inspect({"melisma": 5.0})
        self.assertIn("TARGET edited: melisma none -> 5.0", data["flags"])
        self.assertTrue(any(f.startswith("melisma ") and "< target 5.0" in f
                            for f in data["flags"]))

    def test_helper_ignores_craft_switch(self):
        self.assertEqual(targets_edited({"craft": True, **DEFAULT_TARGETS}), [])

    def test_intake_snapshot_is_not_an_edit(self):
        snapshot = {**DEFAULT_TARGETS, "ins_under_vocal": 0.12}
        self.assertEqual(targets_edited(dict(snapshot), snapshot), [])
        self.assertEqual(targets_edited(dict(snapshot)), [
            {"key": "ins_under_vocal", "default": None, "value": 0.12}])

    def test_edited_intake_target_is_flagged(self):
        snapshot = {**DEFAULT_TARGETS, "ins_under_vocal": 0.12}
        edited = {**snapshot, "ins_under_vocal": 0.5}
        self.assertEqual(targets_edited(edited, snapshot), [
            {"key": "ins_under_vocal", "default": 0.12, "value": 0.5}])

    def test_added_and_deleted_targets_are_flagged(self):
        snapshot = {**DEFAULT_TARGETS, "ins_under_vocal": 0.12}
        added = {**snapshot, "mystery": 1}
        self.assertEqual(targets_edited(added, snapshot), [
            {"key": "mystery", "default": None, "value": 1}])
        deleted = {k: v for k, v in snapshot.items() if k != "ins_under_vocal"}
        self.assertEqual(targets_edited(deleted, snapshot), [
            {"key": "ins_under_vocal", "default": 0.12, "value": None}])

    def test_vocal_forward_intake_records_target_snapshot(self):
        tmp = tempfile.mkdtemp(prefix="abc_targets_")
        prompt = os.path.join(tmp, "prompt.txt")
        with open(os.path.join(ASSETS, "example_prompt.txt"), encoding="utf-8") as f:
            text = f.read()
        with open(prompt, "w", encoding="utf-8") as f:
            f.write("vocal-forward mix\n" + text)
        skel = os.path.join(tmp, "skel.json")
        p = run([os.path.join(SCRIPTS, "intake_lyrics.py"),
                 "--in", prompt, "-o", os.path.join(tmp, "intake.json"),
                 "--skeleton", skel])
        self.assertEqual(p.returncode, 0, p.stderr)
        data = load(skel)
        self.assertIn("ins_under_vocal", data["meta"]["targets"])
        self.assertEqual(data["meta"]["targets"]["ins_under_vocal"], 0.167)
        self.assertEqual(data["meta"]["intake_targets"], data["meta"]["targets"])


class InsUnderVocalFlagTests(unittest.TestCase):
    def skeleton_with_flag(self, value):
        tmp = tempfile.mkdtemp(prefix="abc_ins_cap_")
        skel = os.path.join(tmp, "skel.json")
        p = run([os.path.join(SCRIPTS, "intake_lyrics.py"),
                 "--in", os.path.join(ASSETS, "example_prompt.txt"),
                 "-o", os.path.join(tmp, "intake.json"), "--skeleton", skel,
                 "--ins-under-vocal", str(value),
                 "--generic-progression"])
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        return tmp, load(skel)

    def test_flag_writes_both_target_maps(self):
        _, skel = self.skeleton_with_flag(0.3)
        self.assertEqual(skel["meta"]["targets"]["ins_under_vocal"], 0.3)
        self.assertEqual(skel["meta"]["intake_targets"]["ins_under_vocal"],
                         0.3)

    def test_flag_is_clamped_to_the_documented_range(self):
        _, low = self.skeleton_with_flag(0.01)
        _, high = self.skeleton_with_flag(0.9)
        self.assertEqual(low["meta"]["targets"]["ins_under_vocal"], 0.05)
        self.assertEqual(high["meta"]["targets"]["ins_under_vocal"], 0.5)

    def test_no_target_edited_after_inspection(self):
        tmp, skel = self.skeleton_with_flag(0.3)
        example = load(os.path.join(ASSETS, "example_blueprint_skeleton.json"))
        example["meta"]["targets"] = skel["meta"]["targets"]
        example["meta"]["intake_targets"] = skel["meta"]["intake_targets"]
        bp = os.path.join(tmp, "bp.json")
        with open(bp, "w", encoding="utf-8") as f:
            json.dump(example, f)
        abc = os.path.join(tmp, "song.abc")
        rep = os.path.join(tmp, "song.report.json")
        val = os.path.join(tmp, "song.validation.abc")
        p = run([os.path.join(SCRIPTS, "compile_abc.py"),
                 "--skeleton", bp, "-o", abc,
                 "--fill", os.path.join(ASSETS, "example_fill.json"),
                 "--intake", os.path.join(ASSETS, "example_intake.json"),
                 "--report", rep, "--validation-out", val, "--strict"])
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        p = run([os.path.join(SCRIPTS, "validate_and_inspect.py"), abc,
                 "--report", rep, "--validation", val, "--json"])
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        data = json.loads(p.stdout)
        self.assertFalse(any("TARGET edited" in x
                             for x in data["target_deltas"] + data["flags"]))

    def test_unset_matches_golden_targets(self):
        tmp = tempfile.mkdtemp(prefix="abc_ins_default_")
        skel = os.path.join(tmp, "skel.json")
        p = run([os.path.join(SCRIPTS, "intake_lyrics.py"),
                 "--in", os.path.join(ASSETS, "example_prompt.txt"),
                 "-o", os.path.join(tmp, "intake.json"), "--skeleton", skel,
                 "--generic-progression"])
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        got = load(skel)["meta"]["targets"]
        golden = load(os.path.join(
            BASE, "tests", "fixtures", "golden_0_2_8", "example",
            "skeleton.json"))["meta"]["targets"]
        self.assertEqual(got, golden)


if __name__ == "__main__":
    unittest.main(verbosity=2)
