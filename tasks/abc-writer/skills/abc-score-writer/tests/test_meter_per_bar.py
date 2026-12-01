#!/usr/bin/env python3
"""0.2.6 W7: per-bar meter and the 1/16 grid preference."""

from __future__ import annotations

import os
import sys
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, "scripts"))
import compile_abc  # noqa: E402
from abc_common import parse_abc  # noqa: E402


def compile_bp(bp, strict=False):
    return compile_abc.compile_blueprint(bp, strict=strict)


class MeterPerBarTests(unittest.TestCase):
    def test_one_quarter_bar_inside_two_four(self):
        bp = {
            "meta": {"key": "Dm", "meter": "2/4", "tempo": 74},
            "sections": [{"id": "bridge", "kind": "bridge", "bars": [
                {"voc": "1:1 1:1", "ins": "1:2", "syl": "a b"},
                {"meter": "1/4", "voc": "1:1", "ins": "1:1", "syl": "c"},
            ]}],
        }
        res = compile_bp(bp, strict=True)
        self.assertTrue(res["ok"], res.get("errors"))
        self.assertIn("[M:1/4]", res["abc"])
        parsed = parse_abc(res["abc"], is_text=True)
        self.assertEqual(float(parsed["voices"]["Vocal"][1]["beats"]), 1.0)
        self.assertEqual(float(parsed["voices"]["Vocal"][0]["beats"]), 2.0)


class GridTests(unittest.TestCase):
    BP = {
        "meta": {"key": "Dm", "meter": "2/4", "tempo": 74},
        "sections": [{"id": "bridge", "kind": "bridge", "bars": [
            {"voc": "1:.125 1:.125 1:.125 1:.125 1:1.5", "ins": "1:2",
             "syl": "a b c d e"},
        ]}],
    }

    def test_sub_1_16_warns_and_fails_strict(self):
        import copy
        res = compile_bp(copy.deepcopy(self.BP))
        self.assertTrue(res["ok"])
        self.assertIn("L:1/32", res["abc"])
        self.assertTrue(any(w["code"] == "grid"
                            for w in res["report"]["warnings"]))
        with self.assertRaises(compile_abc.CompileError) as ctx:
            compile_bp(copy.deepcopy(self.BP), strict=True)
        self.assertEqual(ctx.exception.code, "grid")

    def test_explicit_opt_in_allows_1_32(self):
        import copy
        bp = copy.deepcopy(self.BP)
        bp["meta"]["allow_1_32"] = True
        res = compile_bp(bp, strict=True)
        self.assertTrue(res["ok"], res.get("errors"))
        self.assertIn("L:1/32", res["abc"])

    def test_1_16_only_score_prefers_1_16(self):
        bp = {
            "meta": {"key": "Dm", "meter": "2/4", "tempo": 74},
            "sections": [{"id": "bridge", "kind": "bridge", "bars": [
                {"voc": "1:.25 1:.25 1:.5 1:1", "ins": "1:2",
                 "syl": "a b c d"},
            ]}],
        }
        res = compile_bp(bp, strict=True)
        self.assertTrue(res["ok"], res.get("errors"))
        self.assertIn("L:1/16", res["abc"])
        self.assertNotIn("L:1/32", res["abc"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
