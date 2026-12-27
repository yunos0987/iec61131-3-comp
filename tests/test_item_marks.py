"""Items that mark a restriction, behaviour items whose value the standard constrains, and behaviours recorded
per operation and per form (docs/judging.md, docs/dist-v1.md).

- restriction: true on a feature item: the criterion is that something the standard forbids is rejected
  (yes = the product rejects it). A no statement needs notes that say what the product does instead
  (status-no-without-notes); partial needs notes on every item (partial-without-notes). The judgment rejects a
  submission with such a finding like any other validation finding; the published item carries the mark.
- conforming on a behaviour item with choices and basis standard: the choices that conform to the standard.
  The build adds conforms (true / false) to the effective state of an entry with a value; behaviour items
  refer to no rows, so nothing is counted. Since S74 no item of the repository has a conforming list (the
  fixture tests the mechanism).
- the out-of-range questions are items per situation (a constant subrange value, a subrange value not known
  when compiling, a subscript not known when compiling); behaviour items with conforming choices until S74, now
  yes/no items that assert the error. Statements and links that use the old ids resolve through
  spec/renames.json, and a statement on a removed feature item is refused with the new ids (it is not
  converted).
- one item asks one thing: every marked item is in the reviewed list RESTRICTIONS below; an item that asked
  both "can be written" and "a wrong use is rejected" keeps its id for the construct (SPLIT_CONSTRUCTS) and a new
  marked item asks for the rejection; a statement on the old id stays on the construct.
- one operation in one form: the real-number cases, the error cases of the arithmetic functions and their
  function forms.
"""

import json
import os
import unittest

from tests import helpers
from tests.p2util import Scenario
from tests.test_p7a_page_changes import real_copy
from tests.test_rename_history_output import build
from tools.compat import derive, history
from tools.compat.validate import load_tree

TESTED = {"s1": {"type": "tested", "version_tested": "1.0", "method": "Compiled a test program"}}
ALPHA = "support/demo-alpha/alpha.json"

SUB_CONST = "types.subrange.constant_value_out_of_range"
SUB_RUN = "types.subrange.runtime_value_out_of_range"
ARR_RUN = "operators.array_access.runtime_subscript_out_of_range"
# old ids of the out-of-range questions -> the items they lead to now (spec/renames.json, chains followed)
OUT_OF_RANGE_OLD = {
    "types.subrange.out_of_range_error": [SUB_CONST, SUB_RUN],
    "types.subrange.out_of_range_assignment": [SUB_CONST, SUB_RUN],
    "types.subrange.out_of_range_detection": [SUB_CONST, SUB_RUN],
    "operators.array_access.computed_out_of_range_error": [ARR_RUN],
    "operators.array_access.runtime_out_of_range": [ARR_RUN],
    "operators.array_access.computed_out_of_range_detection": [ARR_RUN],
}
# item -> the outcome its criterion asserts. Until S74 behaviour items with the choices reported_at_compile_time /
# reported_at_run_time / not_reported and the first two conforming; S74 made them yes/no items that assert what the
# conforming choices said: an error, when compiling or at run time (a compiler that follows the caller's value may
# report it when compiling: also a report of the error)
OUT_OF_RANGE_ITEMS = {
    SUB_CONST: "エラーになる（コンパイル時でも実行時でもよい）",
    SUB_RUN: "エラーになる（コンパイル時でも実行時でもよい）",
    ARR_RUN: "エラーになる（コンパイル時でも実行時でもよい）",
}
# behaviour items with basis standard and conforming added after the page-by-page review: the
# function form of mod and of the bitwise functions is part of the standard function names. (S65 made
# pou.function_block_call.in_out_omitted and config.task.deadline_overrun implementer_specific without a
# conforming list: the standard leaves the omitted var_in_out of an instance call unclear, and calls a missed
# deadline an error without saying how it is reported.) S74 made them yes/no items that assert the conforming
# outcome (item -> the outcome its criterion asserts; the old conforming choice in the comment)
LATER_CONFORMING = {
    "stdfunc.arithmetic.non_extensible.mod_name_call_in_st": "コンパイルできる",          # accepted
    "stdfunc.bitwise_logic.name_call_in_st": "コンパイルできる",                          # accepted
    # added from the checked "should" proposals: the standard calls the outcome an error and leaves the way of
    # reporting it open (reported_at_compile_time, reported_at_run_time)
    "statements.while.no_termination_error": "エラーになる（コンパイル時でも実行時でもよい",
    "statements.return.no_result_assigned": "エラーになる（コンパイル時でも実行時でもよい）",
    "stdfunc.lower_upper_bound.dim_out_of_range": "エラーとして報告される（コンパイル時でも実行時でもよい）",
    # the result type of a method (elementary_and_user_defined) is asked by kind of type since S75, like the
    # function since S73c (tests/test_d54_*)
}

