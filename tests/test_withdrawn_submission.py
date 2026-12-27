"""A withdrawn Issue-form submission: the sweep closes the automation's pull request (docs/operations.md
chapter 1, CONTRIBUTING.md "Withdrawing a submission").

When the author of a form Issue (or the owner) closes the Issue while the pull request that the automation
opened from it is still open, the sweep closes that pull request with a comment instead of judging it.
These tests hold the rules of that path on the fake GitHub:

- only pull requests of the automation account whose head is <issue_branch_prefix><n> of this repository
  (the rule of collect.resolve_author and of the open-submission count);
- only when GitHub names the Issue's author or the owner as the closer (closed_by); not when another account
  closed it (on GitHub only the author and accounts with triage access can close an Issue), not when the
  automation closed it (after a merge), not when the closer is unknown;
- never as a withdrawal a pull request that a person opened, nor one from a fork (such a pull request can be
  closed only by the per-author open limit, tests/test_automation_limits.py);
- a closed pull request is never reopened, and the path neither judges nor merges;
- only inside the sweep's existing loops (queued and the window of held ones); no new listing; the calls of
  the path are counted below.
"""

import json
import unittest

from tests.p2util import Scenario
from tools.compat import automation

ALPHA = "support/demo-alpha/alpha.json"
BOT = "github-actions[bot]"


def set_notes(text):
    def fn(doc):
        doc["statements"]["alpha.lit.one"]["notes"] = text
    return fn


