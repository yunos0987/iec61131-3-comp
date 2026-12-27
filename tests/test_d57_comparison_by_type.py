"""Comparison and equality asked per data-type category (packet D57).

Three areas ask whether a comparison works on a category of data types: the ordering operators (>, >=, <=, <;
section operators.comparison), the equality operators (= and <>; section operators.equality) and the comparison
functions in name form (gt, ge, eq, le, lt, ne; section stdfunc.comparison and the sections of the six functions).

TABLE holds, for every area and category, the one item that asks it: the item of this area, an item of another
section that already asks the same thing, or None when no item is needed (the reason is in NO_ITEM). The integer
category is asked by the item of each operator or function (one per operator), so its cell maps each operator to
its item. Every other cell holds one item. No item answers two cells, and every item of the three areas is either
in TABLE or in OTHER (items that ask something other than whether a category can be compared).

Each item's text names its own category and no other one (CATEGORY_PATTERNS), the examples of its criterion are
pinned with the result the criterion gives (EXAMPLES) and checked against a small evaluator of IEC 61131-3
comparisons, and the two items on ordering enumerated values assert the compile error (S74: until S74 behaviour
items with the choices declaration_order / rejected / other; s74-log-A, s74-log-B).
"""

import re
import unittest

from tests import helpers
from tests.test_item_marks import demo_product
from tests.test_p7a_page_changes import real_copy
from tools.compat import derive
from tools.compat.validate import load_tree

C = "operators.comparison."
E = "operators.equality."
F = "stdfunc.comparison."
AREA_SECTIONS = {
    "operators.comparison": ["operators.comparison"],
    "operators.equality": ["operators.equality"],
    "stdfunc.comparison": ["stdfunc.comparison", "stdfunc.gt", "stdfunc.ge", "stdfunc.eq", "stdfunc.le", "stdfunc.lt",
                           "stdfunc.ne"],
}

