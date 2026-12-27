"""Owner decisions of 2026-11-28 (the effort of a contributor must be minimal; trust-based):

- every line of the form "several answers at once" and of compat.py from-tsv may have its own sources: source
  lines "source: [address] [title] [| location]" above the answers (tools/compat/lines.py); a line without one
  has the source of the submission as before, and the lines of the grammar before read exactly as before;
- a maker's document without an address is a vendor_statement with a title (validate, source-url-required);
- the number of a fixed_limit answer: the optional entry field limit (fixed_limit=255 in a line and in the value
  field of the form "Support status of an item"), refused with a reason that says what to send;
- a person's account (GitHub type User) is held neither by the open-submission limit nor by the daily merge limit
  (limits.unlimited_account_types); other account types keep both (since 2026-11-29 the account age rule
  applies to the other account types only, tests/test_d33_trust_based.py);
- (since D47 the judgment counts no row statement at all: RowSourceReplacementTest);
- export-form-fields names the lines field and the source fields of the form "several answers at once";
- from-tsv ends with a line that counts what it left out and says where it is listed.
"""

import json
import os
import unittest

from tests import helpers
from tests.p2util import NOW, Scenario
from tools.compat import build, edit, forms
from tools.compat import judge as J
from tools.compat import lines as L
from tools.compat.errors import REASONS
from tools.compat.validate import load_tree

ALPHA = "support/demo-alpha/alpha.json"
ROWS_FILE = "support/demo-alpha/_rows.json"
URL = "https://docs.demo-alpha.example/manual/list.html"
SOURCE = {"type": "vendor_statement", "url": URL, "title": "Demo list"}
LIMIT_ITEM = {"id": "alpha.lit.max_len", "kind": "behavior", "basis": "implementer_specific",
              "title": "デモの長さの上限", "title_en": "Demo length limit",
              "choices": ["fixed_limit", "no_fixed_limit", "other"], "page": "index", "section": "alpha.lit",
              "rows": []}
FREE_ITEM = {"id": "alpha.lit.free", "kind": "behavior", "basis": "implementer_specific",
             "title": "デモの自由な値", "title_en": "Demo free value", "page": "index", "section": "alpha.lit",
             "rows": []}
RANGE_ITEM = dict(LIMIT_ITEM, id="alpha.lit.range", title="デモの範囲", title_en="Demo range", limit_range=True)


def _add_items(doc):
    doc["items"] += [dict(LIMIT_ITEM), dict(FREE_ITEM), dict(RANGE_ITEM)]


def _tree():
    tree = helpers.materialize("valid")
    p = os.path.join(tree, "items", "alpha.json")
    doc = helpers.load(p)
    _add_items(doc)
    helpers.save(p, doc)
    return tree


def _codes(left):
    return [(x.number, x.code) for x in left]


class LinesTestBase(unittest.TestCase):
    def setUp(self):
        self.tree = _tree()
        self.base, found = load_tree(self.tree)
        assert found == [], found

    def tearDown(self):
        helpers.cleanup(self.tree)

    def run_lines(self, text, source=SOURCE):
        """(changes {rel: parsed doc}, taken lines, left [(number, code)], faults, skipped) through the code of the
        form and of from-tsv (parse, resolve, check_with_validator)."""
        parsed, skipped = L.parse(text)
        taken, left = L.resolve(self.base, "demo-alpha", parsed)
        changes, taken, more, faults = L.check_with_validator(self.tree, "demo-alpha", source, taken)
        left = sorted(left + more, key=lambda x: x.number)
        return {k: json.loads(v) for k, v in changes.items()}, taken, _codes(left), faults, skipped

    def cited(self, doc, key, field="statements"):
        """[(source, loc)] that the statement's (last) entry cites."""
        st = doc[field][key]
        e = st[-1] if isinstance(st, list) else st
        return [(doc["sources"][s["ref"]], s.get("loc")) for s in e["src"]]


