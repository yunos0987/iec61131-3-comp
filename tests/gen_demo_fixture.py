"""Demo data on the real items and rows, with fictitious products.

The generator assembles a temporary tree from the real spec/, items/, schema/
and policy/ of this repository and the overlay in tests/fixtures/demo/
(fictitious products demo-*, their source hosts), adds generated statements,
and optionally builds it and exports the site snapshot with the unchanged
tools (python -I -B compat.py validate / build / export-snapshot).

Nothing is written outside the output directory, which must lie inside
tests/ (the validator accepts demo- products only there). products/ and
support/ of the repository are never touched.

Usage (from the repository root):
  python -I -B tests/gen_demo_fixture.py --products 5 --out tests/.tmp/demo5 --build
  python -I -B tests/gen_demo_fixture.py --products 20 --out tests/.tmp/demo20 --build
  python -I -B tests/gen_demo_fixture.py --products 5 --out tests/.tmp/demo5x --build --hostile

Output directory:
  tree/       the assembled tree (validates)
  reviewed/   the owner-reviewed tree given to the build: the tree without some
              statements and with one changed product, so that the build marks
              those as unreviewed
  dist/       build output (v1/), with --build
  snapshot/   export-snapshot output for every page and the overview, plus
              demo-hosts.js (source link hosts of the fictitious products for
              the site; loaded by compat.js only with demo data), with --build
  summary.json  counts of what was generated, and the guaranteed cases (below)
The same arguments give the same bytes (seeded random generator, sorted input,
fixed build times).

Guaranteed cases. The site's browser tests and the owner's guide show examples
that a random draw has only by chance. After the draw the generator forces the
cases below (guarantee_cases). It draws no random numbers for them, so every
other statement keeps the value the draw gives for the same seed and item list.
A drawn statement that already is the case is kept; otherwise the statement of
that product and item is replaced (or added, or for no-value removed). Each
case goes to an item chosen by a rule on the current item list, never by a
fixed id: "the first" means the first item id in sorted order among the items
of the data page (item "page") that meet the condition. For every data page of
spec/pages.json:
  restriction-yes, -no, -partial, -removed (demo-versions): the 1st, 2nd, 3rd
      and 4th restriction item get status yes; no with notes; partial with
      notes; yes with version_added (first version) and version_removed (third
      version, or the last when there are fewer), so the latest version is
      "removed". A page with fewer than four restriction items gets as many of
      the four as fit, in that order.
  split-feature (demo-variants): the first feature item; the first two
      variants answer with different statuses.
  split-behavior (demo-variants): the first behaviour item with two or more
      choices and without a conforming list; the two variants answer with
      different values.
  version-added, version-removed (demo-versions): the first and the second
      feature item without restriction; version_added only (second version),
      and version_added plus version_removed as for restriction-removed.
  conforming-value (demo-versions), nonconforming-value (demo-variants, every
      variant), no-value (demo-sparse: no statement): the first behaviour item
      with a conforming list, if the page has one.
summary.json "guaranteed_cases" lists each placed case (kind, page, section,
item, product, changed = whether the drawn statement was replaced);
"guaranteed_missing" lists each case that no item of a page can take (kind,
page, product, reason), and the generator says so on stderr. The conforming
cases are missing only when no page has a conforming item. The cases apply to
the five named products, so to --products 5, the first five of --products 20,
and --hostile; --no-guarantee leaves the draw as it is (no such keys).
"""

import argparse
import json
import os
import random
import shutil
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OVERLAY = os.path.join(REPO, "tests", "fixtures", "demo")
NAMED = ["demo-full", "demo-mixed", "demo-sparse", "demo-variants", "demo-versions"]
SOURCE_COMMIT = "de300000000000000000000000000000000000de"
GENERATED_AT = "2026-11-18T00:00:00Z"
DATA_UPDATED_AT = "2026-11-17T12:00:00Z"
DEFAULT_SEED = 61131

# Hostile strings for the page-side tests (they pass the display rules; short_name / st_name allow 24 characters).
PAYLOAD = "<img src=x onerror=window.__pwn=1>"
SHORT_PAYLOAD = "<svg onload=__pwn=1>"

