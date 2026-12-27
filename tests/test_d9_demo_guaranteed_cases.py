"""Guaranteed cases of the demo-data generator (tests/gen_demo_fixture.py, module docstring).

Every case listed in summary.json "guaranteed_cases" exists in the built data (demo5, demo20, hostile);
the cases do not depend on the seed; they move to the next item when the item list changes; a case
that no item can take is listed in "guaranteed_missing"; the output is deterministic; the statements
that are not guaranteed cases keep the value of the random draw (--no-guarantee)."""

import io
import json
import os
import shutil
import unittest
from contextlib import redirect_stderr

from tests import gen_demo_fixture as gen, helpers

ALL_KINDS = ["restriction-yes", "restriction-no", "restriction-partial", "restriction-removed", "split-feature",
             "split-behavior", "version-added", "version-removed"]
CONFORMING_KINDS = ["conforming-value", "nonconforming-value", "no-value"]
# Statements of the default seed that differ from the random draw alone (the guaranteed cases with
# "changed": true); it changes when the item list changes. 20 for the item list of packet D9; 21 since the
# items on division by a literal 0, real overflow and time ranges came (1,161 -> 1,197): the draw runs through the
# item order, and the drawn statement of demo-versions on stdfunc.mux.k_out_of_range is no longer the
# partial that the case restriction-partial needs, so the generator now changes it. 22 since the items of the
# page-by-page review came (1,197 -> 1,255): the stdpou page now has behaviour items with a conforming list
# (stdfunc.arithmetic.non_extensible.mod_name_call_in_st first), so its three conforming cases are placed and
# changed (+3); with the new item order the drawn statements already fit the cases nonconforming-value on index
# (operators.array_access.runtime_subscript_out_of_range), split-feature and version-removed on oo (-3), and no
# longer fit restriction-no on oo (oop.function_block.final_method_override_rejected, +1). 19 since the checked
# "should" proposals came (1,255 -> 1,395): still 30 cases and none missing, but the draw runs through the longer
# item list, so 8 cases now get a drawn statement that already fits (for example restriction-no on index,
# common.keyword.reserved, and conforming-value and no-value on stdpou), and 5 that fitted no longer do (for
# example nonconforming-value on index, now on config.task.deadline_overrun, the first conforming item of the page).
# 17 since 46 items that asked two things were split (1,395 -> 1,450): still 30 cases and none missing. On stdpou
# the restriction cases of demo-versions now land on the four shift-count items that replaced
# stdfunc.bit_shift.negative_count_error (three of them changed, as the three earlier restriction items were), and
# the drawn statements of demo-versions on stdfb.counter.variants.ctd_dint and of demo-variants on
# stdfunc.arithmetic.non_extensible.mod_name_call_in_st already fit their cases (-2): 19 - 2 = 17.
# 21 since 19 behaviour items got choices (2026-11-28): still 30 cases and none missing, but the draw of the new
# choices changes the values drawn after them. For demo-versions the drawn statements no longer fit on
# config.var_config.forbidden_sections_rejected and config.task.deadline_overrun (index),
# oop.assignment_attempt.interface (oo) and stdfunc.bit_shift.rol_negative_count_error (stdpou) (+4); for
# demo-variants on stdpou one case moved from stdfunc.abs.most_negative_integer (changed) to
# stdfb.timer.variants.pt_negative (already fits, -1), and stdfunc.arithmetic.non_extensible.mod_name_call_in_st
# no longer fits (+1): 17 + 4 - 1 + 1 = 21.
# Still 21 after items were split into one question each (1,450 -> 1,500): still 30 cases and none missing; the
# longer item list changes the draw, and the number of cases that need a changed statement is again 21 (measured).
# 22 since the unary +/- items by data type came (1,501 -> 1,508, all on index): still 30 cases and none missing;
# the draw after the 7 new behaviour items changes, so on stdpou the drawn statements of demo-variants and
# demo-versions on stdfunc.arithmetic.non_extensible.mod_name_call_in_st no longer fit nonconforming-value and
# conforming-value (+2), and that of demo-variants on stdfb.counter.variants.ctd_dint now fits split-feature (-1)
# (measured): 21 + 2 - 1 = 22.
# 21 since case / while / repeat, len / find and endianness by type came (1,571 -> 1,589): still 30 cases and none
# missing; with the longer item list the drawn statement of demo-versions on stdfb.counter.variants.ctd_dint
# (stdpou) already fits version-added (-1) (measured): 22 - 1 = 21.
# 23 since the owner answers of packet D65 came (1,589 -> 1,603): still 30 cases and none missing; with the longer
# item list the drawn statements of demo-variants and demo-versions on stdfb.counter.variants.ctd_dint (stdpou) no
# longer fit split-feature and version-added (+2) (measured): 21 + 2 = 23.
# 20 since assignment by type and the implicit conversions of packet D58 came (1,603 -> 1,617): still 30 cases and
# none missing; with the changed item list the drawn statements of demo-versions on
# oop.function_block.super_call_in_method_rejected (restriction-partial), oop.assignment_attempt.interface
# (version-added) and stdfunc.bit_shift.rol_negative_count_error (restriction-yes) and of demo-variants on
# oop.member_variable.internal_without_namespace (split-behavior) already fit (-4), and that of demo-variants on
# stdfunc.arithmetic.non_extensible.mod_name_call_in_st no longer fits nonconforming-value (+1) (measured):
# 23 - 4 + 1 = 20.
# 22 since the result type ranges of packet D54 came (1,617 -> 1,619): oop.method.result_type_range is the first
# item of the oo page with a conforming list, so the oo page gets the three conforming cases (30 -> 33 cases, none
# missing), all on that item: the drawn statement of demo-versions already fits conforming-value, those of
# demo-variants (nonconforming-value) and demo-sparse (no-value) are changed (+2); no other case moved (measured):
# 20 + 2 = 22.
# 24 since packet S65 (1,630 -> 1,649: 2 items deleted, 21 added, 35 moved or renamed, two conforming lists
# removed): the other tests of this file still find every case placed; with the changed item list and order the
# draw places two more cases on statements it has to change (measured; which ones was not traced): 22 + 2 = 24.
# 22 since packet S68 (1,674 -> 1,870: 196 meaning items, feature items without choices, each before its
# text-form item): the other tests of this file still find every case placed and none missing; with the longer item
# list the draw places two fewer cases on statements it has to change (measured; which ones was not traced):
# 24 - 2 = 22.
# S72: 19 since 10 items came (1,874 -> 1,884: 8 function block versions of class items on oo, 2 meaning items on
# index); the other tests of this file still pass; the changed item list moves the draw (measured; not traced).
# S73: 22 since 206 items came (1,884 -> 2,090: initial value items, split parts, renamed overflow items); the
# other tests of this file still pass and the differing statements equal the changed cases; the longer item list
# moves the draw (measured; which ones was not traced): 19 + 3 = 22.
# S74: 17 since behaviour items became yes/no items and 2,105 -> 2,139 items (s74-log-*): no page has a
# conforming item any more, so the 9 conforming cases (33 -> 24 cases) are not placed and listed as missing; the
# differing statements still equal the changed cases (measured; which ones moved was not traced): 23 -> 17.
# S75: 21 since 2,139 -> 2,147 items (method result type range split, var_access items); the differing statements
# still equal the changed cases; the longer item list moves the draw (measured; not traced): 17 -> 21.
# S75 (later): 19 with 2,148 items (+ oop.member_variable.access_specifier_before_constant) and the bases changed
# by the owner's answers; the differing statements still equal the changed cases (measured; not traced): 21 -> 19.
# S76: 20 with 2,150 items (+ common.character_set.comment_range and string_literal_range); the differing statements
# still equal the changed cases (measured; not traced): 19 -> 20.
# S115: 19 with 2,171 items (- var_external in a resource); the differing statements still equal the changed cases
# (measured; not traced): 20 -> 19.
# S116: 18 with 2,163 items (5 merged, 3 deleted); the differing statements still equal the changed cases
# (measured; not traced): 19 -> 18.
DEFAULT_SEED_CHANGED = 18
# data pages with a behaviour item that has a conforming list: each gets the three conforming cases. S74: none
# (the nine items with a conforming list became yes/no items), so the three conforming cases are listed in
# "guaranteed_missing" with page None, as test_no_conforming_item_is_listed_as_missing shows for such a tree
CONFORMING_PAGES = []
MISSING_KINDS = sorted(CONFORMING_KINDS)


