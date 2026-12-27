"""Fixes of early verification findings.

- every anchored pattern is applied with fullmatch ("$" also matches before a final newline)
- effective-state --product with an unknown id fails with a fixed reason code
- minLength is applied to display strings too (no silently ignored keyword)
- rename-item / split-item are all-or-nothing
"""

import importlib
import json
import os
import re
import shutil
import unittest
from unittest import mock

from tests import helpers
from tools.compat import edit, layout
from tools.compat.manifest_urls import ManifestError, manifest_urls
from tools.compat.schema import SchemaSet, ValidationContext

# (module, attribute, a value the pattern accepts)
PATTERNS = [
    ("cli", "_COMMIT_RE", "0123456789abcdef0123456789abcdef01234567"),
    ("cli", "_TIME_RE", "2026-11-18T00:00:00Z"),
    ("manifest_urls", "_BASE_RE", "https://raw.githubusercontent.com/OWNER/REPO"),
    ("manifest_urls", "_BRANCH_RE", "dist"),
    ("manifest_urls", "_COMMIT_RE", "0123456789abcdef0123456789abcdef01234567"),
    ("manifest_urls", "_PATH_RE", "v1/pages/index.json"),
    ("manifest_urls", "_SHA_RE", "0" * 64),
    ("edit", "_ITEM_ID_RE", "alpha.lit.one"),
    ("edit", "_PRODUCT_RE", "demo-alpha"),
    ("build", "_OUT_NAME_RE", "index.json"),
    ("validate", "_AREA_FILE_RE", "alpha.json"),
    ("validate", "_PRODUCT_RE", "demo-alpha"),
    ("validate", "_PRODUCT_FILE_RE", "demo-alpha.json"),
    ("validate", "_SAFE_PATH_RE", "items/alpha.json"),
    ("urls", "_HOST_RE", "docs.demo-alpha.example"),
    ("display", "_HOST_RE", "docs.example"),
    ("display", "_IPV4_RE", "10.0.0.1"),
    ("layout", "PAGE_RE", "index"),
    ("layout", "SECTION_KEY_RE", "alpha.lit"),
    ("layout", "PAGE_PATH_RE", "v1/pages/index.json"),
    ("layout", "SECTION_PATH_RE", "v1/sections/index/alpha.lit.json"),
    ("layout", "SUMMARY_GLOBAL_RE", "iecCompatV1_index_summary"),
    ("layout", "SECTION_GLOBAL_RE", "iecCompatV1_index$alpha$lit"),
    ("layout", "OVERVIEW_GLOBAL_RE", "iecCompatV1_overview"),
    ("layout", "RENAMES_GLOBAL_RE", "iecCompatV1_renames"),
]


