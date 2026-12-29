"""The optional interface of an answer (owner, 2026-12-23: the declaration of a function or function block in each
product can be added as information; no new items, and as little work as possible for a contributor):

- entry field interface (display text, at most 300 characters), in any answer but no (no-with-interface);
- the form "Support status of an item" has one field for it; with the answer left empty only the interface is added
  to the answers the product has;
- the form "several answers at once" takes a line <key> interface <declaration> [| location];
- a later answer without an interface keeps the one that is there, for each variant its own.
"""

import json
import os
import unittest

from tests import helpers
from tests.test_d30_contributor_effort import ALPHA, SOURCE, URL, LinesTestBase
from tools.compat import build, forms
from tools.compat import lines as L
from tools.compat.errors import REASONS
from tools.compat.validate import load_tree

DECL = "one(in: string(255); len: any_int): int"


class InterfaceTestBase(LinesTestBase):
    def setUp(self):
        super().setUp()
        self.path = os.path.join(self.tree, *ALPHA.split("/"))

    def codes(self):
        return [(f.code, f.pointer) for f in load_tree(self.tree)[1]]

    def put(self, key, value):
        doc = helpers.load(self.path)
        doc["statements"][key] = value
        helpers.save(self.path, doc)
        self.base, _found = load_tree(self.tree)

    def form(self, **values):
        form = [f for f in forms.definitions(forms.product_ids(self.tree)) if f["name"] == "support"][0]
        filled = dict({"product": "demo-alpha", "source_type": "vendor_statement", "source_url": URL,
                       "source_title": "Demo list", "consent": [forms.CONSENT_OPTION]}, **values)
        parsed_form, parsed = forms.parse_body(forms.render_body(form, filled),
                                               forms.definitions(forms.product_ids(self.tree)))
        changes, _pid = forms.build_change(self.tree, parsed_form, parsed)
        return json.loads(changes[ALPHA])


class FieldTest(InterfaceTestBase):
    def test_validator(self):
        src = [{"ref": "s1"}]
        for good in ({"status": "yes", "interface": DECL, "src": src},
                     {"status": "partial", "notes": "x", "interface": "ctu(cu: bool; q: bool, cv: word)", "src": src},
                     # the form is free: other notations and other languages pass
                     {"status": "yes", "interface": "戻り値 int, 引数 文字列(1)", "src": src}):
            self.put("alpha.lit.one", good)
            self.assertEqual(self.codes(), [], good)
        self.put("alpha.lit.one", {"status": "no", "interface": DECL, "src": src})
        self.assertEqual(self.codes(), [("no-with-interface", "/statements/alpha.lit.one/interface")])
        self.put("alpha.lit.one", {"status": "yes", "interface": "x" * 301, "src": src})
        self.assertEqual(len(self.codes()), 1)
        self.put("alpha.lit.one", {"status": "yes", "interface": "see https://a.example/b", "src": src})
        self.assertEqual([c for c, _p in self.codes()], ["display-url-like"])

    def test_published_and_counts_nothing(self):
        out = os.path.join(os.path.dirname(self.tree), "out")
        build.build(self.tree, self.tree, out)
        before = helpers.load(os.path.join(out, "v1", "sections", "index", "alpha.lit.json"))
        doc = helpers.load(self.path)
        doc["statements"]["alpha.lit.one"]["interface"] = DECL
        helpers.save(self.path, doc)
        out2 = os.path.join(os.path.dirname(self.tree), "out2")
        build.build(self.tree, self.tree, out2)
        after = helpers.load(os.path.join(out2, "v1", "sections", "index", "alpha.lit.json"))
        st, old = (d["support"]["demo-alpha"]["alpha.lit.one"] for d in (after, before))
        self.assertEqual(st["entries"][0]["interface"], DECL)
        self.assertEqual((st["effective"], after["summary"]), (old["effective"], before["summary"]))

    def test_the_mark_is_no_choice_of_an_item(self):
        folder = os.path.join(helpers.REPO, "items")
        for name in os.listdir(folder):
            for it in helpers.load(os.path.join(folder, name))["items"]:
                self.assertNotIn(L.INTERFACE_MARK, it.get("choices", []), it["id"])


