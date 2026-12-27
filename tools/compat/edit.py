"""Helper commands that change data files: rename-item (with --merge also the merge of
one item into another existing item), split-item, move-section, rename-section, template.

The tree must validate before a change. rename-item, split-item, move-section
and rename-section are all-or-nothing: every changed file is prepared in
memory, the changed tree is validated in a temporary copy (inside the tree
directory, so that the demo- rule sees the same location), and only a result
without findings replaces the files. If replacing fails part way, the files
already replaced are restored (a file that did not exist before is removed).
Changed files are written with 2-space indentation, UTF-8 without BOM, LF
line endings.

Stable keys (docs/operations.md chapter 10): a heading's text may change without any data change; a
section key, an item id and an item's page change only through these
commands. rename-section, rename-item and split-item append to the rename
history spec/renames.json (history.py); move-section changes only the page.
"""

import copy
import os
import re
import shutil
import stat

from . import history as history_mod
from . import layout
from .errors import Finding, ptr_join
from .jsonio import canonical, dumps_pretty, read_json, write_text
from .validate import load_tree

# Directories that load_tree reads; the validation copy holds these.
_TREE_DIRS = ("spec", "items", "products", "support", "policy", "schema")

_ITEM_ID_RE = re.compile(r"^[a-z][a-z0-9_]{0,31}(\.[a-z0-9_]{1,32}){1,7}$")
_PRODUCT_RE = re.compile(r"^[a-z][a-z0-9]{0,19}(-[a-z0-9]{1,20}){0,4}$")


class EditError(Exception):
    def __init__(self, findings):
        super().__init__(", ".join(f.code for f in findings))
        self.findings = findings


def _load_valid(tree_dir):
    tree, findings = load_tree(tree_dir)
    if findings or tree is None:
        raise EditError(list(findings) + [Finding("", "", "build-validation-failed")])
    return tree


def _check_new(tree, new):
    if not _ITEM_ID_RE.fullmatch(new):
        raise EditError([Finding("", "", "edit-bad-id")])
    if new in tree.items or new in tree.rename:
        raise EditError([Finding("", "", "edit-target-exists")])
    if tree.history.is_old("item", new):
        # also stops cycles: an id renamed away can never be given back (a -> b -> a)
        raise EditError([Finding("", "", "edit-target-historical")])


def _support_files(tree_dir):
    sdir = os.path.join(tree_dir, "support")
    out = []
    if os.path.isdir(sdir):
        for pid in sorted(os.listdir(sdir)):
            d = os.path.join(sdir, pid)
            if os.path.isdir(d):
                for name in sorted(os.listdir(d)):
                    if name.endswith(".json") and name != "_rows.json":
                        out.append(os.path.join(d, name))
    return out


def _limits(tree):
    return tree.limits["json"]


def _replace_key(mapping, old, new_pairs):
    """Rebuild a dict, replacing key old by the (key, value) pairs, keeping order."""
    out = {}
    for k, v in mapping.items():
        if k == old:
            for nk, nv in new_pairs:
                out[nk] = nv
        else:
            out[k] = v
    return out


def _update_exceptions(tree_dir, tree, old, news, changes):
    p = os.path.join(tree_dir, "spec", "mapping-exceptions.json")
    if not os.path.isfile(p):
        return
    doc = read_json(p, _limits(tree))
    changed = False
    out = []
    for ex in doc["exceptions"]:
        if ex["item"] == old:
            for n in news:
                e2 = dict(ex)
                e2["item"] = n
                out.append(e2)
            changed = True
        else:
            out.append(ex)
    if changed:
        doc["exceptions"] = out
        changes[p] = dumps_pretty(doc)


def _replace(src, dst):
    """Move one prepared file into place (a separate function so that tests can inject a failure)."""
    os.replace(src, dst)


def _restore(path, data):
    if data is None:
        if os.path.lexists(path):
            os.remove(path)
        return
    with open(path, "wb") as f:
        f.write(data)


