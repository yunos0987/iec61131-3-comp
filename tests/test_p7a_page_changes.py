"""The data follows page changes (docs/operations.md chapter 10).

Item id = section key + "." + name (validation); move-section and spec/pages.json; rename-section (and the
split of a section with rename-item); the rename history spec/renames.json (validation, judge, Issue intake);
site-keys --strict.
"""

import base64
import io
import json
import os
import shutil
import unittest
from unittest import mock

from tests import helpers
from tests.p2util import Scenario, read_dir
from tools import site_keys
from tools.compat import automation, edit, forms, history
from tools.compat import judge as J
from tools.compat.validate import load_tree

DATA_DIRS = ("spec", "items", "products", "policy", "schema")


def real_copy():
    """A copy of the repository's data (spec, items, products, policy, schema) under tests/.tmp."""
    tmp = helpers.new_tmp()
    tree = os.path.join(tmp, "tree")
    for d in DATA_DIRS:
        shutil.copytree(os.path.join(helpers.REPO, d), os.path.join(tree, d))
    return tree


def tree_bytes(tree):
    out = {}
    for base, dirs, files in os.walk(tree):
        dirs.sort()
        for name in files:
            p = os.path.join(base, name)
            with open(p, "rb") as f:
                out[os.path.relpath(p, tree)] = f.read()
    return out


def items_of(tree):
    out = {}
    for name in sorted(os.listdir(os.path.join(tree, "items"))):
        for it in helpers.load(os.path.join(tree, "items", name))["items"]:
            out[it["id"]] = it
    return out


def codes(findings):
    return [f.code for f in findings]


# ---------------------------------------------------------------------------
class StableKeyRuleTest(unittest.TestCase):
    """An item id is its section key, a dot and a name."""

    def test_violating_fixture_is_reported(self):
        tree = helpers.materialize("valid")
        try:
            self.assertEqual(load_tree(tree)[1], [])
            helpers.json_set(os.path.join(tree, "items", "beta.json"), "/items/0/section", "alpha.lit")
            findings = load_tree(tree)[1]
            self.assertEqual([(f.code, f.file, f.pointer) for f in findings],
                             [("item-id-section-prefix", "items/beta.json", "/items/0/id")])
        finally:
            helpers.cleanup(tree)

    def test_real_tree_has_no_violation(self):
        tree, findings = load_tree(helpers.REPO)
        self.assertEqual(findings, [])
        bad = [i for i, it in tree.items.items() if not i.startswith(it["section"] + ".")]
        self.assertEqual(bad, [])
        self.assertEqual(len(tree.items), 2160)  # S119: - 1 merged, - 2 deleted; S116: - 5 merged, - 3 deleted; S115: - 1; S110: + 20 items; S80: + 4 attribute items, - 2 merged; S76: + 2 character range items; S75: + 3 by the split of the method result type range, + 5 var_access items, + 1 access specifier before constant; S74: - 12 merged, + 31 split parts, + 15 new; S73c: + 4 default protected items, + 3 bcd input widths, + 3 by the split of the function result type range; S73b: + 5 split parts; S65: - 2 deleted, + 21 new; S68: + 197 meaning items; S72: + 10 (8 function block items on oo, 2 meaning items on index); S73: + 206 (25 initial value items, 179 split parts, + 4 - 2 by split-item)

    def test_page_list_is_used_by_validation_and_forms(self):
        tree, _ = load_tree(helpers.REPO)
        self.assertEqual(tree.pages, ["index", "oo", "stdpou"])
        self.assertEqual(sorted({it["page"] for it in tree.items.values()}), tree.pages)
        self.assertEqual(forms.page_ids(helpers.REPO), tree.pages)
        # the ids follow the built-in list; the files are the manuscripts of the split site (tests/test_d6_split_site.py)
        self.assertEqual([p for p, _ in site_keys.load_pages(helpers.REPO)], [p for p, _ in site_keys.PAGES])
        self.assertEqual(site_keys.load_pages(helpers.REPO), [(p, f.replace(".html", ".src.html"))
                                                              for p, f in site_keys.PAGES])
        copy = real_copy()
        try:
            doc = helpers.load(os.path.join(copy, "spec", "pages.json"))
            doc["pages"] = [p for p in doc["pages"] if p["id"] != "oo"]
            helpers.save(os.path.join(copy, "spec", "pages.json"), doc)
            findings = load_tree(copy)[1]
            self.assertEqual(set(codes(findings)), {"ref-unknown-page"})
            self.assertEqual(len(findings), 219)             # S116: - 1 merged; S75: + 3 by the split of the method result type range, + 1 access specifier before constant; S73c: + 3 default protected items; every item of the oo page (93 + 7 of the review + 24
            #                                                  + 4 this and super without ^
            #                                                  + 1 method result type range of D54
            #                                                  - 1 method recursion moved to index in S65
            #                                                  + 53 meaning items of S68
            #                                                  S72: + 8 function block versions of class items
            #                                                  S73: + 13 split parts, - 2 split by split-item
            #                                                  S74: + 12 by split-item (10 items into 22 parts),
            #                                                  - 2 merged (oofb, oofb_any_form), + 3 new items)
            # the generated form descriptions follow the list (forms --check would report the files)
            item_form = [f for f in forms.definitions([], forms.page_ids(copy)) if f["name"] == "item"][0]
            self.assertEqual([f["description"] for f in item_form["fields"] if f["id"] == "page"],
                             ["index or stdpou / index、stdpou のどれか。"])
        finally:
            helpers.cleanup(copy)


