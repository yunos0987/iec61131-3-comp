"""A form submission held with base-conflict is applied again on the current default branch by the sweep
(automation.reapply_submission), and a directory removed or moved on the default branch holds a pull request that
adds a file in it (collect.overlay).

What a form submission writes (forms.build_change): the support form changes one statement (key: item id) of
support/<product>/<area>.json, adding its source to the file's sources (or reusing an identical one); it never
removes a statement or a file (the row form is gone since D47). The product, new-product, item and
host forms write products/, items/ or policy/ files, which have no statements; those are not applied again.

The re-application:
- only in the sweep, only for the automation's own pull request of an open, not withdrawn Issue whose branch is
  exactly the intake commit on its merge base, never while automatic merging is halted or switched off, at most
  once per pull request and run, and only while the run has a position left;
- the statements are read back from the intake commit and applied with the intake's own function
  (forms.apply_statement) on the tip's files; a statement that the default branch changed too is not applied
  (base-conflict-same-statement); the result must have the same statement-level difference
  (reapply-check-failed otherwise); the branch is then moved to one new intake commit on the tip
  (gh.force_update_issue_branch refuses every branch outside the prefix), and the pull request is judged again by
  the normal judgment.
"""

import copy
import json
import os
import random
import shutil
import unittest

from tests import helpers
from tests.fakegh import R
from tests.p2util import Scenario
from tools.compat import automation, collect, forms
from tools.compat.errors import REASONS
from tools.compat.jsonio import loads_bytes

ALPHA = "support/demo-alpha/alpha.json"
ROWS = "support/demo-alpha/_rows.json"
PRODUCT = "products/demo-alpha.json"
BOT = "github-actions[bot]"
NOTE = automation.REAPPLIED_NOTE.strip()


def support(item, method="Compiled a small program", status="yes", variants="", notes="", product="demo-alpha",
            version_tested="V3"):
    v = {"product": product, "item": item, "source_type": "tested", "version_tested": version_tested,
         "method": method, "consent": [forms.CONSENT_OPTION]}
    if status:
        v["status"] = status
    if variants:
        v["variants"] = variants
    if notes:
        v["notes"] = notes
    return v


def owner_push(s, changes, message="owner commit"):
    files = s.fake.tree_files(s.fake.refs["main"])
    for p, v in changes.items():
        if v is None:
            files.pop(p, None)
        else:
            files[p] = v
    return s.fake.set_main(files, message)