def _clear_readonly(func, path, _exc):
    """Error handler (onexc) of shutil.rmtree: clear the read-only bit (the copy keeps the mode of a read-only data
    file) and retry; a path that still cannot be removed is left (the copy is temporary)."""
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except OSError:
        pass


def validate_in_copy(tree_dir, changes, work):
    """Findings of the validator on a copy of the folders _TREE_DIRS of tree_dir, made in the folder work (made
    by the caller, empty), with changes ({path relative to tree_dir, "/" separated: text}) written into it. work
    is removed at the end, read-only files included (_clear_readonly). Used by the edit commands
    (_validate_changed_copy) and by lines.check_with_validator."""
    try:
        for d in _TREE_DIRS:
            src = os.path.join(tree_dir, d)
            if os.path.isdir(src):
                shutil.copytree(src, os.path.join(work, d), symlinks=True)
        for rel, text in changes.items():
            write_text(os.path.join(work, *rel.split("/")), text)
        return load_tree(work)[1]
    finally:
        shutil.rmtree(work, onexc=_clear_readonly)      # onexc: Python 3.12 and later (the workflows pin 3.12)


def _validate_changed_copy(tree_dir, changes):
    """Validate the tree with changes applied, in a temporary copy. Returns the findings."""
    tree_dir = os.path.abspath(tree_dir)
    work = os.path.join(tree_dir, ".compat-edit-%d" % os.getpid())
    if os.path.lexists(work):
        shutil.rmtree(work)
    os.makedirs(work)
    return validate_in_copy(tree_dir, {os.path.relpath(path, tree_dir).replace(os.sep, "/"): text
                                       for path, text in changes.items()}, work)


def _commit(tree_dir, changes):
    """All-or-nothing replacement of the changed files. Returns findings ([] when written)."""
    findings = _validate_changed_copy(tree_dir, changes)
    if findings:
        return list(findings) + [Finding("", "", "edit-result-invalid")]
    tag = ".compat-new-%d" % os.getpid()
    paths = sorted(changes)
    backups = {}
    for path in paths:
        if not os.path.lexists(path):
            backups[path] = None      # a new file (for example the first spec/renames.json)
            continue
        with open(path, "rb") as f:
            backups[path] = f.read()
    staged = []
    done = []
    try:
        for path in paths:
            staged.append(path)  # before the write: a half-written file must be removed too
            write_text(path + tag, changes[path])
        for path in paths:
            _replace(path + tag, path)
            done.append(path)
    except BaseException:
        for path in done:
            _restore(path, backups[path])
        for path in staged:
            if path not in done and os.path.lexists(path + tag):
                os.remove(path + tag)
        raise
    return []


class _Docs:
    """Data files read once and changed in memory; changes() gives {path: new text} of the changed ones."""

    def __init__(self, tree_dir, tree):
        self.tree_dir = tree_dir
        self.tree = tree
        self.docs = {}
        self.dirty = []

    def get(self, path, default=None):
        if path not in self.docs:
            if os.path.isfile(path):
                self.docs[path] = read_json(path, _limits(self.tree))
            elif default is None:
                return None
            else:
                self.docs[path] = default
        return self.docs[path]

    def mark(self, path):
        if path not in self.dirty:
            self.dirty.append(path)

    def changes(self):
        return {p: dumps_pretty(self.docs[p]) for p in self.dirty}


def _area_of(item_id):
    return item_id.split(".", 1)[0]


def _copy_sources(entries, src_doc, dst_doc):
    """Copy the sources that entries cite from src_doc into dst_doc (same source content -> same key)."""
    refmap = {}
    for e in entries:
        for s in e["src"]:
            if s["ref"] in refmap:
                continue
            source = src_doc["sources"][s["ref"]]
            key = None
            for k, v in dst_doc["sources"].items():
                if canonical(v) == canonical(source):
                    key = k
                    break
            if key is None:
                n = 1
                while "s%d" % n in dst_doc["sources"]:
                    n += 1
                key = "s%d" % n
                dst_doc["sources"][key] = copy.deepcopy(source)
            refmap[s["ref"]] = key
    for e in entries:
        for s in e["src"]:
            s["ref"] = refmap[s["ref"]]


