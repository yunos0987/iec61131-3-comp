"""One test per derivation case of tools/compat/derive.py. The cases are numbered D1..D16 in this file
only: the docstring of each test states its case (D1..D5 a statement, D6..D13 a row from its items, D14..D15
the row statements of support/<product>/_rows.json take no part, D16 a mirror row). The expected value of each
test is the effective, derived or row state of that case (yes = 対応, partial = 一部, no = 非対応, unknown = 不明)."""

import json
import os
import unittest
from unittest import mock

from tests import helpers
from tools.compat import derive
from tools.compat.derive import (AT_LEAST_PARTIAL, AT_MOST_PARTIAL, Derived, aspect_row, combine, row_result,
                                 statement_state)
from tools.compat.validate import load_tree

VERSIONS = ["V1", "V2", "V3"]
SOURCES = {"s1": {"type": "manual", "url": "https://docs.demo-alpha.example/manual/a"},
           "s2": {"type": "tested", "version_tested": "V3", "method": "m"}}


def st(status, **kw):
    e = {"status": status, "src": [{"ref": kw.pop("ref", "s1")}]}
    e.update(kw)
    return e


class DerivationTableTest(unittest.TestCase):
    # ---- effective state of one statement --------------------------------
    def test_D1_no_statement_for_variant_is_unknown(self):
        """D1: no statement covers V (none at all, or V missing from the array) -> unknown."""
        self.assertEqual(statement_state(None, "std", SOURCES, VERSIONS).state, "unknown")
        arr = [st("yes", variants=["lite"])]
        self.assertEqual(statement_state(arr, "std", SOURCES, VERSIONS).state, "unknown")
        self.assertEqual(statement_state(arr, "lite", SOURCES, VERSIONS).state, "yes")

    def test_D2_status_without_version_removed_is_kept(self):
        """D2: status yes / partial / no and no version_removed -> unchanged."""
        for s in ("yes", "partial", "no"):
            self.assertEqual(statement_state(st(s), "std", SOURCES, VERSIONS).state, s)

    def test_D3_version_removed_at_or_before_latest_is_no(self):
        """D3: version_removed at or before the latest version L -> no."""
        self.assertEqual(statement_state(st("yes", version_removed="V2"), "std", SOURCES, VERSIONS).state, "no")
        self.assertEqual(statement_state(st("yes", version_removed="V3"), "std", SOURCES, VERSIONS).state, "no")
        self.assertEqual(statement_state(st("partial", version_removed="≤V2"), "std", SOURCES,
                                         VERSIONS).state, "no")

    def test_D4_conditions_do_not_change_the_state(self):
        """D4: conditions present -> state unchanged (a note is shown)."""
        s = statement_state(st("yes", conditions=[{"type": "licence", "value": "OOP option"}]), "std", SOURCES,
                            VERSIONS)
        self.assertEqual((s.state, s.conditions), ("yes", True))

    def test_D5_only_disabled_source_types_is_unknown(self):
        """D5: only sources of a type that policy disabled -> unknown."""
        s = statement_state(st("no", ref="s2"), "std", SOURCES, VERSIONS, disabled_types=("tested",))
        self.assertEqual(s.state, "unknown")
        both = {"status": "no", "src": [{"ref": "s1"}, {"ref": "s2"}]}
        self.assertEqual(statement_state(both, "std", SOURCES, VERSIONS, disabled_types=("tested",)).state, "no")

    # ---- state derived from the items of a row or aspect ------------------
    def test_D6_no_referring_item_is_unknown(self):
        """D6: no item refers to the row -> unknown."""
        self.assertEqual(combine([]), Derived("unknown"))

    def test_D7_all_yes_is_yes(self):
        """D7: all yes -> yes."""
        self.assertEqual(combine(["yes", "yes"]), Derived("yes"))

    def test_D8_all_no_is_no(self):
        """D8: all no -> no."""
        self.assertEqual(combine(["no", "no"]), Derived("no"))

    def test_D9_unknown_with_partial_or_no_is_unknown_at_most_partial(self):
        """D9: contains unknown and a known partial or no -> unknown (at most partial)."""
        self.assertEqual(combine(["unknown", "partial"]), Derived("unknown", AT_MOST_PARTIAL))
        self.assertEqual(combine(["yes", "unknown", "no"]), Derived("unknown", AT_MOST_PARTIAL))

    def test_D10_unknown_with_only_yes_or_nothing_known_is_unknown(self):
        """D10: contains unknown, known ones all yes (or none known) -> unknown."""
        self.assertEqual(combine(["unknown", "yes"]), Derived("unknown"))
        self.assertEqual(combine(["unknown", "unknown"]), Derived("unknown"))

    def test_D11_no_unknown_and_mixed_is_partial(self):
        """D11: no unknown, and neither D7 nor D8 -> partial."""
        self.assertEqual(combine(["yes", "no"]), Derived("partial"))
        self.assertEqual(combine(["partial"]), Derived("partial"))
        self.assertEqual(combine(["yes", "partial"]), Derived("partial"))

    # ---- row state ----------------------------------------------------------
    def test_D12_row_without_aspects_uses_D6_to_D11(self):
        """D12: row without aspects -> the result of D6..D11."""
        for states in ([], ["yes"], ["no"], ["unknown", "no"], ["unknown", "yes"], ["yes", "no"]):
            d = combine(states)
            r = row_result(d)
            self.assertEqual((r.state, r.bound, r.basis), (d.state, d.bound, "items"))

    def test_D13_row_with_aspects(self):
        """D13: any aspect yes -> yes; else any aspect unknown -> unknown (marked at least partial
        when the best known aspect is partial); else the best known state."""
        self.assertEqual(aspect_row({"n": Derived("no"), "s": Derived("yes")}), Derived("yes"))
        self.assertEqual(aspect_row({"n": Derived("no"), "s": Derived("unknown")}), Derived("unknown"))
        self.assertEqual(aspect_row({"n": Derived("partial"), "s": Derived("unknown")}),
                         Derived("unknown", AT_LEAST_PARTIAL))
        self.assertEqual(aspect_row({"n": Derived("partial"), "s": Derived("unknown", AT_MOST_PARTIAL)}),
                         Derived("unknown", AT_LEAST_PARTIAL))
        self.assertEqual(aspect_row({"n": Derived("partial"), "s": Derived("no")}), Derived("partial"))
        self.assertEqual(aspect_row({"n": Derived("no"), "s": Derived("no")}), Derived("no"))

    def test_D14_row_result_takes_only_the_derived_state(self):
        """D14: the row state is the state derived from the item states (D6..D13), with basis items; it is never
        marked as a conflict (RowResult has no such mark) and takes no row statement."""
        self.assertEqual(row_result(Derived("no")), derive.RowResult("no", None, "items"))
        self.assertEqual(row_result(Derived("unknown", AT_MOST_PARTIAL)),
                         derive.RowResult("unknown", AT_MOST_PARTIAL, "items"))
        self.assertEqual(row_result(Derived("unknown", AT_LEAST_PARTIAL)),
                         derive.RowResult("unknown", AT_LEAST_PARTIAL, "items"))
        self.assertFalse(hasattr(row_result(Derived("no")), "conflict"))
        self.assertFalse(hasattr(row_result(Derived("no")), "from_table"))

    def test_D15_row_statements_take_no_part(self):
        """D15: a row statement in support/<product>/_rows.json changes no item state and no row state: the states
        with the row statements of demo-alpha and of demo-beta (agreeing with, differing from and missing the item
        answers, on rows with and without answered items) equal the states of the same tree with no row
        statement at all, for every product and variant."""
        tree_dir = helpers.materialize("valid")
        try:
            plain_tree, findings = load_tree(tree_dir)
            self.assertEqual(findings, [])
            plain_tree.row_statements = {}
            plain = derive.effective_states(plain_tree)
            helpers.save(os.path.join(tree_dir, "support", "demo-beta", "_rows.json"), {
                "product": "demo-beta",
                "sources": {"s1": {"type": "vendor_statement", "url": "https://docs.demo-beta.example/plc/list.html"}},
                "rows": {"demo.lit.form_one": {"status": "yes", "src": [{"ref": "s1"}]},
                         "demo.mirror.form_one": {"status": "yes", "src": [{"ref": "s1"}]},
                         "demo.lit.function_two_forms": {"status": "no", "src": [{"ref": "s1"}]},
                         "demo.mirror.symbol": {"status": "no", "src": [{"ref": "s1"}]},
                         "demo.lit.old_form": {"status": "partial", "notes": "n", "src": [{"ref": "s1"}]}}})
            tree, findings = load_tree(tree_dir)
            self.assertEqual(findings, [])
            self.assertTrue(tree.row_statements.get("demo-beta"))
            self.assertTrue(tree.row_statements.get("demo-alpha"))
            self.assertEqual(derive.effective_states(tree), plain)
            beta = plain["demo-beta"]["default"]
            # alpha.lit.one is answered no; the items without an answer stay unknown, their rows too
            self.assertEqual((beta["items"]["alpha.lit.one"].state, beta["items"]["alpha.lit.one"].reason),
                             ("no", "stated"))
            for iid in ("alpha.func.name_form", "alpha.func.symbol_form", "beta.obj.make", "alpha.lit.overflow"):
                self.assertEqual(beta["items"][iid].state, "unknown", iid)
            self.assertEqual(beta["rows"]["demo.lit.function_two_forms"], derive.RowResult("unknown", None, "items"))
            self.assertEqual(beta["rows"]["demo.lit.old_form"].basis, "items")
        finally:
            helpers.cleanup(tree_dir)

    def test_D16_mirror_row_is_derived_not_copied(self):
        """D16: a row with mirror_of is not copied from its original; it is derived from its own items
        with the same rules, and both rows count in the denominator. alpha.lit.one (rows demo.lit.form_one and its mirror
        demo.mirror.form_one) is answered for lite only, so in std both rows are unknown (a row statement no of demo.lit.form_one changes
        nothing); in lite the item answer yes decides both rows."""
        tree_dir = helpers.materialize("valid")
        try:
            helpers.json_set(os.path.join(tree_dir, "support", "demo-alpha", "_rows.json"), "/rows/demo.lit.form_one",
                             {"status": "no", "src": [{"ref": "s1"}]})
            helpers.json_set(os.path.join(tree_dir, "support", "demo-alpha", "alpha.json"),
                             "/statements/alpha.lit.one/variants", ["lite"])
            tree, findings = load_tree(tree_dir)
            self.assertEqual(findings, [])
            states = derive.effective_states(tree)
            rows = states["demo-alpha"]["std"]["rows"]
            self.assertEqual(tree.rows["demo.mirror.form_one"]["mirror_of"], {"row": "demo.lit.form_one"})
            self.assertEqual((rows["demo.lit.form_one"].state, rows["demo.lit.form_one"].basis), ("unknown", "items"))
            self.assertEqual((rows["demo.mirror.form_one"].state, rows["demo.mirror.form_one"].basis), ("unknown", "items"))
            lite = states["demo-alpha"]["lite"]["rows"]
            self.assertEqual((lite["demo.lit.form_one"].state, lite["demo.lit.form_one"].basis), ("yes", "items"))
            self.assertEqual((lite["demo.mirror.form_one"].state, lite["demo.mirror.form_one"].basis), ("yes", "items"))
            denom = [r for r in tree.row_order if tree.rows[r]["state"] in tree.compliance["denominator_states"]]
            self.assertIn("demo.lit.form_one", denom)
            self.assertIn("demo.mirror.form_one", denom)
        finally:
            helpers.cleanup(tree_dir)

