"""Repository texts and published marks (D39, revised in D48):

- the row labels of spec/rows.json are our own short words; the rows follow IEC 61131-3 edition 4 (no year),
  and the built files write the edition "4";
- owner rule of 2026-12-12 (D68, replacing the decision of 2026-12-05): the documents say that the data is based
  on IEC 61131-3 and follows edition 4 where editions 3 and 4 differ, and that the elements of edition 4 that
  edition 3 does not have are marked (the rows marked ed4_element, counted from spec/rows.json; in the READMEs
  and at the top of CONTRIBUTING and docs/judging.md; since D47 without the posting help about edition 3
  numbers);
- the products are ordered by name (tests/test_d7_product_order.py checks first) and none has a place or a mark of
  its own (S119); a tree that names own_products still marks them (own_product), and the notices of the overview
  carry the address of the form for a correction or removal request;
- LICENSE, the READMEs and CONTRIBUTING state CC0 1.0 for everything we wrote, with no list of parts left
  out; the consent says that nothing was copied;
- the automation writes no GitHub login into commits or comments (the submission number only);
- D48: the Siemens rows file has a short source title without a year or an edition, and its row statements
  have no loc and no given_as; a pull request that changes a support/<product>/_rows.json file is refused
  (path-not-allowed).
"""

import json
import os
import re
import shutil
import unittest

from tests import helpers
from tests.p2util import NOW, Scenario, jbytes
from tools.compat import automation, build, forms
from tools.compat import judge as J
from tools.compat.collect import day_counts
from tools.compat.gh import ApiError, GitHub
from tools.compat.validate import load_tree

BOT = "github-actions[bot]"
SIEMENS_ROWS = "support/siemens-step7-tia/_rows.json"


def _read(rel):
    with open(os.path.join(helpers.REPO, *rel.split("/")), encoding="utf-8") as f:
        return f.read()


NOTICES = {"own_product_en": "Demo Alpha is made by the owner.", "own_product_ja": "Demo Alpha はオーナーの製品です。",
           "contact_en": "Ask for a correction with the page form.", "contact_ja": "訂正はページのフォームで頼めます。"}


class RowLabelsTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.doc = helpers.load(os.path.join(helpers.REPO, "spec", "rows.json"))

    def test_edition_and_rows(self):
        self.assertEqual(self.doc["edition"], "4")
        self.assertEqual(len(self.doc["rows"]), 943)

    def test_every_row_has_both_labels(self):
        for r in self.doc["rows"]:
            with self.subTest(row=r["id"]):
                self.assertTrue(r["label_en"].strip())
                self.assertTrue(r["label_ja"].strip())
                self.assertLessEqual(max(len(r["label_en"]), len(r["label_ja"])), 120)

    def test_labels_are_distinct(self):
        # the row master has no table numbers since D49c2: no two rows share a label at all
        seen = {}
        for r in self.doc["rows"]:
            key = r["label_en"]
            self.assertNotIn(key, seen, "%s and %s share a label" % (seen.get(key), r["id"]))
            seen[key] = r["id"]


