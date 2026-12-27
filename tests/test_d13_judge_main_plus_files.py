"""The judgment reads the default branch tip plus the pull request's changes, not GitHub's test merge commit.

Seen on GitHub (docs/operations.md chapter 1): after the default
branch moves, an open pull request keeps its old test merge commit (merge_commit_sha) and its old base.sha, while
mergeable is computed again against the current tip and the merge request merges onto the current tip. The fake
(tests/fakegh.py) behaves the same way. The judgment therefore judges the tree the squash merge will produce:

- the tree of the tip (read by sha in this judgment) with the changes between the merge base (from compare) and
  the head applied; the files list must name exactly those paths (files-mismatch otherwise);
- every changed path must have the same entry in the merge base and at the tip (base-conflict otherwise; also
  a file/directory collision); mergeable false is held with base-conflict at once;
- the merge is made only onto the judged tip: when the tip moved before the merge, the pull request is judged
  again (at most automation.REJUDGE_MAX times per run, then base-moved); the merge request pins the judged head;
- after the merge, the squash commit's tree and parent must be the judged ones (merged-tree-mismatch halts).

GitOracleTest checks with git itself that the judged tree equals a real three-way merge whenever base-conflict
lets a pull request through.
"""

import json
import os
import random
import shutil
import subprocess
import unittest

from tests import helpers
from tests.fakegh import R, blob_sha
from tests.p2util import Scenario
from tools.compat import automation, collect
from tools.compat.errors import REASONS
from tools.compat.gh import git_tree_sha

ALPHA = "support/demo-alpha/alpha.json"
ALPHA_BETA = "support/demo-alpha/beta.json"
BETA_ALPHA = "support/demo-beta/alpha.json"
MAIN_REF = R + "/git/ref/heads/main"


def notes(text, key="alpha.lit.one"):
    def f(doc):
        doc["statements"][key]["notes"] = text
    return f


def owner_push(s, changes, message="owner commit"):
    """A commit on the default branch that is not a merge of a pull request (for example the owner's push)."""
    files = s.fake.tree_files(s.fake.refs["main"])
    for p, v in changes.items():
        if v is None:
            files.pop(p, None)
        else:
            files[p] = v
    return s.fake.set_main(files, message)


def static_mergeable(s, n):
    """Serve mergeable as given (true): GitHub's line-level merge may merge what the fake's path-level merge
    calls a conflict; these tests check the tools' own overlap check."""
    s.fake.dynamic_mergeable.discard(n)


def events(s):
    return [json.loads(line) for line in s.out.getvalue().splitlines() if line.startswith("{")]


def halt_issues(s):
    return [i for i in s.fake.issues.values() if "automerge-halted" in [lb["name"] for lb in i.get("labels", [])]
            and i.get("state", "open") == "open"]


def flat(fake, commit):
    return dict(fake.trees[fake.commits[commit]["tree"]])


# ---------------------------------------------------------------------------
class SequenceTest(unittest.TestCase):
    """The sequence that held every other submission on GitHub: three valid queued pull requests of three
    accounts, all opened on one tip. GitHub keeps their old test merge commits after each merge; the first read
    after the tip moved answers mergeable null. All three merge in one sweep, each onto the tip the previous merge
    left. (With the code before 2026-11-21, the second and the third were held with base-moved.)"""

    def test_three_queued_merge_in_one_sweep(self):
        s = Scenario()
        try:
            s.fake.null_after_move = True
            s.fake.add_user("example-third")
            spec = {29: (ALPHA, "example-user", "alpha.lit.one"), 30: (BETA_ALPHA, "example-other", "alpha.lit.one"),
                    31: (ALPHA_BETA, "example-third", "beta.obj.make")}
            tip0 = s.fake.refs["main"]
            test_merges = {}
            for n, (path, login, key) in spec.items():
                s.pr(n, {path: s.edited(path, notes("n%d" % n, key))}, author=login, labels=("merge-queued",))
                test_merges[n] = s.fake.pulls[n]["merge_commit_sha"]
            res = automation.sweep(s.ctx())
            self.assertEqual(s.fake.merged, [29, 30, 31])
            self.assertEqual({n: (d.outcome, d.codes()) for n, d in res.items()},
                             {29: ("merge", []), 30: ("merge", []), 31: ("merge", [])})
            # each squash commit sits on the previous one and adds exactly its pull request's file
            parent = tip0
            for n, (path, _login, key) in spec.items():
                c = s.fake.pulls[n]["merge_commit_sha"]
                self.assertEqual(s.fake.commits[c]["parents"], [parent])
                expected = flat(s.fake, parent)
                expected[path] = ("100644", blob_sha(s.edited(path, notes("n%d" % n, key))))
                self.assertEqual(flat(s.fake, c), expected, n)
                parent = c
            self.assertEqual(s.fake.refs["main"], parent)
            # the old test merge commits were never read; GitHub's first read after each move answered null
            self.assertEqual([c for c in s.fake.calls if any(t in c[1] for t in test_merges.values())], [])
            self.assertEqual(s.fake.waits, [3, 3])
            self.assertEqual(halt_issues(s), [])
            self.assertNotIn("main-moved", [e.get("event") for e in events(s)])
        finally:
            s.close()