class TrailingNewlineTest(unittest.TestCase):
    """Anchored patterns are applied with fullmatch."""

    def test_no_match_call_in_tools(self):
        """Every regular expression in tools/ is applied with fullmatch, search, sub, split or
        finditer; re.match / Pattern.match (prefix match, "$" before a final newline) is not used."""
        bad = []
        root = os.path.join(helpers.REPO, "tools")
        for base, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for name in files:
                if name.endswith(".py"):
                    with open(os.path.join(base, name), encoding="utf-8") as f:
                        for no, line in enumerate(f, 1):
                            if re.search(r"\.match\(", line):
                                bad.append("%s:%d" % (name, no))
        self.assertEqual(bad, [])

    def test_every_module_pattern_rejects_a_trailing_newline(self):
        seen = set()
        for mod, attr, good in PATTERNS:
            pat = getattr(importlib.import_module("tools.compat." + mod), attr)
            seen.add((mod, attr))
            self.assertIsNotNone(pat.fullmatch(good), (mod, attr))
            self.assertIsNone(pat.fullmatch(good + "\n"), (mod, attr))
        # every module-level compiled pattern anchored with ^...$ is listed above
        for name in os.listdir(os.path.join(helpers.REPO, "tools", "compat")):
            if not name.endswith(".py"):
                continue
            module = importlib.import_module("tools.compat." + name[:-3]) if name != "__main__.py" else None
            for attr, value in vars(module).items() if module else []:
                if isinstance(value, re.Pattern) and value.pattern.startswith("^"):
                    self.assertIn((name[:-3], attr), seen)

    def test_schema_pattern_and_property_name(self):
        s = SchemaSet({"t.json": {"type": "object", "additionalProperties": {"type": "integer"},
                                  "propertyNames": {"type": "string", "pattern": "^s[0-9]{1,3}$"},
                                  "properties": {"d": {"type": "string",
                                                       "pattern": "^[0-9]{4}-(0[1-9]|1[0-2])$"}}}})
        ctx = ValidationContext()
        self.assertEqual(s.validate({"s9": 1, "d": "2023-02"}, "t.json", ctx), [])
        self.assertEqual(s.validate({"s9\n": 1}, "t.json", ctx), [("", "schema-property-name")])
        self.assertEqual(s.validate({"d": "2023-02\n"}, "t.json", ctx), [("/d", "schema-pattern")])

    def test_cli_commit_and_time_with_newline_are_usage(self):
        tree = helpers.materialize("valid")
        try:
            out = os.path.join(os.path.dirname(tree), "out")
            for extra in (["--source-commit", "0123456789abcdef0123456789abcdef01234567\n"],
                          ["--generated-at", "2026-11-18T00:00:00Z\n"]):
                code, res, _ = helpers.run_cli_json("build", "--tree", tree, "--reviewed-tree", tree, "--out", out,
                                                    *extra)
                self.assertEqual((code, [f["code"] for f in res["findings"]]), (2, ["usage"]), extra)
            self.assertFalse(os.path.exists(out))
            code, res, _ = helpers.run_cli_json("rename-item", "--tree", tree, "--from", "alpha.lit.one",
                                                "--to", "alpha.literal.one\n")
            self.assertEqual((code, [f["code"] for f in res["findings"]]), (1, ["edit-bad-id"]))
            code, res, _ = helpers.run_cli_json("export-snapshot", "--dist", out, "--page", "index\n",
                                                "--out", os.path.join(os.path.dirname(tree), "snap"))
            self.assertEqual((code, [f["code"] for f in res["findings"]]), (1, ["usage"]))
        finally:
            helpers.cleanup(tree)

    def test_manifest_urls_values_with_newline(self):
        m = {"content_commit": "a" * 40, "files": [{"path": "v1/overview.json"}]}
        base = "https://raw.githubusercontent.com/o/r"
        cases = [(dict(m, content_commit="a" * 40 + "\n"), base, "dist", "manifest-bad-value"),
                 (dict(m, files=[{"path": "v1/overview.json\n"}]), base, "dist", "manifest-bad-value"),
                 (m, base + "\n", "dist", "usage"),
                 (m, base, "dist\n", "usage")]
        for manifest, b, branch, code in cases:
            with self.assertRaises(ManifestError) as cm:
                manifest_urls(manifest, b, branch)
            self.assertEqual(cm.exception.code, code)

    def test_layout_names_with_newline(self):
        self.assertFalse(layout.page_ok("index\n"))
        self.assertFalse(layout.section_key_ok("alpha.lit\n"))
        self.assertFalse(layout.section_name_usable("alpha.lit\n"))
        self.assertIsNone(layout.parse_section_path("v1/sections/index/alpha.lit.json\n"))
        self.assertEqual(layout.parse_section_path("v1/sections/index/alpha.lit.json"), ("index", "alpha.lit"))

    def test_file_name_with_trailing_newline(self):
        """A data file named "gamma.json\\n" is not an area file (where the file system allows the name)."""
        tree = helpers.materialize("valid")
        try:
            src = os.path.join(tree, "items", "beta.json")
            dst = os.path.join(tree, "items", "gamma.json\n")
            try:
                shutil.copyfile(src, dst)
            except OSError:
                self.skipTest("this file system does not allow a newline in a file name")
            if not os.path.isfile(dst):
                self.skipTest("this file system does not allow a newline in a file name")
            code, res, _ = helpers.run_cli_json("validate", tree)
            self.assertEqual((code, [f["code"] for f in res["findings"]]), (1, ["tree-unexpected-file"]))
        finally:
            helpers.cleanup(tree)


class EffectiveStateUnknownProductTest(unittest.TestCase):
    """effective-state --product with an unknown id."""

    def test_unknown_product_is_a_fixed_reason_code(self):
        tree = helpers.materialize("valid")
        try:
            code, res, _ = helpers.run_cli_json("effective-state", "--tree", tree, "--product", "demo-gamma")
            self.assertEqual((code, [f["code"] for f in res["findings"]]), (1, ["product-not-found"]))
            code, out, err = helpers.run_cli("effective-state", "--tree", tree, "--product", "demo-gamma")
            self.assertEqual((code, out.splitlines(), err), (1, ["product-not-found\t\t"], ""))
            code, out, _ = helpers.run_cli("effective-state", "--tree", tree, "--product", "demo-beta")
            self.assertEqual((code, sorted(json.loads(out))), (0, ["demo-beta"]))
        finally:
            helpers.cleanup(tree)


class DisplayMinLengthTest(unittest.TestCase):
    """minLength together with display is applied (code points), before the display rules."""

    class Ctx(ValidationContext):
        def display(self, value, type_name, max_length):
            return "display-too-long" if max_length is not None and len(value) > max_length else None

    def test_min_length_with_display(self):
        s = SchemaSet({"t.json": {"type": "string", "display": "name", "minLength": 3, "maxLength": 5}})
        self.assertEqual(s.check_schemas({"name": {}}), [])
        ctx = self.Ctx()
        self.assertEqual(s.validate("ab", "t.json", ctx), [("", "schema-min-length")])
        self.assertEqual(s.validate("日本語", "t.json", ctx), [])
        self.assertEqual(s.validate("abcdef", "t.json", ctx), [("", "display-too-long")])


