"""Largest-scale fixture (20 fictitious products, about 1,100 items, all statements filled).

The build succeeds; the output sizes for 7 and 20 products equal the measured sizes recorded in
policy/limits.json "basis" (section files per page as count, max, median, total); each page-side
limit is 4 x the largest 20-product file of its kind; the build fails when a file is above half of
its page-side limit. With 20 products the largest page summary is below 300 kB and the
largest section file below 1.5 MB.

The basis was measured before v1/renames.json (the rename history for old links) was added. That file
and its script renames.js are measured separately (RENAMES), and the manifest is compared without its
renames entry (the entry's own bytes are taken off; everything else of the manifest must still be equal).
Re-measuring the basis with them changes the manifest limit (4 x rule), a policy decision of the owner.

The basis was also measured before shown_count was added to the section listing of a page summary and to the
sections of a summary script. Its bytes ('"shown_count":<n>' and one comma per section) are taken off the
measured sizes of these files (SHOWN_COUNT) and kept in extra; the whole files are checked against half of
their limits separately.

The overview's edition value became "4" after the basis was measured (4 bytes shorter than the earlier value):
the recorded overview sizes (v1/overview.json, snapshot/overview.js) were lowered by those 4 bytes and their
limits by 16 (4 x rule); nothing else of the basis changed.

The basis was also measured while the row statements of support/<product>/_rows.json gave row states: the
fixture has them on the off-page rows, which no item refers to, so these rows had the state of the row
statement with basis row_statement in the overview, and the counts included them. The build no longer does
this. The overview sizes are compared as the overview was then (overview_with_row_statements: the same
overview with those row states and the counts made from them); the difference is kept in extra["row
statements"], and the whole files are checked against half of their limits separately. Re-measuring the basis
without them changes the overview limits (4 x rule), a policy decision of the owner.

The basis was also measured while the published files carried table numbers (D49c1 removed them): a row
reference of an item in a section file had "table" and "no" and no "ed4_element"; an overview row had "table"
and "no" and none of "order", "main_section" and "ed4_element"; the overview had "tables" and no "row_counts";
each variant had "tables" and no "by_ed4_element" (the fixture has no edition 3 data, so no edition 3 field was
written then). Every measured file is compared in that earlier form (published_then: the section files, the
page summaries with the sizes of those section files, the overview, the manifest with those sizes, and the
section scripts by the same number of bytes as their section files); the difference is kept in extra["table
numbers"], and the files as built are checked against half of their limits separately. Since D49c2 the
fixture's row master has no table numbers either: the earlier form takes them from the generator
(gen_large_fixture.row_numbers), which gives the same numbers as before.

The basis was also measured before the products of the overview carried url and url_linked (D70): overview_then
takes them off, and the overview as built is checked against half of its limit separately.

Since D51 each limit is 4 x the larger of two largest files with 20 made-up products: that of the fixture and
that of the repository's own items (policy/limits.json basis.real_items_20_products; RealItemsTest). The real
items put up to 108 items in one section, the fixture 9, so a section file of the real items is about ten times
larger; the real items decide manifest, page, section, snapshot_summary and snapshot_section, the fixture
overview and snapshot_overview."""

import json
import os
import re
import shutil
import types
import unittest

from tests import gen_large_fixture, helpers
from tests.gen_large_fixture import kind_of
from tools.compat import derive, layout
from tools.compat.build import BuildError, build
from tools.compat.jsonio import dumps_compact
from tools.compat.snapshot import export_overview, export_renames, export_snapshot, script_text

RENAMES = ("v1/renames.json", "snapshot/renames.js")
# the kinds whose limits come from the measurement on the real items (policy/limits.json basis.real_items): the
# real items give the larger file of these kinds with 20 products
REAL_ITEMS_KINDS = ("manifest", "page", "section", "snapshot_summary", "snapshot_section")
SHOWN_COUNT = re.compile(r',"shown_count":[0-9]+|"shown_count":[0-9]+,')


