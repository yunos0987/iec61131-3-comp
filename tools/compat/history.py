"""Rename history of section keys and item ids (spec/renames.json).

The edit commands rename-section, rename-item and split-item append one
record per renamed key or id:

    {"date": "YYYY-MM-DD", "command": "rename-item", "kind": "item",
     "from": "<old id>", "to": ["<new id>", ...]}

kind "section" records a section key (always one new key; a merge into an
existing key is a rename onto it), kind "item" an item id (two or more new
ids for split-item). The file is never rewritten, only extended, so a chain
a -> b, later b -> c resolves to c.

resolve() follows the chain to the ids that are not renamed further.
Validation reports a statement, an exception or an item section that uses an
old id or key with a finding that names the current one(s); the Issue intake
rewrites an old id or key of a form to the current one when there is exactly
one (see automation.issue_to_pr).
"""

import datetime
import os

from .errors import Finding, ptr_join
from .jsonio import JsonError, read_json

PATH = "spec/renames.json"
_READ = {"max_file_bytes": 1048576, "max_depth": 16, "max_number_chars": 15}


class History:
    """Old key or id -> list of new keys or ids, per kind, in file order."""

    def __init__(self, records=()):
        self.records = list(records)
        self.next = {"item": {}, "section": {}}
        for r in self.records:
            if isinstance(r, dict) and r.get("kind") in self.next:
                self.next[r["kind"]].setdefault(r["from"], list(r["to"]))

    def is_old(self, kind, key):
        return key in self.next[kind]

    def resolve(self, kind, key):
        """Current keys or ids reached from key (key itself when it was never renamed).

        Returns (list in first-seen order, cycle flag). A cycle stops the walk.
        """
        out = []
        seen = set()
        cycle = False
        stack = [key]
        while stack:
            k = stack.pop(0)
            if k in seen:
                cycle = True
                continue
            seen.add(k)
            nxt = self.next[kind].get(k)
            if nxt is None:
                if k not in out:
                    out.append(k)
            else:
                stack = list(nxt) + stack
        return out, cycle

    def one_to_one(self):
        """{old item id: current item id} for every old id that resolves to exactly one id."""
        out = {}
        for old in self.next["item"]:
            ids, cycle = self.resolve("item", old)
            if not cycle and len(ids) == 1:
                out[old] = ids[0]
        return out


def _not_null(doc, rel):
    """A file of the checkout that holds only null is not taken for an absent one (issue-to-pr reads the checkout
    before anything validates its data files): collect.PolicyError with schema-type naming the file."""
    if doc is None:
        from .collect import PolicyError
        raise PolicyError([Finding(rel, "", "schema-type")])


def load(tree_dir):
    """History of a tree directory (empty when spec/renames.json is absent or unreadable)."""
    p = os.path.join(tree_dir, *PATH.split("/"))
    if not os.path.isfile(p):
        return History()
    try:
        doc = read_json(p, _READ)
    except (OSError, JsonError):  # validation reports the file itself
        return History()
    _not_null(doc, PATH)
    recs = doc.get("renames") if isinstance(doc, dict) else None
    return History([r for r in recs if isinstance(r, dict)] if isinstance(recs, list) else [])


def check(doc, rel, out):
    """Rules on the file itself (phase D); returns the History.

    - an old id or key recorded twice: rename-history-conflict
    - a chain that comes back to an id or key it passed: rename-history-cycle
    An item that uses an old id or an old section key is reported at the item by validate
    (rename-history-conflict, ref-renamed-section).
    """
    hist = History()
    for i, r in enumerate(doc["renames"]):
        p = "/renames/%d" % i
        kind, old = r["kind"], r["from"]
        if old in hist.next[kind]:
            out.append(Finding(rel, ptr_join(p, "from"), "rename-history-conflict"))
            continue
        hist.records.append(r)
        hist.next[kind][old] = list(r["to"])
    for kind in ("item", "section"):
        for i, r in enumerate(doc["renames"]):
            if r["kind"] == kind and hist.next[kind].get(r["from"]) is not None:
                if hist.resolve(kind, r["from"])[1]:
                    out.append(Finding(rel, ptr_join("/renames/%d" % i, "to"), "rename-history-cycle"))
    return hist


def _current(tree_dir):
    """(item ids, section keys) of items/*.json, read loosely (the base checkout validates on its own)."""
    items, sections = set(), set()
    d = os.path.join(tree_dir, "items")
    for name in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        if not name.endswith(".json"):
            continue
        try:
            doc = read_json(os.path.join(d, name), {"max_file_bytes": 67108864, "max_depth": 64,
                                                    "max_number_chars": 64})
        except (OSError, JsonError):
            continue
        _not_null(doc, "items/" + name)
        for it in doc.get("items", []) if isinstance(doc, dict) else []:
            if isinstance(it, dict) and isinstance(it.get("id"), str):
                items.add(it["id"])
                if isinstance(it.get("section"), str):
                    sections.add(it["section"])
    return items, sections


def resolve_form_values(tree_dir, form_name, values):
    """Old ids and keys in the answers of an Issue form (before the pull request is built).

    support form, field item: an old item id with exactly one current id is replaced by it; with two or more
    (a split) the form is held. item form, field section: an old section key with one current key is replaced
    (and the item id's prefix with it when the id starts with the old key and a dot).
    Returns (values, rewritten [(field, old, new)], held [(field, [current ids])]).
    """
    hist = load(tree_dir)
    values = dict(values)
    rewritten, held = [], []
    if not (hist.next["item"] or hist.next["section"]):
        return values, rewritten, held
    items, sections = _current(tree_dir)
    iid = values.get("item")
    if form_name == "support" and isinstance(iid, str) and iid not in items and hist.is_old("item", iid):
        ids, cycle = hist.resolve("item", iid)
        cur = [i for i in ids if i in items]
        if not cycle and len(cur) == 1:
            values["item"] = cur[0]
            rewritten.append(("item", iid, cur[0]))
        elif not cycle and len(cur) > 1:
            held.append(("item", cur))
    sec = values.get("section")
    if form_name == "item" and isinstance(sec, str) and sec not in sections and hist.is_old("section", sec):
        keys, cycle = hist.resolve("section", sec)
        cur = [k for k in keys if k in sections]
        if not cycle and len(cur) == 1:
            values["section"] = cur[0]
            rewritten.append(("section", sec, cur[0]))
            if isinstance(iid, str) and iid.startswith(sec + "."):
                values["item"] = cur[0] + iid[len(sec):]
                rewritten.append(("item", iid, values["item"]))
    return values, rewritten, held


def today():
    return datetime.date.today().isoformat()


def record(command, kind, old, news, date=None):
    return {"date": date or today(), "command": command, "kind": kind, "from": old, "to": list(news)}
