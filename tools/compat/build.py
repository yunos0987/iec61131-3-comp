"""Build the published files (docs/dist-v1.md). The build is the last gate.

build(tree, reviewed_tree, out) is a pure function of the two directories
and the optional metadata arguments: it does not read git history or the
clock. It validates the whole current tree, derives all states, renders
v1/manifest.json, v1/overview.json, v1/renames.json, v1/pages/<page>.json (page
summaries) and v1/sections/<page>/<key>.json (one file per section key) in memory,
checks them against schema/dist-v1.schema.json and the size limits, and
only then writes them. On any failure nothing is written.
"""

import hashlib
import os
import re
import shutil

from . import derive, layout
from .errors import Finding
from .jsonio import dumps_compact
from .review import Review
from .urls import linked
from .validate import display_notes, load_tree

FORMAT = "iec61131-3-compat-dist"
FORMAT_VERSION = 1
_OUT_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{0,31}\.json$")
# The hint of build-reviewed-tree-missing (printed as the fourth column, or "hint" with --format json).
REVIEWED_TREE_HINT = ("pass --reviewed-tree . (the data tree itself) to check a build without review marks, or the "
                      "owner-reviewed tree when publishing (docs/operations.md)")


class BuildError(Exception):
    def __init__(self, findings):
        super().__init__(", ".join(f.code for f in findings))
        self.findings = findings


def _unlinked(tree, pid, url):
    """True when the address is stored but its host, path or query is not listed for the product in
    policy/source-hosts.json (tools/compat/urls.py UNLISTED): the published data then carries
    "url_linked": false and the site shows the address as text."""
    hosts = tree.policy["source-hosts"].get("products", {}).get(pid, [])
    return isinstance(url, str) and not linked(url, hosts, tree.limits["url"]["max_length"])


def _sources_out(tree, pid, sources):
    """The sources of one product as published: as stored, plus "url_linked": false on an unlisted address."""
    out = {}
    for key, s in sources.items():
        out[key] = dict(s, url_linked=False) if _unlinked(tree, pid, s.get("url")) else s
    return out


def own_products(tree):
    """The ids of policy/display.json own_products that are products of the tree (the owner's own products; the
    published products arrays mark them with "own_product": true). Empty without the file or the list."""
    display = tree.policy.get("display") or {}
    return [pid for pid in display.get("own_products") or [] if pid in tree.products]


def notices(tree):
    """The notices of v1/overview.json (docs/dist-v1.md): the texts of policy/display.json notices, the ids of
    own_products and the address of the form for a correction or removal request (the page form of
    tools/compat/forms.py on the repository of policy/automerge.json). None when the display policy has no
    notices."""
    display = tree.policy.get("display") or {}
    texts = display.get("notices")
    if not texts:
        return None
    full_name = tree.policy["automerge"]["repository"]["full_name"]
    out = {"own_products": own_products(tree)}
    out.update(texts)
    out["contact_url"] = "https://github.com/%s/issues/new?template=page.yml&page=compat" % full_name
    return out


def _product_out(product, review, tree=None):
    if tree is not None:
        out = _product_out(product, review)
        if _unlinked(tree, product["id"], product.get("url")):
            out["url_linked"] = False
        if product["id"] in own_products(tree):
            out["own_product"] = True
        return out
    return {
        "id": product["id"],
        "vendor": product["vendor"],
        "name": product["name"],
        "short_name": product["short_name"],
        "aliases": list(product.get("aliases", [])),
        "st_name": product.get("st_name"),
        "based_on": product.get("based_on"),
        "url": product.get("url"),
        "variants": [{"id": v["id"], "name": v["name"]} for v in product["variants"]],
        "default_variant": product["default_variant"],
        "versions": [{"id": v["id"], "date": v["date"]} for v in product["versions"]],
        "latest_version": product["versions"][-1]["id"] if product["versions"] else None,
        "unreviewed": review.products.get(product["id"], True),
    }


# The fixed labels of the choice other (docs/dist-v1.md, item fields choice_labels and choice_labels_en): the
# item files do not label it. (Not named *_LABELS: tests/test_labels.py reads such constants as GitHub labels.)
OTHER_CHOICE_TEXT = {"choice_labels": "その他", "choice_labels_en": "other"}


