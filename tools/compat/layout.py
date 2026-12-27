"""Names of the published files and of the snapshot scripts (docs/dist-v1.md).

One place for the path and name rules shared by build, manifest-urls and
export-snapshot. Every check uses fullmatch: "$" in a Python pattern also
matches before a final newline, so match() would accept "index\\n".

  v1/pages/<page>.json                 page summary
  v1/sections/<page>/<key>.json        detail of one section key
  v1/overview.json, v1/renames.json    overview data, rename history for old links
  <page>.summary.js                    snapshot of the page summary
  <page>/<key>.js                      snapshot of one section
  overview.js, renames.js              snapshots of the two files above

Section keys are checked identifiers (lower-case letters, digits, "_",
segments joined by "."), so a key can neither leave its directory nor change
the file type. Two further limits keep every file name writable on every
platform: the key is at most SECTION_KEY_MAX_CHARS characters, and its first
segment is not a reserved device name of Windows (con, nul, com1 ...).
The build fails with build-section-name-unusable otherwise.
"""

import re

PAGE_RE = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
SECTION_KEY_RE = re.compile(r"^[a-z][a-z0-9_]{0,31}(?:\.[a-z0-9_]{1,32}){0,7}$")
SECTION_KEY_MAX_CHARS = 120
RESERVED_NAMES = frozenset(["con", "prn", "aux", "nul"] + ["com%d" % i for i in range(10)]
                           + ["lpt%d" % i for i in range(10)])
PAGE_PATH_RE = re.compile(r"^v1/pages/([a-z][a-z0-9_]{0,31})\.json$")
SECTION_PATH_RE = re.compile(r"^v1/sections/([a-z][a-z0-9_]{0,31})/"
                             r"([a-z][a-z0-9_]{0,31}(?:\.[a-z0-9_]{1,32}){0,7})\.json$")
# Global names: iecCompatV1_<page>_summary and iecCompatV1_<page>$<key with "." as "$">.
# Page ids and keys never contain "$", so the first "$" separates page and key
# and no section name equals a summary name.
SUMMARY_GLOBAL_RE = re.compile(r"^iecCompatV1_[a-z][a-z0-9_]{0,31}_summary$")
SECTION_GLOBAL_RE = re.compile(r"^iecCompatV1_[a-z][a-z0-9_]{0,31}\$[a-z][a-z0-9_]{0,31}(?:\$[a-z0-9_]{1,32}){0,7}$")
# The overview script: overview.js assigns iecCompatV1_overview. It cannot equal a
# summary name (no "_summary" suffix) or a section name (no "$"); a page id "overview" gives
# overview.summary.js and overview/, which do not clash with overview.js.
OVERVIEW_GLOBAL_RE = re.compile(r"^iecCompatV1_overview$")
OVERVIEW_GLOBAL = "iecCompatV1_overview"
OVERVIEW_SCRIPT = "overview.js"
OVERVIEW_PATH = "v1/overview.json"
# The rename history for old links (docs/dist-v1.md "v1/renames.json"): renames.js assigns
# iecCompatV1_renames, by the same argument distinct from every other name; a page id "renames" gives
# renames.summary.js and renames/.
RENAMES_GLOBAL_RE = re.compile(r"^iecCompatV1_renames$")
RENAMES_GLOBAL = "iecCompatV1_renames"
RENAMES_SCRIPT = "renames.js"
RENAMES_PATH = "v1/renames.json"


def page_ok(page):
    return isinstance(page, str) and PAGE_RE.fullmatch(page) is not None


def section_key_ok(key):
    """The key matches the section key pattern of the schema."""
    return isinstance(key, str) and SECTION_KEY_RE.fullmatch(key) is not None


def section_name_usable(key):
    """The key can be used as a file name on every platform."""
    return (section_key_ok(key) and len(key) <= SECTION_KEY_MAX_CHARS
            and key.split(".", 1)[0] not in RESERVED_NAMES)


def page_path(page):
    return "v1/pages/%s.json" % page


def section_path(page, key):
    return "v1/sections/%s/%s.json" % (page, key)


def parse_section_path(path):
    """(page, key) of a section path, or None when the path is not one."""
    m = SECTION_PATH_RE.fullmatch(path) if isinstance(path, str) else None
    if m is None or not section_name_usable(m.group(2)):
        return None
    return m.group(1), m.group(2)


def summary_global(page):
    return "iecCompatV1_%s_summary" % page


def section_global(page, key):
    return "iecCompatV1_%s$%s" % (page, key.replace(".", "$"))


def summary_script(page):
    return "%s.summary.js" % page


def section_script(page, key):
    return "%s/%s.js" % (page, key)


def product_order(product_ids, display=None):
    """Display order of the products: the order of every products array of the published files.

    display: the content of policy/display.json, or None when the tree has no such file (then the order is by
    id, as before the file existed). Order: the ids of product_order.first as written, then every product named
    in neither list sorted by id (for example a product added later, until the owner places it), then the ids of
    product_order.last as written. Ids that are not products are skipped; an id named twice counts where it is
    named first (the validator reports both cases: product-order-unknown-id, product-order-duplicate).
    """
    ids = sorted(product_ids)
    if not display:
        return ids
    known = set(ids)
    po = display.get("product_order") or {}
    placed = []
    seen = set()
    for pid in list(po.get("first") or []) + list(po.get("last") or []):
        if pid in known and pid not in seen:
            placed.append(pid)
            seen.add(pid)
    n_first = len([p for p in dict.fromkeys(po.get("first") or []) if p in known])
    return placed[:n_first] + [p for p in ids if p not in seen] + placed[n_first:]
