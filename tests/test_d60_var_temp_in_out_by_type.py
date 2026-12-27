"""Temporary variables (var_temp) and in-out variables (var_in_out) asked per data-type category (packet D60).

A cell is (section, category, question). variables.var_temp has one question: does a var_temp of the category
start again from its initial value in every call ("reinit"). variables.var_in_out has three: passing a variable of
the category to a var_in_out of the same type ("same_type"); passing one that differs from the declared type
("mismatch": an integer of another type, a string of another declared length, an array with other subscript ranges);
passing a part of a variable ("part": an array element, a structure member, one bit of a bit string; these three
cells are additions beyond the type categories).

TABLE holds the one item of every cell: an item of the two sections or an item of another section that already
asks the same thing. Every item answers one cell: pou.parameter_passing.in_out_writes_caller, which asked int,
string and a structure in one criterion, now asks numeric variables only (packet D60b), and the string and the
structure cells have items of their own. Every item of the two sections is in one cell or in OTHER (items that ask
something else). Every item of any section whose text names
var_temp, var_in_out or temporary / in-out variables is sorted: in TABLE, in OTHER, in POU_KIND (the same question
for one kind of POU, naming no data type) or in ELSEWHERE (another question).

Each item of the two sections in a cell names its own category and question and no other one, in both languages,
by category words (文字列 / string, 整数 / integer, 配列 / array, 構造体 / structure ...) and type names; the
var_temp examples are pinned with the value the next call starts from, and the three items on a mismatch or a
part assert the accepted outcome (S74: until S74 behaviour items with the choices accepted / rejected / other).

S74 (s74-log-C2): the string cell of the same-type question has four items, one per type (string, wstring, char,
wchar; split from variables.var_in_out.string): SPLIT_CELLS.
"""

import re
import unittest

from tests import helpers
from tests.test_item_marks import demo_product
from tests.test_p7a_page_changes import real_copy
from tools.compat import derive
from tools.compat.validate import load_tree

T = "variables.var_temp."
IO = "variables.var_in_out."
VT, VIO = "variables.var_temp", "variables.var_in_out"
WRITES = "pou.parameter_passing.in_out_writes_caller"

TABLE = {
    (VT, "numeric", "reinit"): T + "reinitialized",
    (VT, "bool_bit_string", "reinit"): T + "reinit_bool_bit_string",
    (VT, "duration_date_time", "reinit"): T + "reinit_duration_date_time",
    (VT, "string", "reinit"): T + "reinit_string",
    (VT, "structure", "reinit"): T + "reinit_struct",
    (VT, "array", "reinit"): T + "reinit_array",
    (VT, "reference", "reinit"): T + "reinit_reference",
    (VT, "fb_instance", "reinit"): "pou.function_block_declaration.instance_in_var_temp_rejected",
    (VIO, "numeric", "same_type"): WRITES,
    (VIO, "bool_bit_string", "same_type"): IO + "bool_bit_string",      # variables_only until S65
    (VIO, "duration_date_time", "same_type"): IO + "duration_date_time",
    (VIO, "string", "same_type"): IO + "string_type",                 # S74: and SPLIT_CELLS
    (VIO, "structure", "same_type"): IO + "structure",
    (VIO, "array", "same_type"): IO + "array",
    (VIO, "reference", "same_type"): IO + "reference_rejected",
    (VIO, "interface", "same_type"): "oop.inheritance_and_interface.interface_in_out_rejected",
    (VIO, "fb_instance", "same_type"): IO + "fb_in_out_called",         # in pou.function_block_call until S65
    (VIO, "numeric", "mismatch"): "expressions.type_conversion.implicit.in_out_rejected",
    (VIO, "string", "mismatch"): IO + "string_length_mismatch",
    (VIO, "array", "mismatch"): IO + "array_bounds_mismatch",
    (VIO, "array", "part"): IO + "array_element",
    (VIO, "structure", "part"): IO + "struct_member",
    (VIO, "bool_bit_string", "part"): IO + "bit_access_argument",
}
# S74: cells asked by one item per type: cell -> the items after the one in TABLE, and the type each item names
SPLIT_CELLS = {(VIO, "string", "same_type"): [IO + "wstring_type", IO + "char_type", IO + "wchar_type"]}
SPLIT_TYPES = {IO + "string_type": "string[20]", IO + "wstring_type": "wstring[20]", IO + "char_type": "char",
               IO + "wchar_type": "wchar"}
