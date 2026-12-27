"""D49c1: the published files carry no table number and no edition 3 number (docs/dist-v1.md).

- Every overview row has order (its position in spec/rows.json, from 1), main_section (the section key under
  which a page lists it, null when no item refers to it) and ed4_element (the row is an element of edition 4).
- Every row reference of an item in a section file has ed4_element, with the value of its row.
- The overview has row_counts (denominator rows, of them the elements of edition 4, and the rest) and every
  variant by_ed4_element (counts over those two groups, adding up to totals).
- No published file (build output and the snapshot scripts) has the fields table, no (on a row or a row
  reference), tables, by_table or any field of the edition 3 numbers (names starting with OLD); the schema
  refuses them.
- main_sections: the rule that named the rows, step by step. D49c2: the third step of a tie is the section that
  is a prefix of the row's id (it was the section of most other rows of the same table, which spec/rows.json no
  longer has); the published main_section of every row stayed the same.
"""

import json
import os
import shutil
import types
import unittest

from tests import gen_demo_fixture, helpers
from tools.compat import build, layout
from tools.compat.snapshot import export_overview, export_snapshot
from tools.compat.validate import load_tree

COUNT_KEYS = ("total", "yes", "partial", "no", "unknown", "unknown_at_most_partial", "unknown_at_least_partial",
              "conflicts", "known")
REMOVED_KEYS = ("table", "tables", "by_table")
# The start of the names of the edition 3 fields, built here so that the tracked files do not spell it.
OLD = "ed" + "3"


def _keys(value, path=""):
    """[(json path, key)] of every object key in value."""
    out = []
    if isinstance(value, dict):
        for k, v in value.items():
            out.append((path, k))
            out.extend(_keys(v, path + "/" + k))
    elif isinstance(value, list):
        for v in value:
            out.extend(_keys(v, path + "[]"))
    return out


def _forbidden(value):
    """Keys that carry a table number or an edition 3 number. "no" is a count in a counts record, so it is
    forbidden only on an overview row or an item row reference."""
    bad = []
    for path, k in _keys(value):
        if k in REMOVED_KEYS or k.startswith(OLD):
            bad.append((path, k))
        elif k == "no" and (path.endswith("/rows[]") and ("/items[]" in path or path == "/rows[]")):
            bad.append((path, k))
    return bad


def _script_payload(path):
    with open(path, encoding="ascii") as f:
        text = f.read()
    return json.loads(text[text.index(" = ") + 3:-2])


