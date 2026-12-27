"""A JSON file whose whole content is the value null (packet D8).

jsonio.read_json returns None for such a file, the value that validate._read also returns after a failed read.
Callers that tested `if v is None` dropped the file without a finding, or failed later with a traceback. Now:

- validate: every file kind read through validate._read (schema files, the six required policy files, the
  optional policy/display.json, every role of data file that _scan returns) gets schema-type at that file; exit 1,
  no traceback; build writes nothing;
- the judge: a pull request whose changed data file is null is rejected (row 2, schema-type at the file), as for []
  (it was merged when the file was a support file);
- publish: policy/review.json null on the default branch halts (publish-build-failed, the Issue names the file)
  instead of a traceback; a dist manifest that is null is named in the output and replaced;
- issue-to-pr and forms (they read the checkout's data files before anything validates them), --recorded,
  export-snapshot: a null file is named in one finding line, never taken for an absent file, never a traceback;
- edit commands: validate first, so split-item stops with the finding instead of a traceback.

Pinned only (the same before this packet): [], 0, "" and an empty file; a pull request that changes a policy file
(the merge result uses the checkout's policy); the event file; manifest-urls; a page summary of export-snapshot; the
reviewed tree (an unreadable file counts as absent there, review.py); a null value inside a document.
"""

import hashlib
import io
import json
import os
import shutil
import unittest
from unittest import mock

from tests import helpers
from tests.fakegh import read_dir
from tests.p2util import Scenario, jbytes
from tools.compat import automation, forms, history, review
from tools.compat.collect import PolicyError
from tools.compat.gh import GitHub
from tools.compat.validate import load_tree

NULL = b"null\n"
SUPPORT = "support/demo-alpha/alpha.json"
PRODUCT = "products/demo-beta.json"
# every role of data file that validate._scan returns, with one file of the valid fixture (or a new one)
DATA_FILES = {"items": "items/alpha.json", "product": "products/demo-alpha.json", "rows": "spec/rows.json",
              "exceptions": "spec/mapping-exceptions.json", "pages": "spec/pages.json",
              "renames": "spec/renames.json", "headings": "spec/headings-without-items.json",
              "support": SUPPORT, "row_support": "support/demo-alpha/_rows.json"}
POLICY_FILES = ["limits", "compliance", "review", "automerge", "source-hosts", "denylist"]


def put(tree, rel, data):
    p = os.path.join(tree, *rel.split("/"))
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.write(data)


def found(res):
    return [(f["code"], f["file"], f["pointer"]) for f in res["findings"]]


def lf(text):
    """Standard output of a command run in a separate interpreter, with LF line ends (CRLF on Windows)."""
    return text.replace("\r\n", "\n")


def null_file(case, name):
    """A new file holding null in a new directory (removed after the test)."""
    tmp = helpers.new_tmp()
    case.addCleanup(shutil.rmtree, tmp, True)
    p = os.path.join(tmp, name)
    with open(p, "wb") as f:
        f.write(NULL)
    return p


class _TreeCase(unittest.TestCase):
    def setUp(self):
        self.tree = helpers.materialize("valid")
        self.out = os.path.join(os.path.dirname(self.tree), "out")

    def tearDown(self):
        helpers.cleanup(self.tree)

    def validate(self):
        code, res, err = helpers.run_cli_json("validate", self.tree)
        self.assertNotIn("Traceback", err)
        return code, found(res)

    def build(self):
        code, res, err = helpers.run_cli_json("build", "--tree", self.tree, "--reviewed-tree", self.tree,
                                              "--out", self.out)
        self.assertNotIn("Traceback", err)
        return code, found(res)

    def expect_null_finding(self, rel):
        """validate and build of the tree with rel = null: schema-type at rel only, exit 1, nothing written."""
        put(self.tree, rel, NULL)
        self.assertEqual(self.validate(), (1, [("schema-type", rel, "")]), rel)
        self.assertEqual(self.build(), (1, [("build-validation-failed", "", ""), ("schema-type", rel, "")]), rel)
        self.assertFalse(os.path.exists(self.out), rel)


