"""Scenario helper for the automation tests.

A Scenario is a base checkout (a copy of a fixture tree plus the repository's
schema/ and policy/, under tests/.tmp so that demo- products are allowed), a
FakeGitHub whose default branch holds exactly that tree, and a clock.
"""

import datetime
import io
import json
import os
import shutil

from tests import helpers
from tests.fakegh import FakeGitHub, read_dir
from tools.compat import automation
from tools.compat.collect import load_base_policy
from tools.compat.gh import GitHub

NOW = datetime.datetime(2026, 11, 10, 12, 0, 0, tzinfo=datetime.timezone.utc)
UTC = datetime.timezone.utc


def limited(policy=None):
    """The policy edits `policy` (as for Scenario) plus limits.unlimited_account_types []: the account age, the
    open-submission and daily merge limits, the per-product limit of unfavourable changes and the switches
    unfavourable_weaker_source and product_changes.statements_deleted then apply to the accounts of the fake
    (type User) as they apply to an account other than a person's (policy/automerge.json lists User;
    tests/test_d30_contributor_effort.py and tests/test_d33_trust_based.py cover the account types).
    For the tests of what those rules do."""
    out = dict(policy or {})
    before = out.get("automerge")

    def automerge(doc):
        if before is not None:
            before(doc)
        doc["limits"]["unlimited_account_types"] = []
    out["automerge"] = automerge
    return out


def jbytes(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


class Scenario:
    def __init__(self, base="valid", policy=None, now=NOW, edits=None):
        """policy: {"automerge": fn(doc)} etc.; each fn edits the parsed policy file in place.
        edits: {repository path: fn(doc)} applied to the base tree before it becomes the default branch."""
        self.checkout = helpers.materialize(base)
        shutil.copytree(os.path.join(helpers.REPO, "schema"), os.path.join(self.checkout, "schema"))
        for name, fn in (policy or {}).items():
            p = os.path.join(self.checkout, "policy", name + ".json")
            doc = helpers.load(p)
            fn(doc)
            helpers.save(p, doc)
        for rel, fn in (edits or {}).items():
            p = os.path.join(self.checkout, *rel.split("/"))
            doc = helpers.load(p)
            fn(doc)
            helpers.save(p, doc)
        self.fake = FakeGitHub()
        self.fake.set_main(read_dir(self.checkout))
        self.policy = load_base_policy(self.checkout)
        self.scratch = helpers.new_tmp()
        self.now = now
        self.out = io.StringIO()

    def close(self):
        helpers.cleanup(self.checkout)
        shutil.rmtree(self.scratch, ignore_errors=True)
        # every label name the tools sent or asked for is in tools/compat/labels.py LABELS
        if self.fake.unknown_labels:
            raise AssertionError("labels not in labels.LABELS: %s" % sorted(self.fake.unknown_labels))

    # ----- data helpers -------------------------------------------------
    def base_json(self, rel):
        return helpers.load(os.path.join(self.checkout, *rel.split("/")))

    def edited(self, rel, fn):
        doc = self.base_json(rel)
        fn(doc)
        return jbytes(doc)

    # ----- running ------------------------------------------------------
    def ctx(self, execute=True, now=None):
        gh = GitHub(self.fake, "OWNER/REPO", execute=execute, out=self.out)
        return automation.Ctx(gh, self.checkout, self.policy, now or self.now, self.scratch, self.out)

    def judge(self, number, merge=False, execute=True, now=None):
        return automation.judge_pr(self.ctx(execute, now), number, merge=merge)

    def pr(self, number, changes, **kw):
        return self.fake.add_pull(number, changes, **kw)

    def comment(self, number):
        cs = self.fake.comments.get(number, [])
        return cs[-1]["body"] if cs else None

    def labels(self, number):
        src = self.fake.pulls.get(number) or self.fake.issues.get(number)
        return sorted(lb["name"] for lb in src.get("labels", []))
