"""rename-item, split-item, template and export-site-constants through the command line."""

import json
import os
import unittest

from tests import helpers
from tools.compat import derive
from tools.compat.validate import load_tree


class EditCommandTest(unittest.TestCase):
    def setUp(self):
        self.tree = helpers.materialize("valid")
        self.tmp = os.path.dirname(self.tree)

    def tearDown(self):
        helpers.cleanup(self.tree)

    def test_rename_item_moves_statements_and_keeps_old_id(self):
        code, res, _ = helpers.run_cli_json("rename-item", "--tree", self.tree, "--from", "alpha.lit.one",
                                            "--to", "alpha.lit.first")
        self.assertEqual((code, res["findings"]), (0, []))
        items = helpers.load(os.path.join(self.tree, "items", "alpha.json"))["items"]
        self.assertEqual(items[0]["id"], "alpha.lit.first")
        # the old id is kept in spec/renames.json, no longer in renamed_from
        self.assertNotIn("renamed_from", items[0])
        hist = helpers.load(os.path.join(self.tree, "spec", "renames.json"))["renames"]
        self.assertEqual([(r["command"], r["kind"], r["from"], r["to"]) for r in hist],
                         [("rename-item", "item", "alpha.lit.one", ["alpha.lit.first"])])
        sup = helpers.load(os.path.join(self.tree, "support", "demo-beta", "alpha.json"))
        self.assertEqual(list(sup["statements"]), ["alpha.lit.first", "alpha.lit.two"])

    def test_old_id_in_support_still_resolves(self):
        """A pending contribution that still uses the old id validates and counts (renamed_from)."""
        helpers.json_set(os.path.join(self.tree, "items", "alpha.json"), "/items/1/id", "alpha.lit.second")
        helpers.json_set(os.path.join(self.tree, "items", "alpha.json"), "/items/1/renamed_from",
                         ["alpha.lit.two"])
        tree, findings = load_tree(self.tree)
        self.assertEqual(findings, [])
        st = derive.effective_states(tree)
        self.assertEqual(st["demo-beta"]["default"]["items"]["alpha.lit.second"].state, "yes")

    def test_rename_to_existing_id_is_refused(self):
        code, res, _ = helpers.run_cli_json("rename-item", "--tree", self.tree, "--from", "alpha.lit.one",
                                            "--to", "alpha.lit.two")
        self.assertEqual((code, [f["code"] for f in res["findings"]]), (1, ["edit-target-exists"]))

    def test_rename_conflict_is_a_validation_error(self):
        helpers.json_set(os.path.join(self.tree, "items", "alpha.json"), "/items/1/renamed_from",
                         ["alpha.lit.one"])
        code, res, _ = helpers.run_cli_json("validate", self.tree)
        self.assertEqual([f["code"] for f in res["findings"]], ["rename-conflict"])

    def test_split_item_copies_statements_with_split_from(self):
        code, res, _ = helpers.run_cli_json("split-item", "--tree", self.tree, "--from", "beta.obj.make",
                                            "--to", "beta.obj.make_class", "--to", "beta.obj.make_block")
        self.assertEqual((code, res["findings"]), (0, []))
        ids = [i["id"] for i in helpers.load(os.path.join(self.tree, "items", "beta.json"))["items"]]
        self.assertEqual(ids, ["beta.obj.make_class", "beta.obj.make_block", "beta.obj.call"])
        sup = helpers.load(os.path.join(self.tree, "support", "demo-alpha", "beta.json"))["statements"]
        self.assertEqual(sup["beta.obj.make_class"], {"status": "no", "src": [{"ref": "s1"}],
                                                      "split_from": "beta.obj.make"})
        self.assertEqual(sup["beta.obj.make_block"]["split_from"], "beta.obj.make")
        self.assertNotIn("beta.obj.make", sup)

    def test_template_lists_every_item_and_refuses_overwrite(self):
        out = os.path.join(self.tmp, "template")
        code, res, _ = helpers.run_cli_json("template", "--tree", self.tree, "--product", "demo-gamma",
                                            "--out", out)
        self.assertEqual(code, 0, res)
        # items.tsv: the list of the items (titles and criteria), not a support file; no _rows.json since D47
        self.assertEqual(res["written"], ["alpha.json", "beta.json", "items.tsv"])
        alpha = helpers.load(os.path.join(out, "alpha.json"))
        self.assertEqual(list(alpha["statements"]), ["alpha.lit.one", "alpha.lit.two", "alpha.func.name_form",
                                                     "alpha.func.symbol_form", "alpha.lit.old", "alpha.lit.overflow"])
        self.assertEqual(alpha["statements"]["alpha.lit.overflow"], {"value": None, "src": []})
        code, res, _ = helpers.run_cli_json("template", "--tree", self.tree, "--product", "demo-gamma",
                                            "--out", out)
        self.assertEqual(code, 1)
        self.assertEqual({f["code"] for f in res["findings"]}, {"template-exists"})

    def test_template_items_file_missing_or_not_utf8(self):
        """A missing --items file is tree-missing-file (not edit-write-failed); a file that is not UTF-8 (a list
        saved in Shift_JIS) is json-not-utf8, without a traceback. Both name the file and write nothing."""
        out = os.path.join(self.tmp, "template")
        sjis = os.path.join(self.tmp, "items-sjis.txt")
        with open(sjis, "wb") as f:
            f.write("alpha.lit.one\tテスト\n".encode("shift_jis"))
        for path, want in ((os.path.join(self.tmp, "no-such-items.txt"), "tree-missing-file"), (sjis, "json-not-utf8")):
            code, res, err = helpers.run_cli_json("template", "--tree", self.tree, "--product", "demo-gamma",
                                                  "--out", out, "--items", path)
            self.assertEqual(code, 1, res)
            self.assertEqual([(f["file"], f["code"]) for f in res["findings"]], [(os.path.basename(path), want)])
            self.assertNotIn("Traceback", err)
            self.assertFalse(os.path.exists(out))

    def test_export_site_constants(self):
        out = os.path.join(self.tmp, "site-constants.json")
        code, stdout, err = helpers.run_cli("export-site-constants", "--tree", helpers.REPO, "--out", out)
        self.assertEqual((code, err), (0, ""))
        data = helpers.load(out)
        limits = helpers.load(os.path.join(helpers.REPO, "policy", "limits.json"))
        self.assertEqual(data["page_side_max_bytes"], limits["dist"]["page_side_max_bytes"])
        self.assertEqual(data["display_types"], limits["display_types"])
        self.assertEqual(data["charsets"], limits["charsets"])
        self.assertEqual(data["url"]["max_length"], limits["url"]["max_length"])
        self.assertIn(0x202E, data["bidi"])
        self.assertIn(0x200B, data["zero_width"])
        json.dumps(data, allow_nan=False)


if __name__ == "__main__":
    unittest.main()
