#!/usr/bin/env python3
"""0.2.8 WP14: the metrics reference must match the JSON it documents.

`references/metrics.md` is the single place authors read a band.  Each row
names its source (`target_profile.bands.*` or `craft_thresholds.thresholds.*`)
and repeats the number.  This test parses those rows and fails when a band in
the JSON and the prose drift apart.
"""

from __future__ import annotations

import json
import os
import re
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOC = os.path.join(BASE, "references", "metrics.md")
ASSETS = os.path.join(BASE, "assets")
SOURCES = {
    "target_profile": os.path.join(ASSETS, "target_profile.json"),
    "craft_thresholds": os.path.join(ASSETS, "craft_thresholds.json"),
}

ROW_RE = re.compile(r"^\|\s*`([^`]+)`\s*\|")


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def resolve(source: str, data: dict):
    node = data
    for part in source.split("."):
        node = node[part]
    return node


def parse_band(text: str) -> dict:
    """Turn `min 6.52 / max 8.57`, `max 0.10`, `value 0.5` into a dict."""
    text = text.strip()
    out: dict = {}
    for name, value in re.findall(r"(min|max)\s+([0-9.]+)", text):
        out[name] = float(value)
    m = re.search(r"\bvalues?\s+([0-9.,\s]+)$", text)
    if m:
        values = [v.strip() for v in m.group(1).split(",") if v.strip()]
        if len(values) == 1:
            out["value"] = float(values[0])
        else:
            out["values"] = [int(v) if v.isdigit() else float(v)
                             for v in values]
    return out


def documented_rows() -> list[dict]:
    rows = []
    with open(DOC, encoding="utf-8") as f:
        for line in f:
            if not ROW_RE.match(line):
                continue
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) < 5:
                continue
            source = cells[4]
            if not source.startswith(("target_profile.", "craft_thresholds.")):
                continue
            rows.append({
                "metric": cells[0].strip("`"),
                "band": parse_band(cells[3]),
                "source": source,
            })
    return rows


class MetricsDocTests(unittest.TestCase):
    def test_every_documented_band_matches_its_source(self):
        rows = documented_rows()
        self.assertGreaterEqual(len(rows), 20)
        for row in rows:
            root, path = row["source"].split(".", 1)
            data = load_json(SOURCES[root])
            value = resolve(path, data)
            self.assertTrue(row["band"], f"no number parsed for {row['source']}")
            for kind in ("min", "max", "value"):
                if kind not in row["band"]:
                    continue
                actual = value.get(kind) if isinstance(value, dict) else value
                self.assertIsNotNone(
                    actual, f"{row['source']} has no {kind}")
                self.assertAlmostEqual(
                    float(actual), row["band"][kind], places=3,
                    msg=f"{row['source']} is {actual}, doc says "
                        f"{row['band'][kind]}")
            if "values" in row["band"]:
                self.assertEqual(list(value), row["band"]["values"],
                                 f"{row['source']} is {value}, doc says "
                                 f"{row['band']['values']}")

    def test_no_target_band_is_undocumented(self):
        rows = documented_rows()
        covered = {r["source"] for r in rows}
        bands = load_json(SOURCES["target_profile"])["bands"]
        missing = [f"target_profile.bands.{k}" for k in bands
                   if f"target_profile.bands.{k}" not in covered]
        self.assertEqual(missing, [], f"add these bands to {DOC}: {missing}")

    def test_no_craft_threshold_is_undocumented(self):
        rows = documented_rows()
        covered = {r["source"] for r in rows}
        thresholds = load_json(SOURCES["craft_thresholds"])["thresholds"]
        missing = [f"craft_thresholds.thresholds.{k}" for k in thresholds
                   if f"craft_thresholds.thresholds.{k}" not in covered]
        self.assertEqual(missing, [], f"add these thresholds to {DOC}: {missing}")


if __name__ == "__main__":
    unittest.main()
