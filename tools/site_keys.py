"""Section keys of the three article pages, compared with the sections used by items/.

    python -I -B compat.py site-keys <homepage path> [--tree <data repository>]
    python -I -B tools/site_keys.py <homepage path> [--tree <data repository>]
    python -I -B compat.py site-keys <homepage path> --strict [--tree <data repository>] [--reviewed-tree <dir>]

Reads the page files of spec/pages.json under the homepage path (on the split
site the manuscripts iec_61131-3/index.src.html, oo.src.html and stdpou.src.html,
the files the owner edits and that hold every key) and prints JSON:

    {"pages": {"index": 84, ...},                      keys per page
     "page_keys_without_items": [[page, key], ...],    informational (a section with no item yet)
     "item_sections_not_on_page": [[page, key], ...],  items whose page/section the page does not have
     "problems": [...]}                                 key problems found on the pages

Exit 0 when there are no problems and every item section exists on its
page; 1 otherwise; 2 on usage or I/O errors. The validator does not read the
homepage: section keys belong to the site, so this comparison runs against
a homepage checkout (before publishing the site and after changing items/).

The pages are those of the tree's spec/pages.json (id and file: the file of the
site that defines the keys of the data page); without that file,
iec_61131-3/index.html, oo.html and stdpou.html.

Strict mode (docs/operations.md chapter 10):

    python -I -B compat.py site-keys <homepage path> --tree <data repository> --strict

prints one line per problem, "<code><TAB><where><TAB>fix: <what to run or change>",
then "strict: <n> finding(s)", and exits 1 when there is any finding (0 when
none; 2 on usage errors). The problems:

    drift-tree-invalid            the tree does not validate
    drift-page-problem            a key problem on a page (malformed key, keyed heading without content, ...)
    drift-page-without-file       a page id of spec/pages.json (or of items) has no page file
    drift-page-unreadable         a page file that is not valid UTF-8 or cannot be read (its keys are not checked)
    drift-file-without-page       a file under iec_61131-3/ or iec_61131-3/ref/ whose body data-compat-page
                                  is an id that spec/pages.json does not list
    drift-key-duplicate           a key on two pages, or twice on one page (listed files only)
    drift-key-without-section     a heading key without data section, not in spec/headings-without-items.json
    drift-allow-stale             an entry of spec/headings-without-items.json whose heading is gone or now has items
    drift-section-without-heading a data section whose key no page has
    drift-page-mismatch           a section whose items name another page than the page that holds its key
    drift-snapshot-missing        the bundled snapshot directory or one of its expected files is missing
    drift-snapshot-extra          a file in the snapshot directory that export-snapshot does not write
    drift-snapshot-differs        snapshot scripts of a page differ from what export-snapshot writes for this tree
    drift-snapshot-reviewed-state snapshot scripts that differ only in the review marks (unreviewed,
                                  unreviewed_statements, unreviewed_removed): the snapshot was built against
                                  another reviewed tree than the one used here
    drift-generated-key-missing   a key of the manuscript is on no generated page of its data page
    drift-generated-key-extra     a key on a generated page that the manuscript does not have
    drift-generated-key-duplicate a key on two generated pages of a data page, or twice on one
    drift-generated-heading-differs the heading with the key has another tag or text than in the manuscript

Generated pages (the split site): for a listed page id, every file
iec_61131-3/*.html and iec_61131-3/ref/*.html whose body has
data-compat-page="<id>" and that is not a file of spec/pages.json is a
generated page of that id (entry page and ref/ pages written by the site's
page generator from the manuscript). A page id without generated pages is not
checked further (a site that is not split behaves as before). With at least
one, the keys of the manuscript and of its generated pages are compared (the
four drift-generated-* codes; at most 50 such lines per page id, then one line
"... and <n> more"; the final count includes the lines not shown), and the
generated pages get the key problems of drift-page-problem except "keyed
heading without content of its own" and the dot-prefix rule (they need a whole
manuscript). The other checks (sections, the allow list, page mismatch,
duplicate keys, snapshot) use the keys of the manuscripts only. A stray copy
of a page in the folder (for example index_old.html) that declares a listed id
is a generated page: on a split site it is reported through the
drift-generated-* codes when it has keys and not at all when it has none; on a
site without other generated pages it is the only one, so the manuscript's keys
are reported as drift-generated-key-missing. The comparison covers keys and
keyed headings, not the article text (the site generator's --check covers the
text).

The snapshot check renders the build of the tree in memory and compares the
bytes of each script that export-snapshot would write with the file under
<homepage>/iec_61131-3/compat/snapshot/v1/. The reviewed tree of that build
is the tree itself, or the directory given with --reviewed-tree (the same
meaning as for the build command: the owner-reviewed state the review marks
are computed against; give the one the snapshot was built with). The
source_commit, generated_at and data_updated_at of the existing scripts are
reused, so only the content is compared: the data repository has no commit to
compare a source_commit with before it is published. overview.js is compared
when it exists (its export is optional); renames.js (export-snapshot --renames)
is always expected (missing: drift-snapshot-missing, stale:
drift-snapshot-differs); other files are drift-snapshot-extra.

A differing script whose content is equal once the three review-mark keys are
left out of both sides is reported as drift-snapshot-reviewed-state, not as
drift-snapshot-differs ("built against another reviewed state", not "stale
data"). When the policy does not count unreviewed statements
(policy/compliance.json count_unreviewed false), the review marks also change
derived states, the keys-removed comparison is then not equal, and such a
snapshot is reported as drift-snapshot-differs (the fix line names
--reviewed-tree as well).

There is no option to compare against an existing build output (--dist): such
a build may be older than the data tree, and then a stale snapshot would be
compared with an equally stale build and pass. The in-memory build of the
current tree has no such gap.
"""