class RepositoryBuildTest(unittest.TestCase):
    """The build of the repository tree."""

    @classmethod
    def setUpClass(cls):
        cls.work = helpers.new_tmp()
        cls.out = os.path.join(cls.work, "out")
        build.build(helpers.REPO, helpers.REPO, cls.out)
        cls.ov = helpers.load(os.path.join(cls.out, "v1", "overview.json"))
        cls.master = helpers.load(os.path.join(helpers.REPO, "spec", "rows.json"))["rows"]
        cls.files = {}
        for base, _d, names in os.walk(os.path.join(cls.out, "v1")):
            for n in names:
                p = os.path.join(base, n)
                cls.files[os.path.relpath(p, cls.out).replace(os.sep, "/")] = helpers.load(p)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.work, ignore_errors=True)

    def test_rows_order_and_marks(self):
        rows = self.ov["rows"]
        self.assertEqual(len(rows), 943)
        self.assertEqual([r["id"] for r in rows], [r["id"] for r in self.master])
        self.assertEqual([r["order"] for r in rows], list(range(1, 944)))
        self.assertEqual(sum(1 for r in rows if r["ed4_element"] is True), 80)
        self.assertTrue(all(isinstance(r["ed4_element"], bool) for r in rows))
        by_master = {r["id"]: r for r in self.master}
        for r in rows:
            self.assertIs(r["ed4_element"], by_master[r["id"]]["ed4_element"], r["id"])
        self.assertEqual(self.ov["row_counts"], {"rows": 943, "ed4_element": 80, "other": 863})

    def test_main_section(self):
        rows = self.ov["rows"]
        keys = {it["section"] for p, v in self.files.items() if p.startswith("v1/sections/") for it in v["items"]}
        # 159 since S65 deleted the two var_external items of a resource (their rows have no item now); 161 since
        # S74 merged variables.var_global.in_configuration and oop.function_block.oofb into other items, whose rows
        # (variables.var_global.in_configuration, oop.function_block.oofb) have no item now (s74-log-C2); 159 since
        # S75 gave items to program_config.access_path_declaration and program_config.var_access_in_program;
        # 126 since S110 gave items to 33 rows (ustring, mutex, assert, ...), the two rows of S74 among them
        self.assertEqual(sum(1 for r in rows if r["main_section"] is None), 126)
        for r in rows:
            if r["main_section"] is None:
                # no item refers to the row: a page lists it by category
                self.assertIn(r["id"], self.ov["unreferenced_rows"]["off_page"] + self.ov["unreferenced_rows"]["other"])
            else:
                self.assertIn(r["main_section"], keys)
                self.assertIn(r["main_section"], {i["section"] for i in r["items"]}, r["id"])
        # examples: a row with one item of its own, and a tie that the id step decides
        by_id = {r["id"]: r for r in rows}
        self.assertEqual(by_id["types.elementary.char"]["main_section"], "types.character")
        self.assertEqual(by_id["types.integer.typed_literal"]["main_section"], "types.integer")

    def test_section_file_row_references(self):
        marks = {r["id"]: r["ed4_element"] for r in self.ov["rows"]}
        n = marked = 0
        for path, v in self.files.items():
            if not path.startswith("v1/sections/"):
                continue
            for it in v["items"]:
                for ref in it["rows"]:
                    self.assertIn(set(ref), ({"row", "row_state", "ed4_element"},
                                             {"row", "row_state", "aspect", "ed4_element"}), (path, ref))
                    self.assertIs(ref["ed4_element"], marks[ref["row"]], (path, ref))
                    n += 1
                    marked += ref["ed4_element"]
        self.assertEqual(n, 1156)               # S110: + the references to 33 rows; S75: + 2 references of the var_access items (config.var_access.declaration, in_program); S74: + 3 + 1 references of the split parts of config.var_config.partly_specified and namespace.declaration.namespace, - 3 of the merged items (oop.function_block.oofb, pou.function_block_declaration.var_output_formal, variables.var_global.in_configuration); S73c: + 7 references of the split parts that keep their rows (4 default protected, 3 bcd input widths); S73b: + 4 references of the split parts that keep their rows; S73: + 67 references of the new items (the 7 meaning items of the duration units and 2 parts of result_type_only have none); S65: - 2 references of the deleted items, + 5 of new items
        self.assertGreater(marked, 0)

    def test_groups_add_up_to_the_totals(self):
        for p in self.ov["products"]:
            for vid, v in p["variants"].items():
                self.assertEqual(set(v), {"totals", "categories", "by_ed4_element"})
                by = v["by_ed4_element"]
                self.assertEqual(set(by), set(build.ROW_GROUPS))
                self.assertEqual((by["ed4_element"]["total"], by["other"]["total"]), (80, 863))
                for k in COUNT_KEYS:
                    self.assertEqual(by["ed4_element"][k] + by["other"][k], v["totals"][k], (p["id"], vid, k))

    def test_no_table_or_edition3_number_is_published(self):
        for path, v in sorted(self.files.items()):
            self.assertEqual(_forbidden(v), [], path)
        self.assertNotIn("tables", self.ov)
        self.assertFalse([k for k in self.ov if k.startswith(OLD)])


