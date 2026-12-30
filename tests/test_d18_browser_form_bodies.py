"""Issue bodies as the browser writes them (tools/compat/forms.py parse_body).

A form Issue submitted through GitHub's web form was measured to differ from the body that render_body() builds
for the tests in two ways: the ticked check box is written with a lower-case x ("- [x] ..."), and the body has
no final newline. Bodies sent with CR LF line ends (for example through the API from Windows) are the third
form. A dropdown left unanswered is written as "None", not as "_No response_" (measured on a submission of
2026-12-30 that was refused with form-bad-choice for it). For every form, parse_body() must return the same form
and the same answers for each of these bodies as for the tool-built body, and the answers must be the ones that
were filled in.
"""

import unittest

from tests import helpers
from tools.compat import forms


def _answers(form):
    """One answer per field: every field filled in (dropdowns with their last option, a two-line text area)."""
    values = {}
    for f in form["fields"]:
        if f["type"] == "checkboxes":
            values[f["id"]] = list(f["options"])
        elif f["type"] == "dropdown":
            values[f["id"]] = f["options"][-1]
        elif f["type"] == "textarea":
            values[f["id"]] = "first line of %s\nsecond line" % f["id"]
        else:
            values[f["id"]] = "value-%s" % f["id"]
    return values


def _required_only(form):
    """Only the required fields answered; the others are written as empty (_No response_, None)."""
    full = _answers(form)
    return {f["id"]: full[f["id"]] for f in form["fields"] if f["required"]}


def _browser_variants(body):
    """{name: body} as the browser (and other clients) write the same answers."""
    lower = body.replace("- [X] ", "- [x] ")
    return {
        "lower-case x, no final newline": lower.rstrip("\n"),
        "lower-case x, no final newline, CR LF": lower.rstrip("\n").replace("\n", "\r\n"),
        "upper-case X, CR LF, final newline": body.replace("\n", "\r\n"),
        "lower-case x, CR LF, final newline": lower.replace("\n", "\r\n"),
    }


class BrowserBodyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.forms = forms.definitions(forms.product_ids(helpers.REPO), forms.page_ids(helpers.REPO))

    def test_every_form_parses_browser_bodies_like_the_tool_body(self):
        names = [f["name"] for f in self.forms]
        self.assertEqual(names, ["support", "answers", "product", "new-product", "item", "host", "page", "article"])
        checked = 0
        for form in self.forms:
            for answers in (_answers(form), _required_only(form)):
                body = forms.render_body(form, answers)
                self.assertTrue(body.endswith("\n"), form["name"])
                got_form, got = forms.parse_body(body, self.forms)
                self.assertEqual(got_form["name"], form["name"])
                expected = {f["id"]: answers.get(f["id"], [] if f["type"] == "checkboxes" else "")
                            for f in form["fields"]}
                self.assertEqual(got, expected, form["name"])
                for name, variant in _browser_variants(body).items():
                    with self.subTest(form=form["name"], variant=name, fields=len(answers)):
                        self.assertNotEqual(variant, body)
                        v_form, v_values = forms.parse_body(variant, self.forms)
                        self.assertEqual(v_form["name"], form["name"])
                        self.assertEqual(v_values, got)
                        checked += 1
        self.assertEqual(checked, len(self.forms) * 2 * 4)

    def test_the_variants_hold_what_was_measured(self):
        form = [f for f in self.forms if f["name"] == "support"][0]
        body = forms.render_body(form, _answers(form))
        self.assertIn("- [X] " + forms.CONSENT_OPTION, body)
        variant = _browser_variants(body)["lower-case x, no final newline"]
        self.assertIn("- [x] " + forms.CONSENT_OPTION, variant)
        self.assertNotIn("- [X] ", variant)
        self.assertFalse(variant.endswith("\n"))
        crlf = _browser_variants(body)["lower-case x, no final newline, CR LF"]
        self.assertEqual(crlf.count("\r\n"), body.rstrip("\n").count("\n"))
        self.assertNotIn("\n", crlf.replace("\r\n", ""))

    def test_a_dropdown_left_unanswered(self):
        optional = [(f["name"], x["id"]) for f in self.forms for x in f["fields"]
                    if x["type"] == "dropdown" and not x["required"]]
        self.assertEqual(optional, [("support", "status")])
        for form in self.forms:
            for f in form["fields"]:
                if f["type"] != "dropdown":
                    continue
                self.assertNotIn("None", f["options"])
                answers = _answers(form)
                answers[f["id"]] = ""
                body = forms.render_body(form, answers)
                self.assertEqual(body.count("### %s\n\nNone\n" % f["label"]), 1)
                for text in (body, body.replace("\n\nNone\n", "\n\n_No response_\n")):
                    if f["required"]:
                        with self.assertRaises(forms.FormError) as cm:
                            forms.parse_body(text, self.forms)
                        self.assertEqual(cm.exception.reasons, [(forms.R["form-required-missing"], f["id"])])
                    else:
                        self.assertEqual(forms.parse_body(text, self.forms)[1][f["id"]], "")
        # the word stays an answer in a text field
        form = [f for f in self.forms if f["name"] == "support"][0]
        body = forms.render_body(form, dict(_answers(form), notes="None"))
        self.assertEqual(forms.parse_body(body, self.forms)[1]["notes"], "None")

    def test_an_unticked_consent_is_still_refused_in_the_browser_form(self):
        form = [f for f in self.forms if f["name"] == "support"][0]
        answers = _answers(form)
        answers["consent"] = []
        body = forms.render_body(form, answers).rstrip("\n").replace("\n", "\r\n")
        with self.assertRaises(forms.FormError) as cm:
            forms.parse_body(body, self.forms)
        self.assertEqual(cm.exception.reasons, [(forms.R["form-consent-missing"], "consent")])


if __name__ == "__main__":
    unittest.main()
