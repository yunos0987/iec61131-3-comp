"""S76 (owner, 2026-12-22): the range of characters a product accepts in comments and in string literals.

- The two feature items of the character set now ask for non-ASCII characters of the basic multilingual plane
  (such as Japanese) only; whether characters outside it are accepted is asked by two behaviour items with the
  choices iso10646_all, bmp_only, some_languages, ascii_only and other.
- The comment item has basis standard (the standard's character set is ISO/IEC 10646); the string literal item has
  basis implementer_specific, as the article says the range of characters of the string types is implementer
  specific. Neither has a conforming list (no behaviour item has one).
- Answers: GX Works3 bmp_only for both (manual: characters of the basic multilingual plane); Jiecc iso10646_all for
  both (tested with é, 温 and a character outside the basic multilingual plane).
"""

import unittest

from tests import helpers
from tools.compat.validate import load_tree

CHOICES = ["iso10646_all", "bmp_only", "some_languages", "ascii_only", "other"]
NEW = {"common.character_set.comment_range": "standard",
       "common.character_set.string_literal_range": "implementer_specific"}
ANSWERS = {("gxworks3", "bmp_only"), ("jiecc", "iso10646_all")}


class CharacterRangeTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.tree, findings = load_tree(helpers.REPO)
        assert not findings, findings

    def test_new_behaviour_items(self):
        order = list(self.tree.items)
        for iid, basis in NEW.items():
            it = self.tree.items[iid]
            self.assertEqual(it["kind"], "behavior")
            self.assertEqual(it["basis"], basis)
            self.assertEqual(it["choices"], CHOICES)
            self.assertEqual(set(it["choice_labels"]), set(CHOICES) - {"other"})
            self.assertEqual(set(it["choice_labels_en"]), set(CHOICES) - {"other"})
            self.assertNotIn("conforming", it)
            self.assertEqual((it["page"], it["section"], it["rows"]), ("index", "common.character_set", []))
        # right after the two feature items of the section
        i = order.index("common.character_set.iso10646_string_literal")
        self.assertEqual(order[i + 1:i + 3], list(NEW))

    def test_feature_items_ask_for_the_basic_multilingual_plane(self):
        for iid in ("common.character_set.iso10646", "common.character_set.iso10646_string_literal"):
            it = self.tree.items[iid]
            self.assertIn("基本多言語面", it["criterion"])
            self.assertIn("basic multilingual plane", it["criterion_en"])

    def test_answers(self):
        for iid in NEW:
            got = set()
            for product, by_item in self.tree.statements.items():
                if iid in by_item:
                    got.add((product, by_item[iid]["statement"]["value"]))
            named = {product for product, _ in ANSWERS}         # other products may answer too
            self.assertEqual({x for x in got if x[0] in named}, ANSWERS, iid)


if __name__ == "__main__":
    unittest.main()