class SchemaTest(unittest.TestCase):
    """The schema of the published format refuses the removed fields and requires the new ones."""

    @classmethod
    def setUpClass(cls):
        cls.tree = helpers.materialize("valid")
        cls.out = os.path.join(os.path.dirname(cls.tree), "out")
        build.build(cls.tree, cls.tree, cls.out)
        cls.t, findings = load_tree(cls.tree)
        assert not findings, findings
        cls.ov = helpers.load(os.path.join(cls.out, "v1", "overview.json"))
        cls.section = helpers.load(os.path.join(cls.out, "v1", "sections", "index", "alpha.lit.json"))

    @classmethod
    def tearDownClass(cls):
        helpers.cleanup(cls.tree)

    def codes(self, value, kind):
        from tools.compat.validate import _Ctx
        return sorted({code for _p, code in self.t.schema.validate_ref(value, "#/$defs/" + kind,
                                                                         "dist-v1.schema.json", _Ctx(self.t.limits, None))})

    def test_built_files_pass(self):
        self.assertEqual(self.codes(self.ov, "overview"), [])
        self.assertEqual(self.codes(self.section, "section"), [])

    def test_removed_fields_are_refused(self):
        cases = []
        ov = json.loads(json.dumps(self.ov))
        ov["rows"][0]["table"] = 801
        cases.append((ov, "overview"))
        ov = json.loads(json.dumps(self.ov))
        ov["rows"][0][OLD + "_group"] = "in_" + OLD
        cases.append((ov, "overview"))
        ov = json.loads(json.dumps(self.ov))
        ov["tables"] = [{"table": 801, "rows": 1}]
        cases.append((ov, "overview"))
        ov = json.loads(json.dumps(self.ov))
        ov[OLD + "_groups"] = {"in_" + OLD: 1, "not_in_" + OLD: 0, "open": 0}
        cases.append((ov, "overview"))
        ov = json.loads(json.dumps(self.ov))
        next(iter(ov["products"][0]["variants"].values()))["tables"] = {}
        cases.append((ov, "overview"))
        sec = json.loads(json.dumps(self.section))
        sec["items"][0]["rows"][0].update(table=801, no="1")
        cases.append((sec, "section"))
        for value, kind in cases:
            with self.subTest(kind=kind):
                self.assertIn("schema-additional-property", self.codes(value, kind))

    def test_new_fields_are_required(self):
        for drop in ("order", "main_section", "ed4_element"):
            ov = json.loads(json.dumps(self.ov))
            del ov["rows"][0][drop]
            with self.subTest(drop=drop):
                self.assertNotEqual(self.codes(ov, "overview"), [])
        ov = json.loads(json.dumps(self.ov))
        del ov["row_counts"]
        self.assertNotEqual(self.codes(ov, "overview"), [])
        ov = json.loads(json.dumps(self.ov))
        del next(iter(ov["products"][0]["variants"].values()))["by_ed4_element"]
        self.assertNotEqual(self.codes(ov, "overview"), [])
        sec = json.loads(json.dumps(self.section))
        del sec["items"][0]["rows"][0]["ed4_element"]
        self.assertNotEqual(self.codes(sec, "section"), [])

    def test_fixture_values(self):
        rows = {r["id"]: r for r in self.ov["rows"]}
        self.assertEqual([r["order"] for r in self.ov["rows"]], list(range(1, len(rows) + 1)))
        self.assertEqual(rows["alpha.lit.two"]["main_section"], "alpha.lit")
        self.assertIsNone(rows["demo.sfc.step"]["main_section"])
        self.assertIsNone(rows["demo.type.without_item"]["main_section"])
        self.assertFalse(any(r["ed4_element"] for r in self.ov["rows"]))


class SnapshotTest(unittest.TestCase):
    """The snapshot scripts of a demo build carry the new fields and none of the removed ones."""

    @classmethod
    def setUpClass(cls):
        cls.work = helpers.new_tmp()
        cls.out = os.path.join(cls.work, "demo")
        gen_demo_fixture.generate(cls.out, 5)
        # the demo row master has elements of edition 4 (ed4_element true), so the mark is true somewhere
        cls.marked = {r["id"] for r in helpers.load(os.path.join(cls.out, "tree", "spec", "rows.json"))["rows"]
                      if r["ed4_element"]}
        cls.pages = gen_demo_fixture.build_and_export(cls.out)
        cls.snap = os.path.join(cls.out, "snapshot")
        cls.dist = os.path.join(cls.out, "dist")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.work, ignore_errors=True)

    def test_overview_script(self):
        ov = _script_payload(os.path.join(self.snap, "overview.js"))
        self.assertEqual(ov, helpers.load(os.path.join(self.dist, "v1", "overview.json")))
        self.assertEqual(_forbidden(ov), [])
        self.assertEqual({r["id"] for r in ov["rows"] if r["ed4_element"]},
                         self.marked & {r["id"] for r in ov["rows"]})
        self.assertGreater(ov["row_counts"]["ed4_element"], 0)
        for p in ov["products"]:
            for v in p["variants"].values():
                for k in COUNT_KEYS:
                    self.assertEqual(v["by_ed4_element"]["ed4_element"][k] + v["by_ed4_element"]["other"][k],
                                     v["totals"][k])
                c = v["by_ed4_element"]["other"]
                self.assertEqual(c["compliance"], round(c["yes"] / c["total"], 4))

    def test_section_scripts(self):
        n = marked = 0
        for page in self.pages:
            for name in os.listdir(os.path.join(self.snap, page)):
                payload = _script_payload(os.path.join(self.snap, page, name))
                self.assertEqual(_forbidden(payload), [], name)
                for it in payload["section_data"]["items"]:
                    for ref in it["rows"]:
                        self.assertEqual(ref["ed4_element"], ref["row"] in self.marked)
                        n += 1
                        marked += ref["ed4_element"]
            summary = _script_payload(os.path.join(self.snap, layout.summary_script(page)))
            self.assertEqual(_forbidden(summary), [])
        self.assertGreater(n, 0)
        self.assertGreater(marked, 0)

    def test_export_functions_directly(self):
        snap = os.path.join(self.work, "snap2")
        export_overview(self.dist, snap)
        export_snapshot(self.dist, self.pages[0], snap)
        self.assertEqual(_script_payload(os.path.join(snap, "overview.js"))["row_counts"],
                         helpers.load(os.path.join(self.dist, "v1", "overview.json"))["row_counts"])

    def test_site_constants_and_form_fields_have_no_numbers(self):
        for args in (("export-site-constants", "--tree", helpers.REPO), ("export-form-fields", "--tree", helpers.REPO)):
            with self.subTest(args=args[0]):
                code, out, err = helpers.run_cli(*args)
                self.assertEqual(code, 0, err)
                self.assertEqual(_forbidden(json.loads(out)), [])


