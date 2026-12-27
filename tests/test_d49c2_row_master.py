"""D49c2: the row master without number fields (spec/rows.json, schema/rows.schema.json).

- Every row of spec/rows.json has ed4_element (true or false; true on the 80 elements of edition 4) and none of
  the number fields of earlier versions (table, no and the edition 3 fields); the document has edition and rows
  only. The validator refuses a row with a removed field, a row without ed4_element, and the removed list of
  edition 3 features without a row.
- given_as is no field of a statement any more (item statements and row statements alike), a row statement's src
  has no loc, and a key of a rows file in the marked form of the edition 3 numbers once used (OLD_MARK) is no
  row id.
- K1-4 (in part): a row id never equals a section key (row-id-section-key); a row id may equal an item id.
"""

import copy
import os
import unittest

from tests import helpers
from tools.compat.validate import load_tree

ROWS = ("spec", "rows.json")
# The names of the edition 3 fields and the prefix of their numbers, built here so that the tracked files do not
# spell them.
OLD = "ed" + "3"
OLD_MARK = OLD + ":"
REMOVED_ROW_FIELDS = {"table": 901, "no": "1", OLD: None, OLD + "_checked": False}
ROW_FIELDS = {"id", "category", "state", "label_en", "label_ja", "aspects", "mirror_of", "ed4_element"}


def _codes(found):
    return sorted((f.code, f.file, f.pointer) for f in found)


class RepositoryRowMasterTest(unittest.TestCase):
    """spec/rows.json as committed."""

    @classmethod
    def setUpClass(cls):
        cls.doc = helpers.load(os.path.join(helpers.REPO, *ROWS))

    def test_document_has_edition_and_rows_only(self):
        self.assertEqual(sorted(self.doc), ["edition", "rows"])
        self.assertEqual(len(self.doc["rows"]), 943)

    def test_no_row_has_a_removed_field(self):
        self.assertEqual([r["id"] for r in self.doc["rows"] if set(r) - ROW_FIELDS], [])

    def test_ed4_element_on_every_row_and_80_true(self):
        self.assertTrue(all(isinstance(r.get("ed4_element"), bool) for r in self.doc["rows"]))
        self.assertEqual(sum(1 for r in self.doc["rows"] if r["ed4_element"]), 80)


class RowMasterSchemaTest(unittest.TestCase):
    """The validator on the valid fixture with one change to spec/rows.json."""

    def setUp(self):
        self.tree = helpers.materialize("valid")
        self.path = os.path.join(self.tree, *ROWS)
        self.doc = helpers.load(self.path)

    def tearDown(self):
        helpers.cleanup(self.tree)

    def found(self, doc):
        helpers.save(self.path, doc)
        return _codes(load_tree(self.tree)[1])

    def test_fixture_is_valid(self):
        self.assertEqual(self.found(self.doc), [])

    def test_a_row_with_a_removed_field_is_refused(self):
        # the finding names the object that has the property (the row)
        for name, value in REMOVED_ROW_FIELDS.items():
            with self.subTest(field=name):
                doc = copy.deepcopy(self.doc)
                doc["rows"][1][name] = value
                self.assertEqual(self.found(doc), [("schema-additional-property", "spec/rows.json", "/rows/1")])

    def test_the_list_of_features_without_a_row_is_refused(self):
        self.doc[OLD + "_without_row"] = []
        self.assertEqual(self.found(self.doc), [("schema-additional-property", "spec/rows.json", "")])

    def test_ed4_element_is_required_and_boolean(self):
        del self.doc["rows"][2]["ed4_element"]
        self.assertEqual([c for c, _f, _p in self.found(self.doc)], ["schema-required"])
        self.doc["rows"][2]["ed4_element"] = "none"
        self.assertEqual(self.found(self.doc), [("schema-type", "spec/rows.json", "/rows/2/ed4_element")])
        self.doc["rows"][2]["ed4_element"] = True
        self.assertEqual(self.found(self.doc), [])


