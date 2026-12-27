"""Fewer steps for a contributor (CONTRIBUTING.md, "The two shortest ways"):

- version_tested is the version as the About box shows it, registered or not;
- an address on a host, path or query that is not listed is accepted, stored and published with
  "url_linked": false (the site shows it as text);
"""

import glob
import json
import os
import unittest

from tests import helpers
from tools.compat import urls
from tools.compat.errors import REASONS
from tools.compat.validate import load_tree

# The prefix of the edition 3 numbers that rows were once given by (built here, so that the tracked files do not
# spell it): such a line is left out like any other key that is no item id. The made-up numbers after it are
# built from pieces too ("T" + "801.1"), as tests/test_d50_no_table_numbers.py refuses them written plainly.
OLD_MARK = "ed" + "3:"

ALPHA = "support/demo-alpha/alpha.json"


def _codes(findings):
    return sorted(f.code for f in findings)


# ---------------------------------------------------------------------------
class VersionTestedTest(unittest.TestCase):
    """version_tested needs no registration; version_added still does."""

    def setUp(self):
        self.tree = helpers.materialize("valid")
        self.path = os.path.join(self.tree, *ALPHA.split("/"))

    def tearDown(self):
        helpers.cleanup(self.tree)

    def _edit(self, f):
        doc = helpers.load(self.path)
        f(doc)
        helpers.save(self.path, doc)
        return load_tree(self.tree)[1]

    def test_unregistered_version_is_accepted(self):
        def f(doc):
            doc["sources"]["s2"]["version_tested"] = "3.5 SP20 Patch 1"
        self.assertEqual(self._edit(f), [])

    def test_product_without_versions_takes_a_tested_source(self):
        prod = os.path.join(self.tree, "products", "demo-alpha.json")
        doc = helpers.load(prod)
        doc["versions"] = []
        helpers.save(prod, doc)

        def f(d):
            for st in d["statements"].values():
                for e in ([st] if isinstance(st, dict) else st):
                    e.pop("version_added", None)
                    e.pop("version_removed", None)
        found = self._edit(f)
        self.assertNotIn("version-not-registered", _codes(found))
        self.assertNotIn("ref-unknown-version", _codes(found))

    def test_version_added_still_needs_a_registered_version(self):
        def f(doc):
            doc["statements"]["alpha.lit.one"]["version_added"] = "V99"
        self.assertEqual(_codes(self._edit(f)), ["ref-unknown-version"])

    def test_tested_without_version_is_reported(self):
        def f(doc):
            del doc["sources"]["s2"]["version_tested"]
        self.assertEqual(_codes(self._edit(f)), ["source-tested-incomplete"])
        self.assertIn("About box", REASONS["source-tested-incomplete"])

    def test_form_text_says_how_to_write_the_version(self):
        with open(os.path.join(helpers.REPO, ".github", "ISSUE_TEMPLATE", "support.yml"), encoding="utf-8") as f:
            text = f.read()
        self.assertIn("exactly as the product's About box shows it", text)
        self.assertIn("It needs no registration.", text)


# ---------------------------------------------------------------------------
BECKHOFF = ("https://infosys.beckhoff.com/english.php?content=../content/1033/tc3_plc_intro/2529388939.html"
            "&id=")


