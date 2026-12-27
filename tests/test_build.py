"""build, effective-state and manifest-urls through the command line entry point."""

import os
import re
import shutil
import unittest

from tests import helpers
from tools.compat.manifest_urls import ManifestError, manifest_urls
from tools.compat.validate import load_tree

TIME = "2026-11-18T00:00:00Z"
COMMIT = "0123456789abcdef0123456789abcdef01234567"


def overlay(tree, src_dir):
    for base, _dirs, files in os.walk(src_dir):
        for name in files:
            src = os.path.join(base, name)
            dst = os.path.join(tree, os.path.relpath(src, src_dir))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copyfile(src, dst)


def section(out, page, key):
    return helpers.load(os.path.join(out, "v1", "sections", page, key + ".json"))


def merged_support(out, page):
    """product id -> item id -> statement over all section files of a page."""
    summary = helpers.load(os.path.join(out, "v1", "pages", page + ".json"))
    support, sources = {}, {}
    for key in summary["sections"]:
        s = section(out, page, key)
        for pid, stmts in s["support"].items():
            support.setdefault(pid, {}).update(stmts)
        for pid, srcs in s["sources"].items():
            sources.setdefault(pid, {}).update(srcs)
    return support, sources


def build(tree, reviewed, out, *extra):
    args = ["build", "--tree", tree, "--out", out, "--generated-at", TIME, "--source-commit", COMMIT]
    if reviewed is not None:
        args += ["--reviewed-tree", reviewed]
    return helpers.run_cli_json(*(args + list(extra)))


