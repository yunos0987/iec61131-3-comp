"""The decision function of rules 1-12 of CONTRIBUTING.md (heaviest first, first match wins).

judge(inp) takes a JudgeInput built by collect.py (or by hand in tests) and
returns a Decision: merge, hold (kind halted, owner-review, temporary,
retry) or reject, with fixed reason codes and data locations. The hold kind
host-pending (rule 5) is not given; its label is known so that a pull request
that carries it is recognised.
Submitted values are never copied into a Decision.

The merge-result tree is validated and built with the schema, policy and
tools of the base checkout: collect.py materializes the data directories of
the merge result and copies policy/ and schema/ from the base checkout into
it, so a submission that edits schema/ or policy/ cannot weaken its own check.

precheck(inp) evaluates only what is known before any file is fetched
(cheapest first): cheap row-1 rejects, the halted state and the contributor
limits. It may stop early with a reject or a hold; it never merges. Once the
files are known, it also gives the hold of a draft pull request (draft_hold).
"""

import datetime
import os
import re
import shutil
from dataclasses import dataclass, field

from . import derive
from .errors import code
from .jsonio import canonical
from .review import _resolved
from .validate import load_tree

MERGE, HOLD, REJECT = "merge", "hold", "reject"
HALTED, OWNER, HOST, TEMP, RETRY = "halted", "owner-review", "host-pending", "temporary", "retry"
LABEL_OF = {(REJECT, None): "rejected", (HOLD, HALTED): "hold-halted", (HOLD, OWNER): "hold-owner-review",
            (HOLD, HOST): "hold-host-pending", (HOLD, TEMP): "hold-temporary", (HOLD, RETRY): "hold-retry",
            (MERGE, None): "merge-queued"}
STATUS_LABELS = frozenset(LABEL_OF.values())
# Large changes of an existing product (row 7): reason code -> switch in policy/automerge.json product_changes.
# With "auto" the change merges and is named in the review list and the commit; with "hold" it waits for the owner.
LARGE_SWITCH = {"statements-deleted": "statements_deleted", "file-deleted": "file_deleted",
                "version-removed": "version_removed", "product-url-changed": "url_changed",
                "product-variants-changed": "variants_changed"}
# Source types by strength (row 6, the review list). Every document that the maker of the product publishes is
# vendor_statement; manual is another name of the same kind, so it has the same strength.
# experience (known from using the product, nothing to check it by) is the weakest.
STRENGTH = {"vendor_statement": 3, "manual": 3, "tested": 2, "experience": 1}
ALLOWED_STATUS = frozenset(["added", "modified", "removed"])
# Applied with fullmatch. At most 200 characters of [A-Za-z0-9._/~-]; any other character (also ":") leaves the
# text unsafe.
SAFE_LOC_RE = re.compile(r"[A-Za-z0-9._/~-]{0,200}")

C = {name: code(name) for name in [
    "base-not-main", "author-denylisted", "too-many-files", "files-list-incomplete", "file-status",
    "path-not-allowed", "path-case-collision", "file-mode", "file-too-large", "multiple-products",
    "merge-conflict", "too-many-statements", "halted-switch", "halted-issue", "halted-label",
    "path-owner-review", "host-pending", "unfavourable-weaker-source", "statements-deleted", "file-deleted",
    "version-removed", "product-url-changed", "product-variants-changed", "product-name-changed",
    "product-aliases-changed", "product-versions-added", "new-product-hold", "build-failed",
    "author-too-new", "author-open-limit", "author-daily-limit", "unfavourable-daily-limit",
    "new-product-daily-limit", "submission-exceeds-daily-limit", "api-error", "validator-exception", "base-invalid", "author-unknown",
    "change-unclassified", "pull-draft"]}


@dataclass
class FileChange:
    filename: str
    status: str
    previous_filename: object = None
    mode: object = None          # from the head tree of the pull request; None for removed files
    type: object = None
    size: object = None


