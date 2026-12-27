"""Item texts in general terms (packet D53).

The texts that readers and contributors see (item titles, criteria, choice labels, area titles; both languages) say
what a test does, what IEC 61131-3 allows or counts as an error, and that a behaviour differs between products. They
do not use the phrasing of the standard itself: "implementer specific", "detection and reaction", "an error by the
standard", "the standard does not say", the Japanese word for the standard, its word for implementer specific, and
the sentence forms that restate a rule of the standard. IEC 61131-3 is named instead of "the standard". "the
standard" followed by a standard function, function block or type name (for example "the standard ton") keeps its
sense of a standard function or block and is allowed.
"""

import glob
import json
import os
import re
import unittest

from tests import helpers

JA_PHRASES = [
    "規格", "実装依存", "検出の有無", "検出時の動作", "定めていない", "定めがない", "と定める", "の定め",
    "明記", "注もある", "文法では誤り", "の項に", "をエラーとし、", "をエラーとする", "とする注",
]
EN_PHRASES = [
    "implementer specific", "implementer-specific", "detection and reaction", "does not say if or how",
    "an error by the standard", "says nothing", "clause says", "detection is not defined", "detection not defined",
    "standard grammar", "forbidden by the standard", "the standard gives", "the standard allows",
    "the standard does not", "the standard says", "the standard makes", "by the standard", "standard precedence",
    "standard names",
]
# a standard function, function block or type name (or those words) after "the standard": allowed
STANDARD_NAMES = (
    r"(?:ton|tof|tp|ctu|ctd|ctud|r_trig|f_trig|sr|rs)(?:_\w+)?"
    r"|abs|sqrt|ln|log|exp|sin|cos|tan|asin|acos|atan2?|add|sub|mul|div|mod|expt|move|shl|shr|rol|ror|and|or|xor|not"
    r"|sel|max|min|limit|mux|gt|ge|eq|le|lt|ne|len|left|right|mid|concat|insert|delete|replace|find|trunc"
    r"|bool|byte|l?word|dword|u?[sdl]?int|l?real|l?time|l?date|l?tod|l?dt|w?string|w?char"
    r"|functions?|function blocks?|function_blocks?|FBs?|data types?|types?")
THE_STANDARD = re.compile(r"\bthe standard\b(?!\s+(?:%s)\b)" % STANDARD_NAMES, re.I)

# item fields: the texts that are shown, and the fields that hold no text for readers (ids, values, flags)
TEXT_FIELDS = ("title", "title_en", "criterion", "criterion_en")
LABEL_FIELDS = ("choice_labels", "choice_labels_en")
OTHER_FIELDS = {"id", "kind", "basis", "page", "section", "group", "rows", "choices", "conforming", "asks", "restriction",
                "limit_range", "renamed_from"}


def hits(text, english):
    """The phrases of the word list found in text."""
    if not english:
        return [p for p in JA_PHRASES if p in text]
    low = text.lower()
    found = [p for p in EN_PHRASES if p.lower() in low]
    return found + ["the standard (as the name of the document)"] * len(THE_STANDARD.findall(text))


def item_texts():
    """(file, id, field, text, english) for every shown text of every item file."""
    for path in sorted(glob.glob(os.path.join(helpers.REPO, "items", "*.json"))):
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
        name = os.path.basename(path)
        for k in ("title", "title_en"):
            yield name, doc.get("area"), k, doc[k], k.endswith("_en")
        for it in doc["items"]:
            for k in TEXT_FIELDS:
                if k in it:
                    yield name, it["id"], k, it[k], k.endswith("_en")
            for k in LABEL_FIELDS:
                for choice, label in (it.get(k) or {}).items():
                    yield name, it["id"], "%s.%s" % (k, choice), label, k.endswith("_en")


class GeneralWordingTest(unittest.TestCase):
    def test_no_phrasing_of_the_standard_in_item_texts(self):
        found = []
        count = 0
        for name, iid, field, text, english in item_texts():
            count += 1
            for h in hits(text, english):
                found.append((name, iid, field, h))
        self.assertGreater(count, 3000)
        self.assertEqual(found, [])

    def test_every_item_field_is_known(self):
        """A new item field is either a shown text (then add it to the scan above) or none."""
        known = set(TEXT_FIELDS) | set(LABEL_FIELDS) | OTHER_FIELDS
        unknown = set()
        for path in sorted(glob.glob(os.path.join(helpers.REPO, "items", "*.json"))):
            with open(path, encoding="utf-8") as f:
                doc = json.load(f)
            self.assertEqual(sorted(doc), ["area", "items", "title", "title_en"], path)
            for it in doc["items"]:
                unknown |= set(it) - known
        self.assertEqual(unknown, set())

    def test_the_word_list_finds_what_it_should(self):
        for p in JA_PHRASES:
            self.assertEqual(hits("x" + p + "y", False), [p], p)
        for p in EN_PHRASES:
            self.assertIn(p, hits("x " + p.upper() + " y", True), p)
        self.assertEqual(hits("Even then writing _. selects the standard ton in the global namespace", True), [])
        self.assertEqual(hits("the standard functions and the standard ctu_int", True), [])
        self.assertTrue(hits("follows the standard here", True))
        self.assertTrue(hits("The standard conversion table", True))
        self.assertTrue(hits("as in the standard.", True))
        # the texts of today: IEC 61131-3 named, the general words
        self.assertEqual(hits("IEC 61131-3 ではエラーだが、検出するか、検出したときどう動くかは製品によって違う。", False), [])
        self.assertEqual(hits("Out of the type's range: an error in IEC 61131-3; whether and how it is detected "
                              "differs between products.", True), [])


if __name__ == "__main__":
    unittest.main()
