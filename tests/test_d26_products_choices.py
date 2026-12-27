"""Five products added by the owner, and choices for the last behaviour items (2026-11-28):

- abb-automation-builder, plcnext-engineer, machine-expert, fpwin-pro7 and oprex-uacs are products of their own
  (based_on null), with their documentation hosts in policy/source-hosts.json and their ids in the display order,
  so validate prints no product-order note; their answers are not pinned (S75: a contributor may add them);
- the 30 behaviour items that had no choices have choices with other and a criterion in both languages that
  names every choice (since S74 some are yes/no items: YES_NO_LATER); no behaviour item is left without choices;
- a contributor whose answer fits no choice is not refused (other, or notes without value), shown on new items.
"""

import json
import os
import shutil
import unittest

from tests import helpers
from tools.compat.validate import load_tree

NEW_PRODUCTS = ("abb-automation-builder", "fpwin-pro7", "machine-expert", "oprex-uacs", "plcnext-engineer",
                "openplc")  # S67: OpenPLC added by the owner
OLD_PRODUCTS = ("codesys", "gxworks3", "jiecc", "kv-studio", "siemens-step7-tia", "studio5000", "sysmac-studio",
                "twincat3")

LIMIT = ["fixed_limit", "no_fixed_limit", "other"]
INT_TYPES = ["sint", "int", "dint", "lint", "usint", "uint", "udint", "ulint", "any_int", "other"]
SPLIT_TYPES = ["any_int", "fixed_types", "other"]
UPDATE = ["nanosecond", "microsecond", "millisecond", "other"]
# the 30 items of 2026-11-28; nine of them were split later into one item per question (spec/renames.json),
# and the choices keep only values the standard gives or a split of all outcomes
NEW_CHOICES = {
    "common.identifier.max_length": LIMIT,
    "config.task.max_tasks": LIMIT,
    "config.task.interval_resolution": ["finer_than_1ms", "one_ms", "coarser_than_1ms", "other"],
    "expressions.type_conversion.untyped_literal_type": ["integer_division", "real_division", "rejected", "other"],
    "operators.precedence.max_expression_length": LIMIT,
    "statements.case.max_selections": LIMIT,
    "stdfb.counter.pv_max_min.pv_max": ["type_max", "below_type_max", "wraps", "other"],
    "stdfb.counter.pv_max_min.pv_min": ["type_min", "above_type_min", "wraps", "other"],
    "stdfb.timer.variants.time_source_resolution": ["finer_than_1ms", "one_ms", "coarser_than_1ms", "other"],
    "stdfunc.conversion.common.accuracy": ["round_nearest", "truncate", "other"],
    "stdfunc.numeric.common.accuracy": ["correctly_rounded", "not_correctly_rounded", "other"],
    "stdfunc.arithmetic.extensible.max_inputs": LIMIT,
    "stdfunc.time.split.split_date_output_types": SPLIT_TYPES,
    "stdfunc.time.split.split_ldate_output_types": SPLIT_TYPES,
    "stdfunc.time.split.split_tod_output_types": SPLIT_TYPES,
    "stdfunc.time.split.split_ltod_output_types": SPLIT_TYPES,
    "stdfunc.time.split.split_dt_output_types": SPLIT_TYPES,
    "stdfunc.time.split.split_ldt_output_types": SPLIT_TYPES,
    "stdfunc.day_of_week.output_type": INT_TYPES,
    "stdfunc.lower_upper_bound.lower_bound_return_type": INT_TYPES,
    "stdfunc.lower_upper_bound.upper_bound_return_type": INT_TYPES,
    "stdfunc.is_valid.other_types": ["rejected", "accepted", "other"],
    "types.character.char_characters": ["latin1", "other"],
    "types.character.wchar_characters": ["bmp", "other"],
    "types.duration.time_largest_value": ["same_as_ltime", "smaller_than_ltime", "other"],
    "types.duration.time_resolution": ["same_as_ltime", "coarser_than_ltime", "other"],
    "types.date_and_time.date_largest_value": ["same_as_ldate", "smaller_than_ldate", "other"],
    "types.date_and_time.dt_largest_value": ["same_as_ldt", "smaller_than_ldt", "other"],
    "types.date_and_time.tod_resolution": ["same_as_ltod", "coarser_than_ltod", "other"],
    "types.date_and_time.dt_resolution": ["same_as_ldt", "coarser_than_ldt", "other"],
    "types.date_and_time.date_initial_value": ["same_as_ldate", "other"],
    "types.date_and_time.dt_initial_value": ["same_as_ldt", "other"],
    "types.date_and_time.ltod_update_accuracy": UPDATE,
    "types.date_and_time.ldt_update_accuracy": UPDATE,
    "types.string.default_max_length": ["fixed_capacity", "grows", "other"],
    "types.string.string_max_length": LIMIT,
    "types.string.wstring_max_length": LIMIT,
    "types.enum.max_values": LIMIT,
    "types.struct.max_members": LIMIT,
    "types.struct.max_size": LIMIT,
    "types.struct.max_nesting": LIMIT,
    "operators.array_access.max_dimensions": LIMIT,          # the three in types.array until S65
    "operators.array_access.max_elements": LIMIT,
    "operators.array_access.max_index_range": LIMIT,
    "variables.var.max_variables": LIMIT,
    "variables.at.address_numbering": ["simple", "hierarchical", "both", "other"],
}
# S74: items of NEW_CHOICES that became yes/no feature items, each asserting one outcome (s74-log-A): id ->
# (phrase of criterion, phrase of criterion_en)
YES_NO_LATER = {
    "stdfunc.is_valid.other_types": ("is_valid(i) と書いてビルドが通る", "is_valid(i) with i a lint variable"),
    "types.character.char_characters": ("コードポイント 0〜255（Latin-1）である", "A char holds the code points 0 to 255"),
    "types.character.wchar_characters": ("コードポイント 0〜65535（基本多言語面）である",
                                         "A wchar holds the code points 0 to 65535"),
}