# ---------------------------------------------------------------------------
class OverlapTest(unittest.TestCase):
    """The default branch changed a path of the pull request since the merge base: base-conflict
    (hold-retry), nothing merged, and the comment tells the contributor to update the branch."""

    def setUp(self):
        self.s = Scenario()

    def tearDown(self):
        self.s.close()

    def held(self, n, pr_changes, main_changes):
        s = self.s
        s.pr(n, pr_changes)
        static_mergeable(s, n)
        owner_push(s, main_changes)
        d = s.judge(n, merge=True)
        self.assertEqual((d.outcome, d.kind, d.codes()), ("hold", "retry", ["base-conflict"]), d)
        self.assertEqual((s.fake.merged, s.labels(n)), ([], ["hold-retry"]))
        body = s.comment(n)
        self.assertIn("- `base-conflict`: ", body)
        self.assertIn("merge the default branch into it or rebase it onto the default branch, and push", body)
        return d

    def test_main_modified_the_same_file(self):
        s = self.s
        self.held(40, {ALPHA: s.edited(ALPHA, notes("pr"))}, {ALPHA: s.edited(ALPHA, notes("owner"))})

    def test_main_added_the_same_new_path(self):
        new = "support/demo-alpha/gamma.json"
        self.held(41, {new: b'{"pr": 1}\n'}, {new: b'{"owner": 1}\n'})

    def test_main_removed_a_file_the_pull_request_modifies(self):
        s = self.s
        self.held(42, {ALPHA_BETA: s.edited(ALPHA_BETA, notes("pr", "beta.obj.make"))}, {ALPHA_BETA: None})

    def test_pull_request_removes_a_file_main_modified(self):
        s = self.s
        self.held(43, {ALPHA_BETA: None}, {ALPHA_BETA: s.edited(ALPHA_BETA, notes("owner", "beta.obj.make"))})

    def test_file_under_a_file_of_main(self):
        # main added the file docs/x; the pull request adds docs/x/y.md (git: a file/directory conflict)
        self.held(44, {"docs/x/y.md": b"y\n"}, {"docs/x": b"x\n"})

    def test_file_where_main_has_a_directory(self):
        self.held(45, {"docs/y": b"y\n"}, {"docs/y/z.md": b"z\n"})

    def test_same_change_on_both_sides_is_held_too(self):
        # stricter than git: identical edits on both sides merge cleanly in git, the tools hold them
        s = self.s
        same = s.edited(ALPHA, notes("same"))
        self.held(46, {ALPHA: same}, {ALPHA: same})

    def test_far_behind_merge_base_with_untouched_paths_merges(self):
        s = self.s
        pr = s.edited(ALPHA, notes("pr"))
        s.pr(47, {ALPHA: pr})
        base = s.fake.refs["main"]
        for k in range(3):
            owner_push(s, {BETA_ALPHA: s.edited(BETA_ALPHA, notes("owner%d" % k)), "docs/n%d.md" % k: b"n\n"})
        tip = s.fake.refs["main"]
        d = s.judge(47, merge=True)
        self.assertEqual((d.outcome, s.fake.merged), ("merge", [47]))
        merged = s.fake.pulls[47]["merge_commit_sha"]
        expected = flat(s.fake, tip)
        expected[ALPHA] = ("100644", blob_sha(pr))
        self.assertEqual((s.fake.commits[merged]["parents"], flat(s.fake, merged)), ([tip], expected))
        compares = [c[1] for c in s.fake.calls if "/compare/" in c[1]]
        self.assertEqual(compares, ["GET %s/compare/%s...%s" % (R, tip, s.fake.pulls[47]["head"]["sha"])])
        self.assertEqual(s.fake.merge_base(tip, s.fake.pulls[47]["head"]["sha"]), base)
        self.assertEqual(halt_issues(s), [])

    def test_mergeable_false_is_held_without_reading_further(self):
        # GitHub's own verdict against the current tip (the fake's path-level merge conflicts)
        s = self.s
        s.pr(48, {ALPHA: s.edited(ALPHA, notes("pr"))})
        owner_push(s, {ALPHA: s.edited(ALPHA, notes("owner"))})
        start = len(s.fake.calls)
        d = s.judge(48, merge=True)
        self.assertEqual((d.outcome, d.kind, d.codes()), ("hold", "retry", ["base-conflict"]))
        self.assertEqual([c for c in s.fake.calls[start:] if "/compare/" in c[1] or "/git/" in c[1]
                          or "/files" in c[1]], [])

    def test_mergeable_false_without_overlap_is_held_not_rejected(self):
        s = self.s
        s.pr(49, {ALPHA: s.edited(ALPHA, notes("pr"))}, mergeable=False)
        d = s.judge(49, merge=True)
        self.assertEqual((d.outcome, d.kind, d.row, d.codes()), ("hold", "retry", 10, ["base-conflict"]))
        self.assertEqual(s.fake.merged, [])

    def test_texts(self):
        text = REASONS["base-conflict"]
        for words in ("merge the default branch into it or rebase it onto the default branch, and push",
                      "submit again only when the comment also names base-conflict-same-statement",
                      "also when git could merge"):
            self.assertIn(words, text)
        # the form route: submitting again is needed only when the same statement was changed
        self.assertIn("close the Issue and, once the bot has closed its pull request, submit the form again",
                      REASONS["base-conflict-same-statement"])
        with open(os.path.join(helpers.REPO, "CONTRIBUTING.md"), encoding="utf-8") as f:
            contributing = f.read()
        english, japanese = contributing.split("## 日本語", 1)
        for part in (english, japanese):
            self.assertIn("`base-conflict`", part)
            self.assertIn("`files-mismatch`", part)
        self.assertIn("| `base-conflict` | %s |" % text, contributing)
        self.assertIn("| `files-mismatch` | %s |" % REASONS["files-mismatch"], contributing)


