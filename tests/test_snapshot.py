"""Snapshot round trip. Strings with quotes, backslashes, U+2028, U+2029,
</script> and an img onerror payload survive export-snapshot and evaluation by Node.js unchanged,
for the summary script and for a section script; each exported file is exactly one assignment
statement; a section key cannot inject into the file name or the global name."""

import hashlib
import json
import os
import re
import shutil
import subprocess
import unittest

from tests import helpers
from tools.compat import layout, snapshot

NODE = shutil.which("node")
TRICKY = [
    "double \" quote",
    "single ' quote",
    "back\\slash \\\\ two",
    "line separator",
    "paragraph separator",
    "</script><script>window.__pwn=1</script>",
    "<img src=x onerror=window.__pwn=1>",
    "*/ window.__pwn=1; /*",
    "`${window.__pwn=1}`",
    "new\nline and \r return and \t tab",
    "日本語 \U0001F600",
]
NODE_EVAL = r"""
const fs = require('fs');
const vm = require('vm');
const code = fs.readFileSync(process.argv[1], 'utf8');
const ctx = vm.createContext({});
vm.runInContext(code, ctx, {filename: 'snapshot.js'});
const keys = Object.keys(ctx);
process.stdout.write(JSON.stringify({keys: keys, pwn: typeof ctx.__pwn, value: ctx[keys[0]]}));
"""
ASSIGN_RE = re.compile(r"^globalThis\.(iecCompatV1_[a-z0-9_]+(?:_summary|\$[a-z0-9_$]+)) = (.*);\n$", re.S)
# The most permissive key that the build accepts: 8 segments, every character class of the key
# pattern, 120 characters (layout.SECTION_KEY_MAX_CHARS). The key "summary" checks that a section
# script cannot replace the summary script.
WIDE_KEY = ".".join(["z9_" + "q" * 29, "a0_9" + "m" * 28, "_" * 32, "b", "c", "d", "e", "x" * 13])
KEYS = ["alpha.lit", "summary", WIDE_KEY]
META = {"source_commit": "0123456789abcdef0123456789abcdef01234567", "generated_at": "2026-11-18T00:00:00Z"}


def crafted_section(key):
    t = TRICKY
    return {
        "format_version": 1, "page": "index", "section": key, "source_commit": None, "generated_at": None,
        "data_updated_at": None,
        "products": [{"id": "demo-alpha", "short_name": t[0], "default_variant": "std", "unreviewed": True,
                      "name": t[5], "vendor": t[6]}],
        "items": [{"id": "alpha.lit.one", "title": t[1], "title_en": t[2], "criterion": t[3]}],
        "support": {"demo-alpha": {"alpha.lit.one": {"entries": [{"notes": t[4], "src": [{"ref": "alpha:s1",
                                                                                          "loc": t[7]}]}]}}},
        "sources": {"demo-alpha": {"alpha:s1": {"type": "manual", "title": t[8], "method": t[9]}}},
        "summary": {"demo-alpha": {"yes": 1, "partial": 0, "no": 0, "unknown": 0}},
        "extra": t[10],
    }


def write_dist(dist, keys, page_extra=None):
    """A crafted build output: page summary, section files and manifest. Returns the page summary."""
    listing, summary, sections = {}, {}, {}
    for key in keys:
        sections[key] = crafted_section(key)
        path = layout.section_path("index", key)
        p = os.path.join(dist, *path.split("/"))
        helpers.save(p, sections[key])
        with open(p, "rb") as f:
            data = f.read()
        listing[key] = {"item_count": 1, "feature_count": 1, "path": path, "bytes": len(data),
                        "sha256": hashlib.sha256(data).hexdigest()}
        summary[key] = sections[key]["summary"]
    page = {"format_version": 1, "page": "index", "source_commit": None, "generated_at": None,
            "data_updated_at": None, "products": crafted_section("x")["products"], "sections": listing,
            "summary": summary}
    page.update(page_extra or {})
    helpers.save(os.path.join(dist, "v1", "pages", "index.json"), page)
    helpers.save(os.path.join(dist, "v1", "manifest.json"), META)
    return page, sections


