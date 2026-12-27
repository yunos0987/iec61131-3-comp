"""Items that ask one question, neutral extension items, URLs between backticks, answers under support/.

- 46 items that asked two things were split with split-item (1,395 -> 1,450 items): the history leads each old id
  to its parts in order, the parts are pinned with kind, basis and rows, and each asks one thing (one type set,
  one data type, one input, one function, or the value apart from the build warning);
- 16 items were reworded so that the criterion asks one exact question (one case, or each case with "and");
- extension items that ask for a capability say "in the product's syntax" and give spellings as examples, and
  docs/judging.md states once how such items are judged;
- between backticks only the host-like rule is skipped: URLs, www. and IP addresses are refused there too, and
  the documents say so;
- support/ may hold answers: the guard refuses only files that are no valid answer of a registered product.
"""

import os
import re
import shutil
import unittest

from tests import helpers
from tests.test_p2_misc import support_problems
from tools.compat import display, forms
from tools.compat.errors import REASONS
from tools.compat.validate import load_tree

T35 = ["stdfunc.time.add.overloaded_time", "stdfunc.time.add.overloaded_tod", "stdfunc.time.add.overloaded_dt",
       "stdfunc.time.sub.overloaded_time", "stdfunc.time.sub.overloaded_date_date",
       "stdfunc.time.sub.overloaded_tod_time", "stdfunc.time.sub.overloaded_tod_tod",
       "stdfunc.time.sub.overloaded_dt_time", "stdfunc.time.sub.overloaded_dt_dt",
       "stdfunc.time.mul_div.overloaded_mul", "stdfunc.time.mul_div.overloaded_div_number",
       "stdfunc.time.mul_div.overloaded_div_time_lint", "stdfunc.time.mul_div.overloaded_mod"]
_A = "stdfunc.arithmetic."
# S73: the parts of the types.real items moved to the sections of their operators (rename-item)
REAL = {"types.real.nonzero_by_zero": "operators.mul_div_mod.nonzero_by_zero",
        "types.real.zero_by_zero": "operators.mul_div_mod.zero_by_zero",
        "types.real.add_overflow": "operators.add_sub.add_overflow",
        "types.real.sub_overflow": "operators.add_sub.sub_overflow",
        "types.real.mul_overflow": "operators.mul_div_mod.mul_overflow",
        "types.real.div_overflow": "operators.mul_div_mod.div_overflow",
        "types.real.expt_overflow": "operators.expt.expt_overflow",
        "stdfunc.exp.overflow": "stdfunc.exp.overflow",
        _A + "extensible.add_real_overflow": _A + "extensible.add_overflow",
        _A + "extensible.mul_real_overflow": _A + "extensible.mul_overflow",
        _A + "non_extensible.sub_real_overflow": _A + "non_extensible.sub_overflow",
        _A + "non_extensible.div_real_nonzero_by_zero": _A + "non_extensible.div_nonzero_by_zero",
        _A + "non_extensible.div_real_zero_by_zero": _A + "non_extensible.div_zero_by_zero",
        _A + "non_extensible.div_real_overflow": _A + "non_extensible.div_overflow",
        _A + "non_extensible.expt_overflow": _A + "non_extensible.expt_overflow"}
# old id -> {new id: kind/basis and rows ("FS types.duration.prefix_t_lt", "BI " as in tests/test_d20_should_items.py)}
SPLITS = {
    "types.array_init.fewer_values": {"types.array_init.fewer_values_filled": "FS types.array_init.element_initial_values",
                                      "types.array_init.fewer_values_warning": "FS "},
    "types.array_init.excess_values": {"types.array_init.excess_values_ignored": "FS types.array_init.element_initial_values",
                                       "types.array_init.excess_values_warning": "FS "},
    "types.duration.most_significant_overflow": {"types.duration.most_significant_overflow_time": "FS types.duration.prefix_t_lt",
                                                 "types.duration.most_significant_overflow_ltime": "FS types.duration.prefix_t_lt"},
    "types.duration.fraction_last_unit": {"types.duration.fraction_last_unit_time": "FS types.duration.prefix_t_lt",
                                          "types.duration.fraction_last_unit_ltime": "FS types.duration.prefix_t_lt"},
    "types.duration.prefix_short": {"types.duration.prefix_short_t": "FS types.duration.prefix_t_lt",
                                    "types.duration.prefix_short_lt": "FS types.duration.prefix_t_lt"},
    "types.duration.prefix_long": {"types.duration.prefix_long_time": "FS types.duration.prefix_time_ltime",
                                   "types.duration.prefix_long_ltime": "FS types.duration.prefix_time_ltime"},
    "operators.comparison.duration": {"operators.comparison.duration_time": "FS ",
                                      "operators.comparison.duration_ltime": "FS "},
}
T35_ROWS = {old: row + "/n" for old, row in zip(T35, [
    "stdfunc.time.add.add_durations", "stdfunc.time.add.add_duration_to_tod", "stdfunc.time.add.add_duration_to_dt",
    "stdfunc.time.sub.sub_durations", "stdfunc.time.sub.sub_dates", "stdfunc.time.sub.sub_duration_from_tod",
    "stdfunc.time.sub.sub_times_of_day", "stdfunc.time.sub.sub_duration_from_dt",
    "stdfunc.time.sub.sub_dates_and_times", "stdfunc.time.mul_div.mul_duration_by_number",
    "stdfunc.time.mul_div.div_duration_by_number", "stdfunc.time.mul_div.div_durations_to_lint"])}
