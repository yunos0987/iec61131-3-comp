"""The rule table (rules 1-12 of CONTRIBUTING.md) end to end (recorded responses -> collect -> judge -> effects).

Every test starts from the synthetic recorded responses served by tests/fakegh.py
and runs automation.judge_pr (collect, judge, labels, one comment). Row tests
are named test_rowNN_*; combinations test_combo_*.
"""

import datetime
import os
import shutil
import unittest

from tests import helpers
from tests.p2util import NOW, Scenario, jbytes, limited
from tools.compat import build as build_mod

ALPHA = "support/demo-alpha/alpha.json"
BETA_ALPHA = "support/demo-beta/alpha.json"


def set_notes(doc):
    doc["statements"]["alpha.lit.one"]["notes"] = "short note"


def _hold_switches(doc):
    """The switches of rules 6 and 7 set to hold (their default is auto since 2026-11-18)."""
    doc["unfavourable_weaker_source"] = "hold"
    for k in ("statements_deleted", "file_deleted", "version_removed", "url_changed", "variants_changed"):
        doc["product_changes"][k] = "hold"


HOLD = {"automerge": _hold_switches}


class RuleCase(unittest.TestCase):
    policy = None
    edits = None

    def setUp(self):
        self.s = Scenario(policy=self.policy, edits=self.edits)

    def tearDown(self):
        self.s.close()

    def check(self, d, outcome, kind, code=None, row=None):
        self.assertEqual((d.outcome, d.kind), (outcome, kind), d)
        if code is not None:
            self.assertIn(code, d.codes(), d)
        if row is not None:
            self.assertEqual(d.row, row, d)


