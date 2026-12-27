"""Small fixes found in reviews:

- the title of the typed bool literal item says that the literal is written with a digit (both languages), and no
  item text gives the example literals;
- validate and build note an id of own_products in policy/display.json that is not a product
  (own-products-unknown-id), like the other ids of that file (product-order-unknown-id): a note, not a failure,
  because a contributor's submission may delete a product;
- validate notes a label of a choice that is given in one language only (item-choice-label-one-language), like a
  missing label (item-choice-label-missing): a note, not a failure.
"""

import json
import os
import shutil
import unittest

from tests import helpers
from tools.compat import errors
from tools.compat.validate import choice_label_notes, display_notes, load_tree

DISPLAY = "policy/display.json"
OVERFLOW = "/items/5"          # alpha.lit.overflow in the valid fixture


def display_doc(own):
    return {"product_order": {"first": ["demo-beta"], "last": ["demo-alpha"], "basis": "Test order."},
            "own_products": own}


class BoolTitleTest(unittest.TestCase):
    def test_the_title_says_written_with_a_digit(self):
        tree, findings = load_tree(helpers.REPO)
        self.assertEqual(findings, [])
        it = tree.items["types.bool.literal_typed"]
        self.assertEqual(it["title"], "数字で書く型指定形式の bool リテラル")
        self.assertEqual(it["title_en"], "Typed bool literal written with a digit")
        for field in ("title", "title_en", "criterion", "criterion_en"):
            self.assertNotIn("bool#", it[field].lower(), field)


class OwnProductsTest(unittest.TestCase):
    def setUp(self):
        self.tree = helpers.materialize("valid")

    def tearDown(self):
        helpers.cleanup(self.tree)

    def put(self, doc):
        helpers.save(os.path.join(self.tree, *DISPLAY.split("/")), doc)

    def note(self, pointer, pid):
        return ("note: own-products-unknown-id\t%s\t%s\t%s: %s"
                % (DISPLAY, pointer, pid, errors.REASONS["own-products-unknown-id"]))

    def test_an_unknown_id_is_a_note_and_validation_passes(self):
        self.put(display_doc(["demo-alpha", "demo-nosuch"]))
        code, res, err = helpers.run_cli_json("validate", self.tree)
        self.assertEqual((code, res["findings"]), (0, []))
        self.assertEqual(helpers.stderr_without_unicode_warning(err).splitlines(),
                         [self.note("/own_products/1", "demo-nosuch")])
        # text format: the same note, nothing on standard output
        code, out, err2 = helpers.run_cli("validate", self.tree)
        self.assertEqual((code, out), (0, ""))
        self.assertEqual(helpers.stderr_without_unicode_warning(err2), helpers.stderr_without_unicode_warning(err))

    def test_known_ids_and_no_list_give_no_note(self):
        for own in (["demo-alpha"], ["demo-alpha", "demo-beta"], []):
            with self.subTest(own=own):
                self.put(display_doc(own))
                tree, findings = load_tree(self.tree)
                self.assertEqual((findings, display_notes(tree)), ([], []))
        doc = display_doc([])
        del doc["own_products"]
        self.put(doc)
        tree, findings = load_tree(self.tree)
        self.assertEqual((findings, display_notes(tree)), ([], []))

    def test_build_prints_the_note_and_marks_no_product(self):
        self.put(display_doc(["demo-nosuch"]))
        out = os.path.join(os.path.dirname(self.tree), "out")
        try:
            code, res, err = helpers.run_cli_json("build", "--tree", self.tree, "--reviewed-tree", self.tree,
                                                  "--out", out)
            self.assertEqual(code, 0, res)
            self.assertIn(self.note("/own_products/0", "demo-nosuch"), err.splitlines())
            with open(os.path.join(out, "v1", "overview.json"), encoding="utf-8") as f:
                ov = json.load(f)
            self.assertEqual([p["id"] for p in ov["products"] if p.get("own_product")], [])
        finally:
            shutil.rmtree(out, ignore_errors=True)

    def test_the_message_tells_what_to_change(self):
        text = errors.REASONS["own-products-unknown-id"]
        self.assertTrue(text.startswith("[note] "))
        for words in ("own_products", DISPLAY, "correct the spelling or remove the id"):
            self.assertIn(words, text)

    def test_the_repository_names_only_products(self):
        tree, findings = load_tree(helpers.REPO)
        self.assertEqual(findings, [])
        self.assertEqual(display_notes(tree), [])