@dataclass
class JudgeInput:
    now: datetime.datetime
    policy: dict                 # policy files of the base checkout (validate.load_policy)
    number: int
    base_ref: str
    author: object               # login, or None when it cannot be resolved
    author_created_at: object = None
    # the GitHub account type of the author ("User", "Bot", "Organization"; None when not read): the account age,
    # the open and the daily merge limits, the per-product limit of unfavourable changes and the switches of rows 6
    # and 7 on unfavourable changes and deleted statements do not apply to the types in
    # limits.unlimited_account_types (author_limited)
    author_type: object = None
    labels: list = field(default_factory=list)
    changed_files: int = 0
    mergeable: object = True
    open_other: int = 0          # other open submissions of the contributor
    merged_today: int = 0        # merges of the contributor's form submissions in this UTC day
    # a pull request that a person opened (files sent as a pull request, such as whole support files), not one
    # that the automation built from a form Issue: the per-person daily merge limit does not apply to it
    # (CONTRIBUTING.md rule 9). collect.collect_pull sets it; an input built by hand keeps the limit.
    person_pull: bool = False
    unfavourable_today: dict = field(default_factory=dict)   # product id -> count in this UTC day
    new_products_today: int = 0
    halted_issue: bool = False
    draft: bool = False          # the pull request is a draft (GitHub's "draft"; the Issue route never makes one)
    files: object = None         # [FileChange], None before the files are collected
    merge_paths: object = None   # every path of the merge-result tree (collect.overlay: default branch tip + changes)
    base_dir: object = None      # materialized default-branch tree (policy and schema of the checkout)
    merge_dir: object = None     # materialized merge result (policy and schema of the checkout)
    scratch: object = None       # directory for the build of row 8
    error: object = None         # a row-10 reason found while collecting


@dataclass
class Decision:
    outcome: str
    kind: object
    row: int
    reasons: list                # [(code, location)]; location matches SAFE_LOC_RE (else "?")
    product: object = None
    new_product: bool = False
    unfavourable: int = 0
    statements: int = 0
    retry_after: object = None   # ISO date (UTC) for temporary holds when known
    owner_issue: bool = False    # open the owner Issue of the per-product unfavourable limit
    large: list = field(default_factory=list)   # reason codes of the large changes (LARGE_SWITCH keys)
    weaker: int = 0              # unfavourable changes backed by a weaker source (row 6)
    # (code, location, [ids]) for reasons about a renamed or split id (spec/renames.json: the current ids); ids
    # match SAFE_LOC_RE (else "?")
    hints: list = field(default_factory=list)

    @property
    def label(self):
        return LABEL_OF[(self.outcome, self.kind if self.outcome == HOLD else None)]

    def codes(self):
        return [c for c, _ in self.reasons]


def safe_location(text):
    """A data location for comments: kept only when it matches SAFE_LOC_RE."""
    return text if isinstance(text, str) and SAFE_LOC_RE.fullmatch(text) else "?"


def safe_hint(code, text):
    """An id of a hint for comments: safe_location, except that the hint of a display finding is kept when it is
    a code point U+XXXX (display.CODEPOINT_RE) or, for display-url-like, one of the fixed markers
    (display.URL_MARKER_HINTS); never other text of the submission."""
    from .display import CHAR_CODES, CODEPOINT_RE, URL_MARKER_HINTS
    if isinstance(text, str):
        if code in CHAR_CODES and CODEPOINT_RE.fullmatch(text):
            return text
        if code == "display-url-like" and text in URL_MARKER_HINTS:
            return text
    return safe_location(text)


def _d(outcome, kind, row, reasons, **kw):
    if "hints" in kw:
        kw["hints"] = [(c, safe_location(loc), [safe_hint(c, i) for i in ids]) for c, loc, ids in kw["hints"]]
    return Decision(outcome, kind, row, [(c, safe_location(loc)) for c, loc in reasons], **kw)


def automerge(inp):
    return inp.policy["automerge"]