import html
import json
import os
import re
import sys

PAGES = [("index", "index.html"), ("oo", "oo.html"), ("stdpou", "stdpou.html")]
SNAPSHOT_DIR = "iec_61131-3/compat/snapshot/v1"
KEY_RE = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z0-9_]+)*$")
MAX_LEN = 60
HEAD_RE = re.compile(r"<(h[234])(\s[^>]*)?>(.*?)</\1\s*>", re.IGNORECASE | re.DOTALL)
BODY_RE = re.compile(r"<body(\s[^>]*)?>", re.IGNORECASE)
ANY_ATTR_RE = re.compile(r"\sdata-compat(-page)?\s*=", re.IGNORECASE)


def attr_values(attrs, name):
    """Values of attribute `name` in an attribute string; None for a value that is not double-quoted."""
    out = []
    for m in re.finditer(r"\s" + re.escape(name) + r"\s*=\s*(\"([^\"]*)\"|'[^']*'|[^\s>]+)", attrs or "", re.IGNORECASE):
        out.append(m.group(2) if m.group(1).startswith('"') else None)
    return out


def heading_text(inner):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", inner))).strip()


def line_of(text, pos):
    return text.count("\n", 0, pos) + 1


def scan_page(page, fname, text, errors, whole=True):
    """Keyed headings of a page; key problems are appended to errors.

    whole=False is used for a generated page of the split site (one part of a manuscript): the rule "a keyed
    heading with a keyed descendant needs content of its own" is left out there (the descendant may have been
    cut out to another page). The other rules (key form, attribute twice, not double-quoted, stray attribute,
    body tag and its data-compat-page value) apply to every page."""
    keys = []
    heads = list(HEAD_RE.finditer(text))
    allowed_positions = set()
    info = []
    for i, m in enumerate(heads):
        level = int(m.group(1)[1])
        attrs = m.group(2) or ""
        line = line_of(text, m.start())
        vals = attr_values(attrs, "data-compat")
        for am in ANY_ATTR_RE.finditer(attrs):
            if am.group(1) is None:
                allowed_positions.add(m.start(2) + am.start())
        key = None
        if len(vals) > 1:
            errors.append("%s:%d: data-compat appears %d times in one tag" % (fname, line, len(vals)))
        if vals:
            key = vals[0]
            if key is None:
                errors.append("%s:%d: data-compat value is not double-quoted" % (fname, line))
            elif not KEY_RE.fullmatch(key) or len(key) > MAX_LEN:
                errors.append("%s:%d: malformed key" % (fname, line))
                key = None
        end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
        body = re.sub(r"<!--.*?-->", "", text[m.end():end], flags=re.DOTALL)
        body = re.sub(r"<hr\s*/?>", "", body, flags=re.IGNORECASE)
        info.append({"level": level, "key": key, "own": bool(body.strip()), "line": line})
        if key is not None:
            keys.append({"key": key, "level": level, "tag": m.group(1).lower(),
                         "text": heading_text(m.group(3)), "line": line})
    for i, h in enumerate(info):
        if not whole or h["key"] is None or h["own"]:
            continue
        for d in info[i + 1:]:
            if d["level"] <= h["level"]:
                break
            if d["key"] is not None:
                errors.append("%s:%d: keyed heading %r has a keyed descendant %r (line %d) but no content of its own"
                              % (fname, h["line"], h["key"], d["key"], d["line"]))
                break
    bodies = list(BODY_RE.finditer(text))
    if len(bodies) != 1:
        errors.append("%s: expected one body start tag, found %d" % (fname, len(bodies)))
    else:
        b = bodies[0]
        vals = attr_values(b.group(1), "data-compat-page")
        for am in ANY_ATTR_RE.finditer(b.group(1) or ""):
            if am.group(1) is not None:
                allowed_positions.add(b.start(1) + am.start())
        if vals != [page]:
            errors.append("%s:%d: body data-compat-page is not %r" % (fname, line_of(text, b.start()), page))
    for am in ANY_ATTR_RE.finditer(text):
        if am.start() not in allowed_positions:
            errors.append("%s:%d: stray %s attribute outside its allowed tag"
                          % (fname, line_of(text, am.start()), "data-compat" + (am.group(1) or "")))
    return keys


