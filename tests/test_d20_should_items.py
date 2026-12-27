"""Items added from the checked "should" proposals of the page-by-page review (1,255 -> 1,395 items).

- every added id is pinned with its kind, basis, restriction mark and rows, so a later accidental removal or
  change fails here;
- they use existing section keys only (no new section), and no id of the history is used again;
- behaviour items have no rows; the ones with choices and a criterion name every choice in both criteria; the
  three with a conforming list became yes/no items in S74 (tests/test_item_marks.py LATER_CONFORMING);
- the proposals that were left out (refuted, duplicate, resting on a reading of a damaged figure or on a sentence
  of the 3rd edition only, or needing a new section) have no item;
- where the item follows edition 4 and edition 3 differs, the criterion states the edition 4 behaviour without an
  edition word (D68; earlier an edition note was kept in the criterion).
"""

import unittest

from tests import helpers
from tools.compat.validate import load_tree

# id -> kind (F feature, B behaviour), basis (S standard, I implementer specific), R restriction; then the rows
ADDED = {
    "common.comment.nested_paren_star": "FS common.comment.nested_paren_star",
    "common.comment.nested_slash_star": "FS common.comment.nested_slash_star",
    "types.character.char_literal_typed": "FS types.elementary.char_literal_typed",
    "types.character.wchar_literal_typed": "FS types.elementary.wchar_literal_typed",
    "types.character.wchar_literal_typed_single": "FS types.elementary.wchar_literal_typed_single",
    "types.real.denormal": "BI ",
    "types.bool.literal_zero_one": "FS types.bool.literal_zero_one",
    "types.duration.most_significant_overflow": "FS types.duration.prefix_t_lt",
    "types.string.char_access": "FS ",
    "types.string.literal_typed_wstring_single": "FS types.string.literal_typed_wstring_single",
    "types.string.literal_dquote_in_single": "FS types.string.literal_dquote_in_single",
    "types.string.literal_quote_in_double": "FS types.string.literal_quote_in_double",
    "variables.initial_value.constant_expression": "FS variables.initial_value.constant_expression",
    "variables.initial_value.type_constant_expression": "FS variables.initial_value.type_constant_expression",
    "variables.var.max_variables": "BI ",
    "variables.var_in_out.constant_rejected": "FSR ",
    "variables.var_in_out.caller_input_rejected": "FSR ",
    "variables.var_external.in_resource": "FS variables.var_external.in_resource",
    "variables.var_external.constant_in_resource": "FS variables.var_external.constant_in_resource",
    "variables.var_global.located": "FS variables.var_global.located",
    "variables.at.bit_without_size": "FS variables.at.bit_without_size",
    "variables.at.user_type": "FS ",
    "variables.edge.program_r_edge": "FS variables.edge.program_r_edge",
    "variables.edge.program_f_edge": "FS variables.edge.program_f_edge",
    "variables.retain.retain_input_fb": "FS variables.retain.retain_input_fb",
    "variables.retain.retain_output_fb": "FS variables.retain.retain_output_fb",
    "variables.retain.non_retain_input_fb": "FS variables.retain.non_retain_input_fb",
    "variables.retain.non_retain_output_fb": "FS variables.retain.non_retain_output_fb",
    "variables.retain.retain_input_program": "FS variables.retain.retain_input_program",
    "variables.retain.retain_output_program": "FS variables.retain.retain_output_program",
    "variables.retain.non_retain_input_program": "FS variables.retain.non_retain_input_program",
    "variables.retain.non_retain_output_program": "FS variables.retain.non_retain_output_program",
    "variables.retain.retain_instance_fb": "FS variables.retain.retain_instance_fb",
    "variables.retain.non_retain_instance_fb": "FS variables.retain.non_retain_instance_fb",
    "variables.retain.retain_instance_program": "FS variables.retain.retain_instance_program",
    "variables.retain.non_retain_instance_program": "FS variables.retain.non_retain_instance_program",
    "variables.retain.var_global": "FS ",
    "variables.retain.unqualified_warm_restart": "BI ",
    "variables.en_eno.outside_call_rejected": "FSR ",
    "types.named_value.default_first_value": "FS ",
    "types.named_value.initial_value": "FS types.named_value.initial_value",
    "types.struct.member_initial_value": "FS types.struct.member_initial_value",
    "types.struct.fb_member": "FS types.struct.fb_member",
    "types.struct.fb_member_initial_value": "FS types.struct.fb_member_initial_value",
    "types.struct.different_type_rejected": "FSR ",
    "types.struct_absolute_location.partly_specified": "FS types.struct_absolute_location.partly_specified",
    "types.struct_absolute_location.partly_specified_init": "FS types.struct_absolute_location.partly_specified_init",
    "types.subrange.default_lower_limit": "FS ",
    "types.subrange.initial_value": "FS types.subrange.initial_value",
    "types.reference.initial_value": "FS types.reference.initial_value",
    "types.reference.ref_of_temp_error": "FSR ",
    "types.array.fb_element": "FS types.array.fb_element",
    "types.array.fb_element_initial_value": "FS types.array.fb_element_initial_value",
    "types.array.constant_bounds": "FS ",
    "types.array.type_initial_value": "FS types.array.type_initial_value",
    "types.array.assignment_compatibility": "BI ",
    "types.array_init.fewer_values": "FS types.array_init.element_initial_values",
    "types.array_init.excess_values": "FS types.array_init.element_initial_values",
    "types.array_init.list_repetition": "FS types.array_init.element_initial_values",
    "types.array_variable_length.function_input": "FS ",
    "scope.identifier.external_constant_function": "FS scope.identifier.external_constant_function",
    "operators.precedence.max_expression_length": "BI ",
    "operators.array_access.array_of_array": "FS ",
    "operators.dereference.multiple": "FS ",
    "operators.expt.zero_negative_exponent": "BI ",
    "operators.comparison.bit_string": "FS ",
    "operators.comparison.date_time": "FS ",
    "operators.partial_access.direct_variable_rejected": "FSR ",
    "statements.case.duration_selector": "FS statements.case.case_statement",
    "statements.for.mixed_integer_types_rejected": "FSR ",
    "statements.while.no_termination_error": "BS ",
    "statements.return.no_result_assigned": "BS ",
    "namespace.declaration.mixed_nesting": "FS namespace.declaration.mixed_nesting",
    "namespace.name_resolution.using_list": "FS ",
    "namespace.name_resolution.parent_unqualified": "FS ",
    "config.task.priority_zero_highest": "FS ",
    "config.task.program_without_task": "FS config.program_instance.program_without_task",
    "config.task.non_preemptive": "FS config.task.non_preemptive",
    "config.task.preemptive": "FS config.task.preemptive",
    "config.task.program_input_from_direct": "FS config.program_instance.program_input_from_direct",
    "config.task.program_output_to_direct": "FS config.program_instance.program_output_to_direct",
    "config.task.no_resource": "FS ",
    "config.task.max_tasks": "BI ",
    "config.task.interval_resolution": "BI ",
    "config.task.deadline_overrun": "BI ",                  # standard until S65 (the page calls it implementation-dependent)
    "config.var_config.struct_member": "FS config.var_config.struct_member",
    "config.var_config.forbidden_sections_rejected": "FSR ",
    "pou.function.no_result_in_expression_rejected": "FSR ",
    "pou.function_block.instance_initial_values": "FS pou.function_block.instance_initial_values",
    "pou.function_block_declaration.instance_in_var_temp_rejected": "FSR ",
    "pou.function_block_call.fb_input_member_read": "FS pou.function_block_call.fb_input_member_read",
    "pou.function_block_call.fb_in_out_called": "FS pou.function_block_call.fb_in_out_called",
    "pou.function_block_call.fb_external_called": "FS pou.function_block_call.fb_external_called",
    "pou.function_block_call.fb_input_call_rejected": "FSR ",
    "pou.function_block_member_access.var_private": "FS pou.function_block_member_access.var_private",
    "pou.function_block_member_access.var_internal": "FS pou.function_block_member_access.var_internal",
    "pou.function_block_member_access.var_protected": "FS pou.function_block_member_access.var_protected",
    "pou.program.var_input_initial": "FS pou.program.var_input_initial",
    "pou.program.var_output_initial": "FS pou.program.var_output_initial",
    "pou.program.var_temp_initial": "FS pou.program.var_temp_initial",
    "oop.member_variable.var_external": "FS oop.member_variable.var_external",
    "oop.member_variable.var_external_constant": "FS oop.member_variable.var_external_constant",
    "oop.member_variable.retain": "FS oop.member_variable.retain",
    "oop.member_variable.non_retain": "FS oop.member_variable.non_retain",
    "oop.member_variable.redeclared_in_child_rejected": "FSR ",
    "oop.member_variable.constant_with_access_specifier": "FS ",
    "oop.method.override_without_base_rejected": "FSR ",
    "oop.method.recursion": "BI ",
    "oop.property.type_mismatch_rejected": "FSR ",
    "oop.property.method_call_syntax_rejected": "FSR ",
    "oop.property.set_name_assignment_rejected": "FSR ",
    "oop.inheritance_and_interface.signature_mismatch_rejected": "FSR ",
    "oop.inheritance_and_interface.interface_equality": "FS ",
    "oop.assignment_attempt.interface_to_reference": "FS oop.assignment_attempt.references",
    "oop.function_block.method_private": "FS oop.function_block.method_private",
    "oop.function_block.method_internal": "FS oop.function_block.method_internal",
    "oop.function_block.method_protected": "FS oop.function_block.method_protected",
    "oop.function_block.implements_several": "FS oop.function_block.implements_several",
    "oop.function_block.interface_variable": "FS oop.function_block.interface_variable",
    "oop.function_block.abstract": "FS oop.function_block.abstract",
    "oop.function_block.polymorphism_in_out.equal": "FS oop.function_block.polymorphism_in_out.equal",
    "oop.function_block.polymorphism_in_out.compatible": "FI oop.function_block.polymorphism_in_out.compatible",
    "oop.function_block.polymorphism_reference.equal": "FS oop.function_block.polymorphism_reference.equal",
    "oop.function_block.polymorphism_reference.compatible": "FS oop.function_block.polymorphism_reference.compatible",
    "stdfunc.conversion.naming.bcd_invalid_digit": "BI ",
    "stdfunc.conversion.naming.int_to_bcd_too_many_digits": "BI ",
    "stdfunc.conversion.naming.int_to_bcd_negative": "BI ",
    "stdfunc.conversion.string.string_to_array_of_byte": "FS stdfunc.conversion.string.string_to_array_of_byte",
    "stdfunc.conversion.string.wstring_to_array_of_byte": "FS stdfunc.conversion.string.wstring_to_array_of_byte",
    "stdfunc.conversion.string.ustring_to_array_of_byte": "FS stdfunc.conversion.string.ustring_to_array_of_byte",
    "stdfunc.conversion.string.array_of_byte_to_string": "FS stdfunc.conversion.string.array_of_byte_to_string",
    "stdfunc.conversion.string.array_of_byte_to_wstring": "FS stdfunc.conversion.string.array_of_byte_to_wstring",
    "stdfunc.conversion.string.array_of_byte_to_ustring": "FS stdfunc.conversion.string.array_of_byte_to_ustring",
    "stdfunc.arithmetic.extensible.formal_input_names": "FS stdfunc.arithmetic.extensible.addition/n",
    "stdfunc.arithmetic.extensible.max_inputs": "BI ",
    "stdfunc.mux.omitted_inputs": "FS stdfunc.mux.function",
    "stdfunc.len.len_max": "FS stdfunc.len.len_max",
    "stdfunc.len.len_code_unit": "FS stdfunc.len.len_code_unit",
    "stdfunc.lower_upper_bound.dim_out_of_range": "BS ",
    "stdfunc.endian.unlisted_members": "FS ",
}
# added items per page (index 593 -> 693, oo 100 -> 124, stdpou 562 -> 578); since S65 index 99 (two deleted, and
# oop.method.recursion moved to pou.function on index) and oo 23
PER_PAGE = {"index": 99, "oo": 23, "stdpou": 16}
# proposals left out: no item under these ids (and none under the id the decision file R18-1 gave the merged
# proposal for row scope.identifier.external_constant_function, which is scope.identifier.external_constant_function)
LEFT_OUT = [
    "types.string.length_parentheses", "types.reference.in_out_rejected", "statements.for.final_value_at_type_max",
    "stdfunc.conversion.bit_numeric.real_bits_or_value", "variables.at.direct_in_body",
    "expressions.type_conversion.implicit.date_time_to_long",
    "stdfunc.comparison.char_as_string", "pou.function_declaration.var_external_constant",
]
# where editions 3 and 4 differ the data follows edition 4; the criterion states that behaviour (a part of it is
# pinned here) and names no edition
EDITION_4_ITEMS = {"types.reference.ref_of_temp_error": ("r := ref(t); で入れるとエラーになる",
                                                         "with r := ref(t); is an error")}