def choice_labels(it):
    """{"choice_labels": {choice: Japanese label}, "choice_labels_en": {choice: English label}} of an item with
    choices, in the order of its choices: the labels of the item file, and the fixed labels of other. A map
    without a label is left out (a choice without a label is shown by its name)."""
    out = {}
    for field, other in OTHER_CHOICE_TEXT.items():
        given = it.get(field) or {}
        labels = {}
        for c in it["choices"]:
            if c == "other":
                labels[c] = other
            elif c in given:
                labels[c] = given[c]
        if labels:
            out[field] = labels
    return out


def _item_out(tree, iid):
    it = tree.items[iid]
    o = {"id": iid, "area": tree.item_area[iid], "kind": it["kind"], "basis": it["basis"],
         "title": it["title"], "title_en": it["title_en"], "section": it["section"],
         "group": it.get("group")}
    for k in ("criterion", "criterion_en", "choices", "conforming", "restriction", "asks", "renamed_from"):
        if k in it:
            o[k] = it[k]
    if "choices" in it:
        o.update(choice_labels(it))
    rows = []
    for ref in it["rows"]:
        row = tree.rows[ref["row"]]
        r = {"row": ref["row"], "row_state": row["state"]}
        if "aspect" in ref:
            r["aspect"] = ref["aspect"]
        # the same value as ed4_element of the row in the overview, so that a page needs only its section file
        r["ed4_element"] = ed4_element(row)
        rows.append(r)
    o["rows"] = rows
    return o


def _entry_out(e, file_key):
    o = {}
    for k in ("variants", "status", "value", "limit", "version_added", "version_removed", "notes", "alt_name",
              "interface", "conditions", "split_from"):
        if k in e:
            o[k] = e[k]
    o["src"] = []
    for s in e["src"]:
        s2 = {"ref": "%s:%s" % (file_key, s["ref"])}
        if "loc" in s:
            s2["loc"] = s["loc"]
        o["src"].append(s2)
    return o


def _effective_out(s, conforming=None):
    o = {"state": s.state}
    if s.value is not None:
        o["value"] = s.value
    if s.conditions:
        o["conditions"] = True
    if s.reason == "removed":
        o["removed"] = True
    c = derive.conforms(conforming, s.value)
    if c is not None:
        o["conforms"] = c
    return o


def _shown_entries(rec, disabled):
    """Entries that are displayed: entries citing only disabled source types are left out (policy/compliance.json accept_tested)."""
    st = rec["statement"]
    entries = [st] if isinstance(st, dict) else st
    if not disabled:
        return entries
    return [e for e in entries
            if not all(rec["sources"][s["ref"]]["type"] in disabled for s in e["src"])]


def _statement_out(rec, pid, iid, states, product, unreviewed, entries, conforming=None):
    eff = {}
    for v in product["variants"]:
        eff[v["id"]] = _effective_out(states[pid][v["id"]]["items"][iid], conforming)
    return {"entries": [_entry_out(e, rec["file"]) for e in entries],
            "unreviewed": unreviewed, "effective": eff}


def _used_sources(entries, file_key, sources, into):
    for e in entries:
        for s in e["src"]:
            into["%s:%s" % (file_key, s["ref"])] = sources[s["ref"]]


def _section_counts(tree, states, products, iids):
    """product id -> counts of the feature items in the default variant. Items marked restriction are not
    counted (derive.counted): they stay in the section file, and a page does not show them in the table."""
    out = {}
    for product in products:
        pid = product["id"]
        c = {"yes": 0, "partial": 0, "no": 0, "unknown": 0}
        dv = product["default_variant"]
        for iid in iids:
            if not derive.counted(tree.items[iid]):
                continue
            c[states[pid][dv]["items"][iid].state] += 1
        out[pid] = c
    return out