def classify(path, policy_automerge):
    """Path class of policy/automerge.json paths (first match), or None."""
    if not isinstance(path, str):
        return None
    for p in policy_automerge["paths"]:
        if re.fullmatch(p["pattern"], path):
            return p["class"]
    return None


def product_of(path):
    m = re.fullmatch(r"(?:support/([a-z0-9-]+)/[a-z0-9_]+\.json|products/([a-z0-9-]+)\.json)", path or "")
    return (m.group(1) or m.group(2)) if m else None


def _day_after(now, days=1):
    d = now.astimezone(datetime.timezone.utc).date() + datetime.timedelta(days=days)
    return d.isoformat()


# ---------------------------------------------------------------------------
# Rows that need no file content

def _row1_cheap(inp):
    am = automerge(inp)
    out = []
    if inp.base_ref != am["repository"]["default_branch"]:
        out.append((C["base-not-main"], ""))
    if inp.author is not None:
        deny = {x.lower() for x in inp.policy["denylist"]["logins"]}
        if inp.author.lower() in deny:
            out.append((C["author-denylisted"], ""))
    if inp.changed_files > am["limits"]["max_changed_files"]:
        out.append((C["too-many-files"], ""))
    return out


def _row1_files(inp):
    am = automerge(inp)
    out = []
    if inp.files is None:
        return out
    if len(inp.files) != inp.changed_files:
        out.append((C["files-list-incomplete"], ""))
    max_bytes = inp.policy["limits"]["json"]["max_file_bytes"]
    folded = {}
    for p in inp.merge_paths or ():
        folded.setdefault(p.casefold(), set()).add(p)
    products = set()
    for f in inp.files:
        loc = f.filename
        if f.status not in ALLOWED_STATUS or f.previous_filename is not None:
            out.append((C["file-status"], loc))
        for path in (f.filename, f.previous_filename):
            if path is None:
                continue
            if classify(path, am) is None:
                out.append((C["path-not-allowed"], path))
            pid = product_of(path)
            if pid:
                products.add(pid)
        if f.status != "removed":
            if f.type != "blob" or f.mode != "100644":
                out.append((C["file-mode"], loc))
            elif not isinstance(f.size, int) or f.size > max_bytes:
                out.append((C["file-too-large"], loc))
        if isinstance(f.filename, str) and len(folded.get(f.filename.casefold(), ())) > 1:
            out.append((C["path-case-collision"], loc))
    if len(products) > 1:
        out.append((C["multiple-products"], ""))
    return out


def draft_hold(inp):
    """The hold of a draft pull request (hold temporary, pull-draft), or None.

    Only after rule 1 has seen the files: inp.files must be collected and rule 1 must find nothing, so a draft
    never hides a rule-1 rejection (the cheap ones, such as the denylist, are decided before the files are read).
    Only when every changed file is in a path class that merges automatically: a draft that touches a protected
    path goes on to the full judgment and is held for the owner (rule 4) as before. Asked before rule 2, so a
    held draft costs no tree materialization, validation or build; GitHub refuses to merge a draft (405), so
    judging it further would only produce a refused merge every hour. The hourly sweep re-judges it like any
    hold-temporary; once it is no longer a draft it is judged normally."""
    if not inp.draft or inp.files is None or not inp.files:
        return None
    if _row1_cheap(inp) or _row1_files(inp):
        return None
    am = automerge(inp)
    if any(am["classes"].get(classify(f.filename, am)) != "auto" for f in inp.files):
        return None
    return _d(HOLD, TEMP, 1, [(C["pull-draft"], "")])


def _halted(inp):
    # The switch comes first: while automatic merging is switched off, every hold of this row (also a new
    # judgment of a submission that already carries hold-halted) names that one cause.
    if not automerge(inp)["enabled"]:
        return [(C["halted-switch"], "")]
    if "hold-halted" in inp.labels:
        return [(C["halted-label"], "")]
    if inp.halted_issue:
        return [(C["halted-issue"], "")]
    return []