# ---------------------------------------------------------------------------
class MoveSectionTest(unittest.TestCase):
    """move-section on a copy of the real tree."""

    def setUp(self):
        self.tree = real_copy()

    def tearDown(self):
        helpers.cleanup(self.tree)

    def test_move_changes_only_page_and_the_published_files_follow(self):
        before = items_of(self.tree)
        code, res, _ = helpers.run_cli_json("move-section", "--tree", self.tree, "--key", "oop.property",
                                            "--to", "index")
        self.assertEqual((code, res["findings"]), (0, []), res)
        after = items_of(self.tree)
        self.assertEqual(list(before), list(after))
        moved = [i for i in before if before[i]["section"] == "oop.property"]
        self.assertEqual(len(moved), 31)                     # 10 + oop.property.io_sections_rejected
        #                                                      + 3 restriction items of the checked "should" proposals
        #                                                      + 7 meaning items of S68
        #                                                      S72: + 4 interface property items of function blocks
        #                                                      S73: + 3 parts split from one_side_only (set_only,
        #                                                      its meaning item, set_only_read_rejected)
        #                                                      S74: + 3 by split-item (io_sections_rejected into
        #                                                      get / set.var_input_rejected, get / set
        #                                                      .unimplemented_rejected into concrete / abstract)
        for iid in before:
            exp = dict(before[iid], page="index") if iid in moved else before[iid]
            self.assertEqual(after[iid], exp, iid)
        code, res, _ = helpers.run_cli_json("validate", self.tree)
        self.assertEqual((code, res["findings"]), (0, []))
        out = os.path.join(os.path.dirname(self.tree), "out")
        code, res, _ = helpers.run_cli_json("build", "--tree", self.tree, "--reviewed-tree", self.tree, "--out", out)
        self.assertEqual(code, 0, res)
        self.assertTrue(os.path.isfile(os.path.join(out, "v1", "sections", "index", "oop.property.json")))
        self.assertFalse(os.path.exists(os.path.join(out, "v1", "sections", "oo", "oop.property.json")))
        index = helpers.load(os.path.join(out, "v1", "pages", "index.json"))
        oo = helpers.load(os.path.join(out, "v1", "pages", "oo.json"))
        self.assertIn("oop.property", index["sections"])
        self.assertNotIn("oop.property", oo["sections"])
        # a move is not a rename: the history is as in the repository
        self.assertEqual(helpers.load(os.path.join(self.tree, "spec", "renames.json")),
                         helpers.load(os.path.join(helpers.REPO, "spec", "renames.json")))
        # the published rename data names the page that now holds the key (old links on oo can follow it)
        self.assertEqual(helpers.load(os.path.join(out, "v1", "renames.json"))["section_pages"]["oop.property"],
                         "index")

    def test_three_failures_write_nothing(self):
        before = tree_bytes(self.tree)
        for key, page, expect in (("oop.no_such_key", "index", "edit-section-not-found"),
                                  ("oop.property", "nopage", "edit-page-unknown"),
                                  ("oop.property", "oo", "edit-page-same")):
            code, res, _ = helpers.run_cli_json("move-section", "--tree", self.tree, "--key", key, "--to", page)
            self.assertEqual((code, [f["code"] for f in res["findings"]]), (1, [expect]))
            self.assertEqual(tree_bytes(self.tree), before)


