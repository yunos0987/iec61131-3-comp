"""Answers of GitHub's merge request in the sweep and in judge-pr --merge (docs/operations.md chapter 1).

- 405, 409, 422 (the pull request cannot be merged now): that pull request gets hold-retry with a merge-refused-*
  code and a comment that says nothing was merged or lost; the sweep goes on with the next queued pull request and
  the run publishes.
- 403, 500 (any other failure): the run stops with api-error as before, but publishes what it merged before the
  failure; the pull request keeps merge-queued and the next run judges it again.
- A merge whose answer was lost: the run stops with api-error and publishes; the next run finds the pull request
  closed, merged and still labelled merge-queued, removes the label and writes the merged comment (nothing is
  merged twice).

The fake scripts the answer of the merge request per pull request (FakeGitHub.merge_answers). The three queued pull
requests change three different files and are not pushed again: after a merge, the next one is judged against the
new default branch tip as it is (its test merge commit is not rebuilt, as on GitHub; the judgment does not use it).
Before 2026-11-21 these tests had every merge rebuild the other pull requests, because the judgment then read the
test merge commit and held a stale one with base-moved.
"""

import io
import json
import unittest
from unittest import mock

from tests.p2util import Scenario
from tools.compat import automation
from tools.compat.gh import ApiError, GitHub

ALPHA = "support/demo-alpha/alpha.json"
BETA_ALPHA = "support/demo-beta/alpha.json"
ALPHA_BETA = "support/demo-alpha/beta.json"
BOT = "github-actions[bot]"


def notes(text, key="alpha.lit.one"):
    def f(doc):
        doc["statements"][key]["notes"] = text
    return f


class Queue:
    """Three queued pull requests of three contributors: #29, #30, #31 (in this order in the sweep), each changing
    another file, all opened on the same default branch tip."""

    SPEC = {29: (ALPHA, "twenty-nine", "example-user", "alpha.lit.one"),
            30: (BETA_ALPHA, "thirty", "example-other", "alpha.lit.one"),
            31: (ALPHA_BETA, "thirty-one", "example-third", "beta.obj.make")}

    def __init__(self, numbers=(29, 30, 31)):
        self.s = Scenario()
        self.numbers = numbers
        self.s.fake.add_user("example-third")
        for n in numbers:
            self.add(n, ("merge-queued",))

    def add(self, n, labels):
        path, text, author, key = self.SPEC[n]
        comments = self.s.fake.comments.get(n)
        self.s.pr(n, {path: self.s.edited(path, notes(text, key))}, author=author, labels=labels)
        if comments is not None:
            self.s.fake.comments[n] = comments

    def published_source(self):
        dist = self.s.fake.refs.get("dist")
        if dist is None:
            return None
        return json.loads(self.s.fake.tree_files(dist)["v1/manifest.json"])["source_commit"]

    def run(self):
        """compat.py sweep (sweep, then publish): the ApiError that ends the run, or None."""
        try:
            automation.sweep_command(self.s.ctx())
        except ApiError as e:
            return e
        return None

    def merge_calls(self, n):
        return [c for c in self.s.fake.calls if c[0] == "PUT" and c[1].endswith("/pulls/%d/merge" % n)]

    def calls_for(self, n):
        return [c for c in self.s.fake.calls if "/pulls/%d" % n in c[1] or "/issues/%d/" % n in c[1]]


class RefusedMergeTest(unittest.TestCase):
    """405, 409, 422: hold-retry for that pull request; the sweep goes on; the run publishes."""

    def _refused(self, status, reason):
        q = Queue((30, 31))
        try:
            q.s.fake.merge_answers[30] = [(status, False)]
            self.assertIsNone(q.run())
            self.assertEqual(q.s.fake.merged, [31])                       # the next queued one is merged
            self.assertEqual(q.s.labels(30), ["hold-retry"])
            body = q.s.comment(30)
            self.assertIn("Result: on hold after a temporary failure.", body)
            self.assertIn("- `%s`: " % reason, body)
            self.assertIn(automation.MERGE_REFUSED_NOTE.strip(), body)
            self.assertEqual(q.s.fake.pulls[30]["state"], "open")
            self.assertEqual(q.published_source(), q.s.fake.refs["main"])  # the publish of the run ran
            self.assertIn('"event": "merge-refused"', q.s.out.getvalue())
            # next run: #30 is held, judged again (merge) and re-labelled merge-queued; the run after merges it
            self.assertIsNone(q.run())
            self.assertEqual(q.s.labels(30), ["merge-queued"])
            self.assertIsNone(q.run())
            self.assertEqual(q.s.fake.merged, [31, 30])
            self.assertEqual(len(q.merge_calls(30)), 2)                   # refused once, merged once
            self.assertEqual(q.s.labels(30), [])
            self.assertEqual(q.published_source(), q.s.fake.refs["main"])
        finally:
            q.s.close()

    def test_405_not_mergeable(self):
        self._refused(405, "merge-refused-not-mergeable")

    def test_409_head_moved(self):
        self._refused(409, "merge-refused-head-moved")

    def test_422_invalid(self):
        self._refused(422, "merge-refused-invalid")

    def test_first_of_two_refused_second_merged_in_the_same_run(self):
        q = Queue((30, 31))
        try:
            q.s.fake.merge_answers[30] = [(409, False)]
            q.run()
            self.assertEqual((q.s.fake.merged, q.s.labels(30), q.s.labels(31)), ([31], ["hold-retry"], []))
            self.assertIn("Result: merged.", q.s.comment(31))
        finally:
            q.s.close()

    def test_judge_pr_merge_follows_the_same_rule(self):
        s = Scenario()
        try:
            s.pr(40, {ALPHA: s.edited(ALPHA, notes("forty"))})
            s.fake.merge_answers[40] = [(409, False)]
            d = s.judge(40, merge=True)
            self.assertEqual((d.outcome, d.kind, d.codes()), ("hold", "retry", ["merge-refused-head-moved"]))
            self.assertEqual((s.fake.merged, s.labels(40)), ([], ["hold-retry"]))
            self.assertIn(automation.MERGE_REFUSED_NOTE.strip(), s.comment(40))
        finally:
            s.close()