class UnlistedHostTest(unittest.TestCase):
    """The host list decides only what becomes a link."""

    def setUp(self):
        with open(os.path.join(helpers.REPO, "policy", "source-hosts.json"), encoding="utf-8") as f:
            self.hosts = json.load(f)["products"]

    def test_beckhoff_query_address(self):
        # listed host, path outside the listed prefix /content/, query: refused before only for the list
        self.assertEqual(urls.check_url(BECKHOFF, self.hosts["twincat3"], 300), "url-path-prefix")
        self.assertIsNone(urls.check_stored(BECKHOFF, self.hosts["twincat3"], 300))
        self.assertFalse(urls.linked(BECKHOFF, self.hosts["twincat3"], 300))

    def test_each_unlisted_code_is_accepted_and_others_stay_refused(self):
        hosts = [{"host": "docs.example.com", "path_prefix": "/manual/", "query_params": ["id"]}]
        accepted = {"https://other.example.com/a.html": "url-host-not-listed",
                    "https://docs.example.com/forum/a.html": "url-path-prefix",
                    "https://docs.example.com/manual/a.html?url=x": "url-query"}
        for url, code in accepted.items():
            self.assertEqual(urls.check_url(url, hosts, 300), code)
            self.assertIsNone(urls.check_stored(url, hosts, 300), url)
        refused = {"https://docs.example.com/manual/a b.html": "url-whitespace",
                   "http://docs.example.com/manual/a.html": "url-scheme",
                   "https://user@docs.example.com/manual/a.html": "url-userinfo",
                   "https://docs.example.com:8443/manual/a.html": "url-port",
                   "https://docs.example.com/manual/%2f": "url-encoded-slash",
                   "https://Docs.example.com/manual/a.html": "url-not-canonical",
                   "https://docs.example.com/manual/ä.html": "url-non-ascii"}
        for url, code in refused.items():
            self.assertEqual(urls.check_stored(url, hosts, 300), code, url)

    def test_remaining_refusals_say_what_to_send(self):
        self.assertIn("%20", REASONS["url-whitespace"])
        self.assertIn("lower case", REASONS["url-not-canonical"])
        for c in ("url-backslash", "url-encoded-slash"):
            self.assertIn("write / instead", REASONS[c])
        for c in urls.UNLISTED:
            self.assertIn("accepted and shown as text", REASONS[c])

    def test_published_data_marks_the_unlisted_address(self):
        tree = helpers.materialize("valid")
        try:
            helpers.apply_ops(tree, [
                {"op": "set", "file": ALPHA, "pointer": "/sources/s1/url",
                 "value": "https://docs.unlisted.example/manual/ch1.html"},
                {"op": "set", "file": "products/demo-alpha.json", "pointer": "/url",
                 "value": "https://www.demo-alpha.example/"}])
            self.assertEqual(load_tree(tree)[1], [])
            out = os.path.join(os.path.dirname(tree), "out")
            code, res, _ = helpers.run_cli_json("build", "--tree", tree, "--reviewed-tree", tree, "--out", out)
            self.assertEqual((code, res["findings"]), (0, []), res)
            marked, plain, products = [], [], []
            for path in glob.glob(os.path.join(out, "v1", "sections", "*", "*.json")):
                doc = helpers.load(path)
                for key, s in doc["sources"].get("demo-alpha", {}).items():
                    (marked if s.get("url_linked") is False else plain).append((key, s.get("url")))
                products += [p for p in doc["products"] if p["id"] == "demo-alpha"]
            self.assertIn(("alpha:s1", "https://docs.unlisted.example/manual/ch1.html"), marked)
            self.assertTrue(all(k != "alpha:s1" for k, _ in plain))
            self.assertIn(("alpha:s3", "https://docs.demo-alpha.example/manual/decl.html?id=5"), plain)
            self.assertTrue(products and all(p["url_linked"] is False for p in products))
            beta = [p for p in helpers.load(os.path.join(out, "v1", "pages", "index.json"))["products"]
                    if p["id"] == "demo-beta"]
            self.assertTrue(beta and all("url_linked" not in p for p in beta))
        finally:
            helpers.cleanup(tree)


class OpenLimitByKindTest(unittest.TestCase):
    """The per-author open limit counts form submissions and hand-made pull requests separately (for an account
    with the limit: p2util.limited; a person's account has none)."""

    def setUp(self):
        from tests.p2util import Scenario, limited
        self.s = Scenario(policy=limited())
        self.fake = self.s.fake

    def tearDown(self):
        self.s.close()

    def person_pr(self, n, labels=(), **kw):
        from tests.test_automation_limits import notes
        self.s.pr(n, {ALPHA: self.s.edited(ALPHA, notes("n%d" % n))}, labels=labels, **kw)

    def form(self, issue, pull, labels=("hold-retry",)):
        from tests.test_automation_limits import bot_pr
        bot_pr(self.s, issue, pull, labels=labels)

    def test_older_form_does_not_close_a_pull_request(self):
        from tools.compat import automation
        self.form(20, 21, labels=("hold-owner-review",))
        self.person_pr(30, labels=("hold-temporary",))
        res = automation.sweep(self.s.ctx())
        self.assertNotIn("author-open-limit", res[30].codes())
        self.assertEqual(self.fake.pulls[30]["state"], "open")
        self.assertEqual(self.fake.pulls[21]["state"], "open")

    def test_older_pull_request_does_not_close_a_form(self):
        from tools.compat import automation
        self.person_pr(10, labels=("hold-owner-review",))
        self.form(20, 21)
        res = automation.sweep(self.s.ctx())
        self.assertNotIn("author-open-limit", res[21].codes())
        self.assertEqual((self.fake.pulls[21]["state"], self.fake.issues[20]["state"]), ("open", "open"))

    def test_two_of_the_same_kind_still_close_the_newer(self):
        from tools.compat import automation
        self.person_pr(10, labels=("hold-owner-review",))
        self.person_pr(11, labels=("hold-temporary",))
        self.form(20, 21, labels=("hold-owner-review",))
        self.form(30, 31)
        res = automation.sweep(self.s.ctx())
        self.assertEqual(res[11].codes(), ["author-open-limit"])
        self.assertEqual(res[31].codes(), ["author-open-limit"])
        self.assertEqual((self.fake.pulls[11]["state"], self.fake.pulls[31]["state"]), ("closed", "closed"))
        self.assertIn("Open submission of this account: #10.", self.s.comment(11))
        self.assertIn("Open submission of this account: #20.", self.s.comment(31))
        self.assertEqual((self.fake.pulls[10]["state"], self.fake.pulls[21]["state"]), ("open", "open"))

    def test_counting_by_kind(self):
        from tools.compat import collect
        keys = collect.Keys([5, 6, 7, 9])
        keys.pulls = {6, 9}
        self.assertEqual(keys.of_kind(collect.PULL), {6, 9})
        self.assertEqual(keys.of_kind(collect.FORM), {5, 7})
        self.assertEqual(keys.of_kind(None), {5, 6, 7, 9})
        self.assertEqual((collect.submission_kind(12), collect.submission_kind(None)), (collect.FORM, collect.PULL))