class NoLoopTest(unittest.TestCase):
    """effective_states on the valid corpus: no row state feeds an item state, and the effective-state command
    writes no field of the removed row statement path."""

    def setUp(self):
        self.tree_dir = helpers.materialize("valid")

    def tearDown(self):
        helpers.cleanup(self.tree_dir)

    def test_no_row_state_feeds_an_item_state(self):
        """No loop: with every row state replaced (row_result patched to give unknown for every row), every item
        state of every product and variant is the same, and each equals the state computed from the item
        statement alone (statement_state)."""
        tree, findings = load_tree(self.tree_dir)
        self.assertEqual(findings, [])
        plain = derive.effective_states(tree)
        forced = derive.RowResult("unknown", None, "items")
        with mock.patch.object(derive, "row_result", lambda *a, **k: forced):
            patched = derive.effective_states(tree)
        for pid, per in plain.items():
            for v, d in per.items():
                self.assertTrue(all(r == forced for r in patched[pid][v]["rows"].values()), (pid, v))
                self.assertEqual(patched[pid][v]["items"], d["items"], (pid, v))
                versions = [x["id"] for x in tree.products[pid]["versions"]]
                for iid in tree.item_order:
                    rec = tree.statements.get(pid, {}).get(iid)
                    want = statement_state(rec["statement"] if rec else None, v, rec["sources"] if rec else {},
                                           versions)
                    self.assertEqual(d["items"][iid], want, (pid, v, iid))

    def test_effective_state_json_has_no_row_statement_fields(self):
        code, out, err = helpers.run_cli("effective-state", "--tree", self.tree_dir, "--format", "json")
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        for pid, per in data.items():
            for v, d in per.items():
                for iid, o in d["items"].items():
                    self.assertNotIn("rows", o, (pid, v, iid))
                    self.assertNotEqual(o["reason"], "row_statement", (pid, v, iid))
                for rid, o in d["rows"].items():
                    self.assertEqual(o["basis"], "items", (pid, v, rid))
                    self.assertNotIn("from_table", o, (pid, v, rid))
        self.assertEqual(data["demo-beta"]["default"]["items"]["alpha.lit.one"], {"state": "no", "reason": "stated"})