SPLIT_ITEMS = [i for parts in SPLIT_CELLS.values() for i in parts]

# items of another section in TABLE: kind, basis, section, page, restriction
OTHER_SECTION = {
    "pou.function_block_declaration.instance_in_var_temp_rejected":
        ("feature", "standard", "pou.function_block_declaration", "index", True),
    WRITES: ("feature", "standard", "pou.parameter_passing", "index", False),
    # S75: implementer specific, as IEC 61131-3 contradicts itself on an interface type as var_in_out
    "oop.inheritance_and_interface.interface_in_out_rejected":
        ("feature", "implementer_specific", "oop.inheritance_and_interface", "oo", True),
    "expressions.type_conversion.implicit.in_out_rejected":
        ("feature", "standard", "expressions.type_conversion", "index", True),
}
# items of TABLE moved into the two sections later (S65); their texts were written in another section and keep
# its wording (the FB instance item names a ton, whose pt is a duration)
MOVED_IN = [IO + "fb_in_out_called"]

# items of the two sections that ask something else than a data-type category
# (S65 moved caller_input_rejected to pou.parameter_passing and the FB member item var_temp_hidden into var_temp)
OTHER = [IO + "non_variable_rejected", IO + "positional", IO + "constant_rejected", T + "fb_member_hidden",
         IO + "declaration", T + "declaration", IO + "declared", T + "declared"]  # S67: the plain declarations
# the same question for one kind of POU, without a data type (rows of the declaration features)
# (S68: each meaning item `_any_form` stands before its text-form item)
POU_KIND = ["pou.function_declaration.temp_initial_any_form", "pou.function_declaration.temp_initial",
            "pou.function_block_declaration.var_temp_initial_any_form",
            "pou.function_block_declaration.var_temp_initial",
            "pou.program.var_temp_initial_any_form", "pou.program.var_temp_initial", "oop.method.temporary_variables",
            "pou.function_declaration.var_in_out_any_form", "pou.function_declaration.var_in_out",
            "pou.function_block_declaration.var_in_out_any_form", "pou.function_block_declaration.var_in_out"]
# other questions about the two kinds of variables
ELSEWHERE = [
    "config.var_config.forbidden_sections_rejected", "oop.method.var_temp_any_form", "oop.method.var_temp",
    # S74: oop.property.io_sections_rejected was split into parts that name no var_in_out, and
    # oop.function_block.oofb (and its meaning item) merged into oop.function_block.method
    "oop.inheritance_and_interface.polymorphism_in_out.class",
    "oop.inheritance_and_interface.polymorphism_in_out.fb_equal",
    "oop.inheritance_and_interface.polymorphism_in_out.fb_compatible",
    "oop.inheritance_and_interface.polymorphism_reference.fb_compatible", "operators.member_access.fb_in_out_rejected",
    "pou.function_declaration.without_result_any_form", "pou.function_declaration.without_result",
    "pou.function_declaration.var_temp_any_form", "pou.function_declaration.var_temp",
    "pou.function_call.in_out_omitted_rejected", "pou.function_block_declaration.var_temp_any_form",
    "pou.function_block_declaration.var_temp",
    "pou.function_block_call.in_out_omitted", "pou.parameter_passing.input_to_in_out_rejected",
    "pou.function_block_member_access.in_out_access_specifier_rejected", "pou.program.var_in_out_any_form",
    "pou.program.var_in_out", "pou.program.var_temp_any_form",
    "pou.program.var_temp", "pou.parameter_passing.in_out_mechanism",
    "scope.name_conflict.method_var_same_name_rejected", "stdfunc.lower_upper_bound.variable_length",
    "types.reference.ref_of_temp_error", "types.array_variable_length.in_out_any_form",
    "types.array_variable_length.in_out", "types.array_variable_length.multidimensional_any_form",
    "types.array_variable_length.multidimensional", "types.array_variable_length.fb_input_output_rejected",
    "variables.initial_value.evaluation_timing",
    "config.var_config.partly_located_input_rejected", "variables.retain.in_out_rejected",       # S65
    "variables.constant.on_var_in_out", "variables.constant.on_var_temp", "variables.retain.retain_var_temp",  # S67
    "variables.constant.in_out_with_constant", "variables.constant.temp_with_constant",
    "variables.retain.temp_with_retain",
    # S73: parts split from items above (forbidden_sections_rejected, partly_located_input_rejected,
    # lower_upper_bound.variable_length, fb_input_output_rejected, retain.in_out_rejected)
    "config.var_config.init_temp_rejected", "config.var_config.in_out_partly_located_rejected",
    "stdfunc.lower_upper_bound.variable_length_upper", "types.array_variable_length.fb_output_rejected",
    "variables.retain.in_out_non_retain_rejected"]