# ---------------------------------------------------------------------------
TESTED = {"s1": {"type": "tested", "version_tested": "1.0", "method": "Checked with the demo compiler"}}
ROW_GONE = "<row>"


def _without_row_refs(rel, doc):
    """A copy of the parsed data file rel with the row ids at the places that hold one replaced by ROW_GONE: the
    "id" of each row of spec/rows.json, every "row" member (an item's row reference, mirror_of), the "rows" of
    each exception of spec/mapping-exceptions.json, and the keys of "rows" of a support/<product>/_rows.json.
    Everything else stays as it is."""
    def walk(v):
        if isinstance(v, dict):
            return {k: (ROW_GONE if k == "row" and isinstance(x, str) else walk(x)) for k, x in v.items()}
        if isinstance(v, list):
            return [walk(x) for x in v]
        return v
    out = walk(doc)
    if rel == "spec/rows.json":
        for r in out["rows"]:
            r["id"] = ROW_GONE
    elif rel == "spec/mapping-exceptions.json":
        for e in out["exceptions"]:
            e["rows"] = [ROW_GONE for _r in e.get("rows", [])]
    elif rel.startswith("support/") and rel.endswith("/_rows.json") and isinstance(out.get("rows"), dict):
        out["rows"] = [walk(v) for v in out["rows"].values()]
    return out