class DataFileNullTest(_TreeCase):
    def test_every_role_of_data_file(self):
        """Before: items and products gave findings at other files only (ref-unknown-area, ref-unknown-product),
        spec/rows.json a KeyError traceback, the four optional spec files and both kinds of support file exit 0."""
        for role, rel in sorted(DATA_FILES.items()):
            with self.subTest(role=role):
                self.tearDown()
                self.setUp()
                self.expect_null_finding(rel)

    def test_valid_tree_still_validates_and_builds(self):
        self.assertEqual(self.validate(), (0, []))
        code, res = self.build()
        self.assertEqual((code, res), (0, []))

    def test_support_file_null_no_longer_validates(self):
        """The consequence of the silent skip: the tree validated and built with the statements of that file
        missing (exit 0, files written)."""
        put(self.tree, SUPPORT, NULL)
        tree, findings = load_tree(self.tree)
        self.assertIsNone(tree)
        self.assertEqual([(f.code, f.file) for f in findings], [("schema-type", SUPPORT)])

    def test_product_file_null_is_named(self):
        """The product used to disappear: the findings named its support directory and another product's
        based_on (ref-unknown-product), not the file."""
        put(self.tree, "products/demo-alpha.json", NULL)
        self.assertEqual(self.validate(), (1, [("schema-type", "products/demo-alpha.json", "")]))

    def test_neighbours_of_null(self):
        """Pinned: the same path already gave schema-type / json-syntax for these."""
        for data, code in ((b"[]\n", "schema-type"), (b"0\n", "schema-type"), (b'""\n', "schema-type"),
                           (b"", "json-syntax")):
            with self.subTest(data=data):
                put(self.tree, SUPPORT, data)
                self.assertEqual(self.validate(), (1, [(code, SUPPORT, "")]))

    def test_null_inside_a_document_is_unaffected(self):
        """Pinned: a field whose value is null is checked by the schema as before (allowed where the schema allows
        it, a finding with a pointer elsewhere); it never meets the file-level rule."""
        doc = helpers.load(os.path.join(self.tree, "products", "demo-alpha.json"))
        self.assertIsNone(doc["based_on"])                      # allowed null field: still valid
        self.assertEqual(self.validate(), (0, []))
        helpers.json_set(os.path.join(self.tree, *SUPPORT.split("/")), "/statements/alpha.lit.one", None)
        code, res = self.validate()
        self.assertEqual(code, 1)
        self.assertTrue(res and all(f[1] == SUPPORT and f[2].startswith("/statements/") for f in res), res)


class PolicyAndSchemaNullTest(_TreeCase):
    def test_six_required_policy_files(self):
        """Before: a KeyError traceback for each, exit 1, nothing on standard output."""
        for name in POLICY_FILES:
            with self.subTest(name=name):
                self.tearDown()
                self.setUp()
                self.expect_null_finding("policy/%s.json" % name)

    def test_optional_display_file(self):
        """D7's case, now through the same reader (its special branch is gone)."""
        self.expect_null_finding("policy/display.json")

    def test_schema_files(self):
        """Before: items.schema.json gave a KeyError traceback; common.schema.json gave schema-bad-ref findings at
        the other schema files and none at itself."""
        for name in ("items.schema.json", "common.schema.json"):
            with self.subTest(name=name):
                self.tearDown()
                self.setUp()
                helpers.apply_ops(self.tree, [{"op": "copy_schema"}])
                self.expect_null_finding("schema/" + name)


class JudgeNullTest(unittest.TestCase):
    def setUp(self):
        self.s = Scenario()

    def tearDown(self):
        self.s.close()

    def judged(self, rel, data=NULL):
        self.s.pr(10, {rel: data})
        d = self.s.judge(10)
        return d, self.s.comment(10), self.s.labels(10)

    def expect_reject(self, rel, data=NULL):
        d, body, labels = self.judged(rel, data)
        self.assertEqual((d.outcome, d.row, d.codes(), d.reasons), ("reject", 2, ["schema-type"], [("schema-type", rel)]))
        self.assertEqual(labels, ["rejected"])
        self.assertIn("- `schema-type` at `%s`: " % rel, body)
        self.assertEqual(self.s.fake.merged, [])

    def test_support_file_null_is_rejected(self):
        """Before: merged (row 11, label merge-queued); the merge would have deleted every statement of the file."""
        self.expect_reject(SUPPORT)

    def test_product_file_null_is_rejected_at_the_file(self):
        """Before: rejected with ref-unknown-product at support/demo-beta, not at the changed file."""
        self.expect_reject(PRODUCT)

    def test_rows_file_null_is_rejected(self):
        """Before: hold retry validator-exception (the KeyError of validate), judged again every hour."""
        self.expect_reject("spec/rows.json")

    def test_support_file_empty_array_is_rejected(self):
        """Pinned neighbour."""
        self.expect_reject(SUPPORT, b"[]\n")

    def test_policy_file_null_waits_for_the_owner(self):
        """Pinned: the merge result uses the checkout's policy, so the pull request's policy/review.json is never
        parsed; a change of policy/ is held at row 4 whatever its content."""
        d, _body, labels = self.judged("policy/review.json")
        self.assertEqual((d.outcome, d.kind, d.row, d.reasons),
                         ("hold", "owner-review", 4, [("path-owner-review", "policy/review.json")]))
        self.assertEqual(labels, ["hold-owner-review"])


