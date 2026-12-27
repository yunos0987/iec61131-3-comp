"""Behaviour that checks on GitHub showed to be missing or wrong:

- a failing run named only "api-error": the log now names the failing request (status, method, path);
- a draft pull request was judged merge, queued, and refused by GitHub's merge (405) every hour: it is now held
  with pull-draft (mark it as ready for review) once its files pass rule 1;
- bot comments: the count of changed statements after a refused merge, the submission number on an Issue of the
  Issue route, and "Push a corrected version" on a rejected form Issue (now: the Issue was closed, submit the form
  again as a new Issue).
"""

import inspect
import io
import json
import unittest
from unittest import mock

from tests.p2util import Scenario
from tools.compat import automation, errors
from tools.compat import judge as J
from tools.compat.gh import GitHub

ALPHA = "support/demo-alpha/alpha.json"
BOT = "github-actions[bot]"
R = "/repos/OWNER/REPO"


def notes(text):
    def f(doc):
        doc["statements"]["alpha.lit.one"]["notes"] = text
    return f


def run_main(s, argv):
    out = io.StringIO()
    gh = GitHub(s.fake, "OWNER/REPO", execute=True, out=out)
    with mock.patch.object(automation, "make_github", return_value=(gh, s.now)):
        status = automation.main(argv + ["--checkout", s.checkout, "--scratch", s.scratch], out=out)
    return status, out.getvalue().splitlines()


# ---------------------------------------------------------------------------
class ApiErrorLineTest(unittest.TestCase):
    """The run's last line stays the code api-error; the line before it names the failing request."""

    def setUp(self):
        self.s = Scenario()

    def tearDown(self):
        self.s.close()

    def test_status_method_and_path_of_an_answer(self):
        self.s.fake.fail.add("GET %s/git/ref/heads/main" % R)          # the fake's failure switch: answer 500
        status, lines = run_main(self.s, ["publish"])
        self.assertEqual(status, 1)
        self.assertEqual(lines[-1].split("\t")[0], "api-error")
        # with the answer's message (the fake answers {"message": "Server Error"}; tests/test_d15_... for headers)
        self.assertEqual(json.loads(lines[-2]), {"event": "api-error", "status": 500, "method": "GET",
                                                 "path": R + "/git/ref/heads/main", "github_message": "Server Error"})

    def test_failure_before_an_answer(self):
        """A transport failure (here: no answer at all) gets the request too, and says what happened."""
        self.s.pr(40, {ALPHA: self.s.edited(ALPHA, notes("forty"))})
        self.s.fake.merge_answers[40] = [(None, False)]
        status, lines = run_main(self.s, ["judge-pr", "--number", "40", "--merge"])
        self.assertEqual(status, 1)
        self.assertEqual(lines[-1].split("\t")[0], "api-error")
        self.assertEqual(json.loads(lines[-2]), {"event": "api-error", "status": 0, "method": "PUT",
                                                 "path": R + "/pulls/40/merge", "detail": "unreachable"})

    def test_no_query_values_and_no_body(self):
        # a failing search: the line has the path only (the query carries the contributor's login)
        self.s.pr(41, {ALPHA: self.s.edited(ALPHA, notes("forty-one"))})
        self.s.fake.fail.add("/search/issues")
        with mock.patch.object(automation, "judge_pr", side_effect=lambda ctx, n, **kw: ctx.gh.search_issues("q")):
            status, lines = run_main(self.s, ["judge-pr", "--number", "41"])
        self.assertEqual(status, 1)
        rec = json.loads(lines[-2])
        self.assertEqual(rec, {"event": "api-error", "status": 500, "method": "GET", "path": "/search/issues",
                               "github_message": "Server Error"})
        self.assertNotIn("q=", lines[-2])