class PublishedTest(unittest.TestCase):
    """A build of the valid fixture with demo-alpha as the owner's product."""

    @classmethod
    def setUpClass(cls):
        cls.tree = helpers.materialize("valid")
        cls.out = helpers.new_tmp()
        helpers.save(os.path.join(cls.tree, "policy", "display.json"),
                     {"product_order": {"first": ["demo-beta"], "last": ["demo-alpha"], "basis": "Test order."},
                      "own_products": ["demo-alpha"], "notices": NOTICES})
        _tree, findings = load_tree(cls.tree)
        assert findings == [], findings
        build.build(cls.tree, cls.tree, cls.out)
        cls.files = {}
        for base, _dirs, names in os.walk(cls.out):
            for name in names:
                path = os.path.join(base, name)
                with open(path, encoding="utf-8") as f:
                    cls.files[os.path.relpath(path, cls.out).replace(os.sep, "/")] = f.read()

    @classmethod
    def tearDownClass(cls):
        helpers.cleanup(cls.tree)
        shutil.rmtree(cls.out, ignore_errors=True)

    def test_overview_notices(self):
        # in the overview, which the site bundles (overview.js); the manifest stays as it was
        self.assertNotIn("notices", json.loads(self.files["v1/manifest.json"]))
        n = json.loads(self.files["v1/overview.json"])["notices"]
        self.assertEqual(n["own_products"], ["demo-alpha"])
        for k, v in NOTICES.items():
            self.assertEqual(n[k], v)
        self.assertEqual(n["contact_url"], "https://github.com/OWNER/REPO/issues/new?template=page.yml&page=compat")

    def test_own_product_flag(self):
        ov = json.loads(self.files["v1/overview.json"])
        self.assertEqual(ov["edition"], "4")
        flags = {p["id"]: p.get("own_product") for p in ov["products"]}
        self.assertEqual(flags, {"demo-beta": None, "demo-alpha": True})
        self.assertEqual([p["id"] for p in ov["products"]], ["demo-beta", "demo-alpha"])
        pages = [rel for rel in self.files if rel.startswith("v1/pages/")]
        self.assertTrue(pages)
        for rel in pages:
            page = json.loads(self.files[rel])
            self.assertEqual({p["id"]: p.get("own_product") for p in page["products"]}, flags, rel)

    def test_without_notices_nothing_is_added(self):
        tree = helpers.materialize("valid")
        out = helpers.new_tmp()
        try:
            build.build(tree, tree, out)
            ov = helpers.load(os.path.join(out, "v1", "overview.json"))
            self.assertNotIn("notices", ov)
            self.assertFalse([p for p in ov["products"] if "own_product" in p])
        finally:
            helpers.cleanup(tree)
            shutil.rmtree(out, ignore_errors=True)


class RepositoryPolicyTest(unittest.TestCase):

    def test_no_product_is_marked_or_placed_apart(self):
        doc = helpers.load(os.path.join(helpers.REPO, "policy", "display.json"))
        self.assertEqual(doc["own_products"], [])            # S119: every product is listed alike
        self.assertEqual(doc["product_order"]["last"], [])
        self.assertNotIn("expected", json.dumps(doc).lower())
        self.assertIn("alphabetical", doc["product_order"]["basis"])
        self.assertEqual(sorted(doc["notices"]), ["contact_en", "contact_ja"])
        self.assertTrue(all(doc["notices"].values()))


class NoLoginTest(unittest.TestCase):

    def test_commit_message_and_comments_name_no_login(self):
        d = J._d("merge", None, 11, [], product="demo-alpha")
        title, body = automation.commit_message(5, "example-user", d)
        self.assertNotIn("example-user", title + body)
        self.assertNotIn("Contributor", body)
        self.assertIn("Compat-Submission: 5", body)
        text = automation.render_comment(d, 5, "example-user")
        self.assertNotIn("example-user", text)
        self.assertIn("Submission #5.", text)
        text = automation.render_comment(d, 7, "example-user", issue=6)
        self.assertIn("Submission #6 (pull request #7).", text)
        self.assertNotIn("example-user", text)