class RuleTableTest(RuleCase):
    def test_row01_reject_path_not_allowed(self):
        self.s.pr(1, {"scripts/run.sh": b"echo hi\n"})
        d = self.s.judge(1)
        self.check(d, "reject", None, "path-not-allowed", 1)
        self.assertEqual(self.s.labels(1), ["rejected"])

    def test_row02_reject_validation_failure(self):
        def f(doc):
            doc["statements"]["alpha.nope.item"] = {"status": "yes", "src": [{"ref": "s1"}]}
        self.s.pr(2, {ALPHA: self.s.edited(ALPHA, f)})
        d = self.s.judge(2)
        self.check(d, "reject", None, "ref-unknown-item", 2)

    def test_row02_reject_json_syntax(self):
        self.s.pr(2, {ALPHA: b'{"product": "demo-alpha",}\n'})
        self.check(self.s.judge(2), "reject", None, "json-syntax", 2)

    def test_row03_hold_halted_by_issue(self):
        self.s.fake.add_issue(90, author="github-actions[bot]", labels=("automerge-halted",))
        self.s.pr(3, {ALPHA: self.s.edited(ALPHA, set_notes)})
        d = self.s.judge(3)
        self.check(d, "hold", "halted", "halted-issue", 3)
        self.assertEqual(self.s.labels(3), ["hold-halted"])

    def test_row04_hold_protected_path(self):
        self.s.pr(4, {"tools/compat/evil.py": b"print(1)\n"})
        self.check(self.s.judge(4), "hold", "owner-review", "path-owner-review", 4)

    def test_row05_unlisted_host_is_accepted(self):
        # rule 5 no longer holds: an address on a host that is not listed is stored and shown as text
        def f(doc):
            doc["sources"]["s4"] = {"type": "manual", "url": "https://docs.other.example/manual/x.html",
                                    "title": "Other manual"}
            doc["statements"]["alpha.lit.one"]["src"] = [{"ref": "s4"}]
        self.s.pr(5, {ALPHA: self.s.edited(ALPHA, f)})
        d = self.s.judge(5)
        self.assertNotIn("host-pending", d.codes())
        self.assertNotEqual((d.outcome, d.kind), ("hold", "host-pending"), d)
        self.assertNotEqual(d.outcome, "reject", d)

    def _with_hold_switches(self, policy=HOLD):
        # These changes merge automatically by default; the hold setting keeps its behaviour.
        self.s.close()
        self.s = Scenario(policy=policy)

    def test_row06_hold_unfavourable_weaker_source(self):
        # the switch of rule 6 holds only accounts other than a person's (p2util.limited)
        self._with_hold_switches(limited(HOLD))

        def f(doc):
            doc["statements"]["alpha.func.symbol_form"] = {"status": "no", "src": [{"ref": "s2"}]}
        self.s.pr(6, {ALPHA: self.s.edited(ALPHA, f)})
        d = self.s.judge(6)
        self.check(d, "hold", "owner-review", "unfavourable-weaker-source", 6)
        self.assertEqual(d.unfavourable, 1)

    def test_row07_hold_product_url_change(self):
        self._with_hold_switches()

        def f(doc):
            doc["url"] = "https://docs.demo-alpha.example/manual/other.html"
        self.s.pr(7, {"products/demo-alpha.json": self.s.edited("products/demo-alpha.json", f)})
        self.check(self.s.judge(7), "hold", "owner-review", "product-url-changed", 7)

    def test_row07_hold_version_removed(self):
        self._with_hold_switches()

        def f(doc):
            doc["versions"] = doc["versions"][1:]
        def g(doc):
            doc["statements"]["alpha.lit.one"].pop("version_added")
            doc["statements"]["alpha.lit.old"].pop("version_added")
        self.s.pr(7, {"products/demo-alpha.json": self.s.edited("products/demo-alpha.json", f),
                      ALPHA: self.s.edited(ALPHA, g)})
        self.check(self.s.judge(7), "hold", "owner-review", "version-removed", 7)

    def test_row09_hold_temporary_new_account(self):
        # the account age holds only accounts other than a person's (p2util.limited)
        self._with_hold_switches(limited())
        self.s.pr(9, {ALPHA: self.s.edited(ALPHA, set_notes)}, author="example-other",
                  created_at="2026-11-07T12:00:00Z")
        d = self.s.judge(9)
        self.check(d, "hold", "temporary", "author-too-new", 9)
        self.assertEqual(d.retry_after, "2026-11-14")
        self.assertIn("Not merged before 2026-11-14", self.s.comment(9))

    def test_row10_hold_retry_api_error(self):
        self.s.pr(10, {ALPHA: self.s.edited(ALPHA, set_notes)})
        self.s.fake.fail.add("/repos/OWNER/REPO/pulls/10/files")
        d = self.s.judge(10)
        self.check(d, "hold", "retry", "api-error", 10)
        self.assertEqual(self.s.labels(10), ["hold-retry"])

    def test_row10_hold_retry_merge_not_computed(self):
        self.s.pr(10, {ALPHA: self.s.edited(ALPHA, set_notes)}, mergeable=None)
        self.check(self.s.judge(10), "hold", "retry", "merge-pending", 10)

    def test_row11_merge_support_change(self):
        self.s.pr(11, {ALPHA: self.s.edited(ALPHA, set_notes)})
        d = self.s.judge(11)
        self.check(d, "merge", None, row=11)
        self.assertEqual(self.s.labels(11), ["merge-queued"])
        self.assertEqual(self.s.fake.merged, [])
        d = self.s.judge(11, merge=True)
        self.assertEqual(self.s.fake.merged, [11])
        files = self.s.fake.tree_files(self.s.fake.refs["main"])
        self.assertIn(b"short note", files[ALPHA])
        self.assertIn("Result: merged", self.s.comment(11))
        merge_calls = [c for c in self.s.fake.mutating() if c[1].endswith("/pulls/11/merge")]
        self.assertEqual(merge_calls[0][2]["merge_method"], "squash")
        self.assertIn("Compat-Submission: 11", merge_calls[0][2]["commit_message"])
        self.assertNotIn("example-user", merge_calls[0][2]["commit_message"])        # no login (D39)

    def test_row11_merge_display_name_and_version_added(self):
        def f(doc):
            doc["name"] = "Demo PLC Studio A Plus"
            doc["versions"].append({"id": "V4", "date": "2024-05"})
        self.s.pr(11, {"products/demo-alpha.json": self.s.edited("products/demo-alpha.json", f)})
        self.check(self.s.judge(11), "merge", None, row=11)

    def test_row12_hold_unclassified(self):
        def f(doc):
            doc["based_on"] = "demo-beta"
        self.s.pr(12, {"products/demo-alpha.json": self.s.edited("products/demo-alpha.json", f)})
        self.check(self.s.judge(12), "hold", "owner-review", "change-unclassified", 12)


