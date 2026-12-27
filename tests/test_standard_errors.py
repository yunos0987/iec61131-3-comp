"""Items that follow what the standard says about errors, default initial values, final and named values.

- arithmetic errors (division by zero, a result outside the range of the type): since S74 yes/no feature items that
  assert the error ("... is an error"); they keep the basis implementer_specific, refer to no row and have no
  choices and no conforming list; each criterion asks about a value the compiler cannot see (an FB input set by the
  caller). Items that asked about several operations were split, one operation in one form; the old ids resolve.
  A divisor that is the integer literal 0 has its own items (an error when compiling or at run time). The "any
  function" item on real overflow was replaced by items for exp and real div (and the operator /).
- time and date arithmetic outside the range: one error item per operation and form (operator and function).
- choices: no real item has undefined; other, where present, is the last choice.
- the default initial value of tod is defined by the standard (a feature on row types.date_and_time.time_of_day_tod); date and dt stay
  implementer specific.
- final: one item for "can be written" (keeps the table row) and one restriction item for "a violation is rejected"
  (no row), for classes and for function blocks; the old class ids kept their meaning (renamed to the rejection).
- named values: the items follow the page (the standard form, then the Jiecc forms).
"""

import os
import re
import unittest

from tests import helpers
from tests.test_item_marks import demo_product
from tests.test_p7a_page_changes import real_copy
from tests.test_rename_history_output import build
from tools.compat import derive, history
from tools.compat.validate import load_tree

ARITH = "stdfunc.arithmetic."
# old id -> the ids it was split into or renamed to (spec/renames.json)
SPLITS = {
    "types.integer.overflow": ["types.integer.add_overflow", "types.integer.sub_overflow",
                               "types.integer.mul_overflow", "types.integer.div_overflow"],
    "stdfunc.time.mul_div.zero_divisor": ["stdfunc.time.mul_div.div_time_number_zero_divisor",
                                          "stdfunc.time.mul_div.div_time_time_zero_divisor",
                                          "stdfunc.time.mul_div.mod_time_zero_divisor"],
    "types.real.division_by_zero": ["types.real.nonzero_by_zero", "types.real.zero_by_zero"],
    ARITH + "non_extensible.div_real_by_zero": [ARITH + "non_extensible.div_real_nonzero_by_zero",
                                                ARITH + "non_extensible.div_real_zero_by_zero"],
    # date_dt_initial_value was split later into one item for date and one for dt (the chain is followed)
    "types.date_and_time.short_types_initial_value": ["types.date_and_time.date_initial_value",
                                                      "types.date_and_time.dt_initial_value",
                                                      "types.date_and_time.tod_initial_value"],
    # "any function" replaced by the functions without an item of their own (split, then each copy renamed into
    # its section: the chain is followed)
    "stdfunc.numeric.common.real_overflow": ["stdfunc.exp.overflow", ARITH + "non_extensible.div_real_overflow"],
}
# the intermediate ids of that split (in the same section as real_overflow) and where they were renamed to
INTERMEDIATE = {
    "stdfunc.numeric.common.exp_overflow": "stdfunc.exp.overflow",
    "stdfunc.numeric.common.div_real_overflow": ARITH + "non_extensible.div_real_overflow",
}
RENAMES = {
    "oop.method.final_method": "oop.method.final_method_override_rejected",
    "oop.method.final_class": "oop.method.final_class_extends_rejected",
    "types.named_value.type_name_to_int": "types.named_value.type_name_to_dint",
}
# the behaviour items on division by zero and on results outside the range (all keep implementer_specific)
ERROR_ITEMS = sorted(
    SPLITS["types.integer.overflow"] + SPLITS["stdfunc.time.mul_div.zero_divisor"]
    + SPLITS["types.real.division_by_zero"] + SPLITS[ARITH + "non_extensible.div_real_by_zero"] + [
        "operators.unary_plus_minus.min_negation", "operators.unary_plus_minus.minus_unsigned",
        "operators.mul_div_mod.integer_division_by_zero",
        "operators.mul_div_mod.modulo_by_zero", ARITH + "non_extensible.div_integer_by_zero",
        ARITH + "non_extensible.mod_by_zero", ARITH + "extensible.add_integer_overflow",
        ARITH + "extensible.mul_integer_overflow", ARITH + "non_extensible.sub_integer_overflow",
        "stdfunc.abs.most_negative_integer", ARITH + "extensible.add_real_overflow",
        ARITH + "extensible.mul_real_overflow", ARITH + "non_extensible.sub_real_overflow",
        ARITH + "non_extensible.expt_overflow", "types.real.add_overflow", "types.real.sub_overflow",
        "types.real.mul_overflow", "types.real.expt_overflow", "types.real.div_overflow"]
    + SPLITS["stdfunc.numeric.common.real_overflow"])
