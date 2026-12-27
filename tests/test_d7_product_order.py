"""The order of the products in the published files (policy/display.json; docs/dist-v1.md, docs/operations.md
chapter 11).

- layout.product_order: the ids of first, then the products named in neither list sorted by id, then the ids of
  last; without the file the order is by id;
- validation of policy/display.json: schema findings, product-order-duplicate, and the two notes
  (product-order-unknown-id, product-order-unplaced) that never fail validation;
- every products array of every published file kind follows the order (kinds taken from the build itself);
- without the file the output is the output ordered by id;
- the repository's own file: present, last empty;
- a pull request that changes policy/display.json waits for the owner; a contributor's new or deleted product is
  not stopped by the file;
- site-keys --strict reports a bundled snapshot exported before the order changed.
"""

import io
import json
import os
import shutil
import unittest

from tests import helpers
from tests.fakegh import read_dir
from tests.p2util import Scenario, jbytes
from tools import site_keys
from tools.compat import build as build_mod
from tools.compat import errors, layout
from tools.compat.collect import load_base_policy
from tools.compat.validate import display_notes, load_tree

DISPLAY = "policy/display.json"


def display_doc(first, last, basis="Order chosen for the test."):
    return {"product_order": {"first": list(first), "last": list(last), "basis": basis}}


def gamma(pid="demo-gamma"):
    return {"id": pid, "vendor": "Demo Vendor G", "name": "Demo " + pid[5:], "short_name": pid[5:],
            "aliases": [], "st_name": None, "based_on": None, "url": None,
            "variants": [{"id": "default", "name": "Default"}], "default_variant": "default",
            "versions": [{"id": "1.0", "date": "2025-01"}]}