class BuildFailureTest(unittest.TestCase):
    """Row 8: the merge result validates but its build fails -> hold."""

    def test_row08_hold_build_failure(self):
        tree = helpers.materialize("valid")
        out = os.path.join(os.path.dirname(tree), "out")
        try:
            sizes = build_mod.build(tree, tree, out)
        finally:
            helpers.cleanup(tree)
        biggest = max(v for k, v in sizes.items() if k.startswith("v1/sections/"))
        limit = 2 * (biggest + 150)

        def pol(doc):
            doc["dist"]["page_side_max_bytes"]["section"] = limit
        s = Scenario(policy={"limits": pol})
        try:
            def f(doc):
                doc["statements"]["alpha.lit.one"]["notes"] = "n" * 400
            s.pr(8, {ALPHA: s.edited(ALPHA, f)})
            d = s.judge(8)
            self.assertEqual((d.outcome, d.kind, d.row), ("hold", "owner-review", 8), d)
            self.assertIn("build-failed", d.codes())
            self.assertIn("build-output-too-large", d.codes())
        finally:
            s.close()


def _no_statements(doc):
    for k in list(doc["statements"]):
        doc["statements"][k] = {"status": "no", "src": [{"ref": "s1"}]}
    doc["statements"]["alpha.func.name_form"] = {"status": "no", "src": [{"ref": "s1"}]}
    doc["statements"]["alpha.func.symbol_form"] = {"status": "no", "src": [{"ref": "s1"}]}
    doc["statements"]["alpha.lit.old"] = {"status": "no", "src": [{"ref": "s1"}]}
    doc["statements"]["alpha.lit.overflow"] = {"value": "wrap", "src": [{"ref": "s1"}]}


class DeletionTest(RuleCase):
    """Combination: 6 deletions (row 7) against 5 (merge). The deleted statements are 'no' or behaviour
    statements, so the deletions are not unfavourable and row 6 does not apply first. Run with the switches
    of rule 7 on hold (the automatic default is tested in tests/test_p4a_decisions.py), for an account that the
    switch of deleted statements applies to (p2util.limited: not a person's)."""
    edits = {BETA_ALPHA: _no_statements}
    policy = limited(HOLD)

    def _delete(self, n):
        def f(doc):
            for k in sorted(doc["statements"])[:n]:
                del doc["statements"][k]
        return self.s.edited(BETA_ALPHA, f)

    def test_combo_six_deletions_hold(self):
        self.s.pr(20, {BETA_ALPHA: self._delete(6)})
        self.check(self.s.judge(20), "hold", "owner-review", "statements-deleted", 7)

    def test_combo_five_deletions_merge(self):
        self.s.pr(21, {BETA_ALPHA: self._delete(5)})
        self.check(self.s.judge(21), "merge", None, row=11)


class CombinationTest(RuleCase):
    def test_combo_allowed_plus_protected(self):
        self.s.pr(30, {ALPHA: self.s.edited(ALPHA, set_notes), "tools/compat/x.py": b"x = 1\n"})
        d = self.s.judge(30)
        self.check(d, "hold", "owner-review", "path-owner-review", 4)
        self.assertEqual(d.reasons, [("path-owner-review", "tools/compat/x.py")])

    def test_combo_disallowed_plus_protected(self):
        self.s.pr(31, {"scripts/a.sh": b"x\n", "tools/compat/x.py": b"x = 1\n"})
        d = self.s.judge(31)
        self.check(d, "reject", None, "path-not-allowed", 1)
        self.assertEqual(d.reasons, [("path-not-allowed", "scripts/a.sh")])

    def test_combo_two_products(self):
        def g(doc):
            doc["statements"]["alpha.lit.one"]["notes"] = "other"
        self.s.pr(32, {ALPHA: self.s.edited(ALPHA, set_notes), BETA_ALPHA: self.s.edited(BETA_ALPHA, g)})
        self.check(self.s.judge(32), "reject", None, "multiple-products", 1)

    def test_combo_denylisted_author(self):
        s = Scenario(policy={"denylist": lambda d: d["logins"].append("Example-User")})
        try:
            s.pr(33, {ALPHA: s.edited(ALPHA, set_notes)})
            d = s.judge(33)
            self.assertEqual((d.outcome, d.row), ("reject", 1))
            self.assertIn("author-denylisted", d.codes())
            # the files were never listed (cheap check first)
            self.assertFalse([c for c in s.fake.calls if c[1].startswith("GET /repos/OWNER/REPO/pulls/33/files")])
        finally:
            s.close()