# The real / lreal items above were split once more, one item per data type (docs/judging.md, behaviour items: one
# operation in one form on one data type). The lists above name the items before that split; they are expanded here
# to the current ids, in the order of the split (real first), as spec/renames.json resolves them.
PER_TYPE = {old: [new + "_real", new + "_lreal"] for old, new in {
    "types.real.nonzero_by_zero": "types.real.nonzero_by_zero",
    "types.real.zero_by_zero": "types.real.zero_by_zero",
    "types.real.add_overflow": "types.real.add_overflow",
    "types.real.sub_overflow": "types.real.sub_overflow",
    "types.real.mul_overflow": "types.real.mul_overflow",
    "types.real.div_overflow": "types.real.div_overflow",
    "types.real.expt_overflow": "types.real.expt_overflow",
    "stdfunc.exp.overflow": "stdfunc.exp.overflow",
    ARITH + "extensible.add_real_overflow": ARITH + "extensible.add_overflow",
    ARITH + "extensible.mul_real_overflow": ARITH + "extensible.mul_overflow",
    ARITH + "non_extensible.sub_real_overflow": ARITH + "non_extensible.sub_overflow",
    ARITH + "non_extensible.div_real_nonzero_by_zero": ARITH + "non_extensible.div_nonzero_by_zero",
    ARITH + "non_extensible.div_real_zero_by_zero": ARITH + "non_extensible.div_zero_by_zero",
    ARITH + "non_extensible.div_real_overflow": ARITH + "non_extensible.div_overflow",
    ARITH + "non_extensible.expt_overflow": ARITH + "non_extensible.expt_overflow"}.items()}


def _per_type(ids):
    return [n for i in ids for n in PER_TYPE.get(i, [i])]


# S73: the integer and real overflow and division items moved from types.integer / types.real to the sections of
# their operators (rename-item, the same names); the ids above are mapped to the current ones here
S73_MOVED = {"types.integer." + n: "operators.add_sub." + n for n in ("add_overflow", "sub_overflow")}
S73_MOVED.update({"types.integer." + n: "operators.mul_div_mod." + n for n in ("mul_overflow", "div_overflow")})
for _t in ("real", "lreal"):
    S73_MOVED.update({"types.real.%s_%s" % (n, _t): "operators.add_sub.%s_%s" % (n, _t)
                      for n in ("add_overflow", "sub_overflow")})
    S73_MOVED.update({"types.real.%s_%s" % (n, _t): "operators.mul_div_mod.%s_%s" % (n, _t)
                      for n in ("mul_overflow", "div_overflow", "nonzero_by_zero", "zero_by_zero")})
    S73_MOVED["types.real.expt_overflow_" + _t] = "operators.expt.expt_overflow_" + _t


def _current(ids):
    return [S73_MOVED.get(n, n) for n in _per_type(ids)]


