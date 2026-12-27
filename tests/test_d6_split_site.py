"""site-keys on the split site: spec/pages.json names the manuscripts, --strict also checks the generated pages.

Fixture site (built here, no real site): manuscripts iec_61131-3/index.src.html (alpha.lit, alpha.func) and
oo.src.html (beta.obj); entry pages index.html and oo.html (no keys); generated pages ref/alpha.lit.html,
ref/alpha.func.html (index) and ref/beta.obj.html (oo). Data tree: the "valid" fixture with spec/pages.json naming
the two manuscripts; the bundled snapshot is exported from a build of that tree.
"""

import io
import json
import os
import shutil
import unittest

from tests import helpers
from tools import site_keys
from tools.compat.validate import load_tree

MANUSCRIPT = ('<html><body data-compat-page="%s">\n<h2>Intro</h2>\n<p>x</p>\n%s</body></html>\n')
ENTRY = ('<html><body data-compat-page="%s" data-split="entry">\n<h2>Intro</h2>\n<p>x</p>\n'
         '<div id="split_tree"><ul><li><a href="./ref/x.html">x</a></li></ul></div>\n</body></html>\n')
REF = '<html><body data-compat-page="%s" data-split="ref">\n%s</body></html>\n'
HEADINGS = {"alpha.lit": "Literals", "alpha.func": "Functions", "beta.obj": "Objects"}
PAGES = {"index": ["alpha.lit", "alpha.func"], "oo": ["beta.obj"]}
REGEN = "regenerate the pages of the site from iec_61131-3/%s.src.html with the site's page generator (gen_pages.py"


def heading(key, tag="h3", text=None):
    return '<%s data-compat="%s">%s</%s>\n<p>text</p>\n' % (tag, key, HEADINGS.get(key, key) if text is None else text,
                                                            tag)


