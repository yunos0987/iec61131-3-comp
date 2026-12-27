"""Hardening: products without versions; documents and --help; sweep order, open-submission count, day
counts, owner Issue, multi-merge sweep, empty manifest; build output after a write failure, publish workflow;
pinned Python / Unicode tables; trailer completeness; weaker-source flag of the review list. (The Python
invocations of the workflows are checked in tests/test_p2_misc.py WorkflowStaticTest.)
"""

import ast
import contextlib
import datetime
import inspect
import io
import itertools
import json
import os
import re
import sys
import textwrap
import unittest
import unicodedata
from unittest import mock

from tests import helpers
from tests.p2util import NOW, Scenario, jbytes, limited
from tests.test_p2_misc import _run_blocks
from tools.compat import automation, build as build_mod, cli, collect, display
from tools.compat import judge as J
from tools.compat.errors import REASONS
from tools.compat.gh import GitHub

ALPHA = "support/demo-alpha/alpha.json"
BETA_ALPHA = "support/demo-beta/alpha.json"
BOT = "github-actions[bot]"
COMMIT = "0123456789abcdef0123456789abcdef01234567"
TIME = "2026-11-10T12:00:00Z"
WORKFLOWS = os.path.join(helpers.REPO, ".github", "workflows")


def set_notes(text):
    def f(doc):
        doc["statements"]["alpha.lit.one"]["notes"] = text
    return f


def genuine(number, contributor, pid="demo-alpha", **kw):
    title, body = automation.commit_message(number, contributor, J._d("merge", None, 11, [], product=pid, **kw))
    return title + "\n\n" + body


def bot_comment(cid, judged):
    body = automation.MARKER + "\n**Result: on hold for now.**\n\nSubmission #1, contributor x.\n"
    if judged:
        body += "Judged (UTC): %s.\n" % judged
    return {"id": cid, "body": body, "user": {"login": BOT}}


