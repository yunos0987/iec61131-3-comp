"""Owner answers carried out by packet D65.

- char_sets_rejected keeps its id, kind, basis, restriction, rows and section and asks the narrowing direction
  only: a wstring value to a string variable without a conversion function is rejected (wchar to char is its own
  item since packet D58). The
  widening direction is asked by two new feature items, string_to_wstring and char_to_wchar. None of the three
  names an edition.
- reference_rejected stays a restriction and, since D68, names no edition.
- var_output of a function asks the declaration and the assignment in the body; how the caller receives the value
  (=>) is the item pou.function_call.output_assign.
- unary minus asks signed integers only; reals are the new feature item minus_real (no row).
- The out-of-range and zero-divisor cells that had no item in the D59 table got behaviour items in the form of
  their neighbours (each listed with the item it mirrors and the item right before it). S74 made them, like their
  neighbours, yes/no items that assert the error (the tod / ltod difference with - stays a behaviour item).
- The ldate criterion counts from 1970-01-01 instead of reading as a lower bound.
"""

import re
import unittest

from tests import helpers
from tests.test_d53_general_wording import EN_PHRASES, JA_PHRASES
from tests.test_standard_errors import RUN_TIME_ERROR, TIME_LEAD
from tools.compat.validate import load_tree

TC = "expressions.type_conversion."
UPM = "operators.unary_plus_minus."
# S73: the integer overflow items moved from types.integer to the sections of their operators (rename-item)
AS = "operators.add_sub."
MD = "operators.mul_div_mod."
AE, AN = "stdfunc.arithmetic.extensible.", "stdfunc.arithmetic.non_extensible."
TS, TM = "stdfunc.time.sub.", "stdfunc.time.mul_div."

EDITION = re.compile(r"第 [34] 版|[34](rd|th) [Ee]d|edition")
TEXTS = ("title", "title_en", "criterion", "criterion_en")

# new feature items: the item right before it
NEW_FEATURES = {
    # S74: bool_to_bit_string was split into bool_to_byte and bool_to_word (split-item)
    TC + "implicit.string_to_wstring": TC + "implicit.bool_to_word",
    TC + "implicit.char_to_wchar": TC + "implicit.string_to_wstring",
    UPM + "minus_real": UPM + "minus",
}
# new behaviour items: (the item right before it, the item whose form it takes)
NEW_BEHAVIOURS = {
    AS + "unsigned_sub_overflow": (AS + "unsigned_add_overflow", AS + "unsigned_add_overflow"),
    MD + "unsigned_mul_overflow": (MD + "mul_overflow", AS + "unsigned_add_overflow"),       # S73: after mul_overflow
    AE + "add_unsigned_integer_overflow": (AE + "add_integer_overflow", AE + "add_integer_overflow"),
    AE + "mul_unsigned_integer_overflow": (AE + "mul_integer_overflow", AE + "mul_integer_overflow"),
    AN + "sub_unsigned_integer_overflow": (AN + "sub_integer_overflow", AN + "sub_integer_overflow"),
    AN + "div_integer_overflow": (AN + "div_integer_literal_zero", MD + "div_overflow"),
    TM + "div_ltime_number_zero_divisor": (TM + "mod_time_zero_divisor", TM + "div_time_number_zero_divisor"),
    TM + "div_ltime_time_zero_divisor": (TM + "div_ltime_number_zero_divisor", TM + "div_time_time_zero_divisor"),
    TM + "mod_ltime_zero_divisor": (TM + "div_ltime_time_zero_divisor", TM + "mod_time_zero_divisor"),
}
# the expression each overflow item asks about and its inputs (until S74 also the wrap result it named)
OVERFLOW = {
    AS + "unsigned_sub_overflow": ("usint", "a - b", "a = 0, b = 1"),
    MD + "unsigned_mul_overflow": ("usint", "a * b", "a = 100, b = 3"),
    AE + "add_unsigned_integer_overflow": ("usint", "add(a, b)", "a = 255, b = 1"),
    AE + "mul_unsigned_integer_overflow": ("usint", "mul(a, b)", "a = 100, b = 3"),
    AN + "sub_unsigned_integer_overflow": ("usint", "sub(a, b)", "a = 0, b = 1"),
    AN + "div_integer_overflow": ("sint", "div(a, b)", "a = -128, b = -1"),
}
# the function forms of the zero divisor items: the call and the literals
ZERO_DIVISOR = {
    TM + "div_ltime_number_zero_divisor": ("div_ltime(t, n)", "ltime#10s"),
    TM + "div_ltime_time_zero_divisor": ("div_ltime(t, u)", "ltime#0s"),
    TM + "mod_ltime_zero_divisor": ("mod_ltime(t, u)", "ltime#0s"),
}
WRAP_RANGE = {"usint": (0, 255), "sint": (-128, 127)}


class OwnerAnswersTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tree, findings = load_tree(helpers.REPO)
        assert findings == [], findings

    def item(self, iid):
        return self.tree.items[iid]

    def before(self, iid):
        order = self.tree.item_order
        return order[order.index(iid) - 1]

    def test_char_sets_rejected_asks_wstring_to_string(self):
        it = self.item(TC + "implicit.char_sets_rejected")
        self.assertEqual((it["kind"], it["basis"], it["restriction"], it["rows"], it["section"], it["page"]),
                         ("feature", "standard", True, [], "expressions.type_conversion", "index"))
        # wchar to char became its own item by packet D58 (wchar_to_char_rejected, tests/test_d58_*)
        self.assertTrue(it["criterion"].startswith("wstring 型の値を string 型の変数に"))
        self.assertIn("拒否される", it["criterion"])
        self.assertTrue(it["criterion_en"].startswith("Assigning a wstring value to a string variable"))
        self.assertIn("is rejected", it["criterion_en"])
        self.assertIn("wstring から string", it["title"])
        self.assertIn("from wstring to string", it["title_en"])
        for key in TEXTS:                                   # the widening direction is not asked here
            self.assertNotRegex(it[key], r"string (型の値を|から) wstring|string value to a wstring", key)

    def test_no_edition_words_in_the_character_set_items(self):
        for name in ("char_sets_rejected", "string_to_wstring", "char_to_wchar"):
            it = self.item(TC + "implicit." + name)
            for key in TEXTS:
                self.assertNotRegex(it[key], EDITION, (name, key))

    def test_new_feature_items(self):
        for iid, after in NEW_FEATURES.items():
            it = self.item(iid)
            section = iid.rsplit(".", 2)[0] if iid.startswith(TC) else iid.rsplit(".", 1)[0]
            self.assertEqual((it["kind"], it["basis"], it["section"], it["page"], it["group"], it["rows"]),
                             ("feature", "standard", section, "index", None, []), iid)
            for absent in ("choices", "conforming", "restriction"):
                self.assertNotIn(absent, it, iid)
            self.assertEqual(self.before(iid), after, iid)
            self.assertFalse(self.tree.history.is_old("item", iid), iid)
        s2w, c2w = self.item(TC + "implicit.string_to_wstring"), self.item(TC + "implicit.char_to_wchar")
        self.assertIn("string 型の値を wstring 型の変数に変換ファンクションなしで代入でき", s2w["criterion"])
        self.assertIn("A string value can be assigned to a wstring variable without a conversion function",
                      s2w["criterion_en"])
        self.assertIn("char 型の値を wchar 型の変数に変換ファンクションなしで代入でき", c2w["criterion"])
        self.assertIn("A char value can be assigned to a wchar variable without a conversion function",
                      c2w["criterion_en"])

    def test_reference_rejected_names_no_edition(self):
        it = self.item("variables.var_in_out.reference_rejected")
        self.assertIs(it.get("restriction"), True)
        self.assertTrue(it["criterion"].endswith("拒否される"))
        self.assertTrue(it["criterion_en"].endswith("is rejected"))
        for key in TEXTS:
            self.assertNotRegex(it[key], EDITION, key)
            self.assertNotRegex(it[key], r"3rd|4th|第 ?[34] ?版", key)

    def test_var_output_asks_the_declaration_only(self):
        it = self.item("pou.function_declaration.var_output")
        self.assertEqual(it["rows"], [{"row": "pou.function_declaration.var_output"}])
        for key in TEXTS:
            self.assertNotIn("=>", it[key], key)
        self.assertTrue(it["criterion"].endswith("（呼び出し側の受け取り方は別の項目）"))
        self.assertTrue(it["criterion_en"].endswith("(how the caller receives the value is a separate item)"))
        self.assertIn("本体でその変数に値を代入できる", it["criterion"])
        self.assertIn("assign a value to it in its body", it["criterion_en"])
        self.assertIn("pou.function_call.output_assign", self.tree.items)

    def test_minus_asks_signed_integers_and_minus_real_asks_reals(self):
        minus, real = self.item(UPM + "minus"), self.item(UPM + "minus_real")
        self.assertEqual(minus["rows"], [{"row": UPM + "minus"}])
        self.assertTrue(minus["criterion"].startswith("符号付き整数型の式に - を前置"))
        self.assertTrue(minus["criterion_en"].startswith("A leading - negates a signed integer expression: -(-3) gives 3"))
        for key in ("criterion", "criterion_en"):
            self.assertNotIn("1.5", minus[key], key)
            self.assertIn("-(1.5 + 2.5)", real[key], key)
            self.assertIn("-4.0", real[key], key)
        self.assertIn("（実数型・符号なし整数型・ビット列型・time・ltime は別の項目）", minus["criterion"])
        self.assertIn("(reals, unsigned integers, bit strings, time and ltime are separate items)",
                      minus["criterion_en"])
        self.assertTrue(real["criterion"].startswith("実数型の式に - を前置"))
        self.assertTrue(real["criterion_en"].startswith("A leading - negates a real expression"))

    def test_new_behaviour_items_follow_their_neighbours(self):
        self.assertEqual(len(NEW_FEATURES) + len(NEW_BEHAVIOURS), 12)       # S119: - 2 (ltod - ltod)
        for iid, (after, mirror) in NEW_BEHAVIOURS.items():
            it, model = self.item(iid), self.item(mirror)
            section = iid.rsplit(".", 1)[0]
            self.assertEqual(it["section"], section, iid)
            self.assertEqual(self.before(iid), after, iid)
            self.assertFalse(self.tree.history.is_old("item", iid), iid)
            self.assertTrue(all(len(seg) <= 32 for seg in iid.split(".")), iid)
            for key in ("kind", "basis", "rows"):
                self.assertEqual(it[key], model[key], (iid, key))
            self.assertEqual(it.get("choices"), model.get("choices"), iid)
            self.assertEqual(it["page"], "stdpou" if iid.startswith("stdfunc.") else "index", iid)
            self.assertEqual("group" in it, "group" in self.item(after), iid)     # as the items of its section
            self.assertEqual(sorted(it.get("choice_labels", {})), sorted(model.get("choice_labels", {})), iid)
            self.assertEqual(sorted(it.get("choice_labels_en", {})), sorted(model.get("choice_labels_en", {})), iid)
            for absent in ("conforming", "restriction"):
                self.assertNotIn(absent, it, iid)
            if it["kind"] == "feature":                 # S74: a yes/no item that asserts the error
                self.assertIn(RUN_TIME_ERROR, it["criterion"], iid)
            else:                                       # still a behaviour item: what IEC 61131-3 says
                self.assertIn("IEC 61131-3 では", it["criterion"], iid)
            self.assertIn("FB の入力", it["criterion"], iid)
            self.assertRegex(it["criterion_en"], r"FB inputs?\b|inputs?\b.* of an FB", iid)
            for key in ("criterion", "criterion_en"):
                self.assertLessEqual(len(it[key]), 200, (iid, key))
            for key in ("title", "title_en"):
                self.assertLessEqual(len(it[key]), 120, (iid, key))

    def test_overflow_items_name_one_example(self):
        """S74: the overflow items assert the error for one example (until S74 the choices wrap / saturate / error /
        other, with the wrap result of the example in the criterion and the labels)."""
        for iid, (typ, expr, inputs) in OVERFLOW.items():
            it = self.item(iid)
            self.assertEqual((it["kind"], it.get("choices")), ("feature", None), iid)
            a, b = (int(x.split(" = ")[1]) for x in inputs.split(", "))
            self.assertIn("%s の FB の入力 a、b に呼び出し側が %d と %d を渡" % (typ, a, b), it["criterion"], iid)
            self.assertIn("%s %s" % (expr, "を実行すると" if iid.startswith("stdfunc.") else "が"),
                          it["criterion"], iid)
            self.assertIn(RUN_TIME_ERROR, it["criterion"], iid)
            self.assertRegex(it["criterion_en"], r"^With %d and %d given by the caller to the %s (FB inputs a and b|"
                                                 r"inputs a and b of an FB), %s is an error"
                             % (a, b, typ, re.escape(expr)), iid)
            op = re.search(r"[-+*/]|add|sub|mul|div", expr).group(0)
            exact = {"-": a - b, "sub": a - b, "*": a * b, "mul": a * b, "add": a + b, "+": a + b,
                     "div": int(a / b)}[op]
            lo, hi = WRAP_RANGE[typ]
            self.assertFalse(lo <= exact <= hi, iid)                 # the example leaves the type

    def test_no_ltod_difference_is_out_of_range(self):
        # S119: a difference of two ltod values is less than a day, which ltime always holds: no such item
        for iid in (AS + "sub_ltod_ltod", TS + "sub_ltod_ltod"):
            self.item(iid)
            self.assertNotIn(iid + "_out_of_range", self.tree.items)

    def test_ltime_zero_divisor_items_take_the_time_form(self):
        for iid, (call, literal) in ZERO_DIVISOR.items():
            it = self.item(iid)
            # S74: yes/no items that assert the error (until S74 the choices error / zero / other)
            self.assertEqual((it["kind"], it.get("choices")), ("feature", None), iid)
            for key in TEXTS:
                self.assertIn(call, it[key], (iid, key))
                self.assertNotRegex(it[key], r"(?<![l\w])time#|\bt#", (iid, key))
            for key in ("criterion", "criterion_en"):
                self.assertIn(literal, it[key], (iid, key))
            self.assertIn("ltime の FB の入力", it["criterion"], iid)
            self.assertIn(RUN_TIME_ERROR, it["criterion"], iid)
            self.assertIn("is an error", it["criterion_en"], iid)

    def test_new_texts_use_no_phrasing_of_the_standard(self):
        for iid in list(NEW_FEATURES) + list(NEW_BEHAVIOURS) + [
                TC + "implicit.char_sets_rejected", "pou.function_declaration.var_output", UPM + "minus",
                "variables.var_in_out.reference_rejected", "types.date_and_time.ldate"]:
            it = self.item(iid)
            texts = [it[k] for k in TEXTS] + list(it.get("choice_labels", {}).values()) + list(
                it.get("choice_labels_en", {}).values())
            for s in texts:
                for p in JA_PHRASES:
                    self.assertNotIn(p, s, (iid, p))
                for p in EN_PHRASES:
                    self.assertNotIn(p, s.lower(), (iid, p))

    def test_ldate_counts_from_1970(self):
        it = self.item("types.date_and_time.ldate")
        self.assertNotIn("以降", it["criterion"])
        # S73: the initial value is asked by types.date_and_time.ldate_initial_value; the criterion ends here
        self.assertTrue(it["criterion"].endswith("1970-01-01 起点の日付を保持する"))
        self.assertIn("holds a date counted from 1970-01-01", it["criterion_en"])
        # no item text states 1970 as a lower bound of a long date and time type
        for iid, item in self.tree.items.items():
            for key in TEXTS:
                self.assertNotRegex(item.get(key, ""), r"1970-01-01 以降|\b(since|after) 1970", (iid, key))


if __name__ == "__main__":
    unittest.main()
