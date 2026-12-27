"""Form Issues that intake never processed (docs/operations.md chapter 1, "取り込まれなかったフォームの Issue").

- The sweep takes in an open form Issue (label submission) that shows no sign of intake: no status label, no
  page-proposal label, no comment of the automation, no pull request of its branch (automation.intake_pickup). It
  waits PICKUP_WAIT_MINUTES after the Issue was opened, takes at most PICKUP_MAX per run (the oldest first) and
  says how many were left. A failure is a failed clean-up of the run; the next run tries again.
- A pull request that intake created and could not label is finished by intake run again (issue_to_pr).
- Intake run twice for one Issue (one after the other, or overlapping) makes one pull request, one set of labels and
  one comment.
- The intake workflow started by hand (compat.py issue-to-pr --manual, number in COMPAT_ISSUE_NUMBER) runs the same
  code for an open form Issue and refuses anything else without writing.
- policy/source-hosts.json lists the vendor documentation hosts that the article cites.
"""

import copy
import io
import json
import os
import unittest
from unittest import mock

from tests import helpers
from tests.fakegh import R
from tests.p2util import Scenario
from tools.compat import automation, forms
from tools.compat.gh import ApiError, GitHub
from tools.compat.urls import check_url

BOT = "github-actions[bot]"
ALPHA = "support/demo-alpha/alpha.json"
WORKFLOWS = os.path.join(helpers.REPO, ".github", "workflows")


def support(**kw):
    v = {"product": "demo-alpha", "item": "alpha.lit.two", "status": "yes", "source_type": "tested",
         "version_tested": "V3", "method": "Compiled a small program", "consent": [forms.CONSENT_OPTION]}
    v.update(kw)
    return v


def run_main(s, argv, env=None):
    out = io.StringIO()
    gh = GitHub(s.fake, "OWNER/REPO", execute=True, out=out)
    env = env or {}
    with mock.patch.object(automation, "make_github", return_value=(gh, s.now)), \
            mock.patch.dict(os.environ, {k: v for k, v in env.items() if v is not None}):
        for k in [k for k, v in env.items() if v is None]:
            os.environ.pop(k, None)              # restored by patch.dict
        status = automation.main(argv + ["--checkout", s.checkout, "--scratch", s.scratch], out=out)
    return status, out.getvalue().splitlines()


class Base(unittest.TestCase):
    def setUp(self):
        self.s = Scenario()
        self.fake = self.s.fake

    def tearDown(self):
        self.s.close()

    def form(self, name="support"):
        return [f for f in forms.definitions(forms.product_ids(self.s.checkout)) if f["name"] == name][0]

    def open_issue(self, number, author=None, labels=("submission",), created_at=None, body=None):
        """A form Issue as GitHub stores it when no intake ran: the form's label, no comment, no branch."""
        author = author or "example-u%d" % number
        self.fake.add_user(author)
        issue = self.fake.add_issue(number, author=author, labels=labels,
                                    body=forms.render_body(self.form(), support()) if body is None else body)
        if created_at is not None:
            issue["created_at"] = created_at
        return issue

    def pulls_of(self, n):
        return sorted(k for k, p in self.fake.pulls.items() if p["head"]["ref"] == "compat/issue-%d" % n)

    def comments(self, n):
        return [c["body"] for c in self.fake.comments.get(n, [])]

    def writes(self, start=0):
        return [(m, k.split("?", 1)[0].split(" ", 1)[1]) for m, k, _b in self.fake.calls[start:] if m != "GET"]

    def touching(self, n, start=0):
        """Every call (read or write) about Issue or pull request n after start."""
        return [k for _m, k, _b in self.fake.calls[start:] if "/issues/%d" % n in k or "/pulls/%d" % n in k
                or "compat/issue-%d" % n in k]

    def events(self, name=None):
        out = [json.loads(line) for line in self.s.out.getvalue().splitlines() if line.startswith("{")]
        return [e for e in out if name is None or e.get("event") == name]

    def pickup(self, now=None):
        return automation.intake_pickup(self.s.ctx(now=now))

    def intake(self, n):
        return automation.issue_to_pr(self.s.ctx(), {"action": "opened", "issue": copy.deepcopy(self.fake.issues[n])})


