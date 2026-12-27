"""Data types allowed as the result type of a function and of a method (packet D54).

- pou.function_declaration.result_type_range (page index, last in its section; variables.return_value until S65) and oop.method.result_type_range
  (page oo, right after oop.method.result) ask whether a product allows only elementary types as the result type,
  or user-defined types too. IEC 61131-3 allows user-defined types there, so both items are behaviour items with
  basis standard and the conforming list elementary_and_user_defined; elementary_only and other get the mark of a
  non-conforming value. Their rows are empty.
- The two items are the only items added; variables.return_value.string and .struct are not items, since
  result_type_range already asks them (one question per item).
- docs/judging.md lists both items among the behaviour items with a conforming list, once in English and once in
  Japanese.
- S73c (owner): the function item is split (split-item) into four feature items by kind of type, the last four of
  pou.function_declaration: result_elementary, result_struct, result_enum, result_array. The split is recorded in
  the rename history, so the old id is old. The method item stays a behaviour item.
- S74: the method item became a yes/no feature item (basis standard kept) that asserts what the conforming choice
  said: elementary and user-defined types are allowed. No item has a conforming list any more, and docs/judging.md
  says so in both parts instead of listing the items.
- S75 (owner): the method item is split (split-item) the same way as the function item, into four feature items
  right after oop.method.result: result_elementary, result_struct, result_enum, result_array. No
  .result_type_range item is left.
"""

import os
import re
import unittest

from tests import helpers
from tests.test_d53_general_wording import EN_PHRASES, JA_PHRASES
from tools.compat.validate import load_tree

# FUNC moved from variables.return_value to the end of pou.function_declaration in S65 (rename-item --section)
FUNC = "pou.function_declaration.result_type_range"
METH = "oop.method.result_type_range"
# S73c: the parts of FUNC, one feature item per kind of type; S75: the parts of METH, the same kinds
KINDS = ("elementary", "struct", "enum", "array")
FUNC_PARTS = ["pou.function_declaration.result_" + k for k in KINDS]
METH_PARTS = ["oop.method.result_" + k for k in KINDS]
NEW = {i: ("oo", "oop.method") for i in METH_PARTS}
EDITION = re.compile(r"第 [34] 版|[34](rd|th) [Ee]d|edition")
TEXTS = ("title", "title_en", "criterion", "criterion_en")


def _read(rel):
    with open(os.path.join(helpers.REPO, rel), encoding="utf-8") as f:
        return f.read()


def _assert_answers_have_sources(test, item_ids):
    """Every statement of the items item_ids in support/<product>/<area>.json of the repository (each entry of a
    list too) cites at least one source, and each cited key is in the sources of its file; an unanswered
    placeholder of compat.py template (validate.is_placeholder) is no statement. It holds whatever product
    answers the items."""
    from tools.compat.validate import is_placeholder
    sdir = os.path.join(helpers.REPO, "support")
    for pid in sorted(os.listdir(sdir)):
        pdir = os.path.join(sdir, pid)
        if not os.path.isdir(pdir):
            continue
        for name in sorted(os.listdir(pdir)):
            if not name.endswith(".json") or name == "_rows.json":
                continue
            doc = helpers.load(os.path.join(pdir, name))
            for iid in item_ids:
                st = doc.get("statements", {}).get(iid)
                if st is None or is_placeholder(st):
                    continue
                for entry in ([st] if isinstance(st, dict) else st):
                    refs = [s["ref"] for s in entry.get("src", [])]
                    test.assertTrue(refs, (pid, name, iid))
                    for ref in refs:
                        test.assertIn(ref, doc.get("sources", {}), (pid, name, iid))


class ResultTypeRangeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tree, findings = load_tree(helpers.REPO)
        assert findings == [], findings

    def section(self, key):
        return [i for i in self.tree.item_order if self.tree.items[i]["section"] == key]

    def test_two_new_items_and_no_others(self):
        self.assertEqual(sorted(i for i in self.tree.items if i.endswith(".result_type_range")), [])
        self.assertEqual(len(self.tree.items), 2160)  # S119: - 1 merged, - 2 deleted; S116: - 5 merged, - 3 deleted; S115: - 1; S110: + 20 items; S80: + 4 attribute items, - 2 merged; S76: + 2 character range items; S75: + 3 by the split of the method result type range, + 5 var_access items, + 1 access specifier before constant; S74: - 12 merged, + 31 split parts, + 15 new; S73c: + 4 default protected items, + 3 bcd input widths, + 3 by the split of the function result type range; S73b: + 5 split parts; + 11 (D67), - 2 + 21 (S65), + 197 meaning items (S68), + 10 (S72), + 206 (S73: 25 initial value items, 179 split parts, + 4 - 2 by split-item)
        for iid in ("variables.return_value.string", "variables.return_value.struct"):
            self.assertNotIn(iid, self.tree.items, iid)
        for iid in NEW:
            self.assertFalse(self.tree.history.is_old("item", iid), iid)
        for iid in (FUNC, METH):
            self.assertNotIn(iid, self.tree.items)
            self.assertTrue(self.tree.history.is_old("item", iid))

    def test_function_parts(self):
        kinds = {"elementary": ("基本データ型", "elementary type"), "struct": ("構造体型", "structure type"),
                 "enum": ("列挙型", "enumerated type"), "array": ("配列型", "array type")}
        for iid in FUNC_PARTS:
            it = self.tree.items[iid]
            self.assertEqual((it["kind"], it["basis"], it["page"], it["section"], it["group"], it["rows"]),
                             ("feature", "standard", "index", "pou.function_declaration", None, []), iid)
            for key in ("choices", "choice_labels", "choice_labels_en", "conforming", "restriction"):
                self.assertNotIn(key, it, (iid, key))
            ja, en = kinds[iid.rsplit("_", 1)[1]]
            self.assertIn(ja, it["title"], iid)
            self.assertIn(en, it["title_en"], iid)
            for key in ("criterion", "criterion_en"):
                self.assertLessEqual(len(it[key]), 200, (iid, key))
                self.assertNotRegex(it[key], EDITION, iid)

    def test_places(self):
        self.assertEqual(self.section("variables.return_value"), [
            "variables.return_value.function_name_variable", "variables.return_value.in_function_without_result"])
        self.assertEqual(self.section("pou.function_declaration")[-4:], FUNC_PARTS)
        order = self.section("oop.method")
        start = order.index("oop.method.result") + 1
        self.assertEqual(order[start:start + 4], METH_PARTS)

    def test_form(self):
        kinds = {"elementary": ("基本データ型", "elementary type"), "struct": ("構造体型", "structure type"),
                 "enum": ("列挙型", "enumerated type"), "array": ("配列型", "array type")}
        for iid, (page, section) in NEW.items():
            it = self.tree.items[iid]
            # S75: one yes/no item per kind of type, like the function parts (S74: one yes/no item for all kinds)
            self.assertEqual((it["kind"], it["basis"], it["page"], it["section"], it["group"], it["rows"]),
                             ("feature", "standard", page, section, None, []), iid)
            for key in ("choices", "choice_labels", "choice_labels_en", "conforming", "restriction"):
                self.assertNotIn(key, it, (iid, key))
            ja, en = kinds[iid.rsplit("_", 1)[1]]
            self.assertIn(ja, it["title"], iid)
            self.assertIn(en, it["title_en"], iid)
            self.assertIn("inst.m()", it["criterion"], iid)
            self.assertIn("inst.m()", it["criterion_en"], iid)
            for key in ("criterion", "criterion_en"):
                self.assertLessEqual(len(it[key]), 200, (iid, key))
            for key in ("title", "title_en"):
                self.assertLessEqual(len(it[key]), 120, (iid, key))
            texts = [it[k] for k in TEXTS]
            for s in texts:
                self.assertNotRegex(s, EDITION, iid)
                for p in JA_PHRASES:
                    self.assertNotIn(p, s, (iid, p))
                for p in EN_PHRASES:
                    self.assertNotIn(p, s.lower(), (iid, p))

    def test_answers_have_sources(self):
        # S75: any product may answer these items (a contributor's answer is merged automatically); what stays
        # true is that each answer cites a source of its file (before, the products without answers were pinned)
        _assert_answers_have_sources(self, NEW)

    def test_judging_says_no_item_has_a_conforming_list(self):
        en, ja = _read("docs/judging.md").split("## 日本語", 1)
        # S65: config.task.deadline_overrun and pou.function_block_call.in_out_omitted lost their conforming lists
        # S73c: the function item became four feature items; S74: the other nine became yes/no items, so the
        # lists of items with a conforming list are gone and both parts say that no item has one
        conforming = sorted(i for i, it in self.tree.items.items() if "conforming" in it)
        self.assertEqual(conforming, [])
        for text in ("Three more:", "Four more:", "Conforming: the first two"):
            self.assertNotIn(text, en)
        for text in ("ほかに 3 つある。", "ほかに 4 つある。", "規格に合うのは前の 2 つ"):
            self.assertNotIn(text, ja)
        self.assertIn("No item has\nsuch a list at present.", en)
        self.assertIn("いまこの一覧を持つ項目はない。", ja)
        for iid in [METH] + list(NEW):               # the method items are not named as conforming items
            self.assertNotIn("`%s`" % iid, en, iid)
            self.assertNotIn("`%s`" % iid, ja, iid)


if __name__ == "__main__":
    unittest.main()
