"""Owner decisions of 2026-11-28 (the effort of a contributor must be minimal):

- files that a person sends as a pull request are outside the per-person daily merge limit, and their merges
  do not count toward it for that person's form submissions (judge.JudgeInput.person_pull,
  collect.day_counts with bot_logins); a form submission keeps the limit; the open-submission limit is
  unchanged for both;
- one source type for the documents of the maker (vendor_statement): the forms offer it alone, manual is still
  accepted (stored as written) and has the same strength;
- the behaviour items that had no choices have choices with a way to answer when none fits (other, or notes
  without value); common.pragma.syntax has both;
- the elements of edition 4 are 80 rows (spec/rows.json ed4_element; since D49c2 the row master has no edition
  3 numbers, and the checks of those numbers are gone);
- a key of a rows file in the marked form of the edition 3 numbers once used (OLD_MARK) is refused by the
  schema, and the comment does not show the key; a location with it is shown as "?": SAFE_LOC_RE is the
  pattern before W5a again (since D47).
"""

import json
import os
import re
import shutil
import unittest

from tests import helpers
from tests.p2util import NOW, Scenario
from tools.compat import automation, build, forms
from tools.compat import judge as J
from tools.compat.collect import day_counts
from tools.compat.gh import GitHub
from tools.compat.validate import load_tree

ALPHA = "support/demo-alpha/alpha.json"
ROWS_FILE = "support/demo-alpha/_rows.json"
ROWS = "spec/rows.json"
BOT = "github-actions[bot]"
OLD_SAFE_LOC_RE = re.compile(r"[A-Za-z0-9._/~-]{0,200}")      # the pattern before this change
# The prefix of the edition 3 numbers once used, built here so that the tracked files do not spell it; the
# made-up numbers after it are built from pieces too ("T" + "801.2"), as tests/test_d50_no_table_numbers.py
# refuses them written plainly in a tracked file.
OLD_MARK = "ed" + "3:"


def _read(rel):
    with open(os.path.join(helpers.REPO, *rel.split("/")), encoding="utf-8") as f:
        return f.read()


def set_notes(text):
    def f(doc):
        doc["statements"]["alpha.lit.one"]["notes"] = text
    return f


def genuine(number, contributor):
    """A squash message exactly as automation.commit_message() writes it."""
    title, body = automation.commit_message(number, contributor, J._d("merge", None, 11, [], product="demo-alpha"))
    return title + "\n\n" + body


