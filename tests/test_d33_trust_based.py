"""Owner decisions of 2026-11-29 (easy posting first; the project trusts its contributors):

- a person's account (GitHub type User, limits.unlimited_account_types) is not held by the account age rule
  (min_account_age_days); other account types are, and so is an account whose type was not read;
- a person's submission is not held because its changes are unfavourable: no per-product daily limit of
  unfavourable changes (max_unfavourable_per_product_per_day), no hold by the switches unfavourable_weaker_source
  (rule 6) and product_changes.statements_deleted (rule 7); other account types keep all three as before;
- the history stays: a person's unfavourable changes, deletions and weaker sources are still counted and named
  in the squash commit (Compat-Unfavourable, Compat-Large-Change, Compat-Weaker-Source) and in the owner's
  review list;
- what still holds a person's submission: the format and display checks (rule 2), the protected paths
  (rule 4), the build (rule 8), the limit of new products per day (rule 9) and the other switches of rule 7.
"""

import datetime
import os
import shutil
import unittest

from tests import helpers
from tests.p2util import NOW, Scenario
from tools.compat import automation, collect
from tools.compat import judge as J
from tools.compat.errors import REASONS

BETA_ALPHA = "support/demo-beta/alpha.json"
FEATURES = ("alpha.lit.one", "alpha.lit.two", "alpha.func.name_form", "alpha.func.symbol_form", "alpha.lit.old")
STRONG = {"type": "vendor_statement", "url": "https://docs.demo-beta.example/manual/list.html",
          "title": "Demo beta list"}
