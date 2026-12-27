"""Whole-tree validation and the in-memory tree used by build and derive.

load_tree(root) runs four phases and stops after the first phase that
reports findings, so that one defect does not cause follow-up findings:

  A. schema files: hardened reading, then the schema checks of schema.py
  B. policy files: hardened reading and schema validation
  C. data files: layout, hardened reading, schema validation (including
     display strings and URLs)
  D. cross references and whole-tree rules

Schemas are read from <root>/schema when that directory exists, otherwise
from the schema directory of this tool's repository. Policy files must be
present in <root>/policy.
"""

import os
import re
from dataclasses import dataclass, field

from . import TOOL_ROOT
from . import history as history_mod
from .display import Charsets, check as check_display, explain as explain_display
from .errors import Finding, ptr_join
from .jsonio import BOOTSTRAP_LIMITS, JsonError, read_json
from .layout import product_order
from .schema import SchemaSet, ValidationContext
from .urls import check_stored

SCHEMA_FILES = [
    "common.schema.json", "rows.schema.json", "items.schema.json", "product.schema.json",
    "support.schema.json", "row-statements.schema.json", "mapping-exceptions.schema.json",
    "policy-compliance.schema.json", "policy-limits.schema.json", "policy-review.schema.json",
    "policy-automerge.schema.json", "policy-source-hosts.schema.json", "dist-v1.schema.json",
    "policy-denylist.schema.json", "pages.schema.json", "renames.schema.json",
    "headings-without-items.schema.json", "policy-display.schema.json",
]
# Optional files under spec/ besides rows.json: (file name, role).
OPTIONAL_SPEC = [("mapping-exceptions.json", "exceptions"), ("pages.json", "pages"), ("renames.json", "renames"),
                 ("headings-without-items.json", "headings")]
POLICY_FILES = ["limits", "compliance", "review", "automerge", "source-hosts", "denylist"]
# Optional policy files: read and validated like the files above when present, left out of the policy dict when
# absent. display: the order of the products arrays of the published files (layout.product_order).
OPTIONAL_POLICY_FILES = ["display"]

_AREA_FILE_RE = re.compile(r"^([a-z][a-z0-9_]{0,31})\.json$")
_PRODUCT_RE = re.compile(r"^[a-z][a-z0-9]{0,19}(-[a-z0-9]{1,20}){0,4}$")
_PRODUCT_FILE_RE = re.compile(r"^([a-z][a-z0-9]{0,19}(?:-[a-z0-9]{1,20}){0,4})\.json$")
_SAFE_PATH_RE = re.compile(r"^[A-Za-z0-9._/-]{1,200}$")
VERSION_LE = "≤"


@dataclass
class Tree:
    root: str
    schema: SchemaSet
    policy: dict
    rows: dict = field(default_factory=dict)            # row id -> row
    row_order: list = field(default_factory=list)
    areas: dict = field(default_factory=dict)           # area -> items document
    items: dict = field(default_factory=dict)           # item id -> item
    item_area: dict = field(default_factory=dict)
    item_order: list = field(default_factory=list)
    products: dict = field(default_factory=dict)        # product id -> product document
    statements: dict = field(default_factory=dict)      # pid -> item id -> record
    row_statements: dict = field(default_factory=dict)  # pid -> row id -> record
    rename: dict = field(default_factory=dict)          # old item id -> current item id (renamed_from)
    exceptions: dict = field(default_factory=dict)      # item id -> frozenset(row ids)
    pages: object = None                                # [page id] of spec/pages.json, None when absent
    page_files: dict = field(default_factory=dict)      # page id -> file in the homepage repository
    history: object = None                              # history.History of spec/renames.json
    headings: list = field(default_factory=list)        # records of spec/headings-without-items.json

    @property
    def old_ids(self):
        """old item id -> current item id, for reading older trees (review): renamed_from and the one-to-one
        renames of spec/renames.json whose final id exists."""
        out = dict(self.rename)
        if self.history is not None:
            for old, new in self.history.one_to_one().items():
                if new in self.items and old not in self.items:
                    out.setdefault(old, new)
        return out

    @property
    def limits(self):
        return self.policy["limits"]

    @property
    def compliance(self):
        return self.policy["compliance"]

    @property
    def display_order(self):
        """Product ids in the order of the products arrays of the published files (policy/display.json)."""
        return product_order(self.products, self.policy.get("display"))


class _Code(str):
    """A reason code of a display check with its hint (display.explain: the offending character as U+XXXX, or
    the url marker found), carried through SchemaSet.validate to the Finding of phase C."""
    hint = ""


def _finding(rel, ptr, c):
    return Finding(rel, ptr, str(c), getattr(c, "hint", "") or "")


