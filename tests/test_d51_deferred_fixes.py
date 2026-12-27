"""Deferred fixes (packet D51).

- A merge found not to be the judged result (merged-tree-mismatch) whose halt Issue could not be opened is not
  lost: the squash commit names the judged result (Compat-Judged-Tree, Compat-Judged-Tip), the next sweep compares
  it again in phase 0 (finish_closed_queued) and opens the halt Issue before anything is merged; while the commit
  cannot be read or the Issue cannot be opened, the sweep stops and merges nothing. A sweep whose phase 0 ends
  before every merged entry was compared (the list call fails, a 403 or 429 stops it, or the list goes on beyond
  the run's share) merges nothing either.
"""

import json
import os
import unittest

from tests.fakegh import R
from tests.p2util import Scenario
from tools.compat import automation, collect
from tools.compat.gh import ApiError

ALPHA = "support/demo-alpha/alpha.json"
BETA_ALPHA = "support/demo-beta/alpha.json"
ISSUES = "POST %s/issues" % R


def notes(text, key="alpha.lit.one"):
    def f(doc):
        doc["statements"][key]["notes"] = text
    return f


def halt_issues(s):
    return [i for i in s.fake.issues.values() if "automerge-halted" in [lb["name"] for lb in i.get("labels", [])]
            and i.get("state", "open") == "open"]


def events(s, name):
    return [json.loads(line) for line in s.out.getvalue().splitlines()
            if line.startswith("{") and json.loads(line).get("event") == name]