# ---------------------------------------------------------------------------
class SourceLinesTest(LinesTestBase):
    """[C2] W1: a source by address, by text, two sources, a line without a source line."""

    def test_source_by_address(self):
        changes, _t, left, faults, _s = self.run_lines(
            "source: https://docs.demo-alpha.example/manual/if.html Online help: IF\nalpha.lit.one yes Section 4")
        self.assertEqual((left, faults), ([], []))
        self.assertEqual(self.cited(changes[ALPHA], "alpha.lit.one"),
                         [({"type": "vendor_statement", "url": "https://docs.demo-alpha.example/manual/if.html",
                            "title": "Online help: IF"}, "Section 4")])

    def test_source_by_text_with_its_location(self):
        changes, _t, left, faults, _s = self.run_lines(
            "source: Printed manual V2 | p. 120\nalpha.lit.one yes\nalpha.lit.two no Section 9")
        self.assertEqual((left, faults), ([], []))
        printed = {"type": "vendor_statement", "title": "Printed manual V2"}
        # the location of the source line holds for the answers below it without a location of their own
        self.assertEqual(self.cited(changes[ALPHA], "alpha.lit.one"), [(printed, "p. 120")])
        # an answer's own location is the more specific one
        self.assertEqual(self.cited(changes[ALPHA], "alpha.lit.two"), [(printed, "Section 9")])

    def test_two_sources_for_one_answer(self):
        text = "\n".join(["source: https://docs.demo-alpha.example/manual/a.html Page A",
                          "", "# the table of initial values", "alpha.lit.old",
                          "source: https://docs.demo-alpha.example/manual/b.html Page B | Initial values",
                          "alpha.lit.one yes Declaration", "alpha.lit.two yes"])
        changes, _t, left, faults, skipped = self.run_lines(text)
        # lines without an answer (alpha.lit.old) between the two source lines do not separate them
        self.assertEqual((left, faults, skipped), ([], [], 1))
        got = self.cited(changes[ALPHA], "alpha.lit.one")
        self.assertEqual([(s["url"].rsplit("/", 1)[1], loc) for s, loc in got],
                         [("a.html", "Declaration"), ("b.html", "Declaration")])
        got = self.cited(changes[ALPHA], "alpha.lit.two")
        self.assertEqual([(s["url"].rsplit("/", 1)[1], loc) for s, loc in got],
                         [("a.html", None), ("b.html", "Initial values")])

    def test_sources_hold_until_the_next_source_line_after_an_answer(self):
        text = "\n".join(["alpha.lit.one yes before",
                          "source: Manual A", "alpha.lit.two yes", "alpha.func.name_form partial | int only",
                          "source: Manual B", "alpha.func.symbol_form yes"])
        changes, _t, left, _f, _s = self.run_lines(text)
        self.assertEqual(left, [])
        doc = changes[ALPHA]
        self.assertEqual(self.cited(doc, "alpha.lit.one"), [(SOURCE, "before")])       # the submission's source
        self.assertEqual([s["title"] for s, _ in self.cited(doc, "alpha.lit.two")], ["Manual A"])
        self.assertEqual([s["title"] for s, _ in self.cited(doc, "alpha.func.name_form")], ["Manual A"])
        self.assertEqual([s["title"] for s, _ in self.cited(doc, "alpha.func.symbol_form")], ["Manual B"])
        # each source once in the file
        titles = sorted(s.get("title", "") for s in doc["sources"].values())
        self.assertEqual(titles.count("Manual A"), 1)

    def test_tested_source_lines_take_the_version_and_method(self):
        tested = {"type": "tested", "version_tested": "V3", "method": "Compiled a small program"}
        changes, _t, left, faults, _s = self.run_lines("source: Test notebook | case 7\nalpha.lit.one no", tested)
        self.assertEqual((left, faults), ([], []))
        self.assertEqual(self.cited(changes[ALPHA], "alpha.lit.one"),
                         [(dict(tested, title="Test notebook"), "case 7")])

    def test_row_ids_are_left_out_under_a_source_line(self):
        # since D47 a row id is no key of a line (tests/test_d47_no_row_posting.py)
        changes, _t, left, _f, _s = self.run_lines("source: Compliance list A | p. 9\ndemo.lit.form_one yes\n"
                                                   "alpha.lit.one yes")
        self.assertEqual(left, [(2, "line-unknown-key")])
        self.assertEqual(sorted(changes), [ALPHA])
        self.assertEqual(self.cited(changes[ALPHA], "alpha.lit.one"),
                         [({"type": "vendor_statement", "title": "Compliance list A"}, "p. 9")])

    def test_a_ninth_source_line_is_left_out(self):
        text = "\n".join(["source: Manual %d" % i for i in range(9)] + ["alpha.lit.one yes"])
        changes, _t, left, _f, _s = self.run_lines(text)
        self.assertEqual(left, [(9, "line-too-many-sources")])
        self.assertEqual(len(self.cited(changes[ALPHA], "alpha.lit.one")), L.SOURCES_MAX)
        self.assertIn("at most 8 sources", REASONS["line-too-many-sources"])

    def test_a_refused_source_line_leaves_out_only_its_answers(self):
        text = "\n".join(["alpha.lit.one yes Section 1",
                          "source: http://docs.demo-alpha.example/manual/a.html Page",
                          "alpha.lit.two yes", "alpha.func.symbol_form yes",
                          "source: " + "x" * 121, "alpha.func.name_form partial | int only"])
        changes, _t, left, faults, _s = self.run_lines(text)
        # the validator's findings on a source of a source line leave out the answers that cite it
        self.assertEqual(faults, [])
        self.assertEqual(left, [(3, "url-scheme"), (4, "url-scheme"), (6, "display-too-long")])
        self.assertEqual(sorted(changes[ALPHA]["statements"]["alpha.lit.one"]["src"][0]), ["loc", "ref"])
        self.assertEqual(self.cited(changes[ALPHA], "alpha.lit.one"), [(SOURCE, "Section 1")])

    def test_an_address_with_a_space_is_not_read_as_a_title(self):
        text = "\n".join(["source: https://docs.demo-alpha.example/manual/a b.html Page", "alpha.lit.two yes",
                          "source: https://docs.demo-alpha.example/manual/dir sub/c.html", "alpha.lit.one yes",
                          "source: https://docs.demo-alpha.example/manual/c.html manual.pdf",
                          "alpha.func.symbol_form yes",
                          "source: https://docs.demo-alpha.example/manual/Manual Version 3.pdf",
                          "alpha.func.name_form partial | int only",
                          "source: https://docs.demo-alpha.example/manual/c.html Manual V2.1, chapter 3",
                          "alpha.lit.overflow wrap",
                          "source: https://docs.demo-alpha.example/manual/dir/my manual Help",
                          "alpha.lit.max_len fixed_limit"])
        changes, _t, left, faults, _s = self.run_lines(text)
        # the word right after the address holds a / or ends in a document name, or the address has no extension
        # and a later word ends in one
        self.assertEqual(left, [(2, "line-source-address-space"), (4, "line-source-address-space"),
                                (6, "line-source-address-space"), (8, "line-source-address-space")])
        self.assertEqual([s.get("title") for s, _ in self.cited(changes[ALPHA], "alpha.lit.overflow")],
                         ["Manual V2.1, chapter 3"])
        # what no rule tells from a title: a space in a name without an extension (the documents say that the
        # title follows an address without spaces)
        self.assertEqual([(s["url"], s.get("title")) for s, _ in self.cited(changes[ALPHA], "alpha.lit.max_len")],
                         [("https://docs.demo-alpha.example/manual/dir/my", "manual Help")])
        self.assertIn("%20", REASONS["line-source-address-space"])

    def test_an_address_in_the_title_says_how_to_write_a_source_line(self):
        _c, _t, left, _f, _s = self.run_lines("source: Manual at www.example.com\nalpha.lit.one yes\n"
                                              "source: Manual http://x.example/a.html\nalpha.lit.two yes")
        self.assertEqual(left, [(2, "line-source-title-url-like"), (4, "line-source-title-url-like")])
        self.assertIn("write the address first", REASONS["line-source-title-url-like"])

    def test_the_submission_source_is_not_needed_when_every_line_has_one(self):
        changes, _t, left, faults, _s = self.run_lines("source: Printed manual\nalpha.lit.one yes",
                                                       {"type": "vendor_statement"})
        self.assertEqual((left, faults), ([], []))
        self.assertEqual(list(changes[ALPHA]["sources"].values()).count({"type": "vendor_statement"}), 0)
        # a line that uses it: the source of the submission is refused (no address, no title), as before
        _c, _t, _l, faults, _s = self.run_lines("alpha.lit.one yes", {"type": "vendor_statement"})
        self.assertEqual(faults, [("source-url-required", "source_type")])