class FormTest(InterfaceTestBase):
    def test_answer_with_interface(self):
        doc = self.form(item="alpha.lit.one", status="yes", interface=DECL)
        st = doc["statements"]["alpha.lit.one"]
        self.assertEqual((list(st), st["interface"]), (["status", "interface", "src"], DECL))

    def test_interface_alone_keeps_the_answer(self):
        old = helpers.load(self.path)["statements"]["alpha.lit.one"]
        doc = self.form(item="alpha.lit.one", interface=DECL, source_location="p. 3")
        st = doc["statements"]["alpha.lit.one"]
        self.assertEqual({k: v for k, v in st.items() if k not in ("interface", "src")},
                         {k: v for k, v in old.items() if k != "src"})
        self.assertEqual((st["interface"], st["src"][:1], len(st["src"])), (DECL, old["src"], 2))
        self.assertEqual(self.cited(doc, "alpha.lit.one")[1], (SOURCE, "p. 3"))
        self.assertEqual(list(st)[-1], "src")

    def test_a_pasted_declaration_of_several_lines(self):
        doc = self.form(item="alpha.lit.one", interface="function one: int\nvar_input\n\tin: string;\nend_var")
        self.assertEqual(doc["statements"]["alpha.lit.one"]["interface"],
                         "function one: int var_input in: string; end_var")

    def test_interface_alone_without_an_answer(self):
        doc = helpers.load(self.path)
        del doc["statements"]["alpha.lit.one"]
        helpers.save(self.path, doc)
        with self.assertRaises(forms.FormError) as e:
            self.form(item="alpha.lit.one", interface=DECL)
        self.assertEqual(e.exception.reasons, [("interface-without-answer", "interface")])
        self.assertIn("send the answer too", REASONS["interface-without-answer"])

    def test_interface_alone_reaches_only_answers_other_than_no(self):
        # alpha.lit.two: yes for std, no for lite
        st = self.form(item="alpha.lit.two", interface=DECL)["statements"]["alpha.lit.two"]
        self.assertEqual([(e["variants"], e.get("interface")) for e in st], [(["std"], DECL), (["lite"], None)])
        with self.assertRaises(forms.FormError) as e:
            self.form(item="alpha.lit.two", variants="lite", interface=DECL)
        self.assertEqual(e.exception.reasons, [("interface-without-answer", "interface")])

    def test_every_named_variant_needs_an_answer(self):
        # alpha.lit.two: yes for std, no for lite. The declaration would be lost for lite without a word.
        for variants in ("std, lite", "std, other"):
            with self.assertRaises(forms.FormError) as e:
                self.form(item="alpha.lit.two", variants=variants, interface=DECL)
            self.assertEqual(e.exception.reasons, [("interface-without-answer", "interface")], variants)
        st = self.form(item="alpha.lit.two", variants="std", interface=DECL)["statements"]["alpha.lit.two"]
        self.assertEqual([e.get("interface") for e in st], [DECL, None])

    def test_interface_for_one_variant_splits_the_answer(self):
        st = self.form(item="alpha.lit.one", variants="lite", interface=DECL)["statements"]["alpha.lit.one"]
        self.assertEqual([(e["variants"], e["status"], e.get("interface")) for e in st],
                         [(["std"], "yes", None), (["lite"], "yes", DECL)])

    def test_a_later_answer_keeps_the_interface(self):
        self.put("alpha.lit.one", {"status": "yes", "interface": DECL, "src": [{"ref": "s1"}]})
        st = self.form(item="alpha.lit.one", status="partial", notes="some types")["statements"]["alpha.lit.one"]
        self.assertEqual((st["status"], st["notes"], st["interface"]), ("partial", "some types", DECL))
        # another interface replaces it; no drops it
        st = self.form(item="alpha.lit.one", status="yes", interface="one(): int")["statements"]["alpha.lit.one"]
        self.assertEqual(st["interface"], "one(): int")
        st = self.form(item="alpha.lit.one", status="no")["statements"]["alpha.lit.one"]
        self.assertNotIn("interface", st)
        # an answer for one variant keeps it for both
        st = self.form(item="alpha.lit.one", status="yes", variants="lite")["statements"]["alpha.lit.one"]
        self.assertEqual([e.get("interface") for e in st], [DECL, DECL])

    def test_each_variant_keeps_its_own_interface(self):
        src = [{"ref": "s1"}]
        std = {"variants": ["std"], "status": "yes", "interface": "a(): int", "src": src}
        for lite in ("a(): uint", None):
            other = {"variants": ["lite"], "status": "yes", "src": src}
            if lite is not None:
                other = {"variants": ["lite"], "status": "yes", "interface": lite, "src": src}
            for old, want in (([std, other], [(["std"], "a(): int"), (["lite"], lite)]),
                              # nothing is said of lite yet: the interface of std does not spread to it
                              (std, [(["std"], "a(): int"), (["lite"], None)])):
                self.put("alpha.lit.one", old)
                for variants in ("", "std, lite"):
                    st = self.form(item="alpha.lit.one", status="partial", notes="x",
                                   variants=variants)["statements"]["alpha.lit.one"]
                    self.assertEqual([(e["variants"], e.get("interface")) for e in st], want)
                    self.assertEqual({(e["status"], e["notes"], list(e)[0], list(e)[-1]) for e in st},
                                     {("partial", "x", "variants", "src")})
            self.put("alpha.lit.one", [std, other])
            self.assertEqual(self.form(item="alpha.lit.one", status="no")["statements"]["alpha.lit.one"]["status"], "no")