# ---------------------------------------------------------------------------
class DraftTest(unittest.TestCase):
    def setUp(self):
        self.s = Scenario()

    def tearDown(self):
        self.s.close()

    def draft(self, n, changes, **kw):
        self.s.pr(n, changes, **kw)
        self.s.fake.pulls[n]["draft"] = True

    def merge_calls(self):
        return [c for c in self.s.fake.calls if c[0] == "PUT" and c[1].endswith("/merge")]

    def test_draft_is_held_with_a_comment_that_says_what_to_do(self):
        self.draft(50, {ALPHA: self.s.edited(ALPHA, notes("fifty"))})
        d = self.s.judge(50, merge=True)
        self.assertEqual((d.outcome, d.kind, d.codes()), ("hold", "temporary", ["pull-draft"]))
        self.assertEqual(self.s.labels(50), ["hold-temporary"])
        self.assertEqual(self.merge_calls(), [])
        body = self.s.comment(50)
        self.assertIn("- `pull-draft`: ", body)
        self.assertIn("mark it as ready for review", body)
        # held before the trees are materialized: no blob is read (the tree listings of the default branch tip,
        # the head and the merge base are read before rule 1, which needs the paths of the judged tree)
        self.assertFalse([c for c in self.s.fake.calls if "/git/blobs/" in c[1]])
        self.assertTrue([c for c in self.s.fake.calls if c[1].startswith("GET %s/git/commits/%s" %
                                                                        (R, self.s.fake.refs["main"]))])
        # no dispatch of the sweep (not queued)
        self.assertFalse([c for c in self.s.fake.calls if "/dispatches" in c[1]])

    def test_queued_draft_is_held_not_merged(self):
        # a pull request converted to a draft after it was queued: the sweep holds it, no merge call (no 405)
        self.draft(51, {ALPHA: self.s.edited(ALPHA, notes("fifty-one"))}, labels=("merge-queued",))
        res = automation.sweep(self.s.ctx())
        self.assertEqual(res[51].codes(), ["pull-draft"])
        self.assertEqual((self.merge_calls(), self.s.labels(51)), ([], ["hold-temporary"]))

    def test_ready_is_judged_normally_at_the_next_sweep(self):
        self.draft(52, {ALPHA: self.s.edited(ALPHA, notes("fifty-two"))})
        self.s.judge(52)
        self.assertEqual(self.s.labels(52), ["hold-temporary"])
        res = automation.sweep(self.s.ctx())                  # still a draft: held again, judged like any hold
        self.assertEqual(res[52].codes(), ["pull-draft"])
        self.s.fake.pulls[52]["draft"] = False                # marked as ready for review
        res = automation.sweep(self.s.ctx())
        self.assertEqual((res[52].outcome, self.s.labels(52)), ("merge", ["merge-queued"]))
        automation.sweep(self.s.ctx())
        self.assertEqual(self.s.fake.merged, [52])

    def test_draft_breaking_rule_1_is_rejected(self):
        self.draft(53, {"scripts/run.sh": b"echo hi\n"})
        d = self.s.judge(53)
        self.assertEqual((d.outcome, d.row, d.codes()), ("reject", 1, ["path-not-allowed"]))
        # another account (one open submission per account): a renamed file (its old path is on the default branch)
        self.s.fake.add_user("example-other")
        files = self.s.fake.tree_files(self.s.fake.refs["main"])
        files["support/demo-alpha/old.json"] = files[ALPHA]
        self.s.fake.set_main(files)
        self.draft(54, {ALPHA: self.s.edited(ALPHA, notes("x"))}, statuses={ALPHA: "renamed"},
                   previous={ALPHA: "support/demo-alpha/old.json"}, author="example-other")
        d = self.s.judge(54)
        self.assertEqual((d.outcome, d.row), ("reject", 1))
        self.assertIn("file-status", d.codes())

    def test_denylisted_draft_is_rejected(self):
        self.s.policy["denylist"]["logins"] = ["example-bad"]
        self.s.fake.add_user("example-bad")
        self.draft(55, {ALPHA: self.s.edited(ALPHA, notes("x"))}, author="example-bad")
        d = self.s.judge(55)
        self.assertEqual((d.outcome, d.codes()), ("reject", ["author-denylisted"]))

    def test_draft_on_a_protected_path_waits_for_the_owner(self):
        self.draft(56, {"tools/compat/evil.py": b"print(1)\n"})
        d = self.s.judge(56)
        self.assertEqual((d.outcome, d.kind, d.row, d.codes()), ("hold", "owner-review", 4, ["path-owner-review"]))

    def test_issue_route_never_makes_a_draft(self):
        # the intake's create_pull sends title, head, base and body only; GitHub's default is not a draft
        self.assertNotIn("draft", inspect.signature(GitHub.create_pull).parameters)
        GitHub(self.s.fake, "OWNER/REPO", execute=True).create_pull("t", "compat/issue-9", "main", "b")
        body = [b for m, k, b in self.s.fake.calls if k == "POST %s/pulls" % R][0]
        self.assertEqual(sorted(body), ["base", "body", "head", "title"])

    def test_code_is_registered(self):
        self.assertIn("pull-draft", errors.REASONS)
        self.assertIn("ready for review", errors.REASONS["pull-draft"])
        self.assertEqual(J.C["pull-draft"], "pull-draft")


