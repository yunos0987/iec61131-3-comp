"""Items marked restriction ("rejects it" questions) stay in the data but count nowhere: they take no part in the
state of their rows, in the summary counts of a section or in feature_count (docs/dist-v1.md, Item)."""

import os
import shutil
import unittest

from tests import helpers
from tools.compat import derive
from tools.compat.validate import load_tree

TIME = "2026-12-02T00:00:00Z"
COMMIT = "0123456789abcdef0123456789abcdef01234567"
REJECTED = {"id": "alpha.lit.two_rejected", "kind": "feature", "basis": "standard", "restriction": True,
            "title": "デモ形式 2 の誤用の拒否", "title_en": "Rejection of a misuse of form two",
            "criterion": "形式 2 の誤った書き方が拒否される", "criterion_en": "A wrong use of form two is rejected",
            "page": "index", "section": "alpha.lit", "group": None, "rows": [{"row": "alpha.lit.two"}]}


class RestrictionOutTest(unittest.TestCase):
    def setUp(self):
        self.tree = helpers.materialize("valid")
        self.out = os.path.join(os.path.dirname(self.tree), "out")
        self.items_path = os.path.join(self.tree, "items", "alpha.json")
        doc = helpers.load(self.items_path)
        doc["items"].insert(2, dict(REJECTED))
        helpers.save(self.items_path, doc)

    def tearDown(self):
        helpers.cleanup(self.tree)

    def states(self):
        tree, findings = load_tree(self.tree)
        self.assertEqual(findings, [])
        return tree, derive.effective_states(tree)

    def build(self):
        if os.path.isdir(self.out):
            shutil.rmtree(self.out)
        code, out, err = helpers.run_cli("build", "--tree", self.tree, "--reviewed-tree", self.tree, "--out",
                                         self.out, "--generated-at", TIME, "--source-commit", COMMIT)
        self.assertEqual(code, 0, out + err)
        page = helpers.load(os.path.join(self.out, "v1", "pages", "index.json"))
        sec = helpers.load(os.path.join(self.out, "v1", "sections", "index", "alpha.lit.json"))
        return page, sec

    def test_an_unanswered_restriction_item_does_not_make_its_row_unknown(self):
        """demo-alpha answers alpha.lit.two yes (std) and no (lite) and says nothing on the restriction item of
        the same row: the row alpha.lit.two is yes and no, from the item alpha.lit.two alone. Without the mark the same
        unknown item counts and makes these rows unknown (demo-alpha's row statement of that row takes no part)."""
        _tree, st = self.states()
        self.assertEqual(st["demo-alpha"]["std"]["items"]["alpha.lit.two_rejected"].state, "unknown")
        self.assertEqual(st["demo-alpha"]["std"]["rows"]["alpha.lit.two"], derive.RowResult("yes", None, "items"))
        self.assertEqual(st["demo-alpha"]["lite"]["rows"]["alpha.lit.two"], derive.RowResult("no", None, "items"))
        helpers.json_remove(self.items_path, "/items/2/restriction")
        _tree, st = self.states()
        self.assertEqual(st["demo-alpha"]["std"]["rows"]["alpha.lit.two"], derive.RowResult("unknown", None, "items"))
        self.assertEqual(st["demo-alpha"]["lite"]["rows"]["alpha.lit.two"],
                         derive.RowResult("unknown", derive.AT_MOST_PARTIAL, "items"))

    def test_an_answered_restriction_item_keeps_its_state_and_leaves_the_row_alone(self):
        """The restriction item answered no (with notes) for every variant: the item is no, the row stays yes in
        std (alpha.lit.two yes), not partial."""
        path = os.path.join(self.tree, "support", "demo-alpha", "alpha.json")
        doc = helpers.load(path)
        doc["statements"]["alpha.lit.two_rejected"] = {"status": "no", "notes": "accepted without a message",
                                                       "src": [{"ref": next(iter(doc["sources"]))}]}
        helpers.save(path, doc)
        _tree, st = self.states()
        self.assertEqual(st["demo-alpha"]["std"]["items"]["alpha.lit.two_rejected"].state, "no")
        self.assertEqual(st["demo-alpha"]["std"]["rows"]["alpha.lit.two"], derive.RowResult("yes", None, "items"))

    def test_summary_and_feature_count_leave_the_item_out_and_the_section_keeps_it(self):
        page, sec = self.build()
        self.assertIn("alpha.lit.two_rejected", [it["id"] for it in sec["items"]])
        self.assertTrue([it for it in sec["items"] if it["id"] == "alpha.lit.two_rejected"][0]["restriction"])
        with_mark = (page["summary"]["alpha.lit"], page["sections"]["alpha.lit"]["feature_count"])
        self.assertEqual(sec["summary"], page["summary"]["alpha.lit"])
        doc = helpers.load(self.items_path)
        del doc["items"][2]
        helpers.save(self.items_path, doc)
        page, _sec = self.build()
        self.assertEqual(with_mark, (page["summary"]["alpha.lit"], page["sections"]["alpha.lit"]["feature_count"]))

    def test_counted(self):
        self.assertTrue(derive.counted({"kind": "feature"}))
        self.assertFalse(derive.counted({"kind": "feature", "restriction": True}))
        self.assertFalse(derive.counted({"kind": "behavior"}))


if __name__ == "__main__":
    unittest.main()
