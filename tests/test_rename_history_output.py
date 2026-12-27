"""Old ids and keys after the data changed: merging one item into another (rename-item --merge), the
published rename history v1/renames.json with its snapshot script renames.js (docs/dist-v1.md), the strict
drift check of that script, and one finding for a directory where a page file should be.
"""

import hashlib
import io
import json
import os
import re
import shutil
import unittest

from tests import helpers
from tests.p2util import Scenario, read_dir
from tests.test_p7a_page_changes import PAGE, real_copy, tree_bytes
from tools import site_keys
from tools.compat import automation, derive, edit, forms
from tools.compat.validate import load_tree

DATE = "2026-11-19"
TESTED = {"s1": {"type": "tested", "version_tested": "1.0", "method": "Compiled a test program"}}


def statements(tree):
    """{product: {item id: statement}} of every support file of a tree."""
    out = {}
    d = os.path.join(tree, "support")
    for pid in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        for name in sorted(os.listdir(os.path.join(d, pid))):
            if name != "_rows.json":
                out.setdefault(pid, {}).update(helpers.load(os.path.join(d, pid, name))["statements"])
    return out


def history_example(tree):
    """The commands of the example in docs/dist-v1.md: a section rename, a chain, a split and a merge."""
    assert edit.rename_section(tree, "alpha.func", "alpha.function", date=DATE) == []
    assert edit.rename_item(tree, "alpha.lit.one", "alpha.lit.first", date=DATE) == []
    assert edit.rename_item(tree, "alpha.lit.first", "alpha.lit.uno", date=DATE) == []
    assert edit.split_item(tree, "beta.obj.make", ["beta.obj.make_class", "beta.obj.make_block"], date=DATE) == []
    assert edit.rename_item(tree, "beta.obj.call", "beta.obj.make_class", date=DATE, merge=True) == []


def build(tree, out):
    code, res, err = helpers.run_cli_json("build", "--tree", tree, "--reviewed-tree", tree, "--out", out)
    assert code == 0, (res, err)