class RenameSectionTest(unittest.TestCase):
    """rename-section on a copy of the real tree with a fixture product."""

    def setUp(self):
        self.tree = real_copy()
        helpers.save(os.path.join(self.tree, "products", "demo-rename.json"), {
            "id": "demo-rename", "vendor": "Demo Vendor", "name": "Demo Rename", "short_name": "Demo Rename",
            "based_on": None, "url": None, "variants": [{"id": "default", "name": "Default"}],
            "default_variant": "default", "versions": [{"id": "1.0", "date": "2020-01"}]})
        helpers.save(os.path.join(self.tree, "support", "demo-rename", "oop.json"), {
            "product": "demo-rename", "area": "oop", "sources": TESTED, "statements": {
                "oop.method.declaration": {"status": "yes", "src": [{"ref": "s1"}]},
                "oop.method.public": {"status": "no", "src": [{"ref": "s1"}]},
                "oop.class.declaration": {"status": "yes", "src": [{"ref": "s1"}]}}})
        exc = helpers.load(os.path.join(self.tree, "spec", "mapping-exceptions.json"))
        exc["exceptions"].append({"item": "oop.method.declaration", "rows": ["oop.method.declaration", "oop.method.public"],
                                  "reason": "Fixture exception of this test."})
        helpers.save(os.path.join(self.tree, "spec", "mapping-exceptions.json"), exc)
        self.assertEqual(load_tree(self.tree)[1], [])

    def tearDown(self):
        helpers.cleanup(self.tree)

    def _search(self, needles):
        """Data files (other than the history) that contain any of the strings outside the places that hold a row
        id. A row id is a name that stays when the section it was named after is renamed (many row ids start with
        a section key, and 616 row ids equal the id of their item). Only the row ids at those places are taken
        out (_without_row_refs): the id of a row in spec/rows.json, every "row" member (an item's row reference,
        mirror_of), the rows of an exception in spec/mapping-exceptions.json and the keys of a _rows.json. An old
        item id left anywhere else (a statement key in support/, a value in products/) is still found, also when a
        row has the same id."""
        hits = []
        for rel, data in tree_bytes(self.tree).items():
            rel = rel.replace(os.sep, "/")
            if rel.split("/")[0] in ("spec", "items", "products", "support") and rel != "spec/renames.json":
                text = json.dumps(_without_row_refs(rel, json.loads(data.decode("utf-8"))), ensure_ascii=False)
                hits += [(rel, n) for n in needles if n in text]
        return hits

    def test_search_finds_an_old_item_id_that_is_also_a_row_id(self):
        # the old id oop.method.declaration is also a row id (the row is named after that item); left behind as a
        # statement key in support/ or as a value in products/, the search still finds it
        code, res, _ = helpers.run_cli_json("rename-section", "--tree", self.tree, "--from", "oop.method",
                                            "--to", "oop.methods")
        self.assertEqual((code, res["findings"]), (0, []), res)
        rows = [r["id"] for r in helpers.load(os.path.join(self.tree, "spec", "rows.json"))["rows"]]
        self.assertIn("oop.method.declaration", rows)
        self.assertEqual(self._search(['"oop.method.']), [])
        sup = os.path.join(self.tree, "support", "demo-rename", "oop.json")
        doc = helpers.load(sup)
        doc["statements"]["oop.method.declaration"] = doc["statements"].pop("oop.methods.declaration")
        helpers.save(sup, doc)
        self.assertEqual(self._search(['"oop.method.']), [("support/demo-rename/oop.json", '"oop.method.')])
        doc["statements"]["oop.methods.declaration"] = doc["statements"].pop("oop.method.declaration")
        helpers.save(sup, doc)
        prod = os.path.join(self.tree, "products", "demo-rename.json")
        doc = helpers.load(prod)
        doc["aliases"] = ["oop.method.declaration"]
        helpers.save(prod, doc)
        self.assertEqual(self._search(['"oop.method.']), [("products/demo-rename.json", '"oop.method.')])

    def test_rename_rewrites_items_statements_and_exceptions(self):
        old_ids = [i for i, it in items_of(self.tree).items() if it["section"] == "oop.method"]
        code, res, _ = helpers.run_cli_json("rename-section", "--tree", self.tree, "--from", "oop.method",
                                            "--to", "oop.methods")
        self.assertEqual((code, res["findings"]), (0, []), res)
        items = items_of(self.tree)
        new_ids = ["oop.methods" + i[len("oop.method"):] for i in old_ids]
        self.assertEqual([i for i in items if items[i]["section"] == "oop.methods"], new_ids)
        sup = helpers.load(os.path.join(self.tree, "support", "demo-rename", "oop.json"))["statements"]
        self.assertEqual(list(sup), ["oop.methods.declaration", "oop.methods.public", "oop.class.declaration"])
        exc = helpers.load(os.path.join(self.tree, "spec", "mapping-exceptions.json"))["exceptions"]
        self.assertEqual(exc[-1]["item"], "oop.methods.declaration")
        code, res, _ = helpers.run_cli_json("validate", self.tree)
        self.assertEqual((code, res["findings"]), (0, []))
        self.assertEqual(self._search(['"oop.method"', '"oop.method.']), [])
        before = len(helpers.load(os.path.join(helpers.REPO, "spec", "renames.json"))["renames"])
        hist = helpers.load(os.path.join(self.tree, "spec", "renames.json"))["renames"][before:]   # appended ones
        self.assertEqual((hist[0]["kind"], hist[0]["from"], hist[0]["to"]), ("section", "oop.method", ["oop.methods"]))
        self.assertEqual([(r["from"], r["to"]) for r in hist[1:]], [(o, [n]) for o, n in zip(old_ids, new_ids)])
        tree, _ = load_tree(self.tree)
        self.assertEqual(tree.statements["demo-rename"]["oop.methods.declaration"]["statement"]["status"], "yes")

    def test_merge_with_collision_and_without_flag_writes_nothing(self):
        before = tree_bytes(self.tree)
        code, res, _ = helpers.run_cli_json("rename-section", "--tree", self.tree, "--from", "oop.method",
                                            "--to", "oop.class")
        self.assertEqual((code, [f["code"] for f in res["findings"]]), (1, ["edit-section-exists"]))
        code, res, _ = helpers.run_cli_json("rename-section", "--tree", self.tree, "--from", "oop.method",
                                            "--to", "oop.class", "--merge")       # .declaration collides
        self.assertEqual((code, [f["code"] for f in res["findings"]]), (1, ["edit-target-exists"]))
        self.assertEqual(tree_bytes(self.tree), before)

    def test_merge_without_collision_moves_items_to_the_target_page(self):
        code, res, _ = helpers.run_cli_json("rename-section", "--tree", self.tree, "--from", "oop.property",
                                            "--to", "oop.class", "--merge")
        self.assertEqual((code, res["findings"]), (0, []), res)
        items = items_of(self.tree)
        self.assertIn("oop.class.get.class", items)
        self.assertEqual((items["oop.class.get.class"]["section"], items["oop.class.get.class"]["page"]),
                         ("oop.class", "oo"))

    def test_interrupted_rename_leaves_the_old_tree(self):
        before = tree_bytes(self.tree)
        real = edit._replace
        calls = []

        def replace(src, dst):
            calls.append(dst)
            if len(calls) == 2:
                raise OSError("injected failure")
            real(src, dst)
        with mock.patch.object(edit, "_replace", replace):
            with self.assertRaises(OSError):
                edit.rename_section(self.tree, "oop.method", "oop.methods")
        self.assertEqual(len(calls), 2)
        self.assertEqual(tree_bytes(self.tree), before)          # fully old (the first file was restored)
        self.assertEqual(edit.rename_section(self.tree, "oop.method", "oop.methods"), [])
        self.assertEqual(load_tree(self.tree)[1], [])            # and a complete run is fully new

    def test_split_a_section_with_rename_item(self):
        """Some items of oop.method move to a new section oop.method_access (same page)."""
        for name in ("public", "private"):
            code, res, _ = helpers.run_cli_json("rename-item", "--tree", self.tree, "--from", "oop.method." + name,
                                                "--to", "oop.method_access." + name, "--section", "oop.method_access")
            self.assertEqual((code, res["findings"]), (0, []), res)
        items = items_of(self.tree)
        self.assertEqual([(i, it["page"]) for i, it in items.items() if it["section"] == "oop.method_access"],
                         [("oop.method_access.public", "oo"), ("oop.method_access.private", "oo")])
        sup = helpers.load(os.path.join(self.tree, "support", "demo-rename", "oop.json"))["statements"]
        self.assertIn("oop.method_access.public", sup)
        # without --section the item joins the existing section its new id starts with
        code, res, _ = helpers.run_cli_json("rename-item", "--tree", self.tree, "--from", "oop.method.internal",
                                            "--to", "oop.method_access.internal")
        self.assertEqual(code, 0, res)
        self.assertEqual(items_of(self.tree)["oop.method_access.internal"]["section"], "oop.method_access")
        # a new id that fits no section is refused (item-id-section-prefix in the result)
        before = tree_bytes(self.tree)
        code, res, _ = helpers.run_cli_json("rename-item", "--tree", self.tree, "--from", "oop.method.result",
                                            "--to", "oop.nowhere.result")
        self.assertEqual((code, sorted(f["code"] for f in res["findings"])),
                         (1, ["edit-result-invalid", "item-id-section-prefix"]))
        self.assertEqual(tree_bytes(self.tree), before)