# S73: the integer items were narrowed to signed integers with an item per operator for unsigned integers, and the
# date and time, long date and time and character items (and the real item of the functions) to one type each
TABLE = {
    "operators.comparison": {
        "integer": {">": C + "gt", ">=": C + "ge", "<=": C + "le", "<": C + "lt"},
        "unsigned_integer": {">": C + "gt_unsigned", ">=": C + "ge_unsigned", "<=": C + "le_unsigned",
                             "<": C + "lt_unsigned"},
        "real": C + "real",
        "bool": C + "bool",
        "bit_string": C + "bit_string",
        "bit_string_mixed_width": C + "bit_string_mixed_width",
        "time": C + "duration_time",
        "ltime": C + "duration_ltime",
        "date": C + "date_time",
        "tod": C + "tod",
        "dt": C + "dt",
        "ldate": C + "long_date_time",
        "ltod": C + "ltod",
        "ldt": C + "ldt",
        "string": C + "string",
        "string_unequal_length": C + "string_unequal_length",
        "wstring": C + "wstring",
        "wstring_unequal_length": None,
        "char": C + "char",
        "wchar": C + "wchar",
        "enum_ordering": C + "enum_ordering",
        "structure": None,
        "array": None,
        "reference": None,
        "interface": None,
        "fb_instance": None,
    },
    "operators.equality": {
        "integer": {"=": E + "eq", "<>": E + "ne"},
        "unsigned_integer": {"=": E + "eq_unsigned", "<>": E + "ne_unsigned"},
        "real": E + "real",
        "bool": E + "bool",
        "bit_string": E + "bit_string",
        "bit_string_mixed_width": E + "bit_string_mixed_width",
        "time": E + "duration_time",
        "ltime": E + "duration_ltime",
        "date": E + "date_time",
        "tod": E + "tod",
        "dt": E + "dt",
        "ldate": E + "long_date_time",
        "ltod": E + "ltod",
        "ldt": E + "ldt",
        "string": E + "string",
        "string_unequal_length": None,
        "wstring": E + "wstring",
        "wstring_unequal_length": None,
        "char": E + "char",
        "wchar": E + "wchar",
        "enum": {"=": E + "enum_eq", "<>": E + "enum_ne"},
        "structure": E + "multi_element",
        "array": E + "array",
        "reference": E + "reference_null",            # S73b: moved from types.reference.null_comparison
        "interface": "oop.inheritance_and_interface.interface_equality",
        "fb_instance": E + "fb_instance",
    },
    "stdfunc.comparison": {
        "integer": {"gt": "stdfunc.gt.gt", "ge": "stdfunc.ge.ge", "eq": "stdfunc.eq.eq", "le": "stdfunc.le.le",
                    "lt": "stdfunc.lt.lt", "ne": "stdfunc.ne.ne"},
        "unsigned_integer": {"gt": "stdfunc.gt.gt_unsigned", "ge": "stdfunc.ge.ge_unsigned",
                             "eq": "stdfunc.eq.eq_unsigned", "le": "stdfunc.le.le_unsigned",
                             "lt": "stdfunc.lt.lt_unsigned", "ne": "stdfunc.ne.ne_unsigned"},
        "real": F + "gt_on_real",
        "lreal": F + "gt_on_lreal",
        "bool": F + "gt_on_bool",
        "bit_string": F + "bit_string_order",
        "bit_string_mixed_width": F + "bit_string_mixed_width",
        "time": F + "gt_on_time",
        "ltime": F + "gt_on_ltime",
        "date": F + "lt_on_date",
        "tod": F + "eq_on_tod",
        "dt": F + "gt_on_dt",
        "ldate": F + "gt_on_long_date_time",
        "ltod": F + "gt_on_ltod",
        "ldt": F + "gt_on_ldt",
        "string": F + "gt_on_string",
        "string_unequal_length": F + "string_order",
        "wstring": F + "gt_on_wstring",
        "wstring_unequal_length": None,
        "char": F + "gt_on_char",
        "wchar": F + "gt_on_wchar",
        "enum": {"eq": "stdfunc.enum.eq", "ne": "stdfunc.enum.ne"},
        "enum_ordering": F + "gt_on_enum",
        "structure": None,
        "array": None,
        "reference": None,
        "interface": None,
        "fb_instance": None,
    },
}

NO_ITEM = {
    # the rule for strings of different lengths is one rule for string and wstring; it is asked on string
    "wstring_unequal_length": "same rule as string_unequal_length",
    # = and <> on strings of different lengths give "not equal" unless the longer one ends in characters of code 0
    ("operators.equality", "string_unequal_length"): "no case where products can differ in a normal program",
    # IEC 61131-3 defines no order of multi-element values, references, interfaces or instances, and the
    # comparison functions take elementary types only
    "structure": "no order defined", "array": "no order defined", "reference": "no order defined",
    "interface": "no order defined", "fb_instance": "no order defined",
}

# items of the three areas that ask something else than whether a category can be compared
OTHER = [C + "real_rounding", F + "nan_operand", F + "signed_zero"] + [
    "stdfunc.%s.three_or_more" % f for f in ("gt", "ge", "eq", "le", "lt")]

NEW = [C + "real", C + "bool", C + "wstring", C + "char", C + "bit_string_mixed_width", C + "long_date_time",
       C + "enum_ordering",
       E + "real", E + "bool", E + "bit_string", E + "bit_string_mixed_width", E + "duration_time",
       E + "duration_ltime", E + "date_time", E + "long_date_time", E + "string", E + "wstring", E + "char",
       F + "gt_on_real", F + "gt_on_bool", F + "bit_string_mixed_width", F + "gt_on_string", F + "gt_on_wstring",
       F + "gt_on_char", F + "gt_on_ltime", F + "gt_on_dt", F + "gt_on_long_date_time", F + "gt_on_enum"]