class _Ctx(ValidationContext):
    def __init__(self, limits, source_hosts, lenient=False):
        self.lenient = lenient
        self.product = None
        if not lenient:
            self.types = limits["display_types"]
            self.charsets = Charsets(limits["charsets"])
            self.url_max = limits["url"]["max_length"]
            self.hosts = source_hosts.get("products", {}) if source_hosts else {}

    def display(self, value, type_name, max_length):
        if self.lenient:
            return None
        c = check_display(value, self.types[type_name], self.charsets, max_length)
        if c is None:
            return None
        out = _Code(c)
        out.hint = explain_display(value, c, self.types[type_name], self.charsets)
        return out

    def url(self, value):
        if self.lenient:
            return None
        # a host, path or query that is not listed is accepted: the list decides only what becomes a link
        hosts = self.hosts.get(self.product, []) if self.product else []
        return check_stored(value, hosts, self.url_max)


def _safe(rel):
    if _SAFE_PATH_RE.fullmatch(rel) and ".." not in rel:
        return rel
    head = rel.rsplit("/", 1)[0] if "/" in rel else ""
    return (head + "/?") if head and _SAFE_PATH_RE.fullmatch(head) else "?"


def inside_tests(root):
    tests = os.path.normcase(os.path.realpath(os.path.join(TOOL_ROOT, "tests")))
    here = os.path.normcase(os.path.realpath(root))
    return here.startswith(tests + os.sep)


def _read(path, rel, limits, out):
    """The parsed value, or None after appending a finding for rel. A file whose content is the JSON value null
    gets schema-type (the code of a wrong top-level type; a data or policy file holding [] or "abc" gets it from
    the schema check), so that a None from here means "a finding was added" and the callers' `if v is None`
    never drops such a file silently."""
    try:
        value = read_json(path, limits)
    except JsonError as e:
        out.append(Finding(rel, "", e.code))
    except OSError:
        out.append(Finding(rel, "", "tree-not-regular-file"))
    else:
        if value is not None:
            return value
        out.append(Finding(rel, "", "schema-type"))
    return None


def _entry_kind(path):
    if os.path.islink(path):
        return "link"
    if os.path.isdir(path):
        return "dir"
    if os.path.isfile(path):
        return "file"
    return "other"


def _scan(root, out):
    """Return [(rel path, absolute path, role, product)] of the data files."""
    files = []
    rows_path = os.path.join(root, "spec", "rows.json")
    if os.path.islink(rows_path):
        out.append(Finding("spec/rows.json", "", "tree-not-regular-file"))
    elif not os.path.isfile(rows_path):
        out.append(Finding("spec/rows.json", "", "tree-missing-file"))
    else:
        files.append(("spec/rows.json", rows_path, "rows", None))
    for name, role in OPTIONAL_SPEC:
        opt_path = os.path.join(root, "spec", name)
        if os.path.lexists(opt_path):
            if _entry_kind(opt_path) != "file":
                out.append(Finding("spec/" + name, "", "tree-not-regular-file"))
            else:
                files.append(("spec/" + name, opt_path, role, None))

    def flat_dir(sub, name_re, role):
        d = os.path.join(root, sub)
        if not os.path.lexists(d):
            return
        if _entry_kind(d) != "dir":
            out.append(Finding(sub, "", "tree-unexpected-file"))
            return
        for name in sorted(os.listdir(d)):
            p = os.path.join(d, name)
            rel = sub + "/" + name
            kind = _entry_kind(p)
            if kind == "link" or kind == "other":
                out.append(Finding(_safe(rel), "", "tree-not-regular-file"))
                continue
            m = name_re.fullmatch(name)
            if kind != "file" or not m:
                out.append(Finding(_safe(rel), "", "tree-unexpected-file"))
                continue
            pid = m.group(1) if role == "product" else None
            files.append((rel, p, role, pid))

    flat_dir("items", _AREA_FILE_RE, "items")
    flat_dir("products", _PRODUCT_FILE_RE, "product")
    sdir = os.path.join(root, "support")
    if os.path.lexists(sdir):
        if _entry_kind(sdir) != "dir":
            out.append(Finding("support", "", "tree-unexpected-file"))
        else:
            for pid in sorted(os.listdir(sdir)):
                pdir = os.path.join(sdir, pid)
                rel_dir = "support/" + pid
                kind = _entry_kind(pdir)
                if kind in ("link", "other"):
                    out.append(Finding(_safe(rel_dir), "", "tree-not-regular-file"))
                    continue
                if kind != "dir" or not _PRODUCT_RE.fullmatch(pid):
                    out.append(Finding(_safe(rel_dir), "", "tree-unexpected-file"))
                    continue
                for name in sorted(os.listdir(pdir)):
                    p = os.path.join(pdir, name)
                    rel = rel_dir + "/" + name
                    k = _entry_kind(p)
                    if k in ("link", "other"):
                        out.append(Finding(_safe(rel), "", "tree-not-regular-file"))
                        continue
                    if k != "file":
                        out.append(Finding(_safe(rel), "", "tree-unexpected-file"))
                        continue
                    if name == "_rows.json":
                        files.append((rel, p, "row_support", pid))
                    elif _AREA_FILE_RE.fullmatch(name):
                        files.append((rel, p, "support", pid))
                    else:
                        out.append(Finding(_safe(rel), "", "tree-unexpected-file"))
    return files