# ---------------------------------------------------------------------------
class HaltIssueNotOpenedTest(unittest.TestCase):
    """#30 and #31 are queued; the squash commit of #30 gets another tree than judged."""

    def setUp(self):
        s = self.s = Scenario()
        s.pr(30, {ALPHA: s.edited(ALPHA, notes("thirty"))}, labels=("merge-queued",))
        s.pr(31, {BETA_ALPHA: s.edited(BETA_ALPHA, notes("thirty-one"))}, author="example-other",
             labels=("merge-queued",))
        fake = s.fake
        real = fake._write
        # a valid file that nobody judged: the publish of the run builds, so only merged-tree-mismatch halts
        other = s.edited(ALPHA, notes("not judged"))

        def write(method, path, body):
            status, value = real(method, path, body)
            if method == "PUT" and path.endswith("/pulls/30/merge") and status == 200:
                c = fake.commits[value["sha"]]
                t = dict(fake.trees[c["tree"]])
                t[ALPHA] = ("100644", fake.put_blob(other))
                c["tree"] = fake.put_tree(t)
            return status, value
        fake._write = write

    def tearDown(self):
        self.s.close()

    def run_sweep(self):
        try:
            automation.sweep_command(self.s.ctx())
        except (ApiError, collect.CollectError) as e:          # api-error, or sweep-cleanup-failed
            return e
        return None

    def fail_issue_creation(self, times):
        """The next `times` requests that open the halt Issue answer 500 (other Issues, such as the review queue
        of the publish, are opened as usual)."""
        fake = self.s.fake
        real = fake.request
        left = [times]

        def request(method, path, params=None, body=None):
            if (method + " " + path == ISSUES and left[0] > 0 and isinstance(body, dict)
                    and body.get("title") == "Automatic merging is halted"):
                left[0] -= 1
                fake.calls.append((method, method + " " + path, body))
                return 500, {"message": "Server Error"}
            return real(method, path, params, body)
        fake.request = request

    def test_issue_creation_fails_once_then_the_next_run_halts(self):
        s = self.s
        self.fail_issue_creation(1)
        err = self.run_sweep()
        self.assertIsInstance(err, ApiError)                       # the halt Issue could not be opened
        self.assertEqual((s.fake.merged, halt_issues(s)), ([30], []))
        self.assertEqual(s.labels(30), ["merge-queued"])           # the run stopped before the labels
        # next run: phase 0 compares #30 again, opens the halt Issue, and #31 is not merged
        self.run_sweep()
        self.assertEqual(len(halt_issues(s)), 1)
        self.assertIn("merged-tree-mismatch", halt_issues(s)[0]["body"])
        self.assertIn("pull/30", halt_issues(s)[0]["body"])
        self.assertEqual(s.fake.merged, [30])
        self.assertEqual(s.labels(30), [])                         # finished after the halt
        self.assertEqual(s.labels(31), ["hold-halted"])
        self.assertIn("- `halted-issue`: ", s.comment(31))
        # later runs: nothing merges while the halt Issue is open (the owner clears it)
        self.run_sweep()
        self.assertEqual((s.fake.merged, len(halt_issues(s))), ([30], 1))

    def test_issue_creation_fails_twice_the_second_run_merges_nothing(self):
        s = self.s
        self.fail_issue_creation(2)
        self.run_sweep()
        err = self.run_sweep()
        self.assertIsInstance(err, ApiError)
        self.assertEqual((s.fake.merged, halt_issues(s)), ([30], []))
        self.assertEqual(s.labels(30), ["merge-queued"])           # compared again by the next run
        self.assertEqual(s.labels(31), ["merge-queued"])           # not judged, not merged
        self.assertEqual([e["number"] for e in events(s, "cleanup-failed")], [30])
        self.run_sweep()
        self.assertEqual((s.fake.merged, len(halt_issues(s))), ([30], 1))

    def test_unreadable_commit_merges_nothing(self):
        s = self.s
        self.fail_issue_creation(1)
        self.run_sweep()
        squash = s.fake.pulls[30]["merge_commit_sha"]
        s.fake.answers["GET %s/git/commits/%s" % (R, squash)] = [(502, {"message": "Bad Gateway"}, None)]
        err = self.run_sweep()
        self.assertIsInstance(err, ApiError)
        self.assertEqual((s.fake.merged, halt_issues(s), s.labels(31)), ([30], [], ["merge-queued"]))

    # phase 0 ends before #30 is compared: the run merges nothing (the merges wait for a complete phase 0)
    def assert_nothing_merged_then_halted(self, runs_until_compared=1):
        s = self.s
        self.assertEqual((s.fake.merged, halt_issues(s)), ([30], []))
        self.assertEqual(s.labels(31), ["merge-queued"])           # not judged, not merged
        self.assertTrue([e for e in events(s, "queued-deferred") if e.get("reason") == "closed-queued-incomplete"])
        for _ in range(runs_until_compared):
            self.run_sweep()
        self.assertEqual((s.fake.merged, len(halt_issues(s))), ([30], 1))
        self.assertEqual(s.labels(31), ["hold-halted"])

    def test_the_list_of_closed_queued_fails_once(self):
        s = self.s
        self.fail_issue_creation(1)
        self.run_sweep()
        real = s.fake.request
        left = [1]

        def request(method, path, params=None, body=None):
            if (method == "GET" and path == R + "/issues" and (params or {}).get("state") == "closed"
                    and left[0] > 0):
                left[0] -= 1
                s.fake.calls.append((method, "GET " + path, None))
                return 502, {"message": "Bad Gateway"}
            return real(method, path, params, body)
        s.fake.request = request
        self.run_sweep()
        self.assertEqual([e["number"] for e in events(s, "cleanup-failed")][-1:], [None])
        self.assert_nothing_merged_then_halted()

    def test_a_refused_clean_up_of_an_older_entry_stops_phase_0(self):
        s = self.s
        s.pr(20, {ALPHA: s.edited(ALPHA, notes("twenty"))}, labels=("merge-queued",))
        s.fake.pulls[20]["state"] = "closed"                     # closed without a merge, older than #30
        s.fake.issues[20]["state"] = "closed"
        s.fake.answers["PUT %s/issues/20/labels" % R] = [(500, {"message": "x"}, None),
                                                          (429, {"message": "rate limited"}, None)]
        self.fail_issue_creation(1)
        self.run_sweep()                                         # #20: 500; #30 merged, its halt Issue fails
        self.run_sweep()                                         # #20: 429, phase 0 stops before #30
        self.assertIn((20, 429), [(e["number"], e["status"]) for e in events(s, "cleanup-failed")])
        self.assert_nothing_merged_then_halted()

    def test_a_full_list_of_older_entries_keeps_30_out(self):
        s = self.s
        for n in range(21, 21 + automation.CLOSED_QUEUED_MAX):
            s.pr(n, {ALPHA: s.edited(ALPHA, notes("old %d" % n))}, labels=("merge-queued",))
            s.fake.pulls[n]["state"] = "closed"
            s.fake.issues[n]["state"] = "closed"
            s.fake.fail.add("%s/issues/%d/labels" % (R, n))       # the label stays: the entries stay in the list
        self.fail_issue_creation(1)
        self.run_sweep()                                         # 5 closed entries, no more: #30 is merged
        self.assertEqual(s.fake.merged, [30])
        self.run_sweep()                                         # the list goes on beyond the 5: nothing merges
        self.assertEqual(s.fake.merged, [30])
        self.assertEqual(s.labels(31), ["merge-queued"])
        for n in range(21, 21 + automation.CLOSED_QUEUED_MAX):
            s.fake.fail.discard("%s/issues/%d/labels" % (R, n))
        # the next run removes the 5 labels (the list it read still went on: nothing merges), the one after
        # compares #30
        self.assert_nothing_merged_then_halted(runs_until_compared=2)

    def test_a_complete_phase_0_with_exactly_the_share_still_merges(self):
        s = self.s
        s.fake._write = type(s.fake)._write.__get__(s.fake)       # no tampering
        for n in range(21, 21 + automation.CLOSED_QUEUED_MAX):
            s.pr(n, {ALPHA: s.edited(ALPHA, notes("old %d" % n))}, labels=("merge-queued",))
            s.fake.pulls[n]["state"] = "closed"
            s.fake.issues[n]["state"] = "closed"
        self.assertIsNone(self.run_sweep())
        self.assertEqual(s.fake.merged, [30, 31])

    def test_the_squash_commit_names_the_judged_result(self):
        s = self.s
        s.fake._write = type(s.fake)._write.__get__(s.fake)       # no tampering
        self.assertIsNone(self.run_sweep())
        self.assertEqual(s.fake.merged, [30, 31])
        for n in (30, 31):
            c = s.fake.commits[s.fake.pulls[n]["merge_commit_sha"]]
            self.assertIn("Compat-Judged-Tree: %s\n" % c["tree"], c["message"])
            self.assertIn("Compat-Judged-Tip: %s\n" % c["parents"][0], c["message"])
            self.assertIsNotNone(collect.automation_trailers(c["message"]))
        self.assertEqual(halt_issues(s), [])


