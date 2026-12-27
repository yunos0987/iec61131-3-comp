"""The owner's decisions of 2026-11-18 and the page-proposal form.

An unfavourable change backed by a weaker source merges automatically (rule 6;
policy/automerge.json unfavourable_weaker_source = auto). The large changes of an
existing product merge automatically (rule 7; product_changes switches). Both stay
switchable back to hold; every such merge is marked unreviewed and named in the
review list. The rows of add, sub, mul and div on durations and dates carry the name / symbol aspects.
"""

import os
import shutil
import unittest

from tests import helpers
from tests.p2util import Scenario, jbytes, limited
from tools.compat import automation, build as build_mod, collect, derive, forms
from tools.compat import judge as J
from tools.compat.validate import load_tree

ALPHA = "support/demo-alpha/alpha.json"
BETA = "support/demo-alpha/beta.json"
BETA_ALPHA = "support/demo-beta/alpha.json"
PRODUCT = "products/demo-alpha.json"
LARGE_KEYS = ("statements_deleted", "file_deleted", "version_removed", "url_changed", "variants_changed")


def switch(**values):
    """Policy edit: product_changes / unfavourable_weaker_source switches set to the given values."""
    def fn(doc):
        for k, v in values.items():
            if k == "unfavourable_weaker_source":
                doc[k] = v
            else:
                doc["product_changes"][k] = v
    return {"automerge": fn}


def weaker(doc):
    # yes backed by a manual -> no backed by a tested source: unfavourable and weaker (row 6)
    doc["statements"]["alpha.func.symbol_form"] = {"status": "no", "src": [{"ref": "s2"}]}


def _no_statements(doc):
    for k in list(doc["statements"]):
        doc["statements"][k] = {"status": "no", "src": [{"ref": "s1"}]}
    for k in ("alpha.func.name_form", "alpha.func.symbol_form", "alpha.lit.old"):
        doc["statements"][k] = {"status": "no", "src": [{"ref": "s1"}]}
    doc["statements"]["alpha.lit.overflow"] = {"value": "wrap", "src": [{"ref": "s1"}]}


class PolicyDefaultsTest(unittest.TestCase):
    def test_repository_policy_has_the_decided_defaults(self):
        doc = helpers.load(os.path.join(helpers.REPO, "policy", "automerge.json"))
        self.assertEqual(doc["unfavourable_weaker_source"], "auto")
        for k in LARGE_KEYS:
            self.assertEqual(doc["product_changes"][k], "auto", k)
        self.assertEqual(doc["limits"]["max_deleted_statements"], 5)
        self.assertEqual(sorted(J.LARGE_SWITCH.values()), sorted(LARGE_KEYS))


class _Case(unittest.TestCase):
    def judge(self, changes, policy=None, edits=None, number=1, author="example-user", merge=False):
        s = Scenario(policy=policy, edits=edits)
        try:
            s.pr(number, changes(s), author=author)
            d = s.judge(number, merge=merge)
            # the squash commit message as GitHub writes it: title, blank line, message
            msg = [c[2]["commit_title"] + "\n\n" + c[2]["commit_message"] for c in s.fake.mutating()
                   if c[1].endswith("/pulls/%d/merge" % number)]
            return d, (msg[0] if msg else None)
        finally:
            s.close()


