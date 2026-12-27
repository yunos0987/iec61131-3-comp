"""Limits of the automation (docs/operations.md chapter 1):

- a submission over the per-author open limit (author-open-limit) is closed with a comment when the account's
  older submission is confirmed pending by reading it directly; otherwise it is held as before;
- one sweep run processes at most automation.QUEUED_MAX merge-queued pull requests, lowest number first, and
  each takes two of the automation.SWEEP_MAX positions;
- a failing clean-up of a closed merge-queued pull request is logged, the run goes on to the judgments and the
  publish, and the command exits non-zero.

The open limit applies to accounts other than a person's (policy/automerge.json limits.unlimited_account_types):
the scenarios here list no unlimited type (p2util.limited), so that the fake's accounts have the limit.
"""

import collections
import io
import json
import os
import re
import unittest
from unittest import mock

from tests import helpers
from tests.p2util import Scenario, limited
from tools.compat import automation, collect
from tools.compat.collect import CollectError
from tools.compat.gh import GitHub

ALPHA = "support/demo-alpha/alpha.json"
BOT = "github-actions[bot]"
NULL = {"mergeable": None}
YOUNG = "2026-11-09T00:00:00Z"          # an account younger than min_account_age_days at the scenario clock
                                        # (held for it only when not a person's account)
HEAD = "Result: closed without merging, because this account already has an open submission."


def notes(text):
    def f(doc):
        doc["statements"]["alpha.lit.one"]["notes"] = text
    return f


def events(s):
    return [json.loads(line) for line in s.out.getvalue().splitlines() if line.startswith("{")]


def writes_to(fake, number):
    return [(m, k.split("?", 1)[0], b) for m, k, b in fake.mutating()
            if re.search(r"/(pulls|issues)/%d(/|$)" % number, k.split("?", 1)[0])]


def bot_pr(s, issue, pull, author="example-user", labels=("hold-retry",), issue_labels=("submission",)):
    """Form Issue `issue` of `author` and the automation's pull request `pull` from its branch."""
    if author not in getattr(s.fake, "users", {}):
        s.fake.add_user(author)
    s.fake.add_issue(issue, author=author, labels=issue_labels)
    s.pr(pull, {ALPHA: s.edited(ALPHA, notes("from issue %d" % issue))}, author=BOT, user_type="Bot",
         head_ref="compat/issue-%d" % issue, head_repo="OWNER/REPO", labels=labels)


def doc_text():
    with open(os.path.join(helpers.REPO, "docs", "operations.md"), encoding="utf-8") as f:
        return f.read()


def documented(pattern):
    return int(re.search(pattern, doc_text()).group(1).replace(",", ""))