def load_pages(tree):
    """[(page id, file name under iec_61131-3/)] from spec/pages.json of the tree, or PAGES without it."""
    p = os.path.join(tree, "spec", "pages.json")
    if not os.path.isfile(p):
        return list(PAGES)
    with open(p, encoding="utf-8") as f:
        doc = json.load(f)
    return [(pg["id"], pg["file"].split("/", 1)[1]) for pg in doc["pages"]]


def extract(root, pages=None):
    """(result, errors); result: {"pages": [{"page", "file", "keys": [{"key", "level", "tag", "text", "line"}]}]}.
    Raises OSError."""
    errors = []
    result = {"pages": []}
    for page, fname in (PAGES if pages is None else pages):
        rel = "iec_61131-3/" + fname
        with open(os.path.join(root, "iec_61131-3", fname), encoding="utf-8", newline="") as f:
            text = f.read()
        result["pages"].append({"page": page, "file": rel, "keys": scan_page(page, fname, text, errors)})
    seen = {}
    for p in result["pages"]:
        for k in p["keys"]:
            where = "%s:%d" % (p["file"], k["line"])
            if k["key"] in seen:
                errors.append("duplicate key %r at %s and %s" % (k["key"], seen[k["key"]], where))
            else:
                seen[k["key"]] = where
    names = sorted(seen)
    for a in names:
        for b in names:
            if b.startswith(a + "."):
                errors.append("key %r (%s) is a dot-prefix of key %r (%s)" % (a, seen[a], b, seen[b]))
    return result, errors


def item_sections(tree):
    """{(page, section)} used by items/*.json of the data repository."""
    out = set()
    d = os.path.join(tree, "items")
    if not os.path.isdir(d):
        return out
    for name in sorted(os.listdir(d)):
        if not name.endswith(".json"):
            continue
        with open(os.path.join(d, name), encoding="utf-8") as f:
            doc = json.load(f)
        for it in doc.get("items", []) if isinstance(doc, dict) else []:
            if isinstance(it, dict) and isinstance(it.get("page"), str) and isinstance(it.get("section"), str):
                out.add((it["page"], it["section"]))
    return out


def compare(result, sections):
    page_keys = {(p["page"], k["key"]) for p in result["pages"] for k in p["keys"]}
    return {"pages": {p["page"]: len(p["keys"]) for p in result["pages"]},
            "page_keys_without_items": sorted([list(x) for x in page_keys - sections]),
            "item_sections_not_on_page": sorted([list(x) for x in sections - page_keys])}