# S73: the items of one type split from the date and time, long date and time, character and real items; they
# refer to no row, like NEW
S73_NEW = [C + "tod", C + "dt", C + "ltod", C + "ldt", C + "wchar",
           E + "tod", E + "dt", E + "ltod", E + "ldt", E + "wchar",
           F + "gt_on_lreal", F + "gt_on_wchar", F + "gt_on_ltod", F + "gt_on_ldt"]
# the behaviour items until S74; since S74 restriction items (implementer_specific) that assert the compile error
BEHAVIOUR = [C + "enum_ordering", F + "gt_on_enum"]
# the lumped items whose criteria now name the integer types only (since S73 the signed ones; UNSIGNED asks the
# unsigned ones and refers to the same rows)
NARROWED = [C + "gt", C + "ge", C + "le", C + "lt", E + "eq", E + "ne", "stdfunc.gt.gt", "stdfunc.ge.ge",
            "stdfunc.eq.eq", "stdfunc.le.le", "stdfunc.lt.lt", "stdfunc.ne.ne"]
UNSIGNED = [i + "_unsigned" for i in NARROWED]
# items of other sections that answer a cell
OTHER_SECTION = {"oop.inheritance_and_interface.interface_equality": ("oop.inheritance_and_interface", "oo"),
                 "stdfunc.enum.eq": ("stdfunc.enum", "stdpou"), "stdfunc.enum.ne": ("stdfunc.enum", "stdpou")}

# (Japanese, English) pattern of each category, matched against title + criterion. A pattern category may serve
# two cells (enum: = / <> and the ordering behaviour); stdfunc splits the date/time category by type because its
# items ask one type each.
_STR = r"(?<![#\w])'[A-Za-z]*'"
_WSTR = r'(?<![#\w])"[A-Za-z]*"'
_BOOL = r"(?<![\w#])(?:true|false) ?(?:<=|<>|<|=|,) ?(?:true|false)\b"
_BITS_SAME = r"\b(byte|word|dword|lword)#16#\w+(?: ?(?:<|<=|>|>=|=|<>) ?|, )\1#"
_BITS_MIXED = r"\b(byte|word|dword|lword)#16#\w+(?: ?(?:<|<=|>|>=|=|<>) ?|, )(?!\1#)(?:byte|word|dword|lword)#"
CATEGORY_PATTERNS = {
    # S73: signed and unsigned integers are separate categories
    "integer": ("符号付き整数型", r"(?i)(?<!un)signed integer values"),
    "unsigned_integer": ("符号なし整数型", r"(?i)unsigned integer values"),
    "real": (r"実数型|\breal#", r"\breal values|\breal#"),
    "lreal": (r"\blreal#", r"\blreal#"),
    "bool": (_BOOL, _BOOL),
    "bit_string": (_BITS_SAME, _BITS_SAME),
    "bit_string_mixed_width": (_BITS_MIXED, _BITS_MIXED),
    "time": (r"(?<![\w#])t#", r"(?<![\w#])t#"),
    "ltime": (r"(?<![\w#])lt#", r"(?<![\w#])lt#"),
    "date_time": (r"(?<![\w#])(?:d|tod|dt)#", r"(?<![\w#])(?:d|tod|dt)#"),
    "date": (r"(?<![\w#])d#", r"(?<![\w#])d#"),
    "tod": (r"(?<![\w#])tod#", r"(?<![\w#])tod#"),
    "dt": (r"(?<![\w#])dt#", r"(?<![\w#])dt#"),
    "long_date_time": (r"(?<![\w#])(?:ld|ltod|ldt)#", r"(?<![\w#])(?:ld|ltod|ldt)#"),
    "ldate": (r"(?<![\w#])ld#", r"(?<![\w#])ld#"),
    "ltod": (r"(?<![\w#])ltod#", r"(?<![\w#])ltod#"),
    "ldt": (r"(?<![\w#])ldt#", r"(?<![\w#])ldt#"),
    "string": (_STR, _STR),
    "wstring": (_WSTR, _WSTR),
    "char": (r"\bchar#", r"\bchar#"),
    "wchar": (r"\bwchar#", r"\bwchar#"),
    "enum": (r"列挙型|Color#", r"enumerated|Color#"),
    "structure": ("構造体", "structur"),
    "array": ("配列", "arrays"),
    "reference": (r"\bnull\b", r"\bnull\b"),
    "interface": ("インタフェース", "interface"),
    "fb_instance": ("FB インスタンス", "function_block instance"),
}
PATTERN_OF = {"string_unequal_length": "string", "wstring_unequal_length": "wstring", "enum_ordering": "enum"}
# a pattern of several types and the patterns of its single types (an item may match both)
TYPE_GROUPS = {"date_time": {"date", "tod", "dt"}, "long_date_time": {"ldate", "ltod", "ldt"}}

