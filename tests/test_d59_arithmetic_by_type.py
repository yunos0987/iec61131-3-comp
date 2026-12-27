"""Arithmetic, abs, partial access and max / min / limit asked per data-type category (packet D59).

A cell is (area, category, question). The areas are the operators + and - (operators.add_sub), *, / and mod
(operators.mul_div_mod), ** (operators.expt), partial access (operators.partial_access), the function abs
(stdfunc.abs), the arithmetic functions add, sub, mul, div, mod and expt (stdfunc.arithmetic.*, and stdfunc.time.*
for durations and dates) and the selection functions max, min and limit (stdfunc.selection, stdfunc.max,
stdfunc.min, stdfunc.limit). The question names the operator or function and what is asked: that it works on the
category ("+", "add mul", ...), what happens out of the type's range ("out_of_range +"), on division by 0
("by_zero /"), with the literal 0 ("literal_zero /"), with negative operands, or with operands of two types.

TABLE holds the answer of every cell: one item id (of the D59 sections or of another section), a tuple of the items
per elementary type that answer the cell together (real and lreal, byte ... lword), or a NoItem with the reason
the cell has no item (not in IEC 61131-3, a gap left to the owner, asked by another cell). No item answers two
cells. Every item of the D59 sections is in TABLE or in OTHER (items that ask something else than a category).
Items of other sections that were read and answer no cell are in ELSEWHERE.

Each new and narrowed item names its own category and no other in its title and in its criterion, in both
languages, by category words (符号付き整数 / signed integer, 実数 / real, ...); a longer word is taken out before a
shorter one is looked for (符号なし整数 before 整数, 日付時刻 before 日付, bit string before string, ...). Their
titles and criteria are pinned word for word, the examples are checked with a small evaluator of IEC 61131-3
arithmetic, and the narrowed items keep id, kind, basis, rows and section.
"""

import re
import unittest

from tests import helpers
from tests.test_item_marks import demo_product
from tests.test_p7a_page_changes import real_copy
from tools.compat import derive
from tools.compat.validate import load_tree


class NoItem(str):
    """The reason a cell has no item."""


NOT_STD = NoItem("not in the standard, left out (R20 section 2)")
GAP = NoItem("gap: no item yet, owner question in the D59 report")
LIMIT_REP = NoItem("limit is defined from max and min: asked by the max_min item of the category")
NO_ORDER = NoItem("no order is defined for structures and arrays")

D59_SECTIONS = ["operators.add_sub", "operators.mul_div_mod", "operators.expt", "operators.partial_access",
                "stdfunc.abs", "stdfunc.arithmetic.extensible", "stdfunc.arithmetic.non_extensible",
                "stdfunc.selection", "stdfunc.max", "stdfunc.min", "stdfunc.limit"]
# sections whose items may answer a cell (read only in D59)
READ_ONLY = ("types.integer", "types.real", "stdfunc.time.add", "stdfunc.time.sub", "stdfunc.time.mul_div",
             "stdfunc.enum", "variables.var_in_out", "expressions.type_conversion")

AS, MD, EX, PA = "operators.add_sub.", "operators.mul_div_mod.", "operators.expt.", "operators.partial_access."
TI, TR = "types.integer.", "types.real."
AE, AN = "stdfunc.arithmetic.extensible.", "stdfunc.arithmetic.non_extensible."
TA, TS, TM = "stdfunc.time.add.", "stdfunc.time.sub.", "stdfunc.time.mul_div."
SEL = "stdfunc.selection."
# added as stdfunc.selection.max_min_enum; moved to the section of the enumerated type functions in S65
# (rename-item --section; it stays right after max_min_wstring in the item order)
ENUM_MM = "stdfunc.enum.max_min"
# S73: ENUM_MM was narrowed to max; min is the item after it
ENUM_MIN = "stdfunc.enum.min"
OA, OM, OE, OP = "operators.add_sub", "operators.mul_div_mod", "operators.expt", "operators.partial_access"
FA, FR, FS = "stdfunc.abs", "stdfunc.arithmetic", "stdfunc.selection"

