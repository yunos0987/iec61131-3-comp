"""The demo-data generator (tests/gen_demo_fixture.py).

The generator is deterministic; its tree (real items and rows, fictitious demo-* products)
passes validate and build with the unchanged tools; the build shows every state the site
distinguishes; the hostile variant validates; the output stays inside tests/; the
repository's products/ and support/ never get demo content."""

import json
import os
import shutil
import unittest

from tests import gen_demo_fixture, helpers


def _files(root):
    out = {}
    for base, _dirs, files in os.walk(root):
        for name in files:
            p = os.path.join(base, name)
            with open(p, "rb") as f:
                out[os.path.relpath(p, root).replace(os.sep, "/")] = f.read()
    return out


def _load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


class DemoGeneratorTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = helpers.new_tmp()
        cls.out = os.path.join(cls.work, "demo5")
        cls.summary = gen_demo_fixture.generate(cls.out, 5)
        cls.pages = gen_demo_fixture.build_and_export(cls.out)
        cls.ov = _load(os.path.join(cls.out, "dist", "v1", "overview.json"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.work, ignore_errors=True)

    def test_generation_is_deterministic(self):
        again = os.path.join(self.work, "again")
        gen_demo_fixture.generate(again, 5)
        a, b = _files(self.out), _files(again)
        for k in [k for k in a if k.startswith(("dist/", "snapshot/"))]:
            del a[k]
        self.assertEqual(sorted(a), sorted(b))
        self.assertEqual([k for k in a if a[k] != b[k]], [])

    def test_named_products_do_not_depend_on_the_product_count(self):
        big = os.path.join(self.work, "demo7")
        gen_demo_fixture.generate(big, 7)
        a = _files(os.path.join(self.out, "tree", "support"))
        b = _files(os.path.join(big, "tree", "support"))
        self.assertEqual({k: v for k, v in b.items() if not k.startswith("demo-p")}, a)

    def test_products_are_fictitious_and_under_reserved_hosts(self):
        self.assertEqual(self.summary["products"], gen_demo_fixture.NAMED)
        hosts = _load(os.path.join(self.out, "tree", "policy", "source-hosts.json"))["products"]
        for pid in self.summary["products"]:
            self.assertTrue(pid.startswith("demo-"), pid)
            p = _load(os.path.join(self.out, "tree", "products", pid + ".json"))
            self.assertTrue(p["vendor"].startswith("Demo Vendor "), p["vendor"])
            self.assertTrue(p["name"].startswith("Demo Studio "), p["name"])
            for h in hosts[pid]:
                self.assertTrue(h["host"].endswith(".example"), h["host"])

    def test_build_marks_every_state_the_site_distinguishes(self):
        self.assertEqual(self.pages, ["index", "oo", "stdpou"])
        prods = {p["id"]: p for p in self.ov["products"]}
        insufficient = sorted(pid for pid, p in prods.items()
                              if p["variants"][p["default_variant"]]["totals"]["data_insufficient"])
        self.assertEqual(insufficient, ["demo-sparse"])
        # demo-full answers almost every row that an item refers to (the rows that no item refers to stay unknown:
        # the row statements of _rows.json take no part)
        unreferenced = set(self.ov["unreferenced_rows"]["off_page"]) | set(self.ov["unreferenced_rows"]["other"])
        referenced = [r for r in self.ov["rows"] if r["in_denominator"] and r["id"] not in unreferenced]
        known = [r for r in referenced if r["status"]["demo-full"]["std"]["state"] != "unknown"]
        self.assertGreater(len(known) / len(referenced), 0.9)
        mixed = prods["demo-mixed"]["variants"]["default"]["totals"]
        self.assertGreater(mixed["partial"] + mixed["no"], mixed["yes"])
        # empty versions: latest_version null (dist-v1)
        self.assertIsNone(prods["demo-sparse"]["latest_version"])
        # variants that differ
        v = prods["demo-variants"]["variants"]
        self.assertNotEqual(v["large"]["totals"]["yes"], v["compact"]["totals"]["yes"])
        # no conflict or unreviewed mark on a row status (an item answer decides its row; the unreviewed mark of a
        # row came only from a row statement, which takes no part); unreviewed statements are counted per product
        marks = [(r["id"], pid, k) for r in self.ov["rows"] for pid, m in r["status"].items()
                 for s in m.values() for k in ("conflict", "unreviewed") if s.get(k)]
        self.assertEqual(marks, [])
        self.assertGreater(prods["demo-mixed"]["unreviewed_statements"], 0)
        self.assertTrue(prods["demo-sparse"]["unreviewed"])
        # the rows that no item refers to (all the SFC step rows among them) are unknown for every product,
        # although demo-full and demo-versions have row statements for them
        steps = [r for r in self.ov["rows"] if r["id"] in gen_demo_fixture.STEP_ROWS]
        self.assertEqual(len(steps), len(gen_demo_fixture.STEP_ROWS))
        self.assertTrue(set(r["id"] for r in steps) <= unreferenced)
        for r in self.ov["rows"]:
            if r["id"] in unreferenced:
                for pid, m in r["status"].items():
                    self.assertEqual({s["state"] for s in m.values()}, {"unknown"}, (r["id"], pid))

    def test_statements_cover_every_kind_the_site_draws(self):
        kinds = set()
        tree = os.path.join(self.out, "tree")
        choices = {}
        for name in os.listdir(os.path.join(tree, "items")):
            for it in _load(os.path.join(tree, "items", name))["items"]:
                choices[it["id"]] = it.get("choices")
        for base, _dirs, files in os.walk(os.path.join(tree, "support")):
            for name in files:
                doc = _load(os.path.join(base, name))
                for s in doc["sources"].values():
                    kinds.add("source:" + s["type"])
                for iid, st in doc.get("statements", doc.get("rows", {})).items():
                    for e in (st if isinstance(st, list) else [st]):
                        for k in ("notes", "conditions", "version_added", "version_removed", "alt_name"):
                            if k in e:
                                kinds.add(k)
                        if isinstance(st, list):
                            kinds.add("variants")
                        if "value" in e:
                            kinds.add("value:choices" if choices.get(iid) else "value:free")
                        elif "status" not in e:
                            kinds.add("behavior:notes")
        for k in ("source:manual", "source:vendor_statement", "source:tested", "notes", "conditions",
                  "version_added", "version_removed", "alt_name", "variants", "value:choices",
                  "behavior:notes"):
            self.assertIn(k, kinds)
        # every behaviour item of the repository has choices now, so the demo has no value outside a list
        self.assertNotIn("value:free", kinds)

    def test_snapshot_holds_every_page_the_overview_and_the_demo_hosts(self):
        snap = os.path.join(self.out, "snapshot")
        names = sorted(os.listdir(snap))
        for page in self.pages:
            self.assertIn(page + ".summary.js", names)
            self.assertTrue(os.path.isdir(os.path.join(snap, page)))
        self.assertIn("overview.js", names)
        with open(os.path.join(snap, "demo-hosts.js"), encoding="ascii") as f:
            text = f.read()
        self.assertTrue(text.startswith("globalThis.iecCompatDemoHosts = {") and text.endswith("};\n"))
        doc = json.loads(text[len("globalThis.iecCompatDemoHosts = "):-2])
        self.assertEqual(sorted(doc["products"]), sorted(self.summary["products"]))

    def test_hostile_variant_validates(self):
        out = os.path.join(self.work, "hostile")
        gen_demo_fixture.generate(out, 5, hostile_strings=True)
        code, res, _ = helpers.run_cli_json("validate", os.path.join(out, "tree"))
        self.assertEqual((code, res["findings"]), (0, []))
        p = _load(os.path.join(out, "tree", "products", "demo-full.json"))
        self.assertEqual(p["vendor"], gen_demo_fixture.PAYLOAD)
        self.assertEqual(p["short_name"], gen_demo_fixture.SHORT_PAYLOAD)

    def test_output_outside_tests_is_refused(self):
        outside = helpers.new_tmp(outside_tests=True)
        try:
            with self.assertRaises(SystemExit):
                gen_demo_fixture.generate(os.path.join(outside, "x"), 5)
            self.assertFalse(os.path.exists(os.path.join(outside, "x")))
        finally:
            shutil.rmtree(outside, ignore_errors=True)

    def test_repository_products_and_support_have_no_demo_content(self):
        for d in ("products", "support"):
            p = os.path.join(helpers.REPO, d)
            names = os.listdir(p) if os.path.isdir(p) else []
            self.assertEqual([n for n in names if n.startswith("demo-")], [], d)


if __name__ == "__main__":
    unittest.main()