def author_limited(policy_automerge, author_type):
    """True when the rules that hold a submission because of its account or because its changes are unfavourable
    apply to an account of this GitHub type: every type except those in limits.unlimited_account_types (absent:
    none). A type that was not read (None) is limited. They are the account age (min_account_age_days), the open
    and the daily merge limits (max_open_per_author, max_merges_per_author_per_day), the per-product limit of
    unfavourable changes (max_unfavourable_per_product_per_day), the switch unfavourable_weaker_source (row 6) and
    the switch product_changes.statements_deleted (row 7). An unlimited account (a person's, type User) is trusted:
    its unfavourable changes are still counted, named in the review list and in the commit, never held for."""
    return author_type not in policy_automerge["limits"].get("unlimited_account_types", [])


def _alone_exceeds(inp, unfavourable=0, new_product=False):
    """True when this submission by itself exceeds a daily limit, so waiting can never let it merge."""
    lim = automerge(inp)["limits"]
    limited = author_limited(automerge(inp), inp.author_type)
    return ((limited and unfavourable > lim["max_unfavourable_per_product_per_day"])
            or (not inp.person_pull and limited and lim["max_merges_per_author_per_day"] < 1)
            or (new_product and lim["max_new_products_per_day"] < 1))


def _limits(inp, product=None, unfavourable=0, new_product=False):
    """Row 9. Returns (reasons, retry_after, owner_issue)."""
    lim = automerge(inp)["limits"]
    out = []
    after = None
    owner_issue = False
    # the account age, the open and the daily merge limits and the per-product limit of unfavourable changes apply
    # only to the account types that are not unlimited (a person's account, type User, is unlimited in
    # policy/automerge.json); the limit of new products per day applies to every account
    limited = author_limited(automerge(inp), inp.author_type)
    if limited and inp.author_created_at is not None:
        ready = inp.author_created_at + datetime.timedelta(days=lim["min_account_age_days"])
        if inp.now < ready:
            out.append((C["author-too-new"], ""))
            after = ready.astimezone(datetime.timezone.utc).date().isoformat()
    if limited and inp.open_other >= lim["max_open_per_author"]:
        out.append((C["author-open-limit"], ""))
    # the daily merge limit is for form submissions only: files sent as a pull request are outside it
    if limited and not inp.person_pull and inp.merged_today >= lim["max_merges_per_author_per_day"]:
        out.append((C["author-daily-limit"], ""))
        after = after or _day_after(inp.now)
    if limited and product is not None and unfavourable:
        if inp.unfavourable_today.get(product, 0) + unfavourable > lim["max_unfavourable_per_product_per_day"]:
            out.append((C["unfavourable-daily-limit"], ""))
            after = after or _day_after(inp.now)
            owner_issue = True
    if new_product and inp.new_products_today >= lim["max_new_products_per_day"]:
        out.append((C["new-product-daily-limit"], ""))
        after = after or _day_after(inp.now)
    return out, after, owner_issue


def precheck(inp):
    """Rows decidable before any file is fetched. Returns a Decision or None."""
    if inp.error:
        return _d(HOLD, RETRY, 10, [(inp.error, "")])
    if inp.author is None:
        return _d(HOLD, OWNER, 0, [(C["author-unknown"], "")])
    r = _row1_cheap(inp)
    if r:
        return _d(REJECT, None, 1, r)
    h = _halted(inp)
    if h:
        return _d(HOLD, HALTED, 3, h)
    if _alone_exceeds(inp):
        return _d(HOLD, OWNER, 9, [(C["submission-exceeds-daily-limit"], "")])
    reasons, after, _ = _limits(inp)
    if reasons:
        return _d(HOLD, TEMP, 9, reasons, retry_after=after)
    # a draft, once the files are known (collect stops there for a held draft)
    return draft_hold(inp)


# ---------------------------------------------------------------------------
# Tree comparison

def _entries(statement):
    if statement is None:
        return []
    return [statement] if isinstance(statement, dict) else list(statement)