TABLE = {
    # + and -
    (OA, "signed_integer", "+"): AS + "add",
    (OA, "signed_integer", "-"): AS + "sub",
    (OA, "unsigned_integer", "+ -"): AS + "unsigned_integer",
    (OA, "real", "+ -"): AS + "real",
    (OA, "bit_string", "+ -"): NOT_STD,
    (OA, "time", "+"): AS + "add_duration",
    (OA, "time", "-"): AS + "sub_duration",
    (OA, "ltime", "+"): AS + "add_duration_ltime",
    (OA, "ltime", "-"): AS + "sub_duration_ltime",
    (OA, "tod_time", "+"): AS + "add_tod_time",
    (OA, "tod_time", "-"): AS + "sub_tod_time",
    (OA, "ltod_ltime", "+"): AS + "add_ltod_ltime",
    (OA, "ltod_ltime", "-"): AS + "sub_ltod_ltime",
    (OA, "dt_time", "+"): AS + "add_dt_time",
    (OA, "dt_time", "-"): AS + "sub_dt_time",
    (OA, "ldt_ltime", "+"): AS + "add_ldt_ltime",
    (OA, "ldt_ltime", "-"): AS + "sub_ldt_ltime",
    (OA, "date_date", "-"): AS + "sub_date_date",
    (OA, "ldate_ldate", "-"): AS + "sub_ldate_ldate",
    (OA, "tod_tod", "-"): AS + "sub_tod_tod",
    (OA, "ltod_ltod", "-"): AS + "sub_ltod_ltod",
    (OA, "dt_dt", "-"): AS + "sub_dt_dt",
    (OA, "ldt_ldt", "-"): AS + "sub_ldt_ldt",
    # S73: the out-of-range and division-by-zero items moved from types.integer / types.real to the sections of
    # their operators (rename-item)
    (OA, "signed_integer", "out_of_range +"): AS + "add_overflow",
    (OA, "signed_integer", "out_of_range -"): AS + "sub_overflow",
    (OA, "signed_integer", "out_of_range + of constants"): AS + "constant_expression_overflow",
    (OA, "unsigned_integer", "out_of_range +"): AS + "unsigned_add_overflow",
    (OA, "unsigned_integer", "out_of_range -"): AS + "unsigned_sub_overflow",
    (OA, "real", "out_of_range +"): (AS + "add_overflow_real", AS + "add_overflow_lreal"),
    (OA, "real", "out_of_range -"): (AS + "sub_overflow_real", AS + "sub_overflow_lreal"),
    (OA, "time", "out_of_range +"): AS + "add_duration_out_of_range",
    (OA, "time", "out_of_range -"): AS + "sub_duration_out_of_range",
    (OA, "ltime", "out_of_range +"): AS + "add_duration_ltime_out_of_range",
    (OA, "ltime", "out_of_range -"): AS + "sub_duration_ltime_out_of_range",
    (OA, "tod_time", "out_of_range +"): AS + "add_tod_time_out_of_range",
    (OA, "tod_time", "out_of_range -"): AS + "sub_tod_time_out_of_range",
    (OA, "ltod_ltime", "out_of_range +"): AS + "add_ltod_ltime_out_of_range",
    (OA, "ltod_ltime", "out_of_range -"): AS + "sub_ltod_ltime_out_of_range",
    (OA, "dt_time", "out_of_range +"): AS + "add_dt_time_out_of_range",
    (OA, "dt_time", "out_of_range -"): AS + "sub_dt_time_out_of_range",
    (OA, "ldt_ltime", "out_of_range +"): AS + "add_ldt_ltime_out_of_range",
    (OA, "ldt_ltime", "out_of_range -"): AS + "sub_ldt_ltime_out_of_range",
    (OA, "date_date", "out_of_range -"): AS + "sub_date_date_out_of_range",
    (OA, "ldate_ldate", "out_of_range -"): AS + "sub_ldate_ldate_out_of_range",
    (OA, "tod_tod", "out_of_range -"): AS + "sub_tod_tod_out_of_range",
    (OA, "dt_dt", "out_of_range -"): AS + "sub_dt_dt_out_of_range",
    (OA, "ldt_ldt", "out_of_range -"): AS + "sub_ldt_ldt_out_of_range",
    (OA, "integer_and_real", "mixed + -"): AS + "mixed_int_real",
    (OA, "integers_of_two_widths", "mixed + -"): "expressions.type_conversion.implicit.operands",
    # *, / and mod
    (OM, "signed_integer", "*"): MD + "multiply",
    (OM, "signed_integer", "/"): MD + "divide",
    (OM, "signed_integer", "mod"): MD + "modulo",
    (OM, "signed_integer", "negative operands /"): MD + "integer_division_truncation",
    (OM, "signed_integer", "negative operands mod"): MD + "modulo_sign",
    (OM, "unsigned_integer", "* / mod"): MD + "unsigned_integer",
    (OM, "real", "* /"): MD + "real",
    (OM, "real", "mod"): NOT_STD,
    (OM, "bit_string", "* / mod"): NOT_STD,
    (OM, "time", "*"): MD + "multiply_duration",
    (OM, "time", "/ number"): MD + "divide_duration_number",
    (OM, "time", "/ duration"): MD + "divide_duration_duration",
    (OM, "ltime", "*"): MD + "multiply_duration_ltime",
    (OM, "ltime", "/ number"): MD + "divide_duration_number_ltime",
    (OM, "ltime", "/ duration"): MD + "divide_duration_duration_ltime",
    (OM, "signed_integer", "out_of_range *"): MD + "mul_overflow",
    (OM, "signed_integer", "out_of_range /"): MD + "div_overflow",
    (OM, "unsigned_integer", "out_of_range *"): MD + "unsigned_mul_overflow",
    (OM, "real", "out_of_range *"): (MD + "mul_overflow_real", MD + "mul_overflow_lreal"),
    (OM, "real", "out_of_range /"): (MD + "div_overflow_real", MD + "div_overflow_lreal"),
    (OM, "time", "out_of_range *"): MD + "multiply_duration_out_of_range",
    (OM, "time", "out_of_range / number"): MD + "div_duration_number_out_of_range",
    (OM, "ltime", "out_of_range *"): MD + "mul_duration_ltime_out_of_range",
    (OM, "ltime", "out_of_range / number"): MD + "div_duration_ltime_out_of_range",
    (OM, "integer", "by_zero /"): MD + "integer_division_by_zero",
    (OM, "integer", "by_zero mod"): MD + "modulo_by_zero",
    (OM, "real", "by_zero /"): (MD + "nonzero_by_zero_real", MD + "nonzero_by_zero_lreal",
                                MD + "zero_by_zero_real", MD + "zero_by_zero_lreal"),
    (OM, "integer", "literal_zero /"): MD + "integer_division_literal_zero",
    (OM, "integer", "literal_zero mod"): MD + "modulo_literal_zero",
    # **
    (OE, "real_base", "**"): EX + "power",
    (OE, "integer_base", "**"): EX + "integer_base",
    (OE, "real_base", "out_of_range **"): (EX + "expt_overflow_real", EX + "expt_overflow_lreal"),
    # partial access
    (OP, "bit_string", "partial access"): (PA + "byte_bit", PA + "word_bit", PA + "dword_bit", PA + "lword_bit",
                                           PA + "word_byte", PA + "dword_byte", PA + "lword_byte",
                                           PA + "dword_word", PA + "lword_word", PA + "lword_dword"),
    (OP, "bit_string", "partial access as a var_in_out argument"): "variables.var_in_out.bit_access_argument",
    (OP, "integer", "partial access"): NOT_STD,
    # abs
    (FA, "signed_integer", "abs"): "stdfunc.abs.abs",
    (FA, "unsigned_integer", "abs"): "stdfunc.abs.unsigned_integer",
    (FA, "real", "abs"): "stdfunc.abs.real",
    (FA, "signed_integer", "out_of_range abs"): "stdfunc.abs.most_negative_integer",
    # add, sub, mul, div, mod, expt
    (FR, "signed_integer", "add"): AE + "add",
    (FR, "signed_integer", "sub"): AN + "sub",
    (FR, "signed_integer", "mul"): AE + "mul",
    (FR, "signed_integer", "div"): AN + "div_integer_truncation",
    (FR, "signed_integer", "mod"): AN + "mod",
    (FR, "signed_integer", "negative operands mod"): AN + "mod_sign",
    # S73: one function per item
    (FR, "unsigned_integer", "add"): AE + "unsigned_integer",
    (FR, "unsigned_integer", "mul"): AE + "unsigned_integer_mul",
    (FR, "unsigned_integer", "sub"): AN + "unsigned_integer",
    (FR, "unsigned_integer", "div"): AN + "unsigned_integer_div",
    (FR, "unsigned_integer", "mod"): AN + "unsigned_integer_mod",
    (FR, "real", "add"): AE + "real",
    (FR, "real", "mul"): AE + "real_mul",
    (FR, "real", "sub"): AN + "sub_real",
    (FR, "real", "div"): AN + "div",
    (FR, "real", "mod"): NOT_STD,
    (FR, "bit_string", "add sub mul div mod"): NOT_STD,
    (FR, "real_base", "expt"): AN + "expt",
    (FR, "real_base", "expt integer exponent"): AN + "expt_integer_exponent",
    (FR, "integer_base", "expt"): NOT_STD,
    (FR, "time", "add"): TA + "overloaded_time_short",
    (FR, "time", "sub"): TS + "overloaded_time_short",
    (FR, "time", "mul"): TM + "overloaded_mul_short",
    (FR, "time", "div number"): TM + "overloaded_div_number_short",
    (FR, "time", "div duration"): TM + "overloaded_div_time_lint_short",
    (FR, "time", "mod"): TM + "overloaded_mod_short",
    (FR, "ltime", "add"): TA + "overloaded_time_long",
    (FR, "ltime", "sub"): TS + "overloaded_time_long",
    (FR, "ltime", "mul"): TM + "overloaded_mul_long",
    (FR, "ltime", "div number"): TM + "overloaded_div_number_long",
    (FR, "ltime", "div duration"): TM + "overloaded_div_time_lint_long",
    (FR, "ltime", "mod"): TM + "overloaded_mod_long",
    (FR, "tod_time", "add"): TA + "overloaded_tod_short",
    (FR, "tod_time", "sub"): TS + "overloaded_tod_time_short",
    (FR, "ltod_ltime", "add"): TA + "overloaded_tod_long",
    (FR, "ltod_ltime", "sub"): TS + "overloaded_tod_time_long",
    (FR, "dt_time", "add"): TA + "overloaded_dt_short",
    (FR, "dt_time", "sub"): TS + "overloaded_dt_time_short",
    (FR, "ldt_ltime", "add"): TA + "overloaded_dt_long",
    (FR, "ldt_ltime", "sub"): TS + "overloaded_dt_time_long",
    (FR, "date_date", "sub"): TS + "overloaded_date_date_short",
    (FR, "ldate_ldate", "sub"): TS + "overloaded_date_date_long",
    (FR, "tod_tod", "sub"): TS + "overloaded_tod_tod_short",
    (FR, "ltod_ltod", "sub"): TS + "overloaded_tod_tod_long",
    (FR, "dt_dt", "sub"): TS + "overloaded_dt_dt_short",
    (FR, "ldt_ldt", "sub"): TS + "overloaded_dt_dt_long",
    (FR, "signed_integer", "out_of_range add"): AE + "add_integer_overflow",
    (FR, "signed_integer", "out_of_range sub"): AN + "sub_integer_overflow",
    (FR, "signed_integer", "out_of_range mul"): AE + "mul_integer_overflow",
    (FR, "signed_integer", "out_of_range div"): AN + "div_integer_overflow",
    (FR, "unsigned_integer", "out_of_range add"): AE + "add_unsigned_integer_overflow",
    (FR, "unsigned_integer", "out_of_range sub"): AN + "sub_unsigned_integer_overflow",
    (FR, "unsigned_integer", "out_of_range mul"): AE + "mul_unsigned_integer_overflow",
    (FR, "real", "out_of_range add"): (AE + "add_overflow_real", AE + "add_overflow_lreal"),
    (FR, "real", "out_of_range sub"): (AN + "sub_overflow_real", AN + "sub_overflow_lreal"),
    (FR, "real", "out_of_range mul"): (AE + "mul_overflow_real", AE + "mul_overflow_lreal"),
    (FR, "real", "out_of_range div"): (AN + "div_overflow_real", AN + "div_overflow_lreal"),
    (FR, "real_base", "out_of_range expt"): (AN + "expt_overflow_real", AN + "expt_overflow_lreal"),
    (FR, "time", "out_of_range add"): TA + "add_time_out_of_range",
    (FR, "time", "out_of_range sub"): TS + "sub_time_out_of_range",
    (FR, "time", "out_of_range mul"): TM + "mul_time_out_of_range",
    (FR, "time", "out_of_range div number"): TM + "div_time_out_of_range",
    (FR, "ltime", "out_of_range add"): TA + "add_ltime_out_of_range",
    (FR, "ltime", "out_of_range sub"): TS + "sub_ltime_out_of_range",
    (FR, "ltime", "out_of_range mul"): TM + "mul_ltime_out_of_range",
    (FR, "ltime", "out_of_range div number"): TM + "div_ltime_out_of_range",
    (FR, "tod_time", "out_of_range add"): TA + "add_tod_time_out_of_range",
    (FR, "tod_time", "out_of_range sub"): TS + "sub_tod_time_out_of_range",
    (FR, "ltod_ltime", "out_of_range add"): TA + "add_ltod_ltime_out_of_range",
    (FR, "ltod_ltime", "out_of_range sub"): TS + "sub_ltod_ltime_out_of_range",
    (FR, "dt_time", "out_of_range add"): TA + "add_dt_time_out_of_range",
    (FR, "dt_time", "out_of_range sub"): TS + "sub_dt_time_out_of_range",
    (FR, "ldt_ltime", "out_of_range add"): TA + "add_ldt_ltime_out_of_range",
    (FR, "ldt_ltime", "out_of_range sub"): TS + "sub_ldt_ltime_out_of_range",
    (FR, "date_date", "out_of_range sub"): TS + "sub_date_date_out_of_range",
    (FR, "ldate_ldate", "out_of_range sub"): TS + "sub_ldate_ldate_out_of_range",
    (FR, "tod_tod", "out_of_range sub"): TS + "sub_tod_tod_out_of_range",
    (FR, "dt_dt", "out_of_range sub"): TS + "sub_dt_dt_out_of_range",
    (FR, "ldt_ldt", "out_of_range sub"): TS + "sub_ldt_ldt_out_of_range",
    (FR, "integer", "by_zero div"): AN + "div_integer_by_zero",
    (FR, "integer", "by_zero mod"): AN + "mod_by_zero",
    (FR, "real", "by_zero div"): (AN + "div_nonzero_by_zero_real", AN + "div_nonzero_by_zero_lreal",
                                  AN + "div_zero_by_zero_real", AN + "div_zero_by_zero_lreal"),
    (FR, "integer", "literal_zero div"): AN + "div_integer_literal_zero",
    (FR, "integer", "literal_zero mod"): AN + "mod_literal_zero",
    # max, min and limit (and sel, mux, move on types that are not elementary)
    (FS, "signed_integer", "max"): "stdfunc.max.max",
    (FS, "signed_integer", "min"): "stdfunc.min.min",
    (FS, "signed_integer", "limit"): "stdfunc.limit.limit",
    # S73: one function and one type per item (max first, min after it)
    (FS, "unsigned_integer", "max"): SEL + "max_min_unsigned",
    (FS, "unsigned_integer", "min"): SEL + "min_unsigned",
    (FS, "unsigned_integer", "limit"): LIMIT_REP,
    (FS, "real", "max"): SEL + "max_min_real",
    (FS, "real", "min"): SEL + "min_real",
    (FS, "real", "limit"): LIMIT_REP,
    (FS, "bit_string", "max"): SEL + "max_min_bit_string",
    (FS, "bit_string", "min"): SEL + "min_bit_string",
    (FS, "bit_string", "limit"): LIMIT_REP,
    (FS, "bool", "max"): SEL + "max_min_bool",
    (FS, "bool", "min"): SEL + "min_bool",
    (FS, "bool", "limit"): LIMIT_REP,
    (FS, "duration", "max min"): SEL + "max_non_numeric",
    (FS, "duration", "limit"): SEL + "limit_non_numeric",
    (FS, "date_time", "max date"): SEL + "max_min_date_time",
    (FS, "date_time", "max tod"): SEL + "max_tod",
    (FS, "date_time", "max dt"): SEL + "max_dt",
    (FS, "date_time", "min date"): SEL + "min_date",
    (FS, "date_time", "min tod"): SEL + "min_tod",
    (FS, "date_time", "min dt"): SEL + "min_dt",
    (FS, "date_time", "limit"): LIMIT_REP,
    (FS, "long_date_time", "max ldate"): SEL + "max_min_long_date_time",
    (FS, "long_date_time", "max ltod"): SEL + "max_ltod",
    (FS, "long_date_time", "max ldt"): SEL + "max_ldt",
    (FS, "long_date_time", "min ldate"): SEL + "min_ldate",
    (FS, "long_date_time", "min ltod"): SEL + "min_ltod",
    (FS, "long_date_time", "min ldt"): SEL + "min_ldt",
    (FS, "long_date_time", "limit"): LIMIT_REP,
    (FS, "char", "max char"): SEL + "max_min_char",
    (FS, "char", "max wchar"): SEL + "max_wchar",
    (FS, "char", "min char"): SEL + "min_char",
    (FS, "char", "min wchar"): SEL + "min_wchar",
    (FS, "char", "limit"): LIMIT_REP,
    (FS, "string", "max min"): SEL + "min_non_numeric",
    (FS, "string", "limit"): LIMIT_REP,
    (FS, "wstring", "max"): SEL + "max_min_wstring",
    (FS, "wstring", "min"): SEL + "min_wstring",
    (FS, "wstring", "limit"): LIMIT_REP,
    (FS, "enumeration", "max"): ENUM_MM,
    (FS, "enumeration", "min"): ENUM_MIN,
    (FS, "enumeration", "limit"): LIMIT_REP,
    (FS, "structure_array", "max min"): NO_ORDER,
    (FS, "structure_array", "limit"): NO_ORDER,
    (FS, "enumeration", "sel"): "stdfunc.enum.sel",
    (FS, "enumeration", "mux"): "stdfunc.enum.mux",
    (FS, "structure_array", "move"): SEL + "user_defined_types",
    (FS, "structure_array", "sel"): SEL + "user_defined_types_sel",
    (FS, "structure_array", "mux"): SEL + "user_defined_types_mux",
}