class MergedDiffersTest(unittest.TestCase):

    def setUp(self):
        self.s = Scenario()

    def tearDown(self):
        self.s.close()

    def ctx_gh(self):
        return self.s.ctx().gh

    def commit(self, message, tree=None, parents=None):
        fake = self.s.fake
        main = fake.refs["main"]
        return fake.put_commit(tree or fake.commits[main]["tree"], [main] if parents is None else parents,
                               message)

    def differs(self, sha):
        return automation.merged_differs(self.ctx_gh(), {"merged": True, "merge_commit_sha": sha})

    def test_cases(self):
        fake = self.s.fake
        main = fake.refs["main"]
        tree = fake.commits[main]["tree"]
        other = "e" * 40
        msg = "Compat data: submission #5\n\nMerged.\n\nCompat-Submission: 5\nCompat-Judged-Tree: %s\nCompat-Judged-Tip: %s\n"
        self.assertIs(self.differs(self.commit(msg % (tree, main))), False)
        self.assertIs(self.differs(self.commit(msg % (other, main))), True)          # another tree
        self.assertIs(self.differs(self.commit(msg % (tree, other))), True)          # another parent
        self.assertIs(self.differs(self.commit(msg % (tree, main), parents=[main, other])), True)
        # no judged result named (a merge by hand, or before these trailers): nothing to compare
        self.assertIsNone(self.differs(self.commit("Merge by hand\n")))
        self.assertIsNone(self.differs(self.commit("t\n\nCompat-Judged-Tree: %s\n" % tree)))
        self.assertIsNone(automation.merged_differs(self.ctx_gh(), {"merged": True}))

    def test_commit_message_writes_both_or_none(self):
        from tools.compat import judge as J
        d = J._d("merge", None, 11, [], product="demo-alpha")
        _t, body = automation.commit_message(5, "example-user", d, ("a" * 40, "b" * 40))
        self.assertTrue(body.endswith("Compat-Judged-Tree: %s\nCompat-Judged-Tip: %s\n" % ("a" * 40, "b" * 40)))
        for judged in (None, (None, "b" * 40), ("a" * 40, None), ("x", "b" * 40)):
            _t, body = automation.commit_message(5, "example-user", d, judged)
            self.assertNotIn("Compat-Judged", body, judged)