# ---------------------------------------------------------------------------
class OverLimitCloseTest(unittest.TestCase):
    def setUp(self):
        self.s = Scenario(policy=limited())
        self.fake = self.s.fake

    def tearDown(self):
        self.s.close()

    def person_pr(self, n, labels=(), **kw):
        self.s.pr(n, {ALPHA: self.s.edited(ALPHA, notes("n%d" % n))}, labels=labels, **kw)

    def test_person_pull_request_over_the_limit_is_closed(self):
        # [P1-1] fork route: the second submission of an account whose older one is open
        self.person_pr(10, labels=("hold-owner-review",))              # older, open, waits for the owner
        self.person_pr(11, labels=("hold-temporary",))
        res = automation.sweep(self.s.ctx())
        self.assertEqual(res[11].codes(), ["author-open-limit"])
        self.assertEqual((self.fake.pulls[11]["state"], self.fake.merged), ("closed", []))
        self.assertEqual(self.s.labels(11), [])
        self.assertEqual(len(self.fake.comments[11]), 1)
        body = self.s.comment(11)
        self.assertIn(HEAD, body)
        self.assertIn("Submission #11.", body)
        self.assertNotIn("example-user", body)                               # no login (D39)
        self.assertIn("Open submission of this account: #10.", body)
        self.assertIn("- `author-open-limit`: ", body)
        self.assertIn("You can submit again (a new pull request or a new Issue) when #10 is finished (merged or "
                      "closed), or after you close #10.", body)
        self.assertEqual([c[0] for c in writes_to(self.fake, 11)], ["POST", "PATCH", "PUT"])  # comment, close, labels
        self.assertEqual(writes_to(self.fake, 11)[1][2], {"state": "closed"})
        # the older one is untouched
        self.assertEqual(writes_to(self.fake, 10), [])
        self.assertEqual((self.fake.pulls[10]["state"], self.s.labels(10)), ("open", ["hold-owner-review"]))
        self.assertIn({"event": "closed-open-limit", "number": 11, "issue": None, "blocking": [10]}, events(self.s))

    def test_same_repository_branch_of_a_person_on_the_event_path(self):
        # [P1-1] a person's pull request from a branch of this repository, judged by judge-pr (judge.yml)
        self.person_pr(10)
        self.person_pr(11, head_repo="OWNER/REPO", head_ref="fix-11")
        self.assertEqual(self.s.judge(10).outcome, "merge")                 # the older one: merge-queued
        d = self.s.judge(11)
        self.assertEqual((d.kind, d.codes()), ("temporary", ["author-open-limit"]))
        self.assertEqual(self.fake.pulls[11]["state"], "closed")
        self.assertEqual(self.s.labels(11), [])
        self.assertEqual((self.fake.pulls[10]["state"], self.s.labels(10)), ("open", ["merge-queued"]))

    def test_issue_route(self):
        # [P1-2] the older submission is a form Issue with its pull request; the newer one too
        bot_pr(self.s, 20, 21, labels=("hold-owner-review",))
        bot_pr(self.s, 30, 31)
        res = automation.sweep(self.s.ctx())
        self.assertEqual(res[31].codes(), ["author-open-limit"])
        self.assertEqual((self.fake.pulls[31]["state"], self.fake.issues[30]["state"]), ("closed", "closed"))
        self.assertEqual(self.s.comment(31), self.s.comment(30))
        self.assertEqual((len(self.fake.comments[30]), len(self.fake.comments[31])), (1, 1))
        self.assertIn("Open submission of this account: #20.", self.s.comment(30))
        # the comment on Issue #30 names the submission by the Issue number (as the open-submission count does),
        # not only by the number of its pull request
        self.assertIn("Submission #30 (pull request #31).", self.s.comment(30))
        self.assertNotIn("Submission #31,", self.s.comment(30))
        self.assertEqual((self.s.labels(31), self.s.labels(30)), ([], ["submission"]))
        self.assertFalse([c for c in self.fake.mutating() if "/git/refs" in c[1]])        # the branch is kept
        self.assertEqual(writes_to(self.fake, 20) + writes_to(self.fake, 21), [])         # the older one untouched
        # GitHub records the automation as the closer: not a withdrawal; the next sweep does nothing with it
        self.fake.issues[30]["closed_by"] = {"login": BOT, "type": "Bot"}
        repo = self.s.policy["automerge"]["repository"]
        self.assertFalse(collect.withdrawn(self.fake.issues[30], "example-user", repo))
        before = len(self.fake.mutating())
        res2 = automation.sweep(self.s.ctx())
        self.assertEqual(res2, {})
        self.assertEqual(len(self.fake.mutating()), before)
        self.assertFalse([e for e in events(self.s) if e.get("event") == "withdrawn"])
        # the kept branch keeps intake from building a second pull request for the replayed Issue event
        self.fake.refs["compat/issue-30"] = self.fake.refs["main"]
        automation.issue_to_pr(self.s.ctx(), {"action": "opened", "issue": self.fake.issues[30]})
        self.assertIn('"issue-already-processed"', self.s.out.getvalue())
        # the first submission finishes (merged by hand); a third one is not blocked by the closed second one
        self.fake.pulls[21].update(state="closed", merged=True)
        self.fake.issues[21]["state"] = "closed"
        self.fake.issues[20]["state"] = "closed"
        bot_pr(self.s, 40, 41)
        res3 = automation.sweep(self.s.ctx())
        self.assertEqual((res3[41].outcome, res3[41].codes()), ("merge", []))
        self.assertEqual(self.fake.pulls[41]["state"], "open")

    def test_issue_route_order_issue_closed_before_the_pull_request(self):
        bot_pr(self.s, 20, 21, labels=("hold-owner-review",))
        bot_pr(self.s, 30, 31)
        automation.sweep(self.s.ctx())
        order = [k for _m, k, _b in self.fake.mutating() if k in ("PATCH /repos/OWNER/REPO/issues/30",
                                                                   "PATCH /repos/OWNER/REPO/pulls/31")]
        self.assertEqual(order, ["PATCH /repos/OWNER/REPO/issues/30", "PATCH /repos/OWNER/REPO/pulls/31"])

    def test_failed_pull_request_close_is_finished_by_the_next_sweep(self):
        # [P1-9] the Issue is closed, the pull request close fails: the run stops with the API error as before; the
        # pull request is still open and labelled, so the next sweep closes it (one comment each)
        bot_pr(self.s, 20, 21, labels=("hold-owner-review",))
        bot_pr(self.s, 30, 31)
        self.fake.fail.add("PATCH /repos/OWNER/REPO/pulls/31")
        with self.assertRaises(automation.ApiError) as cm:
            automation.sweep(self.s.ctx())
        self.assertEqual(cm.exception.status, 500)
        self.assertEqual((self.fake.issues[30]["state"], self.fake.pulls[31]["state"]), ("closed", "open"))
        self.assertEqual(self.s.labels(31), ["hold-retry"])
        self.fake.fail.discard("PATCH /repos/OWNER/REPO/pulls/31")
        res = automation.sweep(self.s.ctx())
        self.assertEqual(res[31].codes(), ["author-open-limit"])
        self.assertEqual((self.fake.issues[30]["state"], self.fake.pulls[31]["state"]), ("closed", "closed"))
        self.assertEqual(self.s.labels(31), [])
        self.assertEqual((len(self.fake.comments[30]), len(self.fake.comments[31])), (1, 1))
        self.assertIn(HEAD, self.s.comment(30))

    def test_failed_issue_close_closes_nothing_and_the_next_sweep_completes(self):
        # [P1-9] the Issue close fails: nothing is closed; the next sweep completes both
        bot_pr(self.s, 20, 21, labels=("hold-owner-review",))
        bot_pr(self.s, 30, 31)
        self.fake.fail.add("PATCH /repos/OWNER/REPO/issues/30")
        with self.assertRaises(automation.ApiError):
            automation.sweep(self.s.ctx())
        self.assertEqual((self.fake.issues[30]["state"], self.fake.pulls[31]["state"]), ("open", "open"))
        self.assertEqual(self.s.labels(31), ["hold-retry"])
        self.fake.fail.discard("PATCH /repos/OWNER/REPO/issues/30")
        automation.sweep(self.s.ctx())
        self.assertEqual((self.fake.issues[30]["state"], self.fake.pulls[31]["state"]), ("closed", "closed"))
        self.assertEqual((len(self.fake.comments[30]), len(self.fake.comments[31])), (1, 1))

    def stale_search(self, numbers):
        """A search that still lists these numbers (pull requests of the account, listed as GitHub lists a pull
        request: with "pull_request") as open submissions of the account."""
        real = GitHub.search_issues_checked

        def search(gh, q, max_pages=10):
            items, incomplete = real(gh, q, max_pages)
            if "is:open" in q:
                items = items + [{"number": n, "labels": [], "pull_request": {"url": "x"}} for n in numbers]
            return items, incomplete
        return mock.patch.object(GitHub, "search_issues_checked", search)

    def assert_held_as_before(self, number, d, kind="temporary", codes=("author-open-limit",)):
        self.assertEqual((d.outcome, d.kind, d.codes()), ("hold", kind, list(codes)))
        self.assertEqual(self.fake.pulls[number]["state"], "open")
        self.assertEqual(self.s.labels(number), ["hold-%s" % kind])
        self.assertNotIn(HEAD, self.s.comment(number))
        self.assertFalse([e for e in events(self.s) if e.get("event") == "closed-open-limit"])

    def test_stale_search_merged_or_closed_older_one_is_not_confirmed(self):
        # [P1-3 a] the search still lists #10 (merged) and #12 (closed without merging)
        self.person_pr(10)
        self.fake.pulls[10].update(state="closed", merged=True)
        self.fake.issues[10]["state"] = "closed"
        self.person_pr(12)
        self.fake.pulls[12]["state"] = "closed"
        self.fake.issues[12]["state"] = "closed"
        self.person_pr(13)
        with self.stale_search([10, 12]):
            d = self.s.judge(13)
        self.assert_held_as_before(13, d)

    def test_merged_issue_route_submission_with_its_issue_still_open_is_not_confirmed(self):
        # [P1-3 b] the older Issue-route submission was merged, its Issue is not closed yet (a lost answer)
        # the newer one is a form submission too: the open limit counts form submissions and a person's pull
        # requests separately
        bot_pr(self.s, 20, 21, labels=("merge-queued",))
        self.fake.pulls[21].update(state="closed", merged=True)
        self.fake.issues[21]["state"] = "closed"
        bot_pr(self.s, 30, 31, labels=())
        d = self.s.judge(31)
        self.assert_held_as_before(31, d)

    def test_failed_read_during_the_confirmation(self):
        # [P1-3 c] reading the older submission fails: nothing is closed, held and retried
        self.person_pr(10)
        self.person_pr(11)
        self.fake.fail.add("/repos/OWNER/REPO/issues/10")
        d = self.s.judge(11)
        self.assert_held_as_before(11, d, kind="retry", codes=("api-error",))
        self.assertIn({"event": "open-limit-not-confirmed", "number": 11, "status": 500}, events(self.s))
        self.assertEqual(self.fake.pulls[10]["state"], "open")

    def test_issue_route_key_read_failure(self):
        # [P1-3 c] the pull request list of the older Issue's branch cannot be read
        bot_pr(self.s, 20, 21, labels=("hold-owner-review",))
        bot_pr(self.s, 30, 31, labels=())          # a form submission too (the kinds are counted separately)
        self.fake.fail.add("/repos/OWNER/REPO/pulls")
        d = self.s.judge(31)
        self.assertEqual((d.kind, d.codes(), self.fake.pulls[31]["state"]), ("retry", ["api-error"], "open"))

    def test_run_with_a_failed_clean_up_closes_nothing(self):
        # [P1-4]
        self.person_pr(10, labels=("hold-owner-review",))
        self.person_pr(11, labels=("hold-temporary",))
        self.s.pr(50, {ALPHA: self.s.edited(ALPHA, notes("fifty"))}, author="example-other", labels=("merge-queued",))
        self.fake.pulls[50]["state"] = "closed"
        self.fake.issues[50]["state"] = "closed"
        self.fake.fail.add("/repos/OWNER/REPO/pulls/50")
        with self.assertRaises(CollectError) as cm:
            automation.sweep_command(self.s.ctx())
        self.assertEqual(cm.exception.reason, "sweep-cleanup-failed")
        self.assertEqual(self.fake.pulls[11]["state"], "open")
        self.assertEqual(self.s.labels(11), ["hold-temporary"])
        self.assertIn("Result: on hold for now.", self.s.comment(11))
        self.assertIn("- `author-open-limit`: ", self.s.comment(11))

    def test_switched_off_and_halted_close_nothing(self):
        # [P1-5] the rule-3 hold comes first, with the same single code as before (tests/test_automerge_switch.py)
        off = Scenario(policy={"automerge": lambda d: d.update(enabled=False)})
        try:
            for n in (10, 11):
                off.pr(n, {ALPHA: off.edited(ALPHA, notes("n%d" % n))}, labels=("hold-temporary",))
            d = off.judge(11)
            self.assertEqual((d.kind, d.codes()), ("halted", ["halted-switch"]))
            res = automation.sweep(off.ctx())
            self.assertEqual({n: r.codes() for n, r in res.items()}, {10: ["halted-switch"]})
            self.assertEqual([off.fake.pulls[n]["state"] for n in (10, 11)], ["open", "open"])
            self.assertEqual((off.labels(10), off.labels(11)), (["hold-halted"], ["hold-halted"]))
        finally:
            off.close()
        self.fake.add_issue(80, author=BOT, labels=("automerge-halted",))
        self.person_pr(10)
        self.person_pr(11)
        d = self.s.judge(11)
        self.assertEqual((d.kind, d.codes()), ("halted", ["halted-issue"]))
        self.assertEqual((self.fake.pulls[11]["state"], self.s.labels(11)), ("open", ["hold-halted"]))

    def test_twice_and_reopened(self):
        # [P1-6]
        self.person_pr(10, labels=("hold-owner-review",))
        self.person_pr(11)
        self.s.judge(11)
        self.assertEqual(self.fake.pulls[11]["state"], "closed")
        self.assertIsNone(self.s.judge(11))                     # judged again: not open, nothing written
        self.assertEqual(automation.sweep(self.s.ctx()), {})    # the sweep after the judgment: not listed
        self.assertEqual(automation.sweep(self.s.ctx()), {})
        self.assertEqual(len(self.fake.comments[11]), 1)
        # the contributor reopens it (judge.yml runs on reopened): still over the limit, closed again
        self.fake.pulls[11]["state"] = "open"
        self.fake.issues[11]["state"] = "open"
        d = self.s.judge(11)
        self.assertEqual(d.codes(), ["author-open-limit"])
        self.assertEqual(self.fake.pulls[11]["state"], "closed")
        self.assertEqual(len(self.fake.comments[11]), 1)
        self.assertIn(HEAD, self.s.comment(11))

    def test_two_held_of_one_account_in_one_sweep(self):
        # held from before this rule: the oldest stays, the later ones are closed in the same run
        for n in (41, 42, 43):
            self.person_pr(n, labels=("hold-temporary",))
        res = automation.sweep(self.s.ctx())
        self.assertEqual([res[n].codes() for n in (41, 42, 43)], [[], ["author-open-limit"], ["author-open-limit"]])
        self.assertEqual([self.fake.pulls[n]["state"] for n in (41, 42, 43)], ["open", "closed", "closed"])
        self.assertIn("Open submission of this account: #41.", self.s.comment(43))