# The reviewed list of restriction items: each criterion asks only that something the standard forbids is
# rejected (or is an error), with no "can be written / works" part (reviewed by reading each criterion).
RESTRICTIONS = sorted("""
common.identifier.invalid_forms_rejected config.var_config.unassigned_error
expressions.type_conversion.implicit.char_sets_rejected expressions.type_conversion.implicit.in_out_rejected
expressions.type_conversion.implicit.narrowing_rejected namespace.access_modifier.element_internal_use_rejected
namespace.access_modifier.internal_namespace_use_rejected namespace.name_resolution.using_not_nested_unqualified
oop.method.final_fb_extends_rejected oop.method.final_override_rejected_fb
oop.function_block.super_call_in_method_rejected oop.inheritance_and_interface.class_extends_fb_rejected
oop.inheritance_and_interface.interface_in_out_rejected oop.inheritance_and_interface.null_interface_call_rejected
oop.inheritance_and_interface.single_inheritance oop.interface_inheritance.base_must_be_interface
oop.member_variable.instance_private_init_rejected
oop.member_variable.internal_access_rejected oop.member_variable.private_access_rejected
oop.member_variable.protected_access_rejected oop.method.abstract_instance_rejected
oop.method.abstract_unimplemented_rejected oop.method.final_class_extends_rejected
oop.method.final_method_override_rejected
oop.method.internal_call_rejected oop.method.override_access_match oop.method.override_required
oop.method.private_call_rejected oop.method.protected_call_rejected
oop.property.one_side_misuse_rejected
operators.array_access.constant_out_of_range_rejected
operators.dereference.null_error operators.member_access.fb_in_out_rejected
operators.member_access.fb_output_write_rejected pou.function_block_member_access.input_read_rejected
pou.function_block_member_access.var_hidden variables.var_temp.fb_member_hidden
pou.function_call.in_out_omitted_rejected pou.program.not_callable scope.identifier.global_needs_external
scope.identifier.local_scope
stdfunc.bit_shift.shl_negative_count_error stdfunc.bit_shift.shr_negative_count_error
stdfunc.bit_shift.rol_negative_count_error stdfunc.bit_shift.ror_negative_count_error
stdfunc.limit.mn_greater_than_mx stdfunc.mux.k_out_of_range stdfunc.string.common.missing_position_error
stdfunc.string.common.mixed_types_error stdfunc.string.common.negative_integer_error
stdfunc.string.common.too_long_error stdfunc.time.common.mixed_sets_rejected
types.bit_string.negative_literal_rejected types.enum.ambiguous_literal_rejected
types.enum.integer_assignment_rejected variables.constant.assignment_error variables.en_eno.no_ref
variables.var_external.constant_mismatch_error variables.var_external.initial_value_error
variables.var_external.missing_global_error variables.var_external.type_mismatch_error
variables.var_global.constant_config_write_rejected variables.var_global.constant_resource_write_rejected
variables.var_in_out.non_variable_rejected
""".split() + [
    # added after the page-by-page review: new items ...
    "expressions.type_conversion.implicit.dint_to_real_rejected",
    "expressions.type_conversion.implicit.signed_unsigned_rejected",
    "oop.method.abstract_combination_rejected", "oop.method.abstract_in_concrete_rejected",
    "oop.method.abstract_without_method_rejected", "oop.method.no_result_in_expression_rejected",
    "oop.method.own_call_without_this_rejected", "operators.partial_access.position_out_of_range_rejected",
    "pou.function_block_call.positional_incomplete_rejected",
    "pou.function_block_member_access.external_specifier_rejected",
    "pou.function_call.positional_incomplete_rejected", "statements.for.non_integer_control_rejected",
    "statements.if.non_bool_condition_rejected",
    # ... and items that became restrictions under a new id (spec/renames.json)
    "pou.function_block_member_access.in_out_access_specifier_rejected",
    "scope.name_conflict.method_var_same_name_rejected", "types.array_variable_length.fb_input_output_rejected",
    "variables.var_input_var_output.input_assignment_error",
    # S75: constant variables need a read_only access path
    "config.var_access.constant_read_write_rejected",
    # added from the checked "should" proposals (tests/test_d20_should_items.py)
    "config.var_config.forbidden_sections_rejected", "oop.inheritance_and_interface.signature_mismatch_rejected",
    "oop.member_variable.redeclared_in_child_rejected", "oop.method.override_without_base_rejected",
    "oop.property.method_call_syntax_rejected", "oop.property.set_name_assignment_rejected",
    "oop.property.type_mismatch_rejected", "operators.partial_access.direct_variable_rejected",
    "pou.function_declaration.no_result_in_expression_rejected",
    "pou.function_block_declaration.fb_input_call_rejected",
    "pou.function_block_declaration.instance_in_var_temp_rejected", "statements.for.mixed_integer_types_rejected",
    "types.reference.ref_of_temp_error", "types.struct.different_type_rejected",
    "variables.en_eno.outside_call_rejected", "pou.parameter_passing.input_to_in_out_rejected",
    "variables.var_in_out.constant_rejected",
    # split from pou.program.not_callable (the call inside a function_block body, one question per item)
    "pou.program.call_in_fb_rejected",
    # var_in_out by data-type category (tests/test_d60_var_temp_in_out_by_type.py)
    "variables.var_in_out.reference_rejected",
    # a condition that is not bool, as statements.if.non_bool_condition_rejected (tests/test_d61_case_string_endian_by_type.py)
    "statements.while.non_bool_condition_rejected", "statements.repeat.non_bool_condition_rejected",
    # assignment by data-type category and implicit conversions (tests/test_d58_assignment_by_type.py); the old
    # operators.assignment.multi_element_type_match was merged into types.struct.different_type_rejected
    "expressions.type_conversion.implicit.wchar_to_char_rejected",
    "expressions.type_conversion.implicit.real_to_integer_rejected",
    "expressions.type_conversion.implicit.lreal_to_real_rejected",
    "expressions.type_conversion.implicit.ltime_to_time_rejected",
    # S65: items for what the pages explain (moved and renamed restrictions above carry their new ids)
    "variables.retain.in_out_rejected", "config.task.priority_omitted_rejected",
    "config.program_instance.empty_parentheses_rejected", "config.var_config.partly_located_input_rejected",
    "statements.case.non_constant_label_rejected",
    # S119: turned round, yes is the error
    "statements.for.control_variable_modified", "statements.assignment.int_bit_same_width",
    # S72: function block versions of class restriction items, proposed while reading makers' documents
    "oop.member_variable.redeclared_in_child_rejected_fb", "oop.inheritance_and_interface.single_inheritance_fb",
    "oop.inheritance_and_interface.signature_mismatch_rejected_fb",
    # S73: implements_one.class_missing_rejected (in the list above until S73) and fb_missing_rejected were split
    # (split-item), each into the missing method and the method that is not public (S74: each split once more,
    # below) ...
    # ... and new restriction items split from items that asked several cases, each right after its item
    "common.identifier.double_underscore_rejected", "common.identifier.trailing_underscore_rejected",
    "config.var_config.in_out_partly_located_rejected", "config.var_config.init_temp_rejected",
    "config.var_config.init_external_rejected", "config.var_config.init_constant_rejected",
    "expressions.type_conversion.implicit.unsigned_signed_rejected", "oop.member_variable.private_outside_rejected",
    "oop.method.override_private_rejected", "oop.method.private_call_outside_rejected",
    "oop.property.set_only_read_rejected",
    "operators.partial_access.byte_out_of_range_rejected", "statements.assignment.function_input_write_rejected",
    "stdfunc.mux.k_too_large", "types.array_variable_length.fb_output_rejected",
    "types.enum.other_enum_assignment_rejected", "variables.en_eno.outside_eno_read_rejected",
    "variables.retain.in_out_non_retain_rejected",
    # S80: attributes on the variables of a function
    "variables.retain.function_var_rejected", "variables.edge.function_input_rejected",
    # S74 (s74-log-B): behaviour items on a construct the standard forbids became restriction items that assert
    # the error (rule 2 of the yes/no conversion)
    "expressions.type_conversion.undefined_pairs", "operators.comparison.enum_ordering",
    "pou.function_block_call.in_out_omitted",
    "statements.for.final_value_modified",
    "stdfunc.comparison.gt_on_enum",
    # S74 (s74-log-C2): restriction items that asked several cases were split (split-item, new ids); the parts
    # replace common.keyword.reserved, implements_one.class_method_missing_rejected, class_method_not_public_rejected,
    # fb_method_missing_rejected, fb_method_not_public_rejected, oop.interface_inheritance.extends_unimplemented_rejected,
    # oop.method.this_super_outside_rejected, oop.method.super_outside_rejected,
    # oop.property.get.unimplemented_rejected, oop.property.set.unimplemented_rejected and
    # oop.property.io_sections_rejected; statements.assignment.read_only_target_rejected was merged into
    # variables.constant.assignment_error (rename-item --merge)
    "common.keyword.reserved_variable_name", "common.keyword.reserved_type_name",
    "oop.inheritance_and_interface.implements_one.concrete_class_missing_rejected",
    "oop.inheritance_and_interface.implements_one.abstract_class_missing_rejected",
    "oop.inheritance_and_interface.implements_one.concrete_fb_missing_rejected",
    "oop.inheritance_and_interface.implements_one.abstract_fb_missing_rejected",
    "oop.inheritance_and_interface.implements_one.class_method_private_rejected",
    "oop.inheritance_and_interface.implements_one.class_method_protected_rejected",
    "oop.inheritance_and_interface.implements_one.class_method_internal_rejected",
    "oop.inheritance_and_interface.implements_one.fb_method_private_rejected",
    "oop.inheritance_and_interface.implements_one.fb_method_protected_rejected",
    "oop.inheritance_and_interface.implements_one.fb_method_internal_rejected",
    "oop.interface_inheritance.concrete_unimplemented_rejected",
    "oop.interface_inheritance.abstract_unimplemented_rejected",
    "oop.method.this_in_function_rejected", "oop.method.this_in_program_rejected",
    "oop.method.super_in_function_rejected", "oop.method.super_in_program_rejected",
    "oop.property.get.concrete_unimplemented_rejected", "oop.property.get.abstract_unimplemented_rejected",
    "oop.property.set.concrete_unimplemented_rejected", "oop.property.set.abstract_unimplemented_rejected",
    "oop.property.get.var_input_rejected", "oop.property.set.var_input_rejected"])