# ---------------------------------------------------------------------------
BOT = "github-actions[bot]"


def genuine(number, unfavourable=0, new_product=False):
    from tools.compat import judge as J
    title, body = automation.commit_message(number, "example-user",
                                            J._d("merge", None, 11, [], product="demo-alpha",
                                                 unfavourable=unfavourable, new_product=new_product))
    return title + "\n\n" + body


class DayCountsCacheTest(unittest.TestCase):
    """collect.day_counts with a per-run cache: the same counts, fewer reads."""

    def setUp(self):
        s = self.s = Scenario()
        self.addCleanup(s.close)
        fake = s.fake
        fake.add_user("example-user")
        fake.add_user("example-other")
        # four form submissions (pull requests of the bot from form Issues) of two persons, one of them with
        # unfavourable changes and one a new product; one person's own pull request; one commit that repeats a
        # title of an automatic merge (not its merge commit); one commit of the owner
        for k, (who, unfav, new) in enumerate((("example-user", 2, False), ("example-user", 0, True),
                                               ("example-other", 0, False), ("example-other", 1, False))):
            fake.add_day_commit(genuine(60 + k, unfav, new), merged_pull=60 + k, author=who, issue=160 + k)
        fake.add_day_commit(genuine(70), merged_pull=70, author="example-user")
        fake.add_day_commit(genuine(60))                    # same message as #60, another sha: not counted
        fake.add_day_commit("Owner edit")
        self.repo = {"full_name": "OWNER/REPO", "bot_logins": [BOT], "issue_branch_prefix": "compat/issue-"}

    def counts(self, cache):
        from tools.compat.gh import GitHub
        return collect.day_counts(GitHub(self.s.fake, "OWNER/REPO"), "main", self.s.now, BOT, [BOT], self.repo,
                                  cache)

    def reads(self, start):
        """GET calls of pull requests and Issues (not the commit listing) since call number start."""
        return [c[1] for c in self.s.fake.calls[start:]
                if c[0] == "GET" and ("/pulls/" in c[1] or "/issues/" in c[1])]

    def test_same_counts_fewer_reads(self):
        fake = self.s.fake
        start = len(fake.calls)
        plain = [self.counts(None) for _ in range(3)]
        plain_reads = len(self.reads(start))
        start = len(fake.calls)
        cache = {}
        cached = [self.counts(cache) for _ in range(3)]
        cached_reads = self.reads(start)
        expected = {"by_author": {"example-user": 2, "example-other": 2}, "unfavourable": {"demo-alpha": 3},
                    "new_products": 1}
        self.assertEqual(plain, [expected] * 3)
        self.assertEqual(cached, plain)
        # without the cache every call reads 6 pull requests (#60-#63, #70, and #60 again for the repeated
        # title) and 4 Issues (#160-#163);
        # with it the later calls read only the pull request of the commit that is not an automatic merge
        self.assertEqual(plain_reads, 3 * 10)
        self.assertEqual(len(cached_reads), 10 + 2 * 1)
        self.assertEqual(len(cache), 5)                     # the five confirmed automatic merges

    def test_a_new_merge_of_the_run_is_counted(self):
        cache = {}
        self.counts(cache)
        self.s.fake.add_day_commit(genuine(64), merged_pull=64, author="example-user", issue=164)
        start = len(self.s.fake.calls)
        self.assertEqual(self.counts(cache)["by_author"], {"example-user": 3, "example-other": 2})
        self.assertEqual(sorted(set(self.reads(start))),
                         sorted(["GET %s/pulls/64" % R, "GET %s/issues/164" % R, "GET %s/pulls/60" % R]))

    def test_errors_leave_nothing_in_the_cache(self):
        cache = {}
        self.s.fake.fail.add("%s/issues/162" % R)
        with self.assertRaises(ApiError):
            self.counts(cache)
        self.assertEqual(len(cache), 2)                     # #60 and #61 were confirmed before the failure
        self.s.fake.fail.clear()
        self.assertEqual(self.counts(cache), self.counts(None))
        self.assertEqual(len(cache), 5)

    def test_one_sweep_reads_each_merge_once(self):
        s = self.s
        # three held pull requests of persons judged in one sweep: each judgment needs the counts of the day
        for n in (90, 91, 92):
            s.pr(n, {ALPHA: s.edited(ALPHA, notes("held %d" % n))}, author="example-user", labels=("hold-retry",))

        def pull_reads(ctx):
            start = len(s.fake.calls)
            automation.sweep(ctx)
            return len([c for c in s.fake.calls[start:] if c[0] == "GET"
                        and c[1] in ["GET %s/pulls/%d" % (R, n) for n in (60, 61, 62, 63, 70)]
                        + ["GET %s/issues/%d" % (R, n) for n in (160, 161, 162, 163)]])
        ctx = s.ctx()
        ctx.day_cache = None                                # as before D51: no cache
        before = pull_reads(ctx)
        for n in (90, 91, 92):
            s.fake.pulls[n]["labels"] = [{"name": "hold-retry"}]
            s.fake.issues[n]["labels"] = [{"name": "hold-retry"}]
        after = pull_reads(s.ctx())
        # per judgment without the cache: 6 pull requests and 4 Issues; with it, only the first judgment reads
        # them all, the later two read only the pull request of the repeated title
        self.assertEqual(before, 3 * 10)
        self.assertEqual(after, 10 + 2 * 1)