# the type categories of packet D59 (Do 1) per area: each has at least one cell in TABLE
CANDIDATES = {
    OA: ["signed_integer", "unsigned_integer", "real", "time", "ltime", "tod_time", "ltod_ltime", "dt_time",
         "ldt_ltime", "date_date", "ldate_ldate", "tod_tod", "ltod_ltod", "dt_dt", "ldt_ldt", "bit_string"],
    OM: ["signed_integer", "unsigned_integer", "real", "time", "ltime"],
    OE: ["real_base", "integer_base"],
    OP: ["bit_string", "integer"],
    FA: ["signed_integer", "unsigned_integer", "real"],
    FR: ["signed_integer", "unsigned_integer", "real", "time", "ltime", "tod_time", "ltod_ltime", "dt_time",
         "ldt_ltime", "date_date", "ldate_ldate", "tod_tod", "ltod_ltod", "dt_dt", "ldt_ldt", "real_base",
         "integer_base"],
    FS: ["signed_integer", "unsigned_integer", "real", "bit_string", "bool", "duration", "date_time",
         "long_date_time", "char", "string", "wstring", "enumeration", "structure_array"],
}

# items of the D59 sections that ask something else than a category
OTHER = [
    EX + "left_associative", EX + "negative_base_fraction", EX + "zero_to_zero", EX + "zero_negative_exponent",
    PA + "bit_shorthand", PA + "position_out_of_range_rejected", PA + "direct_variable_rejected",
    PA + "write_target", PA + "on_literal", PA + "on_expression", PA + "same_width",
    # S73: split parts of position_out_of_range_rejected and same_width; and two items moved from types.real and
    # types.duration (rename-item) that ask a subnormal result and the order of the operands
    PA + "byte_out_of_range_rejected", PA + "same_width_lword", MD + "denormal", MD + "number_times_duration",
    AE + "add_three_or_more", AE + "mul_three_or_more", AE + "formal_input_names", AE + "max_inputs",
    AN + "mod_name_call_in_st", AN + "expt_zero_negative_exponent", AN + "expt_zero_to_zero",
    AN + "expt_negative_base_fraction",
    "stdfunc.limit.input_names", "stdfunc.limit.mn_greater_than_mx",
]
# items of other sections that were read and answer no cell: numeric functions in general, the typed time
# functions (add_time ...), the zero divisors of durations, the type of a result or of a literal, the ordering of
# enumerated values (the basis of max_min_enum), the unary operators
ELSEWHERE = [
    "stdfunc.numeric.common.overloaded_names", "stdfunc.numeric.common.typed_names",
    "stdfunc.numeric.common.error_signal", "stdfunc.numeric.common.accuracy",
    "stdfunc.numeric.common.intermediate_overflow", "stdfunc.numeric.common.real_argument_result_type",  # S70
    # S73: the parts split from real_argument_result_type
    "stdfunc.numeric.common.real_argument_result_type_abs", "stdfunc.numeric.common.real_argument_result_type_add",
    "stdfunc.numeric.common.real_argument_result_type_expt",
    "stdfunc.sqrt.nan_operand_real",
    "stdfunc.sqrt.nan_operand_lreal", "stdfunc.sqrt.infinite_operand_real",
    "stdfunc.sqrt.infinite_operand_lreal", "stdfunc.numeric.common.negative_zero",
    "expressions.type_conversion.result_type", "expressions.type_conversion.untyped_literal_type",
    "operators.comparison.enum_ordering", "stdfunc.comparison.gt_on_enum",
    "operators.unary_plus_minus.minus", "operators.unary_plus_minus.minus_real", "operators.unary_plus_minus.plus",
    "operators.unary_plus_minus.min_negation", "operators.unary_plus_minus.minus_unsigned",
    "operators.unary_plus_minus.minus_duration", "operators.unary_plus_minus.plus_duration",
    "operators.unary_plus_minus.minus_duration_ltime", "operators.unary_plus_minus.plus_duration_ltime",
    "operators.unary_plus_minus.minus_bit_string", "operators.unary_plus_minus.plus_bit_string",
]
TIME_SECTIONS = ("stdfunc.time.add", "stdfunc.time.sub", "stdfunc.time.mul_div")
# the items of TIME_SECTIONS that answer no cell (typed function names, real factors, lreal divisors, zero divisors)
TIME_ELSEWHERE = [TA + n for n in ("add_time", "add_ltime", "add_tod_time", "add_ltod_ltime", "add_dt_time",
                                    "add_ldt_ltime")] + [
    TS + n for n in ("sub_time", "sub_ltime", "sub_date_date", "sub_ldate_ldate", "sub_tod_time", "sub_ltod_ltime",
                     "sub_tod_tod", "sub_ltod_ltod", "sub_dt_time", "sub_ldt_ltime", "sub_dt_dt", "sub_ldt_ldt",
                     "negative_duration")] + [                              # negative_duration: S65
    TM + n for n in ("mul_time", "mul_ltime", "div_time", "div_ltime", "div_time_to_lint", "div_ltime_to_lint",
                     "mod_time", "mod_ltime", "div_time_lreal", "div_ltime_lreal", "mul_time_real_factor",
                     "div_time_real_factor", "div_time_number_zero_divisor", "div_time_time_zero_divisor",
                     "mod_time_zero_divisor", "div_ltime_number_zero_divisor", "div_ltime_time_zero_divisor",
                     "mod_ltime_zero_divisor")]

# behaviour items with basis standard and a list of conforming values in the D59 sections; S74: none (until S74
# mod_name_call_in_st with ["accepted"], now a yes/no item)
CONFORMING = {}

# new items: (kind, basis, the item right before it); S74: the enumeration items max / min became yes/no items
# (until S74 behaviour items with the choices declaration_order / rejected / other)
FEATURE, BEHAVIOUR = ("feature", "standard"), ("feature", "implementer_specific")
NEW = {
    AS + "unsigned_integer": FEATURE + (AS + "sub",),
    AS + "real": FEATURE + (AS + "unsigned_integer",),
    MD + "unsigned_integer": FEATURE + (MD + "modulo",),
    MD + "real": FEATURE + (MD + "unsigned_integer",),
    "stdfunc.abs.unsigned_integer": FEATURE + ("stdfunc.abs.abs",),
    "stdfunc.abs.real": FEATURE + ("stdfunc.abs.unsigned_integer",),
    # S73: the item before is the last part of the split item before it
    AE + "unsigned_integer": FEATURE + (AE + "mul",),
    AE + "real": FEATURE + (AE + "unsigned_integer_mul",),
    AN + "sub_real": FEATURE + (AN + "sub",),
    AN + "unsigned_integer": FEATURE + (AN + "mod",),
    SEL + "max_min_unsigned": FEATURE + (SEL + "limit_non_numeric",),
    SEL + "max_min_real": FEATURE + (SEL + "min_unsigned",),
    SEL + "max_min_bit_string": FEATURE + (SEL + "min_real",),
    SEL + "max_min_bool": FEATURE + (SEL + "min_bit_string",),
    SEL + "max_min_date_time": FEATURE + (SEL + "min_bool",),
    SEL + "max_min_long_date_time": FEATURE + (SEL + "min_dt",),
    SEL + "max_min_char": FEATURE + (SEL + "min_ldt",),
    SEL + "max_min_wstring": FEATURE + (SEL + "min_wchar",),
    ENUM_MM: BEHAVIOUR + (SEL + "min_wstring",),
}
# S73: the parts split from the items of NEW (the old id was narrowed to the first part), each right after the part
# before it
S73_NEW = {}
for _first, _parts in (
        (AE + "unsigned_integer", [AE + "unsigned_integer_mul"]), (AE + "real", [AE + "real_mul"]),
        (AN + "unsigned_integer", [AN + "unsigned_integer_div", AN + "unsigned_integer_mod"]),
        (SEL + "max_min_unsigned", [SEL + "min_unsigned"]), (SEL + "max_min_real", [SEL + "min_real"]),
        (SEL + "max_min_bit_string", [SEL + "min_bit_string"]), (SEL + "max_min_bool", [SEL + "min_bool"]),
        (SEL + "max_min_date_time", [SEL + n for n in ("max_tod", "max_dt", "min_date", "min_tod", "min_dt")]),
        (SEL + "max_min_long_date_time", [SEL + n for n in ("max_ltod", "max_ldt", "min_ldate", "min_ltod",
                                                            "min_ldt")]),
        (SEL + "max_min_char", [SEL + n for n in ("max_wchar", "min_char", "min_wchar")]),
        (SEL + "max_min_wstring", [SEL + "min_wstring"]), (ENUM_MM, [ENUM_MIN])):
    for _before, _part in zip([_first] + _parts, _parts):
        S73_NEW[_part] = NEW[_first][:2] + (_before,)