T, FALSE = True, False
# the comparisons each criterion shows, with the result it gives; the same text is in both languages
EXAMPLES = {
    C + "gt": [("5 > 5", FALSE), ("6 > 5", T)],
    C + "ge": [("3 >= 5", FALSE), ("5 >= 5", T)],
    C + "le": [("5 <= 5", T), ("6 <= 5", FALSE)],
    C + "lt": [("3 < 5", T), ("5 < 5", FALSE)],
    C + "real": [("1.5 < 2.5", T), ("2.5 <= 1.5", FALSE)],
    C + "bool": [("false < true", T), ("true <= false", FALSE)],
    C + "bit_string": [("word#16#8000 > word#16#0001", T)],
    C + "bit_string_mixed_width": [("byte#16#FF < word#16#0100", T)],
    C + "duration_time": [("t#1s < t#2s", T), ("t#2s <= t#1s", FALSE)],
    C + "duration_ltime": [("lt#1s < lt#2s", T), ("lt#2s <= lt#1s", FALSE)],
    C + "date_time": [("d#2020-01-01 < d#2020-01-02", T)],
    C + "tod": [("tod#10:00:00 < tod#11:00:00", T)],
    C + "dt": [("dt#2020-01-01-00:00:00 < dt#2020-01-01-00:00:01", T)],
    C + "long_date_time": [("ld#2020-01-01 < ld#2020-01-02", T)],
    C + "ltod": [("ltod#10:00:00 < ltod#11:00:00", T)],
    C + "ldt": [("ldt#2020-01-01-00:00:00 < ldt#2020-01-01-00:00:01", T)],
    C + "string": [("'pqr' < 'pqs'", T)],
    C + "string_unequal_length": [("'pqr' < 'pqrs'", T), ("'Y' > 'XY'", T), ("'XY' > 'XAB'", T)],
    C + "wstring": [('"pqr" < "pqs"', T)],
    C + "char": [("char#'a' < char#'b'", T)],
    C + "wchar": [('wchar#"a" < wchar#"b"', T)],
    C + "gt_unsigned": [("uint#5 > uint#5", FALSE), ("uint#6 > uint#5", T)],
    C + "ge_unsigned": [("uint#3 >= uint#5", FALSE), ("uint#5 >= uint#5", T)],
    C + "le_unsigned": [("uint#5 <= uint#5", T), ("uint#6 <= uint#5", FALSE)],
    C + "lt_unsigned": [("uint#3 < uint#5", T), ("uint#5 < uint#5", FALSE)],
    E + "eq_unsigned": [("uint#5 = uint#5", T), ("uint#5 = uint#6", FALSE)],
    E + "ne_unsigned": [("uint#5 <> uint#6", T), ("uint#5 <> uint#5", FALSE)],
    "stdfunc.gt.gt_unsigned": [("gt(uint#5, uint#3)", T), ("gt(uint#3, uint#3)", FALSE)],
    "stdfunc.ge.ge_unsigned": [("ge(uint#3, uint#3)", T), ("ge(uint#2, uint#3)", FALSE)],
    "stdfunc.eq.eq_unsigned": [("eq(uint#3, uint#3)", T), ("eq(uint#3, uint#4)", FALSE)],
    "stdfunc.le.le_unsigned": [("le(uint#3, uint#3)", T), ("le(uint#4, uint#3)", FALSE)],
    "stdfunc.lt.lt_unsigned": [("lt(uint#2, uint#3)", T), ("lt(uint#3, uint#3)", FALSE)],
    "stdfunc.ne.ne_unsigned": [("ne(uint#3, uint#4)", T), ("ne(uint#3, uint#3)", FALSE)],
    C + "enum_ordering": [("Color#eRed < Color#eBlue", T)],
    E + "eq": [("5 = 5", T), ("5 = 6", FALSE)],
    E + "ne": [("5 <> 6", T), ("5 <> 5", FALSE)],
    E + "real": [("1.5 = 1.5", T), ("1.5 <> 2.5", T)],
    E + "bool": [("true = true", T), ("true <> false", T)],
    E + "bit_string": [("word#16#00FF = word#16#00FF", T), ("word#16#00FF <> word#16#0F0F", T)],
    E + "bit_string_mixed_width": [("byte#16#FF = word#16#00FF", T), ("byte#16#FF <> word#16#01FF", T)],
    E + "duration_time": [("t#1s = t#1000ms", T), ("t#1s <> t#2s", T)],
    E + "duration_ltime": [("lt#1s = lt#1000ms", T), ("lt#1s <> lt#2s", T)],
    E + "date_time": [("d#2020-01-01 = d#2020-01-01", T)],
    E + "tod": [("tod#10:00:00 = tod#10:00:00", T)],
    E + "dt": [("dt#2020-01-01-00:00:00 <> dt#2020-01-01-00:00:01", T)],
    E + "long_date_time": [("ld#2020-01-01 = ld#2020-01-01", T)],
    E + "ltod": [("ltod#10:00:00 = ltod#10:00:00", T)],
    E + "ldt": [("ldt#2020-01-01-00:00:00 <> ldt#2020-01-01-00:00:01", T)],
    E + "string": [("'pqr' = 'pqr'", T), ("'pqr' <> 'pqs'", T)],
    E + "wstring": [('"pqr" = "pqr"', T), ('"pqr" <> "pqs"', T)],
    E + "char": [("char#'a' = char#'a'", T)],
    E + "wchar": [('wchar#"a" <> wchar#"b"', T)],
    E + "enum_eq": [("Color#eRed = Color#eGreen", FALSE)],
    E + "enum_ne": [("Color#eRed <> Color#eGreen", T)],
    "stdfunc.gt.gt": [("gt(5, 3)", T), ("gt(3, 3)", FALSE)],
    "stdfunc.ge.ge": [("ge(3, 3)", T), ("ge(2, 3)", FALSE)],
    "stdfunc.eq.eq": [("eq(3, 3)", T), ("eq(3, 4)", FALSE)],
    "stdfunc.le.le": [("le(3, 3)", T), ("le(4, 3)", FALSE)],
    "stdfunc.lt.lt": [("lt(2, 3)", T), ("lt(3, 3)", FALSE)],
    "stdfunc.ne.ne": [("ne(3, 4)", T), ("ne(3, 3)", FALSE)],
    F + "gt_on_real": [("gt(real#2.5, real#1.5)", T)],
    F + "gt_on_lreal": [("gt(lreal#2.5, lreal#1.5)", T)],
    F + "gt_on_bool": [("gt(true, false)", T), ("gt(false, true)", FALSE)],
    F + "bit_string_order": [("gt(byte#16#80, byte#16#7F)", T)],
    F + "bit_string_mixed_width": [("gt(word#16#0100, byte#16#FF)", T)],
    F + "gt_on_time": [("gt(t#2s, t#1s)", T)],
    F + "gt_on_ltime": [("gt(lt#2s, lt#1s)", T)],
    F + "lt_on_date": [("lt(d#2020-01-01, d#2021-01-01)", T)],
    F + "eq_on_tod": [("eq(tod#12:00:00, tod#12:00:00)", T)],
    F + "gt_on_dt": [("gt(dt#2020-01-01-00:00:01, dt#2020-01-01-00:00:00)", T)],
    F + "gt_on_long_date_time": [("gt(ld#2021-01-01, ld#2020-01-01)", T)],
    F + "gt_on_ltod": [("gt(ltod#11:00:00, ltod#10:00:00)", T)],
    F + "gt_on_ldt": [("gt(ldt#2020-01-01-00:00:01, ldt#2020-01-01-00:00:00)", T)],
    F + "gt_on_string": [("gt('pqs', 'pqr')", T)],
    F + "string_order": [("gt('B', 'AB')", T), ("gt('AB', 'AAA')", T)],
    F + "gt_on_wstring": [('gt("pqs", "pqr")', T)],
    F + "gt_on_char": [("gt(char#'b', char#'a')", T)],
    F + "gt_on_wchar": [('gt(wchar#"b", wchar#"a")', T)],
    F + "gt_on_enum": [("gt(Color#eBlue, Color#eRed)", T)],
}

