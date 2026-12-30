"""A choice in the words that the site shows for it (owner, 2026-12-29: the first submission from the site said
"上限なし" and chose the status yes on a behaviour item, and could not be taken).

- the support form and the lines take the label of a choice, in Japanese or English, instead of its name;
- a status chosen for a behaviour item is not used;
- any other text is refused with value-not-in-choices, not with a code about its characters;
- the labels of the repository's items are clear: no text stands for two choices.
"""

import os
import re
import unittest

from tests import helpers
from tests.test_d30_contributor_effort import ALPHA
from tests.test_s80_interface import InterfaceTestBase
from tools.compat import forms
from tools.compat import lines as L

LABELS = {"choice_labels": {"fixed_limit": "上限の数がある", "no_fixed_limit": "上限なし（メモリしだい）"},
          "choice_labels_en": {"fixed_limit": "fixed upper limit", "no_fixed_limit": "no fixed limit (memory only)"}}


def repository_items():
    folder = os.path.join(helpers.REPO, "items")
    return [it for n in sorted(os.listdir(folder)) for it in helpers.load(os.path.join(folder, n))["items"]]


def form_text(form, field, option):
    """The text of an option as the form shows it."""
    return [f for f in form["fields"] if f["id"] == field][0]["option_texts"][option]


class RepositoryLabelsTest(unittest.TestCase):
    def test_every_label_stands_for_its_choice(self):
        seen = 0
        for it in repository_items():
            for fld in ("choice_labels", "choice_labels_en"):
                for choice, label in (it.get(fld) or {}).items():
                    short = re.sub(r" ?[（(][^（）()]*[）)]$", "", label)
                    for text in (label, short, "  " + label.upper()):
                        self.assertEqual(L.choice_in_words(it, text), (choice, None), (it["id"], text))
                    self.assertLessEqual(len(label.split()), L.LABEL_WORDS_MAX, it["id"])
                    # a label that is the name of a choice is the name of that choice
                    if label.lower() in it["choices"]:
                        self.assertEqual(label.lower(), choice, it["id"])
                    seen += 1
            if "other" in it.get("choices", []):
                self.assertEqual({L.choice_in_words(it, t) for t in ("その他", "Other")}, {("other", None)})
        self.assertGreater(seen, 200)

    def test_the_first_submission(self):
        it = [x for x in repository_items() if x["id"] == "common.identifier.max_length"][0]
        self.assertEqual(L.choice_in_words(it, "上限なし"), ("no_fixed_limit", None))
        self.assertEqual(forms._entry_from({"status": "yes", "value": "上限なし"}, it), {"value": "no_fixed_limit"})

    def test_the_second_submission(self):
        """The same answer as the browser sent it with the status left unanswered (2026-12-30), on the repository."""
        defs = forms.definitions(forms.product_ids(helpers.REPO), forms.page_ids(helpers.REPO))
        form = [f for f in defs if f["name"] == "support"][0]
        answers = {"product": "jiecc", "item": "common.identifier.max_length", "status": "None", "value": "上限なし",
                   "source_type": form_text(form, "source_type", "experience")}
        parts = []
        for f in form["fields"]:
            text = "- [x] " + forms.CONSENT_OPTION if f["id"] == "consent" else answers.get(f["id"], "_No response_")
            parts.append("### %s\n\n%s" % (f["label"], text))
        got, values = forms.parse_body("\n\n".join(parts), defs)
        self.assertEqual((got["name"], values["status"], values["source_type"]), ("support", "", "experience"))
        it = [x for x in repository_items() if x["id"] == values["item"]][0]
        self.assertEqual(forms._entry_from(values, it), {"value": "no_fixed_limit"})


class WordsTestBase(InterfaceTestBase):
    def setUp(self):
        super().setUp()
        path = os.path.join(self.tree, "items", "alpha.json")
        doc = helpers.load(path)
        for it in doc["items"]:
            if "fixed_limit" in (it.get("choices") or []):
                for fld, labels in LABELS.items():
                    it[fld] = {c: t for c, t in labels.items() if c in it["choices"]}
        self.choices = {it["id"]: it.get("choices") for it in doc["items"]}
        helpers.save(path, doc)
        from tools.compat.validate import load_tree
        self.base, found = load_tree(self.tree)
        self.assertEqual([f for f in found], [])

    def value(self, text, item="alpha.lit.max_len", **more):
        st = self.form(item=item, value=text, **more)["statements"][item]
        self.assertNotIn("status", st)
        return st.get("value"), st.get("limit")

    def refused(self, text, item="alpha.lit.max_len"):
        with self.assertRaises(forms.FormError) as c:
            self.form(item=item, value=text)
        return c.exception.reasons