class BuildGateTest(unittest.TestCase):
    def setUp(self):
        self.tree = helpers.materialize("valid")
        self.tmp = os.path.dirname(self.tree)
        self.out = os.path.join(self.tmp, "out")
        self.reviewed = os.path.join(self.tmp, "reviewed")
        shutil.copytree(self.tree, self.reviewed)

    def tearDown(self):
        helpers.cleanup(self.tree)

    def test_C4_two_changes_valid_alone_fail_together_and_write_nothing(self):
        pair = os.path.join(helpers.FIXTURES, "pairs", "dup-item")
        code, out, _ = build(self.tree, self.reviewed, self.out)
        self.assertEqual(code, 0, out)
        before = helpers.snapshot_dir(self.out)
        for change in ("change-a", "change-b"):
            alone = os.path.join(self.tmp, "alone-" + change)
            shutil.copytree(self.tree, alone)
            overlay(alone, os.path.join(pair, change))
            code, res, _ = helpers.run_cli_json("validate", alone)
            self.assertEqual((code, res["findings"]), (0, []), change)
            code, res, _ = build(alone, self.reviewed, os.path.join(self.tmp, "out-" + change))
            self.assertEqual(code, 0, res)
        overlay(self.tree, os.path.join(pair, "change-a"))
        overlay(self.tree, os.path.join(pair, "change-b"))
        code, res, _ = build(self.tree, self.reviewed, self.out)
        self.assertEqual(code, 1)
        codes = [f["code"] for f in res["findings"]]
        self.assertIn("id-duplicate", codes)
        self.assertIn("build-validation-failed", codes)
        self.assertEqual(helpers.snapshot_dir(self.out), before)

    def test_C5_missing_reviewed_tree_is_a_fixed_reason_code(self):
        code, res, _ = build(self.tree, None, self.out)
        self.assertEqual(code, 1)
        self.assertEqual([f["code"] for f in res["findings"]], ["build-reviewed-tree-missing"])
        self.assertFalse(os.path.exists(self.out))
        code, res, _ = build(self.tree, os.path.join(self.tmp, "no-such-dir"), self.out)
        self.assertEqual([f["code"] for f in res["findings"]], ["build-reviewed-tree-missing"])

    def test_C5_changed_statements_carry_unreviewed_and_are_counted(self):
        sup = os.path.join(self.tree, "support", "demo-alpha", "alpha.json")
        helpers.json_set(sup, "/statements/alpha.lit.one/status", "partial")
        helpers.json_set(sup, "/statements/alpha.lit.one/notes", "一部だけ")
        helpers.json_set(os.path.join(self.tree, "support", "demo-beta", "alpha.json"),
                         "/statements/alpha.func.symbol_form", {"status": "yes", "src": [{"ref": "s1"}]})
        helpers.json_set(os.path.join(self.tree, "support", "demo-alpha", "_rows.json"), "/sources/s1/title",
                         "Demo conformance list, second issue")
        code, res, _ = build(self.tree, self.reviewed, self.out)
        self.assertEqual(code, 0, res)
        support, _ = merged_support(self.out, "index")
        alpha = support["demo-alpha"]
        self.assertTrue(alpha["alpha.lit.one"]["unreviewed"])
        self.assertFalse(alpha["alpha.lit.two"]["unreviewed"])
        self.assertTrue(support["demo-beta"]["alpha.func.symbol_form"]["unreviewed"])
        self.assertFalse(support["demo-beta"]["alpha.lit.one"]["unreviewed"])
        self.assertTrue(section(self.out, "index", "alpha.func")["support"]["demo-beta"]
                        ["alpha.func.symbol_form"]["unreviewed"])
        ov = helpers.load(os.path.join(self.out, "v1", "overview.json"))
        counts = {p["id"]: p["unreviewed_statements"] for p in ov["products"]}
        # demo-alpha: alpha.lit.one changed; both row statements cite the changed source s1, and since D47
        # review.count leaves them out (they take no part in any state and are not published)
        self.assertEqual(counts, {"demo-alpha": 1, "demo-beta": 1})
        row = [r for r in ov["rows"] if r["id"] == "demo.sfc.step"][0]
        self.assertEqual(row["status"]["demo-alpha"]["std"], {"state": "unknown", "basis": "items"})

    def test_C5_unchanged_tree_has_nothing_unreviewed(self):
        code, res, _ = build(self.tree, self.reviewed, self.out)
        self.assertEqual(code, 0, res)
        ov = helpers.load(os.path.join(self.out, "v1", "overview.json"))
        self.assertEqual([p["unreviewed_statements"] for p in ov["products"]], [0, 0])
        self.assertEqual([p["unreviewed"] for p in ov["products"]], [False, False])

    def test_removed_statement_counted(self):
        helpers.json_remove(os.path.join(self.tree, "support", "demo-beta", "alpha.json"),
                            "/statements/alpha.lit.two")
        code, res, _ = build(self.tree, self.reviewed, self.out)
        self.assertEqual(code, 0, res)
        ov = helpers.load(os.path.join(self.out, "v1", "overview.json"))
        self.assertEqual({p["id"]: p["unreviewed_removed"] for p in ov["products"]},
                         {"demo-alpha": 0, "demo-beta": 1})

    def test_tested_switched_off_hides_tested_only_entries(self):
        """With accept_tested false, tested-only statements still validate but are left
        out of derivation and display."""
        helpers.json_set(os.path.join(self.tree, "policy", "compliance.json"), "/accept_tested", False)
        code, res, _ = build(self.tree, self.reviewed, self.out)
        self.assertEqual(code, 0, res)
        support, sources = merged_support(self.out, "index")
        self.assertEqual(support["demo-beta"], {})
        self.assertEqual(sources["demo-beta"], {})
        two = support["demo-alpha"]["alpha.lit.two"]
        self.assertEqual([e["variants"] for e in two["entries"]], [["std"]])
        # lite: its only item entry cites a tested source and is left out, so no item statement takes part and
        # the item is unknown (the row statement alpha.lit.two yes, a vendor_statement, takes no part)
        self.assertEqual(two["effective"], {"std": {"state": "yes"}, "lite": {"state": "unknown"}})
        self.assertNotIn("alpha:s2", sources["demo-alpha"])

    def test_row_statements_are_not_published(self):
        """The fixture has row statements of demo-alpha (support/demo-alpha/_rows.json). No output file carries
        them, the items or row states they could give, their counts or their sources; every row status has basis
        items."""
        self.assertTrue(os.path.isfile(os.path.join(self.tree, "support", "demo-alpha", "_rows.json")))
        code, res, _ = build(self.tree, self.reviewed, self.out)
        self.assertEqual(code, 0, res)
        for base, _dirs, files in os.walk(os.path.join(self.out, "v1")):
            for name in files:
                with open(os.path.join(base, name), encoding="utf-8") as f:
                    text = f.read()
                for word in ("row_statements", "row_answers", "row_summary", "row_statement", "from_table",
                             '"_rows:', "given_as"):
                    self.assertNotIn(word, text, (name, word))
        ov = helpers.load(os.path.join(self.out, "v1", "overview.json"))
        bases = {s["basis"] for r in ov["rows"] for per in r["status"].values() for s in per.values()}
        self.assertEqual(bases, {"items"})

    def test_C6_manifest_urls_point_to_existing_files(self):
        code, res, _ = build(self.tree, self.reviewed, self.out)
        self.assertEqual(code, 0, res)
        manifest = helpers.load(os.path.join(self.out, "v1", "manifest.json"))
        self.assertIsNone(manifest["content_commit"])
        manifest["content_commit"] = "fedcba9876543210fedcba9876543210fedcba98"
        mpath = os.path.join(self.tmp, "manifest-with-commit.json")
        helpers.save(mpath, manifest)
        code, out, err = helpers.run_cli("manifest-urls", "--manifest", mpath, "--base",
                                         "https://raw.githubusercontent.com/OWNER/REPO")
        self.assertEqual((code, err), (0, ""))
        import json
        urls = json.loads(out)
        paths = [urls["manifest"]["path"]] + [f["path"] for f in urls["files"]]
        self.assertEqual(len(urls["files"]), 4)          # overview, two page summaries, rename history
        for p in paths:
            self.assertTrue(os.path.isfile(os.path.join(self.out, *p.split("/"))), p)
        for f in urls["files"]:
            self.assertEqual(f["url"], "https://raw.githubusercontent.com/OWNER/REPO/"
                             "fedcba9876543210fedcba9876543210fedcba98/" + f["path"])
        self.assertEqual(urls["manifest"]["url"],
                         "https://raw.githubusercontent.com/OWNER/REPO/dist/v1/manifest.json")
        listed = {f["path"]: f["bytes"] for f in manifest["files"]}
        for p, size in listed.items():
            self.assertEqual(os.path.getsize(os.path.join(self.out, *p.split("/"))), size)

    def test_P0b_C3_manifest_urls_cover_every_section_file(self):
        """With --dist, manifest-urls adds the section files listed in each page summary; every
        path exists in the build output and the set equals the set of files written."""
        code, res, _ = build(self.tree, self.reviewed, self.out)
        self.assertEqual(code, 0, res)
        written = set(res["written"])
        manifest = helpers.load(os.path.join(self.out, "v1", "manifest.json"))
        manifest["content_commit"] = "fedcba9876543210fedcba9876543210fedcba98"
        mpath = os.path.join(self.tmp, "manifest-with-commit.json")
        helpers.save(mpath, manifest)
        code, out, err = helpers.run_cli("manifest-urls", "--manifest", mpath, "--base",
                                         "https://raw.githubusercontent.com/OWNER/REPO", "--dist", self.out)
        self.assertEqual((code, err), (0, ""), out)
        import json
        urls = json.loads(out)
        paths = [urls["manifest"]["path"]] + [f["path"] for f in urls["files"]]
        self.assertEqual(len(paths), len(set(paths)))
        self.assertEqual(set(paths), written)
        self.assertIn("v1/sections/index/alpha.lit.json", paths)
        for p in paths:
            self.assertTrue(os.path.isfile(os.path.join(self.out, *p.split("/"))), p)
        for f in urls["files"]:
            self.assertEqual(f["url"], "https://raw.githubusercontent.com/OWNER/REPO/"
                             "fedcba9876543210fedcba9876543210fedcba98/" + f["path"])
        # A page summary that differs from its manifest entry is refused.
        with open(os.path.join(self.out, "v1", "pages", "oo.json"), "ab") as f:
            f.write(b" ")
        code, res, _ = helpers.run_cli_json("manifest-urls", "--manifest", mpath, "--base",
                                            "https://raw.githubusercontent.com/OWNER/REPO", "--dist", self.out)
        self.assertEqual((code, [f["code"] for f in res["findings"]]), (1, ["manifest-page-mismatch"]))

    def test_P0b_C2_section_files_hold_each_item_exactly_once(self):
        """Every section key with items has exactly one section file; the union of the section
        files of a page holds exactly the item ids of that page in the item files."""
        code, res, _ = build(self.tree, self.reviewed, self.out)
        self.assertEqual(code, 0, res)
        expected = {}
        for name in sorted(os.listdir(os.path.join(self.tree, "items"))):
            for it in helpers.load(os.path.join(self.tree, "items", name))["items"]:
                expected.setdefault(it["page"], {}).setdefault(it["section"], []).append(it["id"])
        pages = sorted(p[:-5] for p in os.listdir(os.path.join(self.out, "v1", "pages")))
        self.assertEqual(pages, sorted(expected))
        for page in pages:
            summary = helpers.load(os.path.join(self.out, "v1", "pages", page + ".json"))
            files = sorted(n[:-5] for n in os.listdir(os.path.join(self.out, "v1", "sections", page)))
            self.assertEqual(files, sorted(expected[page]))
            self.assertEqual(sorted(summary["sections"]), sorted(expected[page]))
            seen = []
            for key in files:
                s = section(self.out, page, key)
                self.assertEqual((s["page"], s["section"]), (page, key))
                ids = [it["id"] for it in s["items"]]
                self.assertEqual(ids, expected[page][key])
                self.assertEqual(summary["sections"][key]["item_count"], len(ids))
                self.assertEqual(summary["sections"][key]["path"], "v1/sections/%s/%s.json" % (page, key))
                self.assertEqual(summary["sections"][key]["bytes"],
                                 os.path.getsize(os.path.join(self.out, "v1", "sections", page, key + ".json")))
                self.assertEqual(s["summary"], summary["summary"][key])
                for pid, stmts in s["support"].items():
                    self.assertLessEqual(set(stmts), set(ids), pid)
                seen.extend(ids)
            self.assertEqual(len(seen), len(set(seen)))
            self.assertEqual(sorted(seen), sorted(i for ids in expected[page].values() for i in ids))

    def test_build_fails_above_half_of_page_side_limit(self):
        lim = os.path.join(self.tree, "policy", "limits.json")
        # Page summaries: index.json about 1.6 kB, oo.json about 1.2 kB; half of 2800 lies between them.
        helpers.json_set(lim, "/dist/page_side_max_bytes/page", 2800)
        code, res, _ = build(self.tree, self.reviewed, self.out)
        self.assertEqual(code, 1)
        self.assertEqual([(f["code"], f["file"]) for f in res["findings"]],
                         [("build-output-too-large", "v1/pages/index.json")])
        self.assertFalse(os.path.exists(self.out))

    def test_build_fails_above_half_of_section_limit(self):
        lim = os.path.join(self.tree, "policy", "limits.json")
        # Section files: alpha.lit about 3.9 kB, alpha.func about 2.7 kB, beta.obj about 2.0 kB.
        helpers.json_set(lim, "/dist/page_side_max_bytes/section", 6000)
        code, res, _ = build(self.tree, self.reviewed, self.out)
        self.assertEqual(code, 1)
        self.assertEqual([(f["code"], f["file"]) for f in res["findings"]],
                         [("build-output-too-large", "v1/sections/index/alpha.lit.json")])
        self.assertFalse(os.path.exists(self.out))

    def test_P0b_C6_failure_after_some_section_files_leaves_output_unchanged(self):
        """The build writes into a staging directory; a failure after two section files were
        written removes the staging directory and leaves <out>/v1 byte for byte as before."""
        from unittest import mock
        from tools.compat import build as build_mod
        code, res, _ = build(self.tree, self.reviewed, self.out)
        self.assertEqual(code, 0, res)
        before = helpers.snapshot_dir(self.out)
        helpers.json_set(os.path.join(self.tree, "support", "demo-alpha", "alpha.json"),
                         "/statements/alpha.lit.one/status", "no")
        real = build_mod._write_file
        calls = []

        def failing(target, data):
            if "sections" in target.replace(os.sep, "/").split("/"):
                calls.append(target)
                if len(calls) > 2:
                    raise OSError("injected failure")
            real(target, data)

        with mock.patch.object(build_mod, "_write_file", failing):
            with self.assertRaises(OSError):
                build_mod.build(self.tree, self.reviewed, self.out, COMMIT, TIME)
        self.assertEqual(len(calls), 3)
        self.assertEqual(helpers.snapshot_dir(self.out), before)
        self.assertEqual(sorted(os.listdir(self.out)), ["v1"])

    def test_P0b_C4_most_permissive_section_key(self):
        """The longest key the schema allows (8 segments of 32 characters) cannot be a file name on
        every platform: the build fails with a fixed reason code and writes nothing. A long key within
        the limit and a key whose first segment is a device name are handled the same way."""
        longest = "a" * 32 + "".join("." + c * 32 for c in "b0_cd9ez")[:7 * 33]
        self.assertEqual(len(longest), 32 + 7 * 33)
        # An item id is its section key + "." + a name, so an 8-segment key can hold no item (an item
        # id has at most 8 segments); validation refuses it before the build. The build gate is checked with
        # the longest key that can hold an item (7 segments of 32 characters, 230 characters).
        helpers.json_set(os.path.join(self.tree, "items", "beta.json"), "/items/1/section", longest)
        self.assertEqual([f.code for f in load_tree(self.tree)[1]], ["item-id-section-prefix"])
        longest7 = longest[:32 + 6 * 33]
        for key, ok in ((longest7, False), ("con.lit", False), ("nul", False),
                        ("z9_" + "q" * 29 + ".a0_9" + ".b" * 5, True)):
            with self.subTest(key=key):
                helpers.json_set(os.path.join(self.tree, "items", "beta.json"), "/items/1/section", key)
                helpers.json_set(os.path.join(self.tree, "items", "beta.json"), "/items/1/id", key + ".call")
                tree_check = load_tree(self.tree)[1]
                self.assertEqual(tree_check, [])
                out = os.path.join(self.tmp, "out-key")
                code, res, _ = build(self.tree, self.reviewed, out)
                if ok:
                    self.assertEqual(code, 0, res)
                    self.assertTrue(os.path.isfile(os.path.join(out, "v1", "sections", "oo", key + ".json")))
                    shutil.rmtree(out)
                else:
                    self.assertEqual((code, [(f["code"], f["file"]) for f in res["findings"]]),
                                     (1, [("build-section-name-unusable", "items/beta.json")]))
                    self.assertFalse(os.path.exists(out))

    def test_out_dir_with_foreign_files_is_refused(self):
        os.makedirs(os.path.join(self.out, "v1"))
        with open(os.path.join(self.out, "v1", "notes.txt"), "w") as f:
            f.write("x")
        code, res, _ = build(self.tree, self.reviewed, self.out)
        self.assertEqual([f["code"] for f in res["findings"]], ["build-out-unexpected-content"])
        self.assertEqual(os.listdir(os.path.join(self.out, "v1")), ["notes.txt"])

    def test_build_is_deterministic(self):
        build(self.tree, self.reviewed, self.out)
        first = {k: v[2] for k, v in helpers.snapshot_dir(self.out).items()}
        build(self.tree, self.reviewed, self.out)
        second = {k: v[2] for k, v in helpers.snapshot_dir(self.out).items()}
        self.assertEqual(first, second)
        self.assertEqual(sorted(first), ["v1/manifest.json", "v1/overview.json", "v1/pages/index.json",
                                         "v1/pages/oo.json", "v1/renames.json", "v1/sections/index/alpha.func.json",
                                         "v1/sections/index/alpha.lit.json", "v1/sections/oo/beta.obj.json"])

    def test_overview_content(self):
        code, res, _ = build(self.tree, self.reviewed, self.out)
        self.assertEqual(code, 0, res)
        ov = helpers.load(os.path.join(self.out, "v1", "overview.json"))
        self.assertEqual(ov["unreferenced_rows"], {"off_page": ["demo.sfc.step", "demo.sfc.step_removed"], "other": ["demo.type.without_item"]})
        alpha = [p for p in ov["products"] if p["id"] == "demo-alpha"][0]
        # the product page, as in the section files (the site links the product names to it)
        section = helpers.load(os.path.join(self.out, "v1", "sections", "index", "alpha.lit.json"))
        for key in ("url", "url_linked"):
            self.assertEqual([p.get(key, "absent") for p in ov["products"]],
                             [p.get(key, "absent") for p in section["products"]], key)
        self.assertEqual(alpha["url"], "https://docs.demo-alpha.example/manual/index.html")
        t = alpha["variants"]["std"]["totals"]
        # 9 rows; yes: demo.lit.form_one alpha.lit.two demo.lit.function_two_forms demo.mirror.form_one demo.mirror.symbol; no: demo.lit.old_form; unknown: demo.sfc.step demo.sfc.step_removed demo.type.without_item (demo.sfc.step has
        # a row statement yes of demo-alpha, which takes no part)
        self.assertEqual((t["total"], t["yes"], t["no"], t["unknown"], t["known"]), (9, 5, 1, 3, 6))
        self.assertEqual(t["compliance"], round(5 / 9, 4))
        # lite: the item alpha.lit.two is answered no and decides the row of the same id (the row statement yes takes no part); no conflict mark
        lite = alpha["variants"]["lite"]["totals"]
        self.assertEqual((lite["yes"], lite["no"], lite["conflicts"]), (4, 2, 0))
        row = [r for r in ov["rows"] if r["id"] == "alpha.lit.two"][0]
        self.assertEqual(row["status"]["demo-alpha"], {"std": {"state": "yes", "basis": "items"},
                                                       "lite": {"state": "no", "basis": "items"}})
        self.assertEqual([c["id"] for c in ov["categories"]],
                         ["literals", "data_types", "std_functions", "st_language", "sfc"])
        self.assertEqual(set(alpha["variants"]["std"]), {"totals", "categories", "by_ed4_element"})
        self.assertEqual(set(alpha["variants"]["std"]["by_ed4_element"]), {"ed4_element", "other"})

    def test_effective_state_command(self):
        code, out, err = helpers.run_cli("effective-state", "--tree", self.tree, "--product", "demo-beta")
        self.assertEqual((code, err), (0, ""))
        import json
        data = json.loads(out)
        self.assertEqual(data["demo-beta"]["default"]["items"]["alpha.lit.one"]["state"], "no")
        self.assertEqual(data["demo-beta"]["default"]["rows"]["demo.lit.form_one"]["state"], "no")

    def test_effective_state_needs_reviewed_tree_when_unreviewed_not_counted(self):
        helpers.json_set(os.path.join(self.tree, "policy", "compliance.json"), "/count_unreviewed", False)
        code, res, _ = helpers.run_cli_json("effective-state", "--tree", self.tree)
        self.assertEqual([f["code"] for f in res["findings"]], ["build-reviewed-tree-missing"])
        helpers.json_set(os.path.join(self.tree, "support", "demo-beta", "alpha.json"),
                         "/statements/alpha.lit.one/status", "yes")
        code, out, _ = helpers.run_cli("effective-state", "--tree", self.tree, "--reviewed-tree", self.reviewed)
        import json
        data = json.loads(out)
        self.assertEqual(data["demo-beta"]["default"]["items"]["alpha.lit.one"]["state"], "unknown")
        self.assertEqual(data["demo-beta"]["default"]["items"]["alpha.lit.one"]["reason"], "unreviewed_excluded")

    def test_real_repository_tree_builds(self):
        from tools.compat import layout
        code, res, _ = build(helpers.REPO, helpers.REPO, self.out)
        self.assertEqual(code, 0, res)
        written = sorted(helpers.snapshot_dir(self.out))
        self.assertIn("v1/manifest.json", written)
        self.assertIn("v1/overview.json", written)
        summaries = set()
        for path in written:
            if path in ("v1/manifest.json", "v1/overview.json", "v1/renames.json"):
                continue
            m = layout.PAGE_PATH_RE.fullmatch(path)
            if m:
                summaries.add(m.group(1))
                continue
            self.assertIsNotNone(layout.SECTION_PATH_RE.fullmatch(path), path)
        tree, findings = load_tree(helpers.REPO)
        self.assertIsNotNone(tree, findings)
        pages_with_items = {it["page"] for it in tree.items.values()}
        self.assertEqual(sorted(pages_with_items - summaries), [])

    def test_bad_arguments_are_usage(self):
        code, res, _ = helpers.run_cli_json("build", "--tree", self.tree)
        self.assertEqual((code, [f["code"] for f in res["findings"]]), (2, ["usage"]))
        code, res, _ = build(self.tree, self.reviewed, self.out, "--data-updated-at", "yesterday")
        self.assertEqual((code, [f["code"] for f in res["findings"]]), (2, ["usage"]))


