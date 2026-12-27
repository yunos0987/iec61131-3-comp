"""Automatic merging switched off: policy/automerge.json "enabled": false.

docs/operations.md chapter 4 describes what each workflow does while it is off; these tests hold it to that
text:

- judge-pr: the cheap checks of rule 1 (target branch, denylist, number of files) still reject; every other
  submission is held with the one reason code halted-switch (rule 3, label hold-halted). Nothing is merged,
  no Issue is closed, and the bot comment says that the owner removes the label to have it judged again.
- sweep: queued and retried submissions are judged again, held the same way, and leave the sweep.
- issue-to-pr: a form Issue still becomes a pull request; its judgment holds it.
- publish: unchanged (the default branch is still published).
- switched on (one commit), held submissions keep hold-halted until the owner removes the label.

Every other test module runs with "enabled": true (tests/helpers.py materialize), so their outcomes are the
outcomes with automatic merging on.
"""

import os
import unittest

from tests import fakegh, helpers
from tests.fakegh import read_dir
from tests.p2util import Scenario
from tools.compat import automation, forms
from tools.compat.collect import load_base_policy

ALPHA = "support/demo-alpha/alpha.json"
PRODUCT = "products/demo-alpha.json"
OFF = {"automerge": lambda d: d.update(enabled=False)}
HELD = ("hold", "halted", 3, ["halted-switch"])
NEXT_STEP = "Automatic merging is halted; the owner removes the label hold-halted to re-judge this submission."


def set_notes(doc):
    doc["statements"]["alpha.lit.one"]["notes"] = "short note"


def add_alias(doc):
    doc["aliases"] = list(doc.get("aliases", [])) + ["DPS Alpha"]


def new_statement(doc):
    doc["statements"]["alpha.lit.two"] = {"status": "yes", "src": [{"ref": "s1"}]}


CHANGES = {                                     # pull request number -> (path, edit): each merges when on
    11: (ALPHA, set_notes),
    12: (PRODUCT, add_alias),
    13: (ALPHA, new_statement),
}


def closed_issues(fake):
    return [c for c in fake.mutating() if c[0] == "PATCH" and "/issues/" in c[1] and "/comments/" not in c[1]
            and isinstance(c[2], dict) and c[2].get("state") == "closed"]


def merge_calls(fake):
    return [c for c in fake.mutating() if c[0] == "PUT" and c[1].endswith("/merge")]


class RepositorySettingTest(unittest.TestCase):
    def test_repository_is_named(self):
        # the workflows do nothing in a repository named OWNER/REPO, and the published contact_url uses the name
        doc = helpers.load(os.path.join(helpers.REPO, "policy", "automerge.json"))
        self.assertIsInstance(doc["enabled"], bool)
        self.assertRegex(doc["repository"]["full_name"], r"\A[A-Za-z0-9-]+/[A-Za-z0-9._-]+\Z")
        self.assertNotEqual(doc["repository"]["full_name"], helpers.TEST_REPOSITORY)
        with open(os.path.join(helpers.REPO, ".github", "CODEOWNERS"), encoding="utf-8") as f:
            owners = {line.split()[-1] for line in f if line.strip() and not line.startswith("#")}
        self.assertEqual(owners, {"@" + doc["repository"]["full_name"].split("/")[0]})

    def test_test_trees_are_switched_on_and_otherwise_equal(self):
        repo = helpers.load(os.path.join(helpers.REPO, "policy", "automerge.json"))
        tree = helpers.materialize("valid")
        try:
            doc = helpers.load(os.path.join(tree, "policy", "automerge.json"))
        finally:
            helpers.cleanup(tree)
        self.assertIs(doc["enabled"], True)
        self.assertEqual(doc["repository"]["full_name"], fakegh.REPO)
        repo["enabled"] = True
        repo["repository"]["full_name"] = fakegh.REPO
        self.assertEqual(doc, repo)