T35_ROWS["stdfunc.time.mul_div.overloaded_mod"] = "stdfunc.time.mul_div.mod_durations"
for _old in T35:
    SPLITS[_old] = {_old + "_short": "FS " + T35_ROWS[_old], _old + "_long": "FS " + T35_ROWS[_old]}
for _old, _new in REAL.items():
    SPLITS[_old] = {_new + "_real": "BI ", _new + "_lreal": "BI "}
# a NaN and an infinity can give different results (zero for one, saturation for the other); each then once more
# per type, with one conversion function and one input (the intermediate ids nan_to_integer and
# infinity_to_integer were split again, so the history leads the old id to four ids)
_C = "stdfunc.conversion.common."
SPLITS[_C + "nan_infinity_to_integer"] = {_C + "nan_real_to_int": "BI ", _C + "nan_lreal_to_int": "BI ",
                                          _C + "infinity_real_to_int": "BI ", _C + "infinity_lreal_to_int": "BI "}
# one item per function (and per type for the common NaN / infinity items), rows per part
PER_FUNCTION = {
    "stdfunc.string.common.zero_length": {"stdfunc.string.common.left_zero_length": "BI ",
                                          "stdfunc.string.common.right_zero_length": "BI ",
                                          "stdfunc.string.common.mid_zero_length": "BI "},
    "stdfunc.selection.non_numeric_elementary": {"stdfunc.selection.max_non_numeric": "FS stdfunc.max.function",
                                                 "stdfunc.selection.min_non_numeric": "FS stdfunc.min.function",
                                                 "stdfunc.selection.limit_non_numeric": "FS stdfunc.limit.function"},
    "stdfunc.time.mul_div.real_factor": {"stdfunc.time.mul_div.mul_time_real_factor": "FS stdfunc.time.mul_div.mul_time_function/n",
                                         "stdfunc.time.mul_div.div_time_real_factor": "FS stdfunc.time.mul_div.div_time_function/n"},
    "stdfunc.bit_shift.negative_count_error": {"stdfunc.bit_shift.shl_negative_count_error": "FSR stdfunc.shl.function",
                                               "stdfunc.bit_shift.shr_negative_count_error": "FSR stdfunc.shr.function",
                                               "stdfunc.bit_shift.rol_negative_count_error": "FSR stdfunc.rol.function",
                                               "stdfunc.bit_shift.ror_negative_count_error": "FSR stdfunc.ror.function"},
    "stdfunc.comparison.date_time_values": {"stdfunc.comparison.gt_on_time": "FS stdfunc.gt.comparison_greater/n",
                                            "stdfunc.comparison.eq_on_tod": "FS stdfunc.eq.comparison_equal/n",
                                            "stdfunc.comparison.lt_on_date": "FS stdfunc.lt.comparison_less/n"},
    "stdfb.counter.variants.plain_name_int": {"stdfb.counter.variants.plain_ctu_int": "FS stdfb.ctu.up_counter",
                                              "stdfb.counter.variants.plain_ctd_int": "FS stdfb.ctd.down_counter",
                                              "stdfb.counter.variants.plain_ctud_int": "FS stdfb.ctud.up_down_counter"},
    "stdfb.timer.variants.plain_name_time": {"stdfb.timer.variants.plain_tp_time": "FS stdfb.tp.pulse_timer",
                                             "stdfb.timer.variants.plain_ton_time": "FS stdfb.ton.on_delay_timer",
                                             "stdfb.timer.variants.plain_tof_time": "FS stdfb.tof.off_delay_timer"},
    "stdfunc.lower_upper_bound.return_type": {"stdfunc.lower_upper_bound.lower_bound_return_type": "BI ",
                                              "stdfunc.lower_upper_bound.upper_bound_return_type": "BI "},
    # the parts moved to the section of sqrt in S65 (rename-item; the page explains NaN and infinity there)
    "stdfunc.numeric.common.nan_operand": {"stdfunc.sqrt.nan_operand_real": "BI ",
                                           "stdfunc.sqrt.nan_operand_lreal": "BI "},
    "stdfunc.numeric.common.infinite_operand": {"stdfunc.sqrt.infinite_operand_real": "BI ",
                                                "stdfunc.sqrt.infinite_operand_lreal": "BI "},
}
SPLITS.update(PER_FUNCTION)
# S74: parts pinned "BI " above that became yes/no feature items (basis and rows unchanged): each asserts one
# outcome, an error or a result without an error (s74-log-A)
YES_NO_LATER = ({_new + t for _new in REAL.values() for t in ("_real", "_lreal")}
                | set(SPLITS[_C + "nan_infinity_to_integer"]) | set(PER_FUNCTION["stdfunc.string.common.zero_length"])
                | set(PER_FUNCTION["stdfunc.numeric.common.nan_operand"])
                | set(PER_FUNCTION["stdfunc.numeric.common.infinite_operand"]))