# ---------------------------------------------------------------------------
class MergeItemTest(unittest.TestCase):
    def setUp(self):
        self.tree = helpers.materialize("valid")

    def tearDown(self):
        helpers.cleanup(self.tree)

    def test_merge_in_one_area_moves_the_statement_and_records_the_history(self):
        before = statements(self.tree)
        code, res, _ = helpers.run_cli_json("rename-item", "--tree", self.tree, "--from", "beta.obj.make",
                                            "--to", "beta.obj.call", "--merge")
        self.assertEqual((code, res["findings"]), (0, []), res)
        self.assertEqual((res["section_from"], res["section_to"], res["page_from"], res["page_to"]),
                         ("beta.obj", "beta.obj", "oo", "oo"))
        items = helpers.load(os.path.join(self.tree, "items", "beta.json"))["items"]
        self.assertEqual([i["id"] for i in items], ["beta.obj.call"])
        after = statements(self.tree)
        self.assertEqual(after["demo-alpha"]["beta.obj.call"], before["demo-alpha"]["beta.obj.make"])
        self.assertNotIn("beta.obj.make", after["demo-alpha"])
        self.assertEqual(sum(len(v) for v in after.values()), sum(len(v) for v in before.values()))
        hist = helpers.load(os.path.join(self.tree, "spec", "renames.json"))["renames"]
        self.assertEqual(hist, [{"date": hist[0]["date"], "command": "rename-item", "kind": "item",
                                 "from": "beta.obj.make", "to": ["beta.obj.call"]}])
        self.assertEqual(load_tree(self.tree)[1], [])
        # a statement under the old id is refused with the kept id named
        helpers.json_set(os.path.join(self.tree, "support", "demo-beta", "alpha.json"), "/statements/beta.obj.make",
                         {"status": "yes", "src": [{"ref": "s1"}]})
        self.assertEqual([(f.code, f.pointer, f.hint) for f in load_tree(self.tree)[1]],
                         [("ref-renamed-item", "/statements/beta.obj.make", "beta.obj.call")])

    def test_merge_into_another_area_moves_the_statement_with_its_source(self):
        helpers.json_remove(os.path.join(self.tree, "support", "demo-alpha", "alpha.json"), "/statements/alpha.lit.two")
        before = statements(self.tree)
        source = helpers.load(os.path.join(self.tree, "support", "demo-alpha", "beta.json"))["sources"]["s1"]
        self.assertEqual(edit.rename_item(self.tree, "beta.obj.make", "alpha.lit.two", merge=True), [])
        alpha = helpers.load(os.path.join(self.tree, "support", "demo-alpha", "alpha.json"))
        moved = alpha["statements"]["alpha.lit.two"]
        self.assertEqual(moved["status"], before["demo-alpha"]["beta.obj.make"]["status"])
        self.assertEqual(alpha["sources"][moved["src"][0]["ref"]], source)
        beta = helpers.load(os.path.join(self.tree, "support", "demo-alpha", "beta.json"))
        self.assertEqual((beta["statements"], beta["sources"]), ({}, {}))
        after = statements(self.tree)
        self.assertEqual(sum(len(v) for v in after.values()), sum(len(v) for v in before.values()))
        self.assertEqual(load_tree(self.tree)[1], [])

    def test_merge_that_would_lose_something_is_refused_and_writes_nothing(self):
        before = tree_bytes(self.tree)
        cases = [
            ("alpha.lit.one", "alpha.lit.two", [("items/alpha.json", "/items/0/rows"),
                                                ("support/demo-alpha/alpha.json", "/statements/alpha.lit.one"),
                                                ("support/demo-beta/alpha.json", "/statements/alpha.lit.one")]),
            ("alpha.lit.overflow", "beta.obj.call", [("items/alpha.json", "/items/5/kind")]),
        ]
        for old, new, where in cases:
            with self.assertRaises(edit.EditError) as cm:
                edit.rename_item(self.tree, old, new, merge=True)
            self.assertEqual(sorted((f.file, f.pointer, f.code) for f in cm.exception.findings),
                             sorted((f, p, "edit-merge-conflict") for f, p in where), old)
        helpers.save(os.path.join(self.tree, "spec", "mapping-exceptions.json"), {"exceptions": [
            {"item": "beta.obj.call", "rows": ["demo.lit.form_one", "demo.mirror.form_one"], "reason": "Fixture exception of this test."}]})
        before = tree_bytes(self.tree)
        with self.assertRaises(edit.EditError) as cm:
            edit.rename_item(self.tree, "beta.obj.call", "beta.obj.make", merge=True)
        self.assertEqual([(f.file, f.pointer) for f in cm.exception.findings],
                         [("spec/mapping-exceptions.json", "/exceptions/0")])
        with self.assertRaises(edit.EditError) as cm:                  # without --merge: as before
            edit.rename_item(self.tree, "beta.obj.call", "beta.obj.make")
        self.assertEqual([f.code for f in cm.exception.findings], ["edit-target-exists"])
        self.assertEqual(tree_bytes(self.tree), before)


class MergedIdInJudgmentTest(unittest.TestCase):
    """The removed id resolves to the kept item in the judge's comment and in the Issue route."""

    def setUp(self):
        self.s = Scenario()
        self.assertEqual(edit.rename_item(self.s.checkout, "beta.obj.make", "beta.obj.call", merge=True), [])
        self.s.fake.set_main(read_dir(self.s.checkout))

    def tearDown(self):
        self.s.close()

    def test_pull_request_with_the_removed_id_is_rejected_with_the_kept_id(self):
        rel = "support/demo-alpha/beta.json"

        def f(doc):
            doc["statements"]["beta.obj.make"] = doc["statements"].pop("beta.obj.call")
        self.s.pr(7, {rel: self.s.edited(rel, f)})
        d = self.s.judge(7)
        self.assertEqual((d.outcome, d.row, d.codes()), ("reject", 2, ["ref-renamed-item"]), d)
        self.assertIn("Current id: `beta.obj.call`", self.s.comment(7))

    def test_issue_with_the_removed_id_is_rewritten(self):
        defs = forms.definitions(forms.product_ids(self.s.checkout))
        form = [x for x in defs if x["name"] == "support"][0]
        body = forms.render_body(form, {"product": "demo-beta", "item": "beta.obj.make", "status": "yes",
                                        "source_type": "tested", "version_tested": "2.0",
                                        "method": "Compiled a test program.", "consent": [forms.CONSENT_OPTION]})
        issue = self.s.fake.add_issue(21, author="example-u21", body=body)
        automation.issue_to_pr(self.s.ctx(), {"action": "opened", "issue": issue})
        self.assertIn("The item id `beta.obj.make` was renamed; the pull request uses `beta.obj.call`.",
                      self.s.comment(21))