def run_main(argv, env=None):
    """cli.main in this process: (exit status, stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), \
            mock.patch.dict(os.environ, env or {}, clear=False):
        code = cli.main(argv)
    return code, out.getvalue(), err.getvalue()


# ---------------------------------------------------------------------------
GAMMA = {"id": "demo-gamma", "vendor": "Demo Vendor G", "name": "Demo Gamma", "short_name": "Gamma", "aliases": [],
         "st_name": None, "based_on": None, "url": None, "variants": [{"id": "default", "name": "Default"}],
         "default_variant": "default", "versions": []}


def gamma_support(**sources):
    srcs = {"s1": {"type": "manual", "url": "https://docs.demo-gamma.example/manual/a.html", "title": "Manual G"}}
    srcs.update(sources)
    return {"product": "demo-gamma", "area": "alpha", "sources": srcs,
            "statements": {"alpha.lit.one": {"status": "yes", "src": [{"ref": k} for k in sorted(srcs)]}}}


class VersionlessProductTest(unittest.TestCase):
    """A product with versions [] (latest_version null) through validate, derivation, build and snapshot;
    a version reference on it is refused with a reason that says to register a version first."""

    def setUp(self):
        self.tree = helpers.materialize("valid")
        self.tmp = os.path.dirname(self.tree)
        helpers.save(os.path.join(self.tree, "products", "demo-gamma.json"), GAMMA)
        hosts = os.path.join(self.tree, "policy", "source-hosts.json")
        doc = helpers.load(hosts)
        doc["products"]["demo-gamma"] = [{"host": "docs.demo-gamma.example", "path_prefix": "/manual/"}]
        helpers.save(hosts, doc)
        self.support = os.path.join(self.tree, "support", "demo-gamma", "alpha.json")
        helpers.save(self.support, gamma_support())

    def tearDown(self):
        helpers.cleanup(self.tree)

    def test_validate_derive_build_and_snapshots(self):
        code, res, _ = helpers.run_cli_json("validate", self.tree)
        self.assertEqual((code, res["findings"]), (0, []))
        code, out, _ = helpers.run_cli("effective-state", "--tree", self.tree, "--reviewed-tree", self.tree,
                                       "--product", "demo-gamma")
        self.assertEqual(code, 0, out)
        self.assertIn("demo-gamma", json.loads(out))
        out_dir = os.path.join(self.tmp, "out")
        code, res, _ = helpers.run_cli_json("build", "--tree", self.tree, "--reviewed-tree", self.tree,
                                            "--out", out_dir)
        self.assertEqual((code, res["findings"]), (0, []), res)
        overview = helpers.load(os.path.join(out_dir, "v1", "overview.json"))
        gamma = [p for p in overview["products"] if p["id"] == "demo-gamma"]
        self.assertEqual([p["latest_version"] for p in gamma], [None])
        page = helpers.load(os.path.join(out_dir, "v1", "pages", "index.json"))
        self.assertEqual([(p["versions"], p["latest_version"]) for p in page["products"] if p["id"] == "demo-gamma"],
                         [([], None)])
        snap = os.path.join(self.tmp, "snap")
        for args in (["--page", "index"], ["--page", "oo"], ["--overview"]):
            code, res, _ = helpers.run_cli_json("export-snapshot", "--dist", out_dir, "--out", snap, *args)
            self.assertEqual((code, res["findings"]), (0, []), (args, res))
        self.assertTrue(os.path.isfile(os.path.join(snap, "overview.js")))

    def test_version_reference_needs_a_registered_version(self):
        # version_tested is free (the version as the About box shows it); only version_added / version_removed
        # need a registered version
        cases = [
            (gamma_support(s2={"type": "tested", "version_tested": "V1", "method": "Compiled a test"}), []),
            (gamma_support(s2={"type": "tested", "method": "Compiled a test"}),
             [("source-tested-incomplete", "/sources/s2")]),
        ]
        added = gamma_support()
        added["statements"]["alpha.lit.one"]["version_added"] = "V1"
        cases.append((added, [("version-not-registered", "/statements/alpha.lit.one/version_added")]))
        for doc, expect in cases:
            helpers.save(self.support, doc)
            code, res, _ = helpers.run_cli_json("validate", self.tree)
            self.assertEqual(code, 1 if expect else 0)
            self.assertEqual([(f["code"], f["pointer"]) for f in res["findings"]], expect)
        self.assertIn("register one with the product form", REASONS["version-not-registered"])

    def test_submission_with_a_tested_source_of_an_unregistered_version_is_not_rejected(self):
        s = Scenario()
        try:
            doc = gamma_support(s2={"type": "tested", "version_tested": "V1", "method": "Compiled a test"})
            doc["sources"] = {"s2": doc["sources"]["s2"]}
            doc["statements"]["alpha.lit.one"]["src"] = [{"ref": "s2"}]
            s.pr(1, {"products/demo-gamma.json": jbytes(GAMMA), "support/demo-gamma/alpha.json": jbytes(doc)})
            d = s.judge(1)
            self.assertNotEqual(d.outcome, "reject", d)
            self.assertNotIn("version-not-registered", d.codes())
        finally:
            s.close()


# ---------------------------------------------------------------------------
class DocumentsAndHelpTest(unittest.TestCase):
    """Documents and --help."""

    def _read(self, rel):
        with open(os.path.join(helpers.REPO, *rel.split("/")), encoding="utf-8") as f:
            return f.read()

    def test_no_reference_to_plan_or_review_sections_outside_the_repository(self):
        pattern = re.compile(r"計画 ?[0-9]|\bplan [0-9]|\(plan|\breview [A-Z]{1,2}-?[0-9]|research/|reviews/|plan-v")
        for rel in ("README.md", "README.ja.md", "CONTRIBUTING.md", "SECURITY.md", "docs/operations.md",
                    "docs/judging.md", "docs/dist-v1.md"):
            self.assertEqual(pattern.findall(self._read(rel)), [], rel)

    def test_no_reference_to_private_ids_in_code_policy_schema_and_workflows(self):
        """Comments, docstrings, $comments and titles name public places (CONTRIBUTING.md rules, chapters of
        docs/), not the ids of the private plan, its reviews or work packets."""
        pattern = re.compile(r"計画 ?[0-9]|決定 ?[0-9]|\bplan [0-9]|\(plan|\breview [A-Z]{1,2}-?[0-9]|\b[BS]-[0-9]{2}\b"
                             r"|\bP[0-9][a-d]?\b|\bdecisions? [0-9]|research/|reviews/|plan-v")
        rels = ["compat.py", "policy/automerge.json"]
        for top in ("tools", "schema", ".github/workflows"):
            for base, dirs, files in os.walk(os.path.join(helpers.REPO, *top.split("/"))):
                dirs[:] = [d for d in dirs if d != "__pycache__"]
                rels += [os.path.relpath(os.path.join(base, n), helpers.REPO).replace(os.sep, "/") for n in files
                         if n.endswith((".py", ".json", ".yml"))]
        for rel in sorted(rels):
            self.assertEqual(pattern.findall(self._read(rel)), [], rel)
        self.assertNotIn("plan", automation.commit_message(5, "example-user", J.Decision("merge", None, 11, []))[1])

    def test_guidance_for_a_product_without_versions(self):
        text = self._read("CONTRIBUTING.md")
        en, ja = text.split("## 日本語", 1)
        for part in (en, ja):
            self.assertIn("`version-not-registered`", part)
            self.assertIn("Correct product information", part)

    @staticmethod
    def _dispatched():
        """Commands the dispatcher handles: automation.COMMANDS plus every string that cli._run compares
        with args.command."""
        tree = ast.parse(textwrap.dedent(inspect.getsource(cli._run)))
        names = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Compare) and isinstance(node.left, ast.Attribute) and node.left.attr == "command":
                for comp in node.comparators:
                    for c in ast.walk(comp):
                        if isinstance(c, ast.Constant) and isinstance(c.value, str):
                            names.add(c.value)
        return names | set(automation.COMMANDS)

    def test_help_lists_every_command(self):
        code, out, _ = helpers.run_cli("--help")
        self.assertEqual(code, 0)
        listed = set(re.search(r"\{([a-z0-9,-]+)\}", out).group(1).split(","))     # a name may hold a digit
        self.assertEqual(listed, self._dispatched())
        for name in automation.COMMANDS:
            self.assertRegex(out, r"(?m)^    %s(?: |$)" % re.escape(name))

    def test_gh_http_docstring_names_existing_tests(self):
        from tools.compat import gh_http
        named = re.findall(r"tests/[A-Za-z0-9_/]+\.py", gh_http.__doc__)
        self.assertTrue(named)
        for rel in named:
            self.assertTrue(os.path.isfile(os.path.join(helpers.REPO, *rel.split("/"))), rel)


# ---------------------------------------------------------------------------
class SweepOrderTest(unittest.TestCase):
    """The held window is ordered by the time of the last judgment, read from the bot's own comment."""

    def test_order_and_missing_time(self):
        judged = {5: "2026-11-10T10:00:00Z", 3: "2026-11-10T11:00:00Z", 9: None, 4: "2026-11-10T10:00:00Z"}
        self.assertEqual(automation.held_window(judged, size=3), [9, 4, 5])

    def test_others_cannot_keep_a_submission_out_of_the_window(self):
        s = Scenario(policy=limited())               # accounts that the age rule applies to (not a person's)
        try:
            fake = s.fake
            # 25 held submissions of 25 other accounts younger than the minimum age, so that every judgment holds
            # them again (one account keeps at most one open submission: a later one over the open limit is closed)
            others = list(range(2, 27))
            for n in others:
                fake.add_user("example-other%d" % n, "2026-11-09T00:00:00Z")
                s.pr(n, {ALPHA: s.edited(ALPHA, set_notes("note %d" % n))}, author="example-other%d" % n,
                     labels=("hold-temporary",))
                # a forged comment (marker and an old time) by the account itself comes first ...
                forged = dict(bot_comment(7000 + n, "2000-01-01T00:00:00Z"), user={"login": "example-other%d" % n})
                # ... and the automation's comment says they were judged an hour ago
                fake.comments[n] = [forged, bot_comment(8000 + n, "2026-11-10T11:00:00Z")]
            s.pr(40, {ALPHA: s.edited(ALPHA, set_notes("victim"))}, author="example-user", labels=("hold-retry",))
            fake.comments[40] = [bot_comment(8040, "2026-11-10T10:00:00Z")]
            res = automation.sweep(s.ctx())
            self.assertIn(40, res)
            self.assertEqual(len(res), automation.SWEEP_MAX)
            self.assertIn("Judged (UTC): 2026-11-10T12:00:00Z.", fake.comments[40][-1]["body"])
            first = set(res)
            res2 = automation.sweep(s.ctx(now=NOW + datetime.timedelta(hours=1)))
            self.assertEqual(first | set(res2), set(others) | {40})       # every held one within 2 runs
        finally:
            s.close()


