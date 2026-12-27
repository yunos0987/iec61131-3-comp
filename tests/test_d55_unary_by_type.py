"""Unary plus and minus by data type (packet D55).

The items `minus` and `plus` keep the table rows: `minus` asks about signed integers (reals are the feature item
`minus_real` since packet D65, without a row), `plus` about all
integers and reals (since S73 `plus` asks signed integers, and `plus_unsigned` and `plus_real` share its row). The other types a sign can be written on have behaviour items of their own, one operator on one
type each: unary minus on an unsigned integer (the result is outside the type), and unary minus
and plus on time, on ltime and on a bit string. These items refer to no row, so
they change no row state: a product that answered `minus` and `plus` keeps its rows.

S74: those items became yes/no items (s74-log-A): the unsigned one asserts the error (when compiling or at run
time), the others that the form is accepted and gives the named value.
"""

import unittest

from tests import helpers
from tests.test_item_marks import demo_product
from tests.test_p7a_page_changes import real_copy
from tools.compat import derive
from tools.compat.validate import load_tree

S = "operators.unary_plus_minus."
ROW_ITEMS = [S + "minus", S + "plus"]
# S73: plus was narrowed to signed integers; the unsigned and real parts follow it and refer to its row
PLUS_PARTS = [S + "plus", S + "plus_unsigned", S + "plus_real"]
NEW = {
    # id: (operator expression, type of the operand)
    S + "minus_unsigned": ("-a", "usint"),
    S + "minus_duration": ("-t", "time"),
    S + "plus_duration": ("+t", "time"),
    S + "minus_duration_ltime": ("-t", "ltime"),
    S + "plus_duration_ltime": ("+t", "ltime"),
    S + "minus_bit_string": ("-w", "word"),
    S + "plus_bit_string": ("+w", "word"),
}


class UnaryByTypeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tree, findings = load_tree(helpers.REPO)
        assert findings == [], findings

    def test_section_items(self):
        sec = [i for i, it in self.tree.items.items() if it["section"] == S[:-1]]
        # minus_real (D65) asks unary minus on reals, which minus asked before
        self.assertEqual(sec, [S + "minus", S + "minus_real"] + PLUS_PARTS + [S + "min_negation"] + list(NEW))
        for iid in NEW:
            self.assertFalse(self.tree.history.is_old("item", iid), iid)

    def test_row_items_name_their_types(self):
        minus, plus = (self.tree.items[i] for i in ROW_ITEMS)
        for iid in ROW_ITEMS:
            it = self.tree.items[iid]
            self.assertEqual((it["kind"], it["basis"], it["rows"]), ("feature", "standard", [{"row": iid}]), iid)
        self.assertTrue(minus["criterion"].startswith("符号付き整数型の式に - を前置"))
        self.assertIn("a signed integer expression", minus["criterion_en"])
        self.assertIn("（実数型・符号なし整数型・ビット列型・time・ltime は別の項目）", minus["criterion"])
        self.assertIn("(reals, unsigned integers, bit strings, time and ltime are separate items)",
                      minus["criterion_en"])
        self.assertTrue(plus["criterion"].startswith("符号付き整数型の式に + を前置"))
        self.assertIn("a signed integer expression", plus["criterion_en"])
        # S73: the unsigned and real forms of + are separate items too, as for -
        self.assertIn("（実数型・符号なし整数型・ビット列型・time・ltime は別の項目）", plus["criterion"])
        self.assertIn("(reals, unsigned integers, bit strings, time and ltime are separate items)", plus["criterion_en"])
        for iid, ja, en in ((S + "plus_unsigned", "符号なし整数型の式に + を前置", "an unsigned integer expression"),
                            (S + "plus_real", "実数型の式に + を前置", "a real expression")):
            it = self.tree.items[iid]
            self.assertEqual((it["kind"], it["basis"], it["rows"]), ("feature", "standard", [{"row": S + "plus"}]),
                             iid)
            self.assertTrue(it["criterion"].startswith(ja), iid)
            self.assertIn(en, it["criterion_en"], iid)
        # the rows are made from these items only
        refs = derive.row_references(self.tree)
        self.assertEqual(refs[S + "minus"], {None: [S + "minus"]})
        self.assertEqual(refs[S + "plus"], {None: PLUS_PARTS})

    def test_new_items_ask_one_operator_on_one_type(self):
        for iid, (expr, typ) in NEW.items():
            it = self.tree.items[iid]
            self.assertEqual((it["kind"], it["basis"], it["rows"], it["page"]),
                             ("feature", "implementer_specific", [], "index"), iid)
            for key in ("conforming", "restriction", "choices", "choice_labels", "choice_labels_en"):
                self.assertNotIn(key, it, (iid, key))
            op = expr[0]
            self.assertIn("（%s）" % expr, it["title"], iid)
            self.assertIn("(%s)" % expr, it["title_en"], iid)
            self.assertIn("単項%s" % ("マイナス" if op == "-" else "プラス"), it["title"], iid)
            self.assertIn("unary %s" % ("minus" if op == "-" else "plus"), it["title_en"].lower(), iid)
            for key in ("criterion", "criterion_en"):
                self.assertIn(typ, it[key], (iid, key))
                self.assertIn(expr, it[key], (iid, key))
                other_op = ("+" if op == "-" else "-") + expr[1:]
                self.assertNotIn(other_op, it[key], (iid, key))
                self.assertLessEqual(len(it[key]), 200, (iid, key))
            if iid == S + "minus_unsigned":
                continue
            self.assertIn("を書け", it["criterion"], iid)     # the form is accepted and gives the named value
            self.assertIn(" is accepted and ", it["criterion_en"], iid)

    def test_unsigned_item_fixes_the_types_and_asserts_the_error(self):
        it = self.tree.items[S + "minus_unsigned"]
        # S74: until S74 the choices rejected / wrap / signed_result / error / other; now the error is asserted
        # the result goes to a dint: no narrowing assignment can fail
        self.assertIn("usint の FB の入力 a に呼び出し側が 5 を渡したとき、dint の変数 r への r := -a; がエラーになる"
                      "（コンパイル時でも実行時でもよい）", it["criterion"])
        self.assertIn("With 5 given by the caller to the usint input a of an FB and a dint r, r := -a; is an error "
                      "(when compiling or at run time)", it["criterion_en"])
        self.assertTrue(it["title"].endswith("のエラー（-a）"))
        self.assertTrue(it["title_en"].startswith("Error "))

    def test_bit_string_item_is_not_the_literal_item(self):
        it = self.tree.items[S + "minus_bit_string"]
        lit = self.tree.items["types.bit_string.negative_literal_rejected"]
        self.assertIn("dwordv := -1;", lit["criterion"])
        self.assertIn("（dwordv := -1; のリテラルは別の項目）", it["criterion"])
        self.assertIn("dwordv := -1; is another item", it["criterion_en"])
        self.assertIn("r := -w;", it["criterion"])
        # S74: the item asserts the accepted form and its value (until S74 the choices accepted / rejected / other)
        self.assertIn("r := -w; を書け、r が 16#FFFF（2 の補数）になる", it["criterion"])
        self.assertIn("r := -w; is accepted and r becomes 16#FFFF (two's complement)", it["criterion_en"])

    def test_accept_items_name_the_value(self):
        """Each item asserts that the form is accepted and names the value it gives, in both languages (until S74
        the choice labels of accepted named the value)."""
        expect = {
            # id: (operand value, value of the result)
            S + "minus_duration": ("t#1s500ms", "t#-1s500ms"),
            S + "plus_duration": ("t#1s500ms", "t#1s500ms"),
            S + "minus_duration_ltime": ("lt#1s500ms", "lt#-1s500ms"),
            S + "plus_duration_ltime": ("lt#1s500ms", "lt#1s500ms"),
            S + "minus_bit_string": ("16#0001", "16#FFFF"),
            S + "plus_bit_string": ("16#0001", "16#0001"),
        }
        self.assertEqual(sorted(expect), sorted(set(NEW) - {S + "minus_unsigned"}))
        for iid, (operand, value) in expect.items():
            it = self.tree.items[iid]
            self.assertRegex(it["criterion"], r"が %s.*を書け、.*%s(（2 の補数）| )?になる" % (operand, value), iid)
            self.assertRegex(it["criterion_en"], r"= %s.* is accepted and .*%s" % (operand, value), iid)

    def test_new_items_change_no_row_state(self):
        """A product that answered minus and plus keeps both rows yes; the new items stay unknown."""
        copy = real_copy()
        try:
            demo_product(copy, "demo-unary", "operators",
                         {iid: {"status": "yes", "src": [{"ref": "s1"}]} for iid in ROW_ITEMS + PLUS_PARTS[1:]})
            tree, findings = load_tree(copy)
            self.assertEqual(findings, [])
            states = derive.effective_states(tree)["demo-unary"]["default"]
            for iid in ROW_ITEMS:
                self.assertEqual(states["rows"][iid].state, "yes", iid)
            for iid in NEW:
                self.assertEqual(states["items"][iid].state, "unknown", iid)
        finally:
            helpers.cleanup(copy)


if __name__ == "__main__":
    unittest.main()