class WholeTreeDerivationTest(unittest.TestCase):
    """The valid corpus through effective_states (aspect rows, an item answer against a row statement, removed,
    unreferenced rows, disabled sources)."""

    @classmethod
    def setUpClass(cls):
        cls.tree_dir = helpers.materialize("valid")
        cls.tree, findings = load_tree(cls.tree_dir)
        assert findings == [], findings
        cls.states = derive.effective_states(cls.tree)

    @classmethod
    def tearDownClass(cls):
        helpers.cleanup(cls.tree_dir)

    def test_aspect_row_symbol_form_yes(self):
        r = self.states["demo-alpha"]["std"]["rows"]["demo.lit.function_two_forms"]
        self.assertEqual(r.state, "yes")

    def test_item_answer_decides_the_row_against_the_row_statement(self):
        """The row alpha.lit.two: demo-alpha's row statement says yes; the item alpha.lit.two is answered no in lite and
        yes in std."""
        self.assertEqual(self.states["demo-alpha"]["lite"]["rows"]["alpha.lit.two"], derive.RowResult("no", None, "items"))
        self.assertEqual(self.states["demo-alpha"]["std"]["rows"]["alpha.lit.two"], derive.RowResult("yes", None, "items"))
        # demo.sfc.step: no item refers to it; its row statement takes no part, so the row is unknown
        self.assertEqual(self.states["demo-alpha"]["std"]["rows"]["demo.sfc.step"],
                         derive.RowResult("unknown", None, "items"))

    def test_removed_counts_as_no(self):
        self.assertEqual(self.states["demo-alpha"]["std"]["items"]["alpha.lit.old"].state, "no")

    def test_disabled_tested_policy(self):
        self.tree.policy["compliance"] = dict(self.tree.compliance, accept_tested=False)
        try:
            states = derive.effective_states(self.tree)
        finally:
            self.tree.policy["compliance"] = dict(self.tree.compliance, accept_tested=True)
        self.assertEqual(states["demo-beta"]["default"]["items"]["alpha.lit.one"].state, "unknown")
        self.assertEqual(states["demo-beta"]["default"]["rows"]["demo.lit.form_one"].state, "unknown")


if __name__ == "__main__":
    unittest.main()
