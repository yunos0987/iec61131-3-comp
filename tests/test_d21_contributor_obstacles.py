"""Obstacles in the path of people who fill the table.

- the product form places a new version by its release date, so an older version can be registered
  (VersionOrderTest);
- code between backticks in notes, method and the other texts of several lines is not checked for URLs and host
  names; everything outside is (CodeSpanTest);
- the numbers that the forms state are the validator's limits, and the forms state the other rules of an answer
  (FormTextTest);
- the complete support file of CONTRIBUTING.md passes the validator, and the limits named there are the ones of
  the policy (ManyAnswersTest);
- the source hosts added for GX Works3, Studio 5000 and Sysmac Studio accept the documents that were opened, for
  their product only (AddedHostsTest).
"""

import json
import os
import re
import shutil
import unittest

from tests import helpers
from tools.compat import display, forms
from tools.compat.errors import REASONS
from tools.compat.urls import check_url
from tools.compat.validate import validate_tree


def _tree_with_schema():
    tree = helpers.materialize("valid")
    shutil.copytree(os.path.join(helpers.REPO, "schema"), os.path.join(tree, "schema"))
    return tree


def _form(name, product_ids=()):
    return [f for f in forms.definitions(sorted(product_ids)) if f["name"] == name][0]


def _read(rel):
    with open(os.path.join(helpers.REPO, *rel.split("/")), encoding="utf-8") as f:
        return f.read()


# ---------------------------------------------------------------------------
class VersionOrderTest(unittest.TestCase):
    """The product form ("Correct product information") inserts the new version by release date (demo-alpha has
    V1 2020-01, V2 2021-06, V3 2023-02); the result validates."""

    def setUp(self):
        self.tree = _tree_with_schema()
        self.form = _form("product", ["demo-alpha"])

    def tearDown(self):
        helpers.cleanup(self.tree)

    def _add(self, vid, date, product="demo-alpha"):
        changes, pid = forms.build_change(self.tree, self.form, {"product": product, "version_id": vid,
                                                                 "version_date": date})
        rel = "products/%s.json" % product
        doc = json.loads(changes[rel])
        with open(os.path.join(self.tree, *rel.split("/")), "w", encoding="utf-8", newline="\n") as f:
            f.write(changes[rel])
        self.assertEqual(validate_tree(self.tree), [], (vid, date))
        return [(v["id"], v["date"]) for v in doc["versions"]]

    def test_older_than_every_version(self):
        self.assertEqual(self._add("V0", "2019-03"),
                         [("V0", "2019-03"), ("V1", "2020-01"), ("V2", "2021-06"), ("V3", "2023-02")])

    def test_newer_than_every_version(self):
        self.assertEqual(self._add("V4", "2024-05"),
                         [("V1", "2020-01"), ("V2", "2021-06"), ("V3", "2023-02"), ("V4", "2024-05")])

    def test_between_two_versions(self):
        self.assertEqual(self._add("V2.5", "2022-04-15"),
                         [("V1", "2020-01"), ("V2", "2021-06"), ("V2.5", "2022-04-15"), ("V3", "2023-02")])

    def test_equal_date_keeps_submission_order(self):
        self.assertEqual(self._add("V2a", "2021-06"),
                         [("V1", "2020-01"), ("V2", "2021-06"), ("V2a", "2021-06"), ("V3", "2023-02")])
        self.assertEqual(self._add("V2b", "2021-06"),
                         [("V1", "2020-01"), ("V2", "2021-06"), ("V2a", "2021-06"), ("V2b", "2021-06"),
                          ("V3", "2023-02")])

    def test_first_version_of_a_product_without_versions(self):
        p = os.path.join(self.tree, "products", "demo-alpha.json")
        doc = helpers.load(p)
        doc["versions"] = []
        helpers.save(p, doc)
        # demo-alpha's statements name versions; without versions the tree does not validate, so drop them
        shutil.rmtree(os.path.join(self.tree, "support", "demo-alpha"))
        self.assertEqual(self._add("V1", "2020-01"), [("V1", "2020-01")])