class Decision2Test(_Case):
    """Rule 6: weaker-source changes merge automatically with the switch on auto."""

    def test_weaker_source_auto_merges_and_hold_holds(self):
        changes = lambda s: {ALPHA: s.edited(ALPHA, weaker)}       # noqa: E731
        d, msg = self.judge(changes, merge=True)
        self.assertEqual((d.outcome, d.row, d.unfavourable, d.weaker), ("merge", 11, 1, 1), d)
        self.assertIn("Compat-Weaker-Source: 1\n", msg)
        self.assertIn("Compat-Unfavourable: demo-alpha 1\n", msg)
        tr = collect.automation_trailers(msg)                      # the message is still counted for the day
        self.assertEqual(tr["unfavourable"], [("demo-alpha", 1)])
        # the switch holds an account other than a person's (p2util.limited)
        d, _ = self.judge(changes, policy=limited(switch(unfavourable_weaker_source="hold")))
        self.assertEqual((d.outcome, d.kind, d.row, d.codes()), ("hold", "owner-review", 6,
                                                                  ["unfavourable-weaker-source"]), d)

    def test_daily_cap_stops_the_21st_weaker_source_change(self):
        # the per-product limit applies to an account other than a person's (p2util.limited)
        for already, expect in ((19, "merge"), (20, "hold")):
            s = Scenario(policy=limited())
            try:
                s.fake.add_day_commit("Compat data: submission #5 (demo-alpha)\n\nMerged.\n\nCompat-Submission: 5\n"
                                      "Compat-Product: demo-alpha\n"
                                      "Compat-Unfavourable: demo-alpha %d\nCompat-Weaker-Source: %d\n"
                                      % (already, already), merged_pull=5)
                s.pr(90, {ALPHA: s.edited(ALPHA, weaker)})
                d = s.judge(90)
                self.assertEqual(d.outcome, expect, (already, d))
                if expect == "hold":
                    self.assertEqual((d.kind, d.row), ("temporary", 9))
                    self.assertIn("unfavourable-daily-limit", d.codes())
            finally:
                s.close()

    def test_merged_weaker_change_is_unreviewed_and_in_the_review_list(self):
        base = helpers.materialize("valid")
        cur = helpers.materialize("valid")
        try:
            p = os.path.join(cur, *ALPHA.split("/"))
            doc = helpers.load(p)
            weaker(doc)
            helpers.save(p, doc)
            out = os.path.join(os.path.dirname(cur), "out")
            build_mod.build(cur, base, out)
            sec = helpers.load(os.path.join(out, "v1", "sections", "index", "alpha.func.json"))
            self.assertIs(sec["support"]["demo-alpha"]["alpha.func.symbol_form"]["unreviewed"], True)
            self.assertIs(sec["support"]["demo-alpha"]["alpha.func.name_form"]["unreviewed"], False)
            text = automation.review_queue_text(cur, base)
            self.assertIn("## demo-alpha\n", text)
            self.assertIn("- unfavourable, weaker source: `alpha.func.symbol_form`", text)
        finally:
            helpers.cleanup(base)
            helpers.cleanup(cur)


class Decision3Test(_Case):
    """Rule 7: each large change automatic with its switch on auto, held with its previous code on hold."""

    @staticmethod
    def _delete_six(s):
        def f(doc):
            for k in sorted(doc["statements"])[:6]:
                del doc["statements"][k]
        return {BETA_ALPHA: s.edited(BETA_ALPHA, f)}

    @staticmethod
    def _version_removed(s):
        def f(doc):
            doc["versions"] = doc["versions"][1:]

        def g(doc):
            doc["statements"]["alpha.lit.one"].pop("version_added")
            doc["statements"]["alpha.lit.old"].pop("version_added")
        return {PRODUCT: s.edited(PRODUCT, f), ALPHA: s.edited(ALPHA, g)}

    @staticmethod
    def _url(url):
        def changes(s):
            def f(doc):
                doc["url"] = url
            return {PRODUCT: s.edited(PRODUCT, f)}
        return changes

    @staticmethod
    def _variants(s):
        def f(doc):
            doc["variants"][1]["name"] = "Lite edition"
        return {PRODUCT: s.edited(PRODUCT, f)}

    CASES = [
        ("statements_deleted", "statements-deleted", _delete_six.__func__, {BETA_ALPHA: _no_statements}),
        ("file_deleted", "file-deleted", lambda s: {BETA: None}, None),
        ("version_removed", "version-removed", _version_removed.__func__, None),
        ("url_changed", "product-url-changed",
         _url.__func__("https://docs.demo-alpha.example/manual/other.html"), None),
        ("variants_changed", "product-variants-changed", _variants.__func__, None),
    ]

    def test_each_large_change_auto_and_hold(self):
        for key, code, changes, edits in self.CASES:
            d, msg = self.judge(changes, edits=edits, merge=True)
            self.assertEqual((d.outcome, d.row), ("merge", 11), (key, d))
            self.assertIn(code, d.large, key)
            self.assertIn("Compat-Large-Change: %s\n" % code, msg, key)
            self.assertIsNotNone(collect.automation_trailers(msg), key)
            # held for an account other than a person's (p2util.limited; the switch of deleted statements does not
            # apply to a person's account, tests/test_d33_trust_based.py)
            d, _ = self.judge(changes, edits=edits, policy=limited(switch(**{key: "hold"})))
            self.assertEqual((d.outcome, d.kind, d.row), ("hold", "owner-review", 7), (key, d))
            self.assertIn(code, d.codes(), key)

    def test_url_on_an_unlisted_host_follows_the_switch(self):
        # an unlisted host no longer holds (rule 5 is not used); the url_changed switch decides as for any url
        changes = self._url("https://docs.other.example/plc/index.html")
        d, _ = self.judge(changes)
        self.assertEqual((d.outcome, d.row), ("merge", 11), d)
        self.assertIn("product-url-changed", d.large)
        d, _ = self.judge(changes, policy=switch(url_changed="hold"))
        self.assertEqual((d.outcome, d.kind, d.row), ("hold", "owner-review", 7), d)

    def test_unclassified_change_waits_in_both_settings(self):
        def changes(s):
            def f(doc):
                doc["based_on"] = "demo-beta"
            return {PRODUCT: s.edited(PRODUCT, f)}
        hold_all = switch(**{k: "hold" for k in LARGE_KEYS})
        for policy in (None, hold_all):
            d, _ = self.judge(changes, policy=policy)
            self.assertEqual((d.outcome, d.row, d.codes()), ("hold", 12, ["change-unclassified"]), d)

    def test_large_changes_are_named_in_the_review_list(self):
        base = helpers.materialize("valid")
        cur = helpers.materialize("valid")
        try:
            os.remove(os.path.join(cur, *BETA.split("/")))
            os.remove(os.path.join(cur, *ALPHA.split("/")))          # 6 statements removed (limit 5)
            p = os.path.join(cur, *PRODUCT.split("/"))
            doc = helpers.load(p)
            doc["url"] = "https://docs.demo-alpha.example/manual/other.html"
            doc["variants"][1]["name"] = "Lite edition"
            doc["versions"] = doc["versions"][1:]
            helpers.save(p, doc)
            text = automation.review_queue_text(cur, base)
            for line in ("- large change `file-deleted`: `support/demo-alpha/alpha.json`",
                         "- large change `file-deleted`: `support/demo-alpha/beta.json`",
                         "- large change `product-url-changed`: `products/demo-alpha.json`",
                         "- large change `product-variants-changed`: `products/demo-alpha.json`",
                         "- large change `version-removed`: `products/demo-alpha.json`",
                         "- large change `statements-deleted`: `7 statements`",
                         "- removed `alpha.lit.one`"):
                self.assertIn(line, text)
        finally:
            helpers.cleanup(base)
            helpers.cleanup(cur)