# ---------------------------------------------------------------------------
def history(s, login, start, count=collect.RECENT_CLOSED_MAX):
    for k in range(count):
        s.fake.add_issue(start + k, author=login, state="closed")


def older_issue_keys(s, login, base):
    """Three older Issue-route keys read with two calls each: two not pending (Issue open, its pull request
    merged), the third pending (Issue open, no pull request)."""
    for j in range(2):
        s.fake.add_issue(base + 10 * j, author=login)
        s.pr(base + 10 * j + 1, {ALPHA: s.edited(ALPHA, notes("m%d" % j))}, author=BOT, user_type="Bot",
             head_ref="compat/issue-%d" % (base + 10 * j), head_repo="OWNER/REPO")
        s.fake.pulls[base + 10 * j + 1].update(state="closed", merged=True)
        s.fake.issues[base + 10 * j + 1]["state"] = "closed"
    s.fake.add_issue(base + 20, author=login)


def older_pull_keys(s, login, base):
    """Three older pull requests of the account read with two calls each: two not pending (still listed as open,
    merged: a lost answer), the third pending. The open limit counts a person's pull requests on their own, so
    the worst case of a person's pull request has older pull requests."""
    for j in range(3):
        s.pr(base + 10 * j, {ALPHA: s.edited(ALPHA, notes("p%d" % j))}, author=login)
        if j < 2:
            s.fake.pulls[base + 10 * j]["merged"] = True