class CollisionTest(LinesTestBase):
    """[C1][C2] W1: nothing that was read as an answer, a location or a note before is read otherwise now."""

    def test_words_after_the_answer_stay_the_location(self):
        changes, _t, left, _f, _s = self.run_lines("alpha.lit.one yes source: Manual A p. 3 | note source: B")
        self.assertEqual(left, [])
        st = changes[ALPHA]["statements"]["alpha.lit.one"]
        self.assertEqual((st["src"][0]["loc"], st["notes"]), ("source: Manual A p. 3", "note source: B"))
        self.assertEqual(self.cited(changes[ALPHA], "alpha.lit.one")[0][0], SOURCE)

    def test_cells_after_the_fourth_stay_ignored(self):
        line = "\t".join(["alpha.lit.one", "yes", "p. 2", "a note", "source: https://x.example/a.html Other",
                          "feature", "", "Title", "名前", "criterion", "判定基準"])
        changes, _t, left, _f, _s = self.run_lines(line)
        self.assertEqual(left, [])
        self.assertEqual(self.cited(changes[ALPHA], "alpha.lit.one"), [(SOURCE, "p. 2")])
        self.assertEqual(changes[ALPHA]["statements"]["alpha.lit.one"]["notes"], "a note")

    def test_comment_lines_and_a_mark_alone_are_skipped(self):
        parsed, skipped = L.parse("# source: https://x.example/a.html A\nsource:\nsource:x\n"
                                  "source:\t\t\nalpha.lit.one yes")
        self.assertEqual(([(x.key, x.sources) for x in parsed], skipped), ([("alpha.lit.one", [])], 3))

    def test_the_parse_of_old_lines_is_unchanged(self):
        # lines of the grammar before, with the parse the tests of tools/compat/lines.py recorded before (the key
        # of line 3 is in capitals: the parse keeps a key as written)
        old_key = "ALPHA.LIT.THREE"
        parsed, skipped = L.parse("alpha.lit.one yes Chapter 2\t\nalpha.lit.two\tno\t\t| via the bar\n"
                                  + old_key + " Partial p. 23 | only int\nalpha.lit.old\t\t\t\ttitle\tTitel\n"
                                  "  \n# comment\n")
        self.assertEqual([(x.number, x.key, x.answer, x.loc, x.note, x.sources, x.refused) for x in parsed],
                         [(1, "alpha.lit.one", "yes", "Chapter 2", "", [], ""),
                          (2, "alpha.lit.two", "no", "", "via the bar", [], ""),
                          (3, old_key, "Partial", "p. 23", "only int", [], "")])
        self.assertEqual(skipped, 1)

    def test_an_address_in_the_location_is_never_the_location(self):
        changes, _t, left, _f, _s = self.run_lines("alpha.lit.one yes https://docs.demo-alpha.example/manual/a.html\n"
                                                   "alpha.lit.one no second line\n"
                                                   "alpha.lit.two\tyes\tsee http://docs.example/a")
        # the second line for the same item is still a duplicate, as when the validator refused the address
        self.assertEqual(left, [(1, "line-source-in-location"), (2, "line-duplicate"),
                                (3, "line-source-in-location")])
        self.assertEqual(changes, {})
        self.assertIn("source line", REASONS["line-source-in-location"])

    def test_an_address_in_the_note_is_refused_as_before(self):
        _c, _t, left, _f, _s = self.run_lines("alpha.lit.one yes p. 1 | source: https://docs.example/a.html")
        self.assertEqual(left, [(1, "display-url-like")])

    def test_old_template_rows(self):
        # rows written by compat.py template --tsv before: key, answer, location, note, then kind, choices, titles
        out = os.path.join(os.path.dirname(self.tree), "tsv")
        edit.template(self.tree, "demo-alpha", out, areas=["alpha"], tsv=True)
        with open(os.path.join(out, "answers.tsv"), encoding="utf-8") as f:
            rows = f.read().splitlines()
        filled = []
        for ln in rows:
            cells = ln.split("\t")
            if cells[0] == "alpha.lit.one":
                cells[1:4] = ["yes", "Chapter 2", ""]
            if cells[0] == "alpha.lit.max_len":
                cells[1:4] = ["fixed_limit=80", "Strings", ""]
            filled.append("\t".join(cells))
        changes, _t, left, _f, skipped = self.run_lines("\n".join(filled))
        self.assertEqual(left, [])
        self.assertEqual(self.cited(changes[ALPHA], "alpha.lit.one"), [(SOURCE, "Chapter 2")])
        st = changes[ALPHA]["statements"]["alpha.lit.max_len"]
        self.assertEqual((st["value"], st["limit"]), ("fixed_limit", 80))
        self.assertEqual(skipped, len([r for r in rows if r and not r.startswith("#")]) - 2)