# ---------------------------------------------------------------------------
class SweepPickupTest(Base):
    def test_the_sweep_takes_in_an_issue_that_intake_never_processed(self):
        self.open_issue(70)
        res = automation.sweep(self.s.ctx())
        pulls = self.pulls_of(70)
        self.assertEqual(len(pulls), 1)
        self.assertEqual([e["issue"] for e in self.events("intake-pickup")], [70])
        self.assertEqual(self.events("intake-pickup-summary")[0],
                         {"event": "intake-pickup-summary", "taken": [70], "failed": [], "left": 0, "waiting": 0})
        # the pull request carries hold-retry, so the held window of the same run judged it (merge: queued)
        self.assertEqual(res[pulls[0]].outcome, "merge")
        self.assertEqual(self.s.labels(pulls[0]), ["merge-queued"])
        self.assertEqual(len(self.comments(70)), 1)
        self.assertTrue(self.comments(70)[0].startswith(automation.MARKER + "\n"))
        self.assertEqual(self.s.labels(70), ["submission"])

    def test_a_young_issue_is_left_to_its_own_intake(self):
        # opened 15 minutes before the run: its "opened" intake may still be running
        self.open_issue(70, created_at="2026-11-10T11:45:00Z")
        start = len(self.fake.calls)
        self.assertEqual(self.pickup(), {})
        self.assertEqual(self.touching(70, start), [])
        self.assertEqual(self.events("intake-pickup-summary")[-1]["waiting"], 1)
        # exactly PICKUP_WAIT_MINUTES later it is taken
        later = self.s.now.replace(minute=15)
        self.assertEqual(self.pickup(now=later), {70: "taken"})
        self.assertEqual(len(self.pulls_of(70)), 1)

    def test_bound_per_run_oldest_first_and_the_rest_reported(self):
        for n in range(70, 77):
            self.open_issue(n)
        self.assertEqual(automation.PICKUP_MAX, 5)
        self.assertEqual(self.pickup(), {n: "taken" for n in range(70, 75)})
        self.assertEqual([n for n in range(70, 77) if self.pulls_of(n)], list(range(70, 75)))
        summary = self.events("intake-pickup-summary")[-1]
        self.assertEqual((summary["taken"], summary["left"]), (list(range(70, 75)), 2))
        self.assertEqual(self.pickup(), {75: "taken", 76: "taken"})
        self.assertEqual(self.events("intake-pickup-summary")[-1]["left"], 0)
        self.assertEqual([len(self.pulls_of(n)) for n in range(70, 77)], [1] * 7)

    def test_each_taken_issue_takes_a_position_of_the_run(self):
        for n in range(70, 73):
            self.open_issue(n)
        self.s.pr(5000, {ALPHA: self.s.edited(ALPHA, lambda d: d["statements"]["alpha.lit.one"].update(
            notes="held"))}, author="example-u5000", labels=("hold-retry",))
        with mock.patch.object(automation, "SWEEP_MAX", 3):
            res = automation.sweep(self.s.ctx())
        self.assertEqual([n for n in range(70, 73) if self.pulls_of(n)], [70, 71, 72])
        self.assertNotIn(5000, res)             # 3 positions, all taken by the 3 Issues

    # --- signs that intake has processed an Issue (one test each) --------------------------------------------
    def assert_not_taken(self, n):
        start, said = len(self.fake.calls), len(self.events("intake-pickup"))
        self.assertEqual(self.pickup(), {})
        self.assertEqual(self.writes(start), [])
        self.assertEqual([e for e in self.events("intake-pickup")[said:] if e["issue"] == n], [])
        return start

    def test_sign_a_status_label(self):
        # what intake writes when it holds (form-item-split), rejects, or cannot create the pull request
        for n, extra in ((70, "hold-owner-review"), (71, "rejected"), (72, "hold-retry"), (73, "merge-queued")):
            self.open_issue(n, labels=("submission", extra))
        start = len(self.fake.calls)
        self.assertEqual(self.pickup(), {})
        self.assertEqual(self.writes(start), [])
        for n in range(70, 74):
            self.assertEqual(self.touching(n, start), [], n)       # decided from the list alone

    def test_sign_the_page_proposal_label(self):
        self.open_issue(70, labels=("page-proposal",))
        self.open_issue(71, labels=("page-proposal", "submission"))
        start = self.assert_not_taken(71)
        self.assertEqual(self.touching(70, start) + self.touching(71, start), [])

    def test_sign_a_comment_of_the_automation(self):
        # intake's "Received" comment is there (its pull request is not found by the branch, for example because the
        # branch was renamed): the comment alone is a sign
        self.open_issue(70)
        self.s.ctx().gh.create_comment(70, automation.MARKER + "\n**Received. Pull request #101 was opened and will be "
                                           "judged.**\n")
        start = self.assert_not_taken(70)
        self.assertEqual([k.split("?", 1)[0] for k in self.touching(70, start)],
                         ["GET %s/issues/70/comments" % R])

    def test_a_comment_of_another_account_is_no_sign(self):
        self.open_issue(70)
        self.fake.comments[70] = [{"id": 1, "user": {"login": "example-u70"},
                                   "body": automation.MARKER + "\nWhy is there no answer?"}]
        self.assertEqual(self.pickup(), {70: "taken"})
        self.assertEqual(len(self.pulls_of(70)), 1)

    def test_sign_a_pull_request_of_the_branch(self):
        # an open bot pull request with a status label, and a merged one: both are signs (no comment on the Issue)
        for n, labels, merged in ((70, ("hold-retry",), False), (71, (), True)):
            self.open_issue(n)
            self.s.pr(n + 100, {ALPHA: self.s.edited(ALPHA, lambda d, n=n: d["statements"]["alpha.lit.one"].update(
                notes="from %d" % n))}, author=BOT, user_type="Bot", head_ref="compat/issue-%d" % n,
                head_repo="OWNER/REPO", labels=labels)
            if merged:
                self.fake.pulls[n + 100].update(state="closed", merged=True, merged_at="2026-11-10T10:00:00Z")
        start = len(self.fake.calls)
        self.assertEqual(self.pickup(), {})
        self.assertEqual(self.writes(start), [])

    def test_a_non_form_issue_and_a_pull_request_are_never_taken(self):
        self.open_issue(70, labels=())                                  # no form label
        self.open_issue(71, labels=("review-queue",))
        self.s.pr(72, {ALPHA: self.s.edited(ALPHA, lambda d: d["statements"]["alpha.lit.one"].update(
            notes="pr"))}, author="example-u72", labels=("submission",))  # a pull request with the form label
        start = len(self.fake.calls)
        self.assertEqual(self.pickup(), {})
        self.assertEqual(self.writes(start), [])
        for n in (70, 71, 72):
            self.assertEqual(self.touching(n, start), [], n)
        self.assertEqual(self.events("intake-pickup"), [])
        # also when the list answer holds them (the label of the query is not the only check)
        key = "GET %s/issues?labels=submission&page=1&per_page=100&state=open" % R
        self.fake.answers[key] = [(200, [dict(copy.deepcopy(self.fake.issues[n]), comments=0) for n in (70, 71, 72)],
                                   {})]
        start = len(self.fake.calls)
        self.assertEqual(self.pickup(), {})
        self.assertEqual(self.writes(start), [])
        self.assertEqual(self.events("intake-pickup"), [])

    # --- failures ----------------------------------------------------------------------------------------------
    def test_a_failing_issue_does_not_stop_the_next_and_fails_the_run(self):
        self.open_issue(70)
        self.open_issue(71)
        ref = "GET %s/git/ref/heads/compat/issue-70" % R
        self.fake.answers[ref] = [(500, {"message": "Server Error"}, {})]
        status, lines = run_main(self.s, ["sweep"])
        self.assertEqual(status, 1)
        self.assertEqual(lines[-1].split("\t")[0], "sweep-cleanup-failed")
        events = [json.loads(x) for x in lines if x.startswith("{")]
        failed = [e for e in events if e["event"] == "cleanup-failed"]
        self.assertEqual([(e["number"], e["status"], e["path"]) for e in failed],
                         [(70, 500, R + "/git/ref/heads/compat/issue-70")])
        summary = [e for e in events if e["event"] == "cleanup-failed-summary"]
        self.assertEqual(summary[0]["numbers"], [70])
        pickup = [e for e in events if e["event"] == "intake-pickup-summary"][0]
        self.assertEqual((pickup["taken"], pickup["failed"]), ([71], [70]))
        self.assertEqual((self.pulls_of(70), len(self.pulls_of(71))), ([], 1))
        self.assertEqual(self.comments(70), [])                       # nothing was written: no sign
        # the next run tries it again
        status, _lines = run_main(self.s, ["sweep"])
        self.assertEqual(status, 0)
        self.assertEqual(len(self.pulls_of(70)), 1)

    def test_a_failure_after_intake_answered_is_left_to_the_owner(self):
        # the pull request cannot be created (403): intake writes its answer (comment, hold-owner-review), the run
        # fails; the Issue now has a sign and is not taken again
        self.open_issue(70)
        self.fake.answers["POST %s/pulls" % R] = [(403, {"message": "GitHub Actions is not permitted to create or "
                                                                     "approve pull requests."}, {})]
        self.assertEqual(self.pickup(), {70: "failed"})
        self.assertEqual(self.s.labels(70), ["hold-owner-review", "submission"])
        self.assertIn("- `intake-pull-request-failed`: ", self.comments(70)[0])
        self.assert_not_taken(70)

    def test_after_403_no_further_issue_is_tried(self):
        self.open_issue(70)
        self.open_issue(71)
        self.fake.answers["GET %s/git/ref/heads/compat/issue-70" % R] = [(403, {"message": "rate limit"}, {})]
        start = len(self.fake.calls)
        self.assertEqual(self.pickup(), {70: "failed"})
        self.assertEqual(self.touching(71, start), [])        # no request about the next Issue in this run
        self.assertEqual(self.pickup(), {70: "taken", 71: "taken"})