class OpenSubmissionTest(unittest.TestCase):
    """Pull requests the automation created from an author's Issues count while they are open."""

    def _setup(self, s):
        s.fake.add_issue(10, author="example-user", state="closed")       # the author closed the Issue
        s.pr(11, {ALPHA: s.edited(ALPHA, set_notes("from issue"))}, author=BOT, user_type="Bot",
             head_ref="compat/issue-10", head_repo="OWNER/REPO")
        s.fake.issues[11]["title"] = "Submission from issue #10"
        s.fake.add_issue(12, author="example-other", state="closed")      # another author's bot pull request
        s.pr(13, {ALPHA: s.edited(ALPHA, set_notes("other"))}, author=BOT, user_type="Bot",
             head_ref="compat/issue-12", head_repo="OWNER/REPO")
        s.fake.issues[13]["title"] = "Submission from issue #12"
        s.pr(20, {BETA_ALPHA: s.edited(BETA_ALPHA, lambda d: d["statements"]["alpha.lit.one"].update(notes="x"))})

    def test_open_bot_pull_request_counts_after_its_issue_closed(self):
        # judged: a later form submission of the same author (the open limit counts form submissions and a
        # person's own pull requests separately, so the person's pull request #20 is not the one to judge here);
        # the open limit applies to accounts other than a person's: the scenario lists no unlimited type
        s = Scenario(policy=limited())
        try:
            self._setup(s)
            s.fake.add_issue(30, author="example-user")
            s.pr(31, {BETA_ALPHA: s.edited(BETA_ALPHA, lambda d: d["statements"]["alpha.lit.one"].update(notes="y"))},
                 author=BOT, user_type="Bot", head_ref="compat/issue-30", head_repo="OWNER/REPO")
            d = s.judge(31)
            self.assertEqual((d.outcome, d.kind, d.codes()), ("hold", "temporary", ["author-open-limit"]), d)
            s.fake.issues[11]["state"] = "closed"                           # merged or closed: no longer counted
            self.assertNotIn("author-open-limit", s.judge(31).codes())
            # the person's own pull request is a submission of the other kind: not held by the form submission
            self.assertNotIn("author-open-limit", s.judge(20).codes())
        finally:
            s.close()

    def test_bot_pull_request_itself_and_page_proposals_are_not_counted(self):
        s = Scenario()
        try:
            self._setup(s)
            s.fake.issues[11]["state"] = "closed"
            s.fake.add_issue(5, author="example-user", labels=("page-proposal",))
            self.assertEqual(s.judge(20).outcome, "merge")
            gh = GitHub(s.fake, "OWNER/REPO")
            repo = s.policy["automerge"]["repository"]
            s.fake.issues[11]["state"] = "open"
            # judging the bot pull request #11 itself (key 10): its own Issue and pull request are excluded
            self.assertEqual(collect.open_submissions(gh, repo, "example-user", {11, 10}, 10, NOW), 0)
            self.assertEqual(collect.open_submissions(gh, repo, "example-user", {20, None}, 20, NOW), 1)
        finally:
            s.close()

    def test_search_cap_is_a_retry(self):
        s = Scenario(policy=limited())          # an account with the open limit: its submissions are counted
        try:
            self._setup(s)
            with mock.patch.object(GitHub, "search_issues_checked",
                                   lambda self, q, max_pages=10: ([{"number": 1}] * collect.SEARCH_MAX, False)):
                d = s.judge(20)
            self.assertEqual((d.outcome, d.kind, d.codes()), ("hold", "retry", ["open-count-incomplete"]))
        finally:
            s.close()


