"""Fixes of the S75 review of the data repository that need no owner decision.

- compat.py template starts from support/<product>/<area>.json when the tree has it: its sources and statements
  stay as they are and in their places; only the selected items without a statement get a placeholder (before
  the first statement of a later item in data order, otherwise at the end). Copying the file back keeps the
  answers of the product (before, the template replaced them with placeholders and validate passed).
- validate refuses a statement in the file of another area than its item's (statement-wrong-area; the hint names
  the file of the item's area), since the forms and from-tsv write that file and a later answer would be a
  statement-duplicate.
- A usage error prints the parser's message (argument names, not the values typed) and the line
  "compat.py <command> --help shows the usage" to standard error; the exit status stays 2.
"""

import os
import shutil
import unittest

from tests import helpers
from tools.compat.errors import REASONS
from tools.compat.validate import load_tree

BETA_ALPHA = os.path.join("support", "demo-beta", "alpha.json")
FEATURE_PH = {"status": None, "src": []}
BEHAVIOR_PH = {"value": None, "src": []}


class TemplateKeepsAnswersTest(unittest.TestCase):

    def setUp(self):
        self.tree = helpers.materialize("valid")
        self.tmp = os.path.dirname(self.tree)
        self.path = os.path.join(self.tree, BETA_ALPHA)

    def tearDown(self):
        helpers.cleanup(self.tree)

    def template(self, out, *more):
        return helpers.run_cli_json("template", "--tree", self.tree, "--product", "demo-beta", "--out", out, *more)

    def test_answers_and_sources_stay(self):
        before = helpers.load(self.path)
        out = os.path.join(self.tmp, "t")
        code, res, _ = self.template(out, "--area", "alpha")
        self.assertEqual((code, res["written"]), (0, ["alpha.json", "items.tsv"]), res)
        doc = helpers.load(os.path.join(out, "alpha.json"))
        self.assertEqual(doc["sources"], before["sources"])
        self.assertEqual(list(doc["statements"]), ["alpha.lit.one", "alpha.lit.two", "alpha.func.name_form",
                                                   "alpha.func.symbol_form", "alpha.lit.old", "alpha.lit.overflow"])
        for key, st in before["statements"].items():
            self.assertEqual(doc["statements"][key], st, key)
        self.assertEqual(doc["statements"]["alpha.func.name_form"], FEATURE_PH)
        self.assertEqual(doc["statements"]["alpha.lit.overflow"], BEHAVIOR_PH)
        # copied back as CONTRIBUTING says, the product keeps its answers
        shutil.copyfile(os.path.join(out, "alpha.json"), self.path)
        tree, findings = load_tree(self.tree)
        self.assertEqual(findings, [])
        self.assertEqual(sorted(k for k in tree.statements["demo-beta"] if k.startswith("alpha.")),
                         ["alpha.lit.one", "alpha.lit.two"])

    def test_placeholders_go_to_their_places(self):
        doc = helpers.load(self.path)
        doc["statements"] = {"alpha.lit.two": doc["statements"]["alpha.lit.two"],
                             "alpha.lit.old": {"status": "no", "src": [{"ref": "s1"}]}}
        helpers.save(self.path, doc)
        out = os.path.join(self.tmp, "t")
        code, res, _ = self.template(out, "--area", "alpha")
        self.assertEqual(code, 0, res)
        got = helpers.load(os.path.join(out, "alpha.json"))["statements"]
        self.assertEqual(list(got), ["alpha.lit.one", "alpha.lit.two", "alpha.func.name_form",
                                     "alpha.func.symbol_form", "alpha.lit.old", "alpha.lit.overflow"])
        self.assertEqual(got["alpha.lit.old"], doc["statements"]["alpha.lit.old"])
        self.assertEqual(got["alpha.lit.one"], FEATURE_PH)

    def test_a_part_keeps_the_whole_file(self):
        # only the listed item without an answer gets a placeholder; the other statements of the file stay
        before = helpers.load(self.path)
        out = os.path.join(self.tmp, "t")
        listed = os.path.join(self.tmp, "list.txt")
        with open(listed, "w", encoding="utf-8") as f:
            f.write("alpha.lit.one\nalpha.lit.overflow\n")
        code, res, _ = self.template(out, "--items", listed)
        self.assertEqual(code, 0, res)
        got = helpers.load(os.path.join(out, "alpha.json"))["statements"]
        self.assertEqual(list(got), ["alpha.lit.one", "alpha.lit.two", "alpha.lit.overflow"])
        self.assertEqual(got["alpha.lit.two"], before["statements"]["alpha.lit.two"])

    def test_a_file_written_by_the_tools_is_kept_byte_for_byte(self):
        # the repository's files are indented JSON (jsonio.dumps_pretty): a fully answered file comes back unchanged
        from tools.compat.jsonio import dumps_pretty
        doc = helpers.load(self.path)
        for iid in ("alpha.func.name_form", "alpha.func.symbol_form", "alpha.lit.old"):
            doc["statements"][iid] = {"status": "no", "src": [{"ref": "s1"}]}
        doc["statements"]["alpha.lit.overflow"] = {"value": "wrap", "src": [{"ref": "s1"}]}
        with open(self.path, "w", encoding="utf-8", newline="\n") as f:
            f.write(dumps_pretty(doc))
        out = os.path.join(self.tmp, "t")
        code, res, _ = self.template(out, "--area", "alpha")
        self.assertEqual(code, 0, res)
        with open(self.path, "rb") as f, open(os.path.join(out, "alpha.json"), "rb") as g:
            self.assertEqual(g.read(), f.read())