# items that asked "can be written" and "a wrong use is rejected": the old id keeps the construct (unmarked,
# rows kept); the new marked item asks for the rejection
SPLIT_CONSTRUCTS = {
    "namespace.access_modifier.internal_namespace": "namespace.access_modifier.internal_namespace_use_rejected",
    "namespace.access_modifier.element_specifier": "namespace.access_modifier.element_internal_use_rejected",
    "oop.member_variable.private": "oop.member_variable.private_access_rejected",
    "oop.member_variable.internal": "oop.member_variable.internal_access_rejected",
    "oop.member_variable.protected": "oop.member_variable.protected_access_rejected",
    "oop.method.private": "oop.method.private_call_rejected",
    "oop.method.internal": "oop.method.internal_call_rejected",
    "oop.method.protected": "oop.method.protected_call_rejected",
    "oop.method.abstract_method": "oop.method.abstract_unimplemented_rejected",
    "oop.method.abstract_class": "oop.method.abstract_instance_rejected",
    "oop.property.one_side_only": "oop.property.one_side_misuse_rejected",
    # S74: the rejection items of these four were split (split-item) into a class without and with abstract
    "oop.property.get.interface": ("oop.property.get.concrete_unimplemented_rejected",
                                   "oop.property.get.abstract_unimplemented_rejected"),
    "oop.property.set.interface": ("oop.property.set.concrete_unimplemented_rejected",
                                   "oop.property.set.abstract_unimplemented_rejected"),
    "oop.inheritance_and_interface.implements_one.class":         # S73: the missing-method part of the split
        ("oop.inheritance_and_interface.implements_one.concrete_class_missing_rejected",
         "oop.inheritance_and_interface.implements_one.abstract_class_missing_rejected"),
    "oop.inheritance_and_interface.interface_variable_null":
        "oop.inheritance_and_interface.null_interface_call_rejected",
    "oop.interface_inheritance.extends_one": ("oop.interface_inheritance.concrete_unimplemented_rejected",
                                              "oop.interface_inheritance.abstract_unimplemented_rejected"),
    "pou.function_call.formal_partial": "pou.function_call.in_out_omitted_rejected",
    "variables.var_in_out.bool_bit_string": "variables.var_in_out.non_variable_rejected",   # variables_only until S65
    "variables.var_global.constant_in_resource": "variables.var_global.constant_resource_write_rejected",
    "variables.var_global.constant_in_configuration": "variables.var_global.constant_config_write_rejected",
}