YOUNG = (NOW - datetime.timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
OLD = "2020-01-01T00:00:00Z"


def _strong_base(doc):
    """demo-beta: every item answered from a maker's document (the strongest source type)."""
    doc["sources"]["s2"] = dict(STRONG)
    doc["statements"] = {k: {"status": "yes", "src": [{"ref": "s2"}]} for k in FEATURES}
    doc["statements"]["alpha.lit.overflow"] = {"value": "wrap", "src": [{"ref": "s2"}]}


def _delete_all(doc):
    """Six deleted statements (more than limits.max_deleted_statements 5), five of them yes from the strong
    source: unfavourable and weaker (no entry is weaker than any source)."""
    doc["statements"] = {}
    doc["sources"].pop("s2")


def _lower_all(doc):
    """The five yes statements set to no from the tested source s1: lower states backed by a weaker source; the
    behaviour statement keeps its value with the weaker source (a replaced source): six unfavourable changes."""
    for k in FEATURES:
        doc["statements"][k] = {"status": "no", "src": [{"ref": "s1"}]}
    doc["statements"]["alpha.lit.overflow"] = {"value": "wrap", "src": [{"ref": "s1"}]}
    doc["sources"].pop("s2")


def _strict(doc):
    """The switches of rules 6 and 7 on deleted statements set to hold."""
    doc["unfavourable_weaker_source"] = "hold"
    doc["product_changes"]["statements_deleted"] = "hold"


def _day_total(s, n):
    """n unfavourable changes of demo-beta already merged in this UTC day (an automatic merge of another
    contributor)."""
    s.fake.add_day_commit("Compat data: submission #5 (demo-beta)\n\nCompat-Submission: 5\n"
                          "Compat-Product: demo-beta\n"
                          "Compat-Unfavourable: demo-beta %d\n" % n, merged_pull=5)


class _Case(unittest.TestCase):
    def run_one(self, change, user_type="User", created_at=YOUNG, policy=None, already=20, merge=True):
        """One submission of demo-beta by the account example-new (its type and creation time given); returns
        (decision, squash message or None, owner Issues of the unfavourable limit)."""
        s = Scenario(edits={BETA_ALPHA: _strong_base}, policy={"automerge": policy} if policy else None)
        self.addCleanup(s.close)
        s.fake.add_user("example-new", created_at, user_type=user_type)
        if already:
            _day_total(s, already)
        s.pr(30, {BETA_ALPHA: s.edited(BETA_ALPHA, change)}, author="example-new",
             head_repo="example-new/REPO")
        d = s.judge(30, merge=merge)
        msg = [c[2]["commit_title"] + "\n\n" + c[2]["commit_message"] for c in s.fake.mutating()
               if c[1].endswith("/pulls/30/merge")]
        issues = [i for i in s.fake.issues.values()
                  if "unfavourable-limit" in [lb["name"] for lb in i.get("labels", [])]]
        return d, (msg[0] if msg else None), issues


class PersonAccountTest(_Case):
    """[C1] A new person's account whose submission deletes and lowers many statements of one product on a day
    whose unfavourable total already reached the limit, with the switches of rules 6 and 7 on hold: merged."""

    def test_deletions_merge(self):
        d, msg, issues = self.run_one(_delete_all, policy=_strict)
        self.assertEqual((d.outcome, d.row, d.codes()), ("merge", 11, []), d)
        self.assertEqual((d.unfavourable, d.weaker, d.statements), (5, 5, 6), d)
        self.assertIn("statements-deleted", d.large)
        self.assertEqual(issues, [])
        # the history: the squash commit names the changes, and the day counts read them
        for line in ("Compat-Unfavourable: demo-beta 5\n", "Compat-Large-Change: statements-deleted\n",
                     "Compat-Weaker-Source: 5\n"):
            self.assertIn(line, msg)
        self.assertNotIn("example-new", msg)          # no login in the history (D39)
        self.assertEqual(collect.automation_trailers(msg)["unfavourable"], [("demo-beta", 5)])

    def test_lower_states_merge(self):
        d, msg, issues = self.run_one(_lower_all, policy=_strict)
        self.assertEqual((d.outcome, d.row, d.codes()), ("merge", 11, []), d)
        self.assertEqual((d.unfavourable, d.weaker), (6, 6), d)
        self.assertEqual(issues, [])
        self.assertIn("Compat-Unfavourable: demo-beta 6\n", msg)

    def test_alone_above_the_per_product_limit_merges(self):
        # a submission with more unfavourable changes than the per-product limit by itself
        def small(doc):
            doc["limits"]["max_unfavourable_per_product_per_day"] = 4
        d, _msg, issues = self.run_one(_lower_all, policy=small, already=0)
        self.assertEqual((d.outcome, d.codes(), d.owner_issue), ("merge", [], False), d)
        self.assertEqual(issues, [])

    def test_the_review_list_names_the_changes(self):
        base = helpers.materialize("valid")
        cur = os.path.join(os.path.dirname(base), "cur")
        try:
            p = os.path.join(base, *BETA_ALPHA.split("/"))
            doc = helpers.load(p)
            _strong_base(doc)
            helpers.save(p, doc)
            shutil.copytree(base, cur)
            p = os.path.join(cur, *BETA_ALPHA.split("/"))
            doc = helpers.load(p)
            _lower_all(doc)
            helpers.save(p, doc)
            text = automation.review_queue_text(cur, base)
            for k in FEATURES:
                self.assertIn("- unfavourable, weaker source: `%s`" % k, text)
        finally:
            helpers.cleanup(base)


class OtherAccountTest(_Case):
    """[C1] The same submissions from a GitHub App's account (type Bot) are held as before."""

    def test_young_bot_is_held_for_its_age(self):
        d, msg, _ = self.run_one(_lower_all, user_type="Bot")
        self.assertEqual((d.outcome, d.kind, d.row), ("hold", "temporary", 9), d)
        self.assertIn("author-too-new", d.codes())
        self.assertIsNone(msg)

    def test_bot_with_the_switches_on_hold(self):
        d, _, _ = self.run_one(_lower_all, user_type="Bot", created_at=OLD, policy=_strict)
        self.assertEqual((d.kind, d.row, d.codes()), ("owner-review", 6, ["unfavourable-weaker-source"]), d)

    def test_bot_with_the_deletion_switch_on_hold(self):
        def deletions_only(doc):
            doc["product_changes"]["statements_deleted"] = "hold"
        d, _, _ = self.run_one(_delete_all, user_type="Bot", created_at=OLD, policy=deletions_only)
        self.assertEqual((d.kind, d.row, d.codes()), ("owner-review", 7, ["statements-deleted"]), d)

    def test_bot_over_the_daily_limit(self):
        d, msg, issues = self.run_one(_lower_all, user_type="Bot", created_at=OLD)
        self.assertEqual((d.kind, d.row, d.codes()), ("temporary", 9, ["unfavourable-daily-limit"]), d)
        self.assertEqual(len(issues), 1)
        self.assertIsNone(msg)
        d, _, _ = self.run_one(_lower_all, user_type="Bot", created_at=OLD, already=14)    # 14 + 6 = 20
        self.assertEqual(d.outcome, "merge", d)

    def test_bot_alone_above_the_per_product_limit(self):
        def small(doc):
            doc["limits"]["max_unfavourable_per_product_per_day"] = 4
        d, _, issues = self.run_one(_lower_all, user_type="Bot", created_at=OLD, policy=small, already=0)
        self.assertEqual((d.kind, d.codes(), d.owner_issue), ("owner-review", ["submission-exceeds-daily-limit"],
                                                              True), d)
        self.assertEqual(len(issues), 1)

    def test_type_not_read_keeps_every_rule(self):
        s = Scenario()
        self.addCleanup(s.close)
        young = NOW - datetime.timedelta(days=2)
        for user_type, expect in (("User", None), ("Bot", ["author-too-new"]), ("Organization", ["author-too-new"]),
                                  (None, ["author-too-new"])):
            inp = J.JudgeInput(now=NOW, policy=s.policy, number=1, base_ref="main", author="a",
                               author_type=user_type, author_created_at=young)
            d = J.precheck(inp)
            self.assertEqual(d.codes() if d else None, expect, user_type)
            self.assertEqual(J.author_limited(s.policy["automerge"], user_type), user_type != "User")

    def test_empty_unlimited_types_hold_a_person_again(self):
        def none_unlimited(doc):
            doc["limits"]["unlimited_account_types"] = []
        d, _, _ = self.run_one(_lower_all, policy=none_unlimited)
        self.assertIn("author-too-new", d.codes())


class StillHeldTest(_Case):
    """What still holds a person's submission: the checks of the data, the protected paths, the limit of new
    products per day, and the switches of rule 7 other than deleted statements."""

    def test_format_errors_reject(self):
        def bad(doc):
            doc["statements"]["alpha.nope.item"] = {"status": "yes", "src": [{"ref": "s1"}]}
        d, _, _ = self.run_one(bad)
        self.assertEqual((d.outcome, d.row), ("reject", 2), d)

    def test_protected_path_waits_for_the_owner(self):
        s = Scenario()
        self.addCleanup(s.close)
        s.fake.add_user("example-new", YOUNG)
        s.pr(31, {"tools/compat/x.py": b"x = 1\n"}, author="example-new")
        d = s.judge(31)
        self.assertEqual((d.kind, d.row, d.codes()), ("owner-review", 4, ["path-owner-review"]), d)

    def test_new_product_limit_holds_every_account(self):
        s = Scenario()
        self.addCleanup(s.close)
        inp = J.JudgeInput(now=NOW, policy=s.policy, number=1, base_ref="main", author="a",
                           author_type="User", new_products_today=1)
        reasons, _after, _issue = J._limits(inp, "demo-gamma", 0, True)
        self.assertEqual([c for c, _ in reasons], ["new-product-daily-limit"])

    def test_other_switches_of_rule_7_hold_a_person(self):
        def url_hold(doc):
            doc["product_changes"]["url_changed"] = "hold"
        s = Scenario(policy={"automerge": url_hold})
        self.addCleanup(s.close)
        s.fake.add_user("example-new", YOUNG)
        product = "products/demo-alpha.json"

        def f(doc):
            doc["url"] = "https://docs.demo-alpha.example/manual/other.html"
        s.pr(32, {product: s.edited(product, f)}, author="example-new")
        d = s.judge(32)
        self.assertEqual((d.kind, d.row, d.codes()), ("owner-review", 7, ["product-url-changed"]), d)


class DocumentsTest(unittest.TestCase):
    """[C1] The documents and the reply texts say what the code does."""

    def setUp(self):
        with open(os.path.join(helpers.REPO, "CONTRIBUTING.md"), encoding="utf-8") as f:
            self.text = f.read()

    def test_reason_table_matches_the_reply_texts(self):
        for code in ("author-too-new", "unfavourable-weaker-source", "statements-deleted"):
            self.assertIn("| `%s` | %s |" % (code, REASONS[code]), self.text, code)
        for code in ("author-too-new", "unfavourable-weaker-source", "statements-deleted",
                     "unfavourable-daily-limit", "submission-exceeds-daily-limit"):
            self.assertIn("a person's account (User)", REASONS[code], code)

    def test_no_document_says_every_account_type_has_the_age_rule(self):
        english, japanese = self.text.split("## 日本語", 1)
        self.assertNotIn("accounts younger than 7 days (every account type)", english)
        self.assertNotIn("作成 7 日未満のアカウント（どの種類のアカウントも）", japanese)
        with open(os.path.join(helpers.REPO, "docs", "operations.md"), encoding="utf-8") as f:
            ops = f.read()
        self.assertNotIn("作成からの日数（`min_account_age_days`）はどの種類にも当てる", ops)
        self.assertIn("投稿者を信頼する\n方針で、人のアカウントの投稿は、", ops)

    def test_contributing_names_the_rule_in_both_languages(self):
        english, japanese = self.text.split("## 日本語", 1)
        self.assertIn("A new account is not held for its age, and changes that lower a\nstate, delete statements "
                      "or replace a source are not held for that (rules 6, 7 and 9)", english)
        self.assertIn("作成から間もないアカウントでも待たされず、\n状態を下げる変更・記述を消す変更・出典を替える変更でも、"
                      "そのことでは保留になりません（規則 6、7、9）", japanese)

    def test_repository_policy(self):
        doc = helpers.load(os.path.join(helpers.REPO, "policy", "automerge.json"))
        self.assertEqual((doc["limits"]["unlimited_account_types"], doc["limits"]["min_account_age_days"],
                          doc["limits"]["max_unfavourable_per_product_per_day"]), (["User"], 7, 20))


if __name__ == "__main__":
    unittest.main()