def write_text(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


class ProductOrderFunctionTest(unittest.TestCase):
    IDS = ["d", "b", "a", "c", "e"]

    def test_first_middle_sorted_last(self):
        self.assertEqual(layout.product_order(self.IDS, display_doc(["e", "c"], ["b"])), ["e", "c", "a", "d", "b"])

    def test_last_is_written_order(self):
        self.assertEqual(layout.product_order(self.IDS, display_doc([], ["d", "a"])), ["b", "c", "e", "d", "a"])

    def test_empty_lists_and_absent_file_order_by_id(self):
        expect = ["a", "b", "c", "d", "e"]
        self.assertEqual(layout.product_order(self.IDS, display_doc([], [])), expect)
        self.assertEqual(layout.product_order(self.IDS, None), expect)
        self.assertEqual(layout.product_order(self.IDS), expect)
        self.assertEqual(layout.product_order([], display_doc(["a"], ["b"])), [])

    def test_every_product_once_unknown_ids_skipped(self):
        order = layout.product_order(self.IDS, display_doc(["x", "c", "c"], ["c", "y", "a"]))
        self.assertEqual(order, ["c", "b", "d", "e", "a"])
        self.assertEqual(sorted(order), sorted(self.IDS))

    def test_dict_of_products_gives_its_keys(self):
        self.assertEqual(layout.product_order({"b": 1, "a": 2}, display_doc(["b"], [])), ["b", "a"])


class ValidationTest(unittest.TestCase):
    """Findings of policy/display.json in a fixture tree (the valid corpus: demo-alpha, demo-beta)."""

    def setUp(self):
        self.tree = helpers.materialize("valid")
        self.path = os.path.join(self.tree, *DISPLAY.split("/"))

    def tearDown(self):
        helpers.cleanup(self.tree)

    def put(self, value):
        if isinstance(value, (bytes, str)):
            data = value.encode("utf-8") if isinstance(value, str) else value
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path, "wb") as f:
                f.write(data)
        else:
            helpers.save(self.path, value)

    def run_validate(self):
        code, res, err = helpers.run_cli_json("validate", self.tree)
        self.assertNotIn("Traceback", err)
        return code, [(f["code"], f["pointer"]) for f in res["findings"]], err

    def expect(self, value, findings):
        self.put(value)
        code, found, _ = self.run_validate()
        self.assertEqual(found, findings, value if not isinstance(value, (str, bytes)) else "raw")
        self.assertEqual(code, 1 if findings else 0)

    def test_absent_file_is_valid(self):
        self.assertFalse(os.path.exists(self.path))
        code, found, err = self.run_validate()
        self.assertEqual((code, found), (0, []))
        self.assertNotIn("note:", err)

    def test_valid_file(self):
        self.expect(display_doc(["demo-beta"], ["demo-alpha"]), [])

    def test_wrong_types(self):
        self.expect([], [("schema-type", "")])
        self.expect({"product_order": []}, [("schema-type", "/product_order")])
        self.expect({"product_order": {"first": "demo-beta", "last": [], "basis": "x"}},
                    [("schema-type", "/product_order/first")])
        self.expect({"product_order": {"first": [1], "last": [None], "basis": 5}},
                    [("schema-type", "/product_order/basis"), ("schema-type", "/product_order/first/0"),
                     ("schema-type", "/product_order/last/0")])

    def test_empty_object_and_missing_members(self):
        # the pointer names the missing member (the validator's convention)
        self.expect({}, [("schema-required", "/product_order")])
        self.expect({"product_order": {}}, [("schema-required", "/product_order/basis"),
                                            ("schema-required", "/product_order/first"),
                                            ("schema-required", "/product_order/last")])

    def test_unknown_keys(self):
        # the pointer names the object that has the unknown member (the validator's convention)
        self.expect(dict(display_doc([], []), order=[]), [("schema-additional-property", "")])
        doc = display_doc([], [])
        doc["product_order"]["middle"] = []
        self.expect(doc, [("schema-additional-property", "/product_order")])

    def test_ids_with_path_characters(self):
        for bad in ("../demo-alpha", "demo/alpha", "demo-alpha.json", "Demo-Alpha", "demo-alpha\\x", ""):
            self.expect(display_doc([bad], []), [("schema-pattern", "/product_order/first/0")])

    def test_basis_limits(self):
        self.expect(display_doc([], [], "x" * 301), [("display-too-long", "/product_order/basis")])
        self.expect(display_doc([], [], "x" * 300), [])
        self.expect(display_doc([], [], "see www.example.com"), [("display-url-like", "/product_order/basis")])
        self.expect(display_doc([], [], ""), [("display-empty", "/product_order/basis")])

    def test_one_megabyte_string(self):
        self.expect(display_doc([], [], "x" * 1048000), [("display-too-long", "/product_order/basis")])
        self.expect(display_doc([], [], "x" * 1048576), [("json-too-large", "")])

    def test_malformed_json(self):
        self.expect('{"product_order": ', [("json-syntax", "")])
        self.expect('{"product_order": {"first": [], "first": [], "last": [], "basis": "x"}}',
                    [("json-duplicate-key", "")])
        self.expect(b"\xef\xbb\xbf{}", [("json-bom", "")])

    def test_top_level_null_and_other_scalars(self):
        """null was once left out silently (the reader returned None for it as for a failed read)."""
        for text in ("null", "null\n", "0", "false", '""'):
            self.expect(text, [("schema-type", "")])

    def test_empty_and_whitespace_only_file(self):
        for text in ("", "   \n\t\n"):
            self.expect(text, [("json-syntax", "")])

    def test_build_refuses_null_and_array_like(self):
        """build fails the same way for null as for []: build-validation-failed, nothing written."""
        out = os.path.join(os.path.dirname(self.tree), "out")
        for text in ("null", "[]"):
            self.put(text)
            code, res, err = helpers.run_cli_json("build", "--tree", self.tree, "--reviewed-tree", self.tree,
                                                  "--out", out)
            self.assertNotIn("Traceback", err)
            self.assertEqual(code, 1, text)
            self.assertEqual([(f["code"], f["file"], f["pointer"]) for f in res["findings"]],
                             [("build-validation-failed", "", ""), ("schema-type", DISPLAY, "")], text)
            self.assertFalse(os.path.exists(out), text)

    def test_not_a_regular_file(self):
        os.makedirs(self.path)
        code, found, _ = self.run_validate()
        self.assertEqual((code, found), (1, [("tree-not-regular-file", "")]))

    def test_duplicate_ids(self):
        self.expect(display_doc(["demo-beta", "demo-beta"], []),
                    [("product-order-duplicate", "/product_order/first/1")])
        self.expect(display_doc([], ["demo-alpha", "demo-alpha"]),
                    [("product-order-duplicate", "/product_order/last/1")])
        self.expect(display_doc(["demo-alpha"], ["demo-alpha"]),
                    [("product-order-duplicate", "/product_order/last/0")])

    def test_duplicate_finding_names_the_id(self):
        self.put(display_doc(["demo-beta"], ["demo-beta"]))
        _code, res, _ = helpers.run_cli_json("validate", self.tree)
        self.assertEqual(res["findings"], [{"code": "product-order-duplicate", "file": DISPLAY,
                                            "pointer": "/product_order/last/0", "hint": "demo-beta"}])

    def test_notes_do_not_fail_validation(self):
        self.put(display_doc(["demo-nosuch"], ["demo-alpha"]))
        code, found, err = self.run_validate()
        self.assertEqual((code, found), (0, []))
        lines = [ln for ln in helpers.stderr_without_unicode_warning(err).splitlines()]
        self.assertEqual(lines, [
            "note: product-order-unplaced\tpolicy/display.json\t/product_order\tdemo-beta: "
            + errors.REASONS["product-order-unplaced"],
            "note: product-order-unknown-id\tpolicy/display.json\t/product_order/first/0\tdemo-nosuch: "
            + errors.REASONS["product-order-unknown-id"]])
        # text format: the same notes, nothing on standard output, exit 0
        code, out, err2 = helpers.run_cli("validate", self.tree)
        self.assertEqual((code, out), (0, ""))
        self.assertEqual(helpers.stderr_without_unicode_warning(err2), helpers.stderr_without_unicode_warning(err))

    def test_build_prints_the_notes_and_writes(self):
        self.put(display_doc([], []))
        out = os.path.join(os.path.dirname(self.tree), "out")
        code, res, err = helpers.run_cli_json("build", "--tree", self.tree, "--reviewed-tree", self.tree,
                                              "--out", out)
        self.assertEqual(code, 0, res)
        self.assertEqual(sorted(ln.split("\t")[3].split(":")[0] for ln in err.splitlines() if ln.startswith("note: ")),
                         ["demo-alpha", "demo-beta"])

    def test_findings_stop_before_notes(self):
        """A tree whose display file has a finding does not load; validate prints no note then."""
        self.put(display_doc(["demo-nosuch", "demo-nosuch"], []))
        code, found, err = self.run_validate()
        self.assertEqual((code, found), (1, [("product-order-duplicate", "/product_order/first/1")]))
        self.assertNotIn("note:", err)

    def test_messages_tell_what_to_change(self):
        for code, words in (("product-order-duplicate", "keep it once"),
                            ("product-order-unknown-id", "correct the spelling or remove the id"),
                            ("product-order-unplaced", "add its id to first or last")):
            self.assertIn(words, errors.REASONS[code])
            self.assertIn("policy/display.json", errors.REASONS[code])

    def test_unplaced_product_is_shown_in_the_middle(self):
        helpers.save(os.path.join(self.tree, "products", "demo-gamma.json"), gamma())
        self.put(display_doc(["demo-beta"], ["demo-alpha"]))
        tree, findings = load_tree(self.tree)
        self.assertEqual(findings, [])
        self.assertEqual(tree.display_order, ["demo-beta", "demo-gamma", "demo-alpha"])
        self.assertEqual([(f.code, f.hint) for f in display_notes(tree)], [("product-order-unplaced", "demo-gamma")])