# old lumped item -> the items it leads to now (spec/renames.json, chains followed: the real division items were
# split again per dividend, tests/test_standard_errors.py)
SPLITS = {
    "types.real.special_values": ["types.real.nonzero_by_zero", "types.real.zero_by_zero", "types.real.add_overflow",
                                  "types.real.sub_overflow", "types.real.mul_overflow", "types.real.expt_overflow"],
    "operators.mul_div_mod.division_by_zero": ["operators.mul_div_mod.integer_division_by_zero",
                                               "operators.mul_div_mod.modulo_by_zero"],
    "stdfunc.numeric.common.error_reaction": [
        "stdfunc.numeric.common.error_signal",
        "stdfunc.arithmetic.extensible.add_integer_overflow", "stdfunc.arithmetic.extensible.add_real_overflow",
        "stdfunc.arithmetic.extensible.mul_integer_overflow", "stdfunc.arithmetic.extensible.mul_real_overflow",
        "stdfunc.arithmetic.non_extensible.sub_integer_overflow",
        "stdfunc.arithmetic.non_extensible.sub_real_overflow",
        "stdfunc.arithmetic.non_extensible.div_integer_by_zero",
        "stdfunc.arithmetic.non_extensible.div_real_nonzero_by_zero",
        "stdfunc.arithmetic.non_extensible.div_real_zero_by_zero",
        "stdfunc.arithmetic.non_extensible.mod_by_zero", "stdfunc.arithmetic.non_extensible.expt_overflow"],
}
# function form -> operator form with the same choices
MIRRORS = {
    "stdfunc.arithmetic.non_extensible.div_integer_by_zero": "operators.mul_div_mod.integer_division_by_zero",
    "stdfunc.arithmetic.non_extensible.mod_by_zero": "operators.mul_div_mod.modulo_by_zero",
    "stdfunc.arithmetic.non_extensible.div_real_nonzero_by_zero": "types.real.nonzero_by_zero",
    "stdfunc.arithmetic.non_extensible.div_real_zero_by_zero": "types.real.zero_by_zero",
    "stdfunc.arithmetic.extensible.add_real_overflow": "types.real.add_overflow",
    "stdfunc.arithmetic.non_extensible.sub_real_overflow": "types.real.sub_overflow",
    "stdfunc.arithmetic.extensible.mul_real_overflow": "types.real.mul_overflow",
    "stdfunc.arithmetic.non_extensible.expt_overflow": "types.real.expt_overflow",
    "stdfunc.arithmetic.non_extensible.expt_zero_to_zero": "operators.expt.zero_to_zero",
    "stdfunc.arithmetic.non_extensible.expt_negative_base_fraction": "operators.expt.negative_base_fraction",
}
# pairs of the items added after the per-operation split (also in MIRRORS)
LATER_MIRRORS = {
    # the divisor is the integer literal 0 (where the product reports it)
    "stdfunc.arithmetic.non_extensible.div_integer_literal_zero": "operators.mul_div_mod.integer_division_literal_zero",
    "stdfunc.arithmetic.non_extensible.mod_literal_zero": "operators.mul_div_mod.modulo_literal_zero",
    # real division whose quotient leaves the range (with stdfunc.exp.overflow, the successors of
    # stdfunc.numeric.common.real_overflow)
    "stdfunc.arithmetic.non_extensible.div_real_overflow": "types.real.div_overflow",
    # the time and date operations whose result leaves the range, beyond the 12 items of tests/test_standard_errors.py
    "stdfunc.time.add.add_ltime_out_of_range": "operators.add_sub.add_duration_ltime_out_of_range",
    "stdfunc.time.add.add_ltod_ltime_out_of_range": "operators.add_sub.add_ltod_ltime_out_of_range",
    "stdfunc.time.add.add_dt_time_out_of_range": "operators.add_sub.add_dt_time_out_of_range",
    "stdfunc.time.add.add_ldt_ltime_out_of_range": "operators.add_sub.add_ldt_ltime_out_of_range",
    "stdfunc.time.sub.sub_time_out_of_range": "operators.add_sub.sub_duration_out_of_range",
    "stdfunc.time.sub.sub_ltime_out_of_range": "operators.add_sub.sub_duration_ltime_out_of_range",
    "stdfunc.time.sub.sub_ldate_ldate_out_of_range": "operators.add_sub.sub_ldate_ldate_out_of_range",
    "stdfunc.time.sub.sub_ltod_ltime_out_of_range": "operators.add_sub.sub_ltod_ltime_out_of_range",
    "stdfunc.time.sub.sub_tod_tod_out_of_range": "operators.add_sub.sub_tod_tod_out_of_range",
    "stdfunc.time.sub.sub_dt_time_out_of_range": "operators.add_sub.sub_dt_time_out_of_range",
    "stdfunc.time.sub.sub_ldt_ltime_out_of_range": "operators.add_sub.sub_ldt_ltime_out_of_range",
    "stdfunc.time.sub.sub_ldt_ldt_out_of_range": "operators.add_sub.sub_ldt_ldt_out_of_range",
    "stdfunc.time.mul_div.div_time_out_of_range": "operators.mul_div_mod.div_duration_number_out_of_range",
    "stdfunc.time.mul_div.mul_ltime_out_of_range": "operators.mul_div_mod.mul_duration_ltime_out_of_range",
    "stdfunc.time.mul_div.div_ltime_out_of_range": "operators.mul_div_mod.div_duration_ltime_out_of_range",
}
MIRRORS.update(LATER_MIRRORS)
NEW_FUNCTION_FORMS = ["stdfunc.arithmetic.non_extensible.expt_zero_to_zero",
                      "stdfunc.arithmetic.non_extensible.expt_negative_base_fraction"]
# items added after the per-operation split (division by a literal 0, the successors of real_overflow, the rest of
# the time and date items): both items of every LATER_MIRRORS pair, and stdfunc.exp.overflow (no operator form)
LATER_ITEMS = sorted(set(LATER_MIRRORS) | set(LATER_MIRRORS.values()) | {"stdfunc.exp.overflow"})

# The real / lreal behaviour items above were split once more, one item per data type (docs/judging.md, behaviour
# items: one operation in one form on one data type). The lists above name the items before that split; they are
# expanded here to the current ids, in the order of the split (real first), as spec/renames.json resolves them.
_A = "stdfunc.arithmetic."
PER_TYPE = {old: [new + "_real", new + "_lreal"] for old, new in {
    "types.real.nonzero_by_zero": "types.real.nonzero_by_zero",
    "types.real.zero_by_zero": "types.real.zero_by_zero",
    "types.real.add_overflow": "types.real.add_overflow",
    "types.real.sub_overflow": "types.real.sub_overflow",
    "types.real.mul_overflow": "types.real.mul_overflow",
    "types.real.div_overflow": "types.real.div_overflow",
    "types.real.expt_overflow": "types.real.expt_overflow",
    "stdfunc.exp.overflow": "stdfunc.exp.overflow",
    _A + "extensible.add_real_overflow": _A + "extensible.add_overflow",
    _A + "extensible.mul_real_overflow": _A + "extensible.mul_overflow",
    _A + "non_extensible.sub_real_overflow": _A + "non_extensible.sub_overflow",
    _A + "non_extensible.div_real_nonzero_by_zero": _A + "non_extensible.div_nonzero_by_zero",
    _A + "non_extensible.div_real_zero_by_zero": _A + "non_extensible.div_zero_by_zero",
    _A + "non_extensible.div_real_overflow": _A + "non_extensible.div_overflow",
    _A + "non_extensible.expt_overflow": _A + "non_extensible.expt_overflow"}.items()}