NOTES = [
    "デモ用の架空の注記。一部の型でだけ使える。",
    "デモ用の架空の注記。ライブラリを追加すると使える。",
    "デモ用の架空の注記。別の名前で用意されている。",
    "デモ用の架空の注記。設定で有効にしたときだけ使える。",
    "デモ用の架空の注記。宣言はできるが、初期値を書けない。",
]
BEHAVIOR_NOTES = [
    "デモ用の架空の記述。マニュアルに値の表がある。",
    "デモ用の架空の記述。ターゲットにより異なる。",
]
FREE_VALUES = ["32 bytes", "1 ms", "65535", "254 characters", "8 levels", "error at compile time"]
CONDITIONS = [("firmware", "FW 2.0 or later"), ("setting", "Strict mode off"), ("library", "DemoLib 1.2"),
              ("licence", "Runtime licence B"), ("target", "Simulator only")]
LOCS = ["Sec. %d.%d", "Table %d-%d", "p. %d%d"]
# The rows of the SFC steps (no item refers to them): demo-versions has row statements for all of them and for
# no other off-page row.
STEP_ROWS = ("sfc.graphical_step", "sfc.graphical_initial_step", "sfc.text_step", "sfc.text_initial_step",
             "sfc.step_active_flag_x", "sfc.step_flag_x_connected", "sfc.step_elapsed_time_t")

# Per product: share of items with a statement, status mix (yes, partial, no) in percent.
PROFILES = {
    "demo-full": {"cover": 97, "mix": (90, 6, 4)},
    "demo-mixed": {"cover": 85, "mix": (40, 30, 30)},
    "demo-sparse": {"cover": 22, "mix": (70, 20, 10)},
    "demo-variants": {"cover": 78, "mix": (75, 15, 10), "split": 35},
    "demo-versions": {"cover": 82, "mix": (80, 10, 10), "added": 50, "removed": 4},
}


def _load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _write(path, value):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def inside_tests(path):
    tests = os.path.normcase(os.path.realpath(os.path.join(REPO, "tests")))
    here = os.path.normcase(os.path.realpath(path))
    return here.startswith(tests + os.sep)


# ---- products and hosts ---------------------------------------------------------------------------

def extra_product(k):
    pid = "demo-p%02d" % k
    return {"id": pid, "vendor": "Demo Vendor %d" % k, "name": "Demo Studio %d" % k, "short_name": "Demo %d" % k,
            "aliases": [], "st_name": "ST", "based_on": None, "url": None,
            "variants": [{"id": "std", "name": "Standard"}], "default_variant": "std",
            "versions": [{"id": "V1", "date": "2024-01"}, {"id": "V2", "date": "2025-01"}]}


def products_and_hosts(n):
    if n < len(NAMED) or n > 99:
        raise SystemExit("--products must be between %d and 99" % len(NAMED))
    products = [_load(os.path.join(OVERLAY, "products", pid + ".json")) for pid in NAMED]
    hosts = dict(_load(os.path.join(OVERLAY, "source-hosts.json"))["products"])
    for k in range(len(NAMED) + 1, n + 1):
        p = extra_product(k)
        products.append(p)
        hosts[p["id"]] = [{"host": "docs.%s.example" % p["id"], "path_prefix": "/manual/"}]
    return products, hosts


def sources_of(p):
    """Item sources of a product: manual and vendor statement with URLs, tested when it has versions."""
    pid = p["id"]
    if pid == "demo-sparse":
        return {"s1": {"type": "vendor_statement", "url": "https://www.demo-sparse.example/news/2025-01.html",
                       "title": "Demo Vendor C news 2025-01"}}
    first = _load(os.path.join(OVERLAY, "source-hosts.json"))["products"].get(pid)
    host, prefix = ("docs.%s.example" % pid, "/manual/") if first is None else (first[0]["host"],
                                                                                first[0]["path_prefix"])
    manual = {"type": "manual", "url": "https://%s%sreference.html" % (host, prefix),
              "title": "%s reference manual" % p["name"], "revision": "2025-04"}
    if pid == "demo-full":
        manual["url"] = "https://docs.demo-full.example/manual/reference.html?id=12"
    out = {"s1": manual}
    if pid in NAMED:
        www = {"demo-full": "/conformance.html", "demo-mixed": "/st-support.html",
               "demo-variants": "/series/compare.html", "demo-versions": "/release/notes.html"}[pid]
        out["s2"] = {"type": "vendor_statement", "url": "https://www.%s.example%s" % (pid, www),
                     "title": "%s statement of support" % p["vendor"]}
    if p["versions"]:
        out["s3"] = {"type": "tested", "version_tested": p["versions"][-1]["id"],
                     "method": "デモ用の架空の確認。シミュレーターで試験プログラムを動かした。"}
    return out


