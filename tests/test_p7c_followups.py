"""Follow-ups of the page-change commands.

- the temporary work directory of an edit command is removed also when a data file is read-only;
- strict drift check on an unreadable page (drift-page-unreadable);
- rename-item names the section and page the item moved to;
- the drift codes of the code are in the reason-code table of docs/operations.md.
"""

import hashlib
import io
import json
import os
import re
import stat
import unittest

from tests import helpers
from tests import test_p7a_page_changes as p7a
from tools import site_keys
from tools.compat import edit


def tree_hash(tree):
    h = hashlib.sha256()
    for rel, data in sorted(p7a.tree_bytes(tree).items()):
        h.update(rel.encode("utf-8") + b"\0" + hashlib.sha256(data).digest())
    return h.hexdigest()


def leftovers(tree):
    return sorted(n for n in os.listdir(tree) if n.startswith(".compat-"))


# ---------------------------------------------------------------------------
class ReadOnlyDataFileTest(unittest.TestCase):
    """A read-only data file makes the edit fail while it writes its temporary copy; nothing stays behind."""

    def setUp(self):
        self.tree = helpers.materialize("valid")
        self.ro = os.path.join(self.tree, "items", "alpha.json")

    def tearDown(self):
        os.chmod(self.ro, stat.S_IWRITE)
        helpers.cleanup(self.tree)

    def _check(self, *args):
        os.chmod(self.ro, stat.S_IREAD)
        before = tree_hash(self.tree)
        code, out, err = helpers.run_cli(*args)
        self.assertEqual(code, 1, (out, err))
        self.assertNotIn("Traceback", err)
        lines = out.splitlines()
        self.assertEqual(len(lines), 1, lines)
        cols = lines[0].split("\t")
        self.assertEqual((cols[0], cols[1]), ("edit-write-failed", "items/alpha.json"), lines)
        self.assertIn("writable", cols[3])
        self.assertEqual(tree_hash(self.tree), before)
        self.assertEqual(leftovers(self.tree), [])
        code, res, err = helpers.run_cli_json(*args)
        self.assertEqual((code, [(f["code"], f["file"]) for f in res["findings"]]),
                         (1, [("edit-write-failed", "items/alpha.json")]))
        self.assertEqual(leftovers(self.tree), [])

    def test_rename_section_fails_and_leaves_nothing(self):
        self._check("rename-section", "--tree", self.tree, "--from", "alpha.lit", "--to", "alpha.literal")

    def test_rename_item_fails_and_leaves_nothing(self):
        self._check("rename-item", "--tree", self.tree, "--from", "alpha.lit.one", "--to", "alpha.lit.uno")

    def test_move_section_fails_and_leaves_nothing(self):
        helpers.save(os.path.join(self.tree, "spec", "pages.json"), {"pages": [
            {"id": "index", "file": "iec_61131-3/index.html"}, {"id": "oo", "file": "iec_61131-3/oo.html"}]})
        self._check("move-section", "--tree", self.tree, "--key", "alpha.lit", "--to", "oo")

    def test_cleanup_removes_a_read_only_copy_directly(self):
        os.chmod(self.ro, stat.S_IREAD)
        with self.assertRaises(OSError):
            edit.rename_section(self.tree, "alpha.lit", "alpha.literal")
        self.assertEqual(leftovers(self.tree), [])

    def test_check_copy_of_from_tsv_removes_a_read_only_copy(self):
        """lines.check_with_validator (from-tsv and the form "several answers at once") makes its copy like the
        edit commands (edit.validate_in_copy): a read-only data file leaves no .compat-edit-lines-* behind."""
        from tools.compat import lines as L
        from tools.compat.validate import load_tree
        os.chmod(self.ro, stat.S_IREAD)
        parsed, _ = L.parse("alpha.lit.one yes\n")
        taken, _ = L.resolve(load_tree(self.tree)[0], "demo-alpha", parsed)
        self.assertTrue(taken)
        L.check_with_validator(self.tree, "demo-alpha", {"type": "vendor_statement", "title": "Demo"}, taken)
        self.assertEqual(leftovers(self.tree), [])