# ---------------------------------------------------------------------------
class TwiceTest(Base):
    """Intake twice for one Issue: one pull request, one set of labels, one comment."""

    def state(self, n):
        pulls = self.pulls_of(n)
        return (len(pulls), [self.s.labels(p) for p in pulls], self.s.labels(n), len(self.comments(n)))

    def test_one_after_the_other(self):
        self.open_issue(70)
        self.assertEqual(self.pickup(), {70: "taken"})
        first = self.state(70)
        self.assertEqual(first, (1, [["hold-retry"]], ["submission"], 1))
        start = len(self.fake.calls)
        self.assertIsNone(self.intake(70))                     # the "opened" intake that was late
        self.assertEqual(self.writes(start), [])
        self.assertEqual(self.pickup(), {})                    # and the next sweep
        self.assertEqual(self.state(70), first)

    def test_overlapping_runs(self):
        # run A (the "opened" intake) finishes; run B (the sweep's pickup) started before A made the branch: B reads no
        # branch, builds its commit, then GitHub refuses its branch (422, A's exists) and its pull request (422, A's
        # exists for this branch). B writes nothing to the Issue or the pull request.
        self.open_issue(70)
        self.intake(70)
        first = self.state(70)
        self.assertEqual(first, (1, [["hold-retry"]], ["submission"], 1))
        self.fake.answers["GET %s/git/ref/heads/compat/issue-70" % R] = [(404, {"message": "Not Found"}, {})]
        self.fake.answers["POST %s/pulls" % R] = [(422, {"message": "Validation Failed", "errors": [
            {"message": "A pull request already exists for OWNER:compat/issue-70."}]}, {})]
        start = len(self.fake.calls)
        self.assertIsNone(self.intake(70))
        self.assertEqual(self.writes(start), [("POST", R + "/git/blobs"), ("POST", R + "/git/trees"),
                                              ("POST", R + "/git/commits"), ("POST", R + "/git/refs"),
                                              ("POST", R + "/pulls")])
        self.assertEqual(self.state(70), first)
        self.assertIn('"issue-already-processed"', self.s.out.getvalue())

    def test_unlabelled_pull_request_is_finished(self):
        # intake created the pull request and its labelling failed: no status label, no comment on the Issue
        self.open_issue(70)
        self.fake.answers["PUT %s/issues/101/labels" % R] = [(500, {"message": "Server Error"}, {})]
        with self.assertRaises(ApiError):
            self.intake(70)
        self.assertEqual((self.pulls_of(70), self.s.labels(101), self.comments(70)), ([101], [], []))
        res = automation.sweep(self.s.ctx())
        self.assertEqual(self.pulls_of(70), [101])                         # no second pull request
        self.assertEqual([e["pull"] for e in self.events("pull-opened")], [101])
        self.assertEqual(res[101].outcome, "merge")                          # judged in the same run
        self.assertEqual(self.s.labels(101), ["merge-queued"])
        self.assertEqual(len(self.comments(70)), 1)
        # the next sweep does not take it again
        self.assertEqual(self.pickup(), {})


