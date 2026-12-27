"""Derivation of states: statements, rows and the rates (published as described in docs/dist-v1.md).

Known states rank yes > partial > no. "unknown" may carry a bound:
"at_most_partial" (an item of the row is known partial or no) or "at_least_partial"
(an aspect of the row is known partial).

The state of an item comes from its item statement alone (an item without one
is unknown). A row state is derived from the item states of the row
(row_result). The row statements of support/<product>/_rows.json take no part
in any state. Items marked restriction ("rejects it" questions) keep their own
states but are not counted in row states, summaries or totals (counted).

Low-level functions (statement_state, combine, aspect_row, row_result) take
plain values so that each rule has a direct unit test (tests/test_derive.py).
effective_states() applies them to a whole tree; build and the
effective-state command both call it.
"""

from dataclasses import dataclass

YES, PARTIAL, NO, UNKNOWN = "yes", "partial", "no", "unknown"
KNOWN = (YES, PARTIAL, NO)
RANK = {YES: 3, PARTIAL: 2, NO: 1}
AT_MOST_PARTIAL = "at_most_partial"
AT_LEAST_PARTIAL = "at_least_partial"
VERSION_LE = "≤"


@dataclass(frozen=True)
class StatementState:
    state: str                  # yes / partial / no / unknown
    reason: str                 # stated / removed / no_statement / excluded_sources / unreviewed_excluded
    conditions: bool = False    # the entry has conditions (shown as a note)
    value: object = None        # behavior items: the value of the entry


@dataclass(frozen=True)
class Derived:
    state: str
    bound: object = None        # None / at_most_partial / at_least_partial


@dataclass(frozen=True)
class RowResult:
    state: str
    bound: object
    basis: str = "items"        # always items: the row state is derived from the item states of the row


def select_entry(statement, variant):
    """The entry of a statement that covers the variant, or None."""
    if statement is None:
        return None
    entries = [statement] if isinstance(statement, dict) else statement
    for e in entries:
        vs = e.get("variants")
        if not vs or variant in vs:
            return e
    return None


def _version_pos(versions, ref):
    vid = ref[1:] if ref.startswith(VERSION_LE) else ref
    for i, v in enumerate(versions):
        if v == vid:
            return i
    return None


def statement_state(statement, variant, sources, versions, disabled_types=(), excluded=False):
    """Effective state of one statement for one variant at the latest version.

    versions: version ids, oldest first (the last one is the latest version L).
    sources: the source map of the file that holds the statement.
    disabled_types: source types switched off by policy (an entry citing only these is unknown).
    excluded: True when the statement is unreviewed and policy does not count it.
    """
    if excluded:
        return StatementState(UNKNOWN, "unreviewed_excluded")
    e = select_entry(statement, variant)
    if e is None:
        return StatementState(UNKNOWN, "no_statement")                              # no entry for V
    types = [sources[s["ref"]]["type"] for s in e["src"] if s["ref"] in sources]
    if types and all(t in disabled_types for t in types):
        return StatementState(UNKNOWN, "excluded_sources")                          # disabled sources only
    cond = bool(e.get("conditions"))                                                # a note; state unchanged
    if "version_removed" in e:
        pos = _version_pos(versions, e["version_removed"])
        if pos is not None and pos <= len(versions) - 1:
            return StatementState(NO, "removed", cond, e.get("value"))              # removed by L
    if "status" in e:
        return StatementState(e["status"], "stated", cond)                          # as stated
    return StatementState(UNKNOWN, "stated", cond, e.get("value"))                 # behavior entry


def combine(states):
    """State derived from the states of the items that refer to a row or aspect."""
    if not states:
        return Derived(UNKNOWN)                                                     # no item refers to it
    has_unknown = UNKNOWN in states
    known = [s for s in states if s != UNKNOWN]
    if not has_unknown:
        if all(s == YES for s in known):
            return Derived(YES)                                                     # all yes
        if all(s == NO for s in known):
            return Derived(NO)                                                      # all no
        return Derived(PARTIAL)                                                     # mixed known states
    if any(s in (PARTIAL, NO) for s in known):
        return Derived(UNKNOWN, AT_MOST_PARTIAL)                                    # unknown, at most partial
    return Derived(UNKNOWN)                                                         # unknown


def aspect_row(per_aspect):
    """State of a row with aspects from the derived state of each aspect."""
    results = list(per_aspect.values())
    if any(d.state == YES for d in results):
        return Derived(YES)
    known = [d.state for d in results if d.state in KNOWN]
    best = max(known, key=RANK.get) if known else None
    if any(d.state == UNKNOWN for d in results):
        return Derived(UNKNOWN, AT_LEAST_PARTIAL if best == PARTIAL else None)
    return Derived(best)


def conforms(conforming, value):
    """Whether the value of a behavior entry conforms to the standard: True when it is one of the item's
    conforming choices, False when it is another value, None when the item has no conforming list or there is
    no value. Behavior items refer to no rows, so this is shown with the value and counts nowhere."""
    if not conforming or value is None:
        return None
    return value in conforming