# ---------------------------------------------------------------------------
class CodeSpanTest(unittest.TestCase):
    """display.check with the repository's limits: a pair of backticks on one line in a text of several lines."""

    CODE = ["fb1.out := x", "myTon.ET := t#1s", "motor.speed", "obj.Method()"]

    def setUp(self):
        limits = helpers.load(os.path.join(helpers.REPO, "policy", "limits.json"))
        self.types = limits["display_types"]
        self.charsets = display.Charsets(limits["charsets"])

    def check(self, value, type_name="text"):
        return display.check(value, self.types[type_name], self.charsets)

    def test_code_passes_between_backticks(self):
        for code in self.CODE:
            self.assertIsNone(self.check("Set `%s` in the caller." % code), code)
            self.assertIsNone(self.check("`%s`" % code), code)

    def test_code_is_refused_outside_backticks(self):
        for code in self.CODE:
            self.assertEqual(self.check("Set %s in the caller." % code), "display-host-like", code)

    def test_url_and_host_outside_backticks_are_refused(self):
        self.assertEqual(self.check("`fb1.out` see https://example.com/x"), "display-url-like")
        self.assertEqual(self.check("`fb1.out` see www.example"), "display-url-like")
        self.assertEqual(self.check("`fb1.out` see example.com"), "display-host-like")
        self.assertEqual(self.check("see 192.168.0.1 and `fb1.out`"), "display-host-like")
        self.assertEqual(self.check("example.com`x`"), "display-host-like")
        self.assertEqual(self.check("http`x`://"), "display-url-like")
        # between two spans of one line: outside both
        self.assertEqual(self.check("`fb1.out` example.com `motor.speed`"), "display-host-like")

    def test_unpaired_backtick_does_not_switch_the_check_off(self):
        self.assertEqual(self.check("a ` example.com"), "display-host-like")
        self.assertEqual(self.check("`fb1.out` and ` example.com"), "display-host-like")
        self.assertEqual(self.check("`fb1.out`` example.com"), "display-host-like")

    def test_a_line_break_ends_a_span(self):
        self.assertEqual(self.check("`fb1.out\nexample.com`"), "display-host-like")
        self.assertEqual(self.check("`a\nfb1.out`"), "display-host-like")
        self.assertIsNone(self.check("`fb1.out`\n`motor.speed`"))

    def test_one_line_types_keep_the_whole_check(self):
        # title has no host-like check at all now ("host_like": false in policy/limits.json)
        self.assertIsNone(self.check("`fb1.out`", "title"))
        self.assertEqual(self.check("`fb1.out`", "name"), "display-host-like")
        self.assertEqual(self.check("`fb1.out`", "token"), "display-host-like")

    def test_other_rules_still_see_the_span(self):
        self.assertEqual(self.check("`a​b`"), "display-zero-width")
        self.assertEqual(self.check("`" + "a" * 600 + "`"), "display-too-long")

    def test_notes_and_method_through_the_validator(self):
        tree = _tree_with_schema()
        try:
            rel = os.path.join(tree, "support", "demo-alpha", "alpha.json")
            doc = helpers.load(rel)
            key = sorted(doc["statements"])[0]
            entry = doc["statements"][key] if isinstance(doc["statements"][key], dict) else doc["statements"][key][0]
            src = sorted(doc["sources"])[0]
            entry["notes"] = "Only `fb1.out := x;` works, `myTon.ET` does not."
            doc["sources"][src]["method"] = "Compiled `obj.Method();` and `motor.speed := 1;`."
            helpers.save(rel, doc)
            self.assertEqual(validate_tree(tree), [])
            entry["notes"] = "Only fb1.out := x; works."
            helpers.save(rel, doc)
            self.assertEqual([f.code for f in validate_tree(tree)], ["display-host-like"])
        finally:
            helpers.cleanup(tree)

    def test_reason_text_names_the_backticks(self):
        self.assertIn("`fb1.out` between backticks", REASONS["display-host-like"])
        self.assertIn("| `display-host-like` | %s |" % REASONS["display-host-like"], _read("CONTRIBUTING.md"))


# ---------------------------------------------------------------------------
def _schema(name):
    return helpers.load(os.path.join(helpers.REPO, "schema", name))


def _effective_max(prop):
    """Longest string the validator accepts for a string schema: min(display type max_length, maxLength), and the
    pattern's own limit when the schema is a pattern of letters."""
    limits = helpers.load(os.path.join(helpers.REPO, "policy", "limits.json"))
    # a version id has no display type now (its pattern alone limits it)
    n = limits["display_types"][prop["display"]]["max_length"] if "display" in prop else 5000
    if "maxLength" in prop:
        n = min(n, prop["maxLength"])
    if "pattern" in prop:
        m = max(k for k in range(1, n + 1) if re.fullmatch(prop["pattern"].strip("^$"), "A" * k))
        n = min(n, m)
    return n