def shown_count_bytes(path):
    """Bytes of the shown_count fields of a page summary or a summary script, with one comma each."""
    with open(path, encoding="utf-8") as f:
        return sum(len(m) for m in SHOWN_COUNT.findall(f.read()))


def overview_with_row_statements(tree, ov):
    """The overview as the builds wrote it while row statements gave row states (module docstring): every row
    that no item refers to and that a product's _rows.json names gets {"state": <its status>, "basis":
    "row_statement"} for every variant of the product (the fixture's row statements have no variants, no
    version marks and only yes or no; every item is answered, and only rows without items have row
    statements), and the counts of each product and variant are made again from these row states."""
    ov = json.loads(dumps_compact(ov))
    compliance = helpers.load(os.path.join(tree, "policy", "compliance.json"))
    threshold = compliance["data_insufficient_below"]
    stated = {}
    for pid in os.listdir(os.path.join(tree, "support")):
        path = os.path.join(tree, "support", pid, "_rows.json")
        if os.path.isfile(path):
            stated[pid] = helpers.load(path)["rows"]
    for r in ov["rows"]:
        if r["items"]:
            continue
        for pid, per in r["status"].items():
            e = stated.get(pid, {}).get(r["id"])
            if e is not None:
                for v in per:
                    per[v] = {"state": e["status"], "basis": "row_statement"}
    denom = [r for r in ov["rows"] if r["in_denominator"]]
    groups = {"totals": [r["id"] for r in denom]}
    for r in denom:
        groups.setdefault(("categories", r["category"]), []).append(r["id"])
        groups.setdefault(("tables", str(r["table"])), []).append(r["id"])
    for p in ov["products"]:
        for v, figures in p["variants"].items():
            states = {r["id"]: types.SimpleNamespace(state=r["status"][p["id"]][v]["state"],
                                                     bound=r["status"][p["id"]][v].get("bound"))
                      for r in ov["rows"]}

            def counts(ids):
                return derive.add_rates(derive.count_rows(states, ids, len(ids)), threshold)
            figures["totals"] = counts(groups["totals"])
            for part in ("categories", "tables"):
                for key in figures.get(part, {}):
                    figures[part][key] = counts(groups.get((part, key), []))
    return ov


def _row_numbers(tree):
    """row id -> (table, no) that the fixture's rows had when the basis was measured (the row master no longer
    has them: tests/gen_large_fixture.py row_numbers); every row of the tree has one."""
    numbers = gen_large_fixture.row_numbers()
    ids = [r["id"] for r in helpers.load(os.path.join(tree, "spec", "rows.json"))["rows"]]
    assert sorted(ids) == sorted(numbers), "the fixture rows differ from their numbers"
    return numbers


def section_then(section, numbers):
    """A section file as builds wrote it with table numbers (module docstring)."""
    section = json.loads(dumps_compact(section))
    for it in section["items"]:
        refs = []
        for r in it["rows"]:
            table, no = numbers[r["row"]]
            o = {"row": r["row"], "table": table, "no": no, "row_state": r["row_state"]}
            if "aspect" in r:
                o["aspect"] = r["aspect"]
            refs.append(o)
        it["rows"] = refs
    return section


