"""The labels the tools use: one list in the code (tools/compat/labels.py), the labels command, the documents.

- Every label name in a label position of the tools' source (the calls that write or read labels, comparisons
  with a label list, the label constants) and of the Issue forms is in labels.LABELS, and every name of the list
  is used somewhere. At run time the fake GitHub records every label name it is sent or asked for that is not in
  the list, and tests/p2util.py Scenario.close() fails on any.
- compat.py labels: without --execute it prints the list and sends nothing; --execute reads the existing labels
  and creates only the missing ones (never edits or deletes); a second run creates nothing; OWNER/REPO stops it.
- docs/operations.md chapter 1 has the same list with the same meanings.
"""

import ast
import io
import os
import re
import unittest
from unittest import mock

from tests import helpers
from tests.p2util import Scenario
from tools.compat import automation, forms, labels
from tools.compat import judge as J
from tools.compat.gh import LABEL_RE, GitHub

TOOLS = os.path.join(helpers.REPO, "tools", "compat")
# function name -> index of the argument that holds a label or a list of labels
LABEL_ARGS = {"set_labels": 1, "create_issue": 2, "upsert_issue": 1, "list_open_issues": 0,
              "list_closed_issues": 0, "set_status_label": 3}


def _strings(node):
    return [n.value for n in ast.walk(node) if isinstance(n, ast.Constant) and isinstance(n.value, str)]


def labels_in_source():
    """{label name: [file:line]} found in label positions of tools/compat/*.py."""
    found = {}

    def add(values, rel, line):
        for v in values:
            found.setdefault(v, []).append("%s:%d" % (rel, line))

    for name in sorted(os.listdir(TOOLS)):
        if not name.endswith(".py"):
            continue
        with open(os.path.join(TOOLS, name), encoding="utf-8") as f:
            tree = ast.parse(f.read())
        rel = "tools/compat/" + name
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                fn = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", None)
                if fn in LABEL_ARGS and len(node.args) > LABEL_ARGS[fn]:
                    add(_strings(node.args[LABEL_ARGS[fn]]), rel, node.lineno)
            elif isinstance(node, ast.Compare) and isinstance(node.left, ast.Constant) \
                    and isinstance(node.left.value, str) and any(isinstance(op, (ast.In, ast.NotIn)) for op in node.ops):
                target = ast.unparse(node.comparators[0])
                if "label" in target.lower():
                    add([node.left.value], rel, node.lineno)
            elif isinstance(node, ast.Assign):
                for t in node.targets:
                    # forms.CONSENT_LABEL is the label of a form field, not a GitHub label
                    if isinstance(t, ast.Name) and t.id != "CONSENT_LABEL" and re.fullmatch(r"[A-Z_]*LABELS?|LABEL_OF|[A-Z_]+_(HALTED|QUEUE|LIMIT)|"
                                                                r"SUBMISSION", t.id):
                        value = node.value
                        if isinstance(value, ast.Dict):           # LABEL_OF: the values are the names
                            values = [s for v in value.values for s in _strings(v)]
                        else:
                            values = _strings(value)
                        add(values, rel, node.lineno)
    return found


def labels_in_forms():
    out = set()
    d = os.path.join(helpers.REPO, ".github", "ISSUE_TEMPLATE")
    for name in sorted(os.listdir(d)):
        if name.endswith(".yml") and name != "config.yml":
            with open(os.path.join(d, name), encoding="utf-8") as f:
                for line in f:
                    m = re.fullmatch(r"labels: \[(.*)\]\n?", line)
                    if m:
                        out.update(re.findall(r'"([^"]+)"', m.group(1)))
    return out