# title, title_en, criterion, criterion_en of every new and narrowed item, word for word
TEXTS = {
    "operators.add_sub.unsigned_integer": ("符号なし整数型の + ・ - による加減算",
        "Addition and subtraction of unsigned integers with + and -",
        "符号なし整数型どうしを + と - で計算でき、uint#40000 + uint#20000 が uint#60000、uint#60000 - uint#20000 が uint#40000 になる",
        "Two unsigned integers can be added and subtracted: uint#40000 + uint#20000 gives uint#60000 and uint#60000 - uint#20000 gives uint#40000"),
    "operators.add_sub.real": ("実数型の + ・ - による加減算",
        "Addition and subtraction of reals with + and -",
        "実数型どうしを + と - で計算でき、1.5 + 2.25 が 3.75、1.5 - 2.25 が -0.75 になる",
        "Two reals can be added and subtracted: 1.5 + 2.25 gives 3.75 and 1.5 - 2.25 gives -0.75"),
    "operators.mul_div_mod.unsigned_integer": ("符号なし整数型の * ・ / ・ mod",
        "*, / and mod on unsigned integers",
        "符号なし整数型どうしで、uint#300 * uint#200 が uint#60000、uint#60000 / uint#7 が uint#8571、uint#60000 mod uint#7 が uint#3 になる",
        "On two unsigned integers, uint#300 * uint#200 gives uint#60000, uint#60000 / uint#7 gives uint#8571 and uint#60000 mod uint#7 gives uint#3"),
    "operators.mul_div_mod.real": ("実数型の * ・ / による乗除算",
        "Multiplication and division of reals with * and /",
        "実数型どうしを * と / で計算でき、1.5 * 2.0 が 3.0、7.5 / 2.0 が 3.75 になる",
        "Two reals can be multiplied and divided: 1.5 * 2.0 gives 3.0 and 7.5 / 2.0 gives 3.75"),
    "stdfunc.abs.unsigned_integer": ("符号なし整数型への abs ファンクション",
        "abs function on unsigned integers",
        "符号なし整数型の引数を受け付け、値をそのまま返し、abs(usint#200) が usint#200 になる",
        "abs accepts unsigned integer arguments and returns them unchanged: abs(usint#200) yields usint#200"),
    "stdfunc.abs.real": ("実数型への abs ファンクション",
        "abs function on reals",
        "実数型の引数を受け付け、abs(-7.25) が 7.25、abs(7.25) が 7.25 になる",
        "abs accepts real arguments: abs(-7.25) yields 7.25 and abs(7.25) yields 7.25"),
    # S73: narrowed to one function (add, sub, max) each, the other functions in the items after them (S73_NEW)
    "stdfunc.arithmetic.extensible.unsigned_integer": ("符号なし整数型への add ファンクション",
        "add function on unsigned integers",
        "符号なし整数型どうしで、add(uint#40000, uint#20000) が uint#60000 になる",
        "On two unsigned integers, add(uint#40000, uint#20000) yields uint#60000"),
    "stdfunc.arithmetic.extensible.unsigned_integer_mul": ("符号なし整数型への mul ファンクション",
        "mul function on unsigned integers",
        "符号なし整数型どうしで、mul(uint#300, uint#200) が uint#60000 になる",
        "On two unsigned integers, mul(uint#300, uint#200) yields uint#60000"),
    "stdfunc.arithmetic.extensible.real": ("実数型への add ファンクション",
        "add function on reals",
        "実数型どうしで、add(1.5, 2.25) が 3.75 になる",
        "On two reals, add(1.5, 2.25) yields 3.75"),
    "stdfunc.arithmetic.extensible.real_mul": ("実数型への mul ファンクション",
        "mul function on reals",
        "実数型どうしで、mul(1.5, 2.0) が 3.0 になる",
        "On two reals, mul(1.5, 2.0) yields 3.0"),
    "stdfunc.arithmetic.non_extensible.sub_real": ("実数型への sub ファンクション",
        "sub function on reals",
        "実数型どうしで、sub(1.5, 2.25) が -0.75 になる",
        "On two reals, sub(1.5, 2.25) yields -0.75"),
    "stdfunc.arithmetic.non_extensible.unsigned_integer": ("符号なし整数型への sub ファンクション",
        "sub function on unsigned integers",
        "符号なし整数型どうしで、sub(uint#60000, uint#20000) が uint#40000 になる",
        "On two unsigned integers, sub(uint#60000, uint#20000) yields uint#40000"),
    "stdfunc.arithmetic.non_extensible.unsigned_integer_div": ("符号なし整数型への div ファンクション",
        "div function on unsigned integers",
        "符号なし整数型どうしで、div(uint#60000, uint#7) が uint#8571 になる",
        "On two unsigned integers, div(uint#60000, uint#7) yields uint#8571"),
    "stdfunc.arithmetic.non_extensible.unsigned_integer_mod": ("符号なし整数型への mod ファンクション",
        "mod function on unsigned integers",
        "符号なし整数型どうしで、mod(uint#60000, uint#7) が uint#3 になる",
        "On two unsigned integers, mod(uint#60000, uint#7) yields uint#3"),
    # S73: the max_min items ask max, on one type each; min and the other types follow them
    "stdfunc.selection.max_min_unsigned": ("max を符号なし整数型の値に使う",
        "max on unsigned integers",
        "符号なし整数型の値で、max(uint#40000, uint#30000) が uint#40000 を返す",
        "On unsigned integers, max(uint#40000, uint#30000) returns uint#40000"),
    "stdfunc.selection.min_unsigned": ("min を符号なし整数型の値に使う",
        "min on unsigned integers",
        "符号なし整数型の値で、min(uint#40000, uint#30000) が uint#30000 を返す",
        "On unsigned integers, min(uint#40000, uint#30000) returns uint#30000"),
    "stdfunc.selection.max_min_real": ("max を実数型の値に使う",
        "max on reals",
        "実数型の値で、max(1.5, 2.5) が 2.5 を返す",
        "On reals, max(1.5, 2.5) returns 2.5"),
    "stdfunc.selection.min_real": ("min を実数型の値に使う",
        "min on reals",
        "実数型の値で、min(1.5, 2.5) が 1.5 を返す",
        "On reals, min(1.5, 2.5) returns 1.5"),
    "stdfunc.selection.max_min_bit_string": ("max をビット列型の値に使う",
        "max on bit strings",
        "ビット列型の値で、max(word#16#8000, word#16#0001) が word#16#8000 を返す",
        "On bit strings, max(word#16#8000, word#16#0001) returns word#16#8000"),
    "stdfunc.selection.min_bit_string": ("min をビット列型の値に使う",
        "min on bit strings",
        "ビット列型の値で、min(word#16#8000, word#16#0001) が word#16#0001 を返す",
        "On bit strings, min(word#16#8000, word#16#0001) returns word#16#0001"),
    "stdfunc.selection.max_min_bool": ("max を bool の値に使う",
        "max on bool values",
        "bool の値で、max(false, true) が true を返す",
        "On bool values, max(false, true) returns true"),
    "stdfunc.selection.min_bool": ("min を bool の値に使う",
        "min on bool values",
        "bool の値で、min(false, true) が false を返す",
        "On bool values, min(false, true) returns false"),
    "stdfunc.selection.max_min_date_time": ("max を date の値に使う",
        "max on date values",
        "date の値で、max(d#2020-01-01, d#2020-01-02) が d#2020-01-02 を返す",
        "On date values, max(d#2020-01-01, d#2020-01-02) returns d#2020-01-02"),
    "stdfunc.selection.max_tod": ("max を tod の値に使う",
        "max on tod values",
        "tod の値で、max(tod#10:00:00, tod#11:00:00) が tod#11:00:00 を返す",
        "On tod values, max(tod#10:00:00, tod#11:00:00) returns tod#11:00:00"),
    "stdfunc.selection.max_dt": ("max を dt の値に使う",
        "max on dt values",
        "dt の値で、max(dt#2020-01-01-10:00:00, dt#2020-01-02-10:00:00) が dt#2020-01-02-10:00:00 を返す",
        "On dt values, max(dt#2020-01-01-10:00:00, dt#2020-01-02-10:00:00) returns dt#2020-01-02-10:00:00"),
    "stdfunc.selection.min_date": ("min を date の値に使う",
        "min on date values",
        "date の値で、min(d#2020-01-01, d#2020-01-02) が d#2020-01-01 を返す",
        "On date values, min(d#2020-01-01, d#2020-01-02) returns d#2020-01-01"),
    "stdfunc.selection.min_tod": ("min を tod の値に使う",
        "min on tod values",
        "tod の値で、min(tod#10:00:00, tod#11:00:00) が tod#10:00:00 を返す",
        "On tod values, min(tod#10:00:00, tod#11:00:00) returns tod#10:00:00"),
    "stdfunc.selection.min_dt": ("min を dt の値に使う",
        "min on dt values",
        "dt の値で、min(dt#2020-01-01-10:00:00, dt#2020-01-02-10:00:00) が dt#2020-01-01-10:00:00 を返す",
        "On dt values, min(dt#2020-01-01-10:00:00, dt#2020-01-02-10:00:00) returns dt#2020-01-01-10:00:00"),
    "stdfunc.selection.max_min_long_date_time": ("max を ldate の値に使う",
        "max on ldate values",
        "ldate の値で、max(ld#2020-01-01, ld#2020-01-02) が ld#2020-01-02 を返す",
        "On ldate values, max(ld#2020-01-01, ld#2020-01-02) returns ld#2020-01-02"),
    "stdfunc.selection.max_ltod": ("max を ltod の値に使う",
        "max on ltod values",
        "ltod の値で、max(ltod#10:00:00, ltod#11:00:00) が ltod#11:00:00 を返す",
        "On ltod values, max(ltod#10:00:00, ltod#11:00:00) returns ltod#11:00:00"),
    "stdfunc.selection.max_ldt": ("max を ldt の値に使う",
        "max on ldt values",
        "ldt の値で、max(ldt#2020-01-01-10:00:00, ldt#2020-01-02-10:00:00) が ldt#2020-01-02-10:00:00 を返す",
        "On ldt values, max(ldt#2020-01-01-10:00:00, ldt#2020-01-02-10:00:00) returns ldt#2020-01-02-10:00:00"),
    "stdfunc.selection.min_ldate": ("min を ldate の値に使う",
        "min on ldate values",
        "ldate の値で、min(ld#2020-01-01, ld#2020-01-02) が ld#2020-01-01 を返す",
        "On ldate values, min(ld#2020-01-01, ld#2020-01-02) returns ld#2020-01-01"),
    "stdfunc.selection.min_ltod": ("min を ltod の値に使う",
        "min on ltod values",
        "ltod の値で、min(ltod#10:00:00, ltod#11:00:00) が ltod#10:00:00 を返す",
        "On ltod values, min(ltod#10:00:00, ltod#11:00:00) returns ltod#10:00:00"),
    "stdfunc.selection.min_ldt": ("min を ldt の値に使う",
        "min on ldt values",
        "ldt の値で、min(ldt#2020-01-01-10:00:00, ldt#2020-01-02-10:00:00) が ldt#2020-01-01-10:00:00 を返す",
        "On ldt values, min(ldt#2020-01-01-10:00:00, ldt#2020-01-02-10:00:00) returns ldt#2020-01-01-10:00:00"),
    "stdfunc.selection.max_min_char": ("max を char の値に使う",
        "max on char values",
        "char の値で、max(char#'a', char#'b') が char#'b' を返す",
        "On char values, max(char#'a', char#'b') returns char#'b'"),
    "stdfunc.selection.max_wchar": ("max を wchar の値に使う",
        "max on wchar values",
        "wchar の値で、max(wchar#\"a\", wchar#\"b\") が wchar#\"b\" を返す",
        "On wchar values, max(wchar#\"a\", wchar#\"b\") returns wchar#\"b\""),
    "stdfunc.selection.min_char": ("min を char の値に使う",
        "min on char values",
        "char の値で、min(char#'a', char#'b') が char#'a' を返す",
        "On char values, min(char#'a', char#'b') returns char#'a'"),
    "stdfunc.selection.min_wchar": ("min を wchar の値に使う",
        "min on wchar values",
        "wchar の値で、min(wchar#\"a\", wchar#\"b\") が wchar#\"a\" を返す",
        "On wchar values, min(wchar#\"a\", wchar#\"b\") returns wchar#\"a\""),
    "stdfunc.selection.max_min_wstring": ("max を wstring の値に使う",
        "max on wstring values",
        "wstring の値で、max(\"pqr\", \"pqs\") が \"pqs\" を返す",
        "On wstring values, max(\"pqr\", \"pqs\") returns \"pqs\""),
    "stdfunc.selection.min_wstring": ("min を wstring の値に使う",
        "min on wstring values",
        "wstring の値で、min(\"pqr\", \"pqs\") が \"pqr\" を返す",
        "On wstring values, min(\"pqr\", \"pqs\") returns \"pqr\""),
    # S74: yes/no items (s74-log-A: yes = the old declaration_order)
    ENUM_MM: ("max を列挙型の値に使う（宣言の順で比べる）",
        "max on enumerated values (compared in declaration order)",
        "列挙型 Color (eRed, eGreen, eBlue) で max(Color#eRed, Color#eBlue) と書け、結果が Color#eBlue（宣言の順で比べた値）になる",
        "With the enumerated type Color (eRed, eGreen, eBlue), max(Color#eRed, Color#eBlue) can be written and gives Color#eBlue (compared in declaration order)"),
    ENUM_MIN: ("min を列挙型の値に使う（宣言の順で比べる）",
        "min on enumerated values (compared in declaration order)",
        "列挙型 Color (eRed, eGreen, eBlue) で min(Color#eRed, Color#eBlue) と書け、結果が Color#eRed（宣言の順で比べた値）になる",
        "With the enumerated type Color (eRed, eGreen, eBlue), min(Color#eRed, Color#eBlue) can be written and gives Color#eRed (compared in declaration order)"),
    "operators.add_sub.add": ("符号付き整数型の加算演算子 +",
        "Addition operator + on signed integers",
        "符号付き整数型どうしを + で足せ、3 + 5 が 8、-3 + 5 が 2 になる",
        "Two signed integers can be added with +: 3 + 5 gives 8 and -3 + 5 gives 2"),
    "operators.add_sub.sub": ("符号付き整数型の減算演算子 -",
        "Subtraction operator - on signed integers",
        "符号付き整数型どうしを - で引け、10 - 3 が 7、3 - 10 が -7 になる",
        "Two signed integers can be subtracted with -: 10 - 3 gives 7 and 3 - 10 gives -7"),
    "operators.mul_div_mod.multiply": ("符号付き整数型の乗算演算子 *",
        "Multiplication operator * on signed integers",
        "符号付き整数型どうしを * で掛けられ、3 * 4 が 12、-3 * 4 が -12 になる",
        "Two signed integers can be multiplied with *: 3 * 4 gives 12 and -3 * 4 gives -12"),
    "operators.mul_div_mod.divide": ("符号付き整数型の除算演算子 /",
        "Division operator / on signed integers",
        "符号付き整数型どうしを / で割れ、10 / 3 が 3、-10 / 2 が -5 になる",
        "Two signed integers can be divided with /: 10 / 3 gives 3 and -10 / 2 gives -5"),
    "operators.mul_div_mod.modulo": ("符号付き整数型の剰余演算子 mod",
        "Modulo operator mod on signed integers",
        "符号付き整数型どうしの剰余を mod で求められ、10 mod 3 が 1 になる",
        "The remainder of two signed integers can be computed with mod: 10 mod 3 gives 1"),
    "stdfunc.abs.abs": ("符号付き整数型への abs ファンクション",
        "abs function on signed integers",
        "符号付き整数型の引数を受け付け、abs(-5) が 5、abs(5) が 5 になる",
        "abs accepts signed integer arguments: abs(-5) yields 5 and abs(5) yields 5"),
    "stdfunc.arithmetic.extensible.add": ("符号付き整数型への add ファンクション（名前の形）",
        "add function on signed integers, name form",
        "add(a, b) をファンクション名で呼べ、符号付き整数型どうしの和を返し、add(3, -5) が -2 になる",
        "add(a, b) can be called by its name and returns the sum of two signed integers: add(3, -5) yields -2"),
    "stdfunc.arithmetic.extensible.mul": ("符号付き整数型への mul ファンクション（名前の形）",
        "mul function on signed integers, name form",
        "mul(a, b) をファンクション名で呼べ、符号付き整数型どうしの積を返し、mul(-3, 4) が -12 になる",
        "mul(a, b) can be called by its name and returns the product of two signed integers: mul(-3, 4) yields -12"),
    "stdfunc.arithmetic.non_extensible.sub": ("符号付き整数型への sub ファンクション（名前の形）",
        "sub function on signed integers, name form",
        "sub(a, b) をファンクション名で呼べ、符号付き整数型どうしで a から b を引いた値を返し、sub(3, 10) が -7 になる",
        "sub(a, b) can be called by its name and returns a minus b for two signed integers: sub(3, 10) yields -7"),
    "stdfunc.arithmetic.non_extensible.div_integer_truncation": ("符号付き整数型の div の 0 方向への切り捨て",
        "div on signed integers truncates toward zero",
        "符号付き整数型どうしの div(8, 3) が 2、div(-8, 3) が -2 になる",
        "With signed integer operands div(8, 3) yields 2 and div(-8, 3) yields -2"),
    "stdfunc.arithmetic.non_extensible.mod": ("符号付き整数型への mod ファンクション（名前の形）",
        "mod function on signed integers, name form",
        "mod(7, 3) のファンクション呼び出しで、符号付き整数型の剰余 1 を得る",
        "A mod(7, 3) function call gives the signed integer remainder 1"),
    "stdfunc.max.max": ("符号付き整数型への max ファンクション",
        "max function on signed integers",
        "符号付き整数型の max(3, 7, -5) が 7 を返し、入力を 2 個以上いくつでも渡せる",
        "On signed integers max(3, 7, -5) returns 7; two or more inputs are accepted"),
    "stdfunc.min.min": ("符号付き整数型への min ファンクション",
        "min function on signed integers",
        "符号付き整数型の min(3, -7, 5) が -7 を返し、入力を 2 個以上いくつでも渡せる",
        "On signed integers min(3, -7, 5) returns -7; two or more inputs are accepted"),
    "stdfunc.limit.limit": ("符号付き整数型への limit ファンクション",
        "limit function on signed integers",
        "符号付き整数型で、下限 0、上限 5 の limit が、入力 9 に 5、-2 に 0、3 に 3 を返す（入力の名前と順は問わない。IEC 61131-3 の入力名は別の項目）",
        "On signed integers, limit with lower limit 0 and upper limit 5 returns 5 for the input 9, 0 for -2 and 3 for 3, whatever the inputs are named (the IEC 61131-3 input names are a separate item)"),
}
# the narrowed items: their texts before packet D59 (none may come back) and their rows (kept)
OLD = {
    "operators.add_sub.add": ("加算演算子 +",
        "Addition operator +",
        "整数型どうし・実数型どうしを + で足せ、3 + 5 が 8、1.5 + 2.3 が 3.8 になる",
        "Integers and reals can be added with +: 3 + 5 gives 8 and 1.5 + 2.3 gives 3.8"),
    "operators.add_sub.sub": ("減算演算子 -",
        "Subtraction operator -",
        "整数型どうし・実数型どうしを - で引け、10 - 3 が 7 になる",
        "Integers and reals can be subtracted with -: 10 - 3 gives 7"),
    "operators.mul_div_mod.multiply": ("乗算演算子 *",
        "Multiplication operator *",
        "整数型どうし・実数型どうしを * で掛けられ、3 * 4 が 12 になる",
        "Integers and reals can be multiplied with *: 3 * 4 gives 12"),
    "operators.mul_div_mod.divide": ("除算演算子 /",
        "Division operator /",
        "整数型どうし・実数型どうしを / で割れ、10 / 3 が 3、10.0 / 3.0 が約 3.333 になる",
        "Integers and reals can be divided with /: 10 / 3 gives 3 and 10.0 / 3.0 gives about 3.333"),
    "operators.mul_div_mod.modulo": ("剰余演算子 mod",
        "Modulo operator mod",
        "整数型どうしの剰余を mod で求められ、10 mod 3 が 1 になる",
        "The remainder of two integers can be computed with mod: 10 mod 3 gives 1"),
    "stdfunc.abs.abs": ("abs 関数",
        "abs function",
        "abs(-5) が 5、abs(-7.25) が 7.25 になり、整数型と実数型の引数を受け付ける",
        "abs(-5) yields 5 and abs(-7.25) yields 7.25; integer and real arguments are accepted"),
    "stdfunc.arithmetic.extensible.add": ("add 関数（名前の形）",
        "add function, name form",
        "add(a, b) を関数名で呼べ、整数どうし・実数どうしの和を返す",
        "add(a, b) can be called by its name and returns the sum of two integers or two reals"),
    "stdfunc.arithmetic.extensible.mul": ("mul 関数（名前の形）",
        "mul function, name form",
        "mul(a, b) を関数名で呼べ、整数どうし・実数どうしの積を返す",
        "mul(a, b) can be called by its name and returns the product of two integers or two reals"),
    "stdfunc.arithmetic.non_extensible.sub": ("sub 関数（名前の形）",
        "sub function, name form",
        "sub(a, b) を関数名で呼べ、a から b を引いた値を返す",
        "sub(a, b) can be called by its name and returns a minus b"),
    "stdfunc.arithmetic.non_extensible.div_integer_truncation": ("整数の div の 0 方向への切り捨て",
        "Integer div truncates toward zero",
        "整数どうしの div(8, 3) が 2、div(-8, 3) が -2 になる",
        "With integer operands div(8, 3) yields 2 and div(-8, 3) yields -2"),
    "stdfunc.arithmetic.non_extensible.mod": ("mod 関数（名前の形）",
        "mod function, name form",
        "mod(7, 3) の関数呼び出し、または図の mod ボックスで、整数の剰余 1 を得る",
        "A mod(7, 3) function call or a graphical mod box gives the integer remainder 1"),
    "stdfunc.max.max": ("max 関数",
        "max function",
        "max(3, 7, 5) が 7 を返し、入力を 2 個以上いくつでも渡せる",
        "max(3, 7, 5) returns 7; two or more inputs are accepted"),
    "stdfunc.min.min": ("min 関数",
        "min function",
        "min(3, 7, 5) が 3 を返し、入力を 2 個以上いくつでも渡せる",
        "min(3, 7, 5) returns 3; two or more inputs are accepted"),
    "stdfunc.limit.limit": ("limit 関数",
        "limit function",
        "下限 0、上限 5 の limit が、入力 9 に 5、-2 に 0、3 に 3 を返す（入力の名前と順は問わない。IEC 61131-3 の入力名は別の項目）",
        "limit with lower limit 0 and upper limit 5 returns 5 for the input 9, 0 for -2 and 3 for 3, whatever the inputs are named (the IEC 61131-3 input names are a separate item)"),
}
NARROWED_ROWS = {
    "operators.add_sub.add": [{"row": "operators.add_sub.operator_sum"}, {"row": "stdfunc.arithmetic.extensible.addition", "aspect": "s"}],
    "operators.add_sub.sub": [{"row": "operators.add_sub.operator_difference"}, {"row": "stdfunc.arithmetic.non_extensible.subtraction", "aspect": "s"}],
    "operators.mul_div_mod.multiply": [{"row": "operators.mul_div_mod.operator_product"}, {"row": "stdfunc.arithmetic.extensible.multiplication", "aspect": "s"}],
    "operators.mul_div_mod.divide": [{"row": "operators.mul_div_mod.operator_quotient"}, {"row": "stdfunc.arithmetic.non_extensible.division", "aspect": "s"}],
    "operators.mul_div_mod.modulo": [{"row": "operators.mul_div_mod.operator_remainder"}, {"row": "stdfunc.arithmetic.non_extensible.remainder", "aspect": "s"}],
    "stdfunc.abs.abs": [{"row": "stdfunc.abs.abs"}],
    "stdfunc.arithmetic.extensible.add": [{"row": "stdfunc.arithmetic.extensible.addition", "aspect": "n"}],
    "stdfunc.arithmetic.extensible.mul": [{"row": "stdfunc.arithmetic.extensible.multiplication", "aspect": "n"}],
    "stdfunc.arithmetic.non_extensible.sub": [{"row": "stdfunc.arithmetic.non_extensible.subtraction", "aspect": "n"}],
    "stdfunc.arithmetic.non_extensible.div_integer_truncation": [{"row": "stdfunc.arithmetic.non_extensible.division", "aspect": "n"}],
    "stdfunc.arithmetic.non_extensible.mod": [{"row": "stdfunc.arithmetic.non_extensible.remainder", "aspect": "n"}],
    "stdfunc.max.max": [{"row": "stdfunc.max.function"}],
    "stdfunc.min.min": [{"row": "stdfunc.min.function"}],
    "stdfunc.limit.limit": [{"row": "stdfunc.limit.function"}],
}