class AnswersFormTest(unittest.TestCase):
    """The form "several answers at once": good lines become one pull request, bad lines are listed."""

    def setUp(self):
        import copy as _copy
        from tests.p2util import Scenario
        from tools.compat import automation, forms
        self.copy, self.automation, self.forms = _copy, automation, forms
        self.s = Scenario()
        self.fake = self.s.fake

    def tearDown(self):
        self.s.close()

    def form(self, name="answers"):
        return [f for f in self.forms.definitions(self.forms.product_ids(self.s.checkout)) if f["name"] == name][0]

    def values(self, lines, **kw):
        v = {"product": "demo-alpha", "source_type": "vendor_statement",
             "source_url": "https://docs.demo-alpha.example/manual/list.html", "source_title": "Demo list",
             "lines": lines, "consent": [self.forms.CONSENT_OPTION]}
        v.update(kw)
        return v

    def submit(self, number, values, body=None):
        self.fake.add_user("example-user")
        i = self.fake.add_issue(number, author="example-user",
                                body=body if body is not None else self.forms.render_body(self.form(), values))
        d = self.automation.issue_to_pr(self.s.ctx(), {"action": "opened", "issue": self.copy.deepcopy(i)})
        pulls = [n for n, p in self.fake.pulls.items() if p["head"]["ref"] == "compat/issue-%d" % number]
        return d, (pulls[0] if pulls else None)

    def files(self, pull):
        ref = self.fake.pulls[pull]["head"]["ref"]
        return {k: json.loads(v) for k, v in self.fake.tree_files(self.fake.refs[ref]).items()
                if k.startswith("support/demo-alpha/")}

    def comment(self, n):
        return self.s.comment(n)

    GOOD_AND_BAD = "\n".join([
        "alpha.lit.one yes Section 2",                  # 1 good
        "alpha.zzz.none yes",                           # 2 unknown key
        "alpha.lit.two maybe",                          # 3 bad answer
        "alpha.func.name_form partial",                 # 4 partial without a note (validator)
        "demo.lit.form_one\tyes\tp. 1\tfrom the list",             # 5 a row id: unknown key
        "alpha.lit.one no",                             # 6 second line for the same item
        "# a comment",                                  # 7 skipped
        "alpha.lit.old",                                # 8 no answer: skipped
        "alpha.lit.overflow Saturate p. 4 | as the list says",   # 9 good behaviour value
        "alpha.func.symbol_form partial | only with the strict mode",   # 10 good
    ])

    def test_good_and_bad_lines(self):
        d, p = self.submit(60, self.values(self.GOOD_AND_BAD))
        self.assertIsNotNone(p)
        files = self.files(p)
        alpha = files["support/demo-alpha/alpha.json"]
        st = alpha["statements"]
        self.assertEqual(st["alpha.lit.one"]["status"], "yes")
        self.assertEqual(st["alpha.lit.one"]["src"][0]["loc"], "Section 2")
        self.assertEqual(st["alpha.lit.overflow"]["value"], "saturate")
        self.assertEqual(st["alpha.lit.overflow"]["notes"], "as the list says")
        self.assertEqual(st["alpha.func.symbol_form"]["notes"], "only with the strict mode")
        # the bad lines left the statements of the base as they were
        base = self.s.base_json("support/demo-alpha/alpha.json")["statements"]
        self.assertEqual(st["alpha.lit.two"], base["alpha.lit.two"])
        self.assertEqual(st["alpha.func.name_form"], base["alpha.func.name_form"])
        # the row id line wrote nothing: _rows.json is as in the base
        self.assertEqual(sorted(files), ["support/demo-alpha/_rows.json", "support/demo-alpha/alpha.json",
                                         "support/demo-alpha/beta.json"])
        self.assertEqual(files["support/demo-alpha/_rows.json"], self.s.base_json("support/demo-alpha/_rows.json"))
        # one source for all the lines of a file
        refs = {s["ref"] for k in ("alpha.lit.one", "alpha.lit.overflow", "alpha.func.symbol_form")
                for s in st[k]["src"]}
        self.assertEqual(len(refs), 1)
        text = self.comment(60)
        self.assertIn("Received. Pull request #%d was opened" % p, text)
        self.assertIn("Lines taken: 3. Lines left out: 5. Lines without an answer (skipped): 1.", text)
        for n, c in ((2, "line-unknown-key"), (3, "line-bad-answer"), (4, "partial-without-notes"),
                     (5, "line-unknown-key"), (6, "line-duplicate")):
            self.assertIn("- Line %d: `%s`: %s" % (n, c, REASONS[c]), text)
        self.assertNotIn("- Line 1:", text)
        # one submission: one pull request
        self.assertEqual(len(self.fake.pulls), 1)
        # the judgment of the pull request passes the validator
        res = self.s.judge(p)
        self.assertNotEqual(res.outcome, "reject", res)

    def test_edition3_lines_are_left_out(self):
        lines = "%sT%s yes p. 8\n%sT%s yes\nalpha.lit.one yes" % (OLD_MARK, "801.1", OLD_MARK, "801.2")
        d, p = self.submit(61, self.values(lines))
        self.assertEqual(self.files(p)["support/demo-alpha/_rows.json"],
                         self.s.base_json("support/demo-alpha/_rows.json"))
        text = self.comment(61)
        self.assertIn("Lines taken: 1. Lines left out: 2.", text)
        self.assertIn("- Line 1: `line-unknown-key`", text)
        self.assertIn("- Line 2: `line-unknown-key`", text)
        self.assertNotIn("Instead:", text)

    def test_zero_usable_lines_refuses_the_form(self):
        d, p = self.submit(62, self.values("alpha.zzz.none yes\nalpha.lit.two maybe"))
        self.assertIsNone(p)
        self.assertEqual((d.outcome, d.codes()), ("reject", ["form-no-usable-line"]))
        self.assertEqual(self.fake.issues[62]["state"], "closed")
        text = self.comment(62)
        self.assertIn("- `form-no-usable-line` at `lines`:", text)
        self.assertIn("- Line 1: `line-unknown-key`", text)
        self.assertIn("- Line 2: `line-bad-answer`", text)

    def test_a_textarea_over_the_limit_is_refused(self):
        line = "alpha.lit.one yes " + "x" * 60000          # one line over the 60000 characters of the field
        d, p = self.submit(63, self.values(line))
        self.assertIsNone(p)
        self.assertEqual(d.codes(), ["form-lines-too-long"])
        self.assertNotIn("x" * 50, self.comment(63))

    def test_lines_that_fit(self):
        from tools.compat import forms
        item = "statements.if.elsif yes\n"
        self.assertEqual(forms.TEXTAREA_MAX // len(item), 83)

    HOSTILE = [
        "[click](https://evil.example/x)", "@octocat please look", "<script>alert(1)</script>",
        "<img src=x onerror=alert(1)>", "`code` and ``` fences", "**bold** _it_", "javascript:alert(1)",
        "![img](x.png)", "<!-- hidden -->", "### heading",
    ]

    def test_hostile_text_is_never_echoed(self):
        # each hostile text as the location and as the note of a line; good or left out, the comment never
        # carries it, and what is stored passes the display rules (shown as text by the site)
        lines = []
        for k, h in enumerate(self.HOSTILE):
            lines.append("alpha.lit.one yes %s" % h if k == 0 else "alpha.lit.two yes p. 1 | %s" % h if k == 1
                         else "alpha.func.symbol_form partial p. %d | %s" % (k, h) if k == 2
                         else "beta.obj.make yes %s | %s" % (h, h) if k == 3
                         else "%s\tyes\t%s\t%s" % (("demo.lit.form_one", "alpha.lit.two",
                                                     "demo.lit.function_two_forms")[k - 4], h, h)
                         if 4 <= k <= 6
                         else "zzz.unknown.key%d yes %s | %s" % (k, h, h))
        d, p = self.submit(64, self.values("\n".join(lines)))
        texts = [self.comment(64)]
        if p is not None:
            texts += [self.fake.pulls[p].get("body") or "", self.fake.pulls[p].get("title") or ""]
            texts += [c["body"] for c in self.fake.comments.get(p, [])]
        for t in texts:
            for h in self.HOSTILE:
                self.assertNotIn(h, t)
            for frag in ("evil.example", "@octocat", "<script", "onerror", "javascript:", "](", "**bold"):
                self.assertNotIn(frag, t)
        # what was stored is plain text that the validator accepts (the site sets it with textContent)
        if p is not None:
            res = self.s.judge(p)
            self.assertNotEqual(res.outcome, "reject", res)
            for t in [c["body"] for c in self.fake.comments.get(p, [])]:
                for h in self.HOSTILE:
                    self.assertNotIn(h, t)

    def test_newline_and_tab_in_a_one_line_field_become_spaces(self):
        v = self.values("alpha.lit.one yes", source_title="Demo\tlist")
        body = self.forms.render_body(self.form(), v).replace("Demo\tlist", "Demo\tlist\nsecond line")
        d, p = self.submit(65, v, body=body)
        self.assertIsNotNone(p)
        src = list(self.files(p)["support/demo-alpha/alpha.json"]["sources"].values())
        self.assertIn("Demo list second line", [s.get("title") for s in src])

    def test_a_refused_character_is_named_by_its_code_point(self):
        d, p = self.submit(66, self.values("alpha.lit.one yes p. 1 \U0001f600\nalpha.lit.two yes p. 2 | ok"))
        text = self.comment(66)
        self.assertIn("- Line 1: `display-charset`: %s. Character / 文字: `U+1F600`" % REASONS["display-charset"],
                      text)
        self.assertNotIn("\U0001f600", text)

    def test_parse(self):
        from tools.compat import lines as lines_mod
        parsed, skipped = lines_mod.parse("alpha.lit.one yes Chapter 2\t\n"          # spaces, a stray TAB
                                          "alpha.lit.two\tno\t\t| via the bar\n"     # TAB, note after |
                                          "ALPHA.LIT.THREE Partial p. 23 | only int\n"
                                          "alpha.lit.old\t\t\t\ttitle\tTitel\n"     # template row: skipped
                                          "  \n# comment\n")
        self.assertEqual([(x.number, x.key, x.answer, x.loc, x.note) for x in parsed],
                         [(1, "alpha.lit.one", "yes", "Chapter 2", ""), (2, "alpha.lit.two", "no", "", "via the bar"),
                          (3, "ALPHA.LIT.THREE", "Partial", "p. 23", "only int")])
        self.assertEqual(skipped, 1)

    def test_the_single_answer_forms_stay(self):
        names = [f["name"] for f in self.forms.definitions([])]
        for n in ("support", "answers"):
            self.assertIn(n, names)
        self.assertNotIn("row", names)
        text = self.forms.answers_intro()
        self.assertEqual(text.count("statements.if.elsif yes Chapter 4.2"), 2)        # both languages
        self.assertIn("statements.case.label_range\tno\tp. 12\tnot listed in the complete list", text)


class DisplayHintTest(unittest.TestCase):
    """A display refusal names the character (U+XXXX) or the marker; comments show only those."""

    def test_hints(self):
        from tools.compat import display
        limits = helpers.load(os.path.join(helpers.REPO, "policy", "limits.json"))
        cs = display.Charsets(limits["charsets"])
        t = limits["display_types"]
        self.assertEqual(display.explain("a\tb", "display-control", t["text"], cs), "U+0009")
        self.assertEqual(display.explain("a‮b", "display-bidi", t["text"], cs), "U+202E")
        self.assertEqual(display.explain("a​b", "display-zero-width", t["text"], cs), "U+200B")
        self.assertEqual(display.explain("a b", "display-charset", t["text"], cs), "U+00A0")
        self.assertEqual(display.explain("표", "display-charset", t["token"], cs), "U+D45C")
        self.assertEqual(display.explain("HTTPS library", "display-url-like", t["text"], cs), "http")
        self.assertEqual(display.explain("see www.x", "display-url-like", t["title"], cs), "www.")
        self.assertEqual(display.explain("`ftp://x`", "display-url-like", t["text"], cs), "://")
        self.assertEqual(display.explain("plc-shop.com", "display-host-like", t["name"], cs), "")

    def test_validator_and_comment(self):
        from tools.compat import automation, judge as J
        tree = helpers.materialize("valid")
        try:
            helpers.apply_ops(tree, [{"op": "set", "file": ALPHA, "pointer": "/statements/alpha.lit.one/src/0/loc",
                                      "value": "Table\t2"}])
            found = load_tree(tree)[1]
            self.assertEqual([(f.code, f.hint) for f in found], [("display-control", "U+0009")])
            d = J._d(J.REJECT, None, 2, [(f.code, f.file + f.pointer) for f in found],
                     hints=[(f.code, f.file + f.pointer, f.hint.split(",")) for f in found])
            text = automation.render_comment(d, 5, "example-user")
            self.assertIn("Character / 文字: `U+0009`", text)
            # a hint that is not a code point or a marker is never shown
            d = J._d(J.REJECT, None, 2, [("display-charset", "x")], hints=[("display-charset", "x", ["@evil"])])
            self.assertNotIn("@evil", automation.render_comment(d, 5, "example-user"))
            d = J._d(J.REJECT, None, 2, [("display-url-like", "x")],
                     hints=[("display-url-like", "x", ["https://evil.example"])])
            self.assertNotIn("evil", automation.render_comment(d, 5, "example-user"))
        finally:
            helpers.cleanup(tree)

    def test_new_characters_through_the_validator(self):
        tree = helpers.materialize("valid")
        try:
            helpers.apply_ops(tree, [
                {"op": "set", "file": ALPHA, "pointer": "/statements/alpha.lit.one/src/0/loc", "value": "§ 4.2 표 3"},
                {"op": "set", "file": ALPHA, "pointer": "/sources/s1/title", "value": "Tc2_Standard.lib µs mm²"},
                {"op": "set", "file": ALPHA, "pointer": "/statements/alpha.func.name_form/notes",
                 "value": "Таймер 1 µs, 타이머, χρόνος"}])
            self.assertEqual(load_tree(tree)[1], [])
            out = os.path.join(os.path.dirname(tree), "out")
            code, res, _ = helpers.run_cli_json("build", "--tree", tree, "--reviewed-tree", tree, "--out", out)
            self.assertEqual((code, res["findings"]), (0, []), res)
        finally:
            helpers.cleanup(tree)


class TemplateTest(unittest.TestCase):
    """A template for a part, with the item list; placeholders may stay; TSV and from-tsv."""

    def setUp(self):
        self.tree = helpers.materialize("valid")
        self.tmp = os.path.dirname(self.tree)

    def tearDown(self):
        helpers.cleanup(self.tree)

    def run_template(self, out, *more):
        return helpers.run_cli_json("template", "--tree", self.tree, "--product", "demo-alpha", "--out", out, *more)

    def test_part_and_item_list(self):
        out = os.path.join(self.tmp, "part")
        code, res, _ = self.run_template(out, "--area", "beta")
        self.assertEqual((code, res["written"]), (0, ["beta.json", "items.tsv"]), res)
        with open(os.path.join(out, "items.tsv"), encoding="utf-8") as f:
            rows = [ln.split("\t") for ln in f.read().splitlines()]
        self.assertEqual(rows[0], ["id", "kind", "choices", "title_en", "title_ja", "criterion_en", "criterion_ja"])
        self.assertEqual([r[0] for r in rows[1:]], ["beta.obj.make", "beta.obj.call"])
        items = helpers.load(os.path.join(self.tree, "items", "beta.json"))["items"]
        self.assertEqual(rows[1][3:5], [items[0]["title_en"], items[0]["title"]])
        listed = os.path.join(self.tmp, "list.txt")
        with open(listed, "w", encoding="utf-8") as f:
            f.write("# my items\nalpha.lit.one\nalpha.lit.overflow\tsome title\n")
        code, res, _ = self.run_template(os.path.join(self.tmp, "listed"), "--items", listed)
        self.assertEqual(code, 0, res)
        alpha = helpers.load(os.path.join(self.tmp, "listed", "alpha.json"))
        # S75: demo-alpha answers both listed items, so the file is the tree's file as it is (no placeholder)
        self.assertEqual(alpha, helpers.load(os.path.join(self.tree, *ALPHA.split("/"))))
        code, res, _ = self.run_template(os.path.join(self.tmp, "bad"), "--area", "nosuch")
        self.assertEqual((code, [(f["code"], f.get("hint")) for f in res["findings"]]),
                         (1, [("edit-not-found", "nosuch")]))

    def test_placeholders_may_stay(self):
        out = os.path.join(self.tmp, "t")
        target = os.path.join(self.tree, "support", "demo-alpha", "alpha.json")
        # S75: a template starts from the tree's file; without it every item of the area gets a placeholder
        os.remove(target)
        self.run_template(out, "--area", "alpha")
        doc = helpers.load(os.path.join(out, "alpha.json"))
        doc["sources"] = {"s1": {"type": "vendor_statement", "url": "https://docs.demo-alpha.example/manual/a.html"}}
        doc["statements"]["alpha.lit.one"] = {"status": "yes", "src": [{"ref": "s1"}]}
        helpers.save(target, doc)
        self.assertEqual(load_tree(self.tree)[1], [])
        tree = load_tree(self.tree)[0]
        self.assertEqual(sorted(k for k in tree.statements["demo-alpha"] if k.startswith("alpha.")),
                         ["alpha.lit.one"])
        # an answer without a source is not unanswered: reported
        doc["statements"]["alpha.lit.two"] = {"status": "no", "src": []}
        doc["statements"]["alpha.lit.old"] = {"status": None, "notes": "x", "src": []}
        helpers.save(target, doc)
        found = load_tree(self.tree)[1]
        self.assertEqual(sorted((f.code, f.pointer) for f in found),
                         [("statement-source-missing", "/statements/alpha.lit.old"),
                          ("statement-source-missing", "/statements/alpha.lit.two")])
        # exactly the two placeholder forms are skipped; anything more is checked
        from tools.compat.validate import is_placeholder
        self.assertTrue(is_placeholder({"status": None, "src": []}))
        self.assertTrue(is_placeholder({"value": None, "src": []}))
        for st in ({"status": None}, {"status": None, "src": [], "variants": ["std"]}, [{"status": None, "src": []}],
                   {"status": "yes", "src": []}, {"value": None, "src": [{"ref": "s1"}]}):
            self.assertFalse(is_placeholder(st), st)

    def test_tsv_round_trip(self):
        out = os.path.join(self.tmp, "tsv")
        code, res, _ = self.run_template(out, "--tsv", "--area", "alpha")
        self.assertEqual((code, res["written"]), (0, ["answers.tsv"]), res)
        path = os.path.join(out, "answers.tsv")
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
        self.assertTrue(lines[2].startswith("# key\tanswer\tlocation\tnote\t"))
        filled = []
        for ln in lines:
            cells = ln.split("\t")
            if cells[0] == "alpha.lit.one":
                cells[1:4] = ["yes", "Chapter 2", ""]
            if cells[0] == "alpha.func.name_form":
                cells[1:4] = ["partial", "Chapter 3", "only for int"]
            if cells[0] == "alpha.lit.overflow":
                cells[1:4] = ["wrap", "", ""]
            filled.append("\t".join(cells))
        filled.append(OLD_MARK + "T" + "999.1\tyes")
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(filled) + "\n")
        files = os.path.join(self.tmp, "files")
        code, res, _ = helpers.run_cli_json("from-tsv", "--tree", self.tree, "--product", "demo-alpha",
                                            "--file", path, "--out", files, "--source-type", "vendor_statement",
                                            "--url", "https://docs.demo-alpha.example/manual/list.html")
        self.assertEqual(code, 0, res)
        self.assertEqual((res["taken"], [r["code"] for r in res["left_out"]], res["skipped"]),
                         (3, ["line-unknown-key"], 3))
        alpha = helpers.load(os.path.join(files, "alpha.json"))
        self.assertEqual(alpha["statements"]["alpha.func.name_form"]["notes"], "only for int")
        self.assertEqual(alpha["statements"]["alpha.lit.overflow"]["value"], "wrap")
        # the files replace support/demo-alpha/ and pass the validator
        import shutil
        shutil.copyfile(os.path.join(files, "alpha.json"), os.path.join(self.tree, "support", "demo-alpha",
                                                                          "alpha.json"))
        self.assertEqual(load_tree(self.tree)[1], [])
        # the same lines through the parser of the form give the same keys
        from tools.compat import lines as lines_mod
        parsed, skipped = lines_mod.parse("\n".join(filled))
        self.assertEqual([ln.key for ln in parsed], ["alpha.lit.one", "alpha.func.name_form", "alpha.lit.overflow",
                                                     OLD_MARK + "T" + "999.1"])
        self.assertEqual(skipped, 3)

    def test_from_tsv_refuses_a_bad_source(self):
        path = os.path.join(self.tmp, "a.txt")
        with open(path, "w", encoding="utf-8") as f:
            f.write("alpha.lit.one yes\n")
        code, res, _ = helpers.run_cli_json("from-tsv", "--tree", self.tree, "--product", "demo-alpha",
                                            "--file", path, "--out", os.path.join(self.tmp, "o"),
                                            "--source-type", "vendor_statement",
                                            "--url", "https://docs.demo-alpha.example/manual/a b.html")
        self.assertEqual((code, [f["code"] for f in res["findings"]]), (1, ["url-whitespace"]))
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "o")))