class DayCountTest(unittest.TestCase):
    """A commit counts only as the merge commit the API reports; the automation's own commit
    that does not parse is a finding, a forged one is skipped silently."""

    def setUp(self):
        self.s = Scenario()

    def tearDown(self):
        self.s.close()

    def counts(self):
        return collect.day_counts(GitHub(self.s.fake, "OWNER/REPO"), "main", NOW, BOT)

    def test_repeated_genuine_message_counts_once(self):
        msg = genuine(13, "example-other", unfavourable=4)
        sha = self.s.fake.add_day_commit(msg, merged_pull=13)
        self.s.fake.add_day_commit(msg)                        # the same text again (for example a re-applied revert)
        self.assertEqual(self.s.fake.pulls[13]["merge_commit_sha"], sha)
        self.assertEqual(self.counts(), {"by_author": {"example-other": 1}, "unfavourable": {"demo-alpha": 4},
                                         "new_products": 0})

    def test_missing_merge_commit_sha_is_a_finding(self):
        self.s.fake.add_day_commit(genuine(14, "example-other"), merged_pull=14, merge_sha="")
        with self.assertRaises(collect.CollectError) as cm:
            self.counts()
        self.assertEqual(cm.exception.reason, "day-count-incomplete")
        self.s.pr(30, {ALPHA: self.s.edited(ALPHA, set_notes("ok"))})
        d = self.s.judge(30)
        self.assertEqual((d.outcome, d.kind, d.codes()), ("hold", "retry", ["day-count-incomplete"]))

    def test_automation_commit_that_does_not_parse_is_a_finding(self):
        bad = genuine(15, "example-other") + "Compat-Future-Trailer: x\n"
        self.s.fake.add_day_commit(bad, merged_pull=15)
        with self.assertRaises(collect.CollectError) as cm:
            self.counts()
        self.assertEqual(cm.exception.reason, "day-count-incomplete")

    def test_forged_commit_that_does_not_parse_is_skipped(self):
        bad = genuine(16, "example-other") + "Compat-Future-Trailer: x\n"
        self.s.fake.add_day_commit(genuine(16, "example-other"), merged_pull=16)    # the real merge commit
        self.s.fake.add_day_commit(bad)                                              # another account's copy
        self.assertEqual(self.counts()["by_author"], {"example-other": 1})

    def test_submission_trailer_must_equal_the_title(self):
        msg = genuine(17, "example-other").replace("Compat-Submission: 17", "Compat-Submission: 18")
        self.assertIsNone(collect.automation_trailers(msg))
        self.s.fake.add_day_commit(msg, merged_pull=17)                              # as the merge commit
        with self.assertRaises(collect.CollectError):
            self.counts()

    def test_submission_trailer_mismatch_in_a_forged_commit_is_skipped(self):
        msg = genuine(17, "example-other").replace("Compat-Submission: 17", "Compat-Submission: 18")
        self.s.fake.add_day_commit(msg, merged_pull=17, merge_sha="e" * 40)
        self.assertEqual(self.counts(), {"by_author": {}, "unfavourable": {}, "new_products": 0})


class OwnerIssueTest(unittest.TestCase):
    """submission-exceeds-daily-limit opens (or updates, never duplicates) the owner Issue."""

    @staticmethod
    def two_unfavourable(doc):
        doc["statements"]["alpha.lit.one"]["version_removed"] = "V2"
        doc["statements"]["alpha.lit.two"][0]["version_removed"] = "V3"

    def test_one_issue_per_product_updated_in_place(self):
        # the per-product limit applies to accounts other than a person's (p2util.limited)
        s = Scenario(policy=limited(
            {"automerge": lambda d: d["limits"].update(max_unfavourable_per_product_per_day=1)}))
        try:
            def issues():
                return [i for i in s.fake.issues.values()
                        if "unfavourable-limit" in [lb["name"] for lb in i.get("labels", [])]]
            s.pr(20, {ALPHA: s.edited(ALPHA, self.two_unfavourable)})
            d = s.judge(20)
            self.assertEqual((d.kind, d.row, d.codes()), ("owner-review", 9, ["submission-exceeds-daily-limit"]))
            self.assertEqual(len(issues()), 1)
            self.assertEqual(issues()[0]["title"], "Unfavourable-change limit reached: demo-alpha")
            self.assertIn("#20 (`submission-exceeds-daily-limit`)", issues()[0]["body"])
            s.pr(21, {ALPHA: s.edited(ALPHA, self.two_unfavourable)}, author="example-other")
            s.judge(21)
            self.assertEqual(len(issues()), 1)
            self.assertIn("#21 (`submission-exceeds-daily-limit`)", issues()[0]["body"])
        finally:
            s.close()

    def test_no_issue_when_another_limit_is_the_cause(self):
        s = Scenario(policy={"automerge": lambda d: d["limits"].update(max_new_products_per_day=0)})
        try:
            s.pr(22, {"products/demo-gamma.json": jbytes(GAMMA)})
            d = s.judge(22)
            self.assertEqual((d.kind, d.codes()), ("owner-review", ["submission-exceeds-daily-limit"]))
            self.assertFalse(d.owner_issue)
        finally:
            s.close()


class SweepAndManifestTest(unittest.TestCase):
    """Two queued submissions in one sweep; the empty-manifest check."""

    def test_two_queued_submissions(self):
        s = Scenario()
        try:
            s.pr(30, {ALPHA: s.edited(ALPHA, set_notes("thirty"))}, labels=("merge-queued",))
            beta = s.edited(BETA_ALPHA, lambda d: d["statements"]["alpha.lit.one"].update(notes="x"))
            s.pr(31, {BETA_ALPHA: beta}, author="example-other", labels=("merge-queued",))
            res = automation.sweep(s.ctx())
            # #31 is judged against the tip that #30's merge left (its test merge commit still names the old tip,
            # as on GitHub, and is not read) and merged in the same run
            self.assertEqual(s.fake.merged, [30, 31])
            self.assertEqual((res[31].outcome, res[31].codes()), ("merge", []))
            self.assertEqual(s.labels(31), [])
            counts = collect.day_counts(GitHub(s.fake, "OWNER/REPO"), "main", NOW, BOT)
            self.assertEqual(counts["by_author"], {"example-user": 1, "example-other": 1})
        finally:
            s.close()

    def test_empty_manifest_is_not_a_pass(self):
        self.assertEqual(automation.verify_content_commit({"files": []}, {}, {}), ["manifest:empty"])
        self.assertEqual(automation.verify_content_commit({}, {}, {}), ["manifest:empty"])