class CloseCallsTest(unittest.TestCase):
    """[P1-7] The calls of a judgment that closes, in its worst case (30 recently closed Issues, three older
    submissions of the same kind read with two calls each), equal the numbers of docs/operations.md chapter 1."""

    def measure(self, issue_route, issue_labels=()):
        s = Scenario(policy=limited())
        try:
            login = "example-other"
            s.fake.add_user(login)
            history(s, login, 100)
            (older_issue_keys if issue_route else older_pull_keys)(s, login, 300)
            if issue_route:
                bot_pr(s, 4000, 5000, author=login, issue_labels=("submission",) + tuple(issue_labels))
            else:
                s.pr(5000, {ALPHA: s.edited(ALPHA, notes("x"))}, author=login, labels=("hold-temporary",))
            start = len(s.fake.calls)
            d = s.judge(5000)
            self.assertEqual((d.codes(), s.fake.pulls[5000]["state"]), (["author-open-limit"], "closed"))
            return len(s.fake.calls) - start
        finally:
            s.close()

    def test_close_path(self):
        person, issue, labelled = self.measure(False), self.measure(True), self.measure(True, ("hold-retry",))
        self.assertEqual((person, issue, labelled), (46, 50, 51))
        self.assertEqual(documented(r"閉じる判定は[^。]*?人の pull request で ([0-9,]+) 回"), person)
        self.assertEqual(documented(r"閉じる判定は[^。]*?ボットの pull request で ([0-9,]+) 回"), issue)
        self.assertEqual(documented(r"閉じる判定は[^。]*?状態のラベルが付いていれば ([0-9,]+) 回"), labelled)
        # not more than a judgment of the same route (47 without re-reads; 50 for a bot pull request)
        self.assertLessEqual(person, 47)
        self.assertLessEqual(issue, 50)


