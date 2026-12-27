"""The char and wchar items have a section of their own, types.character (packet D69).

They used to sit in types.elementary, the heading that lists all elementary types, while every other type had its own
section. The row ids (spec/rows.json) keep their names; only item ids and the section changed.

- types.character holds the nine items, in this order, right before the types.string items (since S73 with four
  later items among them);
- types.elementary has no items and is listed in spec/headings-without-items.json;
- each old id resolves to its new id through spec/renames.json, and char_repertoire (split earlier) still ends at the
  two range items;
- the rows of the seven feature items are the rows they had before.
"""

import json
import os
import unittest

from tests import helpers
from tools.compat.validate import load_tree

# name -> row (None: behaviour item without a row)
ITEMS = {
    "char": "types.elementary.char",
    "wchar": "types.elementary.wchar",
    "char_literal": "types.elementary.char_literal",
    "wchar_literal": "types.elementary.wchar_literal",
    "char_literal_typed": "types.elementary.char_literal_typed",
    "wchar_literal_typed": "types.elementary.wchar_literal_typed",
    "wchar_literal_typed_single": "types.elementary.wchar_literal_typed_single",
    "char_characters": None,
    "wchar_characters": None,
}
# S73: four later items of the section (no old id) -> row; the section holds them in this order with the nine
S73_ITEMS = {
    "char_initial_value": None,
    "wchar_initial_value": None,
    "char_literal_to_string": "types.elementary.char_literal",
    "wchar_literal_to_wstring": "types.elementary.wchar_literal",
}
SECTION_ORDER = ["char", "wchar", "char_initial_value", "wchar_initial_value", "char_literal",
                 "char_literal_to_string", "wchar_literal", "wchar_literal_to_wstring", "char_literal_typed",
                 "wchar_literal_typed", "wchar_literal_typed_single", "char_characters", "wchar_characters"]


def load(*rel):
    with open(os.path.join(helpers.REPO, *rel), encoding="utf-8") as f:
        return json.load(f)


class CharacterSectionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tree, cls.findings = load_tree(helpers.REPO)
        cls.items = load("items", "types.json")["items"]

    def test_tree_loads_without_findings(self):
        self.assertEqual(self.findings, [])

    def test_section_holds_the_nine_items_before_string(self):
        ids = [i["id"] for i in self.items]
        # S73: the nine items keep their order, with the four S73 items among them (SECTION_ORDER)
        self.assertEqual(sorted(SECTION_ORDER), sorted(list(ITEMS) + list(S73_ITEMS)))
        self.assertEqual([n for n in SECTION_ORDER if n in ITEMS], list(ITEMS))
        new = ["types.character." + n for n in SECTION_ORDER]
        self.assertEqual([i["id"] for i in self.items if i["section"] == "types.character"], new)
        at = ids.index(new[0])
        self.assertEqual(ids[at:at + len(new)], new)
        self.assertEqual(self.items[at - 1]["section"], "types.date_and_time")
        self.assertEqual(self.items[at + len(new)]["section"], "types.string")

    def test_elementary_is_a_heading_without_items(self):
        self.assertEqual([i for i, v in self.tree.items.items() if v["section"] == "types.elementary"], [])
        keys = [h["key"] for h in load("spec", "headings-without-items.json")["headings"]]
        self.assertEqual(keys.count("types.elementary"), 1)

    def test_old_ids_lead_to_the_new_ids(self):
        step = {r["from"]: r["to"] for r in load("spec", "renames.json")["renames"] if r["kind"] == "item"}
        for name in ITEMS:
            self.assertEqual(step["types.elementary." + name], ["types.character." + name])
        self.assertEqual([step[i] for i in step["types.elementary.char_repertoire"]],
                         [["types.character.char_characters"], ["types.character.wchar_characters"]])

    def test_rows_unchanged(self):
        # S110: the literal of one space is a row of its own
        space = {"char_literal_to_string": ["literals.single_quoted_one_space"],
                 "wchar_literal_to_wstring": ["literals.double_quoted_one_space"]}
        for name, row in list(ITEMS.items()) + list(S73_ITEMS.items()):
            rows = self.tree.items["types.character." + name]["rows"]
            self.assertEqual([r["row"] for r in rows], ([row] if row else []) + space.get(name, []), name)


if __name__ == "__main__":
    unittest.main()