def validator_limits():
    common = _schema("common.schema.json")["$defs"]
    product = _schema("product.schema.json")["properties"]
    item = _schema("items.schema.json")["properties"]["items"]["items"]["properties"]
    return {
        "notes": _effective_max(common["entry"]["properties"]["notes"]),
        "interface": _effective_max(common["entry"]["properties"]["interface"]),
        "method": _effective_max(common["source"]["properties"]["method"]),
        "source_title": _effective_max(common["source"]["properties"]["title"]),
        "source_location": _effective_max(common["src_ref"]["properties"]["loc"]),
        "value": _effective_max(common["entry"]["properties"]["value"]),
        "version": _effective_max(common["version_id"]),
        "name": _effective_max(product["vendor"]),
        "short_name": _effective_max(product["short_name"]),
        "st_name": _effective_max(product["st_name"]["oneOf"][1]),
        "variant_name": _effective_max(product["variants"]["items"]["properties"]["name"]),
        "item_title": _effective_max(item["title"]),
        "criterion": _effective_max(item["criterion"]),
    }


# (form, field) -> key of the limit the field's description states
STATED = {
    ("support", "notes"): "notes",
    ("support", "method"): "method",
    ("support", "source_title"): "source_title",
    ("support", "source_location"): "source_location",
    ("support", "value"): "value",
    ("support", "version_added"): "version", ("support", "version_removed"): "version",
    ("support", "version_tested"): "version",
    ("product", "version_id"): "version", ("new-product", "versions"): "version",
    ("product", "vendor"): "name", ("product", "name"): "name", ("product", "aliases"): "name",
    ("new-product", "vendor"): "name", ("new-product", "name"): "name",
    ("product", "short_name"): "short_name", ("new-product", "short_name"): "short_name",
    ("product", "st_name"): "st_name", ("new-product", "st_name"): "st_name",
    ("new-product", "variants"): "variant_name",
    ("item", "title"): "item_title", ("item", "title_en"): "item_title",
    ("item", "criterion"): "criterion", ("item", "criterion_en"): "criterion",
}


class FormTextTest(unittest.TestCase):
    """The texts of the generated forms state what the validator requires."""

    def setUp(self):
        self.defs = {f["name"]: f for f in forms.definitions(forms.product_ids(helpers.REPO))}

    def field(self, form, fid):
        return [f for f in self.defs[form]["fields"] if f["id"] == fid][0]

    def test_constants_equal_the_validator(self):
        self.assertEqual(forms.VALIDATOR_MAX, validator_limits())
        self.assertEqual(forms.ALIASES_MAX, _schema("product.schema.json")["properties"]["aliases"]["maxItems"])

    def test_numbers_in_the_form_texts_are_the_validator_limits(self):
        limits = validator_limits()
        for (form, fid), key in sorted(STATED.items()):
            text = self.field(form, fid)["description"]
            en, ja = text.split(" / ", 1)
            n = limits[key]
            self.assertTrue(re.search(r"\b%d characters" % n, en), (form, fid, en))
            self.assertIn("%d 文字まで" % n, ja, (form, fid))
            # no other number of characters
            self.assertEqual(set(re.findall(r"(\d+) characters", en)), {str(n)}, (form, fid))
            self.assertEqual(set(re.findall(r"(\d+) 文字まで", ja)), {str(n)}, (form, fid))
        aliases = self.field("product", "aliases")["description"]
        self.assertIn("Up to %d aliases" % forms.ALIASES_MAX, aliases)
        self.assertIn("%d 個まで" % forms.ALIASES_MAX, aliases)

    def test_status_variants_and_code(self):
        status = self.field("support", "status")["description"]
        self.assertIn("Required for feature items (status-required)", status)
        self.assertIn("機能の項目では必ず選びます", status)
        for form in ("support",):
            v = self.field(form, "variants")["description"]
            self.assertIn("Empty means every variant of the product", v)
            self.assertIn("products/<product>.json (variants)", v)
            self.assertIn("空欄なら、その製品のすべての派生が対象です", v)
            for fid in ("notes", "method"):
                d = self.field(form, fid)["description"]
                self.assertIn("between backticks", d, (form, fid))
            # the Japanese text says it at the notes field; the method field below points to it
            self.assertIn("バッククォートで囲んでください", self.field(form, "notes")["description"])
            self.assertIn("コードの書き方は「注記」の欄と同じです", self.field(form, "method")["description"])
        # the form "several answers at once" has no notes field: its method field says it in full
        self.assertIn("バッククォートで囲んでください", self.field("answers", "method")["description"])

    def test_intro_says_how_to_choose_the_status_and_links_the_rest(self):
        for form in ("support",):
            intro = self.defs[form]["intro"]
            self.assertNotIn("first", intro)
            self.assertNotIn("先に", intro)
            for word in ("`yes`", "`partial`", "`no`", "How to choose the status", "yes・partial・no のどれを選ぶか", "(../blob/main/docs/judging.md)", "(../blob/main/CONTRIBUTING.md)"):
                self.assertIn(word, intro, (form, word))
            # said once, at the field that asks for it: the parts of a source, the required notes, the consent
            for word in ("`tested`", "own words", "自分の言葉", "Notes", "注記"):
                self.assertNotIn(word, intro, (form, word))
            self.assertIn("own words", self.field(form, "consent")["options"][0])
            self.assertIn("partial", self.field(form, "notes")["description"])
        self.assertIn("`restriction`", self.defs["support"]["intro"])
        self.assertNotIn("row", self.defs)
        for form in ("product", "new-product", "item", "host"):
            intro = self.defs[form]["intro"]
            self.assertIn("(../blob/main/CONTRIBUTING.md)", intro, form)
            self.assertNotIn("first", intro, form)

    def test_links_name_files_of_the_repository(self):
        for form in self.defs.values():
            for target in re.findall(r"\]\(\.\./blob/main/([^)]+)\)", form["intro"]):
                self.assertTrue(os.path.isfile(os.path.join(helpers.REPO, *target.split("/"))), target)
        policy = helpers.load(os.path.join(helpers.REPO, "policy", "automerge.json"))
        self.assertEqual(policy["repository"]["default_branch"], "main")