class RealTreeTest(unittest.TestCase):
    """The repository's own data: the merged duplicate and the item of the row variables.var.user_type."""

    def test_removed_duplicate_resolves_to_the_kept_item(self):
        tree, findings = load_tree(helpers.REPO)
        self.assertEqual(findings, [])
        old, kept = ("variables.var_input_var_output.output_not_writable_by_caller",
                     "operators.member_access.fb_output_write_rejected")
        self.assertNotIn(old, tree.items)
        self.assertIn(kept, tree.items)
        self.assertEqual(tree.history.resolve("item", old), ([kept], False))
        copy = real_copy()
        try:
            helpers.save(os.path.join(copy, "products", "demo-merge.json"), {
                "id": "demo-merge", "vendor": "Demo Vendor", "name": "Demo Merge", "short_name": "Demo Merge",
                "based_on": None, "url": None, "variants": [{"id": "default", "name": "Default"}],
                "default_variant": "default", "versions": [{"id": "1.0", "date": "2020-01"}]})
            helpers.save(os.path.join(copy, "support", "demo-merge", "variables.json"), {
                "product": "demo-merge", "area": "variables", "sources": TESTED,
                "statements": {old: {"status": "yes", "src": [{"ref": "s1"}]}}})
            self.assertEqual([(f.code, f.hint) for f in load_tree(copy)[1]], [("ref-renamed-item", kept)])
        finally:
            helpers.cleanup(copy)

    def test_user_type_row_derives_from_the_new_item(self):
        tree, _ = load_tree(helpers.REPO)
        it = tree.items["variables.var.user_type"]
        self.assertEqual((it["kind"], it["basis"], it["page"], it["section"], it["rows"]),
                         ("feature", "standard", "index", "variables.var", [{"row": "variables.var.user_type"}]))
        self.assertEqual(derive.row_references(tree)["variables.var.user_type"], {None: ["variables.var.user_type"]})
        self.assertEqual(len(tree.items), 2160)  # S119: - 1 merged, - 2 deleted; S116: - 5 merged, - 3 deleted; S115: - 1; S110: + 20 items; S80: + 4 attribute items, - 2 merged; S76: + 2 character range items; S75: + 3 by the split of the method result type range, + 5 var_access items, + 1 access specifier before constant; S74: - 12 merged, + 31 split parts, + 15 new; S73c: + 4 default protected items, + 3 bcd input widths, + 3 by the split of the function result type range; S73b: + 5 split parts; later item changes: tests/test_item_marks.py; S72: + 10; S73: + 206

    def test_build_of_the_repository_publishes_the_rename_data(self):
        tmp = helpers.new_tmp()
        try:
            out = os.path.join(tmp, "out")
            build(helpers.REPO, out)
            r = helpers.load(os.path.join(out, "v1", "renames.json"))
            self.assertEqual(r["items"]["variables.var_input_var_output.output_not_writable_by_caller"],
                             ["operators.member_access.fb_output_write_rejected"])
            # one entry per old id of spec/renames.json (the later ones: tests/test_item_marks.py)
            hist = helpers.load(os.path.join(helpers.REPO, "spec", "renames.json"))["renames"]
            self.assertEqual(sorted(r["items"]), sorted(h["from"] for h in hist if h["kind"] == "item"))
            self.assertEqual(r["sections"], {})
            tree, _ = load_tree(helpers.REPO)
            self.assertEqual(r["section_pages"], {it["section"]: it["page"] for it in
                                                  sorted(tree.items.values(), key=lambda i: i["section"])})
            ov = helpers.load(os.path.join(out, "v1", "overview.json"))
            row = [x for x in ov["rows"] if x["id"] == "variables.var.user_type"][0]
            self.assertEqual([x["item"] for x in row["items"]], ["variables.var.user_type"])
            self.assertNotIn("variables.var.user_type", ov["unreferenced_rows"]["other"])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------------------
