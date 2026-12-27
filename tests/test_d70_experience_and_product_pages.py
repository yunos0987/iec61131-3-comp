"""The source type experience, and the product page of every product (packet D70).

- A person who knows a product answers without a document: the source type experience needs no url, title, version or
  method. The form shows each type with a short text ("experience: ..."); the parser reads both the option as GitHub
  writes it and the type alone.
- experience is weaker than tested, which is weaker than a document of the maker.
- Every product has the address of its page (the site links the column heads to it), on a host of
  policy/source-hosts.json; the overview carries it as the section files do.
"""

import json
import os
import unittest

from tests import helpers
from tools.compat import derive, forms
from tools.compat import judge as J
from tools.compat import lines
from tools.compat.urls import check_url
from tools.compat.validate import load_tree

OPTION = "experience: 使用経験から知っている（資料なし） / I know it from using the product (no document)"


class ExperienceTest(unittest.TestCase):
    def setUp(self):
        self.tree = helpers.materialize("valid")
        self.addCleanup(helpers.cleanup, self.tree)

    def submit(self, source_type, **more):
        form = [f for f in forms.definitions(forms.product_ids(self.tree)) if f["name"] == "support"][0]
        values = dict({"product": "demo-alpha", "item": "alpha.lit.two", "status": "yes", "source_type": source_type,
                       "consent": [forms.CONSENT_OPTION]}, **more)
        parsed_form, parsed = forms.parse_body(forms.render_body(form, values), forms.definitions(["demo-alpha"]))
        changes, _ = forms.build_change(self.tree, parsed_form, parsed)
        return parsed, changes

    def test_answer_without_any_document(self):
        for given in ("experience", OPTION):
            parsed, changes = self.submit(given)
            self.assertEqual(parsed["source_type"], "experience")
            (rel, text), = changes.items()
            doc = json.loads(text)
            refs = [s["ref"] for s in _entry(doc["statements"]["alpha.lit.two"])["src"]]
            self.assertEqual([doc["sources"][r] for r in refs], [{"type": "experience"}])
            with open(os.path.join(self.tree, *rel.split("/")), "w", encoding="utf-8", newline="") as f:
                f.write(text)
            self.assertEqual([x for x in load_tree(self.tree)[1]], [])

    def test_every_option_of_the_form_is_read_as_its_type(self):
        for name in ("support", "answers"):
            form = [f for f in forms.definitions([]) if f["name"] == name][0]
            field = [f for f in form["fields"] if f["id"] == "source_type"][0]
            self.assertEqual(sorted(field["option_texts"]), sorted(field["options"]))
            with open(os.path.join(helpers.REPO, ".github", "ISSUE_TEMPLATE", name + ".yml"), encoding="utf-8") as f:
                yml = f.read()
            for kind in forms.SOURCE_TYPES:
                self.assertTrue(forms.SOURCE_TYPE_TEXTS[kind].startswith(kind + ": "))
                self.assertIn('        - "%s"\n' % forms.SOURCE_TYPE_TEXTS[kind], yml)
        parsed, _ = self.submit(forms.SOURCE_TYPE_TEXTS["vendor_statement"],
                                source_url="https://docs.demo-alpha.example/manual/a.html")
        self.assertEqual(parsed["source_type"], "vendor_statement")

    def test_another_text_is_still_refused(self):
        with self.assertRaises(forms.FormError) as e:
            self.submit("experience: something else")
        self.assertEqual([c for c, _ in e.exception.reasons], ["form-bad-choice"])

    def test_strength(self):
        self.assertGreater(J.STRENGTH["tested"], J.STRENGTH["experience"])
        self.assertGreater(J.STRENGTH["experience"], 0)

    def test_left_out_with_tested(self):
        self.assertEqual(derive.disabled_source_types({"accept_tested": False}), ("tested", "experience"))
        self.assertEqual(derive.disabled_source_types({"accept_tested": True}), ())

    def test_source_line_keeps_the_type(self):
        ls = lines.LineSource(1, "https://docs.demo-alpha.example/a", "Help")
        self.assertEqual(lines.line_source({"type": "experience"}, ls),
                         {"type": "experience", "url": "https://docs.demo-alpha.example/a", "title": "Help"})


def _entry(statement):
    return statement[0] if isinstance(statement, list) else statement


class ProductPageTest(unittest.TestCase):
    def test_every_product_has_a_page_that_becomes_a_link(self):
        hosts = helpers.load(os.path.join(helpers.REPO, "policy", "source-hosts.json"))["products"]
        most = helpers.load(os.path.join(helpers.REPO, "policy", "limits.json"))["url"]["max_length"]
        folder = os.path.join(helpers.REPO, "products")
        for name in sorted(os.listdir(folder)):
            product = helpers.load(os.path.join(folder, name))
            self.assertIsInstance(product.get("url"), str, name)
            self.assertIsNone(check_url(product["url"], hosts[product["id"]], most), name)


if __name__ == "__main__":
    unittest.main()