SECTIONS_BEFORE = 184
# sections added later, each by moving existing items into it (rename-item --section): the configuration chapter
SECTIONS_ADDED_LATER = ["config.configuration", "config.resource", "config.program_instance",
                        # S75: new items for a page heading that had none (removed from spec/headings-without-items.json)
                        "config.var_access",
                        # S110: new items for elements of the language that had no section
                        "config.synchronization", "types.unicode_string", "stdfunc.assert"]


def parse(spec):
    head, _, rows = spec.partition(" ")
    kind = {"F": "feature", "B": "behavior"}[head[0]]
    basis = {"S": "standard", "I": "implementer_specific"}[head[1]]
    out = []
    for r in filter(None, rows.split(",")):
        row, _, aspect = r.partition("/")
        out.append({"row": row, "aspect": aspect} if aspect else {"row": row})
    return kind, basis, head.endswith("R"), out


# Three of the added items asked two things and were split later, each part answerable by one program
# (docs/judging.md: an item asks one thing): old id -> the current ids with their pinned kind, basis and rows. The
# build warning that the standard requires is a second kind of result and has no table row of its own.
SPLIT_LATER = {
    "types.duration.most_significant_overflow": {"types.duration.most_significant_overflow_time": "FS types.duration.prefix_t_lt",
                                                 "types.duration.most_significant_overflow_ltime": "FS types.duration.prefix_t_lt"},
    "types.array_init.fewer_values": {"types.array_init.fewer_values_filled": "FS types.array_init.element_initial_values",
                                      "types.array_init.fewer_values_warning": "FS "},
    "types.array_init.excess_values": {"types.array_init.excess_values_ignored": "FS types.array_init.element_initial_values",
                                       "types.array_init.excess_values_warning": "FS "},
}
# Added items moved later to a new section of the configuration chapter (rename-item --section): old id -> new id;
# kind, basis and rows stay as pinned in ADDED.
MOVED_LATER = {
    "config.task.program_without_task": "config.program_instance.program_without_task",
    "config.task.program_input_from_direct": "config.program_instance.program_input_from_direct",
    "config.task.program_output_to_direct": "config.program_instance.program_output_to_direct",
    "config.task.no_resource": "config.configuration.no_resource",
    # S65: moved to the section whose page explains them, or renamed to match what they ask (rename-item)
    "variables.var_global.located": "variables.at.located",
    "variables.var_in_out.caller_input_rejected": "pou.parameter_passing.input_to_in_out_rejected",
    "variables.at.user_type": "variables.at.array",
    "types.array.constant_bounds": "operators.array_access.constant_bounds",
    "pou.function.no_result_in_expression_rejected": "pou.function_declaration.no_result_in_expression_rejected",
    "pou.function_block_call.fb_input_member_read": "pou.function_block_declaration.fb_input_member_read",
    "pou.function_block_call.fb_in_out_called": "variables.var_in_out.fb_in_out_called",
    "pou.function_block_call.fb_external_called": "pou.function_block_declaration.fb_external_called",
    "pou.function_block_call.fb_input_call_rejected": "pou.function_block_declaration.fb_input_call_rejected",
    "oop.method.recursion": "pou.function.method_recursion",
    "oop.function_block.method_private": "oop.method.private_fb",
    "oop.function_block.method_internal": "oop.method.internal_fb",
    "oop.function_block.method_protected": "oop.method.protected_fb",
    "oop.function_block.implements_several": "oop.inheritance_and_interface.implements_several.fb",
    "oop.function_block.interface_variable": "oop.inheritance_and_interface.interface_variable.fb",
    "oop.function_block.abstract": "oop.method.abstract_fb",
    "oop.function_block.polymorphism_in_out.equal": "oop.inheritance_and_interface.polymorphism_in_out.fb_equal",
    "oop.function_block.polymorphism_in_out.compatible":
        "oop.inheritance_and_interface.polymorphism_in_out.fb_compatible",
    "oop.function_block.polymorphism_reference.equal": "oop.inheritance_and_interface.polymorphism_reference.fb_equal",
    "oop.function_block.polymorphism_reference.compatible":
        "oop.inheritance_and_interface.polymorphism_reference.fb_compatible",
    # S73: operation items moved from types to operators (rename-item)
    "types.real.denormal": "operators.mul_div_mod.denormal",
}
# Added items deleted later (S65): the grammar of a resource has no var_external; their rows belong to the items of a
# global variable of a resource, which its POUs use through var_external (S115)
REMOVED_LATER = ["variables.var_external.in_resource", "variables.var_external.constant_in_resource"]
# S74: added behaviour items that became yes/no feature items (basis, restriction mark and rows unchanged): each
# asserts one outcome (s74-log-A, s74-log-B)
YES_NO_LATER = ["operators.expt.zero_negative_exponent", "statements.while.no_termination_error",
                "statements.return.no_result_assigned", "config.task.deadline_overrun", "pou.function.method_recursion",
                "stdfunc.conversion.naming.bcd_invalid_digit", "stdfunc.conversion.naming.int_to_bcd_too_many_digits",
                "stdfunc.conversion.naming.int_to_bcd_negative", "stdfunc.lower_upper_bound.dim_out_of_range"]