# category words, longest first: a match is taken out of the text before the shorter words are looked for
WORDS_JA = [("unsigned_integer", "符号なし整数"), ("signed_integer", "符号付き整数"), ("date_and_time", "日付時刻"),
            ("bit_string", "ビット列"), ("string", "文字列"), ("duration", "持続時間"), ("integer", "整数"),
            ("real", "実数"), ("date", "日付"), ("time_of_day", "時刻"), ("char", "文字"), ("enumeration", "列挙"),
            ("structure", "構造体"), ("array", "配列"), ("reference", "参照"), ("bool", "論理"),
            ("bool", r"(?<![A-Za-z_])bool(?![A-Za-z_])"), ("wstring", r"(?<![A-Za-z_])wstring(?![A-Za-z_])"),
            # S73: the items of one type name the type
            ("date", r"(?<![A-Za-z_])l?date(?![A-Za-z_])"), ("time_of_day", r"(?<![A-Za-z_])l?tod(?![A-Za-z_])"),
            ("date_and_time", r"(?<![A-Za-z_])l?dt(?![A-Za-z_])"), ("char", r"(?<![A-Za-z_])w?char(?![A-Za-z_])")]
WORDS_EN = [("unsigned_integer", r"\bunsigned integers?\b"), ("signed_integer", r"\bsigned integers?\b"),
            ("bit_string", r"\bbit strings?\b"), ("date_and_time", r"\bdates? and times?\b"),
            ("time_of_day", r"\btimes? of day\b"), ("wstring", r"\bwstrings?\b"), ("integer", r"\bintegers?\b"),
            ("real", r"\breals?\b"), ("string", r"\bstrings?\b"), ("char", r"\bw?chars?\b|\bcharacters?\b"),
            ("duration", r"\bdurations?\b"), ("date", r"\bdates?\b"), ("bool", r"\bbool(?:ean)?s?\b"),
            ("enumeration", r"\benumerat\w*"), ("structure", r"\bstructures?\b"), ("array", r"\barrays?\b"),
            ("reference", r"\breferences?\b"),
            # S73: the items of one type name the type
            ("date", r"\bldate\b"), ("time_of_day", r"\bl?tod\b"), ("date_and_time", r"\bl?dt\b")]