class EditAllOrNothingTest(unittest.TestCase):
    """rename-item and split-item write everything or nothing."""

    def setUp(self):
        self.tree = helpers.materialize("valid")

    def tearDown(self):
        helpers.cleanup(self.tree)

    def _bytes(self):
        return {k: v[2] for k, v in helpers.snapshot_dir(self.tree).items()}

    def _no_leftovers(self):
        for base, dirs, files in os.walk(self.tree):
            for name in dirs + files:
                self.assertNotIn(".compat-", name, os.path.join(base, name))

    def _fail_on_second_replace(self):
        real = edit._replace
        calls = []

        def replace(src, dst):
            calls.append(dst)
            if len(calls) == 2:
                raise OSError("injected failure")
            real(src, dst)
        return calls, replace

    def test_rename_failure_after_first_file_restores_everything(self):
        before = self._bytes()
        calls, replace = self._fail_on_second_replace()
        with mock.patch.object(edit, "_replace", replace):
            with self.assertRaises(OSError):
                edit.rename_item(self.tree, "alpha.lit.one", "alpha.lit.first")
        self.assertEqual(len(calls), 2)
        self.assertEqual(self._bytes(), before)
        self._no_leftovers()

    def test_split_failure_after_first_file_restores_everything(self):
        before = self._bytes()
        calls, replace = self._fail_on_second_replace()
        with mock.patch.object(edit, "_replace", replace):
            with self.assertRaises(OSError):
                edit.split_item(self.tree, "beta.obj.make", ["beta.obj.make_class", "beta.obj.make_block"])
        self.assertEqual(len(calls), 2)
        self.assertEqual(self._bytes(), before)
        self._no_leftovers()

    def _fail_staged_write(self, nth):
        """write_text that writes half of the text of the nth staged file, then fails."""
        real = edit.write_text
        staged = []

        def write(path, text):
            if ".compat-new-" not in os.path.basename(path):
                return real(path, text)
            staged.append(path)
            if len(staged) == nth:
                real(path, text[:len(text) // 2])
                raise OSError("injected write failure")
            return real(path, text)
        return staged, write

    def _assert_untouched(self, before):
        self.assertEqual(self._bytes(), before)
        self._no_leftovers()
        code, res, _ = helpers.run_cli_json("validate", self.tree)
        self.assertEqual((code, res["findings"]), (0, []))

    def test_rename_staged_write_failure_leaves_no_file(self):
        for nth in (1, 2):
            before = self._bytes()
            staged, write = self._fail_staged_write(nth)
            with mock.patch.object(edit, "write_text", write):
                with self.assertRaises(OSError):
                    edit.rename_item(self.tree, "alpha.lit.one", "alpha.lit.first")
            self.assertEqual(len(staged), nth)
            self._assert_untouched(before)

    def test_split_staged_write_failure_leaves_no_file(self):
        for nth in (1, 2):
            before = self._bytes()
            staged, write = self._fail_staged_write(nth)
            with mock.patch.object(edit, "write_text", write):
                with self.assertRaises(OSError):
                    edit.split_item(self.tree, "beta.obj.make", ["beta.obj.make_class", "beta.obj.make_block"])
            self.assertEqual(len(staged), nth)
            self._assert_untouched(before)

    def test_invalid_result_writes_nothing(self):
        before = self._bytes()
        real = edit.load_tree

        def load(root):
            tree, findings = real(root)
            if ".compat-edit-" in root:
                return None, [helpers_finding()]
            return tree, findings

        with mock.patch.object(edit, "load_tree", load):
            findings = edit.rename_item(self.tree, "alpha.lit.one", "alpha.lit.first")
        self.assertEqual([f.code for f in findings], ["id-duplicate", "edit-result-invalid"])
        self.assertEqual(self._bytes(), before)
        self._no_leftovers()

    def test_success_still_writes_every_file(self):
        self.assertEqual(edit.rename_item(self.tree, "alpha.lit.one", "alpha.lit.first"), [])
        sup = helpers.load(os.path.join(self.tree, "support", "demo-alpha", "alpha.json"))
        self.assertIn("alpha.lit.first", sup["statements"])
        self._no_leftovers()


def helpers_finding():
    from tools.compat.errors import Finding
    return Finding("items/alpha.json", "/items/0/id", "id-duplicate")


class SectionOutputDirTest(unittest.TestCase):
    def test_foreign_file_in_sections_is_refused(self):
        tree = helpers.materialize("valid")
        try:
            out = os.path.join(os.path.dirname(tree), "out")
            os.makedirs(os.path.join(out, "v1", "sections", "index"))
            with open(os.path.join(out, "v1", "sections", "index", "notes.txt"), "w") as f:
                f.write("x")
            code, res, _ = helpers.run_cli_json("build", "--tree", tree, "--reviewed-tree", tree, "--out", out)
            self.assertEqual([f["code"] for f in res["findings"]], ["build-out-unexpected-content"])
            self.assertEqual(os.listdir(os.path.join(out, "v1", "sections", "index")), ["notes.txt"])
        finally:
            helpers.cleanup(tree)


if __name__ == "__main__":
    unittest.main()