def compare_command(homepage, tree, out, strict=False, reviewed_tree=None):
    if reviewed_tree is not None and not strict:
        out.write(json.dumps({"error": "reviewed-tree-needs-strict"}) + "\n")
        return 2
    if reviewed_tree is not None and not os.path.isdir(reviewed_tree):
        out.write(json.dumps({"error": "reviewed-tree-missing"}) + "\n")
        return 2
    if strict:
        found = strict_findings(homepage, tree, reviewed_tree)
        count = 0
        for code, where, fix in found:
            out.write("%s\t%s\tfix: %s\n" % (code, where, fix))
            more = MORE_RE.fullmatch(code)
            count += int(more.group(1)) if more else 1      # "... and <n> more" stands for n findings
        out.write("strict: %d finding(s)\n" % count)
        return 1 if found else 0
    try:
        result, errors = extract(homepage, load_pages(tree))
        sections = item_sections(tree)
    except (OSError, ValueError, KeyError, TypeError, IndexError) as e:
        out.write(json.dumps({"error": type(e).__name__}) + "\n")
        return 2
    rep = compare(result, sections)
    rep["problems"] = errors
    out.write(json.dumps(rep, ensure_ascii=True, indent=1, sort_keys=True) + "\n")
    return 1 if errors or rep["item_sections_not_on_page"] else 0


# ---------------------------------------------------------------------------
# Strict mode

def _compat():
    """The tools.compat package (imported here so that the default mode needs the standard library only)."""
    try:
        from .compat import build, derive, layout, review, snapshot, validate
        from .compat.jsonio import loads_bytes
    except ImportError:          # run as a script: python -I -B tools/site_keys.py
        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        from tools.compat import build, derive, layout, review, snapshot, validate
        from tools.compat.jsonio import loads_bytes
    return build, derive, layout, review, snapshot, validate, loads_bytes


def _q(text):
    """Quote a path for a command line shown in a fix."""
    return '"%s"' % text if re.search(r"\s", text) else text


