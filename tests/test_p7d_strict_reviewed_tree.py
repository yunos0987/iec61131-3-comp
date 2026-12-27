"""site-keys --strict compares the bundled snapshot against a build made with the right reviewed tree.

A snapshot exported from a build whose reviewed tree differs from the data tree carries unreviewed marks. The
strict check with the default (reviewed tree = data tree) names that case (drift-snapshot-reviewed-state);
--reviewed-tree <dir> (as for build) makes it pass; a snapshot that is really stale is drift-snapshot-differs
with and without the option.
"""

import io
import os
import shutil
import unittest

from tests import helpers
from tools import site_keys

PAGE = '<html><body data-compat-page="%s">\n<h2>Intro</h2>\n<p>x</p>\n%s</body></html>\n'
PAGES = {"index": ["alpha.lit", "alpha.func"], "oo": ["beta.obj"]}


class ReviewedTreeStrictTest(unittest.TestCase):
    """Fixture site; the snapshot is exported from a build with a reviewed tree that lacks two support files."""

    def setUp(self):
        self.tree = helpers.materialize("valid")
        self.tmp = os.path.dirname(self.tree)
        helpers.save(os.path.join(self.tree, "spec", "pages.json"), {"pages": [
            {"id": "index", "file": "iec_61131-3/index.html"}, {"id": "oo", "file": "iec_61131-3/oo.html"}]})
        self.site = os.path.join(self.tmp, "site")
        d = os.path.join(self.site, "iec_61131-3")
        os.makedirs(d)
        for page, keys in PAGES.items():
            heads = "".join('<h3 data-compat="%s">%s</h3>\n<p>text</p>\n' % (k, k) for k in keys)
            with open(os.path.join(d, page + ".html"), "w", encoding="utf-8", newline="\n") as f:
                f.write(PAGE % (page, heads))
        # The reviewed state the snapshot is built against: the tree without two support files (their
        # statements are unreviewed).
        self.reviewed = os.path.join(self.tmp, "reviewed")
        shutil.copytree(self.tree, self.reviewed)
        os.remove(os.path.join(self.reviewed, "support", "demo-alpha", "alpha.json"))
        os.remove(os.path.join(self.reviewed, "support", "demo-beta", "alpha.json"))
        self.snap = os.path.join(self.site, "iec_61131-3", "compat", "snapshot", "v1")

    def tearDown(self):
        helpers.cleanup(self.tree)

    def _export(self, reviewed):
        out = os.path.join(self.tmp, "build")
        shutil.rmtree(out, ignore_errors=True)
        shutil.rmtree(self.snap, ignore_errors=True)
        code, res, _ = helpers.run_cli_json("build", "--tree", self.tree, "--reviewed-tree", reviewed, "--out", out,
                                            "--generated-at", "2026-11-19T00:00:00Z")
        self.assertEqual(code, 0, res)
        for page in ("index", "oo"):
            code, res, _ = helpers.run_cli_json("export-snapshot", "--dist", out, "--page", page, "--out", self.snap)
            self.assertEqual(code, 0, res)
        for flag in ("--overview", "--renames"):
            code, res, _ = helpers.run_cli_json("export-snapshot", "--dist", out, flag, "--out", self.snap)
            self.assertEqual(code, 0, res)

    def _strict(self, reviewed=None):
        out = io.StringIO()
        code = site_keys.compare_command(self.site, self.tree, out, strict=True, reviewed_tree=reviewed)
        lines = out.getvalue().splitlines()
        return code, [ln.split("\t")[0] for ln in lines[:-1]], lines

    def test_different_reviewed_tree_is_named_and_the_option_passes(self):
        self._export(self.reviewed)
        code, found, lines = self._strict()
        self.assertEqual(code, 1, lines)
        self.assertEqual(sorted(set(found)), ["drift-snapshot-reviewed-state"], lines)
        # index (2 of 3 scripts carry marks) and overview.js; the oo scripts hold no statement of the two files
        self.assertEqual([ln.split("\t")[1].split(":")[0] for ln in lines[:-1]], ["index", "overview.js differs only in the review marks"], lines)
        for ln in lines[:-1]:
            self.assertIn("review marks", ln)
            self.assertIn("--reviewed-tree", ln.split("\tfix: ", 1)[1], ln)
        self.assertNotIn("drift-snapshot-differs", found)
        code, found, lines = self._strict(self.reviewed)
        self.assertEqual((code, found, lines[-1]), (0, [], "strict: 0 finding(s)"), lines)
        # the command line (compat.py site-keys) takes the option too
        c, out, _ = helpers.run_cli("site-keys", self.site, "--tree", self.tree, "--strict")
        self.assertEqual(c, 1, out)
        c, out, _ = helpers.run_cli("site-keys", self.site, "--tree", self.tree, "--reviewed-tree", self.reviewed,
                                    "--strict")
        self.assertEqual((c, out.strip()), (0, "strict: 0 finding(s)"))

    def test_wrong_option_value_still_names_the_reviewed_state(self):
        self._export(self.reviewed)
        code, found, lines = self._strict(self.tree)
        self.assertEqual(code, 1, lines)
        self.assertEqual(sorted(set(found)), ["drift-snapshot-reviewed-state"], lines)
        self.assertTrue(all("another reviewed state than --reviewed-tree" in ln for ln in lines[:-1]), lines)

    def test_really_stale_snapshot_is_differs_with_and_without_the_option(self):
        self._export(self.reviewed)
        helpers.json_set(os.path.join(self.tree, "items", "beta.json"), "/items/0/title_en", "Changed title")
        for reviewed in (None, self.reviewed):
            code, found, lines = self._strict(reviewed)
            self.assertEqual(code, 1, lines)
            self.assertIn("drift-snapshot-differs", found, lines)
            self.assertTrue(any(ln.startswith("drift-snapshot-differs\too: ") for ln in lines), lines)
            self.assertFalse(any(ln.startswith("drift-snapshot-differs\tindex") for ln in lines), lines)
            for ln in lines[:-1]:
                self.assertIn("\tfix: ", ln)

    def test_default_snapshot_of_the_tree_is_unchanged(self):
        self._export(self.tree)
        for reviewed in (None, self.tree):
            code, found, lines = self._strict(reviewed)
            self.assertEqual((code, found, lines[-1]), (0, [], "strict: 0 finding(s)"), lines)

    def test_option_misuse_is_a_usage_error(self):
        self._export(self.tree)
        out = io.StringIO()
        self.assertEqual(site_keys.compare_command(self.site, self.tree, out, strict=False,
                                                   reviewed_tree=self.reviewed), 2)
        self.assertIn("reviewed-tree-needs-strict", out.getvalue())
        out = io.StringIO()
        self.assertEqual(site_keys.compare_command(self.site, self.tree, out, strict=True,
                                                   reviewed_tree=os.path.join(self.tmp, "nowhere")), 2)
        self.assertIn("reviewed-tree-missing", out.getvalue())

    def test_default_mode_output_is_unchanged_and_help_names_the_option(self):
        out = io.StringIO()
        code = site_keys.compare_command(self.site, self.tree, out)
        self.assertEqual(code, 0, out.getvalue())
        self.assertIn('"problems": []', out.getvalue())
        _c, text, _ = helpers.run_cli("site-keys", "--help")      # compat.py maps help to exit 2 (existing behaviour)
        self.assertIn("--reviewed-tree", text)


if __name__ == "__main__":
    unittest.main()