class SwitchedOffTest(unittest.TestCase):
    def setUp(self):
        self.s = Scenario(policy=OFF)

    def tearDown(self):
        self.s.close()

    def assert_held(self, number, d):
        s = self.s
        self.assertEqual((d.outcome, d.kind, d.row, d.codes()), HELD, d)
        self.assertEqual(s.labels(number), ["hold-halted"])
        text = s.comment(number)
        self.assertIn("**Result: on hold. %s**" % NEXT_STEP, text)
        self.assertIn("- `halted-switch`: ", text)
        self.assertEqual(s.fake.merged, [])
        self.assertEqual(merge_calls(s.fake), [])
        self.assertEqual(closed_issues(s.fake), [])

    def test_submissions_that_merge_when_on_are_held_with_one_code(self):
        on = Scenario()
        try:
            for n, (rel, fn) in CHANGES.items():
                on.pr(n, {rel: on.edited(rel, fn)}, author="example-u%d" % n)
                self.assertEqual(on.judge(n).outcome, "merge", n)
        finally:
            on.close()
        for n, (rel, fn) in CHANGES.items():
            self.s.pr(n, {rel: self.s.edited(rel, fn)}, author="example-u%d" % n)
            for merge in (False, True):
                self.assert_held(n, self.s.judge(n, merge=merge))

    def test_files_are_not_read_and_other_rules_are_not_reached(self):
        # rule 4 (protected path) and rule 2 (JSON error) are not reached: the files are not fetched
        self.s.pr(21, {"tools/compat/x.py": b"x\n"}, author="example-u21")
        self.assert_held(21, self.s.judge(21))
        self.s.pr(22, {ALPHA: b'{"product": "demo-alpha",}\n'}, author="example-u22")
        self.assert_held(22, self.s.judge(22))
        self.assertFalse([c for c in self.s.fake.calls if "/pulls/21/files" in c[1] or "/pulls/22/files" in c[1]])

    def test_cheap_rule_1_checks_still_reject(self):
        self.s.pr(23, {ALPHA: self.s.edited(ALPHA, set_notes)}, base_ref="dist", author="example-u23")
        d = self.s.judge(23)
        self.assertEqual((d.outcome, d.row, d.codes()), ("reject", 1, ["base-not-main"]))
        self.assertEqual(self.s.labels(23), ["rejected"])

    def test_sweep_holds_queued_and_retried_ones_and_then_leaves_them(self):
        self.s.pr(31, {ALPHA: self.s.edited(ALPHA, set_notes)}, author="example-u31", labels=("merge-queued",))
        self.s.pr(32, {PRODUCT: self.s.edited(PRODUCT, add_alias)}, author="example-u32", labels=("hold-retry",))
        res = automation.sweep(self.s.ctx())
        self.assertEqual(sorted(res), [31, 32])
        for n in (31, 32):
            self.assert_held(n, res[n])
        self.assertEqual(automation.sweep(self.s.ctx()), {})

    def test_issue_route_opens_the_pull_request_and_holds_it(self):
        defs = forms.definitions(forms.product_ids(self.s.checkout))
        form = [f for f in defs if f["name"] == "support"][0]
        values = {"product": "demo-alpha", "item": "alpha.lit.two", "status": "yes", "source_type": "tested",
                  "version_tested": "V3", "method": "Compiled a small program", "consent": [forms.CONSENT_OPTION]}
        self.s.fake.add_user("example-u40")
        issue = self.s.fake.add_issue(40, author="example-u40", body=forms.render_body(form, values))
        automation.issue_to_pr(self.s.ctx(), {"action": "opened", "issue": issue})
        prs = [n for n, p in self.s.fake.pulls.items() if p["head"]["ref"] == "compat/issue-40"]
        self.assertEqual(len(prs), 1)
        self.assertEqual(self.s.labels(prs[0]), ["hold-retry"])
        res = automation.sweep(self.s.ctx())
        self.assert_held(prs[0], res[prs[0]])
        self.assertIn(NEXT_STEP, self.s.comment(40))          # the same comment on the Issue
        self.assertEqual(self.s.fake.issues[40]["state"], "open")

    def test_publish_still_publishes(self):
        self.assertEqual(automation.publish(self.s.ctx()), "published")

    def test_switching_on_keeps_held_ones_until_the_label_is_removed(self):
        self.s.pr(51, {ALPHA: self.s.edited(ALPHA, set_notes)}, author="example-u51")
        self.assert_held(51, self.s.judge(51))
        # the owner's commit that sets enabled to true
        helpers.enable_automerge(self.s.checkout)
        self.s.fake.set_main(read_dir(self.s.checkout))
        self.s.policy = load_base_policy(self.s.checkout)
        self.s.pr(51, {ALPHA: self.s.edited(ALPHA, set_notes)}, author="example-u51", labels=("hold-halted",))
        self.assertEqual(automation.sweep(self.s.ctx()), {})          # hold-halted is not swept
        d = self.s.judge(51, merge=True)
        self.assertEqual((d.outcome, d.kind, d.codes()), ("hold", "halted", ["halted-label"]))
        self.assertEqual(self.s.fake.merged, [])
        self.s.fake.pulls[51]["labels"] = []                          # the owner removes the label
        self.assertEqual(self.s.judge(51, merge=True).outcome, "merge")
        self.assertEqual(self.s.fake.merged, [51])


if __name__ == "__main__":
    unittest.main()