SPLITS = {old: _current(news) for old, news in SPLITS.items()}
INTERMEDIATE = {old: _current([new]) for old, new in INTERMEDIATE.items()}      # old id -> current ids
ERROR_ITEMS = sorted(_current(ERROR_ITEMS))
# division by the integer literal 0: operator form -> function form; the item asks where the product reports it
LITERAL_ZERO = {
    "operators.mul_div_mod.integer_division_literal_zero": ARITH + "non_extensible.div_integer_literal_zero",
    "operators.mul_div_mod.modulo_literal_zero": ARITH + "non_extensible.mod_literal_zero",
}
# new time and date items: operator form -> function form (the same kind and example)
TIME_PAIRS = {
    "operators.add_sub.add_duration_out_of_range": "stdfunc.time.add.add_time_out_of_range",
    "operators.add_sub.add_tod_time_out_of_range": "stdfunc.time.add.add_tod_time_out_of_range",
    "operators.add_sub.sub_tod_time_out_of_range": "stdfunc.time.sub.sub_tod_time_out_of_range",
    "operators.add_sub.sub_date_date_out_of_range": "stdfunc.time.sub.sub_date_date_out_of_range",
    "operators.add_sub.sub_dt_dt_out_of_range": "stdfunc.time.sub.sub_dt_dt_out_of_range",
    "operators.mul_div_mod.multiply_duration_out_of_range": "stdfunc.time.mul_div.mul_time_out_of_range",
    # the rest: the time set (dt + time, dt - time, time - time, time / number, tod - tod) and the ltime set
    "operators.add_sub.add_dt_time_out_of_range": "stdfunc.time.add.add_dt_time_out_of_range",
    "operators.add_sub.sub_dt_time_out_of_range": "stdfunc.time.sub.sub_dt_time_out_of_range",
    "operators.add_sub.sub_duration_out_of_range": "stdfunc.time.sub.sub_time_out_of_range",
    "operators.mul_div_mod.div_duration_number_out_of_range": "stdfunc.time.mul_div.div_time_out_of_range",
    "operators.add_sub.sub_tod_tod_out_of_range": "stdfunc.time.sub.sub_tod_tod_out_of_range",
    "operators.add_sub.add_duration_ltime_out_of_range": "stdfunc.time.add.add_ltime_out_of_range",
    "operators.add_sub.add_ltod_ltime_out_of_range": "stdfunc.time.add.add_ltod_ltime_out_of_range",
    "operators.add_sub.add_ldt_ltime_out_of_range": "stdfunc.time.add.add_ldt_ltime_out_of_range",
    "operators.add_sub.sub_duration_ltime_out_of_range": "stdfunc.time.sub.sub_ltime_out_of_range",
    "operators.add_sub.sub_ldate_ldate_out_of_range": "stdfunc.time.sub.sub_ldate_ldate_out_of_range",
    "operators.add_sub.sub_ltod_ltime_out_of_range": "stdfunc.time.sub.sub_ltod_ltime_out_of_range",
    "operators.add_sub.sub_ldt_ltime_out_of_range": "stdfunc.time.sub.sub_ldt_ltime_out_of_range",
    "operators.add_sub.sub_ldt_ldt_out_of_range": "stdfunc.time.sub.sub_ldt_ldt_out_of_range",
    "operators.mul_div_mod.mul_duration_ltime_out_of_range": "stdfunc.time.mul_div.mul_ltime_out_of_range",
    "operators.mul_div_mod.div_duration_ltime_out_of_range": "stdfunc.time.mul_div.div_ltime_out_of_range",
}
# the first sentences of the time and date items that are still behaviour items (the tod differences, whose
# value is inside the range where time is signed): the result is outside the type's range, whose bounds differ
# between products; IEC 61131-3 counts it as an error, and whether and how it is detected differs between products
TIME_LEAD = "結果が型の範囲（製品ごとに違う）を超える。IEC 61131-3 ではエラーで、検出するか、どう動くかも製品ごとに違う。"
# the tod differences of TIME_PAIRS, kept as behaviour items in both forms (S74)
SIGNED_DIFFERENCES = {
    "operators.add_sub.sub_tod_tod_out_of_range", "stdfunc.time.sub.sub_tod_tod_out_of_range",
}
# the outcome every run-time error item asserts (S74): an error in one of the forms a product may report it
RUN_TIME_ERROR = "エラー（実行の停止、eno が false、エラーのフラグなど）になる"
RUN_TIME_ERROR_EN = "is an error (execution stops, eno is false, an error flag, and the like)"
# the outcome of the items where the error may come when compiling as well (the literal 0, unary minus on unsigned)
ANY_TIME_ERROR = "コンパイル時でも実行時でもよい"
ANY_TIME_ERROR_EN = r"\((when compiling|at compile time) or at run time\)"
# typed literals of an example (t#2h, ltod#23:00:00, ...); lt# and ltime# are the same prefix
LITERAL_RE = r"\b[a-z]+#[0-9a-z:.\-]+"


def _example(text):
    """The typed literals and the other numbers of a criterion."""
    lits = sorted(m.replace("ltime#", "lt#") for m in re.findall(LITERAL_RE, text))
    rest = re.sub(LITERAL_RE, " ", text)
    return lits, set(re.findall(r"\d+(?:\.\d+)?", rest))