# ---------------------------------------------------------------------------
class Mix:
    """One sweep: `queued` merge-queued and `held` hold-retry pull requests of as many contributors with 30
    recently closed Issues each, `cleanups` closed merge-queued Issue-route pull requests whose merge answer was
    lost (`failing` of them fail at the read of their Issue), and null mergeable answers asking for the whole re-read allowance in
    the first judgments. All of them change the same file, so after every merge each open one is pushed again onto
    the new default branch tip (recompute: a new head commit; without it the next judgment would hold it with
    base-conflict, which reads fewer files), so every judgment runs to the end. GitHub does not rebuild the test
    merge commits by itself after a merge (measured 2026-11-21), and the judgment does not read them."""

    def __init__(self, queued, held, cleanups=0, failing=0, route="person", history_of=None):
        self.s = s = Scenario(policy=limited())
        self.numbers = []
        self.specs = {}
        nissue = [100]

        def contributor(prefix, k):
            login = "example-%s%d" % (prefix, k)
            s.fake.add_user(login)
            history(s, login, nissue[0])
            nissue[0] += collect.RECENT_CLOSED_MAX
            return login

        for k in range(queued):
            self.add(6000 + k, contributor("q", k), "q%d" % k, ("merge-queued",), route, 7000 + k)
        for k in range(held):
            self.add(5000 + k, contributor("h", k), "h%d" % k, ("hold-retry",), route, 8000 + k)
        for j in range(cleanups):
            s.fake.add_issue(9000 + j, author="example-user")
            s.pr(9100 + j, {ALPHA: s.edited(ALPHA, notes("lost%d" % j))}, author=BOT, user_type="Bot",
                 head_ref="compat/issue-%d" % (9000 + j), head_repo="OWNER/REPO", labels=("merge-queued",))
            s.fake.pulls[9100 + j].update(state="closed", merged=True)
            s.fake.issues[9100 + j]["state"] = "closed"
            if j < failing:
                # the read of its Issue fails, after the comparison with the judged result: the clean-up fails and
                # the merges of the run go on (an entry whose pull request cannot be read at all stops them, D51)
                s.fake.fail.add("GET /repos/OWNER/REPO/issues/%d" % (9000 + j))
        rereads = automation.SWEEP_MERGEABLE_REREADS
        for n in sorted(self.numbers, key=lambda n: (n < 6000, n)):     # queued first, as the sweep judges them
            take = min(collect.MERGEABLE_REREADS, rereads)
            s.fake.pull_reads[n] = [NULL] * take
            rereads -= take
        s.fake.after_merge = self.recompute

    def add(self, n, login, text, labels, route, issue):
        s = self.s
        self.numbers.append(n)
        self.specs[n] = (login, text, route, issue)
        if route == "issue":
            s.fake.add_issue(issue, author=login)
            s.pr(n, {ALPHA: s.edited(ALPHA, notes(text))}, author=BOT, user_type="Bot",
                 head_ref="compat/issue-%d" % issue, head_repo="OWNER/REPO", labels=labels)
        else:
            s.pr(n, {ALPHA: s.edited(ALPHA, notes(text))}, author=login, labels=labels)

    def recompute(self, merged):
        s = self.s
        for n in self.numbers:
            p = s.fake.pulls[n]
            if n == merged or p.get("state", "open") != "open":
                continue
            login, text, route, issue = self.specs[n]
            labels = tuple(lb["name"] for lb in p["labels"])
            comments = s.fake.comments.get(n)
            if route == "issue":
                s.pr(n, {ALPHA: s.edited(ALPHA, notes(text))}, author=BOT, user_type="Bot",
                     head_ref="compat/issue-%d" % issue, head_repo="OWNER/REPO", labels=labels)
            else:
                s.pr(n, {ALPHA: s.edited(ALPHA, notes(text))}, author=login, labels=labels)
            if comments is not None:
                s.fake.comments[n] = comments

    def run(self):
        start = len(self.s.fake.calls)
        res = automation.sweep(self.s.ctx())
        return res, len(self.s.fake.calls) - start


SWEEP_BOUND = r"作成者の違う保留\s*20\s*件[^。]*?合計 ([0-9,]+) 回"