# ---------------------------------------------------------------------------
class ManualEntryTest(Base):
    def manual(self, value):
        return run_main(self.s, ["issue-to-pr", "--manual"], env={"COMPAT_ISSUE_NUMBER": value})

    def test_a_form_issue_gets_the_same_intake_as_opened(self):
        self.open_issue(70)
        with mock.patch.object(automation, "issue_to_pr", wraps=automation.issue_to_pr) as spy:
            status, lines = self.manual("70")
        self.assertEqual(status, 0, lines)
        event = spy.call_args.args[1]
        self.assertEqual((event["action"], event["issue"]["number"]), ("opened", 70))
        manual_writes = self.writes()
        self.assertEqual(len(self.pulls_of(70)), 1)
        self.assertTrue(self.comments(70)[0].startswith(automation.MARKER + "\n**Received. Pull request #"))
        # the same writes as the "opened" intake of the same Issue in a fresh repository
        other = Scenario()
        try:
            other.fake.add_user("example-u70")
            other.fake.add_issue(70, author="example-u70", body=self.fake.issues[70]["body"])
            path = os.path.join(other.scratch, "event.json")
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                json.dump({"action": "opened", "issue": other.fake.issues[70]}, f)
            status, _lines = run_main(other, ["issue-to-pr", "--event-file", path])
            self.assertEqual(status, 0)
            opened_writes = [(m, k.split("?", 1)[0].split(" ", 1)[1]) for m, k, _b in other.fake.calls if m != "GET"]
        finally:
            other.close()
        self.assertEqual(manual_writes, opened_writes)

    def test_a_processed_issue_is_not_processed_again(self):
        self.open_issue(70)
        self.intake(70)
        n = len(self.fake.mutating())
        status, lines = self.manual("70")
        self.assertEqual((status, len(self.fake.mutating())), (0, n))
        self.assertIn('"issue-already-processed"', "\n".join(lines))

    def assert_refused(self, value, code):
        start = len(self.fake.calls)
        status, lines = self.manual(value)
        self.assertEqual(status, 1, (value, lines))
        self.assertEqual(lines[-1].split("\t")[0], code, (value, lines))
        self.assertEqual(self.writes(start), [], value)
        refused = [json.loads(x) for x in lines if x.startswith("{") and json.loads(x)["event"] == "manual-intake-refused"]
        self.assertEqual([e["why"] for e in refused], [code])

    def test_not_a_number(self):
        for value in (None, "", "abc", "0", "-1", "07", "1.0", "1e3", " 70", "70 ", "70\n", "1234567890"):
            self.assert_refused(value, "manual-issue-bad")
        self.assertEqual(self.fake.calls, [])                  # not even a read

    def test_missing_issue(self):
        self.assert_refused("70", "manual-issue-missing")      # 404
        self.fake.answers["GET %s/issues/71" % R] = [(410, {"message": "This issue was deleted"}, {})]
        self.assert_refused("71", "manual-issue-missing")

    def test_a_pull_request(self):
        self.s.pr(72, {ALPHA: self.s.edited(ALPHA, lambda d: d["statements"]["alpha.lit.one"].update(
            notes="pr"))}, author="example-u72", labels=("submission",))
        self.assert_refused("72", "manual-issue-pull-request")

    def test_a_closed_issue(self):
        self.open_issue(70)
        self.fake.issues[70]["state"] = "closed"
        self.assert_refused("70", "manual-issue-closed")

    def test_not_a_form_issue(self):
        self.open_issue(70, labels=())
        self.assert_refused("70", "manual-issue-not-form")
        self.open_issue(71, labels=("review-queue",))
        self.assert_refused("71", "manual-issue-not-form")

    def test_a_page_proposal_is_a_form_issue(self):
        self.open_issue(70, labels=("page-proposal",), body="")
        status, _lines = self.manual("70")
        self.assertEqual(status, 0)
        self.assertEqual(self.pulls_of(70), [])
        self.assertEqual(self.writes(), [])                    # its label is already page-proposal only