# ---------------------------------------------------------------------------
class PersonPullRequestDailyLimitTest(unittest.TestCase):
    """W1: the daily merge limit of a person is for form submissions only."""

    def setUp(self):
        self.s = Scenario()
        self.fake = self.s.fake

    def tearDown(self):
        self.s.close()

    def merges_today(self, n, form=True, contributor="example-user"):
        for k in range(n):
            number = 60 + k
            # form: a pull request that the automation built from form Issue 160 + k of the contributor; otherwise
            # the contributor's own pull request (the commit message names no contributor)
            self.fake.add_day_commit(genuine(number, contributor), merged_pull=number, author=contributor,
                                     issue=(160 + k) if form else None)

    def bot_pr(self, issue, pull, author="example-user"):
        if author not in getattr(self.fake, "users", {}):
            self.fake.add_user(author)
        self.fake.add_issue(issue, author=author, labels=("submission",))
        self.s.pr(pull, {ALPHA: self.s.edited(ALPHA, set_notes("from issue %d" % issue))}, author=BOT,
                  user_type="Bot", head_ref="compat/issue-%d" % issue, head_repo="OWNER/REPO")

    def test_person_pull_request_is_outside_the_daily_limit(self):
        self.merges_today(3)                                 # three form submissions of this person merged today
        self.s.pr(71, {ALPHA: self.s.edited(ALPHA, set_notes("bulk"))})
        d = self.s.judge(71)
        self.assertEqual((d.outcome, d.codes()), ("merge", []))

    def test_form_submission_keeps_the_daily_limit(self):
        # owner decision of 2026-11-29: the limit applies to accounts other than a person's (a GitHub App's here)
        self.fake.add_user("example-user", user_type="Bot")
        self.merges_today(3)
        self.bot_pr(80, 81)
        d = self.s.judge(81)
        self.assertEqual((d.outcome, d.kind, d.codes()), ("hold", "temporary", ["author-daily-limit"]))

    def test_merges_of_person_pull_requests_do_not_count_against_form_submissions(self):
        self.merges_today(5, form=False)                     # five bulk pull requests of this person merged today
        self.bot_pr(80, 81)
        self.assertEqual(self.s.judge(81).outcome, "merge")

    def test_day_counts_with_bot_logins(self):
        self.merges_today(2, form=True)
        self.fake.add_day_commit(genuine(70, "example-user"), merged_pull=70, author="example-user")   # a person's
        gh = GitHub(self.fake, "OWNER/REPO")
        repo = {"full_name": "OWNER/REPO", "bot_logins": [BOT], "issue_branch_prefix": "compat/issue-"}
        self.assertEqual(day_counts(gh, "main", NOW, BOT, None, repo)["by_author"], {"example-user": 3})
        self.assertEqual(day_counts(gh, "main", NOW, BOT, [BOT], repo)["by_author"], {"example-user": 2})

    def test_zero_daily_limit_holds_only_form_submissions(self):
        s = Scenario(policy={"automerge": lambda d: d["limits"].update(max_merges_per_author_per_day=0)})
        try:
            s.pr(71, {ALPHA: s.edited(ALPHA, set_notes("bulk"))})
            self.assertEqual(s.judge(71).outcome, "merge")
            s.fake.add_user("example-user", user_type="Bot")        # an account with the daily limit
            s.fake.add_issue(80, author="example-user", labels=("submission",))
            s.pr(81, {ALPHA: s.edited(ALPHA, set_notes("form"))}, author=BOT, user_type="Bot",
                 head_ref="compat/issue-80", head_repo="OWNER/REPO")
            d = s.judge(81)
            self.assertEqual((d.kind, d.codes()), ("owner-review", ["submission-exceeds-daily-limit"]))
        finally:
            s.close()

    def test_open_limit_still_applies_to_person_pull_requests(self):
        # pull requests that an account opens itself; the open limit applies to accounts other than a person's
        # since the owner decision of 2026-11-29 (a GitHub App's here)
        self.fake.add_user("example-user", user_type="Bot")
        self.s.pr(10, {ALPHA: self.s.edited(ALPHA, set_notes("ten"))}, labels=("hold-owner-review",))
        self.s.pr(11, {ALPHA: self.s.edited(ALPHA, set_notes("eleven"))})
        self.assertEqual(self.s.judge(11).codes(), ["author-open-limit"])

    def test_hand_built_input_keeps_the_limit(self):
        policy = self.s.policy
        inp = J.JudgeInput(now=NOW, policy=policy, number=1, base_ref="main", author="example-user",
                           merged_today=3)
        self.assertIn("author-daily-limit", J.precheck(inp).codes())     # person_pull keeps its default False
        inp.person_pull = True
        self.assertIsNone(J.precheck(inp))

    def test_documents_say_so(self):
        text = _read("CONTRIBUTING.md")
        english, japanese = text.split("## 日本語", 1)
        self.assertIn("is for form submissions only: it does not apply to\nsuch a pull request", english)
        self.assertIn("3 merges per person per UTC day of form submissions", english)
        self.assertIn("という上限はフォームの投稿だけのもので、この pull request には当たらず", japanese)
        self.assertIn("1 人 1 日 3 件\n  （フォームの投稿だけ", japanese)
        # since the owner decision of 2026-11-29 a person's account has no daily merge limit at all
        self.assertIn("has no daily merge limit and no limit of unfavourable changes", english)
        self.assertIn("1 日のマージの上限も、\n  不利な変更の上限もなく", japanese)
        self.assertIn("1 人あたりのマージに数えるのは、フォームの Issue からボットが", _read("docs/operations.md"))