class QueuedCapTest(unittest.TestCase):
    def test_eleven_queued(self):
        # [P2-1] the 10 lowest numbers in order; the 11th keeps its label and is merged by the next run
        m = Mix(11, 0)
        try:
            for n in m.numbers:
                m.s.fake.pull_reads.pop(n, None)
            res, _calls = m.run()
            self.assertEqual(m.s.fake.merged, list(range(6000, 6010)))
            self.assertEqual(sorted(res), list(range(6000, 6010)))
            self.assertEqual(m.s.labels(6010), ["merge-queued"])
            self.assertIn({"event": "queued-deferred", "count": 1}, events(m.s))
            m.run()
            self.assertEqual(m.s.fake.merged, list(range(6000, 6011)))
        finally:
            m.s.close()

    def test_held_window_shrinks_by_two_per_queued(self):
        # [P2-4] 3 queued and 20 held: 20 - 2 x 3 = 14 held are judged
        m = Mix(3, 20)
        try:
            res, _calls = m.run()
            self.assertEqual(m.s.fake.merged, [6000, 6001, 6002])
            self.assertEqual(len([n for n in res if n < 6000]), 14)
        finally:
            m.s.close()

    def test_refused_merge_counts_as_processed(self):
        # [P2-3] a refused merge inside the cap: hold-retry as before, the loop goes on, it took its positions
        m = Mix(3, 20)
        try:
            m.s.fake.merge_answers[6001] = [(409, False)]
            res, _calls = m.run()
            self.assertEqual(m.s.fake.merged, [6000, 6002])
            self.assertEqual(res[6001].codes(), ["merge-refused-head-moved"])
            self.assertEqual(m.s.labels(6001), ["hold-retry"])
            self.assertEqual(len([n for n in res if n < 6000]), 14)
        finally:
            m.s.close()

    def test_closed_queued_pull_request_counts_as_processed(self):
        m = Mix(2, 20)
        try:
            # closed after the list was read (the list still shows it open): skipped, but it took its positions
            m.s.fake.pulls[6000]["state"] = "closed"
            res, _calls = m.run()
            self.assertIsNone(res[6000])
            self.assertEqual(len([n for n in res if n < 6000]), 16)
        finally:
            m.s.close()

    def test_measured_call_bound(self):
        # [P2-2] [P3-4] the worst mixes stay at or below the bound of docs/operations.md chapter 1
        bound = documented(SWEEP_BOUND)
        measured = {}
        for queued, held, failing in ((10, 0, 0), (0, 20, 0), (5, 10, 0), (5, 10, 2), (0, 20, 5)):
            m = Mix(queued, held, cleanups=automation.CLOSED_QUEUED_MAX, failing=failing)
            try:
                res, calls = m.run()
                self.assertEqual(m.s.fake.waits, [3] * automation.SWEEP_MERGEABLE_REREADS)
                self.assertEqual(len(m.s.fake.merged), queued, (queued, held))
                judged_held = len([n for n in res if n < 6000])
                self.assertEqual(judged_held, max(min(held, automation.SWEEP_MAX - automation.CLOSED_QUEUED_MAX
                                                      - 2 * queued), 0))
                measured[(queued, held, failing)] = calls
            finally:
                m.s.close()
        for key, calls in measured.items():
            self.assertLessEqual(calls, bound, key)
        # the same numbers as docs/operations.md chapter 1
        # (one list call of intake_pickup in each; a failed clean-up leaves its form Issue open, and intake_pickup
        # reads the pull requests of its branch: one call more for each)
        # (D51: each merged clean-up reads its squash commit once, merged_differs; a judgment after the first reads
        # the pull request and Issue only of the commits of the day that the run has not confirmed yet,
        # collect.day_counts cache)
        self.assertEqual(measured, {(10, 0, 0): 629, (0, 20, 0): 816, (5, 10, 0): 605, (5, 10, 2): 595,
                                    (0, 20, 5): 791})
        text = doc_text()
        for n in measured.values():
            self.assertIn("%d 回" % n, text)

    def test_bot_pull_requests_in_the_window(self):
        # the documented worst case when every held pull request is the automation's (Issue route): 3 calls more
        # per judgment than a person's pull request, and intake_pickup reads the pull requests of the branch of
        # each open form Issue that has no comment yet (20 calls)
        m = Mix(0, 20, route="issue")
        try:
            res, calls = m.run()
            self.assertEqual(sorted(d.outcome for d in res.values()), ["merge"] * automation.SWEEP_MAX)
            self.assertEqual(calls, documented(r"ボットの pull request だけなら[^。]*?合計 ([0-9,]+) 回"))
            self.assertEqual(calls, 1096)
        finally:
            m.s.close()


# ---------------------------------------------------------------------------
def closed_queued(s, n, merged=True):
    s.pr(n, {ALPHA: s.edited(ALPHA, notes("c%d" % n))}, author="example-other", labels=("merge-queued",))
    s.fake.pulls[n].update(state="closed", merged=merged)
    s.fake.issues[n]["state"] = "closed"