def check_missing(test, missing, also=()):
    """guaranteed_missing holds the conforming cases (no page has a conforming item) and the cases in also."""
    conf = [m for m in missing if m["kind"] in CONFORMING_KINDS]
    test.assertEqual(sorted(m["kind"] for m in conf), MISSING_KINDS)
    test.assertTrue(all(m["page"] is None for m in conf), conf)
    test.assertEqual([(m["kind"], m["page"], m["product"]) for m in missing if m["kind"] not in CONFORMING_KINDS],
                     list(also))


def _load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _files(root):
    out = {}
    for base, _dirs, files in os.walk(root):
        for name in files:
            p = os.path.join(base, name)
            with open(p, "rb") as f:
                out[os.path.relpath(p, root).replace(os.sep, "/")] = f.read()
    return out


def _items(tree):
    out = {}
    for name in sorted(os.listdir(os.path.join(tree, "items"))):
        for it in _load(os.path.join(tree, "items", name))["items"]:
            out[it["id"]] = it
    return out


def _statements(tree):
    """(product, item id) -> statement of the tree's support files."""
    out = {}
    sdir = os.path.join(tree, "support")
    for pid in sorted(os.listdir(sdir)):
        for name in sorted(os.listdir(os.path.join(sdir, pid))):
            if name != "_rows.json":
                for iid, st in _load(os.path.join(sdir, pid, name))["statements"].items():
                    out[(pid, iid)] = st
    return out