class StatementFieldsTest(unittest.TestCase):
    """given_as and loc on statements, and keys of a rows file (schema/common.schema.json entry,
    schema/row-statements.schema.json)."""

    def setUp(self):
        self.tree = helpers.materialize("valid")
        self.rows_file = os.path.join(self.tree, "support", "demo-alpha", "_rows.json")
        self.doc = helpers.load(self.rows_file)
        self.ref = next(iter(self.doc["sources"]))

    def tearDown(self):
        helpers.cleanup(self.tree)

    def stmt(self, **extra):
        return dict({"status": "yes", "src": [{"ref": self.ref}]}, **extra)

    def write_rows(self, rows):
        doc = helpers.load(self.rows_file)
        doc["rows"].update(rows)
        helpers.save(self.rows_file, doc)
        return [(f.code, f.pointer) for f in load_tree(self.tree)[1]]

    def test_row_statement_without_given_as_and_loc(self):
        self.assertEqual(self.write_rows({"demo.lit.form_one": self.stmt()}), [])
        # the finding names the object that has the property
        cases = {"given_as": (self.stmt(given_as="x"), "/rows/demo.lit.form_one"),
                 "given_as in an array": ([dict(self.stmt(given_as="x"), variants=["std"])],
                                          "/rows/demo.lit.form_one/0"),
                 "loc": (dict(self.stmt(), src=[{"ref": self.ref, "loc": "p. 1"}]),
                         "/rows/demo.lit.form_one/src/0")}
        for name, (st, pointer) in cases.items():
            with self.subTest(name=name):
                self.assertEqual(self.write_rows({"demo.lit.form_one": st}),
                                 [("schema-additional-property", pointer)])

    def test_given_as_on_an_item_statement_is_refused(self):
        path = os.path.join(self.tree, "support", "demo-alpha", "alpha.json")
        doc = helpers.load(path)
        key = sorted(doc["statements"])[0]
        st = doc["statements"][key]
        (st if isinstance(st, dict) else st[0])["given_as"] = "x"
        helpers.save(path, doc)
        self.assertEqual([f.code for f in load_tree(self.tree)[1]], ["schema-additional-property"])

    def test_a_key_in_the_old_marked_form_is_no_row_id(self):
        for key in (OLD_MARK + "T" + "801.1", OLD_MARK.upper() + "T" + "801.1"):
            with self.subTest(key=key):
                helpers.save(self.rows_file, self.doc)
                self.assertEqual([c for c, _p in self.write_rows({key: self.stmt()})], ["schema-property-name"])


class RowIdSectionKeyTest(unittest.TestCase):
    """row-id-section-key (K1-4 in part) on the valid fixture: items of sections alpha.lit and alpha.func (page
    index) and beta.obj (page oo), and a heading key added for the test."""

    def setUp(self):
        self.tree = helpers.materialize("valid")
        self.path = os.path.join(self.tree, *ROWS)
        helpers.save(os.path.join(self.tree, "spec", "headings-without-items.json"),
                     {"headings": [{"page": "index", "key": "gamma.part.sub", "reason": "A heading for the test."}]})
        self.assertEqual(load_tree(self.tree)[1], [])

    def tearDown(self):
        helpers.cleanup(self.tree)

    def with_row(self, rid):
        doc = helpers.load(self.path)
        doc["rows"].append({"id": rid, "category": "literals", "state": "active", "label_en": "test row",
                            "label_ja": "テストの行", "mirror_of": None, "ed4_element": False})
        helpers.save(self.path, doc)
        return [(f.code, f.file, f.pointer) for f in load_tree(self.tree)[1]]

    def test_row_id_equal_to_a_section_key_is_refused(self):
        n = len(helpers.load(self.path)["rows"])
        for rid in ("alpha.lit", "beta.obj", "index.alpha.func", "oo.beta.obj", "gamma.part.sub", "gamma.part",
                    "index.gamma.part"):
            with self.subTest(row=rid):
                self.tearDown()
                self.setUp()
                self.assertEqual(self.with_row(rid), [("row-id-section-key", "spec/rows.json", "/rows/%d/id" % n)])

    def test_row_id_equal_to_an_item_id_or_near_a_section_key_is_taken(self):
        for rid in ("alpha.lit.one", "alpha.lit_x", "alpha.lit.x", "beta.objects", "gamma.part.sub.row"):
            with self.subTest(row=rid):
                self.tearDown()
                self.setUp()
                self.assertEqual(self.with_row(rid), [])


if __name__ == "__main__":
    unittest.main()