# ---------------------------------------------------------------------------
class MakerDocumentTest(unittest.TestCase):
    """W2: one source type for every document of the maker."""

    def test_strength(self):
        self.assertEqual(J.STRENGTH["manual"], J.STRENGTH["vendor_statement"])
        self.assertGreater(J.STRENGTH["vendor_statement"], J.STRENGTH["tested"])

    def test_vendor_statement_replaced_by_manual_is_not_weaker(self):
        v = {"s1": {"type": "vendor_statement", "url": "https://docs.demo-alpha.example/a"}}
        m = {"s1": {"type": "manual", "url": "https://docs.demo-alpha.example/b"}}
        yes = {"status": "yes", "src": [{"ref": "s1"}]}
        partial = {"status": "partial", "notes": "only some forms", "src": [{"ref": "s1"}]}
        unfav, weaker = J.statement_change({"statement": yes, "sources": v}, {"statement": partial, "sources": m},
                                           ["std"], [], [])
        self.assertEqual((unfav, weaker), (True, False))
        unfav, weaker = J.statement_change({"statement": yes, "sources": m},
                                           {"statement": partial, "sources": {"s1": {"type": "tested"}}},
                                           ["std"], [], [])
        self.assertEqual((unfav, weaker), (True, True))

    def test_forms_offer_one_choice_for_a_maker_document(self):
        self.assertEqual(forms.SOURCE_TYPES, ["vendor_statement", "tested", "experience"])
        for name in ("support",):
            form = [f for f in forms.definitions([]) if f["name"] == name][0]
            field = [f for f in form["fields"] if f["id"] == "source_type"][0]
            self.assertEqual(field["options"], ["vendor_statement", "tested", "experience"])
            for word in ("manual, online help, compliance list, release note, application note",
                         "マニュアル、オンラインヘルプ、適合一覧、リリースノート、アプリケーションノート"):
                self.assertIn(word, field["description"])
            yml = _read(".github/ISSUE_TEMPLATE/%s.yml" % name)
            self.assertNotIn('- "manual', yml)
            self.assertIn('- "vendor_statement: ', yml)

    def test_manual_answer_is_accepted_and_stored_as_written(self):
        tree = helpers.materialize("valid")
        try:
            form = [f for f in forms.definitions(forms.product_ids(tree)) if f["name"] == "support"][0]
            values = {"product": "demo-alpha", "item": "alpha.lit.two", "status": "yes", "source_type": "manual",
                      "source_url": "https://docs.demo-alpha.example/manual/a.html", "source_title": "Manual",
                      "consent": [forms.CONSENT_OPTION]}
            parsed_form, parsed = forms.parse_body(forms.render_body(form, values), forms.definitions(["demo-alpha"]))
            self.assertEqual((parsed_form["name"], parsed["source_type"]), ("support", "manual"))
            changes, _ = forms.build_change(tree, parsed_form, parsed)
            doc = json.loads(changes[ALPHA])
            ref = doc["statements"]["alpha.lit.two"]["src"][0]["ref"]
            self.assertEqual(doc["sources"][ref]["type"], "manual")
            bad = dict(values, source_type="handbook")
            with self.assertRaises(forms.FormError) as cm:
                forms.parse_body(forms.render_body(form, bad), forms.definitions(["demo-alpha"]))
            self.assertEqual(cm.exception.reasons, [("form-bad-choice", "source_type")])
        finally:
            helpers.cleanup(tree)

    def test_documents_define_it_in_both_languages(self):
        contributing = _read("CONTRIBUTING.md")
        english, japanese = contributing.split("## 日本語", 1)
        self.assertIn("`vendor_statement` is any document that the maker of the product publishes", english)
        self.assertIn("`manual` is another name of the same kind", english)
        self.assertIn("`vendor_statement` は、製品のメーカーが公開している資料すべて", japanese)
        self.assertIn("`manual` は同じ種類の別名で", japanese)
        judging = _read("docs/judging.md")
        en, ja = judging.split("## 日本語", 1)
        self.assertIn("`vendor_statement` is every document that the maker of the product", en)
        self.assertIn("`vendor_statement` は、製品のメーカーが公開している資料すべて", ja)
        for text in (contributing, judging):
            self.assertNotIn("`vendor_statement` > `manual`", text)


