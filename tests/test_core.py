"""Unit tests of the JSON loader, the schema interpreter, the reason code list and repository rules."""

import ast
import json
import os
import re
import sys
import unittest

from tests import helpers
from tools.compat import errors
from tools.compat.jsonio import BOOTSTRAP_LIMITS, JsonError, dumps_compact, loads_bytes
from tools.compat.schema import SchemaSet, ValidationContext


class JsonReaderTest(unittest.TestCase):
    def code(self, data, **limits):
        lim = dict(BOOTSTRAP_LIMITS, **limits)
        try:
            loads_bytes(data, lim)
        except JsonError as e:
            return e.code
        return None

    def test_cases(self):
        self.assertIsNone(self.code(b'{"a": [1, 2.5, "x"]}'))
        self.assertEqual(self.code(b'{"a": 1, "a": 2}'), "json-duplicate-key")
        self.assertEqual(self.code(b'{"a": {"b": 1, "b": 1}}'), "json-duplicate-key")
        self.assertEqual(self.code(b'[NaN]'), "json-nan")
        self.assertEqual(self.code(b'[Infinity]'), "json-nan")
        self.assertEqual(self.code(b'[1e999]'), "json-number-range")
        self.assertEqual(self.code(b'[123456]', max_number_chars=5), "json-number-too-long")
        self.assertEqual(self.code(b'["\\ud800"]'), "json-lone-surrogate")
        self.assertEqual(self.code(b'{"\\udc00": 1}'), "json-lone-surrogate")
        self.assertIsNone(self.code(b'["\\ud83d\\ude00"]'))
        self.assertEqual(self.code(b'\xef\xbb\xbf{}'), "json-bom")
        self.assertEqual(self.code(b'\xff\xfe{\x00}\x00'), "json-not-utf8")
        self.assertEqual(self.code(b'{"a": "\xc3"}'), "json-not-utf8")
        self.assertEqual(self.code(b'[' * 5 + b']' * 5, max_depth=4), "json-too-deep")
        self.assertIsNone(self.code(b'["[[[[[[[[[["]', max_depth=2))
        self.assertEqual(self.code(b'[' * 100000 + b']' * 100000), "json-too-deep")
        self.assertEqual(self.code(b'{"a": 1,}'), "json-syntax")
        self.assertEqual(self.code(b'["a\x01b"]'), "json-syntax")
        self.assertEqual(self.code(b'[1]' + b' ' * 2000, max_file_bytes=1024), "json-too-large")

    def test_writer_rejects_nan(self):
        with self.assertRaises(ValueError):
            dumps_compact({"x": float("nan")})


class _Ctx(ValidationContext):
    pass