def overview_then(ov, numbers):
    """The overview as builds wrote it with table numbers, for a row master without edition 3 data (module
    docstring); the counts per table are filled by overview_with_row_statements."""
    ov = json.loads(dumps_compact(ov))
    out = {}
    for k, v in ov.items():
        if k == "row_counts":
            continue
        out[k] = v
        if k == "categories":
            tables = {}
            for r in ov["rows"]:
                if r["in_denominator"]:
                    t = numbers[r["id"]][0]
                    tables[t] = tables.get(t, 0) + 1
            out["tables"] = [{"table": t, "rows": tables[t]} for t in sorted(tables)]
    rows = []
    for r in ov["rows"]:
        table, no = numbers[r["id"]]
        o = {"id": r["id"], "table": table, "no": no}
        o.update((k, v) for k, v in r.items() if k not in ("id", "order", "main_section", "ed4_element"))
        rows.append(o)
    out["rows"] = rows
    tables = sorted({numbers[r["id"]][0] for r in ov["rows"] if r["in_denominator"]})
    for p in out["products"]:
        p.pop("url")                    # added after the basis was measured (module docstring, D70)
        p.pop("url_linked", None)
        for v, figures in p["variants"].items():
            p["variants"][v] = {"totals": figures["totals"], "categories": figures["categories"],
                                "tables": {str(t): None for t in tables}}
    return out


def published_then(tree, out, sizes):
    """{path: bytes} of the measured build files in the form the basis was measured with (module docstring),
    and {path: bytes then - bytes now} of the section files. The overview is left to the caller (it also needs
    the row states of row statements)."""
    numbers = _row_numbers(tree)
    then, delta = {}, {}
    for path in sizes:
        if path.startswith("v1/sections/"):
            now = helpers.load(os.path.join(out, *path.split("/")))
            then[path] = len(dumps_compact(section_then(now, numbers)).encode("utf-8"))
            delta[path] = then[path] - sizes[path]
    for path in sizes:
        if path.startswith("v1/pages/"):
            page = helpers.load(os.path.join(out, *path.split("/")))
            for rec in page["sections"].values():
                rec["bytes"] = then[rec["path"]]
            then[path] = len(dumps_compact(page).encode("utf-8"))
    return then, delta


def measured(work, n):
    """(tree, info, code, res, sizes in the form of the basis, sizes of RENAMES and the renames entry)."""
    tree = os.path.join(work, "tree")
    info = gen_large_fixture.generate(tree, n)
    out = os.path.join(work, "out")
    code, res, err = helpers.run_cli_json("build", "--tree", tree, "--reviewed-tree", tree, "--out", out,
                                          "--source-commit", "0" * 40, "--generated-at", "2026-11-18T00:00:00Z",
                                          "--data-updated-at", "2026-11-18T00:00:00Z")
    sizes = dict(res.get("written", {}))
    extra = {}
    if code == 0:
        for path in sorted(res["written"]):
            if path.startswith("v1/pages/"):
                for name, size in export_snapshot(out, path[9:-5], os.path.join(work, "snap")).items():
                    sizes["snapshot/" + name] = size
        for name, size in export_overview(out, os.path.join(work, "snap")).items():
            sizes["snapshot/" + name] = size
        for name, size in export_renames(out, os.path.join(work, "snap")).items():
            extra["snapshot/" + name] = size
        extra["v1/renames.json"] = sizes.pop("v1/renames.json")
        extra["built"] = dict(sizes)
        # the files with table numbers (module docstring)
        numbers = _row_numbers(tree)
        then_files, delta = published_then(tree, out, sizes)
        extra["table numbers"] = {}
        for path in sorted(sizes):
            if path in then_files:
                extra["table numbers"][path] = then_files[path] - sizes[path]
            elif kind_of(path) == "snapshot_section":
                page, name = path[len("snapshot/"):].split("/")
                extra["table numbers"][path] = delta["v1/sections/%s/%s.json" % (page, name[:-3])]
        ov = helpers.load(os.path.join(out, "v1", "overview.json"))
        old = overview_then(ov, numbers)
        extra["table numbers"]["v1/overview.json"] = len(dumps_compact(old).encode("utf-8")) - sizes["v1/overview.json"]
        extra["table numbers"]["snapshot/overview.js"] = (len(script_text(layout.OVERVIEW_GLOBAL, old).encode("utf-8"))
                                                          - sizes["snapshot/overview.js"])
        then = overview_with_row_statements(tree, old)
        extra["row statements"] = {
            "v1/overview.json": len(dumps_compact(then).encode("utf-8")) - len(dumps_compact(old).encode("utf-8")),
            "snapshot/overview.js": (len(script_text(layout.OVERVIEW_GLOBAL, then).encode("utf-8"))
                                     - len(script_text(layout.OVERVIEW_GLOBAL, old).encode("utf-8")))}
        extra["overview"] = {p: sizes[p] for p in extra["row statements"]}
        for path, added in extra["table numbers"].items():
            sizes[path] += added
        for path, added in extra["row statements"].items():
            sizes[path] += added
        with open(os.path.join(out, "v1", "manifest.json"), encoding="utf-8") as f:
            manifest = json.load(f)
        built_manifest = len(dumps_compact(manifest).encode("utf-8"))
        for e in manifest["files"]:
            if e["path"] in sizes:
                e["bytes"] = sizes[e["path"]]
        extra["table numbers"]["v1/manifest.json"] = len(dumps_compact(manifest).encode("utf-8")) - built_manifest
        sizes["v1/manifest.json"] += extra["table numbers"]["v1/manifest.json"]
        entries = manifest["files"]
        entry = [e for e in entries if e["kind"] == "renames"]
        assert entry == [entries[-1]], entries          # the last entry: "," + the entry come off
        extra["manifest entry"] = len("," + dumps_compact(entry[0]))
        sizes["v1/manifest.json"] -= extra["manifest entry"]
        extra["shown_count"] = {}
        for path in sorted(sizes):
            if kind_of(path) == "page":
                full = os.path.join(out, *path.split("/"))
            elif kind_of(path) == "snapshot_summary":
                full = os.path.join(work, "snap", path[len("snapshot/"):])
            else:
                continue
            extra["shown_count"][path] = shown_count_bytes(full)
            sizes[path] -= extra["shown_count"][path]
    return tree, info, code, res, sizes, extra


class LargestFixtureTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = helpers.new_tmp()
        cls.limits = helpers.load(os.path.join(helpers.REPO, "policy", "limits.json"))
        cls.tree20, cls.info20, cls.code20, cls.res20, cls.sizes20, cls.extra20 = measured(
            os.path.join(cls.work, "p20"), 20)
        _, cls.info7, cls.code7, cls.res7, cls.sizes7, cls.extra7 = measured(os.path.join(cls.work, "p7"), 7)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.work, ignore_errors=True)

    def test_C8_fixture_shape(self):
        self.assertEqual(self.info20, {"rows": 941, "items": 1100, "products": 20})
        self.assertEqual(self.info7, {"rows": 941, "items": 1100, "products": 7})

    def test_C8_largest_fixture_builds(self):
        self.assertEqual(self.code20, 0, self.res20)
        self.assertEqual(self.code7, 0, self.res7)

    def test_C8_sizes_equal_recorded_basis(self):
        basis = self.limits["basis"]
        self.assertEqual(gen_large_fixture.basis_sizes(self.sizes20), basis["sizes_20_products"])
        self.assertEqual(gen_large_fixture.basis_sizes(self.sizes7), basis["sizes_7_products"])

    def test_C8_page_side_limit_is_four_times_20_products(self):
        """4 x the larger of the largest file of the fixture with 20 products and the recorded measurement on the
        real items (RealItemsTest, D51); the real items are the larger for REAL_ITEMS_KINDS."""
        largest = gen_large_fixture.largest_by_kind(self.sizes20)
        self.assertEqual(sorted(largest), ["manifest", "overview", "page", "section", "snapshot_overview",
                                           "snapshot_section", "snapshot_summary"])
        real = self.limits["basis"]["real_items_20_products"]
        self.assertEqual(sorted(k for k in largest if real[k] > largest[k]), sorted(REAL_ITEMS_KINDS))
        expected = {k: 4 * max(real[k], v) for k, v in largest.items()}
        self.assertEqual(self.limits["dist"]["page_side_max_bytes"], expected)
        self.assertEqual(self.limits["dist"]["fail_ratio"], 0.5)

    def test_P0b_C5_size_bounds_with_20_products(self):
        pages = {p: s for p, s in self.sizes20.items() if kind_of(p) == "page"}
        sections = {p: s for p, s in self.sizes20.items() if kind_of(p) == "section"}
        self.assertEqual(sorted(pages), ["v1/pages/index.json", "v1/pages/oo.json", "v1/pages/stdpou.json"])
        self.assertLess(max(pages.values()), 300000)
        self.assertGreater(len(sections), 100)
        self.assertLess(max(sections.values()), 1500000)

    def test_C8_build_fails_above_half_of_section_limit(self):
        """A section file above half of the section limit fails the build; nothing is written. (The sizes as
        built: the compared sizes of section files are those with table numbers, module docstring.)"""
        built = self.extra20["built"]
        biggest = max((s, p) for p, s in built.items() if kind_of(p) == "section")
        lim = os.path.join(self.tree20, "policy", "limits.json")
        helpers.json_set(lim, "/dist/page_side_max_bytes/section", 2 * biggest[0] - 2)
        out = os.path.join(self.work, "p20", "out-fail-section")
        try:
            with self.assertRaises(BuildError) as cm:
                build(self.tree20, self.tree20, out, "0" * 40, "2026-11-18T00:00:00Z", "2026-11-18T00:00:00Z")
        finally:
            helpers.json_set(lim, "/dist/page_side_max_bytes/section",
                             self.limits["dist"]["page_side_max_bytes"]["section"])
        same = sorted(p for p, s in built.items() if kind_of(p) == "section" and s == biggest[0])
        self.assertIn(biggest[1], same)
        self.assertEqual([(f.code, f.file) for f in cm.exception.findings],
                         [("build-output-too-large", p) for p in same])
        self.assertFalse(os.path.exists(out))

    def test_C8_outputs_within_half_of_page_side_limit(self):
        lim = self.limits["dist"]["page_side_max_bytes"]
        for path, size in list(self.sizes20.items()) + list(self.sizes7.items()):
            self.assertLessEqual(size, lim[kind_of(path)] / 2, path)

    def test_rename_files_and_whole_manifest_within_half_of_their_limits(self):
        lim = self.limits["dist"]["page_side_max_bytes"]
        for sizes, extra in ((self.sizes20, self.extra20), (self.sizes7, self.extra7)):
            self.assertLessEqual(extra["v1/renames.json"], lim["page"] / 2)
            self.assertLessEqual(extra["snapshot/renames.js"], lim["snapshot_summary"] / 2)
            self.assertLessEqual(sizes["v1/manifest.json"] + extra["manifest entry"], lim["manifest"] / 2)

    def test_overview_files_as_built_within_half_of_their_limits(self):
        """The overview files as the build writes them now (without the row states of row statements, module
        docstring): smaller than as compared with the basis, and within half of their limits."""
        lim = self.limits["dist"]["page_side_max_bytes"]
        for extra in (self.extra20, self.extra7):
            for path, size in extra["overview"].items():
                self.assertGreater(extra["row statements"][path], 0, path)
                self.assertLessEqual(size, lim[kind_of(path)] / 2, path)

    def test_files_as_built_without_table_numbers_within_half_of_their_limits(self):
        """The files as the build writes them now (module docstring, D49c1): the section files and the overview
        changed size, and every file is within half of its limit."""
        lim = self.limits["dist"]["page_side_max_bytes"]
        for extra in (self.extra20, self.extra7):
            self.assertTrue(any(extra["table numbers"][p] for p in extra["table numbers"] if kind_of(p) == "section"))
            self.assertNotEqual(extra["table numbers"]["v1/overview.json"], 0)
            for path, size in extra["built"].items():
                self.assertLessEqual(size, lim[kind_of(path)] / 2, path)

    def test_page_summaries_and_summary_scripts_with_shown_count_within_half_of_their_limits(self):
        lim = self.limits["dist"]["page_side_max_bytes"]
        for sizes, extra in ((self.sizes20, self.extra20), (self.sizes7, self.extra7)):
            self.assertEqual(len(extra["shown_count"]), 6)          # 3 page summaries, 3 summary scripts
            for path, taken in extra["shown_count"].items():
                self.assertGreater(taken, 0, path)
                self.assertLessEqual(sizes[path] + taken, lim[kind_of(path)] / 2, path)

    def test_C8_build_fails_above_half_of_page_side_limit(self):
        # index.json (85 kB) is the largest page summary; 2 x 85 kB - 2 puts only it above half.
        index = self.sizes20["v1/pages/index.json"]
        helpers.json_set(os.path.join(self.tree20, "policy", "limits.json"), "/dist/page_side_max_bytes/page",
                         2 * index - 2)
        out = os.path.join(self.work, "p20", "out-fail")
        try:
            with self.assertRaises(BuildError) as cm:
                build(self.tree20, self.tree20, out, "0" * 40, "2026-11-18T00:00:00Z", "2026-11-18T00:00:00Z")
        finally:
            helpers.json_set(os.path.join(self.tree20, "policy", "limits.json"),
                             "/dist/page_side_max_bytes/page", self.limits["dist"]["page_side_max_bytes"]["page"])
        self.assertEqual([(f.code, f.file) for f in cm.exception.findings],
                         [("build-output-too-large", "v1/pages/index.json")])
        self.assertFalse(os.path.exists(out))

    def test_input_files_within_json_limit(self):
        biggest = 0
        for base, _d, files in os.walk(self.tree20):
            for name in files:
                biggest = max(biggest, os.path.getsize(os.path.join(base, name)))
        self.assertLess(biggest, self.limits["json"]["max_file_bytes"])