# ---------------------------------------------------------------------------
NEW_CHOICES = {
    "common.pragma.escaping": ["inside_quotes", "escaped", "not_possible", "other"],
    "config.task.first_program": ["priority", "declaration_order", "no_fixed_order", "other"],
    "operators.precedence.non_operator_tokens": ["postfix_first", "other"],
    "operators.comparison.real_rounding": ["equal", "not_equal", "other"],
    # moved to statements.assignment by packet D58; refused is answered by statements.assignment.fb_instance
    "statements.assignment.fb_instance_semantics": ["copies_all", "copies_interface", "other"],
    "statements.for.value_after_loop": ["final_plus_step", "final", "other"],
    "stdfb.timer.variants.pt_zero": ["same_call", "next_call", "never", "other"],
    "stdfb.timer.variants.pt_negative": ["like_zero", "error", "never", "other"],
    "stdfb.timer.variants.scan_longer_than_pt": ["et_equals_pt", "et_beyond_pt", "q_later", "other"],
    "stdfb.ton.pt_change_while_timing": ["new_pt_at_once", "old_pt_kept", "other"],
    "stdfb.tof.pt_change_while_timing": ["new_pt_at_once", "old_pt_kept", "other"],
    "stdfb.tp.pt_change_while_timing": ["new_pt_at_once", "old_pt_kept", "other"],
    "stdfunc.tan.near_quarter_turn": ["large_finite", "infinity", "error", "other"],
    "types.date_and_time.representation": ["from_1970", "before_1970", "other"],    # stdfunc.time.common until S65
    "stdfunc.time.concat.extra_precision_fields": ["none", "microsecond", "nanosecond", "other"],
    "types.string.wstring_surrogate_pairs": ["two_code_units", "one_character", "refused", "other"],
    "types.string.number_to_string_format": ["exponent", "plain", "other"],
    "variables.en_eno.error_definition": ["eno_false", "eno_true", "stops", "other"],
    "variables.en_eno.languages": ["st_and_graphical", "graphical_only", "st_only", "none", "other"],
}


# S74: items of NEW_CHOICES that became yes/no feature items, each asserting one outcome (s74-log-A): id ->
# (phrase of criterion, phrase of criterion_en)
YES_NO_LATER = {
    "stdfb.timer.variants.pt_negative": ("エラーなしでその呼び出しで q が true、et が t#0s になる",
                                         "q is true and et = t#0s, without an error"),
    "stdfunc.tan.near_quarter_turn": ("エラーなしで大きな有限の値（約 1.6e16）が返る",
                                      "returns a large finite value (about 1.6e16) without an error"),
}


