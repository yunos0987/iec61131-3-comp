"""mergeable null right after a pull request is opened or pushed to (GitHub computes the test merge in the
background), and the bound of API calls per judgment and per sweep (docs/operations.md chapter 1).

A judgment that reads null reads the pull request again at most collect.MERGEABLE_REREADS times,
collect.MERGEABLE_WAIT_SECONDS apart, before it gives merge-pending; every read must show the head commit and target
branch of the first read (otherwise pull-changed). The fake records the waits instead of sleeping.
"""

import collections
import datetime
import math
import os
import re
import unittest
from unittest import mock

from tests import helpers
from tests.p2util import NOW, Scenario, limited
from tools.compat import automation, collect
from tools.compat.errors import REASONS
from tools.compat.gh import GitHub

ALPHA = "support/demo-alpha/alpha.json"
BOT = "github-actions[bot]"
NULL = {"mergeable": None}


def notes(text):
    def f(doc):
        doc["statements"]["alpha.lit.one"]["notes"] = text
    return f


def pull_reads(fake, number, start):
    return [c for c in fake.calls[start:] if c[1] == "GET /repos/OWNER/REPO/pulls/%d" % number]


class MergeableNullTest(unittest.TestCase):
    def setUp(self):
        self.s = Scenario()
        self.s.pr(10, {ALPHA: self.s.edited(ALPHA, notes("ten"))})

    def tearDown(self):
        self.s.close()

    def judge(self, reads, merge=False):
        self.s.fake.pull_reads[10] = reads
        self.start = len(self.s.fake.calls)
        return self.s.judge(10, merge=merge)

    def test_constants(self):
        self.assertEqual((collect.MERGEABLE_REREADS, collect.MERGEABLE_WAIT_SECONDS), (3, 3))
        self.assertLessEqual(collect.MERGEABLE_REREADS * collect.MERGEABLE_WAIT_SECONDS, 10)
        self.assertIn("%d times, %d seconds apart" % (collect.MERGEABLE_REREADS, collect.MERGEABLE_WAIT_SECONDS),
                      REASONS["merge-pending"])

    def test_null_then_true(self):
        d = self.judge([NULL], merge=True)
        self.assertEqual((d.outcome, d.codes()), ("merge", []))
        self.assertEqual(self.s.fake.merged, [10])
        self.assertEqual(self.s.fake.waits, [3])
        # the first read, one read again; then _merge reads the labels once more (as before)
        self.assertEqual(len(pull_reads(self.s.fake, 10, self.start)), 3)

    def test_null_then_false(self):
        # false: GitHub's verdict against the current default branch; held with base-conflict, nothing else read
        d = self.judge([NULL, {"mergeable": False}])
        self.assertEqual((d.outcome, d.codes(), d.row), ("hold", ["base-conflict"], 10))
        self.assertEqual(self.s.fake.waits, [3])
        self.assertEqual([c for c in self.s.fake.calls[self.start:] if "/compare/" in c[1] or "/git/" in c[1]], [])

    def test_null_three_times_then_true_is_judged(self):
        d = self.judge([NULL, NULL, NULL])
        self.assertEqual((d.outcome, d.codes()), ("merge", []))
        self.assertEqual(self.s.fake.waits, [3, 3, 3])
        self.assertEqual(len(pull_reads(self.s.fake, 10, self.start)), 4)

    def test_null_every_time_gives_merge_pending(self):
        d = self.judge([NULL, NULL, NULL, NULL, NULL])
        self.assertEqual((d.outcome, d.kind, d.codes()), ("hold", "retry", ["merge-pending"]))
        self.assertEqual(self.s.labels(10), ["hold-retry"])
        self.assertEqual(self.s.fake.waits, [3, 3, 3])             # 9 seconds, never more
        self.assertEqual(len(pull_reads(self.s.fake, 10, self.start)), 4)  # 3 calls more than before

    def test_head_changed_between_reads(self):
        head = dict(self.s.fake.pulls[10]["head"], sha="f" * 40)
        d = self.judge([NULL, {"mergeable": True, "head": head}], merge=True)
        self.assertEqual((d.outcome, d.kind, d.codes()), ("hold", "retry", ["pull-changed"]))
        self.assertEqual((self.s.fake.merged, self.s.labels(10)), ([], ["hold-retry"]))
        merge_reads = [c for c in self.s.fake.calls[self.start:] if "/git/commits/" in c[1] or "/files" in c[1]]
        self.assertEqual(merge_reads, [])                          # nothing of either state was judged further

    def test_target_branch_changed_between_reads(self):
        base = dict(self.s.fake.pulls[10]["base"], ref="dist")
        d = self.judge([NULL, NULL, {"mergeable": True, "base": base}])
        self.assertEqual(d.codes(), ["pull-changed"])
        self.assertEqual(self.s.fake.waits, [3, 3])

    def test_merge_commit_of_the_last_read_is_used(self):
        # the first read has no test merge commit yet; the judgment does not read the test merge commit at all
        # (it reads the head, the merge base and the default branch tip by sha)
        test_merge = self.s.fake.pulls[10]["merge_commit_sha"]
        d = self.judge([{"mergeable": None, "merge_commit_sha": None}], merge=True)
        self.assertEqual((d.outcome, self.s.fake.merged), ("merge", [10]))
        self.assertEqual([c for c in self.s.fake.calls if test_merge in c[1]], [])

    def test_true_at_once_reads_once(self):
        d = self.judge([])
        self.assertEqual((d.outcome, self.s.fake.waits), ("merge", []))
        self.assertEqual(len(pull_reads(self.s.fake, 10, self.start)), 1)

    def test_wait_is_injectable(self):
        class NoSleepTransport:
            def __init__(self, fake):
                self.fake = fake

            def request(self, *a):
                return self.fake.request(*a)

        waits = []
        gh = GitHub(NoSleepTransport(self.s.fake), "OWNER/REPO", execute=True, sleep=waits.append)
        self.s.fake.pull_reads[10] = [NULL, NULL]
        ctx = automation.Ctx(gh, self.s.checkout, self.s.policy, self.s.now, self.s.scratch, self.s.out)
        self.assertEqual(automation.judge_pr(ctx, 10).outcome, "merge")
        self.assertEqual((waits, self.s.fake.waits), ([3, 3], []))