def _pages(tree):
    return [p["id"] for p in _load(os.path.join(tree, "spec", "pages.json"))["pages"]]


def _entry(st, variant):
    for e in st["entries"]:
        if "variants" not in e or variant in e["variants"]:
            return e
    return None


def check_built(test, out, summary):
    """Every guaranteed case of the summary, looked up in the built section files."""
    cases = summary["guaranteed_cases"]
    check_missing(test, summary["guaranteed_missing"])
    for c in cases:
        sd = _load(os.path.join(out, "dist", "v1", "sections", c["page"], c["section"] + ".json"))
        it = {x["id"]: x for x in sd["items"]}[c["item"]]
        prod = {p["id"]: p for p in sd["products"]}[c["product"]]
        dv = prod["default_variant"]
        st = sd["support"].get(c["product"], {}).get(c["item"])
        msg = json.dumps(c)
        if c["kind"] == "no-value":
            test.assertTrue(st is None or all(not isinstance(e.get("value"), str) for e in st["effective"].values()),
                            msg)
            test.assertIsInstance(it.get("conforming"), list, msg)
            continue
        test.assertIsNotNone(st, msg)
        eff, e = st["effective"][dv], _entry(st, dv)
        k = c["kind"]
        if k.startswith("restriction-"):
            test.assertIs(it.get("restriction"), True, msg)
        if k == "restriction-yes":
            test.assertEqual((eff["state"], eff.get("removed"), "version_removed" in e), ("yes", None, False), msg)
        elif k in ("restriction-no", "restriction-partial"):
            test.assertEqual((eff["state"], eff.get("removed")), (k.split("-")[1], None), msg)
            test.assertIsInstance(e.get("notes"), str, msg)
        elif k in ("restriction-removed", "version-removed"):
            test.assertEqual((eff["state"], eff.get("removed")), ("no", True), msg)
            test.assertIn("version_removed", e, msg)
        elif k == "version-added":
            test.assertIn("version_added", e, msg)
            test.assertNotIn("version_removed", e, msg)
        elif k == "split-feature":
            test.assertEqual(it["kind"], "feature", msg)
            v = [x["id"] for x in prod["variants"]]
            test.assertNotEqual(st["effective"][v[0]]["state"], st["effective"][v[1]]["state"], msg)
        elif k == "split-behavior":
            v = [x["id"] for x in prod["variants"]]
            a, b = st["effective"][v[0]].get("value"), st["effective"][v[1]].get("value")
            test.assertTrue(isinstance(a, str) and isinstance(b, str) and a != b, msg)
            test.assertIn(a, it["choices"], msg)
            test.assertIn(b, it["choices"], msg)
        elif k == "conforming-value":
            test.assertIs(eff.get("conforms"), True, msg)
        elif k == "nonconforming-value":
            test.assertTrue(all(x.get("conforms") is False for x in st["effective"].values()), msg)
        else:
            test.fail("unknown kind " + msg)
        if k in ("version-added", "version-removed"):
            test.assertFalse(it.get("restriction"), msg)