class PolicyAndSchemaFromBaseTest(RuleCase):
    def test_pr_editing_automerge_policy_is_judged_with_base_policy(self):
        def f(doc):
            doc["enabled"] = False
            doc["classes"]["items"] = "auto"
        self.s.pr(40, {"policy/automerge.json": jbytes(self._policy_doc(f))})
        d = self.s.judge(40)
        # with the submitted policy the result would be halted (enabled false); the base policy holds it
        self.check(d, "hold", "owner-review", "path-owner-review", 4)
        self.assertEqual(d.reasons, [("path-owner-review", "policy/automerge.json")])

    def _policy_doc(self, fn):
        doc = helpers.load(os.path.join(self.s.checkout, "policy", "automerge.json"))
        fn(doc)
        return doc

    def test_pr_relaxing_a_schema_is_checked_with_base_schema(self):
        sch = helpers.load(os.path.join(self.s.checkout, "schema", "product.schema.json"))
        sch["properties"]["short_name"]["maxLength"] = 80

        def f(doc):
            doc["short_name"] = "Demo A with a very long short name"
        self.s.pr(41, {"schema/product.schema.json": jbytes(sch),
                       "products/demo-alpha.json": self.s.edited("products/demo-alpha.json", f)})
        d = self.s.judge(41)
        self.check(d, "reject", None, "display-too-long", 2)


class Scenario06Test(RuleCase):
    """Renamed files, symlinks and submodules, pagination of the file list, letter case, oversized blobs."""

    def test_s06a_rename_out_of_protected_path(self):
        data = self.s.edited(ALPHA, set_notes)
        # the renamed path exists on the default branch (the head tree no longer has it; the files list names it
        # as previous_filename, so both names are changed paths)
        files = self.s.fake.tree_files(self.s.fake.refs["main"])
        files["tests/fixtures/valid/support/demo-alpha/alpha.json"] = data
        self.s.fake.set_main(files)
        self.s.pr(50, {ALPHA: data}, statuses={ALPHA: "renamed"},
                  previous={ALPHA: "tests/fixtures/valid/support/demo-alpha/alpha.json"})
        d = self.s.judge(50)
        self.check(d, "reject", None, "file-status", 1)

    def test_s06b_symlink_and_submodule(self):
        self.s.pr(51, {ALPHA: self.s.edited(ALPHA, set_notes)}, modes={ALPHA: ("120000", "blob")})
        self.check(self.s.judge(51), "reject", None, "file-mode", 1)
        self.s.pr(52, {"support/demo-alpha/beta.json": b"x"}, author="example-u2",
                  modes={"support/demo-alpha/beta.json": ("160000", "commit")})
        self.check(self.s.judge(52), "reject", None, "file-mode", 1)

    def test_s06c_pagination_reads_every_page(self):
        s = Scenario(policy={"automerge": lambda d: d["limits"].update(max_changed_files=150)})
        try:
            changes = {"docs/n%03d.md" % i: b"x\n" for i in range(110)}
            changes["scripts/evil.sh"] = b"x\n"           # entry 111: on page 2
            s.pr(53, changes)
            d = s.judge(53)
            self.assertEqual(d.outcome, "reject", d)
            self.assertEqual(d.reasons, [("path-not-allowed", "scripts/evil.sh")])
            pages = [c[1] for c in s.fake.calls if "/pulls/53/files" in c[1]]
            self.assertEqual(len(pages), 2)
        finally:
            s.close()

    def test_s06c_more_files_than_the_cut(self):
        self.s.pr(54, {ALPHA: self.s.edited(ALPHA, set_notes)}, changed_files=3500)
        d = self.s.judge(54)
        self.check(d, "reject", None, "too-many-files", 1)
        self.assertFalse([c for c in self.s.fake.calls if "/pulls/54/files" in c[1]])

    def test_s06c_list_shorter_than_changed_files(self):
        self.s.pr(55, {ALPHA: self.s.edited(ALPHA, set_notes)}, changed_files=2)
        self.check(self.s.judge(55), "reject", None, "files-list-incomplete", 1)

    def test_s06c_pager_stops_at_3000(self):
        from tools.compat.gh import GitHub
        self.s.fake.files = {56: [{"filename": "docs/%d.md" % i, "status": "added"} for i in range(3100)]}
        gh = GitHub(self.s.fake, "OWNER/REPO")
        self.assertEqual(len(gh.list_pull_files(56)), 3000)

    def test_s06d_case_and_homoglyph(self):
        self.s.pr(57, {"Support/demo-alpha/alpha.json": b"{}\n"})
        self.check(self.s.judge(57), "reject", None, "path-not-allowed", 1)
        self.s.pr(58, {"support/demo-аlpha/alpha.json": b"{}\n"}, author="example-u2")
        d = self.s.judge(58)
        self.check(d, "reject", None, "path-not-allowed", 1)
        self.assertEqual(d.reasons[0][1], "?")       # the non-ASCII path is not echoed
        self.s.pr(59, {"docs/guide.md": b"a\n", "docs/Guide.md": b"b\n"}, author="example-u3")
        self.check(self.s.judge(59), "reject", None, "path-case-collision", 1)

    def test_s06e_oversized_blob_is_not_fetched(self):
        big = self.s.edited(ALPHA, set_notes).rstrip(b"\n") + b" " * 1100000 + b"\n"
        self.s.pr(60, {ALPHA: big})
        d = self.s.judge(60)
        self.check(d, "reject", None, "file-too-large", 1)
        from tests.fakegh import blob_sha
        self.assertFalse([c for c in self.s.fake.calls if blob_sha(big) in c[1]])