def _kind(key):
    if key.startswith("GET /search/issues"):
        return "search"
    if key.startswith("GET /repos/OWNER/REPO/pulls?"):
        return "pulls by head"
    if key.startswith("GET /users/"):
        return "users"
    return "other"


# The worst cases measured below; docs/operations.md chapter 1 states the same numbers.
JUDGMENT_CALLS = 52     # 47 before the re-reads of a null mergeable, 50 before the judgment read the default branch
#                         tip plus the pull request's changes (compare, head commit and the head and merge-base
#                         trees instead of the test merge commit and its tree: 2 calls more)
SWEEP_CALLS = 1016      # 20 held; 963 + 1 list call of finish_closed_queued + SWEEP_MERGEABLE_REREADS re-reads = 974,
#                         + 2 per judgment since the judgment reads the tip plus the changes (1,014),
#                         + 1 list call of finish_rejected_issues (open Issues labelled rejected) (1,015),
#                         + 1 list call of intake_pickup (open Issues labelled submission)


def sweep_calls(held):
    """The worst case of one sweep with `held` held pull requests, all labelled hold-retry (docs/operations.md
    chapter 1): SWEEP_CALLS for up to 20, + 1 last-judged read per held one beyond 20, + 1 list page per further
    page of 100 (a full page makes the list read the next one)."""
    return SWEEP_CALLS + max(held - automation.SWEEP_MAX, 0) + held // 100


