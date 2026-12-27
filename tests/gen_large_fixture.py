"""Generator of the largest-scale fixture (the basis of the size limits in policy/limits.json).

Fictitious products demo-p01.. (inside tests/ only), 941 made-up rows (row
ids fr.<running number>), about 1,100 items on three
pages, every item filled for every product, row statements for every
off-page row, and a realistic share of notes at the maximum length of the
text display type.

Usage (from the repository root):
  python -I -B tests/gen_large_fixture.py --products 20 --out tests/.tmp/large20
  python -I -B tests/gen_large_fixture.py --measure
  python -I -B tests/gen_large_fixture.py --measure --report
  python -I -B tests/gen_large_fixture.py --measure-real --products 20
The output is deterministic: the same arguments give the same bytes (--measure-real: for the same items).
--measure prints the values recorded in policy/limits.json (basis and the
largest file of each kind); --report prints the size tables of the reports.
"""

import argparse
import json
import os
import shutil
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Category row counts of the 4th edition feature tables (research sizing A.3); total 941.
CATEGORIES = [("lexical", 13), ("literals", 66), ("data_types", 60), ("variables", 33), ("functions", 36),
              ("std_conversion", 244), ("std_functions", 118), ("function_blocks", 44),
              ("std_function_blocks", 35), ("program_config", 66), ("synchronization", 14), ("oop", 73),
              ("namespaces", 13), ("st_language", 35), ("sfc", 67), ("graphical", 24)]
OFF_PAGE = ("sfc", "graphical")
PAGES = [("index", 540), ("stdpou", 450), ("oo", 110)]
AREAS_PER_PAGE = {"index": 6, "stdpou": 4, "oo": 2}
ITEMS_PER_SECTION = 9
NOTES_SHARE_PERCENT = 20
ARRAY_SHARE_PERCENT = 10
PHRASE = "この製品では一部の型と一部の書き方だけで使える。設定により挙動が変わる。"