# --- a small evaluator of the comparisons above (IEC 61131-3 rules: bit strings as unsigned integers with the
# shorter one padded with leading zeros, strings padded on the right with characters of code 0 and compared from
# the left by character code, enumerated values in declaration order for the behaviour items' expected value)
ENUM = ["eRed", "eGreen", "eBlue"]
_UNITS = {"d": 86400000, "h": 3600000, "m": 60000, "s": 1000, "ms": 1}


def value(tok):
    m = re.fullmatch(r"(?:l?real#)?(-?\d+\.\d+)", tok)
    if m:
        return ("num", float(m.group(1)))
    if re.fullmatch(r"-?\d+", tok):
        return ("num", int(tok))
    m = re.fullmatch(r"u?[sdl]?int#(\d+)", tok)
    if m:
        return ("num", int(m.group(1)))
    if tok in ("true", "false"):
        return ("num", int(tok == "true"))
    m = re.fullmatch(r"(?:byte|word|dword|lword)#16#([0-9A-Fa-f]+)", tok)
    if m:
        return ("num", int(m.group(1), 16))
    m = re.fullmatch(r"l?t#((?:\d+(?:ms|d|h|m|s))+)", tok)
    if m:
        return ("dur", sum(int(n) * _UNITS[u] for n, u in re.findall(r"(\d+)(ms|d|h|m|s)", m.group(1))))
    for kind, prefix in (("date", r"l?d"), ("tod", r"l?tod"), ("dt", r"l?dt")):
        m = re.fullmatch(prefix + r"#([\d:-]+)", tok)
        if m:
            return (kind, m.group(1))
    m = re.fullmatch(r"(?:w?char#)?(['\"])([A-Za-z]*)\1", tok)
    if m:
        return ("str", m.group(2))
    m = re.fullmatch(r"Color#(\w+)", tok)
    if m:
        return ("enum", ENUM.index(m.group(1)))
    raise ValueError(tok)