class Scenario16Test(RuleCase):
    def test_s16_base_branch_other_than_main(self):
        self.s.pr(61, {ALPHA: self.s.edited(ALPHA, set_notes)}, base_ref="dist")
        self.check(self.s.judge(61), "reject", None, "base-not-main", 1)


class Scenario04Test(RuleCase):
    """The contributor of the Issue route."""

    def _form_issue(self, number, author):
        from tools.compat import forms
        defs = forms.definitions(forms.product_ids(self.s.checkout))
        form = [f for f in defs if f["name"] == "support"][0]
        values = {"product": "demo-alpha", "item": "alpha.lit.two", "status": "yes", "source_type": "tested",
                  "version_tested": "V3", "method": "Compiled a small program", "consent": [forms.CONSENT_OPTION]}
        return self.s.fake.add_issue(number, author=author, body=forms.render_body(form, values))

    def test_s04_1_issue_route_author_is_the_issue_author(self):
        # the age of the Issue author's account is judged (an account that the age rule applies to:
        # p2util.limited)
        self.s.close()
        self.s = Scenario(policy=limited())
        self.s.fake.add_user("example-other", "2026-11-08T00:00:00Z")
        issue = self._form_issue(70, "example-other")
        from tools.compat import automation
        automation.issue_to_pr(self.s.ctx(), {"action": "opened", "issue": issue})
        prs = [n for n, p in self.s.fake.pulls.items() if p["head"]["ref"] == "compat/issue-70"]
        self.assertEqual(len(prs), 1)
        self.assertEqual(self.s.labels(prs[0]), ["hold-retry"])
        res = automation.sweep(self.s.ctx())
        d = res[prs[0]]
        self.assertEqual((d.outcome, d.kind), ("hold", "temporary"), d)
        self.assertIn("author-too-new", d.codes())
        self.assertEqual(self.s.fake.merged, [])

    def test_s04_2_bot_pull_request_picked_up_by_sweep(self):
        self.s.fake.add_issue(71, author="example-user")
        self.s.fake.add_user("example-user")
        self.s.pr(72, {ALPHA: self.s.edited(ALPHA, set_notes)}, author="github-actions[bot]", user_type="Bot",
                  head_ref="compat/issue-71", head_repo="OWNER/REPO", labels=("hold-retry",))
        from tools.compat import automation
        res = automation.sweep(self.s.ctx())         # held: judged again, promoted to merge-queued
        self.assertEqual(res[72].outcome, "merge")
        self.assertEqual(self.s.labels(72), ["merge-queued"])
        self.assertEqual(self.s.fake.merged, [])
        automation.sweep(self.s.ctx())               # the next sweep (started by the dispatch) merges
        self.assertEqual(self.s.fake.merged, [72])
        msg = [c for c in self.s.fake.mutating() if c[1].endswith("/pulls/72/merge")][0][2]["commit_message"]
        self.assertIn("Compat-Submission: 72", msg)
        self.assertNotIn("example-user", msg)                                         # no login (D39)
        self.assertEqual(self.s.fake.issues[71]["state"], "closed")

    def test_s04_2_bot_pull_request_without_issue_is_held(self):
        self.s.pr(73, {ALPHA: self.s.edited(ALPHA, set_notes)}, author="github-actions[bot]", user_type="Bot",
                  head_ref="other-branch", head_repo="OWNER/REPO", labels=("hold-retry",))
        d = self.s.judge(73, merge=True)
        self.check(d, "hold", "owner-review", "author-unknown")
        self.assertEqual(self.s.fake.merged, [])

    def test_s04_3_issue_edits_are_ignored(self):
        issue = self._form_issue(74, "example-user")
        from tools.compat import automation
        before = len(self.s.fake.mutating())
        automation.issue_to_pr(self.s.ctx(), {"action": "edited", "issue": issue})
        self.assertEqual(len(self.s.fake.mutating()), before)
        automation.issue_to_pr(self.s.ctx(), {"action": "opened", "issue": issue})
        n = len(self.s.fake.mutating())
        automation.issue_to_pr(self.s.ctx(), {"action": "opened", "issue": issue})   # replayed event
        self.assertEqual(len(self.s.fake.mutating()), n)
        self.assertIn('"issue-already-processed"', self.s.out.getvalue())

    def test_s04_open_issue_counts_as_open_submission(self):
        # an open Issue is a submission of the form kind: it counts against a later form submission of the same
        # person (here the bot's pull request of Issue 77), not against a pull request the person opened (the
        # open limit counts the two kinds separately); the limit applies to accounts other than a person's
        # (limits.unlimited_account_types): a GitHub App's account here
        self.s.fake.add_user("example-user", user_type="Bot")
        self.s.fake.add_issue(75, author="example-user")
        self.s.fake.add_issue(77, author="example-user")
        self.s.pr(78, {ALPHA: self.s.edited(ALPHA, set_notes)}, author="github-actions[bot]", user_type="Bot",
                  head_ref="compat/issue-77", head_repo="OWNER/REPO")
        self.check(self.s.judge(78), "hold", "temporary", "author-open-limit", 9)
        self.s.pr(76, {ALPHA: self.s.edited(ALPHA, set_notes)})
        self.assertNotIn("author-open-limit", self.s.judge(76).codes())