# ---------------------------------------------------------------------------
class HistoryTest(unittest.TestCase):
    """The rename history in validation and the edit commands."""

    def setUp(self):
        self.tree = helpers.materialize("valid")

    def tearDown(self):
        helpers.cleanup(self.tree)

    def test_chain_resolves_to_the_final_id(self):
        self.assertEqual(edit.rename_item(self.tree, "alpha.lit.one", "alpha.lit.first"), [])
        self.assertEqual(edit.rename_item(self.tree, "alpha.lit.first", "alpha.lit.uno"), [])
        h = history.load(self.tree)
        self.assertEqual(h.resolve("item", "alpha.lit.one"), (["alpha.lit.uno"], False))
        self.assertEqual(h.one_to_one()["alpha.lit.one"], "alpha.lit.uno")
        helpers.json_set(os.path.join(self.tree, "support", "demo-beta", "alpha.json"), "/statements/alpha.lit.one",
                         {"status": "yes", "src": [{"ref": "s1"}]})
        findings = load_tree(self.tree)[1]
        self.assertEqual([(f.code, f.pointer, f.hint) for f in findings],
                         [("ref-renamed-item", "/statements/alpha.lit.one", "alpha.lit.uno")])

    def test_cycle_and_reuse_are_rejected_at_command_time(self):
        self.assertEqual(edit.rename_item(self.tree, "alpha.lit.one", "alpha.lit.first"), [])
        before = tree_bytes(self.tree)
        with self.assertRaises(edit.EditError) as cm:
            edit.rename_item(self.tree, "alpha.lit.first", "alpha.lit.one")         # back: a cycle
        self.assertEqual(codes(cm.exception.findings), ["edit-target-historical"])
        with self.assertRaises(edit.EditError) as cm:
            edit.rename_item(self.tree, "alpha.lit.two", "alpha.lit.one")           # another item takes it
        self.assertEqual(codes(cm.exception.findings), ["edit-target-historical"])
        with self.assertRaises(edit.EditError) as cm:
            edit.split_item(self.tree, "alpha.lit.two", ["alpha.lit.one", "alpha.lit.dos"])
        self.assertEqual(codes(cm.exception.findings), ["edit-target-historical"])
        self.assertEqual(tree_bytes(self.tree), before)

    def test_hand_edited_cycle_and_reuse_are_validation_findings(self):
        p = os.path.join(self.tree, "spec", "renames.json")
        rec = lambda a, b: history.record("rename-item", "item", a, [b], "2026-11-19")     # noqa: E731
        helpers.save(p, {"renames": [rec("alpha.x.a", "alpha.x.b"), rec("alpha.x.b", "alpha.x.a")]})
        self.assertEqual(codes(load_tree(self.tree)[1]), ["rename-history-cycle", "rename-history-cycle"])
        helpers.save(p, {"renames": [rec("alpha.lit.one", "alpha.lit.first")]})
        findings = load_tree(self.tree)[1]
        self.assertEqual([(f.code, f.file, f.pointer) for f in findings],
                         [("rename-history-conflict", "items/alpha.json", "/items/0/id")])

    def test_split_finding_names_every_current_id(self):
        self.assertEqual(edit.split_item(self.tree, "beta.obj.make", ["beta.obj.make_class", "beta.obj.make_block"]), [])
        hist = helpers.load(os.path.join(self.tree, "spec", "renames.json"))["renames"]
        self.assertEqual([(r["command"], r["from"], r["to"]) for r in hist],
                         [("split-item", "beta.obj.make", ["beta.obj.make_class", "beta.obj.make_block"])])
        helpers.json_set(os.path.join(self.tree, "support", "demo-alpha", "beta.json"), "/statements/beta.obj.make",
                         {"status": "yes", "src": [{"ref": "s1"}]})
        f = load_tree(self.tree)[1]
        self.assertEqual([(x.code, x.hint) for x in f],
                         [("ref-split-item", "beta.obj.make_class,beta.obj.make_block")])
        self.assertEqual(f[0].as_dict()["hint"], "beta.obj.make_class,beta.obj.make_block")

    def test_renamed_section_key_in_an_item_names_the_current_key(self):
        self.assertEqual(edit.rename_section(self.tree, "alpha.func", "alpha.function"), [])
        items = os.path.join(self.tree, "items", "alpha.json")
        doc = helpers.load(items)
        doc["items"].append({"id": "alpha.func.extra", "kind": "behavior", "basis": "implementer_specific",
                             "title": "追加", "title_en": "Extra", "page": "index", "section": "alpha.func",
                             "group": None, "rows": []})
        helpers.save(items, doc)
        self.assertEqual([(f.code, f.pointer, f.hint) for f in load_tree(self.tree)[1]],
                         [("ref-renamed-section", "/items/6/section", "alpha.function")])