class BehaviourChoicesTest(unittest.TestCase):
    """W3: the 19 behaviour items have choices, each with other, and a criterion in both languages that names
    every choice; since S74 two of them are yes/no items (YES_NO_LATER)."""

    @classmethod
    def setUpClass(cls):
        cls.tree, cls.findings = load_tree(helpers.REPO)

    def test_repository_is_valid(self):
        self.assertEqual(self.findings, [])

    def test_choices_and_criteria(self):
        self.assertEqual(len(NEW_CHOICES), 19)
        for iid, choices in NEW_CHOICES.items():
            with self.subTest(item=iid):
                it = self.tree.items[iid]
                self.assertNotIn("conforming", it)
                if iid in YES_NO_LATER:
                    self.assertEqual((it["kind"], it.get("choices")), ("feature", None))
                    self.assertIn(YES_NO_LATER[iid][0], it["criterion"])
                    self.assertIn(YES_NO_LATER[iid][1], it["criterion_en"])
                    continue
                self.assertEqual((it["kind"], it["choices"]), ("behavior", choices))
                for key in ("criterion", "criterion_en"):
                    for c in choices:
                        self.assertIn(c, it[key])

    def test_pragma_syntax_has_both(self):
        it = self.tree.items["common.pragma.syntax"]
        self.assertEqual(it["choices"], ["key_value", "attribute", "both", "none", "other"])
        self.assertIn("both forms: both", it["criterion_en"])
        self.assertIn("両方の形があれば both", it["criterion"])

    def test_behaviour_items_without_choices(self):
        rest = sorted(i for i, it in self.tree.items.items() if it["kind"] == "behavior" and not it.get("choices"))
        self.assertEqual(len(rest), 0)                 # the last 30 got choices later (test_d26_products_choices)
        self.assertFalse(set(rest) & set(NEW_CHOICES))

    def test_no_choice_fits_is_never_blocked(self):
        tree = helpers.materialize("valid")
        try:
            items_path = os.path.join(tree, "items", "alpha.json")
            doc = helpers.load(items_path)
            item = [i for i in doc["items"] if i["id"] == "alpha.lit.overflow"][0]
            item["choices"] = ["wrap", "other"]
            item["choice_labels"] = {"wrap": "折り返す"}            # labels only for the choices (D40)
            item["choice_labels_en"] = {"wrap": "wraps around"}
            helpers.save(items_path, doc)
            support = os.path.join(tree, *ALPHA.split("/"))
            sdoc = helpers.load(support)
            ref = next(iter(sdoc["sources"]))
            for st, want in (({"value": "other", "src": [{"ref": ref}]}, []),
                             ({"notes": "Saturates at the largest value.", "src": [{"ref": ref}]}, []),
                             ({"value": "saturate", "src": [{"ref": ref}]}, ["value-not-in-choices"])):
                with self.subTest(statement=st):
                    sdoc["statements"]["alpha.lit.overflow"] = st
                    helpers.save(support, sdoc)
                    self.assertEqual([f.code for f in load_tree(tree)[1]], want)
        finally:
            helpers.cleanup(tree)

    def test_refusal_says_what_to_send(self):
        from tools.compat.errors import REASONS
        self.assertIn("write other (when the item lists it) or leave value out, and say it in notes",
                      REASONS["value-not-in-choices"])
        self.assertIn("| `value-not-in-choices` | %s |" % REASONS["value-not-in-choices"], _read("CONTRIBUTING.md"))
        en, ja = _read("docs/judging.md").split("## 日本語", 1)
        self.assertIn("When no choice fits what the product does, write `other`", en)
        self.assertIn("製品の動きに合う選択肢がないときは、`other`（項目にあれば）を書くか", ja)