# feature item of the same operation (an out-of-range item exists only where its feature item does: same section,
# id = feature id + _out_of_range, with multiply -> mul, divide -> div and then no _number where 32 characters
# are exceeded)
SHORTENED = {
    "operators.mul_div_mod.div_duration_number_out_of_range": "operators.mul_div_mod.divide_duration_number",
    "operators.mul_div_mod.mul_duration_ltime_out_of_range": "operators.mul_div_mod.multiply_duration_ltime",
    "operators.mul_div_mod.div_duration_ltime_out_of_range": "operators.mul_div_mod.divide_duration_number_ltime",
}
# final: construct (row) -> enforcement (restriction, no row)
FINAL = {
    "oop.method.final_class_declaration": ("oop.method.final_class_declaration", "oop.method.final_class_extends_rejected"),
    "oop.method.final_method_declaration": ("oop.method.final_method_declaration", "oop.method.final_method_override_rejected"),
    # the function block items moved to oop.method in S65 (their rows keep the old names)
    "oop.method.final_fb_declaration": ("oop.function_block.final_declaration", "oop.method.final_fb_extends_rejected"),
    "oop.method.final_method_declaration_fb": ("oop.function_block.final_method_declaration", "oop.method.final_override_rejected_fb"),
}


class HistoryTest(unittest.TestCase):
    def test_old_ids_resolve(self):
        tree, findings = load_tree(helpers.REPO)
        self.assertEqual(findings, [])
        for old, news in SPLITS.items():
            self.assertNotIn(old, tree.items)
            self.assertEqual(tree.history.resolve("item", old), (news, False), old)
            self.assertTrue(all(n in tree.items for n in news), old)
        for old, new in RENAMES.items():
            self.assertNotIn(old, tree.items)
            self.assertEqual(tree.old_ids[old], new)
        for old, news in INTERMEDIATE.items():
            self.assertNotIn(old, tree.items)
            self.assertEqual(tree.history.resolve("item", old), (news, False), old)
        # the successors of real_overflow sit in their own sections and, like the other real overflow items, assert
        # the error (S74: yes/no items in place of the choices infinity / runtime_error / other)
        succ = SPLITS["stdfunc.numeric.common.real_overflow"]
        self.assertEqual([tree.items[i]["section"] for i in succ],
                         ["stdfunc.exp", "stdfunc.exp", ARITH + "non_extensible", ARITH + "non_extensible"])
        for iid in succ:
            self.assertEqual((tree.items[iid]["kind"], tree.items[iid].get("choices")), ("feature", None), iid)
            self.assertIn(RUN_TIME_ERROR, tree.items[iid]["criterion"], iid)
        out = os.path.join(helpers.new_tmp(), "out")
        build(helpers.REPO, out)
        renames = helpers.load(os.path.join(out, "v1", "renames.json"))["items"]
        for old, news in SPLITS.items():
            self.assertEqual(renames[old], news)
        for old, new in RENAMES.items():
            self.assertEqual(renames[old], [new])
        for old, news in INTERMEDIATE.items():
            self.assertEqual(renames[old], news)

    def test_statements_on_old_ids_are_refused_with_the_current_ids(self):
        copy = real_copy()
        try:
            demo_product(copy, "demo-old", "types", {
                "types.integer.overflow": {"value": "wrap", "src": [{"ref": "s1"}]},
                "types.date_and_time.short_types_initial_value": {"value": "d#1970-01-01", "src": [{"ref": "s1"}]}})
            demo_product(copy, "demo-fin", "oop", {
                "oop.method.final_class": {"status": "yes", "src": [{"ref": "s1"}]}})
            got = sorted((f.pointer, f.code, f.hint) for f in load_tree(copy)[1])
            self.assertEqual(got, [
                ("/statements/oop.method.final_class", "ref-renamed-item", "oop.method.final_class_extends_rejected"),
                ("/statements/types.date_and_time.short_types_initial_value", "ref-split-item",
                 ",".join(SPLITS["types.date_and_time.short_types_initial_value"])),
                ("/statements/types.integer.overflow", "ref-split-item", ",".join(SPLITS["types.integer.overflow"]))])
            # the Issue route: a renamed final id goes to the rejection item (the meaning it had); a split is held
            values, rewritten, held = history.resolve_form_values(
                copy, "support", {"item": "oop.method.final_method", "status": "yes"})
            self.assertEqual((values["item"], held), ("oop.method.final_method_override_rejected", []))
            values, rewritten, held = history.resolve_form_values(
                copy, "support", {"item": "types.integer.overflow", "value": "wrap"})
            self.assertEqual((rewritten, held), ([], [("item", SPLITS["types.integer.overflow"])]))
        finally:
            helpers.cleanup(copy)