class ManifestUrlsUnitTest(unittest.TestCase):
    MANIFEST = {"content_commit": "a" * 40,
                "files": [{"path": "v1/overview.json"}, {"path": "v1/pages/index.json"}]}

    def test_pure_function(self):
        r = manifest_urls(self.MANIFEST, "https://raw.githubusercontent.com/o/r", "dist")
        self.assertEqual(r["manifest"]["url"], "https://raw.githubusercontent.com/o/r/dist/v1/manifest.json")
        self.assertEqual([f["url"] for f in r["files"]],
                         ["https://raw.githubusercontent.com/o/r/%s/v1/overview.json" % ("a" * 40),
                          "https://raw.githubusercontent.com/o/r/%s/v1/pages/index.json" % ("a" * 40)])

    def test_missing_content_commit(self):
        with self.assertRaises(ManifestError) as cm:
            manifest_urls(dict(self.MANIFEST, content_commit=None), "https://raw.githubusercontent.com/o/r")
        self.assertEqual(cm.exception.code, "manifest-content-commit-missing")

    def test_rejects_path_traversal(self):
        bad = dict(self.MANIFEST, files=[{"path": "v1/../../secret.json"}])
        with self.assertRaises(ManifestError) as cm:
            manifest_urls(bad, "https://raw.githubusercontent.com/o/r")
        self.assertEqual(cm.exception.code, "manifest-bad-value")

    def test_rejects_bad_base(self):
        with self.assertRaises(ManifestError):
            manifest_urls(self.MANIFEST, "http://raw.githubusercontent.com/o/r")


