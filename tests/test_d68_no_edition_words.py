"""No edition words in the item texts (packet D68).

Owner rule of 2026-12-12: where editions 3 and 4 of IEC 61131-3 differ, the data follows edition 4 and the item
texts carry no edition words; a feature removed from IEC 61131-3 keeps that explanation without an edition number.

- no shown text of an item (title, title_en, criterion, criterion_en, choice labels in both languages) and no area
  title matches the edition pattern below (the same texts as item_texts() of tests/test_d53_general_wording.py);
- the octal literal item says that the form was removed, without an edition number;
- each item rewritten by D68 has the expected criterion in both languages;
- variables.var_in_out.reference_rejected keeps its id, kind, basis and restriction (only the edition remark went).
"""

import re
import unittest

from tests import helpers
from tests.test_d53_general_wording import item_texts
from tools.compat.validate import load_tree

EDITION = re.compile(r"3rd|4th|第 ?[34] ?版|第[３４]版|[Ee]dition|Ed\.")

# id -> (criterion, criterion_en) after D68
EXPECTED = {
    "namespace.name_resolution.using_nested_qualified": (
        "using A のあと、A の中の名前空間 B の要素 x を B.x と書いて使える",
        "After using A, an element x of a namespace B inside A can be used as B.x"),
    # S73: class_missing_rejected was split (split-item); the part on the missing method kept the D68 remark.
    # S74: that part and extends_unimplemented_rejected were split again (split-item) into a concrete and an abstract
    # class, so the remark on the abstract class is an item of its own (s74-log-C1)
    "oop.inheritance_and_interface.implements_one.concrete_class_missing_rejected": (
        "class C implements I（C に abstract は付けない）で、I のメソッドを C で宣言しないとエラーになる",
        "With class C implements I (C not abstract), not declaring a method of I in C is an error"),
    "oop.inheritance_and_interface.implements_one.abstract_class_missing_rejected": (
        "abstract を付けたクラス C が implements I のとき、I のメソッドを C で宣言しないとエラーになる",
        "With an abstract class C that implements I, not declaring a method of I in C is an error"),
    "oop.interface_inheritance.concrete_unimplemented_rejected": (
        "interface J extends I のとき、J を実装するクラス（abstract は付けない）が I のメソッドを宣言しないとエラーになる",
        "With interface J extends I, a class (not abstract) implementing J that does not declare a method of I is "
        "an error"),
    "oop.interface_inheritance.abstract_unimplemented_rejected": (
        "interface J extends I のとき、J を実装する abstract のクラスが I のメソッドを宣言しないとエラーになる",
        "With interface J extends I, an abstract class implementing J that does not declare a method of I is an "
        "error"),
    # S74: a yes/no item that asserts the error (until S74 a behaviour item asking what mod(a, b) does)
    "stdfunc.arithmetic.non_extensible.mod_by_zero": (
        "int の FB の入力 a、b に呼び出し側が 5 と 0 を渡し、mod(a, b) を実行するとエラー（実行の停止、eno が false、"
        "エラーのフラグなど）になる",
        "With 5 and 0 given by the caller to the int FB inputs a and b, mod(a, b) is an error (execution stops, "
        "eno is false, an error flag, and the like)"),
    "stdfunc.endian.wstring_values": (
        "ws: wstring[1] := \"$1122\"; で、to_big_endian と from_big_endian は little endian の処理系なら \"$2211\"、"
        "big endian なら \"$1122\" を返し、to_little_endian と from_little_endian はその逆を返す",
        "With ws: wstring[1] := \"$1122\", to_big_endian and from_big_endian give \"$2211\" on a little-endian "
        "product, \"$1122\" on a big-endian one; to_little_endian and from_little_endian conversely"),
    "stdfunc.endian.uchar_values": (
        "c: uchar := uchar#'A'; で、little endian なら to_little_endian と from_little_endian、big endian なら "
        "to_big_endian と from_big_endian が c をそのまま返し、どちらでも from_big_endian(to_big_endian(c)) が c と等しい",
        "c: uchar := uchar#'A': to_little_endian and from_little_endian keep c on little endian, to_big_endian and "
        "from_big_endian on big endian; from_big_endian(to_big_endian(c)) = c on both"),
    "stdfunc.endian.date_time_values": (
        "日付型の d: date := d#2020-01-01; で、little endian なら to_little_endian と from_little_endian、big endian "
        "なら to_big_endian と from_big_endian が d をそのまま返し、どちらでも from_big_endian(to_big_endian(d)) が d と"
        "等しい",
        "d: date := d#2020-01-01: to_little_endian and from_little_endian keep d on little endian, to_big_endian "
        "and from_big_endian on big endian; from_big_endian(to_big_endian(d)) = d on both"),
    # S74: yes/no items (until S74 the values latin1 / bmp and other)
    "types.character.char_characters": (
        "char が持てる文字（マニュアル）が、IEC 61131-3 のとおりコードポイント 0〜255（Latin-1）である",
        "A char holds the code points 0 to 255 (Latin-1), as in IEC 61131-3 (manual)"),
    "types.character.wchar_characters": (
        "wchar が持てる文字（マニュアル）が、IEC 61131-3 のとおりコードポイント 0〜65535（基本多言語面）である",
        "A wchar holds the code points 0 to 65535 (the BMP), as in IEC 61131-3 (manual)"),
    "types.integer.literal_octal": (
        "8#246 が 166 になる（IEC 61131-3 から削除された形）",
        "8#246 is read as 166 (a form removed from IEC 61131-3)"),
    "types.reference.ref_of_temp_error": (
        "FB の var の参照型の変数 r に、その FB の var_temp の変数 t を r := ref(t); で入れるとエラーになる",
        "Setting a reference r in the var of an FB to a var_temp variable t of that FB with r := ref(t); is an "
        "error"),
    "variables.var_in_out.reference_rejected": (
        "var_in_out に参照型（ref_to の型）の変数を宣言すると拒否される",
        "Declaring a var_in_out of a reference type (a ref_to type) is rejected"),
}
for _t in ("tp", "ton", "tof"):
    EXPECTED["stdfb.timer.variants.plain_%s_time" % _t] = (
        "型名の付かない %s に pt := t#5s を渡せ、et が time 型になる（time と ltime のオーバーロードでもよい）" % _t,
        "Plain %s takes pt := t#5s and gives et of type time (an overloading on time and ltime also counts)" % _t)


class NoEditionWordsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tree, cls.findings = load_tree(helpers.REPO)

    def test_tree_loads_without_findings(self):
        self.assertEqual(self.findings, [])

    def test_the_pattern_finds_edition_words(self):
        for text in ("（第 3 版の制限）", "第4版", "第３版", "(4th edition)", "the 3rd", "Edition 4", "Ed. 3"):
            self.assertRegex(text, EDITION, text)
        for text in ("8#246 が 166 になる（IEC 61131-3 から削除された形）", "an error in IEC 61131-3", "Endianness",
                     "the editor"):
            self.assertNotRegex(text, EDITION, text)

    def test_no_edition_word_in_item_texts(self):
        found, count = [], 0
        for name, iid, field, text, _english in item_texts():
            count += 1
            if EDITION.search(text):
                found.append((name, iid, field))
        self.assertGreater(count, 1000)
        self.assertEqual(found, [])

    def test_rewritten_items(self):
        self.assertEqual(len(EXPECTED), 17)                 # 15 until S74 split two of them into two parts each
        for iid, (ja, en) in EXPECTED.items():
            it = self.tree.items[iid]
            self.assertEqual(it["criterion"], ja, iid)
            self.assertEqual(it["criterion_en"], en, iid)

    def test_octal_says_removed_without_an_edition_number(self):
        it = self.tree.items["types.integer.literal_octal"]
        self.assertIn("削除された形", it["criterion"])
        self.assertIn("a form removed from", it["criterion_en"])
        for key in ("criterion", "criterion_en"):
            self.assertNotRegex(it[key], r"第|版|[34](?:rd|th)\b|(?i:edition)", key)

    def test_reference_rejected_keeps_the_restriction(self):
        it = self.tree.items["variables.var_in_out.reference_rejected"]
        self.assertEqual((it["kind"], it["basis"], it.get("restriction")), ("feature", "standard", True))
        self.assertFalse(self.tree.history.is_old("item", "variables.var_in_out.reference_rejected"))


if __name__ == "__main__":
    unittest.main()