def _write(path, value):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def max_notes(limits):
    n = limits["display_types"]["text"]["max_length"]
    text = (PHRASE * (n // len(PHRASE) + 1))[:n]
    return text.rstrip(" ")


def _numbered():
    """(running number i, made-up table, number in the table, category) of every fixture row, in order. The
    row master no longer has table numbers; the size basis was measured while it had them (tests/test_large.py
    row_numbers)."""
    out = []
    table = 901
    i = 0
    for cat, count in CATEGORIES:
        left = count
        while left:
            size = min(13, left)
            for no in range(1, size + 1):
                i += 1
                out.append((i, table, no, cat))
            left -= size
            table += 1
    return out


def _row_id(i, table, no):
    # the id is as long as the table-and-number id that the size basis was measured with
    return "fr.%0*d" % (len(str(table)) + len(str(no)) - 1, i)


def row_numbers():
    """row id -> (made-up table, number in the table as a string) of the fixture rows."""
    return {_row_id(i, table, no): (table, str(no)) for i, table, no, _cat in _numbered()}


def make_rows():
    rows = []
    for i, table, no, cat in _numbered():
        state = "active"
        if i % 37 == 0:
            state = "deprecated"
        if i % 157 == 0:
            state = "deleted"
        row = {"id": _row_id(i, table, no), "category": cat,
               "state": state, "label_en": "fixture row %d" % i, "label_ja": "フィクスチャ行 %d" % i,
               "mirror_of": None, "ed4_element": False}
        if cat == "std_functions" and no % 4 == 1:
            row["aspects"] = ["n", "s"]
        rows.append(row)
    # A few mirror rows: row k of a later st_language table mirrors a literal row without aspects.
    lits = [r for r in rows if r["category"] == "literals"]
    sts = [r for r in rows if r["category"] == "st_language"]
    for a, b in zip(sts[:5], lits[:5]):
        a["mirror_of"] = {"row": b["id"]}
    return rows


def make_items(rows):
    on_page = [r for r in rows if r["category"] not in OFF_PAGE and not r["mirror_of"]]
    refs = []
    for r in on_page:
        if r.get("aspects"):
            refs.append([{"row": r["id"], "aspect": "n"}])
            refs.append([{"row": r["id"], "aspect": "s"}])
        else:
            refs.append([{"row": r["id"]}])
    mirrors = [r for r in rows if r["mirror_of"]]
    for m in mirrors:
        for ref in refs:
            if ref[0]["row"] == m["mirror_of"]["row"]:
                ref.append({"row": m["id"]})
    areas = {}
    n = 0
    ref_i = 0
    for page, count in PAGES:
        n_areas = AREAS_PER_PAGE[page]
        for k in range(count):
            n += 1
            area = "%s%02d" % ({"index": "ix", "stdpou": "sp", "oo": "oo"}[page], k % n_areas + 1)
            sec = "%s.s%02d" % (area, (k // n_areas) // ITEMS_PER_SECTION + 1)
            iid = "%s.i%04d" % (sec, n)
            if n % 11 == 0:
                item = {"id": iid, "kind": "behavior", "basis": "implementer_specific",
                        "title": "フィクスチャ挙動 %d" % n, "title_en": "Fixture behaviour %d" % n,
                        "choices": ["wrap", "saturate", "error", "undefined"],
                        "page": page, "section": sec, "rows": []}
            else:
                rr = refs[ref_i] if ref_i < len(refs) else []
                ref_i += 1
                item = {"id": iid, "kind": "feature", "basis": "standard" if rr else "page_interpretation",
                        "title": "フィクスチャ項目 %d の機能" % n, "title_en": "Fixture feature number %d" % n,
                        "criterion": "フィクスチャ項目 %d の機能を宣言して使える。値の範囲も確かめる。" % n,
                        "criterion_en": "The fixture feature number %d can be declared and used, "
                                        "including its value range." % n,
                        "page": page, "section": sec, "group": None, "rows": rr}
            areas.setdefault(area, {"area": area, "title": "フィクスチャ領域 %s" % area,
                                    "title_en": "Fixture area %s" % area, "items": []})["items"].append(item)
    return areas


def make_product(k):
    pid = "demo-p%02d" % k
    return {"id": pid, "vendor": "Fixture Vendor %d" % k, "name": "Fixture PLC Programming Studio %d" % k,
            "short_name": "Fixture %d" % k, "aliases": ["FPS %d" % k], "st_name": "ST",
            "based_on": None, "url": "https://docs.%s.example/manual/index.html" % pid,
            "variants": [{"id": "std", "name": "Standard series"}, {"id": "lite", "name": "Compact series"}],
            "default_variant": "std",
            "versions": [{"id": "V%d.0" % v, "date": "20%02d-0%d" % (18 + v, v)} for v in range(1, 6)]}


def make_sources(pid):
    return {"s1": {"type": "manual", "url": "https://docs.%s.example/manual/reference.html" % pid,
                   "title": "Fixture reference manual", "revision": "2025-04"},
            "s2": {"type": "tested", "version_tested": "V5.0", "method": "Compiled and ran a test program"}}


def make_statement(seq, item, notes):
    with_notes = seq % 100 < NOTES_SHARE_PERCENT
    if item["kind"] == "behavior":
        e = {"value": item["choices"][seq % 4], "src": [{"ref": "s2"}]}
        if with_notes:
            e["notes"] = notes
        return e
    status = ("yes", "yes", "partial", "no", "yes")[seq % 5]
    if seq % 100 >= 100 - ARRAY_SHARE_PERCENT:
        return [{"variants": ["std"], "status": "yes", "version_added": "V1.0",
                 "src": [{"ref": "s1", "loc": "Section %d" % (seq % 40 + 1)}]},
                {"variants": ["lite"], "status": "partial", "notes": notes, "src": [{"ref": "s2"}]}]
    e = {"status": status, "src": [{"ref": "s1", "loc": "Section %d" % (seq % 40 + 1)}]}
    if status == "partial" or with_notes:
        e["notes"] = notes
    if seq % 7 == 0:
        e["version_added"] = "V2.0"
    if seq % 53 == 0:
        e["conditions"] = [{"type": "setting", "value": "Extended mode"}]
    return e


def generate(dest, n_products):
    if os.path.exists(dest):
        shutil.rmtree(dest)
    with open(os.path.join(REPO, "policy", "limits.json"), encoding="utf-8") as f:
        limits = json.load(f)
    notes = max_notes(limits)
    rows = make_rows()
    _write(os.path.join(dest, "spec", "rows.json"), {"edition": "4", "rows": rows})
    areas = make_items(rows)
    for area, doc in sorted(areas.items()):
        _write(os.path.join(dest, "items", area + ".json"), doc)
    hosts = {}
    off_rows = [r["id"] for r in rows if r["category"] in OFF_PAGE]
    for k in range(1, n_products + 1):
        p = make_product(k)
        pid = p["id"]
        _write(os.path.join(dest, "products", pid + ".json"), p)
        hosts[pid] = [{"host": "docs.%s.example" % pid, "path_prefix": "/manual/"}]
        seq = k * 7
        for area, doc in sorted(areas.items()):
            stmts = {}
            for item in doc["items"]:
                seq += 1
                stmts[item["id"]] = make_statement(seq, item, notes)
            _write(os.path.join(dest, "support", pid, area + ".json"),
                   {"product": pid, "area": area, "sources": make_sources(pid), "statements": stmts})
        rstm = {rid: {"status": ("yes", "no", "yes")[i % 3], "src": [{"ref": "s1"}]}
                for i, rid in enumerate(off_rows)}
        _write(os.path.join(dest, "support", pid, "_rows.json"),
               {"product": pid, "sources": {"s1": make_sources(pid)["s1"]}, "rows": rstm})
    os.makedirs(os.path.join(dest, "policy"), exist_ok=True)
    for name in os.listdir(os.path.join(REPO, "policy")):
        # display.json names the repository's products, not the generated ones (their order stays by id)
        if name not in ("source-hosts.json", "display.json"):
            shutil.copyfile(os.path.join(REPO, "policy", name), os.path.join(dest, "policy", name))
    _write(os.path.join(dest, "policy", "source-hosts.json"), {"products": hosts})
    return {"rows": len(rows), "items": sum(len(d["items"]) for d in areas.values()), "products": n_products}


def kind_of(path):
    """Size-limit kind (policy/limits.json dist.page_side_max_bytes) of a measured path."""
    if path == "snapshot/overview.js":
        return "snapshot_overview"
    if path.startswith("snapshot/"):
        return "snapshot_summary" if path.endswith(".summary.js") else "snapshot_section"
    if path.startswith("v1/sections/"):
        return "section"
    if path.startswith("v1/pages/"):
        return "page"
    return "manifest" if path == "v1/manifest.json" else "overview"


def _group(path):
    """Group of a per-section file: v1/sections/<page> or snapshot/<page>; None for single files."""
    k = kind_of(path)
    if k == "section":
        return "v1/sections/" + path.split("/")[2]
    if k == "snapshot_section":
        return "snapshot/" + path.split("/")[1]
    return None


def basis_sizes(sizes):
    """The form recorded in policy/limits.json basis: single files by path; the
    section files and section scripts of each page as count, max, median (lower
    median) and total."""
    out = {}
    groups = {}
    for path, size in sizes.items():
        g = _group(path)
        if g is None:
            out[path] = size
        else:
            groups.setdefault(g, []).append(size)
    for g, vals in groups.items():
        vals.sort()
        out[g + "/count"] = len(vals)
        out[g + "/max"] = vals[-1]
        out[g + "/median"] = vals[(len(vals) - 1) // 2]
        out[g + "/total"] = sum(vals)
    return dict(sorted(out.items()))


def largest_by_kind(sizes):
    out = {}
    for path, size in sizes.items():
        k = kind_of(path)
        out[k] = max(out.get(k, 0), size)
    return out


def download_table(sizes):
    """Bytes a visitor downloads, per page: the snapshot summary script
    (always, deferred), the manifest and the page summary on opening the page;
    plus the largest section file of the page on opening that section. Under
    file: only the snapshot scripts are read."""
    rows = []
    pages = sorted(p[len("v1/pages/"):-5] for p in sizes if p.startswith("v1/pages/"))
    for page in pages:
        sec = sorted(v for p, v in sizes.items() if p.startswith("v1/sections/%s/" % page))
        snap_sec = sorted(v for p, v in sizes.items() if p.startswith("snapshot/%s/" % page))
        summary = sizes["v1/pages/%s.json" % page]
        snap_summary = sizes["snapshot/%s.summary.js" % page]
        open_page = snap_summary + sizes["v1/manifest.json"] + summary
        rows.append({"page": page, "summary_bytes": summary, "sections": len(sec),
                     "largest_section": sec[-1] if sec else 0,
                     "median_section": sec[(len(sec) - 1) // 2] if sec else 0,
                     "open_page": open_page, "open_page_and_largest_section": open_page + (sec[-1] if sec else 0),
                     "file_open_page": snap_summary,
                     "file_open_page_and_largest_section": snap_summary + (snap_sec[-1] if snap_sec else 0)})
    return rows


def measure(work):
    """Generate, build and export snapshots for 7 and 20 products; return sizes."""
    sys.path.insert(0, REPO)
    from tools.compat.build import build
    from tools.compat.snapshot import export_overview, export_snapshot
    result = {}
    for n in (7, 20):
        tree = os.path.join(work, "large%d" % n, "tree")
        info = generate(tree, n)
        out = os.path.join(work, "large%d" % n, "out")
        if os.path.exists(out):
            shutil.rmtree(out)
        sizes = build(tree, tree, out, "0" * 40, "2026-11-18T00:00:00Z", "2026-11-18T00:00:00Z")
        snap = os.path.join(work, "large%d" % n, "snap")
        if os.path.exists(snap):
            shutil.rmtree(snap)
        for path in sorted(sizes):
            if path.startswith("v1/pages/"):
                page = path[len("v1/pages/"):-5]
                for name, size in export_snapshot(out, page, snap).items():
                    sizes["snapshot/" + name] = size
        for name, size in export_overview(out, snap).items():
            sizes["snapshot/" + name] = size
        result[n] ={"info": info, "sizes": sizes, "basis": basis_sizes(sizes),
                     "largest_by_kind": largest_by_kind(sizes), "downloads": download_table(sizes)}
    return result


def generate_on_real_items(dest, n_products):
    """The repository's own spec/ and items/ with n made-up products (make_product) that answer every item:
    feature items as make_statement (a "no" of an item marked restriction also gets the notes, which validate
    asks for), behavior items with one of their choices (or "16" for an item without choices), with the notes in
    the same share. policy/ is the repository's (source-hosts.json for the made-up products, no display.json).
    With the fixture, the basis of the size limits (policy/limits.json basis.real_items_20_products, measure_real):
    each limit is 4 x the larger of the two largest files of its kind."""
    if os.path.exists(dest):
        shutil.rmtree(dest)
    with open(os.path.join(REPO, "policy", "limits.json"), encoding="utf-8") as f:
        limits = json.load(f)
    notes = max_notes(limits)
    for d in ("spec", "items"):
        shutil.copytree(os.path.join(REPO, d), os.path.join(dest, d))
    areas = {}
    for name in sorted(os.listdir(os.path.join(dest, "items"))):
        if name.endswith(".json"):
            with open(os.path.join(dest, "items", name), encoding="utf-8") as f:
                areas[name[:-len(".json")]] = json.load(f)
    hosts = {}
    for k in range(1, n_products + 1):
        p = make_product(k)
        pid = p["id"]
        _write(os.path.join(dest, "products", pid + ".json"), p)
        hosts[pid] = [{"host": "docs.%s.example" % pid, "path_prefix": "/manual/"}]
        seq = k * 7
        for area, doc in sorted(areas.items()):
            stmts = {}
            for item in doc["items"]:
                seq += 1
                if item["kind"] == "behavior":
                    choices = item.get("choices") or ["16"]
                    st = {"value": choices[seq % len(choices)], "src": [{"ref": "s2"}]}
                    if seq % 100 < NOTES_SHARE_PERCENT:
                        st["notes"] = notes
                else:
                    st = make_statement(seq, item, notes)
                    for e in (st if isinstance(st, list) else [st]):
                        if item.get("restriction") and e.get("status") == "no" and "notes" not in e:
                            e["notes"] = notes
                stmts[item["id"]] = st
            _write(os.path.join(dest, "support", pid, area + ".json"),
                   {"product": pid, "area": area, "sources": make_sources(pid), "statements": stmts})
    os.makedirs(os.path.join(dest, "policy"), exist_ok=True)
    for name in os.listdir(os.path.join(REPO, "policy")):
        if name not in ("source-hosts.json", "display.json"):
            shutil.copyfile(os.path.join(REPO, "policy", name), os.path.join(dest, "policy", name))
    _write(os.path.join(dest, "policy", "source-hosts.json"), {"products": hosts})
    return {"items": sum(len(d["items"]) for d in areas.values()), "products": n_products}


def measure_real(work, n=20):
    """Build generate_on_real_items(n) and export its snapshots with every size limit raised 100 times (in the
    copy only), so that every file is written; return {"info", "largest_by_kind", "largest_file"} (the file of
    each largest size). renames (v1/renames.json, renames.js) are not measured, as in measure."""
    sys.path.insert(0, REPO)
    from tools.compat.build import build
    from tools.compat.snapshot import export_overview, export_snapshot
    tree = os.path.join(work, "real%d" % n, "tree")
    info = generate_on_real_items(tree, n)
    lim = os.path.join(tree, "policy", "limits.json")
    with open(lim, encoding="utf-8") as f:
        raised = json.load(f)
    for k in raised["dist"]["page_side_max_bytes"]:
        raised["dist"]["page_side_max_bytes"][k] *= 100
    _write(lim, raised)
    out = os.path.join(work, "real%d" % n, "out")
    snap = os.path.join(work, "real%d" % n, "snap")
    for d in (out, snap):
        if os.path.exists(d):
            shutil.rmtree(d)
    sizes = build(tree, tree, out, "0" * 40, "2026-11-18T00:00:00Z", "2026-11-18T00:00:00Z")
    sizes.pop("v1/renames.json", None)
    for path in sorted(sizes):
        if path.startswith("v1/pages/"):
            for name, size in export_snapshot(out, path[len("v1/pages/"):-5], snap, lim).items():
                sizes["snapshot/" + name] = size
    for name, size in export_overview(out, snap, lim).items():
        sizes["snapshot/" + name] = size
    largest = largest_by_kind(sizes)
    files = {k: sorted(p for p, s in sizes.items() if kind_of(p) == k and s == v)[0] for k, v in largest.items()}
    return {"info": info, "largest_by_kind": largest, "largest_file": files}


def report(result):
    """Markdown tables of the measurement."""
    lines = ["| Products | Page | Summary file | Section files | Largest section | Median section | "
             "Open the page | Open the page + largest section | file: open | file: open + largest section |",
             "|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for n in sorted(result):
        for r in result[n]["downloads"]:
            lines.append("| %d | %s | %s | %d | %s | %s | %s | %s | %s | %s |" % (
                n, r["page"], format(r["summary_bytes"], ","), r["sections"], format(r["largest_section"], ","),
                format(r["median_section"], ","), format(r["open_page"], ","),
                format(r["open_page_and_largest_section"], ","), format(r["file_open_page"], ","),
                format(r["file_open_page_and_largest_section"], ",")))
    lines += ["", "| Kind | Largest, 7 products | Largest, 20 products | Page-side limit (4 x 20) | Build fails above |",
              "|---|---:|---:|---:|---:|"]
    for k in ("manifest", "page", "section", "overview", "snapshot_summary", "snapshot_section", "snapshot_overview"):
        a, b = result[7]["largest_by_kind"][k], result[20]["largest_by_kind"][k]
        lines.append("| `%s` | %s | %s | %s | %s |" % (k, format(a, ","), format(b, ","), format(4 * b, ","),
                                                       format(2 * b, ",")))
    return "\n".join(lines)


def main(argv):
    p = argparse.ArgumentParser()
    p.add_argument("--products", type=int, default=20)
    p.add_argument("--out")
    p.add_argument("--measure", action="store_true")
    p.add_argument("--report", action="store_true", help="with --measure: print Markdown tables")
    p.add_argument("--measure-real", action="store_true",
                   help="the largest file of each kind for --products made-up products on the repository's items")
    a = p.parse_args(argv)
    if a.measure_real:
        result = measure_real(os.path.join(REPO, "tests", ".tmp", "measure"), a.products)
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0
    if a.measure:
        work = os.path.join(REPO, "tests", ".tmp", "measure")
        result = measure(work)
        if a.report:
            print(report(result))
        else:
            print(json.dumps({n: {k: v for k, v in r.items() if k != "sizes"} for n, r in result.items()},
                             indent=2, sort_keys=True))
        return 0
    print(json.dumps(generate(a.out, a.products)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