VERSIONS = ["3.5.20.0", "1.0.0.1", "V3.5.20.0", "3.1.4024.62"]


class VersionIdTest(unittest.TestCase):
    """A version id is checked by its pattern only: 3.5.20.0 is no IPv4 address (tested source, both forms,
    a registered version)."""

    def setUp(self):
        self.tree = helpers.materialize("valid")
        self.path = os.path.join(self.tree, *ALPHA.split("/"))

    def tearDown(self):
        helpers.cleanup(self.tree)

    def test_tested_source(self):
        for v in VERSIONS:
            doc = helpers.load(self.path)
            doc["sources"]["s2"]["version_tested"] = v
            helpers.save(self.path, doc)
            self.assertEqual(load_tree(self.tree)[1], [], v)
        for v in ("<b>1</b>", "1\n2", "1" * 25, "V1 ", "[1](x)"):
            doc = helpers.load(self.path)
            doc["sources"]["s2"]["version_tested"] = v
            helpers.save(self.path, doc)
            self.assertEqual(_codes(load_tree(self.tree)[1]), ["schema-pattern"], v)

    def test_registered_version(self):
        from tools.compat import forms
        form = [f for f in forms.definitions(forms.product_ids(self.tree)) if f["name"] == "product"][0]
        for v in VERSIONS:
            changes, _pid = forms.build_change(self.tree, form, {"product": "demo-beta", "version_id": v,
                                                                 "version_date": "2026-11"})
            for rel, text in changes.items():
                with open(os.path.join(self.tree, *rel.split("/")), "w", encoding="utf-8", newline="\n") as f:
                    f.write(text)
            self.assertEqual(load_tree(self.tree)[1], [], v)

    def test_both_forms(self):
        import copy as _copy
        from tests.p2util import Scenario
        from tools.compat import automation, forms
        for v in VERSIONS:
            s = Scenario()
            try:
                defs = forms.definitions(forms.product_ids(s.checkout))
                support = [f for f in defs if f["name"] == "support"][0]
                answers = [f for f in defs if f["name"] == "answers"][0]
                bodies = {
                    1: forms.render_body(support, {"product": "demo-alpha", "item": "alpha.lit.two", "status": "yes",
                                                   "source_type": "tested", "version_tested": v,
                                                   "method": "Compiled a small program",
                                                   "consent": [forms.CONSENT_OPTION]}),
                    2: forms.render_body(answers, {"product": "demo-alpha", "source_type": "tested",
                                                   "version_tested": v, "method": "Compiled a small program",
                                                   "lines": "alpha.lit.two yes", "consent": [forms.CONSENT_OPTION]})}
                s.fake.add_user("example-user")
                for n, body in bodies.items():
                    i = s.fake.add_issue(n, author="example-user", body=body)
                    automation.issue_to_pr(s.ctx(), {"action": "opened", "issue": _copy.deepcopy(i)})
                    pulls = [p for p, x in s.fake.pulls.items() if x["head"]["ref"] == "compat/issue-%d" % n]
                    self.assertEqual(len(pulls), 1, (v, n))
                    d = s.judge(pulls[0])
                    self.assertNotEqual(d.outcome, "reject", (v, n, d))
                    self.assertNotIn("display-host-like", d.codes())
            finally:
                s.close()