class UrlLessSourceTest(unittest.TestCase):
    """[C2] W1: a vendor_statement without url but with a title validates and is published with its title."""

    def setUp(self):
        self.tree = helpers.materialize("valid")
        self.path = os.path.join(self.tree, *ALPHA.split("/"))

    def tearDown(self):
        helpers.cleanup(self.tree)

    def test_title_without_url(self):
        doc = helpers.load(self.path)
        doc["sources"]["s9"] = {"type": "vendor_statement", "title": "Programming manual V2 (printed)"}
        doc["statements"]["alpha.lit.one"]["src"] = [{"ref": "s9", "loc": "p. 120"}]
        helpers.save(self.path, doc)
        self.assertEqual(load_tree(self.tree)[1], [])
        out = os.path.join(os.path.dirname(self.tree), "out")
        build.build(self.tree, self.tree, out)
        found = None
        for base, _dirs, files in os.walk(os.path.join(out, "v1", "sections")):
            for n in files:
                sec = helpers.load(os.path.join(base, n))
                for key, s in sec.get("sources", {}).get("demo-alpha", {}).items():
                    if s.get("title") == "Programming manual V2 (printed)":
                        found = s
        self.assertEqual(found, {"type": "vendor_statement", "title": "Programming manual V2 (printed)"})

    def test_neither_url_nor_title(self):
        for typ in ("vendor_statement", "manual"):
            doc = helpers.load(self.path)
            doc["sources"]["s9"] = {"type": typ, "revision": "2"}
            doc["statements"]["alpha.lit.one"]["src"] = [{"ref": "s9"}]
            helpers.save(self.path, doc)
            self.assertEqual([(f.code, f.pointer) for f in load_tree(self.tree)[1]],
                             [("source-url-required", "/sources/s9")], typ)