class WrongAreaTest(unittest.TestCase):

    def setUp(self):
        self.tree = helpers.materialize("valid")

    def tearDown(self):
        helpers.cleanup(self.tree)

    def test_statement_in_the_file_of_another_area(self):
        self.assertIn("statement-wrong-area", REASONS)
        beta = os.path.join(self.tree, "support", "demo-alpha", "beta.json")
        alpha = os.path.join(self.tree, "support", "demo-alpha", "alpha.json")
        bdoc, adoc = helpers.load(beta), helpers.load(alpha)
        adoc["statements"]["beta.obj.make"] = {"status": "no", "src": [{"ref": "s1"}]}
        del bdoc["statements"]["beta.obj.make"]
        helpers.save(alpha, adoc)
        helpers.save(beta, bdoc)
        findings = load_tree(self.tree)[1]
        self.assertEqual([(f.code, f.file, f.pointer, f.hint) for f in findings],
                         [("statement-wrong-area", "support/demo-alpha/alpha.json", "/statements/beta.obj.make",
                           "support/demo-alpha/beta.json")])
        code, res, _ = helpers.run_cli_json("validate", self.tree)
        self.assertEqual((code, res["findings"]),
                         (1, [{"code": "statement-wrong-area", "file": "support/demo-alpha/alpha.json",
                               "pointer": "/statements/beta.obj.make", "hint": "support/demo-alpha/beta.json"}]))


HELP_LINE = "compat.py <command> --help shows the usage"


class UsageMessageTest(unittest.TestCase):

    def test_missing_argument_is_named(self):
        code, out, err = helpers.run_cli("template", "--tree", ".", "--product", "codesys")
        self.assertEqual((code, out.split("\t")[0]), (2, "usage"))
        self.assertIn("the following arguments are required: --out", err)
        self.assertIn(HELP_LINE, err)

    def test_typed_values_are_not_repeated(self):
        for args in (["validatzq7"], ["validate", ".", "extrazq7"], ["validate", ".", "--format", "zq7"]):
            with self.subTest(args=args):
                code, out, err = helpers.run_cli(*args)
                self.assertEqual((code, out.split("\t")[0]), (2, "usage"))
                self.assertNotIn("zq7", err)
                self.assertIn(HELP_LINE, err)
        code, res, err = helpers.run_cli_json("validate")
        self.assertEqual((code, [f["code"] for f in res["findings"]]), (2, ["usage"]))
        self.assertIn("the following arguments are required: tree", err)
        self.assertIn(HELP_LINE, err)


if __name__ == "__main__":
    unittest.main()