# ---- statements -----------------------------------------------------------------------------------

def _status(rng, mix):
    x = rng.randrange(100)
    return "yes" if x < mix[0] else "partial" if x < mix[0] + mix[1] else "no"


def _src(rng, sources):
    keys = sorted(sources)
    k = keys[rng.randrange(len(keys))]
    ref = {"ref": k}
    if sources[k]["type"] != "tested" and rng.randrange(3) == 0:
        fmt = LOCS[rng.randrange(len(LOCS))]
        ref["loc"] = fmt % (rng.randrange(1, 20), rng.randrange(1, 9))
    return [ref]


def _feature_entry(rng, status, sources, extra_notes, restriction=False):
    e = {"status": status, "src": _src(rng, sources)}
    if status == "partial" or rng.randrange(100) < extra_notes:
        e["notes"] = NOTES[rng.randrange(len(NOTES))]
    if status != "yes" and rng.randrange(8) == 0:
        e["alt_name"] = "DEMO_ALT_%d" % rng.randrange(1, 99)
    if rng.randrange(100) < 3:
        t, v = CONDITIONS[rng.randrange(len(CONDITIONS))]
        e["conditions"] = [{"type": t, "value": v}]
    if restriction and status == "no" and "notes" not in e:
        e["notes"] = NOTES[0]          # a no on an item marked restriction needs notes (no extra random draw)
    return e


def _behavior_entry(rng, item, sources):
    choices = item.get("choices")
    if choices:
        e = {"value": choices[rng.randrange(len(choices))], "src": _src(rng, sources)}
        if rng.randrange(5) == 0:
            e["notes"] = BEHAVIOR_NOTES[rng.randrange(len(BEHAVIOR_NOTES))]
            if e["value"] == "other":      # the other way to say that no choice fits: notes without value (no draw)
                del e["value"]
        return e
    if rng.randrange(2) == 0:
        return {"value": FREE_VALUES[rng.randrange(len(FREE_VALUES))], "src": _src(rng, sources)}
    return {"notes": BEHAVIOR_NOTES[rng.randrange(len(BEHAVIOR_NOTES))], "src": _src(rng, sources)}


def statement(rng, p, item, sources):
    pid = p["id"]
    prof = PROFILES[pid] if pid in PROFILES else {"cover": 50 + (int(pid[-2:]) * 7) % 41, "mix": (70, 15, 15)}
    if rng.randrange(100) >= prof["cover"]:
        return None
    variants = [v["id"] for v in p["variants"]]
    if item["kind"] == "behavior":
        if "split" in prof and len(variants) > 1 and rng.randrange(100) < prof["split"] and item.get("choices") \
                and len(item["choices"]) > 1:
            a, b = rng.sample(item["choices"], 2)
            return [{"variants": [variants[0]], "value": a, "src": _src(rng, sources)},
                    {"variants": [variants[1]], "value": b, "src": _src(rng, sources)}]
        return _behavior_entry(rng, item, sources)
    status = _status(rng, prof["mix"])
    extra_notes = 10 if pid in NAMED else 5
    restr = bool(item.get("restriction"))
    if "split" in prof and len(variants) > 1 and rng.randrange(100) < prof["split"]:
        other = [s for s in ("yes", "partial", "no") if s != status][rng.randrange(2)]
        return [dict(_feature_entry(rng, status, sources, extra_notes, restr), variants=[variants[0]]),
                dict(_feature_entry(rng, other, sources, extra_notes, restr), variants=[variants[1]])]
    e = _feature_entry(rng, status, sources, extra_notes, restr)
    versions = [v["id"] for v in p["versions"]]
    if "added" in prof and versions and rng.randrange(100) < prof["added"]:
        i = rng.randrange(len(versions))
        e["version_added"] = ("≤" if i == 0 and rng.randrange(2) == 0 else "") + versions[i]
    if "removed" in prof and status == "yes" and len(versions) >= 3 and rng.randrange(100) < prof["removed"]:
        e["version_added"] = versions[0]
        e["version_removed"] = versions[2]
        e["notes"] = "デモ用の架空の注記。%s で削除された。" % versions[2]
    return e