def compare(op, a, b):
    (ka, va), (kb, vb) = value(a), value(b)
    assert ka == kb, (a, b)
    if ka == "str":
        n = max(len(va), len(vb))
        va, vb = va.ljust(n, "\0"), vb.ljust(n, "\0")
    return {">": va > vb, ">=": va >= vb, "<=": va <= vb, "<": va < vb, "=": va == vb, "<>": va != vb}[op]


FUNC = {"gt": ">", "ge": ">=", "eq": "=", "le": "<=", "lt": "<", "ne": "<>"}


def evaluate(expr):
    m = re.fullmatch(r"(gt|ge|eq|le|lt|ne)\((.+), (.+)\)", expr)
    if m:
        return compare(FUNC[m.group(1)], m.group(2), m.group(3))
    a, op, b = re.fullmatch(r"(\S+) (<=|>=|<>|<|>|=) (\S+)", expr).groups()
    return compare(op, a, b)


def cells(area):
    for cat, cell in TABLE[area].items():
        if isinstance(cell, dict):
            for op, iid in cell.items():
                yield cat, op, iid
        else:
            yield cat, None, cell


def text(it, lang):
    sfx = "" if lang == "ja" else "_en"
    return it["title" + sfx] + " " + it.get("criterion" + sfx, "")