def check_tree(test, out, summary):
    """The cases on the tree's statements and the placement rule (first items in sorted order per page)."""
    tree = os.path.join(out, "tree")
    items, stm = _items(tree), _statements(tree)
    placed = {(c["page"], c["kind"]): c for c in summary["guaranteed_cases"]}
    for page in _pages(tree):
        on = sorted((it for it in items.values() if it.get("page") == page), key=lambda it: it["id"])
        restr = [it["id"] for it in on if it["kind"] == "feature" and it.get("restriction")]
        plain = [it["id"] for it in on if it["kind"] == "feature" and not it.get("restriction")]
        feats = [it["id"] for it in on if it["kind"] == "feature"]
        behs = [it["id"] for it in on if it["kind"] == "behavior" and len(it.get("choices") or []) >= 2
                and not it.get("conforming")]
        confs = [it["id"] for it in on if it["kind"] == "behavior" and it.get("conforming")]
        want = {"restriction-yes": restr[0], "restriction-no": restr[1], "restriction-partial": restr[2],
                "restriction-removed": restr[3], "split-feature": feats[0], "split-behavior": behs[0],
                "version-added": plain[0], "version-removed": plain[1]}
        if confs:
            want.update({k: confs[0] for k in CONFORMING_KINDS})
        got = {k: c["item"] for (pg, k), c in placed.items() if pg == page}
        test.assertEqual(got, want, page)
        for k, iid in want.items():
            c = placed[(page, k)]
            st = stm.get((c["product"], iid))
            test.assertEqual(c["section"], items[iid]["section"])
            if k == "no-value":
                test.assertIsNone(st, c)
            else:
                test.assertIsNotNone(st, c)
    test.assertEqual(sorted({k for _pg, k in placed}),
                     sorted(ALL_KINDS + (CONFORMING_KINDS if CONFORMING_PAGES else [])))


class GuaranteedCasesBuiltTest(unittest.TestCase):
    """demo5, demo20 and the hostile tree: generated, validated, built and exported once."""

    @classmethod
    def setUpClass(cls):
        cls.work = helpers.new_tmp()
        cls.out, cls.summary = {}, {}
        for name, n, hostile in (("demo5", 5, False), ("demo20", 20, False), ("hostile", 5, True)):
            out = os.path.join(cls.work, name)
            cls.summary[name] = gen.generate(out, n, hostile_strings=hostile)
            gen.build_and_export(out)
            cls.out[name] = out

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.work, ignore_errors=True)

    def test_every_case_exists_in_the_built_data(self):
        for name in self.out:
            with self.subTest(name):
                check_built(self, self.out[name], self.summary[name])
                check_tree(self, self.out[name], self.summary[name])

    def test_summary_file_holds_the_cases(self):
        for name, out in self.out.items():
            s = _load(os.path.join(out, "summary.json"))
            self.assertEqual(s["guaranteed_cases"], self.summary[name]["guaranteed_cases"])
            check_missing(self, s["guaranteed_missing"])
            self.assertEqual(len(s["guaranteed_cases"]),
                             3 * len(ALL_KINDS) + len(CONFORMING_PAGES) * len(CONFORMING_KINDS))
            self.assertEqual(sorted({c["page"] for c in s["guaranteed_cases"] if c["kind"] in CONFORMING_KINDS}),
                             CONFORMING_PAGES)

    def test_named_products_have_the_same_cases_for_5_and_20_products(self):
        self.assertEqual(self.summary["demo5"]["guaranteed_cases"], self.summary["demo20"]["guaranteed_cases"])
        self.assertEqual(self.summary["demo5"]["guaranteed_cases"], self.summary["hostile"]["guaranteed_cases"])

    def test_hostile_tree_keeps_its_hostile_strings_on_the_forced_statements(self):
        stm = _statements(os.path.join(self.out["hostile"], "tree"))
        for c in self.summary["hostile"]["guaranteed_cases"]:
            st = stm.get((c["product"], c["item"]))
            for e in (st if isinstance(st, list) else [st] if st else []):
                if "notes" in e:
                    self.assertEqual(e["notes"], gen.PAYLOAD, c)


class GuaranteedCasesRuleTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = helpers.new_tmp()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.work, ignore_errors=True)

    def _gen(self, name, **kw):
        out = os.path.join(self.work, name)
        return out, gen.generate(out, 5, **kw)

    def test_other_seeds_keep_every_case(self):
        for seed in (1, 2, 777):
            with self.subTest(seed=seed):
                out, s = self._gen("seed%d" % seed, seed=seed)
                check_missing(self, s["guaranteed_missing"])
                check_tree(self, out, s)
                code, res, _ = helpers.run_cli_json("validate", os.path.join(out, "tree"))
                self.assertEqual((code, res["findings"]), (0, []))

    def test_same_arguments_give_the_same_bytes(self):
        a, _ = self._gen("det-a")
        b, _ = self._gen("det-b")
        fa, fb = _files(a), _files(b)
        self.assertEqual(sorted(fa), sorted(fb))
        self.assertEqual([k for k in fa if fa[k] != fb[k]], [])

    def test_other_statements_keep_the_value_of_the_draw(self):
        on, s = self._gen("on")
        off, s_off = self._gen("off", guarantee=False)
        self.assertNotIn("guaranteed_cases", s_off)
        self.assertNotIn("guaranteed_missing", s_off)
        for part in ("tree", "reviewed"):
            a, b = _statements(os.path.join(off, part)), _statements(os.path.join(on, part))
            differ = sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))
            changed = sorted((c["product"], c["item"]) for c in s["guaranteed_cases"] if c["changed"])
            self.assertEqual(differ, changed, part)
            self.assertEqual(len(differ), DEFAULT_SEED_CHANGED, part)
        # the conflicts and the reviewed-tree bookkeeping are those of the draw
        self.assertEqual(s["conflict_rows"], s_off["conflict_rows"])
        self.assertEqual(s["unreviewed"], s_off["unreviewed"])
        rows_on = {k: v for k, v in _files(os.path.join(on, "tree", "support")).items() if k.endswith("_rows.json")}
        rows_off = {k: v for k, v in _files(os.path.join(off, "tree", "support")).items() if k.endswith("_rows.json")}
        self.assertEqual(rows_on, rows_off)
        for pid, cnt in s["counts"].items():
            n = sum(1 for (p, _i) in _statements(os.path.join(on, "tree")) if p == pid)
            self.assertEqual(cnt["item_statements"], n, pid)