def row_statements(rng, p, rows, item_rows, off_page, conflicts, row_sources):
    """Row statements (support/<p>/_rows.json) of a product."""
    pid = p["id"]
    out = {}
    if pid == "demo-sparse":
        return out
    for r in rows:
        rid = r["id"]
        if r["category"] in off_page:
            take = {"demo-full": 100, "demo-mixed": 70, "demo-variants": 50,
                    "demo-versions": 100 if rid in STEP_ROWS else 0}.get(pid, 30)
        elif rid not in item_rows and pid == "demo-full":
            take = 100
        else:
            continue
        if rng.randrange(100) >= take:
            continue
        status = _status(rng, (85, 10, 5) if pid == "demo-full" else (50, 25, 25))
        e = {"status": status, "src": [{"ref": "s1"}]}
        if status == "partial":
            e["notes"] = NOTES[rng.randrange(len(NOTES))]
        out[rid] = e
    for rid, status in conflicts.get(pid, []):
        e = {"status": status, "src": [{"ref": "s1"}]}
        if status == "partial":
            e["notes"] = NOTES[0]
        out[rid] = e
    return {"product": pid, "sources": row_sources, "rows": dict(sorted(out.items()))} if out else out


# ---- guaranteed cases (module docstring) ----------------------------------------------------------

REMOVED_NOTE = "デモ用の架空の注記。%s で削除された。"


def _removed_range(versions):
    """version_added and version_removed of a removed-version case: the first and the third version (the last
    when there are fewer than three); None when the product has fewer than two versions."""
    if len(versions) < 2:
        return None
    return versions[0], versions[min(2, len(versions) - 1)]


def _vidx(versions, v):
    v = v[1:] if isinstance(v, str) and v.startswith("≤") else v
    return versions.index(v) if v in versions else None


def _is_removed(s, versions):
    if not isinstance(s, dict) or s.get("status") != "yes" or "version_removed" not in s:
        return False
    r = _vidx(versions, s["version_removed"])
    a = _vidx(versions, s["version_added"]) if "version_added" in s else -1
    return r is not None and a is not None and r > a


def _single(s, status, notes=False):
    return isinstance(s, dict) and s.get("status") == status and "version_removed" not in s \
        and (not notes or isinstance(s.get("notes"), str))


def _split_differs(s, variants, field):
    """A statement of two entries, one for each of the first two variants, whose field differs."""
    if not isinstance(s, list) or len(s) != 2:
        return False
    by = {}
    for e in s:
        for v in e.get("variants", []):
            by[v] = e.get(field)
    a, b = by.get(variants[0]), by.get(variants[1])
    return isinstance(a, str) and isinstance(b, str) and a != b


def _case_rules(p, src):
    """kind -> (item condition, test of a drawn statement, forced statement) for product p; None when the
    product cannot take the kind (too few versions or variants)."""
    versions = [v["id"] for v in p["versions"]]
    variants = [v["id"] for v in p["variants"]]
    rr = _removed_range(versions)
    restr = lambda it: it["kind"] == "feature" and bool(it.get("restriction"))
    plain = lambda it: it["kind"] == "feature" and not it.get("restriction")
    conf = lambda it: it["kind"] == "behavior" and bool(it.get("conforming")) and bool(it.get("choices"))

    def removed(_it):
        return {"status": "yes", "src": [dict(src)], "version_added": rr[0], "version_removed": rr[1],
                "notes": REMOVED_NOTE % rr[1]}

    def nonconforming(it):
        other = [c for c in it["choices"] if c not in it["conforming"]]
        return {"value": other[0], "src": [dict(src)]} if other else None

    def split_feature(_it):
        return [{"variants": [variants[0]], "status": "yes", "src": [dict(src)]},
                {"variants": [variants[1]], "status": "no", "src": [dict(src)], "notes": NOTES[0]}]

    def split_behavior(it):
        return [{"variants": [variants[0]], "value": it["choices"][0], "src": [dict(src)]},
                {"variants": [variants[1]], "value": it["choices"][1], "src": [dict(src)]}]

    rules = {
        "restriction-yes": (restr, lambda s, it: _single(s, "yes"),
                            lambda it: {"status": "yes", "src": [dict(src)]}),
        "restriction-no": (restr, lambda s, it: _single(s, "no", True),
                           lambda it: {"status": "no", "src": [dict(src)], "notes": NOTES[0]}),
        "restriction-partial": (restr, lambda s, it: _single(s, "partial", True),
                                lambda it: {"status": "partial", "src": [dict(src)], "notes": NOTES[0]}),
        "restriction-removed": (restr, lambda s, it: _is_removed(s, versions), removed),
        "version-added": (plain, lambda s, it: isinstance(s, dict) and "version_added" in s
                          and "version_removed" not in s and _vidx(versions, s["version_added"]) is not None,
                          lambda it: {"status": "yes", "src": [dict(src)], "version_added": versions[1]}),
        "version-removed": (plain, lambda s, it: _is_removed(s, versions), removed),
        "split-feature": (lambda it: it["kind"] == "feature", lambda s, it: _split_differs(s, variants, "status"),
                          split_feature),
        "split-behavior": (lambda it: it["kind"] == "behavior" and len(it.get("choices") or []) >= 2
                           and not it.get("conforming"), lambda s, it: _split_differs(s, variants, "value"),
                           split_behavior),
        "conforming-value": (conf, lambda s, it: isinstance(s, dict) and s.get("value") in it["conforming"],
                             lambda it: {"value": it["conforming"][0], "src": [dict(src)]}),
        "nonconforming-value": (conf, lambda s, it: isinstance(s, dict) and isinstance(s.get("value"), str)
                                and s["value"] not in it["conforming"], nonconforming),
        "no-value": (conf, lambda s, it: s is None, lambda it: None),
    }
    if rr is None:
        for k in ("restriction-removed", "version-added", "version-removed"):
            rules[k] = None
    if len(variants) < 2:
        rules["split-feature"] = rules["split-behavior"] = None
    return rules