class HistoryJudgeTest(unittest.TestCase):
    """The rename history in the judge's comment, the Issue intake and the path class of the history file."""

    def setUp(self):
        self.s = Scenario()
        self.assertEqual(edit.rename_item(self.s.checkout, "alpha.lit.one", "alpha.lit.first"), [])
        self.assertEqual(edit.split_item(self.s.checkout, "beta.obj.make",
                                         ["beta.obj.make_class", "beta.obj.make_block"]), [])
        self.assertEqual(edit.rename_section(self.s.checkout, "alpha.func", "alpha.function"), [])
        self.s.fake.set_main(read_dir(self.s.checkout))

    def tearDown(self):
        self.s.close()

    def test_pull_request_with_an_old_id_is_rejected_with_the_new_id(self):
        rel = "support/demo-beta/alpha.json"

        def f(doc):
            doc["statements"]["alpha.lit.one"] = doc["statements"].pop("alpha.lit.first")
        self.s.pr(7, {rel: self.s.edited(rel, f)})
        d = self.s.judge(7)
        self.assertEqual((d.outcome, d.row, d.codes()), ("reject", 2, ["ref-renamed-item"]), d)
        text = self.s.comment(7)
        self.assertIn("`ref-renamed-item` at `support/demo-beta/alpha.json/statements/alpha.lit.one`", text)
        self.assertIn("Current id: `alpha.lit.first`", text)

    def _issue(self, number, item):
        defs = forms.definitions(forms.product_ids(self.s.checkout))
        form = [x for x in defs if x["name"] == "support"][0]
        body = forms.render_body(form, {"product": "demo-beta", "item": item, "status": "yes",
                                        "source_type": "tested", "version_tested": "2.0",
                                        "method": "Compiled a test program.", "consent": [forms.CONSENT_OPTION]})
        issue = self.s.fake.add_issue(number, author="example-u%d" % number, body=body, labels=("submission",))
        return automation.issue_to_pr(self.s.ctx(), {"action": "opened", "issue": issue})

    def test_issue_with_an_old_id_is_rewritten(self):
        self._issue(21, "alpha.lit.one")
        pulls = [p for p in self.s.fake.pulls.values() if p["head"]["ref"].endswith("-21")]
        self.assertEqual(len(pulls), 1)
        blobs = [c for c in self.s.fake.mutating() if c[1].endswith("/git/blobs")]
        sent = json.loads(base64.b64decode(blobs[-1][2]["content"]).decode("utf-8"))
        self.assertIn("alpha.lit.first", sent["statements"])
        self.assertNotIn("alpha.lit.one", sent["statements"])
        self.assertIn("The item id `alpha.lit.one` was renamed; the pull request uses `alpha.lit.first`.",
                      self.s.comment(21))

    def test_issue_with_a_split_id_is_held_with_the_reason(self):
        d = self._issue(22, "beta.obj.make")
        self.assertEqual((d.outcome, d.kind, d.codes()), ("hold", "owner-review", ["form-item-split"]))
        self.assertFalse([p for p in self.s.fake.pulls.values() if p["head"]["ref"].endswith("-22")])
        self.assertEqual(self.s.labels(22), ["hold-owner-review", "submission"])
        text = self.s.comment(22)
        self.assertIn("`form-item-split` at `item`", text)
        self.assertIn("Current ids: `beta.obj.make_class`, `beta.obj.make_block`", text)

    def test_item_form_with_an_old_section_key_is_rewritten(self):
        values, rewritten, held = history.resolve_form_values(
            self.s.checkout, "item", {"item": "alpha.func.new_one", "section": "alpha.func", "page": "index"})
        self.assertEqual((values["section"], values["item"], held), ("alpha.function", "alpha.function.new_one", []))
        self.assertEqual(rewritten, [("section", "alpha.func", "alpha.function"),
                                     ("item", "alpha.func.new_one", "alpha.function.new_one")])

    def test_history_file_is_owner_reviewed(self):
        am = self.s.policy["automerge"]
        for rel in ("spec/renames.json", "spec/pages.json", "spec/headings-without-items.json"):
            self.assertEqual(J.classify(rel, am), "spec", rel)
            self.assertEqual(am["classes"]["spec"], "owner-review")
        rel = "spec/renames.json"
        doc = self.s.base_json(rel)
        doc["renames"].append(history.record("rename-item", "item", "alpha.lit.zzz", ["alpha.lit.two"], "2026-11-19"))
        self.s.pr(31, {rel: (json.dumps(doc, indent=2) + "\n").encode("utf-8")})
        d = self.s.judge(31)
        self.assertEqual((d.outcome, d.kind, d.row, d.codes()), ("hold", "owner-review", 4, ["path-owner-review"]), d)