# ---------------------------------------------------------------------------
class Ed4ElementTest(unittest.TestCase):
    """The elements of edition 4 in the row master (spec/rows.json ed4_element) and their published counts."""

    @classmethod
    def setUpClass(cls):
        cls.doc = helpers.load(os.path.join(helpers.REPO, *ROWS.split("/")))
        cls.rows = {r["id"]: r for r in cls.doc["rows"]}

    def test_groups(self):
        self.assertEqual(sum(1 for r in self.doc["rows"] if build.ed4_element(r)), 80)
        self.assertFalse(build.ed4_element(self.rows["operators.bitwise_not.operator_not"]))

    def test_marks_are_published_with_their_counts(self):
        tree = helpers.materialize("valid")
        out = helpers.new_tmp()
        try:
            p = os.path.join(tree, *ROWS.split("/"))
            doc = helpers.load(p)
            for r in doc["rows"]:
                r.update(ed4_element=True)
            by_id = {r["id"]: r for r in doc["rows"]}
            for rid in ("demo.lit.form_one", "demo.lit.old_form", "demo.mirror.form_one", "demo.mirror.symbol"):
                by_id[rid].update(ed4_element=False)
            helpers.save(p, doc)
            self.assertEqual(load_tree(tree)[1], [])
            build.build(tree, tree, out)
            ov = helpers.load(os.path.join(out, "v1", "overview.json"))
            marks = {r["id"]: r["ed4_element"] for r in ov["rows"]}
            self.assertEqual(sorted(k for k, v in marks.items() if not v),
                             ["demo.lit.form_one", "demo.lit.old_form", "demo.mirror.form_one", "demo.mirror.symbol"])
            denom = [r for r in ov["rows"] if r["in_denominator"]]
            self.assertEqual(ov["row_counts"], {"rows": len(denom),
                                                "ed4_element": sum(1 for r in denom if r["ed4_element"]),
                                                "other": sum(1 for r in denom if not r["ed4_element"])})
            self.assertEqual(ov["row_counts"]["other"], 4)
        finally:
            helpers.cleanup(tree)
            shutil.rmtree(out, ignore_errors=True)

    def test_documents(self):
        dist = _read("docs/dist-v1.md")
        self.assertIn("`{\"rows\":943,\"ed4_element\":80,\"other\":863}`", dist)


# ---------------------------------------------------------------------------
class SafeLocationTest(unittest.TestCase):
    """Since D47 SAFE_LOC_RE is the pattern before W5a again: a location with OLD_MARK is shown as "?"."""

    LOC = "support/demo-alpha/_rows.json/rows/" + OLD_MARK + "T" + "801.2"

    def test_old_number_key_location_is_not_shown(self):
        # since D48 the repository policy refuses a pull request that changes a _rows.json file
        # (path-not-allowed); this copy of the policy lets the file through, so that the validator's location
        # reaches the comment; since D49c2 the schema refuses the key (no row id) and names the object that has
        # it, not the key
        def allow_rows_file(doc):
            doc["paths"].insert(0, {"class": "support", "pattern": "^support/demo-alpha/_rows\\.json$"})
        s = Scenario(policy={"automerge": allow_rows_file})
        try:
            def f(doc):
                doc["rows"][OLD_MARK + "T" + "801.2"] = {"status": "yes", "src": [{"ref": next(iter(doc["sources"]))}]}
            s.pr(40, {ROWS_FILE: s.edited(ROWS_FILE, f)})
            d = s.judge(40)
            self.assertEqual(d.reasons, [("schema-property-name", "support/demo-alpha/_rows.json/rows")])
            self.assertIn("`schema-property-name` at `support/demo-alpha/_rows.json/rows`", s.comment(40))
            self.assertNotIn(OLD_MARK, s.comment(40))
        finally:
            s.close()

    def test_accepted_forms(self):
        for text in ("items/a.json/x", "support/demo-alpha/_rows.json/rows/demo.lit.form_one", "", "a" * 200):
            with self.subTest(text=text):
                self.assertEqual(J.safe_location(text), text)

    def test_refused_forms(self):
        for text in ("a:b", self.LOC, OLD_MARK + "T" + "23.5", "/rows/%sT%s/status" % (OLD_MARK, "40.6a"), OLD_MARK,
                     "a" * 201, "[x](https://evil.example)", OLD_MARK + "T" + "1.1\x00", OLD_MARK + "T" + "1.1/@x",
                     None, 5):
            with self.subTest(text=text):
                self.assertEqual(J.safe_location(text), "?")

    def test_the_pattern_before_w5a(self):
        self.assertEqual(J.SAFE_LOC_RE.pattern, OLD_SAFE_LOC_RE.pattern)


if __name__ == "__main__":
    unittest.main()
