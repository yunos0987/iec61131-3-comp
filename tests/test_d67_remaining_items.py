"""The remaining proposals for types and constants (packet D67).

- 11 feature items with basis standard, all on page index, rows empty, each right after its closest neighbour:
  types.string.wchar_access (after char_access_type); types.array.element_string, element_struct, element_enum and
  element_reference (after fb_element_initial_value); types.reference.ref_of_array_element, ref_of_struct_member and
  deref_array_element (after ref_of_variable); types.directly_derived.from_user_type (after declaration);
  variables.constant.struct and variables.constant.array (after var_constant).
- One question per item: the bundled proposals (element types, ref() of an element or a member, a constant structure
  or array) became one item per case, so their ids are not items. Each criterion names its own case only: the words
  each must contain and must not contain are pinned per language. element_struct asks the declaration and whole
  elements; member access through the array is operators.array_access.element_member.
- The English criterion of the two result type range items says that all four kinds are needed for
  elementary_and_user_defined (as the Japanese text does).
"""

import os
import re
import unittest

from tests import helpers
from tests.test_d53_general_wording import EN_PHRASES, JA_PHRASES
from tools.compat.validate import load_tree

EDITION = re.compile(r"第 [34] 版|[34](rd|th) [Ee]d|edition")
RELATED = re.compile(r"(?i)var_temp|var_in_out|in-out|一時変数|入出力変数|temporar")
TEXTS = ("title", "title_en", "criterion", "criterion_en")

# id: (previous item, next item)
NEW = {
    "types.string.wchar_access": ("types.string.char_access_type", "types.string.char_write"),
    "types.array.element_string": ("types.array.fb_element_initial_value", "types.array.element_struct"),
    "types.array.element_struct": ("types.array.element_string", "types.array.element_enum"),
    # S74: types.array.index_enum was added right after element_enum (s74-log-C2)
    "types.array.element_enum": ("types.array.element_struct", "types.array.index_enum"),
    # the next item was types.array.constant_bounds until S65 moved it to operators.array_access
    "types.array.element_reference": ("types.array.index_enum", "types.array.type_initial_value"),
    "types.reference.ref_of_array_element": ("types.reference.ref_of_variable",
                                             "types.reference.ref_of_struct_member"),
    "types.reference.ref_of_struct_member": ("types.reference.ref_of_array_element",
                                             "types.reference.deref_array_element"),
    "types.reference.deref_array_element": ("types.reference.ref_of_struct_member",
                                            "types.reference.ref_of_instance"),
    "types.directly_derived.from_user_type": ("types.directly_derived.declaration",
                                              "types.directly_derived.initial_value"),
    "variables.constant.struct": ("variables.constant.var_constant", "variables.constant.array"),
    "variables.constant.array": ("variables.constant.struct", "variables.constant.assignment_error"),
}
# id: ((words the Japanese criterion contains), (words it does not contain),
#      (words the English criterion contains), (words it does not contain))
WORDS = {
    "types.string.wchar_access": (
        ("ws: wstring[16]", "ws[3]", "wchar"), (":=", "s: string["),
        ("ws: wstring[16]", "ws[3]", "wchar"), (":=", "s: string[")),
    "types.array.element_string": (
        ("array[0..2] of string[10]", "a[1] := 'abc';"), ("struct", "構造体", "列挙", "ref_to", "ref(", "参照"),
        ("array[0..2] of string[10]", "a[1] := 'abc';"), ("struct", "enum", "ref_to", "ref(")),
    "types.array.element_struct": (
        ("構造体", "array[0..2] of Point", "ps[1] := p;", "p := ps[1];", "別の項目"),
        ("string[", "列挙", "ref(", "ref_to", "ps[1]."),
        ("structure", "array[0..2] of Point", "ps[1] := p;", "p := ps[1];", "separate item"),
        ("string[", "enum", "ref(", "ref_to", "ps[1].")),
    "types.array.element_enum": (
        ("列挙", "array[0..2] of Color", "cs[2] := blue;"), ("string[", "構造体", "ref(", "ref_to"),
        ("enumeration", "array[0..2] of Color", "cs[2] := blue;"), ("string[", "structure", "ref(", "ref_to")),
    "types.array.element_reference": (
        ("ref_to int", "array[0..2] of IntRef", "rs[0]^"), ("string[", "構造体", "列挙"),
        ("ref_to int", "array[0..2] of IntRef", "rs[0]^"), ("string[", "structure", "enum")),
    "types.reference.ref_of_array_element": (
        ("ref(a[2])", "r^ := 7;"), ("ref(p.", "構造体", "r^["),
        ("ref(a[2])", "r^ := 7;"), ("ref(p.", "structure", "r^[")),
    "types.reference.ref_of_struct_member": (
        ("構造体", "ref(p.x)", "r^ := 7;"), ("ref(a[", "array", "r^["),
        ("structure", "ref(p.x)", "r^ := 7;"), ("ref(a[", "array", "r^[")),
    "types.reference.deref_array_element": (
        ("ref_to A5", "r^[2] := 7;"), ("ref(a[", "ref(p.", "構造体"),
        ("ref_to A5", "r^[2] := 7;"), ("ref(a[", "ref(p.", "structure")),
    "types.directly_derived.from_user_type": (
        ("構造体", "type Pos: Point; end_type", "q.x"), ("lreal", "array", "列挙"),
        ("structure", "type Pos: Point; end_type", "q.x"), ("lreal", "array", "enum")),
    "variables.constant.struct": (
        ("構造体", "var constant origin: Point", "origin.x"), ("array", "["),
        ("structure", "var constant origin: Point", "origin.x"), ("array", "[")),
    "variables.constant.array": (
        ("var constant table: array[0..2] of int", "table[1]"), ("struct", "構造体", "Point"),
        ("var constant table: array[0..2] of int", "table[1]"), ("struct", "Point")),
}
# the bundled proposals: one item per case instead
LEFT_OUT = ["types.array.element_types", "types.reference.ref_of_element", "variables.constant.struct_array"]
# S73c: the function asks it by kind of type (tests/test_d54_*); S75: the method too
RESULT_TYPE_RANGES = ["oop.method.result_type_range", "pou.function_declaration.result_type_range"]


class RemainingItemsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tree, findings = load_tree(helpers.REPO)
        assert findings == [], findings

    def test_total_and_left_out_proposals(self):
        self.assertEqual(len(self.tree.items), 2160)  # S119: - 1 merged, - 2 deleted; S116: - 5 merged, - 3 deleted; S115: - 1; S110: + 20 items (namespace elements, ustring, mutex, assert ...); S80: + 4 attribute items, - 2 merged; S76: + 2 character range items; S75: + 3 by the split of the method result type range, + 5 var_access items, + 1 access specifier before constant; S74: - 12 merged, + 31 split parts, + 15 new; S73c: + 4 default protected items, + 3 bcd input widths, + 3 by the split of the function result type range; S73b: + 5 split parts; S65: - 2 deleted, + 21 new; S68: + 197 meaning items; S72: + 10; S73: + 206
        for iid in LEFT_OUT:
            self.assertNotIn(iid, self.tree.items, iid)
        for iid in NEW:
            self.assertIn(iid, self.tree.items, iid)
            self.assertFalse(self.tree.history.is_old("item", iid), iid)

    def test_places(self):
        # S68: the meaning items (`_any_form`, each right before its text-form item; tests/test_d22_single_question.py)
        # are left out of the order here
        order = [i for i in self.tree.item_order if not i.endswith("_any_form")]
        for iid, (before, after) in NEW.items():
            i = order.index(iid)
            self.assertEqual((order[i - 1], order[i + 1]), (before, after), iid)

    def test_form(self):
        for iid in NEW:
            it = self.tree.items[iid]
            section = iid.rsplit(".", 1)[0]
            self.assertEqual((it["kind"], it["basis"], it["page"], it["section"], it["group"], it["rows"]),
                             ("feature", "standard", "index", section, None, []), iid)
            for key in ("restriction", "choices", "conforming", "choice_labels", "choice_labels_en"):
                self.assertNotIn(key, it, (iid, key))
            for key in ("criterion", "criterion_en"):
                self.assertLessEqual(len(it[key]), 200, (iid, key))
            for key in ("title", "title_en"):
                self.assertLessEqual(len(it[key]), 120, (iid, key))

    def test_each_criterion_names_its_own_case(self):
        self.assertEqual(sorted(WORDS), sorted(NEW))
        for iid, (ja_in, ja_out, en_in, en_out) in WORDS.items():
            it = self.tree.items[iid]
            for key, inside, outside in (("criterion", ja_in, ja_out), ("criterion_en", en_in, en_out)):
                for w in inside:
                    self.assertIn(w, it[key], (iid, key, w))
                for w in outside:
                    self.assertNotIn(w, it[key], (iid, key, w))

    def test_wording(self):
        for iid in NEW:
            it = self.tree.items[iid]
            for key in TEXTS:
                s = it[key]
                self.assertNotRegex(s, EDITION, (iid, key))
                self.assertNotRegex(s, RELATED, (iid, key))
                for p in JA_PHRASES:
                    self.assertNotIn(p, s, (iid, key, p))
                for p in EN_PHRASES:
                    self.assertNotIn(p, s.lower(), (iid, key, p))

    def test_result_type_ranges_are_asked_by_kind_of_type(self):
        # S73c (function) and S75 (method): split-item made one feature item per kind of type
        # (tests/test_d54_*); the old ids are in the rename history
        for iid in RESULT_TYPE_RANGES:
            self.assertNotIn(iid, self.tree.items, iid)
            self.assertTrue(self.tree.history.is_old("item", iid), iid)
            prefix = iid.rsplit(".", 1)[0] + ".result_"
            for kind in ("elementary", "struct", "enum", "array"):
                it = self.tree.items[prefix + kind]
                self.assertEqual(it["kind"], "feature", prefix + kind)
                self.assertLessEqual(len(it["criterion_en"]), 200, prefix + kind)

    def test_answers_have_sources(self):
        # S75: any product may answer these items (a contributor's answer is merged automatically); what stays
        # true is that each answer cites a source of its file (before, the products without answers were pinned)
        from tests.test_d54_result_type import _assert_answers_have_sources
        _assert_answers_have_sources(self, NEW)


if __name__ == "__main__":
    unittest.main()
