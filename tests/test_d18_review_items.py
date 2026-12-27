"""Items added and corrected after the page-by-page review of the items.

- the items outside IEC 61131-3 (basis extension) added here, and the new sections that hold most of them;
- the wrong items whose kind or meaning changed got new ids through rename-item / split-item, so the old ids
  resolve through spec/renames.json and are not used again;
- the criteria state the behaviour that the data follows (edition 4 where editions 3 and 4 differ) without an
  edition word (D68; earlier the edition differences were named in the criterion).
"""

import unittest

from tests import helpers
from tools.compat.validate import load_tree

# items outside the standard (basis extension) added in this batch: id -> kind
EXTENSION_ADDED = {
    "common.conditional_compilation.defined_name": "feature",
    "common.conditional_compilation.value_condition": "feature",
    "namespace.name_resolution.gvl_qualified": "feature",
    "namespace.name_resolution.leading_dot_global": "feature",
    "operators.dereference.isvalidref": "feature",
    "operators.logical_and_or_xor.and_then": "feature",
    "operators.logical_and_or_xor.or_else": "feature",
    "operators.sizeof.variable": "feature",
    # S74: pou.generic_parameter.function_input and types.pointer.dynamic_allocation were split (split-item)
    "pou.generic_parameter.function_input_any_num": "feature",
    "pou.generic_parameter.function_input_any": "feature",
    "pou.generic_parameter.function_input_variant": "feature",
    "statements.exception.finally": "feature",
    "statements.exception.try_catch": "feature",
    # the jump itself is outside the standard, so where it may go is not implementer specific either (a behaviour
    # item with the choices error / allowed / other until S74; now a yes/no item that asks for the jump)
    "statements.jump.into_block": "feature",
    "statements.jump.label_jump": "feature",
    "types.pointer.address_operator": "feature",
    "types.pointer.declaration": "feature",
    "types.pointer.dynamic_allocate": "feature",
    "types.pointer.dynamic_release": "feature",
    "types.union.declaration": "feature",
}
EXTENSION_BEFORE = 21          # feature items with basis extension before this batch (no behaviour item had it)
EXTENSION_LATER = 21           # S80: + persistent, - access_specifier_before_constant (implementer_specific); S75: + oop.member_variable.access_specifier_before_constant; S74: + pou.function_declaration.overloading, - variables.var_external.omitted (merged into scope.identifier.global_needs_external, basis standard); the split parts of this batch's items are in EXTENSION_ADDED; S72: + types.named_value.without_base_type_any_form; S65: types.array.direct_nesting, pou.function_block_member_access.en_eno_member; S66: variables.var_external.omitted; S67: var_external.retain, constant.on_var_output / on_var_in_out / on_var_temp, retain.retain_var_temp, and their 5 meaning items; S68: the 4 meaning items of extension items (config.var_config.percent_star, pou.function_declaration.fb_instance_in_function, types.struct_absolute_location.full_address, types.array.direct_nesting); S73: the split parts operators.ref.target_struct_member, operators.ref.target_fb_instance
# new sections (headings with these keys are added to the manuscript of the page) -> items in file order
NEW_SECTIONS = {
    "common.conditional_compilation": ["common.conditional_compilation.defined_name",
                                       "common.conditional_compilation.value_condition",
                                       "common.conditional_compilation.syntax"],
    "types.union": ["types.union.declaration"],
    "types.pointer": ["types.pointer.declaration", "types.pointer.address_operator",
                      "types.pointer.dynamic_allocate", "types.pointer.dynamic_release"],
    "pou.generic_parameter": ["pou.generic_parameter.function_input_any_num", "pou.generic_parameter.function_input_any",
                              "pou.generic_parameter.function_input_variant"],
    "operators.sizeof": ["operators.sizeof.variable"],
    "statements.jump": ["statements.jump.label_jump", "statements.jump.into_block"],
    "statements.exception": ["statements.exception.try_catch", "statements.exception.finally"],
}
# old id -> new ids, with the kind before and after (rename-item, and split-item for using_not_nested)
RENAMED = {
    "variables.var_input_var_output.input_assignment": (["variables.var_input_var_output.input_assignment_error"],
                                                         "behavior", "feature"),
    "types.array_variable_length.fb_input_output": (["types.array_variable_length.fb_input_output_rejected"],
                                                     "feature", "feature"),
    "scope.name_conflict.method_temp_shadowing": (["scope.name_conflict.method_var_same_name_rejected"],
                                                  "behavior", "feature"),
    "statements.case.duplicate_labels": (["statements.case.duplicate_labels_first_clause"], "behavior", "feature"),
    # S74: the behaviour item became a restriction item again (it asserts the error)
    "statements.for.bounds_evaluated_once": (["statements.for.final_value_modified"], "feature", "feature"),
    "pou.function_block_member_access.in_out_access": (
        ["pou.function_block_member_access.in_out_access_specifier_rejected"], "behavior", "feature"),
    "namespace.name_resolution.using_not_nested": (["namespace.name_resolution.using_not_nested_unqualified",
                                                    "namespace.name_resolution.using_nested_qualified"],
                                                   "feature", "feature"),
}


class ReviewBatchTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tree, findings = load_tree(helpers.REPO)
        assert findings == [], findings

    def test_items_outside_the_standard(self):
        items = self.tree.items
        for iid, kind in EXTENSION_ADDED.items():
            it = items[iid]
            self.assertEqual((it["kind"], it["basis"], it["page"], it["rows"]), (kind, "extension", "index", []), iid)
            self.assertNotIn("restriction", it, iid)
            self.assertNotIn("conforming", it, iid)
            self.assertIn("criterion", it, iid)
        extension = sorted(i for i, it in items.items() if it["basis"] == "extension")
        self.assertEqual(len(extension), EXTENSION_BEFORE + len(EXTENSION_ADDED) + EXTENSION_LATER)
        # S74: the only behaviour item with basis extension became a yes/no item ("allowed": the jump builds and runs)
        self.assertEqual(sorted(i for i in extension if items[i]["kind"] == "behavior"), [])
        self.assertNotIn("choices", items["statements.jump.into_block"])
        self.assertIn("ビルドでき、そのラベルから実行が続く", items["statements.jump.into_block"]["criterion"])

    def test_new_sections_and_their_page(self):
        items = self.tree.items
        for key, ids in NEW_SECTIONS.items():
            got = [i for i in self.tree.item_order if items[i]["section"] == key]
            self.assertEqual(got, ids, key)
            self.assertEqual({items[i]["page"] for i in ids}, {"index"}, key)
            self.assertFalse(self.tree.history.is_old("section", key), key)
        # the only item of the new sections that is not outside the standard is the form of the pragma, which the
        # standard leaves to the implementer (common.pragma.syntax is the neighbour)
        inside = [i for ids in NEW_SECTIONS.values() for i in ids if items[i]["basis"] != "extension"]
        self.assertEqual(inside, ["common.conditional_compilation.syntax"])
        self.assertEqual(items["common.conditional_compilation.syntax"]["basis"], "implementer_specific")

    def test_changed_kind_or_meaning_got_new_ids(self):
        items, hist = self.tree.items, self.tree.history
        for old, (news, kind_before, kind_after) in RENAMED.items():
            self.assertNotIn(old, items)
            self.assertEqual(hist.resolve("item", old), (news, False), old)
            for new in news:
                self.assertFalse(hist.is_old("item", new), new)
            self.assertEqual(items[news[0]]["kind"], kind_after, old)
        # restrictions say "is rejected" or "is an error" and refer to no row
        for old, (news, _b, _a) in RENAMED.items():
            for new in news:
                if items[new].get("restriction"):
                    self.assertRegex(items[new]["criterion"], "拒否される|エラー", new)
                    self.assertEqual(items[new]["rows"], [], new)
        self.assertNotIn("restriction", items["namespace.name_resolution.using_nested_qualified"])
        self.assertIs(items["namespace.name_resolution.using_not_nested_unqualified"]["restriction"], True)
        # S74: until S74 the choices error / warning / evaluated_once / evaluated_each_pass / other
        self.assertIs(items["statements.for.final_value_modified"]["restriction"], True)
        self.assertIn("とエラーになる", items["statements.for.final_value_modified"]["criterion"])

    def test_edition_differences_without_edition_words(self):
        items = self.tree.items
        overloading = ("time と ltime のオーバーロードでもよい", "an overloading on time and ltime also counts")
        for iid, ja, en in (
                ("namespace.name_resolution.using_nested_qualified", "B.x と書いて使える", "can be used as B.x"),
                # S74: a yes/no item that asserts the error (it said what IEC 61131-3 gives until S74)
                ("stdfunc.arithmetic.non_extensible.mod_by_zero", "mod(a, b) を実行するとエラー",
                 "mod(a, b) is an error"),
                # split per timer later (tests/test_d22_single_question.py); each part keeps the note
                ("stdfb.timer.variants.plain_tp_time",) + overloading,
                ("stdfb.timer.variants.plain_ton_time",) + overloading,
                ("stdfb.timer.variants.plain_tof_time",) + overloading,
                # S73: split by split-item; S74: the missing-method parts split once more into a class without and
                # with abstract, so the note "an abstract class must declare it too" became an item of its own
                ("oop.inheritance_and_interface.implements_one.abstract_class_missing_rejected",
                 "abstract を付けたクラス C が implements I のとき、I のメソッドを C で宣言しないとエラー",
                 "With an abstract class C that implements I, not declaring a method of I in C is an error"),
                ("oop.interface_inheritance.abstract_unimplemented_rejected",
                 "J を実装する abstract のクラスが I のメソッドを宣言しないとエラー",
                 "an abstract class implementing J that does not declare a method of I is an error")):
            self.assertIn(ja, items[iid]["criterion"], iid)
            self.assertIn(en, items[iid]["criterion_en"], iid)
            for key in ("criterion", "criterion_en"):
                self.assertNotRegex(items[iid][key], r"3rd|4th|第 ?[34] ?版|[Ee]dition", (iid, key))

    def test_plain_names_of_the_timers_and_counters(self):
        # in the 4th edition the plain name is the int form (counters) and the time form (timers)
        items = self.tree.items
        for iid in ("stdfb.ctu.ctu", "stdfb.ctd.ctd", "stdfb.ctud.ctud", "stdfb.ton.ton", "stdfb.tof.tof",
                    "stdfb.tp.tp"):
            self.assertIn("（型名なし）", items[iid]["title"], iid)
            self.assertIn("(plain name)", items[iid]["title_en"], iid)
            self.assertNotIn("overloaded", items[iid]["title_en"], iid)


if __name__ == "__main__":
    unittest.main()