class LimitNumberTest(LinesTestBase):
    """[C2] W2: the number of a limit given, empty, or not a number."""

    def test_given(self):
        changes, _t, left, _f, _s = self.run_lines("alpha.lit.max_len fixed_limit=255 Strings | per declaration\n"
                                                   "alpha.lit.overflow wrap")
        self.assertEqual(left, [])
        st = changes[ALPHA]["statements"]["alpha.lit.max_len"]
        self.assertEqual(list(st), ["value", "limit", "notes", "src"])
        self.assertEqual((st["value"], st["limit"], st["src"][0]["loc"]), ("fixed_limit", 255, "Strings"))

    def test_empty(self):
        for answer in ("fixed_limit", "fixed_limit=", "FIXED_LIMIT"):
            changes, _t, left, _f, _s = self.run_lines("alpha.lit.max_len %s" % answer)
            self.assertEqual(left, [], answer)
            st = changes[ALPHA]["statements"]["alpha.lit.max_len"]
            self.assertEqual((st["value"], "limit" in st), ("fixed_limit", False), answer)

    def test_not_a_number(self):
        for answer in ("fixed_limit=abc", "fixed_limit=0", "fixed_limit=-3", "fixed_limit=65,535",
                       "fixed_limit=1e3", "fixed_limit=" + "9" * 16):
            _c, _t, left, _f, _s = self.run_lines("alpha.lit.max_len %s" % answer)
            self.assertEqual(left, [(1, "line-bad-limit")], answer)
        self.assertIn("fixed_limit=255", REASONS["line-bad-limit"])
        self.assertIn("fixed_limit alone", REASONS["line-bad-limit"])

    def test_a_number_as_the_location_is_refused(self):
        _c, _t, left, _f, _s = self.run_lines("alpha.lit.max_len fixed_limit 255 Strings\n"
                                              "alpha.lit.overflow wrap 12 p.")
        self.assertEqual(left, [(1, "line-limit-in-location")])
        self.assertIn("fixed_limit=255", REASONS["line-limit-in-location"])
        # the number in other forms is never the location either
        for line in ("alpha.lit.max_len fixed_limit = 255", "alpha.lit.max_len fixed_limit =255",
                     "alpha.lit.max_len fixed_limit 1,024", "alpha.lit.max_len\tfixed_limit\t1,024",
                     "alpha.lit.max_len fixed_limit 32,767 characters", "alpha.lit.max_len fixed_limit 255.",
                     "alpha.lit.max_len fixed_limit 255chars", "alpha.lit.max_len fixed_limit (255)",
                     "alpha.lit.max_len fixed_limit ２５５", "alpha.lit.max_len fixed_limit= 255",
                     "alpha.lit.max_len fixed_limit : 255"):
            changes, _t, left, _f, _s = self.run_lines(line)
            self.assertEqual((left, changes), ([(1, "line-limit-in-location")], {}), line)
        changes, _t, left, _f, _s = self.run_lines("alpha.lit.max_len fixed_limit p. 12")
        self.assertEqual((left, changes[ALPHA]["statements"]["alpha.lit.max_len"]["src"][0]["loc"]), ([], "p. 12"))

    def test_items_without_fixed_limit_keep_their_reading(self):
        changes, _t, left, _f, _s = self.run_lines("alpha.lit.free fixed_limit=255\nalpha.lit.overflow fixed_limit=2")
        # an item without choices takes any value as written, as before; an item without the choice refuses it
        self.assertEqual(left, [(2, "value-not-in-choices")])
        st = changes[ALPHA]["statements"]["alpha.lit.free"]
        self.assertEqual((st["value"], "limit" in st), ("fixed_limit=255", False))

    def test_range_item(self):
        # an item whose limit is a range of two numbers (limit_range): the number is refused, the range goes in notes
        _c, _t, left, _f, _s = self.run_lines("alpha.lit.range fixed_limit=255")
        self.assertEqual(left, [(1, "limit-on-range-item")])
        self.assertIn("range in notes", REASONS["limit-on-range-item"])
        changes, _t, left, _f, _s = self.run_lines("alpha.lit.range fixed_limit | from -32768 to 32767")
        self.assertEqual(left, [])
        self.assertEqual(changes[ALPHA]["statements"]["alpha.lit.range"]["notes"], "from -32768 to 32767")
        path = os.path.join(self.tree, *ALPHA.split("/"))
        doc = helpers.load(path)
        doc["statements"]["alpha.lit.range"] = {"value": "fixed_limit", "limit": 255, "src": [{"ref": "s1"}]}
        helpers.save(path, doc)
        self.assertEqual([f.code for f in load_tree(self.tree)[1]], ["limit-on-range-item"])
        # the mark only on an item with the choice fixed_limit
        items = os.path.join(self.tree, "items", "alpha.json")
        idoc = helpers.load(items)
        del doc["statements"]["alpha.lit.range"]
        helpers.save(path, doc)
        [it for it in idoc["items"] if it["id"] == "alpha.lit.free"][0]["limit_range"] = True
        helpers.save(items, idoc)
        self.assertEqual([f.code for f in load_tree(self.tree)[1]], ["item-limit-range-without-fixed-limit"])
        # the repository marks exactly the range item
        marked = [it["id"] for n in os.listdir(os.path.join(helpers.REPO, "items"))
                  for it in helpers.load(os.path.join(helpers.REPO, "items", n))["items"] if it.get("limit_range")]
        self.assertEqual(marked, ["operators.array_access.max_index_range"])     # types.array until S65

    def test_the_validator(self):
        path = os.path.join(self.tree, *ALPHA.split("/"))
        doc = helpers.load(path)
        doc["statements"]["alpha.lit.max_len"] = {"value": "fixed_limit", "limit": 255, "src": [{"ref": "s1"}]}
        helpers.save(path, doc)
        self.assertEqual(load_tree(self.tree)[1], [])
        for bad, code in ((dict(value="other", limit=3), "limit-without-fixed-limit"),
                          (dict(limit=3, notes="x"), "limit-without-fixed-limit"),
                          (dict(value="fixed_limit", limit=0), "schema-minimum"),
                          (dict(value="fixed_limit", limit="255"), "schema-type")):
            doc["statements"]["alpha.lit.max_len"] = dict(bad, src=[{"ref": "s1"}])
            helpers.save(path, doc)
            self.assertEqual([f.code for f in load_tree(self.tree)[1]], [code], bad)

    def test_published(self):
        path = os.path.join(self.tree, *ALPHA.split("/"))
        doc = helpers.load(path)
        doc["statements"]["alpha.lit.max_len"] = {"value": "fixed_limit", "limit": 255, "src": [{"ref": "s1"}]}
        helpers.save(path, doc)
        out = os.path.join(os.path.dirname(self.tree), "out")
        build.build(self.tree, self.tree, out)
        sec = helpers.load(os.path.join(out, "v1", "sections", "index", "alpha.lit.json"))
        self.assertEqual(sec["support"]["demo-alpha"]["alpha.lit.max_len"]["entries"],
                         [{"value": "fixed_limit", "limit": 255, "src": [{"ref": "alpha:s1"}]}])

    def test_support_form_value_field(self):
        form = [f for f in forms.definitions(forms.product_ids(self.tree)) if f["name"] == "support"][0]
        values = {"product": "demo-alpha", "item": "alpha.lit.max_len", "value": "fixed_limit=255",
                  "source_type": "vendor_statement", "source_url": URL, "consent": [forms.CONSENT_OPTION]}
        changes, _p = forms.build_change(self.tree, form, values)
        st = json.loads(changes[ALPHA])["statements"]["alpha.lit.max_len"]
        self.assertEqual((st["value"], st["limit"]), ("fixed_limit", 255))
        with self.assertRaises(forms.FormError) as e:
            forms.build_change(self.tree, form, dict(values, value="fixed_limit=lots"))
        self.assertEqual(e.exception.reasons, [("form-bad-limit", "value")])
        self.assertIn("fixed_limit=255", REASONS["form-bad-limit"])
        with self.assertRaises(forms.FormError) as e:
            forms.build_change(self.tree, form, dict(values, item="alpha.lit.range"))
        self.assertEqual(e.exception.reasons, [("limit-on-range-item", "value")])
        changes, _p = forms.build_change(self.tree, form, dict(values, item="alpha.lit.range", value="fixed_limit"))
        self.assertEqual(json.loads(changes[ALPHA])["statements"]["alpha.lit.range"]["value"], "fixed_limit")
        # another item keeps the value as written (the validator judges it)
        changes, _p = forms.build_change(self.tree, form, dict(values, item="alpha.lit.free"))
        self.assertEqual(json.loads(changes[ALPHA])["statements"]["alpha.lit.free"]["value"], "fixed_limit=255")

    def test_criteria_of_the_limit_items_name_the_number(self):
        items = {}
        for n in os.listdir(os.path.join(helpers.REPO, "items")):
            for it in helpers.load(os.path.join(helpers.REPO, "items", n))["items"]:
                if "fixed_limit" in (it.get("choices") or []):
                    items[it["id"]] = it
        self.assertEqual(len(items), 15)
        pointing = [i for i, it in items.items() if "fixed_limit=255" in it["criterion"]
                    and "fixed_limit=255" in it["criterion_en"]]
        # the range of array subscripts is two numbers: it keeps notes for the maker's specification
        self.assertEqual(sorted(set(items) - set(pointing)), ["operators.array_access.max_index_range"])