# the function name each part asks about (one per part)
FUNCTION_OF = {iid: iid.rsplit(".", 1)[1].split("_")[0 if not iid.startswith("stdfb.") else 1]
               for parts in PER_FUNCTION.values() for iid in parts
               if not iid.startswith(("stdfunc.sqrt.nan_operand_", "stdfunc.sqrt.infinite_operand_"))}
FUNCTION_OF.update({"stdfunc.lower_upper_bound.lower_bound_return_type": "lower_bound",
                    "stdfunc.lower_upper_bound.upper_bound_return_type": "upper_bound",
                    "stdfunc.time.mul_div.mul_time_real_factor": "mul_time",
                    "stdfunc.time.mul_div.div_time_real_factor": "div_time"})
# S74: expressions.type_conversion.implicit.bool_to_bit_string was split (split-item) into bool_to_byte and
# bool_to_word
REWORDED = ["statements.assignment.int_to_real", "expressions.type_conversion.implicit.bool_to_byte",
            "expressions.type_conversion.implicit.bool_to_word",
            "stdfunc.concat.char_inputs", "stdfunc.insert.char_input", "stdfunc.replace.char_input",
            "stdfunc.find.char_input", "types.string.length_declaration",
            "stdfunc.conversion.naming.bcd_to_int_overloaded", "stdfunc.endian.structured_values",
            "stdfunc.to_big_endian.to_big_endian", "stdfunc.to_little_endian.to_little_endian",
            "stdfunc.from_big_endian.from_big_endian", "stdfunc.from_little_endian.from_little_endian",
            "stdfunc.conversion.errors.string_representation", "stdfunc.bitwise_logic.name_call_in_st",
            "common.pragma.syntax"]
# extension items that ask for the capability: "in the product's syntax" / 「製品の書き方で」
CAPABILITY = ["common.conditional_compilation.defined_name", "common.conditional_compilation.value_condition",
              "namespace.name_resolution.leading_dot_global", "namespace.name_resolution.gvl_qualified",
              "operators.dereference.isvalidref", "operators.logical_and_or_xor.and_then",
              "operators.logical_and_or_xor.or_else", "operators.sizeof.variable", "statements.jump.label_jump",
              "statements.exception.try_catch", "statements.exception.finally", "types.union.declaration",
              "types.pointer.declaration", "types.pointer.address_operator",
              # S74: types.pointer.dynamic_allocation and pou.generic_parameter.function_input were split (split-item)
              "types.pointer.dynamic_allocate", "types.pointer.dynamic_release",
              "pou.generic_parameter.function_input_any_num", "pou.generic_parameter.function_input_any",
              "pou.generic_parameter.function_input_variant",
              "operators.ref.null",                 # S65: products clear a reference with null or with 0
              # S67: meaning items of declarations outside the grammar (docs/judging.md "Items of meaning and items
              # of form")
              "variables.var_external.declared_retain", "variables.constant.output_with_constant",
              "variables.constant.in_out_with_constant", "variables.constant.temp_with_constant",
              "variables.retain.temp_with_retain",
              "variables.retain.persistent",     # S80
              # S119: ref= in the form of the product (ref_to with ^, or reference to without it)
              "operators.ref.assign", "operators.ref.distinct_from_assignment"]
# S67: items of other bases that ask for the meaning in the product's syntax (a declaration screen included)
MEANING = ["variables.var_external.declared", "variables.var_external.declared_constant",
           "variables.var_temp.declared", "variables.var_input_var_output.input_declared",
           "variables.var_input_var_output.output_declared", "variables.var_in_out.declared"]
# S68: the start of the criterion of every meaning item (`_any_form`)
MEANING_PREFIX = "製品の書き方で（テキストでも、変数の表などの画面でもよい）、"
MEANING_PREFIX_EN = "In the product's syntax (text, or a screen such as a variable table), "


def _parse(spec):
    head, _, rows = spec.partition(" ")
    kind = {"F": "feature", "B": "behavior"}[head[0]]
    basis = {"S": "standard", "I": "implementer_specific"}[head[1]]
    out = []
    for r in rows.split():
        row, _, aspect = r.partition("/")
        out.append({"row": row, "aspect": aspect} if aspect else {"row": row})
    return kind, basis, out


def _read(rel):
    with open(os.path.join(helpers.REPO, *rel.split("/")), encoding="utf-8") as f:
        return f.read()


class SplitItemsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tree, cls.findings = load_tree(helpers.REPO)

    def test_every_split_is_recorded_and_its_parts_are_pinned(self):
        self.assertEqual(self.findings, [])
        self.assertEqual(len(SPLITS), 46)          # 36 of the packet, 10 old ids of the revision (R1, R5)
        for old, parts in SPLITS.items():
            self.assertNotIn(old, self.tree.items, old)
            self.assertEqual(self.tree.history.resolve("item", old), (list(parts), False), old)
            sections = set()
            for iid, spec in parts.items():
                kind, basis, rows = _parse(spec)
                if iid in YES_NO_LATER:
                    kind = "feature"
                it = self.tree.items[iid]
                self.assertEqual((it["kind"], it["basis"], it["rows"]), (kind, basis, rows), iid)
                self.assertEqual(it.get("restriction", False), spec.split(" ")[0].endswith("R"), iid)
                self.assertFalse(self.tree.history.is_old("item", iid), iid)
                self.assertTrue(all(len(s) <= 32 for s in iid.split(".")), iid)
                for k in ("criterion", "criterion_en"):         # the NaN / infinity items have none, as before
                    self.assertLessEqual(len(it.get(k, "")), 200, iid)
                sections.add((it["section"], it["page"]))
            self.assertEqual(len(sections), 1, old)              # the parts stay in the section of the old item
        # + 50 from one question per item, + 1 from the split of the array lower bounds (later), + 7 unary +/- by type,
        # + 28 comparison by type (18 on index, 10 on stdpou), + 16 var_temp / var_in_out by type (on index),
        # + 19 arithmetic, abs and max / min by type (4 on index, 15 on stdpou),
        # + 18 case / while / repeat, len / find and endianness by type (9 on index, 9 on stdpou),
        # + 14 owner answers of D65 (6 on index, 8 on stdpou),
        # + 17 assignment by type and implicit conversions, - 3 merged (D58, all on index),
        # + 2 result type ranges (D54, 1 on index, 1 on oo),
        # + 11 remaining types and constants items (D67, all on index),
        # S65: - 2 deleted (index), 2 moved to index (one from oo, one from stdpou), + 21 new (17 on index, 4 on stdpou)
        # S68: + 197 meaning items (`_any_form`, 144 on index, 53 on oo)
        # S73: + 25 initial value items, + 179 parts of split items, + 4 - 2 by split-item (121 on index, 11 on oo,
        # 74 on stdpou)
        self.assertEqual(len(self.tree.items), 2160)  # S119: - 1 merged, - 2 deleted; S116: - 5 merged, - 3 deleted; S115: - 1; S110: + 20 items; S80: + 4 attribute items, - 2 merged; S76: + 2 character range items; S75: + 3 by the split of the method result type range, + 5 var_access items, + 1 access specifier before constant; S74: - 12 merged, + 31 split parts, + 15 new; S73c: + 4 default protected items, + 3 bcd input widths, + 3 by the split of the function result type range; S73b: + 5 split parts; S70: + 3 items found while testing Jiecc (2 index, 1 stdpou)
        pages = {}
        for it in self.tree.items.values():
            pages[it["page"]] = pages.get(it["page"], 0) + 1
        # S72: + 8 function block versions of class items (oo), + 2 meaning items (index)
        # S73b: + 5 split parts (all on index); S73c: + 4 on index (1 default protected, 3 result types),
        # + 3 on oo (default protected), + 3 on stdpou (bcd input widths)
        # S74: + 21 on index, + 13 on oo, stdpou unchanged (merges, split-item and new items; s74-log-C1, s74-log-C2)
        # S75: + 5 var_access items on index, + 3 on oo (the method result type range split into 4), + 1 on oo
        # (access specifier before constant)
        # S76: + 2 on index (range of characters in comments and in string literals)
        # S80: + 4 attribute items, - 2 merged, all on index
        self.assertEqual(pages, {"index": 1167, "oo": 219, "stdpou": 774})
        # no mapping exception is left for a split item or its parts (each part has one row)
        doc = helpers.load(os.path.join(helpers.REPO, "spec", "mapping-exceptions.json"))
        names = {e["item"] for e in doc["exceptions"]}
        for old, parts in PER_FUNCTION.items():
            self.assertEqual(names & ({old} | set(parts)), set(), old)

    def test_each_part_names_one_function_and_one_input(self):
        items = self.tree.items
        fnames = set(FUNCTION_OF.values())
        for iid, fn in FUNCTION_OF.items():
            it = items[iid]
            text = it["title_en"] + " " + it.get("criterion_en", "")
            self.assertIn(fn, text, iid)
            others = [f for f in fnames - {fn} if re.search(r"\b%s\b" % f, text)]
            self.assertEqual(others, [], iid)
            if it["kind"] == "behavior" and "choices" in it and "criterion" in it:
                for c in it["choices"]:
                    self.assertIn(c, it["criterion"], iid)
                    self.assertIn(c, it["criterion_en"], iid)
        for t in ("real", "lreal"):
            for iid in (_C + "nan_%s_to_int" % t, _C + "infinity_%s_to_int" % t,
                        "stdfunc.sqrt.nan_operand_" + t, "stdfunc.sqrt.infinite_operand_" + t):
                it = items[iid]
                other = "lreal" if t == "real" else "(?<!l)real"
                self.assertNotRegex(it["title_en"] + it["criterion_en"], r"\b%s\b" % other, iid)
                self.assertIn("%s FB input" % t, it["criterion_en"], iid)
                # S74: a yes/no item that asserts one outcome (until S74 choices such as zero / saturate / error)
                self.assertEqual((it["kind"], it.get("choices")), ("feature", None), iid)
                self.assertRegex(it["criterion_en"], r"is an error|without an error", iid)
                self.assertRegex(it["criterion"], r"エラー", iid)

    def test_each_part_asks_one_thing(self):
        items = self.tree.items
        # one type set: the short part has no long type, the long part no short literal
        for old in T35 + ["types.duration.most_significant_overflow", "types.duration.fraction_last_unit",
                          "operators.comparison.duration"]:
            short, long_ = list(SPLITS[old])
            self.assertNotRegex(items[short]["criterion_en"], r"\b(lt|ld|ltod|ldt|ltime)#|\bltime\b", short)
            self.assertNotRegex(items[long_]["criterion_en"], r"(?<![\w#])(t|d|tod|dt)#", long_)
            self.assertRegex(items[long_]["criterion_en"], r"\b(lt|ld|ltod|ldt)#", long_)
        for old in T35:
            short, long_ = list(SPLITS[old])
            self.assertIn("time 系", items[short]["title"])
            self.assertIn("ltime 系", items[long_]["title"])
            self.assertIn("(overloaded, time set)", items[short]["title_en"])
            self.assertIn("(overloaded, ltime set)", items[long_]["title_en"])
        # one data type: real or lreal, never both
        for old in REAL:
            real, lreal = list(SPLITS[old])
            for iid, t in ((real, "real"), (lreal, "lreal")):
                it = items[iid]
                self.assertEqual((it["kind"], it.get("choices")),
                                 (items[real]["kind"], items[real].get("choices")), iid)
                self.assertNotIn("real・lreal", it["title"] + it["criterion"], iid)
                self.assertNotIn("real or lreal", it["title_en"] + it["criterion_en"], iid)
                self.assertNotIn("(real)", it["criterion_en"], iid)
                self.assertIn(t + " の FB の入力", it["criterion"], iid)
            self.assertNotIn("lreal", items[real]["criterion"] + items[real]["criterion_en"], real)
        # the value apart from the build warning, which the standard requires as well
        for filled, warning in (("types.array_init.fewer_values_filled", "types.array_init.fewer_values_warning"),
                                ("types.array_init.excess_values_ignored",
                                 "types.array_init.excess_values_warning")):
            self.assertNotIn("warning", items[filled]["criterion_en"])
            self.assertNotIn("警告", items[filled]["criterion"])
            self.assertIn("gives a warning", items[warning]["criterion_en"])
            self.assertIn("警告が出る", items[warning]["criterion"])

    def test_reworded_items(self):
        items = self.tree.items
        for iid in REWORDED:
            self.assertIn(iid, items, iid)
            self.assertFalse(self.tree.history.is_old("item", iid), iid)
            self.assertLessEqual(len(items[iid]["criterion"]), 200, iid)
            self.assertLessEqual(len(items[iid]["criterion_en"]), 200, iid)
        # operators.assignment.implicit_conversion, moved to statements.assignment by packet D58
        self.assertIn("r := i;", items["statements.assignment.int_to_real"]["criterion"])
        self.assertNotIn("dint", items["statements.assignment.int_to_real"]["criterion_en"])
        # S73: each was split again into a char item (the old id) and a wchar item right after it
        for iid in ("stdfunc.concat.char_inputs", "stdfunc.insert.char_input", "stdfunc.replace.char_input",
                    "stdfunc.find.char_input"):
            wiid = iid.replace(".char_", ".wchar_")
            self.assertEqual(self.tree.item_order.index(wiid), self.tree.item_order.index(iid) + 1, iid)
            for part, t in ((iid, "char"), (wiid, "wchar")):
                self.assertTrue(items[part]["criterion_en"].startswith("A %s value" % t), part)
                self.assertIn("%s の値を" % t, items[part]["criterion"], part)
            self.assertNotIn("wchar", items[iid]["criterion"] + items[iid]["criterion_en"], iid)
        for iid in ("stdfunc.to_big_endian.to_big_endian", "stdfunc.to_little_endian.to_little_endian",
                    "stdfunc.from_big_endian.from_big_endian", "stdfunc.from_little_endian.from_little_endian"):
            en = items[iid]["criterion_en"]
            self.assertNotIn("memory", en, iid)
            self.assertRegex(en, r"^On a (little|big)-endian product .+ returns 16#11223344|16#44332211", iid)
        bitwise = items["stdfunc.bitwise_logic.name_call_in_st"]
        self.assertNotIn("not", bitwise["title_en"].split())
        self.assertIn("not(b) is left out", bitwise["criterion_en"])
        pragma = items["common.pragma.syntax"]
        # owner decision of 2026-11-28: a product with both forms answers both (tests/test_d24_owner_decisions.py)
        self.assertEqual(pragma["choices"], ["key_value", "attribute", "both", "none", "other"])
        for c in pragma["choices"]:
            self.assertIn(c, pragma["criterion"])
            self.assertIn(c, pragma["criterion_en"])
        self.assertNotIn("conforming", pragma)