# ---------------------------------------------------------------------------
class FilesListTest(unittest.TestCase):
    """The files list of the pull request must name exactly the paths of the tree difference (merge base to
    head; a rename counts with both names). Its statuses keep their role in rule 1."""

    def setUp(self):
        self.s = Scenario()

    def tearDown(self):
        self.s.close()

    def entry(self, path, status="modified"):
        return {"filename": path, "status": status, "sha": "3" * 40}

    def test_files_list_omits_a_changed_path(self):
        s = self.s
        s.pr(60, {ALPHA: s.edited(ALPHA, notes("x")), "support/demo-alpha/hidden.json": b"{}\n"},
             files_override=[self.entry(ALPHA)], changed_files=1)
        d = s.judge(60, merge=True)
        self.assertEqual((d.outcome, d.kind, d.codes()), ("hold", "retry", ["files-mismatch"]))
        self.assertEqual(s.fake.merged, [])

    def test_files_list_names_a_path_that_did_not_change(self):
        s = self.s
        s.pr(61, {ALPHA: s.edited(ALPHA, notes("x"))},
             files_override=[self.entry(ALPHA), self.entry(BETA_ALPHA)], changed_files=2)
        d = s.judge(61, merge=True)
        self.assertEqual((d.outcome, d.kind, d.codes()), ("hold", "retry", ["files-mismatch"]))
        self.assertEqual(s.fake.merged, [])

    def test_mode_only_change_uses_the_head_mode(self):
        # a mode change is a changed path of the tree difference; GitHub lists it with status "changed"
        s = self.s
        data = s.fake.tree_files(s.fake.refs["main"])[ALPHA]
        s.pr(62, {ALPHA: data}, statuses={ALPHA: "changed"}, modes={ALPHA: ("100755", "blob")})
        d = s.judge(62, merge=True)
        self.assertEqual((d.outcome, d.row), ("reject", 1))
        self.assertIn("file-mode", d.codes())
        self.assertIn("file-status", d.codes())

    # Rule-1 cases (renames in both forms GitHub reports, symlink, submodule, 41 files, protected path): the
    # outcomes are those of the code that judged the test merge commit as well.
    def rename(self, n, edit, as_renamed):
        s = self.s
        old = ALPHA_BETA
        new = "support/demo-alpha/gamma.json"
        data = s.fake.tree_files(s.fake.refs["main"])[old]
        if edit:
            data = s.edited(old, notes("moved", "beta.obj.make"))
        if as_renamed:
            s.pr(n, {new: data}, statuses={new: "renamed"}, previous={new: old})
        else:
            s.pr(n, {old: None, new: data})
        return s.judge(n)

    def test_pure_rename_reported_as_renamed(self):
        d = self.rename(63, False, True)
        self.assertEqual((d.outcome, d.row, d.codes()), ("reject", 1, ["file-status"]))

    def test_rename_with_edit_reported_as_renamed(self):
        d = self.rename(64, True, True)
        self.assertEqual((d.outcome, d.row, d.codes()), ("reject", 1, ["file-status"]))

    def test_rename_reported_as_removed_and_added(self):
        d = self.rename(65, False, False)
        self.assertEqual((d.outcome, d.row), ("reject", 2))
        self.assertIn("area-file-mismatch", d.codes())

    def test_symlink_and_submodule(self):
        s = self.s
        s.pr(66, {ALPHA: s.edited(ALPHA, notes("x"))}, modes={ALPHA: ("120000", "blob")})
        self.assertEqual(s.judge(66).codes(), ["file-mode"])
        s.pr(67, {"support/demo-alpha/sub.json": b"x"}, author="example-u2",
             modes={"support/demo-alpha/sub.json": ("160000", "commit")})
        self.assertEqual(s.judge(67).codes(), ["file-mode"])

    def test_41_files_and_protected_path(self):
        s = self.s
        s.pr(68, {"docs/f%02d.md" % k: b"x\n" for k in range(41)})
        d = s.judge(68)
        self.assertEqual((d.outcome, d.row, d.codes()), ("reject", 1, ["too-many-files"]))
        s.pr(69, {"tools/compat/evil.py": b"x = 1\n"}, author="example-u3")
        d = s.judge(69)
        self.assertEqual((d.outcome, d.kind, d.row, d.codes()), ("hold", "owner-review", 4, ["path-owner-review"]))