# ---------------------------------------------------------------------------
def _set_unlimited(types):
    return {"automerge": lambda d: d["limits"].update(unlimited_account_types=types)}


def _notes(text):
    def f(doc):
        doc["statements"]["alpha.lit.one"]["notes"] = text
    return f


class AccountTypeLimitTest(unittest.TestCase):
    """[C3] W3: a person's account is held neither by the open-submission limit nor by the daily merge limit;
    other account types still are; the account age rule holds the other account types only (2026-11-29)."""

    def scenario(self, policy=None):
        s = Scenario(policy=policy)
        self.addCleanup(s.close)
        return s

    def two_open(self, s, author, user_type):
        s.fake.add_user(author, user_type=user_type)
        s.pr(10, {ALPHA: s.edited(ALPHA, _notes("ten"))}, author=author, labels=("hold-owner-review",),
             head_repo="%s/REPO" % author)
        s.pr(11, {ALPHA: s.edited(ALPHA, _notes("eleven"))}, author=author, head_repo="%s/REPO" % author)
        return s.judge(11)

    def test_the_repository_policy(self):
        doc = helpers.load(os.path.join(helpers.REPO, "policy", "automerge.json"))["limits"]
        self.assertEqual((doc["unlimited_account_types"], doc["max_open_per_author"],
                          doc["max_merges_per_author_per_day"], doc["min_account_age_days"]), (["User"], 1, 3, 7))

    def test_person_account_with_an_open_submission(self):
        d = self.two_open(self.scenario(), "example-user", "User")
        self.assertEqual((d.outcome, d.codes()), ("merge", []))

    def test_other_account_types_keep_the_open_limit(self):
        for user_type in ("Bot", "Organization"):
            d = self.two_open(self.scenario(), "example-app", user_type)
            self.assertEqual(d.codes(), ["author-open-limit"], user_type)

    def test_without_unlimited_types_a_person_has_the_limit_again(self):
        d = self.two_open(self.scenario(_set_unlimited([])), "example-user", "User")
        self.assertEqual(d.codes(), ["author-open-limit"])

    def daily(self, user_type, merged=3):
        inp = J.JudgeInput(now=NOW, policy=self.scenario().policy, number=1, base_ref="main", author="a",
                           merged_today=merged, open_other=5, author_type=user_type)
        return J.precheck(inp)

    def test_daily_and_open_limits_by_type(self):
        self.assertIsNone(self.daily("User"))
        self.assertEqual(self.daily("Bot").codes(), ["author-open-limit", "author-daily-limit"])
        # a type that was not read is limited
        self.assertEqual(self.daily(None).codes(), ["author-open-limit", "author-daily-limit"])

    def test_zero_daily_merges_holds_only_limited_accounts(self):
        s = self.scenario({"automerge": lambda d: d["limits"].update(max_merges_per_author_per_day=0)})
        person = J.JudgeInput(now=NOW, policy=s.policy, number=1, base_ref="main", author="a", author_type="User")
        app = J.JudgeInput(now=NOW, policy=s.policy, number=1, base_ref="main", author="a", author_type="Bot")
        self.assertIsNone(J.precheck(person))
        self.assertEqual(J.precheck(app).codes(), ["submission-exceeds-daily-limit"])

    def test_account_age_applies_to_other_types_only(self):
        # since the owner decision of 2026-11-29 a person's account is not held for its age
        # (tests/test_d33_trust_based.py)
        import datetime
        for user_type, expect in (("User", None), ("Bot", ["author-too-new"]), (None, ["author-too-new"])):
            inp = J.JudgeInput(now=NOW, policy=self.scenario().policy, number=1, base_ref="main", author="a",
                               author_type=user_type, author_created_at=NOW - datetime.timedelta(days=2))
            d = J.precheck(inp)
            self.assertEqual(d.codes() if d else None, expect, user_type)

    def test_no_search_of_open_submissions_for_a_person(self):
        s = self.scenario()
        s.fake.add_user("example-user")
        s.pr(11, {ALPHA: s.edited(ALPHA, _notes("eleven"))})
        before = len(s.fake.calls)
        self.assertEqual(s.judge(11).outcome, "merge")
        self.assertEqual([c for c in s.fake.calls[before:] if "/search/" in c[1]], [])
        # an account with the limit is searched
        s.fake.add_user("example-app", user_type="Bot")
        s.pr(12, {ALPHA: s.edited(ALPHA, _notes("twelve"))}, author="example-app", head_repo="example-app/REPO")
        before = len(s.fake.calls)
        s.judge(12)
        self.assertNotEqual([c for c in s.fake.calls[before:] if "/search/" in c[1]], [])

    def test_documents_name_the_account_types(self):
        with open(os.path.join(helpers.REPO, "CONTRIBUTING.md"), encoding="utf-8") as f:
            text = f.read()
        english, japanese = text.split("## 日本語", 1)
        self.assertIn("A person's account (GitHub account type `User`) may have any number of open submissions",
                      english)
        self.assertIn("個人のアカウント（GitHub のアカウントの種類が `User`）は、どちらの方法でも未処理の投稿をいくつでも",
                      japanese)
        for section in (english, japanese):
            self.assertIn("unlimited_account_types", section)
        self.assertNotIn("send the lines in two forms, or", english)