class GoneIssueDayCountTest(unittest.TestCase):
    """The daily count reads the contributor of a merged bot pull request from its form Issue. An Issue that is
    gone (404, or 410 when the owner deleted it) leaves that merge out of the per-person count only; the other
    counts and the judgments of the day go on."""

    def setUp(self):
        self.s = Scenario()
        self.addCleanup(self.s.close)
        d = J._d("merge", None, 11, [], product="demo-alpha", unfavourable=2)
        for k, number in enumerate((60, 61, 62)):
            title, body = automation.commit_message(number, "example-user", d)
            self.s.fake.add_day_commit(title + "\n\n" + body, merged_pull=number, author="example-user",
                                       issue=160 + k)
        self.repo = {"full_name": "OWNER/REPO", "bot_logins": [BOT], "issue_branch_prefix": "compat/issue-"}

    def counts(self):
        return day_counts(GitHub(self.s.fake, "OWNER/REPO"), "main", NOW, BOT, [BOT], self.repo)

    def test_fake_answers_410_for_a_deleted_issue(self):
        self.s.fake.deleted_issues.add(160)
        with self.assertRaises(ApiError) as cm:
            GitHub(self.s.fake, "OWNER/REPO").get_issue(160)
        self.assertEqual(cm.exception.status, 410)

    def test_deleted_and_missing_issues_are_left_out_of_the_person_count_only(self):
        self.assertEqual(self.counts()["by_author"], {"example-user": 3})
        self.s.fake.deleted_issues.add(160)              # 410 Gone
        del self.s.fake.issues[161]                      # 404 Not Found
        c = self.counts()
        self.assertEqual(c["by_author"], {"example-user": 1})
        self.assertEqual(c["unfavourable"], {"demo-alpha": 6})

    def test_other_errors_still_stop_the_count(self):
        self.s.fake.fail.add("/repos/OWNER/REPO/issues/160")
        with self.assertRaises(ApiError):
            self.counts()

    def test_judgment_of_the_day_goes_on_with_a_deleted_issue(self):
        self.s.fake.deleted_issues.add(160)
        self.s.pr(71, {"support/demo-alpha/alpha.json": self.s.edited(
            "support/demo-alpha/alpha.json", lambda doc: doc["statements"]["alpha.lit.one"].update(notes="x"))})
        d = self.s.judge(71)
        self.assertEqual((d.outcome, d.codes()), ("merge", []), d)


class RowsFileTest(unittest.TestCase):
    """D48: pull requests that change a rows file. S75: the Siemens rows file (the only rows file, which took no
    part in any published state) was removed, so no product has data that the others cannot have."""

    def test_no_product_has_a_rows_file(self):
        self.assertFalse(os.path.exists(os.path.join(helpers.REPO, *SIEMENS_ROWS.split("/"))))
        support = os.path.join(helpers.REPO, "support")
        for product in sorted(os.listdir(support)):
            with self.subTest(product=product):
                self.assertFalse(os.path.exists(os.path.join(support, product, "_rows.json")))

    def test_repository_policy_allows_no_rows_file(self):
        doc = helpers.load(os.path.join(helpers.REPO, "policy", "automerge.json"))
        for path in (SIEMENS_ROWS, "support/demo-alpha/_rows.json"):
            with self.subTest(path=path):
                self.assertIsNone(J.classify(path, doc))
        self.assertEqual(J.classify("support/siemens-step7-tia/alpha.json", doc), "support")

    def test_pull_request_changing_a_rows_file_is_refused(self):
        s = Scenario()
        self.addCleanup(s.close)
        rel = "support/demo-alpha/_rows.json"
        s.pr(72, {rel: s.edited(rel, lambda doc: doc["rows"]["demo.sfc.step"].update(status="no"))})
        d = s.judge(72)
        self.assertEqual((d.outcome, d.codes()), ("reject", ["path-not-allowed"]), d)
        self.assertEqual(d.reasons, [("path-not-allowed", rel)])

    def test_pull_request_adding_a_rows_file_is_refused(self):
        s = Scenario()
        self.addCleanup(s.close)
        rel = "support/demo-beta/_rows.json"
        s.pr(73, {rel: jbytes({"product": "demo-beta", "sources": {"s1": {"type": "tested", "method": "x"}},
                               "rows": {"demo.sfc.step": {"status": "yes", "src": [{"ref": "s1"}]}}})})
        d = s.judge(73)
        self.assertEqual((d.outcome, d.codes()), ("reject", ["path-not-allowed"]), d)