def _prune_sources(doc):
    used = {s["ref"] for st in doc["statements"].values() for e in ([st] if isinstance(st, dict) else st)
            for s in e["src"]}
    doc["sources"] = {k: v for k, v in doc["sources"].items() if k in used}


def _rename_items(docs, mapping, section=None, page=None):
    """Apply {old id: new id} to items, statements of every product and mapping exceptions.

    section / page: new section key / page for the renamed items (None keeps them). An item whose new id
    starts with another area moves to items/<area>.json (which must exist), and its statements move to
    support/<product>/<area>.json with the sources they cite.
    """
    tree, tree_dir = docs.tree, docs.tree_dir
    moved = {}                                    # new id -> (old area, new area) for area moves
    for old, new in mapping.items():
        oarea, narea = tree.item_area[old], _area_of(new)
        opath = os.path.join(tree_dir, "items", oarea + ".json")
        odoc = docs.get(opath)
        for k, it in enumerate(odoc["items"]):
            if it["id"] != old:
                continue
            it["id"] = new
            if section is not None:
                it["section"] = section
            if page is not None:
                it["page"] = page
            if narea != oarea:
                npath = os.path.join(tree_dir, "items", narea + ".json")
                ndoc = docs.get(npath)
                if ndoc is None:
                    raise EditError([Finding("items/%s.json" % narea, "", "edit-area-missing")])
                ndoc["items"].append(odoc["items"].pop(k))
                docs.mark(npath)
                moved[new] = (oarea, narea)
            break
        docs.mark(opath)
    for spath in _support_files(tree_dir):
        sdoc = docs.get(spath)
        hits = [k for k in sdoc["statements"] if tree.rename.get(k, k) in mapping]
        if not hits:
            continue
        for key in hits:
            new = mapping[tree.rename.get(key, key)]
            value = sdoc["statements"][key]
            if new in moved:
                pid = os.path.basename(os.path.dirname(spath))
                npath = os.path.join(tree_dir, "support", pid, moved[new][1] + ".json")
                ndoc = docs.get(npath, {"product": pid, "area": moved[new][1], "sources": {}, "statements": {}})
                value = copy.deepcopy(value)
                _copy_sources([value] if isinstance(value, dict) else value, sdoc, ndoc)
                ndoc["statements"][new] = value
                del sdoc["statements"][key]
                docs.mark(npath)
            else:
                sdoc["statements"] = _replace_key(sdoc["statements"], key, [(new, value)])
        if any(mapping[tree.rename.get(k, k)] in moved for k in hits):
            _prune_sources(sdoc)
        docs.mark(spath)
    epath = os.path.join(tree_dir, "spec", "mapping-exceptions.json")
    edoc = docs.get(epath)
    if edoc is not None and any(ex["item"] in mapping for ex in edoc["exceptions"]):
        for ex in edoc["exceptions"]:
            if ex["item"] in mapping:
                ex["item"] = mapping[ex["item"]]
        docs.mark(epath)


def _append_history(docs, records):
    path = os.path.join(docs.tree_dir, *history_mod.PATH.split("/"))
    doc = docs.get(path, {"renames": []})
    doc["renames"] = list(doc["renames"]) + list(records)
    docs.mark(path)


def _sections(tree):
    """{section key: [item ids in data order]}."""
    out = {}
    for iid in tree.item_order:
        out.setdefault(tree.items[iid]["section"], []).append(iid)
    return out


def _section_for(tree, new, current):
    """Section of an item renamed to new: the current one when new starts with it, otherwise the longest
    existing section key that new starts with (moving the item into that section), otherwise the current one
    (validation then reports item-id-section-prefix)."""
    if new.startswith(current + "."):
        return current
    keys = [k for k in _sections(tree) if new.startswith(k + ".")]
    return max(keys, key=len) if keys else current