# the phrases docs/judging.md gives a meaning to; none of them fits an item left to the implementer
JUDGING_PHRASES_EN = ("in the product's syntax", "is rejected", "is an error")
JUDGING_PHRASES_JA = ("製品の書き方で", "拒否される", "エラーになる")


def _copy_repo_tree(tmp):
    tree = os.path.join(tmp, "tree")
    for d in ("items", "spec", "products", "policy", "schema"):
        shutil.copytree(os.path.join(helpers.REPO, d), os.path.join(tree, d))
    return tree


class NewProductsTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.tree, cls.findings = load_tree(helpers.REPO)
        cls.hosts = helpers.load(os.path.join(helpers.REPO, "policy", "source-hosts.json"))["products"]
        cls.order = helpers.load(os.path.join(helpers.REPO, "policy", "display.json"))["product_order"]

    def test_repository_is_valid(self):
        self.assertEqual(self.findings, [])

    def test_every_product_file_is_a_product(self):
        # S75: a contributor may add or delete a product (merged automatically), so the list is not pinned; every
        # file of products/ is loaded as a product
        names = sorted(n[:-5] for n in os.listdir(os.path.join(helpers.REPO, "products")) if n.endswith(".json"))
        self.assertEqual(sorted(self.tree.products), names)

    def test_new_products_stand_alone(self):
        # S75: answers of these products (support/<pid>/) are not pinned any more: a contributor may add them
        for pid in NEW_PRODUCTS:
            with self.subTest(product=pid):
                if pid not in self.tree.products:
                    continue                    # deleted by a submission; nothing to check
                doc = helpers.load(os.path.join(helpers.REPO, "products", pid + ".json"))
                self.assertEqual(doc["id"], pid)
                self.assertIn("based_on", doc)
                self.assertIsNone(doc["based_on"])
                self.assertTrue(self.hosts.get(pid))

    def test_display_order_places_every_product(self):
        self.assertEqual(sorted(self.order["first"] + self.order["last"]), sorted(NEW_PRODUCTS + OLD_PRODUCTS))
        # D39: first is in the alphabetical order of short_name (tests/test_d39_repository_texts.py), so the new
        # products are among the others, not after them
        self.assertTrue(set(NEW_PRODUCTS) <= set(self.order["first"]))
        self.assertEqual(self.order["last"], [])        # S119: no product has a place of its own

    def test_validate_prints_no_note(self):
        code, res, err = helpers.run_cli_json("validate", helpers.REPO)
        self.assertEqual((code, res["findings"]), (0, []))
        self.assertEqual([ln for ln in err.splitlines() if ln.startswith("note: ")], [], err)

    def test_forms_list_the_new_products(self):
        code, out, err = helpers.run_cli("forms", "--check")
        self.assertEqual((code, json.loads(out)), (0, {"different": []}), err)
        with open(os.path.join(helpers.REPO, ".github", "ISSUE_TEMPLATE", "support.yml"), encoding="utf-8") as f:
            text = f.read()
        for pid in NEW_PRODUCTS:
            self.assertIn(pid, text)


class LastBehaviourChoicesTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.tree, cls.findings = load_tree(helpers.REPO)

    def test_no_behaviour_item_without_choices(self):
        rest = sorted(i for i, it in self.tree.items.items() if it["kind"] == "behavior" and not it.get("choices"))
        self.assertEqual(rest, [])

    def test_choices_and_criteria(self):
        self.assertEqual(len(NEW_CHOICES), 46)
        for iid, choices in NEW_CHOICES.items():
            with self.subTest(item=iid):
                it = self.tree.items[iid]
                self.assertIn("other", choices)
                self.assertNotIn("conforming", it)
                if iid in YES_NO_LATER:
                    # S119: the characters of char and wchar are fixed by IEC 61131-3
                    basis = "standard" if iid.startswith("types.character.") else "implementer_specific"
                    self.assertEqual((it["kind"], it["basis"], it.get("choices")), ("feature", basis, None))
                    self.assertIn(YES_NO_LATER[iid][0], it["criterion"])
                    self.assertIn(YES_NO_LATER[iid][1], it["criterion_en"])
                    continue
                self.assertEqual((it["kind"], it["basis"], it["choices"]), ("behavior", "implementer_specific",
                                                                            choices))
                for key in ("criterion", "criterion_en"):
                    self.assertLessEqual(len(it[key]), 200)
                    for c in choices:
                        self.assertIn(c, it[key])
                for phrase in JUDGING_PHRASES_EN:
                    self.assertNotIn(phrase, it["criterion_en"].lower())
                for phrase in JUDGING_PHRASES_JA:
                    self.assertNotIn(phrase, it["criterion"])

    def test_is_valid_asks_a_type_without_implicit_conversion_to_real(self):
        # int converts implicitly to real (a conforming product would build is_valid on it); lint converts
        # neither to real nor to lreal, so only an extension accepts it
        it = self.tree.items["stdfunc.is_valid.other_types"]
        self.assertIn("i a lint variable", it["criterion_en"])
        self.assertIn("lint 型", it["criterion"])
        self.assertNotRegex(it["criterion_en"], r"\bint\b")

    def test_no_choice_fits_is_never_blocked(self):
        tmp = helpers.new_tmp()
        try:
            tree = _copy_repo_tree(tmp)
            sdir = os.path.join(tree, "support", "oprex-uacs")
            os.makedirs(sdir)
            path = os.path.join(sdir, "types.json")
            src = {"s1": {"type": "tested", "version_tested": "R1.01", "method": "Declared string[n] with growing n"}}
            iid = "types.string.string_max_length"
            for st, want in (({"value": "fixed_limit", "notes": "n up to 255", "src": [{"ref": "s1"}]}, []),
                             ({"value": "other", "notes": "The limit depends on the memory card.",
                               "src": [{"ref": "s1"}]}, []),
                             ({"notes": "Larger values build but are cut at run time.", "src": [{"ref": "s1"}]}, []),
                             ({"value": "255", "src": [{"ref": "s1"}]}, ["value-not-in-choices"])):
                with self.subTest(statement=st):
                    helpers.save(path, {"product": "oprex-uacs", "area": "types", "sources": src,
                                        "statements": {iid: st}})
                    self.assertEqual([f.code for f in load_tree(tree)[1]], want)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