def strict_findings(homepage, tree_dir, reviewed_tree=None):
    """[(code, where, fix)] of the strict comparison between a homepage checkout and a data tree.

    reviewed_tree: directory of the owner-reviewed state the snapshot was built against (the tree itself when None)."""
    build, derive, layout, review, snapshot, validate, loads_bytes = _compat()
    t = _q(tree_dir)
    found = []
    tree, vfind = validate.load_tree(tree_dir)
    if vfind or tree is None:
        return [("drift-tree-invalid", tree_dir,
                 "python -I -B compat.py validate %s (fix the reported findings first)" % t)]
    pages = [(p, tree.page_files[p]) for p in tree.pages] if tree.pages is not None else \
        [(p, "iec_61131-3/" + f) for p, f in PAGES]
    listed = {p for p, _ in pages}
    # Page files and their keys.
    keys = {}                                    # key -> [(page, file, line)]
    on_page = {}                                 # page -> {key}
    unreadable = set()                           # pages whose file could not be read (drift-page-unreadable)
    ms_keys = {}                                 # page -> keyed headings of its listed file (the manuscript)
    for page, rel in pages:
        path = os.path.join(homepage, *rel.split("/"))
        if not os.path.isfile(path):
            found.append(("drift-page-without-file", "%s (%s)" % (page, rel),
                          "add the page file to the site, or move its sections away with "
                          "python -I -B compat.py move-section --tree %s --key <key> --to <page> and remove the "
                          "page from spec/pages.json" % t))
            continue
        try:
            with open(path, encoding="utf-8", newline="") as f:
                text = f.read()
        except (OSError, UnicodeError) as e:
            unreadable.add(page)
            found.append(("drift-page-unreadable", "%s (%s)" % (rel, type(e).__name__),
                          "make %s readable UTF-8 text (re-save it as UTF-8 without BOM, or fix its permissions)"
                          % rel))
            continue
        errors = []
        on_page[page] = set()
        ms_keys[page] = scan_page(page, os.path.basename(rel), text, errors)
        for k in ms_keys[page]:
            keys.setdefault(k["key"], []).append((page, rel, k["line"]))
            on_page[page].add(k["key"])
        for e in errors:
            found.append(("drift-page-problem", e, "correct the heading or body tag in %s" % rel))
    for page in sorted({it["page"] for it in tree.items.values()} - listed):
        found.append(("drift-page-without-file", page,
                      "list the page in spec/pages.json, or python -I -B compat.py move-section --tree %s "
                      "--key <key> --to <listed page> for its sections" % t))
    # Site pages that declare a page id the data does not list, and the generated pages of the split site: a
    # file under iec_61131-3/ or iec_61131-3/ref/ whose body declares a listed page id and that is not a listed
    # file (manuscript) is a generated page of that id.
    manuscripts = {rel for _p, rel in pages}
    generated = {}                               # page -> [rel] of its generated pages
    blind = False                                # a file could not be read at all: its page id is unknown
    for sub in ("", "ref/"):
        sdir = os.path.join(homepage, "iec_61131-3", *sub.split("/"))
        for name in sorted(os.listdir(sdir)) if os.path.isdir(sdir) else []:
            rel = "iec_61131-3/" + sub + name
            if not name.endswith(".html") or not os.path.isfile(os.path.join(sdir, name)):
                # a directory named like a page holds no body tag; where a listed page file should be, the loop
                # above has reported it once (drift-page-without-file)
                continue
            try:
                with open(os.path.join(sdir, name), encoding="utf-8", newline="", errors="replace") as f:
                    text = f.read()
            except OSError as e:
                blind = True
                item = ("drift-page-unreadable", "%s (%s)" % (rel, type(e).__name__),
                        "make %s readable (check its permissions)" % rel)
                if item not in found:
                    found.append(item)
                continue
            for b in BODY_RE.finditer(text):
                for v in attr_values(b.group(1), "data-compat-page"):
                    if v is None or (v, rel) in set(pages):
                        continue
                    if v in listed and rel not in manuscripts:
                        if rel not in generated.setdefault(v, []):
                            generated[v].append(rel)
                    elif sub:
                        found.append(("drift-file-without-page", "%s (%s)" % (rel, v),
                                      'list the page id in spec/pages.json with its manuscript ({"id": "%s", '
                                      '"file": "iec_61131-3/<manuscript>.src.html"}), or correct data-compat-page '
                                      "of the body tag in the manuscript and " % v + _regen("the manuscript")))
                    else:
                        found.append(("drift-file-without-page", "%s (%s)" % (rel, v),
                                      'add {"id": "%s", "file": "iec_61131-3/%s"} to spec/pages.json, or correct '
                                      "data-compat-page of the body tag" % (v, name)))
    found += _generated_findings(homepage, pages, ms_keys, generated, unreadable, blind)
    # Keys on two pages or twice on one page.
    for key in sorted(keys):
        if len(keys[key]) > 1:
            where = ", ".join("%s:%d" % (rel, line) for _p, rel, line in keys[key])
            found.append(("drift-key-duplicate", "%s at %s" % (key, where),
                          'keep data-compat="%s" on one heading only' % key))
    names = sorted(keys)
    for a in names:
        for b in names:
            if b.startswith(a + "."):
                found.append(("drift-page-problem", "key %s is a dot-prefix of key %s" % (a, b),
                              "change one of the two keys on the page (and the data with "
                              "python -I -B compat.py rename-section --tree %s --from <old> --to <new>)" % t))
    # Page keys against data sections.
    sections = {}
    for iid in tree.item_order:
        sections.setdefault(tree.items[iid]["section"], []).append(iid)
    allowed = {(h["page"], h["key"]) for h in tree.headings}
    for key in names:
        for page, rel, line in keys[key]:
            if key not in sections and (page, key) not in allowed:
                found.append(("drift-key-without-section", "%s:%d %s" % (rel, line, key),
                              "add items with section %s (items/), or list (%s, %s) with a reason in "
                              "spec/headings-without-items.json, or remove data-compat from the heading"
                              % (key, page, key)))
    for page, key in sorted(allowed):
        if page in unreadable:
            continue                             # its headings are unknown
        if key not in on_page.get(page, set()) or key in sections:
            found.append(("drift-allow-stale", "%s %s" % (page, key),
                          "remove the entry from spec/headings-without-items.json"))
    for key, iids in sorted(sections.items()):
        data_pages = sorted({tree.items[i]["page"] for i in iids})
        if key not in keys:
            if unreadable.intersection(data_pages):
                continue                         # the heading may be on a page that could not be read
            found.append(("drift-section-without-heading", "%s (page %s, %d items)" % (key, ",".join(data_pages),
                                                                                      len(iids)),
                          'add data-compat="%s" to its heading, or python -I -B compat.py rename-section --tree %s '
                          "--from %s --to <key on the page>" % (key, t, key)))
            continue
        site_pages = sorted({p for p, _r, _l in keys[key]})
        if len(site_pages) == 1 and data_pages != site_pages:
            found.append(("drift-page-mismatch", "%s (items: %s, heading: %s)" % (key, ",".join(data_pages),
                                                                                 site_pages[0]),
                          "python -I -B compat.py move-section --tree %s --key %s --to %s" % (t, key, site_pages[0])))
    found += _snapshot_findings(homepage, tree, t, build, derive, layout, review, snapshot, loads_bytes,
                                reviewed_tree)
    return found