class PublishNullTest(unittest.TestCase):
    def setUp(self):
        self.s = Scenario()

    def tearDown(self):
        self.s.close()

    def halts(self):
        return [i for i in self.s.fake.issues.values() if "automerge-halted" in [lb["name"] for lb in i["labels"]]]

    def test_review_file_null_on_main_halts(self):
        """Before: AttributeError traceback at the read of reviewed_through; no halt Issue."""
        self.assertEqual(automation.publish(self.s.ctx()), "published")
        dist = self.s.fake.refs["dist"]
        files = self.s.fake.tree_files(self.s.fake.refs["main"])
        files["policy/review.json"] = NULL
        self.s.fake.set_main(files)
        self.assertEqual(automation.publish(self.s.ctx()), "publish-build-failed")
        self.assertEqual(self.s.fake.refs["dist"], dist)
        halts = self.halts()
        self.assertEqual(len(halts), 1)
        self.assertIn("publish-build-failed", halts[0]["body"])
        self.assertIn("Detail: `policy/review.json`", halts[0]["body"])

    def test_dist_manifest_null_is_named_and_replaced(self):
        """Before: AttributeError traceback; nothing published. Now handled like a manifest without source_commit
        (as {} was before), with one output line naming the file."""
        self.s.fake.refs["dist"] = self.s.fake.put_commit(self.s.fake.put_tree({"v1/manifest.json": NULL}), [])
        self.assertEqual(automation.publish(self.s.ctx()), "published")
        lines = [json.loads(ln) for ln in self.s.out.getvalue().splitlines() if ln.startswith("{")]
        self.assertIn({"event": "publish-old-manifest-not-an-object", "file": "v1/manifest.json"}, lines)
        manifest = json.loads(self.s.fake.tree_files(self.s.fake.refs["dist"])["v1/manifest.json"])
        self.assertEqual(manifest["source_commit"], self.s.fake.refs["main"])


class IntakeNullTest(unittest.TestCase):
    """issue-to-pr reads the checkout's data files (only its schema and policy are validated first)."""

    VALUES = {"product": "demo-alpha", "item": "alpha.lit.two", "status": "yes", "source_type": "tested",
              "version_tested": "V3", "method": "Compiled a small program"}

    def setUp(self):
        self.s = Scenario()
        self.s.fake.add_user("example-user")

    def tearDown(self):
        self.s.close()

    def issue(self, form_name, values):
        defs = forms.definitions(forms.product_ids(self.s.checkout))
        form = [f for f in defs if f["name"] == form_name][0]
        body = forms.render_body(form, dict(values, consent=[forms.CONSENT_OPTION]))
        return self.s.fake.add_issue(70, author="example-user", body=body)

    def intake_error(self, null_rel, form_name="support", values=None):
        put(self.s.checkout, null_rel, NULL)
        issue = self.issue(form_name, values or self.VALUES)
        with self.assertRaises(PolicyError) as cm:
            automation.issue_to_pr(self.s.ctx(), {"action": "opened", "issue": json.loads(json.dumps(issue))})
        self.assertEqual([(f.code, f.file) for f in cm.exception.findings], [("schema-type", null_rel)])
        self.assertEqual([n for n, p in self.s.fake.pulls.items() if p["head"]["ref"] == "compat/issue-70"], [])
        self.assertEqual(self.s.fake.comments.get(70, []), [])

    def test_support_file_null(self):
        """Before: taken for an absent file; a pull request with a new support file was opened."""
        self.intake_error(SUPPORT)

    def test_product_file_null(self):
        """Before: taken for an absent file; the Issue was rejected with form-unknown-product."""
        self.intake_error("products/demo-alpha.json")

    def test_items_file_null(self):
        """Before: rejected with form-unknown-item."""
        self.intake_error("items/alpha.json")

    def test_new_product_file_null(self):
        """Before: null counted as "no such product" and a pull request was opened."""
        self.intake_error("products/demo-gamma.json", "new-product",
                          {"product": "demo-gamma", "vendor": "Example", "name": "Gamma", "short_name": "Gamma"})

    def test_renames_file_null(self):
        """Before: an empty rename history (an old item id in the form was not rewritten)."""
        self.intake_error("spec/renames.json")

    def test_history_readers(self):
        tree = helpers.materialize("valid")
        try:
            self.assertEqual(len(history.load(tree).records), 0)       # absent: empty, as before
            put(tree, "items/beta.json", NULL)
            with self.assertRaises(PolicyError) as cm:
                history._current(tree)
            self.assertEqual([(f.code, f.file) for f in cm.exception.findings], [("schema-type", "items/beta.json")])
        finally:
            helpers.cleanup(tree)

    def test_command_prints_the_finding(self):
        put(self.s.checkout, SUPPORT, NULL)
        issue = self.issue("support", self.VALUES)
        path = os.path.join(self.s.scratch, "event.json")
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            json.dump({"action": "opened", "issue": issue}, f)
        out = io.StringIO()
        gh = GitHub(self.s.fake, "OWNER/REPO", execute=True, out=out)
        with mock.patch.object(automation, "make_github", return_value=(gh, self.s.now)):
            status = automation.main(["issue-to-pr", "--event-file", path, "--checkout", self.s.checkout,
                                      "--scratch", self.s.scratch], out=out)
        self.assertEqual((status, out.getvalue()), (1, "schema-type\t%s\t\n" % SUPPORT))


