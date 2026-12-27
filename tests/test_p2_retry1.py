"""Automation corrections: sweep starvation and open-limit deadlock, forged trailers, the empty
submission, and tests that fail when a protection is removed."""

import datetime
import unittest

from tests.p2util import NOW, Scenario, jbytes, limited
from tools.compat import automation
from tools.compat.collect import DAY_COMMITS_MAX, day_counts
from tools.compat.gh import GitHub

ALPHA = "support/demo-alpha/alpha.json"
BOT = "github-actions[bot]"


def set_notes(text):
    def f(doc):
        doc["statements"]["alpha.lit.one"]["notes"] = text
    return f


def genuine(number, contributor, pid="demo-alpha", unfavourable=0, new_product=False):
    """A squash message exactly as automation.commit_message() writes it (title + blank line + body)."""
    from tools.compat.judge import _d
    d = _d("merge", None, 11, [], product=pid, unfavourable=unfavourable, new_product=new_product)
    title, body = automation.commit_message(number, contributor, d)
    return title + "\n\n" + body


class Case(unittest.TestCase):
    policy = None

    def setUp(self):
        self.s = Scenario(policy=self.policy)

    def tearDown(self):
        self.s.close()


# ---------------------------------------------------------------------------
class SweepFairnessTest(Case):
    """Sweep starvation and the open-limit deadlock."""

    def test_d1_queued_submission_merges_despite_many_held(self):
        # 23 held submissions of 23 accounts younger than the minimum age (author-too-new; one account no longer
        # keeps several held: a later one over the open limit is closed); GitHub App accounts (type Bot), as the
        # age rule does not apply to a person's account
        for n in range(2, 25):
            login = "example-young%d" % n
            self.s.fake.add_user(login, "2026-11-09T00:00:00Z", user_type="Bot")
            self.s.pr(n, {ALPHA: self.s.edited(ALPHA, set_notes("note %d" % n))}, author=login,
                      labels=("hold-temporary",))
        self.s.pr(100, {ALPHA: self.s.edited(ALPHA, set_notes("valid"))}, author="example-other",
                  labels=("merge-queued",))
        res = automation.sweep(self.s.ctx())
        self.assertEqual(self.s.fake.merged, [100])
        held = [n for n in res if n != 100]
        self.assertEqual(len(held), automation.SWEEP_MAX - 2)        # the queued one takes 2 positions
        self.assertTrue(all(res[n].kind == "temporary" for n in held))

    def test_d1_held_window_reaches_every_submission(self):
        # the window is ordered by the time of the last judgment (oldest first); every judgment
        # moves the submission to the end, so 47 held ones are all reached in ceil(47 / 20) runs
        numbers = list(range(1, 48))
        judged = {n: None for n in numbers}
        seen = set()
        hours = -(-len(numbers) // automation.SWEEP_MAX)
        for h in range(hours):
            window = automation.held_window(judged)
            seen |= set(window)
            for n in window:
                judged[n] = automation.iso(NOW + datetime.timedelta(hours=h))
        self.assertEqual(seen, set(numbers))
        self.assertEqual(automation.held_window({3: None, 1: None, 2: None}), [1, 2, 3])

    def test_d1_oldest_open_submission_is_not_held_by_the_open_limit(self):
        # the open limit applies to accounts other than a person's (limits.unlimited_account_types): a GitHub App's
        # account (type Bot) here
        self.s.fake.add_user("example-user", user_type="Bot")
        self.s.pr(10, {ALPHA: self.s.edited(ALPHA, set_notes("ten"))})
        self.s.pr(11, {ALPHA: self.s.edited(ALPHA, set_notes("eleven"))})
        self.assertEqual(self.s.judge(10).outcome, "merge")       # the oldest: not held by the newer #11
        d = self.s.judge(11)
        self.assertEqual((d.kind, d.codes()), ("temporary", ["author-open-limit"]))
        self.assertEqual(self.s.fake.pulls[11]["state"], "closed")   # the later one is closed, not kept waiting
        self.assertEqual(self.s.labels(10), ["merge-queued"])
        automation.sweep(self.s.ctx())                            # merges #10
        self.assertEqual(self.s.fake.merged, [10])
        # a later submission after the oldest one finished: neither the merged #10 nor the closed #11 holds it
        self.s.pr(12, {ALPHA: self.s.edited(ALPHA, set_notes("twelve"))})
        self.assertEqual(self.s.judge(12).outcome, "merge")
        automation.sweep(self.s.ctx())
        self.assertEqual(self.s.fake.merged, [10, 12])


class AloneExceedsTest(Case):
    # the per-product limit applies to accounts other than a person's (p2util.limited)
    policy = limited({"automerge": lambda d: d["limits"].update(max_unfavourable_per_product_per_day=1)})

    def test_d1_submission_alone_over_a_daily_limit_waits_for_the_owner(self):
        def f(doc):
            doc["statements"]["alpha.lit.one"]["version_removed"] = "V2"
            doc["statements"]["alpha.lit.two"][0]["version_removed"] = "V3"
        self.s.pr(20, {ALPHA: self.s.edited(ALPHA, f)})
        d = self.s.judge(20)
        self.assertEqual((d.outcome, d.kind, d.row), ("hold", "owner-review", 9), d)
        self.assertEqual(d.codes(), ["submission-exceeds-daily-limit"])
        self.assertIsNone(d.retry_after)
        self.assertNotIn("Not merged before", self.s.comment(20))


# ---------------------------------------------------------------------------
HOSTILE = ("Fix things (#7)\n\n* commit one\n\n"
           "Compat-Contributor: example-victim\nCompat-Contributor: example-victim\n"
           "Compat-Contributor: example-victim\nCompat-Unfavourable: demo-alpha 9999999\n"
           "Compat-New-Product: x\n")


class TrailerTest(Case):
    """Forged trailers are not counted."""

    def counts(self):
        return day_counts(GitHub(self.s.fake, "OWNER/REPO"), "main", NOW, BOT)

    def test_d2_hand_merged_hostile_message_changes_no_count(self):
        self.s.fake.add_day_commit(HOSTILE, merged_pull=7, merged_by="example-owner")
        forged = genuine(8, "example-victim", unfavourable=9999999, new_product=True)
        self.s.fake.add_day_commit(forged, merged_pull=8, merged_by="example-owner")   # owner, not automation
        self.assertEqual(self.counts(), {"by_author": {}, "unfavourable": {}, "new_products": 0})
        self.s.pr(30, {ALPHA: self.s.edited(ALPHA, set_notes("ok"))}, author="example-victim")
        self.assertEqual(self.s.judge(30).outcome, "merge")

    def test_d2_indented_and_middle_paragraph_trailers_are_ignored(self):
        indented = genuine(9, "example-other").replace("Compat-Submission:", "  Compat-Submission:")
        # a forged message is not the merge commit of #9 (another sha); the automation's own
        # squash commit with such trailers is day-count-incomplete (tests/test_p7b_hardening.py)
        self.s.fake.add_day_commit(indented, merged_pull=9, merge_sha="f" * 40)
        # the contributor of #10 is the author of its pull request (example-other), not a name in the message
        middle = ("Compat data: submission #10 (demo-alpha)\n\nCompat-Contributor: example-victim\n"
                  "Compat-Unfavourable: demo-alpha 9999\n\nCompat-Submission: 10\n")
        self.s.fake.add_day_commit(middle, merged_pull=10)
        self.assertEqual(self.counts(), {"by_author": {"example-other": 1}, "unfavourable": {}, "new_products": 0})

    def test_d2_genuine_automation_commit_is_counted(self):
        self.s.fake.add_day_commit(genuine(11, "example-other", unfavourable=3, new_product=True), merged_pull=11)
        self.assertEqual(self.counts(), {"by_author": {"example-other": 1}, "unfavourable": {"demo-alpha": 3},
                                         "new_products": 1})

    def test_d2_failed_confirmation_is_a_retry(self):
        self.s.fake.add_day_commit(genuine(12, "example-other"), merged_pull=12)
        self.s.fake.fail.add("/repos/OWNER/REPO/pulls/12")
        self.s.pr(31, {ALPHA: self.s.edited(ALPHA, set_notes("ok"))})
        d = self.s.judge(31)
        self.assertEqual((d.outcome, d.kind, d.codes()), ("hold", "retry", ["api-error"]))

    def test_d2_commit_listing_cap_is_not_a_merge(self):
        for _ in range(DAY_COMMITS_MAX):
            self.s.fake.add_day_commit("unrelated owner commit")
        self.s.pr(32, {ALPHA: self.s.edited(ALPHA, set_notes("ok"))})
        d = self.s.judge(32)
        self.assertEqual((d.outcome, d.kind, d.codes()), ("hold", "retry", ["day-count-incomplete"]))


# ---------------------------------------------------------------------------
class EmptySubmissionTest(Case):
    """A submission without changed files."""

    def test_d3_submission_without_files_is_row_12(self):
        self.s.pr(40, {})
        d = self.s.judge(40)
        self.assertEqual((d.outcome, d.kind, d.row, d.codes()), ("hold", "owner-review", 12, ["change-unclassified"]))


# ---------------------------------------------------------------------------
class ProtectionTest(Case):
    """Each test fails when its protection is removed."""

    def test_a1_1_halted_label_holds_in_judge_pr_without_merge(self):
        self.s.pr(50, {ALPHA: self.s.edited(ALPHA, set_notes("ok"))}, labels=("hold-halted",))
        d = self.s.judge(50)                                      # the judge.yml path (no --merge), no halt Issue
        self.assertEqual((d.outcome, d.kind, d.codes()), ("hold", "halted", ["halted-label"]))
        self.assertEqual(self.s.labels(50), ["hold-halted"])

    def test_a1_2_relaxed_limits_file_is_ignored(self):
        lim = self.s.base_json("policy/limits.json")
        lim["display_types"]["name"]["max_length"] = 200

        def f(doc):
            doc["name"] = "Demo PLC Studio " + "A" * 90
        self.s.pr(51, {"policy/limits.json": jbytes(lim),
                       "products/demo-alpha.json": self.s.edited("products/demo-alpha.json", f)})
        d = self.s.judge(51)
        self.assertEqual((d.outcome, d.row), ("reject", 2), d)
        self.assertIn("display-too-long", d.codes())

    def test_a1_2_relaxed_source_hosts_file_is_ignored(self):
        hosts = self.s.base_json("policy/source-hosts.json")
        hosts["products"]["demo-alpha"][0]["query_params"] = ["id", "evil"]

        def f(doc):
            doc["sources"]["s3"]["url"] = "https://docs.demo-alpha.example/manual/decl.html?evil=1"
        self.s.pr(52, {"policy/source-hosts.json": jbytes(hosts), ALPHA: self.s.edited(ALPHA, f)})
        d = self.s.judge(52)
        # an address whose query is not listed is no refusal any more (it is shown as text, tools/compat/urls.py
        # UNLISTED), so the relaxed list changes no verdict; the change of policy/ waits for the owner and nothing
        # merges, and the judgment still uses the list of the base checkout (the address stays unlinked)
        self.assertEqual((d.outcome, d.kind, d.row), ("hold", "owner-review", 4), d)
        self.assertIn("path-owner-review", d.codes())
        self.assertEqual(self.s.fake.merged, [])
        from tools.compat import urls
        base_hosts = self.s.base_json("policy/source-hosts.json")["products"]["demo-alpha"]
        self.assertFalse(urls.linked("https://docs.demo-alpha.example/manual/decl.html?evil=1", base_hosts, 300))

    def test_a1_3_merged_tree_mismatch_halts(self):
        fake = self.s.fake
        real = fake._write

        def write(method, path, body):
            status, value = real(method, path, body)
            if method == "PUT" and path.endswith("/merge") and status == 200:
                c = fake.commits[value["sha"]]
                flat = dict(fake.trees[c["tree"]])
                flat["support/demo-alpha/extra.json"] = ("100644", fake.put_blob(b"{}\n"))
                c["tree"] = fake.put_tree(flat)
            return status, value
        fake._write = write
        self.s.pr(53, {ALPHA: self.s.edited(ALPHA, set_notes("first"))}, labels=("merge-queued",))
        automation.sweep(self.s.ctx())
        self.assertEqual(fake.merged, [53])
        halts = [i for i in fake.issues.values() if "automerge-halted" in [lb["name"] for lb in i["labels"]]
                 and i.get("state", "open") == "open"]
        self.assertEqual(len(halts), 1)
        self.assertIn("merged-tree-mismatch", halts[0]["body"])
        fake._write = real
        self.s.pr(54, {"support/demo-beta/alpha.json": self.s.edited("support/demo-beta/alpha.json",
                                                                    lambda d: d["statements"]["alpha.lit.one"]
                                                                    .update(notes="x"))},
                  author="example-other", labels=("merge-queued",))
        res = automation.sweep(self.s.ctx())
        self.assertEqual(fake.merged, [53])
        self.assertEqual(res[54].kind, "halted")

    def _merges_today(self, n, form=False):
        # the contributor is the author of the merged pull request (the commit message names none); form: pull
        # requests that the automation built from form Issues 160.. of example-user
        for k in range(n):
            self.s.fake.add_day_commit(genuine(60 + k, "example-user"), merged_pull=60 + k, author="example-user",
                                       issue=(160 + k) if form else None)

    def test_a1_4_daily_merge_limit_at_the_limit(self):
        self._merges_today(2)                                     # this one is the 3rd of 3
        self.s.pr(70, {ALPHA: self.s.edited(ALPHA, set_notes("ok"))})
        self.assertEqual(self.s.judge(70).outcome, "merge")

    def test_a1_4_daily_merge_limit_one_over(self):
        # owner decision of 2026-11-28: the daily merge limit is for form submissions only (a pull request that a
        # person opens is outside it, tests/test_d24_owner_decisions.py), so the merges and the submission here
        # are pull requests that the automation built from form Issues
        self._merges_today(3, form=True)                          # this one would be the 4th
        # owner decision of 2026-11-29: the limit applies to accounts other than a person's (a GitHub App's here)
        self.s.fake.add_user("example-user", user_type="Bot")
        self.s.fake.add_issue(72, author="example-user", labels=("submission",))
        self.s.pr(71, {ALPHA: self.s.edited(ALPHA, set_notes("ok"))}, author=BOT, user_type="Bot",
                  head_ref="compat/issue-72", head_repo="OWNER/REPO")
        d = self.s.judge(71)
        self.assertEqual((d.outcome, d.kind, d.codes()), ("hold", "temporary", ["author-daily-limit"]))

    def test_a1_5_bot_pull_request_from_another_repository_is_not_attributed(self):
        self.s.fake.add_issue(80, author="example-user")
        self.s.fake.add_user("example-user")
        self.s.pr(81, {ALPHA: self.s.edited(ALPHA, set_notes("ok"))}, author=BOT, user_type="Bot",
                  head_ref="compat/issue-80", head_repo="example-other/REPO")
        d = self.s.judge(81, merge=True)
        self.assertEqual((d.outcome, d.kind, d.codes()), ("hold", "owner-review", ["author-unknown"]))
        self.assertEqual(self.s.fake.merged, [])


if __name__ == "__main__":
    unittest.main()