def current(iid):
    """The current ids of an added id with their specs: the id itself, the parts it was split into, the id it
    was moved to, or none when it was deleted; a behaviour item that became a yes/no item has kind F."""
    if iid in REMOVED_LATER:
        return {}
    if iid in MOVED_LATER:
        got = {MOVED_LATER[iid]: ADDED[iid]}
    else:
        got = SPLIT_LATER.get(iid, {iid: ADDED[iid]})
    return {i: "F" + s[1:] if i in YES_NO_LATER else s for i, s in got.items()}


class AddedItemsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tree, cls.findings = load_tree(helpers.REPO)

    def test_every_added_item_is_there_as_pinned(self):
        self.assertEqual(self.findings, [])
        self.assertEqual(len(ADDED), 140)
        for old, parts in SPLIT_LATER.items():
            self.assertNotIn(old, self.tree.items, old)
            self.assertEqual(self.tree.history.resolve("item", old), (list(parts), False), old)
        for old, new in MOVED_LATER.items():
            self.assertNotIn(old, self.tree.items, old)
            self.assertEqual(self.tree.history.resolve("item", old), ([new], False), old)
        pinned = {i: s for a in ADDED for i, s in current(a).items()}
        self.assertEqual(len(pinned), 141)                      # 143 before the two deletions of S65
        for old in REMOVED_LATER:
            self.assertNotIn(old, self.tree.items, old)
        for iid, spec in pinned.items():
            kind, basis, restriction, rows = parse(spec)
            it = self.tree.items.get(iid)
            self.assertIsNotNone(it, iid)
            self.assertEqual((it["kind"], it["basis"], it.get("restriction", False), it["rows"]),
                             (kind, basis, restriction, rows), iid)
            self.assertTrue(iid.startswith(it["section"] + "."), iid)
            self.assertFalse(self.tree.history.is_old("item", iid), iid)
            for seg in iid.split("."):
                self.assertLessEqual(len(seg), 32, iid)
            if kind == "feature":
                self.assertLessEqual(len(it["criterion"]), 200, iid)
                self.assertLessEqual(len(it["criterion_en"]), 200, iid)
            if restriction:
                self.assertRegex(it["criterion"], "拒否される|エラーになる", iid)
                self.assertRegex(it["criterion_en"], "rejected|is an error", iid)
        pages = {}
        for iid in ADDED:
            if iid in REMOVED_LATER:
                continue
            p = self.tree.items[next(iter(current(iid)))]["page"]
            pages[p] = pages.get(p, 0) + 1
        self.assertEqual(pages, PER_PAGE)
        self.assertEqual(len(self.tree.items), 2160)  # S119: - 1 merged, - 2 deleted; S116: - 5 merged, - 3 deleted; S115: - 1 (var_external in a resource); S110: + 20 items; S80: + 4 attribute items, - 2 merged; S76: + 2 character range items; S75: + 3 by the split of the method result type range, + 5 var_access items, + 1 access specifier before constant; S74: - 12 merged, + 31 split parts, + 15 new; S73c: + 4 default protected items, + 3 bcd input widths, + 3 by the split of the function result type range; S73b: + 5 split parts; S73: + 25 initial value items, + 179 parts of split items, + 4 - 2 by split-item; S72: + 8 function block versions of class items, + 2 meaning items; S68: + 197 meaning items (`_any_form`); S65: - 2 deleted, + 21 items for what the pages explain; before: 1,395 after this batch, + 106 from later splits, + 7 unary +/- by type, + 28 comparison by type, + 16 var_temp / var_in_out by type, + 19 arithmetic by type, + 18 case / while / repeat, len / find and endianness by type, + 14 owner answers (D65), + 17 assignment by type and implicit conversions - 3 merged (D58), + 2 result type ranges (D54), + 11 remaining types and constants items (D67)

    def test_no_new_section_and_the_left_out_proposals_have_no_item(self):
        sections = {it["section"] for it in self.tree.items.values()}
        self.assertEqual(len(sections), SECTIONS_BEFORE + len(SECTIONS_ADDED_LATER))
        self.assertLessEqual(set(SECTIONS_ADDED_LATER), sections)
        now = {i for a in ADDED for i in current(a)}
        added_sections = {self.tree.items[i]["section"] for i in now}
        others = {it["section"] for i, it in self.tree.items.items() if i not in now}
        self.assertEqual(added_sections - others, set())             # every added item joins an existing section
        for iid in LEFT_OUT:
            self.assertNotIn(iid, self.tree.items, iid)

    def test_behaviour_items_and_edition_4_items(self):
        behaviour = [i for a in ADDED for i in current(a) if self.tree.items[i]["kind"] == "behavior"]
        self.assertEqual(len(behaviour), 8)                          # 17 until S74, 9 of them now yes/no items
        # the three with a conforming list (until S74) assert the error, when compiling or at run time
        for iid in ("statements.return.no_result_assigned", "statements.while.no_termination_error",
                    "stdfunc.lower_upper_bound.dim_out_of_range"):
            it = self.tree.items[iid]
            self.assertEqual((it["kind"], it.get("choices"), it.get("conforming")), ("feature", None, None), iid)
            self.assertIn("コンパイル時でも実行時でもよい", it["criterion"], iid)
            self.assertRegex(it["criterion_en"], r"\((when compiling|at compile time) or at run time", iid)
        for iid in behaviour:
            it = self.tree.items[iid]
            self.assertEqual(it["rows"], [], iid)
            if "choices" in it and "criterion" in it:
                for c in it["choices"]:                              # the criterion says which value is which
                    self.assertIn(c, it["criterion"], iid)
                    self.assertIn(c, it["criterion_en"], iid)
        for iid, (ja, en) in EDITION_4_ITEMS.items():
            self.assertIn(ja, self.tree.items[iid]["criterion"])
            self.assertIn(en, self.tree.items[iid]["criterion_en"])
            for key in ("criterion", "criterion_en"):
                self.assertNotRegex(self.tree.items[iid][key], r"3rd|4th|第 ?[34] ?版|[Ee]dition", (iid, key))
        # the operator form of expt with base 0 and a negative exponent beside its function form; S73b: the
        # function form (no "other" choice) became the feature "is an error"; S74: the operator form too (until S74
        # the choices error / infinity / other)
        for iid in ("operators.expt.zero_negative_exponent",
                    "stdfunc.arithmetic.non_extensible.expt_zero_negative_exponent"):
            it = self.tree.items[iid]
            self.assertEqual(it["kind"], "feature", iid)
            self.assertNotIn("choices", it, iid)
            self.assertIn("エラー", it["criterion"], iid)
            self.assertIn("is an error", it["criterion_en"], iid)


if __name__ == "__main__":
    unittest.main()