# ---------------------------------------------------------------------------
class PinTest(unittest.TestCase):
    """The tip and the head the judgment read are the ones merged."""

    def setUp(self):
        self.s = Scenario()
        self.s.pr(70, {ALPHA: self.s.edited(ALPHA, notes("pr"))}, labels=("merge-queued",))

    def tearDown(self):
        self.s.close()

    def on_merge_step_ref_read(self, action, times):
        """Run action(k) right before the default branch ref is answered to the merge step (every second read of
        the ref in one judge_pr: the judgment reads it first, _merge right before the merge request), at most
        `times` times."""
        fake = self.s.fake
        real = fake._get
        state = {"reads": 0, "done": 0}

        def get(path, params):
            if path == MAIN_REF:
                state["reads"] += 1
                if state["reads"] % 2 == 0 and state["done"] < times:
                    action(state["done"])
                    state["done"] += 1
            return real(path, params)
        fake._get = get

    def owner_moves(self, k):
        owner_push(self.s, {BETA_ALPHA: self.s.edited(BETA_ALPHA, notes("owner%d" % k))})

    def test_tip_moved_once_is_judged_again_and_merged(self):
        s = self.s
        self.on_merge_step_ref_read(self.owner_moves, 1)
        d = s.judge(70, merge=True)
        self.assertEqual((d.outcome, s.fake.merged), ("merge", [70]))
        moved = [e for e in events(s) if e.get("event") == "main-moved"]
        self.assertEqual(moved, [{"event": "main-moved", "number": 70, "rejudged": 1}])
        merged = s.fake.pulls[70]["merge_commit_sha"]
        tip = s.fake.commits[merged]["parents"][0]
        self.assertEqual(flat(s.fake, tip)[BETA_ALPHA][1], blob_sha(s.edited(BETA_ALPHA, notes("owner0"))))
        self.assertEqual(halt_issues(s), [])
        self.assertEqual(len([c for c in s.fake.calls if c[1].startswith("GET %s/compare/" % R)]), 2)

    def test_tip_moved_three_times_is_held_and_nothing_merged(self):
        s = self.s
        self.on_merge_step_ref_read(self.owner_moves, 3)
        d = s.judge(70, merge=True)
        self.assertEqual((d.outcome, d.kind, d.codes()), ("hold", "retry", ["base-moved"]))
        self.assertEqual((s.fake.merged, s.labels(70)), ([], ["hold-retry"]))
        self.assertEqual([e.get("rejudged") for e in events(s) if e.get("event") == "main-moved"],
                         [1, 2][:automation.REJUDGE_MAX])
        self.assertEqual(len([c for c in s.fake.calls if c[1].startswith("GET %s/compare/" % R)]),
                         automation.REJUDGE_MAX + 1)
        self.assertEqual([c for c in s.fake.mutating() if c[1].endswith("/merge")], [])
        self.assertIn("- `base-moved`: ", s.comment(70))

    def test_tip_moved_in_the_sweep_is_judged_again_in_the_same_run(self):
        s = self.s
        self.on_merge_step_ref_read(self.owner_moves, 1)
        res = automation.sweep(s.ctx())
        self.assertEqual((res[70].outcome, s.fake.merged), ("merge", [70]))

    def test_head_moved_after_the_judgment_is_not_merged(self):
        # a push to the pull request after the judgment read its head: the merge request names the judged head,
        # GitHub answers 409, nothing is merged
        s = self.s

        def push(_k):
            s.pr(70, {ALPHA: s.edited(ALPHA, notes("pushed later"))}, labels=("merge-queued",))
        self.on_merge_step_ref_read(push, 1)
        d = s.judge(70, merge=True)
        self.assertEqual((d.outcome, d.kind, d.codes()), ("hold", "retry", ["merge-refused-head-moved"]))
        self.assertEqual(s.fake.merged, [])

    def test_merged_commit_with_another_tree_halts(self):
        # the squash commit's tree is not the judged one
        s = self.s
        fake = s.fake
        real = fake._write

        def write(method, path, body):
            status, value = real(method, path, body)
            if method == "PUT" and path.endswith("/merge") and status == 200:
                c = fake.commits[value["sha"]]
                t = dict(fake.trees[c["tree"]])
                t["support/demo-alpha/extra.json"] = ("100644", fake.put_blob(b"{}\n"))
                c["tree"] = fake.put_tree(t)
            return status, value
        fake._write = write
        s.judge(70, merge=True)
        self.assertEqual(fake.merged, [70])
        self.assertEqual(len(halt_issues(s)), 1)
        self.assertIn("merged-tree-mismatch", halt_issues(s)[0]["body"])

    def test_tip_moved_between_the_last_read_and_the_merge_request_halts(self):
        # the window that no read can close: GitHub merges onto whatever the tip is when the merge request
        # arrives; the squash commit then has another parent and tree than judged, and the run halts
        s = self.s
        fake = s.fake
        real = fake._write

        def write(method, path, body):
            if method == "PUT" and path.endswith("/merge"):
                self.owner_moves(9)
            return real(method, path, body)
        fake._write = write
        s.judge(70, merge=True)
        self.assertEqual(fake.merged, [70])
        self.assertIn("merged-tree-mismatch", halt_issues(s)[0]["body"])

    def test_merge_request_names_the_judged_head(self):
        s = self.s
        head = s.fake.pulls[70]["head"]["sha"]
        s.judge(70, merge=True)
        merges = [c for c in s.fake.mutating() if c[1].endswith("/pulls/70/merge")]
        self.assertEqual([c[2]["sha"] for c in merges], [head])


