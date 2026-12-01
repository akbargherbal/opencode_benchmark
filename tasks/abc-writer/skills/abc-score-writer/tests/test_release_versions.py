#!/usr/bin/env python3
"""0.2.14: keep the SKILL.md frontmatter version in step with VERSION."""
import os
import re
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class ReleaseVersionTest(unittest.TestCase):
    def test_frontmatter_matches_VERSION(self):
        with open(os.path.join(BASE, "VERSION"), encoding="utf-8") as f:
            version = f.read().strip()
        with open(os.path.join(BASE, "SKILL.md"), encoding="utf-8") as f:
            text = f.read()
        front = re.match(r"---\n(.*?)\n---", text, re.S).group(1)
        got = re.search(r'^version:\s*"?([^"\n]+)"?\s*$', front, re.M).group(1).strip()
        self.assertEqual(got, version)


if __name__ == "__main__":
    unittest.main()
