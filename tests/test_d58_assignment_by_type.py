"""Assignment per data-type category and implicit conversions (packet D58).

- The assignment items live in section statements.assignment; operators.assignment keeps only chained (a := b := 1).
  The items moved there by rename-item keep their rows and resolve from their old ids; three items that asked the
  same thing as another item were merged into it (rename-item --merge), and their old ids resolve to the kept item.
- statements.assignment asks one data-type category per item (numeric, bit string, bool, duration, date and time,
  string and character, enumerated), then structures, arrays, function_block instances and the restriction, then
  the behaviour items. type_mismatch is narrowed to a real value assigned to an integer variable (real_to_integer);
  fb_instance_semantics asks only what is copied when the assignment is accepted.
- expressions.type_conversion gets the implicit conversions real to lreal, a bit string to a wider one, tod to
  ltod, dt to ldt, date to ldate, char to string and wchar to wstring, and the restrictions real to integer, lreal
  to real and ltime to time. char_sets_rejected asks wstring to string only; wchar to char is its own item.
- S74 (s74-log-C2): real_to_integer was merged into expressions.type_conversion.implicit.real_to_integer_rejected
  and read_only_target_rejected into variables.constant.assignment_error (rename-item --merge; the old ids resolve
  to the kept items); bit_string_value was split into one item per type (byte, word, dword, lword).
"""

import os
import re
import unittest

from tests import helpers
from tests.test_d53_general_wording import EN_PHRASES, JA_PHRASES
from tests.test_rename_history_output import build
from tools.compat.validate import load_tree

SA = "statements.assignment."
TC = "expressions.type_conversion."
EDITION = re.compile(r"第 [34] 版|[34](rd|th) [Ee]d|edition")
TEXTS = ("title", "title_en", "criterion", "criterion_en")

# the design table: old id -> current id (moved by rename-item, or merged by rename-item --merge)
MOVED = {
    "operators.assignment.elementary": SA + "numeric_value",
    "operators.assignment.implicit_conversion": SA + "int_to_real",
    "operators.assignment.narrowing_diagnostic": SA + "narrowing_diagnostic",
    "operators.assignment.int_bit_same_width": SA + "int_bit_same_width",
    "operators.assignment.int_date_time": SA + "int_date_time",
    "operators.assignment.fb_instance_semantics": SA + "fb_instance_semantics",
    "statements.assignment.type_mismatch": SA + "real_to_integer",
}
MERGED = {
    "operators.assignment.multi_element_type_match": "types.struct.different_type_rejected",
    "types.struct.whole_assignment": SA + "struct_copy",
    "types.array.whole_assignment": SA + "array_copy",
}
# S74: items of the tables above merged later into another item (rename-item --merge): id -> kept item
MERGED_LATER = {
    SA + "real_to_integer": TC + "implicit.real_to_integer_rejected",
    SA + "read_only_target_rejected": "variables.constant.assignment_error",
    # S116: dint to int, the same question as the implicit conversion
    SA + "narrowing_diagnostic": TC + "implicit.narrowing_rejected",
}


def current(iid):
    return MERGED_LATER.get(iid, iid)