# ---------------------------------------------------------------------------
class PartialDataTest(unittest.TestCase):
    """A truncated or incomplete tree listing, or a failed read of compare or a tree: hold and retry."""

    def setUp(self):
        self.s = Scenario()
        self.s.pr(80, {ALPHA: self.s.edited(ALPHA, notes("pr"))})

    def tearDown(self):
        self.s.close()

    def test_truncated_listing(self):
        self.s.fake.truncate = True
        d = self.s.judge(80, merge=True)
        self.assertEqual((d.kind, d.codes(), self.s.fake.merged), ("retry", ["tree-truncated"], []))

    def test_listing_without_one_entry(self):
        fake = self.s.fake
        real = fake._get

        def get(path, params):
            status, value = real(path, params)
            if "/git/trees/" in path:
                value["tree"] = [e for e in value["tree"] if e["path"] != BETA_ALPHA]
            return status, value
        fake._get = get
        d = self.s.judge(80, merge=True)
        self.assertEqual((d.kind, d.codes(), fake.merged), ("retry", ["tree-truncated"], []))

    def test_failed_compare(self):
        # also the answer for a head that the base repository's API cannot read (a fork head, not tried on
        # GitHub): hold and retry, never a judgment on partial data
        fake = self.s.fake
        fake.fail.add("%s/compare/%s...%s" % (R, fake.refs["main"], fake.pulls[80]["head"]["sha"]))
        d = self.s.judge(80, merge=True)
        self.assertEqual((d.kind, d.codes(), fake.merged), ("retry", ["api-error"], []))

    def test_compare_without_merge_base(self):
        fake = self.s.fake
        real = fake._get

        def get(path, params):
            status, value = real(path, params)
            if "/compare/" in path:
                value.pop("merge_base_commit", None)
            return status, value
        fake._get = get
        d = self.s.judge(80, merge=True)
        self.assertEqual((d.kind, d.codes(), fake.merged), ("retry", ["api-error"], []))

    def test_failed_head_tree(self):
        fake = self.s.fake
        head_tree = fake.commits[fake.pulls[80]["head"]["sha"]]["tree"]
        fake.fail.add("%s/git/trees/%s" % (R, head_tree))
        d = self.s.judge(80, merge=True)
        self.assertEqual((d.kind, d.codes(), fake.merged), ("retry", ["api-error"], []))