_ROLE_SCHEMA = {
    "rows": "rows.schema.json",
    "exceptions": "mapping-exceptions.schema.json",
    "pages": "pages.schema.json",
    "renames": "renames.schema.json",
    "headings": "headings-without-items.schema.json",
    "items": "items.schema.json",
    "product": "product.schema.json",
    "support": "support.schema.json",
    "row_support": "row-statements.schema.json",
}


def schema_dir_for(root):
    d = os.path.join(root, "schema")
    return d if os.path.isdir(d) else os.path.join(TOOL_ROOT, "schema")


def load_schemas(root, out):
    sdir = schema_dir_for(root)
    schemas = {}
    for name in SCHEMA_FILES:
        rel = "schema/" + name
        p = os.path.join(sdir, name)
        if not os.path.isfile(p):
            out.append(Finding(rel, "", "schema-missing"))
            continue
        v = _read(p, rel, BOOTSTRAP_LIMITS, out)
        if v is not None:
            schemas[name] = v
    return SchemaSet(schemas)


def load_policy(root, sset, out):
    """Phase B. Returns (policy dict, ctx) or (None, None)."""
    policy = {}
    for name in POLICY_FILES:
        rel = "policy/%s.json" % name
        p = os.path.join(root, "policy", name + ".json")
        if not os.path.isfile(p) or os.path.islink(p):
            out.append(Finding(rel, "", "policy-missing"))
            continue
        v = _read(p, rel, BOOTSTRAP_LIMITS, out)
        if v is not None:
            policy[name] = v
    for name in OPTIONAL_POLICY_FILES:
        rel = "policy/%s.json" % name
        p = os.path.join(root, "policy", name + ".json")
        if not os.path.lexists(p):
            continue
        if _entry_kind(p) != "file":
            out.append(Finding(rel, "", "tree-not-regular-file"))
            continue
        v = _read(p, rel, BOOTSTRAP_LIMITS, out)
        if v is not None:
            policy[name] = v
    if out:
        return None, None
    lenient = _Ctx(None, None, lenient=True)
    for (ptr, code) in sset.validate(policy["limits"], "policy-limits.schema.json", lenient):
        out.append(Finding("policy/limits.json", ptr, code))
    if out:
        return None, None
    limits = policy["limits"]
    for tname, tdef in sorted(limits["display_types"].items()):
        for cs in tdef["charsets"]:
            if cs not in limits["charsets"]:
                out.append(Finding("policy/limits.json", ptr_join("/display_types", tname), "limits-unknown-charset"))
    if out:
        return None, None
    for f in sset.check_schemas(limits["display_types"]):
        out.append(f)
    if out:
        return None, None
    ctx0 = _Ctx(limits, None)
    for name in POLICY_FILES + [n for n in OPTIONAL_POLICY_FILES if n in policy]:
        for (ptr, code) in sset.validate(policy[name], "policy-%s.schema.json" % name, ctx0):
            out.append(Finding("policy/%s.json" % name, ptr, code))
    if out:
        return None, None
    if "display" in policy:
        _check_display(policy["display"], out)
    if out:
        return None, None
    return policy, _Ctx(limits, policy["source-hosts"])


def _check_display(doc, out):
    """product-order-duplicate: an id named twice in first, in last or in both (policy/display.json, after its
    schema check)."""
    po = doc["product_order"]
    seen = set()
    for lst in ("first", "last"):
        for i, pid in enumerate(po[lst]):
            if pid in seen:
                out.append(Finding("policy/display.json", "/product_order/%s/%d" % (lst, i),
                                   "product-order-duplicate", pid))
            seen.add(pid)


def display_notes(tree):
    """Notes on policy/display.json that do not fail validation (reason codes product-order-unknown-id,
    product-order-unplaced and own-products-unknown-id; the hint names the id). They depend on the products of the
    tree, which a contributor's submission may add or delete, so they never block a submission; validate and build
    print them on standard error for the owner. [] when the tree has no policy/display.json."""
    display = tree.policy.get("display") if tree is not None else None
    if not display:
        return []
    po = display["product_order"]
    notes = []
    named = set()
    for lst in ("first", "last"):
        for i, pid in enumerate(po[lst]):
            named.add(pid)
            if pid not in tree.products:
                notes.append(Finding("policy/display.json", "/product_order/%s/%d" % (lst, i),
                                     "product-order-unknown-id", pid))
    for pid in sorted(tree.products):
        if pid not in named:
            notes.append(Finding("policy/display.json", "/product_order", "product-order-unplaced", pid))
    for i, pid in enumerate(display.get("own_products") or []):
        if pid not in tree.products:
            notes.append(Finding("policy/display.json", "/own_products/%d" % i, "own-products-unknown-id", pid))
    return notes