class WithdrawnTest(unittest.TestCase):
    def setUp(self):
        self.s = Scenario()
        self.fake = self.s.fake

    def tearDown(self):
        self.s.close()

    def bot_pr(self, issue, pull, author="example-user", closed_by="example-user", labels=("hold-retry",),
               state="closed", head_repo="OWNER/REPO", pr_author=BOT):
        """Issue `issue` of `author` and the automation's pull request `pull` built from it."""
        self.fake.add_user(author)
        i = self.fake.add_issue(issue, author=author, state=state)
        if closed_by is not None and state == "closed":
            i["closed_by"] = {"login": closed_by, "type": "Bot" if closed_by.endswith("[bot]") else "User"}
        self.s.pr(pull, {ALPHA: self.s.edited(ALPHA, set_notes("from issue %d" % issue))}, author=pr_author,
                  user_type="Bot" if pr_author == BOT else "User", head_ref="compat/issue-%d" % issue,
                  head_repo=head_repo, labels=labels)
        return i

    def events(self):
        return [json.loads(line) for line in self.s.out.getvalue().splitlines() if line.startswith("{")]

    def assert_closed_only(self, pull, issue):
        fake = self.fake
        self.assertEqual(fake.pulls[pull]["state"], "closed")
        self.assertNotIn("merged", [k for k, v in fake.pulls[pull].items() if v is True])
        self.assertEqual(fake.merged, [])
        mut = [(m, k.split("?", 1)[0], b) for m, k, b in fake.mutating()]
        mine = [c for c in mut if "/pulls/%d" % pull in c[1] or "/issues/%d/" % pull in c[1]]
        # exactly one comment, the close, then the status labels removed (the comment on the Issue is checked
        # below); no merge
        self.assertEqual([c[0] for c in mine], ["POST", "PATCH", "PUT"], mine)
        self.assertEqual(mine[1][2], {"state": "closed"})
        self.assertEqual(mine[2][2], {"labels": []})
        self.assertEqual(self.s.labels(pull), [])
        text = self.s.comment(pull)
        self.assertIn("withdrew this submission by closing Issue #%d" % issue, text)
        self.assertIn("Nothing was merged.", text)
        # the Issue's own comment says the same, and names the Issue as the submission (D12's rule)
        self.assertEqual(self.s.comment(issue), text)
        self.assertIn("Submission #%d (pull request #%d)." % (issue, pull), text)
        # neither judged nor merged: no file list, no merge call, no decision event
        self.assertFalse([k for _m, k, _b in fake.calls if k.split("?")[0].endswith("/pulls/%d/files" % pull)])
        self.assertFalse([c for c in mut if c[1].endswith("/merge")])
        self.assertFalse([e for e in self.events() if e.get("event") == "decision" and e.get("number") == pull])
        self.assertIn({"event": "withdrawn", "issue": issue, "number": pull}, self.events())
        # the branch is kept
        self.assertFalse([c for c in mut if "/git/refs" in c[1]])

    def test_author_closing_the_issue_closes_the_held_pull_request(self):
        self.bot_pr(10, 11)
        res = automation.sweep(self.s.ctx())
        self.assertEqual(res, {11: automation.WITHDRAWN})
        self.assert_closed_only(11, 10)

    def test_queued_pull_request_is_closed_instead_of_merged(self):
        self.bot_pr(10, 11, labels=("merge-queued",))
        res = automation.sweep(self.s.ctx())
        self.assertEqual(res, {11: automation.WITHDRAWN})
        self.assert_closed_only(11, 10)

    def test_owner_closing_the_issue_closes_it_too(self):
        self.bot_pr(10, 11, closed_by="OWNER")
        self.assertEqual(automation.sweep(self.s.ctx()), {11: automation.WITHDRAWN})
        self.assert_closed_only(11, 10)

    def test_closer_name_compared_without_case(self):
        self.bot_pr(10, 11, closed_by="Example-User")
        self.assertEqual(automation.sweep(self.s.ctx()), {11: automation.WITHDRAWN})

    def test_another_account_cannot_withdraw_someone_elses_submission(self):
        # On GitHub only the Issue's author and accounts with triage (or higher) access can close an Issue, so
        # an outsider cannot close it at all; an account that could (a collaborator) does not count either.
        self.bot_pr(10, 11, closed_by="example-other")
        res = automation.sweep(self.s.ctx())
        self.assertEqual(res[11].outcome, "merge")              # judged as before (promoted to merge-queued)
        self.assertEqual(self.fake.pulls[11]["state"], "open")
        self.assertFalse([e for e in self.events() if e.get("event") == "withdrawn"])

    def test_issue_closed_by_the_automation_or_by_an_unknown_closer_is_not_a_withdrawal(self):
        self.bot_pr(10, 11, closed_by=BOT)
        self.bot_pr(20, 21, closed_by=None, author="example-u20")
        res = automation.sweep(self.s.ctx())
        self.assertEqual(sorted(res), [11, 21])
        self.assertNotIn(automation.WITHDRAWN, res.values())
        self.assertEqual([self.fake.pulls[n]["state"] for n in (11, 21)], ["open", "open"])

    def test_open_issue_is_not_a_withdrawal(self):
        self.bot_pr(10, 11, state="open")
        res = automation.sweep(self.s.ctx())
        self.assertEqual(res[11].outcome, "merge")
        self.assertEqual(self.fake.pulls[11]["state"], "open")

    def test_pull_request_opened_by_a_person_is_not_closed_as_withdrawn(self):
        # same head branch name in this repository, but opened by a person: judged as that person's submission
        self.fake.add_user("example-maint")
        self.bot_pr(10, 11, pr_author="example-maint")
        res = automation.sweep(self.s.ctx())
        self.assertNotEqual(res[11], automation.WITHDRAWN)
        self.assertEqual(self.fake.pulls[11]["state"], "open")

    def test_pull_request_from_a_fork_is_not_closed_as_withdrawn(self):
        self.bot_pr(10, 11, head_repo="example-user/REPO")
        res = automation.sweep(self.s.ctx())
        self.assertNotEqual(res[11], automation.WITHDRAWN)
        self.assertEqual(self.fake.pulls[11]["state"], "open")

    def test_a_closed_pull_request_is_not_reopened(self):
        issue = self.bot_pr(10, 11)
        automation.sweep(self.s.ctx())
        self.assertEqual(self.fake.pulls[11]["state"], "closed")
        issue["state"] = "open"                                    # the author reopens the Issue
        issue.pop("closed_by")
        before = len(self.fake.calls)
        self.assertEqual(automation.sweep(self.s.ctx()), {})       # closed pull requests are not listed
        self.assertFalse([c for c in self.fake.calls[before:] if c[0] != "GET"])
        self.assertFalse([c for c in self.fake.mutating() if isinstance(c[2], dict) and c[2].get("state") == "open"])
        self.assertEqual(self.fake.pulls[11]["state"], "closed")

    def test_only_the_sweep_closes_judge_pr_alone_judges_as_before(self):
        self.bot_pr(10, 11)
        d = self.s.judge(11)
        self.assertEqual(d.outcome, "merge")
        self.assertEqual(self.fake.pulls[11]["state"], "open")

    def test_calls_of_the_path(self):
        """Measured calls for one withdrawn pull request: the reads the judgment makes first anyway (pull
        request, Issue), then the automation's comment lookup and the comment on the pull request and on the
        Issue, the close and the removal of the status label (the Issue had none). A judgment of the
        same pull request with the Issue open makes many more; a pull request whose Issue is not withdrawn
        makes exactly the calls it made before (closed_by comes with the Issue the judgment reads)."""
        self.bot_pr(10, 11)
        start = len(self.fake.calls)
        automation.sweep(self.s.ctx())
        got = [(m, k.split("?", 1)[0].split(" ", 1)[1]) for m, k, _b in self.fake.calls[start:]]
        self.assertEqual(got, [
            ("GET", "/repos/OWNER/REPO/issues"),                    # closed pull requests still merge-queued
            ("GET", "/repos/OWNER/REPO/issues"),                    # open Issues labelled rejected
            ("GET", "/repos/OWNER/REPO/issues"),                    # open Issues labelled submission (pickup)
            ("GET", "/repos/OWNER/REPO/issues"),                    # the sweep's three label listings
            ("GET", "/repos/OWNER/REPO/issues"),
            ("GET", "/repos/OWNER/REPO/issues"),
            ("GET", "/repos/OWNER/REPO/issues/11/comments"),        # last_judged (window order), as before
            ("GET", "/repos/OWNER/REPO/pulls/11"),                  # judge_pr: the pull request, as before
            ("GET", "/repos/OWNER/REPO/issues/10"),                 # resolve_author: the Issue, as before
            ("GET", "/repos/OWNER/REPO/issues/11/comments"),        # added: the automation's comment (upsert)
            ("POST", "/repos/OWNER/REPO/issues/11/comments"),       # added: the comment
            ("GET", "/repos/OWNER/REPO/issues/10/comments"),        # added: the Issue's comment (upsert)
            ("POST", "/repos/OWNER/REPO/issues/10/comments"),       # added: the comment on the Issue
            ("PATCH", "/repos/OWNER/REPO/pulls/11"),                # added: the close
            ("PUT", "/repos/OWNER/REPO/issues/11/labels"),          # added: the status label removed
        ])
        withdrawn_calls = len(self.fake.calls) - start
        other = Scenario()
        try:
            other.fake.add_user("example-user")
            other.fake.add_issue(10, author="example-user", state="open")
            other.pr(11, {ALPHA: other.edited(ALPHA, set_notes("from issue 10"))}, author=BOT, user_type="Bot",
                     head_ref="compat/issue-10", head_repo="OWNER/REPO", labels=("hold-retry",))
            start = len(other.fake.calls)
            automation.sweep(other.ctx())
            judged_calls = len(other.fake.calls) - start
        finally:
            other.close()
        self.assertEqual(withdrawn_calls, 15)
        self.assertGreater(judged_calls, withdrawn_calls)