class ExtensionItemsTest(unittest.TestCase):
    def test_capability_items_say_in_the_products_syntax(self):
        tree, _ = load_tree(helpers.REPO)
        ext = sorted(i for i, it in tree.items.items() if it["basis"] == "extension")
        self.assertEqual(len(ext), 62)       # S80: + persistent, - oop.member_variable.access_specifier_before_constant (implementer_specific); S75: + oop.member_variable.access_specifier_before_constant; S74: + 2 by the split of pou.generic_parameter.function_input (3 parts), + 1 by the split of types.pointer.dynamic_allocation (2 parts); S73: + operators.ref.target_struct_member, target_fb_instance (split parts); S72: + types.named_value.without_base_type_any_form; S65: + types.array.direct_nesting, + en_eno_member (was page_interpretation); S66: + variables.var_external.omitted; S67: + 5 constant/retain declarations outside the grammar, + their 5 meaning items; S68: + 4 meaning items of extension items
        # S68: meaning items (`_any_form`), each right before its text-form item
        meaning_items = sorted(i for i in tree.items if i.endswith("_any_form"))
        # S73: + 12 meaning items of split parts (types.duration.unit_*_any_form (7), oop.property.set_only,
        # pou.function_declaration.var_initial, pou.program.var_input_at / var_output_at, types.string.wstring_length)
        # S74: + 7 meaning items of new items and split parts (configuration_global, 4 parts of partly_specified,
        # 2 parts of namespace), - 4 of the split or merged items (partly_specified, namespace, oofb,
        # in_configuration)
        self.assertEqual(len(meaning_items), 218)     # S110: + 3 (namespace elements, mutual exclusion); S80: - 1 merged; S72: + 2 interface property items of function blocks, + 2 found missing
        order = tree.item_order
        for iid in meaning_items:
            it = tree.items[iid]
            self.assertTrue(it["criterion"].startswith(MEANING_PREFIX), iid)
            self.assertTrue(it["criterion_en"].startswith(MEANING_PREFIX_EN), iid)
            self.assertEqual((it["kind"], it["rows"]), ("feature", []), iid)
            self.assertNotIn("restriction", it, iid)
            form_id = order[order.index(iid) + 1]
            form = tree.items[form_id]
            self.assertFalse(form_id.endswith("_any_form"), iid)
            for key in ("kind", "section", "page", "group", "basis"):
                self.assertEqual(it[key], form[key], (iid, key))
            self.assertNotIn("restriction", form, iid)
            self.assertFalse(form["criterion"].startswith(MEANING_PREFIX), iid)
            # the id is the text-form id with `_any_form`; a last segment that would exceed 32 characters is
            # shortened
            stem = iid[:-len("_any_form")]
            if form_id != stem:
                self.assertGreater(len(form_id.split(".")[-1] + "_any_form"), 32, iid)
                self.assertEqual(stem.rsplit(".", 1)[0], form_id.rsplit(".", 1)[0], iid)
        # the phrases judging.md keys on, in full: "in the product's syntax" (capital I at the start of a sentence)
        # and 「製品の書き方で」
        said_en = sorted(i for i in ext if re.search(r"\b[Ii]n the product's syntax\b",
                                                     tree.items[i].get("criterion_en", "")))
        said_ja = sorted(i for i in ext if "製品の書き方で" in tree.items[i].get("criterion", ""))
        ext_meaning = [i for i in meaning_items if tree.items[i]["basis"] == "extension"]
        self.assertEqual(len(ext_meaning), 5)         # S72: + types.named_value.without_base_type_any_form
        self.assertEqual(said_en, sorted(CAPABILITY + ext_meaning))
        self.assertEqual(said_ja, sorted(CAPABILITY + ext_meaning))
        self.assertEqual(len(CAPABILITY), 28)         # 22 until S74 (+ 1 and + 2 split parts); S80: + 1; S119: + 2
        # no other item uses the phrases
        for iid in MEANING:
            self.assertNotEqual(tree.items[iid]["basis"], "extension", iid)
            self.assertIn("製品の書き方で", tree.items[iid]["criterion"], iid)
            self.assertIn("In the product's syntax", tree.items[iid]["criterion_en"], iid)
        others = [i for i, it in tree.items.items() if i not in CAPABILITY and i not in MEANING
                  and i not in meaning_items
                  and ("製品の書き方で" in it.get("criterion", "")
                       or "product's syntax" in it.get("criterion_en", ""))]
        self.assertEqual(others, [])
        for iid in ("operators.logical_and_or_xor.and_then", "statements.exception.try_catch",
                    "types.pointer.dynamic_allocate", "types.pointer.dynamic_release",       # S74: split parts
                    "operators.dereference.isvalidref"):
            self.assertIn("example", tree.items[iid]["criterion_en"], iid)
            self.assertIn("例:", tree.items[iid]["criterion"], iid)
            self.assertIn("and the like", tree.items[iid]["title_en"], iid)
            self.assertIn("など", tree.items[iid]["title"], iid)

    def test_judging_states_the_rule_once(self):
        text = _read("docs/judging.md")
        self.assertEqual(text.count("### Items of extensions"), 1)
        self.assertEqual(text.count("### 拡張の項目"), 1)
        self.assertEqual(text.count('When its criterion says "in the product\'s syntax", it asks for the'), 1)
        self.assertEqual(text.count("判定基準に「製品の書き方で」とある項目は、その機能があるかを問う"), 1)
        self.assertIn("is `yes`, without `alt_name`", text)
        self.assertIn("別の書き方でその機能を持つ製品は `yes` で、`alt_name` は書かない", text)