class SplitSiteTest(unittest.TestCase):
    """site-keys --strict on a split fixture site."""

    @classmethod
    def setUpClass(cls):
        cls.tree = helpers.materialize("valid")
        cls.tmp = os.path.dirname(cls.tree)
        helpers.save(os.path.join(cls.tree, "spec", "pages.json"), {"pages": [
            {"id": "index", "file": "iec_61131-3/index.src.html"}, {"id": "oo", "file": "iec_61131-3/oo.src.html"}]})
        cls.clean = os.path.join(cls.tmp, "clean-site")
        d = os.path.join(cls.clean, "iec_61131-3")
        os.makedirs(os.path.join(d, "ref"))
        for page, keys in PAGES.items():
            write(os.path.join(d, page + ".src.html"), MANUSCRIPT % (page, "".join(heading(k) for k in keys)))
            write(os.path.join(d, page + ".html"), ENTRY % page)
            for k in keys:
                write(os.path.join(d, "ref", k + ".html"), REF % (page, heading(k)))
        out = os.path.join(cls.tmp, "build")
        code, res, _ = helpers.run_cli_json("build", "--tree", cls.tree, "--reviewed-tree", cls.tree, "--out", out,
                                            "--generated-at", "2026-11-20T00:00:00Z")
        assert code == 0, res
        snap = os.path.join(d, "compat", "snapshot", "v1")
        for args in (["--page", "index"], ["--page", "oo"], ["--renames"]):
            code, res, _ = helpers.run_cli_json("export-snapshot", "--dist", out, *args, "--out", snap)
            assert code == 0, res

    @classmethod
    def tearDownClass(cls):
        helpers.cleanup(cls.tree)

    def setUp(self):
        self.site = os.path.join(self.tmp, "site-" + self._testMethodName)
        shutil.copytree(self.clean, self.site)
        self.d = os.path.join(self.site, "iec_61131-3")

    def tearDown(self):
        shutil.rmtree(self.site, ignore_errors=True)

    # helpers -----------------------------------------------------------------
    def path(self, rel):
        return os.path.join(self.d, *rel.split("/"))

    def put(self, rel, text):
        write(self.path(rel), text)

    def strict(self):
        out = io.StringIO()
        code = site_keys.compare_command(self.site, self.tree, out, strict=True)
        lines = out.getvalue().splitlines()
        return code, [ln.split("\t")[0] for ln in lines[:-1]], lines

    def expect(self, codes):
        """Exactly these codes (in this order); every line has a fix; the count line matches."""
        code, found, lines = self.strict()
        self.assertEqual(found, codes, lines)
        self.assertEqual(code, 1 if codes else 0, lines)
        for ln in lines[:-1]:
            self.assertEqual(len(ln.split("\t")), 3, ln)
            self.assertIn("\tfix: ", ln)
        self.assertEqual(lines[-1], "strict: %d finding(s)" % len(codes))
        return lines[:-1]

    def assert_regen(self, line, page="index"):
        self.assertIn(REGEN % page, line)
        self.assertIn("do not edit generated pages by hand", line)

    def cli(self):
        """The command line on the same site: no traceback."""
        code, out, err = helpers.run_cli("site-keys", self.site, "--tree", self.tree, "--strict")
        self.assertNotIn("Traceback", err)
        return code, out

    # clean ---------------------------------------------------------------------
    def test_clean_split_fixture_has_no_finding(self):
        self.expect([])
        code, out = self.cli()
        self.assertEqual((code, out.strip()), (0, "strict: 0 finding(s)"))

    def test_default_mode_reads_the_manuscripts(self):
        out = io.StringIO()
        code = site_keys.compare_command(self.site, self.tree, out)
        rep = json.loads(out.getvalue())
        self.assertEqual((code, rep["pages"], rep["problems"], rep["item_sections_not_on_page"]),
                         (0, {"index": 2, "oo": 1}, [], []))

    # the four new codes ------------------------------------------------------------
    def test_key_missing_on_the_generated_pages(self):
        self.put("ref/alpha.func.html", REF % ("index", "<h3>Functions</h3>\n<p>text</p>\n"))
        lines = self.expect(["drift-generated-key-missing"])
        self.assertIn("alpha.func at iec_61131-3/index.src.html:6: on none of the 3 generated pages of index", lines[0])
        self.assert_regen(lines[0])

    def test_extra_key_on_a_generated_page(self):
        self.put("ref/alpha.lit.html", REF % ("index", heading("alpha.lit") + heading("alpha.new", "h4")))
        lines = self.expect(["drift-generated-key-extra"])
        self.assertIn("alpha.new at iec_61131-3/ref/alpha.lit.html:4: not in the manuscript iec_61131-3/index.src.html",
                      lines[0])
        self.assert_regen(lines[0])

    def test_same_key_on_two_generated_pages(self):
        self.put("ref/alpha.func.html", REF % ("index", heading("alpha.func") + heading("alpha.lit")))
        lines = self.expect(["drift-generated-key-duplicate"])
        self.assertIn("alpha.lit at iec_61131-3/ref/alpha.func.html:4, iec_61131-3/ref/alpha.lit.html:2 "
                      "(manuscript iec_61131-3/index.src.html:4)", lines[0])
        self.assert_regen(lines[0])

    def test_same_key_twice_on_one_generated_page(self):
        self.put("ref/alpha.lit.html", REF % ("index", heading("alpha.lit") + heading("alpha.lit")))
        lines = self.expect(["drift-generated-key-duplicate"])
        self.assertIn("alpha.lit at iec_61131-3/ref/alpha.lit.html:2, iec_61131-3/ref/alpha.lit.html:4", lines[0])

    def test_heading_text_changed_on_a_generated_page(self):
        self.put("ref/alpha.lit.html", REF % ("index", heading("alpha.lit", text="Literal values")))
        lines = self.expect(["drift-generated-heading-differs"])
        self.assertIn('alpha.lit: manuscript iec_61131-3/index.src.html:4 <h3> "Literals", generated '
                      'iec_61131-3/ref/alpha.lit.html:2 <h3> "Literal values"', lines[0])
        self.assert_regen(lines[0])

    def test_heading_tag_changed_on_a_generated_page(self):
        self.put("ref/beta.obj.html", REF % ("oo", heading("beta.obj", "h4")))
        lines = self.expect(["drift-generated-heading-differs"])
        self.assertIn('beta.obj: manuscript iec_61131-3/oo.src.html:4 <h3> "Objects", generated '
                      'iec_61131-3/ref/beta.obj.html:2 <h4> "Objects"', lines[0])
        self.assert_regen(lines[0], "oo")

    def test_markup_inside_the_heading_is_compared_as_text(self):
        self.put("ref/alpha.lit.html", REF % ("index", '<h3 data-compat="alpha.lit"><a href="#x">Literals</a></h3>\n'))
        self.expect([])

    # key problems of scan_page on generated pages -----------------------------------
    def test_malformed_key_on_a_generated_page(self):
        self.put("ref/alpha.lit.html", REF % ("index", heading("Alpha.Lit")))
        lines = self.expect(["drift-page-problem", "drift-generated-key-missing"])
        self.assertTrue(lines[0].startswith("drift-page-problem\tref/alpha.lit.html:2: malformed key\t"), lines)
        self.assert_regen(lines[0])
        self.assertIn("alpha.lit at iec_61131-3/index.src.html:4", lines[1])

    def test_attribute_twice_unquoted_and_stray_on_a_generated_page(self):
        self.put("ref/alpha.lit.html", REF % ("index", '<h3 data-compat="alpha.lit" data-compat="x">Literals</h3>\n'
                                                       "<h4 data-compat=alpha.y>Y</h4>\n"
                                                       '<p data-compat="z">p</p>\n'))
        lines = self.expect(["drift-page-problem"] * 3)
        self.assertEqual([ln.split("\t")[1] for ln in lines],
                         ["ref/alpha.lit.html:2: data-compat appears 2 times in one tag",
                          "ref/alpha.lit.html:3: data-compat value is not double-quoted",
                          "ref/alpha.lit.html:4: stray data-compat attribute outside its allowed tag"])

    def test_whole_manuscript_rules_are_not_applied_to_generated_pages(self):
        # a keyed heading followed directly by a keyed child: on the manuscript a problem, on a generated page not
        self.put("ref/alpha.lit.html", REF % ("index", '<h3 data-compat="alpha.lit">Literals</h3>\n'
                                                       '<h4 data-compat="alpha.lit.x">X</h4>\n<p>t</p>\n'))
        lines = self.expect(["drift-generated-key-extra"])
        self.assertIn("alpha.lit.x at iec_61131-3/ref/alpha.lit.html:3", lines[0])

    def test_generated_page_with_the_body_value_of_another_listed_id(self):
        # the page counts for oo: its key is extra for oo and missing for index
        self.put("ref/alpha.func.html", REF % ("oo", heading("alpha.func")))
        lines = self.expect(["drift-generated-key-missing", "drift-generated-key-extra"])
        self.assertIn("alpha.func at iec_61131-3/index.src.html:6: on none of the 2 generated pages of index",
                      lines[0])
        self.assertIn("alpha.func at iec_61131-3/ref/alpha.func.html:2: not in the manuscript "
                      "iec_61131-3/oo.src.html", lines[1])
        self.assert_regen(lines[1], "oo")

    def test_two_body_tags_on_a_generated_page(self):
        self.put("ref/alpha.lit.html", REF % ("index", heading("alpha.lit")) + '<body data-compat-page="index">\n')
        # as on a manuscript: the body count, and both data-compat-page attributes are outside an allowed tag
        lines = self.expect(["drift-page-problem"] * 3)
        self.assertEqual([ln.split("\t")[1] for ln in lines],
                         ["ref/alpha.lit.html: expected one body start tag, found 2",
                          "ref/alpha.lit.html:1: stray data-compat-page attribute outside its allowed tag",
                          "ref/alpha.lit.html:5: stray data-compat-page attribute outside its allowed tag"])

    # files that are not generated pages -----------------------------------------------
    def test_ref_file_declaring_an_unlisted_id(self):
        self.put("ref/gamma.x.html", REF % ("gamma", heading("gamma.x")))
        lines = self.expect(["drift-file-without-page"])
        self.assertIn("drift-file-without-page\tiec_61131-3/ref/gamma.x.html (gamma)\t", lines[0])
        self.assertIn("spec/pages.json", lines[0])

    def test_unreadable_generated_page(self):
        with open(self.path("ref/alpha.func.html"), "ab") as f:
            f.write(b"\xff")
        lines = self.expect(["drift-page-unreadable"])
        self.assertIn("iec_61131-3/ref/alpha.func.html (UnicodeDecodeError)", lines[0])
        self.assert_regen(lines[0])
        code, out = self.cli()
        self.assertEqual(code, 1, out)

    # odd folder shapes -------------------------------------------------------------
    def test_ref_is_a_file(self):
        shutil.rmtree(self.path("ref"))
        self.put("ref", "not a folder\n")
        # the entry pages are the only generated pages: every key of the manuscripts is missing there
        self.expect(["drift-generated-key-missing"] * 3)
        self.assertEqual(self.cli()[0], 1)

    def test_folder_named_like_a_page_under_ref(self):
        os.makedirs(self.path("ref/x.html"))
        self.expect([])
        self.assertEqual(self.cli()[0], 0)

    def test_empty_ref_folder(self):
        shutil.rmtree(self.path("ref"))
        os.makedirs(self.path("ref"))
        self.expect(["drift-generated-key-missing"] * 3)

    def test_no_generated_page_at_all_is_not_checked_further(self):
        shutil.rmtree(self.path("ref"))
        os.makedirs(self.path("ref"))
        os.remove(self.path("index.html"))
        os.remove(self.path("oo.html"))
        self.expect([])

    def test_stray_copies_of_a_page(self):
        # a keyed copy of the manuscript left in the folder is a generated page of index: its keys are duplicates
        shutil.copyfile(self.path("index.src.html"), self.path("index_old.html"))
        lines = self.expect(["drift-generated-key-duplicate"] * 2)
        self.assertIn("alpha.func at iec_61131-3/index_old.html:6, iec_61131-3/ref/alpha.func.html:2", lines[0])
        # a copy without keys is not reported (documented limit)
        self.put("index_old.html", ENTRY % "index")
        self.expect([])

    def test_stray_copy_on_a_site_that_is_not_split(self):
        # without entry and ref pages the copy is the only generated page of index: the keys are missing there
        shutil.rmtree(self.path("ref"))
        os.remove(self.path("index.html"))
        os.remove(self.path("oo.html"))
        self.put("index_old.html", ENTRY % "index")
        lines = self.expect(["drift-generated-key-missing"] * 2)
        self.assertIn("on none of the 1 generated pages of index", lines[0])

    # the cap ---------------------------------------------------------------------
    def test_at_most_50_lines_per_data_page_then_one_more_line(self):
        self.put("ref/alpha.lit.html", REF % ("index", heading("alpha.lit") +
                                              "".join(heading("alpha.n%02d" % i) for i in range(60))))
        self.put("ref/beta.obj.html", REF % ("oo", heading("beta.obj") +
                                             "".join(heading("beta.n%02d" % i) for i in range(53))))
        code, found, lines = self.strict()
        self.assertEqual(code, 1)
        self.assertEqual(found, ["drift-generated-key-extra"] * 50 + ["... and 10 more"] +
                         ["drift-generated-key-extra"] * 50 + ["... and 3 more"], lines)
        self.assertEqual(lines[50].split("\t")[1],
                         "index: drift-generated-* findings of this data page not shown "
                         "(manuscript iec_61131-3/index.src.html)")
        self.assert_regen(lines[50])
        self.assertEqual(lines[-1], "strict: 113 finding(s)")    # 60 + 53: the lines not shown are counted

    def test_exactly_50_lines_has_no_more_line(self):
        self.put("ref/alpha.lit.html", REF % ("index", heading("alpha.lit") +
                                              "".join(heading("alpha.n%02d" % i) for i in range(50))))
        self.expect(["drift-generated-key-extra"] * 50)

    # the existing checks on a split site use the manuscripts ------------------------------
    def test_section_without_heading_uses_the_manuscript(self):
        self.put("index.src.html", MANUSCRIPT % ("index", heading("alpha.lit")))
        lines = self.expect(["drift-generated-key-extra", "drift-section-without-heading"])
        self.assertIn("alpha.func at iec_61131-3/ref/alpha.func.html:2", lines[0])

    def test_duplicate_key_check_does_not_count_generated_pages(self):
        # every key is on its manuscript and on one generated page: no drift-key-duplicate (clean fixture); a key
        # on two manuscripts still is one
        self.put("oo.src.html", MANUSCRIPT % ("oo", heading("beta.obj") + heading("alpha.lit")))
        lines = self.expect(["drift-generated-key-missing", "drift-key-duplicate"])
        self.assertIn("alpha.lit at iec_61131-3/oo.src.html:6: on none of the 2 generated pages of oo", lines[0])
        self.assertIn("alpha.lit at iec_61131-3/index.src.html:4, iec_61131-3/oo.src.html:6", lines[1])

    def test_manuscript_rule_still_applies_to_the_manuscript(self):
        self.put("index.src.html", MANUSCRIPT % ("index", '<h3 data-compat="alpha.lit">Literals</h3>\n'
                                                          '<h4 data-compat="alpha.func">Functions</h4>\n<p>t</p>\n'))
        self.put("ref/alpha.func.html", REF % ("index", heading("alpha.func", "h4")))
        lines = self.expect(["drift-page-problem"])
        self.assertIn("keyed heading 'alpha.lit' has a keyed descendant 'alpha.func'", lines[0])
        self.assertIn("correct the heading or body tag in iec_61131-3/index.src.html", lines[0])


