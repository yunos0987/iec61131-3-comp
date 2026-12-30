"""A form Issue that the automation rejects is closed by the automation.

- Intake (issue_to_pr): a form Issue that cannot become a submission (every forms.FormError reason) gets the
  rejection comment (it says that the Issue was closed and that the form can be submitted again as a new Issue,
  and ends with the digest of the body it read), the labels rejected and submission, and is then closed. A hold
  (an old item id that was split) and a page proposal are not closed.
- Judgment of an Issue-route submission (judge_pr): a rejection of the automation's pull request writes the same
  kind of comment on both, closes the Issue first, then the pull request, then replaces the status labels by
  rejected on both; the branch is kept. A pull request opened by a person and rejected stays open.
- A bot-closed Issue is no withdrawal and no open submission: the account's next submission is accepted.
- A rejected Issue that its contributor opens again counts as an open submission again; the sweep leaves it open.
- The sweep closes a form Issue whose rejection by intake was not closed (finish_rejected_issues), and nothing
  else: not a held submission's Issue, not a page proposal, not an Issue edited after the rejection, not an Issue
  whose automation comment is not intake's rejection.
"""

import copy
import io
import json
import os
import unittest
from unittest import mock

from tests.fakegh import R, read_dir
from tests.p2util import Scenario, limited
from tools.compat import automation, edit, forms
from tools.compat.gh import ApiError, GitHub

BOT = "github-actions[bot]"
ALPHA = "support/demo-alpha/alpha.json"
SPLIT_ITEM = "beta.obj.make"


def support(item="alpha.lit.two", version_tested="V3", **kw):
    v = {"product": "demo-alpha", "item": item, "status": "yes", "source_type": "tested",
         "version_tested": version_tested, "method": "Compiled a small program", "consent": [forms.CONSENT_OPTION]}
    v.update(kw)
    return v


def run_main(s, argv):
    out = io.StringIO()
    gh = GitHub(s.fake, "OWNER/REPO", execute=True, out=out)
    with mock.patch.object(automation, "make_github", return_value=(gh, s.now)):
        status = automation.main(argv + ["--checkout", s.checkout, "--scratch", s.scratch], out=out)
    return status, out.getvalue().splitlines()


class Base(unittest.TestCase):
    policy = None

    def setUp(self):
        self.s = Scenario(policy=self.policy)
        self.fake = self.s.fake

    def tearDown(self):
        self.s.close()

    def form(self, name):
        return [f for f in forms.definitions(forms.product_ids(self.s.checkout)) if f["name"] == name][0]

    def open_issue(self, number, author, body, labels=("submission",)):
        self.fake.add_user(author)
        return self.fake.add_issue(number, author=author, body=body, labels=labels)

    def intake(self, number):
        return automation.issue_to_pr(self.s.ctx(), {"action": "opened", "issue": copy.deepcopy(
            self.fake.issues[number])})

    def submit(self, number, author, values, form="support"):
        """A form Issue turned into a pull request by intake; returns the pull request number or None."""
        self.open_issue(number, author, forms.render_body(self.form(form), values))
        self.intake(number)
        return self.pull_of(number)

    def pull_of(self, issue):
        found = [n for n, p in self.fake.pulls.items() if p["head"]["ref"] == "compat/issue-%d" % issue]
        return found[0] if found else None

    def state(self, n):
        return self.fake.issues[n].get("state", "open")

    def closer(self, n):
        return (self.fake.issues[n].get("closed_by") or {}).get("login")

    def comments(self, n):
        return [c["body"] for c in self.fake.comments.get(n, [])]

    def writes(self, start=0, number=None):
        out = [(m, k.split("?", 1)[0].split(" ", 1)[1]) for m, k, _b in self.fake.calls[start:] if m != "GET"]
        if number is None:
            return out
        return [w for w in out if "/issues/%d" % number in w[1] or "/pulls/%d" % number in w[1]
                or w[1].endswith("/%d/comments" % number)]

    def events(self, name=None):
        out = [json.loads(line) for line in self.s.out.getvalue().splitlines() if line.startswith("{")]
        return [e for e in out if name is None or e.get("event") == name]

    def sweep(self):
        return automation.sweep(self.s.ctx())