class PrefillTest(unittest.TestCase):
    def test_a_link_of_the_site_may_fill_the_field(self):
        data = forms.form_fields_json([])
        self.assertEqual(data["prefill"]["support"], ["product", "item", "value", "interface"])
        self.assertLessEqual(set(data["prefill"]["support"]), set(data["forms"]["support"]["fields"]))


class LinesTest(InterfaceTestBase):
    def test_with_the_answer_in_any_order(self):
        for text in ("alpha.lit.one yes p. 12 | note\nalpha.lit.one interface " + DECL,
                     "alpha.lit.one interface " + DECL + "\nalpha.lit.one yes p. 12 | note",
                     "alpha.lit.one\tyes\tp. 12\tnote\nalpha.lit.one\tInterface\t" + DECL + "\t"):
            changes, taken, left, faults, _s = self.run_lines(text)
            self.assertEqual((left, faults, len(taken)), ([], [], 2), text)
            st = changes[ALPHA]["statements"]["alpha.lit.one"]
            self.assertEqual((st["status"], st["notes"], st["interface"]), ("yes", "note", DECL))
            # the same source without a location of its own is cited once
            self.assertEqual(self.cited(changes[ALPHA], "alpha.lit.one"), [(SOURCE, "p. 12")])

    def test_added_to_an_earlier_answer_with_its_source_line(self):
        changes, _t, left, _f, _s = self.run_lines(
            "source: Printed manual | chapter 2\nalpha.lit.one interface " + DECL + " | p. 7")
        self.assertEqual(left, [])
        st = changes[ALPHA]["statements"]["alpha.lit.one"]
        self.assertEqual((st["status"], st["version_added"], st["interface"]), ("yes", "V1", DECL))
        self.assertEqual(self.cited(changes[ALPHA], "alpha.lit.one")[-1],
                         ({"type": "vendor_statement", "title": "Printed manual"}, "p. 7"))

    def test_left_out(self):
        doc = helpers.load(self.path)
        del doc["statements"]["alpha.lit.one"]
        helpers.save(self.path, doc)
        self.base, _found = load_tree(self.tree)
        for text, want in (
                ("alpha.lit.one interface", [(1, "line-interface-empty")]),
                ("alpha.lit.one interface | p. 3", [(1, "line-interface-empty")]),
                ("alpha.lit.one interface a(): int", [(1, "interface-without-answer")]),
                ("alpha.lit.one no\nalpha.lit.one interface a(): int", [(2, "interface-without-answer")]),
                ("alpha.lit.two interface a(): int\nalpha.lit.two interface b(): int", [(2, "line-duplicate")]),
                ("alpha.nope interface a(): int", [(1, "line-unknown-key")]),
                # the answer it belongs to is refused by the validator: the interface goes with it
                ("alpha.lit.one partial\nalpha.lit.one interface a(): int",
                 [(1, "partial-without-notes"), (2, "interface-without-answer")]),
                # only the interface line is wrong: the answer stays
                ("alpha.lit.one yes\nalpha.lit.one interface https://a.example/b", [(2, "display-url-like")]),
                ("alpha.lit.one yes\nalpha.lit.one interface " + "x" * 301, None),
                ("alpha.lit.one yes\nalpha.lit.one interface a(): int | " + "p" * 61, None)):
            changes, taken, left, _f, _s = self.run_lines(text)
            if want is None:
                self.assertEqual([n for n, _c in left], [2], text)
                self.assertEqual(changes[ALPHA]["statements"]["alpha.lit.one"]["status"], "yes")
            else:
                self.assertEqual(left, want, text)
            self.assertEqual(len(taken) + len(left), len(text.split("\n")), text)


if __name__ == "__main__":
    unittest.main()
