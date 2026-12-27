"""Shared vectors for display strings and URLs (the site runs the same files)."""

import os
import unittest

from tests import helpers
from tools.compat import display, urls

VECTORS = os.path.join(helpers.REPO, "tests", "vectors")


class DisplayVectorTest(unittest.TestCase):
    def test_display_string_cases(self):
        limits = helpers.load(os.path.join(helpers.REPO, "policy", "limits.json"))
        charsets = display.Charsets(limits["charsets"])
        cases = helpers.load(os.path.join(VECTORS, "display-string-cases.json"))["cases"]
        self.assertGreater(len(cases), 40)
        for c in cases:
            got = display.check(c["input"], limits["display_types"][c["type"]], charsets, c.get("max_length"))
            self.assertEqual(got or "ok", c["expect"], c["name"])

    def test_every_display_code_has_a_vector(self):
        cases = helpers.load(os.path.join(VECTORS, "display-string-cases.json"))["cases"]
        seen = {c["expect"] for c in cases}
        from tools.compat.errors import REASONS
        wanted = {k for k in REASONS if k.startswith("display-")}
        self.assertEqual(sorted(wanted - seen), [])


class UrlVectorTest(unittest.TestCase):
    def test_url_cases(self):
        doc = helpers.load(os.path.join(VECTORS, "url-cases.json"))
        self.assertGreater(len(doc["cases"]), 40)
        for c in doc["cases"]:
            got = urls.check_url(c["input"], doc["hosts"], doc["max_length"])
            self.assertEqual(got or "ok", c["expect"], c["name"])

    def test_every_url_code_has_a_vector(self):
        doc = helpers.load(os.path.join(VECTORS, "url-cases.json"))
        seen = {c["expect"] for c in doc["cases"]}
        from tools.compat.errors import REASONS
        wanted = {k for k in REASONS if k.startswith("url-")}
        self.assertEqual(sorted(wanted - seen), [])

    def test_max_length_matches_limits(self):
        doc = helpers.load(os.path.join(VECTORS, "url-cases.json"))
        limits = helpers.load(os.path.join(helpers.REPO, "policy", "limits.json"))
        self.assertEqual(doc["max_length"], limits["url"]["max_length"])


if __name__ == "__main__":
    unittest.main()