# ---------------------------------------------------------------------------
def _limit_items(doc):
    """Two behaviour items with the choice fixed_limit, one marked limit_range (tests/test_d30_contributor_effort.py),
    so that the support form can be refused for a bad number of a limit and for a number on a range item."""
    from tests.test_d30_contributor_effort import LIMIT_ITEM, RANGE_ITEM
    doc["items"] += [dict(LIMIT_ITEM), dict(RANGE_ITEM)]


class IntakeRejectionTest(Base):
    """[C1] every intake rejection reason: comment, labels, Issue closed by the automation, no pull request."""

    def setUp(self):
        self.s = Scenario(policy=self.policy, edits={"items/alpha.json": _limit_items})
        self.fake = self.s.fake

    def bodies(self):
        """{reason code: body that intake rejects with exactly that code}; one entry per code of forms.R."""
        sup, item, new = (self.form(n) for n in ("support", "item", "new-product"))
        good = forms.render_body(sup, support())
        item_values = {"item": "zzz.new_one", "kind": "feature", "basis": "standard", "title": "t", "title_en": "t",
                       "page": "index", "section": "alpha.lit", "consent": [forms.CONSENT_OPTION]}
        return {
            "form-unknown": None,                                          # an Issue made without a body
            "form-heading-in-value": forms.render_body(sup, support(notes="x\n### Product / 製品\ny")),
            "form-unexpected-text": "Some words before the form.\n\n" + good,
            "form-required-missing": forms.render_body(sup, support(product="")),
            "form-bad-choice": forms.render_body(sup, support(status="maybe")),
            # only a dropdown answer with a line break is refused now (a one-line input takes it as a space)
            "form-value-multiline": forms.render_body(sup, support(status="yes\nno")),
            "form-value-too-long": forms.render_body(sup, support(notes="x" * (forms.TEXTAREA_MAX + 1))),
            "form-consent-missing": forms.render_body(sup, support(consent=[])),
            "form-bad-value": forms.render_body(sup, support(product="Demo!")),
            "form-bad-limit": forms.render_body(sup, support(item="alpha.lit.max_len", status="",
                                                             value="fixed_limit=lots")),
            "limit-on-range-item": forms.render_body(sup, support(item="alpha.lit.range", status="",
                                                                  value="fixed_limit=255")),
            # neither the name of a choice nor what the site shows for one
            "value-not-in-choices": forms.render_body(sup, support(item="alpha.lit.max_len", status="",
                                                                   value="無制限")),
            # an interface alone, for an item this product has no answer to
            "interface-without-answer": forms.render_body(sup, support(item="alpha.lit.max_len", status="", value="",
                                                                       notes="", interface="f(x: int): int")),
            "form-unknown-product": forms.render_body(sup, support(product="demo-zzz")),
            "form-unknown-item": forms.render_body(sup, support(item="alpha.zzz.none")),
            "form-unknown-area": forms.render_body(item, item_values),
            "form-product-exists": forms.render_body(new, {"product": "demo-alpha", "vendor": "v", "name": "n",
                                                           "short_name": "s", "consent": [forms.CONSENT_OPTION]}),
            "form-no-usable-line": forms.render_body(self.form("answers"), {
                "product": "demo-alpha", "source_type": "tested", "version_tested": "V3", "method": "m",
                "lines": "alpha.zzz.none yes\nalpha.lit.two maybe", "consent": [forms.CONSENT_OPTION]}),
            "form-lines-too-long": forms.render_body(self.form("answers"), {
                "product": "demo-alpha", "source_type": "tested", "version_tested": "V3", "method": "m",
                "lines": "alpha.lit.one yes\n" * 3334, "consent": [forms.CONSENT_OPTION]}),
        }

    def test_the_cases_cover_every_rejection_code_of_the_forms(self):
        # forms.R lists every code that forms.FormError carries (parse_body and build_change); issue_to_pr
        # rejects in one place, the except forms.FormError branch
        self.assertEqual(sorted(self.bodies()), sorted(forms.R))

    def test_every_reason_comment_labels_close_and_nothing_else(self):
        for k, (reason, body) in enumerate(sorted(self.bodies().items())):
            n = 200 + k
            with self.subTest(reason=reason):
                self.open_issue(n, "example-u%d" % n, body)
                start = len(self.fake.calls)
                d = self.intake(n)
                self.assertEqual(d.outcome, "reject")
                self.assertIn(reason, d.codes())
                text = self.comments(n)
                self.assertEqual(len(text), 1)
                self.assertTrue(text[0].startswith(automation.MARKER + "\n**Result: rejected. This Issue was closed. "
                                                   "To submit a corrected version, correct what the reasons below "
                                                   "name, then submit the form again as a new Issue.**\n"))
                self.assertIn("- `%s`" % reason, text[0])
                self.assertNotIn("first close", text[0])
                self.assertTrue(text[0].endswith(automation.body_line(body)))
                self.assertEqual(self.s.labels(n), ["rejected", "submission"])
                self.assertEqual(self.state(n), "closed")
                self.assertEqual(self.closer(n), BOT)
                self.assertIsNone(self.pull_of(n))
                self.assertNotIn("compat/issue-%d" % n, self.fake.refs)
                self.assertEqual(self.writes(start), [("POST", R + "/issues/%d/comments" % n),
                                                      ("PUT", R + "/issues/%d/labels" % n),
                                                      ("PATCH", R + "/issues/%d" % n)])
                self.assertEqual(self.fake.calls[-1][2], {"state": "closed"})

    def test_heading_injected_into_one_value(self):
        # a parse error inside one field ("#### ..." in a value): the same answer
        body = forms.render_body(self.form("support"), support(notes="x\n#### not a heading\ny"))
        self.open_issue(30, "example-u30", body)
        d = self.intake(30)
        self.assertEqual(d.codes(), ["form-heading-in-value"])
        self.assertEqual((self.state(30), self.closer(30)), ("closed", BOT))

    def test_held_form_issue_is_not_closed(self):
        # [C7] only a rejection closes: an old item id that was split is a hold for the owner
        self.assertEqual(edit.split_item(self.s.checkout, SPLIT_ITEM, ["beta.obj.make_class", "beta.obj.make_block"]),
                         [])
        self.fake.set_main(read_dir(self.s.checkout))
        self.open_issue(31, "example-u31", forms.render_body(self.form("support"), support(
            product="demo-beta", item=SPLIT_ITEM, version_tested="2.0")))
        d = self.intake(31)
        self.assertEqual((d.outcome, d.codes()), ("hold", ["form-item-split"]))
        self.assertEqual(self.state(31), "open")
        self.assertEqual(self.s.labels(31), ["hold-owner-review", "submission"])
        self.assertFalse([w for w in self.writes() if w[0] == "PATCH"])

    def test_page_proposal_is_not_closed(self):
        page = self.form("page")
        body = forms.render_body(page, {"page": "index", "kind": page["fields"][2]["options"][0],
                                        "proposal": "p", "reason": "r"})
        self.open_issue(32, "example-u32", body, labels=("page-proposal",))
        self.assertIsNone(self.intake(32))
        self.assertEqual(self.state(32), "open")
        self.assertEqual(self.comments(32), [])

    def test_received_form_issue_is_not_closed(self):
        n = self.submit(33, "example-u33", support())
        self.assertIsNotNone(n)
        self.assertEqual(self.state(33), "open")