# the category words a cell category may name
CELL_WORDS = {"signed_integer": {"signed_integer"}, "unsigned_integer": {"unsigned_integer"}, "real": {"real"},
              "bit_string": {"bit_string"}, "bool": {"bool"}, "char": {"char"}, "wstring": {"wstring"},
              "enumeration": {"enumeration"}, "date_time": {"date", "time_of_day", "date_and_time"},
              "long_date_time": {"date", "time_of_day", "date_and_time"}}
# S73: a cell question that names one type (max tod, min wchar, ...) allows the words of that type only
TYPE_WORDS = {"date": {"date"}, "tod": {"time_of_day"}, "dt": {"date_and_time"}, "ldate": {"date"},
              "ltod": {"time_of_day"}, "ldt": {"date_and_time"}, "char": {"char"}, "wchar": {"char"}}

# the examples of every new and narrowed feature item: each expression is in both criteria and is followed by
# its result, which the evaluator below computes
EXAMPLES = {
    AS + "add": ["3 + 5", "-3 + 5"], AS + "sub": ["10 - 3", "3 - 10"],
    AS + "unsigned_integer": ["uint#40000 + uint#20000", "uint#60000 - uint#20000"],
    AS + "real": ["1.5 + 2.25", "1.5 - 2.25"],
    MD + "multiply": ["3 * 4", "-3 * 4"], MD + "divide": ["10 / 3", "-10 / 2"], MD + "modulo": ["10 mod 3"],
    MD + "unsigned_integer": ["uint#300 * uint#200", "uint#60000 / uint#7", "uint#60000 mod uint#7"],
    MD + "real": ["1.5 * 2.0", "7.5 / 2.0"],
    "stdfunc.abs.abs": ["abs(-5)", "abs(5)"], "stdfunc.abs.unsigned_integer": ["abs(usint#200)"],
    "stdfunc.abs.real": ["abs(-7.25)", "abs(7.25)"],
    AE + "add": ["add(3, -5)"], AE + "mul": ["mul(-3, 4)"],
    # S73: the split items and their parts have one example each
    AE + "unsigned_integer": ["add(uint#40000, uint#20000)"], AE + "unsigned_integer_mul": ["mul(uint#300, uint#200)"],
    AE + "real": ["add(1.5, 2.25)"], AE + "real_mul": ["mul(1.5, 2.0)"],
    AN + "sub": ["sub(3, 10)"], AN + "sub_real": ["sub(1.5, 2.25)"],
    AN + "div_integer_truncation": ["div(8, 3)", "div(-8, 3)"],
    AN + "unsigned_integer": ["sub(uint#60000, uint#20000)"], AN + "unsigned_integer_div": ["div(uint#60000, uint#7)"],
    AN + "unsigned_integer_mod": ["mod(uint#60000, uint#7)"],
    "stdfunc.max.max": ["max(3, 7, -5)"], "stdfunc.min.min": ["min(3, -7, 5)"],
    SEL + "max_min_unsigned": ["max(uint#40000, uint#30000)"], SEL + "min_unsigned": ["min(uint#40000, uint#30000)"],
    SEL + "max_min_real": ["max(1.5, 2.5)"], SEL + "min_real": ["min(1.5, 2.5)"],
    SEL + "max_min_bit_string": ["max(word#16#8000, word#16#0001)"],
    SEL + "min_bit_string": ["min(word#16#8000, word#16#0001)"],
    SEL + "max_min_bool": ["max(false, true)"], SEL + "min_bool": ["min(false, true)"],
    SEL + "max_min_date_time": ["max(d#2020-01-01, d#2020-01-02)"],
    SEL + "max_tod": ["max(tod#10:00:00, tod#11:00:00)"],
    SEL + "max_dt": ["max(dt#2020-01-01-10:00:00, dt#2020-01-02-10:00:00)"],
    SEL + "min_date": ["min(d#2020-01-01, d#2020-01-02)"], SEL + "min_tod": ["min(tod#10:00:00, tod#11:00:00)"],
    SEL + "min_dt": ["min(dt#2020-01-01-10:00:00, dt#2020-01-02-10:00:00)"],
    SEL + "max_min_long_date_time": ["max(ld#2020-01-01, ld#2020-01-02)"],
    SEL + "max_ltod": ["max(ltod#10:00:00, ltod#11:00:00)"],
    SEL + "max_ldt": ["max(ldt#2020-01-01-10:00:00, ldt#2020-01-02-10:00:00)"],
    SEL + "min_ldate": ["min(ld#2020-01-01, ld#2020-01-02)"], SEL + "min_ltod": ["min(ltod#10:00:00, ltod#11:00:00)"],
    SEL + "min_ldt": ["min(ldt#2020-01-01-10:00:00, ldt#2020-01-02-10:00:00)"],
    SEL + "max_min_char": ["max(char#'a', char#'b')"], SEL + "max_wchar": ['max(wchar#"a", wchar#"b")'],
    SEL + "min_char": ["min(char#'a', char#'b')"], SEL + "min_wchar": ['min(wchar#"a", wchar#"b")'],
    SEL + "max_min_wstring": ['max("pqr", "pqs")'], SEL + "min_wstring": ['min("pqr", "pqs")'],
}
# the criterion of mod.mod gives the remainder only: mod(7, 3) and 1
MOD_EXAMPLE = (AN + "mod", "mod(7, 3)", "1")
# limit.limit: lower limit, upper limit, (input, result) in the order of the criterion
LIMIT = (0, 5, [(9, 5), (-2, 0), (3, 3)])
# max_min_enum: the enumerated type, the two values, and what declaration order gives for max and min
ENUM = (["eRed", "eGreen", "eBlue"], "max(Color#eRed, Color#eBlue)", "Color#eBlue", "Color#eRed")
# S73: the expression of the min item (ENUM_MIN)
ENUM_MIN_EXPR = "min(Color#eRed, Color#eBlue)"