# ---------------------------------------------------------------------------
class RestrictionOnlyNoteTest(unittest.TestCase):
    """validate notes a row (or aspect) that only restriction items refer to (row-restriction-only)."""

    def setUp(self):
        from tests import helpers
        self.helpers = helpers
        self.tree = helpers.materialize("valid")
        self.addCleanup(helpers.cleanup, self.tree)
        self.items = os.path.join(self.tree, "items", "alpha.json")

    def mark(self, index):
        self.helpers.json_set(self.items, "/items/%d/restriction" % index, True)

    def notes(self):
        from tools.compat.validate import load_tree, restriction_only_notes
        tree, _found = load_tree(self.tree)
        return [(f.file, f.pointer, f.code) for f in restriction_only_notes(tree)]

    def test_none_in_the_fixture(self):
        self.assertEqual(self.notes(), [])

    def test_a_row_and_an_aspect(self):
        self.mark(1)                    # alpha.lit.two: the only item of the row alpha.lit.two
        self.mark(2)                    # alpha.func.name_form: the only item of aspect n of demo.lit.function_two_forms
        self.assertEqual(self.notes(), [("spec/rows.json", "/rows/1", "row-restriction-only"),
                                        ("spec/rows.json", "/rows/2/aspects/n", "row-restriction-only")])

    def test_a_row_with_another_item_is_not_noted(self):
        # alpha.func.symbol_form refers to aspect s and to demo.mirror.symbol; marked restriction, the aspect s
        # and the mirror row have no other item
        self.mark(3)
        self.assertEqual([p for _f, p, _c in self.notes()], ["/rows/2/aspects/s", "/rows/5"])
        # an item that is not a restriction on the same row: no note for that row
        doc = self.helpers.load(self.items)
        doc["items"][0]["rows"].append({"row": "demo.mirror.symbol"})
        self.helpers.save(self.items, doc)
        self.assertEqual([p for _f, p, _c in self.notes()], ["/rows/2/aspects/s"])

    def test_validate_prints_the_note_and_passes(self):
        from tools.compat import errors
        self.mark(1)
        code, res, err = self.helpers.run_cli_json("validate", self.tree)
        lines = [ln for ln in self.helpers.stderr_without_unicode_warning(err).splitlines()
                 if "row-restriction-only" in ln]
        self.assertEqual(lines, ["note: row-restriction-only\tspec/rows.json\t/rows/1: %s"
                                 % errors.REASONS["row-restriction-only"]])
        # a note: it is not one of the findings and does not decide the exit status
        self.assertNotIn("row-restriction-only", [f.get("code") for f in res["findings"]])
        self.assertEqual(code, 1 if res["findings"] else 0)

    def test_the_real_data_has_none(self):
        from tests import helpers
        from tools.compat.validate import load_tree, restriction_only_notes
        tree, _found = load_tree(helpers.REPO)
        self.assertEqual(restriction_only_notes(tree), [])