def render(tree, review, states, source_commit=None, generated_at=None, data_updated_at=None, encoded=None):
    """Return {relative path: JSON value} of all output files except the manifest.

    Per page: one summary file v1/pages/<page>.json and one file per section key
    v1/sections/<page>/<key>.json (docs/dist-v1.md). The summary lists each section file
    with its size and SHA-256, so the section files are encoded here; when
    encoded is a dict, the encoded bytes of the section files are stored in it.
    Raises BuildError when a section key cannot be used as a file name.
    """
    if encoded is None:
        encoded = {}
    disabled = derive.disabled_source_types(tree.compliance)
    pages = {}
    for iid in tree.item_order:
        pages.setdefault(tree.items[iid]["page"], []).append(iid)
    # products: by id, for the maps keyed by product id (support, sources, summary); products_out: the products
    # array, in the display order of policy/display.json (layout.product_order)
    products = [tree.products[p] for p in sorted(tree.products)]
    products_out = [_product_out(tree.products[p], review, tree) for p in tree.display_order]
    head = {"format_version": FORMAT_VERSION}
    outputs = {}
    unusable = []
    for page in sorted(pages):
        sections = {}
        for iid in pages[page]:
            sections.setdefault(tree.items[iid]["section"], []).append(iid)
        listing = {}
        summary = {}
        for key, iids in sections.items():
            if not (layout.section_name_usable(key) and layout.section_name_usable(page)):
                unusable.append(Finding("items/" + tree.item_area[iids[0]] + ".json", "", "build-section-name-unusable"))
                continue
            support = {}
            sources = {}
            for product in products:
                pid = product["id"]
                bucket = tree.statements.get(pid, {})
                psup = {}
                psrc = {}
                for iid in iids:
                    rec = bucket.get(iid)
                    if rec is None:
                        continue
                    entries = _shown_entries(rec, disabled)
                    if not entries:
                        continue
                    psup[iid] = _statement_out(rec, pid, iid, states, product,
                                               review.is_statement_unreviewed(pid, iid), entries,
                                               tree.items[iid].get("conforming"))
                    _used_sources(entries, rec["file"], rec["sources"], psrc)
                support[pid] = psup
                sources[pid] = _sources_out(tree, pid, dict(sorted(psrc.items())))
            counts = _section_counts(tree, states, products, iids)
            path = layout.section_path(page, key)
            value = dict(head, page=page, section=key, source_commit=source_commit, generated_at=generated_at,
                         data_updated_at=data_updated_at, products=products_out,
                         items=[_item_out(tree, iid) for iid in iids],
                         support=support, sources=sources, summary=counts)
            outputs[path] = value
            data = dumps_compact(value).encode("utf-8")
            encoded[path] = data
            # shown_count: the items the site shows in the support table of the section,
            # every item except those marked restriction (docs/dist-v1.md, section listing)
            listing[key] = {"item_count": len(iids),
                            "feature_count": sum(1 for i in iids if derive.counted(tree.items[i])),
                            "shown_count": sum(1 for i in iids if not tree.items[i].get("restriction")),
                            "path": path, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
            summary[key] = counts
        outputs[layout.page_path(page)] = dict(
            head, page=page, source_commit=source_commit, generated_at=generated_at,
            data_updated_at=data_updated_at, products=products_out, sections=listing, summary=summary)
    if unusable:
        raise BuildError(sorted(set(unusable)))
    outputs["v1/overview.json"] = _overview(tree, review, states, source_commit, generated_at, data_updated_at)
    outputs[layout.RENAMES_PATH] = _renames(tree, source_commit, generated_at, data_updated_at)
    return outputs


def _renames(tree, source_commit, generated_at, data_updated_at):
    """v1/renames.json: what a page needs to follow an old #compat-section:<key> or #compat-item:<id>.

    sections: old section key -> current keys; items: old item id -> current ids (spec/renames.json with
    chains followed, a split as several ids, only targets that exist now; an old id or key none of whose
    targets exists is left out; hand-written renamed_from of an item adds old id -> [that item]).
    section_pages: every current section key -> the page of its first item in data order.
    Keys and values are checked ids and page ids only; no text of the data.
    """
    section_pages = {}
    for iid in tree.item_order:
        it = tree.items[iid]
        section_pages.setdefault(it["section"], it["page"])
    hist = tree.history
    sections, items = {}, {}
    for kind, known, out in (("section", section_pages, sections), ("item", tree.items, items)):
        for old in sorted(hist.next[kind]) if hist is not None else []:
            targets, cycle = hist.resolve(kind, old)
            current = [t for t in targets if t in known]
            if current and not cycle and old not in known:
                out[old] = current
    for old, iid in sorted(tree.rename.items()):
        items.setdefault(old, [iid])
    return {"format_version": FORMAT_VERSION, "source_commit": source_commit, "generated_at": generated_at,
            "data_updated_at": data_updated_at, "sections": sections, "items": dict(sorted(items.items())),
            "section_pages": dict(sorted(section_pages.items()))}


def ed4_element(row):
    """True when the row is an element of edition 4 (a feature that edition 3 does not have): ed4_element of the
    row in spec/rows.json (required on every row by schema/rows.schema.json). Published as ed4_element on every
    overview row and on every row reference of an item in a section file (docs/dist-v1.md)."""
    return row["ed4_element"] is True


# The two groups of rows of row_counts and by_ed4_element in the overview (docs/dist-v1.md): the elements of
# edition 4 and the other rows.
ROW_GROUPS = ("ed4_element", "other")

# Main section, tie-break step 1 (area): the first part of a section key that fits a row's category.
_CATEGORY_AREAS = {
    "std_functions": {"stdfunc"},
    "std_conversion": {"stdfunc"},
    "std_function_blocks": {"stdfb"},
    "st_language": {"operators", "statements"},
    "oop": {"oop"},
    "namespaces": {"namespace"},
}


def _label_words(label):
    """The words of label_en for tie-break step 2 (name), also without a plural s."""
    words = set()
    for w in re.findall(r"[a-z0-9_]+", label.lower()):
        w = w.strip("_")
        if not w:
            continue
        words.add(w)
        if "_" not in w:
            words.add(w[:-1] if w.endswith("s") and len(w) > 3 else w)
    return words


def main_sections(tree):
    """row id -> main section key of the row, or None when no feature item refers to it.

    Only feature items count (those marked restriction too): the same items as derive.row_references, which give
    the overview's items of a row and unreferenced_rows, so main_section is None exactly for the rows in
    unreferenced_rows. A behavior item that refers to rows is refused by validate (behavior-has-rows), so a tree
    that builds has none; leaving them out keeps the two fields in step for any tree this function is given. An
    item without kind (a tree written by hand in a test) counts as a feature item.

    The rule that named the rows (docs/dist-v1.md, Row: main_section): a row that one item refers to, when that
    item refers to no other row, has the section of that item. Otherwise the section with the most items that
    refer to the row; on a tie, in this order, each step used only when it keeps at least one section and drops
    another: (1) area, the section's first part fits the row's category (_CATEGORY_AREAS); (2) name, an item of
    the section has a last id part whose words all appear in label_en; (3) id, the section is a prefix of the
    row's id (the row id starts with the section key and a dot); (4) the first section by name."""
    refs = {}
    for iid in sorted(tree.items):
        it = tree.items[iid]
        if it.get("kind", "feature") != "feature":
            continue
        for rid in dict.fromkeys(r["row"] for r in it["rows"]):
            refs.setdefault(rid, []).append(it)

    def single(rid, its):
        return len(its) == 1 and {r["row"] for r in its[0]["rows"]} == {rid}

    def top(its):
        counts = {}
        for it in its:
            counts[it["section"]] = counts.get(it["section"], 0) + 1
        best = max(counts.values())
        return sorted(s for s, c in counts.items() if c == best)

    def break_tie(rid, its, cand):
        row = tree.rows[rid]
        home = _CATEGORY_AREAS.get(row["category"])
        if home:
            c = [s for s in cand if s.split(".")[0] in home]
            if c and len(c) < len(cand):
                cand = c
        if len(cand) > 1:
            words = _label_words(row["label_en"])
            c = [s for s in cand if any(it["section"] == s and set(it["id"].split(".")[-1].split("_")) <= words
                                        for it in its)]
            if c and len(c) < len(cand):
                cand = c
        if len(cand) > 1:
            c = [s for s in cand if rid.startswith(s + ".")]
            if c and len(c) < len(cand):
                cand = c
        return sorted(cand)[0]

    out = {}
    for rid in tree.row_order:
        its = refs.get(rid)
        if not its:
            out[rid] = None
        elif single(rid, its):
            out[rid] = its[0]["section"]
        else:
            t = top(its)
            out[rid] = t[0] if len(t) == 1 else break_tie(rid, its, t)
    return out


def _overview(tree, review, states, source_commit, generated_at, data_updated_at):
    compliance = tree.compliance
    denom_states = compliance["denominator_states"]
    threshold = compliance["data_insufficient_below"]
    in_denom = [rid for rid in tree.row_order if tree.rows[rid]["state"] in denom_states]
    marked = [rid for rid in in_denom if ed4_element(tree.rows[rid])]
    groups = {"ed4_element": marked, "other": [rid for rid in in_denom if not ed4_element(tree.rows[rid])]}
    category_order = tree.schema.schemas["common.schema.json"]["$defs"]["category"]["enum"]
    cats = {}
    for rid in in_denom:
        row = tree.rows[rid]
        cats.setdefault(row["category"], []).append(rid)
    refs = derive.row_references(tree)
    homes = main_sections(tree)
    rows_out = []
    unref_off, unref_other = [], []
    off_page = set(compliance["off_page_categories"])
    for order, rid in enumerate(tree.row_order, 1):
        row = tree.rows[rid]
        o = {"id": rid, "order": order, "main_section": homes[rid], "category": row["category"],
             "ed4_element": ed4_element(row),
             "row_state": row["state"], "label_en": row["label_en"], "label_ja": row["label_ja"],
             "in_denominator": row["state"] in denom_states}
        if row.get("aspects"):
            o["aspects"] = row["aspects"]
        if row.get("mirror_of"):
            o["mirror_of"] = row["mirror_of"]
        item_refs = []
        for aspect, iids in sorted(refs.get(rid, {}).items(), key=lambda kv: kv[0] or ""):
            for iid in iids:
                r = {"item": iid, "page": tree.items[iid]["page"], "section": tree.items[iid]["section"]}
                if aspect:
                    r["aspect"] = aspect
                item_refs.append(r)
        o["items"] = item_refs
        if not item_refs:
            (unref_off if row["category"] in off_page else unref_other).append(rid)
        status = {}
        for pid in sorted(tree.products):
            status[pid] = {}
            for v, d in states[pid].items():
                r = d["rows"][rid]
                s = {"state": r.state, "basis": r.basis}
                if r.bound:
                    s["bound"] = r.bound
                status[pid][v] = s
        o["status"] = status
        rows_out.append(o)
    products_out = []
    for pid in tree.display_order:          # the products array: display order (policy/display.json)
        product = tree.products[pid]
        variants = {}
        for v in [x["id"] for x in product["variants"]]:
            rr = states[pid][v]["rows"]
            totals = derive.add_rates(derive.count_rows(rr, in_denom, len(in_denom)), threshold)
            by_cat = {c: derive.add_rates(derive.count_rows(rr, cats[c], len(cats[c])), threshold)
                      for c in category_order if c in cats}
            variants[v] = {"totals": totals, "categories": by_cat,
                           "by_ed4_element": {g: derive.add_rates(derive.count_rows(rr, groups[g], len(groups[g])),
                                                                  threshold) for g in ROW_GROUPS}}
        products_out.append({
            "id": pid, "vendor": product["vendor"], "name": product["name"],
            "short_name": product["short_name"], "default_variant": product["default_variant"],
            "latest_version": product["versions"][-1]["id"] if product["versions"] else None,
            "url": product.get("url"),
            "unreviewed": review.products.get(pid, True),
            "unreviewed_statements": review.count(pid),
            "unreviewed_removed": review.removed.get(pid, 0),
            "variants": variants,
        })
        if _unlinked(tree, pid, product.get("url")):
            products_out[-1]["url_linked"] = False
        if pid in own_products(tree):
            products_out[-1]["own_product"] = True
    out = {
        "format_version": FORMAT_VERSION,
        "source_commit": source_commit,
        "generated_at": generated_at,
        "data_updated_at": data_updated_at,
        "edition": "4",
        "denominator_states": list(denom_states),
        "data_insufficient_below": threshold,
        "count_unreviewed": compliance["count_unreviewed"],
        "accept_tested": compliance["accept_tested"],
        "categories": [{"id": c, "rows": len(cats[c])} for c in category_order if c in cats],
        "row_counts": {"rows": len(in_denom), "ed4_element": len(groups["ed4_element"]),
                       "other": len(groups["other"])},
        "rows": rows_out,
        "products": products_out,
        "unreferenced_rows": {"off_page": unref_off, "other": unref_other},
    }
    # in the overview, not the manifest: the site bundles the overview (export-snapshot --overview), not the
    # manifest
    texts = notices(tree)
    if texts is not None:
        out["notices"] = texts
    return out


def _kind(path):
    if path == "v1/manifest.json":
        return "manifest"
    if path == "v1/overview.json":
        return "overview"
    if path == layout.RENAMES_PATH:
        return "renames"
    if path.startswith("v1/sections/"):
        return "section"
    return "page"


# Size limit of a kind in policy/limits.json dist.page_side_max_bytes: v1/renames.json has no key of its own
# and uses the limit of a page summary (docs/dist-v1.md).
_LIMIT_KIND = {"renames": "page"}


def _is_file(p):
    return os.path.isfile(p) and not os.path.islink(p)


def _is_dir(p):
    return os.path.isdir(p) and not os.path.islink(p)


def _check_out_dir(out_dir):
    """True when <out>/v1 is absent or holds only files that a build produces."""
    v1 = os.path.join(out_dir, "v1")
    if not os.path.lexists(v1):
        return True
    if not _is_dir(v1):
        return False
    for name in os.listdir(v1):
        p = os.path.join(v1, name)
        if name in ("manifest.json", "overview.json", "renames.json") and _is_file(p):
            continue
        if name == "pages" and _is_dir(p):
            for n in os.listdir(p):
                if not (_OUT_NAME_RE.fullmatch(n) and _is_file(os.path.join(p, n))):
                    return False
            continue
        if name == "sections" and _is_dir(p):
            for page in os.listdir(p):
                d = os.path.join(p, page)
                if not (layout.page_ok(page) and _is_dir(d)):
                    return False
                for n in os.listdir(d):
                    if not (layout.parse_section_path("v1/sections/%s/%s" % (page, n)) and _is_file(os.path.join(d, n))):
                        return False
            continue
        return False
    return True


def build(tree_dir, reviewed_dir, out_dir, source_commit=None, generated_at=None, data_updated_at=None,
          notes=None):
    """Return {path: bytes length} of the written files. Raises BuildError.

    notes: a list that receives the notes of validate.display_notes (they never stop the build)."""
    if not reviewed_dir or not os.path.isdir(reviewed_dir):
        raise BuildError([Finding("", "", "build-reviewed-tree-missing", REVIEWED_TREE_HINT)])
    tree, findings = load_tree(tree_dir)
    if findings or tree is None:
        raise BuildError(list(findings) + [Finding("", "", "build-validation-failed")])
    if notes is not None:
        notes.extend(display_notes(tree))
    review = Review(tree, reviewed_dir)
    states = derive.effective_states(tree, review)
    encoded = {}
    outputs = render(tree, review, states, source_commit, generated_at, data_updated_at, encoded)
    for path, value in outputs.items():
        if path not in encoded:
            encoded[path] = dumps_compact(value).encode("utf-8")
    files = []
    # The manifest lists the page summaries, the overview and the rename history; each page summary
    # lists its section files (sizes and SHA-256), so the manifest stays small.
    for path in sorted(encoded):
        kind = _kind(path)
        if kind == "section":
            continue
        entry = {"kind": kind, "path": path, "bytes": len(encoded[path]),
                 "sha256": hashlib.sha256(encoded[path]).hexdigest()}
        if kind == "page":
            entry["page"] = path[len("v1/pages/"):-5]
        files.append(entry)
    manifest = {
        "format": FORMAT,
        "format_version": FORMAT_VERSION,
        "generated_at": generated_at,
        "data_updated_at": data_updated_at,
        "source_commit": source_commit,
        "content_commit": None,
        "superseded_by": None,
        "files": files,
    }
    outputs["v1/manifest.json"] = manifest
    encoded["v1/manifest.json"] = dumps_compact(manifest).encode("utf-8")
    problems = []
    from .validate import _Ctx
    ctx = _Ctx(tree.limits, None)
    for path in sorted(outputs):
        kind = _kind(path)
        for (ptr, code) in tree.schema.validate_ref(outputs[path], "#/$defs/" + kind, "dist-v1.schema.json", ctx):
            problems.append(Finding(path, ptr, "build-output-schema"))
    dist = tree.limits["dist"]
    for path in sorted(encoded):
        limit = dist["page_side_max_bytes"][_LIMIT_KIND.get(_kind(path), _kind(path))] * dist["fail_ratio"]
        if len(encoded[path]) > limit:
            problems.append(Finding(path, "", "build-output-too-large"))
    if not _check_out_dir(out_dir):
        problems.append(Finding("v1", "", "build-out-unexpected-content"))
    if problems:
        raise BuildError(sorted(set(problems)))
    _write(out_dir, encoded)
    return {path: len(b) for path, b in encoded.items()}


def _write_file(target, data):
    """Write one output file into the staging directory (separate so that tests can inject a failure)."""
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, "wb") as f:
        f.write(data)