def choice_label_notes(tree):
    """Notes on the labels of the choices. item-choice-label-missing: one for each choice other than other that
    has no label in choice_labels or in choice_labels_en of its item (the pointer names the field and the choice).
    item-choice-label-one-language: one for each name that has a label in one of the two fields only (the pointer
    names the field that has it and the name); such a choice also gets item-choice-label-missing for the other
    field. The labels are optional, so that an item proposed without them is not blocked; the site shows such a
    choice by its name. validate prints them on standard error. [] when tree is None."""
    if tree is None:
        return []
    notes = []
    for stem in sorted(tree.areas):
        rel = "items/%s.json" % stem
        for i, it in enumerate(tree.areas[stem]["items"]):
            for field in ("choice_labels", "choice_labels_en"):
                given = it.get(field) or {}
                for c in it.get("choices") or []:
                    if c != "other" and c not in given:
                        notes.append(Finding(rel, ptr_join(ptr_join("/items/%d" % i, field), c),
                                             "item-choice-label-missing"))
            ja, en = it.get("choice_labels") or {}, it.get("choice_labels_en") or {}
            for field, given, other in (("choice_labels", ja, en), ("choice_labels_en", en, ja)):
                for c in given:
                    if c not in other:
                        notes.append(Finding(rel, ptr_join(ptr_join("/items/%d" % i, field), c),
                                             "item-choice-label-one-language"))
    return notes


def restriction_only_notes(tree):
    """row-restriction-only: one note for each row (row without aspects) or aspect of a row that feature items
    refer to, all of them marked restriction. Such items take no part in row states (derive.counted), so that
    row or aspect stays unknown for every product, and the row is not in unreferenced_rows of the overview
    either (an item refers to it). The pointer is the row in spec/rows.json, with the aspect after it
    (/rows/<n>/aspects/<aspect>). validate prints them on standard error. [] when tree is None."""
    if tree is None:
        return []
    from . import derive
    every = derive.row_references(tree)
    counted = derive.row_references(tree, counted_only=True)
    notes = []
    for i, rid in enumerate(tree.row_order):
        for aspect in sorted(every.get(rid, {}), key=lambda a: a or ""):
            if not counted.get(rid, {}).get(aspect):
                ptr = "/rows/%d" % i if aspect is None else ptr_join("/rows/%d/aspects" % i, aspect)
                notes.append(Finding("spec/rows.json", ptr, "row-restriction-only"))
    return notes


def is_placeholder(st):
    """True for an unanswered placeholder of compat.py template, which a support or row statement file may keep:
    a statement that is exactly {"status": null, "src": []} or {"value": null, "src": []} (nothing else; the
    validator, the build and the judgment skip it without a finding)."""
    return (isinstance(st, dict) and st.get("src") == [] and len(st) == 2
            and (("status" in st and st["status"] is None) or ("value" in st and st["value"] is None)))


def _sourceless(st):
    """True for a statement with an answer and no source: an entry whose src is [] and that has a status or
    value other than null, or notes (not a placeholder: statement-source-missing)."""
    for e in ([st] if isinstance(st, dict) else st if isinstance(st, list) else []):
        if isinstance(e, dict) and e.get("src") == [] and any(e.get(k) is not None for k in ("status", "value",
                                                                                              "notes")):
            return True
    return False


def without_placeholders(doc, rel="", out=None):
    """The statement file doc without its unanswered placeholders (is_placeholder). With out (a list), a statement
    with an answer and no source is left out too and reported there as statement-source-missing. A doc of
    another shape is returned as it is (the schema check reports it)."""
    if not isinstance(doc, dict):
        return doc
    key = "rows" if "statements" not in doc else "statements"
    container = doc.get(key)
    if not isinstance(container, dict):
        return doc
    kept = {}
    for k, st in container.items():
        if is_placeholder(st):
            continue
        if out is not None and _sourceless(st):
            out.append(Finding(rel, ptr_join("/" + key, k), "statement-source-missing"))
            continue
        kept[k] = st
    if len(kept) == len(container):
        return doc
    return dict(doc, **{key: kept})