class SchemaInterpreterTest(unittest.TestCase):
    def check(self, schema):
        return [f.code for f in SchemaSet({"t.json": schema}).check_schemas({"name": {}})]

    def test_unknown_keyword_and_untyped_string(self):
        self.assertEqual(self.check({"type": "string", "pattern": "^a$", "format2": 1}), ["schema-unknown-keyword"])
        self.assertEqual(self.check({"type": "string"}), ["schema-untyped-string"])
        self.assertEqual(self.check({"type": "string", "display": "name"}), [])
        self.assertEqual(self.check({"type": "string", "display": "nope"}), ["schema-unknown-display-type"])
        self.assertEqual(self.check({"type": "string", "pattern": "a"}), ["schema-pattern-unanchored"])
        self.assertEqual(self.check({"type": "string", "format": "email"}), ["schema-unknown-format"])

    def test_object_rules(self):
        self.assertEqual(self.check({"type": "object", "properties": {}}), ["schema-object-open"])
        self.assertEqual(self.check({"type": "object", "additionalProperties": {"type": "integer"}}),
                         ["schema-free-map-without-key-pattern"])
        self.assertEqual(self.check({"type": "object", "propertyNames": {"type": "string", "pattern": "^a$"},
                                     "additionalProperties": {"type": "integer"}}), [])

    def test_one_of_and_ref(self):
        self.assertEqual(self.check({"oneOf": [{"type": "null"}, {"type": "null"}]}), ["schema-one-of-ambiguous"])
        self.assertEqual(self.check({"$ref": "#/$defs/x"}), ["schema-bad-ref"])
        self.assertEqual(self.check({"$ref": "#/$defs/x", "type": "string", "$defs": {"x": {"type": "null"}}}),
                         ["schema-bad-ref"])

    def test_validation_codes(self):
        s = SchemaSet({"t.json": {
            "type": "object", "additionalProperties": False, "required": ["a"],
            "properties": {"a": {"oneOf": [{"type": "null"}, {"type": "array", "items": {"type": "integer",
                                                                                         "maximum": 3}}]},
                           "b": {"type": "string", "enum": ["x"]}}}})
        ctx = _Ctx()
        self.assertEqual(s.validate({"a": None}, "t.json", ctx), [])
        self.assertEqual(s.validate({"a": [1, 4]}, "t.json", ctx), [("/a/1", "schema-maximum")])
        self.assertEqual(s.validate({"a": "x"}, "t.json", ctx), [("/a", "schema-type")])
        self.assertEqual(s.validate({"b": "y"}, "t.json", ctx), [("/a", "schema-required"), ("/b", "schema-enum")])
        self.assertEqual(s.validate({"a": None, "c": True}, "t.json", ctx), [("", "schema-additional-property")])
        self.assertEqual(s.validate({"a": [True]}, "t.json", ctx), [("/a/0", "schema-type")])

    def test_repository_schemas_pass_the_schema_checks(self):
        from tools.compat.validate import load_schemas
        out = []
        sset = load_schemas(helpers.REPO, out)
        self.assertEqual(out, [])
        limits = helpers.load(os.path.join(helpers.REPO, "policy", "limits.json"))
        self.assertEqual(sset.check_schemas(limits["display_types"]), [])


class ReasonCodeTest(unittest.TestCase):
    def test_every_emitted_code_is_registered(self):
        codes = set()
        tool_dir = os.path.join(helpers.REPO, "tools", "compat")
        for name in os.listdir(tool_dir):
            if name.endswith(".py") and name != "errors.py":
                with open(os.path.join(tool_dir, name), encoding="utf-8") as f:
                    codes.update(re.findall(r'"((?:json|schema|display|url|tree|policy|id|row|area|product|support|'
                                            r'ref|aspect|behavior|feature|item|rename|statement|status|value|'
                                            r'variant|yes|partial|version|source|demo|build|manifest|snapshot|'
                                            r'edit|template|mirror|limits)-[a-z0-9-]+)"', f.read()))
        # policy file name and command line names, not reason codes
        codes -= {"source-hosts", "manifest-urls", "rename-item", "rename-section", "source-commit"}
        unknown = sorted(c for c in codes if c not in errors.REASONS)
        self.assertEqual(unknown, [])
        cases = helpers.load(os.path.join(helpers.FIXTURES, "broken", "cases.json"))["cases"]
        self.assertEqual(sorted(c["expect"] for c in cases.values() if c["expect"] not in errors.REASONS), [])