# (kinds, product, position among the items that meet the condition) per data page; the conforming kinds
# only on pages with a conforming item.
CASES = [
    ("restriction-yes", "demo-versions", 0), ("restriction-no", "demo-versions", 1),
    ("restriction-partial", "demo-versions", 2), ("restriction-removed", "demo-versions", 3),
    ("split-feature", "demo-variants", 0), ("split-behavior", "demo-variants", 0),
    ("version-added", "demo-versions", 0), ("version-removed", "demo-versions", 1),
    ("conforming-value", "demo-versions", 0), ("nonconforming-value", "demo-variants", 0),
    ("no-value", "demo-sparse", 0),
]
CONFORMING_KINDS = ("conforming-value", "nonconforming-value", "no-value")


def guarantee_cases(stmts, products, areas, pages):
    """Force the guaranteed cases into stmts (pid -> area -> {item id: statement}); no random numbers.
    Returns (placed, missing) for summary.json."""
    by_pid = {p["id"]: p for p in products}
    area_of, order = {}, {}
    for doc in areas:
        order[doc["area"]] = [it["id"] for it in doc["items"]]
        for it in doc["items"]:
            area_of[it["id"]] = doc["area"]
    items = sorted((it for doc in areas for it in doc["items"]), key=lambda it: it["id"])
    placed, missing = [], []
    conforming_placed = False
    for page in pages:
        on_page = [it for it in items if it.get("page") == page]
        has_conforming = any(it["kind"] == "behavior" and it.get("conforming") for it in on_page)
        for kind, pid, pos in CASES:
            if kind in CONFORMING_KINDS and not has_conforming:
                continue
            p = by_pid.get(pid)
            rule = _case_rules(p, {"ref": "s1"}).get(kind) if p is not None else None
            if rule is None:
                missing.append({"kind": kind, "page": page, "product": pid,
                                "reason": "product %s missing or without the versions / variants needed" % pid})
                continue
            cond, test, make = rule
            cands = [it for it in on_page if cond(it)]
            if len(cands) <= pos:
                missing.append({"kind": kind, "page": page, "product": pid,
                                "reason": "%d item(s) on the page meet the condition, position %d needed"
                                          % (len(cands), pos + 1)})
                continue
            it = cands[pos]
            iid, area = it["id"], area_of[it["id"]]
            cur = stmts[pid].get(area, {}).get(iid)
            changed = False
            if not test(cur, it):
                new = make(it)
                if new is None and kind != "no-value":
                    missing.append({"kind": kind, "page": page, "product": pid,
                                    "reason": "item %s has no value for the case" % iid})
                    continue
                st = dict(stmts[pid].get(area, {}))
                if new is None:
                    del st[iid]
                else:
                    st[iid] = new
                st = {k: st[k] for k in order[area] if k in st}       # item order of the area file, as drawn
                if st:
                    stmts[pid][area] = st                           # the files are written in sorted area order
                else:
                    del stmts[pid][area]
                changed = True
            if kind in CONFORMING_KINDS:
                conforming_placed = True
            placed.append({"kind": kind, "page": page, "section": it["section"], "item": iid, "product": pid,
                           "changed": changed})
    if not conforming_placed:
        for kind, pid, _pos in CASES:
            if kind in CONFORMING_KINDS:
                missing.append({"kind": kind, "page": None, "product": pid,
                                "reason": "no data page has a behaviour item with a conforming list"})
    for m in missing:
        sys.stderr.write("gen_demo_fixture: guaranteed case not placed: %s on page %s (%s): %s\n"
                         % (m["kind"], m["page"], m["product"], m["reason"]))
    return placed, missing