RELATED =re.compile(r"(?i)var_temp|var_in_out|in-out|一時変数|入出力変数|temporar")

# id: (kind, basis, restriction)
# S74: BEHAVIOUR (behaviour items until S74) are yes/no items of basis implementer_specific
FEATURE, BEHAVIOUR, RESTRICTION = ("feature", "standard", False), ("feature", "implementer_specific", False), (
    "feature", "standard", True)
NEW = {
    T + "reinit_bool_bit_string": FEATURE, T + "reinit_duration_date_time": FEATURE, T + "reinit_string": FEATURE,
    T + "reinit_struct": FEATURE, T + "reinit_array": FEATURE, T + "reinit_reference": FEATURE,
    IO + "duration_date_time": FEATURE, IO + "array": FEATURE, IO + "structure": FEATURE,
    IO + "string_type": FEATURE, IO + "wstring_type": FEATURE, IO + "char_type": FEATURE,  # S74: IO + "string" split
    IO + "wchar_type": FEATURE,
    IO + "reference_rejected": RESTRICTION,
    IO + "string_length_mismatch": BEHAVIOUR, IO + "array_bounds_mismatch": BEHAVIOUR,
    IO + "array_element": FEATURE, IO + "struct_member": FEATURE, IO + "bit_access_argument": BEHAVIOUR,
}
YES_NO_LATER = [i for i, v in NEW.items() if v == BEHAVIOUR]
# the lumped items whose criteria now name one category: (Japanese, English) words, old criteria
NARROWED = {
    T + "reinitialized": ("数値型（int・lreal など）の var_temp", "a var_temp of a numeric type (int, lreal",
                          "var_temp の変数が、POU を呼び出すたびに宣言の初期値（なければ型のデフォルト値）から始まる",
                          "Each time the POU runs, a var_temp variable starts again from its declared initial "
                          "value or the type default"),
    IO + "bool_bit_string": ("bool・ビット列型（bool・word など）の変数を、同じ型の var_in_out",
                            "a variable of bool or a bit string type (bool, word and so on) to a var_in_out "
                            "parameter of the same type",
                            "var_in_out の引数に変数を渡すと受け付けられ、呼び出し先での書き換えがその変数に残る",
                            "Passing a variable to a var_in_out parameter is accepted, and changes made by the "
                            "called POU stay in that variable"),
    WRITES: ("数値型（int・lreal など）の変数を、同じ型の var_in_out",
             "a variable of a numeric type (int, lreal and so on) to a var_in_out parameter of the same type",
             "var_in_out に代入した値（int、string、構造体のメンバ）が、呼び出し後の呼び出し側の変数に入っている",
             "Values assigned to var_in_out parameters (int, string, a struct member) are found in the caller's "
             "variables after the call"),
}