# ---------------------------------------------------------------------------
class BuildWriteTest(unittest.TestCase):
    """After a failure anywhere in writing the output, <out> holds the complete previous v1 or the complete
    new one, no .v1-new-* remains, and the command exits non-zero."""

    def setUp(self):
        self.tree = helpers.materialize("valid")
        self.tmp = os.path.dirname(self.tree)
        self.out = os.path.join(self.tmp, "out")
        build_mod.build(self.tree, self.tree, self.out, COMMIT, TIME)
        self.before = self.content(self.out)
        helpers.json_set(os.path.join(self.tree, *ALPHA.split("/")), "/statements/alpha.lit.one/status", "no")
        fresh = os.path.join(self.tmp, "fresh")
        build_mod.build(self.tree, self.tree, fresh, COMMIT, TIME)
        self.after = self.content(fresh)
        self.assertNotEqual(self.before, self.after)

    def tearDown(self):
        helpers.cleanup(self.tree)

    @staticmethod
    def content(out):
        return {p: data for p, (_size, _mtime, data) in helpers.snapshot_dir(os.path.join(out, "v1")).items()}

    def _fail(self, patch_name, should_fail):
        real = getattr(build_mod, patch_name)

        def failing(*args):
            if should_fail(*args):
                raise OSError("injected failure")
            return real(*args)
        with mock.patch.object(build_mod, patch_name, failing):
            with self.assertRaises(OSError):
                build_mod.build(self.tree, self.tree, self.out, COMMIT, TIME)

    def assert_previous(self):
        self.assertEqual(sorted(os.listdir(self.out)), ["v1"])
        self.assertEqual(self.content(self.out), self.before)

    def test_failure_before_writing(self):
        self._fail("_write_file", lambda target, data: True)            # the first file
        self.assert_previous()

    def test_failure_during_writing(self):
        calls = []
        self._fail("_write_file", lambda target, data: calls.append(target) or len(calls) > 3)
        self.assert_previous()

    def test_failure_moving_the_previous_output_aside(self):
        self._fail("_rename", lambda src, dst: ".v1-old-" in dst)
        self.assert_previous()

    def test_failure_at_the_final_rename_restores_the_previous_output(self):
        self._fail("_rename", lambda src, dst: ".v1-new-" in src)
        self.assert_previous()

    def test_success_after_a_failure_gives_the_complete_new_output(self):
        self._fail("_rename", lambda src, dst: ".v1-new-" in src)
        build_mod.build(self.tree, self.tree, self.out, COMMIT, TIME)
        self.assertEqual(sorted(os.listdir(self.out)), ["v1"])
        self.assertEqual(self.content(self.out), self.after)

    def test_failure_without_previous_output_leaves_nothing(self):
        out = os.path.join(self.tmp, "new-out")
        real = build_mod._rename
        with mock.patch.object(build_mod, "_rename",
                               lambda src, dst: (_ for _ in ()).throw(OSError("x")) if ".v1-new-" in src
                               else real(src, dst)):
            with self.assertRaises(OSError):
                build_mod.build(self.tree, self.tree, out, COMMIT, TIME)
        self.assertFalse(os.path.lexists(out))

    def test_build_command_exits_non_zero(self):
        real = build_mod._rename
        with mock.patch.object(build_mod, "_rename",
                               lambda src, dst: (_ for _ in ()).throw(OSError("x")) if ".v1-new-" in src
                               else real(src, dst)):
            code, out, _ = run_main(["build", "--tree", self.tree, "--reviewed-tree", self.tree, "--out", self.out])
        self.assertEqual((code, out.splitlines()), (1, ["build-write-failed\tv1\t"]))
        self.assert_previous()

    def test_publish_does_not_send_after_a_write_failure(self):
        s = Scenario()
        try:
            with mock.patch.object(build_mod, "_write_file", mock.Mock(side_effect=OSError("x"))):
                self.assertEqual(automation.publish(s.ctx()), "publish-build-failed")
            self.assertNotIn("dist", s.fake.refs)
            self.assertFalse([c for c in s.fake.mutating() if "/git/" in c[1]])
        finally:
            s.close()

    def test_publish_workflow_cannot_push_after_a_failed_build(self):
        """Static: the workflows that publish run one command, have no git push, no step that runs after a
        failure, and publish() builds before its first write to GitHub and returns from every build failure."""
        for name, cmd in (("publish.yml", "publish"), ("sweep.yml", "sweep")):
            with open(os.path.join(WORKFLOWS, name), encoding="utf-8") as f:
                text = f.read()
            self.assertNotRegex(text, r"(?i)git\s+push", name)
            self.assertNotIn("continue-on-error", text, name)
            self.assertNotRegex(text, r"(?i)(always|failure|cancelled)\s*\(", name)
            runs = [ln.strip() for ln in _run_blocks(text) if ln.strip()]
            self.assertEqual(runs, ["python -I -B compat.py %s --execute" % cmd], name)
        tree = ast.parse(textwrap.dedent(inspect.getsource(automation.publish)))
        writes = [n.lineno for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                  and n.func.attr in ("create_blob", "create_tree", "create_commit", "create_ref", "update_ref")
                  or isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "_write_output_tree"]
        self.assertTrue([n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
                         and n.func.id == "_write_output_tree"])         # the trees are written by this helper
        tries = [t for t in ast.walk(tree) if isinstance(t, ast.Try) and any(
            isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute) and c.func.attr == "build"
            for b in t.body for c in ast.walk(b))]
        self.assertEqual(len(tries), 1)
        self.assertLess(max(n.lineno for n in ast.walk(tries[0]) if hasattr(n, "lineno")), min(writes))
        caught = [ast.unparse(h.type) for h in tries[0].handlers]
        self.assertEqual(sorted(caught), ["OSError", "build_mod.BuildError"])
        for h in tries[0].handlers:
            self.assertIsInstance(h.body[-1], ast.Return)


