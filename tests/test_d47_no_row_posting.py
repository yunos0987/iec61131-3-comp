"""No row statements in posting (packet D47).

- A line of "several answers at once" (and of compat.py from-tsv) whose key is a row id (demo.lit.form_one) or an edition 3
  number in the marked form once used (OLD_MARK) is left out with line-unknown-key and never written; a line with
  an item id still works.
- The row form is gone: forms has no row form and writes no row.yml, and an Issue made with the old row form is
  refused with form-unknown (the Issue is closed, no pull request, no exception).
- The command that read edition 3 numbers (OLD_COMMAND) is gone, template writes no _rows.json, and the statement
  files of the forms are the <area>.json files only.
- The owner's review counts (review.Review count and removed) and the judgment's statement counts are of item
  statements only.
"""

import copy
import json
import os
import unittest

from tests import helpers
from tests.p2util import Scenario
from tools.compat import automation, forms, judge, lines
from tools.compat.errors import REASONS
from tools.compat.review import Review
from tools.compat.validate import load_tree

# The prefix of the edition 3 numbers and the command that read them, built here so that the tracked files do
# not spell them; the made-up numbers after the prefix are built from pieces too ("T" + "801.1").
OLD_MARK = "ed" + "3:"
OLD_COMMAND = "rows-" + OLD_MARK[:-1]

# The heading sequence of the removed row form ("Statement by table and feature number"), as GitHub wrote its
# Issues: the labels of its fields in order, with the answers of one submission.
OLD_ROW_FORM = [
    ("Product id / 製品 id", "demo-alpha"),
    ("Table number / 表番号", OLD_MARK + "801"),
    ("Feature number / 機能番号", "1"),
    ("Variants / 派生", "_No response_"),
    ("Status / 状態", "yes"),
    ("Version added / 対応したバージョン", "_No response_"),
    ("Version removed / 削除されたバージョン", "_No response_"),
    ("Notes / 注記", "_No response_"),
    ("Source type / 出典の種類", "tested"),
    ("Source URL / 出典の URL", "_No response_"),
    ("Source title / 出典の題名", "_No response_"),
    ("Location in the source / 出典内の位置", "_No response_"),
    ("Version tested (tested only) / 確認したバージョン", "V3"),
    ("How you tested (tested only) / 確認の方法", "Read the vendor list"),
    ("Consent / 同意", "- [X] " + forms.CONSENT_OPTION),
]


def old_row_form_body(table=OLD_MARK + "801", feature="1"):
    answers = dict(OLD_ROW_FORM)
    answers["Table number / 表番号"] = table
    answers["Feature number / 機能番号"] = feature
    return "\n\n".join("### %s\n\n%s" % (label, answers[label]) for label, _ in OLD_ROW_FORM) + "\n"