_B, _E = r"(?<![\w#])", r"(?![\w#])"
# (Japanese, English) words and type names of each category, matched against title + criterion
CATEGORY_PATTERNS = {
    "numeric": (r"数値|整数|実数|浮動小数|" + _B + r"(?:u?[sdl]?int|l?real|any_(?:num|int|real))" + _E,
                r"(?i)numeric|integer|floating|" + _B + r"(?:u?[sdl]?int|l?real|any_(?:num|int|real))" + _E),
    "bool_bit_string": (r"ビット|" + _B + r"(?:bool|byte|l?d?word)" + _E,
                        r"(?i)\bbits?\b|" + _B + r"(?:bool|byte|l?d?word)" + _E),
    "duration_date_time": (r"時間|日付|時刻|" + _B + r"(?:l?time|l?date|l?tod|l?dt|date_and_time|time_of_day)" + _E
                           + "|" + _B + r"(?:l?t|l?d|l?tod|l?dt)#",
                           r"(?i)duration|\bdates?\b|time of day|" + _B + r"(?:l?time|l?date|l?tod|l?dt)" + _E + "|"
                           + _B + r"(?:l?t|l?d|l?tod|l?dt)#"),
    "string": (r"文字|" + _B + r"w?(?:string|char)" + _E, r"(?i)(?<!bit )\b(?:w?strings?|w?chars?|characters?)\b"),
    "structure": (r"構造体", r"(?i)structur|\bstruct\b"),
    "array": (r"配列|" + _B + r"array\[", r"(?i)\barrays?\b"),
    "reference": (r"参照|ref_to|ref\(|" + _B + r"null" + _E, r"(?i)referenc|ref_to|ref\(|\bnull\b"),
    "interface": (r"インタフェース", r"(?i)interface"),
    "fb_instance": (r"インスタンス|" + _B + r"ton" + _E, r"(?i)\binstances?\b"),
    # categories without a cell of their own: a text that names one of them names a second category
    "enumeration": (r"列挙|" + _B + r"enum" + _E, r"(?i)enumerat|\benums?\b"),
    "subrange": (r"部分範囲", r"(?i)subrange"),
    "pointer": (r"ポインタ|pointer_to", r"(?i)pointer"),
    "union": (r"共用体|" + _B + r"union" + _E, r"(?i)\bunions?\b"),
}
# (Japanese, English) words of each question
QUESTION_PATTERNS = {
    "reinit": (r"呼び出しのたびに", r"(?i)\bin every call\b"),
    "same_type": (r"同じ型|宣言すると拒否される", r"(?i)same type|declaring .+ is rejected"),
    "mismatch": (r"違う", r"(?i)\bdiffer"),
    "part": (r"要素|メンバ|ビット 0|%X", r"(?i)element|member|bit 0|%X"),
}
# the questions an item of a cell must not name besides its own
EXCLUDED_QUESTIONS = {
    "reinit": ["same_type", "mismatch"],
    "same_type": ["reinit", "mismatch", "part"],
    "mismatch": ["reinit", "part"],
    "part": ["reinit", "mismatch"],
}

# var_temp examples: (Japanese, English) text, the initial value given, the value assigned, the value of the next call
EXAMPLES = {
    T + "reinitialized": ("n: int := 5; に 9 を代入しても、次の呼び出しでは 5 から始まる",
                          "n: int := 5; set to 9 starts from 5 in the next call", "5", "9", "5"),
    T + "reinit_bool_bit_string": ("w: word := 16#00FF; に 16#FFFF を代入しても、次の呼び出しでは 16#00FF から始まる",
                                   "w: word := 16#00FF; set to 16#FFFF starts from 16#00FF in the next call",
                                   "16#00FF", "16#FFFF", "16#00FF"),
    T + "reinit_duration_date_time": ("t: time := t#1s; に t#5s を代入しても、次の呼び出しでは t#1s から始まる",
                                      "t: time := t#1s; set to t#5s starts from t#1s in the next call",
                                      "t#1s", "t#5s", "t#1s"),
    T + "reinit_string": ("s: string := 'ab'; に 'xy' を代入しても、次の呼び出しでは 'ab' から始まる",
                          "s: string := 'ab'; set to 'xy' starts from 'ab' in the next call", "'ab'", "'xy'", "'ab'"),
    T + "reinit_struct": ("メンバ m の初期値が 5 の構造体の変数 p で、p.m に 9 を代入しても、次の呼び出しでは 5 から始まる",
                          "with member m initially 5, p.m set to 9 starts from 5 in the next call", "5", "9", "5"),
    T + "reinit_array": ("添字 1..3、初期値 [1, 2, 3] の配列 a で、a[1] に 9 を代入しても、次の呼び出しでは 1 から始まる",
                         "with a indexed 1..3 and initial values [1, 2, 3], a[1] set to 9 starts from 1 in the "
                         "next call", "[1, 2, 3]", "9", "1"),
    T + "reinit_reference": ("初期値のない r に ref(g)（g は FB の var の変数）を入れても、次の呼び出しでは null から始まる",
                             "r without an initial value, set to ref(g) (g a var of the FB), starts from null in the "
                             "next call", None, "ref(g)", "null"),
}