class ArithmeticErrorTest(unittest.TestCase):
    def test_error_items_stay_implementer_specific_and_say_what_the_standard_says(self):
        tree, _ = load_tree(helpers.REPO)
        every = (ERROR_ITEMS + sorted(LITERAL_ZERO) + sorted(LITERAL_ZERO.values()) + sorted(TIME_PAIRS)
                 + sorted(TIME_PAIRS.values()))
        self.assertEqual(len(every), len(set(every)))
        for iid in every:
            it = tree.items[iid]
            if iid in SIGNED_DIFFERENCES:
                self.assertEqual((it["kind"], it["basis"], it["choices"]),
                                 ("behavior", "implementer_specific", ["wrap", "saturate", "error", "other"]), iid)
                self.assertTrue(it["criterion"].startswith(TIME_LEAD), iid)
                continue
            # S74: yes/no items that assert the error (no choices; the standard makes no outcome non-conforming)
            self.assertEqual((it["kind"], it["basis"], it["rows"]), ("feature", "implementer_specific", []), iid)
            self.assertNotIn("conforming", it, iid)
            self.assertNotIn("choices", it, iid)
            self.assertNotIn("restriction", it, iid)
            # the outcome asserted: an error, in any of the forms a product reports it (at run time, or for the
            # literal-zero and unsigned items when compiling as well)
            self.assertTrue(RUN_TIME_ERROR in it["criterion"] or ANY_TIME_ERROR in it["criterion"], iid)
            self.assertTrue(RUN_TIME_ERROR_EN in it["criterion_en"]
                            or re.search(ANY_TIME_ERROR_EN, it["criterion_en"]), iid)
            self.assertRegex(it["title"], "のエラー", iid)
            self.assertTrue(it["title_en"].startswith("Error "), iid)
            self.assertLessEqual(len(it["title_en"]), 120, iid)
            self.assertLessEqual(len(it["criterion_en"]), 200, iid)
        # ... about a value the compiler cannot see (an FB input set by the caller; for the literal-zero items the
        # dividend is the FB input and the divisor the literal 0)
        for iid in every:
            self.assertIn("FB の入力", tree.items[iid]["criterion"], iid)
            self.assertRegex(tree.items[iid]["criterion_en"], r"FB inputs?\b|inputs?\b.* of an FB", iid)
        # S74: the items that had a conforming list (the three out-of-range items of D2, three of the page-by-page
        # review, four of the checked "should" proposals and the result type range of D54) became yes/no items that
        # assert the outcome the standard gives; no item has a conforming list any more
        conforming = sorted(i for i, it in tree.items.items() if "conforming" in it)
        self.assertEqual(conforming, [])
        # (S75: the method result type range was split by kind of type, tests/test_d54_*)
        for iid in ("oop.method.result_struct", "operators.array_access.runtime_subscript_out_of_range",
                    "statements.return.no_result_assigned", "statements.while.no_termination_error",
                    "stdfunc.arithmetic.non_extensible.mod_name_call_in_st", "stdfunc.bitwise_logic.name_call_in_st",
                    "stdfunc.lower_upper_bound.dim_out_of_range",
                    "types.subrange.constant_value_out_of_range", "types.subrange.runtime_value_out_of_range"):
            it = tree.items[iid]
            self.assertEqual((it["kind"], it["basis"], it.get("choices")), ("feature", "standard", None), iid)
            self.assertNotIn(iid, every)

    def test_literal_zero_items_ask_where_it_is_reported(self):
        tree, _ = load_tree(helpers.REPO)
        expr = {"operators.mul_div_mod.integer_division_literal_zero": "iv / 0",
                "operators.mul_div_mod.modulo_literal_zero": "iv mod 0",
                ARITH + "non_extensible.div_integer_literal_zero": "div(iv, 0)",
                ARITH + "non_extensible.mod_literal_zero": "mod(iv, 0)"}
        for op, func in LITERAL_ZERO.items():
            for iid, page in ((op, "index"), (func, "stdpou")):
                it = tree.items[iid]
                self.assertEqual((it["kind"], it["page"]), ("feature", page), iid)
                self.assertIn(expr[iid], it["criterion"], iid)
                self.assertIn(expr[iid], it["criterion_en"], iid)
                self.assertIn("リテラルの 0", it["title"], iid)
                # S74: in place of the choices reported_at_compile_time / reported_at_run_time / not_reported, the
                # criterion asserts an error and says that one when compiling and one at run time both count
                self.assertIn(ANY_TIME_ERROR, it["criterion"], iid)
                self.assertRegex(it["criterion_en"], ANY_TIME_ERROR_EN, iid)
            # the run-time item of the same operation stays (one asks about b = 0 from the caller, one about a literal)
            self.assertIn(op.replace("literal_zero", "by_zero"), tree.items)
            self.assertIn(func.replace("literal_zero", "by_zero"), tree.items)
        # each item names one form, the FB input divided by the literal 0: no all-constant example (a product may
        # fold 5 / 0 at compile time and report only that form)
        constant = r"\b5 (/|mod) 0\b|\b(div|mod)\(5, 0\)"
        for iid in expr:
            it = tree.items[iid]
            for key in ("title", "title_en", "criterion", "criterion_en"):
                self.assertNotRegex(it[key], constant, (iid, key))
            self.assertRegex(it["criterion"], "0 は整数リテラル|整数リテラルの 0", iid)

    def test_tod_difference_items_name_the_signed_time_case(self):
        """With a time that has negative values the difference of the two tod values is inside the range: the
        criterion says to answer other then and to say so in the notes."""
        tree, _ = load_tree(helpers.REPO)
        for iid in ("operators.add_sub.sub_tod_tod_out_of_range", "stdfunc.time.sub.sub_tod_tod_out_of_range"):
            it = tree.items[iid]
            self.assertIn("other", it["choices"], iid)
            self.assertIn("time が負の値を持たないなら範囲外、持てるなら範囲内（other とし、notes にそう書く）",
                          it["criterion"], iid)
            self.assertIn("(-22h: out of unsigned time)? Signed: other, say so in notes", it["criterion_en"], iid)
            self.assertLessEqual(len(it["criterion"]), 200, iid)
            self.assertLessEqual(len(it["criterion_en"]), 200, iid)

    def test_one_operation_in_one_form(self):
        tree, _ = load_tree(helpers.REPO)
        ops = {S73_MOVED["types.integer.add_overflow"]: "a + b", S73_MOVED["types.integer.sub_overflow"]: "a - b",
               S73_MOVED["types.integer.mul_overflow"]: "a * b", S73_MOVED["types.integer.div_overflow"]: "a / b"}
        for iid, expr in ops.items():
            self.assertIn(expr, tree.items[iid]["criterion"], iid)
            for other in set(ops.values()) - {expr}:
                self.assertNotIn(other, tree.items[iid]["criterion"], iid)
        for t in ("real", "lreal"):                       # one item per data type
            # S73: in operators.mul_div_mod (types.real until S73); S74: both assert the error (until S74 the choices
            # infinity or nan / runtime_error / other)
            for op, func in (("operators.mul_div_mod.nonzero_by_zero_", ARITH + "non_extensible.div_nonzero_by_zero_"),
                             ("operators.mul_div_mod.zero_by_zero_", ARITH + "non_extensible.div_zero_by_zero_")):
                for iid in (op + t, func + t):
                    other = "lreal" if t == "real" else "(?<!l)real"
                    self.assertEqual(tree.items[iid]["kind"], "feature", iid)
                    self.assertIn(RUN_TIME_ERROR, tree.items[iid]["criterion"], iid)
                    self.assertIn(t + " の FB の入力", tree.items[iid]["criterion"], iid)
                    self.assertNotRegex(tree.items[iid]["criterion"], other, iid)
                    self.assertRegex(tree.items[iid]["criterion_en"], r"\b%s (FB )?inputs\b" % t, iid)
        for op, func in TIME_PAIRS.items():
            self.assertEqual(tree.items[op]["kind"], tree.items[func]["kind"], op)
            self.assertEqual(tree.items[op].get("choices"), tree.items[func].get("choices"), op)
            self.assertEqual((tree.items[op]["page"], tree.items[func]["page"]), ("index", "stdpou"), op)
        self.assertIn("div_time(t, n)", tree.items["stdfunc.time.mul_div.div_time_number_zero_divisor"]["criterion"])
        self.assertIn("div_time(t, u)", tree.items["stdfunc.time.mul_div.div_time_time_zero_divisor"]["criterion"])
        self.assertIn("mod_time(t, u)", tree.items["stdfunc.time.mul_div.mod_time_zero_divisor"]["criterion"])

    def test_time_items_follow_their_feature_items(self):
        """An out-of-range item exists only next to the feature item of its operation (same section); its id is the
        feature id + _out_of_range, shortened only by the fixed rule; the two forms ask about the same example."""
        tree, _ = load_tree(helpers.REPO)
        self.assertEqual(len(TIME_PAIRS), 21)
        for op, func in TIME_PAIRS.items():
            for iid in (op, func):
                feature = SHORTENED.get(iid, iid[:-len("_out_of_range")])
                self.assertTrue(iid.endswith("_out_of_range"), iid)
                self.assertEqual(tree.items[feature]["kind"], "feature", iid)
                self.assertEqual(tree.items[feature]["section"], tree.items[iid]["section"], iid)
                self.assertLessEqual(len(iid.split(".")[-1]), 32, iid)
                if iid in SIGNED_DIFFERENCES:            # S74: kept as behaviour items (in range if time is signed)
                    self.assertEqual(tree.items[iid]["kind"], "behavior", iid)
                    continue
                # S74: a yes/no item that asserts the error (until S74 the choices wrap / saturate / error / other)
                self.assertEqual((tree.items[iid]["kind"], tree.items[iid].get("choices")), ("feature", None), iid)
                self.assertIn(RUN_TIME_ERROR, tree.items[iid]["criterion"], iid)
                self.assertIn(RUN_TIME_ERROR_EN, tree.items[iid]["criterion_en"], iid)
                self.assertTrue(tree.items[iid]["title_en"].startswith("Error when "), iid)
            # the function form repeats the operator form's example with the function call: the same typed literals
            # (lt# and ltime# alike), and no number the operator form does not give
            op_lits, op_numbers = _example(tree.items[op]["criterion"])
            func_lits, func_numbers = _example(tree.items[func]["criterion"])
            self.assertEqual(op_lits, func_lits, op)
            self.assertLessEqual(func_numbers, op_numbers, op)
        for short, feature in SHORTENED.items():
            self.assertGreater(len(feature.split(".")[-1] + "_out_of_range"), 32, short)