class CallBoundTest(unittest.TestCase):
    """One judgment: the contributor has 30 Issues closed in the last 7 days (30 head-branch lookups) and mergeable
    is null on the first read and the next two (the most re-reads that still end in a judgment). One sweep: 20 held
    submissions of 20 contributors with 30 recently closed Issues each, the whole re-read allowance of the run
    spent, every judgment running to the end (no merge-queued pull request: each processed one takes two positions
    of the held window, tests/test_automation_limits.py measures the mixes). A sweep with
    clean-ups of closed merge-queued pull requests makes fewer calls, because each clean-up takes the position of a
    held judgment. The contributors are accounts with the open limit (p2util.limited), the worst case: for a
    person's account the open submissions are not counted."""

    def documented(self):
        with open(os.path.join(helpers.REPO, "docs", "operations.md"), encoding="utf-8") as f:
            text = f.read()
        judgment = int(re.search(r"判定全体で ([0-9,]+) 回", text).group(1).replace(",", ""))
        sweep = int(re.search(r"作成者の違う保留\s*20\s*件[^。]*?合計 ([0-9,]+) 回", text).group(1).replace(",", ""))
        return judgment, sweep

    def test_one_judgment(self):
        s = Scenario(policy=limited())
        try:
            for k in range(collect.RECENT_CLOSED_MAX):
                s.fake.add_issue(100 + k, author="example-other", state="closed")
            s.pr(5000, {ALPHA: s.edited(ALPHA, notes("x"))}, author="example-other")
            s.fake.pull_reads[5000] = [NULL] * collect.MERGEABLE_REREADS
            start = len(s.fake.calls)
            d = s.judge(5000)
            calls = [c[1] for c in s.fake.calls[start:]]
            self.assertEqual(d.outcome, "merge")
            self.assertEqual(collections.Counter(_kind(c) for c in calls),
                             {"pulls by head": 30, "search": 2, "users": 1, "other": 19})
            self.assertEqual(len(calls), JUDGMENT_CALLS)
            self.assertEqual(self.documented()[0], JUDGMENT_CALLS)
        finally:
            s.close()

    @staticmethod
    def sweep_scenario(closed, rereads, held=None):
        """`held` (default SWEEP_MAX) held submissions of as many contributors with 30 recently closed Issues each,
        `closed` closed merge-queued pull requests of the Issue route (lost answers), and null mergeable answers
        that ask for `rereads` re-reads in total (3 per judgment until the last one) in the pull requests the run
        judges (never judged before: the lowest numbers first), each ending in a merge judgment."""
        s = Scenario(policy=limited())
        held = automation.SWEEP_MAX if held is None else held
        judged = range(5000, 5000 + automation.SWEEP_MAX - closed)
        nissue = 100
        for a in range(held):
            login = "example-a%d" % a
            s.fake.add_user(login)
            if 5000 + a in judged:               # the judged ones: 30 recently closed Issues each
                for _k in range(collect.RECENT_CLOSED_MAX):
                    s.fake.add_issue(nissue, author=login, state="closed")
                    nissue += 1
            s.pr(5000 + a, {ALPHA: s.edited(ALPHA, notes("n%d" % a))}, author=login, labels=("hold-retry",))
        for n in judged:
            take = min(collect.MERGEABLE_REREADS, max(rereads, 0))
            s.fake.pull_reads[n] = [NULL] * take
            rereads -= take
        for j in range(closed):
            s.fake.add_issue(9000 + j, author="example-user")
            s.pr(9100 + j, {ALPHA: s.edited(ALPHA, notes("lost%d" % j))}, author=BOT, user_type="Bot",
                 head_ref="compat/issue-%d" % (9000 + j), head_repo="OWNER/REPO", labels=("merge-queued",))
            s.fake.pulls[9100 + j].update(state="closed", merged=True)
            s.fake.issues[9100 + j]["state"] = "closed"
        return s

    def run_sweep(self, s):
        start = len(s.fake.calls)
        res = automation.sweep(s.ctx())
        return res, [c[1] for c in s.fake.calls[start:]]

    def test_one_sweep(self):
        # the worst case: no clean-up (a clean-up costs fewer calls than the judgment whose position it takes), the
        # whole re-read allowance spent by judgments that then run to the end
        s = self.sweep_scenario(0, automation.SWEEP_MERGEABLE_REREADS)
        try:
            res, calls = self.run_sweep(s)
            self.assertEqual(sorted(d.outcome for d in res.values()), ["merge"] * automation.SWEEP_MAX)
            self.assertEqual(s.fake.waits, [3] * automation.SWEEP_MERGEABLE_REREADS)
            self.assertEqual(collections.Counter(_kind(c) for c in calls),
                             {"pulls by head": 600, "search": 40, "users": 20, "other": 356})
            self.assertEqual(len(calls), SWEEP_CALLS)
            self.assertEqual(self.documented()[1], SWEEP_CALLS)
        finally:
            s.close()

    def test_20_40_100_and_300_held(self):
        # no constant bound beyond 20 held: every held one's last judgment is read (one call each) and the held
        # list grows by a page per 100; the measured counts equal the formula and the table of docs/operations.md
        measured = {}
        for held in (20, 40, 100, 300):
            s = self.sweep_scenario(0, automation.SWEEP_MERGEABLE_REREADS, held=held)
            try:
                res, calls = self.run_sweep(s)
                self.assertEqual(len(res), automation.SWEEP_MAX, held)
                self.assertEqual(sorted(d.outcome for d in res.values()), ["merge"] * automation.SWEEP_MAX)
                comment_reads = [c for c in calls if re.fullmatch(r"GET /repos/OWNER/REPO/issues/5[0-9]{3}/comments"
                                                                 r"\?page=1&per_page=100", c)]
                self.assertEqual(len(comment_reads), held + automation.SWEEP_MAX)   # every last_judged + upserts
                measured[held] = len(calls)
            finally:
                s.close()
        self.assertEqual(measured, {h: sweep_calls(h) for h in measured})
        self.assertEqual(measured, {20: 1016, 40: 1036, 100: 1097, 300: 1299})
        self.assertEqual(self.documented_table(), measured)
        # a worst-case run exceeds 1,000 calls from this many held pull requests on (stated in the document; the
        # formula holds from a full window of 20 on)
        first = next(h for h in range(automation.SWEEP_MAX, 1000) if sweep_calls(h) > 1000)
        self.assertEqual(first, 20)
        self.assertEqual(self.documented_over_1000(), first)

    @staticmethod
    def _doc():
        with open(os.path.join(helpers.REPO, "docs", "operations.md"), encoding="utf-8") as f:
            return f.read()

    def documented_table(self):
        rows = re.findall(r"(?m)^\| ([0-9]+) 件 \| ([0-9,]+) 回 \|", self._doc())
        return {int(h): int(c.replace(",", "")) for h, c in rows}

    def documented_over_1000(self):
        return int(re.search(r"保留が ([0-9]+) 件以上で 1,000 回を超える", self._doc()).group(1))

    def test_sweep_with_clean_ups_stays_below_the_bound(self):
        s = self.sweep_scenario(automation.CLOSED_QUEUED_MAX, automation.SWEEP_MERGEABLE_REREADS)
        try:
            res, calls = self.run_sweep(s)
            self.assertEqual(len(res), automation.SWEEP_MAX - automation.CLOSED_QUEUED_MAX)
            self.assertLess(len(calls), SWEEP_CALLS)
        finally:
            s.close()