def rename_item(tree_dir, old, new, section=None, date=None, info=None, merge=False):
    """Rename one item. section: the item's new section key (default: see _section_for). When the item
    changes section, its page becomes the page of that section (when the section has other items).
    info: an optional dict that is filled with section_from, section_to, page_from, page_to (the section and
    page before and after the rename; they differ when the item joined another section).
    merge: new may be an existing item; the old item is then merged into it (_merge_item)."""
    tree = _load_valid(tree_dir)
    if old not in tree.items:
        raise EditError([Finding("", "", "edit-not-found")])
    if merge and new in tree.items:
        return _merge_item(tree_dir, tree, old, new, section, date, info)
    _check_new(tree, new)
    cur = tree.items[old]["section"]
    if section is None:
        section = _section_for(tree, new, cur)
    elif not layout.section_name_usable(section):
        raise EditError([Finding("", "", "edit-bad-id")])
    elif tree.history.is_old("section", section):
        raise EditError([Finding("", "", "edit-target-historical")])
    page = None
    if section != cur:
        others = [i for i in _sections(tree).get(section, []) if i != old]
        page = tree.items[others[0]]["page"] if others else None
    if info is not None:
        info.update({"section_from": cur, "section_to": section, "page_from": tree.items[old]["page"],
                     "page_to": page if page is not None else tree.items[old]["page"]})
    docs = _Docs(tree_dir, tree)
    _rename_items(docs, {old: new}, section if section != cur else None, page)
    _append_history(docs, [history_mod.record("rename-item", "item", old, [new], date)])
    return _commit(tree_dir, docs.changes())


def _statement_keys(sdoc, tree, iid):
    """Keys of the statements of one support file that stand for item iid (its id or a renamed_from id)."""
    return [k for k in sdoc["statements"] if k == iid or tree.rename.get(k) == iid]


def _merge_item(tree_dir, tree, old, new, section, date, info):
    """Merge item old into the existing item new (rename-item --merge): old is removed from its items file,
    its statements move to new (into support/<product>/<area of new>.json, with the sources they cite), and
    the history records old -> [new], so that the old id resolves to new like a renamed one.

    Nothing may be lost, so the merge is refused (edit-merge-conflict, one finding per cause, nothing written)
    when the two items differ in kind, old refers to a row or aspect that new does not, old has a mapping
    exception or renamed_from ids, or a product has a statement on both items (decide which one stays first).
    """
    if old == new or (section is not None and section != tree.items[new]["section"]):
        raise EditError([Finding("", "", "usage")])
    gone, kept = tree.items[old], tree.items[new]
    oarea, narea = tree.item_area[old], tree.item_area[new]
    ipath = "items/%s.json" % oarea
    iptr = "/items/%d" % [it["id"] for it in tree.areas[oarea]["items"]].index(old)
    conflicts = []
    if gone["kind"] != kept["kind"]:
        conflicts.append(Finding(ipath, iptr + "/kind", "edit-merge-conflict"))
    kept_rows = {(r["row"], r.get("aspect")) for r in kept["rows"]}
    if any((r["row"], r.get("aspect")) not in kept_rows for r in gone["rows"]):
        conflicts.append(Finding(ipath, iptr + "/rows", "edit-merge-conflict"))
    if gone.get("renamed_from"):
        conflicts.append(Finding(ipath, iptr + "/renamed_from", "edit-merge-conflict"))
    docs = _Docs(tree_dir, tree)
    edoc = docs.get(os.path.join(tree_dir, "spec", "mapping-exceptions.json"))
    for i, ex in enumerate(edoc["exceptions"] if edoc is not None else []):
        if ex["item"] == old:
            conflicts.append(Finding("spec/mapping-exceptions.json", "/exceptions/%d" % i, "edit-merge-conflict"))
    moves = []                                   # (support file, statement key of old)
    for pid in sorted(tree.statements):
        olds, news = [], []
        for spath in _support_files(tree_dir):
            if os.path.basename(os.path.dirname(spath)) != pid:
                continue
            sdoc = docs.get(spath)
            olds += [(spath, k) for k in _statement_keys(sdoc, tree, old)]
            news += [(spath, k) for k in _statement_keys(sdoc, tree, new)]
        if olds and news:
            for spath, k in olds:
                rel = os.path.relpath(spath, tree_dir).replace(os.sep, "/")
                conflicts.append(Finding(rel, ptr_join("/statements", k), "edit-merge-conflict"))
        moves += olds
    if conflicts:
        raise EditError(conflicts)
    if info is not None:
        info.update({"section_from": gone["section"], "section_to": kept["section"], "page_from": gone["page"],
                     "page_to": kept["page"]})
    path = os.path.join(tree_dir, "items", oarea + ".json")
    idoc = docs.get(path)
    idoc["items"] = [it for it in idoc["items"] if it["id"] != old]
    docs.mark(path)
    for spath, key in moves:
        sdoc = docs.get(spath)
        pid = os.path.basename(os.path.dirname(spath))
        npath = os.path.join(tree_dir, "support", pid, narea + ".json")
        ndoc = docs.get(npath, {"product": pid, "area": narea, "sources": {}, "statements": {}})
        value = copy.deepcopy(sdoc["statements"][key])
        if npath != spath:
            _copy_sources([value] if isinstance(value, dict) else value, sdoc, ndoc)
        del sdoc["statements"][key]
        ndoc["statements"][new] = value
        _prune_sources(sdoc)
        docs.mark(spath)
        docs.mark(npath)
    _append_history(docs, [history_mod.record("rename-item", "item", old, [new], date)])
    return _commit(tree_dir, docs.changes())