# ---------------------------------------------------------------------------
class OverlayUnitTest(unittest.TestCase):
    def e(self, sha, mode="100644"):
        return (mode, "commit" if mode == "160000" else "blob", sha * 40, None if mode == "160000" else 1)

    def test_overlay_and_changes(self):
        base = {"a": self.e("1"), "d/x": self.e("2"), "d/y": self.e("3")}
        head = {"a": self.e("1", "100755"), "d/x": self.e("4"), "n": self.e("5")}
        main = {"a": self.e("1"), "d/x": self.e("2"), "d/y": self.e("3"), "m": self.e("6")}
        changes = collect.pull_changes(base, head)
        self.assertEqual(sorted(changes), ["a", "d/x", "d/y", "n"])
        result, clean = collect.overlay(main, base, changes)
        self.assertTrue(clean)
        self.assertEqual(result, {"a": self.e("1", "100755"), "d/x": self.e("4"), "n": self.e("5"),
                                  "m": self.e("6")})

    def test_tree_sha_rejects_a_file_directory_collision(self):
        self.assertIsNone(git_tree_sha({"a": ("100644", "1" * 40), "a/b": ("100644", "2" * 40)}))
        self.assertEqual(git_tree_sha({}), "4b825dc642cb6eb9a060e54bf8d69288fbee4904")   # git's empty tree


# ---------------------------------------------------------------------------
# Names that exercise git's tree order: a directory sorts as its name followed by "/", so "a-b" and "a.json" come
# before a directory "a" and "a0" after it, while a file "a" comes before all of them. A local tree id with the
# wrong order differs from git's for such trees.
NAMES = ("a", "a.json", "a-b", "a0", "b", "c.json", "x-y")
DIRS = ("", "a", "b", "a/b", "b/c.json", "d", "d/a", "a-b", "a0")
MODES = ("100644",) * 7 + ("100755", "100755", "120000", "160000")
# directories the default branch moves files to in the rename cases (never used by the generated trees)
MOVED_TO = ("e", "e/f", "a.json.d", "a-c")