class CleanUpFailureTest(unittest.TestCase):
    def setUp(self):
        self.s = Scenario()
        self.fake = self.s.fake

    def tearDown(self):
        self.s.close()

    def published_source(self):
        dist = self.fake.refs.get("dist")
        return json.loads(self.fake.tree_files(dist)["v1/manifest.json"])["source_commit"] if dist else None

    def test_one_failing_entry_of_five(self):
        # [P3-1]
        for n in range(50, 55):
            closed_queued(self.s, n)
        self.fake.fail.add("/repos/OWNER/REPO/pulls/52")
        self.s.pr(60, {ALPHA: self.s.edited(ALPHA, notes("sixty"))}, author="example-q", labels=("merge-queued",))
        self.fake.add_user("example-young", YOUNG, user_type="Bot")      # the age rule: not a person's account
        self.s.pr(70, {ALPHA: self.s.edited(ALPHA, notes("seventy"))}, author="example-young",
                  labels=("hold-temporary",))
        out = io.StringIO()
        gh = GitHub(self.fake, "OWNER/REPO", execute=True, out=out)
        with mock.patch.object(automation, "make_github", return_value=(gh, self.s.now)):
            status = automation.main(["sweep", "--checkout", self.s.checkout, "--scratch", self.s.scratch], out=out)
        self.assertEqual(status, 1)
        lines = out.getvalue().splitlines()
        self.assertEqual(lines[-1].split("\t")[0], "sweep-cleanup-failed")
        recs = [json.loads(line) for line in lines if line.startswith("{")]
        self.assertIn({"event": "cleanup-failed", "number": 52, "status": 500,
                       "message": "GET /repos/OWNER/REPO/pulls/52", "method": "GET",
                       "path": "/repos/OWNER/REPO/pulls/52"}, recs)
        self.assertIn({"event": "cleanup-failed-summary", "count": 1, "numbers": [52]}, recs)
        self.assertEqual([self.s.labels(n) for n in range(50, 55)], [[], [], ["merge-queued"], [], []])
        # #52 could not be read, so phase 0 cannot say it was compared with its judged result: the queued one is
        # neither judged nor merged in this run (D51; a failure after the comparison lets it merge, see
        # test_other_api_failure_after_a_failed_clean_up_is_api_error)
        self.assertEqual(self.fake.merged, [])
        self.assertEqual(self.s.labels(60), ["merge-queued"])
        self.assertIn({"event": "queued-deferred", "count": 1, "reason": "closed-queued-incomplete"}, recs)
        self.assertIn("Judged (UTC): 2026-11-10T12:00:00Z.", self.s.comment(70))   # held judged
        self.assertEqual(self.published_source(), self.fake.refs["main"])         # the publish ran
        # the summary line comes after the publish
        kinds = [r.get("event") for r in recs]
        self.assertLess(kinds.index("publish"), kinds.index("cleanup-failed-summary"))

    def test_failing_entry_that_stays_first(self):
        # [P3-2] the oldest entry fails in every run; the later ones are still finished
        for n in range(50, 55):
            closed_queued(self.s, n)
        self.fake.fail.add("/repos/OWNER/REPO/pulls/50")
        automation.sweep(self.s.ctx())
        for n in range(55, 59):
            closed_queued(self.s, n)
        ctx = self.s.ctx()
        automation.sweep(ctx)
        self.assertEqual(ctx.cleanup_failed, [(50, 500)])
        self.assertEqual([n for n in range(50, 59) if self.s.labels(n)], [50])

    def lost_issue_route(self, issue=71, pull=72):
        """An Issue-route merge whose answer was lost: closed, merged, still labelled merge-queued, Issue open."""
        self.fake.add_user("example-user")
        self.fake.add_issue(issue, author="example-user")
        self.s.pr(pull, {ALPHA: self.s.edited(ALPHA, notes("lost"))}, author=BOT, user_type="Bot",
                  head_ref="compat/issue-%d" % issue, head_repo="OWNER/REPO", labels=("merge-queued",))
        self.fake.pulls[pull].update(state="closed", merged=True)
        self.fake.issues[pull]["state"] = "closed"

    def test_label_removed_last_failed_issue_read_is_retried(self):
        # [P3-6] the Issue read fails once: the entry keeps the label, the next run finishes it
        self.lost_issue_route()
        self.fake.fail.add("GET /repos/OWNER/REPO/issues/71")
        ctx = self.s.ctx()
        automation.sweep(ctx)
        self.assertEqual(ctx.cleanup_failed, [(72, 500)])
        self.assertEqual((self.s.labels(72), self.fake.issues[71]["state"]), (["merge-queued"], "open"))
        self.fake.fail.discard("GET /repos/OWNER/REPO/issues/71")
        ctx = self.s.ctx()
        automation.sweep(ctx)
        self.assertEqual(ctx.cleanup_failed, [])
        self.assertEqual((self.s.labels(72), self.fake.issues[71]["state"]), ([], "closed"))
        self.assertIn("A later run found the pull request merged", self.s.comment(71))

    def test_retry_after_a_late_failure_writes_no_second_comment(self):
        # [P3-6] the comments are written, the Issue close fails: the retry edits the same comments
        self.lost_issue_route()
        self.fake.fail.add("PATCH /repos/OWNER/REPO/issues/71")
        automation.sweep(self.s.ctx())
        self.assertEqual(self.s.labels(72), ["merge-queued"])
        self.assertEqual((len(self.fake.comments[72]), len(self.fake.comments[71])), (1, 1))
        self.fake.fail.discard("PATCH /repos/OWNER/REPO/issues/71")
        automation.sweep(self.s.ctx())
        self.assertEqual((self.s.labels(72), self.fake.issues[71]["state"]), ([], "closed"))
        self.assertEqual((len(self.fake.comments[72]), len(self.fake.comments[71])), (1, 1))
        self.assertIn("A later run found the pull request merged", self.s.comment(72))

    def test_entry_failing_every_run_stays_listed_and_reported(self):
        # [P3-6] an Issue read that fails in every run: reported by every run, the entry stays among the oldest
        # five (the owner removes the label by hand, docs/operations.md chapter 1)
        self.lost_issue_route()
        self.fake.fail.add("GET /repos/OWNER/REPO/issues/71")
        for _run in range(3):
            ctx = self.s.ctx()
            automation.sweep(ctx)
            self.assertEqual(ctx.cleanup_failed, [(72, 500)])
            self.assertEqual(self.s.labels(72), ["merge-queued"])
        self.assertEqual(len([e for e in events(self.s) if e.get("event") == "cleanup-failed"]), 3)

    def test_403_stops_the_clean_up_and_the_judging_goes_on(self):
        # [P3-3]
        for n in range(50, 55):
            closed_queued(self.s, n)
        self.fake.routes["GET /repos/OWNER/REPO/pulls/50"] = (403, {"message": "API rate limit exceeded"})
        self.fake.add_user("example-young", YOUNG, user_type="Bot")      # the age rule: not a person's account
        self.s.pr(70, {ALPHA: self.s.edited(ALPHA, notes("seventy"))}, author="example-young",
                  labels=("hold-temporary",))
        start = len(self.fake.calls)
        ctx = self.s.ctx()
        res = automation.sweep(ctx)
        calls = [k for _m, k, _b in self.fake.calls[start:]]
        self.assertEqual(ctx.cleanup_failed, [(50, 403)])
        self.assertFalse([k for k in calls if re.search(r"/(pulls|issues)/5[1-4](/|$|\?)", k)])
        self.assertEqual([self.s.labels(n) for n in range(50, 55)], [["merge-queued"]] * 5)
        self.assertEqual(res[70].codes(), ["author-too-new"])

    def test_failed_list_call(self):
        closed_queued(self.s, 50)
        self.fake.fail.add("GET /repos/OWNER/REPO/issues?direction=asc&labels=merge-queued&page=1&per_page=6"
                           "&sort=created&state=closed")
        self.fake.add_user("example-young", YOUNG, user_type="Bot")      # the age rule: not a person's account
        self.s.pr(70, {ALPHA: self.s.edited(ALPHA, notes("seventy"))}, author="example-young",
                  labels=("hold-temporary",))
        ctx = self.s.ctx()
        res = automation.sweep(ctx)
        self.assertEqual(ctx.cleanup_failed, [(None, 500)])
        self.assertIn({"event": "cleanup-failed", "number": None, "status": 500,
                       "message": "GET /repos/OWNER/REPO/issues", "method": "GET",
                       "path": "/repos/OWNER/REPO/issues"}, events(self.s))
        self.assertEqual(res[70].codes(), ["author-too-new"])
        self.assertEqual(self.s.labels(50), ["merge-queued"])

    def test_failed_entry_takes_a_position(self):
        # [P3-4] SWEEP_MAX 4: one finished and one failed clean-up leave 2 positions for the held window
        with mock.patch.object(automation, "SWEEP_MAX", 4):
            for k in range(4):
                login = "example-d%d" % k
                self.fake.add_user(login, YOUNG, user_type="Bot")      # held by the age rule: not a person's
                self.s.pr(80 + k, {ALPHA: self.s.edited(ALPHA, notes("d%d" % k))}, author=login,
                          labels=("hold-temporary",))
            closed_queued(self.s, 90)
            closed_queued(self.s, 91)
            self.fake.fail.add("/repos/OWNER/REPO/pulls/91")
            res = automation.sweep(self.s.ctx())
            self.assertEqual(sorted(res), [80, 81])

    def test_other_api_failure_after_a_failed_clean_up_is_api_error(self):
        closed_queued(self.s, 50)
        # the clean-up fails after the comparison (its comments cannot be listed): the queued one is still merged
        self.fake.fail.add("/repos/OWNER/REPO/issues/50/comments")
        self.s.pr(60, {ALPHA: self.s.edited(ALPHA, notes("sixty"))}, author="example-q", labels=("merge-queued",))
        self.fake.merge_answers[60] = [(500, False)]
        with self.assertRaises(automation.ApiError):
            automation.sweep_command(self.s.ctx())
        recs = events(self.s)
        self.assertIn({"event": "cleanup-failed-summary", "count": 1, "numbers": [50]}, recs)
        # the request that stopped the sweep (the merge answered 500), with GitHub's message (D15)
        self.assertIn({"event": "sweep-stopped", "status": 500, "method": "PUT",
                       "path": "/repos/OWNER/REPO/pulls/60/merge", "github_message": "scripted answer 500"}, recs)

    def test_no_failure_exits_zero(self):
        closed_queued(self.s, 50)
        automation.sweep_command(self.s.ctx())
        self.assertFalse([e for e in events(self.s) if e.get("event", "").startswith("cleanup-failed")])


if __name__ == "__main__":
    unittest.main()