# ---------------------------------------------------------------------------
def _section(text, heading):
    start = text.index("\n" + heading + "\n")
    end = text.find("\n### ", start + 1)
    return text[start:end]


class ManyAnswersTest(unittest.TestCase):
    """CONTRIBUTING.md, "Many answers at once" (English) and "まとめて多くの回答を送る" (Japanese)."""

    def setUp(self):
        self.text = _read("CONTRIBUTING.md")
        self.en = _section(self.text, "### Many answers at once")
        self.ja = _section(self.text, "### まとめて多くの回答を送る")

    def test_the_complete_example_passes_the_validator(self):
        block = re.search(r"```json\n(.*?)\n```", self.en, re.S).group(1)
        example = json.loads(block)
        self.assertEqual((example["product"], example["area"]), ("example-tool", "types"))
        tmp = helpers.new_tmp()
        try:
            tree = os.path.join(tmp, "tree")
            for d in ("items", "spec", "schema", "policy", "products"):
                shutil.copytree(os.path.join(helpers.REPO, d), os.path.join(tree, d))
            helpers.save(os.path.join(tree, "products", "example-tool.json"),
                         {"id": "example-tool", "vendor": "Example Vendor", "name": "Example Tool",
                          "short_name": "Example", "aliases": [], "st_name": "ST", "based_on": None, "url": None,
                          "variants": [{"id": "default", "name": "Default"}], "default_variant": "default",
                          "versions": [{"id": "V2.1", "date": "2026-01"}]})
            hosts = os.path.join(tree, "policy", "source-hosts.json")
            doc = helpers.load(hosts)
            doc["products"]["example-tool"] = [{"host": "www.example.com", "path_prefix": "/manual/"}]
            helpers.save(hosts, doc)
            os.makedirs(os.path.join(tree, "support", "example-tool"))
            with open(os.path.join(tree, "support", "example-tool", "types.json"), "w", encoding="utf-8",
                      newline="\n") as f:
                f.write(block + "\n")
            self.assertEqual(validate_tree(tree), [])
            # the example uses code between backticks; without them the notes are refused
            notes = example["statements"]["types.integer.lint"]["notes"]
            example["statements"]["types.integer.lint"]["notes"] = notes.replace("`", "")
            helpers.save(os.path.join(tree, "support", "example-tool", "types.json"), example)
            self.assertEqual([f.code for f in validate_tree(tree)], ["display-host-like"])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_limits_are_the_policy_values(self):
        policy = helpers.load(os.path.join(helpers.REPO, "policy", "automerge.json"))["limits"]
        limits = helpers.load(os.path.join(helpers.REPO, "policy", "limits.json"))
        wanted = {k: policy[k] for k in ("max_changed_files", "max_statements_per_submission", "max_open_per_author",
                                         "max_merges_per_author_per_day", "max_unfavourable_per_product_per_day")}
        wanted["json.max_file_bytes"] = limits["json"]["max_file_bytes"]
        for name, section in (("en", self.en), ("ja", self.ja)):
            for key, value in wanted.items():
                at = section.index("`%s`" % key)
                numbers = re.findall(r"\d+", section[max(0, at - 80):at].replace("UTC", ""))
                self.assertEqual(int(numbers[-1]), value, (name, key))

    def test_commands_and_links(self):
        for section in (self.en, self.ja):
            for cmd in ("python -I -B compat.py template --tree . --product ", "python -I -B compat.py validate ."):
                self.assertIn(cmd, section)
        for readme, anchor in (("README.md", "CONTRIBUTING.md#many-answers-at-once"),
                               ("README.md", "CONTRIBUTING.md#for-makers-and-their-staff"),
                               ("README.ja.md", "CONTRIBUTING.md#まとめて多くの回答を送る"),
                               ("README.ja.md", "CONTRIBUTING.md#メーカーとその社員の方へ")):
            self.assertIn("](%s)" % anchor, _read(readme), (readme, anchor))
        for heading in ("### Many answers at once", "### For makers and their staff", "### まとめて多くの回答を送る",
                        "### メーカーとその社員の方へ"):
            self.assertIn("\n" + heading + "\n", self.text)