class RepositoryPageListTest(unittest.TestCase):
    """spec/pages.json of the repository names the manuscripts of the split site."""

    def test_files_are_the_manuscripts(self):
        doc = helpers.load(os.path.join(helpers.REPO, "spec", "pages.json"))
        files = {p["id"]: p["file"] for p in doc["pages"]}
        self.assertEqual(sorted(files), ["index", "oo", "stdpou"])
        for page, rel in sorted(files.items()):
            self.assertEqual(rel, "iec_61131-3/%s.src.html" % page,
                             "spec/pages.json: the file of page %r must be the manuscript iec_61131-3/%s.src.html. "
                             "The site is split: the manuscripts hold every data-compat key and the generated "
                             "iec_61131-3/%s.html is an entry page without keys, so naming it would make "
                             "site-keys report every section as missing (docs/operations.md chapter 10)"
                             % (page, page, page))

    def test_validation_accepts_the_manuscript_names(self):
        tree, findings = load_tree(helpers.REPO)
        self.assertEqual(findings, [])
        self.assertEqual(tree.page_files, {p: "iec_61131-3/%s.src.html" % p for p in ("index", "oo", "stdpou")})
        self.assertEqual([p for p, _ in site_keys.load_pages(helpers.REPO)], [p for p, _ in site_keys.PAGES])


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


if __name__ == "__main__":
    unittest.main()