# ---- hostile strings ------------------------------------------------------------------------------

DISPLAY_KEYS = {"vendor", "name", "st_name", "title", "title_en", "criterion", "criterion_en", "notes", "alt_name",
                "loc", "revision", "method", "label_en", "label_ja"}


def hostile(value, key=None, free_value=False):
    """Every free string field set to the hostile strings (ids, URLs and enumerations unchanged)."""
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if k == "conditions" and isinstance(v, list):
                out[k] = [dict(c, value=PAYLOAD) for c in v]
            elif k == "aliases" and isinstance(v, list):
                out[k] = [PAYLOAD] + ["%s %d" % (PAYLOAD, i) for i in range(1, len(v))]
            elif k == "variants" and isinstance(v, list) and v and isinstance(v[0], dict):
                out[k] = [dict(x, name=PAYLOAD) for x in v]
            elif k == "short_name":
                out[k] = SHORT_PAYLOAD
            elif k == "st_name" and v is not None:
                out[k] = SHORT_PAYLOAD
            elif k == "value" and free_value and isinstance(v, str):
                out[k] = PAYLOAD
            else:
                out[k] = hostile(v, k, free_value)
        return out
    if isinstance(value, list):
        return [hostile(v, key, free_value) for v in value]
    if isinstance(value, str) and key in DISPLAY_KEYS:
        return PAYLOAD
    return value


# ---- assembling -----------------------------------------------------------------------------------