class PublishedOrderTest(unittest.TestCase):
    """Every products array of every published file follows the display order."""

    ORDER = ["demo-gamma", "demo-beta", "demo-alpha"]

    @classmethod
    def setUpClass(cls):
        cls.tree = helpers.materialize("valid")
        helpers.save(os.path.join(cls.tree, "products", "demo-gamma.json"), gamma())
        cls.tmp = os.path.dirname(cls.tree)

    @classmethod
    def tearDownClass(cls):
        helpers.cleanup(cls.tree)

    def setUp(self):
        p = os.path.join(self.tree, *DISPLAY.split("/"))
        if os.path.exists(p):
            os.remove(p)

    def build(self, name):
        out = os.path.join(self.tmp, name)
        code, res, _ = helpers.run_cli_json("build", "--tree", self.tree, "--reviewed-tree", self.tree, "--out", out,
                                            "--generated-at", "2026-11-21T00:00:00Z")
        self.assertEqual(code, 0, res)
        return out

    def outputs(self):
        tree, findings = load_tree(self.tree)
        self.assertEqual(findings, [])
        review = build_mod.Review(tree, self.tree)
        return build_mod.render(tree, review, build_mod.derive.effective_states(tree, review))

    def arrays(self, out):
        """{path: [product ids]} of every published file (bytes on disk) that has a products array."""
        found = {}
        for base, _d, files in os.walk(os.path.join(out, "v1")):
            for name in files:
                p = os.path.join(base, name)
                with open(p, encoding="utf-8") as f:
                    doc = json.load(f)
                if isinstance(doc, dict) and "products" in doc:
                    found[os.path.relpath(p, out).replace(os.sep, "/")] = [x["id"] for x in doc["products"]]
        return found

    def test_every_kind_follows_the_order(self):
        helpers.save(os.path.join(self.tree, *DISPLAY.split("/")),
                     display_doc(["demo-gamma"], ["demo-alpha"], "UNPUBLISHED-BASIS-MARK"))
        outputs = self.outputs()
        kinds = {build_mod._kind(p) for p, v in outputs.items() if isinstance(v, dict) and "products" in v}
        # the kinds come from the build; this only guards against an empty enumeration
        self.assertTrue({"page", "section", "overview"} <= kinds, kinds)
        out = self.build("ordered")
        arrays = self.arrays(out)
        self.assertEqual({build_mod._kind(p) for p in arrays}, kinds)
        self.assertEqual(set(arrays), {p for p, v in outputs.items() if isinstance(v, dict) and "products" in v})
        for path, ids in arrays.items():
            self.assertEqual(ids, self.ORDER, path)
        # maps keyed by product id keep the order by id
        for path, value in outputs.items():
            for key in ("support", "sources", "summary"):
                if build_mod._kind(path) == "section":
                    self.assertEqual(list(value[key]), sorted(value[key]), (path, key))
        for row in outputs["v1/overview.json"]["rows"]:
            self.assertEqual(list(row["status"]), sorted(row["status"]))
        # the basis is not published
        for base, _d, files in os.walk(out):
            for name in files:
                with open(os.path.join(base, name), "rb") as f:
                    self.assertNotIn(b"UNPUBLISHED-BASIS-MARK", f.read(), name)
        # the snapshot scripts carry the same order
        snap = os.path.join(self.tmp, "snap-ordered")
        pages = sorted({p.split("/")[2][:-5] for p in arrays if p.startswith("v1/pages/")})
        for args in [["--page", page] for page in pages] + [["--overview"]]:
            code, res, _ = helpers.run_cli_json("export-snapshot", "--dist", out, *args, "--out", snap)
            self.assertEqual(code, 0, res)
        seen = 0
        for base, _d, files in os.walk(snap):
            for name in files:
                with open(os.path.join(base, name), encoding="utf-8") as f:
                    text = f.read()
                value = json.loads(text[text.index("= ") + 2:-2])
                ids = None
                if "products" in value:
                    ids = [x["id"] for x in value["products"]]
                elif "section_data" in value:
                    ids = [x["id"] for x in value["section_data"]["products"]]
                if ids is not None:
                    seen += 1
                    self.assertEqual(ids, self.ORDER, name)
        self.assertGreater(seen, 2)

    def test_without_file_the_order_is_by_id_and_equals_empty_lists(self):
        plain = self.build("plain")
        for path, ids in self.arrays(plain).items():
            self.assertEqual(ids, sorted(ids), path)
        helpers.save(os.path.join(self.tree, *DISPLAY.split("/")), display_doc([], []))
        empty = self.build("empty-lists")
        self.assertEqual(helpers.snapshot_dir(os.path.join(plain, "v1")).keys(),
                         helpers.snapshot_dir(os.path.join(empty, "v1")).keys())
        a, b = helpers.snapshot_dir(os.path.join(plain, "v1")), helpers.snapshot_dir(os.path.join(empty, "v1"))
        self.assertEqual({k: v[2] for k, v in a.items()}, {k: v[2] for k, v in b.items()})


