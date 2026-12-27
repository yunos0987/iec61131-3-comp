"""Short labels of the choices of value items (choice_labels, choice_labels_en): every choice of the repository's
items has both, validate notes a missing one without failing, refuses a label for a name that is not a choice
(or for other), and the build puts the labels with the fixed label of other into the section files."""

import os
import unittest

from tests import helpers
from tools.compat import errors
from tools.compat.validate import choice_label_notes, load_tree

TIME = "2026-12-04T00:00:00Z"
COMMIT = "0123456789abcdef0123456789abcdef01234567"
OVERFLOW = "/items/5"          # alpha.lit.overflow in the valid fixture


class RepositoryLabelsTest(unittest.TestCase):
    def test_every_choice_of_every_item_has_both_labels(self):
        tree, findings = load_tree(helpers.REPO)
        self.assertEqual(findings, [])
        items = [it for it in tree.items.values() if "choices" in it]
        names = [(it["id"], c) for it in items for c in it["choices"] if c != "other"]
        self.assertGreater(len(items), 0)
        for field in ("choice_labels", "choice_labels_en"):
            missing = [(iid, c) for iid, c in names if c not in tree.items[iid].get(field, {})]
            self.assertEqual(missing, [], field)
            extra = [(it["id"], c) for it in items for c in it.get(field, {}) if c not in it["choices"] or c == "other"]
            self.assertEqual(extra, [], field)
        self.assertEqual(choice_label_notes(tree), [])


class ValidateTest(unittest.TestCase):
    def setUp(self):
        self.tree = helpers.materialize("valid")
        self.items = os.path.join(self.tree, "items", "alpha.json")

    def tearDown(self):
        helpers.cleanup(self.tree)

    def note(self, pointer):
        return ("note: item-choice-label-missing\titems/alpha.json\t%s: %s"
                % (pointer, errors.REASONS["item-choice-label-missing"]))

    def test_a_missing_label_is_a_note_and_validation_passes(self):
        helpers.json_remove(self.items, OVERFLOW + "/choice_labels_en/error")
        code, res, err = helpers.run_cli_json("validate", self.tree)
        self.assertEqual((code, res["findings"]), (0, []))
        lines = helpers.stderr_without_unicode_warning(err).splitlines()
        # the Japanese label of that choice is now in one language only (tests/test_d42_small_fixes.py)
        self.assertEqual(lines, ["note: item-choice-label-one-language\titems/alpha.json\t%s: %s"
                                 % (OVERFLOW + "/choice_labels/error",
                                    errors.REASONS["item-choice-label-one-language"]),
                                 self.note(OVERFLOW + "/choice_labels_en/error")])
        # text format: the same note, nothing on standard output
        code, out, err2 = helpers.run_cli("validate", self.tree)
        self.assertEqual((code, out), (0, ""))
        self.assertEqual(helpers.stderr_without_unicode_warning(err2).splitlines(), lines)

    def test_an_item_without_labels_passes_with_a_note_per_choice_and_language(self):
        helpers.json_remove(self.items, OVERFLOW + "/choice_labels")
        helpers.json_remove(self.items, OVERFLOW + "/choice_labels_en")
        code, res, err = helpers.run_cli_json("validate", self.tree)
        self.assertEqual((code, res["findings"]), (0, []))
        lines = helpers.stderr_without_unicode_warning(err).splitlines()
        expect = [self.note("%s/%s/%s" % (OVERFLOW, f, c)) for f in ("choice_labels", "choice_labels_en")
                  for c in ("wrap", "saturate", "error", "undefined")]
        self.assertEqual(sorted(lines), sorted(expect))

    def test_other_gets_no_note(self):
        helpers.json_set(self.items, OVERFLOW + "/choices/3", "other")
        helpers.json_remove(self.items, OVERFLOW + "/choice_labels/undefined")
        helpers.json_remove(self.items, OVERFLOW + "/choice_labels_en/undefined")
        code, res, err = helpers.run_cli_json("validate", self.tree)
        self.assertEqual((code, res["findings"]), (0, []))
        self.assertEqual(helpers.stderr_without_unicode_warning(err), "")

    def test_a_label_for_a_name_that_is_not_a_choice_is_refused(self):
        helpers.json_set(self.items, OVERFLOW + "/choice_labels/nosuch", "ない選択肢")
        code, res, _ = helpers.run_cli_json("validate", self.tree)
        self.assertEqual(code, 1)
        self.assertEqual([(f["code"], f["pointer"]) for f in res["findings"]],
                         [("item-choice-label-not-a-choice", OVERFLOW + "/choice_labels/nosuch")])

    def test_a_label_for_other_is_refused(self):
        helpers.json_set(self.items, OVERFLOW + "/choices/3", "other")
        helpers.json_remove(self.items, OVERFLOW + "/choice_labels_en/undefined")
        helpers.json_set(self.items, OVERFLOW + "/choice_labels_en/other", "something else")
        code, res, _ = helpers.run_cli_json("validate", self.tree)
        self.assertEqual(code, 1)
        codes = [(f["code"], f["pointer"]) for f in res["findings"]]
        self.assertIn(("item-choice-label-not-a-choice", OVERFLOW + "/choice_labels_en/other"), codes)

    def test_a_label_on_a_feature_item_is_refused(self):
        helpers.json_set(self.items, "/items/0/choice_labels", {"yes": "対応"})
        code, res, _ = helpers.run_cli_json("validate", self.tree)
        self.assertEqual(code, 1)
        self.assertEqual([(f["code"], f["pointer"]) for f in res["findings"]],
                         [("item-choice-label-not-a-choice", "/items/0/choice_labels/yes")])

    def test_a_label_follows_the_display_rules(self):
        helpers.json_set(self.items, OVERFLOW + "/choice_labels/wrap", "折り返す\tタブ")
        code, res, _ = helpers.run_cli_json("validate", self.tree)
        self.assertEqual(code, 1)
        self.assertEqual([f["code"] for f in res["findings"]], ["display-control"])