class RenamesFileTest(unittest.TestCase):
    def setUp(self):
        self.tree = helpers.materialize("valid")
        self.tmp = os.path.dirname(self.tree)
        self.out = os.path.join(self.tmp, "out")

    def tearDown(self):
        helpers.cleanup(self.tree)

    def test_chains_splits_merges_and_section_renames_resolve_to_current_ids(self):
        history_example(self.tree)
        build(self.tree, self.out)
        r = helpers.load(os.path.join(self.out, "v1", "renames.json"))
        self.assertEqual(r["sections"], {"alpha.func": ["alpha.function"]})
        self.assertEqual(r["items"], {
            "alpha.func.name_form": ["alpha.function.name_form"],
            "alpha.func.symbol_form": ["alpha.function.symbol_form"],
            "alpha.lit.first": ["alpha.lit.uno"],                       # chain: the final id, not the next one
            "alpha.lit.one": ["alpha.lit.uno"],
            "beta.obj.call": ["beta.obj.make_class"],                   # merged
            "beta.obj.make": ["beta.obj.make_class", "beta.obj.make_block"]})     # split: a list
        self.assertEqual(r["section_pages"], {"alpha.function": "index", "alpha.lit": "index", "beta.obj": "oo"})

    def test_a_target_that_no_longer_exists_is_left_out(self):
        self.assertEqual(edit.rename_item(self.tree, "alpha.lit.old", "alpha.lit.older", date=DATE), [])
        for pid in ("demo-alpha",):
            helpers.json_remove(os.path.join(self.tree, "support", pid, "alpha.json"), "/statements/alpha.lit.older")
        doc = helpers.load(os.path.join(self.tree, "items", "alpha.json"))
        doc["items"] = [i for i in doc["items"] if i["id"] != "alpha.lit.older"]
        helpers.save(os.path.join(self.tree, "items", "alpha.json"), doc)
        self.assertEqual(load_tree(self.tree)[1], [])
        build(self.tree, self.out)
        self.assertEqual(helpers.load(os.path.join(self.out, "v1", "renames.json"))["items"], {})

    def test_documented_example_is_the_real_output(self):
        history_example(self.tree)
        build(self.tree, self.out)
        with open(os.path.join(self.out, "v1", "renames.json"), encoding="utf-8") as f:
            real = f.read()
        with open(os.path.join(helpers.REPO, "docs", "dist-v1.md"), encoding="utf-8") as f:
            doc = f.read()
        part = doc.split("## `v1/renames.json`", 1)[1]
        example = re.search(r"```json\n(.*?)\n```", part, re.S).group(1)
        self.assertEqual(example, real)

    def test_manifest_lists_it_and_the_snapshot_bundles_it(self):
        build(self.tree, self.out)
        manifest = helpers.load(os.path.join(self.out, "v1", "manifest.json"))
        with open(os.path.join(self.out, "v1", "renames.json"), "rb") as f:
            data = f.read()
        entry = [e for e in manifest["files"] if e["kind"] == "renames"]
        self.assertEqual(entry, [{"kind": "renames", "path": "v1/renames.json", "bytes": len(data),
                                  "sha256": hashlib.sha256(data).hexdigest()}])
        # old readers: the entries of the existing kinds are unchanged in form
        self.assertEqual(sorted(e["kind"] for e in manifest["files"]), ["overview", "page", "page", "renames"])
        snap = os.path.join(self.tmp, "snap")
        code, res, _ = helpers.run_cli_json("export-snapshot", "--dist", self.out, "--renames", "--out", snap)
        self.assertEqual((code, res["written"]), (0, {"renames.js": len(data) + len("globalThis.iecCompatV1_renames = ;\n")}))
        with open(os.path.join(snap, "renames.js"), encoding="ascii") as f:
            self.assertEqual(f.read(), "globalThis.iecCompatV1_renames = %s;\n" % data.decode("ascii"))
        with open(os.path.join(self.out, "v1", "renames.json"), "ab") as f:
            f.write(b" ")
        code, res, _ = helpers.run_cli_json("export-snapshot", "--dist", self.out, "--renames", "--out", snap)
        self.assertEqual([x["code"] for x in res["findings"]], ["snapshot-renames-mismatch"])
        os.remove(os.path.join(self.out, "v1", "renames.json"))
        code, res, _ = helpers.run_cli_json("export-snapshot", "--dist", self.out, "--renames", "--out", snap)
        self.assertEqual([x["code"] for x in res["findings"]], ["snapshot-renames-missing"])
        code, res, _ = helpers.run_cli_json("export-snapshot", "--dist", self.out, "--renames", "--overview",
                                            "--out", snap)
        self.assertEqual(code, 2)

    def test_manifest_urls_and_publish_include_it(self):
        s = Scenario()
        try:
            self.assertEqual(automation.publish(s.ctx()), "published")
            files = s.fake.tree_files(s.fake.refs["dist"])
            self.assertIn("v1/renames.json", files)
            manifest = json.loads(files["v1/manifest.json"])
            self.assertIn("v1/renames.json", [e["path"] for e in manifest["files"]])
        finally:
            s.close()


