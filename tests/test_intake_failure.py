"""A form Issue whose pull request cannot be created (docs/operations.md chapter 1).

The contributor gets one comment on the Issue (received, not turned into a pull request yet, the owner has to act)
and the labels hold-owner-review and submission; the run still fails (api-error) with the original error; a re-run
adds no second comment.
"""

import io
import json
import os
import unittest
from unittest import mock

from tests.p2util import Scenario
from tools.compat import automation, forms
from tools.compat.gh import ApiError, GitHub

PULLS = "POST /repos/OWNER/REPO/pulls"
BLOBS = "POST /repos/OWNER/REPO/git/blobs"
DENIED = (403, {"message": "GitHub Actions is not permitted to create or approve pull requests."})


class IntakeFailureTest(unittest.TestCase):
    def setUp(self):
        self.s = Scenario()
        self.s.fake.add_user("example-user")
        defs = forms.definitions(forms.product_ids(self.s.checkout))
        form = [f for f in defs if f["name"] == "support"][0]
        values = {"product": "demo-alpha", "item": "alpha.lit.two", "status": "yes", "source_type": "tested",
                  "version_tested": "V3", "method": "Compiled a small program", "consent": [forms.CONSENT_OPTION]}
        self.issue = self.s.fake.add_issue(70, author="example-user", body=forms.render_body(form, values))
        self.event = {"action": "opened", "issue": self.issue}

    def tearDown(self):
        self.s.close()

    def intake(self):
        """issue_to_pr: the ApiError it raises, or None."""
        try:
            automation.issue_to_pr(self.s.ctx(), json.loads(json.dumps(self.event)))
        except ApiError as e:
            return e
        return None

    def comments(self):
        return [c["body"] for c in self.s.fake.comments.get(70, [])]

    def check_answer(self):
        self.assertEqual(len(self.comments()), 1)
        body = self.comments()[0]
        self.assertTrue(body.startswith(automation.MARKER + "\n"))
        self.assertIn("**Result: received, but not turned into a pull request yet. The owner has to act.**", body)
        self.assertIn("Submission #70.", body)
        self.assertNotIn("example-user", body)                               # no login (D39)
        self.assertIn("- `intake-pull-request-failed`: ", body)
        self.assertIn("Nothing you sent is lost", body)
        self.assertEqual(self.s.labels(70), ["hold-owner-review", "submission"])

    def test_pull_request_creation_refused(self):
        self.s.fake.routes[PULLS] = DENIED
        err = self.intake()
        self.assertIsInstance(err, ApiError)
        self.assertEqual((err.status, err.what), (403, PULLS))
        self.check_answer()
        self.assertEqual(self.pulls_of_the_issue(), [])
        # a re-run while the cause persists: it continues from the branch, fails again; still one comment
        err = self.intake()
        self.assertEqual((err.status, err.what), (403, PULLS))
        self.check_answer()
        self.assertEqual(self.pulls_of_the_issue(), [])

    def pulls_of_the_issue(self):
        return [n for n, p in self.s.fake.pulls.items() if p["head"]["ref"] == "compat/issue-70"]

    def run_main(self):
        path = os.path.join(self.s.scratch, "event.json")
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            json.dump(self.event, f)
        out = io.StringIO()
        gh = GitHub(self.s.fake, "OWNER/REPO", execute=True, out=out)
        with mock.patch.object(automation, "make_github", return_value=(gh, self.s.now)):
            status = automation.main(["issue-to-pr", "--event-file", path, "--checkout", self.s.checkout,
                                      "--scratch", self.s.scratch], out=out)
        return status, out.getvalue()

    def test_rerun_after_the_cause_is_fixed_completes(self):
        self.s.fake.routes[PULLS] = DENIED
        self.assertEqual(self.run_main()[0], 1)                       # 403
        status, out = self.run_main()                                 # 403 again
        self.assertEqual(status, 1)
        self.check_answer()
        branch_sha = self.s.fake.refs["compat/issue-70"]
        del self.s.fake.routes[PULLS]                                 # the owner switches the setting on
        status, out = self.run_main()                                 # and re-runs the intake run
        self.assertEqual(status, 0, out)
        self.assertEqual(len(self.pulls_of_the_issue()), 1)
        self.assertEqual(self.s.fake.refs["compat/issue-70"], branch_sha)   # the existing branch was used
        self.assertEqual(len(self.comments()), 1)
        self.assertTrue(self.comments()[0].startswith(automation.MARKER + "\n**Received. Pull request #"))
        self.assertEqual(self.s.labels(70), ["submission"])           # hold-owner-review removed again
        self.assertEqual(self.s.labels(self.pulls_of_the_issue()[0]), ["hold-retry"])
        # a pull request exists now (open; closed below): a further re-run changes nothing
        self.s.fake.pulls[self.pulls_of_the_issue()[0]]["state"] = "closed"
        n = len(self.s.fake.mutating())
        status, out = self.run_main()
        self.assertEqual((status, len(self.s.fake.mutating())), (0, n))
        self.assertIn('"issue-already-processed"', out)
        self.assertEqual(len(self.pulls_of_the_issue()), 1)

    def test_tampered_branch_is_refused(self):
        # only accounts with write access to the repository (the owner, collaborators) and the workflow token
        # can push to compat/issue-<n>; a commit there that is not the automation's stops the intake
        self.s.fake.routes[PULLS] = DENIED
        self.assertEqual(self.run_main()[0], 1)
        del self.s.fake.routes[PULLS]
        fake = self.s.fake
        old = fake.refs["compat/issue-70"]
        files = fake.tree_files(old)
        files["support/demo-alpha/alpha.json"] = files["support/demo-alpha/alpha.json"] + b" "
        fake.refs["compat/issue-70"] = fake.put_commit(fake.put_tree(files), [old], "pushed by hand")
        status, out = self.run_main()
        self.assertEqual(status, 1)
        self.assertEqual(out.splitlines()[-1].split("\t")[0], "intake-branch-changed")
        self.assertEqual(self.pulls_of_the_issue(), [])
        self.assertEqual(len(self.comments()), 1)
        self.assertIn("- `intake-branch-changed`: ", self.comments()[0])
        self.assertEqual(self.s.labels(70), ["hold-owner-review", "submission"])
        # same message and parent, other content: refused too
        parent = fake.commits[old]["parents"]
        fake.refs["compat/issue-70"] = fake.put_commit(fake.put_tree(files), parent, "Submission from issue #70")
        self.assertEqual(self.run_main()[0], 1)
        self.assertEqual(self.pulls_of_the_issue(), [])

    def test_failure_before_the_branch_twice_gives_one_comment(self):
        self.s.fake.routes[BLOBS] = DENIED
        self.assertEqual(self.intake().status, 403)
        self.assertEqual(self.intake().status, 403)      # the re-run fails again at the same step
        self.check_answer()                               # the one comment was edited, not repeated
        self.assertNotIn("compat/issue-70", self.s.fake.refs)

    def test_failing_comment_does_not_hide_the_first_error(self):
        self.s.fake.routes[PULLS] = DENIED
        self.s.fake.routes["POST /repos/OWNER/REPO/issues/70/comments"] = (500, {"message": "Server Error"})
        err = self.intake()
        self.assertEqual((err.status, err.what), (403, PULLS))
        self.assertEqual(self.comments(), [])
        self.assertIn('"event": "intake-failed-answer-not-written"', self.s.out.getvalue())

    def test_after_a_failure_before_the_branch_the_rerun_builds_it(self):
        self.s.fake.routes[BLOBS] = DENIED
        self.intake()
        del self.s.fake.routes[BLOBS]
        self.assertIsNone(self.intake())
        self.assertEqual(self.s.labels(70), ["submission"])
        self.assertEqual(len(self.comments()), 1)
        self.assertIn("**Received. Pull request #", self.comments()[0])

    def test_exit_status_of_the_command(self):
        self.s.fake.routes[PULLS] = DENIED
        path = os.path.join(self.s.scratch, "event.json")
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            json.dump(self.event, f)
        out = io.StringIO()
        gh = GitHub(self.s.fake, "OWNER/REPO", execute=True, out=out)
        with mock.patch.object(automation, "make_github", return_value=(gh, self.s.now)):
            status = automation.main(["issue-to-pr", "--event-file", path, "--checkout", self.s.checkout,
                                      "--scratch", self.s.scratch], out=out)
        self.assertEqual(status, 1)
        self.assertEqual(out.getvalue().splitlines()[-1].split("\t")[0], "api-error")
        self.check_answer()


if __name__ == "__main__":
    unittest.main()