def _strength_of(entry, sources):
    if entry is None:
        return 0
    return max([STRENGTH.get(sources.get(s["ref"], {}).get("type"), 0) for s in entry.get("src", [])] or [0])


def _dropped(old, new):
    if old in (derive.YES, derive.PARTIAL) and new == derive.UNKNOWN:
        return True
    return old in derive.KNOWN and new in derive.KNOWN and derive.RANK[new] < derive.RANK[old]


def _used_sources(rec):
    out = {}
    for e in _entries(rec["statement"]):
        for s in e.get("src", []):
            if s["ref"] in rec["sources"]:
                out[s["ref"]] = rec["sources"][s["ref"]]
    return out


@dataclass
class Diff:
    product: object
    new_product: bool = False
    changed: int = 0             # added, modified or deleted statements
    deleted: int = 0
    unfavourable: int = 0
    weaker: int = 0
    product_changes: set = field(default_factory=set)   # reason codes of row 7, plus "auto:*" markers


def statement_change(b, m, variants, bversions, mversions, disabled=()):
    """(unfavourable, weaker) of one statement changed from record b to record m (m None: deleted).

    Used by the judgment (row 6 and the unfavourable counts) and by the review list
    (automation.review_queue_text), so that both flag the same statements. Unfavourable: the effective state drops for some variant, or a source
    the statement used is removed or replaced. Weaker: for a variant whose state drops, the entry that now
    applies to that variant cites a weaker strongest source type than the entry before (no entry = 0); or,
    after a source replacement, the strongest source type used by the statement is lower.
    b, m: {"statement", "sources"} records; variants: variant ids of the product before the change.
    """
    unfav = weaker = False
    for v in variants:
        old = derive.statement_state(b["statement"], v, b["sources"], bversions, disabled)
        new = (derive.statement_state(m["statement"], v, m["sources"], mversions, disabled)
               if m else derive.StatementState(derive.UNKNOWN, "no_statement"))
        if _dropped(old.state, new.state):
            unfav = True
            bs = _strength_of(derive.select_entry(b["statement"], v), b["sources"])
            ms = _strength_of(derive.select_entry(m["statement"], v), m["sources"]) if m else 0
            if ms < bs:
                weaker = True
    if m is not None:
        bused = _used_sources(b)
        mused = {canonical(s) for s in _used_sources(m).values()}
        if any(canonical(s) not in mused for s in bused.values()):
            unfav = True
            if (max([STRENGTH.get(s.get("type"), 0) for s in _used_sources(m).values()] or [0])
                    < max([STRENGTH.get(s.get("type"), 0) for s in bused.values()] or [0])):
                weaker = True
    return unfav, weaker


def _statement_diff(base, merge, pid, out, disabled):
    bprod = base.products[pid]
    mprod = merge.products.get(pid)
    bversions = [v["id"] for v in bprod["versions"]]
    mversions = [v["id"] for v in mprod["versions"]] if mprod else []
    variants = [v["id"] for v in bprod["variants"]]
    bst = base.statements.get(pid, {})
    mst = merge.statements.get(pid, {})
    for key in sorted(set(bst) | set(mst)):
        b, m = bst.get(key), mst.get(key)
        bc = _resolved(b["statement"], b["sources"]) if b else None
        mc = _resolved(m["statement"], m["sources"]) if m else None
        if bc == mc:
            continue
        out.changed += 1
        if b is None:
            continue
        if m is None:
            out.deleted += 1
        unfav, weaker = statement_change(b, m, variants, bversions, mversions, disabled)
        out.unfavourable += unfav
        out.weaker += weaker