def _per_type(ids):
    return [n for i in ids for n in PER_TYPE.get(i, [i])]


def _per_type_pairs(pairs):
    return {f2: o2 for f, o in pairs.items() for f2, o2 in zip(PER_TYPE.get(f, [f]), PER_TYPE.get(o, [o]))}


# S73: the real items moved from types.real to the sections of their operators (rename-item, the same names); the
# per-type ids above are mapped to the current ones here
S73_MOVED = {}
for _t in ("real", "lreal"):
    S73_MOVED.update({"types.real.%s_%s" % (n, _t): "operators.add_sub.%s_%s" % (n, _t)
                      for n in ("add_overflow", "sub_overflow")})
    S73_MOVED.update({"types.real.%s_%s" % (n, _t): "operators.mul_div_mod.%s_%s" % (n, _t)
                      for n in ("mul_overflow", "div_overflow", "nonzero_by_zero", "zero_by_zero")})
    S73_MOVED["types.real.expt_overflow_" + _t] = "operators.expt.expt_overflow_" + _t


def _moved(ids):
    return [S73_MOVED.get(n, n) for n in ids]


SPLITS = {old: _moved(_per_type(news)) for old, news in SPLITS.items()}
MIRRORS = {f: S73_MOVED.get(o, o) for f, o in _per_type_pairs(MIRRORS).items()}
LATER_MIRRORS = {f: S73_MOVED.get(o, o) for f, o in _per_type_pairs(LATER_MIRRORS).items()}
LATER_ITEMS = sorted(_moved(_per_type(LATER_ITEMS)))


def demo_product(tree, pid, area, stmts):
    helpers.save(os.path.join(tree, "products", "%s.json" % pid), {
        "id": pid, "vendor": "Demo Vendor", "name": "Demo " + pid, "short_name": pid,
        "based_on": None, "url": None, "variants": [{"id": "default", "name": "Default"}],
        "default_variant": "default", "versions": [{"id": "1.0", "date": "2020-01"}]})
    os.makedirs(os.path.join(tree, "support", pid), exist_ok=True)
    helpers.save(os.path.join(tree, "support", pid, "%s.json" % area),
                 {"product": pid, "area": area, "sources": TESTED, "statements": stmts})