class Decision3NegativeTest(_Case):
    """What the switches of rule 7 do not change."""

    def test_protected_paths_wait_with_every_switch_on_auto(self):
        paths = {"items/alpha.json": None, "spec/rows.json": None, "policy/automerge.json": None,
                 "tools/compat/x.py": b"x = 1\n", ".github/workflows/x.yml": b"x: 1\n", "docs/x.md": b"x\n",
                 "README.md": b"x\n", "schema/x.json": b"{}\n", "tests/x.py": b"x = 1\n"}
        s = Scenario()
        try:
            for n, (path, data) in enumerate(sorted(paths.items()), start=1):
                if data is None:                           # same JSON value, one more trailing line
                    data = jbytes(s.base_json(path)) + b"\n"
                s.pr(n, {path: data}, author="example-u%d" % n)
                d = s.judge(n)
                self.assertEqual((d.outcome, d.kind, d.row), ("hold", "owner-review", 4), (path, d))
                self.assertIn("path-owner-review", d.codes(), path)
        finally:
            s.close()

    def test_deleting_a_product(self):
        # only the product file: its support files still refer to it -> rejected by validation
        d, _ = self.judge(lambda s: {"products/demo-beta.json": None})
        self.assertEqual((d.outcome, d.row), ("reject", 2), d)
        self.assertIn("ref-unknown-product", d.codes())
        # the product file and all its support files: a large change (file-deleted) that merges with the
        # switch on auto and is listed for the owner; held with the switch on hold
        both = lambda s: {"products/demo-beta.json": None, BETA_ALPHA: None}      # noqa: E731
        d, msg = self.judge(both, merge=True)
        self.assertEqual((d.outcome, d.row, d.large, d.unfavourable), ("merge", 11, ["file-deleted"], 1), d)
        self.assertIn("Compat-Large-Change: file-deleted\n", msg)
        d, _ = self.judge(both, policy=switch(file_deleted="hold"))
        self.assertEqual((d.outcome, d.row, d.codes()), ("hold", 7, ["file-deleted"]), d)
        base = helpers.materialize("valid")
        cur = helpers.materialize("valid")
        try:
            os.remove(os.path.join(cur, "products", "demo-beta.json"))
            shutil.rmtree(os.path.join(cur, "support", "demo-beta"))
            text = automation.review_queue_text(cur, base)
            self.assertIn("## demo-beta\n- large change `file-deleted`: `products/demo-beta.json` "
                          "(the product is no longer published)\n", text)
            self.assertIn("- large change `file-deleted`: `support/demo-beta/alpha.json`", text)
        finally:
            helpers.cleanup(base)
            helpers.cleanup(cur)