class DocsCoverFieldsTest(unittest.TestCase):
    """Every field name emitted by the fixture build (and the snapshot payloads)
    appears as `name` in docs/dist-v1.md."""

    def test_every_emitted_field_is_documented(self):
        tree = helpers.materialize("valid")
        try:
            out = os.path.join(os.path.dirname(tree), "out")
            code, res, _ = build(tree, tree, out)
            self.assertEqual(code, 0, res)
            t, _ = load_tree(tree)
            sset = t.schema
            names = set()
            for rel, kind in (("v1/manifest.json", "manifest"), ("v1/overview.json", "overview"),
                              ("v1/renames.json", "renames"),
                              ("v1/pages/index.json", "page"), ("v1/pages/oo.json", "page"),
                              ("v1/sections/index/alpha.lit.json", "section"),
                              ("v1/sections/index/alpha.func.json", "section"),
                              ("v1/sections/oo/beta.obj.json", "section")):
                value = helpers.load(os.path.join(out, *rel.split("/")))
                _collect(sset, value, "#/$defs/" + kind, "dist-v1.schema.json", names)
            from tools.compat import snapshot
            page = helpers.load(os.path.join(out, "v1", "pages", "index.json"))
            manifest = helpers.load(os.path.join(out, "v1", "manifest.json"))
            sections = {k: section(out, "index", k) for k in page["sections"]}
            summary, per_section = snapshot.payloads(page, sections, manifest)
            _collect(sset, summary, "#/$defs/snapshot_summary", "dist-v1.schema.json", names)
            for payload in per_section.values():
                _collect(sset, payload, "#/$defs/snapshot_section", "dist-v1.schema.json", names)
            with open(os.path.join(helpers.REPO, "docs", "dist-v1.md"), encoding="utf-8") as f:
                doc = f.read()
            documented = set(re.findall(r"`([a-z0-9_]+)`", doc))
            self.assertGreater(len(names), 60)
            self.assertEqual(sorted(names - documented), [])
        finally:
            helpers.cleanup(tree)