# ---------------------------------------------------------------------------
class AddedHostsTest(unittest.TestCase):
    """Documents opened without login (2026-11-28) on the hosts added to policy/source-hosts.json."""

    OPENED = {
        "gxworks3": [
            "https://dl.mitsubishielectric.com/dl/fa/document/manual/plc/sh081215eng/sh081215engav.pdf",
            "https://dl.mitsubishielectric.com/dl/fa/document/manual/plc/sh081265eng/sh081265engq.pdf",
            "https://dl.mitsubishielectric.com/dl/fa/document/manual/plcf/jy997d55701/jy997d55701m.pdf"],
        "studio5000": [
            "https://www.rockwellautomation.com/en-us/docs/studio-5000-logix-designer/38-02/releasenotesmainenu-ditamap/"
            "studio-5000-logix-designer-application-release-not.html",
            "https://www.rockwellautomation.com/en-us/docs/studio-5000-logix-designer/38-00/contents-ditamap.html",
            "https://literature.rockwellautomation.com/idc/groups/literature/documents/pm/1756-pm007_-en-p.pdf",
            "https://literature.rockwellautomation.com/idc/groups/literature/documents/pm/1756-pm018_-en-p.pdf",
            "https://literature.rockwellautomation.com/idc/groups/literature/documents/rm/1756-rm003_-en-p.pdf"],
        "sysmac-studio": [
            "https://www.fa.omron.co.jp/product/tool/454/sysmac-studio/",
            "https://www.fa.omron.co.jp/product/tool/454/sysmac-studio/j1_doc.html",
            "https://www.fa.omron.co.jp/product/tool/454/sysmac-studio/os-requirements.html"],
    }
    # opened, but behind a login (not covered by the added prefixes)
    LOGIN = {
        "sysmac-studio": ["https://www.fa.omron.co.jp/data_pdf/mnu/sbca-470an_sysmac-se2___.pdf",
                          "https://www.fa.omron.co.jp/product/tool/html-manual/ja-jp/index.html"],
    }

    def setUp(self):
        self.hosts = helpers.load(os.path.join(helpers.REPO, "policy", "source-hosts.json"))["products"]
        self.max_length = helpers.load(os.path.join(helpers.REPO, "policy", "limits.json"))["url"]["max_length"]

    def test_accepted_for_its_product(self):
        for pid, urls in self.OPENED.items():
            for url in urls:
                self.assertIsNone(check_url(url, self.hosts[pid], self.max_length), (pid, url))

    def test_refused_for_another_product(self):
        for pid, urls in self.OPENED.items():
            for other in sorted(set(self.hosts) - {pid}):
                for url in urls:
                    self.assertEqual(check_url(url, self.hosts[other], self.max_length), "url-host-not-listed",
                                     (pid, other, url))

    def test_pages_behind_a_login_are_not_covered(self):
        for pid, urls in self.LOGIN.items():
            for url in urls:
                self.assertEqual(check_url(url, self.hosts[pid], self.max_length), "url-path-prefix", (pid, url))


if __name__ == "__main__":
    unittest.main()