def move_section(tree_dir, key, page):
    """Move every item of one section to another page id (only "page" changes)."""
    tree = _load_valid(tree_dir)
    iids = _sections(tree).get(key)
    if not iids:
        raise EditError([Finding("", "", "edit-section-not-found")])
    if tree.pages is None or page not in tree.page_files:
        raise EditError([Finding("", "", "edit-page-unknown")])
    if all(tree.items[i]["page"] == page for i in iids):
        raise EditError([Finding("", "", "edit-page-same")])
    docs = _Docs(tree_dir, tree)
    for iid in iids:
        path = os.path.join(tree_dir, "items", tree.item_area[iid] + ".json")
        for it in docs.get(path)["items"]:
            if it["id"] == iid:
                it["page"] = page
        docs.mark(path)
    return _commit(tree_dir, docs.changes())


def rename_section(tree_dir, old, new, merge=False, date=None):
    """Change a section key: the section of its items and the key prefix of their ids, the statements of every
    product and the mapping exceptions; the rename history gets one record for the key and one per item.
    With merge=True the new key may be an existing section: the items join it (and its page)."""
    tree = _load_valid(tree_dir)
    sections = _sections(tree)
    if old not in sections:
        raise EditError([Finding("", "", "edit-section-not-found")])
    if new == old or not layout.section_name_usable(new):
        raise EditError([Finding("", "", "edit-bad-id")])
    if tree.history.is_old("section", new):
        raise EditError([Finding("", "", "edit-target-historical")])
    page = None
    if new in sections:
        if not merge:
            raise EditError([Finding("", "", "edit-section-exists")])
        page = tree.items[sections[new][0]]["page"]
    elif any(k != old and (k.startswith(new + ".") or new.startswith(k + ".")) for k in sections):
        raise EditError([Finding("", "", "edit-section-prefix")])
    mapping = {}
    for iid in sections[old]:
        if not iid.startswith(old + "."):
            raise EditError([Finding("", "", "edit-bad-id")])
        mapping[iid] = new + iid[len(old):]
    for n in mapping.values():
        _check_new(tree, n)
    if len(set(mapping.values())) != len(mapping):
        raise EditError([Finding("", "", "edit-target-exists")])
    docs = _Docs(tree_dir, tree)
    _rename_items(docs, mapping, new, page)
    recs = [history_mod.record("rename-section", "section", old, [new], date)]
    recs += [history_mod.record("rename-section", "item", o, [n], date) for o, n in mapping.items()]
    _append_history(docs, recs)
    return _commit(tree_dir, docs.changes())