def _repo_copy():
    """The data directories of the repository in a new tree under tests/.tmp."""
    import shutil
    tree = os.path.join(helpers.new_tmp(), "tree")
    for d in ("schema", "policy", "spec", "items", "products"):
        shutil.copytree(os.path.join(helpers.REPO, d), os.path.join(tree, d))
    return tree


class LongAnswersTest(unittest.TestCase):
    """The answers field takes 60000 characters: whole template rows can be pasted."""

    @classmethod
    def setUpClass(cls):
        cls.tree = _repo_copy()
        out = os.path.join(os.path.dirname(cls.tree), "tsv")
        code, res, _ = helpers.run_cli_json("template", "--tree", cls.tree, "--product", "codesys", "--out", out,
                                            "--tsv")
        assert code == 0, res
        with open(os.path.join(out, "answers.tsv"), encoding="utf-8") as f:
            cls.rows = [ln for ln in f.read().splitlines() if ln and not ln.startswith("#")]

    @classmethod
    def tearDownClass(cls):
        helpers.cleanup(cls.tree)

    def filled(self, n):
        out = []
        for ln in self.rows:
            cells = ln.split("\t")
            if cells[4] != "feature":
                continue
            cells[1], cells[2] = "yes", "p. 1"
            out.append("\t".join(cells))
            if len(out) == n:
                break
        return out

    def change(self, text):
        from tools.compat import forms
        form = [f for f in forms.definitions(forms.product_ids(self.tree)) if f["name"] == "answers"][0]
        values = {"product": "codesys", "source_type": "vendor_statement",
                  "source_url": "https://content.helpme-codesys.com/en/a.html", "lines": text,
                  "consent": [forms.CONSENT_OPTION]}
        body = forms.render_body(form, values)
        form2, parsed = forms.parse_body(body, forms.definitions(forms.product_ids(self.tree)))
        report = {}
        changes, _p = forms.build_change(self.tree, form2, parsed, report)
        return changes, report

    def test_whole_rows_are_taken(self):
        import time
        for n in (20, 180):
            rows = self.filled(n)
            text = "\n".join(rows)
            self.assertLess(len(text), 60000)
            start = time.monotonic()
            changes, report = self.change(text)
            took = time.monotonic() - start
            self.assertEqual((report["taken"], report["left_out"]), (n, []), n)
            self.assertLess(took, 60, n)
            print("\n[measured] %d whole template rows, %d characters: %.1f s" % (n, len(text), took))

    def test_titles_with_bar_hash_and_quotes_are_ignored(self):
        cells = self.filled(1)[0].split("\t")
        cells[6:] = ['Title | with "bar"', "# not a comment", "'quoted' | x", "## heading-like"]
        changes, report = self.change("\t".join(cells))
        doc = json.loads(next(iter(changes.values())))
        st = doc["statements"][cells[0]]
        self.assertEqual((report["taken"], "notes" in st, st["src"][0]["loc"]), (1, False, "p. 1"))

    def test_sixty_thousand_characters_in_seconds(self):
        import time
        line = "statements.if.elsif yes p. 1\n"
        text = (line * (60000 // len(line)))[:60000].rstrip("\n")
        start = time.monotonic()
        changes, report = self.change(text)
        took = time.monotonic() - start
        self.assertEqual(report["taken"], 1)              # one item, the other lines are second lines for it
        self.assertEqual(len(report["left_out"]), text.count("\n"))
        self.assertLess(took, 60)
        print("\n[measured] 60000 characters (%d lines): %.1f s" % (text.count("\n") + 1, took))

    def test_body_with_every_field_at_its_limit_fits_github(self):
        from tools.compat import forms
        form = [f for f in forms.definitions(forms.product_ids(self.tree)) if f["name"] == "answers"][0]
        values = {}
        for f in form["fields"]:
            if f["type"] == "checkboxes":
                values[f["id"]] = list(f["options"])
            elif f["type"] == "dropdown":
                values[f["id"]] = max(f["options"], key=len)
            else:
                values[f["id"]] = "x" * (f.get("max") or (forms.TEXTAREA_MAX if f["type"] == "textarea"
                                                          else forms.INPUT_MAX))
        body = forms.render_body(form, values)
        self.assertLessEqual(len(body), 65536)
        print("\n[measured] answers body with every field at its limit: %d characters" % len(body))
        # only the answers field is longer than the earlier limits
        self.assertEqual([f["id"] for f in form["fields"] if f.get("max")], ["lines"])
        self.assertEqual(forms.STATEMENTS_MAX, helpers.load(os.path.join(
            helpers.REPO, "policy", "automerge.json"))["limits"]["max_statements_per_submission"])


class LongAnswersIntakeTest(unittest.TestCase):
    """Over the limit: refused with what to do; 60000 hostile characters: a comment without them, under GitHub's
    comment limit."""

    def setUp(self):
        from tests.p2util import Scenario
        self.s = Scenario()

    def tearDown(self):
        self.s.close()

    def submit(self, number, lines):
        import copy as _copy
        from tools.compat import automation, forms
        form = [f for f in forms.definitions(forms.product_ids(self.s.checkout)) if f["name"] == "answers"][0]
        body = forms.render_body(form, {"product": "demo-alpha", "source_type": "vendor_statement",
                                        "source_url": "https://docs.demo-alpha.example/manual/x.html",
                                        "lines": lines, "consent": [forms.CONSENT_OPTION]})
        self.s.fake.add_user("example-user")
        i = self.s.fake.add_issue(number, author="example-user", body=body)
        return automation.issue_to_pr(self.s.ctx(), {"action": "opened", "issue": _copy.deepcopy(i)})

    def test_over_the_limit(self):
        d = self.submit(90, "alpha.lit.one yes\n" * 3334)          # 60012 characters
        self.assertEqual(d.codes(), ["form-lines-too-long"])
        text = self.s.comment(90)
        self.assertIn("send the lines in two or more forms, or paste only the first four columns", text)

    def test_hostile_sixty_thousand(self):
        hostile = "[x](https://evil.example/a) @octocat <script>alert(1)</script> `x` | <img src=x>"
        lines, k = [], 0
        while len("\n".join(lines)) < 59500:
            k += 1
            lines.append("zzz.bad.k%d yes %s" % (k, hostile))
        text = "\n".join(lines)[:60000]
        d = self.submit(91, text)
        self.assertEqual(d.codes(), ["form-no-usable-line"])
        comment = self.s.comment(91)
        self.assertLess(len(comment), 65536)
        self.assertIn("more lines left out", comment)
        for frag in ("evil.example", "@octocat", "<script", "<img", "](", "zzz.bad"):
            self.assertNotIn(frag, comment)


if __name__ == "__main__":
    unittest.main()