def edit_json(data, fn):
    doc = json.loads(data)
    fn(doc)
    return (json.dumps(doc, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


class Base(unittest.TestCase):
    def setUp(self):
        self.s = Scenario()
        self.fake = self.s.fake

    def tearDown(self):
        self.s.close()

    def form(self, name):
        return [f for f in forms.definitions(forms.product_ids(self.s.checkout)) if f["name"] == name][0]

    def submit(self, issue, author, values, form="support"):
        """A form Issue of `author`, turned into a pull request by the intake on the current tip (the checkout is
        the tip as long as the tip has not moved); returns the pull request number."""
        self.fake.add_user(author)
        i = self.fake.add_issue(issue, author=author, body=forms.render_body(self.form(form), values))
        automation.issue_to_pr(self.s.ctx(), {"action": "opened", "issue": copy.deepcopy(i)})
        return [n for n, p in self.fake.pulls.items() if p["head"]["ref"] == "compat/issue-%d" % issue][0]

    def queued_pair(self, a_values, b_values, a_form="support", b_form="support"):
        """Issue 10 (example-user) and Issue 11 (example-other), both judged merge by a first sweep."""
        a = self.submit(10, "example-user", a_values, a_form)
        b = self.submit(11, "example-other", b_values, b_form)
        r1 = automation.sweep(self.s.ctx())
        self.assertEqual({n: d.outcome for n, d in r1.items()}, {a: "merge", b: "merge"})
        return a, b

    def ref_updates(self):
        return [c for c in self.fake.mutating() if c[0] == "PATCH" and "/git/refs/heads/" in c[1]]

    def git_writes(self):
        return [c for c in self.fake.mutating() if "/git/" in c[1]]

    def events(self, number=None):
        out = [json.loads(line) for line in self.s.out.getvalue().splitlines() if line.startswith("{")]
        return [e for e in out if number is None or e.get("number") == number]

    def halt_issues(self):
        return [i for i in self.fake.issues.values() if "automerge-halted" in [lb["name"] for lb in i.get("labels", [])]
                and i.get("state", "open") == "open"]

    def intake_on(self, commit, values, form="support"):
        """What the intake function (forms.build_change) writes for these answers on the tree of `commit`."""
        tmp = helpers.new_tmp()
        try:
            for p, data in self.fake.tree_files(commit).items():
                target = os.path.join(tmp, *p.split("/"))
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with open(target, "wb") as f:
                    f.write(data)
            changes, _pid = forms.build_change(tmp, self.form(form), values)
            return {p: t.encode("utf-8") for p, t in changes.items()}
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def assert_not_rebuilt(self, b, head_before):
        self.assertEqual(self.ref_updates(), [])
        self.assertEqual(self.fake.pulls[b]["head"]["sha"], head_before)
        self.assertEqual(self.fake.refs["compat/issue-11"], head_before)
        self.assertNotIn("reapplied", [e["event"] for e in self.events(b)])


# ---------------------------------------------------------------------------
class ReapplyTest(Base):
    def test_two_submissions_to_one_file_both_merge_in_one_sweep(self):
        """[P1-1] Two accounts, one product and area, different statements: the first merges; the second is held
        base-conflict, applied again, judged again and merged in the same sweep."""
        va = support("alpha.lit.two", "Compiled a program")
        vb = support("alpha.func.name_form", "Ran a test")
        a, b = self.queued_pair(va, vb)
        head_b = self.fake.pulls[b]["head"]["sha"]
        start = len(self.s.out.getvalue().splitlines())
        res = automation.sweep(self.s.ctx())
        self.assertEqual(self.fake.merged, [a, b])
        self.assertEqual((res[a].outcome, res[b].outcome), ("merge", "merge"))
        ev = [json.loads(x) for x in self.s.out.getvalue().splitlines()[start:] if x.startswith("{")]
        seq = [(e["event"], e.get("reasons")) for e in ev if e.get("number") == b
               and e["event"] in ("decision", "reapplied", "merge")]
        self.assertEqual(seq, [("decision", ["base-conflict"]), ("reapplied", None), ("decision", []),
                               ("merge", None)])
        # one forced update of the Issue's branch, to one new intake commit on the tip the first merge left
        updates = self.ref_updates()
        self.assertEqual([(c[1].split(" ", 1)[1], c[2]["force"]) for c in updates],
                         [(R + "/git/refs/heads/compat/issue-11", True)])
        new_head = updates[0][2]["sha"]
        squash_a = self.fake.pulls[a]["merge_commit_sha"]
        self.assertNotEqual(new_head, head_b)
        self.assertEqual(self.fake.commits[new_head]["parents"], [squash_a])
        self.assertEqual(self.fake.commits[new_head]["message"], "Submission from issue #11")
        # the rebuilt file is what the intake writes on that tip; the merged file holds both statements
        expected = self.intake_on(squash_a, vb)
        self.assertEqual(sorted(expected), [ALPHA])
        self.assertEqual(self.fake.tree_files(new_head)[ALPHA], expected[ALPHA])
        merged = json.loads(self.fake.tree_files(self.fake.refs["main"])[ALPHA])
        srcs = merged["sources"]
        self.assertEqual(srcs[merged["statements"]["alpha.lit.two"]["src"][0]["ref"]]["method"], "Compiled a program")
        self.assertEqual(srcs[merged["statements"]["alpha.func.name_form"]["src"][0]["ref"]]["method"], "Ran a test")
        squash_b = self.fake.pulls[b]["merge_commit_sha"]
        self.assertEqual(self.fake.commits[squash_b]["parents"], [squash_a])
        self.assertIn("Compat-Submission: %d" % b, self.fake.commits[squash_b]["message"])
        self.assertNotIn("example-other", self.fake.commits[squash_b]["message"])     # no login (D39)
        # the comments say that it was applied again and that nothing is to be done
        for n in (b, 11):
            body = self.s.comment(n)
            self.assertIn("**Result: merged.**", body)
            self.assertIn(NOTE, body)
        self.assertNotIn(NOTE, self.s.comment(a))
        self.assertEqual(self.halt_issues(), [])
        self.assertEqual(self.fake.issues[11]["state"], "closed")

    def test_same_statement_is_not_applied_again(self):
        """[P1-2] Both submissions change the same statement: the second is held with base-conflict-same-statement,
        its branch is not touched."""
        a, b = self.queued_pair(support("alpha.lit.two", "Method A"), support("alpha.lit.two", "Method B"))
        head_b = self.fake.pulls[b]["head"]["sha"]
        writes_before = len(self.git_writes())
        res = automation.sweep(self.s.ctx())
        self.assertEqual(self.fake.merged, [a])
        self.assertEqual((res[b].outcome, res[b].kind, res[b].codes()),
                         ("hold", "retry", ["base-conflict", "base-conflict-same-statement"]))
        self.assert_not_rebuilt(b, head_b)
        self.assertEqual(len(self.git_writes()), writes_before)          # no blob, tree, commit or ref written
        self.assertEqual(self.s.labels(b), ["hold-retry"])
        for n in (b, 11):
            body = self.s.comment(n)
            self.assertIn("- `base-conflict-same-statement`: %s" % REASONS["base-conflict-same-statement"], body)
            self.assertIn("Look at the current page", body)
            self.assertNotIn(NOTE, body)
        self.assertIn({"event": "reapply-same-statement", "number": b, "file": ALPHA}, self.events(b))

    def test_texts_name_the_forms_that_are_applied_again(self):
        """The base-conflict text and both language parts of CONTRIBUTING.md tell the support form route that
        nothing is to be done, and the other forms that they submit again (the row form is gone since D47)."""
        text = REASONS["base-conflict"]
        # the form is named by the title a contributor sees in the form chooser (.github/ISSUE_TEMPLATE)
        # S75: "Several answers at once" is applied again too, unless a row cites two or more sources
        self.assertIn('A submission made with the form "Support status of an item" or "Several answers at once" '
                      'normally needs nothing from you', text)
        self.assertIn('or a "Several answers at once" submission with a row that cites two or more sources, is not '
                      'applied again', text)
        self.assertNotIn("Statement by table", text)
        with open(os.path.join(helpers.REPO, ".github", "ISSUE_TEMPLATE", "support.yml"), encoding="utf-8") as f:
            self.assertEqual(f.readlines()[1], 'name: "Support status of an item / 項目の対応状況"\n')
        # a merge judgment after the re-application: merged in that run or by the run it starts
        self.assertIn("when that judgment is merge, it is merged in that run or by the run that this run starts "
                      "right after", text)
        self.assertIn("A submission made with another Issue form, or", text)
        with open(os.path.join(helpers.REPO, "CONTRIBUTING.md"), encoding="utf-8") as f:
            english, japanese = f.read().split("## 日本語", 1)
        for part in (english, japanese):
            self.assertIn("`base-conflict-same-statement`", part)
            self.assertIn("`reapply-check-failed`", part)
        self.assertIn("The other forms (product information, new product,\n    item, source host), and a \"Several "
                      "answers at once\" submission with a row that cites two or more\n    sources, are not applied "
                      "again", english)
        self.assertIn("「項目の対応状況」と「まとめて回答」", japanese)
        self.assertIn("もう一度当てない", japanese)

    def test_rebuilt_head_is_judged_again_and_that_judgment_decides(self):
        """[P1-7, re-judgment] The rebuild is a convenience; the judgment after it decides. Here GitHub has not
        computed mergeable for the new head yet (null). Since D15 a null (or false) mergeable of the head this run
        re-applied is not the verdict (collect.collect_pull reapplied): the tools' own checks decide, and it is
        merged in the same run (before D15: held merge-pending). tests/test_d15_publish_and_reapplied.py holds the
        limits of that exception."""
        a, b = self.queued_pair(support("alpha.lit.two", "A"), support("alpha.func.name_form", "B"))
        real = self.fake._write

        def write(method, path, body):
            status, value = real(method, path, body)
            if method == "PATCH" and path.endswith("/git/refs/heads/compat/issue-11"):
                self.fake.pull_reads[b] = [{"mergeable": None}] * 6
            return status, value
        self.fake._write = write
        res = automation.sweep(self.s.ctx())
        self.assertEqual(self.fake.merged, [a, b])
        self.assertEqual(res[b].outcome, "merge")
        self.assertEqual(len(self.ref_updates()), 1)
        decisions = [e["reasons"] for e in self.events(b) if e["event"] == "decision"]
        self.assertEqual(decisions[-2:], [["base-conflict"], []])
        self.assertIn(NOTE, self.s.comment(b))

    def test_at_most_once_per_pull_request_and_run(self):
        """[P1-7, once per run] The tip moves again right after the rebuild (another change of the same file): the
        new judgment holds it with base-conflict, and it is not rebuilt a second time in this run."""
        a, b = self.queued_pair(support("alpha.lit.two", "A"), support("alpha.func.name_form", "B"))
        real = self.fake._write
        done = []

        def write(method, path, body):
            status, value = real(method, path, body)
            if method == "PATCH" and path.endswith("/git/refs/heads/compat/issue-11") and not done:
                done.append(1)
                owner_push(self.s, {ALPHA: edit_json(self.fake.tree_files(self.fake.refs["main"])[ALPHA],
                                                     lambda d: d["statements"]["alpha.lit.overflow"].update(
                                                         notes="owner"))})
            return status, value
        self.fake._write = write
        res = automation.sweep(self.s.ctx())
        self.assertEqual(self.fake.merged, [a])
        self.assertEqual((res[b].outcome, res[b].codes()), ("hold", ["base-conflict"]))
        self.assertEqual(len(self.ref_updates()), 1)
        self.assertEqual([e["event"] for e in self.events(b) if e["event"].startswith("reappl")], ["reapplied"])
        # the next run applies it again on the new tip (held window: judged merge, queued for the merge job)
        res = automation.sweep(self.s.ctx())
        self.assertEqual(res[b].outcome, "merge")
        self.assertEqual(len(self.ref_updates()), 2)
        self.assertEqual(self.s.labels(b), ["merge-queued"])

    def test_held_window_rebuild_then_withdrawal_and_author(self):
        """[P1-8] A rebuild in the held window: the pull request stays the same submission of the Issue's author
        (author resolution, the open-submission count, the trailer of a merge) and a withdrawal after the
        rebuild closes it as before."""
        a, b = self.queued_pair(support("alpha.lit.two", "A"), support("alpha.func.name_form", "B"))
        self.fake.pulls[b]["labels"] = [{"name": "hold-retry"}]          # held instead of queued
        self.fake.issues[b]["labels"] = [{"name": "hold-retry"}]
        res = automation.sweep(self.s.ctx())
        self.assertEqual(self.fake.merged, [a])
        self.assertEqual(res[b].outcome, "merge")                        # judged again after the rebuild
        self.assertEqual(self.s.labels(b), ["merge-queued"])
        self.assertEqual(len(self.ref_updates()), 1)
        pull = self.fake.pulls[b]
        self.assertEqual(pull["head"]["sha"], self.fake.refs["compat/issue-11"])
        self.assertEqual(collect.resolve_author(self.s.ctx().gh, pull, self.s.policy), ("example-other", 11))
        keys = collect.open_submission_keys(self.s.ctx().gh, self.s.policy["automerge"]["repository"],
                                            "example-other", self.s.now)
        self.assertIn(11, keys)
        # the author withdraws: the next sweep closes the pull request without merging
        self.fake.issues[11].update(state="closed", closed_by={"login": "example-other", "type": "User"})
        res = automation.sweep(self.s.ctx())
        self.assertEqual(res[b], automation.WITHDRAWN)
        self.assertEqual((self.fake.pulls[b]["state"], self.fake.merged), ("closed", [a]))

    def test_rebuild_takes_a_position(self):
        """A rebuild takes one position of the run; without a position left it waits for a later run."""
        a, b = self.queued_pair(support("alpha.lit.two", "A"), support("alpha.func.name_form", "B"))
        old = automation.SWEEP_MAX
        try:
            automation.SWEEP_MAX = 4      # the 2 queued pull requests take all 4 positions
            res = automation.sweep(self.s.ctx())
            self.assertEqual(self.fake.merged, [a])
            self.assertEqual(res[b].codes(), ["base-conflict"])
            self.assertEqual(self.ref_updates(), [])
            self.assertEqual(self.s.labels(b), ["hold-retry"])
            automation.SWEEP_MAX = 1      # held now: its judgment takes the only position
            res = automation.sweep(self.s.ctx())
            self.assertEqual(res[b].codes(), ["base-conflict"])
            self.assertEqual(self.ref_updates(), [])
            # a second held pull request (another file), judged at the same time as #b, so it comes after #b in
            # the window (ties go to the lower number)
            self.fake.add_user("example-maint")
            c = 300
            self.s.pr(c, {"support/demo-beta/alpha.json": self.s.edited(
                "support/demo-beta/alpha.json", lambda d: d["statements"]["alpha.lit.one"].update(notes="c"))},
                author="example-maint", labels=("hold-retry",))
            self.fake.comments[c] = [{"id": 7000001, "user": {"login": BOT}, "body": automation.MARKER
                                      + "\nJudged (UTC): %s.\n" % automation.iso(self.s.now)}]
            automation.SWEEP_MAX = 2      # 2 positions: #b's judgment and its rebuild; none is left for #c
            res = automation.sweep(self.s.ctx())
            self.assertEqual(res[b].outcome, "merge")
            self.assertEqual(len(self.ref_updates()), 1)
            self.assertEqual(self.s.labels(b), ["merge-queued"])
            self.assertEqual(sorted(res), [b])                       # without the rebuild's position: [b, c]
            # the next run: #b is queued (2 positions), the window has 2 more: #c is judged now
            automation.SWEEP_MAX = 4
            res = automation.sweep(self.s.ctx())
            self.assertEqual(sorted(res), [b, c])
        finally:
            automation.SWEEP_MAX = old


# ---------------------------------------------------------------------------
class PreconditionTest(Base):
    """[P1-3] Each precondition and the self-check fail once: no ref update request, the hold stays."""

    def test_branch_with_another_commit_is_not_rebuilt(self):
        # [P1-4] a second commit on the Issue's branch by another author (accounts with write access can push
        # there): its content is even what the intake would write for other answers
        a, b = self.queued_pair(support("alpha.lit.two", "A"), support("alpha.func.name_form", "B"))
        head = self.fake.pulls[b]["head"]["sha"]
        other = self.intake_on(self.fake.commits[head]["parents"][0], support("alpha.func.name_form", "B corrected"))
        files = self.fake.tree_files(head)
        files.update(other)
        c = self.fake.put_commit(self.fake.put_tree(files), [head], "Correct the method")
        self.fake.refs["compat/issue-11"] = c
        self.fake.pulls[b]["head"]["sha"] = c
        self.fake.pull_files_from_tree(b)
        res = automation.sweep(self.s.ctx())
        self.assertEqual(self.fake.merged, [a])
        self.assertEqual(res[b].codes(), ["base-conflict"])
        self.assert_not_rebuilt(b, c)
        self.assertIn({"event": "reapply-skipped", "number": b, "why": "not-the-intake-commit"}, self.events(b))

    def test_intake_commit_of_a_product_file_is_not_rebuilt(self):
        a_values = {"product": "demo-alpha", "short_name": "Demo A2", "consent": [forms.CONSENT_OPTION]}
        b_values = {"product": "demo-alpha", "version_id": "V4", "version_date": "2024-01",
                    "consent": [forms.CONSENT_OPTION]}
        a, b = self.queued_pair(a_values, b_values, "product", "product")
        head = self.fake.pulls[b]["head"]["sha"]
        res = automation.sweep(self.s.ctx())
        self.assertEqual(self.fake.merged, [a])
        self.assertEqual(res[b].codes(), ["base-conflict"])
        self.assert_not_rebuilt(b, head)
        self.assertIn({"event": "reapply-skipped", "number": b, "why": "not-a-statement-file"}, self.events(b))

    def test_default_branch_file_that_does_not_validate(self):
        for name, data in (("schema", None), ("syntax", b'{"product": "demo-alpha",\n')):
            with self.subTest(name):
                self.tearDown()
                self.setUp()
                b = self.submit(11, "example-other", support("alpha.func.name_form", "B"))
                automation.sweep(self.s.ctx())
                self.assertEqual(self.s.labels(b), ["merge-queued"])
                head = self.fake.pulls[b]["head"]["sha"]
                cur = self.fake.tree_files(self.fake.refs["main"])[ALPHA]
                if data is None:
                    data = edit_json(cur, lambda d: d["statements"]["alpha.lit.overflow"].update(zzz=1))
                owner_push(self.s, {ALPHA: data})
                res = automation.sweep(self.s.ctx())
                self.assertEqual(res[b].codes(), ["base-conflict"])
                self.assert_not_rebuilt(b, head)
                self.assertIn({"event": "reapply-skipped", "number": b, "why": "default-branch-file"}, self.events(b))

    def test_self_check_failure_is_held_for_the_owner(self):
        """The default branch added a variant to the product: the intake function now gives another value for the
        statement than the submission had (its other entries cover the new variant too), so the statement-level
        difference is not the original one: reapply-check-failed, nothing written."""
        b = self.submit(11, "example-other", support("alpha.lit.one", "B", variants="lite"))
        automation.sweep(self.s.ctx())
        self.assertEqual(self.s.labels(b), ["merge-queued"])
        head = self.fake.pulls[b]["head"]["sha"]
        files = self.fake.tree_files(self.fake.refs["main"])
        owner_push(self.s, {
            PRODUCT: edit_json(files[PRODUCT], lambda d: d["variants"].append({"id": "pro", "name": "Pro"})),
            ALPHA: edit_json(files[ALPHA], lambda d: d["statements"]["alpha.lit.overflow"].update(notes="owner"))})
        writes_before = len(self.git_writes())
        res = automation.sweep(self.s.ctx())
        self.assertEqual((res[b].outcome, res[b].codes()), ("hold", ["base-conflict", "reapply-check-failed"]))
        self.assert_not_rebuilt(b, head)
        self.assertEqual(len(self.git_writes()), writes_before)          # no blob, tree, commit or ref written
        self.assertIn({"event": "reapply-check-failed", "number": b, "why": "difference", "file": ALPHA},
                      self.events(b))
        self.assertIn("- `reapply-check-failed`: ", self.s.comment(b))
        self.assertIn("- `reapply-check-failed`: ", self.s.comment(11))

    # The three parts of "exactly the automation's intake commit", each failing alone.
    def intake_pair(self):
        a, b = self.queued_pair(support("alpha.lit.two", "A"), support("alpha.func.name_form", "B"))
        head = self.fake.pulls[b]["head"]["sha"]
        return b, head, self.fake.commits[head]["parents"][0]

    def move_branch(self, b, commit):
        """A push to the Issue's branch (accounts with write access can push there)."""
        self.fake.refs["compat/issue-11"] = commit
        self.fake.pulls[b]["head"]["sha"] = commit
        self.fake.pull_files_from_tree(b)

    def assert_not_the_intake_commit(self, b, commit):
        res = automation.sweep(self.s.ctx())
        self.assertEqual(res[b].codes(), ["base-conflict"])
        self.assert_not_rebuilt(b, commit)
        self.assertIn({"event": "reapply-skipped", "number": b, "why": "not-the-intake-commit"}, self.events(b))

    def test_intake_content_with_another_message(self):
        # one commit on the merge base, the intake's own files, but not the intake's message
        b, head, parent = self.intake_pair()
        c = self.fake.put_commit(self.fake.put_tree(self.fake.tree_files(head)), [parent], "Correct the method")
        self.move_branch(b, c)
        self.assert_not_the_intake_commit(b, c)

    def test_second_commit_with_the_intake_message(self):
        # the intake commit plus a second commit with the intake's message and what the intake function writes
        b, head, _parent = self.intake_pair()
        files = self.fake.tree_files(head)
        files.update(self.intake_on(head, support("alpha.lit.one", "C")))
        c = self.fake.put_commit(self.fake.put_tree(files), [head], "Submission from issue #11")
        self.move_branch(b, c)
        self.assert_not_the_intake_commit(b, c)

    def test_intake_message_with_a_file_the_intake_did_not_write(self):
        # one commit on the merge base with the intake's message and the same statements, but the file is not
        # byte for byte the intake's output (indented by 4)
        b, head, parent = self.intake_pair()
        files = self.fake.tree_files(head)
        files[ALPHA] = (json.dumps(json.loads(files[ALPHA]), ensure_ascii=False, indent=4) + "\n").encode("utf-8")
        c = self.fake.put_commit(self.fake.put_tree(files), [parent], "Submission from issue #11")
        self.move_branch(b, c)
        self.assert_not_the_intake_commit(b, c)

    def test_created_tree_with_another_id_is_not_pushed(self):
        a, b = self.queued_pair(support("alpha.lit.two", "A"), support("alpha.func.name_form", "B"))
        head = self.fake.pulls[b]["head"]["sha"]
        real = self.fake._write

        def write(method, path, body):
            if method == "POST" and path.endswith("/git/trees"):
                body = dict(body, tree=body["tree"] + [{"path": "docs/extra.md", "mode": "100644", "type": "blob",
                                                         "sha": self.fake.put_blob(b"x\n")}])
            return real(method, path, body)
        self.fake._write = write
        res = automation.sweep(self.s.ctx())
        self.assertEqual(res[b].codes(), ["base-conflict", "reapply-check-failed"])
        self.assert_not_rebuilt(b, head)
        self.assertIn({"event": "reapply-check-failed", "number": b, "why": "tree"}, self.events(b))


# ---------------------------------------------------------------------------
class NeverRebuiltTest(Base):
    """[P1-4] Pull requests that are never rebuilt, whatever their judgment."""

    def person_pull(self, head_repo):
        self.fake.add_user("example-maint")
        self.s.pr(60, {ALPHA: self.s.edited(ALPHA, lambda d: d["statements"]["alpha.lit.one"].update(notes="x"))},
                  author="example-maint", head_ref="compat/issue-10", head_repo=head_repo, labels=("hold-retry",))
        owner_push(self.s, {ALPHA: self.s.edited(ALPHA, lambda d: d["statements"]["alpha.lit.overflow"].update(
            notes="owner"))})
        res = automation.sweep(self.s.ctx())
        self.assertEqual(res[60].codes(), ["base-conflict"])
        self.assertEqual(self.ref_updates(), [])
        self.assertIn({"event": "reapply-skipped", "number": 60, "why": "not-a-form-submission"}, self.events(60))

    def test_pull_request_of_a_person_on_an_issue_branch_name(self):
        self.person_pull("OWNER/REPO")

    def test_pull_request_from_a_fork(self):
        self.person_pull("example-maint/REPO")

    def test_withdrawn_issue(self):
        a, b = self.queued_pair(support("alpha.lit.two", "A"), support("alpha.func.name_form", "B"))
        head = self.fake.pulls[b]["head"]["sha"]
        self.fake.issues[11].update(state="closed", closed_by={"login": "example-other", "type": "User"})
        res = automation.sweep(self.s.ctx())
        self.assertEqual(res[b], automation.WITHDRAWN)
        self.assert_not_rebuilt(b, head)

    def test_issue_closed_by_another_account(self):
        # not a withdrawal (judged as before), but the Issue is not open: not rebuilt
        a, b = self.queued_pair(support("alpha.lit.two", "A"), support("alpha.func.name_form", "B"))
        head = self.fake.pulls[b]["head"]["sha"]
        self.fake.issues[11].update(state="closed", closed_by={"login": "example-maint", "type": "User"})
        res = automation.sweep(self.s.ctx())
        self.assertEqual(res[b].codes(), ["base-conflict"])
        self.assert_not_rebuilt(b, head)
        self.assertIn({"event": "reapply-skipped", "number": b, "why": "issue-not-open"}, self.events(b))

    def test_halted_by_an_issue(self):
        a, b = self.queued_pair(support("alpha.lit.two", "A"), support("alpha.func.name_form", "B"))
        head = self.fake.pulls[b]["head"]["sha"]
        self.fake.add_issue(90, author=BOT, labels=("automerge-halted",))
        res = automation.sweep(self.s.ctx())
        self.assertEqual(res[a].kind, "halted")
        self.assertEqual(res[b].kind, "halted")
        self.assert_not_rebuilt(b, head)

    def test_halt_opened_after_the_judgment_read_it(self):
        """The halt Issue opens between the judgment's read and the rebuild: the rebuild reads it again."""
        a, b = self.queued_pair(support("alpha.lit.two", "A"), support("alpha.func.name_form", "B"))
        head = self.fake.pulls[b]["head"]["sha"]
        real = self.fake._get
        reads = []

        def get(path, params):
            if path == R + "/issues" and params.get("labels") == "automerge-halted" and self.fake.merged:
                reads.append(1)
                if len(reads) == 2:          # b's judgment read it first; this is the rebuild's read
                    self.fake.add_issue(90, author=BOT, labels=("automerge-halted",))
            return real(path, params)
        self.fake._get = get
        res = automation.sweep(self.s.ctx())
        self.assertEqual(res[b].codes(), ["base-conflict"])
        self.assert_not_rebuilt(b, head)
        self.assertIn({"event": "reapply-skipped", "number": b, "why": "halted"}, self.events(b))

    def test_switched_off(self):
        a, b = self.queued_pair(support("alpha.lit.two", "A"), support("alpha.func.name_form", "B"))
        head = self.fake.pulls[b]["head"]["sha"]
        ctx = self.s.ctx()
        ctx.policy = copy.deepcopy(ctx.policy)
        ctx.policy["automerge"]["enabled"] = False
        res = automation.sweep(ctx)
        self.assertEqual((res[a].codes(), res[b].codes()), (["halted-switch"], ["halted-switch"]))
        self.assert_not_rebuilt(b, head)

    def test_switched_off_after_the_judgment(self):
        """The explicit check of reapply_submission: a base-conflict judgment, then the switch is off."""
        a, b = self.queued_pair(support("alpha.lit.two", "A"), support("alpha.func.name_form", "B"))
        head = self.fake.pulls[b]["head"]["sha"]
        automation.judge_pr(self.s.ctx(), a, merge=True)
        ctx = self.s.ctx()
        inp, extra = collect.collect_pull(ctx.gh, ctx.policy, b, ctx.checkout, ctx.scratch, ctx.now)
        self.assertEqual(inp.error, "base-conflict")
        ctx.policy = copy.deepcopy(ctx.policy)
        ctx.policy["automerge"]["enabled"] = False
        ctx.positions = [5]
        self.assertIsNone(automation.reapply_submission(ctx, b, inp, extra))
        self.assert_not_rebuilt(b, head)
        self.assertIn({"event": "reapply-skipped", "number": b, "why": "halted"}, self.events(b))

    def test_judge_pr_alone_never_rebuilds(self):
        a, b = self.queued_pair(support("alpha.lit.two", "A"), support("alpha.func.name_form", "B"))
        head = self.fake.pulls[b]["head"]["sha"]
        automation.judge_pr(self.s.ctx(), a, merge=True)
        d = automation.judge_pr(self.s.ctx(), b, merge=True)
        self.assertEqual(d.codes(), ["base-conflict"])
        self.assert_not_rebuilt(b, head)


# ---------------------------------------------------------------------------
class PropertyTest(unittest.TestCase):
    """[P1-6] Generated statement files and form submissions: the default branch advanced by other generated
    submissions (other statements of the same file, other files; sometimes the same statement). The rebuilt file
    equals the default branch's file with the submission applied by the intake function (forms.build_change), and
    its statement-level difference equals the original one; where the default branch touched the same statement,
    there is no rebuild."""

    CASES = 300
    SEED = 20261122

    @classmethod
    def setUpClass(cls):
        cls.tree = helpers.materialize("valid")
        cls.forms = {f["name"]: f for f in forms.definitions(forms.product_ids(cls.tree))}
        cls.start = {}
        for top in ("support", "products"):
            for base, _dirs, names in os.walk(os.path.join(cls.tree, top)):
                for n in names:
                    p = os.path.join(base, n)
                    with open(p, "rb") as f:
                        cls.start[os.path.relpath(p, cls.tree).replace(os.sep, "/")] = f.read()
        with open(os.path.join(helpers.REPO, "policy", "limits.json"), encoding="utf-8") as f:
            cls.limits = json.load(f)["json"]

    @classmethod
    def tearDownClass(cls):
        helpers.cleanup(cls.tree)

    def intake(self, files, form, values):
        """forms.build_change on a tree whose support/ and products/ files are `files`."""
        sdir = os.path.join(self.tree, "support")
        shutil.rmtree(sdir, ignore_errors=True)
        for p, data in files.items():
            target = os.path.join(self.tree, *p.split("/"))
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "wb") as f:
                f.write(data)
        changes, _pid = forms.build_change(self.tree, self.forms[form], values)
        return {p: t.encode("utf-8") for p, t in changes.items()}

    def random_values(self, rng, key=None, interfaces=False):
        product = key[2] if key else rng.choice(["demo-alpha", "demo-alpha", "demo-beta"])
        variants = {"demo-alpha": ["", "", "std", "lite", "std,lite"], "demo-beta": ["", "default"]}[product]
        versions = {"demo-alpha": ["V1", "V2", "V3"], "demo-beta": ["1.0", "2.0"]}[product]
        v = {"product": product, "consent": [forms.CONSENT_OPTION]}
        if rng.random() < 0.6:
            v.update(source_type="tested", version_tested=rng.choice(versions),
                     method="Method %d" % rng.randint(1, 4))
        else:
            host = {"demo-alpha": "docs.demo-alpha.example/manual", "demo-beta": "docs.demo-beta.example/plc"}[product]
            v.update(source_type=rng.choice(["vendor_statement", "manual"]),
                     source_url="https://%s/p%d.html" % (host, rng.randint(1, 3)))
            if rng.random() < 0.5:
                v["source_title"] = "Title %d" % rng.randint(1, 3)
        if rng.random() < 0.3:
            v["source_location"] = "Table %d" % rng.randint(1, 3)
        if rng.random() < 0.3:
            v["variants"] = rng.choice(variants)
        if rng.random() < 0.3:
            v["version_added"] = rng.choice(versions)
        if rng.random() < 0.3:
            v["notes"] = "Note %d" % rng.randint(1, 5)
        item = key[1] if key else rng.choice(["alpha.lit.one", "alpha.lit.two", "alpha.func.name_form",
                                              "alpha.func.symbol_form", "alpha.lit.old", "alpha.lit.overflow",
                                              "beta.obj.make", "beta.obj.call"])
        v["item"] = item
        if item == "alpha.lit.overflow":
            v["value"] = rng.choice(["wrap", "saturate", "error"])
        else:
            v["status"] = rng.choice(["yes", "partial", "no"])
        if interfaces and rng.random() < 0.5:           # the declaration of a function, with an answer or alone
            if rng.random() < 0.6:
                for k in ("status", "value", "notes", "version_added"):
                    v.pop(k, None)
            if v.get("status") != "no":
                v["interface"] = "f%d(in: int): int" % rng.randint(1, 3)
        return "support", v, ("support", item, v["product"])

    def apply(self, files, form, values):
        out = dict(files)
        out.update(self.intake(files, form, values))
        return out

    def apply_if_taken(self, files, form, values):
        """apply, or the files unchanged when the form is refused (an interface without an answer)."""
        try:
            return self.apply(files, form, values)
        except forms.FormError as e:
            self.assertEqual([r for r, _f in e.reasons], ["interface-without-answer"])
            return dict(files)

    def test_rebuilt_equals_the_intake_on_the_tip(self):
        rebuilt, same, other_files, _alone = self.check_rebuilt(self.SEED, False, self.CASES)
        self.assertGreaterEqual(rebuilt, 200)
        self.assertGreaterEqual(same, 20)
        self.assertGreaterEqual(other_files, 50)

    def test_rebuilt_equals_the_intake_with_interfaces(self):
        """The same with declarations (S80): added to an answer that is there, sent with an answer, and kept, per
        variant, by a later answer without one."""
        rebuilt, same, _other_files, alone = self.check_rebuilt(self.SEED + 1, True, 60)
        self.assertGreaterEqual(rebuilt, 30)
        self.assertGreaterEqual(same, 5)
        self.assertGreaterEqual(alone, 5)

    def test_every_submission_is_read_back(self):
        """S81: with four variants, any answer or declaration a form can write is read back from the two files, so
        that it can be applied again: a declaration for some of the variants, for variants with different answers,
        with a source the answer cites already, an answer that keeps the declarations that are there."""
        rng = random.Random(20261224)
        names = ["a", "b", "c", "d"]
        sources = [{"type": "manual", "title": "Title %d" % i} for i in range(3)]
        count = {"answer": 0, "alone": 0}

        def submission():
            entry = {}
            if rng.random() < 0.7:
                entry["variants"] = rng.sample(names, rng.randint(1, 4))
            if rng.random() < 0.5:
                entry["interface"] = "f(in: int): %s" % rng.choice(["int", "uint"])
            else:
                entry["status"] = rng.choice(["yes", "partial", "no"])
                if rng.random() < 0.5:
                    entry["notes"] = "Note %d" % rng.randint(1, 2)
                if entry["status"] != "no" and rng.random() < 0.4:
                    entry["interface"] = "f(in: int): %s" % rng.choice(["int", "uint"])
            return "k", entry, rng.choice(sources), rng.choice([None, None, "p. 1", "p. 2"])

        def apply(doc, one):
            return automation._apply_form_statements(doc, "statements", [one], names)

        for case in range(3000):
            doc = {"product": "p", "area": "x", "sources": {}, "statements": {}}
            for _ in range(rng.randint(0, 4)):
                doc = apply(doc, submission())[1]
            one = submission()
            text, head = apply(doc, one)
            old, new = (automation._resolved_statements(d, "statements") for d in (doc, head))
            changes = automation.statement_changes(old, new)
            if not changes:
                continue
            found = automation._form_statements(doc, head, changes, "statements", names)
            self.assertEqual(automation._apply_form_statements(doc, "statements", found, names)[0], text, (case, one))
            count["alone" if forms.interface_only(one[1]) else "answer"] += 1
        self.assertGreaterEqual(min(count.values()), 400, count)

    def check_rebuilt(self, seed, interfaces, cases):
        rng = random.Random(seed)
        rebuilt = same = other_files = alone = 0
        for case in range(cases):
            base = dict(self.start)
            answered = []                    # the statements the base got, for a submission that adds to one of them
            for _ in range(rng.randint(0, 2 if not interfaces else 6)):
                form, values, key = self.random_values(rng, interfaces=interfaces)
                base = self.apply_if_taken(base, form, values)
                answered.append(key)
            again = rng.choice(answered) if interfaces and answered and rng.random() < 0.7 else None
            form, values, key = self.random_values(rng, again, interfaces)
            head = self.apply_if_taken(base, form, values)
            changed = sorted(p for p in head if head[p] != base.get(p))
            if not changed:
                continue                 # the same answers as an earlier submission: nothing to apply
            self.assertEqual(len(changed), 1, (case, values))
            rel = changed[0]
            main = dict(base)
            for k in range(rng.randint(1, 3)):
                if k == 0 and rng.random() < 0.2:
                    f2, v2, _ = self.random_values(rng, key, interfaces)             # the same statement
                else:
                    f2, v2, k2 = self.random_values(rng, interfaces=interfaces)
                    if k2 == key:
                        continue
                main = self.apply_if_taken(main, f2, v2)
            if any(main[p] != base.get(p) for p in main if p != rel):
                other_files += 1
            paths = [rel, "products/%s.json" % key[2]]
            kind, value = automation.rebuild_statement_files(
                [rel], {p: base.get(p) for p in paths}, {p: head.get(p) for p in paths},
                {p: main.get(p) for p in paths}, self.limits)
            field = forms.statement_file(rel)[2]

            def resolved(data):
                doc = loads_bytes(data, self.limits) if data is not None else forms.empty_statement_doc(rel)
                return automation._resolved_statements(doc, field)
            b_res, h_res, m_res = resolved(base.get(rel)), resolved(head[rel]), resolved(main.get(rel))
            original = automation.statement_changes(b_res, h_res)
            touched = any(m_res.get(k) != b_res.get(k) for k in original)
            if touched:
                self.assertEqual((kind, value), ("same-statement", rel), case)
                same += 1
                continue
            self.assertEqual(kind, "rebuilt", (case, value))
            expected = self.intake(main, form, values)
            self.assertEqual(value, expected, case)
            self.assertEqual(automation.statement_changes(m_res, resolved(value[rel])), original, case)
            rebuilt += 1
            alone += "interface" in values and "status" not in values and "value" not in values
        return rebuilt, same, other_files, alone


# ---------------------------------------------------------------------------
class DirectoryMovedTest(unittest.TestCase):
    """[P2-1] A directory above a path that the pull request adds or changes exists in the merge base and not at the
    tip: base-conflict."""

    def e(self, sha):
        return ("100644", "blob", sha * 40, 1)

    def test_directory_moved_on_the_default_branch(self):
        base = {"d/a": self.e("1"), "d/b": self.e("2")}
        main = {"e/a": self.e("1"), "e/b": self.e("2")}
        head = dict(base, **{"d/c": self.e("3")})
        _result, clean = collect.overlay(main, base, collect.pull_changes(base, head))
        self.assertFalse(clean)

    def test_nested_directories(self):
        base = {"d/x/a": self.e("1"), "keep": self.e("2")}
        main = {"e/x/a": self.e("1"), "keep": self.e("2")}
        for added in ("d/x/c", "d/x/y/c", "d/c"):
            with self.subTest(added):
                head = dict(base, **{added: self.e("3")})
                self.assertFalse(collect.overlay(main, base, collect.pull_changes(base, head))[1])
        # d/x moved, d stays (another file in d): d/c is clean, d/x/c is not
        base2 = {"d/x/a": self.e("1"), "d/k": self.e("2")}
        main2 = {"e/x/a": self.e("1"), "d/k": self.e("2")}
        self.assertTrue(collect.overlay(main2, base2, collect.pull_changes(base2, dict(base2, **{"d/c": self.e(
            "3")})))[1])
        self.assertFalse(collect.overlay(main2, base2, collect.pull_changes(base2, dict(base2, **{"d/x/c": self.e(
            "3")})))[1])

    def test_directory_removed_without_a_move(self):
        base = {"d/a": self.e("1"), "k": self.e("2")}
        main = {"k": self.e("2")}
        head = dict(base, **{"d/c": self.e("3")})
        self.assertFalse(collect.overlay(main, base, collect.pull_changes(base, head))[1])

    def test_new_directory_is_not_affected(self):
        base = {"support/p1/a.json": self.e("1")}
        main = {"support/p1/a.json": self.e("1"), "support/p2/a.json": self.e("2")}
        head = dict(base, **{"support/newp/a.json": self.e("3"), "products/newp.json": self.e("4")})
        result, clean = collect.overlay(main, base, collect.pull_changes(base, head))
        self.assertTrue(clean)
        self.assertEqual(sorted(result), ["products/newp.json", "support/newp/a.json", "support/p1/a.json",
                                          "support/p2/a.json"])

    def test_judgment_holds_it(self):
        s = Scenario()
        try:
            old = "support/demo-beta/alpha.json"
            s.pr(50, {"support/demo-beta/beta.json": b'{"x": 1}\n'})
            s.fake.dynamic_mergeable.discard(50)        # the tools' own check decides
            files = s.fake.tree_files(s.fake.refs["main"])
            data = files.pop(old)
            files["support/demo-gamma/alpha.json"] = data
            s.fake.set_main(files, "move a directory")
            d = s.judge(50, merge=True)
            self.assertEqual((d.outcome, d.kind, d.codes()), ("hold", "retry", ["base-conflict"]))
            self.assertEqual(s.fake.merged, [])
        finally:
            s.close()


if __name__ == "__main__":
    unittest.main()
