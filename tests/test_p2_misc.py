"""Automation: switches, workflows, forms, output text, products, negative checks, documents,
publishing (two fast-forward commits, dist never moves backwards) and small additions."""

import ast
import datetime
import io
import json
import os
import re
import shutil
import unittest

from tests import helpers
from tests.fakegh import read_dir
from tests.p2util import NOW, Scenario, jbytes
from tools.compat import automation, errors, forms
from tools.compat import judge as J

ALPHA = "support/demo-alpha/alpha.json"
WORKFLOWS = os.path.join(helpers.REPO, ".github", "workflows")


def set_notes(doc):
    doc["statements"]["alpha.lit.one"]["notes"] = "short note"


# ---------------------------------------------------------------------------
class SwitchTest(unittest.TestCase):
    """The switches of docs/operations.md chapter 6 flipped in a temporary copy of policy/automerge.json only."""

    def _judge(self, policy_fn, changes_fn):
        s = Scenario(policy={"automerge": policy_fn} if policy_fn else None)
        try:
            s.pr(1, changes_fn(s))
            return s.judge(1)
        finally:
            s.close()

    def test_switch_a_item_changes_automatic(self):
        def changes(s):
            def f(doc):
                doc["items"][0]["title_en"] = "Demo item one, renamed"
            return {"items/alpha.json": s.edited("items/alpha.json", f)}
        d = self._judge(None, changes)
        self.assertEqual((d.outcome, d.kind, d.row), ("hold", "owner-review", 4))
        d = self._judge(lambda doc: doc["classes"].update(items="auto"), changes)
        self.assertEqual((d.outcome, d.row), ("merge", 11), d)

    def test_switch_b_new_products_hold(self):
        def changes(s):
            return {"products/demo-gamma.json": jbytes({
                "id": "demo-gamma", "vendor": "Demo Vendor G", "name": "Demo Gamma", "short_name": "Gamma",
                "aliases": [], "st_name": None, "based_on": None, "url": None,
                "variants": [{"id": "default", "name": "Default"}], "default_variant": "default", "versions": []})}
        d = self._judge(None, changes)
        self.assertEqual(d.outcome, "merge", d)
        d = self._judge(lambda doc: doc["product_changes"].update(new_product="hold"), changes)
        self.assertEqual((d.outcome, d.kind, d.row), ("hold", "owner-review", 7))
        self.assertIn("new-product-hold", d.codes())

    def test_switch_c_product_name_changes_hold(self):
        def changes(s):
            def f(doc):
                doc["name"] = "Demo PLC Studio A Next"
            return {"products/demo-alpha.json": s.edited("products/demo-alpha.json", f)}
        d = self._judge(None, changes)
        self.assertEqual(d.outcome, "merge", d)
        d = self._judge(lambda doc: doc["product_changes"].update(display_names="hold"), changes)
        self.assertEqual((d.outcome, d.row), ("hold", 7))
        self.assertIn("product-name-changed", d.codes())

    def test_switch_d_weaker_evidence_unfavourable_automatic(self):
        def changes(s):
            def f(doc):
                doc["statements"]["alpha.func.symbol_form"] = {"status": "no", "src": [{"ref": "s2"}]}
            return {ALPHA: s.edited(ALPHA, f)}
        # auto is the default; hold keeps working for an account other than a person's (unlimited_account_types
        # empty, as p2util.limited does; a person's account is not held by the switch)
        d = self._judge(lambda doc: (doc.update(unfavourable_weaker_source="hold"),
                                     doc["limits"].update(unlimited_account_types=[])), changes)
        self.assertEqual((d.outcome, d.row), ("hold", 6))
        d = self._judge(None, changes)
        self.assertEqual((d.outcome, d.unfavourable), ("merge", 1), d)


# ---------------------------------------------------------------------------
def _workflow_files():
    return sorted(os.path.join(WORKFLOWS, n) for n in os.listdir(WORKFLOWS) if n.endswith(".yml"))


def _indent(ln):
    return len(ln) - len(ln.lstrip())


def _strip_comments(text):
    """Text without YAML comments (a # at line start or after white space); line structure is kept."""
    return "\n".join(re.sub(r"(^|\s)#.*$", r"\1", ln) for ln in text.split("\n"))


def _key_re(names):
    """A mapping key (block or flow style, optionally quoted, white space before the colon allowed)."""
    return re.compile(r"(?:^|[\s{,])[\"']?(?:%s)[\"']?\s*:" % names, re.M | re.I)


def _run_blocks(text):
    """Lines of every run: value. A run key is found as a block key (first key after "- " or not)
    and as a flow key; the value is the rest of the line plus every following line that is more
    indented than the key (plain, quoted and block scalars with any indicator). Too many lines are
    taken rather than too few. Only full-line comments are skipped."""
    lines = text.split("\n")
    out = []
    for i, ln in enumerate(lines):
        if ln.lstrip().startswith("#"):
            continue
        m = re.match(r"^(\s*(?:-\s+)*)([\"']?)run\2\s*:(.*)$", ln, re.I)
        if m:
            col = len(m.group(1))
            out.append(m.group(3))
        else:
            fm = re.search(r"[{,]\s*[\"']?run[\"']?\s*:(.*)$", ln, re.I)
            if not fm:
                continue
            col = _indent(ln)
            out.append(fm.group(1))
        for nxt in lines[i + 1:]:
            if nxt.strip() and _indent(nxt) <= col:
                break
            out.append(nxt)
    return out


def _jobs_and_problems(text):
    """({job name: job text}, problems) from the jobs: block. The job key indent is taken from the
    first job; every line at that indent must be a plain or quoted job key, otherwise the form is
    not recognised and that is a problem (fail closed)."""
    lines = text.split("\n")
    if "jobs:" not in lines:
        return {}, ["no-jobs-block"]
    jobs, problems, name, cur, ind = {}, [], None, [], None
    for ln in lines[lines.index("jobs:") + 1:]:
        if not ln.strip() or ln.lstrip().startswith("#"):
            if name:
                cur.append(ln)
            continue
        i = _indent(ln)
        if i == 0:
            break
        if ind is None:
            ind = i
        if i < ind:
            problems.append("job-indent: " + ln.strip())
        elif i == ind:
            if name:
                jobs[name] = "\n".join(cur)
            name, cur = None, []
            m = re.match(r"^ *([\"']?)([A-Za-z0-9_-]+)\1:\s*(?:#.*)?$", ln)
            if m:
                name = m.group(2)
            else:
                problems.append("job-key-unrecognised: " + ln.strip())
        elif name:
            cur.append(ln)
    if name:
        jobs[name] = "\n".join(cur)
    return jobs, problems


def _jobs(text):
    """{job name: job text} from the jobs: block."""
    return _jobs_and_problems(text)[0]


def _steps(text):
    """([step text of every steps: block of every job], problems). Only the block form of steps is
    recognised; a step starts at a line that begins with a dash at the indent of the first step."""
    lines = _strip_comments(text).split("\n")
    steps, problems = [], []
    for i, ln in enumerate(lines):
        m = re.match(r"^(\s*)[\"']?steps[\"']?\s*:(.*)$", ln)
        if not m:
            continue
        base = len(m.group(1))
        if m.group(2).strip():
            problems.append("steps-not-block: " + ln.strip())
            continue
        dash, cur = None, None
        for nxt in lines[i + 1:]:
            if not nxt.strip():
                if cur is not None:
                    cur.append(nxt)
                continue
            ind = _indent(nxt)
            dashed = nxt.lstrip().startswith("-")
            if ind < base or (ind == base and not dashed):
                break
            if dash is None:
                dash = ind
                if not dashed:
                    problems.append("steps-not-a-list: " + nxt.strip())
            if ind == dash and dashed:
                if cur is not None:
                    steps.append("\n".join(cur))
                cur = [nxt]
            elif cur is not None:
                cur.append(nxt)
        if cur is not None:
            steps.append("\n".join(cur))
    return steps, problems