class RepositoryDisplayPolicyTest(unittest.TestCase):
    """The repository's own policy/display.json. A product in neither list is not a failure here (a contributor's
    pull request may add one); validate and build print the note product-order-unplaced for the owner instead."""

    def test_repository_has_the_file(self):
        p = os.path.join(helpers.REPO, *DISPLAY.split("/"))
        self.assertTrue(os.path.isfile(p), "policy/display.json is missing: the published files would list the "
                        "products sorted by id. Restore the file (docs/operations.md chapter 11).")

    def test_last_is_empty(self):
        # S119: every product, the owner's too, stands in first at the place of its name
        p = os.path.join(helpers.REPO, *DISPLAY.split("/"))
        if not os.path.isfile(p):
            self.fail("policy/display.json is missing: the published files would list the products sorted by id. "
                      "Restore the file (docs/operations.md chapter 11).")
        self.assertEqual(helpers.load(p)["product_order"]["last"], [],
                         "policy/display.json: write the id in product_order.first at the place of its short_name "
                         "(docs/operations.md chapter 11)")

    def test_first_is_in_the_alphabetical_order_of_short_name(self):
        # D39 (owner decision of 2026-12-03): products are ordered by name, not by any expected support; only the
        # ids of first that are products are checked (a contributor's pull request may add or delete products)
        tree, findings = load_tree(helpers.REPO)
        first = [pid for pid in helpers.load(os.path.join(helpers.REPO, *DISPLAY.split("/")))["product_order"]["first"]
                 if pid in tree.products]
        names = [tree.products[pid]["short_name"].casefold() for pid in first]
        self.assertEqual(names, sorted(names),
                         "policy/display.json: write the ids of product_order.first in the alphabetical order of "
                         "short_name (docs/operations.md chapter 11)")

    def test_repository_tree_orders_every_product_once(self):
        tree, findings = load_tree(helpers.REPO)
        self.assertEqual(findings, [])
        self.assertEqual(sorted(tree.display_order), sorted(tree.products))

    def test_new_product_in_a_copy_gets_a_note_not_a_finding(self):
        tmp = helpers.new_tmp()
        tree = os.path.join(tmp, "tree")
        try:
            for d in ("spec", "products", "policy", "schema"):
                shutil.copytree(os.path.join(helpers.REPO, d), os.path.join(tree, d))
            exc = os.path.join(tree, "spec", "mapping-exceptions.json")
            if os.path.exists(exc):
                os.remove(exc)
            doc = gamma("newvendor-tool")
            helpers.save(os.path.join(tree, "products", "newvendor-tool.json"), doc)
            code, res, err = helpers.run_cli_json("validate", tree)
            self.assertEqual((code, res["findings"]), (0, []))
            notes = [ln for ln in err.splitlines() if ln.startswith("note: ")]
            self.assertEqual(len(notes), 1, err)
            self.assertIn("product-order-unplaced\tpolicy/display.json\t/product_order\tnewvendor-tool", notes[0])
            t, _ = load_tree(tree)
            self.assertEqual(t.display_order[-1], "newvendor-tool")     # last is empty: after first
            self.assertIn("newvendor-tool", t.display_order)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_display_policy_is_a_protected_path(self):
        am = helpers.load(os.path.join(helpers.REPO, "policy", "automerge.json"))
        from tools.compat import judge
        self.assertEqual(judge.classify(DISPLAY, am), "protected")
        self.assertEqual(am["classes"]["protected"], "owner-review")