class IntakeWhileStoppedTest(Base):
    """[C7] intake does not read the switch or the halt Issue (it never did): while automatic merging is switched
    off or halted, a form Issue is rejected, commented and labelled as before, and now also closed."""

    policy = {"automerge": lambda d: d.update(enabled=False)}

    def test_switched_off_and_halted(self):
        self.fake.add_issue(900, author="OWNER", labels=("automerge-halted",))
        self.open_issue(34, "example-u34", None)
        d = self.intake(34)
        self.assertEqual(d.codes(), ["form-unknown"])
        self.assertEqual((self.state(34), self.closer(34)), ("closed", BOT))
        self.assertEqual(self.s.labels(34), ["rejected", "submission"])


# ---------------------------------------------------------------------------
class JudgmentRejectionTest(Base):
    """[C2] an Issue-route submission rejected by the rules is closed with its Issue; a person's stays open."""

    def test_rejected_by_validation(self):
        p = self.submit(40, "example-u40", support(version_added="V99"))
        start = len(self.fake.calls)
        res = self.sweep()
        self.assertEqual((res[p].outcome, res[p].row, res[p].codes()), ("reject", 2, ["ref-unknown-version"]))
        for n in (40, p):
            self.assertEqual(self.state(n), "closed", n)
            body = self.comments(n)
            self.assertEqual(len(body), 1, n)
            self.assertIn("**Result: rejected. Issue #40 and pull request #%d were closed. To submit a corrected "
                          "version, correct what the reasons below name, then submit the form again as a new "
                          "Issue.**" % p, body[0])
            self.assertIn("Submission #40 (pull request #%d)." % p, body[0])
            self.assertNotIn("example-u40", body[0])                          # no login (D39)
            self.assertNotIn("first close", body[0])
        self.assertEqual(self.closer(40), BOT)
        self.assertEqual(self.fake.pulls[p]["state"], "closed")
        self.assertEqual(self.s.labels(p), ["rejected"])                 # hold-retry of intake removed
        self.assertEqual(self.s.labels(40), ["rejected", "submission"])
        self.assertIn("compat/issue-40", self.fake.refs)                 # branch kept
        patches = [w[1] for w in self.writes(start) if w[0] == "PATCH" and not w[1].startswith(R + "/issues/comm")]
        self.assertEqual(patches, [R + "/issues/40", R + "/pulls/%d" % p])     # the Issue first
        writes = self.writes(start)
        self.assertLess(writes.index(("PATCH", R + "/pulls/%d" % p)),
                        writes.index(("PUT", R + "/issues/%d/labels" % p)))     # the labels last
        self.assertEqual([e["issue"] for e in self.events("closed-rejected")], [40])

    def test_rejected_by_the_denylist(self):
        p = self.submit(41, "example-u41", support())
        self.s.policy["denylist"]["logins"].append("example-u41")
        res = self.sweep()
        self.assertEqual((res[p].row, res[p].codes()), (1, ["author-denylisted"]))
        self.assertEqual((self.state(41), self.fake.pulls[p]["state"]), ("closed", "closed"))
        self.assertEqual(self.s.labels(p), ["rejected"])

    def test_rejected_while_switched_off(self):
        # [C7] the judgment rejects with the cheap rule-1 checks before the halt (rule 3) and writes the rejection
        # while switched off, as before; the close follows it
        p = self.submit(42, "example-u42", support())
        self.s.policy["denylist"]["logins"].append("example-u42")
        self.s.policy["automerge"]["enabled"] = False
        res = self.sweep()
        self.assertEqual(res[p].codes(), ["author-denylisted"])
        self.assertEqual((self.state(42), self.fake.pulls[p]["state"]), ("closed", "closed"))

    def test_held_issue_route_submission_stays_open(self):
        p = self.submit(43, "example-u43", support())
        self.s.policy["automerge"]["enabled"] = False
        res = self.sweep()
        self.assertEqual(res[p].codes(), ["halted-switch"])
        self.assertEqual((self.state(43), self.fake.pulls[p]["state"]), ("open", "open"))

    def test_person_pull_request_with_the_same_defect_stays_open(self):
        # [C7] Issue route only: the same rejected statement from a person's pull request
        self.submit(44, "example-u44", support(version_added="V99"))
        same = self.fake.tree_files(self.fake.refs["compat/issue-44"])[ALPHA]
        self.s.pr(45, {ALPHA: same}, author="example-u45")
        d = self.s.judge(45)
        self.assertEqual(d.codes(), ["ref-unknown-version"])
        self.assertEqual(self.fake.pulls[45]["state"], "open")
        self.assertEqual(self.s.labels(45), ["rejected"])
        self.assertIn("Result: rejected. Push a corrected version (or open a new Issue) to be judged again.",
                      self.s.comment(45))
        self.assertFalse([w for w in self.writes() if w[0] == "PATCH" and w[1].endswith("/45")])

    def test_failed_pull_request_close_is_finished_by_the_next_sweep(self):
        # stop point: Issue closed, the close of the pull request fails -> the pull request keeps hold-retry
        p = self.submit(46, "example-u46", support(version_added="V99"))
        self.fake.answers["PATCH %s/pulls/%d" % (R, p)] = [(500, {"message": "Server Error"}, {})]
        with self.assertRaises(ApiError):
            self.sweep()
        self.assertEqual((self.state(46), self.fake.pulls[p]["state"]), ("closed", "open"))
        self.assertEqual(self.s.labels(p), ["hold-retry"])
        res = self.sweep()
        self.assertEqual(res[p].outcome, "reject")
        self.assertEqual(self.fake.pulls[p]["state"], "closed")
        self.assertEqual((self.s.labels(p), self.s.labels(46)), (["rejected"], ["rejected", "submission"]))
        self.assertEqual((len(self.comments(p)), len(self.comments(46))), (1, 1))
        self.assertEqual(self.events("withdrawn"), [])

    def test_failed_issue_close_closes_nothing_and_the_next_sweep_finishes(self):
        p = self.submit(47, "example-u47", support(version_added="V99"))
        self.fake.answers["PATCH %s/issues/47" % R] = [(500, {"message": "Server Error"}, {})]
        with self.assertRaises(ApiError):
            self.sweep()
        self.assertEqual((self.state(47), self.fake.pulls[p]["state"]), ("open", "open"))
        self.assertEqual(self.s.labels(p), ["hold-retry"])
        self.assertIn("were closed", self.comments(47)[0])         # the comment is ahead of the state
        self.sweep()
        self.assertEqual((self.state(47), self.fake.pulls[p]["state"]), ("closed", "closed"))
        self.assertEqual((len(self.comments(p)), len(self.comments(47))), (1, 1))