def generate(out, n_products, seed=DEFAULT_SEED, hostile_strings=False, guarantee=True):
    if not inside_tests(out):
        raise SystemExit("refusing: --out must lie inside %s" % os.path.join(REPO, "tests"))
    if os.path.exists(out):
        shutil.rmtree(out)
    tree = os.path.join(out, "tree")
    for d in ("spec", "items", "schema", "policy"):
        shutil.copytree(os.path.join(REPO, d), os.path.join(tree, d))
    # policy/display.json names the repository's products, not the demo products: the demo tree has none
    # (its products arrays are sorted by id, docs/dist-v1.md "Order of the products")
    disp = os.path.join(tree, "policy", "display.json")
    if os.path.exists(disp):
        os.remove(disp)
    # One generator per product and purpose (a str seed is hashed with SHA-512, not with the
    # per-process hash), so the five named products are the same for every --products value.
    def rng_of(pid, purpose):
        return random.Random("%d/%s/%s" % (seed, pid, purpose))

    products, hosts = products_and_hosts(n_products)
    _write(os.path.join(tree, "policy", "source-hosts.json"), {"products": hosts})
    rows = _load(os.path.join(tree, "spec", "rows.json"))["rows"]
    off_page = set(_load(os.path.join(tree, "policy", "compliance.json"))["off_page_categories"])
    areas = []
    for name in sorted(os.listdir(os.path.join(tree, "items"))):
        if name.endswith(".json"):
            areas.append(_load(os.path.join(tree, "items", name)))
    refs = {}
    for doc in areas:
        for it in doc["items"]:
            for r in it["rows"]:
                refs.setdefault(r["row"], set()).add((it["id"], "aspect" in r))
    item_rows = set(refs)

    stmts = {}  # pid -> area -> {item id: statement}
    counts = {}
    for p in products:
        pid = p["id"]
        sources = sources_of(p)
        rng = rng_of(pid, "items")
        per_area = {}
        n = 0
        for doc in areas:
            st = {}
            for it in doc["items"]:
                s = statement(rng, p, it, sources)
                if s is not None:
                    st[it["id"]] = s
            if st:
                per_area[doc["area"]] = st
                n += len(st)
        stmts[pid] = per_area
        counts[pid] = {"item_statements": n}

    # Guaranteed cases (module docstring): after the draw, before the conflicts and the reviewed tree use stmts.
    guaranteed = None
    if guarantee:
        pages = [pg["id"] for pg in _load(os.path.join(tree, "spec", "pages.json"))["pages"]]
        guaranteed = guarantee_cases(stmts, products, areas, pages)
        for pid in stmts:
            counts[pid] = {"item_statements": sum(len(st) for st in stmts[pid].values())}

    # Conflicts (row statement against items, tests/test_derive.py D15: the item answer decides the row, no mark):
    # a row referred to by exactly one item without aspect, the item stated "yes" by the product, and a row
    # statement that says otherwise.
    row_by_id = {r["id"]: r for r in rows}
    single = {}
    for rid, users in sorted(refs.items()):
        r = row_by_id[rid]
        if len(users) == 1 and not next(iter(users))[1] and not r.get("mirror_of") and not r.get("aspects") \
                and r["category"] not in off_page:
            single[next(iter(users))[0]] = rid
    conflicts = {}
    for pid, want, status in (("demo-mixed", 2, "no"), ("demo-full", 1, "partial")):
        found = []
        for area in sorted(stmts[pid]):
            for iid, s in stmts[pid][area].items():
                if iid in single and isinstance(s, dict) and s.get("status") == "yes" and "version_removed" not in s:
                    found.append((single[iid], status))
        conflicts[pid] = found[:want]

    for p in products:
        pid = p["id"]
        sources = sources_of(p)
        _write(os.path.join(tree, "products", pid + ".json"), p)
        for area in sorted(stmts[pid]):
            _write(os.path.join(tree, "support", pid, area + ".json"),
                   {"product": pid, "area": area, "sources": sources, "statements": stmts[pid][area]})
        row_src = {"s1": {"type": "vendor_statement",
                          "url": sources["s2"]["url"] if "s2" in sources else sources["s1"]["url"],
                          "title": "%s conformity list" % p["vendor"]}}
        rs = row_statements(rng_of(pid, "rows"), p, rows, item_rows, off_page, conflicts, row_src)
        if rs:
            _write(os.path.join(tree, "support", pid, "_rows.json"), rs)
        counts[pid]["row_statements"] = len(rs["rows"]) if rs else 0

    if hostile_strings:
        _hostile_tree(tree)

    # Reviewed tree: the same tree without some statements and with one product changed.
    reviewed = os.path.join(out, "reviewed")
    shutil.copytree(tree, reviewed)
    unreviewed = _make_reviewed(reviewed, stmts, conflicts, item_rows)
    summary = {"products": [p["id"] for p in products], "counts": counts,
               "conflict_rows": {k: [r for r, _ in v] for k, v in conflicts.items()},
               "unreviewed": unreviewed, "seed": seed, "hostile": hostile_strings}
    if guaranteed is not None:
        summary["guaranteed_cases"], summary["guaranteed_missing"] = guaranteed
    _write(os.path.join(out, "summary.json"), summary)
    _write_demo_hosts(os.path.join(out, "demo-hosts.json"), hosts)
    return summary


def _hostile_tree(tree):
    choice_items = set()
    for name in sorted(os.listdir(os.path.join(tree, "items"))):
        path = os.path.join(tree, "items", name)
        doc = _load(path)
        for it in doc["items"]:
            if it.get("choices"):
                choice_items.add(it["id"])
        _write(path, hostile(doc))
    path = os.path.join(tree, "spec", "rows.json")
    _write(path, hostile(_load(path)))
    for base, _dirs, files in os.walk(os.path.join(tree, "products")):
        for name in sorted(files):
            _write(os.path.join(base, name), hostile(_load(os.path.join(base, name))))
    sdir = os.path.join(tree, "support")
    for pid in sorted(os.listdir(sdir)):
        for name in sorted(os.listdir(os.path.join(sdir, pid))):
            path = os.path.join(sdir, pid, name)
            doc = _load(path)
            if name == "_rows.json":
                _write(path, hostile(doc))
                continue
            st = doc["statements"]
            doc = dict(hostile({k: v for k, v in doc.items() if k != "statements"}),
                       statements={iid: hostile(s, free_value=iid not in choice_items) for iid, s in st.items()})
            _write(path, doc)