class FailedMergeTest(unittest.TestCase):
    """403 and 500: the run stops with api-error, but what it merged before is published by this run."""

    def _failed(self, status):
        q = Queue()
        try:
            q.s.fake.merge_answers[30] = [(status, False)]
            err = q.run()
            self.assertIsInstance(err, ApiError)
            self.assertEqual(err.status, status)
            self.assertEqual(q.s.fake.merged, [29])
            self.assertEqual(q.s.labels(30), ["merge-queued"])           # unchanged, judged again next run
            self.assertIsNone(q.s.comment(30))                           # no comment was written for #30
            self.assertEqual(q.calls_for(31), [])                        # #31 was not reached in this run
            self.assertEqual(q.s.labels(31), ["merge-queued"])
            self.assertEqual(q.published_source(), q.s.fake.refs["main"])  # #29 is published by this run
            self.assertIn('"event": "sweep-stopped"', q.s.out.getvalue())
            # next run: both remaining ones merge, nothing twice
            self.assertIsNone(q.run())
            self.assertEqual(q.s.fake.merged, [29, 30, 31])
            self.assertEqual([len(q.merge_calls(n)) for n in (29, 30, 31)], [1, 2, 1])
            self.assertEqual(q.published_source(), q.s.fake.refs["main"])
        finally:
            q.s.close()

    def test_403(self):
        self._failed(403)

    def test_500(self):
        self._failed(500)

    def test_judge_pr_merge_other_failure_is_api_error(self):
        s = Scenario()
        try:
            s.pr(40, {ALPHA: s.edited(ALPHA, notes("forty"))}, labels=("merge-queued",))
            s.fake.merge_answers[40] = [(403, False)]
            with self.assertRaises(ApiError) as cm:
                s.judge(40, merge=True)
            self.assertEqual(cm.exception.status, 403)
            self.assertEqual((s.fake.merged, s.labels(40)), ([], ["merge-queued"]))
        finally:
            s.close()

    def test_exit_status_of_the_command(self):
        q = Queue()
        try:
            q.s.fake.merge_answers[30] = [(403, False)]
            out = io.StringIO()
            gh = GitHub(q.s.fake, "OWNER/REPO", execute=True, out=out)
            with mock.patch.object(automation, "make_github", return_value=(gh, q.s.now)):
                status = automation.main(["sweep", "--checkout", q.s.checkout, "--scratch", q.s.scratch], out=out)
            self.assertEqual(status, 1)
            self.assertEqual(out.getvalue().splitlines()[-1].split("\t")[0], "api-error")
            self.assertEqual(q.published_source(), q.s.fake.refs["main"])
        finally:
            q.s.close()