PINNED_RE = re.compile(r"^(actions|github)/[A-Za-z0-9_.-]+@(?!0{40}$)[0-9a-f]{40}$")
USES_LINE_RE = re.compile(r"^\s*-?\s*uses:\s*(\S+)@([0-9a-f]{40})\s+# (v\d+\.\d+\.\d+)\s*$")
USES_RE = re.compile(r"(?:^|[\s{,])[\"']?uses[\"']?\s*:\s*(?:\"([^\"]*)\"|'([^']*)'|([^\s,}]*))", re.M | re.I)
CHECKOUT_RE = re.compile(r"(?:^|[\s{,])[\"']?uses[\"']?\s*:\s*[\"']?actions/checkout@", re.M | re.I)
EVENT_RE = re.compile(r"\$\{\{.*?\bgithub\s*(?:\.\s*|\[\s*['\"])(?:event|head_ref)", re.S | re.I)


def check_uses_pinned(text):
    """Problems with the uses: values of a workflow text. Every uses key is found whatever its
    position, quoting or style; a uses word that is not recognised as a key is a problem."""
    stripped = _strip_comments(text)
    values = [next(g for g in m.groups() if g is not None) for m in USES_RE.finditer(stripped)]
    problems = []
    if not values:
        problems.append("no-uses")
    if len(re.findall(r"\buses\b", stripped, re.I)) != len(values):
        problems.append("uses-unrecognised")
    problems += ["uses-not-pinned: " + v for v in values if not PINNED_RE.fullmatch(v)]
    return problems


def check_action_pins(texts):
    """Problems with the uses lines of all workflow texts (name -> text): every uses line carries a
    release tag comment ("# v1.2.3") after the 40-digit commit, and one action has one commit in all files."""
    problems, commits = [], {}
    for name, text in sorted(texts.items()):
        for ln in text.split("\n"):
            if not re.search(r"\buses\b", ln.split("#", 1)[0]):
                continue
            m = USES_LINE_RE.match(ln)
            if not m:
                problems.append("uses-without-tag-comment: %s: %s" % (name, ln.strip()))
                continue
            commits.setdefault(m.group(1), {}).setdefault(m.group(2), set()).add(m.group(3))
    for action, by_commit in sorted(commits.items()):
        tags = set().union(*by_commit.values())
        if len(by_commit) > 1 or len(tags) > 1:
            problems.append("action-with-several-pins: " + action)
    return problems


def check_run_expressions(text):
    """Problems: an event or head_ref expression inside any run: value."""
    return ["event-expression-in-run"] if EVENT_RE.search("\n".join(_run_blocks(text))) else []


def check_permissions(text):
    """Problems: no top-level permissions: {}, an unrecognised job key, a job without its own permissions."""
    problems = [] if re.search(r"(?m)^permissions: \{\}$", text) else ["no-top-level-permissions"]
    jobs, found = _jobs_and_problems(text)
    problems += found
    if not jobs:
        problems.append("no-jobs")
    for job, body in jobs.items():
        body_lines = [ln for ln in body.split("\n") if ln.strip() and not ln.lstrip().startswith("#")]
        child = min((_indent(ln) for ln in body_lines), default=None)
        if child is None or not re.search(r"(?m)^ {%d}[\"']?permissions[\"']?\s*:" % child, body):
            problems.append("job-without-permissions: " + job)
    return problems


def check_checkout(text, expected=1):
    """Problems with the checkout steps of all jobs. A checkout is a step that holds a uses key for
    actions/checkout whatever its first key; the number of recognised ones must equal the number of
    occurrences of the text actions/checkout (comments left out), so an unrecognised form fails."""
    steps, problems = _steps(text)
    found = [s for s in steps if CHECKOUT_RE.search(s)]
    if len(found) != expected:
        problems.append("checkout-count: %d" % len(found))
    if len(re.findall(r"actions/checkout", _strip_comments(text), re.I)) != len(found):
        problems.append("checkout-unrecognised")
    for step in found:
        if _key_re("ref|repository").search(step):
            problems.append("checkout-ref-or-repository")
        values = [m.group(1) for m in re.finditer(
            r"(?:^|[\s{,])[\"']?persist-credentials[\"']?\s*:\s*[\"']?([^\s,}\"']*)", step, re.M | re.I)]
        if values != ["false"]:
            problems.append("checkout-persist-credentials")
    return problems


# A Python interpreter named as a command word: python, python3, python3.12, py, with or without a path
# and .exe, in any letter case. "compat.py" and PYTHONPATH are not matches (word characters, dot or hyphen
# around the name).
PYTHON_RE = re.compile(r"(?<![\w.\-])(?:[\w./\-]*/)?(?:python[0-9.]*|py)(?:\.exe)?(?![\w\-])", re.I)
ISOLATED_RE = re.compile(r"[ \t]+-I[ \t]+-B[ \t]+compat\.py(?=[ \t]|$)", re.M)


def python_invocations(text):
    """(start, matched text, rest of the line) of every Python invocation in every run block. Line
    continuations (backslash + newline) are joined first."""
    joined = re.sub(r"\\\n[ \t]*", " ", "\n".join(_run_blocks(text)))
    out = []
    for m in PYTHON_RE.finditer(joined):
        out.append((m.start(), m.group(0), joined[m.end():].split("\n", 1)[0]))
    return out


def check_python_isolated(text):
    """Problems: a Python invocation in a run block that is not followed by -I -B compat.py."""
    return ["python-not-isolated: %s%s" % (name, rest[:40]) for _start, name, rest in python_invocations(text)
            if not ISOLATED_RE.match(rest)]


def check_no_cache(text):
    """Problems: actions/cache in any case, or a cache input (cache, cache-dependency-path, ...)."""
    problems = ["actions-cache"] if re.search(r"actions/cache", text, re.I) else []
    if _key_re(r"cache(?:-[\w-]+)?").search(_strip_comments(text)):
        problems.append("cache-input")
    return problems