GENERATED_CAP = 50                               # drift-generated-* lines per data page, then one "... and <n> more"
MORE_RE = re.compile(r"\.\.\. and ([0-9]+) more")


def _regen(manuscript):
    """The fix of a generated page that does not match its manuscript."""
    return ("regenerate the pages of the site from %s with the site's page generator (gen_pages.py; see the "
            "site's AGENTS.md), do not edit generated pages by hand" % manuscript)


def _generated_findings(homepage, pages, ms_keys, generated, unreadable, blind):
    """[(code, where, fix)] of the generated pages of the split site against their manuscripts.

    pages: [(page id, manuscript)]; ms_keys: page -> keyed headings of the manuscript (absent when the manuscript
    is missing or unreadable); generated: page -> [generated page]; blind: a file of the site folder could not be
    read at all (its page id is unknown, so "key on no generated page" is not reported for any page)."""
    found = []
    for page, rel_ms in pages:
        gens = generated.get(page)
        if not gens:
            continue                             # not split: nothing more is checked for this page
        fix = _regen(rel_ms)
        gkeys = {}                               # key -> [(file, line, tag, text)] on the generated pages
        gen_unreadable = False
        for rel in gens:
            try:
                with open(os.path.join(homepage, *rel.split("/")), encoding="utf-8", newline="") as f:
                    text = f.read()
            except (OSError, UnicodeError) as e:
                gen_unreadable = True
                found.append(("drift-page-unreadable", "%s (%s)" % (rel, type(e).__name__),
                              "make %s readable UTF-8 text: %s" % (rel, fix)))
                continue
            errors = []
            for k in scan_page(page, rel.split("/", 1)[1], text, errors, whole=False):
                gkeys.setdefault(k["key"], []).append((rel, k["line"], k["tag"], k["text"]))
            for e in errors:
                found.append(("drift-page-problem", e, "%s; if the manuscript has the same problem, correct the "
                              "heading or body tag in %s first" % (fix, rel_ms)))
        if page not in ms_keys:
            continue                             # manuscript missing or unreadable (reported above)
        ms = {}
        for k in ms_keys[page]:
            ms.setdefault(k["key"], k)
        lines = []
        if not gen_unreadable and not blind:     # else a key may be on the page that could not be read
            for key, k in ms.items():
                if key not in gkeys:
                    lines.append(("drift-generated-key-missing", "%s at %s:%d: on none of the %d generated pages of %s"
                                  % (key, rel_ms, k["line"], len(gens), page), fix))
        for key in sorted(gkeys):
            if key not in ms:
                lines.append(("drift-generated-key-extra", "%s at %s: not in the manuscript %s" % (
                    key, ", ".join("%s:%d" % (g[0], g[1]) for g in gkeys[key]), rel_ms), fix))
        for key in sorted(gkeys):
            if len(gkeys[key]) > 1:
                lines.append(("drift-generated-key-duplicate", "%s at %s%s" % (
                    key, ", ".join("%s:%d" % (g[0], g[1]) for g in gkeys[key]),
                    " (manuscript %s:%d)" % (rel_ms, ms[key]["line"]) if key in ms else ""), fix))
        for key, k in ms.items():
            bad = [g for g in gkeys.get(key, []) if (g[2], g[3]) != (k["tag"], k["text"])]
            if bad:
                lines.append(("drift-generated-heading-differs", "%s: manuscript %s:%d <%s> \"%s\", generated %s" % (
                    key, rel_ms, k["line"], k["tag"], k["text"],
                    ", ".join("%s:%d <%s> \"%s\"" % g for g in bad)), fix))
        found += lines[:GENERATED_CAP]
        if len(lines) > GENERATED_CAP:
            found.append(("... and %d more" % (len(lines) - GENERATED_CAP),
                          "%s: drift-generated-* findings of this data page not shown (manuscript %s)" % (page, rel_ms),
                          fix))
    return found


MARK_KEYS = ("unreviewed", "unreviewed_statements", "unreviewed_removed")