class RealItemsTest(unittest.TestCase):
    """The repository's own items with 20 made-up products answering every item (gen_large_fixture.measure_real,
    D51): every file is within half of its limit, so such a build is not stopped by the size check; the input
    files stay within the JSON limit. The recorded measurement (policy/limits.json basis.real_items_20_products)
    is the basis of the limits of REAL_ITEMS_KINDS; it is not compared byte for byte, because it changes with every item
    added (re-measure with tests/gen_large_fixture.py --measure-real when a limit is approached)."""

    @classmethod
    def setUpClass(cls):
        cls.work = helpers.new_tmp()
        cls.limits = helpers.load(os.path.join(helpers.REPO, "policy", "limits.json"))
        cls.result = gen_large_fixture.measure_real(cls.work, 20)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.work, ignore_errors=True)

    def test_every_file_within_half_of_its_limit(self):
        lim = self.limits["dist"]["page_side_max_bytes"]
        self.assertEqual(sorted(self.result["largest_by_kind"]), sorted(lim))
        for kind, size in self.result["largest_by_kind"].items():
            self.assertLessEqual(size, lim[kind] * self.limits["dist"]["fail_ratio"], kind)

    def test_recorded_measurement_is_within_half_of_the_limits(self):
        lim = self.limits["dist"]["page_side_max_bytes"]
        real = self.limits["basis"]["real_items_20_products"]
        self.assertEqual(sorted(real), sorted(lim))
        for kind in REAL_ITEMS_KINDS:
            self.assertEqual(lim[kind], 4 * real[kind], kind)
        for kind, size in real.items():
            self.assertLessEqual(size, lim[kind] / 2, kind)

    def test_input_files_within_json_limit(self):
        tree = os.path.join(self.work, "real20", "tree")
        biggest = max(os.path.getsize(os.path.join(base, name)) for base, _d, files in os.walk(tree)
                      for name in files)
        self.assertLess(biggest, self.limits["json"]["max_file_bytes"])


if __name__ == "__main__":
    unittest.main()