# ---------------------------------------------------------------------------
class UnicodeTablesTest(unittest.TestCase):
    """The workflows pin the Python version; validation reports other Unicode tables."""

    def test_workflows_pin_the_python_version(self):
        found = {}
        for name in sorted(os.listdir(WORKFLOWS)):
            with open(os.path.join(WORKFLOWS, name), encoding="utf-8") as f:
                found[name] = re.findall(r"(?m)^\s*python-version:\s*\"?([^\"\s]+)\"?\s*$", f.read())
        self.assertEqual(len(found), 5)
        for name, values in found.items():
            self.assertEqual(values, [display.PINNED_PYTHON], name)

    @unittest.skipUnless(sys.version_info[:2] == tuple(int(x) for x in display.PINNED_PYTHON.split(".")),
                         "runs on the pinned Python only")
    def test_pinned_python_has_the_pinned_unicode_version(self):
        self.assertEqual(unicodedata.unidata_version, display.PINNED_UNICODE)

    def test_mismatch_is_detected(self):
        self.assertIsNone(display.unicode_mismatch(display.PINNED_UNICODE))
        self.assertEqual(display.unicode_mismatch("99.0.0"), ("99.0.0", display.PINNED_UNICODE))

    def test_validate_warns_locally_and_fails_in_ci(self):
        tree = helpers.materialize("valid")
        try:
            with mock.patch.object(display, "PINNED_UNICODE", "0.0.0"):
                code, out, err = run_main(["validate", tree], env={"GITHUB_ACTIONS": ""})
                self.assertEqual((code, out), (0, ""))
                self.assertIn("warning: unicode-version-mismatch", err)
                code, out, err = run_main(["validate", tree], env={"GITHUB_ACTIONS": "true"})
                self.assertEqual((code, out.splitlines()), (1, ["unicode-version-mismatch\t\t"]))
            with mock.patch.object(display, "PINNED_UNICODE", unicodedata.unidata_version):
                code, out, err = run_main(["validate", tree], env={"GITHUB_ACTIONS": "true"})
                self.assertEqual((code, out, err), (0, "", ""))
        finally:
            helpers.cleanup(tree)

    def test_execute_stops_before_sending(self):
        s = Scenario()
        try:
            gh = GitHub(s.fake, "OWNER/REPO", execute=True, out=io.StringIO())
            out = io.StringIO()
            with mock.patch.object(display, "PINNED_UNICODE", "0.0.0"), \
                    mock.patch.object(automation, "make_github", lambda args, policy, out=None: (gh, NOW)):
                code = automation.main(["halt", "--execute", "--checkout", s.checkout], out)
            self.assertEqual((code, out.getvalue().splitlines()), (1, ["unicode-version-mismatch\t\t"]))
            self.assertEqual(s.fake.calls, [])
        finally:
            s.close()


# ---------------------------------------------------------------------------
class TrailerCompletenessTest(unittest.TestCase):
    """Every line commit_message() can write is accepted by the trailer pattern."""

    def test_every_combination_parses(self):
        large = sorted(J.LARGE_SWITCH)
        subsets = [[]] + [[c] for c in large] + [large]
        n = 0
        for pid, unfav, new, lg, weaker, login, number in itertools.product(
                (None, "demo-alpha", "a" + "b" * 19 + "-c1234" * 4), (0, 1, 2500), (False, True), subsets, (0, 7),
                ("example-user", "A" * 39), (1, 999999999)):
            d = J._d("merge", None, 11, [], product=pid, unfavourable=unfav, new_product=new, large=lg, weaker=weaker)
            title, body = automation.commit_message(number, login, d)
            msg = title + "\n\n" + body
            for line in msg.rstrip("\n").split("\n\n")[-1].split("\n"):
                self.assertIsNotNone(collect.TRAILER_RE.fullmatch(line), line)
            tr = collect.automation_trailers(msg)
            self.assertIsNotNone(tr, msg)
            self.assertEqual(tr["submission"], number)
            self.assertNotIn(login, msg)                                    # no login (D39)
            n += 1
        self.assertGreater(n, 1000)

    def test_every_trailer_key_written_by_the_tools_is_known(self):
        with open(os.path.join(helpers.REPO, "tools", "compat", "automation.py"), encoding="utf-8") as f:
            keys = set(re.findall(r"\"Compat-([A-Za-z-]+): ", f.read()))
        self.assertTrue(keys)
        for k in sorted(keys):
            self.assertIsNotNone(collect.TRAILER_RE.fullmatch("Compat-%s: x" % k), k)


# ---------------------------------------------------------------------------
def weaker_base(doc):
    # before: [std yes manual, lite yes manual]
    doc["statements"]["alpha.lit.two"] = [{"variants": ["std"], "status": "yes", "src": [{"ref": "s1"}]},
                                          {"variants": ["lite"], "status": "yes", "src": [{"ref": "s1"}]}]


def weaker_after(doc):
    # after: [std yes manual, lite no tested]
    doc["statements"]["alpha.lit.two"] = [{"variants": ["std"], "status": "yes", "src": [{"ref": "s1"}]},
                                          {"variants": ["lite"], "status": "no", "src": [{"ref": "s2"}]}]


class ReviewListWeakerTest(unittest.TestCase):
    """The review list flags a weaker source with the judge's comparison."""

    def test_judge_and_review_list_agree(self):
        s = Scenario(edits={ALPHA: weaker_base})
        try:
            s.pr(1, {ALPHA: s.edited(ALPHA, weaker_after)})
            d = s.judge(1)
            self.assertEqual((d.outcome, d.unfavourable, d.weaker), ("merge", 1, 1), d)
        finally:
            s.close()
        base = helpers.materialize("valid")
        cur = helpers.materialize("valid")
        try:
            for tree, fn in ((base, weaker_base), (cur, weaker_after)):
                p = os.path.join(tree, *ALPHA.split("/"))
                doc = helpers.load(p)
                fn(doc)
                helpers.save(p, doc)
            text = automation.review_queue_text(cur, base)
            self.assertIn("- unfavourable, weaker source: `alpha.lit.two`", text)
        finally:
            helpers.cleanup(base)
            helpers.cleanup(cur)