def load_tree(root):
    """Return (tree or None, findings). The tree is None when phase A, B or C failed."""
    root = os.path.abspath(root)
    out = []
    sset = load_schemas(root, out)
    if out:
        return None, sorted(out)
    out.extend(sset.check_schemas(None))
    if out:
        return None, sorted(out)
    policy, ctx = load_policy(root, sset, out)
    if out:
        return None, sorted(out)
    files = _scan(root, out)
    jlimits = policy["limits"]["json"]
    docs = {}
    for rel, path, role, pid in files:
        v = _read(path, rel, jlimits, out)
        if v is None:
            continue
        if role in ("support", "row_support"):
            v = without_placeholders(v, rel, out)
        ctx.product = pid
        for (ptr, code) in sset.validate(v, _ROLE_SCHEMA[role], ctx):
            out.append(_finding(rel, ptr, code))
        docs[rel] = (role, pid, v)
    ctx.product = None
    if out:
        return None, sorted(out)
    tree = Tree(root=root, schema=sset, policy=policy)
    _semantic(tree, docs, out)
    return tree, sorted(set(out))


def validate_tree(root):
    return load_tree(root)[1]


# ---------------------------------------------------------------------------
# Phase D

class _UnionFind:
    def __init__(self):
        self.parent = {}

    def find(self, x):
        self.parent.setdefault(x, x)
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[ra] = rb


def _version_index(product, ref):
    vid = ref[1:] if ref.startswith(VERSION_LE) else ref
    for i, v in enumerate(product["versions"]):
        if v["id"] == vid:
            return i
    return None


def check_statement(st, kind, choices, product, sources, rel, ptr, out, restriction=False, limit_range=False):
    """Rules on one statement (an entry or an array of entries). restriction: the item is marked restriction
    (a no entry needs notes). limit_range: the item is marked limit_range (its limit is a range, written in
    notes: an entry with limit is refused)."""
    entries = [(st, ptr)] if isinstance(st, dict) else [(e, ptr_join(ptr, i)) for i, e in enumerate(st)]
    variant_ids = [v["id"] for v in product["variants"]]
    for e, p in entries:
        for k, v in enumerate(e.get("variants", [])):
            if v not in variant_ids:
                out.append(Finding(rel, ptr_join(ptr_join(p, "variants"), k), "ref-unknown-variant"))
        if kind == "feature":
            if "status" not in e:
                out.append(Finding(rel, p, "status-required"))
            if "value" in e:
                out.append(Finding(rel, ptr_join(p, "value"), "value-on-feature"))
        else:
            if "status" in e:
                out.append(Finding(rel, ptr_join(p, "status"), "status-on-behavior"))
            if "value" in e and choices and e["value"] not in choices:
                out.append(Finding(rel, ptr_join(p, "value"), "value-not-in-choices"))
            if "value" not in e and "notes" not in e:
                out.append(Finding(rel, p, "behavior-statement-empty"))
        if "limit" in e and e.get("value") != "fixed_limit":
            out.append(Finding(rel, ptr_join(p, "limit"), "limit-without-fixed-limit"))
        elif "limit" in e and limit_range:
            out.append(Finding(rel, ptr_join(p, "limit"), "limit-on-range-item"))
        if e.get("status") == "yes" and "alt_name" in e:
            out.append(Finding(rel, ptr_join(p, "alt_name"), "yes-with-alt-name"))
        if e.get("status") == "no" and "interface" in e:
            out.append(Finding(rel, ptr_join(p, "interface"), "no-with-interface"))
        if e.get("status") == "partial" and "notes" not in e:
            out.append(Finding(rel, p, "partial-without-notes"))
        if restriction and e.get("status") == "no" and "notes" not in e:
            out.append(Finding(rel, p, "status-no-without-notes"))
        idx = {}
        for fld in ("version_added", "version_removed"):
            if fld in e:
                i = _version_index(product, e[fld])
                if not product["versions"]:
                    # a product without versions: the contributor has to register a version first
                    out.append(Finding(rel, ptr_join(p, fld), "version-not-registered"))
                elif i is None:
                    out.append(Finding(rel, ptr_join(p, fld), "ref-unknown-version"))
                else:
                    idx[fld] = i
        if len(idx) == 2 and idx["version_removed"] <= idx["version_added"]:
            out.append(Finding(rel, ptr_join(p, "version_removed"), "version-range-invalid"))
        for k, s in enumerate(e["src"]):
            if s["ref"] not in sources:
                out.append(Finding(rel, ptr_join(ptr_join(ptr_join(p, "src"), k), "ref"), "ref-unknown-source"))
    if isinstance(st, list):
        seen = set()
        for e, p in entries:
            covered = e.get("variants") or variant_ids
            if any(v in seen for v in covered):
                out.append(Finding(rel, p, "variant-overlap"))
                break
            seen.update(covered)