class OneLanguageLabelTest(unittest.TestCase):
    def setUp(self):
        self.tree = helpers.materialize("valid")
        self.items = os.path.join(self.tree, "items", "alpha.json")

    def tearDown(self):
        helpers.cleanup(self.tree)

    def note(self, code, pointer):
        return "note: %s\titems/alpha.json\t%s: %s" % (code, pointer, errors.REASONS[code])

    def notes(self):
        code, res, err = helpers.run_cli_json("validate", self.tree)
        self.assertEqual((code, res["findings"]), (0, []))
        return sorted(helpers.stderr_without_unicode_warning(err).splitlines())

    def test_a_japanese_label_without_its_english_one_is_a_note(self):
        helpers.json_remove(self.items, OVERFLOW + "/choice_labels_en/error")
        self.assertEqual(self.notes(), sorted([
            self.note("item-choice-label-missing", OVERFLOW + "/choice_labels_en/error"),
            self.note("item-choice-label-one-language", OVERFLOW + "/choice_labels/error")]))

    def test_an_english_label_without_its_japanese_one_is_a_note(self):
        helpers.json_remove(self.items, OVERFLOW + "/choice_labels/wrap")
        helpers.json_remove(self.items, OVERFLOW + "/choice_labels/saturate")
        self.assertEqual(self.notes(), sorted(
            [self.note("item-choice-label-missing", OVERFLOW + "/choice_labels/" + c) for c in ("wrap", "saturate")]
            + [self.note("item-choice-label-one-language", OVERFLOW + "/choice_labels_en/" + c)
               for c in ("wrap", "saturate")]))

    def test_one_field_left_out_gives_a_note_per_label_of_the_other(self):
        helpers.json_remove(self.items, OVERFLOW + "/choice_labels_en")
        choices = ("wrap", "saturate", "error", "undefined")
        self.assertEqual(self.notes(), sorted(
            [self.note("item-choice-label-missing", OVERFLOW + "/choice_labels_en/" + c) for c in choices]
            + [self.note("item-choice-label-one-language", OVERFLOW + "/choice_labels/" + c) for c in choices]))

    def test_no_labels_or_both_give_no_one_language_note(self):
        tree, findings = load_tree(self.tree)
        self.assertEqual((findings, choice_label_notes(tree)), ([], []))
        helpers.json_remove(self.items, OVERFLOW + "/choice_labels")
        helpers.json_remove(self.items, OVERFLOW + "/choice_labels_en")
        tree, findings = load_tree(self.tree)
        self.assertEqual(findings, [])
        self.assertEqual({f.code for f in choice_label_notes(tree)}, {"item-choice-label-missing"})

    def test_the_repository_has_no_one_language_label(self):
        tree, findings = load_tree(helpers.REPO)
        self.assertEqual(findings, [])
        self.assertEqual(choice_label_notes(tree), [])

    def test_the_code_is_documented_in_both_languages(self):
        code = "item-choice-label-one-language"
        with open(os.path.join(helpers.REPO, "CONTRIBUTING.md"), encoding="utf-8") as f:
            text = f.read()
        english, japanese = text.split("\n## 日本語", 1)
        self.assertIn("| `%s` | %s |" % (code, errors.REASONS[code]), english)
        self.assertIn("`%s`" % code, japanese)
        with open(os.path.join(helpers.REPO, "docs", "operations.md"), encoding="utf-8") as f:
            ops = f.read()
        for c in (code, "own-products-unknown-id"):
            self.assertIn("| `%s` |" % c, ops)


if __name__ == "__main__":
    unittest.main()