# S73: duration_value, date_time_value and string_value were narrowed to one type each (time, date, string) with
# the other types after them, and read_only_target_rejected to constant variables with the function input after it;
# S74: bit_string_value split per type, read_only_target_rejected and real_to_integer merged (MERGED_LATER)
SECTION_ORDER = [
    "numeric_value", "int_to_real", "bit_string_value_byte", "bit_string_value_word", "bit_string_value_dword",
    "bit_string_value_lword", "bool_value", "duration_value", "duration_value_ltime",
    "date_time_value", "tod_value", "dt_value", "ldate_value", "ltod_value", "ldt_value",
    "string_value", "wstring_value", "char_value", "wchar_value", "enum_value", "struct_copy", "array_copy",
    "fb_instance", "function_input_write_rejected",
    "int_bit_same_width", "int_date_time", "fb_instance_semantics",
]
# rows of the assignment items (the rows of the moved items stay; the new items have none)
ROWS = {
    "numeric_value": ["operators.assignment.elementary"],
    "int_to_real": ["operators.assignment.implicit_conversion"],
    "struct_copy": ["statements.assignment.user_type_values"],
    "array_copy": ["statements.assignment.user_type_values"],
    "fb_instance": ["statements.assignment.fb_instance"],
}
# new category items: the type names their criterion uses, and the type names of the other categories it must not
CATEGORY = {
    # S74: one type per item (until S74 bit_string_value: byte and word)
    "bit_string_value_byte": r"\bbyte\b",
    "bit_string_value_word": r"\bword\b",
    "bit_string_value_dword": r"\bdword\b",
    "bit_string_value_lword": r"\blword\b",
    "bool_value": r"\bbool\b",
    # S73: one type per item
    "duration_value": r"\btime\b",
    "duration_value_ltime": r"\bltime\b",
    "date_time_value": r"\bdate\b",
    "tod_value": r"\btod\b",
    "dt_value": r"\bdt\b",
    "ldate_value": r"\bldate\b",
    "ltod_value": r"\bltod\b",
    "ldt_value": r"\bldt\b",
    "string_value": r"\bstring\b",
    "wstring_value": r"\bwstring\b",
    "char_value": r"\bchar\b",
    "wchar_value": r"\bwchar\b",
    "enum_value": r"Color#",
}
OTHER_TYPES = (r"\b(int|lreal|real|word|byte|bool|time|ltime|date|tod|dt|ldate|ltod|ldt|string|wstring|char|wchar)\b"
               r"|Color#")
# the implicit conversion items in data order, after D65's char_to_wchar; True: restriction
IMPLICIT = [
    ("real_to_lreal", False), ("bit_string_widening", False), ("tod_to_ltod", False), ("dt_to_ldt", False),
    ("date_to_ldate", False), ("char_to_string", False), ("wchar_to_wstring", False),
    ("real_to_integer_rejected", True), ("lreal_to_real_rejected", True), ("ltime_to_time_rejected", True),
]
# (source type, target type) each implicit item names first in its criterion
PAIRS = {
    "real_to_lreal": ("real", "lreal"), "bit_string_widening": ("byte", "word"), "tod_to_ltod": ("tod", "ltod"),
    "dt_to_ldt": ("dt", "ldt"), "date_to_ldate": ("date", "ldate"), "char_to_string": ("char", "string"),
    "wchar_to_wstring": ("wchar", "wstring"), "real_to_integer_rejected": ("real", "int"),
    "lreal_to_real_rejected": ("lreal", "real"), "ltime_to_time_rejected": ("ltime", "time"),
    "wchar_to_char_rejected": ("wchar", "char"), "char_sets_rejected": ("wstring", "string"),
}


class AssignmentByTypeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tree, findings = load_tree(helpers.REPO)
        assert findings == [], findings

    def section(self, key):
        return [i for i in self.tree.item_order if self.tree.items[i]["section"] == key]

    def test_sections_and_order(self):
        self.assertEqual(self.section("operators.assignment"), ["operators.assignment.chained"])
        self.assertEqual(self.section("statements.assignment"), [SA + n for n in SECTION_ORDER])
        for iid in self.section("statements.assignment"):
            self.assertEqual(self.tree.items[iid]["page"], "index", iid)
        self.assertEqual(len(self.tree.items), 2160)  # S119: - 1 merged, - 2 deleted; S116: - 5 merged, - 3 deleted; S115: - 1; S110: + 20 items; S80: + 4 attribute items, - 2 merged; S76: + 2 character range items; S75: + 3 by the split of the method result type range, + 5 var_access items, + 1 access specifier before constant; S74: - 12 merged, + 31 split parts, + 15 new; S73c: + 4 default protected items, + 3 bcd input widths, + 3 by the split of the function result type range; S73b: + 5 split parts; + 2 result type ranges (D54), + 11 (D67), + 19 (S65), + 197 meaning items (S68), + 10 (S72), + 206 (S73)

    def test_old_ids_resolve_to_the_current_ones(self):
        for old, new in list(MOVED.items()) + list(MERGED.items()) + list(MERGED_LATER.items()):
            self.assertNotIn(old, self.tree.items, old)
            self.assertIn(current(new), self.tree.items, new)
            self.assertEqual(self.tree.history.resolve("item", old), ([current(new)], False), old)
        hist = helpers.load(os.path.join(helpers.REPO, "spec", "renames.json"))["renames"]
        recorded = {h["from"]: h["to"] for h in hist if h["kind"] == "item"}
        for old, new in list(MOVED.items()) + list(MERGED.items()) + list(MERGED_LATER.items()):
            self.assertEqual(recorded[old], [new], old)

    def test_renames_export_and_section_pages(self):
        tmp = helpers.new_tmp()
        try:
            out = os.path.join(tmp, "out")
            build(helpers.REPO, out)
            r = helpers.load(os.path.join(out, "v1", "renames.json"))
            for old, new in list(MOVED.items()) + list(MERGED.items()) + list(MERGED_LATER.items()):
                self.assertEqual(r["items"][old], [current(new)], old)
            self.assertEqual(r["section_pages"]["statements.assignment"], "index")
            self.assertEqual(r["section_pages"]["operators.assignment"], "index")
        finally:
            helpers.cleanup(tmp)

    def test_rows(self):
        for name in SECTION_ORDER:
            it = self.tree.items[SA + name]
            self.assertEqual([r["row"] for r in it["rows"]], ROWS.get(name, []), name)

    def test_category_items_ask_one_category(self):
        model = self.tree.items[SA + "numeric_value"]
        for name in ["numeric_value"] + list(CATEGORY):
            it = self.tree.items[SA + name]
            self.assertEqual((it["kind"], it["basis"], it["group"]), ("feature", "standard", None), name)
            for absent in ("choices", "conforming", "restriction"):
                self.assertNotIn(absent, it, name)
            if name.startswith("bit_string_value_"):
                # S74: the split parts name the variable (b, w, d, lw) instead of "the variable on the left"
                self.assertIn("と代入すると、その値がそのまま ", it["criterion"], name)
                self.assertRegex(it["criterion_en"], r"\bstores the value unchanged in \w+$", name)
            else:
                self.assertIn("右辺の値がそのまま左辺の変数に入る", it["criterion"], name)
                # S73: an item of one type has one example ("stores")
                self.assertRegex(it["criterion_en"], r"\bstores? the value unchanged in the variable on the left",
                                 name)
            self.assertTrue(it["title"].endswith("の値の代入"), name)
            self.assertRegex(it["title_en"], r"^Assignment of an? (\w+ )?value", name)
            self.assertFalse(self.tree.history.is_old("item", it["id"]), name)
        self.assertIn("（ほかの型のまとまりは別の項目）", model["criterion"])
        self.assertIn("(other type categories are separate items)", model["criterion_en"])
        for key in ("criterion", "criterion_en"):
            types = {m.group(0) for m in re.finditer(OTHER_TYPES, model[key])}
            self.assertEqual(types, {"int", "lreal"}, key)
        for name, own in CATEGORY.items():
            it = self.tree.items[SA + name]
            for key in ("criterion", "criterion_en"):
                text = it[key]
                self.assertRegex(text, own, (name, key))
                others = [m.group(0) for m in re.finditer(OTHER_TYPES, text) if not re.fullmatch(own, m.group(0))]
                self.assertEqual(others, [], (name, key))

    def test_behaviour_items(self):
        # S74: real_to_integer (the choices error / warning / auto_conversion until S74) asked the same as the
        # restriction of the same pair, and was merged into it
        self.assertNotIn(SA + "real_to_integer", self.tree.items)
        self.assertTrue(self.tree.items[TC + "implicit.real_to_integer_rejected"]["restriction"])
        fb = self.tree.items[SA + "fb_instance_semantics"]
        self.assertEqual(fb["choices"], ["copies_all", "copies_interface", "other"])
        self.assertEqual(sorted(fb["choice_labels"]), ["copies_all", "copies_interface"])
        self.assertEqual(sorted(fb["choice_labels_en"]), ["copies_all", "copies_interface"])
        for key in ("criterion", "criterion_en"):
            self.assertNotIn("refused:", fb[key].split("(")[0], key)
            self.assertIn("fb_instance", fb[key], key)
        self.assertTrue(fb["criterion"].endswith("（b := a を受け付けない製品は fb_instance に no と答え、この項目は空のままにする）"))
        self.assertTrue(fb["criterion_en"].endswith("(b := a refused: fb_instance no, this item empty)"))
        self.assertEqual(self.tree.items[SA + "fb_instance"]["kind"], "feature")

    def test_implicit_conversion_items(self):
        order = self.section("expressions.type_conversion")
        start = order.index(TC + "implicit.char_to_wchar") + 1
        self.assertEqual(order[start:start + len(IMPLICIT)], [TC + "implicit." + n for n, _ in IMPLICIT])
        self.assertEqual(order[order.index(TC + "implicit.char_sets_rejected") + 1],
                         TC + "implicit.wchar_to_char_rejected")
        for name, restriction in IMPLICIT + [("wchar_to_char_rejected", True), ("char_sets_rejected", True)]:
            it = self.tree.items[TC + "implicit." + name]
            self.assertEqual((it["kind"], it["basis"], it["section"], it["page"], it["rows"]),
                             ("feature", "standard", "expressions.type_conversion", "index", []), name)
            self.assertEqual(it.get("restriction", False), restriction, name)
            self.assertNotIn("choices", it, name)
            src, dst = PAIRS[name]
            self.assertTrue(it["criterion"].startswith("%s 型の値を %s 型の変数に変換ファンクションなしで代入" % (src, dst)),
                            name)
            self.assertRegex(it["criterion_en"], r"^(A|An|Assigning an?) %s value (can be assigned )?to an? %s variable"
                             % (src, dst), name)
            if restriction:
                self.assertIn("拒否される", it["criterion"], name)
                self.assertIn("is rejected", it["criterion_en"], name)
            else:
                self.assertIn("代入でき、", it["criterion"], name)
                self.assertIn("without a conversion function, and ", it["criterion_en"], name)
        self.assertIn(TC + "implicit.date_time_to_long", helpers_left_out())
        self.assertNotIn(TC + "implicit.date_time_to_long", self.tree.items)

    def test_one_question_for_the_character_sets(self):
        old = self.tree.items[TC + "implicit.char_sets_rejected"]
        new = self.tree.items[TC + "implicit.wchar_to_char_rejected"]
        for key in TEXTS:
            self.assertNotRegex(new[key], r"string", key)
        for key in ("title", "title_en"):
            self.assertNotRegex(old[key], r"\bw?char\b", key)
        self.assertNotIn("wchar", old["criterion"].split("（")[0])
        self.assertNotIn("wchar", old["criterion_en"].split("(")[0])
        self.assertTrue(old["criterion"].endswith("（wchar から char は別の項目）"))
        self.assertTrue(old["criterion_en"].endswith("(wchar to char is a separate item)"))

    def test_new_texts_are_general_and_short(self):
        ids = [SA + n for n in SECTION_ORDER] + [TC + "implicit." + n for n, _ in IMPLICIT] + [
            TC + "implicit.wchar_to_char_rejected", TC + "implicit.char_sets_rejected"]
        for iid in ids:
            it = self.tree.items[iid]
            texts = [it[k] for k in TEXTS if k in it] + list(it.get("choice_labels", {}).values()) + list(
                it.get("choice_labels_en", {}).values())
            for s in texts:
                self.assertNotRegex(s, EDITION, iid)
                for p in JA_PHRASES:
                    self.assertNotIn(p, s, (iid, p))
                for p in EN_PHRASES:
                    self.assertNotIn(p, s.lower(), (iid, p))
            for key in ("criterion", "criterion_en"):
                self.assertLessEqual(len(it.get(key, "")), 200, (iid, key))
            for key in ("title", "title_en"):
                self.assertLessEqual(len(it[key]), 120, (iid, key))

    def test_row_answers_stay(self):
        # S75: the places that the answers use stay (the rows of the row answers, and the area of chained, whose
        # answers are in support/<product>/operators.json); the answers themselves are not pinned, since a
        # contributor may change them
        for row in ("operators.assignment.elementary", "operators.assignment.implicit_conversion",
                    "statements.assignment.user_type_values"):
            self.assertIn(row, self.tree.rows, row)
        self.assertEqual(self.tree.item_area["operators.assignment.chained"], "operators")


def helpers_left_out():
    from tests.test_d20_should_items import LEFT_OUT
    return LEFT_OUT


if __name__ == "__main__":
    unittest.main()