def _check_sources(sources, product, rel, out):
    """version_tested is the version as the product's About box shows it: any text of the version id pattern
    (common.schema.json version_id), registered in products/<product>.json or not. It is shown as written and
    orders nothing (only version_added and version_removed must name registered versions). A maker's document
    without an address (a printed manual, a help file shipped with the tool) is given by its title: a
    vendor_statement needs url or title."""
    for key, s in sources.items():
        p = ptr_join("/sources", key)
        if s["type"] in ("vendor_statement", "manual") and "url" not in s and "title" not in s:
            out.append(Finding(rel, p, "source-url-required"))
        if s["type"] == "tested" and ("version_tested" not in s or "method" not in s):
            out.append(Finding(rel, p, "source-tested-incomplete"))


def _unknown_item(tree, rel, ptr, key):
    """Finding for a reference to an id that is not a current item: ref-renamed-item / ref-split-item naming
    the current id(s) when spec/renames.json leads from key to existing items, ref-unknown-item otherwise."""
    if tree.history is not None and tree.history.is_old("item", key):
        ids, cycle = tree.history.resolve("item", key)
        current = [i for i in ids if i in tree.items]
        if current and not cycle:
            if len(current) == 1:
                return Finding(rel, ptr, "ref-renamed-item", current[0])
            return Finding(rel, ptr, "ref-split-item", ",".join(current))
    return Finding(rel, ptr, "ref-unknown-item")


def _check_item_marks(it, rel, p, out):
    """restriction (feature items only) and conforming (behavior items with choices and basis standard; every
    entry one of the choices). docs/judging.md describes both. limit_range: only on an item with the choice
    fixed_limit."""
    if "restriction" in it and it["kind"] != "feature":
        out.append(Finding(rel, ptr_join(p, "restriction"), "item-restriction-on-behavior"))
    if "limit_range" in it and "fixed_limit" not in (it.get("choices") or []):
        out.append(Finding(rel, ptr_join(p, "limit_range"), "item-limit-range-without-fixed-limit"))
    if "conforming" not in it:
        return
    if it["kind"] != "behavior":
        out.append(Finding(rel, ptr_join(p, "conforming"), "item-conforming-on-feature"))
        return
    if it["basis"] != "standard":
        out.append(Finding(rel, ptr_join(p, "basis"), "item-conforming-basis"))
    choices = it.get("choices") or []
    for k, c in enumerate(it["conforming"]):
        if c not in choices:
            out.append(Finding(rel, ptr_join(ptr_join(p, "conforming"), k), "item-conforming-not-a-choice"))


def _check_choice_labels(it, rel, p, out):
    """Every key of choice_labels and choice_labels_en is one of the item's choices other than other (the build
    gives other its fixed label). A missing label is only a note (choice_label_notes)."""
    labelled = [c for c in (it.get("choices") or []) if c != "other"]
    for field in ("choice_labels", "choice_labels_en"):
        for c in it.get(field) or {}:
            if c not in labelled:
                out.append(Finding(rel, ptr_join(ptr_join(p, field), c), "item-choice-label-not-a-choice"))


def _section_keys(tree):
    """The section keys a row id must not equal: the section of every item and the key of every heading of
    spec/headings-without-items.json, each with every dotted prefix of it, also with the item's or heading's
    page id in front (<page>.<section>), and the page ids."""
    keys = set()
    pairs = [(it["page"], it["section"]) for it in tree.items.values()]
    pairs += [(h["page"], h["key"]) for h in tree.headings]
    for page, key in pairs:
        parts = key.split(".")
        for n in range(1, len(parts) + 1):
            pre = ".".join(parts[:n])
            keys.add(pre)
            keys.add(page + "." + pre)
        keys.add(page)
    keys.update(tree.page_files)
    return keys


def _check_row_ids_not_section_keys(tree, rdoc, rel, out):
    """row-id-section-key: a row id of spec/rows.json equals a section key (_section_keys). A row id may equal
    an item id."""
    keys = _section_keys(tree)
    for i, r in enumerate(rdoc["rows"]):
        if r["id"] in keys:
            out.append(Finding(rel, "/rows/%d/id" % i, "row-id-section-key"))