class RestrictionTest(unittest.TestCase):
    def test_no_on_a_restriction_needs_notes_partial_always(self):
        tree = helpers.materialize("valid")
        try:
            items = os.path.join(tree, "items", "alpha.json")
            beta = os.path.join(tree, "support", "demo-beta", "alpha.json")
            self.assertEqual(load_tree(tree)[1], [])                       # no without notes, not a restriction
            helpers.json_set(items, "/items/0/restriction", True)
            self.assertEqual([(f.code, f.file, f.pointer) for f in load_tree(tree)[1]],
                             [("status-no-without-notes", "support/demo-beta/alpha.json", "/statements/alpha.lit.one")])
            helpers.json_set(beta, "/statements/alpha.lit.one/notes", "accepts the construct and warns only")
            self.assertEqual(load_tree(tree)[1], [])
            # an entry per variant: each no needs its own notes
            helpers.json_set(beta, "/statements/alpha.lit.one", [
                {"variants": ["default"], "status": "no", "src": [{"ref": "s1"}]}])
            self.assertEqual([f.code for f in load_tree(tree)[1]], ["status-no-without-notes"])
            # yes needs nothing; partial needs notes on every item (an existing rule)
            helpers.json_set(beta, "/statements/alpha.lit.one", {"status": "yes", "src": [{"ref": "s1"}]})
            self.assertEqual(load_tree(tree)[1], [])
            helpers.json_set(beta, "/statements/alpha.lit.two", {"status": "partial", "src": [{"ref": "s1"}]})
            self.assertEqual([f.code for f in load_tree(tree)[1]], ["partial-without-notes"])
        finally:
            helpers.cleanup(tree)

    def test_judgment_rejects_a_no_without_notes_like_other_findings(self):
        # base: alpha.lit.two marked, the existing no of the lite variant with notes (the base validates)
        s = Scenario(edits={"items/alpha.json": lambda d: d["items"][1].update(restriction=True),
                            ALPHA: lambda d: d["statements"]["alpha.lit.two"][1].update(notes="accepted")})
        try:
            self.assertEqual(load_tree(s.checkout)[1], [])
            def to_no(doc):
                doc["statements"]["alpha.lit.two"] = {"status": "no", "src": [{"ref": "s2"}]}
            s.pr(5, {ALPHA: s.edited(ALPHA, to_no)})
            d = s.judge(5)
            self.assertEqual((d.outcome, d.row, d.codes()), ("reject", 2, ["status-no-without-notes"]), d)
            self.assertIn("`status-no-without-notes`", s.comment(5))

            def to_no_with_notes(doc):
                doc["statements"]["alpha.lit.two"] = {"status": "no", "notes": "accepted with a warning",
                                                      "src": [{"ref": "s2"}]}
            s.pr(6, {ALPHA: s.edited(ALPHA, to_no_with_notes)}, author="example-u6")
            self.assertEqual(s.judge(6).outcome, "merge")
        finally:
            s.close()

    def test_real_items_marked_and_published(self):
        tree, findings = load_tree(helpers.REPO)
        self.assertEqual(findings, [])
        marked = sorted(i for i, it in tree.items.items() if it.get("restriction"))
        self.assertEqual(len(marked), 166)                          # S116: - 1 merged; S119: + 2 turned round; 87 + 17 of the checked "should" proposals
        #                                                             + 3 from the split of the shift-count item
        #                                                             + 1 program call inside a function_block
        #                                                             + 1 reference as var_in_out (D60)
        #                                                             + 2 while / repeat condition not bool (D61)
        #                                                             + 4 implicit conversions rejected, - 1 merged (D58)
        #                                                             + 5 for what the pages explain (S65)
        #                                                             S72: + 4 function block versions of class items
        #                                                             S73: + 2 from the split of 2, + 19 split parts
        #                                                             S74: + 7 behaviour items, + 24 split parts
        #                                                                  - 11 split, - 1 merged
        #                                                             S75: + 1 var_access, - 1 for control variable
        #                                                                  (now a feature item, owner)
        #                                                             S80: + 2 attributes in a function
        self.assertEqual(marked, RESTRICTIONS)                    # exactly the reviewed list
        self.assertTrue(all(tree.items[i]["kind"] == "feature" for i in marked))
        for i in marked:                                             # one question: a rejection or an error
            self.assertRegex(tree.items[i]["criterion"], "拒否される|エラー", i)
        it = tree.items["pou.function_block_member_access.input_read_rejected"]
        self.assertIn("拒否される", it["criterion"])                    # figure 15 says "not allowed"
        self.assertIn("is rejected", it["criterion_en"])
        out = os.path.join(helpers.new_tmp(), "out")
        build(helpers.REPO, out)
        sec = helpers.load(os.path.join(out, "v1", "sections", "index", "pou.function_block_member_access.json"))
        pub = {i["id"]: i for i in sec["items"]}
        self.assertIs(pub["pou.function_block_member_access.input_read_rejected"]["restriction"], True)
        self.assertNotIn("restriction", pub["pou.function_block_member_access.var_public_read"])   # absent: false

    def test_split_items_keep_the_construct_and_its_rows(self):
        tree, _ = load_tree(helpers.REPO)
        for construct, enforcements in SPLIT_CONSTRUCTS.items():
            c = tree.items[construct]
            self.assertNotIn("restriction", c, construct)
            for enforcement in ((enforcements,) if isinstance(enforcements, str) else enforcements):
                e = tree.items[enforcement]
                self.assertIs(e.get("restriction"), True, enforcement)
                self.assertEqual((e["rows"], e["section"], e["page"]), ([], c["section"], c["page"]), enforcement)
            self.assertFalse(tree.history.is_old("item", construct))  # the id stays: old links and statements
        # rows of the constructs are unchanged (the table rows belong to the construct)
        rows = {"oop.method.private": [{"row": "oop.method.private"}], "oop.member_variable.protected": [{"row": "oop.member_variable.protected"}],
                "oop.inheritance_and_interface.implements_one.class": [{"row": "oop.inheritance_and_interface.class_implements_one"}, {"row": "oop.inheritance_and_interface.implements_one_interface"}],
                "variables.var_global.constant_in_resource": [{"row": "variables.var_global.constant_in_resource"}, {"row": "variables.var_external.constant_in_resource"}],
                "namespace.access_modifier.internal_namespace": [{"row": "namespace.access_modifier.internal_namespace"}]}
        for iid, r in rows.items():
            self.assertEqual(tree.items[iid]["rows"], r, iid)

    def test_statement_on_a_split_item_stays_on_the_construct(self):
        copy = real_copy()
        try:
            demo_product(copy, "demo-split", "oop", {
                "oop.method.private": {"status": "yes", "src": [{"ref": "s1"}]},
                "oop.method.private_call_rejected": {"status": "no", "src": [{"ref": "s1"}]}})
            # the old id is the construct: the statement validates there; the new item is stated on its own,
            # and its no needs notes
            self.assertEqual([(f.code, f.pointer) for f in load_tree(copy)[1]],
                             [("status-no-without-notes", "/statements/oop.method.private_call_rejected")])
            demo_product(copy, "demo-split", "oop", {
                "oop.method.private": {"status": "yes", "src": [{"ref": "s1"}]},
                "oop.method.private_call_rejected": {"status": "no", "notes": "accepted, the call runs",
                                                     "src": [{"ref": "s1"}]}})
            tree, findings = load_tree(copy)
            self.assertEqual(findings, [])
            states = derive.effective_states(tree)["demo-split"]["default"]
            self.assertEqual(states["items"]["oop.method.private"].state, "yes")
            self.assertEqual(states["rows"]["oop.method.private"].state, "yes")        # the row follows the construct item
        finally:
            helpers.cleanup(copy)

    def test_removed_version_needs_no_notes_on_a_restriction(self):
        copy = real_copy()
        try:
            helpers.save(os.path.join(copy, "products", "demo-old.json"), {
                "id": "demo-old", "vendor": "Demo Vendor", "name": "Demo old", "short_name": "demo-old",
                "based_on": None, "url": None, "variants": [{"id": "default", "name": "Default"}],
                "default_variant": "default",
                "versions": [{"id": "1.0", "date": "2020-01"}, {"id": "2.0", "date": "2021-01"}]})
            os.makedirs(os.path.join(copy, "support", "demo-old"))
            helpers.save(os.path.join(copy, "support", "demo-old", "oop.json"), {
                "product": "demo-old", "area": "oop", "sources": TESTED, "statements": {
                    "oop.method.final_method_override_rejected": {
                        "status": "yes", "version_added": "1.0", "version_removed": "2.0", "src": [{"ref": "s1"}]}}})
            tree, findings = load_tree(copy)
            self.assertEqual(findings, [])
            s = derive.effective_states(tree)["demo-old"]["default"]["items"]["oop.method.final_method_override_rejected"]
            self.assertEqual((s.state, s.reason), ("no", "removed"))
        finally:
            helpers.cleanup(copy)