class RepositoryRulesTest(unittest.TestCase):
    NETWORK = {"urllib.request", "http.client", "socket", "requests", "urllib3", "httpx", "ftplib", "smtplib",
               "telnetlib", "xmlrpc.client", "http", "ssl", "asyncio"}

    def _py_files(self):
        for top in ("tools", "tests"):
            for base, dirs, files in os.walk(os.path.join(helpers.REPO, top)):
                dirs[:] = [d for d in dirs if d not in (".tmp", "__pycache__")]
                for name in files:
                    if name.endswith(".py"):
                        yield os.path.join(base, name)
        yield os.path.join(helpers.REPO, "compat.py")

    def _imports(self, path):
        with open(path, encoding="utf-8") as f:
            tree = ast.parse(f.read(), path)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    yield a.name
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                yield node.module

    def test_only_standard_library_imports(self):
        bad = []
        for path in self._py_files():
            for mod in self._imports(path):
                top = mod.split(".")[0]
                if top in ("tools", "tests"):
                    continue
                if top not in sys.stdlib_module_names:
                    bad.append((os.path.relpath(path, helpers.REPO), mod))
        self.assertEqual(bad, [])

    # The GitHub client is the one module allowed to import a network library; it is
    # imported only by automation.make_github after --execute (tests/test_p2_misc.py NegativeTest).
    HTTP_MODULE = os.path.join("tools", "compat", "gh_http.py")

    def test_no_network_client_imports(self):
        bad = []
        allowed = []
        for path in self._py_files():
            for mod in self._imports(path):
                if mod in self.NETWORK or mod.split(".")[0] in ("socket", "requests", "httpx", "urllib3"):
                    # http.client: only for its exception class HTTPException (gh_http.HttpTransport.request)
                    if os.path.relpath(path, helpers.REPO) == self.HTTP_MODULE and (mod.startswith("urllib.")
                                                                                   or mod == "http.client"):
                        allowed.append(mod)
                        continue
                    bad.append((os.path.relpath(path, helpers.REPO), mod))
        self.assertEqual(bad, [])
        self.assertIn("urllib.request", allowed)

    def test_real_tree_validates_and_has_no_fixture_data(self):
        """What stays true for the real tree whatever data it holds: it validates, and no fixture
        data leaked into it (no demo- product or support directory, no row or row reference with an id of the
        fixtures' rows: demo.<...> of tests/fixtures/valid, fr.<number> of tests/gen_large_fixture.py). Real data
        in spec/, items/, products/ and support/ is allowed."""
        code, res, _ = helpers.run_cli_json("validate", helpers.REPO)
        self.assertEqual((code, res["findings"]), (0, []))
        for d in ("products", "support"):
            p = os.path.join(helpers.REPO, d)
            names = os.listdir(p) if os.path.isdir(p) else []
            self.assertEqual([n for n in names if n.startswith("demo-")], [], d)
        rows = helpers.load(os.path.join(helpers.REPO, "spec", "rows.json"))["rows"]

        def fixture_row(rid):
            return rid.split(".")[0] in ("demo", "fr")
        self.assertEqual([r["id"] for r in rows if fixture_row(r["id"])], [])
        idir = os.path.join(helpers.REPO, "items")
        for name in sorted(os.listdir(idir)) if os.path.isdir(idir) else []:
            for it in helpers.load(os.path.join(idir, name))["items"]:
                self.assertEqual([r["row"] for r in it["rows"] if fixture_row(r["row"])], [], it["id"])

    def test_text_files_are_lf_utf8_without_bom(self):
        bad = []
        for top in ("tools", "tests", "schema", "policy", "spec", "docs"):
            for base, dirs, files in os.walk(os.path.join(helpers.REPO, top)):
                dirs[:] = [d for d in dirs if d not in (".tmp", "__pycache__")]
                for name in files:
                    with open(os.path.join(base, name), "rb") as f:
                        data = f.read()
                    if data.startswith(b"\xef\xbb\xbf") or b"\r" in data:
                        bad.append(os.path.join(base, name))
                    data.decode("utf-8")
        self.assertEqual(bad, [])

    def test_json_files_of_repository_are_strict(self):
        for top in ("schema", "policy", "spec", "tests/fixtures", "tests/vectors"):
            for base, _dirs, files in os.walk(os.path.join(helpers.REPO, *top.split("/"))):
                for name in files:
                    if name.endswith(".json"):
                        with open(os.path.join(base, name), "rb") as f:
                            loads_bytes(f.read(), dict(BOOTSTRAP_LIMITS))
        json.dumps({})


if __name__ == "__main__":
    unittest.main()