def _product_diff(bdoc, mdoc, out):
    if mdoc is None:
        out.product_changes.add(C["file-deleted"])
        return
    if bdoc.get("url") != mdoc.get("url"):
        out.product_changes.add(C["product-url-changed"])
    if (canonical(bdoc["variants"]) != canonical(mdoc["variants"])
            or bdoc["default_variant"] != mdoc["default_variant"]):
        out.product_changes.add(C["product-variants-changed"])
    bv = [(v["id"], v["date"]) for v in bdoc["versions"]]
    mv = [(v["id"], v["date"]) for v in mdoc["versions"]]
    mids = [i for i, _ in mv]
    if any(i not in mids for i, _ in bv):
        out.product_changes.add(C["version-removed"])
    elif [x for x in mv if x[0] in {i for i, _ in bv}] != bv:
        out.product_changes.add(C["change-unclassified"])
    elif len(mv) > len(bv):
        out.product_changes.add("auto:versions_added")
    if any(bdoc.get(k) != mdoc.get(k) for k in ("vendor", "name", "short_name", "st_name")):
        out.product_changes.add("auto:display_names")
    if canonical(bdoc.get("aliases", [])) != canonical(mdoc.get("aliases", [])):
        out.product_changes.add("auto:aliases")
    if bdoc.get("based_on") != mdoc.get("based_on"):
        out.product_changes.add(C["change-unclassified"])


def compare_trees(base, merge, pid, removed_files):
    """Diff of one product between two loaded trees (validate.Tree)."""
    out = Diff(product=pid)
    if pid is None:
        return out
    disabled = derive.disabled_source_types(merge.compliance)
    if pid not in base.products:
        out.new_product = True
        out.changed += len(merge.statements.get(pid, {}))
        return out
    _product_diff(base.products[pid], merge.products.get(pid), out)
    _statement_diff(base, merge, pid, out, disabled)
    if any(product_of(p) == pid for p in removed_files):
        out.product_changes.add(C["file-deleted"])
    return out


# ---------------------------------------------------------------------------