# the outcome each new or narrowed item asks for, pinned in both languages: (Japanese, English) phrases
# S74: 「デフォルト値」 became 「デフォルト初期値」 (s74-log-C1)
_TEMP_JA = "POU の呼び出しのたびに宣言の初期値（なければ型のデフォルト初期値）から始まる"
_TEMP_EN = "in every call, a var_temp of %s starts from its initial value (else the default):"
_PASS_JA = "の var_in_out の引数に渡すと受け付けられ、呼び出し先での書き換えが%sに残る"
_PASS_EN = " is accepted, and changes made by the called POU stay in %s"
OUTCOMES = {
    T + "reinitialized": [(_TEMP_JA, _TEMP_EN % "a numeric type (int, lreal and so on)")],
    T + "reinit_bool_bit_string": [(_TEMP_JA, _TEMP_EN % "bool or a bit string type (bool, word and so on)")],
    T + "reinit_duration_date_time": [(_TEMP_JA, _TEMP_EN % "a duration or date and time type (time, date, tod, dt)")],
    T + "reinit_string": [(_TEMP_JA, "in every call, a string or character var_temp (string, wstring, char, wchar) "
                                     "starts from its initial value (else the default):")],
    T + "reinit_struct": [("var_temp の変数のメンバが、POU の呼び出しのたびに型の宣言の初期値（なければ型のデフォルト初期値）から始まる",
                           "the members of a var_temp structure p start from the initial values of the type "
                           "(else the defaults):")],
    T + "reinit_array": [("var_temp の変数の要素が、POU の呼び出しのたびに宣言の初期値（なければ型のデフォルト初期値）から始まる",
                          "the elements of a var_temp array a start from their initial values (else the defaults):")],
    T + "reinit_reference": [("POU の呼び出しのたびに宣言の初期値（なければ null）から始まる",
                              "a var_temp of a reference type (ref_to) starts from its initial value (else null):")],
    IO + "bool_bit_string": [("同じ型" + _PASS_JA % "その変数", "to a var_in_out parameter of the same type"
                              + _PASS_EN % "that variable")],
    IO + "duration_date_time": [("同じ型" + _PASS_JA % "その変数", "to a var_in_out parameter of the same type"
                                 + _PASS_EN % "that variable")],
    IO + "array": [("同じ型（添字の範囲も同じ）" + _PASS_JA % "その配列", "of the same type (with the same subscript ranges)"
                    + _PASS_EN % "that array")],
    IO + "structure": [("構造体型の変数全体を、同じ型" + _PASS_JA % "その変数",
                        "a whole structure variable to a var_in_out parameter of the same type"
                        + _PASS_EN % "that variable")],
    WRITES: [("数値型（int・lreal など）の変数を、同じ型" + _PASS_JA % "その変数",
              "a variable of a numeric type (int, lreal and so on) to a var_in_out parameter of the same type"
              + _PASS_EN % "that variable")],
    IO + "array_element": [("要素と同じ型" + _PASS_JA % " a[2] ", "of the element's type" + _PASS_EN % "a[2]")],
    IO + "struct_member": [("m と同じ型" + _PASS_JA % " p.m ", "of the member's type" + _PASS_EN % "p.m")],
    IO + "reference_rejected": [("var_in_out に参照型（ref_to の型）の変数を宣言すると拒否される",
                                 "declaring a var_in_out of a reference type (a ref_to type) is rejected")],
    # S74: the accepted outcome, asserted (until S74 the values accepted / rejected / other)
    IO + "string_length_mismatch": [("長さの違う string[10] で宣言した変数を渡せる",
                                     "a variable declared as string[10] (a different length) can be passed")],
    IO + "array_bounds_mismatch": [("添字の範囲だけが違う array[0..9] の変数（ほかは同じ型）を渡せる",
                                    "can be passed to a function whose var_in_out a is array[1..10] (only the "
                                    "subscript ranges differ)")],
    IO + "bit_access_argument": [("w.%X0 を渡せ、b への代入が w のビット 0 に残る",
                                  "and an assignment to b stays in bit 0 of w")],
}
# S74: the string cell, one item per type (the type of the variable and of the parameter is the same)
for _iid, _t in SPLIT_TYPES.items():
    OUTCOMES[_iid] = [("%s の変数を、%s " % (_t, _t) + _PASS_JA % "その変数",
                       "Passing a %s variable to a var_in_out parameter of type %s" % (_t, _t)
                       + _PASS_EN % "that variable")]
# words that would turn the outcome of a feature item that is not a restriction around
NEGATIONS = (r"拒否|エラー|残らない|始まらない|受け付けられない|前回|続け|保持|なければ 0",r"(?i)reject|error|\bnot\b|n't|previous|continu|\bkeeps?\b|\b0\b")


def text(it, lang):
    sfx = "" if lang == "ja" else "_en"
    return it["title" + sfx] + " " + it.get("criterion" + sfx, "")


class VarTempInOutByTypeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tree, findings = load_tree(helpers.REPO)
        assert findings == [], findings

    def test_every_cell_has_one_item_and_every_item_one_cell(self):
        for iid in TABLE.values():
            self.assertIn(iid, self.tree.items, iid)
        cells = {}
        for cell, iid in TABLE.items():
            cells.setdefault(iid, []).append(cell)
        for iid, its_cells in cells.items():
            self.assertEqual(len(its_cells), 1, ("an item answers two cells", iid, its_cells))
        for cell, parts in SPLIT_CELLS.items():                 # S74: one item per type, right after each other
            order = self.tree.item_order
            first = order.index(TABLE[cell])
            self.assertEqual(order[first + 1:first + 1 + len(parts)], parts, cell)
        own = [i for i, it in self.tree.items.items() if it["section"] in (VT, VIO)]
        self.assertEqual(sorted(set(own) - set(TABLE.values()) - set(SPLIT_ITEMS) - set(OTHER)), [])
        self.assertEqual(sorted(set(OTHER) & (set(TABLE.values()) | set(SPLIT_ITEMS))), [])
        for iid in OTHER:
            self.assertIn(self.tree.items[iid]["section"], (VT, VIO), iid)

    def test_every_related_item_is_sorted(self):
        listed = list(TABLE.values()) + SPLIT_ITEMS + OTHER + POU_KIND + ELSEWHERE
        for iid in listed:
            self.assertIn(iid, self.tree.items, iid)
        groups = [set(TABLE.values()) | set(SPLIT_ITEMS), set(OTHER), set(POU_KIND), set(ELSEWHERE)]
        for a in range(len(groups)):
            for b in range(a + 1, len(groups)):
                self.assertEqual(groups[a] & groups[b], set(), (a, b))
        related = [i for i, it in self.tree.items.items() if RELATED.search(text(it, "ja") + " " + text(it, "en"))]
        self.assertEqual(sorted(set(related) - set(listed)), [], "an item about var_temp / var_in_out is not sorted")

    def test_items_of_other_sections(self):
        for iid, (kind, basis, section, page, restriction) in OTHER_SECTION.items():
            it = self.tree.items[iid]
            self.assertEqual((it["kind"], it["basis"], it["section"], it["page"], it.get("restriction", False)),
                             (kind, basis, section, page, restriction), iid)
        self.assertEqual(sorted(OTHER_SECTION),
                         sorted({i for i in TABLE.values() if self.tree.items[i]["section"] not in (VT, VIO)}))

    def test_narrowed_item_of_another_section_names_its_category_only(self):
        """in_out_writes_caller (section pou.parameter_passing) answers the numeric cell: its title and criterion name
        the numeric category and the same-type question, and no other category (string and structure included)."""
        cells = [c for c, i in TABLE.items() if i == WRITES]
        self.assertEqual(cells, [(VIO, "numeric", "same_type")])
        it = self.tree.items[WRITES]
        for lang, k in (("ja", 0), ("en", 1)):
            s = text(it, lang)
            self.assertRegex(s, CATEGORY_PATTERNS["numeric"][k], (WRITES, lang))
            for other, pats in CATEGORY_PATTERNS.items():
                if other != "numeric":
                    self.assertNotRegex(s, pats[k], (WRITES, lang, other))
            self.assertRegex(s, QUESTION_PATTERNS["same_type"][k], (WRITES, lang))
            for other in EXCLUDED_QUESTIONS["same_type"]:
                self.assertNotRegex(s, QUESTION_PATTERNS[other][k], (WRITES, lang, other))

    def test_items_of_one_kind_of_pou_name_no_category(self):
        """These items ask the question for one kind of POU; a data type in their text would put them in a cell."""
        for iid in POU_KIND:
            it = self.tree.items[iid]
            self.assertEqual((it["kind"], it["basis"]), ("feature", "standard"), iid)
            for lang, k in (("ja", 0), ("en", 1)):
                for cat, pats in CATEGORY_PATTERNS.items():
                    self.assertNotRegex(text(it, lang), pats[k], (iid, lang, cat))

    def test_new_items(self):
        self.assertEqual(len(NEW), 19)                          # 16 until S74 split IO + "string" into four
        for iid, (kind, basis, restriction) in NEW.items():
            it = self.tree.items[iid]
            section = next(c[0] for c, i in TABLE.items() if i == iid) if iid not in SPLIT_ITEMS else VIO
            self.assertEqual((it["kind"], it["basis"], it["section"], it["page"], it["group"], it["rows"]),
                             (kind, basis, section, "index", None, []), iid)
            self.assertEqual(it.get("restriction", False), restriction, iid)
            self.assertNotIn("conforming", it, iid)
            self.assertFalse(self.tree.history.is_old("item", iid), iid)
            for key in ("criterion", "criterion_en"):
                self.assertLessEqual(len(it[key]), 200, (iid, key))
            self.assertNotIn("choices", it, iid)
        rr = self.tree.items[IO + "reference_rejected"]          # the restriction, with no edition word (D68)
        self.assertTrue(rr["criterion"].endswith("宣言すると拒否される"), rr["criterion"])
        self.assertTrue(rr["criterion_en"].endswith("is rejected"), rr["criterion_en"])
        for key in ("criterion", "criterion_en"):
            self.assertNotRegex(rr[key], r"3rd|4th|第 ?[34] ?版|[Ee]dition", key)

    def test_each_item_names_its_category_and_question_and_no_other(self):
        cells = list(TABLE.items()) + [(c, i) for c, parts in SPLIT_CELLS.items() for i in parts]
        for (section, cat, question), iid in cells:
            it = self.tree.items[iid]
            if it["section"] not in (VT, VIO) or iid in MOVED_IN:
                continue
            self.assertEqual(it["section"], section, iid)
            for lang, k in (("ja", 0), ("en", 1)):
                s = text(it, lang)
                self.assertRegex(s, CATEGORY_PATTERNS[cat][k], (iid, lang, cat))
                for other, pats in CATEGORY_PATTERNS.items():
                    if other != cat:
                        self.assertNotRegex(s, pats[k], (iid, lang, other))
                if iid in SPLIT_TYPES:
                    # S74: the parts of a split cell name the one type twice (the variable and the parameter)
                    # instead of the words "same type"
                    t = re.escape(SPLIT_TYPES[iid])
                    self.assertRegex(s, (r"%s の変数を、%s の var_in_out" % (t, t), r"Passing an? %s variable to a "
                                         r"var_in_out parameter of type %s(?!\w)" % (t, t))[k], (iid, lang, question))
                    other_types = set(re.findall(r"\bw?(?:string|char)\b", s)) - {SPLIT_TYPES[iid].split("[")[0]}
                    self.assertEqual(other_types, set(), (iid, lang))
                else:
                    self.assertRegex(s, QUESTION_PATTERNS[question][k], (iid, lang, question))
                for other in EXCLUDED_QUESTIONS[question]:
                    self.assertNotRegex(s, QUESTION_PATTERNS[other][k], (iid, lang, other))

    def test_narrowed_items(self):
        for iid, (ja, en, old_ja, old_en) in NARROWED.items():
            it = self.tree.items[iid]
            self.assertIn(ja, it["criterion"], iid)
            self.assertIn(en, it["criterion_en"], iid)
            self.assertNotEqual(it["criterion"], old_ja, iid)
            self.assertNotEqual(it["criterion_en"], old_en, iid)
            self.assertEqual((it["kind"], it["basis"], it["rows"], it.get("restriction", False)),
                             ("feature", "standard", [], False), iid)
            self.assertIn(iid, TABLE.values())

    def test_var_temp_examples(self):
        for iid, (ja, en, initial, assigned, nxt) in EXAMPLES.items():
            it = self.tree.items[iid]
            self.assertIn(ja, it["criterion"], iid)
            self.assertIn(en, it["criterion_en"], iid)
            self.assertNotEqual(assigned, nxt, iid)           # the example shows a value that does not survive
            if initial is None:                               # no initial value: the default of a reference
                self.assertEqual(nxt, "null", iid)
            elif initial.startswith("["):                     # a[1] of an array indexed from 1
                self.assertEqual(nxt, initial.strip("[]").split(", ")[0], iid)
            else:
                self.assertEqual(nxt, initial, iid)
        self.assertEqual(sorted(EXAMPLES), sorted(i for c, i in TABLE.items() if c[0] == VT and i.startswith(T)))

    def test_outcome_of_every_new_and_narrowed_item(self):
        self.assertEqual(sorted(OUTCOMES), sorted(list(NEW) + list(NARROWED)))
        for iid, phrases in OUTCOMES.items():
            it = self.tree.items[iid]
            for ja, en in phrases:
                self.assertIn(ja, it["criterion"], iid)
                self.assertIn(en.lower(), it["criterion_en"].lower(), iid)
            if it["kind"] == "feature" and not it.get("restriction"):
                self.assertNotRegex(it["criterion"], NEGATIONS[0], iid)
                # S74: the former behaviour items name 0 as a subscript (array[0..9]) or a bit number (bit 0 of w)
                en = NEGATIONS[1].replace(r"|\b0\b", "") if iid in YES_NO_LATER else NEGATIONS[1]
                self.assertNotRegex(it["criterion_en"], en, iid)

    def test_behaviour_examples_stay_mismatches(self):
        """The declarations in the examples are parsed: the passed variable differs from the var_in_out."""
        it = self.tree.items[IO + "string_length_mismatch"]
        for key, passed_pat in (("criterion", r"string\[(\d+)\] で宣言した変数を渡"),
                                ("criterion_en", r"declared as string\[(\d+)\]")):
            declared = re.findall(r"var_in_out s: string\[(\d+)\];", it[key])
            passed = re.findall(passed_pat, it[key])
            self.assertEqual((len(declared), len(passed)), (1, 1), key)
            self.assertNotEqual(declared[0], passed[0], key)
            self.assertEqual((declared[0], passed[0]), ("20", "10"), key)      # same example in both languages
        it = self.tree.items[IO + "array_bounds_mismatch"]
        for key, decl_pat, passed_pat in (
                ("criterion", r"var_in_out の a が array\[(\d+)\.\.(\d+)\]", r"違う array\[(\d+)\.\.(\d+)\] の変数"),
                ("criterion_en", r"var_in_out a is array\[(\d+)\.\.(\d+)\]", r"variable of array\[(\d+)\.\.(\d+)\]")):
            declared = [tuple(map(int, b)) for b in re.findall(decl_pat, it[key])]
            passed = [tuple(map(int, b)) for b in re.findall(passed_pat, it[key])]
            self.assertEqual((len(declared), len(passed)), (1, 1), key)
            (dl, du), (pl, pu) = declared[0], passed[0]
            self.assertNotEqual((dl, du), (pl, pu), key)                       # the subscript ranges differ
            self.assertEqual(du - dl, pu - pl, key)                            # only the ranges: same length
            self.assertEqual(((dl, du), (pl, pu)), ((1, 10), (0, 9)), key)
        it = self.tree.items[IO + "bit_access_argument"]
        for key, bit_pat in (("criterion", r"w のビット (\d+) に残る"), ("criterion_en", r"stays in bit (\d+) of w")):
            self.assertEqual(re.findall(r"w\.%X(\d+)", it[key]), re.findall(bit_pat, it[key]), key)
            self.assertEqual(re.findall(bit_pat, it[key]), ["0"], key)

    def test_former_behaviour_items_assert_the_accepted_outcome(self):
        # S74: until S74 the choices accepted / rejected / other with labels; now yes is the accepted outcome
        # (OUTCOMES pins it)
        self.assertEqual(sorted(YES_NO_LATER), sorted([IO + "string_length_mismatch", IO + "array_bounds_mismatch",
                                                       IO + "bit_access_argument"]))
        for iid in YES_NO_LATER:
            it = self.tree.items[iid]
            for key in ("choices", "choice_labels", "choice_labels_en"):
                self.assertNotIn(key, it, (iid, key))
            self.assertNotRegex(it["criterion"] + it["criterion_en"], r"\b(accepted|rejected|other)\b", iid)

    def test_new_items_change_no_row_state(self):
        """A product that answered the narrowed items yes keeps them yes; the new items stay unknown.

        The narrowed items are in two areas (variables, and pou for in_out_writes_caller): one support file per area,
        named by the first part of the item id."""
        copy = real_copy()
        try:
            areas = {}
            for iid in NARROWED:
                areas.setdefault(iid.split(".")[0], {})[iid] = {"status": "yes", "src": [{"ref": "s1"}]}
            self.assertEqual(sorted(areas), ["pou", "variables"])
            for area, stmts in areas.items():
                demo_product(copy, "demo-vtio", area, stmts)
            tree, findings = load_tree(copy)
            self.assertEqual(findings, [])
            states = derive.effective_states(tree)["demo-vtio"]["default"]
            for iid in NARROWED:
                self.assertEqual(states["items"][iid].state, "yes", iid)
            for iid in NEW:
                self.assertEqual(states["items"][iid].state, "unknown", iid)
        finally:
            helpers.cleanup(copy)


if __name__ == "__main__":
    unittest.main()