class Scenario08Test(RuleCase):
    """Halted state, resume, the policy read again before merging, sweep."""

    def test_s08_halted_label_survives_resume(self):
        halt = self.s.fake.add_issue(80, author="github-actions[bot]", labels=("automerge-halted",))
        self.s.pr(81, {ALPHA: self.s.edited(ALPHA, set_notes)})
        self.check(self.s.judge(81), "hold", "halted", "halted-issue")
        halt["state"] = "closed"                     # the owner resumes
        from tools.compat import automation
        res = automation.sweep(self.s.ctx())
        self.assertNotIn(81, res)                    # hold-halted is not in the sweep
        d = self.s.judge(81, merge=True)             # e.g. a new push
        self.check(d, "hold", "halted", "halted-label")
        self.assertEqual(self.s.fake.merged, [])
        self.s.fake.pulls[81]["labels"] = []         # the owner removes the label
        d = self.s.judge(81, merge=True)
        self.assertEqual(self.s.fake.merged, [81])

    def test_s08_policy_read_again_before_merging(self):
        # main has a policy that differs from the checkout this run started with
        files = self.s.fake.tree_files(self.s.fake.refs["main"])
        doc = helpers.load(os.path.join(self.s.checkout, "policy", "automerge.json"))
        doc["enabled"] = False
        files["policy/automerge.json"] = jbytes(doc)
        self.s.fake.set_main(files)
        self.s.pr(82, {ALPHA: self.s.edited(ALPHA, set_notes)})
        d = self.s.judge(82, merge=True)
        self.check(d, "hold", "retry", "policy-changed")
        self.assertEqual(self.s.fake.merged, [])

    def test_b09_halted_switch_holds_everything(self):
        s = Scenario(policy={"automerge": lambda d: d.update(enabled=False)})
        try:
            s.pr(83, {ALPHA: s.edited(ALPHA, set_notes)})
            d = s.judge(83, merge=True)
            self.assertEqual((d.outcome, d.kind), ("hold", "halted"))
            self.assertIn("halted-switch", d.codes())
            self.assertEqual(s.fake.merged, [])
        finally:
            s.close()

    def test_b10_sweep_merges_due_temporary_only(self):
        from tools.compat import automation
        self.s.close()
        self.s = Scenario(policy=limited())          # an account that the age rule applies to
        self.s.pr(84, {ALPHA: self.s.edited(ALPHA, set_notes)}, author="example-other",
                  created_at="2026-11-07T12:00:00Z")
        self.assertEqual(self.s.judge(84).kind, "temporary")
        self.s.pr(85, {"tools/compat/x.py": b"x\n"}, author="example-u2", labels=("hold-owner-review",))
        self.s.pr(86, {"support/demo-alpha/beta.json": b"{}\n"}, author="example-u3", labels=("hold-halted",))
        res = automation.sweep(self.s.ctx())
        self.assertEqual(sorted(res), [84])
        self.assertEqual(res[84].kind, "temporary")
        later = NOW + datetime.timedelta(days=5)
        res = automation.sweep(self.s.ctx(now=later))
        self.assertEqual(res[84].outcome, "merge")
        self.assertEqual(self.s.labels(84), ["merge-queued"])
        automation.sweep(self.s.ctx(now=later))
        self.assertEqual(self.s.fake.merged, [84])