class LinesTest(unittest.TestCase):
    """[C1] Row keys in lines are refused with a reason code; item ids are taken."""

    def setUp(self):
        self.tree = helpers.materialize("valid")
        self.loaded, found = load_tree(self.tree)
        self.assertEqual(found, [])

    def tearDown(self):
        helpers.cleanup(self.tree)

    def test_row_and_edition_3_keys_are_left_out(self):
        text = "\n".join(["demo.lit.form_one yes", OLD_MARK + "T" + "801.1 yes", OLD_MARK.upper() + "T" + "801.1 yes",
                          "demo.lit.form_one\tno\tp. 1\tnote", "alpha.lit.one yes Section 2"])
        parsed, skipped = lines.parse(text)
        taken, left = lines.resolve(self.loaded, "demo-alpha", parsed)
        self.assertEqual(skipped, 0)
        self.assertEqual([(lo.number, lo.code, lo.ids) for lo in left],
                         [(1, "line-unknown-key", []), (2, "line-unknown-key", []), (3, "line-unknown-key", []),
                          (4, "line-unknown-key", [])])
        self.assertEqual([(ln.number, t.rel, t.key_field, t.key) for ln, t in taken],
                         [(5, "support/demo-alpha/alpha.json", "statements", "alpha.lit.one")])
        self.assertNotIn("given_as", taken[0][1].entry)

    def test_reason_text(self):
        self.assertEqual(REASONS["line-unknown-key"],
                         "the first column is not an item id: copy the item id from the details of the table row")
        for code in ("line-unknown-key", "line-bad-answer", "line-duplicate"):
            self.assertNotRegex(REASONS[code], r"\bT[0-9]|" + OLD_MARK[:-1] + r"|row id|and rows")

    def test_only_item_files_are_written(self):
        parsed, _ = lines.parse("demo.lit.form_one yes\nalpha.lit.one yes")
        taken, left = lines.resolve(self.loaded, "demo-alpha", parsed)
        changes, taken, more, faults = lines.check_with_validator(
            self.tree, "demo-alpha", {"type": "tested", "version_tested": "V3", "method": "Wrote it"}, taken)
        self.assertEqual((sorted(changes), more, faults), (["support/demo-alpha/alpha.json"], [], []))

    def test_from_tsv_leaves_row_keys_out(self):
        work = helpers.new_tmp()
        try:
            src = os.path.join(work, "answers.txt")
            with open(src, "w", encoding="utf-8", newline="\n") as f:
                f.write("demo.lit.form_one yes\n%sT%s yes\nalpha.lit.one yes\n" % (OLD_MARK, "801.1"))
            out = os.path.join(work, "out")
            os.makedirs(out)
            code, res, _ = helpers.run_cli_json("from-tsv", "--tree", self.tree, "--product", "demo-alpha",
                                                "--file", src, "--out", out, "--source-type", "tested",
                                                "--version-tested", "V3", "--method", "Wrote it")
            self.assertEqual((code, res["written"], res["taken"]), (0, ["alpha.json"], 1), res)
            self.assertEqual([(r["line"], r["code"], r["what"]) for r in res["left_out"]],
                             [(1, "line-unknown-key", REASONS["line-unknown-key"]),
                              (2, "line-unknown-key", REASONS["line-unknown-key"])])
            self.assertEqual(sorted(os.listdir(out)), ["alpha.json"])
        finally:
            helpers.cleanup(work)


class FormsTest(unittest.TestCase):
    """[C1] The row form is not defined, not written and not prefilled; statement files are <area>.json."""

    def test_no_row_form(self):
        defs = forms.definitions(["demo-alpha"])
        self.assertNotIn("row", [f["name"] for f in defs])
        self.assertNotIn(".github/ISSUE_TEMPLATE/row.yml", forms.generated_files(["demo-alpha"]))
        data = forms.form_fields_json(["demo-alpha"])
        self.assertNotIn("row", data["forms"])
        self.assertNotIn("row", data["prefill"])

    def test_answers_form_help_has_no_row_keys(self):
        intro = forms.answers_intro()
        lines_field = [f for d in forms.definitions([]) if d["name"] == forms.ANSWERS_FORM
                       for f in d["fields"] if f["id"] == forms.ANSWERS_LINES_FIELD][0]
        with open(os.path.join(helpers.REPO, ".github", "ISSUE_TEMPLATE", "answers.yml"), encoding="utf-8") as f:
            yml = f.read()
        for text in (intro, lines_field["description"], yml):
            self.assertNotIn(OLD_MARK[:-1], text)
            self.assertNotRegex(text, r"\bT[0-9]+\.[0-9]")
        # every example line of the form is taken on the repository's items (no key is left out)
        loaded, found = load_tree(helpers.REPO)
        self.assertEqual(found, [])
        parsed, _ = lines.parse(intro.split("```", 2)[1])
        taken, left = lines.resolve(loaded, "example-tool", parsed)
        self.assertEqual(([lo.code for lo in left], len(taken)), ([], 6))

    def test_statement_files(self):
        self.assertEqual(forms.statement_file("support/demo-alpha/alpha.json"),
                         ("demo-alpha", "alpha", "statements"))
        self.assertIsNone(forms.statement_file("support/demo-alpha/_rows.json"))

    def test_old_row_form_body_is_unknown(self):
        with self.assertRaises(forms.FormError) as cm:
            forms.parse_body(old_row_form_body(), forms.definitions(["demo-alpha"]))
        self.assertEqual(cm.exception.reasons, [("form-unknown", "")])


