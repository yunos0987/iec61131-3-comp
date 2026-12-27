"""Row ids are names (packet D49b1).

- A row id has the form of an item id (common.schema.json row_id); the validator refuses a row whose id has the
  earlier form of a table and a feature number, also in a mirror_of, an item's row reference and a mapping
  exception, and no longer ties the id to table and no (since D49c2 a row has neither).
- The "rows" field of the new-item form takes row ids of the new form, with or without /<aspect>, and refuses
  the earlier form (form-bad-value).
"""

import json
import os
import unittest

from tests import helpers
from tools.compat import forms
from tools.compat.errors import REASONS
from tools.compat.validate import load_tree

ROWS = "spec/rows.json"
# the earlier form of a row id (a made-up table and feature number), put together here so that no tracked file
# holds an id of that form
OLD_FORM = "T" + "901" + ".1"


def _codes(tree):
    return [(f.file, f.pointer, f.code) for f in load_tree(tree)[1]]


class ValidatorTest(unittest.TestCase):

    def setUp(self):
        self.tree = helpers.materialize("valid")

    def tearDown(self):
        helpers.cleanup(self.tree)

    def test_the_valid_fixture_has_names(self):
        rows = helpers.load(os.path.join(self.tree, *ROWS.split("/")))["rows"]
        self.assertEqual(rows[0]["id"], "demo.lit.form_one")
        self.assertEqual(_codes(self.tree), [])

    def test_old_form_row_id_is_refused(self):
        helpers.json_set(os.path.join(self.tree, *ROWS.split("/")), "/rows/0/id", OLD_FORM)
        self.assertIn((ROWS, "/rows/0/id", "schema-pattern"), _codes(self.tree))

    def test_old_form_references_are_refused(self):
        helpers.json_set(os.path.join(self.tree, *ROWS.split("/")), "/rows/4/mirror_of/row", OLD_FORM)
        self.assertIn((ROWS, "/rows/4/mirror_of/row", "schema-pattern"), _codes(self.tree))
        helpers.cleanup(self.tree)
        self.tree = helpers.materialize("valid")
        helpers.json_set(os.path.join(self.tree, "items", "alpha.json"), "/items/0/rows/0/row", OLD_FORM)
        self.assertIn(("items/alpha.json", "/items/0/rows/0/row", "schema-pattern"), _codes(self.tree))

    def test_id_is_tied_to_no_number(self):
        # since D49c2 a row has no table and no at all (tests/test_d49c2_row_master.py refuses them); the reason
        # code that tied the id to them stays gone
        self.assertNotIn("row-id-mismatch", REASONS)


class NewItemFormTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.tree = helpers.materialize("valid")
        cls.form = [f for f in forms.definitions(forms.product_ids(cls.tree)) if f["name"] == "item"][0]

    @classmethod
    def tearDownClass(cls):
        helpers.cleanup(cls.tree)

    def values(self, rows):
        return {"item": "alpha.lit.new_case", "kind": "feature", "basis": "standard", "title": "新しい項目",
                "title_en": "New item", "criterion": "使える", "criterion_en": "It can be used.",
                "page": "index", "section": "alpha.lit", "rows": rows, "consent": [forms.CONSENT_OPTION]}

    def item_rows(self, rows):
        changes, _pid = forms.build_change(self.tree, self.form, self.values(rows))
        doc = [it for it in json.loads(changes["items/alpha.json"])["items"]
               if it["id"] == "alpha.lit.new_case"][0]
        return doc["rows"]

    def test_new_row_ids_with_and_without_aspect(self):
        self.assertEqual(self.item_rows("demo.lit.form_one, demo.lit.function_two_forms/s"),
                         [{"row": "demo.lit.form_one"}, {"row": "demo.lit.function_two_forms", "aspect": "s"}])
        self.assertTrue(forms.ROWREF_RE.fullmatch("types.integer.sint"))
        self.assertTrue(forms.ROWREF_RE.fullmatch("stdfunc.arithmetic.extensible.multiplication/s"))

    def test_old_form_is_refused(self):
        for rows in (OLD_FORM, OLD_FORM + "/s", "demo.lit.form_one, " + OLD_FORM):
            with self.assertRaises(forms.FormError) as cm:
                self.item_rows(rows)
            self.assertEqual(cm.exception.reasons, [("form-bad-value", "rows")], rows)
        for text in (OLD_FORM, OLD_FORM + "a/s", "demo", "Demo.lit.form_one", "demo.lit.form_one/ns"):
            self.assertIsNone(forms.ROWREF_RE.fullmatch(text), text)


if __name__ == "__main__":
    unittest.main()