def judge(inp):
    """Full judgment (rules 1-12). inp.files, merge_dir, base_dir and scratch must be set."""
    if inp.error:
        return _d(HOLD, RETRY, 10, [(inp.error, "")])
    if inp.author is None:
        return _d(HOLD, OWNER, 0, [(C["author-unknown"], "")])
    am = automerge(inp)
    # Row 1
    r1 = _row1_cheap(inp) + _row1_files(inp)
    if r1:
        return _d(REJECT, None, 1, r1)
    d = draft_hold(inp)
    if d is not None:
        return d
    # Row 2 (collect_pull holds mergeable false with base-conflict before this point; this check remains so that
    # an input built otherwise never merges while GitHub says it cannot be merged)
    if inp.mergeable is False:
        return _d(REJECT, None, 2, [(C["merge-conflict"], "")])
    try:
        # an address whose host is not listed is no finding any more (it is stored and shown as text), so rule 5
        # never holds a submission now (tools/compat/urls.py UNLISTED)
        merge_tree, findings = load_tree(inp.merge_dir)
        if findings:
            # a renamed or split id is named with its current id(s) (Finding.hint, from spec/renames.json)
            return _d(REJECT, None, 2, [(f.code, f.file + f.pointer) for f in findings],
                      hints=[(f.code, f.file + f.pointer, f.hint.split(",")) for f in findings if f.hint])
        base_tree, bfind = load_tree(inp.base_dir)
    except Exception:  # noqa: BLE001 - any validator failure is a retry (row 10), never a merge
        return _d(HOLD, RETRY, 10, [(C["validator-exception"], "")])
    if bfind or base_tree is None:
        return _d(HOLD, RETRY, 10, [(C["base-invalid"], "")])
    products = sorted({product_of(f.filename) for f in inp.files} - {None})
    pid = products[0] if products else None
    removed = [f.filename for f in inp.files if f.status == "removed"]
    diff = compare_trees(base_tree, merge_tree, pid, removed)
    if diff.changed > am["limits"]["max_statements_per_submission"]:
        return _d(REJECT, None, 2, [(C["too-many-statements"], "")], product=pid)
    large = sorted(c for c in diff.product_changes if c in LARGE_SWITCH)
    if diff.deleted > am["limits"]["max_deleted_statements"]:
        large = sorted(large + [C["statements-deleted"]])
    extra = dict(product=pid, new_product=diff.new_product, unfavourable=diff.unfavourable, statements=diff.changed,
                 large=large, weaker=diff.weaker)
    # Row 3
    h = _halted(inp)
    if h:
        return _d(HOLD, HALTED, 3, h, **extra)
    # Row 4
    classes = {f.filename: classify(f.filename, am) for f in inp.files}
    r4 = [(C["path-owner-review"], p) for p, c in sorted(classes.items()) if am["classes"][c] != "auto"]
    if r4:
        return _d(HOLD, OWNER, 4, r4, **extra)
    # Row 5 is not used any more (an address on a host that is not listed is accepted; see above)
    # Row 6 (switch unfavourable_weaker_source; with "auto" the change goes on and counts toward row 9's
    # per-product limit of unfavourable changes like any other unfavourable change). Neither the switch nor that
    # limit applies to an account of limits.unlimited_account_types (author_limited)
    limited = author_limited(am, inp.author_type)
    if limited and diff.weaker and am["unfavourable_weaker_source"] == "hold":
        return _d(HOLD, OWNER, 6, [(C["unfavourable-weaker-source"], "")], **extra)
    # Row 7 (large changes: one switch each; change-unclassified is never switched and falls to row 12). The switch
    # statements_deleted does not apply to an account of limits.unlimited_account_types; the deletion stays in
    # extra["large"], so the review list and the commit still name it
    pc = am["product_changes"]
    r7 = [c for c in large if pc[LARGE_SWITCH[c]] == "hold" and (limited or c != C["statements-deleted"])]
    for marker, setting, reason in (("auto:display_names", "display_names", "product-name-changed"),
                                    ("auto:aliases", "aliases", "product-aliases-changed"),
                                    ("auto:versions_added", "versions_added", "product-versions-added")):
        if marker in diff.product_changes and pc[setting] == "hold":
            r7.append(C[reason])
    if diff.new_product and pc["new_product"] == "hold":
        r7.append(C["new-product-hold"])
    if r7:
        return _d(HOLD, OWNER, 7, [(c, "products/%s.json" % pid if pid else "") for c in sorted(set(r7))], **extra)
    # Row 8
    try:
        from . import build as build_mod
        out = os.path.join(inp.scratch, "buildout")
        if os.path.lexists(out):
            shutil.rmtree(out)
        try:
            build_mod.build(inp.merge_dir, inp.base_dir, out)
        except build_mod.BuildError as e:
            return _d(HOLD, OWNER, 8, [(C["build-failed"], "")] + [(f.code, f.file) for f in e.findings], **extra)
        finally:
            shutil.rmtree(out, ignore_errors=True)
    except Exception:  # noqa: BLE001
        return _d(HOLD, RETRY, 10, [(C["validator-exception"], "")], **extra)
    # Row 9 (a submission that alone exceeds a daily limit can never merge by waiting: owner review; when the
    # per-product unfavourable limit is the cause, the owner Issue of that product is opened or updated too; that
    # limit is not applied to an account of limits.unlimited_account_types)
    if _alone_exceeds(inp, diff.unfavourable, diff.new_product):
        over = (limited and pid is not None
                and diff.unfavourable > am["limits"]["max_unfavourable_per_product_per_day"])
        return _d(HOLD, OWNER, 9, [(C["submission-exceeds-daily-limit"], "")], owner_issue=over, **extra)
    reasons, after, owner_issue = _limits(inp, pid, diff.unfavourable, diff.new_product)
    if reasons:
        return _d(HOLD, TEMP, 9, reasons, retry_after=after, owner_issue=owner_issue, **extra)
    # Row 11 (needs at least one changed file; an empty submission falls to row 12)
    if (classes and C["change-unclassified"] not in diff.product_changes
            and all(am["classes"][c] == "auto" for c in classes.values())):
        return _d(MERGE, None, 11, [], **extra)
    # Row 12
    return _d(HOLD, OWNER, 12, [(C["change-unclassified"], "")], **extra)