class ConformingTest(unittest.TestCase):
    def _fixture(self):
        tree = helpers.materialize("valid")
        items = os.path.join(tree, "items", "alpha.json")
        helpers.json_set(items, "/items/5/basis", "standard")
        helpers.json_set(items, "/items/5/conforming", ["error"])
        helpers.json_set(os.path.join(tree, "support", "demo-beta", "alpha.json"), "/statements/alpha.lit.overflow",
                         {"value": "error", "src": [{"ref": "s1"}]})
        return tree                                   # demo-alpha states wrap (not conforming), demo-beta error

    def test_derivation_and_build_mark_conforming_and_non_conforming_values(self):
        self.assertEqual((derive.conforms(["a"], "a"), derive.conforms(["a"], "b"), derive.conforms(None, "a"),
                          derive.conforms(["a"], None)), (True, False, None, None))
        tree = self._fixture()
        try:
            self.assertEqual(load_tree(tree)[1], [])
            out = os.path.join(os.path.dirname(tree), "out")
            build(tree, out)
            sec = helpers.load(os.path.join(out, "v1", "sections", "index", "alpha.lit.json"))
            item = [i for i in sec["items"] if i["id"] == "alpha.lit.overflow"][0]
            self.assertEqual((item["basis"], item["choices"], item["conforming"]),
                             ("standard", ["wrap", "saturate", "error", "undefined"], ["error"]))
            a = sec["support"]["demo-alpha"]["alpha.lit.overflow"]["effective"]
            b = sec["support"]["demo-beta"]["alpha.lit.overflow"]["effective"]
            self.assertEqual(a, {"std": {"state": "unknown", "value": "wrap", "conforms": False},
                                 "lite": {"state": "unknown", "value": "wrap", "conforms": False}})
            self.assertEqual(b, {"default": {"state": "unknown", "value": "error", "conforms": True}})
            # behaviour items are not counted: the summary is the same as without conforming
            plain = helpers.materialize("valid")
            try:
                out2 = os.path.join(os.path.dirname(plain), "out")
                build(plain, out2)
                sec2 = helpers.load(os.path.join(out2, "v1", "sections", "index", "alpha.lit.json"))
                self.assertEqual(sec["summary"], sec2["summary"])
                self.assertEqual(helpers.load(os.path.join(out, "v1", "overview.json"))["products"],
                                 helpers.load(os.path.join(out2, "v1", "overview.json"))["products"])
                self.assertNotIn("conforms", json.dumps(sec2))
            finally:
                helpers.cleanup(plain)
            code, text, _ = helpers.run_cli("effective-state", "--tree", tree)
            data = json.loads(text)
            self.assertIs(data["demo-alpha"]["std"]["items"]["alpha.lit.overflow"]["conforms"], False)
            self.assertIs(data["demo-beta"]["default"]["items"]["alpha.lit.overflow"]["conforms"], True)
            self.assertNotIn("conforms", data["demo-beta"]["default"]["items"]["alpha.lit.one"])
        finally:
            helpers.cleanup(tree)

    def test_the_three_out_of_range_items(self):
        tree, findings = load_tree(helpers.REPO)
        self.assertEqual(findings, [])
        # S74: yes/no items (basis standard kept) whose criterion asserts the outcome the conforming choices named
        for iid, outcome in list(OUT_OF_RANGE_ITEMS.items()) + list(LATER_CONFORMING.items()):
            it = tree.items[iid]
            self.assertEqual((it["kind"], it["basis"], it["rows"]), ("feature", "standard", []), iid)
            self.assertNotIn("choices", it, iid)
            self.assertNotIn("conforming", it, iid)
            self.assertIn(outcome, it["criterion"], iid)
        for iid in OUT_OF_RANGE_ITEMS:
            self.assertRegex(tree.items[iid]["criterion_en"], r"is an error \(when compiling or at run time\)", iid)
        # the run-time items use a value the compiler cannot see: an input set by the caller
        for iid in (SUB_RUN, ARR_RUN):
            self.assertIn("FB の入力", tree.items[iid]["criterion"])
            self.assertIn("コンパイル時には", tree.items[iid]["title"])
        self.assertIn("pct := 150;", tree.items[SUB_CONST]["criterion"])
        marked = sorted(i for i, it in tree.items.items() if "conforming" in it)
        self.assertEqual(marked, [])
        out = os.path.join(helpers.new_tmp(), "out")
        build(helpers.REPO, out)
        sec = helpers.load(os.path.join(out, "v1", "sections", "index", "types.subrange.json"))
        pub = {i["id"]: i for i in sec["items"]}
        self.assertNotIn("conforming", pub[SUB_CONST])
        self.assertEqual(pub[SUB_CONST]["kind"], "feature")
        self.assertIn("criterion", pub[SUB_RUN])
        renames = helpers.load(os.path.join(out, "v1", "renames.json"))["items"]
        for old, news in OUT_OF_RANGE_OLD.items():
            self.assertEqual(renames[old], news)
        for old, news in SPLITS.items():
            self.assertEqual(renames[old], news)


class OldIdTest(unittest.TestCase):
    def test_old_ids_resolve(self):
        tree, _ = load_tree(helpers.REPO)
        for old, news in OUT_OF_RANGE_OLD.items():
            self.assertNotIn(old, tree.items)
            self.assertEqual(tree.history.resolve("item", old), (news, False))
            if len(news) == 1:
                self.assertEqual(tree.old_ids[old], news[0])
        # the record for error_reaction was written by hand (its targets lie in other sections, which
        # split-item cannot do); it resolves like the command's records
        for old, news in SPLITS.items():
            self.assertNotIn(old, tree.items)
            self.assertEqual(tree.history.resolve("item", old), (news, False))
            self.assertTrue(all(n in tree.items for n in news))

    def test_statements_on_old_ids_are_refused_with_the_current_ids(self):
        copy = real_copy()
        try:
            demo_product(copy, "demo-pair", "types", {
                "types.subrange.out_of_range_error": {"status": "yes", "src": [{"ref": "s1"}]},
                "types.subrange.out_of_range_assignment": {"value": "runtime_error", "src": [{"ref": "s1"}]},
                "types.real.special_values": {"value": "error", "src": [{"ref": "s1"}]}})
            demo_product(copy, "demo-arr", "operators", {
                "operators.array_access.computed_out_of_range_detection": {"value": "runtime_error",
                                                                           "src": [{"ref": "s1"}]}})
            got = sorted((f.pointer, f.code, f.hint) for f in load_tree(copy)[1])
            both = SUB_CONST + "," + SUB_RUN
            self.assertEqual(got, [
                ("/statements/operators.array_access.computed_out_of_range_detection", "ref-renamed-item", ARR_RUN),
                ("/statements/types.real.special_values", "ref-split-item", ",".join(SPLITS["types.real.special_values"])),
                ("/statements/types.subrange.out_of_range_assignment", "ref-split-item", both),
                ("/statements/types.subrange.out_of_range_error", "ref-split-item", both)])
        finally:
            helpers.cleanup(copy)

    def test_a_statement_on_the_removed_feature_item_is_not_converted(self):
        """A statement on the old id is refused with the new ids (a split) and not converted; an Issue naming the
        old id is held with form-item-split. The old array id leads to one item: the Issue route rewrites it.
        Since S74 the new items are yes/no items that assert the error: a status is accepted there and a value
        (the old choices) fails with value-on-feature; no conforms is written."""
        copy = real_copy()
        try:
            demo_product(copy, "demo-pair", "types",
                         {"types.subrange.out_of_range_error": {"status": "yes", "src": [{"ref": "s1"}]}})
            self.assertEqual([(f.code, f.hint) for f in load_tree(copy)[1]],
                             [("ref-split-item", SUB_CONST + "," + SUB_RUN)])
            values, rewritten, held = history.resolve_form_values(
                copy, "support", {"item": "types.subrange.out_of_range_error", "status": "yes"})
            self.assertEqual((rewritten, held), ([], [("item", [SUB_CONST, SUB_RUN])]))
            values, rewritten, held = history.resolve_form_values(
                copy, "support", {"item": "operators.array_access.computed_out_of_range_error", "status": "yes"})
            self.assertEqual((values["item"], held), (ARR_RUN, []))
            demo_product(copy, "demo-pair", "types", {SUB_RUN: {"value": "not_reported", "src": [{"ref": "s1"}]}})
            self.assertIn("value-on-feature", [f.code for f in load_tree(copy)[1]])
            demo_product(copy, "demo-pair", "types", {
                SUB_CONST: {"status": "yes", "src": [{"ref": "s1"}]},
                SUB_RUN: {"status": "no", "notes": "Accepted; pct gets 150 without an error.",
                          "src": [{"ref": "s1"}]}})
            tree, findings = load_tree(copy)
            self.assertEqual(findings, [])
            out = os.path.join(os.path.dirname(copy), "out")
            build(copy, out)
            sec = helpers.load(os.path.join(out, "v1", "sections", "index", "types.subrange.json"))
            self.assertEqual(sec["support"]["demo-pair"][SUB_CONST]["effective"]["default"], {"state": "yes"})
            self.assertEqual(sec["support"]["demo-pair"][SUB_RUN]["effective"]["default"], {"state": "no"})
        finally:
            helpers.cleanup(copy)