class CodeSpanUrlTest(unittest.TestCase):
    """Between backticks the host-like rule and its IPv4 part are skipped and the bare word http is allowed; ://,
    a www. prefix, // before a host name and mailto: are refused. Outside backticks the check is the one of
    096edc7 (before the code spans), with no IPv6 rule."""

    CODE = ["fb1.out := x;", "myTon.ET := t#1s;", "motor.speed", "obj.Method()", "t := tod#12:30:00;",
            "d := dt#2020-01-01-10:00:00;", "case n of 1: a := 2; end_case",
            # the verifier's list
            "3.5.20.0", "192.168.0.1:502", "httpGet()", "ns::fb", "a::b", "16#ab::cd", "tod#12:30:00.5",
            "dt#2020-01-01-10:00:00", "x.1.2.3", "a.b.c.d"]
    REFUSED_INSIDE = ["https://example.invalid/x", "ftp://x", "file:///x", "www.example.invalid",
                      "//example.invalid/x", "mailto:a@example.invalid", "http://x"]
    # outside backticks: (input, result) as display.py of 096edc7 gives them (C:/d22/r1/compare_outside.py)
    OUTSIDE = [("https://example.invalid/x", "display-url-like"), ("www.example", "display-url-like"),
               ("httpGet()", "display-url-like"), ("example.com", "display-host-like"),
               ("192.168.0.1:502", "display-host-like"), ("3.5.20.0", "display-host-like"),
               ("fb1.out := x", "display-host-like"), ("ns::fb", None), ("a::b", None), ("16#ab::cd", None),
               ("2001:db8::1", None), ("::1", None), ("tod#12:30:00.5", None), ("x.1.2.3", None),
               ("a.b.c.d", None), ("V3.5 SP19", None), ("ab.c", None), ("a.bc", "display-host-like")]

    def setUp(self):
        limits = helpers.load(os.path.join(helpers.REPO, "policy", "limits.json"))
        self.types = limits["display_types"]
        self.charsets = display.Charsets(limits["charsets"])

    def check(self, value, type_name="text"):
        return display.check(value, self.types[type_name], self.charsets)

    def test_code_passes_between_backticks(self):
        for code in self.CODE:
            self.assertIsNone(self.check("Set `%s` in the caller." % code), code)

    def test_addresses_are_refused_inside_backticks(self):
        for value in self.REFUSED_INSIDE:
            self.assertEqual(self.check("see `%s` now" % value), "display-url-like", value)
            self.assertEqual(self.check("`fb1.out` and `%s`" % value), "display-url-like", value)
            self.assertIsNotNone(self.check("see %s now" % value), value)    # outside: url-like or host-like

    def test_outside_backticks_as_before_the_code_spans(self):
        for value, code in self.OUTSIDE:
            self.assertEqual(self.check("see %s now" % value), code, value)
            self.assertEqual(self.check("`ok` then %s" % value), code, value)
        self.assertEqual(self.check("`3.5.20.0` but 3.5.20.0"), "display-host-like")
        self.assertFalse(hasattr(display, "has_ip_literal"))

    def test_documents_and_code_say_the_same(self):
        judging = re.sub(r"\s+", " ", _read("docs/judging.md"))
        self.assertIn("Code such as `fb1.out`, a version such as `3.5.20.0` or `192.168.0.1:502` may be written "
                      "between backticks: there the check skips host names and IPv4 addresses. URLs are refused "
                      "with or without backticks (between backticks: `://`, a `www.` prefix, `//` before a host "
                      "name, `mailto:`).", judging)
        self.assertIn("その中では、検査はホスト名と IPv4 アドレスを見ない。URL は、バッククォートで囲んでも囲まなくても"
                      "受け付けない（バッククォートの中では `://`、`www.` で始まる語、ホスト名の前の `//`、`mailto:`）。",
                      judging)
        contributing = re.sub(r"\s+", " ", _read("CONTRIBUTING.md"))
        self.assertIn("the text between a pair of backticks is not checked for host names and IPv4 addresses, and "
                      "the word `http` alone is allowed there", contributing)
        self.assertIn("Between backticks, `://`, a `www.` prefix, `//` before a host name and `mailto:` are "
                      "refused.", contributing)
        self.assertIn("2 つのバッククォートの間はホスト名と IPv4 アドレスの検査をせず、`http` という語だけなら受け付けます",
                      contributing)
        self.assertIn("バッククォートの間でも、`://`、`www.` で 始まる語、ホスト名の前の `//`、`mailto:` は受け付けません。",
                      contributing)
        self.assertIn("between backticks: ://, a www. prefix, // before a host name or mailto:",
                      REASONS["display-url-like"])
        self.assertIn("put code such as `fb1.out` between backticks (also a version such as `3.5.20.0`)",
                      REASONS["display-host-like"])
        for code in ("display-url-like", "display-host-like", "yes-with-alt-name"):
            self.assertIn("| `%s` | %s |" % (code, REASONS[code]), _read("CONTRIBUTING.md"))
        self.assertIn("://, www., // before a host name and mailto: are refused there too.", forms.CODE_HINT[0])
        self.assertIn("://、www.、ホスト名の前の //、mailto: は囲んでも書けません。", forms.CODE_HINT[1])