class LostAnswerTest(unittest.TestCase):
    """The merge happened on GitHub but its answer was lost (network failure or 502)."""

    def _lost(self, status):
        q = Queue()
        try:
            q.s.fake.merge_answers[30] = [(status, True)]
            err = q.run()
            self.assertIsInstance(err, ApiError)
            self.assertEqual(q.s.fake.merged, [29, 30])
            self.assertEqual(q.s.fake.pulls[30]["state"], "closed")
            self.assertEqual(q.s.labels(30), ["merge-queued"])           # the run stopped before the labels
            self.assertEqual(q.calls_for(31), [])
            self.assertEqual(q.published_source(), q.s.fake.refs["main"])  # #30 is published by this run
            # next run: phase 0 finishes #30 (label, comment); #31 merges; #30 is not merged again
            self.assertIsNone(q.run())
            self.assertEqual(q.s.fake.merged, [29, 30, 31])
            self.assertEqual(len(q.merge_calls(30)), 1)
            self.assertEqual(q.s.labels(30), [])
            body = q.s.comment(30)
            self.assertIn("Result: merged.", body)
            self.assertIn("A later run found the pull request merged (the answer to the merge request did not "
                          "arrive, or it was merged by hand).", body)
            self.assertIn("Submission #30.", body)
            # the run after: nothing is left to finish, nothing is written for #30
            writes_30 = [c for c in q.s.fake.mutating() if "/30" in c[1]]
            self.assertIsNone(q.run())
            self.assertEqual([c for c in q.s.fake.mutating() if "/30" in c[1]], writes_30)
            self.assertEqual(q.s.fake.merged, [29, 30, 31])
        finally:
            q.s.close()

    def test_network_failure_after_the_merge(self):
        self._lost(None)

    def test_502_after_the_merge(self):
        self._lost(502)

    def test_issue_route_issue_is_answered_and_closed(self):
        s = Scenario()
        try:
            s.fake.add_issue(71, author="example-user")
            s.fake.add_user("example-user")
            s.pr(72, {ALPHA: s.edited(ALPHA, notes("seventy-two"))}, author=BOT, user_type="Bot",
                 head_ref="compat/issue-71", head_repo="OWNER/REPO", labels=("merge-queued",))
            s.fake.merge_answers[72] = [(None, True)]
            with self.assertRaises(ApiError):
                automation.sweep_command(s.ctx())
            self.assertEqual((s.fake.merged, s.fake.issues[71]["state"]), ([72], "open"))
            automation.sweep_command(s.ctx())
            self.assertEqual(s.fake.merged, [72])
            self.assertEqual(s.labels(72), [])
            self.assertEqual(s.fake.issues[71]["state"], "closed")
            # the Issue route names the submission by its Issue number, the pull request after it
            self.assertIn("Submission #71 (pull request #72).", s.comment(71))
            self.assertIn("A later run found the pull request merged", s.comment(71))
        finally:
            s.close()

    def test_closed_unmerged_pull_request_only_loses_the_label(self):
        s = Scenario()
        try:
            s.pr(50, {ALPHA: s.edited(ALPHA, notes("fifty"))}, labels=("merge-queued",))
            s.fake.pulls[50]["state"] = "closed"                        # closed by its author, not merged
            s.fake.issues[50]["state"] = "closed"
            automation.sweep(s.ctx())
            self.assertEqual((s.fake.merged, s.labels(50), s.comment(50)), ([], [], None))
            writes = [c for c in s.fake.mutating() if "/50" in c[1]]
            self.assertEqual([c[0] for c in writes], ["PUT"])            # the label only
        finally:
            s.close()

    def test_oldest_first_cannot_be_starved(self):
        # one account closes 6 new queued pull requests of its own before every run; an older merged one whose
        # answer was lost is finished in the first run
        s = Scenario()
        try:
            s.pr(50, {ALPHA: s.edited(ALPHA, notes("fifty"))}, labels=("merge-queued",))
            s.fake.pulls[50].update(state="closed", merged=True)
            s.fake.issues[50]["state"] = "closed"
            for run in range(4):
                for k in range(6):
                    n = 100 + 10 * run + k
                    s.pr(n, {ALPHA: s.edited(ALPHA, notes("s%d" % n))}, author="example-other",
                         labels=("merge-queued",))
                    s.fake.pulls[n]["state"] = "closed"
                    s.fake.issues[n]["state"] = "closed"
                automation.sweep(s.ctx())
                if run == 0:
                    self.assertEqual(s.labels(50), [])
                    self.assertIn("A later run found the pull request merged", s.comment(50))
            # each run takes the oldest 5: all 24 of the steady supply are finished within the 4 runs but 4
            left = [n for n in s.fake.pulls if n >= 100 and s.labels(n)]
            self.assertEqual(len(left), 4 * 6 - (4 * automation.CLOSED_QUEUED_MAX - 1))
        finally:
            s.close()

    def test_closed_issue_with_the_label_loses_it(self):
        s = Scenario()
        try:
            s.fake.add_issue(55, labels=("merge-queued", "submission"), state="closed")
            out = automation.finish_closed_queued(s.ctx())
            self.assertEqual(out, {55: "issue"})
            self.assertEqual(s.labels(55), ["submission"])
            self.assertEqual(automation.finish_closed_queued(s.ctx()), {})
        finally:
            s.close()

    def test_one_list_call_and_a_bounded_number_finished_per_run(self):
        s = Scenario()
        try:
            for n in range(60, 60 + automation.CLOSED_QUEUED_MAX + 3):
                s.pr(n, {ALPHA: s.edited(ALPHA, notes("n%d" % n))}, labels=("merge-queued",))
                s.fake.pulls[n]["state"] = "closed"
                s.fake.issues[n]["state"] = "closed"
            start = len(s.fake.calls)
            out = automation.finish_closed_queued(s.ctx())
            lists = [c for c in s.fake.calls[start:] if c[1].startswith("GET /repos/OWNER/REPO/issues?")]
            self.assertEqual(len(lists), 1)
            self.assertEqual(len(out), automation.CLOSED_QUEUED_MAX)
            out2 = automation.finish_closed_queued(s.ctx())
            self.assertEqual(len(out2), 3)
            self.assertEqual(automation.finish_closed_queued(s.ctx()), {})
        finally:
            s.close()


if __name__ == "__main__":
    unittest.main()