def result_after(s, expr):
    i = s.index(expr) + len(expr)
    return re.search(r"\b(true|false)\b", s[i:]).group(1) == "true"


class ComparisonByTypeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tree, findings = load_tree(helpers.REPO)
        assert findings == [], findings

    def test_every_item_of_the_areas_is_in_one_cell(self):
        listed = [iid for area in TABLE for _c, _o, iid in cells(area) if iid] + OTHER
        self.assertEqual(len(listed), len(set(listed)), "an item answers two cells")
        for iid in listed:
            self.assertIn(iid, self.tree.items, iid)
        for area, sections in AREA_SECTIONS.items():
            in_area = [i for i, it in self.tree.items.items() if it["section"] in sections]
            self.assertEqual(sorted(set(in_area) - set(listed)), [], area)
        # the comparison function ne has no three_or_more item: ne takes two inputs
        self.assertNotIn("stdfunc.ne.three_or_more", self.tree.items)

    def test_cells_without_item(self):
        for area in TABLE:
            for cat, op, iid in cells(area):
                if iid is None:
                    self.assertTrue(cat in NO_ITEM or (area, cat) in NO_ITEM, (area, cat))
        for area in TABLE:
            for cat in TABLE[area]:
                self.assertIn(PATTERN_OF.get(cat, cat), CATEGORY_PATTERNS, (area, cat))

    def test_items_of_other_sections(self):
        for iid, (section, page) in OTHER_SECTION.items():
            it = self.tree.items[iid]
            self.assertEqual((it["kind"], it["basis"], it["section"], it["page"]),
                             ("feature", "standard", section, page), iid)

    def test_new_items(self):
        self.assertEqual(len(NEW), 28)
        self.assertEqual(len(S73_NEW), 14)
        for iid in NEW + S73_NEW:
            it = self.tree.items[iid]
            area = next(a for a in TABLE if iid in [i for _c, _o, i in cells(a)])
            section = "stdfunc.comparison" if area == "stdfunc.comparison" else area
            page = "stdpou" if area == "stdfunc.comparison" else "index"
            kind = ("feature", "implementer_specific") if iid in BEHAVIOUR else ("feature", "standard")
            self.assertEqual((it["kind"], it["basis"], it["section"], it["page"], it["group"], it["rows"]),
                             kind + (section, page, None, []), iid)
            self.assertNotIn("conforming", it, iid)
            self.assertEqual(it.get("restriction", False), iid in BEHAVIOUR, iid)
            self.assertFalse(self.tree.history.is_old("item", iid), iid)
            for key in ("criterion", "criterion_en"):
                self.assertLessEqual(len(it[key]), 200, (iid, key))
            self.assertNotIn("choices", it, iid)

    def test_each_item_names_its_category_and_no_other(self):
        for area in TABLE:
            for cat, _op, iid in cells(area):
                if iid is None:
                    continue
                it = self.tree.items[iid]
                own = PATTERN_OF.get(cat, cat)
                for lang, k in (("ja", 0), ("en", 1)):
                    s = text(it, lang)
                    self.assertRegex(s, CATEGORY_PATTERNS[own][k], (area, cat, iid, lang))
                    for other, pats in CATEGORY_PATTERNS.items():
                        if other == own or other in TYPE_GROUPS.get(own, ()) or own in TYPE_GROUPS.get(other, ()):
                            continue
                        self.assertNotRegex(s, pats[k], (area, cat, iid, lang, other))

    def test_narrowed_items_name_the_integer_types(self):
        # S73: signed integers in the narrowed items, unsigned integers in the item after each, with the same rows
        for iid, ja, en in [(i, "符号付き整数型", "signed integer values") for i in NARROWED] + [
                (i, "符号なし整数型", "unsigned integer values") for i in UNSIGNED]:
            it = self.tree.items[iid]
            self.assertIn(ja, it["criterion"], iid)
            self.assertIn(en, it["criterion_en"].replace("Signed", "signed").replace("Unsigned", "unsigned"), iid)
            self.assertEqual(it["kind"], "feature", iid)
        for signed, unsigned in zip(NARROWED, UNSIGNED):
            self.assertNotIn("符号なし", self.tree.items[signed]["criterion"], signed)
            self.assertEqual(self.tree.items[unsigned]["rows"], self.tree.items[signed]["rows"], unsigned)
            self.assertEqual(self.tree.item_order.index(unsigned), self.tree.item_order.index(signed) + 1, unsigned)

    def test_examples_and_their_results(self):
        listed = [iid for area in TABLE for _c, _o, iid in cells(area) if iid]
        for iid, examples in EXAMPLES.items():
            self.assertIn(iid, listed, iid)
            it = self.tree.items[iid]
            for expr, res in examples:
                self.assertEqual(evaluate(expr), res, (iid, expr))     # the pinned result is right
                for key in ("criterion", "criterion_en"):
                    self.assertIn(expr, it[key], (iid, key, expr))
                    if iid in BEHAVIOUR:            # S74: these assert the compile error and name no result
                        continue
                    self.assertEqual(result_after(it[key], expr), res, (iid, key, expr))
        # string cells compare strings of one length, the unequal-length cells strings of different lengths
        for iid, unequal in ((C + "string", False), (C + "wstring", False), (E + "string", False),
                             (E + "wstring", False), (F + "gt_on_string", False), (F + "gt_on_wstring", False),
                             (C + "string_unequal_length", True), (F + "string_order", True)):
            for expr, _res in EXAMPLES[iid]:
                a, b = re.findall(r"['\"]([A-Za-z]*)['\"]", expr)
                self.assertEqual(len(a) != len(b), unequal, (iid, expr))

    def test_ordering_items_assert_the_compile_error(self):
        # S74: until S74 the choices declaration_order / rejected / other; now restriction items (s74-log-A,
        # s74-log-B)
        for iid in BEHAVIOUR:
            it = self.tree.items[iid]
            for key in ("choices", "choice_labels", "choice_labels_en"):
                self.assertNotIn(key, it, (iid, key))
            self.assertIs(it.get("restriction"), True, iid)
            (expr, res), = EXAMPLES[iid]
            self.assertTrue(res, iid)                  # declaration order would give true
            self.assertIn("%s と書くとコンパイルでエラーになる" % expr, it["criterion"], iid)
            self.assertRegex(it["criterion_en"], r"%s (with the enumerated type Color \(eRed, eGreen, eBlue\) )?is a "
                                                 r"compile error" % re.escape(expr), iid)

    def test_new_items_change_no_row_state(self):
        """A product that answered the operator items yes keeps their rows yes; the new items stay unknown."""
        copy = real_copy()
        try:
            ops = [C + "gt", C + "ge", C + "le", C + "lt", E + "eq", E + "ne"]
            ops += [i + "_unsigned" for i in ops]           # S73: the unsigned items refer to the same rows
            demo_product(copy, "demo-compare", "operators",
                         {iid: {"status": "yes", "src": [{"ref": "s1"}]} for iid in ops})
            tree, findings = load_tree(copy)
            self.assertEqual(findings, [])
            states = derive.effective_states(tree)["demo-compare"]["default"]
            for row in ("operators.comparison.operator_ordering", "operators.equality.operator_equality",
                        "operators.equality.operator_inequality", "stdfunc.gt.comparison_greater",
                        "stdfunc.eq.comparison_equal", "stdfunc.ne.comparison_not_equal"):
                self.assertEqual(states["rows"][row].state, "yes", row)
            for iid in NEW + S73_NEW:
                self.assertEqual(states["items"][iid].state, "unknown", iid)
        finally:
            helpers.cleanup(copy)


if __name__ == "__main__":
    unittest.main()