class GuaranteedCasesItemListChangeTest(unittest.TestCase):
    """A scratch copy of the repository's spec/, items/, schema/ and policy/ with a changed item list; the
    generator runs on it (gen.REPO pointed at the copy for the call)."""

    def setUp(self):
        self.work = helpers.new_tmp()
        self.repo = os.path.join(self.work, "repo")
        for d in ("spec", "items", "schema", "policy"):
            shutil.copytree(os.path.join(helpers.REPO, d), os.path.join(self.repo, d))
        os.makedirs(os.path.join(self.repo, "tests"))
        self.base = self._run("base")

    def tearDown(self):
        shutil.rmtree(self.work, ignore_errors=True)

    def _run(self, name):
        saved = gen.REPO
        gen.REPO = self.repo
        try:
            err = io.StringIO()
            with redirect_stderr(err):
                s = gen.generate(os.path.join(self.repo, "tests", name), 5)
            s["_stderr"] = err.getvalue()
            return s
        finally:
            gen.REPO = saved

    def _edit_item(self, iid, fn):
        idir = os.path.join(self.repo, "items")
        for name in sorted(os.listdir(idir)):
            path = os.path.join(idir, name)
            doc = _load(path)
            for k, it in enumerate(doc["items"]):
                if it["id"] == iid:
                    r = fn(it)
                    if r is None:
                        del doc["items"][k]
                    else:
                        doc["items"][k] = r
                    with open(path, "w", encoding="utf-8", newline="\n") as f:
                        f.write(json.dumps(doc, ensure_ascii=False, indent=2) + "\n")
                    return
        self.fail("item not found: " + iid)

    def _case(self, s, page, kind):
        return [c for c in s["guaranteed_cases"] if c["page"] == page and c["kind"] == kind]

    def _restriction_items(self, page):
        items = _items(self.repo)
        return sorted(i for i, it in items.items() if it.get("page") == page and it.get("restriction"))

    def test_removed_item_moves_the_case_to_the_next_item(self):
        first = self._case(self.base, "index", "restriction-yes")[0]["item"]
        restr = self._restriction_items("index")
        self.assertEqual(first, restr[0])
        self._edit_item(first, lambda it: None)
        s = self._run("after-remove")
        check_missing(self, s["guaranteed_missing"])
        self.assertEqual([self._case(s, "index", k)[0]["item"] for k in ALL_KINDS[:4]], restr[1:5])
        check_tree(self, os.path.join(self.repo, "tests", "after-remove"), s)

    def test_flipped_restriction_moves_the_case_to_the_next_item(self):
        removed = self._case(self.base, "oo", "restriction-removed")[0]["item"]
        restr = self._restriction_items("oo")
        self.assertEqual(removed, restr[3])
        self._edit_item(removed, lambda it: {k: v for k, v in it.items() if k != "restriction"})
        s = self._run("after-flip")
        check_missing(self, s["guaranteed_missing"])
        self.assertEqual(self._case(s, "oo", "restriction-removed")[0]["item"], restr[4])
        check_tree(self, os.path.join(self.repo, "tests", "after-flip"), s)

    def test_case_without_an_item_is_listed_as_missing(self):
        restr = self._restriction_items("stdpou")
        for iid in restr[2:]:
            self._edit_item(iid, lambda it: {k: v for k, v in it.items() if k != "restriction"})
        s = self._run("after-few")
        check_missing(self, s["guaranteed_missing"], [("restriction-partial", "stdpou", "demo-versions"),
                                                      ("restriction-removed", "stdpou", "demo-versions")])
        self.assertEqual([self._case(s, "stdpou", k)[0]["item"] for k in ALL_KINDS[:2]], restr[:2])
        self.assertEqual(self._case(s, "stdpou", "restriction-partial"), [])
        self.assertIn("guaranteed case not placed: restriction-partial on page stdpou", s["_stderr"])
        self.assertIn("guaranteed case not placed: restriction-removed on page stdpou", s["_stderr"])

    def test_no_conforming_item_is_listed_as_missing(self):
        for iid, it in _items(self.repo).items():
            if it.get("conforming"):
                self._edit_item(iid, lambda x: {k: v for k, v in x.items() if k != "conforming"})
        s = self._run("after-conf")
        self.assertEqual(sorted(m["kind"] for m in s["guaranteed_missing"]), sorted(CONFORMING_KINDS))
        self.assertTrue(all(m["page"] is None for m in s["guaranteed_missing"]))
        self.assertEqual([c for c in s["guaranteed_cases"] if c["kind"] in CONFORMING_KINDS], [])


if __name__ == "__main__":
    unittest.main()
