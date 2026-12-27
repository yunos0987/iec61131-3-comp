"""Owner-review marks (docs/operations.md chapter 2).

The build compares the current tree with the reviewed tree (a directory
holding the tree at policy/review.json reviewed_through). It never reads git
history. A statement is unreviewed when it is new or differs from the
reviewed tree, where a statement is compared together with the content of
the sources it cites. A product is unreviewed when its definition differs.

The reviewed tree is read loosely: hardened JSON reading only, no schema
validation (it may predate the current schema). An unreadable file counts as
absent, which marks its statements unreviewed (the safe direction).
"""

import os

from .jsonio import JsonError, canonical, read_json

_LOOSE_LIMITS = {"max_file_bytes": 67108864, "max_depth": 64, "max_number_chars": 64}


def _read(path):
    try:
        return read_json(path, _LOOSE_LIMITS)
    except (JsonError, OSError):
        return None


def _resolved(statement, sources):
    entries = [statement] if isinstance(statement, dict) else statement
    out = []
    for e in entries:
        if not isinstance(e, dict):
            return None
        e2 = dict(e)
        src = e.get("src")
        if isinstance(src, list):
            e2["src"] = [dict(s, source=sources.get(s.get("ref")) if isinstance(sources, dict) else None)
                         if isinstance(s, dict) else s for s in src]
        out.append(e2)
    return canonical(out)


def load_loose(root, rename):
    """Return {"products": {pid: canonical}, "statements": {(pid, iid): canonical}} for a reviewed tree (the item
    statements of support/<product>/<area>.json; a file without statements, such as _rows.json, adds none)."""
    res = {"products": {}, "statements": {}}
    pdir = os.path.join(root, "products")
    if os.path.isdir(pdir):
        for name in sorted(os.listdir(pdir)):
            if name.endswith(".json"):
                doc = _read(os.path.join(pdir, name))
                if isinstance(doc, dict) and isinstance(doc.get("id"), str):
                    res["products"][doc["id"]] = canonical(doc)
    sdir = os.path.join(root, "support")
    if os.path.isdir(sdir):
        for pid in sorted(os.listdir(sdir)):
            d = os.path.join(sdir, pid)
            if not os.path.isdir(d):
                continue
            for name in sorted(os.listdir(d)):
                if not name.endswith(".json"):
                    continue
                doc = _read(os.path.join(d, name))
                if not isinstance(doc, dict):
                    continue
                sources = doc.get("sources") if isinstance(doc.get("sources"), dict) else {}
                stmts = doc.get("statements")
                if isinstance(stmts, dict):
                    for key, st in stmts.items():
                        c = _resolved(st, sources)
                        if c is not None:
                            res["statements"][(pid, rename.get(key, key))] = c
    return res


class Review:
    def __init__(self, tree, reviewed_root):
        old = load_loose(reviewed_root, tree.old_ids)
        self.products = {}
        for pid, doc in tree.products.items():
            self.products[pid] = old["products"].get(pid) != canonical(doc)
        self.statements = {}
        for pid, bucket in tree.statements.items():
            for iid, rec in bucket.items():
                cur = _resolved(rec["statement"], rec["sources"])
                self.statements[(pid, iid)] = old["statements"].get((pid, iid)) != cur
        self.removed = {}
        for (pid, iid) in old["statements"]:
            if (pid, iid) not in self.statements:
                self.removed[pid] = self.removed.get(pid, 0) + 1

    def is_statement_unreviewed(self, pid, iid):
        return self.statements.get((pid, iid), False)

    def count(self, pid):
        return sum(1 for (p, _), v in self.statements.items() if p == pid and v)