def _mask(value):
    """The value without the review-mark keys (at any depth)."""
    if isinstance(value, dict):
        return {k: _mask(v) for k, v in value.items() if k not in MARK_KEYS}
    if isinstance(value, list):
        return [_mask(v) for v in value]
    return value


def _marks_only(have, want, loads_bytes):
    """True when two script texts (bytes) are equal once the review marks are left out."""
    a, b = _script_value(have, loads_bytes), _script_value(want, loads_bytes)
    return a is not None and b is not None and a[0] == b[0] and _mask(a[1]) == _mask(b[1])


def _read_script(path, loads_bytes):
    """(global name, payload) of a snapshot script, or None when it is not one assignment statement."""
    with open(path, "rb") as f:
        data = f.read()
    return _script_value(data, loads_bytes)


def _script_value(data, loads_bytes):
    """(global name, payload) of the bytes of a snapshot script, or None."""
    m = re.fullmatch(rb"globalThis\.([A-Za-z0-9_$]+) = (.*);\n", data, re.S)
    if not m:
        return None
    try:
        return m.group(1).decode("ascii"), loads_bytes(m.group(2), {"max_file_bytes": 268435456, "max_depth": 64,
                                                                    "max_number_chars": 32})
    except Exception:  # noqa: BLE001 - an unreadable script differs
        return None


def _names(names):
    return ", ".join(names[:3]) + (", ..." if len(names) > 3 else "")