def split_item(tree_dir, old, news, date=None):
    """Replace one item by two or more copies with new ids (same section and page); every statement on the
    old item is copied to each new id with split_from. The rename history records old -> news, so a later
    submission that names the old id is held or reported with the new ids."""
    tree = _load_valid(tree_dir)
    if old not in tree.items:
        raise EditError([Finding("", "", "edit-not-found")])
    if len(news) < 2 or len(set(news)) != len(news):
        raise EditError([Finding("", "", "usage")])
    for n in news:
        _check_new(tree, n)
    changes = {}
    area = tree.item_area[old]
    ipath = os.path.join(tree_dir, "items", area + ".json")
    doc = read_json(ipath, _limits(tree))
    items = []
    for it in doc["items"]:
        if it["id"] == old:
            for n in news:
                c = copy.deepcopy(it)
                c["id"] = n
                c.pop("renamed_from", None)
                items.append(c)
        else:
            items.append(it)
    doc["items"] = items
    changes[ipath] = dumps_pretty(doc)
    for spath in _support_files(tree_dir):
        sdoc = read_json(spath, _limits(tree))
        st = None
        for key in list(sdoc["statements"]):
            if key == old or tree.rename.get(key) == old:
                st = (key, sdoc["statements"][key])
        if st is None:
            continue
        key, value = st
        pairs = []
        for n in news:
            v = copy.deepcopy(value)
            for e in ([v] if isinstance(v, dict) else v):
                e["split_from"] = old
            pairs.append((n, v))
        sdoc["statements"] = _replace_key(sdoc["statements"], key, pairs)
        changes[spath] = dumps_pretty(sdoc)
    _update_exceptions(tree_dir, tree, old, news, changes)
    hdocs = _Docs(tree_dir, tree)
    _append_history(hdocs, [history_mod.record("split-item", "item", old, news, date)])
    changes.update(hdocs.changes())
    return _commit(tree_dir, changes)


ITEMS_LIST = "items.tsv"
ANSWERS_TSV = "answers.tsv"
# The columns of the tab-separated template: the four of a line of tools/compat/lines.py, then what the lines
# parser ignores (the item, so that nobody has to look it up).
TSV_COLUMNS = ["key", "answer", "location", "note", "kind", "choices", "title_en", "title_ja", "criterion_en",
               "criterion_ja"]


def _cell(text):
    """One TSV cell: TABs and line breaks become spaces."""
    return " ".join(str(text or "").split())


def _selected_items(tree, areas=None, pages=None, items=None):
    """Item ids of the tree in data order, limited to the areas, the pages and the item ids given (each None:
    no limit). An unknown area, page or item id: EditError edit-not-found with the name as its hint."""
    bad = [a for a in areas or [] if a not in tree.areas]
    bad += [p for p in pages or [] if p not in {it["page"] for it in tree.items.values()}]
    bad += [i for i in items or [] if i not in tree.items]
    if bad:
        raise EditError([Finding("", "", "edit-not-found", n) for n in bad])
    return [i for i in tree.item_order
            if (areas is None or tree.item_area[i] in areas)
            and (pages is None or tree.items[i]["page"] in pages)
            and (items is None or i in items)]


def _read_input(path):
    """Text of an input file of an edit command (UTF-8, a BOM is dropped). A missing file: EditError
    tree-missing-file; a file that is not UTF-8 (for example a TSV saved in Shift_JIS): EditError json-not-utf8;
    both name the file (base name only)."""
    if not os.path.isfile(path):
        raise EditError([Finding(os.path.basename(path), "", "tree-missing-file")])
    try:
        with open(path, encoding="utf-8-sig") as f:
            return f.read()
    except UnicodeDecodeError:
        raise EditError([Finding(os.path.basename(path), "", "json-not-utf8")]) from None