class ChoiceTest(unittest.TestCase):
    """The choice undefined says nothing about what a product does: no real item has it; other, where present, is
    the last choice. The time divide and mod items by zero, the integer overflow items and the integer division and
    mod by zero items (which had choices with other) are yes/no items that assert the error since S74."""

    INTEGER_OVERFLOW = _current(["types.integer.add_overflow", "types.integer.sub_overflow",       # S73: moved
                                 "types.integer.mul_overflow", "types.integer.div_overflow"]) + [
                        "operators.unary_plus_minus.min_negation",
                        ARITH + "extensible.add_integer_overflow", ARITH + "extensible.mul_integer_overflow",
                        ARITH + "non_extensible.sub_integer_overflow"]
    INTEGER_BY_ZERO = ["operators.mul_div_mod.integer_division_by_zero", "operators.mul_div_mod.modulo_by_zero",
                       ARITH + "non_extensible.div_integer_by_zero", ARITH + "non_extensible.mod_by_zero"]

    def test_no_undefined_and_other_last(self):
        tree, findings = load_tree(helpers.REPO)
        self.assertEqual(findings, [])
        with_choices = {i: it["choices"] for i, it in tree.items.items() if "choices" in it}
        self.assertGreater(len(with_choices), 100)
        self.assertEqual(sorted(i for i, c in with_choices.items() if "undefined" in c), [])
        self.assertEqual(sorted(i for i, c in with_choices.items() if "other" in c and c[-1] != "other"), [])
        for iid in SPLITS["stdfunc.time.mul_div.zero_divisor"] + self.INTEGER_OVERFLOW + self.INTEGER_BY_ZERO:
            self.assertNotIn(iid, with_choices)
            self.assertEqual(tree.items[iid]["kind"], "feature", iid)
            self.assertIn(RUN_TIME_ERROR, tree.items[iid]["criterion"], iid)