def _semantic(tree, docs, out):
    by_role = {}
    for rel in sorted(docs):
        role, pid, v = docs[rel]
        by_role.setdefault(role, []).append((rel, pid, v))

    # rows
    uf = _UnionFind()
    rel, _, rdoc = by_role["rows"][0]
    for i, r in enumerate(rdoc["rows"]):
        p = "/rows/%d" % i
        if r["id"] in tree.rows:
            out.append(Finding(rel, ptr_join(p, "id"), "id-duplicate"))
            continue
        tree.rows[r["id"]] = r
        tree.row_order.append(r["id"])
    for i, r in enumerate(rdoc["rows"]):
        mo = r.get("mirror_of")
        if not mo:
            continue
        p = "/rows/%d/mirror_of" % i
        target = tree.rows.get(mo["row"])
        if mo["row"] == r["id"]:
            out.append(Finding(rel, ptr_join(p, "row"), "mirror-self"))
            continue
        if target is None:
            out.append(Finding(rel, ptr_join(p, "row"), "ref-unknown-row"))
            continue
        ta = target.get("aspects")
        if "aspect" in mo:
            if not ta or mo["aspect"] not in ta:
                out.append(Finding(rel, ptr_join(p, "aspect"), "aspect-unknown"))
                continue
        elif ta:
            out.append(Finding(rel, p, "aspect-required"))
            continue
        uf.union((r["id"], None), (mo["row"], mo.get("aspect")))
    rows_rel, rows_doc = rel, rdoc

    # items
    item_loc = {}
    for rel, _, doc in by_role.get("items", []):
        stem = rel.rsplit("/", 1)[1][:-5]
        if doc["area"] != stem:
            out.append(Finding(rel, "/area", "area-file-mismatch"))
        tree.areas[stem] = doc
        for i, it in enumerate(doc["items"]):
            p = "/items/%d" % i
            if it["id"] in tree.items:
                out.append(Finding(rel, ptr_join(p, "id"), "id-duplicate"))
                continue
            tree.items[it["id"]] = it
            tree.item_area[it["id"]] = stem
            tree.item_order.append(it["id"])
            item_loc[it["id"]] = (rel, p)
            # Stable keys (docs/operations.md chapter 10): an item id is its section key, a dot and a local name.
            if not it["id"].startswith(it["section"] + "."):
                out.append(Finding(rel, ptr_join(p, "id"), "item-id-section-prefix"))
    # Known page ids (spec/pages.json, optional): every item's page must be listed.
    for rel, _, pdoc in by_role.get("pages", []):
        tree.pages = []
        for i, pg in enumerate(pdoc["pages"]):
            if pg["id"] in tree.page_files:
                out.append(Finding(rel, "/pages/%d/id" % i, "id-duplicate"))
                continue
            tree.pages.append(pg["id"])
            tree.page_files[pg["id"]] = pg["file"]
    if tree.pages is not None:
        for iid in tree.item_order:
            if tree.items[iid]["page"] not in tree.page_files:
                rel, p = item_loc[iid]
                out.append(Finding(rel, ptr_join(p, "page"), "ref-unknown-page"))
    # Rename history (spec/renames.json, optional).
    sections = {it["section"] for it in tree.items.values()}
    tree.history = history_mod.History()
    for rel, _, hdoc in by_role.get("renames", []):
        tree.history = history_mod.check(hdoc, rel, out)
    for iid in tree.item_order:
        rel, p = item_loc[iid]
        if tree.history.is_old("item", iid):
            # an old id given to an item again (a later submission would be resolved to the other item)
            out.append(Finding(rel, ptr_join(p, "id"), "rename-history-conflict"))
        sec = tree.items[iid]["section"]
        if tree.history.is_old("section", sec):
            keys, cycle = tree.history.resolve("section", sec)
            current = [k for k in keys if k in sections and k != sec]
            out.append(Finding(rel, ptr_join(p, "section"), "ref-renamed-section",
                               current[0] if len(current) == 1 and not cycle else ""))
    for rel, _, hdoc in by_role.get("headings", []):
        tree.headings = list(hdoc["headings"])
    _check_row_ids_not_section_keys(tree, rows_doc, rows_rel, out)
    for rel, _, edoc in by_role.get("exceptions", []):
        for i, ex in enumerate(edoc["exceptions"]):
            p = "/exceptions/%d" % i
            if ex["item"] not in tree.items:
                out.append(_unknown_item(tree, rel, ptr_join(p, "item"), ex["item"]))
            for k, rid in enumerate(ex["rows"]):
                if rid not in tree.rows:
                    out.append(Finding(rel, ptr_join(ptr_join(p, "rows"), k), "ref-unknown-row"))
            tree.exceptions[ex["item"]] = frozenset(ex["rows"])
    for iid in tree.item_order:
        it = tree.items[iid]
        rel, p = item_loc[iid]
        _check_item_marks(it, rel, p, out)
        _check_choice_labels(it, rel, p, out)
        if it["kind"] == "feature":
            if "criterion" not in it or "criterion_en" not in it:
                out.append(Finding(rel, p, "item-criterion-required"))
            if "choices" in it:
                out.append(Finding(rel, ptr_join(p, "choices"), "item-choices-on-feature"))
        elif it["rows"]:
            out.append(Finding(rel, ptr_join(p, "rows"), "behavior-has-rows"))
            continue
        nodes = []
        ok = True
        for j, ref in enumerate(it["rows"]):
            rp = ptr_join(ptr_join(p, "rows"), j)
            row = tree.rows.get(ref["row"])
            if row is None:
                out.append(Finding(rel, ptr_join(rp, "row"), "ref-unknown-row"))
                ok = False
                continue
            ra = row.get("aspects")
            if "aspect" in ref:
                if not ra or ref["aspect"] not in ra:
                    out.append(Finding(rel, ptr_join(rp, "aspect"), "aspect-unknown"))
                    ok = False
                    continue
            elif ra:
                out.append(Finding(rel, rp, "aspect-required"))
                ok = False
                continue
            node = (ref["row"], ref.get("aspect"))
            if node in nodes:
                out.append(Finding(rel, rp, "id-duplicate"))
                ok = False
                continue
            nodes.append(node)
        rows_used = {n[0] for n in nodes}
        if ok and it["kind"] == "feature" and len(rows_used) > 1:
            roots = {uf.find(n) for n in nodes}
            if len(roots) > 1 and tree.exceptions.get(iid) != frozenset(rows_used):
                out.append(Finding(rel, ptr_join(p, "rows"), "feature-rows-not-mirror-group"))
    for iid in tree.item_order:
        rel, p = item_loc[iid]
        for k, old in enumerate(tree.items[iid].get("renamed_from", [])):
            if old in tree.items or old in tree.rename:
                out.append(Finding(rel, ptr_join(ptr_join(p, "renamed_from"), k), "rename-conflict"))
                continue
            tree.rename[old] = iid

    # products
    in_tests = inside_tests(tree.root)
    for rel, pid, doc in by_role.get("product", []):
        if doc["id"] != pid:
            out.append(Finding(rel, "/id", "product-file-mismatch"))
            continue
        tree.products[pid] = doc
        if pid.startswith("demo-") and not in_tests:
            out.append(Finding(rel, "/id", "demo-product-outside-tests"))
        seen = set()
        for i, v in enumerate(doc["variants"]):
            if v["id"] in seen:
                out.append(Finding(rel, "/variants/%d/id" % i, "id-duplicate"))
            seen.add(v["id"])
        if doc["default_variant"] not in seen:
            out.append(Finding(rel, "/default_variant", "ref-unknown-variant"))
        seen = set()
        for i, v in enumerate(doc["versions"]):
            if v["id"] in seen:
                out.append(Finding(rel, "/versions/%d/id" % i, "id-duplicate"))
            seen.add(v["id"])
        for i in range(1, len(doc["versions"])):
            if doc["versions"][i]["date"] < doc["versions"][i - 1]["date"]:
                out.append(Finding(rel, "/versions/%d/date" % i, "version-dates-not-monotonic"))
                break
    for rel, pid, doc in by_role.get("product", []):
        b = doc.get("based_on")
        if b is not None and b not in tree.products:
            out.append(Finding(rel, "/based_on", "ref-unknown-product"))

    # support
    reported_dirs = set()
    for role in ("support", "row_support"):
        for rel, pid, doc in by_role.get(role, []):
            product = tree.products.get(pid)
            if product is None:
                d = "support/" + pid
                if d not in reported_dirs:
                    out.append(Finding(d, "", "ref-unknown-product"))
                    reported_dirs.add(d)
                continue
            if doc["product"] != pid:
                out.append(Finding(rel, "/product", "support-product-mismatch"))
                continue
            _check_sources(doc["sources"], product, rel, out)
            if role == "support":
                stem = rel.rsplit("/", 1)[1][:-5]
                if doc["area"] != stem:
                    out.append(Finding(rel, "/area", "area-file-mismatch"))
                    continue
                if stem not in tree.areas:
                    out.append(Finding(rel, "/area", "ref-unknown-area"))
                    continue
                bucket = tree.statements.setdefault(pid, {})
                for key, st in doc["statements"].items():
                    p = ptr_join("/statements", key)
                    iid = tree.rename.get(key, key)
                    item = tree.items.get(iid)
                    if item is None:
                        out.append(_unknown_item(tree, rel, p, key))
                        continue
                    if tree.item_area[iid] != stem:
                        # the forms and from-tsv write support/<product>/<area of the item>.json: a statement in
                        # another file would make their later statement a statement-duplicate
                        out.append(Finding(rel, p, "statement-wrong-area",
                                           "support/%s/%s.json" % (pid, tree.item_area[iid])))
                        continue
                    if iid in bucket:
                        out.append(Finding(rel, p, "statement-duplicate"))
                        continue
                    bucket[iid] = {"statement": st, "sources": doc["sources"], "file": stem, "key": key}
                    check_statement(st, item["kind"], item.get("choices"), product, doc["sources"], rel, p, out,
                                    item.get("restriction", False), item.get("limit_range", False))
            else:
                bucket = tree.row_statements.setdefault(pid, {})
                for key, st in doc["rows"].items():
                    p = ptr_join("/rows", key)
                    if key not in tree.rows:
                        out.append(Finding(rel, p, "ref-unknown-row"))
                        continue
                    bucket[key] = {"statement": st, "sources": doc["sources"], "file": "_rows", "key": key}
                    check_statement(st, "feature", None, product, doc["sources"], rel, p, out)