class BuildTest(unittest.TestCase):
    def setUp(self):
        self.tree = helpers.materialize("valid")
        self.base = os.path.dirname(self.tree)
        self.items = os.path.join(self.tree, "items", "alpha.json")

    def tearDown(self):
        helpers.cleanup(self.tree)

    def section_item(self, iid):
        out = os.path.join(self.base, "out")
        code, stdout, err = helpers.run_cli("build", "--tree", self.tree, "--reviewed-tree", self.tree, "--out", out,
                                            "--generated-at", TIME, "--source-commit", COMMIT)
        self.assertEqual(code, 0, stdout + err)
        page = helpers.load(os.path.join(out, "v1", "pages", "index.json"))
        section = helpers.load(os.path.join(out, page["sections"]["alpha.lit"]["path"]))
        return {it["id"]: it for it in section["items"]}[iid]

    def test_the_section_file_maps_every_value_to_a_label(self):
        helpers.json_set(self.items, OVERFLOW + "/choices/3", "other")
        helpers.json_remove(self.items, OVERFLOW + "/choice_labels/undefined")
        helpers.json_remove(self.items, OVERFLOW + "/choice_labels_en/undefined")
        it = self.section_item("alpha.lit.overflow")
        self.assertEqual(it["choice_labels"], {"wrap": "折り返す", "saturate": "端の値で止まる",
                                               "error": "エラーになる", "other": "その他"})
        self.assertEqual(it["choice_labels_en"], {"wrap": "wraps around", "saturate": "stops at the limit",
                                                  "error": "error", "other": "other"})
        self.assertEqual(list(it["choice_labels"]), it["choices"])
        for field in ("choice_labels", "choice_labels_en"):
            self.assertEqual(sorted(it[field]), sorted(it["choices"]))

    def test_a_choice_without_a_label_is_left_out_and_feature_items_have_none(self):
        helpers.json_remove(self.items, OVERFLOW + "/choice_labels/error")
        helpers.json_remove(self.items, OVERFLOW + "/choice_labels_en")
        it = self.section_item("alpha.lit.overflow")
        self.assertEqual(list(it["choice_labels"]), ["wrap", "saturate", "undefined"])
        self.assertNotIn("choice_labels_en", it)
        feature = self.section_item("alpha.lit.one")
        self.assertNotIn("choice_labels", feature)
        self.assertNotIn("choice_labels_en", feature)


if __name__ == "__main__":
    unittest.main()
