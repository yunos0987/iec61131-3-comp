"""Item and row corrections after the owner's review of the mapping.

Checks the real spec/ and items/ of the repository: the new mirror pairs (MIRRORS:
references, dereferencing and conversion names), the split this items, the var public
read / write split, the figure-based member access items, and the derivation of
the affected rows for test products.
"""

import os
import shutil
import unittest

from tests import helpers
from tools.compat import derive
from tools.compat.validate import load_tree

SRC = {"s1": {"type": "tested", "version_tested": "1.0", "method": "Compiled a test program"}}
# the last one of each: this written without ^ (one question per item; same row); S73: value_ref (ref(this)) was
# split from value, right after it
THIS_CLASS = ("oop.method.this.method_call.class", "oop.method.this.variable.class", "oop.method.this.value.class",
              "oop.method.this.value_ref.class", "oop.method.this.no_dereference.class")
THIS_FB = ("oop.method.this.method_call.fb", "oop.method.this.variable.fb", "oop.method.this.value.fb",
           "oop.method.this.value_ref.fb", "oop.method.this.no_dereference.fb")
MIRRORS = {"types.reference.ref_to_type": "types.reference.declaring_ref_to_type", "operators.dereference.caret_in_expression": "operators.dereference.reading_through_reference", "stdfunc.conversion.naming.overloaded_to_int": "stdfunc.conversion.naming.result_type_only", "stdfunc.conversion.naming.type_specific_word_to_int": "stdfunc.conversion.naming.both_types_int_to_real"}
# mapping exceptions added in the page-by-page review: item -> rows (the namespace table repeats two class rows).
# The five items that tested one rule on several rows of different functions were split later, one item per
# function and row, and lost their exceptions (tests/test_d22_single_question.py)
LATER_EXCEPTIONS = {
    "oop.member_variable.internal": ["oop.member_variable.internal_in_class", "oop.member_variable.internal_in_namespace"],
    "oop.method.internal": ["oop.method.internal_in_class", "oop.method.internal_in_namespace"],
}
SPLIT_LATER = ["stdfunc.selection.non_numeric_elementary", "stdfunc.comparison.date_time_values",
               "stdfb.counter.variants.plain_name_int", "stdfb.timer.variants.plain_name_time",
               "stdfunc.time.mul_div.real_factor", "stdfunc.bit_shift.negative_count_error"]


def _items():
    out = {}
    for name in sorted(os.listdir(os.path.join(helpers.REPO, "items"))):
        for it in helpers.load(os.path.join(helpers.REPO, "items", name))["items"]:
            out[it["id"]] = it
    return out


def _rows():
    return {r["id"]: r for r in helpers.load(os.path.join(helpers.REPO, "spec", "rows.json"))["rows"]}