class FormTest(WordsTestBase):
    def test_the_words_of_the_site(self):
        for text, want in (("上限の数がある", None), ("Fixed upper limit", None), ("FIXED_LIMIT", None),
                           ("上限の数がある（数の記入なし）", None), ("fixed upper limit (no number given)", None),
                           ("上限 256", 256), ("上限256", 256), ("上限　２５６", 256), ("limit 256", 256),
                           ("上限の数がある（256）", 256), ("fixed upper limit (256)", 256), ("fixed_limit=256", 256)):
            self.assertEqual(self.value(text), ("fixed_limit", want), text)

    def test_a_status_is_not_used(self):
        for status in forms.STATUSES:
            self.assertEqual(self.value("上限の数がある", status=status), ("fixed_limit", None))
        # a status alone is no answer: the entry is empty, and the validator says so
        helpers.save(self.path, self.form(item="alpha.lit.max_len", status="yes"))
        self.assertEqual([c for c, _p in self.codes()], ["behavior-statement-empty"])
        # a feature item keeps it
        self.assertEqual(self.form(item="alpha.lit.one", status="yes")["statements"]["alpha.lit.one"]["status"], "yes")

    def test_other_text_is_refused_by_name(self):
        for text in ("無制限", "255", "上限", "上限 0", "上限の数がある（0）", "上限の数がある（多い）", "yes",
                     "上限 256 3", "上限 1 000", "上限 1,000", "上限 １ 2", "上限の数がある（1 000）"):
            self.assertEqual(self.refused(text), [("value-not-in-choices", "value")], text)
        self.assertEqual(self.refused("上限 256", "alpha.lit.range"), [("limit-on-range-item", "value")])
        # an item without the choice fixed_limit knows no limit
        self.assertEqual(self.refused("上限 256", "alpha.lit.overflow"), [("value-not-in-choices", "value")])

    def test_an_item_without_choices_takes_any_value(self):
        self.assertEqual(self.value("limit 256", "alpha.lit.free"), ("limit 256", None))


class LinesTest(WordsTestBase):
    def one(self, line, key="alpha.lit.max_len"):
        changes, _t, left, _f, _s = self.run_lines(line)
        if left:
            return left
        st = changes[ALPHA]["statements"][key]
        return st["value"], st.get("limit"), st["src"][0].get("loc")

    def test_with_spaces_and_with_tabs(self):
        for sep in (" ", "\t"):
            for text, want in (("上限の数がある", None), ("fixed upper limit", None), ("上限 256", 256),
                               ("fixed upper limit (256)", 256), ("fixed_limit=256", 256)):
                self.assertEqual(self.one("alpha.lit.max_len" + sep + text + sep + "p. 12"),
                                 ("fixed_limit", want, "p. 12"), (sep, text))
                self.assertEqual(self.one("alpha.lit.max_len" + sep + text), ("fixed_limit", want, None), (sep, text))

    def test_refused_as_before(self):
        self.assertEqual(self.one("alpha.lit.max_len 無制限 p. 12"), [(1, "value-not-in-choices")])
        self.assertEqual(self.one("alpha.lit.max_len fixed upper limit 256"), [(1, "line-limit-in-location")])
        self.assertEqual(self.one("alpha.lit.range 上限 256"), [(1, "limit-on-range-item")])

    def test_two_numbers_are_never_read_as_one(self):
        for text in ("上限 256 3", "limit 256 12", "上限 １ 2", "上限 256 ３", "上限 1 000", "上限 256 8.2", "上限256 3",
                     "上限の数がある（256） 3"):
            self.assertEqual(self.one("alpha.lit.max_len " + text), [(1, "line-limit-in-location")], text)
        for text in ("上限 1,000", "上限 2 5 6"):
            self.assertIn(self.one("alpha.lit.max_len " + text),
                          ([(1, "value-not-in-choices")], [(1, "line-limit-in-location")]), text)
        # a column of its own is the location, and so are words that do not start with a number
        self.assertEqual(self.one("alpha.lit.max_len\t上限 256\t3"), ("fixed_limit", 256, "3"))
        self.assertEqual(self.one("alpha.lit.max_len\t上限 256 3"), [(1, "value-not-in-choices")])
        self.assertEqual(self.one("alpha.lit.max_len 上限 256 p. 3"), ("fixed_limit", 256, "p. 3"))
        self.assertEqual(self.one("alpha.lit.max_len fixed_limit=256 3"), ("fixed_limit", 256, "3"))

    def test_the_longest_label_is_the_answer(self):
        item = {"choices": ["error", "late"], "choice_labels_en": {"error": "error when compiled",
                                                                    "late": "error when compiled or run"}}
        for text, want in (("error p. 3", None), ("error when compiled p. 3", ("error", None, "p. 3")),
                           ("error when compiled or run p. 3", ("late", None, "p. 3"))):
            answer, loc = text.split(" ", 1)
            self.assertEqual(L._line_in_words(item, L.Line(1, "k", answer, loc)), want, text)
        # with TABs the location is a column of its own
        self.assertIsNone(L._line_in_words(item, L.Line(1, "k", "error", "when compiled", tabs=True)))

    def test_words_of_two_choices_are_refused(self):
        item = {"choices": ["a", "b"], "choice_labels": {"a": "切り捨て（1）", "b": "切り捨て（2）"}}
        self.assertIsNone(L.choice_in_words(item, "切り捨て"))
        self.assertEqual(L.choice_in_words(item, "切り捨て(2)"), ("b", None))


if __name__ == "__main__":
    unittest.main()