# ---------------------------------------------------------------------------
class RenamesSnapshotDriftTest(unittest.TestCase):
    """The strict check reports a missing or stale renames.js; a directory in place of a page gives one line."""

    def setUp(self):
        self.tree = helpers.materialize("valid")
        self.tmp = os.path.dirname(self.tree)
        helpers.save(os.path.join(self.tree, "spec", "pages.json"), {"pages": [
            {"id": "index", "file": "iec_61131-3/index.html"}, {"id": "oo", "file": "iec_61131-3/oo.html"}]})
        self.site = os.path.join(self.tmp, "site")
        d = os.path.join(self.site, "iec_61131-3")
        os.makedirs(d)
        for page, keys in {"index": ["alpha.lit", "alpha.func"], "oo": ["beta.obj"]}.items():
            heads = "".join('<h3 data-compat="%s">%s</h3>\n<p>text</p>\n' % (k, k) for k in keys)
            with open(os.path.join(d, page + ".html"), "w", encoding="utf-8", newline="\n") as f:
                f.write(PAGE % (page, heads))
        self.snap = os.path.join(d, "compat", "snapshot", "v1")
        out = os.path.join(self.tmp, "out")
        build(self.tree, out)
        for args in (["--page", "index"], ["--page", "oo"], ["--renames"]):
            code, res, _ = helpers.run_cli_json("export-snapshot", "--dist", out, *args, "--out", self.snap)
            self.assertEqual(code, 0, res)

    def tearDown(self):
        helpers.cleanup(self.tree)

    def _strict(self):
        out = io.StringIO()
        code = site_keys.compare_command(self.site, self.tree, out, strict=True)
        return code, out.getvalue().splitlines()

    def test_clean_then_missing_then_stale(self):
        self.assertEqual(self._strict(), (0, ["strict: 0 finding(s)"]))
        os.remove(os.path.join(self.snap, "renames.js"))
        code, lines = self._strict()
        self.assertEqual((code, [ln.split("\t")[:2] for ln in lines[:-1]]),
                         (1, [["drift-snapshot-missing", "iec_61131-3/compat/snapshot/v1/renames.js"]]))
        self.assertIn("export-snapshot --dist <build> --renames --out", lines[0])
        with open(os.path.join(self.snap, "renames.js"), "w", encoding="ascii", newline="\n") as f:
            f.write('globalThis.iecCompatV1_renames = {"format_version":1};\n')
        code, lines = self._strict()
        self.assertEqual((code, [ln.split("\t")[:2] for ln in lines[:-1]]),
                         (1, [["drift-snapshot-differs", "renames.js"]]))

    def test_a_rename_makes_the_bundled_copy_stale(self):
        self.assertEqual(edit.rename_item(self.tree, "alpha.lit.one", "alpha.lit.first", date=DATE), [])
        code, lines = self._strict()
        self.assertIn("drift-snapshot-differs\trenames.js", "\n".join(lines))

    def test_directory_in_place_of_a_page_file_is_one_finding(self):
        page = os.path.join(self.site, "iec_61131-3", "oo.html")
        os.remove(page)
        os.makedirs(page)
        code, lines = self._strict()
        codes = [ln.split("\t")[0] for ln in lines[:-1]]
        self.assertEqual(code, 1)
        self.assertEqual(codes.count("drift-page-without-file"), 1, lines)
        self.assertNotIn("drift-page-unreadable", codes, lines)


if __name__ == "__main__":
    unittest.main()