class DataTest(unittest.TestCase):
    """Shape of the corrected items and rows."""

    @classmethod
    def setUpClass(cls):
        cls.items = _items()
        cls.rows = _rows()

    def test_row_count_and_mirror_pairs(self):
        self.assertEqual(len(self.rows), 943)
        for rid, primary in MIRRORS.items():
            self.assertEqual(self.rows[rid]["mirror_of"], {"row": primary}, rid)
            self.assertIsNone(self.rows[primary]["mirror_of"], primary)

    def test_mirror_rows_are_referred_together(self):
        """Each item on a primary row of the new pairs also names the mirror row (a mirror row is
        derived from its own items, tests/test_derive.py D16), except the rounding / string notation items of
        stdfunc.conversion.naming.result_type_only (left for later)."""
        pairs = {"types.reference.ref_to": ["types.reference.ref_to_type", "types.reference.declaring_ref_to_type"],
                 "operators.dereference.read_write": ["operators.dereference.caret_in_expression", "operators.dereference.reading_through_reference"],
                 "stdfunc.conversion.naming.typed_form": ["stdfunc.conversion.naming.both_types_int_to_real", "stdfunc.conversion.naming.type_specific_word_to_int"],
                 "stdfunc.conversion.naming.overloaded_form": ["stdfunc.conversion.naming.result_type_only", "stdfunc.conversion.naming.overloaded_to_int"]}
        for iid, rows in pairs.items():
            self.assertEqual([r["row"] for r in self.items[iid]["rows"]], rows, iid)
        on_mirror = sorted(i for i, it in self.items.items() for r in it["rows"] if r["row"] in MIRRORS)
        self.assertEqual(on_mirror, sorted(pairs))

    def test_exceptions_no_longer_hold_the_pairs(self):
        doc = helpers.load(os.path.join(helpers.REPO, "spec", "mapping-exceptions.json"))
        names = [e["item"] for e in doc["exceptions"]]
        self.assertNotIn("types.reference.ref_to", names)
        self.assertNotIn("operators.dereference.read_write", names)
        # 24 exceptions on the rows of add, sub, mul and div on durations and dates were added with the name /
        # symbol aspects (one operator item on an overloaded and a typed row); the 8 others are older. The
        # page-by-page review added 7: one on those rows (a real factor of mul_time and div_time) and 6 others. Six of these 15 (SPLIT_LATER: the real factor, the
        # negative shift count and four of the review) went with the split per function: 9 others and 24.
        # S73: + 4 for the ordering operators on unsigned integers (operators.comparison.{gt,ge,le,lt}_unsigned, split
        # from the signed items, with the same rows as those)
        # S110: + 13 items that ask for several rows at once (mutex, semaphore, u# literals, ...)
        # S115: + 1: the two rows on var_external in a resource, one item before, go to two items
        # S116: + 2 merged items that keep the row of the other one ($' in single quotes, assigning a reference)
        from tests.test_p4a_decisions import TimeArithmeticAspectsTest
        time_rows = set(TimeArithmeticAspectsTest.WITH_SYMBOL + TimeArithmeticAspectsTest.NAME_ONLY)
        on_time_rows = [e for e in doc["exceptions"] if all(r in time_rows for r in e["rows"])]
        self.assertEqual((len(names) - len(on_time_rows), len(on_time_rows)), (8 + 6 - 5 + 4 + 13 + 1 + 2 + 1, 24))        # + 1 (S119): escape_double_quote
        self.assertEqual(sorted(n for n in names if n.endswith("_unsigned")),
                         ["operators.comparison.%s_unsigned" % o for o in ("ge", "gt", "le", "lt")])
        for old in SPLIT_LATER:
            self.assertNotIn(old, names)
            self.assertNotIn(old, self.items)
        later = {e["item"]: e["rows"] for e in doc["exceptions"] if e["item"] in LATER_EXCEPTIONS}
        self.assertEqual(later, LATER_EXCEPTIONS)
        for iid, rows in LATER_EXCEPTIONS.items():
            self.assertEqual([r["row"] for r in self.items[iid]["rows"]], rows, iid)

    def test_this_split(self):
        self.assertNotIn("oop.method.this.class", self.items)
        self.assertNotIn("oop.method.this.fb", self.items)
        for ids, row in ((THIS_CLASS, "oop.method.this_in_class"), (THIS_FB, "oop.method.this_in_fb")):
            for iid in ids:
                it = self.items[iid]
                self.assertEqual((it["kind"], it["basis"], it["rows"]), ("feature", "standard", [{"row": row}]), iid)
        refs = sorted(i for i, it in self.items.items() for r in it["rows"] if r["row"] in ("oop.method.this_in_class", "oop.method.this_in_fb"))
        self.assertEqual(refs, sorted(THIS_CLASS + THIS_FB))

    def test_member_access_items(self):
        self.assertNotIn("pou.function_block_member_access.var_public", self.items)
        self.assertNotIn("pou.function_block_member_access.implicit_access", self.items)
        read = self.items["pou.function_block_member_access.var_public_read"]
        self.assertEqual((read["kind"], read["basis"], read["rows"]), ("feature", "standard", [{"row": "pou.function_block_member_access.var_public_read"}]))
        # the write from outside: a behaviour item (allowed / rejected) until S74, now a yes/no item "can be written"
        write = self.items["pou.function_block_member_access.var_public_write"]
        self.assertEqual((write["kind"], write["basis"], write["rows"], write.get("choices"), write.get("restriction")),
                         ("feature", "implementer_specific", [], None, None))
        self.assertIn("fb1.x := 5;", write["criterion"])
        rejected = self.items["pou.function_block_member_access.input_read_rejected"]
        self.assertEqual((rejected["kind"], rejected["basis"], rejected["rows"]), ("feature", "standard", []))
        # the other three cases of figure 15 (outside the function block) keep their existing items
        self.assertEqual(self.items["pou.function_block_member_access.input_before_call"]["rows"], [{"row": "pou.function_block_member_access.inputs_before_call_text"}])
        self.assertEqual(self.items["pou.function_block_member_access.output_after_call"]["rows"], [{"row": "pou.function_block_member_access.output_after_call"}])
        self.assertIn("operators.member_access.fb_output_write_rejected", self.items)

    def test_function_block_call_rows(self):
        self.assertEqual(self.items["pou.function_block_call.output_assign"]["rows"], [{"row": "pou.function_block_call.naming_every_argument"}])
        self.assertEqual(self.items["pou.function_block_call.output_negated"]["rows"], [{"row": "pou.function_block_member_access.inputs_before_call_text"}])
        # rows 8a and 8b (another instance's output, also negated, as a call input) got their own items in the
        # page-by-page review; no other item refers to them
        refs = sorted((i, r["row"]) for i, it in self.items.items() for r in it["rows"] if r["row"] in ("pou.function_block_call.other_output_as_input", "pou.function_block_call.other_output_negated_as_input"))
        self.assertEqual(refs, [("pou.function_block_call.other_output_as_input", "pou.function_block_call.other_output_as_input"),
                                ("pou.function_block_call.other_output_negated_as_input", "pou.function_block_call.other_output_negated_as_input")])

    def test_basis_changes(self):
        octal = self.items["types.integer.literal_octal"]
        self.assertEqual((octal["basis"], octal["rows"]), ("standard", [{"row": "types.integer.literal_octal"}]))
        self.assertEqual(self.rows["types.integer.literal_octal"]["state"], "deleted")
        # S75: implementer specific, as IEC 61131-3 contradicts itself on an interface type as var_in_out
        self.assertEqual(self.items["oop.inheritance_and_interface.interface_in_out_rejected"]["basis"],
                         "implementer_specific")
        # the for item that tested a program the standard forbids (changing the final value in the body) became a
        # behaviour item under a new id (spec/renames.json); S74 made it a restriction item that asserts the error;
        # S75: its basis is the standard (the standard forbids the change; detecting it is the product's part)
        self.assertNotIn("statements.for.bounds_evaluated_once", self.items)
        final = self.items["statements.for.final_value_modified"]
        self.assertEqual((final["kind"], final["basis"], final.get("restriction")),
                         ("feature", "standard", True))

    def test_out_of_range_pairs(self):
        # each former pair (feature "is an error" + behaviour "how it is detected") became behaviour items per
        # situation ("not_reported" outside the conforming choices); S74 made them yes/no items that assert the
        # error, when compiling or at run time (details: tests/test_item_marks.py)
        for old_feature, old_behaviour, news in (
                ("types.subrange.out_of_range_error", "types.subrange.out_of_range_assignment",
                 ["types.subrange.constant_value_out_of_range", "types.subrange.runtime_value_out_of_range"]),
                ("operators.array_access.computed_out_of_range_error", "operators.array_access.runtime_out_of_range",
                 ["operators.array_access.runtime_subscript_out_of_range"])):
            self.assertNotIn(old_feature, self.items)
            self.assertNotIn(old_behaviour, self.items)
            for new in news:
                b = self.items[new]
                self.assertEqual((b["kind"], b["basis"], b["rows"]), ("feature", "standard", []))
                self.assertNotIn("choices", b)
                self.assertNotIn("conforming", b)
                self.assertIn("is an error (when compiling or at run time)", b["criterion_en"])
                self.assertTrue(b["title_en"].startswith("Error when"), new)

    def test_overloaded_name_item(self):
        it = self.items["stdfunc.numeric.common.overloaded_names"]
        self.assertEqual((it["kind"], it["basis"], it["rows"]), ("feature", "standard", [{"row": "stdfunc.numeric.common.overloaded_names"}]))

    def test_tree_validates(self):
        _tree, findings = load_tree(helpers.REPO)
        self.assertEqual(findings, [])