def _rename(src, dst):
    """os.rename (separate so that tests can inject a failure of the swap)."""
    os.rename(src, dst)


def _write(out_dir, encoded):
    """Write every file into <out>/.v1-new-<pid>, then swap it with <out>/v1.

    After a failure anywhere (creating the directory, writing a file, either rename of the swap) the
    staging directory is removed and <out>/v1 is the complete previous output (absent when there was
    none); when the final rename fails, the previous v1 is renamed back. The exception is raised again
    (the build command reports build-write-failed). When that renaming back fails too, BuildError
    build-restore-failed names <out>/.v1-old-<pid> (it holds the complete previous output) and, as its hint,
    the command that renames it to <out>/v1. Removing the previous output after a successful swap
    comes last: if that fails, <out>/v1 is already the complete new output and only <out>/.v1-old-<pid>
    is left behind.
    """
    created = not os.path.lexists(out_dir)
    tag = str(os.getpid())
    tmp = os.path.join(out_dir, ".v1-new-" + tag)
    old = os.path.join(out_dir, ".v1-old-" + tag)
    v1 = os.path.join(out_dir, "v1")
    moved = False
    try:
        os.makedirs(out_dir, exist_ok=True)
        for path in sorted(encoded):
            _write_file(os.path.join(tmp, *path.split("/")[1:]), encoded[path])
        if os.path.lexists(v1):
            _rename(v1, old)
            moved = True
        _rename(tmp, v1)
    except BaseException as first:
        shutil.rmtree(tmp, ignore_errors=True)
        if moved and not os.path.lexists(v1):
            try:
                _rename(old, v1)               # the final rename failed: the previous output comes back
            except OSError:
                # both renames failed: the previous output is complete in <out>/.v1-old-<pid>; name it and the
                # command that puts it back
                raise BuildError([Finding(os.path.basename(old), "", "build-restore-failed",
                                          hint='python -I -c "import os,sys; os.rename(sys.argv[1], sys.argv[2])" '
                                               '"%s" "%s"' % (old, v1))]) from first
        if created:
            shutil.rmtree(out_dir, ignore_errors=True)
        raise
    if os.path.lexists(old):
        shutil.rmtree(old)


def effective_state_json(tree_dir, reviewed_dir=None):
    """Effective states for the effective-state command. Raises BuildError."""
    tree, findings = load_tree(tree_dir)
    if findings or tree is None:
        raise BuildError(list(findings) + [Finding("", "", "build-validation-failed")])
    review = None
    if not tree.compliance["count_unreviewed"]:
        if not reviewed_dir or not os.path.isdir(reviewed_dir):
            raise BuildError([Finding("", "", "build-reviewed-tree-missing", REVIEWED_TREE_HINT)])
        review = Review(tree, reviewed_dir)
    return derive.to_json(derive.effective_states(tree, review), tree.items)