class TimeArithmeticAspectsTest(unittest.TestCase):
    """The name / symbol aspects of the rows of add, sub, mul and div on durations and dates (SECTIONS) on the
    real rows and items. Every aspect of every such row has an item; the name-form items (stdfunc) and the
    operator items of the symbol form each decide a row."""

    # 12 operations, each with its overloaded row and its two typed rows, in this order
    WITH_SYMBOL = ["stdfunc.time." + r for r in (
        "add.add_durations", "add.add_time_function", "add.add_ltime_function",
        "add.add_duration_to_tod", "add.add_tod_time_function", "add.add_ltod_ltime_function",
        "add.add_duration_to_dt", "add.add_dt_time_function", "add.add_ldt_ltime_function",
        "sub.sub_durations", "sub.sub_time_function", "sub.sub_ltime_function",
        "sub.sub_dates", "sub.sub_date_date_function", "sub.sub_ldate_ldate_function",
        "sub.sub_duration_from_tod", "sub.sub_tod_time_function", "sub.sub_ltod_ltime_function",
        "sub.sub_times_of_day", "sub.sub_tod_tod_function", "sub.sub_ltod_ltod_function",
        "sub.sub_duration_from_dt", "sub.sub_dt_time_function", "sub.sub_ldt_ltime_function",
        "sub.sub_dates_and_times", "sub.sub_dt_dt_function", "sub.sub_ldt_ldt_function",
        "mul_div.mul_duration_by_number", "mul_div.mul_time_function", "mul_div.mul_ltime_function",
        "mul_div.div_duration_by_number", "mul_div.div_time_function", "mul_div.div_ltime_function",
        "mul_div.div_durations_to_lint", "mul_div.div_time_lint_result", "mul_div.div_ltime_lint_result")]
    NAME_ONLY = ["stdfunc.time.mul_div.mod_durations", "stdfunc.time.mul_div.mod_time", "stdfunc.time.mul_div.mod_ltime", "stdfunc.time.mul_div.div_time_lreal", "stdfunc.time.mul_div.div_ltime_lreal"]
    # the rows are named in these sections
    SECTIONS = ("stdfunc.time.add.", "stdfunc.time.sub.", "stdfunc.time.mul_div.")

    @staticmethod
    def _refs():
        """(row, aspect) -> [(area, item id)] for the rows of SECTIONS."""
        refs = {}
        for name in sorted(os.listdir(os.path.join(helpers.REPO, "items"))):
            for it in helpers.load(os.path.join(helpers.REPO, "items", name))["items"]:
                for ref in it["rows"]:
                    if ref["row"] in TimeArithmeticAspectsTest.WITH_SYMBOL + TimeArithmeticAspectsTest.NAME_ONLY:
                        refs.setdefault((ref["row"], ref.get("aspect")), []).append((name[:-5], it["id"]))
        return refs

    def test_rows_and_references(self):
        rows = helpers.load(os.path.join(helpers.REPO, "spec", "rows.json"))["rows"]
        self.assertEqual(len(rows), 943)
        time_rows = {r["id"]: r for r in rows if r["id"].startswith(self.SECTIONS)}
        self.assertEqual(sorted(time_rows), sorted(self.WITH_SYMBOL + self.NAME_ONLY))
        for rid, r in time_rows.items():
            self.assertEqual(r.get("aspects"), ["n", "s"] if rid in self.WITH_SYMBOL else None, rid)
        refs = self._refs()
        for rid in self.WITH_SYMBOL:
            self.assertNotIn((rid, None), refs, rid)
            self.assertTrue(refs.get((rid, "n")), rid)
            self.assertTrue(refs.get((rid, "s")), rid)
            self.assertTrue(all(a == "stdfunc" for a, _ in refs[(rid, "n")]), rid)
            self.assertTrue(all(a == "operators" for a, _ in refs[(rid, "s")]), rid)
        for rid in self.NAME_ONLY:
            self.assertEqual([k for k in refs if k[0] == rid], [(rid, None)], rid)
        # an overloaded-name row is referred to by the operator items of both of its typed rows
        for n in range(12):
            a = {i for _, i in refs[(self.WITH_SYMBOL[3 * n], "s")]}
            bc = {i for k in (1, 2) for _, i in refs[(self.WITH_SYMBOL[3 * n + k], "s")]}
            self.assertEqual(a, bc, n)
            self.assertEqual(len(bc), 2, n)

    def _tree(self):
        """Real spec, items, policy, schema and four products: name form only, symbol form only, neither,
        and symbol form partial with the name form no. Every item that refers to a row of SECTIONS is stated."""
        refs = self._refs()
        names = sorted({i for k, v in refs.items() if k[1] != "s" for a, i in v})
        symbols = sorted({i for k, v in refs.items() if k[1] == "s" for a, i in v})
        tmp = helpers.new_tmp()
        tree = os.path.join(tmp, "tree")
        for d in ("spec", "items", "policy", "schema"):
            shutil.copytree(os.path.join(helpers.REPO, d), os.path.join(tree, d))
        src = {"s1": {"type": "tested", "version_tested": "1.0", "method": "Compiled a test program"}}
        for pid, name_form, symbol_form in (("demo-name", "yes", "no"), ("demo-symbol", "no", "yes"),
                                            ("demo-neither", "no", "no"), ("demo-partial", "no", "partial")):
            helpers.save(os.path.join(tree, "products", pid + ".json"), {
                "id": pid, "vendor": "Demo Vendor", "name": "Demo " + pid, "short_name": pid[5:],
                "aliases": [], "st_name": None, "based_on": None, "url": None,
                "variants": [{"id": "default", "name": "Default"}], "default_variant": "default",
                "versions": [{"id": "1.0", "date": "2025-01"}]})
            for area, ids, status in (("stdfunc", names, name_form), ("operators", symbols, symbol_form)):
                st = {"status": status, "src": [{"ref": "s1"}]}
                if status == "partial":
                    st["notes"] = "Only some operand values work"
                helpers.save(os.path.join(tree, "support", pid, area + ".json"), {
                    "product": pid, "area": area, "sources": src,
                    "statements": {iid: dict(st) for iid in ids}})
        return tree

    def test_either_form_supports_the_row(self):
        tree = self._tree()
        try:
            t, findings = load_tree(tree)
            self.assertEqual(findings, [])
            states = derive.effective_states(t)
            expect = {"demo-name": "yes", "demo-symbol": "yes", "demo-neither": "no", "demo-partial": "partial"}
            for pid, state in expect.items():
                got = {rid: states[pid]["default"]["rows"][rid].state for rid in self.WITH_SYMBOL}
                self.assertEqual(got, {rid: state for rid in self.WITH_SYMBOL}, pid)
            # the NAME_ONLY rows (mod and div_time_lreal) have no symbol form: decided by the name-form items
            # alone, as before
            expect_name_only = {"demo-name": "yes", "demo-symbol": "no", "demo-neither": "no", "demo-partial": "no"}
            for pid, state in expect_name_only.items():
                got = {rid: states[pid]["default"]["rows"][rid].state for rid in self.NAME_ONLY}
                self.assertEqual(got, {rid: state for rid in self.NAME_ONLY}, pid)
        finally:
            helpers.cleanup(tree)