class LabelListTest(unittest.TestCase):
    def test_list_is_derived_from_the_definitions(self):
        self.assertEqual(set(labels.LABELS),
                         set(J.LABEL_OF.values()) | {forms.PAGE_LABEL, labels.SUBMISSION, labels.AUTOMERGE_HALTED,
                                                     labels.REVIEW_QUEUE, labels.UNFAVOURABLE_LIMIT})
        self.assertEqual(len(labels.LABELS), 12)
        self.assertEqual(set(labels.COLOURS), set(labels.LABELS))
        for name in labels.LABELS:
            self.assertRegex(name, LABEL_RE.pattern)
            self.assertLessEqual(len(labels.MEANINGS[name]), 100, name)    # the labels API's description limit
            self.assertRegex(labels.COLOURS[name], r"^[0-9a-f]{6}$")

    def test_every_label_of_the_source_is_listed_and_every_listed_label_is_used(self):
        found = labels_in_source()
        unknown = {k: v for k, v in found.items() if k not in labels.LABELS}
        self.assertEqual(unknown, {})
        used = set(found) | labels_in_forms()
        self.assertEqual(sorted(set(labels.LABELS) - used), [])
        # the scan sees the places named in the list's comments (a scan that finds nothing would pass above)
        for name in ("submission", "automerge-halted", "review-queue", "unfavourable-limit", "page-proposal",
                     "hold-halted", "merge-queued", "hold-retry"):
            self.assertIn(name, found, name)

    def test_issue_forms_use_listed_labels(self):
        self.assertEqual(labels_in_forms(), {"submission", "page-proposal"})
        self.assertTrue(labels_in_forms() <= set(labels.LABELS))

    def test_operations_table_equals_the_list(self):
        with open(os.path.join(helpers.REPO, "docs", "operations.md"), encoding="utf-8") as f:
            text = f.read()
        section = text.split("### ラベルの一覧（`compat.py labels`）", 1)[1].split("\n## ", 1)[0]
        rows = dict(re.findall(r"(?m)^\| `([a-z][a-z0-9-]*)` \| (.+) \|$", section))
        self.assertEqual(rows, labels.MEANINGS)


class LabelsCommandTest(unittest.TestCase):
    def setUp(self):
        self.s = Scenario()

    def tearDown(self):
        self.s.close()

    def run_command(self, execute, argv=()):
        out = io.StringIO()
        gh = GitHub(self.s.fake, "OWNER/REPO", execute=execute, out=out)
        with mock.patch.object(automation, "make_github", return_value=(gh, self.s.now)):
            status = automation.main(["labels", "--checkout", self.s.checkout, "--scratch", self.s.scratch]
                                     + list(argv), out=out)
        return status, out.getvalue()

    def test_dry_run_without_responses_prints_the_list_and_contacts_nothing(self):
        out = io.StringIO()
        status = automation.main(["labels", "--checkout", self.s.checkout], out=out)
        self.assertEqual(status, 0)
        lines = out.getvalue().splitlines()
        self.assertEqual(lines[:12], ["%s\t%s" % (n, labels.MEANINGS[n]) for n in labels.LABELS])
        self.assertIn('"would": "connect"', lines[12])
        self.assertEqual(self.s.fake.calls, [])

    def test_dry_run_sends_nothing(self):
        self.s.fake.repo_labels = [{"name": "bug", "color": "d73a4a", "description": "x"}]
        status, out = self.run_command(execute=False)
        self.assertEqual(status, 0)
        self.assertEqual(self.s.fake.mutating(), [])
        self.assertEqual(out.count('"would": "POST"'), 12)
        self.assertEqual([c[1] for c in self.s.fake.calls], ["GET /repos/OWNER/REPO/labels?page=1&per_page=100"])

    def test_execute_creates_exactly_the_missing_ones_and_a_second_run_nothing(self):
        self.s.fake.repo_labels = [{"name": "bug", "color": "d73a4a", "description": "x"},
                                   {"name": "submission", "color": "000000", "description": "own text"},
                                   {"name": "Hold-Retry", "color": "111111", "description": None}]
        status, out = self.run_command(execute=True)
        self.assertEqual(status, 0)
        created = [c[2]["name"] for c in self.s.fake.mutating()]
        self.assertEqual(created, [n for n in labels.LABELS if n not in ("submission", "hold-retry")])
        self.assertTrue(all(c[0] == "POST" and c[1] == "POST /repos/OWNER/REPO/labels"
                            for c in self.s.fake.mutating()))
        for c in self.s.fake.mutating():
            self.assertEqual((c[2]["color"], c[2]["description"]),
                             (labels.COLOURS[c[2]["name"]], labels.MEANINGS[c[2]["name"]]))
        # the existing ones are left as they were (another colour, another case)
        self.assertEqual(self.s.fake.repo_labels[1], {"name": "submission", "color": "000000",
                                                      "description": "own text"})
        self.assertEqual(self.s.fake.repo_labels[2]["name"], "Hold-Retry")
        n = len(self.s.fake.mutating())
        status, out = self.run_command(execute=True)
        self.assertEqual((status, len(self.s.fake.mutating())), (0, n))
        self.assertIn('"missing": []', out)

    def test_placeholder_stops_execute(self):
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"GITHUB_REPOSITORY": "OWNER/REPO"}), \
                mock.patch("tools.compat.gh_http.HttpTransport", side_effect=AssertionError("no network")):
            status = automation.main(["labels", "--execute", "--checkout", self.s.checkout], out=out)
        self.assertEqual(status, 1)
        self.assertEqual(out.getvalue().split("\t")[0], "config-placeholder")


if __name__ == "__main__":
    unittest.main()