# ---------------------------------------------------------------------------
# Open-submission count, title-only commits, whole-line trailers, incomplete searches, future times, restore

def _victim(s):
    """Pull request #20 of example-user that merges when nothing else interferes."""
    s.pr(20, {BETA_ALPHA: s.edited(BETA_ALPHA, lambda d: d["statements"]["alpha.lit.one"].update(notes="x"))})


def _open_items(fake, start, count, author, pull=True, bot_title=False):
    for k in range(count):
        n = start + k
        fake.issues[n] = {"number": n, "user": {"login": author, "type": "User"}, "labels": [], "state": "open",
                          "title": "Submission from issue #%d" % (n - 1) if bot_title else "x",
                          **({"pull_request": {"url": "x"}} if pull else {})}


class OutsiderCannotHoldOthersTest(unittest.TestCase):
    """No search that can hold a judgment is filled by other accounts; the contributor's own volume still
    holds (also: an incomplete search answer holds). The accounts have the open limit (p2util.limited): a
    person's account is not searched at all."""

    def test_thousand_open_pull_requests_of_another_author(self):
        s = Scenario(policy=limited())
        try:
            _victim(s)
            before = s.judge(20)
            _open_items(s.fake, 2000, collect.SEARCH_MAX, "example-other")             # an outsider's pull requests
            _open_items(s.fake, 4000, collect.SEARCH_MAX, BOT, bot_title=True)          # and bot pull requests
            after = s.judge(20)
            self.assertEqual((before.outcome, after.outcome, after.codes()), ("merge", "merge", []))
        finally:
            s.close()

    def test_own_volume_still_reaches_the_cap(self):
        s = Scenario(policy=limited())
        try:
            _victim(s)
            _open_items(s.fake, 2000, collect.SEARCH_MAX, "example-user", pull=False)  # the contributor's own Issues
            d = s.judge(20)
            self.assertEqual((d.outcome, d.kind, d.codes()), ("hold", "retry", ["open-count-incomplete"]))
        finally:
            s.close()

    def test_incomplete_search_answer_holds(self):
        s = Scenario(policy=limited())
        try:
            _victim(s)
            s.fake.search_incomplete = True
            d = s.judge(20)
            self.assertEqual((d.outcome, d.kind, d.codes()), ("hold", "retry", ["open-count-incomplete"]))
        finally:
            s.close()


def _count_calls(fake, start):
    """(open-submission calls, all calls) made since index start of fake.calls."""
    calls = [c[1] for c in fake.calls[start:]]
    own = [c for c in calls if c.startswith("GET /search/issues") or c.startswith("GET /repos/OWNER/REPO/pulls?")]
    return len(own), len(calls)


OPEN_COUNT_BOUND = 10 + 1 + collect.RECENT_CLOSED_MAX      # open search pages + recently-closed page + lookups


class BoundedOpenCountTest(unittest.TestCase):
    """The open-submission count of one judgment makes a bounded number of calls, whatever the
    contributor's history; only the contributor's own recent volume can hold their own judgment. The accounts
    have the open limit (p2util.limited): a person's account is not counted at all."""

    def test_900_closed_issues_bounded_calls(self):
        s = Scenario(policy=limited())
        try:
            for k in range(900):                    # 880 closed long ago, 20 closed in the last 7 days
                s.fake.add_issue(100 + k, author="example-other", state="closed",
                                 closed_at="2025-01-01T00:00:00Z" if k < 880 else "2026-11-09T00:00:00Z")
            s.pr(5000, {ALPHA: s.edited(ALPHA, set_notes("x"))}, author="example-other")
            start = len(s.fake.calls)
            d = s.judge(5000)
            own, total = _count_calls(s.fake, start)
            self.assertEqual(d.outcome, "merge", d)
            self.assertLessEqual(own, OPEN_COUNT_BOUND)
            self.assertEqual(own, 1 + 1 + 20)       # one open page, one recent page, 20 lookups
            self.assertLessEqual(total, 80, total)  # the whole judgment (see the report for the breakdown)
        finally:
            s.close()

    def test_31_recently_closed_hold_that_contributor_only(self):
        s = Scenario(policy=limited())
        try:
            for k in range(collect.RECENT_CLOSED_MAX + 1):
                s.fake.add_issue(100 + k, author="example-other", state="closed")
            s.pr(5000, {ALPHA: s.edited(ALPHA, set_notes("x"))}, author="example-other")
            _victim(s)
            d = s.judge(5000)
            self.assertEqual((d.outcome, d.kind, d.codes()), ("hold", "retry", ["open-count-incomplete"]))
            self.assertEqual((s.judge(20).outcome, s.judge(20).codes()), ("merge", []))
        finally:
            s.close()

    def test_long_history_is_not_held(self):
        s = Scenario()
        try:
            for k in range(200):
                s.fake.add_issue(100 + k, author="example-user", state="closed", closed_at="2025-06-01T00:00:00Z")
            _victim(s)
            d = s.judge(20)
            self.assertEqual((d.outcome, d.codes()), ("merge", []))
        finally:
            s.close()

    def test_bot_pull_request_of_an_issue_closed_long_ago_is_not_counted(self):
        # what the bound gives up: the first-pass property holds for recently closed Issues
        # (OpenSubmissionTest), not for an Issue closed more than RECENT_CLOSED_DAYS days ago
        s = Scenario()
        try:
            OpenSubmissionTest._setup(None, s)
            s.fake.issues[10]["closed_at"] = "2026-11-01T00:00:00Z"
            self.assertEqual(s.judge(20).outcome, "merge")
        finally:
            s.close()

    def test_one_count_per_author_in_a_sweep(self):
        s = Scenario(policy=limited())
        try:
            for n in (41, 42):
                s.pr(n, {ALPHA: s.edited(ALPHA, set_notes("n%d" % n))}, labels=("hold-temporary",))
            start = len(s.fake.calls)
            res = automation.sweep(s.ctx())
            self.assertEqual(sorted(res), [41, 42])
            self.assertEqual(res[42].codes(), ["author-open-limit"])
            searches = [c[1] for c in s.fake.calls[start:]
                        if c[1].startswith("GET /search/issues") and "author:example-user" in c[1]]
            self.assertEqual(len(searches), 2, searches)            # one open search + one recent search
        finally:
            s.close()