# ---------------------------------------------------------------------------
class NextSubmissionTest(Base):
    """[C3] [C4] after a rejection the same account's next valid submission is accepted and merged. The accounts
    have the open limit (p2util.limited; for a person's account, type User, it does not apply), so that what the
    rejection leaves open or closed is counted."""
    policy = limited()

    def assert_next_merges(self, issue, author):
        p = self.submit(issue, author, support(item="alpha.lit.two", notes="second try"))
        first = self.sweep()
        self.assertEqual(first[p].outcome, "merge", first[p].codes())
        self.sweep()
        self.assertIn(p, self.fake.merged)
        self.assertEqual(self.events("closed-open-limit"), [])

    def test_after_an_intake_rejection(self):
        self.open_issue(50, "example-u50", None)
        self.intake(50)
        self.assertEqual(self.state(50), "closed")
        self.assert_next_merges(51, "example-u50")

    def test_after_a_judgment_rejection(self):
        p = self.submit(52, "example-u52", support(version_added="V99"))
        self.assertEqual(self.sweep()[p].outcome, "reject")
        self.assert_next_merges(53, "example-u52")

    def test_the_next_sweep_writes_nothing_and_withdraws_nothing(self):
        # [C4] a bot-closed rejected Issue (intake and judgment) is no withdrawal and is not looked at again
        self.open_issue(54, "example-u54", None)
        self.intake(54)
        p = self.submit(55, "example-u55", support(version_added="V99"))
        self.sweep()
        start = len(self.fake.calls)
        self.assertEqual(self.sweep(), {})
        self.assertEqual(self.writes(start), [])
        self.assertEqual(self.events("withdrawn"), [])
        self.assertEqual((len(self.comments(54)), len(self.comments(55)), len(self.comments(p))), (1, 1, 1))

    def test_reopened_rejected_issue_counts_as_open_again(self):
        # [C4] design 5: intake does not run on "reopened"; the reopened Issue is an open submission again, so the
        # next submission is closed by the one-open-submission rule with a comment naming it, and the sweep does
        # not close the reopened Issue again
        self.open_issue(56, "example-u56", None)
        self.intake(56)
        self.s.ctx().gh.update_issue(56, state="open")           # the contributor reopens it
        self.assertEqual(self.fake.issues[56]["state_reason"], "reopened")
        ignored = automation.issue_to_pr(self.s.ctx(), {"action": "reopened", "issue": self.fake.issues[56]})
        self.assertIsNone(ignored)
        p = self.submit(57, "example-u56", support())
        start = len(self.fake.calls)
        self.sweep()
        self.assertEqual(self.state(56), "open")
        self.assertEqual((self.state(57), self.fake.pulls[p]["state"]), ("closed", "closed"))
        self.assertIn("Open submission of this account: #56.", self.comments(57)[0])
        self.assertEqual(self.events("rejected-issue-closed"), [])
        self.assertEqual(self.writes(start, 56), [])