class WorkflowStaticTest(unittest.TestCase):
    """Machine checks of .github/workflows/*.yml."""

    def setUp(self):
        self.files = _workflow_files()
        self.assertEqual(sorted(os.path.basename(f) for f in self.files),
                         ["halt.yml", "intake.yml", "judge.yml", "publish.yml", "sweep.yml"])
        self.texts = {}
        for f in self.files:
            with open(f, encoding="utf-8") as fh:
                self.texts[os.path.basename(f)] = fh.read()

    def _plant(self, name, old, new):
        """Text of a temporary copy of the real workflow file with old replaced by new."""
        self.assertIn(old, self.texts[name])
        tmp = helpers.new_tmp()
        try:
            path = os.path.join(tmp, name)
            with open(path, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(self.texts[name].replace(old, new, 1))
            with open(path, encoding="utf-8") as fh:
                return fh.read()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def _plant_steps(self, extra, name="judge.yml"):
        """Planted copy with extra step lines at the top of the first job's steps."""
        return self._plant(name, "    steps:\n", "    steps:\n" + extra)

    def _plant_jobs(self, extra, name="judge.yml"):
        """Planted copy with extra job lines after the real jobs."""
        return self._plant(name, "        run: python -I -B compat.py judge-pr --execute\n",
                           "        run: python -I -B compat.py judge-pr --execute\n" + extra)

    def test_uses_pinned_github_actions_only(self):
        for name, text in self.texts.items():
            self.assertEqual(check_uses_pinned(text), [], name)

    def test_planted_unpinned_or_foreign_uses_are_found(self):
        sha = "a" * 40
        cases = [
            "      - name: x\n        uses: actions/setup-python@v5\n",
            "      - name: x\n        \"uses\": actions/setup-python@v5\n",
            "      - name: x\n        uses : actions/setup-python@v5\n",
            "      - {uses: actions/setup-python@v5}\n",
            "      - {name: x, uses: 'actions/setup-python@v5'}\n",
            "      - name: x\n        uses: \"evil/action@%s\"\n" % sha,
            "      - {uses: evil/action@%s}\n" % sha,
            "      - name: x\n        uses: ./local-action\n",
            "      - name: x\n        uses: docker://alpine:3\n",
        ]
        for extra in cases:
            problems = check_uses_pinned(self._plant_steps(extra))
            self.assertTrue(any(p.startswith("uses-not-pinned") for p in problems), (extra, problems))
        problems = check_uses_pinned(self._plant_steps("      - name: x\n        uses:\n          actions/setup-python@v5\n"))
        self.assertTrue(problems)

    def test_no_event_expressions_in_run(self):
        for name, text in self.texts.items():
            self.assertEqual(check_run_expressions(text), [], name)

    def test_planted_event_expressions_in_run_are_found(self):
        ev = "${{ github.event.issue.title }}"
        cases = [
            "      - name: x\n        run: echo %s\n" % ev,
            "      - name: x\n        run: |\n          echo hi\n          echo %s\n" % ev,
            "      - name: x\n        run: >\n          echo %s\n" % ev,
            "      - name: x\n        run: |-\n          echo %s\n" % ev,
            "      - name: x\n        run: |+\n          echo %s\n" % ev,
            "      - name: x\n        run: >+\n          echo %s\n" % ev,
            "      - name: x\n        run: |2\n          echo %s\n" % ev,
            "      - name: x\n        run: | # comment\n          echo %s\n" % ev,
            "      - run: |\n          echo %s\n" % ev,
            "      - run: echo %s\n" % ev,
            "      - name: x\n        run: \"echo %s\"\n" % ev,
            "      - name: x\n        run: 'echo %s'\n" % ev,
            "      - name: x\n        \"run\": echo %s\n" % ev,
            "      - name: x\n        run : echo %s\n" % ev,
            "      - name: x\n        run: echo\n          %s\n" % ev,
            "      - {name: x, run: \"echo %s\"}\n" % ev,
            "      - {run: \"echo ${{ github.head_ref }}\"}\n",
            "      - name: x\n        run: echo ${{github.event.issue.title}}\n",
            "      - name: x\n        run: echo ${{ format('{0}', github.event.issue.title) }}\n",
            "      - name: x\n        run: echo ${{ github['event'].issue.title }}\n",
        ]
        for extra in cases:
            self.assertEqual(check_run_expressions(self._plant_steps(extra)), ["event-expression-in-run"], extra)
        # an expression in env: next to a run is the safe pattern and is not a run value
        safe = "      - run: echo hi\n        env:\n          T: %s\n" % ev
        self.assertEqual(check_run_expressions(self._plant_steps(safe)), [])
        safe = "      - name: x\n        env:\n          T: %s\n        run: echo \"$T\"\n" % ev
        self.assertEqual(check_run_expressions(self._plant_steps(safe)), [])

    def test_every_job_declares_permissions(self):
        for name, text in self.texts.items():
            self.assertEqual(check_permissions(text), [], name)

    def test_planted_jobs_without_permissions_are_found(self):
        body = "    runs-on: ubuntu-latest\n    steps:\n      - run: echo hi\n"
        cases = [
            ("  second:\n" + body, "job-without-permissions: second"),
            ("  \"second\":\n" + body, "job-without-permissions: second"),
            ("  second:  # a comment\n" + body, "job-without-permissions: second"),
            ("  second: {runs-on: ubuntu-latest}\n", "job-key-unrecognised"),
            ("  second:\n    runs-on: ubuntu-latest\n    steps:\n      - name: x\n        permissions: {}\n"
             "        run: echo hi\n", "job-without-permissions: second"),
        ]
        for extra, expect in cases:
            problems = check_permissions(self._plant_jobs(extra))
            self.assertTrue(any(p.startswith(expect) for p in problems), (extra, problems))
        problems = check_permissions(self._plant("judge.yml", "permissions: {}\njobs:", "jobs:"))
        self.assertIn("no-top-level-permissions", problems)

    def test_exactly_one_checkout_without_ref_or_repository(self):
        for name, text in self.texts.items():
            self.assertEqual(check_checkout(text), [], name)

    def test_planted_checkouts_are_found(self):
        sha = "a" * 40
        co = "actions/checkout@" + sha
        head = "${{ github.event.pull_request.head.sha }}"
        cases = [
            # named first key, the head of the submitted change
            ("      - name: head\n        uses: %s\n        with:\n          ref: %s\n" % (co, head),
             ["checkout-count: 2", "checkout-ref-or-repository", "checkout-persist-credentials"]),
            ("      - name: head\n        uses: %s\n        with:\n          repository: evil/fork\n"
             "          persist-credentials: false\n" % co,
             ["checkout-count: 2", "checkout-ref-or-repository"]),
            ("      - name: head\n        uses: %s\n        with:\n          fetch-depth: 1\n" % co,
             ["checkout-count: 2", "checkout-persist-credentials"]),
            ("      - name: head\n        uses: \"%s\"\n        with:\n          persist-credentials: false\n" % co,
             ["checkout-count: 2"]),
            ("      - name: head\n        uses : '%s'\n        with:\n          persist-credentials: false\n" % co,
             ["checkout-count: 2"]),
            ("      - name: head\n        \"uses\": %s\n        with: {persist-credentials: false}\n" % co,
             ["checkout-count: 2"]),
            ("      - name: head\n        uses: %s\n        with: {\"ref\": x, persist-credentials: false}\n" % co,
             ["checkout-count: 2", "checkout-ref-or-repository"]),
            # flow style step
            ("      - {uses: %s, with: {ref: x}}\n" % co,
             ["checkout-count: 2", "checkout-ref-or-repository", "checkout-persist-credentials"]),
            ("      - {name: head, uses: %s, with: {persist-credentials: false}}\n" % co,
             ["checkout-count: 2"]),
            # upper case owner is the same action for GitHub
            ("      - name: head\n        uses: Actions/Checkout@%s\n        with:\n          persist-credentials: false\n"
             % sha, ["checkout-count: 2"]),
        ]
        for extra, expect in cases:
            problems = check_checkout(self._plant_steps(extra))
            for e in expect:
                self.assertIn(e, problems, (extra, problems))
        # the real checkout step itself with a ref, with another repository, without persist-credentials
        real = "        with:\n          persist-credentials: false\n"
        for new, expect in (("        with:\n          ref: x\n          persist-credentials: false\n",
                             "checkout-ref-or-repository"),
                            ("        with:\n          repository: evil/fork\n          persist-credentials: false\n",
                             "checkout-ref-or-repository"),
                            ("        with:\n          fetch-depth: 1\n", "checkout-persist-credentials"),
                            ("        with:\n          persist-credentials: true\n", "checkout-persist-credentials")):
            self.assertIn(expect, check_checkout(self._plant("judge.yml", real, new)), new)
        # no checkout at all
        removed = self._plant("judge.yml", "      - uses: actions/checkout@", "      - uses: actions/other@")
        self.assertIn("checkout-count: 0", check_checkout(removed))

    def test_checkout_in_a_form_that_is_not_parsed_fails_closed(self):
        co = "actions/checkout@" + "a" * 40
        cases = [
            "  second: {runs-on: ubuntu-latest, permissions: {}, steps: [{uses: %s}]}\n" % co,
            "  second:\n    runs-on: ubuntu-latest\n    permissions: {}\n    steps: [{uses: %s}]\n" % co,
            "  second:\n    runs-on: ubuntu-latest\n    permissions: {}\n    steps:\n      - run: echo hi\n"
            "    other:\n      uses: %s\n" % co,
            "  second:\n    permissions: {}\n    uses: %s\n" % co,
        ]
        for extra in cases:
            problems = check_checkout(self._plant_jobs(extra))
            self.assertTrue(problems, extra)
            self.assertTrue(any(p.startswith(("checkout-unrecognised", "steps-not-block")) for p in problems),
                            (extra, problems))

    def test_python_started_isolated(self):
        # every Python invocation of every run block, not the first match per line
        for name, text in self.texts.items():
            self.assertTrue(python_invocations(text), name)
            self.assertEqual(check_python_isolated(text), [], name)

    def test_planted_python_invocations_without_isolation_are_found(self):
        ok = "python -I -B compat.py judge-pr --execute"
        cases = [
            "      - run: %s && python evil.py\n" % ok,                       # a second one on the same line
            "      - run: %s; python3 -c x\n" % ok,
            "      - run: %s | py -3 x.py\n" % ok,
            "      - run: echo $(python -c x)\n",
            "      - run: echo `python3 -c x`\n",
            "      - run: |\n          %s\n          python3 evil.py\n" % ok,  # multi-line block
            "      - run: >\n          %s\n          py evil.py\n" % ok,
            "      - name: x\n        run: |-\n          %s\n          /usr/bin/python3 evil.py\n" % ok,
            "      - run: python3.12 -I compat.py x\n",
            "      - run: python -B -I compat.py x\n",
            "      - run: PYTHONSAFEPATH=1 python evil.py\n",
            "      - {run: \"%s && python evil.py\"}\n" % ok,
            "      - run: Python -I evil.py\n",
        ]
        for extra in cases:
            problems = check_python_isolated(self._plant_steps(extra))
            self.assertTrue(problems, extra)
            self.assertTrue(all(p.startswith("python-not-isolated") for p in problems), (extra, problems))
        # accepted: an isolated invocation, also after a line continuation, and words that only contain "py"
        for extra in ("      - run: %s && python3 -I -B compat.py sweep --execute\n" % ok,
                      "      - run: |\n          python \\\n            -I -B compat.py x\n",
                      "      - run: echo compat.py happy PYTHONPATH\n"):
            self.assertEqual(check_python_isolated(self._plant_steps(extra)), [], extra)

    def test_no_cache_in_privileged_workflows(self):
        for name, text in self.texts.items():
            self.assertEqual(check_no_cache(text), [], name)

    def test_planted_caches_are_found(self):
        sha = "a" * 40
        cases = [
            ("      - uses: actions/cache@%s\n" % sha, "actions-cache"),
            ("      - uses: actions/cache/restore@%s\n" % sha, "actions-cache"),
            ("      - uses: Actions/Cache@%s\n" % sha, "actions-cache"),
            ("      - {uses: \"actions/cache@%s\"}\n" % sha, "actions-cache"),
            ("      - name: x\n        uses: actions/setup-python@%s\n        with:\n          cache: pip\n" % sha,
             "cache-input"),
            ("      - name: x\n        uses: actions/setup-python@%s\n        with:\n          cache-dependency-path: x\n"
             % sha, "cache-input"),
            ("      - name: x\n        uses: actions/setup-python@%s\n        with: {\"cache\": pip}\n" % sha,
             "cache-input"),
        ]
        for extra, expect in cases:
            self.assertIn(expect, check_no_cache(self._plant_steps(extra)), extra)

    def test_triggers_limited_to_main(self):
        # S75: pull_request_target of judge.yml has no branches filter, so a pull request against another branch
        # gets base-not-main (rule 1) instead of no answer; judge-pr runs the default branch's code either way.
        for name, text in self.texts.items():
            on = text.split("\non:\n", 1)[1].split("\npermissions:", 1)[0]
            if "push:" in on or ("pull_request_target:" in on and name != "judge.yml"):
                self.assertIn("branches: [main]", on, name)
            if name == "judge.yml":
                self.assertNotIn("branches:", on, name)
            self.assertNotIn("pull_request:", on.replace("pull_request_target:", ""), name)
            if any(t in on for t in ("workflow_dispatch:", "schedule:", "issues:")):
                for job, body in _jobs(text).items():
                    self.assertIn("github.ref == 'refs/heads/main'", body, (name, job))

    def test_every_action_is_pinned_to_a_real_commit_with_a_tag_comment(self):
        count = 0
        for name, text in self.texts.items():
            self.assertEqual(check_uses_pinned(text), [], name)
            count += len(re.findall(r"(?m)^\s*-?\s*uses:", text))
        self.assertEqual(count, 10)
        self.assertEqual(check_action_pins(self.texts), [])
        self.assertNotIn("PLACEHOLDER-SHA", "".join(self.texts.values()))
        self.assertNotIn("@" + "0" * 40, "".join(self.texts.values()))

    def test_planted_bad_pins_are_found(self):
        real = re.search(r"actions/checkout@([0-9a-f]{40})", self.texts["judge.yml"]).group(1)
        other = "b" * 40
        self.assertNotEqual(real, other)
        # an all-zero commit and a tag reference are not pins
        for new in ("0" * 40, "v7"):
            planted = self._plant("judge.yml", "actions/checkout@" + real, "actions/checkout@" + new)
            problems = check_uses_pinned(planted)
            self.assertTrue(any(p.startswith("uses-not-pinned") for p in problems), (new, problems))
        # a pin without the tag comment
        planted = self._plant("judge.yml", "actions/checkout@" + real + " # v", "actions/checkout@" + real + " # ")
        self.assertTrue(any(p.startswith("uses-without-tag-comment") for p in check_action_pins(
            dict(self.texts, **{"judge.yml": planted}))))
        # two different commits of one action in two workflows
        planted = self._plant("halt.yml", "actions/checkout@" + real, "actions/checkout@" + other)
        self.assertEqual(check_uses_pinned(planted), [])
        self.assertIn("action-with-several-pins: actions/checkout",
                      check_action_pins(dict(self.texts, **{"halt.yml": planted})))


# ---------------------------------------------------------------------------
class FormsTest(unittest.TestCase):
    """Issue forms: generation, parsing and the checks of the answers."""

    def setUp(self):
        self.defs = forms.definitions(forms.product_ids(helpers.REPO))

    def test_generated_yaml_equals_committed_files(self):
        out = io.StringIO()
        self.assertEqual(automation.main(["forms", "--check", "--tree", helpers.REPO], out), 0, out.getvalue())

    def test_every_form_round_trips(self):
        for form in self.defs:
            values = {}
            for f in form["fields"]:
                if f["type"] == "checkboxes":
                    values[f["id"]] = [forms.CONSENT_OPTION]
                elif f["type"] == "dropdown":
                    values[f["id"]] = f["options"][-1]
                else:
                    values[f["id"]] = "line one\nline two" if f["type"] == "textarea" else "v-" + f["id"]
            got_form, got = forms.parse_body(forms.render_body(form, values), self.defs)
            self.assertEqual(got_form["name"], form["name"])
            self.assertEqual(got, values, form["name"])

    def _support_body(self, notes="", product="demo-alpha"):
        form = [f for f in self.defs if f["name"] == "support"][0]
        return form, forms.render_body(form, {"product": product, "item": "alpha.lit.two", "status": "yes",
                                              "notes": notes, "source_type": "tested", "version_tested": "V3",
                                              "method": "Compiled a test program",
                                              "consent": [forms.CONSENT_OPTION]})

    def test_s22_injected_heading_is_rejected(self):
        _f, body = self._support_body(notes="ok\n### Product id / 製品 id\n\nsiemens-step7-tia")
        with self.assertRaises(forms.FormError) as cm:
            forms.parse_body(body, self.defs)
        self.assertEqual([c for c, _ in cm.exception.reasons], ["form-heading-in-value"])
        _f, body = self._support_body(notes="#### small heading")
        with self.assertRaises(forms.FormError) as cm:
            forms.parse_body(body, self.defs)
        self.assertEqual(cm.exception.reasons, [("form-heading-in-value", "notes")])

    def test_s22_no_response_is_empty(self):
        _f, body = self._support_body()
        self.assertIn("_No response_", body)
        _form, values = forms.parse_body(body, self.defs)
        self.assertEqual(values["notes"], "")
        self.assertEqual(values["variants"], "")

    def test_consent_and_choices(self):
        _f, body = self._support_body()
        with self.assertRaises(forms.FormError) as cm:
            forms.parse_body(body.replace("- [X] ", "- [ ] "), self.defs)
        self.assertIn("form-consent-missing", [c for c, _ in cm.exception.reasons])
        with self.assertRaises(forms.FormError) as cm:
            forms.parse_body(body.replace("\n\nyes\n\n", "\n\nmaybe\n\n"), self.defs)
        self.assertIn(("form-bad-choice", "status"), cm.exception.reasons)
        with self.assertRaises(forms.FormError) as cm:
            forms.parse_body("text before\n\n" + body, self.defs)
        self.assertIn("form-unexpected-text", [c for c, _ in cm.exception.reasons])
        with self.assertRaises(forms.FormError):
            forms.parse_body("### Something else\n\nx\n", self.defs)

    def test_support_form_for_one_variant_keeps_the_others(self):
        s = Scenario()
        try:
            defs = forms.definitions(forms.product_ids(s.checkout))
            form = [f for f in defs if f["name"] == "support"][0]
            values = {"product": "demo-alpha", "item": "alpha.lit.one", "variants": "lite", "status": "no",
                      "source_type": "tested", "version_tested": "V3", "method": "Compiled a test program"}
            changes, pid = forms.build_change(s.checkout, form, values)
            st = json.loads(changes[ALPHA])["statements"]["alpha.lit.one"]
            self.assertEqual(pid, "demo-alpha")
            self.assertEqual([e.get("variants") for e in st], [["std"], ["lite"]])
            self.assertEqual(st[0]["status"], "yes")
        finally:
            s.close()

    def test_form_field_ids_are_exported_for_the_site(self):
        out = io.StringIO()
        self.assertEqual(automation.main(["export-form-fields", "--tree", helpers.REPO], out), 0)
        data = json.loads(out.getvalue())
        self.assertEqual(sorted(data["forms"]), sorted(f["name"] for f in self.defs))
        self.assertIn("item", data["forms"]["support"]["fields"])
        self.assertNotIn("row", data["prefill"])
        for form in self.defs:
            path = os.path.join(helpers.REPO, ".github", "ISSUE_TEMPLATE", form["name"] + ".yml")
            with open(path, encoding="utf-8") as f:
                ids = re.findall(r"(?m)^    id: (\S+)$", f.read())
            self.assertEqual(ids, data["forms"][form["name"]]["fields"])


# ---------------------------------------------------------------------------
HOSTILE = ["<img", "<script", "@someone", "](", "evil.example", "onerror", "curl", "<b>"]


class OutputTextTest(unittest.TestCase):
    """Comments and commit messages hold only fixed text, codes, counts, safe locations,
    the number and the login."""

    def test_hostile_values_never_reach_comments_or_commit_messages(self):
        s = Scenario()
        try:
            def f(doc):
                doc["statements"]["alpha.lit.one"]["notes"] = "see [x](https://evil.example) @someone <img>"
            s.pr(1, {ALPHA: s.edited(ALPHA, f)})       # notes fail validation (url-like) -> reject
            s.judge(1)
            s.pr(2, {ALPHA: s.edited(ALPHA, set_notes)}, author="example-u2")
            s.judge(2, merge=True)
            texts = [json.dumps(c[2], ensure_ascii=False) for c in s.fake.mutating()]
            self.assertTrue(any("commit_message" in t for t in texts))
            for t in texts:
                for bad in HOSTILE:
                    self.assertNotIn(bad, t)
        finally:
            s.close()

    def test_render_drops_unsafe_locations_and_logins(self):
        d = J._d("reject", None, 2, [("ref-unknown-item", "support/x/a.json/statements/[x](https://evil.example)"),
                                     ("not-a-code <img>", "ok/path"), ("schema-type", "@someone")])
        text = automation.render_comment(d, 5, "@someone <img src=x>")
        for bad in HOSTILE:
            self.assertNotIn(bad, text)
        self.assertIn("Submission #5.", text)
        self.assertNotIn("someone", text)                 # no login is written (D39)
        self.assertIn("`ref-unknown-item` at `?`", text)
        title, message = automation.commit_message(5, "evil<script>", J._d("merge", None, 11, [], product="x]("))
        for bad in HOSTILE + ["x]("]:
            self.assertNotIn(bad, title + message)
        allowed = re.compile(r"[A-Za-z0-9 #().,:/`*_?\-\n<>!\[\]~]*")
        self.assertTrue(allowed.fullmatch(text.replace(automation.MARKER, "")), text)

    def test_one_comment_edited_in_place(self):
        s = Scenario()
        try:
            s.pr(3, {"scripts/a.sh": b"x\n"})
            s.judge(3)
            s.judge(3)
            s.judge(3)
            self.assertEqual(len(s.fake.comments[3]), 1)
            posts = [c for c in s.fake.mutating() if c[0] == "POST" and c[1].endswith("/issues/3/comments")]
            self.assertEqual(len(posts), 1)
        finally:
            s.close()


# ---------------------------------------------------------------------------
PRODUCT_IDS = ["abb-automation-builder", "codesys", "fpwin-pro7", "gxworks3", "jiecc", "kv-studio", "machine-expert",
               "openplc", "oprex-uacs", "plcnext-engineer", "siemens-step7-tia", "studio5000", "sysmac-studio", "twincat3"]


class ProductsTest(unittest.TestCase):
    """The product files of the repository."""

    def _tree(self):
        tmp = helpers.new_tmp()
        tree = os.path.join(tmp, "tree")
        for d in ("spec", "products", "policy", "schema"):
            shutil.copytree(os.path.join(helpers.REPO, d), os.path.join(tree, d))
        exc = os.path.join(tree, "spec", "mapping-exceptions.json")
        if os.path.exists(exc):          # it refers to items/, which this copy leaves out
            os.remove(exc)
        return tree

    def _codes(self, tree):
        code, res, _ = helpers.run_cli_json("validate", tree)
        return [f["code"] for f in res["findings"]]

    def test_eight_products_validate(self):
        names = sorted(n[:-5] for n in os.listdir(os.path.join(helpers.REPO, "products")))
        self.assertEqual(names, PRODUCT_IDS)
        tree = self._tree()
        try:
            self.assertEqual(self._codes(tree), [])
        finally:
            helpers.cleanup(tree)

    def test_b21_display_rules_of_product_names(self):
        cases = [("vendor", "V" * 81, "display-too-long"),
                 ("short_name", "S" * 25, "display-too-long"),
                 ("name", "CODESYS discontinued, see example.com", "display-host-like"),
                 ("name", "CODESYS (www.example)", "display-url-like"),
                 ("name", "CODESYS \U0001F600", "display-charset"),
                 ("name", "CODE‮SYS", "display-bidi"),
                 ("st_name", "S" * 25, "display-too-long")]
        tree = self._tree()
        try:
            p = os.path.join(tree, "products", "codesys.json")
            original = helpers.load(p)
            for field, value, expect in cases:
                doc = dict(original)
                doc[field] = value
                helpers.save(p, doc)
                self.assertEqual(self._codes(tree), [expect], (field, value))
            doc = dict(original, aliases=["CODESYS ​ V3"])
            helpers.save(p, doc)
            self.assertEqual(self._codes(tree), ["display-zero-width"])
        finally:
            helpers.cleanup(tree)


# ---------------------------------------------------------------------------
class NegativeTest(unittest.TestCase):
    """What must not happen (sending without --execute, network outside the HTTP module, git push, real
    logins in fixtures, files under support/ that are no valid answer of a registered product)."""

    def test_no_entry_point_mutates_without_execute(self):
        s = Scenario()
        try:
            s.fake.add_issue(9, author="github-actions[bot]", labels=("automerge-halted",))
            s.fake.issues[9]["state"] = "closed"
            s.pr(1, {ALPHA: s.edited(ALPHA, set_notes)}, labels=("merge-queued",))
            s.pr(2, {"scripts/x.sh": b"x\n"}, author="example-u2")
            defs = forms.definitions(forms.product_ids(s.checkout))
            form = [f for f in defs if f["name"] == "support"][0]
            issue = s.fake.add_issue(3, author="example-u3", body=forms.render_body(form, {
                "product": "demo-alpha", "item": "alpha.lit.two", "status": "yes", "source_type": "tested",
                "version_tested": "V3", "method": "Compiled a test program", "consent": [forms.CONSENT_OPTION]}))
            ctx = s.ctx(execute=False)
            automation.judge_pr(ctx, 1, merge=True)
            automation.judge_pr(ctx, 2)
            automation.sweep(ctx)
            try:
                automation.issue_to_pr(ctx, {"action": "opened", "issue": issue})
            except automation.DryRunStop:
                pass
            try:
                automation.publish(ctx)
            except automation.DryRunStop:
                pass
            automation.halt(ctx, "owner-kill-switch")
            automation.upsert_issue(ctx, "review-queue", "Review queue", "x")
            self.assertEqual(s.fake.mutating(), [])
            kinds = {(p["would"], p["path"].rsplit("/", 1)[-1]) for p in ctx.gh.planned}
            self.assertIn(("PUT", "merge"), kinds)
            self.assertIn(("POST", "blobs"), kinds)
            self.assertIn(("POST", "issues"), kinds)
        finally:
            s.close()

    def test_cli_without_execute_contacts_nothing(self):
        tree = helpers.materialize("valid")          # its repository is the placeholder OWNER/REPO
        try:
            code, out, _ = helpers.run_cli("publish", "--checkout", tree)
            self.assertEqual(code, 0)
            self.assertIn('"would": "connect"', out)
            code, out, _ = helpers.run_cli("judge-pr", "--number", "1", "--execute", "--checkout", tree)
            self.assertEqual((code, out.splitlines()), (1, ["config-placeholder\t\t"]))
        finally:
            helpers.cleanup(tree)

    def test_cli_dry_run_with_recorded_responses(self):
        tmp = helpers.new_tmp()
        try:
            rec = os.path.join(tmp, "responses.json")
            repo = helpers.load(os.path.join(helpers.REPO, "policy", "automerge.json"))["repository"]["full_name"]
            helpers.save(rec, {"GET /repos/%s/issues?labels=automerge-halted&page=1&per_page=100&state=open" % repo:
                               [200, []]})
            code, out, _ = helpers.run_cli("halt", "--recorded", rec, "--checkout", helpers.REPO)
            self.assertEqual(code, 0, out)
            self.assertIn('"would": "POST"', out)
            self.assertIn('"path": "/repos/%s/issues"' % repo, out)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_network_modules_only_in_the_http_module(self):
        network = {"urllib.request", "urllib.error", "http.client", "http", "socket", "ssl", "requests", "urllib3",
                   "httpx", "ftplib", "smtplib", "asyncio", "xmlrpc.client"}
        found = {}
        for top in ("tools", "tests"):
            for base, dirs, files in os.walk(os.path.join(helpers.REPO, top)):
                dirs[:] = [d for d in dirs if d not in (".tmp", "__pycache__")]
                for name in files:
                    if not name.endswith(".py"):
                        continue
                    p = os.path.join(base, name)
                    with open(p, encoding="utf-8") as f:
                        tree = ast.parse(f.read())
                    for node in ast.walk(tree):
                        mods = ([a.name for a in node.names] if isinstance(node, ast.Import)
                                else [node.module] if isinstance(node, ast.ImportFrom) and node.module else [])
                        for m in mods:
                            if m in network or m.split(".")[0] in ("socket", "ssl", "requests", "httpx", "urllib3"):
                                found.setdefault(os.path.relpath(p, helpers.REPO).replace(os.sep, "/"), set()).add(m)
        self.assertEqual(sorted(found), ["tools/compat/gh_http.py"])
        self.assertIn("urllib.request", found["tools/compat/gh_http.py"])
        # the only importer of gh_http is automation.make_github, after the --execute checks
        importers = []
        for base, _d, files in os.walk(os.path.join(helpers.REPO, "tools")):
            for name in files:
                if name.endswith(".py") and name != "gh_http.py":
                    with open(os.path.join(base, name), encoding="utf-8") as f:
                        if re.search(r"(?m)^\s*(from\s+\S*gh_http\s+import|import\s+\S*gh_http)", f.read()):
                            importers.append(name)
        self.assertEqual(importers, ["automation.py"])

    def test_no_push_or_git_subprocess_in_tools(self):
        for base, _d, files in os.walk(os.path.join(helpers.REPO, "tools")):
            for name in files:
                if name.endswith(".py"):
                    with open(os.path.join(base, name), encoding="utf-8") as f:
                        text = f.read()
                    self.assertNotIn("subprocess", text, name)
                    self.assertNotRegex(text, r"git\s+push", name)

    def test_fixtures_use_example_logins_only(self):
        logins = set()
        for name in os.listdir(os.path.join(helpers.FIXTURES, "github")):
            if name.endswith(".json"):
                with open(os.path.join(helpers.FIXTURES, "github", name), encoding="utf-8") as f:
                    logins.update(re.findall(r'"login":\s*"([^"]+)"', f.read()))
        self.assertTrue(logins <= {"example-user", "example-other", "github-actions[bot]", "OWNER", "web-flow"},
                        logins)

    def test_support_files_are_valid_answers_of_registered_products(self):
        # support/ may hold answers; what must not get in are files that are no support file, files of a product
        # that is not registered, demo data and files the validator refuses (see support_problems)
        self.assertEqual(support_problems(helpers.REPO), [])


def support_problems(repo):
    """Problems of the files under support/ of a repository tree, as (path, what) pairs; empty when every file is a
    support file (the path pattern of the class support in policy/automerge.json, or the rows file
    support/<product>/_rows.json, which no pull request may change since D48) of a product that has a file in
    products/, the product is not a demo product (id demo-...: those are fixtures under tests/), and the validator
    reports nothing for the file."""
    from tools.compat.validate import load_tree
    with open(os.path.join(repo, "policy", "automerge.json"), encoding="utf-8") as f:
        support = next(p["pattern"] for p in json.load(f)["paths"] if p["class"] == "support")
    pattern = "(?:%s)|(?:^support/[a-z][a-z0-9]{0,19}(-[a-z0-9]{1,20}){0,4}/_rows\\.json$)" % support
    products = {n[:-5] for n in os.listdir(os.path.join(repo, "products")) if n.endswith(".json")}
    problems, files = [], []
    for base, _dirs, names in os.walk(os.path.join(repo, "support")):
        for name in names:
            files.append(os.path.relpath(os.path.join(base, name), repo).replace(os.sep, "/"))
    for rel in sorted(files):
        parts = rel.split("/")
        if not re.fullmatch(pattern, rel):
            problems.append((rel, "not a support file"))
        elif parts[1] not in products:
            problems.append((rel, "product not registered"))
        elif parts[1].startswith("demo-"):
            problems.append((rel, "demo product"))
    if files:
        _tree, findings = load_tree(repo)
        problems += sorted({(f.file, f.code) for f in findings if f.file.startswith(("support/", "products/"))})
    return problems


# ---------------------------------------------------------------------------
class DocumentsTest(unittest.TestCase):
    """The documents exist and cover the reason codes and topics."""

    def _read(self, rel):
        with open(os.path.join(helpers.REPO, *rel.split("/")), encoding="utf-8") as f:
            return f.read()

    def test_documents_exist(self):
        for rel in ("README.md", "README.ja.md", "CONTRIBUTING.md", "SECURITY.md", "docs/operations.md",
                    "docs/judging.md", "docs/dist-v1.md", ".github/CODEOWNERS"):
            self.assertTrue(os.path.isfile(os.path.join(helpers.REPO, *rel.split("/"))), rel)

    def test_every_reason_code_is_explained(self):
        text = self._read("CONTRIBUTING.md") + self._read("docs/operations.md")
        missing = [c for c in sorted(errors.REASONS) if "`%s`" % c not in text]
        self.assertEqual(missing, [])

    def reason_code_tables(self, rel):
        """The first cells of the reason-code tables of a document: every table whose header is "Code | Meaning"
        (or 「コード | 意味」), in the whole file, so a table in the Japanese part of CONTRIBUTING.md counts as well
        as one in the English part. The tables of labels and commands have other headers. Each cell is the text
        between the backticks."""
        out, in_table = [], False
        for line in self._read(rel).split("\n"):
            if re.fullmatch(r"\| *(Code|コード) *\| *(Meaning|意味) *\|", line.strip()):
                in_table = True
                continue
            if in_table and not line.startswith("|"):
                in_table = False
            m = re.match(r"\| *`([^`]+)` *\|", line) if in_table else None
            if m:
                out.append(m.group(1))
        return out

    def test_every_code_in_the_reason_code_tables_exists(self):
        """The other direction of test_every_reason_code_is_explained: a code of the reason-code tables of
        CONTRIBUTING.md and docs/operations.md is one of errors.REASONS (a code removed from the tools must not
        stay in a table). The drift-* codes of docs/operations.md are those of tools/site_keys.py (the check of
        the site's pages), not of errors.py, and are left out."""
        contributing = self.reason_code_tables("CONTRIBUTING.md")
        operations = [c for c in self.reason_code_tables("docs/operations.md") if not c.startswith("drift-")]
        self.assertGreater(len(contributing), 100)
        self.assertGreater(len(operations), 40)
        unknown = sorted({c for c in contributing + operations if c not in errors.REASONS})
        self.assertEqual(unknown, [])

    def test_contributing_refers_to_judging_and_covers_topics(self):
        text = self._read("CONTRIBUTING.md")
        for word in ("docs/judging.md", "_rows.json", "variants", "CC0", "host-pending", "## 日本語", "## English"):
            self.assertIn(word, text)


# ---------------------------------------------------------------------------
class PublishTest(unittest.TestCase):
    """Publishing with two fast-forward commits; dist never moves backwards (docs/dist-v1.md)."""

    def setUp(self):
        self.s = Scenario()

    def tearDown(self):
        self.s.close()

    def test_first_publish_makes_two_commits_and_checks_them(self):
        fake = self.s.fake
        self.assertEqual(automation.publish(self.s.ctx()), "published")
        c2 = fake.refs["dist"]
        c1 = fake.commits[c2]["parents"][0]
        self.assertEqual(fake.commits[c1]["parents"], [])
        files1 = fake.tree_files(c1)
        files2 = fake.tree_files(c2)
        self.assertNotIn("v1/manifest.json", files1)
        manifest = json.loads(files2["v1/manifest.json"])
        self.assertEqual(manifest["content_commit"], c1)
        self.assertEqual(manifest["source_commit"], fake.refs["main"])
        entries = {p: {"sha": automation.git_blob_sha(b), "size": len(b)} for p, b in files1.items()}
        self.assertEqual(automation.verify_content_commit(manifest, files2, entries), [])
        self.assertTrue(any(p.startswith("v1/sections/") for p in files2))
        self.assertEqual({p: b for p, b in files2.items() if p != "v1/manifest.json"}, files1)
        # updates are fast-forward only
        for c in fake.mutating():
            if c[0] == "PATCH" and "/git/refs/" in c[1]:
                self.assertIs(c[2]["force"], False)
        # second publish of the same main: nothing to do
        n = len(fake.mutating())
        self.assertEqual(automation.publish(self.s.ctx()), "publish-up-to-date")
        self.assertEqual(len(fake.mutating()), n)
        # a newer main publishes on top (old manifest kept in commit 1)
        files = fake.tree_files(fake.refs["main"])
        doc = json.loads(files[ALPHA])
        doc["statements"]["alpha.lit.one"]["notes"] = "new note"
        files[ALPHA] = jbytes(doc)
        fake.set_main(files)
        self.assertEqual(automation.publish(self.s.ctx()), "published")
        c4 = fake.refs["dist"]
        c3 = fake.commits[c4]["parents"][0]
        self.assertEqual(fake.commits[c3]["parents"], [c2])
        self.assertEqual(fake.tree_files(c3)["v1/manifest.json"], files2["v1/manifest.json"])

    def test_reviewed_commit_is_read_and_only_later_changes_are_unreviewed(self):
        """policy/review.json names a commit of the default branch: its statements are published as reviewed, a
        statement changed after it as unreviewed."""
        fake = self.s.fake
        first = fake.refs["main"]

        def counts():
            out = json.loads(fake.tree_files(fake.refs["dist"])["v1/overview.json"])
            return {p["id"]: p["unreviewed_statements"] for p in out["products"]}
        self.assertEqual(automation.publish(self.s.ctx()), "published")
        before = counts()
        self.assertGreater(before["demo-alpha"], 1)      # no reviewed commit yet: every statement is unreviewed
        files = fake.tree_files(first)
        files["policy/review.json"] = jbytes({"reviewed_through": first})
        fake.set_main(files)
        self.assertEqual(automation.publish(self.s.ctx()), "published")
        self.assertEqual(set(counts().values()), {0})
        doc = json.loads(files[ALPHA])
        doc["statements"]["alpha.lit.one"]["notes"] = "new note"
        files[ALPHA] = jbytes(doc)
        fake.set_main(files)
        self.assertEqual(automation.publish(self.s.ctx()), "published")
        after = counts()
        self.assertEqual(after.pop("demo-alpha"), 1)
        self.assertEqual(set(after.values()), {0})

    def test_s09_older_source_commit_is_a_no_op(self):
        fake = self.s.fake
        old_main = fake.refs["main"]
        files = fake.tree_files(old_main)
        doc = json.loads(files[ALPHA])
        doc["statements"]["alpha.lit.one"]["notes"] = "newer"
        files[ALPHA] = jbytes(doc)
        fake.set_main(files)
        self.assertEqual(automation.publish(self.s.ctx()), "published")
        dist = fake.refs["dist"]
        fake.refs["main"] = old_main              # a run that saw the older main
        n = len(fake.mutating())
        self.assertEqual(automation.publish(self.s.ctx()), "publish-not-newer")
        self.assertEqual(fake.refs["dist"], dist)
        self.assertEqual(len(fake.mutating()), n)

    def test_build_failure_keeps_dist_and_halts(self):
        fake = self.s.fake
        self.assertEqual(automation.publish(self.s.ctx()), "published")
        dist = fake.refs["dist"]
        files = fake.tree_files(fake.refs["main"])
        files[ALPHA] = b'{"broken": '
        fake.set_main(files)
        self.assertEqual(automation.publish(self.s.ctx()), "publish-build-failed")
        self.assertEqual(fake.refs["dist"], dist)
        halts = [i for i in fake.issues.values() if "automerge-halted" in [lb["name"] for lb in i["labels"]]]
        self.assertEqual(len(halts), 1)
        self.assertIn("publish-build-failed", halts[0]["body"])

    def test_content_commit_check_stops_before_the_manifest(self):
        """The content commit as read back lacks files (here: its tree listing drops entries; a tree GitHub
        built without them is refused earlier by the tree id check, tests/test_d15_publish_and_reapplied.py)."""
        fake = self.s.fake
        real_get, real_write = fake._get, fake._write
        made = []           # trees of the commits publishing made

        def write(method, path, body):
            if method == "POST" and path.endswith("/git/commits"):
                made.append(body["tree"])
            return real_write(method, path, body)

        def lossy_get(path, params):
            status, value = real_get(path, params)
            if made and path.endswith("/git/trees/" + made[0]):
                # the listing of commit 1 (read after it was made) misses the first top-level and the first
                # section file
                tree = value["tree"]
                drop = [e for e in tree if e["type"] == "blob" and not e["path"].startswith("v1/sections/")][:1] \
                    + [e for e in tree if e["path"].startswith("v1/sections/")][:1]
                value = dict(value, tree=[e for e in tree if e not in drop])
            return status, value
        fake._get, fake._write = lossy_get, write
        self.assertEqual(automation.publish(self.s.ctx()), "publish-content-mismatch")
        c1 = fake.refs["dist"]
        self.assertNotIn("v1/manifest.json", fake.tree_files(c1))     # the second commit was not made
        self.assertEqual(len([c for c in fake.mutating() if c[1].endswith("/git/commits")]), 1)

    def test_verify_content_commit_finds_each_defect(self):
        self.assertEqual(automation.publish(self.s.ctx()), "published")
        files = self.s.fake.tree_files(self.s.fake.refs["dist"])
        manifest = json.loads(files["v1/manifest.json"])
        entries = {p: {"sha": automation.git_blob_sha(b), "size": len(b)} for p, b in files.items()}
        section = sorted(p for p in files if p.startswith("v1/sections/"))[0]
        self.assertEqual(automation.verify_content_commit(manifest, files, {k: v for k, v in entries.items()
                                                                            if k != section}), [section])
        bad = dict(entries)
        bad[section] = dict(bad[section], size=1)
        self.assertEqual(automation.verify_content_commit(manifest, files, bad), [section])
        changed = dict(files)
        changed[section] = files[section] + b" "
        self.assertIn(section, automation.verify_content_commit(manifest, changed, entries))


# ---------------------------------------------------------------------------
class SmallAdditionsTest(unittest.TestCase):
    def test_reserved_page_id_fails_the_build(self):
        tree = helpers.materialize("valid")
        try:
            p = os.path.join(tree, "items", "beta.json")
            doc = helpers.load(p)
            for it in doc["items"]:
                it["page"] = "con"
            helpers.save(p, doc)
            code, res, _ = helpers.run_cli_json("build", "--tree", tree, "--reviewed-tree", tree,
                                                "--out", os.path.join(os.path.dirname(tree), "out"))
            self.assertEqual(code, 1)
            self.assertEqual([f["code"] for f in res["findings"]], ["build-section-name-unusable"])
        finally:
            helpers.cleanup(tree)

    def test_gitignore_lists_edit_leftovers(self):
        with open(os.path.join(helpers.REPO, ".gitignore"), encoding="utf-8") as f:
            lines = f.read().split("\n")
        self.assertIn(".compat-edit-*/", lines)
        self.assertIn("*.compat-new-*", lines)

    def test_help_of_an_automation_command_exits_0(self):
        """compat.py judge-pr --help prints the help once and exits 0 (no usage line, as validate --help)."""
        code, out, err = helpers.run_cli("judge-pr", "--help")
        self.assertEqual(code, 0, (out, err))
        self.assertEqual(out.count("usage:"), 1, out)
        self.assertNotIn("usage\t", out)

    def test_patterns_of_p2_modules_reject_a_trailing_newline(self):
        from tools.compat import collect, forms as fm, gh
        cases = [(gh.LOGIN_RE, "example-user"), (gh.SHA_RE, "a" * 40), (gh.BRANCH_RE, "compat/issue-1"),
                 (gh.LABEL_RE, "hold-retry"), (gh._HEADER_VALUE_RE, "60"), (J.SAFE_LOC_RE, "items/a.json/x"),
                 (collect.TRAILER_RE, "Compat-Product: demo-alpha"), (collect._PATH_RE, "items/a.json"),
                 (collect.TITLE_RE, "Compat data: submission #5 (demo-alpha)"),
                 (fm.PRODUCT_ID_RE, "demo-alpha"), (fm.ITEM_ID_RE, "a.b"), (fm.VARIANT_RE, "std"),
                 (fm.VERSION_RE, "V1"), (fm.DATE_RE, "2025-01"),
                 (fm.SECTION_RE, "a.b"), (fm.PAGE_RE, "index"), (fm.ROWREF_RE, "types.integer.sint/s"),
                 (fm.STATEMENT_FILE_RE, "support/demo-alpha/alpha.json"),
                 (automation._PID_RE, "demo-alpha"),
                 # the last-judged line of the bot comment
                 (automation.JUDGED_RE, "Judged (UTC): 2026-11-10T12:00:00Z."),
                 # the body digest line of intake's comments (D16)
                 (automation.BODY_LINE_RE, automation.body_line("x").rstrip("\n")),
                 # the Issue number of the intake workflow started by hand
                 (automation.MANUAL_ISSUE_RE, "78")]
        for pat, good in cases:
            self.assertIsNotNone(pat.fullmatch(good), pat.pattern)
            self.assertIsNone(pat.fullmatch(good + "\n"), pat.pattern)
        listed = [p for p, _ in cases]
        for mod in (collect, fm, gh, J, automation):
            for attr, value in vars(mod).items():
                if isinstance(value, re.Pattern):
                    self.assertIn(value, listed, (mod.__name__, attr))


class SiteKeysTest(unittest.TestCase):
    PAGE = ('<html><body data-compat-page="%s">\n<h2>Intro</h2>\n<p>x</p>\n'
            '<h3 data-compat="%s">A</h3>\n<p>text</p>\n</body></html>\n')

    def _site(self, keys):
        tmp = helpers.new_tmp()
        os.makedirs(os.path.join(tmp, "iec_61131-3"))
        for page, key in zip(("index", "oo", "stdpou"), keys):
            with open(os.path.join(tmp, "iec_61131-3", page + ".html"), "w", encoding="utf-8", newline="\n") as f:
                f.write(self.PAGE % (page, key))
        return tmp

    def test_compare_with_items(self):
        site = self._site(["alpha.lit", "beta.obj", "gamma.x"])
        tree = helpers.materialize("valid")
        try:
            out = io.StringIO()
            from tools import site_keys
            code = site_keys.compare_command(site, tree, out)
            rep = json.loads(out.getvalue())
            self.assertEqual(code, 1)
            self.assertEqual(rep["item_sections_not_on_page"], [["index", "alpha.func"]])
            self.assertEqual(rep["page_keys_without_items"], [["stdpou", "gamma.x"]])
            self.assertEqual(rep["pages"], {"index": 1, "oo": 1, "stdpou": 1})
        finally:
            shutil.rmtree(site, ignore_errors=True)
            helpers.cleanup(tree)

    def test_malformed_and_duplicate_keys_are_problems(self):
        site = self._site(["Alpha.Lit", "x.y", "x.y"])
        try:
            code, out, _ = helpers.run_cli("site-keys", site, "--tree", site)
            rep = json.loads(out)
            self.assertEqual(code, 1)
            self.assertEqual(len(rep["problems"]), 2)
        finally:
            shutil.rmtree(site, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