# ---------------------------------------------------------------------------
class IntakeWorkflowTest(unittest.TestCase):
    """intake.yml: workflow_dispatch with one required input, the same job (permissions, concurrency group), the
    number passed through env: only."""

    def setUp(self):
        with open(os.path.join(WORKFLOWS, "intake.yml"), encoding="utf-8") as f:
            self.text = f.read()

    def test_triggers_permissions_and_steps(self):
        # read from the text (the tests use the standard library only; the file was also parsed with a YAML
        # library outside the tests)
        on = self.text.split("\non:\n", 1)[1].split("\npermissions:", 1)[0]
        self.assertEqual(on, "  issues:\n    types: [opened]\n  workflow_dispatch:\n    inputs:\n      issue:\n"
                             "        description: \"Number of the form Issue to take in\"\n        required: true\n"
                             "        type: number")
        self.assertIn("\npermissions: {}\njobs:\n  intake:\n", self.text)
        self.assertEqual(self.text.count("\n  intake:\n"), 1)
        self.assertIn("\n    permissions:\n      contents: write\n      pull-requests: write\n      issues: write\n"
                      "      actions: write\n    steps:\n", self.text)
        self.assertEqual(self.text.count("permissions:"), 2)
        self.assertIn("      group: compat-issue-${{ github.event.issue.number || inputs.issue }}\n", self.text)
        steps = self.text.split("\n    steps:\n", 1)[1]
        self.assertTrue(steps.endswith(
            "      - name: Turn the Issue into a pull request\n"
            "        if: github.event_name == 'issues'\n"
            "        env:\n"
            "          GITHUB_TOKEN: ${{ github.token }}\n"
            "        run: python -I -B compat.py issue-to-pr --execute\n"
            "      - name: Take in the Issue named by the owner\n"
            "        if: github.event_name == 'workflow_dispatch'\n"
            "        env:\n"
            "          GITHUB_TOKEN: ${{ github.token }}\n"
            "          COMPAT_ISSUE_NUMBER: ${{ inputs.issue }}\n"
            "        run: python -I -B compat.py issue-to-pr --execute --manual\n"), steps)

    def test_the_input_reaches_the_script_only_through_env(self):
        lines = [ln.strip() for ln in self.text.splitlines()]
        self.assertEqual([ln for ln in lines if "inputs.issue" in ln],
                         ["group: compat-issue-${{ github.event.issue.number || inputs.issue }}",
                          "COMPAT_ISSUE_NUMBER: ${{ inputs.issue }}"])
        self.assertEqual([ln for ln in lines if ln.startswith("run:")],
                         ["run: python -I -B compat.py issue-to-pr --execute",
                          "run: python -I -B compat.py issue-to-pr --execute --manual"])