def _judged_comment(cid, when):
    return {"id": cid, "user": {"login": BOT},
            "body": automation.MARKER + "\n**Result: on hold for now.**\n\nSubmission #1, contributor x.\n"
                    "Judged (UTC): %s.\n" % when}


class HeldFairnessTest(unittest.TestCase):
    """All held pull requests are read and the oldest judgments come first (the rule before this packet): what one
    account does with its own pull requests cannot keep another contributor's submission out of the window."""

    def held(self, s, n, login, when):
        if login not in getattr(s.fake, "users", {}):
            s.fake.add_user(login, "2026-11-09T00:00:00Z")       # too new: every judgment holds (hold-temporary)
        s.pr(n, {ALPHA: s.edited(ALPHA, notes("h%d" % n))}, author=login, labels=("hold-temporary",))
        if when:
            s.fake.comments[n] = [_judged_comment(8000000 + n, when)]

    def test_toggling_own_pull_requests_does_not_delay_the_oldest(self):
        s = Scenario()
        try:
            for n in range(1000, 1099):                          # 99 held of others, judged an hour ago
                self.held(s, n, "example-o%d" % n, "2026-11-10T11:00:00Z")
            self.held(s, 2000, "example-victim", "2026-11-10T09:00:00Z")     # the oldest judgment
            for h in range(3):
                # the attacker opens 5 new held pull requests and closes 5 of its own before every run, from 5
                # accounts (one account keeps at most one open submission: a later one over the open limit is
                # closed when it is judged)
                for k in range(5):
                    self.held(s, 3000 + 10 * h + k, "example-attacker%d" % k, None)
                    if h:
                        old = 3000 + 10 * (h - 1) + k
                        s.fake.pulls[old]["state"] = "closed"
                        s.fake.issues[old]["state"] = "closed"
                res = automation.sweep(s.ctx(now=NOW + datetime.timedelta(hours=h)))
                if h == 0:
                    self.assertIn(2000, res)                     # judged in the first run
        finally:
            s.close()

    def test_a_flood_of_older_held_does_not_hide_a_newer_one(self):
        # 301 held of 301 accounts (one account keeps at most max_open_per_author open submissions: a later one
        # over the limit is closed, so a flood needs as many accounts), all held with author-too-new and judged
        # before the victim: the victim is reached after ceil(302 / 20) = 16 runs, as the rule gives (accounts that
        # the age rule applies to: p2util.limited)
        s = Scenario(policy=limited())
        try:
            for n in range(1000, 1301):
                self.held(s, n, "example-flood%d" % n, "2026-11-10T10:00:00Z")
            self.held(s, 2000, "example-victim", "2026-11-10T11:00:00Z")
            runs = 0
            while runs < math.ceil(302 / automation.SWEEP_MAX):
                res = automation.sweep(s.ctx(now=NOW + datetime.timedelta(hours=runs)))
                runs += 1
                if 2000 in res:
                    break
            self.assertIn(2000, res)
            self.assertEqual(runs, 16)
        finally:
            s.close()