# ---------------------------------------------------------------------------
class UnreadablePageTest(unittest.TestCase):
    """Strict mode names a page that is not valid UTF-8 instead of printing a traceback."""

    setUp = p7a.StrictDriftTest.setUp
    tearDown = p7a.StrictDriftTest.tearDown
    _write_site = p7a.StrictDriftTest._write_site

    def test_invalid_byte_is_a_finding(self):
        with open(os.path.join(self.site, "iec_61131-3", "oo.html"), "ab") as f:
            f.write(b"\xff")
        code, out, err = helpers.run_cli("site-keys", self.site, "--tree", self.tree, "--strict")
        self.assertEqual(code, 1, (out, err))
        self.assertNotIn("Traceback", err)
        lines = out.splitlines()
        hits = [ln for ln in lines if ln.startswith("drift-page-unreadable\t")]
        self.assertEqual(len(hits), 1, lines)
        self.assertIn("iec_61131-3/oo.html", hits[0])
        self.assertIn("\tfix: ", hits[0])
        self.assertEqual(lines[-1], "strict: %d finding(s)" % (len(lines) - 1))
        # the keys of the unreadable page are not reported as missing
        self.assertFalse([ln for ln in lines if ln.startswith("drift-section-without-heading")], lines)

    def test_default_mode_keeps_its_behavior_for_a_readable_site(self):
        out = io.StringIO()
        code = site_keys.compare_command(self.site, self.tree, out)
        rep = json.loads(out.getvalue())
        self.assertEqual((code, rep["problems"], rep["item_sections_not_on_page"]), (0, [], []))


# ---------------------------------------------------------------------------
class RenameItemResultTest(unittest.TestCase):
    """The result names the old and new section and page."""

    def setUp(self):
        self.tree = helpers.materialize("valid")

    def tearDown(self):
        helpers.cleanup(self.tree)

    def test_move_to_a_section_on_another_page_without_section_option(self):
        code, res, _ = helpers.run_cli_json("rename-item", "--tree", self.tree, "--from", "alpha.func.name_form",
                                            "--to", "beta.obj.name_form")
        self.assertEqual((code, res["findings"]), (0, []), res)
        self.assertEqual({k: res[k] for k in ("renamed", "section_from", "section_to", "page_from", "page_to")},
                         {"renamed": True, "section_from": "alpha.func", "section_to": "beta.obj",
                          "page_from": "index", "page_to": "oo"})
        it = p7a.items_of(self.tree)["beta.obj.name_form"]
        self.assertEqual((it["section"], it["page"]), ("beta.obj", "oo"))

    def test_move_with_section_option_in_text_output(self):
        code, out, _ = helpers.run_cli("rename-item", "--tree", self.tree, "--from", "alpha.func.name_form",
                                       "--to", "beta.obj.name_form", "--section", "beta.obj")
        self.assertEqual(code, 0, out)
        res = json.loads(out.strip().splitlines()[-1])
        self.assertEqual((res["section_from"], res["section_to"], res["page_from"], res["page_to"]),
                         ("alpha.func", "beta.obj", "index", "oo"))

    def test_rename_inside_the_section_reports_equal_values(self):
        code, res, _ = helpers.run_cli_json("rename-item", "--tree", self.tree, "--from", "alpha.lit.one",
                                            "--to", "alpha.lit.uno")
        self.assertEqual(code, 0, res)
        self.assertEqual((res["section_from"], res["section_to"], res["page_from"], res["page_to"]),
                         ("alpha.lit", "alpha.lit", "index", "index"))

    def test_help_states_the_page_rule(self):
        code, out, _ = helpers.run_cli("rename-item", "--help")
        flat = " ".join(out.split())
        self.assertEqual(code, 0)
        self.assertIn("takes that section and the page of that section", flat)
        self.assertIn("page_from", flat)


# ---------------------------------------------------------------------------
class DriftCodesDocumentedTest(unittest.TestCase):
    """Every drift-* code that site_keys.py can emit is in the table of docs/operations.md."""

    def test_codes_of_the_code_are_in_the_table(self):
        with open(os.path.join(helpers.REPO, "tools", "site_keys.py"), encoding="utf-8") as f:
            code = {c for c in re.findall(r'"(drift-[a-z-]+)"', f.read())}
        with open(os.path.join(helpers.REPO, "docs", "operations.md"), encoding="utf-8") as f:
            doc = f.read()
        self.assertGreaterEqual(len(code), 13)
        missing = sorted(c for c in code if "`%s`" % c not in doc)
        self.assertEqual(missing, [])

    def test_strict_has_a_help_text(self):
        _code, out, _ = helpers.run_cli("site-keys", "--help")     # the exit status of --help is not asserted
        self.assertIn("drift-* codes", " ".join(out.split()))


if __name__ == "__main__":
    unittest.main()