def row_result(derived):
    """Final row state from the state derived from the row's item states.

    derived: Derived from combine() (row without aspects) or aspect_row() (row with aspects), over the item
    states of effective_states (each from its item statement). The row status is published with basis items.
    """
    return RowResult(derived.state, derived.bound, "items")


# ---------------------------------------------------------------------------
# Whole tree

def disabled_source_types(compliance):
    """accept_tested false: only documents of the maker count (experience is weaker than tested)."""
    return () if compliance.get("accept_tested", True) else ("tested", "experience")


def counted(item):
    """True when a feature item counts in row states and summaries: an item marked restriction (its yes means
    "rejects") is kept in the data and published, but it is left out of the states of its rows, of the
    summary counts and of the totals (docs/dist-v1.md)."""
    return item.get("kind") == "feature" and not item.get("restriction")


def row_references(tree, counted_only=False):
    """row id -> aspect (or None) -> [feature item ids], in item order. counted_only: only the items that count
    in row states (counted)."""
    refs = {}
    for iid in tree.item_order:
        it = tree.items[iid]
        if it["kind"] != "feature" or (counted_only and not counted(it)):
            continue
        for ref in it["rows"]:
            refs.setdefault(ref["row"], {}).setdefault(ref.get("aspect"), []).append(iid)
    return refs


def effective_states(tree, unreviewed=None):
    """Effective state per product, variant, item and row.

    unreviewed: optional review.Review; when policy count_unreviewed is false
    the unreviewed statements are left out (treated as absent).

    Order, so that no state loops back: (1) the state of every item from its item statement; (2) the state of
    every row from the item states of (1) (row_result). Nothing reads a row state of (2) back, so a row state
    never feeds an item state. The row statements of the tree (tree.row_statements) are not read.
    Items marked restriction keep their own state in (1) but take no part in (2) (counted).

    Returns {pid: {variant: {"items": {iid: StatementState},
                             "rows": {row id: RowResult}}}}
    """
    compliance = tree.compliance
    disabled = disabled_source_types(compliance)
    skip_unreviewed = not compliance.get("count_unreviewed", True)
    refs = row_references(tree, counted_only=True)
    result = {}
    for pid in sorted(tree.products):
        product = tree.products[pid]
        versions = [v["id"] for v in product["versions"]]
        stmts = tree.statements.get(pid, {})
        per_variant = {}
        for variant in [v["id"] for v in product["variants"]]:
            items = {}
            for iid in tree.item_order:
                rec = stmts.get(iid)
                excluded = bool(skip_unreviewed and unreviewed is not None and rec is not None
                                and unreviewed.is_statement_unreviewed(pid, iid))
                items[iid] = statement_state(rec["statement"] if rec else None, variant,
                                             rec["sources"] if rec else {}, versions, disabled, excluded)
            rows = {}
            for rid in tree.row_order:                          # (2): last, so nothing loops back
                row = tree.rows[rid]
                by_aspect = refs.get(rid, {})
                if row.get("aspects"):
                    per = {a: combine([items[i].state for i in by_aspect.get(a, [])]) for a in row["aspects"]}
                    derived = aspect_row(per)
                else:
                    derived = combine([items[i].state for i in by_aspect.get(None, [])])
                rows[rid] = row_result(derived)
            per_variant[variant] = {"items": items, "rows": rows}
        result[pid] = per_variant
    return result


def count_rows(rows_results, row_ids, total):
    """Counts and rates over the given rows (docs/dist-v1.md, Counts)."""
    c = {"total": total, "yes": 0, "partial": 0, "no": 0, "unknown": 0,
         "unknown_at_most_partial": 0, "unknown_at_least_partial": 0,
         "conflicts": 0}                    # kept in v1; always 0 since an item answer decides its row
    for rid in row_ids:
        r = rows_results[rid]
        c[r.state] += 1
        if r.state == UNKNOWN and r.bound:
            c["unknown_" + r.bound] += 1
    c["known"] = c["yes"] + c["partial"] + c["no"]
    return c


def add_rates(c, threshold):
    if c["total"]:
        c["compliance"] = round(c["yes"] / c["total"], 4)
        c["known_ratio"] = round(c["known"] / c["total"], 4)
        c["data_insufficient"] = c["known"] / c["total"] < threshold
    else:
        c["compliance"] = None
        c["known_ratio"] = None
        c["data_insufficient"] = True
    return c


def to_json(states, items=None):
    """Plain JSON form of effective_states() for the effective-state command. items: the tree's items (adds
    conforms for behavior items with a conforming list)."""
    out = {}
    for pid, per_variant in states.items():
        out[pid] = {}
        for v, d in per_variant.items():
            items_out = {}
            for iid, s in d["items"].items():
                o = {"state": s.state, "reason": s.reason}
                if s.conditions:
                    o["conditions"] = True
                if s.value is not None:
                    o["value"] = s.value
                c = conforms(items[iid].get("conforming"), s.value) if items else None
                if c is not None:
                    o["conforms"] = c
                items_out[iid] = o
            rows = {}
            for rid, r in d["rows"].items():
                o = {"state": r.state, "basis": r.basis}
                if r.bound:
                    o["bound"] = r.bound
                rows[rid] = o
            out[pid][v] = {"items": items_out, "rows": rows}
    return out