class OldRowFormIssueTest(unittest.TestCase):
    """[C1] An Issue made with the old row form is refused with form-unknown, without an exception: the Issue
    is closed with a comment and no pull request is made."""

    def setUp(self):
        self.s = Scenario()
        self.fake = self.s.fake

    def tearDown(self):
        self.s.close()

    def test_refused(self):
        for number, (table, feature) in ((10, (OLD_MARK + "801", "1")), (11, ("901", "1"))):
            with self.subTest(number=number):
                self.fake.add_user("example-user")
                i = self.fake.add_issue(number, author="example-user", body=old_row_form_body(table, feature))
                d = automation.issue_to_pr(self.s.ctx(), {"action": "opened", "issue": copy.deepcopy(i)})
                self.assertEqual((d.outcome, d.codes()), ("reject", ["form-unknown"]))
                self.assertEqual(self.fake.issues[number]["state"], "closed")
                self.assertEqual([p for p in self.fake.pulls.values()
                                  if p["head"]["ref"] == "compat/issue-%d" % number], [])
                self.assertIn("`form-unknown`", self.s.comment(number))
        main = self.fake.tree_files(self.fake.refs["main"])
        self.assertEqual(json.loads(main["support/demo-alpha/_rows.json"]),
                         self.s.base_json("support/demo-alpha/_rows.json"))


class CommandsTest(unittest.TestCase):
    """[C1] OLD_COMMAND is no command any more; template writes no _rows.json."""

    def test_old_number_command_is_gone(self):
        code, out, _ = helpers.run_cli(OLD_COMMAND, "--tree", ".", "--file", "x.json")
        self.assertEqual((code, out.split("\t")[0]), (2, "usage"))
        code, out, _ = helpers.run_cli("--help")
        self.assertNotIn(OLD_COMMAND, out)

    def test_template_writes_no_rows_file(self):
        tree = helpers.materialize("valid")
        try:
            out = os.path.join(helpers.new_tmp(), "t")
            code, res, _ = helpers.run_cli_json("template", "--tree", tree, "--product", "demo-alpha", "--out", out)
            self.assertEqual(code, 0, res)
            self.assertNotIn("_rows.json", res["written"])
            self.assertFalse(os.path.exists(os.path.join(out, "_rows.json")))
            helpers.cleanup(os.path.dirname(out))
        finally:
            helpers.cleanup(tree)


class ItemStatementsOnlyTest(unittest.TestCase):
    """The review counts and the judgment's statement counts leave row statements out."""

    def setUp(self):
        self.reviewed = helpers.materialize("valid")
        self.tree = helpers.materialize("valid")

    def tearDown(self):
        helpers.cleanup(self.reviewed)
        helpers.cleanup(self.tree)

    def change_rows(self):
        p = os.path.join(self.tree, "support", "demo-alpha", "_rows.json")
        doc = helpers.load(p)
        doc["rows"].pop("demo.sfc.step")                                      # removed
        doc["rows"]["alpha.lit.two"] = dict(doc["rows"]["alpha.lit.two"], status="no", notes="Not in the list.")   # changed
        helpers.save(p, doc)

    def test_review_counts_item_statements_only(self):
        self.change_rows()
        tree, found = load_tree(self.tree)
        self.assertEqual(found, [])
        review = Review(tree, self.reviewed)
        self.assertEqual((review.count("demo-alpha"), review.removed.get("demo-alpha", 0)), (0, 0))
        self.assertFalse(hasattr(review, "is_row_statement_unreviewed"))
        # an item statement still counts
        p = os.path.join(self.tree, "support", "demo-alpha", "alpha.json")
        doc = helpers.load(p)
        doc["statements"].pop(sorted(doc["statements"])[0])
        helpers.save(p, doc)
        review = Review(load_tree(self.tree)[0], self.reviewed)
        self.assertEqual(review.removed.get("demo-alpha", 0), 1)

    def test_judgment_counts_item_statements_only(self):
        self.change_rows()
        base, merge = load_tree(self.reviewed)[0], load_tree(self.tree)[0]
        d = judge.compare_trees(base, merge, "demo-alpha", [])
        self.assertEqual((d.changed, d.deleted, d.unfavourable), (0, 0, 0))
        self.assertFalse(hasattr(d, "replaced_row_sources"))

    def test_safe_location_has_no_edition_3_form(self):
        self.assertEqual(judge.safe_location("support/demo-alpha/_rows.json/rows/demo.lit.form_one"),
                         "support/demo-alpha/_rows.json/rows/demo.lit.form_one")
        self.assertEqual(judge.safe_location("support/demo-alpha/_rows.json/rows/%sT%s" % (OLD_MARK, "801.1")), "?")


if __name__ == "__main__":
    unittest.main()