# ---------------------------------------------------------------------------
class SourceHostsTest(unittest.TestCase):
    """Vendor documentation hosts that the article (the site's manuscripts) cites for a product."""

    CITED = {
        "siemens-step7-tia": [
            "https://docs.tia.siemens.cloud/r/en-us/v21.1/data-types/pointer/pointer-s7-1200-s7-1200-g2-s7-1500",
            "https://docs.tia.siemens.cloud/r/en-us/v21.1/scl-s7-1200-s7-1200-g2-s7-1500/program-control-operations-"
            "s7-1200-s7-1200-g2-s7-1500/goto-jump-s7-1200-s7-1200-g2-s7-1500"],
        "sysmac-studio": [
            "https://files.omron.eu/downloads/latest/manual/en/w501_nj_nx-series_cpu_unit_software_users_manual_en.pdf"],
    }

    def setUp(self):
        self.hosts = helpers.load(os.path.join(helpers.REPO, "policy", "source-hosts.json"))["products"]
        self.max_length = helpers.load(os.path.join(helpers.REPO, "policy", "limits.json"))["url"]["max_length"]

    def test_accepted_for_its_product(self):
        for pid, urls in self.CITED.items():
            for url in urls:
                self.assertIsNone(check_url(url, self.hosts[pid], self.max_length), (pid, url))

    def test_refused_for_another_product(self):
        for pid, urls in self.CITED.items():
            for other in sorted(self.hosts):
                if other == pid:
                    continue
                for url in urls:
                    self.assertEqual(check_url(url, self.hosts[other], self.max_length), "url-host-not-listed",
                                     (pid, other, url))

    def test_only_the_documentation_paths(self):
        self.assertEqual(check_url("https://docs.tia.siemens.cloud/other/page", self.hosts["siemens-step7-tia"],
                                   self.max_length), "url-path-prefix")
        self.assertEqual(check_url("https://files.omron.eu/other/file.pdf", self.hosts["sysmac-studio"],
                                   self.max_length), "url-path-prefix")


if __name__ == "__main__":
    unittest.main()