class GitOracleTest(unittest.TestCase):
    """Over generated trees and pull requests (nested paths, removals, mode changes, symlinks, submodules,
    file/directory collisions), whenever collect.overlay lets a pull request through (clean), the tree it gives
    is the tree of git's own three-way merge (git merge-tree --write-tree of the default branch tip and the head;
    git finds the merge base itself). The tree ids computed by gh.git_tree_sha equal git's for every generated
    tree. Skipped when git (2.38 or later, for merge-tree --write-tree) is not available."""

    CASES = 500
    SEED = 20261121

    def setUp(self):
        self.git = shutil.which("git")
        if self.git is None:
            self.skipTest("git is not available: this test uses git merge-tree as the oracle")
        self.tmp = helpers.new_tmp()
        self.repo = os.path.join(self.tmp, "oracle")
        os.makedirs(self.repo)
        self.run_git("init", "-q", ".")
        probe = subprocess.run([self.git, "merge-tree", "--write-tree", "-h"], cwd=self.repo, capture_output=True)
        if b"--write-tree" not in probe.stdout + probe.stderr:
            self.skipTest("git merge-tree --write-tree is not available (git 2.38 or later is needed)")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_git(self, *args, stdin=None, check=True):
        env = dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        r = subprocess.run([self.git, *args], cwd=self.repo, input=stdin, capture_output=True, env=env)
        if check and r.returncode != 0:
            raise AssertionError("git %s: %s" % (args, r.stderr.decode("utf-8", "replace")))
        return r

    @staticmethod
    def consistent(tree, path):
        parts = path.split("/")
        if any("/".join(parts[:k]) in tree for k in range(1, len(parts))):
            return False
        return not any(p.startswith(path + "/") for p in tree)

    def content(self, rng, mode):
        if mode == "160000":
            return "%040x" % rng.getrandbits(160)
        lines = rng.randint(1, 3)
        return "".join("%032x\n" % rng.getrandbits(128) for _ in range(lines)).encode("ascii")

    def random_path(self, rng):
        d = rng.choice(DIRS)
        return (d + "/" if d else "") + rng.choice(NAMES)

    def mutate(self, rng, tree, ops, prefer=()):
        tree = dict(tree)
        for _ in range(ops):
            kind = rng.random()
            existing = sorted(tree)
            if prefer and rng.random() < 0.4:
                path = rng.choice(sorted(prefer))
            elif existing and kind < 0.6:
                path = rng.choice(existing)
            else:
                path = self.random_path(rng)
            if path in tree and rng.random() < 0.3:
                del tree[path]
                continue
            if path in tree and rng.random() < 0.3 and tree[path][0] != "160000":
                mode = rng.choice(("100644", "100755", "120000"))
                tree[path] = (mode, tree[path][1])
                continue
            mode = rng.choice(MODES)
            rest = {p: v for p, v in tree.items() if p != path}
            if self.consistent(rest, path):
                rest[path] = (mode, self.content(rng, mode))
                tree = rest
        return tree

    def generate(self, rng):
        base = {}
        for _ in range(rng.randint(0, 8)):
            path = self.random_path(rng)
            if self.consistent(base, path) and path not in base:
                mode = rng.choice(MODES)
                base[path] = (mode, self.content(rng, mode))
        main = self.mutate(rng, base, rng.randint(0, 3))
        touched = {p for p in set(base) | set(main) if base.get(p) != main.get(p)}
        head = self.mutate(rng, base, rng.randint(1, 4), prefer=touched)
        return base, main, head

    def generate_rename(self, rng):
        """A merge base with a directory of 2-3 files (and other files), a default branch that moved the files of
        that directory to a new one (all of them: git detects a directory rename; or only some: the directory
        stays), and a head that adds files in the old directory (also nested) or elsewhere, or changes another
        file. git detects the moves as renames (same content)."""
        base = {}
        src = rng.choice(("d", "a", "a/b", "b", "a-b"))
        for name in rng.sample(NAMES, rng.randint(2, 3)):
            base[src + "/" + name] = ("100644", self.content(rng, "100644"))
        for _ in range(rng.randint(0, 3)):
            path = self.random_path(rng)
            if path not in base and not path.startswith(src + "/") and self.consistent(base, path):
                mode = rng.choice(MODES)
                base[path] = (mode, self.content(rng, mode))
        moved = sorted(p for p in base if p.startswith(src + "/") and "/" not in p[len(src) + 1:])
        dst = rng.choice(MOVED_TO)
        if rng.random() < 0.3:
            moved = moved[:-1]                  # the directory keeps one file: no directory rename in git
        main = {p: v for p, v in base.items() if p not in moved}
        for p in moved:
            main[dst + "/" + p[len(src) + 1:]] = base[p]
        head = dict(base)
        kind = rng.random()
        if kind < 0.6:
            for _ in range(rng.randint(1, 2)):
                path = src + "/" + rng.choice(("new", "n/new", "a0", "x-y"))
                if path not in head and self.consistent(head, path):
                    head[path] = ("100644", self.content(rng, "100644"))
        elif kind < 0.8:
            path = rng.choice(("top", "z/new", "a.json"))
            if path not in head and self.consistent(head, path):
                head[path] = ("100644", self.content(rng, "100644"))
        else:
            others = sorted(p for p in base if not p.startswith(src + "/") and base[p][0] != "160000")
            if others:
                head[others[0]] = (head[others[0]][0], self.content(rng, "100644"))
        if head == base:
            head["top2"] = ("100644", self.content(rng, "100644"))
        return base, main, head

    @staticmethod
    def leaves(tree):
        out = {}
        for p, (mode, data) in tree.items():
            if mode == "160000":
                out[p] = (mode, "commit", data, None)
            else:
                out[p] = (mode, "blob", blob_sha(data), len(data))
        return out

    def fast_import(self, cases):
        chunks = []
        mark = [0]

        def blob(data):
            mark[0] += 1
            chunks.append(b"blob\nmark :%d\ndata %d\n%s\n" % (mark[0], len(data), data))
            return mark[0]

        for i, trees in enumerate(cases):
            for name, tree in zip(("b", "m", "h"), trees):
                lines = []
                for p, (mode, data) in sorted(tree.items()):
                    if mode == "160000":
                        lines.append(b"M 160000 %s %s\n" % (data.encode("ascii"), p.encode("ascii")))
                    else:
                        lines.append(b"M %s :%d %s\n" % (mode.encode("ascii"), blob(data), p.encode("ascii")))
                head = b"commit refs/heads/%s%d\ncommitter t <t@example.invalid> 0 +0000\ndata 0\n" % (
                    name.encode("ascii"), i)
                if name != "b":
                    head += b"from refs/heads/b%d\n" % i
                chunks.append(head + b"deleteall\n" + b"".join(lines) + b"\n")
        self.run_git("fast-import", "--quiet", stdin=b"".join(chunks))

    RENAME_CASES = 150
    # git's setting for directory renames: its default ("conflict": the file is reported as a conflict) and true
    # (the file is moved into the new directory)
    DIRECTORY_RENAMES = ((), ("-c", "merge.directoryRenames=true"))

    def test_overlay_equals_git_merge(self):
        rng = random.Random(self.SEED)
        cases = [self.generate(rng) for _ in range(self.CASES)]
        cases += [self.generate_rename(rng) for _ in range(self.RENAME_CASES)]
        self.fast_import(cases)
        # every generated tree: the tree id the tools compute equals git's
        names = ["%s%d^{tree}" % (n, i) for i in range(len(cases)) for n in ("b", "m", "h")]
        out = self.run_git("rev-parse", *names).stdout.decode("ascii").split()
        for k, (i, n) in enumerate((i, n) for i in range(len(cases)) for n in range(3)):
            mine = git_tree_sha({p: (e[0], e[2]) for p, e in self.leaves(cases[i][n]).items()})
            self.assertEqual(mine, out[k], (i, n))
        clean_cases = held = rename_clean = rename_held = 0
        for i, (base, main, head) in enumerate(cases):
            b, m, h = self.leaves(base), self.leaves(main), self.leaves(head)
            changes = collect.pull_changes(b, h)
            result, clean = collect.overlay(m, b, changes)
            renamed = i >= self.CASES
            if not clean:
                held += 1
                rename_held += renamed
                continue
            clean_cases += 1
            rename_clean += renamed
            for config in self.DIRECTORY_RENAMES:
                r = self.run_git(*config, "merge-tree", "--write-tree", "m%d" % i, "h%d" % i, check=False)
                self.assertEqual(r.returncode, 0, (i, config, base, main, head, r.stdout))
                git_tree = r.stdout.decode("ascii").split()[0]
                self.assertEqual(git_tree_sha({p: (e[0], e[2]) for p, e in result.items()}), git_tree,
                                 (i, config, base, main, head))
        # the generator gives both kinds in useful numbers (the seed is fixed: these are the counts of this seed)
        self.assertGreaterEqual(clean_cases, 200)
        self.assertGreaterEqual(held, 50)
        self.assertGreaterEqual(rename_clean, 20)
        self.assertGreaterEqual(rename_held, 50)
        self.counts = (clean_cases, held, rename_clean, rename_held)

    def test_tree_order_names_reach_git(self):
        """The generated trees contain the names whose order git's tree format fixes: a file "a" next to "a.json",
        "a-b", "a0", and a directory "a" next to a file "a.json" (all in one tree too)."""
        tree = {"a": ("100644", b"1\n"), "a.json": ("100644", b"2\n"), "a-b": ("100644", b"3\n"),
                "a0": ("100644", b"4\n"), "d/a.json": ("100644", b"5\n"), "d/a/x": ("100644", b"6\n"),
                "d/a-b/x": ("100644", b"7\n"), "d/a0/x": ("100644", b"8\n")}
        self.fast_import([(tree, tree, tree)])
        git_tree = self.run_git("rev-parse", "b0^{tree}").stdout.decode("ascii").split()[0]
        self.assertEqual(git_tree_sha({p: (e[0], e[2]) for p, e in self.leaves(tree).items()}), git_tree)
        # the property test's trees (same seed) hold these neighbours many times
        rng = random.Random(self.SEED)
        trees = [t for _ in range(self.CASES) for t in self.generate(rng)]
        pairs = {"a.json": 0, "a-b": 0, "a0": 0, "dir a": 0}
        for t in trees:
            for p in t:
                parent, _, name = p.rpartition("/")
                prefix = parent + "/" if parent else ""
                if name in ("a.json", "a-b", "a0") and prefix + "a" in t:
                    pairs[name] += 1                 # the file "a" and this name in one directory
                if name == "a.json" and any(q.startswith(prefix + "a/") for q in t):
                    pairs["dir a"] += 1              # a directory "a" and a file "a.json" in one directory
        self.assertTrue(all(n >= 10 for n in pairs.values()), pairs)


if __name__ == "__main__":
    unittest.main()