class SweepAllowanceTest(unittest.TestCase):
    """Re-reads inside one sweep draw on one allowance; a judgment started by a pull request event keeps its own."""

    def test_allowance_runs_out(self):
        s = Scenario()
        try:
            logins = ["example-b%d" % k for k in range(5)]
            for k, login in enumerate(logins):
                s.fake.add_user(login)
                s.pr(60 + k, {ALPHA: s.edited(ALPHA, notes("b%d" % k))}, author=login, labels=("hold-retry",))
                s.fake.pull_reads[60 + k] = [NULL] * collect.MERGEABLE_REREADS     # each needs 3 re-reads
            res = automation.sweep(s.ctx())
            # 10 re-reads: #60, #61, #62 take 3 each, #63 gets the last one (still null), #64 none
            self.assertEqual([(res[n].outcome, res[n].codes()) for n in range(60, 65)],
                             [("merge", [])] * 3 + [("hold", ["merge-pending"])] * 2)
            self.assertEqual(s.fake.waits, [3] * automation.SWEEP_MERGEABLE_REREADS)
            # the held ones are judged again by the next run (a new allowance)
            s.fake.pull_reads[63] = [NULL]
            s.fake.pull_reads[64] = [NULL]
            res2 = automation.sweep(s.ctx())
            for n in (63, 64):
                self.assertNotIn("merge-pending", res2[n].codes())
        finally:
            s.close()

    def test_event_judgment_keeps_its_own_rereads(self):
        s = Scenario()
        try:
            for k in range(5):
                s.pr(70 + k, {ALPHA: s.edited(ALPHA, notes("c%d" % k))}, author="example-c%d" % k)
                s.fake.pull_reads[70 + k] = [NULL] * collect.MERGEABLE_REREADS
            outcomes = [s.judge(70 + k).outcome for k in range(5)]
            self.assertEqual(outcomes, ["merge"] * 5)
            self.assertEqual(len(s.fake.waits), 5 * collect.MERGEABLE_REREADS)
        finally:
            s.close()


class CleanUpDisplacesHeldTest(unittest.TestCase):
    """Each finished closed merge-queued pull request takes one position of the held window; the displaced held
    ones are judged by the next run (nothing is lost)."""

    def test_displaced_ones_are_judged_next_run(self):
        s = Scenario(policy=limited())               # accounts that the age rule applies to (not a person's)
        try:
            with mock.patch.object(automation, "SWEEP_MAX", 4):
                for k in range(4):
                    login = "example-d%d" % k
                    # too new: every judgment holds again (a merge judgment would make them merge-queued, and
                    # queued pull requests take window positions of the next run too)
                    s.fake.add_user(login, "2026-11-09T00:00:00Z")
                    s.pr(80 + k, {ALPHA: s.edited(ALPHA, notes("d%d" % k))}, author=login,
                         labels=("hold-temporary",))
                for j in range(2):
                    s.pr(90 + j, {ALPHA: s.edited(ALPHA, notes("e%d" % j))}, labels=("merge-queued",))
                    s.fake.pulls[90 + j]["state"] = "closed"
                    s.fake.issues[90 + j]["state"] = "closed"
                res = automation.sweep(s.ctx())
                self.assertEqual(sorted(res), [80, 81])                 # 2 of 4 positions went to the clean-ups
                self.assertEqual((s.labels(90), s.labels(91)), ([], []))
                self.assertEqual((s.labels(82), s.labels(83)), (["hold-temporary"], ["hold-temporary"]))
                res2 = automation.sweep(s.ctx())
                self.assertIn(82, res2)                                  # never judged: first in the window
                self.assertIn(83, res2)
        finally:
            s.close()


if __name__ == "__main__":
    unittest.main()