class JudgeTest(unittest.TestCase):
    """Pull requests and policy/display.json (rules 4 and 11 of CONTRIBUTING.md)."""

    def scenario(self, doc):
        s = Scenario()
        helpers.save(os.path.join(s.checkout, *DISPLAY.split("/")), doc)
        s.fake.set_main(read_dir(s.checkout))
        s.policy = load_base_policy(s.checkout)
        self.assertIn("display", s.policy)
        return s

    def test_pr_changing_display_policy_waits_for_the_owner(self):
        s = self.scenario(display_doc(["demo-beta"], ["demo-alpha"]))
        try:
            s.pr(70, {DISPLAY: jbytes(display_doc(["demo-alpha"], ["demo-beta"]))})
            d = s.judge(70, merge=True)
            self.assertEqual((d.outcome, d.kind, d.row), ("hold", "owner-review", 4), d)
            self.assertEqual(d.reasons, [("path-owner-review", DISPLAY)])
            self.assertFalse([c for c in s.fake.mutating() if c[1].endswith("/merge")])
        finally:
            s.close()

    def test_pr_adding_display_policy_waits_for_the_owner(self):
        s = Scenario()
        try:
            s.pr(71, {DISPLAY: jbytes(display_doc(["demo-beta"], []))})
            d = s.judge(71)
            self.assertEqual((d.outcome, d.kind, d.row), ("hold", "owner-review", 4), d)
        finally:
            s.close()

    def test_new_product_not_in_the_lists_still_merges(self):
        s = self.scenario(display_doc(["demo-beta"], ["demo-alpha"]))
        try:
            s.pr(72, {"products/demo-gamma.json": jbytes(gamma())})
            d = s.judge(72, merge=True)
            self.assertEqual((d.outcome, d.new_product), ("merge", True), d)
        finally:
            s.close()

    def test_deleted_product_named_in_the_lists_still_merges(self):
        s = self.scenario(display_doc(["demo-beta"], ["demo-alpha"]))
        try:
            changes = {"products/demo-beta.json": None}
            sdir = os.path.join(s.checkout, "support", "demo-beta")
            for name in os.listdir(sdir):
                changes["support/demo-beta/" + name] = None
            s.pr(73, changes, statuses={p: "removed" for p in changes})
            d = s.judge(73, merge=True)
            self.assertEqual(d.outcome, "merge", d)
            self.assertIn("file-deleted", d.large)
        finally:
            s.close()