class TitleOnlyCommitTest(unittest.TestCase):
    """A commit that only carries the automation's title is skipped without a finding; a real API failure
    is still api-error."""

    def _judge_with(self, setup):
        s = Scenario()
        try:
            setup(s)
            s.pr(30, {ALPHA: s.edited(ALPHA, set_notes("ok"))})
            return s.judge(30)
        finally:
            s.close()

    def test_missing_pull_request(self):
        d = self._judge_with(lambda s: s.fake.add_day_commit("Compat data: submission #999"))
        self.assertEqual((d.outcome, d.codes()), ("merge", []))

    def test_existing_unmerged_pull_request(self):
        def setup(s):
            s.pr(31, {ALPHA: s.edited(ALPHA, set_notes("open"))}, author="example-other")
            s.fake.add_day_commit("Compat data: submission #31")
        d = self._judge_with(setup)
        self.assertEqual((d.outcome, d.codes()), ("merge", []))

    def test_pull_request_merged_by_a_person(self):
        d = self._judge_with(lambda s: s.fake.add_day_commit("Compat data: submission #32", merged_pull=32,
                                                             merged_by="example-owner"))
        self.assertEqual((d.outcome, d.codes()), ("merge", []))

    def test_real_api_failure_is_still_a_retry(self):
        def setup(s):
            s.fake.add_day_commit("Compat data: submission #999")
            s.fake.fail.add("/repos/OWNER/REPO/pulls/999")
        d = self._judge_with(setup)
        self.assertEqual((d.outcome, d.kind, d.codes()), ("hold", "retry", ["api-error"]))


class WholeLineTrailerTest(unittest.TestCase):
    """An indented trailer in the automation's own merge commit does not parse (whole-line match)."""

    def test_indented_trailer_in_the_merge_commit(self):
        s = Scenario()
        try:
            indented = genuine(9, "example-other").replace("Compat-Product:", "  Compat-Product:")
            self.assertNotEqual(indented, genuine(9, "example-other"))
            s.fake.add_day_commit(indented, merged_pull=9)        # IS the merge commit of #9 (merged by the bot)
            with self.assertRaises(collect.CollectError) as cm:
                collect.day_counts(GitHub(s.fake, "OWNER/REPO"), "main", NOW, BOT)
            self.assertEqual(cm.exception.reason, "day-count-incomplete")
        finally:
            s.close()


class FutureJudgedTimeTest(unittest.TestCase):
    """A last-judged time in the future counts as now (it does not push the submission behind the others)."""

    def test_future_time_is_now(self):
        s = Scenario()
        try:
            s.pr(1, {ALPHA: s.edited(ALPHA, set_notes("one"))}, author="example-user", labels=("hold-retry",))
            s.fake.comments[1] = [bot_comment(9001, "2099-01-01T00:00:00Z")]
            for n in range(2, 22):                                # 20 others judged "now"
                s.pr(n, {ALPHA: s.edited(ALPHA, set_notes("n%d" % n))}, author="example-other",
                     labels=("hold-temporary",))
                s.fake.comments[n] = [bot_comment(9000 + n + 10, automation.iso(NOW))]
            res = automation.sweep(s.ctx())
            self.assertIn(1, res)
        finally:
            s.close()


class BothRenamesFailTest(unittest.TestCase):
    """When the final rename and the renaming back both fail, the finding names the directory with the
    previous output and the command that restores it."""

    def test_finding_names_the_directory_and_the_command(self):
        tree = helpers.materialize("valid")
        tmp = os.path.dirname(tree)
        out, out2 = os.path.join(tmp, "out"), os.path.join(tmp, "out2")
        both_fail = (lambda src, dst: (_ for _ in ()).throw(OSError("x"))
                     if ".v1-new-" in src or ".v1-old-" in src else os.rename(src, dst))
        try:
            build_mod.build(tree, tree, out, COMMIT, TIME)
            build_mod.build(tree, tree, out2, COMMIT, TIME)
            before = BuildWriteTest.content(out)
            with mock.patch.object(build_mod, "_rename", both_fail):
                with self.assertRaises(build_mod.BuildError) as cm:
                    build_mod.build(tree, tree, out, COMMIT, TIME)
                code, text, _ = run_main(["build", "--tree", tree, "--reviewed-tree", tree, "--out", out2])
            f = cm.exception.findings[0]
            self.assertEqual((f.code, f.file), ("build-restore-failed", ".v1-old-%d" % os.getpid()))
            old = os.path.join(out, f.file)
            self.assertIn(old, f.hint)
            self.assertIn(os.path.join(out, "v1"), f.hint)
            self.assertFalse(os.path.lexists(os.path.join(out, "v1")))
            self.assertEqual(sorted(os.listdir(out)), [f.file])         # no .v1-new-* left
            self.assertEqual(code, 1)
            self.assertTrue(text.startswith("build-restore-failed\t.v1-old-"), text)
            os.rename(old, os.path.join(out, "v1"))               # what the hint command does
            self.assertEqual(BuildWriteTest.content(out), before)
            self.assertEqual(sorted(os.listdir(out)), ["v1"])
        finally:
            helpers.cleanup(tree)


if __name__ == "__main__":
    unittest.main()
