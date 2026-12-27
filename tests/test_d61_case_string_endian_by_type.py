"""The case selector, the while / repeat condition, the result type of len and find, the string functions on
wstring and ustring, and the endianness conversion, asked per data-type category (packet D61).

A cell is (section, category, question). The questions: which types a case selector may have (statements.case);
a bool condition and the rejection of one that is not bool (statements.while, statements.repeat, as
statements.if.non_bool_condition_rejected); the nine string functions len, left, right, mid, concat, insert,
delete, replace and find on string, wstring and ustring values and with char inputs (stdfunc.string.common); the
integer type that len and find return (stdfunc.len, stdfunc.find: the category is the result type); and the four
functions to_big_endian, to_little_endian, from_big_endian and from_little_endian on each category
(stdfunc.endian, with the four per-function dword items).

TABLE holds the answer of every cell: one item (of the D61 sections or of another section), a tuple of existing
items that answer the cell together (the nine function items on string values, the four char input items, the four
per-function dword items), or a NoItem with the reason the cell has no item. No item answers two cells. Every item
of the D61 sections is in TABLE or in OTHER (items that ask something else than a category); items of other
sections that were read and answer no cell are in ELSEWHERE.

A category of a cell is a generic category: the case selector cells "string" and "char" are string and wstring,
char and wchar together. Each new and narrowed item names its own category and no other in its title and its
criterion, in both languages, by category words (符号付き整数 / signed integer, ビット列 / bit string, wstring,
wchar ...); a longer word is taken out before a shorter one is looked for (符号なし整数 before 整数, 文字列 before
文字, wstring and ustring before string, wchar and uchar before char, 日付時刻 before 日付 and 時刻, ...). Type
names with an l (ltime, ldate, ltod, ldt) are not words of their own: they belong to the category of the short
name, and no word matches inside them. The title of statements.case.case (the main item of its section) does not
change and is not checked for words. Titles and criteria are pinned word for word; the case examples are checked
(the value matches the second label only), and so are the endianness examples (the bytes swapped).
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


NOT_SELECTOR = NoItem("no edition of IEC 61131-3 allows it as a case selector (not an elementary type, or a type of "
                      "the 4th edition outside its selector types): no item (R20 section 2: no extension items "
                      "without product evidence)")
NO_RESULT_TYPE = NoItem("len_max and len_code_unit are 4th-edition functions: their result type is not asked "
                        "(R20-A3-24 asks it for len and find)")

C, W, R = "statements.case.", "statements.while.", "statements.repeat."
SC, E = "stdfunc.string.common.", "stdfunc.endian."
CA, WH, RE, ST, LN, FD, EN = ("statements.case", "statements.while", "statements.repeat", "stdfunc.string.common",
                              "stdfunc.len", "stdfunc.find", "stdfunc.endian")
FOUR = "to/from big/little endian"
DWORD = ("stdfunc.to_big_endian.to_big_endian", "stdfunc.to_little_endian.to_little_endian",
         "stdfunc.from_big_endian.from_big_endian", "stdfunc.from_little_endian.from_little_endian")
NINE = ("stdfunc.len.len", "stdfunc.left.left", "stdfunc.right.right", "stdfunc.mid.mid", "stdfunc.concat.concat",
        "stdfunc.insert.insert", "stdfunc.delete.delete", "stdfunc.replace.replace", "stdfunc.find.find")
CHAR_INPUTS = ("stdfunc.concat.char_inputs", "stdfunc.insert.char_input", "stdfunc.replace.char_input",
               "stdfunc.find.char_input")

D61_SECTIONS = [CA, WH, RE, ST, LN, FD, EN, "stdfunc.to_big_endian", "stdfunc.to_little_endian",
                "stdfunc.from_big_endian", "stdfunc.from_little_endian"]
# sections whose items answer a cell together with the D61 items (read only in D61)
READ_ONLY = ("stdfunc.left", "stdfunc.right", "stdfunc.mid", "stdfunc.concat", "stdfunc.insert", "stdfunc.delete",
             "stdfunc.replace")
# the number of items of each D61 section after D61 (before: case 10, while 2, repeat 1, string.common 10, len 3,
# find 3, endian 4, the four functions 1 each)
# S73: + 4 case selectors (one type each), + 16 string function items (one function each), + 1 len, + 1 find,
# + 1 endian (structures apart from arrays)
SECTION_SIZES = {CA: 23, WH: 3,     # case: 17 after D61, + 1 in S65, + label_mixed in S74
                 RE: 2, ST: 26, LN: 5, FD: 5, EN: 12, "stdfunc.to_big_endian": 1,
                 "stdfunc.to_little_endian": 1, "stdfunc.from_big_endian": 1, "stdfunc.from_little_endian": 1}
# S73: the nine string functions; the wstring and ustring items were narrowed to len, the other functions follow
FUNCS = ["len", "left", "right", "mid", "concat", "insert", "delete", "replace", "find"]
WCHAR_INPUTS = ("stdfunc.concat.wchar_inputs", "stdfunc.insert.wchar_input", "stdfunc.replace.wchar_input",
                "stdfunc.find.wchar_input")

TABLE = {
    # the case selector
    (CA, "signed_integer", "selector"): C + "case",
    (CA, "unsigned_integer", "selector"): C + "unsigned_selector",
    (CA, "real", "selector"): C + "real_selector",
    (CA, "bit_string", "selector"): C + "bit_string_selector",
    (CA, "bool", "selector"): C + "bool_selector",
    # S73: one type per selector item
    (CA, "string", "selector"): C + "string_selector",
    (CA, "wstring", "selector"): C + "wstring_selector",
    (CA, "char", "selector"): C + "char_selector",
    (CA, "wchar", "selector"): C + "wchar_selector",
    (CA, "ustring", "selector"): NOT_SELECTOR,
    (CA, "uchar", "selector"): NOT_SELECTOR,
    (CA, "date_time", "selector date"): C + "date_time_selector",
    (CA, "date_time", "selector tod"): C + "tod_selector",
    (CA, "date_time", "selector dt"): C + "dt_selector",
    (CA, "duration", "selector"): C + "duration_selector",
    (CA, "enumeration", "selector"): C + "enum_selector",
    (CA, "structure_array", "selector"): NOT_SELECTOR,
    (CA, "reference", "selector"): NOT_SELECTOR,
    # the while and repeat conditions
    (WH, "bool", "condition"): W + "while",
    (WH, "non_bool", "condition rejected"): W + "non_bool_condition_rejected",
    (RE, "bool", "condition"): R + "repeat",
    (RE, "non_bool", "condition rejected"): R + "non_bool_condition_rejected",
    # the nine string functions
    (ST, "string", "nine functions"): NINE,
    # S73: one function per item on wstring and ustring; the wchar inputs apart from the char inputs
    (ST, "wstring", "len"): SC + "wstring_arguments",
    (ST, "ustring", "len"): SC + "ustring_arguments",
    **{(ST, t, fn): SC + "%s_arguments_%s" % (t, fn) for t in ("wstring", "ustring") for fn in FUNCS[1:]},
    (ST, "char", "char inputs of concat insert replace find"): CHAR_INPUTS,
    (ST, "wchar", "wchar inputs of concat insert replace find"): WCHAR_INPUTS,
    # the result type of len and find
    (LN, "integer", "result type of len"): "stdfunc.len.return_type",
    (LN, "integer", "result type of len_max len_code_unit"): NO_RESULT_TYPE,
    (FD, "integer", "result type of find"): "stdfunc.find.return_type",
    # the endianness conversion
    (EN, "integer", FOUR): E + "integer_values",
    (EN, "bit_string", FOUR): DWORD,
    (EN, "real", FOUR): E + "real_values",
    (EN, "wchar", FOUR): E + "wchar_values",
    (EN, "duration", FOUR): E + "duration_values",
    (EN, "wstring", FOUR): E + "wstring_values",
    (EN, "uchar", FOUR): E + "uchar_values",
    (EN, "date_time", FOUR): E + "date_time_values",
    (EN, "unlisted", FOUR): E + "unlisted_types",
    # S73: arrays and structures in two items
    (EN, "structure_array", FOUR + " array"): E + "structured_values",
    (EN, "structure_array", FOUR + " structure"): E + "structured_values_struct",
}

# the candidate categories of packet D61 (Do 1) per section: each has a cell in TABLE
CANDIDATES = {
    CA: ["signed_integer", "unsigned_integer", "bit_string", "enumeration", "real", "string", "char", "date_time",
         "duration", "bool", "ustring", "uchar", "structure_array", "reference",
         "wstring", "wchar"],                                       # S73: string and char split by type
    WH: ["bool", "non_bool"],
    RE: ["bool", "non_bool"],
    ST: ["string", "wstring", "ustring", "char", "wchar"],          # S73: + wchar (the wchar inputs)
    LN: ["integer"],
    FD: ["integer"],
    EN: ["integer", "bit_string", "real", "wchar", "duration", "wstring", "uchar", "date_time", "unlisted",
         "structure_array"],
}

# items of the D61 sections that ask something else than a category
OTHER = [
    C + "label_list", C + "label_range", C + "else", C + "empty_statement", C + "max_selections",
    C + "reversed_range", C + "duplicate_labels_first_clause", C + "non_constant_label_rejected",     # last: S65
    C + "label_mixed",                                             # S74: values and ranges in one clause
    W + "no_termination_error",
    SC + "one_based_position", SC + "mixed_types_error", SC + "negative_integer_error",
    SC + "missing_position_error", SC + "too_long_error", SC + "left_zero_length", SC + "right_zero_length",
    SC + "mid_zero_length",
    "stdfunc.len.len_max", "stdfunc.len.len_code_unit", "stdfunc.find.empty_pattern",
    "stdfunc.len.len_ustring",                                     # S73: the count of characters of len on ustring
    E + "internal_order", E + "unlisted_members",
]
# items of other sections that were read and answer no cell: the if / for models of the restriction items, the
# enumeration functions, the count of len over a surrogate pair
ELSEWHERE = [
    "statements.if.non_bool_condition_rejected", "statements.for.non_integer_control_rejected",
    "statements.for.mixed_integer_types_rejected", "stdfunc.enum.sel", "stdfunc.enum.mux", "stdfunc.enum.eq",
    "stdfunc.enum.ne", "types.string.wstring_surrogate_pairs",
    "stdfunc.enum.max_min",             # stdfunc.selection.max_min_enum until S65 (tests/test_d59_*)
    "stdfunc.enum.min",                 # S73: split from max_min (tests/test_d59_*)
]

# behaviour items with basis standard and a list of conforming values in the D61 sections; S74: none (until S74
# while.no_termination_error with reported_at_compile_time and reported_at_run_time; now a yes/no item that asserts
# the error when compiling or at run time)
CONFORMING = {}

# new items: (kind, basis, restriction, the item right before it); S74: BEHAVIOUR (behaviour items until S74) is
# now a yes/no item of basis implementer_specific, except the two return_type items (RETURN_TYPE_ITEMS)
FEATURE, BEHAVIOUR = ("feature", "standard"), ("feature", "implementer_specific")
RETURN_TYPE_ITEMS = ["stdfunc.len.return_type", "stdfunc.find.return_type"]
NEW = {
    C + "unsigned_selector": FEATURE + (False, C + "duration_selector"),
    C + "real_selector": FEATURE + (False, C + "unsigned_selector"),
    C + "bit_string_selector": BEHAVIOUR + (False, C + "real_selector"),
    C + "bool_selector": BEHAVIOUR + (False, C + "bit_string_selector"),
    C + "string_selector": BEHAVIOUR + (False, C + "bool_selector"),
    C + "char_selector": BEHAVIOUR + (False, C + "wstring_selector"),          # S73: after the wstring part
    C + "date_time_selector": BEHAVIOUR + (False, C + "wchar_selector"),       # S73: after the wchar part
    W + "non_bool_condition_rejected": FEATURE + (True, W + "while"),
    R + "non_bool_condition_rejected": FEATURE + (True, R + "repeat"),
    "stdfunc.len.return_type": ("behavior", "implementer_specific", False, "stdfunc.len.len"),
    "stdfunc.find.return_type": ("behavior", "implementer_specific", False, "stdfunc.find.find"),
    E + "integer_values": FEATURE + (False, E + "internal_order"),
    E + "real_values": FEATURE + (False, E + "integer_values"),
    E + "wchar_values": FEATURE + (False, E + "real_values"),
    E + "duration_values": FEATURE + (False, E + "wchar_values"),
    E + "wstring_values": FEATURE + (False, E + "duration_values"),
    E + "uchar_values": FEATURE + (False, E + "wstring_values"),
    E + "date_time_values": FEATURE + (False, E + "uchar_values"),
}
# S73: the parts split from items of NEW and OLD (the old id narrowed to the first part), each right after the item
# before it
S73_NEW = {
    C + "wstring_selector": BEHAVIOUR + (False, C + "string_selector"),
    C + "wchar_selector": BEHAVIOUR + (False, C + "char_selector"),
    C + "tod_selector": BEHAVIOUR + (False, C + "date_time_selector"),
    C + "dt_selector": BEHAVIOUR + (False, C + "tod_selector"),
}
for _t in ("wstring", "ustring"):
    for _before, _fn in zip(FUNCS, FUNCS[1:]):
        S73_NEW[SC + "%s_arguments_%s" % (_t, _fn)] = FEATURE + (
            False, SC + "%s_arguments" % _t + ("" if _before == "len" else "_" + _before))
# the items of edition 4 elements: since D68 their criterion names no edition, like every other item here
FOURTH_EDITION = [E + "wstring_values", E + "uchar_values", E + "date_time_values"]
EDITION_WORD = r"3rd|4th|第 ?[34] ?版|[Ee]dition"

INT_TYPES = ["sint", "int", "dint", "lint", "usint", "uint", "udint", "ulint"]
RETURN_TYPE = (INT_TYPES + ["any_int", "other"], dict({t: t + " 型" for t in INT_TYPES}, any_int="整数型を選べる"),
               dict({t: t for t in INT_TYPES}, any_int="several integer types"))

# title, title_en, criterion, criterion_en of every new and narrowed item, word for word
# S74: the Japanese texts write an omitted part of the syntax as 「〜」 instead of "..." (s74-log-C1), and the
# behaviour selector items became yes/no items (s74-log-A: yes = the old accepted)
TEXTS = {
    C + "case": ("case 文（case 〜 of 〜 end_case）", "case statement (case ... of ... end_case)",
        "符号付き整数型の選択式の値に一致するラベルの文だけが実行され、次の節には流れ込まない",
        "Only the statements of the label that matches the signed integer selector run; control does not fall into the next clause"),
    C + "unsigned_selector": ("符号なし整数型の選択式", "Selector of an unsigned integer type",
        "符号なし整数型（uint）の変数 u を選択式にした case u of 40000: 〜 50000..60000: 〜 end_case; で、u が 55000 のとき 2 番目の節が実行される",
        "In case u of 40000: ... 50000..60000: ... end_case; with an unsigned integer (uint) variable u, the second clause runs when u is 55000"),
    C + "real_selector": ("実数型の選択式", "Selector of a real type",
        "実数型（real）の変数 x を選択式にした case x of 1.5: 〜 2.5: 〜 end_case; で、x が 2.5 のとき 2 番目の節が実行される",
        "In case x of 1.5: ... 2.5: ... end_case; with a real variable x, the second clause runs when x is 2.5"),
    C + "bit_string_selector": ("ビット列型の選択式", "Selector of a bit string type",
        "ビット列型（word）の変数 w を選択式にした case w of 16#00FF: 〜 16#FF00: 〜 end_case; で、w が 16#FF00 のとき 2 番目の節が実行される",
        "case w of 16#00FF: ... 16#FF00: ... end_case; with a bit string (word) variable w: the second clause runs when w is 16#FF00"),
    C + "bool_selector": ("bool の選択式", "bool selector",
        "bool の変数 b を選択式にした case b of false: 〜 true: 〜 end_case; で、b が true のとき 2 番目の節が実行される",
        "case b of false: ... true: ... end_case; with a bool variable b: the second clause runs when b is true"),
    # S73: the string, char and date and time selectors were narrowed to one type each; the other types follow
    C + "string_selector": ("string の選択式", "string selector",
        "s: string[10]; を選択式にした case s of 'pq': 〜 'rs': 〜 end_case; で、s が 'rs' のとき 2 番目の節が実行される",
        "case s of 'pq': ... 'rs': ... end_case; with s: string[10]: the second clause runs when s is 'rs'"),
    C + "wstring_selector": ("wstring の選択式", "wstring selector",
        "ws: wstring[10]; を選択式にした case ws of \"pq\": 〜 \"rs\": 〜 end_case; で、ws が \"rs\" のとき 2 番目の節が実行される",
        "case ws of \"pq\": ... \"rs\": ... end_case; with ws: wstring[10]: the second clause runs when ws is \"rs\""),
    C + "char_selector": ("char の選択式", "char selector",
        "c: char; を選択式にした case c of 'p': 〜 'q': 〜 end_case; で、c が 'q' のとき 2 番目の節が実行される",
        "case c of 'p': ... 'q': ... end_case; with c: char: the second clause runs when c is 'q'"),
    C + "wchar_selector": ("wchar の選択式", "wchar selector",
        "wc: wchar; を選択式にした case wc of \"p\": 〜 \"q\": 〜 end_case; で、wc が \"q\" のとき 2 番目の節が実行される",
        "case wc of \"p\": ... \"q\": ... end_case; with wc: wchar: the second clause runs when wc is \"q\""),
    C + "date_time_selector": ("date の選択式", "date selector",
        "d: date; を選択式にした case d of d#2020-01-01: 〜 d#2020-01-02: 〜 end_case; で、d が d#2020-01-02 のとき 2 番目の節が実行される",
        "case d of d#2020-01-01: ... d#2020-01-02: ... end_case; with d: date: the second clause runs when d is d#2020-01-02"),
    C + "tod_selector": ("tod の選択式", "tod selector",
        "t: tod; を選択式にした case t of tod#10:00:00: 〜 tod#11:00:00: 〜 end_case; で、t が tod#11:00:00 のとき 2 番目の節が実行される",
        "case t of tod#10:00:00: ... tod#11:00:00: ... end_case; with t: tod: the second clause runs when t is tod#11:00:00"),
    C + "dt_selector": ("dt の選択式", "dt selector",
        "x: dt; を選択式にした case x of dt#2020-01-01-00:00:00: 〜 dt#2020-01-02-00:00:00: 〜 end_case; で、x が dt#2020-01-02-00:00:00 のとき 2 番目の節が実行される",
        "case x of dt#2020-01-01-00:00:00: ... dt#2020-01-02-00:00:00: ... end_case; with x: dt: the second clause runs when x is dt#2020-01-02-00:00:00"),
    # S75: restriction titles say 「…のエラー」 / "Error for ..." (owner)
    W + "non_bool_condition_rejected": ("while 文の bool でない条件式のエラー", "Error for a while condition that is not bool",
        "bool でない int 型の変数 n を条件にした while n do 〜 end_while; が拒否される",
        "while n do ... end_while; with an int variable n (not bool) as the condition is rejected"),
    R + "non_bool_condition_rejected": ("repeat 文の bool でない条件式のエラー", "Error for a repeat condition that is not bool",
        "bool でない int 型の変数 n を条件にした repeat 〜 until n end_repeat; が拒否される",
        "repeat ... until n end_repeat; with an int variable n (not bool) as the condition is rejected"),
    # S74: no final period in criterion_en (s74-log-C1)
    "stdfunc.len.return_type": ("len の戻り値の整数型", "Integer type returned by len",
        "製品の len の結果の型（マニュアルか宣言）が sint・int・dint・lint・usint・uint・udint・ulint のどれかならその名前、複数の整数型を選べるなら any_int、それ以外は other。メーカーの仕様を notes に書いてもよい",
        "Result type of len (manual or declaration): sint, int, dint, lint, usint, uint, udint or ulint: that name; several integer types: any_int; else other. Notes may give the maker's specification"),
    "stdfunc.find.return_type": ("find の戻り値の整数型", "Integer type returned by find",
        "製品の find の結果の型（マニュアルか宣言）が sint・int・dint・lint・usint・uint・udint・ulint のどれかならその名前、複数の整数型を選べるなら any_int、それ以外は other。メーカーの仕様を notes に書いてもよい",
        "Result type of find (manual or declaration): sint, int, dint, lint, usint, uint, udint or ulint: that name; several integer types: any_int; else other. Notes may give the maker's specification"),
    # S73: narrowed to len; the eight other functions follow, one per item (texts below the dict)
    SC + "wstring_arguments": ("wstring の値への len", "len on wstring values",
        "len に wstring の値を渡せる", "len accepts wstring values"),
    SC + "ustring_arguments": ("ustring の値への len", "len on ustring values",
        "len に ustring の値を渡せる", "len accepts ustring values"),
    E + "integer_values": ("16 ビット以上の整数型の値のエンディアン変換", "Endianness conversion of integer values of 16 bits or more",
        "整数型の i: int := 16#1122; で、to_big_endian と from_big_endian は little endian の処理系なら 16#2211、big endian なら 16#1122 を返し、to_little_endian と from_little_endian はその逆を返す",
        "With i: int := 16#1122 (an integer), to_big_endian and from_big_endian give 16#2211 on a little-endian product, 16#1122 on a big-endian one; to_little_endian and from_little_endian conversely"),
    E + "real_values": ("実数型の値のエンディアン変換", "Endianness conversion of real values",
        "実数型の x: real := 1.0; で、little endian なら to_little_endian と from_little_endian、big endian なら to_big_endian と from_big_endian が x をそのまま返し、どちらでも from_big_endian(to_big_endian(x)) が x と等しい",
        "x: real := 1.0: to_little_endian and from_little_endian keep x on little endian, to_big_endian and from_big_endian on big endian; from_big_endian(to_big_endian(x)) = x on both"),
    E + "wchar_values": ("wchar の値のエンディアン変換", "Endianness conversion of wchar values",
        "c: wchar := wchar#\"$1122\"; で、to_big_endian と from_big_endian は little endian の処理系なら wchar#\"$2211\"、big endian なら wchar#\"$1122\" を返し、to_little_endian と from_little_endian はその逆を返す",
        "With c: wchar := wchar#\"$1122\", to_big_endian and from_big_endian give wchar#\"$2211\" on a little-endian product, wchar#\"$1122\" on a big-endian one; to_little_endian and from_little_endian conversely"),
    E + "duration_values": ("持続時間型の値のエンディアン変換", "Endianness conversion of duration values",
        "持続時間型の t: time := t#1s; で、little endian なら to_little_endian と from_little_endian、big endian なら to_big_endian と from_big_endian が t をそのまま返し、どちらでも from_big_endian(to_big_endian(t)) が t と等しい",
        "t: time := t#1s (a duration): to_little_endian and from_little_endian keep t on little endian, to_big_endian and from_big_endian on big endian; from_big_endian(to_big_endian(t)) = t on both"),
    E + "wstring_values": ("wstring の値のエンディアン変換", "Endianness conversion of wstring values",
        "ws: wstring[1] := \"$1122\"; で、to_big_endian と from_big_endian は little endian の処理系なら \"$2211\"、big endian なら \"$1122\" を返し、to_little_endian と from_little_endian はその逆を返す",
        "With ws: wstring[1] := \"$1122\", to_big_endian and from_big_endian give \"$2211\" on a little-endian product, \"$1122\" on a big-endian one; to_little_endian and from_little_endian conversely"),
    E + "uchar_values": ("uchar の値のエンディアン変換", "Endianness conversion of uchar values",
        "c: uchar := uchar#'A'; で、little endian なら to_little_endian と from_little_endian、big endian なら to_big_endian と from_big_endian が c をそのまま返し、どちらでも from_big_endian(to_big_endian(c)) が c と等しい",
        "c: uchar := uchar#'A': to_little_endian and from_little_endian keep c on little endian, to_big_endian and from_big_endian on big endian; from_big_endian(to_big_endian(c)) = c on both"),
    E + "date_time_values": ("日付・時刻・日付時刻型の値のエンディアン変換", "Endianness conversion of date, time of day and date and time values",
        "日付型の d: date := d#2020-01-01; で、little endian なら to_little_endian と from_little_endian、big endian なら to_big_endian と from_big_endian が d をそのまま返し、どちらでも from_big_endian(to_big_endian(d)) が d と等しい",
        "d: date := d#2020-01-01: to_little_endian and from_little_endian keep d on little endian, to_big_endian and from_big_endian on big endian; from_big_endian(to_big_endian(d)) = d on both"),
}
# S73: the string functions after len on wstring and ustring: those that return a string say so, find does not
for _t in ("wstring", "ustring"):
    for _fn in FUNCS[1:]:
        TEXTS[SC + "%s_arguments_%s" % (_t, _fn)] = (
            "%s の値への %s" % (_t, _fn), "%s on %s values" % (_fn, _t),
            "find に %s の値を渡せる" % _t if _fn == "find" else "%s に %s の値を渡せ、結果も %s になる" % (_fn, _t, _t),
            "find accepts %s values" % _t if _fn == "find" else "%s accepts %s values and returns a %s" % (_fn, _t, _t))
# the texts of the narrowed items before D61 (title, title_en, criterion, criterion_en)
OLD = {
    C + "case": ("case 文（case ... of ... end_case）", "case statement (case ... of ... end_case)",
        "整数型の選択式の値に一致するラベルの文だけが実行され、次の節には流れ込まない",
        "Only the statements of the label that matches the integer selector run; control does not fall into the next clause"),
    SC + "wstring_arguments": ("wstring への文字列関数", "String functions on wstring",
        "len・left・mid・concat・find などに wstring の値を渡せ、文字列の結果も wstring になる",
        "len, left, mid, concat, find and the others accept wstring values, and the functions that return a string return a wstring"),
    SC + "ustring_arguments": ("ustring への文字列関数", "String functions on ustring",
        "len・left・mid・concat・find などに ustring の値を渡せ、文字列の結果も ustring になる",
        "len, left, mid, concat, find and the others accept ustring values, and the functions that return a string return a ustring"),
}
# kind, basis, rows of the narrowed items (unchanged)
NARROWED_ROWS = {C + "case": [{"row": "statements.case.case_statement"}], SC + "wstring_arguments": [],
                 SC + "ustring_arguments": []}
# items whose title (and only it) keeps the old text
SAME_TITLE = {C + "case"}

# titles of existing items that the table relies on: a category word or type name in them decides the cell
RELIED = {
    C + "enum_selector": ("列挙型の選択式と列挙子のラベル", "Enumerated selector with enumerated value labels"),
    C + "duration_selector": ("持続時間型の選択式", "Selector of a duration type"),
    # S73: arrays and structures in two items, char and wchar inputs in two items each
    E + "structured_values": ("配列へのエンディアン変換", "Endianness conversion of arrays"),
    E + "structured_values_struct": ("構造体へのエンディアン変換", "Endianness conversion of structures"),
    "stdfunc.concat.char_inputs": ("concat への char の入力", "char input of concat"),
    "stdfunc.insert.char_input": ("insert の in2 への char", "char value as in2 of insert"),
    "stdfunc.replace.char_input": ("replace の in2 への char", "char value as in2 of replace"),
    "stdfunc.find.char_input": ("find の in2 への char", "char value as in2 of find"),
    "stdfunc.concat.wchar_inputs": ("concat への wchar の入力", "wchar input of concat"),
    "stdfunc.insert.wchar_input": ("insert の in2 への wchar", "wchar value as in2 of insert"),
    "stdfunc.replace.wchar_input": ("replace の in2 への wchar", "wchar value as in2 of replace"),
    "stdfunc.find.wchar_input": ("find の in2 への wchar", "wchar value as in2 of find"),
}
# literals or declarations in both criteria of existing items that decide the cell
RELIED_LITERALS = {
    E + "unlisted_types": ("b: byte := 16#12",),
    "stdfunc.to_big_endian.to_big_endian": ("dword#16#11223344",),
    "stdfunc.to_little_endian.to_little_endian": ("dword#16#11223344",),
    "stdfunc.from_big_endian.from_big_endian": ("dword#16#44332211",),
    "stdfunc.from_little_endian.from_little_endian": ("dword#16#44332211",),
    # S73: the char items show char#'q' only (no wchar), the wchar items wchar#"q"
    "stdfunc.concat.char_inputs": ("char#'q'",), "stdfunc.insert.char_input": ("char#'q'",),
    "stdfunc.replace.char_input": ("char#'q'",), "stdfunc.find.char_input": ("char#'q'",),
    "stdfunc.concat.wchar_inputs": ('wchar#"q"',), "stdfunc.insert.wchar_input": ('wchar#"q"',),
    "stdfunc.replace.wchar_input": ('wchar#"q"',), "stdfunc.find.wchar_input": ('wchar#"q"',),
}

# category words, longest first: a match is taken out of the text before the shorter words are looked for
_A = r"(?<![A-Za-z_])%s(?![A-Za-z_])"
WORDS_JA = [("unsigned_integer", "符号なし整数"), ("signed_integer", "符号付き整数"), ("date_and_time", "日付時刻"),
            ("bit_string", "ビット列"), ("string", "文字列"), ("duration", "持続時間"), ("integer", "整数"),
            ("real", "実数"), ("date", "日付"), ("time_of_day", "時刻"), ("char", "文字"), ("enumeration", "列挙"),
            ("structure", "構造体"), ("array", "配列"), ("reference", "参照"), ("bool", "論理"),
            ("bool", _A % "bool"), ("wstring", _A % "wstring"), ("ustring", _A % "ustring"),
            ("string", _A % "string"), ("wchar", _A % "wchar"), ("uchar", _A % "uchar"), ("char", _A % "char"),
            # S73: the selectors of one type name the type (no word matches inside ldate, ltod, ldt)
            ("date", _A % "date"), ("time_of_day", _A % "tod"), ("date_and_time", _A % "dt")]
WORDS_EN = [("unsigned_integer", r"\bunsigned integers?\b"), ("signed_integer", r"\bsigned integers?\b"),
            ("bit_string", r"\bbit strings?\b"), ("date_and_time", r"\bdates? and times?\b"),
            ("time_of_day", r"\btimes? of day\b"), ("wstring", r"\bwstrings?\b"), ("ustring", r"\bustrings?\b"),
            ("wchar", r"\bwchars?\b"), ("uchar", r"\buchars?\b"), ("integer", r"\bintegers?\b"),
            ("real", r"\breals?\b"), ("string", r"\bstrings?\b"), ("char", r"\bchars?\b|\bcharacters?\b"),
            ("duration", r"\bdurations?\b"), ("date", r"\bdates?\b"), ("bool", r"\bbool(?:ean)?s?\b"),
            ("enumeration", r"\benumerat\w*"), ("structure", r"\bstructures?\b"), ("array", r"\barrays?\b"),
            ("reference", r"\breferences?\b"),
            ("time_of_day", r"\btod\b"), ("date_and_time", r"\bdt\b")]     # S73, as in WORDS_JA
# the category words a cell category may name (the generic categories string and char of the case selector hold
# two types each; a condition that is not bool names bool)
CELL_WORDS = {"signed_integer": {"signed_integer"}, "unsigned_integer": {"unsigned_integer"}, "real": {"real"},
              "bit_string": {"bit_string"}, "bool": {"bool"}, "non_bool": {"bool"}, "integer": {"integer"},
              "duration": {"duration"}, "wstring": {"wstring"}, "ustring": {"ustring"}, "wchar": {"wchar"},
              "uchar": {"uchar"}, "enumeration": {"enumeration"}, "structure_array": {"structure", "array"},
              "date_time": {"date", "time_of_day", "date_and_time"},
              "string": {"string"}, "char": {"char"}}                     # S73: string and char apart
# S73: the case selector cells string and char hold one type each now (they held string and wstring, char and wchar)
CASE_CELL_WORDS = {}
# S73: a cell question that names one type (selector tod, ...) allows the words of that type only
TYPE_WORDS = {"date": {"date"}, "tod": {"time_of_day"}, "dt": {"date_and_time"}}

# the case examples: variable, the two labels, the value; the value matches the second label only
SELECTORS = {
    C + "unsigned_selector": ("u", "40000", "50000..60000", "55000"),
    C + "real_selector": ("x", "1.5", "2.5", "2.5"),
    C + "bit_string_selector": ("w", "16#00FF", "16#FF00", "16#FF00"),
    C + "bool_selector": ("b", "false", "true", "true"),
    C + "string_selector": ("s", "'pq'", "'rs'", "'rs'"),
    C + "char_selector": ("c", "'p'", "'q'", "'q'"),
    C + "date_time_selector": ("d", "d#2020-01-01", "d#2020-01-02", "d#2020-01-02"),
    # S73: the parts of one type
    C + "wstring_selector": ("ws", '"pq"', '"rs"', '"rs"'),
    C + "wchar_selector": ("wc", '"p"', '"q"', '"q"'),
    C + "tod_selector": ("t", "tod#10:00:00", "tod#11:00:00", "tod#11:00:00"),
    C + "dt_selector": ("x", "dt#2020-01-01-00:00:00", "dt#2020-01-02-00:00:00", "dt#2020-01-02-00:00:00"),
}
# the endianness examples whose bytes are given: declaration, the value, the value with its bytes swapped
SWAP = {
    E + "integer_values": ("i: int := 16#1122", "16#1122", "16#2211"),
    E + "wchar_values": ("c: wchar := wchar#\"$1122\"", "wchar#\"$1122\"", "wchar#\"$2211\""),
    E + "wstring_values": ("ws: wstring[1] := \"$1122\"", "\"$1122\"", "\"$2211\""),
}
# the endianness examples of the types whose bytes IEC 61131-3 does not give: declaration and variable
TRIP = {
    E + "real_values": ("x: real := 1.0", "x"),
    E + "duration_values": ("t: time := t#1s", "t"),
    E + "uchar_values": ("c: uchar := uchar#'A'", "c"),
    E + "date_time_values": ("d: date := d#2020-01-01", "d"),
}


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


def label_matches(label, value):
    """Does a case label (a literal or a range a..b of integers) match the value."""
    if ".." in label:
        lo, hi = label.split("..")
        return int(lo) <= int(value) <= int(hi)
    return label == value


def swapped(lit):
    """The 16-bit units of a literal (16#hhhh, wchar#"$hhhh", "$hhhh..."), each with its two bytes swapped."""
    m = re.fullmatch(r"16#([0-9A-F]{4})", lit)
    if m:
        h = m.group(1)
        return "16#" + h[2:] + h[:2]
    m = re.fullmatch(r'((?:wchar#)?)"((?:\$[0-9A-F]{4})+)"', lit)
    units = re.findall(r"\$([0-9A-F]{4})", m.group(2))
    return '%s"%s"' % (m.group(1), "".join("$" + u[2:] + u[:2] for u in units))


class CaseStringEndianByTypeTest(unittest.TestCase):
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
                self.assertIn(v, (NOT_SELECTOR, NO_RESULT_TYPE), cell)
            elif isinstance(v, tuple):                    # existing items answering together
                self.assertGreaterEqual(len(v), 2, cell)
                self.assertEqual({self.tree.items[i]["kind"] for i in v}, {"feature"}, cell)
                self.assertTrue(all(i not in NEW and i not in OLD for i in v), cell)
        self.assertEqual(len(TABLE), 57)            # S73: + 4 case selectors, + 17 string cells, + 1 endian (was 35)
        self.assertEqual(sum(isinstance(v, NoItem) for v in TABLE.values()), 5)

    def test_every_candidate_category_has_a_cell(self):
        for section, cats in CANDIDATES.items():
            for cat in cats:
                self.assertTrue([c for c in TABLE if c[:2] == (section, cat)], (section, cat))
        self.assertEqual(sorted({c[0] for c in TABLE}), sorted(CANDIDATES))
        self.assertEqual(sorted({c[:2] for c in TABLE}), sorted({(s, c) for s, cats in CANDIDATES.items() for c in cats}))

    def test_every_item_of_the_d61_sections_is_sorted(self):
        own = [i for i, it in self.tree.items.items() if it["section"] in D61_SECTIONS]
        listed = set(ids_in_table())
        self.assertEqual(sorted(set(own) - listed - set(OTHER)), [], "an item of the D61 sections is not sorted")
        self.assertEqual(sorted(set(OTHER) & listed), [])
        self.assertEqual(len(OTHER), len(set(OTHER)))
        for iid in OTHER:
            self.assertIn(self.tree.items[iid]["section"], D61_SECTIONS, iid)
        sizes = {}
        for iid in own:
            sizes[self.tree.items[iid]["section"]] = sizes.get(self.tree.items[iid]["section"], 0) + 1
        self.assertEqual(sizes, SECTION_SIZES)
        self.assertNotIn("stdfunc.string", {it["section"] for it in self.tree.items.values()})

    def test_items_of_other_sections(self):
        listed = set(ids_in_table())
        for iid in listed:
            section = self.tree.items[iid]["section"]
            if section not in D61_SECTIONS:
                self.assertIn(section, READ_ONLY, iid)
        for iid in ELSEWHERE:
            self.assertIn(iid, self.tree.items, iid)
            self.assertNotIn(iid, listed, iid)
            self.assertNotIn(self.tree.items[iid]["section"], D61_SECTIONS, iid)
        self.assertEqual(len(set(ELSEWHERE)), len(ELSEWHERE))
        enum = [i for i in self.tree.items if i.startswith("stdfunc.enum.")]
        self.assertEqual(sorted(set(enum) - set(ELSEWHERE)), [])

    def test_new_items(self):
        self.assertEqual(len(NEW), 18)
        self.assertEqual(len(S73_NEW), 20)
        order = self.tree.item_order
        for iid, (kind, basis, restriction, after) in list(NEW.items()) + list(S73_NEW.items()):
            it = self.tree.items[iid]
            section = iid.rsplit(".", 1)[0]
            page = "stdpou" if iid.startswith("stdfunc.") else "index"
            self.assertEqual((it["kind"], it["basis"], it["section"], it["page"], it["group"], it["rows"]),
                             (kind, basis, section, page, None, []), iid)
            self.assertEqual(it.get("restriction", False), restriction, iid)
            self.assertNotIn("conforming", it, iid)
            self.assertFalse(self.tree.history.is_old("item", iid), iid)
            self.assertEqual(order[order.index(iid) - 1], after, iid)
            self.assertTrue(all(len(seg) <= 32 for seg in iid.split(".")), iid)
            for key in ("criterion", "criterion_en"):
                self.assertLessEqual(len(it[key]), 200, (iid, key))
            self.assertEqual(len(cells_of(iid)), 1, iid)
            self.assertEqual(cells_of(iid)[0][0], section, iid)
            if kind == "behavior":
                self.assertIn(iid, RETURN_TYPE_ITEMS)       # S74: the selector items are yes/no items
                self.assertEqual((it["choices"], it["choice_labels"], it["choice_labels_en"]), RETURN_TYPE, iid)
                for c in it["choices"]:                      # the criterion says which value is which
                    self.assertIn(c, it["criterion"], iid)
                    self.assertIn(c, it["criterion_en"], iid)
            else:
                self.assertNotIn("choices", it, iid)
            for key in ("title", "title_en", "criterion", "criterion_en"):   # no edition word (D68)
                self.assertNotRegex(it[key], EDITION_WORD, (iid, key))
        self.assertTrue(set(FOURTH_EDITION) <= set(NEW), FOURTH_EDITION)   # the loop above covers them

    def test_conforming_lists_of_the_d61_sections(self):
        got = {i: it["conforming"] for i, it in self.tree.items.items()
               if it["section"] in D61_SECTIONS and "conforming" in it}
        self.assertEqual(got, CONFORMING)
        for iid in CONFORMING:
            self.assertEqual((self.tree.items[iid]["kind"], self.tree.items[iid]["basis"]), ("behavior", "standard"))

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
                if key.startswith("title") and iid in SAME_TITLE:
                    if key == "title":                  # S74: 「〜」 for an omitted part of the syntax (s74-log-C1)
                        before = before.replace("...", "〜")
                    self.assertEqual(it[key], before, (iid, key))     # the main item of the section keeps its title
                else:
                    self.assertNotEqual(it[key], before, (iid, key))
            self.assertEqual((it["kind"], it["basis"], it["section"], it["rows"], it.get("restriction", False)),
                             ("feature", "standard", iid.rsplit(".", 1)[0], NARROWED_ROWS[iid], False), iid)
        # S73: the narrowed item asks len, and each of the other eight functions has its item right after it
        order = self.tree.item_order
        for t in ("wstring", "ustring"):
            ids = [SC + t + "_arguments"] + [SC + "%s_arguments_%s" % (t, fn) for fn in FUNCS[1:]]
            start = order.index(ids[0])
            self.assertEqual(order[start:start + len(ids)], ids, t)
            for iid, fn in zip(ids, FUNCS):
                it = self.tree.items[iid]
                self.assertTrue(it["criterion"].startswith("%s に %s の値を渡せ" % (fn, t)), iid)
                self.assertTrue(it["criterion_en"].startswith("%s accepts %s values" % (fn, t)), iid)
                others = [f for f in FUNCS if f != fn and re.search(r"\b%s\b" % f, it["title_en"] + it["criterion_en"])]
                self.assertEqual(others, [], iid)

    def test_each_new_and_narrowed_item_names_its_category_and_no_other(self):
        for iid in TEXTS:
            cats = {c[1] for c in cells_of(iid)}
            self.assertEqual(len(cats), 1, iid)
            cat = cats.pop()
            section = cells_of(iid)[0][0]
            own = CASE_CELL_WORDS[cat] if section == CA and cat in CASE_CELL_WORDS else CELL_WORDS[cat]
            question = cells_of(iid)[0][2].split()
            if question[-1] in TYPE_WORDS:
                own = TYPE_WORDS[question[-1]]
            it = self.tree.items[iid]
            for key, lang in (("title", "ja"), ("criterion", "ja"), ("title_en", "en"), ("criterion_en", "en")):
                if key.startswith("title") and iid in SAME_TITLE:
                    continue
                found = named(it[key], lang)
                self.assertTrue(found, (iid, key, "names no category"))
                self.assertEqual(found - own, set(), (iid, key, "names another category"))
            if section == CA and cat in CASE_CELL_WORDS:               # a generic category names each of its types
                for key in ("title", "title_en", "criterion", "criterion_en"):
                    lang = "en" if key.endswith("_en") else "ja"
                    self.assertGreaterEqual(named(it[key], lang), CASE_CELL_WORDS[cat] - {"string", "char"}, (iid, key))

    def test_items_the_table_relies_on(self):
        for iid, titles in RELIED.items():
            it = self.tree.items[iid]
            self.assertEqual((it["title"], it["title_en"]), titles, iid)
            cat = cells_of(iid)[0][1]
            own = CELL_WORDS[cat]                       # S73: char and wchar apart (was char and wchar for char)
            for key, lang in (("title", "ja"), ("title_en", "en")):
                self.assertTrue(named(it[key], lang), (iid, key))
                self.assertEqual(named(it[key], lang) - own, set(), (iid, key))
        for iid, lits in RELIED_LITERALS.items():
            for key in ("criterion", "criterion_en"):
                for lit in lits:
                    self.assertIn(lit, self.tree.items[iid][key], (iid, key))
        for iid in CHAR_INPUTS:                  # S73: the char items no longer ask wchar
            for key in ("title", "title_en", "criterion", "criterion_en"):
                self.assertNotIn("wchar", self.tree.items[iid][key], (iid, key))
        for iid in NINE:                         # the nine functions on string values: the function item of each
            fn = iid.split(".")[1]
            self.assertEqual((self.tree.items[iid]["title"], self.tree.items[iid]["title_en"]),
                             (fn + " ファンクション", fn + " function"), iid)
            self.assertIn(fn + "('", self.tree.items[iid]["criterion"], iid)

    def test_case_examples(self):
        new = dict(NEW, **S73_NEW)
        self.assertEqual(sorted(SELECTORS), sorted(i for i in new if i.startswith(C)))
        for iid, (var, l1, l2, value) in SELECTORS.items():
            it = self.tree.items[iid]
            stmt = "case %s of %s: ... %s: ... end_case;" % (var, l1, l2)
            # S74: the Japanese criterion writes the omitted statements as 「〜」 (s74-log-C1)
            self.assertIn(stmt.replace("...", "〜"), it["criterion"], iid)
            self.assertIn(stmt, it["criterion_en"], iid)
            self.assertTrue(label_matches(l2, value) and not label_matches(l1, value), iid)
            # S73: string and char selectors ask one type each, like the others (no "the value is 'q' or "q"");
            # S74: every selector item is a yes/no item (until S74 some with accepted / rejected / other)
            self.assertEqual(new[iid][0], "feature", iid)
            self.assertIn("%s が %s のとき 2 番目の節が実行される" % (var, value), it["criterion"])
            self.assertIn("the second clause runs when %s is %s" % (var, value), it["criterion_en"])
        # an unsigned label or value that an int cannot hold, within uint; a real value with a fraction
        nums = [int(n) for n in re.findall(r"\d+", " ".join(SELECTORS[C + "unsigned_selector"][1:]))]
        self.assertTrue(any(n > 32767 for n in nums) and all(n <= 65535 for n in nums))
        self.assertIn(".", SELECTORS[C + "real_selector"][3])
        # the declared types
        decl = {C + "unsigned_selector": ("（uint）の変数 u", "(uint) variable u"),
                C + "real_selector": ("（real）の変数 x", "real variable x"),
                C + "bit_string_selector": ("（word）の変数 w", "(word) variable w"),
                C + "bool_selector": ("bool の変数 b", "bool variable b"),
                C + "string_selector": ("s: string[10]; を選択式", "with s: string[10]:"),
                C + "char_selector": ("c: char; を選択式", "with c: char:"),
                C + "date_time_selector": ("d: date; を選択式", "with d: date:"),
                # S73: the parts of one type
                C + "wstring_selector": ("ws: wstring[10]; を選択式", "with ws: wstring[10]:"),
                C + "wchar_selector": ("wc: wchar; を選択式", "with wc: wchar:"),
                C + "tod_selector": ("t: tod; を選択式", "with t: tod:"),
                C + "dt_selector": ("x: dt; を選択式", "with x: dt:")}
        for iid, (ja, en) in decl.items():
            self.assertIn(ja, self.tree.items[iid]["criterion"], iid)
            self.assertIn(en, self.tree.items[iid]["criterion_en"], iid)
        self.assertNotIn("wstring", self.tree.items[C + "string_selector"]["criterion"])
        self.assertNotIn("wchar", self.tree.items[C + "char_selector"]["criterion"])

    def test_condition_items_follow_the_if_item(self):
        model = self.tree.items["statements.if.non_bool_condition_rejected"]
        for iid, stmt in ((W + "non_bool_condition_rejected", "while n do ... end_while;"),
                          (R + "non_bool_condition_rejected", "repeat ... until n end_repeat;")):
            it = self.tree.items[iid]
            self.assertEqual((it["kind"], it["basis"], it["restriction"]),
                             (model["kind"], model["basis"], model["restriction"]), iid)
            self.assertIn("int 型の変数 n", model["criterion"])
            self.assertEqual(it["criterion"], "bool でない int 型の変数 n を条件にした %s が拒否される"
                             % stmt.replace("...", "〜"))                  # S74: 「〜」 (s74-log-C1)
            self.assertEqual(it["criterion_en"], "%s with an int variable n (not bool) as the condition is rejected" % stmt)

    def test_return_type_items_follow_the_precedent(self):
        for model in ("stdfunc.lower_upper_bound.lower_bound_return_type", "stdfunc.day_of_week.output_type"):
            m = self.tree.items[model]
            self.assertEqual((m["choices"], m["choice_labels"], m["choice_labels_en"]), RETURN_TYPE, model)
            for fn in ("len", "find"):
                it = self.tree.items["stdfunc.%s.return_type" % fn]
                name = model.split(".")[-1].split("_return")[0] if "bound" in model else "day_of_week"
                self.assertEqual(it["criterion"], m["criterion"].replace(name, fn), fn)
                self.assertEqual(it["criterion_en"], m["criterion_en"].replace(name, fn), fn)

    def test_endianness_examples(self):
        self.assertEqual(sorted(list(SWAP) + list(TRIP)), sorted(i for i in NEW if i.startswith(E)))
        for iid, (decl, a, b) in SWAP.items():
            it = self.tree.items[iid]
            self.assertTrue(decl.endswith(":= " + a), iid)
            self.assertEqual(swapped(a), b, iid)
            self.assertNotEqual(a, b, iid)
            self.assertIn("%s; で、to_big_endian と from_big_endian は little endian の処理系なら %s、big endian なら %s "
                          "を返し、to_little_endian と from_little_endian はその逆を返す" % (decl, b, a), it["criterion"])
            self.assertIn("With %s" % decl, it["criterion_en"])
            self.assertIn("to_big_endian and from_big_endian give %s on a little-endian product, %s on a big-endian "
                          "one; to_little_endian and from_little_endian conversely" % (b, a), it["criterion_en"])
        for iid, (decl, v) in TRIP.items():
            it = self.tree.items[iid]
            self.assertIn("%s; で、little endian なら to_little_endian と from_little_endian、big endian なら to_big_endian "
                          "と from_big_endian が %s をそのまま返し、どちらでも from_big_endian(to_big_endian(%s)) が %s と等しい"
                          % (decl, v, v, v), it["criterion"])
            self.assertIn("%s" % decl, it["criterion_en"])
            self.assertIn("to_little_endian and from_little_endian keep %s on little endian, to_big_endian and "
                          "from_big_endian on big endian; from_big_endian(to_big_endian(%s)) = %s on both" % (v, v, v),
                          it["criterion_en"])
        for iid in list(SWAP) + list(TRIP):                       # the four functions in each item
            for key in ("criterion", "criterion_en"):
                for fn in ("to_big_endian", "to_little_endian", "from_big_endian", "from_little_endian"):
                    self.assertIn(fn, self.tree.items[iid][key], (iid, key, fn))
        self.assertIn("16 ビット以上", self.tree.items[E + "integer_values"]["title"])
        self.assertIn("16 bits or more", self.tree.items[E + "integer_values"]["title_en"])

    def test_new_items_change_no_row_state(self):
        """A product that answered the narrowed items yes keeps them yes; the new items stay unknown; the row of the
        case statement, answered through all its items, stays yes (the new items refer to no row).

        The narrowed items are in two areas (statements and stdfunc): one support file per area, named by the
        first part of the item id."""
        copy = real_copy()
        try:
            case_row = "statements.case.case_statement"
            tree0, _ = load_tree(helpers.REPO)
            row_items = sorted(i for i, it in tree0.items.items() if {"row": case_row} in it["rows"])
            self.assertIn(C + "case", row_items)
            self.assertEqual(sorted(set(row_items) & (set(NEW) | set(S73_NEW))), [])
            areas = {}
            for iid in sorted(set(OLD) | set(row_items)):
                areas.setdefault(iid.split(".")[0], {})[iid] = {"status": "yes", "src": [{"ref": "s1"}]}
            self.assertEqual(sorted(areas), ["statements", "stdfunc"])
            for area, stmts in areas.items():
                demo_product(copy, "demo-cse", area, stmts)
            tree, findings = load_tree(copy)
            self.assertEqual(findings, [])
            states = derive.effective_states(tree)["demo-cse"]["default"]
            for iid in OLD:
                self.assertEqual(states["items"][iid].state, "yes", iid)
            for iid in list(NEW) + list(S73_NEW):
                self.assertEqual(states["items"][iid].state, "unknown", iid)
            self.assertEqual(states["rows"][case_row].state, "yes")
        finally:
            helpers.cleanup(copy)


if __name__ == "__main__":
    unittest.main()