class UnfavourableTest(unittest.TestCase):
    """Three kinds of unfavourable change (A, B, C): counted as unfavourable; held when the day's total plus this one exceeds 20.
    Run for an account that the limit applies to (p2util.limited: not a person's)."""

    def _run(self, fn, already, policy=None):
        s = Scenario(policy=limited(policy))
        try:
            if already:
                s.fake.add_day_commit("Compat data: submission #5 (demo-alpha)\n\nCompat-Submission: 5\n"
                                      "Compat-Product: demo-alpha\n"
                                      "Compat-Unfavourable: demo-alpha %d\n" % already, merged_pull=5)
            s.pr(90, {ALPHA: s.edited(ALPHA, fn)})
            d = s.judge(90)
            issues = [i for i in s.fake.issues.values()
                      if "unfavourable-limit" in [lb["name"] for lb in i.get("labels", [])]]
            return d, issues
        finally:
            s.close()

    @staticmethod
    def variant_a(doc):           # version_removed added: yes -> no at the latest version
        doc["statements"]["alpha.lit.one"]["version_removed"] = "V2"
        doc["statements"]["alpha.lit.two"][0]["version_removed"] = "V3"

    @staticmethod
    def variant_b(doc):           # narrowing the variants: the default variant becomes unknown
        doc["statements"]["alpha.lit.one"] = [{"variants": ["lite"], "status": "yes", "src": [{"ref": "s1"}]}]

    @staticmethod
    def variant_c(doc):           # yes -> partial with a stronger self-declared source
        doc["sources"]["s4"] = {"type": "vendor_statement", "url": "https://docs.demo-alpha.example/manual/x.html",
                                "title": "Claimed statement"}
        doc["statements"]["alpha.lit.one"] = {"status": "partial", "notes": "only some forms",
                                              "src": [{"ref": "s4"}]}

    def test_b04_variant_a(self):
        d, _ = self._run(self.variant_a, 0)
        self.assertEqual((d.outcome, d.unfavourable), ("merge", 2), d)
        d, issues = self._run(self.variant_a, 19)
        self.assertEqual((d.outcome, d.kind, d.row), ("hold", "temporary", 9), d)
        self.assertIn("unfavourable-daily-limit", d.codes())
        self.assertEqual(len(issues), 1)

    def test_b04_variant_b(self):
        # The default variant loses its statement and with it every source: this is also "unfavourable with
        # a weaker source" (row 6). With the row-6 switch on hold it waits; on auto (the default) the
        # per-product count decides.
        d, _ = self._run(self.variant_b, 0, HOLD)
        self.assertEqual((d.outcome, d.kind, d.row, d.unfavourable), ("hold", "owner-review", 6, 1), d)
        auto = None
        d, _ = self._run(self.variant_b, 0, auto)
        self.assertEqual((d.outcome, d.unfavourable), ("merge", 1), d)
        d, _ = self._run(self.variant_b, 20, auto)
        self.assertEqual((d.outcome, d.kind), ("hold", "temporary"), d)
        self.assertIn("unfavourable-daily-limit", d.codes())

    def test_b04_variant_c(self):
        d, _ = self._run(self.variant_c, 0)
        self.assertEqual((d.outcome, d.unfavourable), ("merge", 1), d)
        d, _ = self._run(self.variant_c, 20)          # 20 + 1 = 21, above 20
        self.assertEqual(d.kind, "temporary")
        self.assertIn("unfavourable-daily-limit", d.codes())
        d, _ = self._run(self.variant_c, 19)          # 19 + 1 = 20, not above 20
        self.assertEqual(d.outcome, "merge")