# ---------------------------------------------------------------------------
class CommentWordingTest(unittest.TestCase):
    def setUp(self):
        self.s = Scenario()

    def tearDown(self):
        self.s.close()

    def bot_pr(self, issue, pull, changes, labels=("hold-retry",)):
        self.s.fake.add_user("example-user")
        self.s.fake.add_issue(issue, author="example-user")
        self.s.pr(pull, changes, author=BOT, user_type="Bot", head_ref="compat/issue-%d" % issue,
                  head_repo="OWNER/REPO", labels=labels)

    def test_refused_merge_shows_the_judged_statement_count(self):
        self.s.pr(60, {ALPHA: self.s.edited(ALPHA, notes("sixty"))})
        self.s.fake.merge_answers[60] = [(405, False)]
        d = self.s.judge(60, merge=True)
        self.assertEqual(d.codes(), ["merge-refused-not-mergeable"])
        self.assertIn("Changed statements: 1. Unfavourable changes: 0.", self.s.comment(60))

    def test_issue_route_comment_names_the_issue(self):
        self.bot_pr(70, 71, {ALPHA: self.s.edited(ALPHA, notes("seventy"))})
        self.s.judge(71)
        for n in (70, 71):
            self.assertIn("Submission #70 (pull request #71).", self.s.comment(n))

    def test_rejected_form_issue_says_close_then_new_issue(self):
        self.s.fake.add_issue(80, author="example-user", body="")
        automation.issue_to_pr(self.s.ctx(), {"action": "opened", "issue": self.s.fake.issues[80]})
        body = self.s.comment(80)
        self.assertIn("Result: rejected.", body)
        self.assertNotIn("Push", body)
        # the automation closes the Issue itself (D16): the comment says so and no longer asks the contributor to
        closed = body.index("This Issue was closed.")
        again = body.index("then submit the form again as a new Issue")
        self.assertLess(closed, again)
        self.assertNotIn("first close", body)

    def test_rejected_bot_pull_request_says_close_the_issue_then_new_issue(self):
        self.bot_pr(90, 91, {"scripts/run.sh": b"echo hi\n"})
        d = self.s.judge(91)
        self.assertEqual(d.outcome, "reject")
        for n in (90, 91):
            body = self.s.comment(n)
            self.assertNotIn("Push", body)
            self.assertNotIn("first close", body)
            self.assertLess(body.index("Issue #90 and pull request #91 were closed."),
                            body.index("then submit the form again as a new Issue"))

    def test_pull_request_route_keeps_push(self):
        self.s.pr(95, {"scripts/run.sh": b"echo hi\n"})
        self.s.judge(95)
        self.assertIn("Result: rejected. Push a corrected version (or open a new Issue) to be judged again.",
                      self.s.comment(95))
        self.assertIn("Submission #95.", self.s.comment(95))
        self.assertNotIn("example-user", self.s.comment(95))                 # no login (D39)


if __name__ == "__main__":
    unittest.main()
