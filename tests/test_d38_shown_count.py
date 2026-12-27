"""shown_count of a section listing: the items the site shows in the support table, every item of the section
except those marked restriction (docs/dist-v1.md, section listing), also in the summary script of the snapshot."""

import json
import os
import unittest

from tests import helpers
from tools.compat import snapshot

TIME = "2026-12-03T00:00:00Z"
COMMIT = "0123456789abcdef0123456789abcdef01234567"
REJECTED = {"id": "alpha.lit.two_rejected", "kind": "feature", "basis": "standard", "restriction": True,
            "title": "デモ形式 2 の誤用の拒否", "title_en": "Rejection of a misuse of form two",
            "criterion": "形式 2 の誤った書き方が拒否される", "criterion_en": "A wrong use of form two is rejected",
            "page": "index", "section": "alpha.lit", "group": None, "rows": [{"row": "alpha.lit.two"}]}


class ShownCountTest(unittest.TestCase):
    def setUp(self):
        self.tree = helpers.materialize("valid")
        self.base = os.path.dirname(self.tree)
        items_path = os.path.join(self.tree, "items", "alpha.json")
        doc = helpers.load(items_path)
        doc["items"].insert(2, dict(REJECTED))
        helpers.save(items_path, doc)
        self.out = os.path.join(self.base, "out")
        code, out, err = helpers.run_cli("build", "--tree", self.tree, "--reviewed-tree", self.tree, "--out",
                                         self.out, "--generated-at", TIME, "--source-commit", COMMIT)
        self.assertEqual(code, 0, out + err)
        self.page = helpers.load(os.path.join(self.out, "v1", "pages", "index.json"))

    def tearDown(self):
        helpers.cleanup(self.tree)

    def section(self, key):
        return helpers.load(os.path.join(self.out, self.page["sections"][key]["path"]))

    def test_every_section_counts_its_items_without_the_restriction_ones(self):
        self.assertTrue(self.page["sections"])
        for key, listing in self.page["sections"].items():
            items = self.section(key)["items"]
            self.assertEqual(listing["item_count"], len(items), key)
            self.assertEqual(listing["shown_count"], len([it for it in items if not it.get("restriction")]), key)

    def test_the_restriction_item_is_left_out_and_behavior_items_count(self):
        listing = self.page["sections"]["alpha.lit"]
        items = self.section("alpha.lit")["items"]
        self.assertIn("alpha.lit.two_rejected", [it["id"] for it in items])
        self.assertEqual(listing["shown_count"], listing["item_count"] - 1)
        behavior = [it for it in items if it["kind"] == "behavior"]
        self.assertTrue(behavior)
        self.assertGreater(listing["shown_count"], listing["feature_count"])

    def test_the_summary_script_carries_it(self):
        snap = os.path.join(self.base, "snap")
        code, out, err = helpers.run_cli("export-snapshot", "--dist", self.out, "--page", "index", "--out", snap)
        self.assertEqual(code, 0, out + err)
        with open(os.path.join(snap, "index.summary.js"), encoding="ascii") as f:
            text = f.read()
        payload = json.loads(text[text.index("=") + 1:].strip().rstrip(";"))
        for key, listing in self.page["sections"].items():
            self.assertEqual(payload["sections"][key]["shown_count"], listing["shown_count"], key)

    def test_a_page_summary_without_it_gives_a_summary_script_without_it(self):
        old = json.loads(json.dumps(self.page))
        for listing in old["sections"].values():
            del listing["shown_count"]
        summary, _sections = snapshot.payloads(old, {}, {})
        for value in summary["sections"].values():
            self.assertEqual(sorted(value), ["feature_count", "item_count"])


if __name__ == "__main__":
    unittest.main()