class PageProposalTest(unittest.TestCase):
    """The form "Propose a change to the page text" (page-proposal)."""

    def setUp(self):
        self.s = Scenario()
        self.defs = forms.definitions(forms.product_ids(self.s.checkout))
        self.form = [f for f in self.defs if f["name"] == "page"][0]

    def tearDown(self):
        self.s.close()

    def _body(self, **kw):
        values = {"page": "index", "section": "operators.add_sub", "kind": forms.PAGE_KINDS[0],
                  "proposal": "Say that the result type is the type of the operands.",
                  "reason": "The standard's description of add and sub."}
        values.update(kw)
        return forms.render_body(self.form, values)

    def _run(self, number, body, labels):
        issue = self.s.fake.add_issue(number, author="example-u%d" % number, body=body, labels=labels)
        before = len(self.s.fake.mutating())
        res = automation.issue_to_pr(self.s.ctx(), {"action": "opened", "issue": issue})
        return res, self.s.fake.mutating()[before:]

    def _no_submission(self, number, calls):
        self.assertEqual([c for c in calls if not c[1].endswith("/issues/%d/labels" % number)], [], calls)
        self.assertFalse([p for p in self.s.fake.pulls.values() if p["head"]["ref"].endswith("-%d" % number)])
        self.assertEqual(self.s.fake.comments.get(number, []), [])
        self.assertEqual(self.s.labels(number), ["page-proposal"])

    def test_form_definition(self):
        self.assertEqual([f["id"] for f in self.form["fields"]], ["page", "section", "kind", "proposal", "reason"])
        self.assertEqual(self.form["labels"], ["page-proposal"])
        self.assertFalse(forms.is_data_form(self.form))
        self.assertEqual(forms.form_fields_json([])["prefill"]["page"], ["page", "section"])
        with open(os.path.join(helpers.REPO, ".github", "ISSUE_TEMPLATE", "page.yml"), encoding="utf-8") as f:
            text = f.read()
        self.assertIn('labels: ["page-proposal"]\n', text)
        self.assertNotIn("submission", text)
        _form, values = forms.parse_body(self._body(), self.defs)
        self.assertEqual(values["page"], "index")

    def test_list_page_is_a_page_id(self):
        """The page id field names compat (the list page), and a proposal about the list page
        (page compat, no section) is parsed and handled like any other page proposal."""
        page = [f for f in self.form["fields"] if f["id"] == "page"][0]
        self.assertEqual(page["type"], "input")
        self.assertIn("compat for the list page", page["description"])
        self.assertIn("一覧ページなら compat", page["description"])
        with open(os.path.join(helpers.REPO, ".github", "ISSUE_TEMPLATE", "page.yml"), encoding="utf-8") as f:
            self.assertIn("or compat for the list page", f.read())
        body = self._body(page="compat", section="")
        form, values = forms.parse_body(body, self.defs)
        self.assertEqual(form["name"], "page")
        self.assertEqual(values["page"], "compat")
        res, calls = self._run(108, body, ("page-proposal",))
        self.assertIsNone(res)
        self._no_submission(108, calls)
        res, calls = self._run(109, body, ("submission",))
        self.assertIsNone(res)
        self._no_submission(109, calls)

    def test_page_proposal_makes_no_pull_request(self):
        res, calls = self._run(101, self._body(), ("page-proposal",))
        self.assertIsNone(res)
        self.assertEqual(calls, [])                      # already labelled: nothing to send
        self._no_submission(101, calls)
        self.assertIn('"event": "page-proposal"', self.s.out.getvalue())

    def test_recognised_by_body_without_the_label(self):
        res, calls = self._run(102, self._body(), ("submission",))
        self.assertIsNone(res)
        self._no_submission(102, calls)

    def test_malformed_or_empty_body_does_not_fail(self):
        for n, body in ((103, None), (104, "### Kind of proposal / 提案の種類\n\n### x\n"), (105, "garbage\n")):
            res, calls = self._run(n, body, ("page-proposal",))
            self.assertIsNone(res)
            self._no_submission(n, calls)

    def test_data_fields_in_a_page_proposal_are_not_processed(self):
        support = [f for f in self.defs if f["name"] == "support"][0]
        data = forms.render_body(support, {"product": "demo-alpha", "item": "alpha.lit.two", "status": "yes",
                                           "source_type": "tested", "version_tested": "V3",
                                           "method": "Compiled a test program", "consent": [forms.CONSENT_OPTION]})
        res, calls = self._run(106, data, ("page-proposal",))          # claims to be a page proposal
        self.assertIsNone(res)
        self._no_submission(106, calls)
        res, calls = self._run(107, self._body() + "\n" + data, ("submission",))   # page and data headings mixed
        self.assertIsNone(res)
        self._no_submission(107, calls)

    def test_open_page_proposal_does_not_count_as_open_submission(self):
        self.s.fake.add_issue(75, author="example-user", labels=("page-proposal",))

        def f(doc):
            doc["statements"]["alpha.lit.one"]["notes"] = "short note"
        self.s.pr(76, {ALPHA: self.s.edited(ALPHA, f)})
        d = self.s.judge(76)
        self.assertEqual(d.outcome, "merge", d)


if __name__ == "__main__":
    unittest.main()