class SiteKeysTest(unittest.TestCase):
    """site-keys --strict reports a bundled snapshot exported before the order changed."""

    def test_stale_order_in_the_snapshot_is_reported(self):
        tree = helpers.materialize("valid")
        tmp = os.path.dirname(tree)
        try:
            t, findings = load_tree(tree)
            self.assertEqual(findings, [])
            pages = sorted({it["page"] for it in t.items.values()})
            helpers.save(os.path.join(tree, "spec", "pages.json"),
                         {"pages": [{"id": p, "file": "iec_61131-3/%s.html" % p} for p in pages]})
            t, _ = load_tree(tree)
            site = os.path.join(tmp, "site")
            for p in pages:
                body = "".join('<h3 data-compat="%s">%s</h3>\n<p>text</p>\n' % (k, k)
                               for k in sorted({it["section"] for it in t.items.values() if it["page"] == p}))
                write_text(os.path.join(site, "iec_61131-3", p + ".html"),
                           '<html><body data-compat-page="%s">\n<h2>Intro</h2>\n<p>x</p>\n%s</body></html>\n'
                           % (p, body))
            snap = os.path.join(site, "iec_61131-3", "compat", "snapshot", "v1")

            def export():
                out = os.path.join(tmp, "build")
                shutil.rmtree(out, ignore_errors=True)
                code, res, _ = helpers.run_cli_json("build", "--tree", tree, "--reviewed-tree", tree, "--out", out)
                self.assertEqual(code, 0, res)
                for args in [["--page", p] for p in pages] + [["--overview"], ["--renames"]]:
                    code, res, _ = helpers.run_cli_json("export-snapshot", "--dist", out, *args, "--out", snap)
                    self.assertEqual(code, 0, res)

            def strict():
                buf = io.StringIO()
                code = site_keys.compare_command(site, tree, buf, strict=True)
                return code, buf.getvalue().splitlines()

            export()
            code, lines = strict()
            self.assertEqual((code, lines), (0, ["strict: 0 finding(s)"]))
            helpers.save(os.path.join(tree, *DISPLAY.split("/")), display_doc(["demo-beta"], ["demo-alpha"]))
            code, lines = strict()
            self.assertEqual(code, 1, lines)
            codes = [ln.split("\t")[0] for ln in lines[:-1]]
            self.assertEqual(sorted(set(codes)), ["drift-snapshot-differs"], lines)
            self.assertIn("overview.js", "\n".join(lines))
            export()
            code, lines = strict()
            self.assertEqual((code, lines), (0, ["strict: 0 finding(s)"]))
        finally:
            helpers.cleanup(tree)


if __name__ == "__main__":
    unittest.main()