class InitialValueTest(unittest.TestCase):
    def test_tod_default_is_a_feature_and_date_dt_stay_implementer_specific(self):
        tree, _ = load_tree(helpers.REPO)
        tod = tree.items["types.date_and_time.tod_initial_value"]
        self.assertEqual((tod["kind"], tod["basis"], tod["rows"]), ("feature", "standard", [{"row": "types.date_and_time.time_of_day_tod"}]))
        self.assertIn("tod#00:00:00", tod["criterion"])
        for iid in ("types.date_and_time.date_initial_value", "types.date_and_time.dt_initial_value"):
            rest = tree.items[iid]
            self.assertEqual((rest["kind"], rest["basis"]), ("behavior", "implementer_specific"), iid)
            self.assertNotIn("tod", rest["title"], iid)


class FinalTest(unittest.TestCase):
    def test_construct_and_enforcement_items(self):
        tree, _ = load_tree(helpers.REPO)
        for construct, (row, enforcement) in FINAL.items():
            c, e = tree.items[construct], tree.items[enforcement]
            self.assertEqual((c["rows"], c.get("restriction")), ([{"row": row}], None), construct)
            self.assertEqual((e["rows"], e.get("restriction"), e["section"], e["page"]),
                             ([], True, c["section"], c["page"]), enforcement)
            self.assertFalse(tree.history.is_old("item", construct))
        for iid in ("oop.method.final_fb_extends_rejected", "oop.method.final_override_rejected_fb"):
            self.assertIn("拒否される", tree.items[iid]["criterion"])
            self.assertIn("is rejected", tree.items[iid]["criterion_en"])

    def test_rows_derive_from_the_construct(self):
        """construct yes and enforcement no (with notes) give the row yes, as for the access specifiers."""
        copy = real_copy()
        try:
            stmts = {}
            for construct, (_row, enforcement) in FINAL.items():
                stmts[construct] = {"status": "yes", "src": [{"ref": "s1"}]}
                stmts[enforcement] = {"status": "no", "notes": "final is accepted but not enforced",
                                      "src": [{"ref": "s1"}]}
            demo_product(copy, "demo-final", "oop", stmts)
            tree, findings = load_tree(copy)
            self.assertEqual(findings, [])
            states = derive.effective_states(tree)["demo-final"]["default"]
            for construct, (row, enforcement) in FINAL.items():
                self.assertEqual(states["items"][enforcement].state, "no")
                self.assertEqual(states["rows"][row].state, "yes", row)
            # construct no gives the row no; the enforcement item alone does not decide a row
            stmts = {c: {"status": "no", "notes": "final is not accepted", "src": [{"ref": "s1"}]} for c in FINAL}
            demo_product(copy, "demo-final", "oop", stmts)
            tree, findings = load_tree(copy)
            self.assertEqual(findings, [])
            states = derive.effective_states(tree)["demo-final"]["default"]
            for construct, (row, _e) in FINAL.items():
                self.assertEqual(states["rows"][row].state, "no", row)
        finally:
            helpers.cleanup(copy)