def _collect(sset, value, ref, fname, names):
    target = sset._resolve(ref, fname)
    f, sch = target
    while "$ref" in sch:
        f, sch = sset._resolve(sch["$ref"], f)
    if "oneOf" in sch:
        for br in sch["oneOf"]:
            bt = sset._branch_type(br, f)
            from tools.compat.schema import _type_ok
            if _type_ok(value, bt):
                if "$ref" in br:
                    _collect(sset, value, br["$ref"], f, names)
                else:
                    _walk(sset, value, br, f, names)
                return
        return
    _walk(sset, value, sch, f, names)


def _walk(sset, value, sch, f, names):
    if isinstance(value, dict):
        props = sch.get("properties", {})
        for k, v in value.items():
            if k in props:
                names.add(k)
                _sub(sset, v, props[k], f, names)
            elif isinstance(sch.get("additionalProperties"), dict):
                _sub(sset, v, sch["additionalProperties"], f, names)
    elif isinstance(value, list) and isinstance(sch.get("items"), dict):
        for v in value:
            _sub(sset, v, sch["items"], f, names)


def _sub(sset, value, sch, f, names):
    if "$ref" in sch:
        _collect(sset, value, sch["$ref"], f, names)
    elif "oneOf" in sch:
        from tools.compat.schema import _type_ok
        for br in sch["oneOf"]:
            if _type_ok(value, sset._branch_type(br, f)):
                _sub(sset, value, br, f, names)
                return
    else:
        _walk(sset, value, sch, f, names)


if __name__ == "__main__":
    unittest.main()