# ---------------------------------------------------------------------------
class RowIdEqualToItemIdTest(unittest.TestCase):
    """tests/fixtures/valid has a row whose id equals an item id (alpha.lit.two, the row named after its only item,
    as the 616 rows of the real data named by rule 1). A lines answer with that key is the item's answer: the
    key is looked up as an item id, the rows are not read (lines.resolve)."""

    def setUp(self):
        from tests import helpers
        self.tree_dir = helpers.materialize("valid")
        self.addCleanup(helpers.cleanup, self.tree_dir)

    def test_the_fixture_has_such_a_pair(self):
        from tools.compat.validate import load_tree
        tree, found = load_tree(self.tree_dir)
        self.assertEqual(found, [])
        self.assertEqual(sorted(set(tree.rows) & set(tree.items)), ["alpha.lit.two"])
        self.assertEqual(tree.items["alpha.lit.two"]["rows"], [{"row": "alpha.lit.two"}])

    def test_a_lines_answer_with_that_key_is_saved_as_the_item_answer(self):
        from tools.compat import lines
        from tools.compat.validate import load_tree
        tree, _found = load_tree(self.tree_dir)
        parsed, skipped = lines.parse("alpha.lit.two no p. 4 | only in the lite series\nalpha.lit.one yes\n")
        taken, left = lines.resolve(tree, "demo-beta", parsed)
        self.assertEqual((skipped, [(lo.number, lo.code) for lo in left]), (0, []))
        self.assertEqual([(t.rel, t.key_field, t.key, t.entry) for _ln, t in taken],
                         [("support/demo-beta/alpha.json", "statements", "alpha.lit.two",
                           {"status": "no", "notes": "only in the lite series"}),
                          ("support/demo-beta/alpha.json", "statements", "alpha.lit.one", {"status": "yes"})])


# ---------------------------------------------------------------------------
class MainSectionAndUnreferencedTest(unittest.TestCase):
    """main_section is null exactly for the rows of unreferenced_rows (both count feature items only)."""

    def check(self, tree):
        from tools.compat import build, derive
        homes = build.main_sections(tree)
        refs = derive.row_references(tree)
        without = sorted(r for r in tree.row_order if homes[r] is None)
        unreferenced = sorted(r for r in tree.row_order if not refs.get(r))
        self.assertEqual(without, unreferenced)
        return without

    def test_the_real_data(self):
        from tests import helpers
        from tools.compat.validate import load_tree
        tree, found = load_tree(helpers.REPO)
        self.assertEqual(found, [])
        self.assertEqual(len(self.check(tree)), 126)          # S110: - 33 rows that got items; + 2 rows of the items S65 deleted, + 2 rows of the items S74 merged (s74-log-C2), - 2 rows S75 gave var_access items

    def test_the_fixture_and_the_built_overview(self):
        from tests import helpers
        from tools.compat.validate import load_tree
        tree_dir = helpers.materialize("valid")
        self.addCleanup(helpers.cleanup, tree_dir)
        tree, _found = load_tree(tree_dir)
        self.assertEqual(self.check(tree), ["demo.sfc.step", "demo.sfc.step_removed", "demo.type.without_item"])
        out = os.path.join(os.path.dirname(tree_dir), "out")
        code, _o, err = helpers.run_cli("build", "--tree", tree_dir, "--reviewed-tree", tree_dir, "--out", out)
        self.assertEqual(code, 0, err)
        ov = helpers.load(os.path.join(out, "v1", "overview.json"))
        listed = sorted(ov["unreferenced_rows"]["off_page"] + ov["unreferenced_rows"]["other"])
        self.assertEqual(sorted(r["id"] for r in ov["rows"] if r["main_section"] is None), listed)
        self.assertEqual(sorted(r["id"] for r in ov["rows"] if not r["items"]), listed)

    def test_a_behavior_item_with_rows_does_not_give_a_main_section(self):
        # validate refuses it (behavior-has-rows); main_sections still gives the same rows as row_references
        from tests import helpers
        from tools.compat.validate import load_tree
        tree_dir = helpers.materialize("valid")
        self.addCleanup(helpers.cleanup, tree_dir)
        path = os.path.join(tree_dir, "items", "alpha.json")
        doc = helpers.load(path)
        doc["items"][5]["rows"] = [{"row": "demo.type.without_item"}]          # alpha.lit.overflow, a behavior item
        helpers.save(path, doc)
        tree, found = load_tree(tree_dir)
        self.assertIn("behavior-has-rows", [f.code for f in found])
        self.assertIn("demo.type.without_item", self.check(tree))


if __name__ == "__main__":
    unittest.main()