def read_item_list(path):
    """Item ids of a file: the first column of each line (TAB or space separated); empty lines and lines that
    start with # are skipped (a list copied from the site, or the first column of items.tsv)."""
    out = []
    for ln in _read_input(path).splitlines():
        words = ln.replace("\t", " ").split()
        if words and not words[0].startswith("#") and words[0] != "id":
            out.append(words[0])
    return out


def _with_placeholders(tree, statements, missing):
    """The statements of a support file with an unanswered placeholder for each item id of missing (in data
    order): the statements keep their order and values; a placeholder goes before the first statement whose
    item comes later in data order (tree.item_order), otherwise at the end."""
    pos = {iid: n for n, iid in enumerate(tree.item_order)}
    before, end = {}, []
    for iid in missing:
        anchor = next((k for k in statements if pos.get(tree.rename.get(k, k), -1) > pos[iid]), None)
        (before.setdefault(anchor, []) if anchor is not None else end).append(iid)
    out = {}
    for k, v in list(statements.items()) + [(None, None)]:
        for iid in before.get(k, []) if k is not None else end:
            out[iid] = ({"status": None, "src": []} if tree.items[iid]["kind"] == "feature"
                        else {"value": None, "src": []})
        if k is not None:
            out[k] = v
    return out


def template(tree_dir, product, out_dir, areas=None, pages=None, items=None, tsv=False):
    """Write the template of one product, for every item or for a part (areas, pages, item ids).

    JSON (default): one support file per area with the selected items, each an unanswered placeholder
    ({"status": null, "src": []} for feature items, {"value": null, "src": []} for behavior items; the
    validator and the judgment skip placeholders, validate.is_placeholder), and the list items.tsv (id, kind,
    choices, titles and criteria in both languages) so that no title has to be looked up. When the tree has
    support/<product>/<area>.json, the file of that area starts from it: its sources and statements stay as they
    are and in their places, and only the selected items without a statement get a placeholder (each before the
    first statement of a later item in data order, otherwise at the end), so that copying the file back does
    not drop the answers of the product.
    Copy only the .json files to support/<product>/ (a filled placeholder needs a source in src).
    tsv: one file answers.tsv instead, with the columns TSV_COLUMNS (the first four are the columns of the form
    "several answers at once" and of compat.py from-tsv; the rest is ignored there). Returns the names written.
    """
    if not _PRODUCT_RE.fullmatch(product or ""):
        raise EditError([Finding("", "", "usage")])
    tree = _load_valid(tree_dir)
    chosen = _selected_items(tree, areas, pages, items)
    files = {}
    rows_tsv = []
    for iid in chosen:
        it = tree.items[iid]
        rows_tsv.append([iid, "", "", "", it["kind"], ",".join(it.get("choices", [])), it["title_en"], it["title"],
                         it.get("criterion_en", ""), it.get("criterion", "")])
    if tsv:
        head = ["# Template of %s: fill the column answer (yes, partial or no; a behaviour item: one of its choices, "
                "or - with a note), and location and note where useful. Rows without an answer are skipped." % product,
                "# Paste the rows into the form \"several answers at once\" or run: python -I -B compat.py from-tsv "
                "--tree . --product %s --file answers.tsv --out <new folder> --source-type ... --url ..." % product,
                "# " + "\t".join(TSV_COLUMNS),
                "# Another source for the rows below it: a row source: [address] [title] [| location] (rows one after "
                "another for two or more). On items with the choice fixed_limit, write the number as fixed_limit=255."]
        files[ANSWERS_TSV] = "\n".join(head + ["\t".join(_cell(c) for c in r) for r in rows_tsv]) + "\n"
    else:
        missing = {}
        for iid in chosen:
            area = tree.item_area[iid]
            if area + ".json" not in files:
                path = os.path.join(tree_dir, "support", product, area + ".json")
                files[area + ".json"] = (read_json(path, _limits(tree)) if os.path.isfile(path) else
                                         {"product": product, "area": area, "sources": {}, "statements": {}})
            answered = {tree.rename.get(k, k) for k in files[area + ".json"]["statements"]}
            if iid not in answered:
                missing.setdefault(area + ".json", []).append(iid)
        for name, doc in files.items():
            doc["statements"] = _with_placeholders(tree, doc["statements"], missing.get(name, []))
        files = {n: dumps_pretty(d) for n, d in sorted(files.items())}
        files[ITEMS_LIST] = "\n".join(["\t".join(["id", "kind", "choices", "title_en", "title_ja", "criterion_en",
                                                  "criterion_ja"])]
                                      + ["\t".join(_cell(c) for c in [r[0]] + r[4:]) for r in rows_tsv]) + "\n"
    existing = [n for n in files if os.path.lexists(os.path.join(out_dir, n))]
    if existing:
        raise EditError([Finding(n, "", "template-exists") for n in sorted(existing)])
    for name, text in files.items():
        write_text(os.path.join(out_dir, name), text)
    return sorted(files)


