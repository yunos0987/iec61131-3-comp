"""export-snapshot --overview writes overview.js, one assignment of
globalThis.iecCompatV1_overview to the content of v1/overview.json (same rules as the other
snapshot scripts: json.dumps with ensure_ascii and allow_nan off, one statement, checked name)."""

import hashlib
import json
import os
import shutil
import subprocess
import unittest

from tests import helpers
from tests.test_snapshot import NODE, NODE_EVAL, TRICKY
from tools.compat import layout, snapshot


def crafted_overview():
    t = TRICKY
    return {"format_version": 1, "source_commit": None, "generated_at": None, "data_updated_at": None,
            "edition": "4", "rows": [{"id": "demo.lit.form_one", "label_en": t[0], "label_ja": t[10], "items": []}],
            "products": [{"id": "demo-alpha", "vendor": t[5], "name": t[6], "short_name": t[1]}],
            "notes": [t[2], t[3], t[4], t[7], t[8], t[9]]}


def write_dist(dist, overview, manifest_entry=True):
    p = os.path.join(dist, "v1", "overview.json")
    helpers.save(p, overview)
    with open(p, "rb") as f:
        data = f.read()
    files = []
    if manifest_entry:
        files.append({"kind": "overview", "path": "v1/overview.json", "bytes": len(data),
                      "sha256": hashlib.sha256(data).hexdigest()})
    helpers.save(os.path.join(dist, "v1", "manifest.json"), {"format_version": 1, "files": files})
    return data


class OverviewSnapshotTest(unittest.TestCase):
    def setUp(self):
        self.tmp = helpers.new_tmp()
        self.dist = os.path.join(self.tmp, "dist")
        self.out = os.path.join(self.tmp, "snap")
        self.overview = crafted_overview()
        write_dist(self.dist, self.overview)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_overview_script_is_exactly_one_assignment(self):
        code, res, err = helpers.run_cli_json("export-snapshot", "--dist", self.dist, "--overview", "--out", self.out)
        self.assertEqual((code, err), (0, ""), res)
        self.assertEqual(sorted(res["written"]), ["overview.js"])
        self.assertEqual(os.listdir(self.out), ["overview.js"])
        with open(os.path.join(self.out, "overview.js"), "rb") as f:
            data = f.read()
        self.assertTrue(all(b < 0x80 for b in data))
        text = data.decode("ascii")
        expected = "globalThis.iecCompatV1_overview = %s;\n" % json.dumps(
            self.overview, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
        self.assertEqual(text, expected)
        self.assertEqual(text.count("\n"), 1)

    @unittest.skipUnless(NODE, "node is not installed")
    def test_node_evaluates_to_the_same_value(self):
        code, res, _ = helpers.run_cli_json("export-snapshot", "--dist", self.dist, "--overview", "--out", self.out)
        self.assertEqual(code, 0, res)
        proc = subprocess.run([NODE, "-e", NODE_EVAL, os.path.join(self.out, "overview.js")],
                              capture_output=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        got = json.loads(proc.stdout.decode("utf-8"))
        self.assertEqual(got["keys"], ["iecCompatV1_overview"])
        self.assertEqual(got["pwn"], "undefined")
        self.assertEqual(got["value"], self.overview)

    def test_name_rule_and_mismatch(self):
        self.assertIsNotNone(layout.OVERVIEW_GLOBAL_RE.fullmatch("iecCompatV1_overview"))
        self.assertIsNone(layout.OVERVIEW_GLOBAL_RE.fullmatch("iecCompatV1_overview\n"))
        with self.assertRaises(ValueError):
            snapshot.script_text("iecCompatV1_overview;window.__pwn=1", {})
        with open(os.path.join(self.dist, "v1", "overview.json"), "ab") as f:
            f.write(b" ")
        code, res, _ = helpers.run_cli_json("export-snapshot", "--dist", self.dist, "--overview", "--out", self.out)
        self.assertEqual((code, [x["code"] for x in res["findings"]]), (1, ["snapshot-overview-mismatch"]))
        self.assertFalse(os.path.exists(os.path.join(self.out, "overview.js")))

    def test_missing_overview_and_usage(self):
        os.remove(os.path.join(self.dist, "v1", "overview.json"))
        code, res, _ = helpers.run_cli_json("export-snapshot", "--dist", self.dist, "--overview", "--out", self.out)
        self.assertEqual((code, [x["code"] for x in res["findings"]]), (1, ["snapshot-overview-missing"]))
        code, _res, _ = helpers.run_cli_json("export-snapshot", "--dist", self.dist, "--overview", "--page", "index",
                                             "--out", self.out)
        self.assertEqual(code, 2)
        code, _res, _ = helpers.run_cli_json("export-snapshot", "--dist", self.dist, "--out", self.out)
        self.assertEqual(code, 2)

    def test_too_large_overview_writes_nothing(self):
        lim = helpers.load(os.path.join(helpers.REPO, "policy", "limits.json"))
        lim["dist"]["page_side_max_bytes"]["snapshot_overview"] = 1024
        lp = os.path.join(self.tmp, "limits.json")
        helpers.save(lp, lim)
        write_dist(self.dist, dict(self.overview, pad="x" * 2000))
        code, res, _ = helpers.run_cli_json("export-snapshot", "--dist", self.dist, "--overview", "--out", self.out,
                                            "--limits", lp)
        self.assertEqual((code, [x["code"] for x in res["findings"]]), (1, ["snapshot-too-large"]))
        self.assertFalse(os.path.exists(self.out))

    def test_from_a_real_build(self):
        tree = helpers.materialize("valid")
        try:
            out = os.path.join(os.path.dirname(tree), "out")
            code, res, _ = helpers.run_cli_json("build", "--tree", tree, "--reviewed-tree", tree, "--out", out)
            self.assertEqual(code, 0, res)
            code, res, _ = helpers.run_cli_json("export-snapshot", "--dist", out, "--overview", "--out", self.out)
            self.assertEqual(code, 0, res)
            with open(os.path.join(self.out, "overview.js"), encoding="ascii") as f:
                text = f.read()
            self.assertEqual(json.loads(text[len("globalThis.iecCompatV1_overview = "):-2]),
                             helpers.load(os.path.join(out, "v1", "overview.json")))
        finally:
            helpers.cleanup(tree)


if __name__ == "__main__":
    unittest.main()