# ---------------------------------------------------------------------------
class SweepCompletionTest(Base):
    """[C5] design 6: the close of intake fails after the comment (and the labels); the sweep finishes it, and only
    for a form Issue that intake rejected."""

    def rejected_unclosed(self, n, body=None, author=None):
        """A form Issue rejected by intake whose close failed: the run ends with api-error."""
        self.open_issue(n, author or "example-u%d" % n, body)
        self.fake.answers["PATCH %s/issues/%d" % (R, n)] = [(500, {"message": "Server Error"}, {})]
        status, lines = run_main(self.s, ["issue-to-pr", "--event-file", self.event_file(n)])
        self.assertEqual(status, 1)
        self.assertEqual(lines[-1].split("\t")[0], "api-error")
        self.assertEqual(json.loads(lines[-2])["path"], R + "/issues/%d" % n)
        self.assertEqual(self.state(n), "open")
        self.assertEqual(self.s.labels(n), ["rejected", "submission"])
        self.assertIn("This Issue was closed.", self.comments(n)[0])

    def event_file(self, n):
        path = os.path.join(self.s.scratch, "event-%d.json" % n)
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"action": "opened", "issue": self.fake.issues[n]}, f)
        return path

    def assert_left_open(self, n, why):
        start = len(self.fake.calls)
        res = self.sweep()
        self.assertEqual(self.state(n), "open")
        self.assertFalse([w for w in self.writes(start) if w[1] == R + "/issues/%d" % n])
        self.assertEqual([e["why"] for e in self.events("rejected-issue-left-open") if e["issue"] == n], [why])
        return res

    def test_failed_close_is_finished_by_the_next_sweep(self):
        self.rejected_unclosed(60)
        start = len(self.fake.calls)
        self.sweep()
        self.assertEqual((self.state(60), self.closer(60)), ("closed", BOT))
        self.assertEqual(self.writes(start), [("PATCH", R + "/issues/60")])     # no further comment, same labels
        self.assertEqual(self.s.labels(60), ["rejected", "submission"])
        self.assertEqual(len(self.comments(60)), 1)
        self.assertEqual([e["issue"] for e in self.events("rejected-issue-closed")], [60])
        start = len(self.fake.calls)
        self.sweep()
        self.assertEqual(self.writes(start), [])

    def test_failed_close_and_the_next_submission(self):
        # the failed close leaves an open submission; the sweep closes it before it judges, so the next
        # submission of the account is not closed by the one-open-submission rule
        self.rejected_unclosed(61, author="example-u61")
        p = self.submit(62, "example-u61", support())
        res = self.sweep()
        self.assertEqual(self.state(61), "closed")
        self.assertEqual(res[p].outcome, "merge")

    def test_failed_label_write_leaves_it_for_the_owner(self):
        # stop point: the comment is written, the label write fails: no label rejected, so the sweep does not
        # look at it (the run of intake is red; the owner runs it again)
        self.open_issue(63, "example-u63", None)
        self.fake.answers["PUT %s/issues/63/labels" % R] = [(500, {"message": "Server Error"}, {})]
        with self.assertRaises(ApiError):
            self.intake(63)
        self.assertEqual(self.s.labels(63), ["submission"])
        self.sweep()
        self.assertEqual(self.state(63), "open")
        self.intake(63)                                          # the owner re-runs the intake job
        self.assertEqual((self.state(63), len(self.comments(63))), ("closed", 1))

    def test_bounded_and_a_position_each(self):
        for n in range(70, 77):
            self.rejected_unclosed(n)
        self.s.pr(5000, {ALPHA: self.s.edited(ALPHA, lambda d: d["statements"]["alpha.lit.one"].update(
            notes="held"))}, author="example-u5000", labels=("hold-retry",))
        with mock.patch.object(automation, "SWEEP_MAX", 5):
            res = self.sweep()
        self.assertEqual([n for n in range(70, 77) if self.state(n) == "closed"],
                         list(range(70, 70 + automation.REJECTED_ISSUES_MAX)))
        self.assertNotIn(5000, res)                              # 5 positions, all taken by the 5 Issues
        self.sweep()
        self.assertEqual([n for n in range(70, 77) if self.state(n) == "open"], [])

    # --- what the completion never closes (one condition each) ---------------------------------------------
    def test_not_a_held_submissions_issue(self):
        # the owner keeps it: a hold label next to rejected
        self.rejected_unclosed(80)
        self.s.ctx().gh.set_labels(80, ["hold-owner-review", "rejected", "submission"])
        self.sweep()
        self.assertEqual(self.state(80), "open")
        self.assertEqual(self.events("rejected-issue-closed"), [])

    def test_not_a_page_proposal(self):
        self.rejected_unclosed(81)
        self.s.ctx().gh.set_labels(81, ["page-proposal", "rejected", "submission"])
        self.sweep()
        self.assertEqual(self.state(81), "open")
        self.assertEqual(self.events("rejected-issue-closed"), [])

    def test_not_an_issue_edited_after_the_rejection(self):
        body = forms.render_body(self.form("support"), support(status="maybe"))
        self.rejected_unclosed(82, body=body)
        self.fake.issues[82]["body"] = body.replace("maybe", "yes")          # the author edits it
        self.assert_left_open(82, "edited")

    def test_line_ends_are_no_edit(self):
        body = forms.render_body(self.form("support"), support(status="maybe"))
        self.rejected_unclosed(83, body=body)
        self.fake.issues[83]["body"] = body.replace("\n", "\r\n")
        self.sweep()
        self.assertEqual(self.state(83), "closed")

    def test_not_an_issue_whose_automation_comment_is_not_a_rejection(self):
        # a form Issue held by intake (split item id); the owner replaces its labels by rejected and submission
        # by hand: the automation did not reject it, so it does not close it
        self.assertEqual(edit.split_item(self.s.checkout, SPLIT_ITEM, ["beta.obj.make_class", "beta.obj.make_block"]),
                         [])
        self.fake.set_main(read_dir(self.s.checkout))
        self.open_issue(84, "example-u84", forms.render_body(self.form("support"), support(
            product="demo-beta", item=SPLIT_ITEM, version_tested="2.0")))
        self.assertEqual(self.intake(84).codes(), ["form-item-split"])
        self.assertTrue(self.comments(84)[0].endswith(automation.body_line(self.fake.issues[84]["body"])))
        self.s.ctx().gh.set_labels(84, ["rejected", "submission"])
        self.assert_left_open(84, "no-rejection-comment")

    def test_not_a_rejection_comment_written_by_another_account(self):
        # a copy of intake's rejection comment by somebody else, on an Issue that a collaborator labelled
        self.open_issue(85, "example-u85", None, labels=("rejected", "submission"))
        d = automation.J._d(automation.J.REJECT, None, 0, [("form-unknown", "")])
        self.fake.comments[85] = [{"id": 1, "user": {"login": "example-u85"},
                                   "body": automation.render_comment(d, 85, "example-u85", issue_route=True)
                                   + automation.body_line(None)}]
        self.assert_left_open(85, "no-rejection-comment")

    def test_not_an_older_rejection_text(self):
        # an Issue rejected before this change (its comment asked the contributor to close it): left to the owner
        self.rejected_unclosed(86)
        c = self.fake.comments[86][0]
        c["body"] = c["body"].replace("This Issue was closed. To submit a corrected version, correct what the "
                                      "reasons below name, then submit",
                                      "To submit a corrected version, first close this Issue, then submit")
        self.assert_left_open(86, "no-rejection-comment")

    def test_not_a_reopened_issue(self):
        self.open_issue(87, "example-u87", None)
        self.intake(87)
        self.s.ctx().gh.update_issue(87, state="open")
        self.sweep()
        self.assertEqual(self.state(87), "open")

    def test_not_an_issue_without_the_labels(self):
        self.rejected_unclosed(88)
        self.s.ctx().gh.set_labels(88, ["rejected"])
        self.sweep()
        self.assertEqual(self.state(88), "open")

    def test_changed_between_the_list_and_the_close(self):
        # the Issue read again right before the close decides: here it was closed and reopened meanwhile
        self.rejected_unclosed(89)
        real = self.fake._get

        def get(path, params):
            status, value = real(path, params)
            if path == R + "/issues/89":
                value = dict(value, state_reason="reopened")
            return status, value
        with mock.patch.object(self.fake, "_get", get):
            self.sweep()
        self.assertEqual(self.state(89), "open")
        self.assertEqual([e["why"] for e in self.events("rejected-issue-left-open")], ["changed"])

    def test_failure_of_the_completion_is_a_failed_clean_up(self):
        self.rejected_unclosed(90)
        self.fake.answers["PATCH %s/issues/90" % R] = [(500, {"message": "Server Error"}, {})]
        status, lines = run_main(self.s, ["sweep"])
        self.assertEqual(status, 1)
        self.assertEqual(lines[-1].split("\t")[0], "sweep-cleanup-failed")
        failed = [json.loads(x) for x in lines if x.startswith("{") and json.loads(x)["event"] == "cleanup-failed"]
        self.assertEqual([(e["number"], e["status"], e["path"]) for e in failed], [(90, 500, R + "/issues/90")])
        self.assertEqual(self.state(90), "open")
        status, _lines = run_main(self.s, ["sweep"])
        self.assertEqual((status, self.state(90)), (0, "closed"))


if __name__ == "__main__":
    unittest.main()