# ---------------------------------------------------------------------------
PAGE = '<html><body data-compat-page="%s">\n<h2>Intro</h2>\n<p>x</p>\n%s</body></html>\n'


class StrictDriftTest(unittest.TestCase):
    """site-keys --strict with fixture sites (valid fixture: alpha.lit and alpha.func on index, beta.obj on oo)."""

    def setUp(self):
        self.tree = helpers.materialize("valid")
        self.tmp = os.path.dirname(self.tree)
        helpers.save(os.path.join(self.tree, "spec", "pages.json"), {"pages": [
            {"id": "index", "file": "iec_61131-3/index.html"}, {"id": "oo", "file": "iec_61131-3/oo.html"}]})
        self.site = os.path.join(self.tmp, "site")
        self.pages = {"index": ["alpha.lit", "alpha.func"], "oo": ["beta.obj"]}
        self._write_site()
        out = os.path.join(self.tmp, "build")
        code, res, _ = helpers.run_cli_json("build", "--tree", self.tree, "--reviewed-tree", self.tree, "--out", out,
                                            "--generated-at", "2026-11-19T00:00:00Z")
        self.assertEqual(code, 0, res)
        self.snap = os.path.join(self.site, "iec_61131-3", "compat", "snapshot", "v1")
        for page in ("index", "oo"):
            code, res, _ = helpers.run_cli_json("export-snapshot", "--dist", out, "--page", page, "--out", self.snap)
            self.assertEqual(code, 0, res)
        code, res, _ = helpers.run_cli_json("export-snapshot", "--dist", out, "--renames", "--out", self.snap)
        self.assertEqual(code, 0, res)

    def tearDown(self):
        helpers.cleanup(self.tree)

    def _write_site(self):
        d = os.path.join(self.site, "iec_61131-3")
        os.makedirs(d, exist_ok=True)
        for page, keys in self.pages.items():
            heads = "".join('<h3 data-compat="%s">%s</h3>\n<p>text</p>\n' % (k, k) for k in keys)
            with open(os.path.join(d, page + ".html"), "w", encoding="utf-8", newline="\n") as f:
                f.write(PAGE % (page, heads))

    def _strict(self):
        out = io.StringIO()
        code = site_keys.compare_command(self.site, self.tree, out, strict=True)
        lines = out.getvalue().splitlines()
        return code, [ln.split("\t")[0] for ln in lines[:-1]], lines

    def test_clean_fixture_exits_0(self):
        code, found, lines = self._strict()
        self.assertEqual((code, found, lines[-1]), (0, [], "strict: 0 finding(s)"))
        c, out, _ = helpers.run_cli("site-keys", self.site, "--tree", self.tree, "--strict")
        self.assertEqual((c, out.strip()), (0, "strict: 0 finding(s)"))

    def _expect(self, code_name):
        code, found, lines = self._strict()
        self.assertEqual(code, 1, lines)
        self.assertIn(code_name, found, lines)
        for ln in lines[:-1]:
            self.assertIn("\tfix: ", ln)
        return lines

    def test_key_without_section_and_the_allow_list(self):
        self.pages["index"].append("alpha.extra")
        self._write_site()
        self._expect("drift-key-without-section")
        helpers.save(os.path.join(self.tree, "spec", "headings-without-items.json"), {"headings": [
            {"page": "index", "key": "alpha.extra", "reason": "Heading without a table."}]})
        self.assertEqual(self._strict()[:2], (0, []))
        self.pages["index"].remove("alpha.extra")
        self._write_site()
        self._expect("drift-allow-stale")

    def test_section_without_heading(self):
        self.pages["index"].remove("alpha.func")
        self._write_site()
        self._expect("drift-section-without-heading")

    def test_page_mismatch_names_move_section(self):
        self.pages["index"].remove("alpha.func")
        self.pages["oo"].append("alpha.func")
        self._write_site()
        lines = self._expect("drift-page-mismatch")
        self.assertTrue(any("move-section --tree %s --key alpha.func --to oo" % self.tree in ln for ln in lines),
                        lines)

    def test_key_on_two_pages_and_twice_on_one_page(self):
        self.pages["oo"].append("alpha.lit")
        self._write_site()
        self._expect("drift-key-duplicate")
        self.pages["oo"].remove("alpha.lit")
        self.pages["index"].append("alpha.lit")
        self._write_site()
        self._expect("drift-key-duplicate")

    def test_page_without_file_and_file_without_page(self):
        os.remove(os.path.join(self.site, "iec_61131-3", "oo.html"))
        self._expect("drift-page-without-file")
        self._write_site()
        with open(os.path.join(self.site, "iec_61131-3", "extra.html"), "w", encoding="utf-8", newline="\n") as f:
            f.write(PAGE % ("extra", ""))
        self._expect("drift-file-without-page")

    def test_snapshot_differs_missing_and_extra(self):
        helpers.json_set(os.path.join(self.tree, "items", "beta.json"), "/items/0/title_en", "Changed title")
        lines = self._expect("drift-snapshot-differs")
        self.assertTrue(any(ln.startswith("drift-snapshot-differs\too: ") for ln in lines), lines)
        self.assertFalse(any(ln.startswith("drift-snapshot-differs\tindex") for ln in lines), lines)
        os.remove(os.path.join(self.snap, "index", "alpha.lit.js"))
        self._expect("drift-snapshot-missing")
        with open(os.path.join(self.snap, "demo-hosts.js"), "w", encoding="utf-8") as f:
            f.write("x\n")
        self._expect("drift-snapshot-extra")
        shutil.rmtree(self.snap)
        self._expect("drift-snapshot-missing")

    def test_default_mode_is_unchanged(self):
        self.pages["index"].append("alpha.extra")
        self._write_site()
        out = io.StringIO()
        code = site_keys.compare_command(self.site, self.tree, out)
        rep = json.loads(out.getvalue())
        self.assertEqual((code, rep["page_keys_without_items"], rep["item_sections_not_on_page"]),
                         (0, [["index", "alpha.extra"]], []))


if __name__ == "__main__":
    unittest.main()