class SupportAnswersTest(unittest.TestCase):
    """The guard of support/ (tests/test_p2_misc.py support_problems) on a copy of the repository's data."""

    ANSWER = {"product": "jiecc", "area": "types",
              "sources": {"s1": {"type": "tested", "version_tested": "9.6.0",
                                 "method": "Compiled and ran `b := true;` for a bool variable b"}},
              "statements": {"types.bool.bool": {"status": "yes", "src": [{"ref": "s1"}]}}}

    def setUp(self):
        self.tmp = helpers.new_tmp()
        self.tree = os.path.join(self.tmp, "tree")
        for d in ("spec", "items", "products", "policy", "schema"):
            shutil.copytree(os.path.join(helpers.REPO, d), os.path.join(self.tree, d))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _put(self, rel, doc):
        helpers.save(os.path.join(self.tree, *rel.split("/")), doc)

    def test_empty_and_a_valid_answer_pass(self):
        self.assertEqual(support_problems(self.tree), [])
        self._put("support/jiecc/types.json", self.ANSWER)
        self.assertEqual(support_problems(self.tree), [])

    def test_unregistered_product_fails(self):
        doc = dict(self.ANSWER, product="nosuchplc")
        self._put("support/nosuchplc/types.json", doc)
        got = support_problems(self.tree)
        self.assertIn(("support/nosuchplc/types.json", "product not registered"), got)

    def test_invalid_file_fails(self):
        doc = dict(self.ANSWER, statements={"types.bool.bool": {"status": "maybe", "src": [{"ref": "s1"}]}})
        self._put("support/jiecc/types.json", doc)
        got = support_problems(self.tree)
        self.assertTrue(got, got)
        self.assertTrue(all(p[0] == "support/jiecc/types.json" for p in got), got)

    def test_stray_and_demo_files_fail(self):
        self._put("support/jiecc/notes.txt.json", self.ANSWER)
        with open(os.path.join(self.tree, "support", "jiecc", "README"), "w", encoding="utf-8") as f:
            f.write("x\n")
        got = support_problems(self.tree)
        self.assertIn(("support/jiecc/README", "not a support file"), got)
        self.assertIn(("support/jiecc/notes.txt.json", "not a support file"), got)

    def test_demo_product_fails(self):
        product = helpers.load(os.path.join(self.tree, "products", "jiecc.json"))
        product["id"] = "demo-x"
        self._put("products/demo-x.json", product)
        self._put("support/demo-x/types.json", dict(self.ANSWER, product="demo-x"))
        got = support_problems(self.tree)
        self.assertIn(("support/demo-x/types.json", "demo product"), got)


class PairsTest(unittest.TestCase):
    """S119: the two items of a pair say which one they are (field asks), function first, syntax right after it."""

    def test_pairs(self):
        tree, _ = load_tree(helpers.REPO)
        items = list(tree.items.values())
        asked = [it for it in items if "asks" in it]
        self.assertEqual(len(asked), 450)
        for i, it in enumerate(items):
            # five extension items of meaning (constant on an output, ...) have no item of the syntax: no mark
            if it["id"].endswith("_any_form") or it["id"] in MEANING:
                self.assertEqual(it.get("asks"), "function", it["id"])
            if it.get("asks") == "function":
                self.assertIn("製品の書き方で", it["criterion"], it["id"])
                self.assertEqual((items[i + 1].get("asks"), items[i + 1]["section"]), ("syntax", it["section"]), it["id"])
            if it.get("asks") == "syntax":
                self.assertEqual(items[i - 1].get("asks"), "function", it["id"])
                self.assertNotIn("製品の書き方で", it["criterion"], it["id"])


if __name__ == "__main__":
    unittest.main()