def from_tsv(tree_dir, product, path, out_dir, source):
    """Statement files from a filled TSV (or any text of lines of tools/compat/lines.py) of one product: the
    files support/<product>/<area>.json as they are in tree_dir, with the answered lines applied
    and their sources (the source given here, or of the source lines above a line), written flat into out_dir (copy them to support/<product>/). Lines that cannot be taken
    are left out (the input file is not changed). Returns (written names, taken count, [lines.LeftOut], skipped
    count, faults [(code, field)] of the source: then nothing is written)."""
    from . import lines as lines_mod
    if not _PRODUCT_RE.fullmatch(product or ""):
        raise EditError([Finding("", "", "usage")])
    tree = _load_valid(tree_dir)
    if product not in tree.products:
        raise EditError([Finding("", "", "product-not-found")])
    text = _read_input(path)
    parsed, skipped = lines_mod.parse(text)
    taken, left = lines_mod.resolve(tree, product, parsed)
    changes, taken, more, faults = lines_mod.check_with_validator(tree_dir, product, source, taken)
    left = sorted(left + more, key=lambda x: x.number)
    if faults:
        return [], 0, left, skipped, faults
    names = {rel.rsplit("/", 1)[1]: data for rel, data in changes.items()}
    existing = [n for n in names if os.path.lexists(os.path.join(out_dir, n))]
    if existing:
        raise EditError([Finding(n, "", "template-exists") for n in sorted(existing)])
    for name, data in sorted(names.items()):
        write_text(os.path.join(out_dir, name), data)
    return sorted(names), len(taken), left, skipped, []


def site_constants(tree_dir):
    """Limits and display-string rules for the site's page-side checks (policy/limits.json, tools/compat/display.py)."""
    from . import display, forms, lines
    tree = _load_valid(tree_dir)
    limits = tree.limits
    return {
        "format_version": 1,
        # the lines of the form "several answers at once" that the site may write (tools/compat/lines.py): the
        # most characters of the field, the mark of a source line, the most sources of one answer, the choice
        # that takes the number of a limit (fixed_limit=255) and the most digits of that number
        "answers_form": {"lines_max": forms.LINES_MAX, "source_mark": lines.SOURCE_MARK,
                         "sources_max": lines.SOURCES_MAX, "limit_choice": lines.LIMIT_CHOICE,
                         "limit_max_digits": lines.LIMIT_DIGITS_MAX},
        "json": {"max_depth": limits["json"]["max_depth"]},
        "url": {"max_length": limits["url"]["max_length"]},
        "charsets": limits["charsets"],
        "display_types": limits["display_types"],
        "page_side_max_bytes": limits["dist"]["page_side_max_bytes"],
        "bidi": sorted(display.BIDI),
        "zero_width": sorted(display.ZERO_WIDTH),
        "url_markers": list(display._URL_MARKERS),
        "host_like": {"split": display._SPLIT_RE.pattern, "host": display._HOST_RE.pattern,
                      "ipv4": display._IPV4_RE.pattern},
    }