class SwitchedOffTest(unittest.TestCase):
    """Automatic merging switched off (policy/automerge.json enabled false): docs/operations.md chapter 1 says
    nothing is closed automatically except a pull request still labelled hold-temporary or hold-retry."""

    def setUp(self):
        self.s = Scenario(policy={"automerge": lambda d: d.update(enabled=False)})
        self.fake = self.s.fake

    def tearDown(self):
        self.s.close()

    bot_pr = WithdrawnTest.bot_pr

    def test_unlabelled_pull_request_is_not_examined_and_stays_open(self):
        self.bot_pr(10, 11, labels=())
        self.assertEqual(automation.sweep(self.s.ctx()), {})
        self.assertEqual(self.fake.pulls[11]["state"], "open")

    def test_first_judgment_holds_it_and_it_stays_open(self):
        self.bot_pr(10, 11, labels=())
        d = self.s.judge(11)                                     # judge-pr, the first judgment
        self.assertEqual((d.outcome, d.kind, d.codes()), ("hold", "halted", ["halted-switch"]))
        self.assertEqual(self.s.labels(11), ["hold-halted"])
        self.assertEqual(self.fake.pulls[11]["state"], "open")
        self.assertEqual(automation.sweep(self.s.ctx()), {})       # hold-halted is not swept
        self.assertEqual(self.fake.pulls[11]["state"], "open")

    def test_pull_request_still_labelled_hold_retry_or_temporary_is_closed(self):
        self.bot_pr(10, 11, labels=("hold-retry",))              # intake's label, or left by a stopped judgment
        self.bot_pr(20, 21, author="example-u20", closed_by="example-u20", labels=("hold-temporary",))
        res = automation.sweep(self.s.ctx())
        self.assertEqual(res, {11: automation.WITHDRAWN, 21: automation.WITHDRAWN})
        self.assertEqual([self.fake.pulls[n]["state"] for n in (11, 21)], ["closed", "closed"])
        self.assertEqual(self.fake.merged, [])


if __name__ == "__main__":
    unittest.main()