class SnapshotRoundTripTest(unittest.TestCase):
    def setUp(self):
        self.tmp = helpers.new_tmp()
        self.dist = os.path.join(self.tmp, "dist")
        self.page, self.sections = write_dist(self.dist, KEYS)
        self.out = os.path.join(self.tmp, "snap")
        code, res, err = helpers.run_cli_json("export-snapshot", "--dist", self.dist, "--page", "index",
                                              "--out", self.out)
        self.assertEqual((code, err), (0, ""), res)
        self.assertEqual(sorted(res["written"]), sorted(["index.summary.js"] + ["index/%s.js" % k for k in KEYS]))
        self.summary, self.per_section = snapshot.payloads(self.page, self.sections, META)

    def files(self):
        out = [("index.summary.js", self.summary, "iecCompatV1_index_summary")]
        for key in KEYS:
            out.append(("index/%s.js" % key, self.per_section[key], "iecCompatV1_index$" + key.replace(".", "$")))
        return out

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _read(self, name):
        with open(os.path.join(self.out, name), "rb") as f:
            return f.read()

    def test_C7_files_are_exactly_one_assignment(self):
        names = []
        for base, _dirs, files in os.walk(self.out):
            names += [os.path.relpath(os.path.join(base, n), self.out).replace(os.sep, "/") for n in files]
        self.assertEqual(sorted(names), sorted(f[0] for f in self.files()))
        for name, payload, gname in self.files():
            data = self._read(name)
            self.assertTrue(all(b < 0x80 for b in data), name)
            text = data.decode("ascii")
            self.assertEqual(text.count("\n"), 1, name)
            m = ASSIGN_RE.fullmatch(text)
            self.assertIsNotNone(m, name)
            self.assertEqual(m.group(1), gname)
            self.assertEqual(m.group(2), json.dumps(payload, ensure_ascii=True, allow_nan=False,
                                                    separators=(",", ":")))
            self.assertEqual(json.loads(m.group(2)), payload)
            for ch in (" ", " ", "\r", "\t"):
                self.assertNotIn(ch, text)

    def test_C7_node_evaluates_to_the_same_values(self):
        if NODE is None:
            self.skipTest("node is not installed: the Node.js half of the round trip was not run")
        for name, payload, gname in self.files():
            proc = subprocess.run([NODE, "-e", NODE_EVAL, os.path.join(self.out, *name.split("/"))],
                                  capture_output=True, timeout=60)
            self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", "replace"))
            res = json.loads(proc.stdout.decode("utf-8"))
            self.assertEqual(res["keys"], [gname])
            self.assertEqual(res["pwn"], "undefined")
            self.assertEqual(res["value"], payload)
            if name == "index.summary.js":
                self.assertEqual(res["value"]["products"][0]["short_name"], TRICKY[0])
        full = res["value"]["section_data"]
        self.assertEqual(full["items"][0]["criterion"],"line separator")
        self.assertEqual(full["products"][0]["name"], "</script><script>window.__pwn=1</script>")

    def test_missing_page_is_reported(self):
        code, res, _ = helpers.run_cli_json("export-snapshot", "--dist", self.dist, "--page", "oo",
                                            "--out", self.out)
        self.assertEqual((code, [f["code"] for f in res["findings"]]), (1, ["snapshot-page-missing"]))

    def test_P0b_C4_wide_key_names(self):
        self.assertEqual(len(WIDE_KEY), 120)
        self.assertEqual(WIDE_KEY.count("."), 7)
        self.assertTrue(layout.section_name_usable(WIDE_KEY))
        self.assertFalse(layout.section_name_usable(WIDE_KEY + "x"))
        self.assertTrue(os.path.isfile(os.path.join(self.out, "index", WIDE_KEY + ".js")))

    def test_P0b_C4_bad_keys_and_paths_in_the_summary_are_refused(self):
        """A page summary that lists a key outside the key pattern, a key that cannot be a file name,
        or a path that is not the path of its key is refused before anything is written."""
        longest = "a" * 32 + ("." + "b" * 32) * 7
        hostile = ["../x", "a/b", "alpha.lit\n", "Alpha", "a..b", "con", longest, "x$y", "a b"]
        for key in hostile:
            with self.subTest(key=key):
                dist = os.path.join(self.tmp, "bad-dist")
                shutil.rmtree(dist, ignore_errors=True)
                page, _ = write_dist(dist, ["alpha.lit"])
                rec = page["sections"].pop("alpha.lit")
                page["sections"][key] = rec
                helpers.save(os.path.join(dist, "v1", "pages", "index.json"), page)
                out = os.path.join(self.tmp, "bad-out")
                code, res, _ = helpers.run_cli_json("export-snapshot", "--dist", dist, "--page", "index",
                                                    "--out", out)
                self.assertEqual((code, [f["code"] for f in res["findings"]]), (1, ["snapshot-bad-value"]))
                self.assertFalse(os.path.exists(out))
        dist = os.path.join(self.tmp, "bad-dist")
        shutil.rmtree(dist, ignore_errors=True)
        page, _ = write_dist(dist, ["alpha.lit"])
        page["sections"]["alpha.lit"]["path"] = "v1/sections/index/../../pages/index.json"
        helpers.save(os.path.join(dist, "v1", "pages", "index.json"), page)
        code, res, _ = helpers.run_cli_json("export-snapshot", "--dist", dist, "--page", "index", "--out",
                                            os.path.join(self.tmp, "bad-out"))
        self.assertEqual((code, [f["code"] for f in res["findings"]]), (1, ["snapshot-bad-value"]))

    def test_section_file_must_match_the_summary(self):
        with open(os.path.join(self.dist, "v1", "sections", "index", "alpha.lit.json"), "ab") as f:
            f.write(b" ")
        out = os.path.join(self.tmp, "snap2")
        code, res, _ = helpers.run_cli_json("export-snapshot", "--dist", self.dist, "--page", "index", "--out", out)
        self.assertEqual((code, [(f["code"], f["file"]) for f in res["findings"]]),
                         (1, [("snapshot-section-mismatch", "v1/sections/index/alpha.lit.json")]))
        self.assertFalse(os.path.exists(out))

    def test_re_export_drops_scripts_of_removed_keys(self):
        write_dist(self.dist, ["alpha.lit"])
        code, res, _ = helpers.run_cli_json("export-snapshot", "--dist", self.dist, "--page", "index",
                                            "--out", self.out)
        self.assertEqual(code, 0, res)
        self.assertEqual(sorted(os.listdir(os.path.join(self.out, "index"))), ["alpha.lit.js"])
        self.assertEqual(sorted(os.listdir(self.out)), ["index", "index.summary.js"])

    def test_foreign_file_in_page_directory_is_refused(self):
        with open(os.path.join(self.out, "index", "notes.txt"), "w") as f:
            f.write("x")
        before = helpers.snapshot_dir(self.out)
        code, res, _ = helpers.run_cli_json("export-snapshot", "--dist", self.dist, "--page", "index",
                                            "--out", self.out)
        self.assertEqual((code, [f["code"] for f in res["findings"]]), (1, ["snapshot-out-unexpected-content"]))
        self.assertEqual(helpers.snapshot_dir(self.out), before)

    def test_script_text_refuses_a_bad_global_name(self):
        for name in ("iecCompatV1_index$alpha.lit", "x;alert(1)", "iecCompatV1_index_summary\n"):
            with self.assertRaises(ValueError):
                snapshot.script_text(name, {})