class PerOperationTest(unittest.TestCase):
    def test_new_items_have_choices_and_mirror_their_other_form(self):
        tree, _ = load_tree(helpers.REPO)
        new = sorted({n for news in SPLITS.values() for n in news} | set(NEW_FUNCTION_FORMS))
        self.assertEqual(len(new), 34)                   # 22 before the per-type split, 12 of them real / lreal
        # S74: all of them but the kind of error signal (stop / eno false) are yes/no items that assert one outcome
        # (the error; for expt the error of 0 ** 0 and of a negative base with a fractional exponent)
        for iid in new:
            it = tree.items[iid]
            if iid == "stdfunc.numeric.common.error_signal":
                self.assertEqual((it["kind"], it["rows"]), ("behavior", []), iid)
                self.assertGreaterEqual(len(it.get("choices", [])), 3, iid)
            else:
                self.assertEqual((it["kind"], it["rows"], it.get("choices")), ("feature", [], None), iid)
                self.assertIn("エラー", it["criterion"], iid)
            self.assertLessEqual(len(it["title_en"]), 120, iid)
        for func, op in MIRRORS.items():                 # the two forms ask the same
            self.assertEqual(tree.items[func]["kind"], tree.items[op]["kind"], func)
            self.assertEqual(tree.items[func].get("choices"), tree.items[op].get("choices"), func)
            self.assertEqual(tree.items[func]["page"], "stdpou", func)
            self.assertEqual(tree.items[op]["page"], "index", op)
        self.assertEqual(len(LATER_ITEMS), 40)           # 37 before the per-type split (+ div_overflow, exp)
        for iid in LATER_ITEMS:
            it = tree.items[iid]
            if iid in ("stdfunc.time.sub.sub_tod_tod_out_of_range", "operators.add_sub.sub_tod_tod_out_of_range"):
                # S74: kept as behaviour items in both forms (the difference is in range if time is signed)
                self.assertEqual((it["kind"], it["choices"]), ("behavior", ["wrap", "saturate", "error", "other"]), iid)
                continue
            self.assertEqual((it["kind"], it["basis"], it["rows"]), ("feature", "implementer_specific", []), iid)
            self.assertNotIn("conforming", it, iid)
            self.assertNotIn("choices", it, iid)
            self.assertIn("エラー", it["criterion"], iid)
            self.assertLessEqual(len(it["title_en"]), 120, iid)
            self.assertFalse(tree.history.is_old("item", iid), iid)       # no id of the history is used again
        self.assertEqual(len(tree.items), 2160)  # S119: - 1 merged, - 2 deleted; S116: - 5 merged, - 3 deleted; S115: - 1; S110: + 20 items; S80: + 4 attribute items, - 2 merged; S76: + 2 character range items; S75: + 3 by the split of the method result type range, + 5 var_access items, + 1 access specifier before constant; S74: - 12 merged, + 31 by split-item (20 into 51), + 15 new (s74-log-C2); S73c: + 4 default protected items, + 3 bcd input widths, + 3 by the split of the function result type range; S73b: + 5 split parts; S73: + 206 (25 initial value items, 179 split parts, + 4 - 2 by split-item); S72: + 10 (8 function block items, 2 meaning items); S68: + 197 meaning items (tests/test_d22_*);
        #                                                   S65: - 2 deleted, + 21 new; before: 1,630 =
        #                                                   1,197 + 57 new items + 1 from a split (page review)
        #                                                   + 140 checked "should" proposals + 55 from the
        #                                                   splits into one question each (tests/test_d22_*)
        #                                                   + 50 from one question per item (16 by split-item
        #                                                   of 9 behaviour items, 34 new feature items)
        #                                                   + 1 from the split of the array lower bounds
        #                                                   + 7 unary +/- by type (tests/test_d55_*)
        #                                                   + 28 comparison and 16 var_temp / var_in_out by
        #                                                   type (tests/test_d57_*, tests/test_d60_*)
        #                                                   + 19 arithmetic, abs and max / min by type
        #                                                   (tests/test_d59_*)
        #                                                   + 18 case / while / repeat, len / find and
        #                                                   endianness by type (tests/test_d61_*)
        #                                                   + 14 owner answers (tests/test_d65_*)
        #                                                   + 17 assignment by type and implicit conversions,
        #                                                   - 3 merged (tests/test_d58_*)
        #                                                   + 2 result type ranges (tests/test_d54_*)
        #                                                   + 11 remaining types and constants items
        #                                                   (tests/test_d67_*)


if __name__ == "__main__":
    unittest.main()