class FormsCommandNullTest(unittest.TestCase):
    def test_pages_file_null(self):
        """Before: the default page list, as for an absent spec/pages.json."""
        tree = helpers.materialize("valid")
        try:
            self.assertEqual(forms.page_ids(tree), forms.DEFAULT_PAGE_IDS)    # absent: the default, as before
            put(tree, "spec/pages.json", NULL)
            code, out, err = helpers.run_cli("forms", "--check", "--tree", tree)
            self.assertNotIn("Traceback", err)
            self.assertEqual((code, lf(out)), (1, "schema-type\tspec/pages.json\t\n"))
        finally:
            helpers.cleanup(tree)


class RecordedNullTest(unittest.TestCase):
    def test_recorded_file_null(self):
        """Before: TypeError traceback at the first request of the dry run."""
        p = null_file(self, "recorded.json")
        code, out, err = helpers.run_cli("sweep", "--checkout", helpers.REPO, "--recorded", p)
        self.assertNotIn("Traceback", err)
        self.assertEqual((code, lf(out)), (1, "schema-type\t%s\t\n" % p))


class EditNullTest(_TreeCase):
    def test_split_item_stops_at_validation(self):
        """Before: validate passed (the null support file was skipped) and split-item failed with a TypeError
        traceback."""
        put(self.tree, "support/demo-beta/alpha.json", NULL)
        before = read_dir(self.tree, ("items", "support", "spec"))
        code, res, err = helpers.run_cli_json("split-item", "--tree", self.tree, "--from", "alpha.lit.two",
                                              "--to", "alpha.lit.two_a", "--to", "alpha.lit.two_b")
        self.assertNotIn("Traceback", err)
        self.assertEqual((code, found(res)), (1, [("build-validation-failed", "", ""),
                                                  ("schema-type", "support/demo-beta/alpha.json", "")]))
        self.assertEqual(read_dir(self.tree, ("items", "support", "spec")), before)


class SnapshotNullTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tree = helpers.materialize("valid")
        cls.dist = os.path.join(os.path.dirname(cls.tree), "dist")
        code, out, err = helpers.run_cli("build", "--tree", cls.tree, "--reviewed-tree", cls.tree, "--out", cls.dist)
        assert code == 0, (out, err)
        cls.page = sorted(n[:-5] for n in os.listdir(os.path.join(cls.dist, "v1", "pages")))[0]
        cls.files = read_dir(cls.dist, ("v1",))

    @classmethod
    def tearDownClass(cls):
        helpers.cleanup(cls.tree)

    def setUp(self):
        for rel, data in self.files.items():         # every case starts from the real build output
            put(self.dist, rel, data)
        self.snap = helpers.new_tmp()
        self.addCleanup(shutil.rmtree, self.snap, True)

    def export(self, *args):
        code, res, err = helpers.run_cli_json("export-snapshot", "--dist", self.dist, "--out", self.snap, *args)
        self.assertNotIn("Traceback", err)
        return code, found(res), sorted(os.listdir(self.snap))

    def match_manifest(self, rel):
        man = json.loads(self.files["v1/manifest.json"])
        for e in man["files"]:
            if e["path"] == rel:
                e["bytes"], e["sha256"] = len(NULL), hashlib.sha256(NULL).hexdigest()
        put(self.dist, "v1/manifest.json", jbytes(man))

    def test_manifest_null(self):
        """Before: AttributeError traceback (page scripts); --renames skipped the manifest check (exit 0)."""
        put(self.dist, "v1/manifest.json", NULL)
        for args in (("--page", self.page), ("--renames",), ("--overview",)):
            with self.subTest(args=args):
                self.assertEqual(self.export(*args), (1, [("schema-type", "v1/manifest.json", "")], []))

    def test_section_file_null(self):
        """Before: exit 0, the section script written with section_data null (the listing matched)."""
        summ = json.loads(self.files["v1/pages/%s.json" % self.page])
        key, rec = sorted(summ["sections"].items())[0]
        put(self.dist, rec["path"], NULL)
        rec["bytes"], rec["sha256"] = len(NULL), hashlib.sha256(NULL).hexdigest()
        put(self.dist, "v1/pages/%s.json" % self.page, jbytes(summ))
        man = json.loads(self.files["v1/manifest.json"])
        data = (json.dumps(summ, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        for e in man["files"]:
            if e["path"] == "v1/pages/%s.json" % self.page:
                e["bytes"], e["sha256"] = len(data), hashlib.sha256(data).hexdigest()
        put(self.dist, "v1/manifest.json", jbytes(man))
        self.assertEqual(self.export("--page", self.page), (1, [("schema-type", rec["path"], "")], []))

    def test_overview_and_renames_null(self):
        """Before: exit 0, globalThis.<name> = null; written (the manifest entry matched)."""
        for rel, arg in (("v1/overview.json", "--overview"), ("v1/renames.json", "--renames")):
            with self.subTest(rel=rel):
                self.setUp()
                put(self.dist, rel, NULL)
                self.match_manifest(rel)
                self.assertEqual(self.export(arg), (1, [("schema-type", rel, "")], []))

    def test_limits_null(self):
        """Before: TypeError traceback."""
        lp = null_file(self, "limits.json")
        for args in (("--page", self.page), ("--overview",)):
            with self.subTest(args=args):
                self.assertEqual(self.export(*args, "--limits", lp), (1, [("schema-type", lp, "")], []))

    def test_page_summary_null(self):
        """Pinned: snapshot-bad-value at the page summary, as before."""
        put(self.dist, "v1/pages/%s.json" % self.page, NULL)
        self.assertEqual(self.export("--page", self.page),
                         (1, [("snapshot-bad-value", "v1/pages/%s.json" % self.page, "")], []))

    def test_valid_dist_exports(self):
        code, res, written = self.export("--page", self.page)
        self.assertEqual((code, res), (0, []))
        self.assertIn("%s.summary.js" % self.page, written)


class AlreadyFineTest(unittest.TestCase):
    """Pinned: these readers already answered a null file with their own finding."""

    def test_event_file(self):
        with self.assertRaises(automation.CollectError) as cm:
            automation.read_event(null_file(self, "event.json"))
        self.assertEqual(cm.exception.reason, "event-bad")

    def test_manifest_urls(self):
        p = null_file(self, "manifest.json")
        code, res, err = helpers.run_cli_json("manifest-urls", "--manifest", p,
                                              "--base", "https://raw.githubusercontent.com/OWNER/REPO")
        self.assertNotIn("Traceback", err)
        self.assertEqual((code, found(res)), (1, [("manifest-bad-value", "", "")]))

    def test_reviewed_tree_reads_null_as_absent(self):
        """review.py: the reviewed tree is read loosely; an unreadable file counts as absent (the statements and
        the product are marked unreviewed). A null file is unreadable in that sense."""
        tree = helpers.materialize("valid")
        try:
            put(tree, PRODUCT, NULL)
            put(tree, "support/demo-beta/alpha.json", NULL)
            old = review.load_loose(tree, {})
            self.assertEqual(sorted(old["products"]), ["demo-alpha"])
            self.assertEqual([k for k in old["statements"] if k[0] == "demo-beta"], [])
        finally:
            helpers.cleanup(tree)


if __name__ == "__main__":
    unittest.main()