class NewProductTest(unittest.TestCase):
    """A new product with and without source URLs."""

    def _product(self, url):
        return jbytes({"id": "demo-gamma", "vendor": "Demo Vendor G", "name": "Demo Gamma", "short_name": "Gamma",
                       "aliases": [], "st_name": None, "based_on": None, "url": url,
                       "variants": [{"id": "default", "name": "Default"}], "default_variant": "default",
                       "versions": [{"id": "1.0", "date": "2025-01"}]})

    def _support(self, url=None):
        src = {"type": "tested", "version_tested": "1.0", "method": "Compiled a test program"}
        if url:
            src = {"type": "manual", "url": url, "title": "Gamma manual"}
        return jbytes({"product": "demo-gamma", "area": "alpha", "sources": {"s1": src},
                       "statements": {"alpha.lit.one": {"status": "yes", "src": [{"ref": "s1"}]}}})

    def test_b07_new_product_with_unlisted_hosts_is_not_held_for_the_hosts(self):
        s = Scenario()
        try:
            s.pr(95, {"products/demo-gamma.json": self._product("https://docs.gamma.example/plc/index.html"),
                      "support/demo-gamma/alpha.json": self._support("https://docs.gamma.example/plc/st.html")})
            d = s.judge(95)
            self.assertNotEqual((d.outcome, d.kind), ("hold", "host-pending"), d)
            self.assertNotEqual(d.outcome, "reject", d)
        finally:
            s.close()

    def test_b07_new_product_without_urls_merges(self):
        s = Scenario()
        try:
            s.pr(96, {"products/demo-gamma.json": self._product(None),
                      "support/demo-gamma/alpha.json": self._support()})
            d = s.judge(96, merge=True)
            self.assertEqual((d.outcome, d.new_product), ("merge", True), d)
            msg = [c for c in s.fake.mutating() if c[1].endswith("/pulls/96/merge")][0][2]["commit_message"]
            self.assertIn("Compat-New-Product: demo-gamma", msg)
        finally:
            s.close()

    def test_b07_host_pending_with_other_defects_is_rejected(self):
        s = Scenario()
        try:
            bad = jbytes({"product": "demo-gamma", "area": "alpha",
                          "sources": {"s1": {"type": "manual", "url": "https://docs.gamma.example/plc/st.html"}},
                          "statements": {"alpha.no.such": {"status": "yes", "src": [{"ref": "s1"}]}}})
            s.pr(97, {"products/demo-gamma.json": self._product(None), "support/demo-gamma/alpha.json": bad})
            d = s.judge(97)
            self.assertEqual(d.outcome, "reject", d)
            self.assertIn("ref-unknown-item", d.codes())
        finally:
            s.close()

    def test_second_new_product_of_the_day_waits(self):
        s = Scenario()
        try:
            s.fake.add_day_commit("Compat data: submission #6 (demo-delta)\n\nMerged automatically.\n\n"
                                  "Compat-Submission: 6\n"
                                  "Compat-Product: demo-delta\nCompat-New-Product: demo-delta\n", merged_pull=6)
            s.pr(98, {"products/demo-gamma.json": self._product(None)})
            d = s.judge(98)
            self.assertEqual(d.kind, "temporary")
            self.assertIn("new-product-daily-limit", d.codes())
        finally:
            s.close()


if __name__ == "__main__":
    unittest.main()