class FormsAndDocumentsTest(unittest.TestCase):

    def test_consent_and_correction_kind(self):
        self.assertIn("did not copy other people's documents", forms.CONSENT_OPTION)
        self.assertIn("他人の文書を写していません", forms.CONSENT_OPTION)
        self.assertIn(forms.CORRECTION_KIND, forms.PAGE_KINDS)
        self.assertTrue(forms.CORRECTION_KIND.startswith("Correction or removal request"))
        page = _read(".github/ISSUE_TEMPLATE/page.yml")
        self.assertIn(forms.CORRECTION_KIND, page)

    def test_cc0_statement(self):
        text = _read("LICENSE")
        # the full legal text, so that GitHub names the licence; what it covers is said in the README
        self.assertTrue(text.startswith("Creative Commons Legal Code\n\nCC0 1.0 Universal\n"))
        for part in ("Statement of Purpose", "1. Copyright and Related Rights.", "2. Waiver.",
                     "3. Public License Fallback.", "4. Limitations and Disclaimers."):
            self.assertIn(part, text)
        readme = " ".join(_read("README.md").split())
        self.assertIn("CC0 1.0 for everything we wrote in this repository", readme)
        for part in ("items/", "support/", "products/", "spec/", "tools/", "tests/", "docs/", "schema/", "policy/",
                     ".github/"):
            self.assertIn(part, readme)
        self.assertIn("Product names are trademarks of their owners.", readme)
        for words in ("Not covered", "not covered", "types.integer.sint", "2025"):
            self.assertNotIn(words, text)

    def test_no_list_of_parts_left_out(self):
        english, japanese = _read("CONTRIBUTING.md").split("## 日本語", 1)
        for rel, text in (("README.md", _read("README.md")), ("CONTRIBUTING.md (English)", english)):
            with self.subTest(file=rel):
                flat = " ".join(text.split())
                self.assertIn("CC0 1.0", flat)
                self.assertNotIn("Not covered", flat)
                self.assertNotIn("siemens-step7-tia/_rows.json", flat)
        for rel, text in (("README.ja.md", _read("README.ja.md")), ("CONTRIBUTING.md (日本語)", japanese)):
            with self.subTest(file=rel):
                flat = text.replace("\n", "")
                self.assertIn("CC0 1.0", flat)
                self.assertNotIn("対象外", flat)
                self.assertNotIn("siemens-step7-tia/_rows.json", flat)

    def test_contributing_both_languages(self):
        english, japanese = _read("CONTRIBUTING.md").split("## 日本語", 1)
        for words in ("### Correction or removal requests", "### What is collected",
                      "### Order of the products\n", "did not copy other people's documents"):
            self.assertIn(words, english)
        for words in ("### 訂正・削除の依頼", "### 集める情報", "### 製品の並び順\n", "他人の文書を"):
            self.assertIn(words, japanese)

    def test_contributing_lists_no_rows_file_to_change(self):
        english, japanese = _read("CONTRIBUTING.md").split("## 日本語", 1)
        for text, heading in ((english, "### What you can change"), (japanese, "### 変更できるもの")):
            with self.subTest(heading=heading):
                section = text.split(heading, 1)[1].split("\n### ", 1)[0]
                self.assertIn("support/<", section)
                self.assertNotIn("_rows.json", section)

    def test_readmes(self):
        for rel in ("README.md", "README.ja.md"):
            text = _read(rel)
            with self.subTest(file=rel):
                self.assertNotIn("Jiecc", text)              # S119: no product is named apart
                self.assertNotIn("2025", text)

    def test_documents_name_the_basis(self):
        rows = helpers.load(os.path.join(helpers.REPO, "spec", "rows.json"))["rows"]
        without = sum(1 for r in rows if r["ed4_element"])
        english = ("based on IEC 61131-3; where editions 3 and 4 differ, it follows edition 4. The elements of "
                   "edition 4 that edition 3 does not have are marked")
        japanese = "IEC 61131-3 をもとにし、第 3 版と第 4 版で違うところは第 4 版に従"
        contributing_en, contributing_ja = _read("CONTRIBUTING.md").split("## 日本語", 1)
        judging_en, judging_ja = _read("docs/judging.md").split("## 日本語", 1)
        for rel, text, lang in (("README.md", _read("README.md"), "en"),
                                ("README.ja.md", _read("README.ja.md"), "ja"),
                                ("CONTRIBUTING.md (English)", contributing_en, "en"),
                                ("CONTRIBUTING.md (日本語)", contributing_ja, "ja"),
                                ("docs/judging.md (English)", judging_en, "en"),
                                ("docs/judging.md (日本語)", judging_ja, "ja")):
            with self.subTest(file=rel):
                if lang == "en":
                    flat = " ".join(text.split())        # line breaks of the source as spaces
                    self.assertIn(english, flat)
                    self.assertIn("%d rows" % without, flat)
                else:
                    flat = text.replace("\n", "")
                    self.assertIn(japanese, flat)
                    self.assertIn("第 3 版にない第 4 版の要素には印が", flat)
                    self.assertIn("%d 行" % without, flat)
                self.assertNotRegex(flat, r"(?i)numbers follow the feature tables|第 4 版の機能表に従")
                # the earlier basis (edition 3 with some elements of edition 4) is gone
                self.assertNotRegex(flat, r"with some elements of edition 4|第 4 版の要素を一部含")

    def test_no_edition_year_in_the_repository_texts(self):
        # edition 4 is written without a year and without "published"; edition 3 may keep 2013
        year = re.compile(r"(?:editions? 4|4th edition|fourth edition|第 ?4 ?版|第４版)\W{0,3}20\d\d"
                          r"|IEC 61131-3:20(?!13)\d\d", re.I)
        # the kind of document the edition 4 numbers were taken from is not named; the words are built from
        # code points so that this file does not contain them either. The English words are also caught in
        # their plural and inflected forms (any letters after them), and "committee" and its word also when
        # whitespace, a line break, a hyphen or a comment mark (#, >, *, /) stands between them.
        words = ["".join(map(chr, cps)) for cps in ((0x539F, 0x6848), (0x6295, 0x7968))]
        source = re.compile(r"\b%s\w*|\b%s\w*|committee[\s#>*/-]*%s\w*" % (
            "".join(map(chr, (67, 68, 86))), "".join(map(chr, (98, 97, 108, 108, 111, 116))),
            "".join(map(chr, (100, 114, 97, 102, 116)))), re.I)
        # written in two parts, as this file is scanned too
        published = ("published " "by the", "IEC が" "発行")
        roots = ["README.md", "README.ja.md", "CONTRIBUTING.md", "LICENSE", "SECURITY.md", "compat.py", "docs",
                 "schema", "tools", "policy", "spec", "items", "products", "support", "tests", ".github"]
        # the copies the tests make (tests/.tmp) are not repository texts
        skipped = {os.path.join(helpers.REPO, "tests", ".tmp")}
        for root in roots:
            path = os.path.join(helpers.REPO, root)
            paths = [path] if os.path.isfile(path) else []
            for b, ds, ns in ([] if paths else os.walk(path)):
                ds[:] = [d for d in ds if d != "__pycache__" and os.path.join(b, d) not in skipped]
                paths += [os.path.join(b, n) for n in ns if not n.endswith(".pyc")]
            for p in paths:
                with open(p, encoding="utf-8") as f:
                    text = f.read()
                with self.subTest(file=os.path.relpath(p, helpers.REPO)):
                    self.assertIsNone(year.search(text))
                    self.assertIsNone(source.search(text))
                    for w in words + list(published):
                        self.assertNotIn(w, text)
                    if root != "tests":     # the tests feed forged trailers of that name to the automation
                        self.assertNotIn("Compat-Contributor", text)


if __name__ == "__main__":
    unittest.main()