# --- a small evaluator of the examples (IEC 61131-3: an integer division truncates toward zero, mod is
# a - (a / b) * b, a bit string compares as an unsigned integer, dates and times compare in time order, characters
# and strings by character code); a value is (kind, number or text), an unsigned value must fit its type
_LIT = re.compile(r"""(?:[a-z]+#)?(?:16#[0-9A-Fa-f]+|'[^']*'|"[^"]*"|-?\d[\d.:-]*|true|false)""")
UNSIGNED = {"usint": 255, "uint": 65535}
SIGNED_MAX = {"usint": 127, "uint": 32767}


def value(tok):
    m = re.fullmatch(r"(usint|uint)#(\d+)", tok)
    if m:
        n = int(m.group(2))
        assert 0 <= n <= UNSIGNED[m.group(1)], tok
        return (m.group(1), n)
    m = re.fullmatch(r"(byte|word|dword|lword)#16#([0-9A-Fa-f]+)", tok)
    if m:
        return (m.group(1), int(m.group(2), 16))
    if re.fullmatch(r"-?\d+", tok):
        return ("int", int(tok))
    if re.fullmatch(r"-?\d+\.\d+", tok):
        return ("real", float(tok))
    if tok in ("true", "false"):
        return ("bool", int(tok == "true"))
    m = re.fullmatch(r"(l?d|l?tod|l?dt)#([\d:-]+)", tok)
    if m:
        return (m.group(1), m.group(2))
    m = re.fullmatch(r"""(w?char)#(['"])(.)\2""", tok)
    if m:
        return (m.group(1), m.group(3))
    m = re.fullmatch(r'"([a-z]*)"', tok)
    if m:
        return ("wstring", m.group(1))
    raise ValueError(tok)


def _trunc_div(a, b):
    q = abs(a) // abs(b)
    return q if (a < 0) == (b < 0) else -q


def arith(op, a, b):
    (ka, va), (kb, vb) = a, b
    assert ka == kb, (a, b)
    if op == "+":
        r = va + vb
    elif op == "-":
        r = va - vb
    elif op == "*":
        r = va * vb
    elif op == "/":
        r = va / vb if ka == "real" else _trunc_div(va, vb)
    else:
        assert ka != "real", "mod takes integers only"
        r = va - _trunc_div(va, vb) * vb
    if ka in UNSIGNED:
        assert 0 <= r <= UNSIGNED[ka], (op, a, b)
    return (ka, r)


def evaluate(expr):
    m = re.fullmatch(r"(add|sub|mul|div|mod|abs|max|min)\((.*)\)", expr)
    if m:
        args = [value(t) for t in m.group(2).split(", ")]
        f = m.group(1)
        if f == "abs":
            (k, v), = args
            return (k, abs(v))
        if f in ("max", "min"):
            assert len({k for k, _ in args}) == 1, expr
            return (max if f == "max" else min)(args, key=lambda kv: kv[1])
        return arith({"add": "+", "sub": "-", "mul": "*", "div": "/", "mod": "mod"}[f], *args)
    a, op, b = re.fullmatch(r"(\S+) (\+|-|\*|/|mod) (\S+)", expr).groups()
    return arith(op, value(a), value(b))


def result_after(s, expr):
    i = s.index(expr) + len(expr)
    return _LIT.search(s, i).group(0)


def named(s, lang):
    """The categories whose words s holds (longer words taken out first)."""
    found = set()
    for cat, pat in (WORDS_JA if lang == "ja" else WORDS_EN):
        flags = 0 if lang == "ja" else re.I
        if re.search(pat, s, flags):
            found.add(cat)
            s = re.sub(pat, " ", s, flags=flags)
    return found


def cells_of(iid):
    return [c for c, v in TABLE.items() if v == iid or (isinstance(v, tuple) and iid in v)]


def ids_in_table():
    out = []
    for v in TABLE.values():
        if isinstance(v, NoItem):
            continue
        out.extend(v if isinstance(v, tuple) else [v])
    return out


class ArithmeticByTypeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tree, findings = load_tree(helpers.REPO)
        assert findings == [], findings

    def test_every_cell_has_one_answer_and_no_item_two_cells(self):
        listed = ids_in_table()
        self.assertEqual(len(listed), len(set(listed)), "an item answers two cells")
        for iid in listed:
            self.assertIn(iid, self.tree.items, iid)
        for cell, v in TABLE.items():
            self.assertTrue(isinstance(v, (str, tuple)) and v, cell)
            if isinstance(v, NoItem):
                self.assertIn(v, (NOT_STD, GAP, LIMIT_REP, NO_ORDER), cell)
            elif isinstance(v, tuple):                    # items per elementary type or width, answering together
                self.assertGreaterEqual(len(v), 2, cell)
                self.assertEqual(len({self.tree.items[i]["section"] for i in v}), 1, cell)
                self.assertEqual(len({self.tree.items[i]["kind"] for i in v}), 1, cell)

    def test_every_candidate_category_has_a_cell(self):
        for area, cats in CANDIDATES.items():
            for cat in cats:
                self.assertTrue([c for c in TABLE if c[:2] == (area, cat)], (area, cat))
        self.assertEqual(sorted({c[0] for c in TABLE}), sorted(CANDIDATES))

    def test_every_item_of_the_d59_sections_is_sorted(self):
        own = [i for i, it in self.tree.items.items() if it["section"] in D59_SECTIONS]
        listed = set(ids_in_table())
        self.assertEqual(sorted(set(own) - listed - set(OTHER)), [], "an item of the D59 sections is not sorted")
        self.assertEqual(sorted(set(OTHER) & listed), [])
        self.assertEqual(len(OTHER), len(set(OTHER)))
        for iid in OTHER:
            self.assertIn(self.tree.items[iid]["section"], D59_SECTIONS, iid)

    def test_items_of_other_sections(self):
        listed = set(ids_in_table())
        for iid in listed:
            section = self.tree.items[iid]["section"]
            if section not in D59_SECTIONS:
                self.assertTrue(section.startswith(READ_ONLY), iid)
        for iid in ELSEWHERE + TIME_ELSEWHERE:
            self.assertIn(iid, self.tree.items, iid)
            self.assertNotIn(iid, listed, iid)
            self.assertNotIn(self.tree.items[iid]["section"], D59_SECTIONS, iid)
        self.assertEqual(len(set(ELSEWHERE + TIME_ELSEWHERE)), len(ELSEWHERE + TIME_ELSEWHERE))
        time_items = [i for i, it in self.tree.items.items() if it["section"] in TIME_SECTIONS]
        self.assertEqual(sorted(set(time_items) - listed), sorted(TIME_ELSEWHERE))
        for prefix in (TI, TR):
            errors = [i for i in self.tree.items if i.startswith(prefix) and re.search(r"overflow|by_zero", i)]
            self.assertEqual(sorted(set(errors) - listed), [], prefix)
        common = [i for i in self.tree.items if i.startswith("stdfunc.numeric.common.")]
        self.assertEqual(sorted(set(common) - set(ELSEWHERE)), [])

    def test_new_items(self):
        self.assertEqual(len(NEW), 19)
        self.assertEqual(len(S73_NEW), 23)
        for iid, (kind, basis, after) in list(NEW.items()) + list(S73_NEW.items()):
            it = self.tree.items[iid]
            section = iid.rsplit(".", 1)[0]
            page = "stdpou" if iid.startswith("stdfunc.") else "index"
            self.assertEqual((it["kind"], it["basis"], it["section"], it["page"], it["group"], it["rows"]),
                             (kind, basis, section, page, None, []), iid)
            self.assertNotIn("conforming", it, iid)
            self.assertNotIn("restriction", it, iid)
            self.assertFalse(self.tree.history.is_old("item", iid), iid)
            order = self.tree.item_order
            self.assertEqual(order[order.index(iid) - 1], after, iid)
            self.assertTrue(all(len(seg) <= 32 for seg in iid.split(".")), iid)
            for key in ("criterion", "criterion_en"):
                self.assertLessEqual(len(it[key]), 200, (iid, key))
            self.assertEqual(len(cells_of(iid)), 1, iid)
            area = {"stdfunc.arithmetic.extensible": FR, "stdfunc.arithmetic.non_extensible": FR,
                    "stdfunc.enum": FS}.get(section, section)
            self.assertEqual(cells_of(iid)[0][0], area, iid)
            if kind == "behavior":
                self.assertEqual(it["choices"], ["declaration_order", "rejected", "other"], iid)
            else:
                self.assertNotIn("choices", it, iid)

    def test_conforming_lists_of_the_d59_sections(self):
        got = {i: it["conforming"] for i, it in self.tree.items.items()
               if it["section"] in D59_SECTIONS and "conforming" in it}
        self.assertEqual(got, CONFORMING)
        for iid in CONFORMING:
            self.assertEqual((self.tree.items[iid]["kind"], self.tree.items[iid]["basis"]), ("behavior", "standard"))
        mod = self.tree.items[AN + "mod_name_call_in_st"]                 # S74: the conforming value, asserted
        self.assertEqual((mod["kind"], mod["basis"], mod.get("choices")), ("feature", "standard", None))
        self.assertIn("mod(7, 3) とファンクション名の形で書いてコンパイルできる", mod["criterion"])
        self.assertIn("mod(7, 3) written in function form compiles", mod["criterion_en"])

    def test_texts_word_for_word(self):
        self.assertEqual(sorted(TEXTS), sorted(list(NEW) + list(S73_NEW) + list(OLD)))
        for iid, texts in TEXTS.items():
            it = self.tree.items[iid]
            self.assertEqual((it["title"], it["title_en"], it["criterion"], it["criterion_en"]), texts, iid)

    def test_narrowed_items_keep_id_kind_basis_rows_and_section(self):
        self.assertEqual(sorted(OLD), sorted(NARROWED_ROWS))
        for iid, old in OLD.items():
            it = self.tree.items[iid]
            for key, before in zip(("title", "title_en", "criterion", "criterion_en"), old):
                self.assertNotEqual(it[key], before, (iid, key))            # each text names the category now
            self.assertEqual((it["kind"], it["basis"], it["section"], it["rows"], it.get("restriction", False)),
                             ("feature", "standard", iid.rsplit(".", 1)[0], NARROWED_ROWS[iid], False), iid)
            self.assertEqual([c[1] for c in cells_of(iid)], ["signed_integer"], iid)

    def test_each_new_and_narrowed_item_names_its_category_and_no_other(self):
        for iid in TEXTS:
            cats = {c[1] for c in cells_of(iid)}
            self.assertEqual(len(cats), 1, iid)
            own = CELL_WORDS[cats.pop()]
            question = cells_of(iid)[0][2].split()
            if len(cells_of(iid)) == 1 and question[-1] in TYPE_WORDS:
                own = TYPE_WORDS[question[-1]]
            it = self.tree.items[iid]
            for key, lang in (("title", "ja"), ("criterion", "ja"), ("title_en", "en"), ("criterion_en", "en")):
                found = named(it[key], lang)
                self.assertTrue(found, (iid, key, "names no category"))
                self.assertEqual(found - own, set(), (iid, key, "names another category"))

    def test_examples_and_their_results(self):
        self.assertEqual(sorted(EXAMPLES), sorted(i for i in TEXTS if i not in (
            ENUM_MM, ENUM_MIN, "stdfunc.limit.limit", AN + "mod")))
        for iid, exprs in EXAMPLES.items():
            it = self.tree.items[iid]
            cat = cells_of(iid)[0][1]
            for expr in exprs:
                got = evaluate(expr)
                for key in ("criterion", "criterion_en"):
                    self.assertIn(expr, it[key], (iid, key))
                    self.assertEqual(value(result_after(it[key], expr)), got, (iid, key, expr))
                if cat == "unsigned_integer":                 # an operand or the result an int could not hold
                    vals = [value(t) for t in _LIT.findall(expr)] + [got]
                    self.assertTrue(any(v > SIGNED_MAX[k] for k, v in vals if k in UNSIGNED), (iid, expr))
            if cat == "signed_integer" and iid != MD + "modulo":     # a negative operand or result shows the sign
                # (mod with negative operands is the cell of modulo_sign)
                self.assertTrue(any(evaluate(e)[1] < 0 or "-" in e.replace(" - ", "") for e in exprs), iid)
            if cat == "real":
                self.assertTrue(any(evaluate(e)[1] != int(evaluate(e)[1]) or "." in e for e in exprs), iid)
        iid, expr, res = MOD_EXAMPLE
        self.assertEqual(evaluate(expr), value(res))
        self.assertIn("%s のファンクション呼び出しで、符号付き整数型の剰余 %s を得る" % (expr, res),
                      self.tree.items[iid]["criterion"])
        self.assertIn("A %s function call gives the signed integer remainder %s" % (expr, res),
                      self.tree.items[iid]["criterion_en"])

    def test_limit_example(self):
        lo, hi, pairs = LIMIT
        for x, r in pairs:
            self.assertEqual(min(max(x, lo), hi), r)
        it = self.tree.items["stdfunc.limit.limit"]
        self.assertIn("下限 %d、上限 %d の limit が、%s を返す" % (lo, hi, "、".join(
            ("入力 %d に %d" if n == 0 else "%d に %d") % p for n, p in enumerate(pairs))), it["criterion"])
        self.assertIn("limit with lower limit %d and upper limit %d returns %d for the input %d, %d for %d and %d for %d"
                      % (lo, hi, pairs[0][1], pairs[0][0], pairs[1][1], pairs[1][0], pairs[2][1], pairs[2][0]),
                      it["criterion_en"])

    def test_enumeration_item_names_the_declaration_order_value(self):
        it = self.tree.items[ENUM_MM]
        values, expr, by_order_max, by_order_min = ENUM
        self.assertEqual(by_order_max, "Color#" + max(["eRed", "eBlue"], key=values.index))
        self.assertEqual(by_order_min, "Color#" + min(["eRed", "eBlue"], key=values.index))
        self.assertIn("Color (%s)" % ", ".join(values), it["criterion"])
        self.assertIn("Color (%s)" % ", ".join(values), it["criterion_en"])
        # S73: ENUM_MM asks max, ENUM_MIN asks min; S74: each asserts the value its own expression gives in
        # declaration order (until S74 the label of declaration_order named it)
        for iid, e, by_order in ((ENUM_MM, expr, by_order_max), (ENUM_MIN, ENUM_MIN_EXPR, by_order_min)):
            it = self.tree.items[iid]
            self.assertIn("Color (%s)" % ", ".join(values), it["criterion"], iid)
            self.assertIn("Color (%s)" % ", ".join(values), it["criterion_en"], iid)
            self.assertIn("%s と書け、結果が %s（宣言の順で比べた値）になる" % (e, by_order), it["criterion"], iid)
            self.assertIn("%s can be written and gives %s (compared in declaration order)" % (e, by_order),
                          it["criterion_en"], iid)
            for key in ("choices", "choice_labels", "choice_labels_en"):
                self.assertNotIn(key, it, (iid, key))

    def test_new_items_change_no_row_state(self):
        """A product that answered the narrowed items yes keeps them yes; the new items stay unknown.

        The narrowed items are in two areas (operators and stdfunc): one support file per area, named by the
        first part of the item id."""
        copy = real_copy()
        try:
            areas = {}
            for iid in OLD:
                areas.setdefault(iid.split(".")[0], {})[iid] = {"status": "yes", "src": [{"ref": "s1"}]}
            self.assertEqual(sorted(areas), ["operators", "stdfunc"])
            for area, stmts in areas.items():
                demo_product(copy, "demo-arith", area, stmts)
            tree, findings = load_tree(copy)
            self.assertEqual(findings, [])
            states = derive.effective_states(tree)["demo-arith"]["default"]
            for iid in OLD:
                self.assertEqual(states["items"][iid].state, "yes", iid)
            for iid in list(NEW) + list(S73_NEW):
                self.assertEqual(states["items"][iid].state, "unknown", iid)
            # rows that only the narrowed items refer to (the quotient and remainder rows also have the truncation
            # and sign items, which this product does not answer)
            for row in ("operators.add_sub.operator_sum", "operators.add_sub.operator_difference",
                        "operators.mul_div_mod.operator_product", "stdfunc.abs.abs"):
                self.assertEqual(states["rows"][row].state, "yes", row)
        finally:
            helpers.cleanup(copy)


if __name__ == "__main__":
    unittest.main()