def _snapshot_findings(homepage, tree, t, build, derive, layout, review, snapshot, loads_bytes, reviewed_tree=None):
    snap = os.path.join(homepage, *SNAPSHOT_DIR.split("/"))
    r = _q(reviewed_tree) if reviewed_tree is not None else t
    export = ("python -I -B compat.py build --tree %s --reviewed-tree %s --out <build> and python -I -B compat.py "
              "export-snapshot --dist <build> --page %%s --out <homepage>/%s" % (t, r, SNAPSHOT_DIR))
    other = ("if the snapshot was built against another reviewed tree, add --reviewed-tree <the tree given to "
             "that build> to this check; otherwise run ")
    if reviewed_tree is None:
        marks_fix = ("the snapshot was built against another reviewed tree than the data tree: add --reviewed-tree "
                     "<the tree given to that build's --reviewed-tree> to this check (default: the data tree itself), "
                     "or rebuild with the reviewed tree you intend: ")
    else:
        marks_fix = ("the snapshot was built against another reviewed state than --reviewed-tree %s: use the tree "
                     "that was given to that build's --reviewed-tree, or rebuild with this one: " % r)
    if not os.path.isdir(snap):
        return [("drift-snapshot-missing", SNAPSHOT_DIR, export % "<page>" + " for each page")]
    rv = review.Review(tree, reviewed_tree if reviewed_tree is not None else tree.root)
    outputs = build.render(tree, rv, derive.effective_states(tree, rv))
    found = []
    expected = set()
    for page in sorted({it["page"] for it in tree.items.values()}):
        summary = outputs[layout.page_path(page)]
        sections = {k: outputs[rec["path"]] for k, rec in summary["sections"].items()}
        # Metadata of the existing scripts (content-only comparison, see the module docstring).
        meta = {"source_commit": None, "generated_at": None, "data_updated_at": None}
        cur = os.path.join(snap, layout.summary_script(page))
        got = _read_script(cur, loads_bytes) if os.path.isfile(cur) else None
        if got is not None and isinstance(got[1], dict):
            meta["source_commit"] = got[1].get("source_commit")
            meta["generated_at"] = got[1].get("generated_at")
        pdir = os.path.join(snap, page)
        for name in sorted(os.listdir(pdir)) if os.path.isdir(pdir) else []:
            sec = _read_script(os.path.join(pdir, name), loads_bytes)
            data = sec[1].get("section_data") if sec and isinstance(sec[1], dict) else None
            if isinstance(data, dict):
                meta["data_updated_at"] = data.get("data_updated_at")
                break

        def with_meta(v):
            v = dict(v)
            v.update({k: meta[k] for k in meta if k in v})
            return v
        sp, secp = snapshot.payloads(with_meta(summary), {k: with_meta(v) for k, v in sections.items()},
                                     {"source_commit": meta["source_commit"], "generated_at": meta["generated_at"]})
        texts = {layout.summary_script(page): snapshot.script_text(layout.summary_global(page), sp)}
        for k, payload in secp.items():
            texts[layout.section_script(page, k)] = snapshot.script_text(layout.section_global(page, k), payload)
        expected |= set(texts)
        missing, differs, marks = [], [], []
        for name, text in sorted(texts.items()):
            p = os.path.join(snap, *name.split("/"))
            if not os.path.isfile(p):
                missing.append(name)
                continue
            with open(p, "rb") as f:
                have = f.read()
            if have != text.encode("utf-8"):
                (marks if _marks_only(have, text.encode("utf-8"), loads_bytes) else differs).append(name)
        if missing:
            found.append(("drift-snapshot-missing", "%s: %d of %d scripts missing (%s)" % (
                page, len(missing), len(texts), _names(missing)), export % page))
        if marks:
            found.append(("drift-snapshot-reviewed-state", "%s: %d of %d scripts differ only in the review marks "
                          "(%s)" % (page, len(marks), len(texts), _names(marks)), marks_fix + export % page))
        if differs:
            found.append(("drift-snapshot-differs", "%s: %d of %d scripts differ (%s)" % (
                page, len(differs), len(texts), _names(differs)), other + export % page))
    ov = os.path.join(snap, layout.OVERVIEW_SCRIPT)
    if os.path.isfile(ov):
        expected.add(layout.OVERVIEW_SCRIPT)
        got = _read_script(ov, loads_bytes)
        value = dict(outputs[layout.OVERVIEW_PATH])
        if got is not None and isinstance(got[1], dict):
            value.update({k: got[1].get(k) for k in ("source_commit", "generated_at", "data_updated_at")})
        with open(ov, "rb") as f:
            have = f.read()
        want = snapshot.script_text(layout.OVERVIEW_GLOBAL, value).encode("utf-8")
        if have != want:
            fix = (export % "<page>").replace("--page <page>", "--overview")
            if _marks_only(have, want, loads_bytes):
                found.append(("drift-snapshot-reviewed-state", layout.OVERVIEW_SCRIPT + " differs only in the "
                              "review marks", marks_fix + fix))
            else:
                found.append(("drift-snapshot-differs", layout.OVERVIEW_SCRIPT, other + fix))
    # renames.js (the rename history for old links) is expected on every site; it has no review marks
    expected.add(layout.RENAMES_SCRIPT)
    rn = os.path.join(snap, layout.RENAMES_SCRIPT)
    fix = (export % "<page>").replace("--page <page>", "--renames")
    if not os.path.isfile(rn):
        found.append(("drift-snapshot-missing", "%s/%s" % (SNAPSHOT_DIR, layout.RENAMES_SCRIPT), fix))
    else:
        got = _read_script(rn, loads_bytes)
        value = dict(outputs[layout.RENAMES_PATH])
        if got is not None and isinstance(got[1], dict):
            value.update({k: got[1].get(k) for k in ("source_commit", "generated_at", "data_updated_at")})
        with open(rn, "rb") as f:
            have = f.read()
        if have != snapshot.script_text(layout.RENAMES_GLOBAL, value).encode("utf-8"):
            found.append(("drift-snapshot-differs", layout.RENAMES_SCRIPT, "run " + fix))
    for base, dirs, files in os.walk(snap):
        dirs.sort()
        for name in sorted(files):
            rel = os.path.relpath(os.path.join(base, name), snap).replace(os.sep, "/")
            if rel not in expected:
                found.append(("drift-snapshot-extra", "%s/%s" % (SNAPSHOT_DIR, rel),
                              "remove the file (export-snapshot replaces the page directories but not other files)"))
    return found


def main(argv=None):
    import argparse
    p = argparse.ArgumentParser(prog="site_keys.py")
    p.add_argument("homepage")
    p.add_argument("--tree", default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    p.add_argument("--strict", action="store_true", help="one finding per problem, exit 1 on any (see above)")
    p.add_argument("--reviewed-tree", default=None,
                   help="with --strict: the owner-reviewed tree the bundled snapshot was built against "
                        "(as for the build command; default: the data tree itself)")
    args = p.parse_args(argv)
    return compare_command(args.homepage, args.tree, sys.stdout, args.strict, args.reviewed_tree)


if __name__ == "__main__":
    sys.exit(main())