class DerivationTest(unittest.TestCase):
    """Derivation on the real rows and items with test products."""

    def _tree(self, products):
        tmp = helpers.new_tmp()
        tree = os.path.join(tmp, "tree")
        for d in ("spec", "items", "policy", "schema"):
            shutil.copytree(os.path.join(helpers.REPO, d), os.path.join(tree, d))
        areas = {}
        for iid in {i for st in products.values() for i in st}:
            areas.setdefault(iid.split(".")[0], set()).add(iid)
        for pid, statements in products.items():
            helpers.save(os.path.join(tree, "products", pid + ".json"), {
                "id": pid, "vendor": "Demo Vendor", "name": "Demo " + pid, "short_name": pid[5:],
                "aliases": [], "st_name": None, "based_on": None, "url": None,
                "variants": [{"id": "default", "name": "Default"}], "default_variant": "default",
                "versions": [{"id": "1.0", "date": "2025-01"}]})
            by_area = {}
            for iid, st in statements.items():
                body = {"src": [{"ref": "s1"}]}
                body.update({"value": st[1:]} if st.startswith("=") else {"status": st})
                by_area.setdefault(iid.split(".")[0], {})[iid] = body
            for area, sts in by_area.items():
                helpers.save(os.path.join(tree, "support", pid, area + ".json"),
                             {"product": pid, "area": area, "sources": SRC, "statements": sts})
        return tree

    def _states(self, products, rows):
        tree = self._tree(products)
        try:
            t, findings = load_tree(tree)
            self.assertEqual(findings, [])
            states = derive.effective_states(t)
            return {pid: {rid: states[pid]["default"]["rows"][rid].state for rid in rows} for pid in products}
        finally:
            helpers.cleanup(tree)

    def test_mirror_pairs_follow_one_statement(self):
        products = {"demo-yes": {"types.reference.ref_to": "yes", "operators.dereference.read_write": "yes",
                                 "stdfunc.conversion.naming.typed_form": "yes"},
                    "demo-no": {"types.reference.ref_to": "no", "operators.dereference.read_write": "no",
                                "stdfunc.conversion.naming.typed_form": "no"}}
        rows = ("types.reference.ref_to_type", "types.reference.declaring_ref_to_type", "operators.dereference.caret_in_expression", "operators.dereference.reading_through_reference", "stdfunc.conversion.naming.type_specific_word_to_int", "stdfunc.conversion.naming.both_types_int_to_real")
        got = self._states(products, rows)
        self.assertEqual(got["demo-yes"], {r: "yes" for r in rows})
        self.assertEqual(got["demo-no"], {r: "no" for r in rows})

    def test_t21_1b_and_t22_1b(self):
        """stdfunc.conversion.naming.result_type_only has two more items (rounding, string notation; change 6 deferred). One statement on the
        overloaded form decides stdfunc.conversion.naming.overloaded_to_int; stdfunc.conversion.naming.result_type_only stays unknown until the other two are stated too.
        S73: the rounding item has a part for lreal (round_half_even_lreal) and the string notation item a part for
        the conversion from a string (from_string), both on the same row: they are stated too."""
        one = {"stdfunc.conversion.naming.overloaded_form": "yes"}
        three = dict(one, **{"stdfunc.conversion.numeric.round_half_even": "yes",
                             "stdfunc.conversion.numeric.round_half_even_lreal": "yes",
                             "stdfunc.conversion.errors.string_representation": "yes",
                             "stdfunc.conversion.errors.from_string": "yes"})
        got = self._states({"demo-one": one, "demo-three": three}, ("stdfunc.conversion.naming.overloaded_to_int", "stdfunc.conversion.naming.result_type_only"))
        self.assertEqual(got["demo-one"], {"stdfunc.conversion.naming.overloaded_to_int": "yes", "stdfunc.conversion.naming.result_type_only": "unknown"})
        self.assertEqual(got["demo-three"], {"stdfunc.conversion.naming.overloaded_to_int": "yes", "stdfunc.conversion.naming.result_type_only": "yes"})

    def test_var_public_read_only_product(self):
        products = {"demo-readonly": {"pou.function_block_member_access.var_public_read": "yes",
                                      "pou.function_block_member_access.var_public_write": "no"},
                    "demo-noread": {"pou.function_block_member_access.var_public_read": "no"}}
        got = self._states(products, ("pou.function_block_member_access.var_public_read",))
        self.assertEqual(got, {"demo-readonly": {"pou.function_block_member_access.var_public_read": "yes"}, "demo-noread": {"pou.function_block_member_access.var_public_read": "no"}})

    def test_this_items(self):
        allyes = {i: "yes" for i in THIS_CLASS + THIS_FB}
        onenot = dict(allyes, **{"oop.method.this.value.class": "no", "oop.method.this.variable.fb": "no"})
        got = self._states({"demo-all": allyes, "demo-one": onenot}, ("oop.method.this_in_class", "oop.method.this_in_fb"))
        self.assertEqual(got, {"demo-all": {"oop.method.this_in_class": "yes", "oop.method.this_in_fb": "yes"},
                               "demo-one": {"oop.method.this_in_class": "partial", "oop.method.this_in_fb": "partial"}})


if __name__ == "__main__":
    unittest.main()