# ---------------------------------------------------------------------------
class RowSourceReplacementTest(unittest.TestCase):
    """Since D47 the judgment counts item statements only: a change of row statements (a replaced source, a
    lower state, a deleted row) is no changed, deleted or unfavourable statement; item statements still count."""

    def setUp(self):
        self.base = helpers.materialize("valid")
        self.merge = os.path.join(os.path.dirname(self.base), "merge")
        import shutil
        shutil.copytree(self.base, self.merge)

    def tearDown(self):
        helpers.cleanup(self.base)

    def diff(self, fn, rel=ROWS_FILE):
        p = os.path.join(self.merge, *rel.split("/"))
        doc = helpers.load(p)
        fn(doc)
        helpers.save(p, doc)
        b, m = load_tree(self.base), load_tree(self.merge)
        self.assertEqual((b[1], m[1]), ([], []))
        return J.compare_trees(b[0], m[0], "demo-alpha", [])

    @staticmethod
    def new_source(doc):
        doc["sources"] = {"s1": {"type": "vendor_statement",
                                 "url": "https://docs.demo-alpha.example/manual/newer.html", "title": "Newer list"}}

    def test_replaced_source(self):
        d = self.diff(self.new_source)
        self.assertEqual((d.changed, d.unfavourable), (0, 0))

    def test_lower_state_and_deleted_rows(self):
        def f(doc):
            self.new_source(doc)
            doc["rows"]["demo.sfc.step"]["status"] = "no"
            del doc["rows"]["alpha.lit.two"]
        d = self.diff(f)
        self.assertEqual((d.changed, d.unfavourable, d.deleted), (0, 0, 0))

    def test_a_weaker_source(self):
        def f(doc):
            doc["sources"] = {"s1": {"type": "tested", "version_tested": "V3", "method": "Ran the list"}}
        d = self.diff(f)
        self.assertEqual((d.unfavourable, d.weaker), (0, 0))

    def test_item_statements_still_count(self):
        def f(doc):
            doc["sources"]["s1"] = dict(doc["sources"]["s1"], url="https://docs.demo-alpha.example/manual/new.html")
        d = self.diff(f, ALPHA)
        self.assertGreater(d.unfavourable, 0)