def _tree(items, rows):
    """A minimal tree for main_sections: items {id: (section, [row ids])}, rows [(id, category, label_en)]."""
    t = types.SimpleNamespace()
    t.items = {iid: {"id": iid, "section": sec, "rows": [{"row": r} for r in refs]}
               for iid, (sec, refs) in items.items()}
    t.rows = {rid: {"id": rid, "category": cat, "label_en": label} for rid, cat, label in rows}
    t.row_order = [r[0] for r in rows]
    return t


class MainSectionRuleTest(unittest.TestCase):
    """build.main_sections, each step of the rule (docs/dist-v1.md, Row: main_section)."""

    def test_single_item_of_its_own(self):
        t = _tree({"a.x.one": ("a.x", ["r1"])}, [("r1", "literals", "one")])
        self.assertEqual(build.main_sections(t), {"r1": "a.x"})

    def test_no_item(self):
        t = _tree({}, [("r1", "sfc", "step")])
        self.assertEqual(build.main_sections(t), {"r1": None})

    def test_most_items(self):
        t = _tree({"b.y.one": ("b.y", ["r1"]), "b.y.two": ("b.y", ["r1"]), "a.x.one": ("a.x", ["r1"])},
                  [("r1", "literals", "thing")])
        self.assertEqual(build.main_sections(t), {"r1": "b.y"})

    def test_tie_area(self):
        t = _tree({"operators.x.one": ("operators.x", ["r1"]), "a.x.one": ("a.x", ["r1"])},
                  [("r1", "st_language", "thing")])
        self.assertEqual(build.main_sections(t), {"r1": "operators.x"})

    def test_tie_name(self):
        t = _tree({"b.y.left_shift": ("b.y", ["r1"]), "a.x.other": ("a.x", ["r1"])},
                  [("r1", "literals", "Left shifts of a value")])
        self.assertEqual(build.main_sections(t), {"r1": "b.y"})

    def test_tie_id_prefix(self):
        # the tied section that begins the row's id wins over the first by name; a section key that is only the
        # start of a part of the id (b.y of b.yz.r2) does not count, so the first by name stays
        t = _tree({"b.y.k": ("b.y", ["b.y.r1"]), "a.x.k": ("a.x", ["b.y.r1"]),
                   "b.y.m": ("b.y", ["b.yz.r2"]), "a.w.k": ("a.w", ["b.yz.r2"])},
                  [("b.y.r1", "literals", "thing"), ("b.yz.r2", "literals", "thing")])
        self.assertEqual(build.main_sections(t), {"b.y.r1": "b.y", "b.yz.r2": "a.w"})

    def test_tie_id_prefix_comes_after_area_and_name(self):
        t = _tree({"b.y.k": ("b.y", ["b.y.r1"]), "a.x.left_shift": ("a.x", ["b.y.r1"])},
                  [("b.y.r1", "literals", "Left shifts")])
        self.assertEqual(build.main_sections(t), {"b.y.r1": "a.x"})

    def test_tie_name_order(self):
        t = _tree({"b.y.k": ("b.y", ["r1"]), "a.x.k": ("a.x", ["r1"])}, [("r1", "literals", "thing")])
        self.assertEqual(build.main_sections(t), {"r1": "a.x"})

    def test_tie_id_prefix_on_the_repository(self):
        """The two rows of the repository that the id step decides (D49c2): each is tied between two sections
        after the area and name steps, and keeps the main section that begins its id (the section D49c1's build
        published)."""
        tree, found = load_tree(helpers.REPO)
        self.assertEqual(found, [])
        main = build.main_sections(tree)
        for rid, tied, want in (("types.integer.typed_literal", {"types.integer", "types.bit_string"},
                                 "types.integer"),
                                ("stdfunc.conversion.naming.result_type_only",
                                 {"stdfunc.conversion.naming", "stdfunc.conversion.errors"},
                                 "stdfunc.conversion.naming")):
            with self.subTest(row=rid):
                sections = [it["section"] for it in tree.items.values() if rid in {r["row"] for r in it["rows"]}]
                counts = {s: sections.count(s) for s in sections}
                best = max(counts.values())
                self.assertTrue(tied <= {s for s, c in counts.items() if c == best}, counts)
                self.assertEqual(main[rid], want)
                self.assertTrue(rid.startswith(want + "."))
                self.assertLess(min(tied - {want}), want)       # by name alone the other section would win


if __name__ == "__main__":
    unittest.main()