def _make_reviewed(reviewed, stmts, conflicts, item_rows=()):
    """Remove from the reviewed tree: two support files of demo-mixed, five statements of demo-full,
    the conflict row statements of demo-mixed and its first row statement of a row that no item refers to
    (nobody can answer that row, so its row statement gives the row state and the overview marks it
    unreviewed; the conflict rows follow their item answers); change the aliases of demo-sparse."""
    out = {"files_removed": [], "statements_removed": [], "row_statements_removed": [], "products_changed": []}
    for area in sorted(stmts["demo-mixed"])[:2]:
        os.remove(os.path.join(reviewed, "support", "demo-mixed", area + ".json"))
        out["files_removed"].append("support/demo-mixed/%s.json" % area)
    area = sorted(stmts["demo-full"])[0]
    path = os.path.join(reviewed, "support", "demo-full", area + ".json")
    doc = _load(path)
    for iid in list(doc["statements"])[:5]:
        del doc["statements"][iid]
        out["statements_removed"].append(iid)
    _write(path, doc)
    path = os.path.join(reviewed, "support", "demo-mixed", "_rows.json")
    if os.path.exists(path):
        doc = _load(path)
        for rid, _ in conflicts.get("demo-mixed", []):
            if rid in doc["rows"]:
                del doc["rows"][rid]
                out["row_statements_removed"].append(rid)
        unanswerable = [rid for rid in sorted(doc["rows"]) if rid not in item_rows]
        if unanswerable:
            del doc["rows"][unanswerable[0]]
            out["row_statements_removed"].append(unanswerable[0])
        _write(path, doc)
    path = os.path.join(reviewed, "products", "demo-sparse.json")
    doc = _load(path)
    doc["aliases"] = []
    _write(path, doc)
    out["products_changed"].append("demo-sparse")
    return out


def _write_demo_hosts(path, hosts):
    _write(path, {"format_version": 1, "products": {k: hosts[k] for k in sorted(hosts)}})


def demo_hosts_script(hosts_doc):
    """compat/snapshot/v1/demo-hosts.js: one assignment, the same serialisation as export-snapshot."""
    body = json.dumps(hosts_doc, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
    return "globalThis.iecCompatDemoHosts = %s;\n" % body


# ---- build and export with the unchanged tools ----------------------------------------------------

def _cli(args):
    r = subprocess.run([sys.executable, "-I", "-B", os.path.join(REPO, "compat.py")] + args, cwd=REPO,
                       capture_output=True, text=True, encoding="utf-8")
    if r.returncode != 0:
        sys.stderr.write("FAILED: compat.py %s\n%s%s" % (" ".join(args), r.stdout, r.stderr))
        raise SystemExit(1)
    return r.stdout


def build_and_export(out):
    tree, reviewed = os.path.join(out, "tree"), os.path.join(out, "reviewed")
    dist, snap = os.path.join(out, "dist"), os.path.join(out, "snapshot")
    _cli(["validate", tree])
    _cli(["build", "--tree", tree, "--reviewed-tree", reviewed, "--out", dist, "--source-commit", SOURCE_COMMIT,
          "--generated-at", GENERATED_AT, "--data-updated-at", DATA_UPDATED_AT])
    os.makedirs(snap)
    pages = sorted(n[:-5] for n in os.listdir(os.path.join(dist, "v1", "pages")) if n.endswith(".json"))
    for page in pages:
        _cli(["export-snapshot", "--dist", dist, "--page", page, "--out", snap])
    _cli(["export-snapshot", "--dist", dist, "--overview", "--out", snap])
    with open(os.path.join(out, "demo-hosts.json"), encoding="utf-8") as f:
        hosts_doc = json.load(f)
    with open(os.path.join(snap, "demo-hosts.js"), "w", encoding="ascii", newline="\n") as f:
        f.write(demo_hosts_script(hosts_doc))
    return pages


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--products", type=int, default=5)
    ap.add_argument("--out", required=True)
    ap.add_argument("--seed", type=int, default=DEFAULT_SEED)
    ap.add_argument("--hostile", action="store_true", help="set every free string field to the hostile strings")
    ap.add_argument("--build", action="store_true", help="validate, build and export the snapshot")
    ap.add_argument("--no-guarantee", action="store_true",
                    help="do not force the guaranteed cases (the random draw only; for comparisons)")
    a = ap.parse_args(argv)
    out = os.path.abspath(a.out)
    summary = generate(out, a.products, a.seed, a.hostile, guarantee=not a.no_guarantee)
    if a.build:
        summary["pages"] = build_and_export(out)
    print(json.dumps(summary, ensure_ascii=True, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