# ---------------------------------------------------------------------------
class SiteAndCommandsTest(unittest.TestCase):
    """W5 and W6: the field ids for the site; the last line of from-tsv; the build hint."""

    def test_form_fields(self):
        data = forms.form_fields_json([])
        self.assertEqual(data["lines_field"], "lines")
        self.assertEqual(data["prefill"]["answers"],
                         ["product", "source_type", "source_url", "source_title", "version_tested", "method", "lines"])
        self.assertEqual(data["forms"]["answers"]["fields"],
                         ["product", "source_type", "source_url", "source_title", "version_tested", "method", "lines",
                          "consent"])

    def test_site_constants(self):
        data = edit.site_constants(helpers.REPO)
        self.assertEqual(data["answers_form"], {"lines_max": forms.LINES_MAX, "source_mark": "source:",
                                                "sources_max": 8, "limit_choice": "fixed_limit",
                                                "limit_max_digits": 15})
        schema = helpers.load(os.path.join(helpers.REPO, "schema", "common.schema.json"))["$defs"]["entry"]
        self.assertEqual((schema["properties"]["src"]["maxItems"], len(str(schema["properties"]["limit"]["maximum"]))),
                         (data["answers_form"]["sources_max"], data["answers_form"]["limit_max_digits"]))

    def test_form_text(self):
        text = forms.answers_intro()
        for both in ("source: Programming manual V2 (printed) | p. 120", "fixed_limit=255"):
            self.assertGreaterEqual(text.count(both), 2, both)
        self.assertIn("出典の行", text)

    def test_from_tsv_ends_with_the_left_out_count(self):
        tree = _tree()
        try:
            path = os.path.join(os.path.dirname(tree), "answers.txt")
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write("source: Printed manual | p. 3\nalpha.lit.one yes\nalpha.zzz.none yes\nalpha.lit.two maybe\n")
            code, out, _ = helpers.run_cli("from-tsv", "--tree", tree, "--product", "demo-alpha", "--file", path,
                                           "--out", os.path.join(os.path.dirname(tree), "o"),
                                           "--source-type", "vendor_statement")
            self.assertEqual(code, 0, out)
            lines = out.splitlines()
            self.assertEqual(lines[-1], "left out 2 lines: listed above as left-out lines (line numbers of "
                                        "answers.txt); they are not in the written files")
            self.assertIn("taken 1, left out 2, skipped 0", lines)
            doc = helpers.load(os.path.join(os.path.dirname(tree), "o", "alpha.json"))
            self.assertIn({"type": "vendor_statement", "title": "Printed manual"}, list(doc["sources"].values()))
        finally:
            helpers.cleanup(tree)

    def test_from_tsv_file_not_utf8(self):
        """A TSV saved in Shift_JIS (the default of Japanese Excel): json-not-utf8 naming the file, no traceback,
        nothing written."""
        tree = _tree()
        try:
            path = os.path.join(os.path.dirname(tree), "answers-sjis.tsv")
            with open(path, "wb") as f:
                f.write("alpha.lit.one\tyes\t\tテスト\n".encode("shift_jis"))
            out = os.path.join(os.path.dirname(tree), "o")
            code, res, err = helpers.run_cli_json("from-tsv", "--tree", tree, "--product", "demo-alpha", "--file",
                                                  path, "--out", out, "--source-type", "vendor_statement")
            self.assertEqual(code, 1, res)
            self.assertEqual([(f["file"], f["code"]) for f in res["findings"]], [("answers-sjis.tsv", "json-not-utf8")])
            self.assertNotIn("Traceback", err)
            self.assertFalse(os.path.exists(out))
        finally:
            helpers.cleanup(tree)

    def test_build_says_what_to_pass(self):
        tree = helpers.materialize("valid")
        try:
            code, res, _ = helpers.run_cli_json("build", "--tree", tree, "--out", os.path.join(os.path.dirname(tree),
                                                                                                "o"))
            self.assertEqual(code, 1)
            self.assertEqual([(f["code"], f.get("hint")) for f in res["findings"]],
                             [("build-reviewed-tree-missing", build.REVIEWED_TREE_HINT)])
            self.assertIn("--reviewed-tree .", build.REVIEWED_TREE_HINT)
        finally:
            helpers.cleanup(tree)


if __name__ == "__main__":
    unittest.main()