class SnapshotFromBuildTest(unittest.TestCase):
    def test_export_from_fixture_build(self):
        tree = helpers.materialize("valid")
        try:
            out = os.path.join(os.path.dirname(tree), "out")
            code, res, _ = helpers.run_cli_json("build", "--tree", tree, "--reviewed-tree", tree, "--out", out,
                                                "--source-commit", "0123456789abcdef0123456789abcdef01234567")
            self.assertEqual(code, 0, res)
            snap = os.path.join(os.path.dirname(tree), "snap")
            code, res, _ = helpers.run_cli_json("export-snapshot", "--dist", out, "--page", "index", "--out", snap)
            self.assertEqual(code, 0, res)
            self.assertEqual(sorted(res["written"]), ["index.summary.js", "index/alpha.func.js", "index/alpha.lit.js"])
            with open(os.path.join(snap, "index.summary.js"), encoding="ascii") as f:
                m = ASSIGN_RE.fullmatch(f.read())
            payload = json.loads(m.group(2))
            self.assertEqual(payload["source_commit"], "0123456789abcdef0123456789abcdef01234567")
            self.assertEqual(sorted(payload["sections"]), ["alpha.func", "alpha.lit"])
            from tools.compat.validate import load_tree, _Ctx
            t, _ = load_tree(tree)
            self.assertEqual(t.schema.validate_ref(payload, "#/$defs/snapshot_summary", "dist-v1.schema.json",
                                                   _Ctx(t.limits, None)), [])
            with open(os.path.join(snap, "index", "alpha.lit.js"), encoding="ascii") as f:
                m = ASSIGN_RE.fullmatch(f.read())
            self.assertEqual(m.group(1), "iecCompatV1_index$alpha$lit")
            payload = json.loads(m.group(2))
            self.assertEqual(t.schema.validate_ref(payload, "#/$defs/snapshot_section", "dist-v1.schema.json",
                                                   _Ctx(t.limits, None)), [])
            self.assertEqual(payload["section_data"], helpers.load(os.path.join(out, "v1", "sections", "index",
                                                                                "alpha.lit.json")))
        finally:
            helpers.cleanup(tree)


if __name__ == "__main__":
    unittest.main()