class NamedValueTest(unittest.TestCase):
    def test_items_follow_the_page(self):
        tree, _ = load_tree(helpers.REPO)
        sec = sorted(i for i, it in tree.items.items() if it["section"] == "types.named_value")
        self.assertEqual(sec, sorted([
            "types.named_value.declaration", "types.named_value.to_base_type_variable",
            "types.named_value.from_base_type_value", "types.named_value.without_base_type",
            "types.named_value.implicit_successor_value", "types.named_value.type_name_to_dint",
            # added from the checked "should" proposals (the default and initial values of a named value type)
            "types.named_value.default_first_value", "types.named_value.initial_value",
            # S68: the meaning items of the two declarations (`_any_form`, tests/test_d22_single_question.py)
            "types.named_value.declaration_any_form", "types.named_value.initial_value_any_form",
            # S72: the meaning item of the declaration without a base type, found missing
            "types.named_value.without_base_type_any_form"]))
        basis = {i: tree.items[i]["basis"] for i in sec}
        self.assertEqual(basis, {
            "types.named_value.declaration_any_form": "standard",
            "types.named_value.initial_value_any_form": "standard",
            "types.named_value.without_base_type_any_form": "extension",
            "types.named_value.declaration": "standard", "types.named_value.to_base_type_variable": "standard",
            "types.named_value.from_base_type_value": "standard", "types.named_value.without_base_type": "extension",
            "types.named_value.implicit_successor_value": "extension",
            "types.named_value.type_name_to_dint": "extension",
            "types.named_value.default_first_value": "standard", "types.named_value.initial_value": "standard"})
        self.assertIn("code := err;", tree.items["types.named_value.to_base_type_variable"]["criterion"])
        self.assertIn("err := code;", tree.items["types.named_value.from_base_type_value"]["criterion"])
        self.assertIn("Priority: dint (", tree.items["types.named_value.implicit_successor_value"]["criterion"])
        self.assertIn("すべての名前に値", tree.items["types.named_value.without_base_type"]["criterion"])
        self.assertIn("ErrorCode_to_dint(err)", tree.items["types.named_value.type_name_to_dint"]["criterion"])
        for i in sec:
            self.assertNotIn("_to_int", tree.items[i]["criterion"] + tree.items[i]["title"], i)


if __name__ == "__main__":
    unittest.main()
