"""Snapshot script files for the site (docs/dist-v1.md "Snapshot files").

export_overview and export_renames write overview.js and renames.js, one
assignment of the whole build file each. For one page (export_snapshot),
these files are written:
  <page>.summary.js   what the closed details elements need (load with defer)
  <page>/<key>.js     one file per section key: the section file of the build
                      (loaded when that details is first opened under file:,
                      or when the published files cannot be fetched)
Each file is exactly one assignment statement:
  globalThis.<name> = <json.dumps(payload, ensure_ascii=True, allow_nan=False)>;
followed by a newline. Nothing else is concatenated into the file. The global
names are iecCompatV1_<page>_summary and iecCompatV1_<page>$<key with "." as
"$"> (tools/compat/layout.py); the page id and the key are checked with
fullmatch before they are used in a name or a path.

Export from a build of the owner-reviewed tree (build --tree R --reviewed-tree R)
so that the snapshot carries reviewed content; the snapshot records the
source_commit and generated_at of that build's manifest.

The section scripts of a page are written into <out>/.<page>-new-<pid> and
that directory then replaces <out>/<page>, so scripts of removed section keys
do not stay behind; the summary script is replaced last. Nothing is written
when a check fails.
"""

import hashlib
import os
import shutil

from . import TOOL_ROOT, layout
from .errors import Finding
from .jsonio import JsonError, dumps_ascii, loads_bytes, read_json, write_text

_READ_LIMITS = {"max_file_bytes": 268435456, "max_depth": 64, "max_number_chars": 32}


def _object(value, rel):
    """value when it is a JSON object (every file read here is one: the build files, the manifest and
    policy/limits.json); otherwise SnapshotError schema-type naming rel (for example a file that holds only null),
    never a default or a traceback."""
    if not isinstance(value, dict):
        raise SnapshotError([Finding(rel, "", "schema-type")])
    return value


def script_text(name, payload):
    """The whole content of a snapshot file."""
    if not (layout.SUMMARY_GLOBAL_RE.fullmatch(name) or layout.SECTION_GLOBAL_RE.fullmatch(name)
            or layout.OVERVIEW_GLOBAL_RE.fullmatch(name) or layout.RENAMES_GLOBAL_RE.fullmatch(name)):
        raise ValueError("bad global name")
    return "globalThis.%s = %s;\n" % (name, dumps_ascii(payload))


def payloads(page_summary, sections, manifest):
    """(summary payload, {key: section payload}) for one page.

    page_summary: content of v1/pages/<page>.json; sections: {key: content of
    v1/sections/<page>/<key>.json}; manifest: content of v1/manifest.json or {}.
    """
    page = page_summary["page"]
    meta = {"source_commit": manifest.get("source_commit"), "generated_at": manifest.get("generated_at")}
    summary = dict({"format_version": 1, "kind": "summary", "page": page}, **meta)
    summary["products"] = [{"id": p["id"], "short_name": p["short_name"], "default_variant": p["default_variant"],
                            "unreviewed": p["unreviewed"]} for p in page_summary["products"]]
    summary["sections"] = {k: {"item_count": v["item_count"], "feature_count": v["feature_count"]}
                           for k, v in page_summary["sections"].items()}
    for k, v in page_summary["sections"].items():
        if "shown_count" in v:              # optional in the format
            summary["sections"][k]["shown_count"] = v["shown_count"]
    summary["summary"] = page_summary["summary"]
    out = {}
    for key, data in sections.items():
        p = dict({"format_version": 1, "kind": "section", "page": page, "section": key}, **meta)
        p["section_data"] = data
        out[key] = p
    return summary, out


def _read_sections(dist_dir, page, page_summary):
    """{key: section content}, checked against the listing of the page summary."""
    listing = page_summary.get("sections") if isinstance(page_summary, dict) else None
    if not isinstance(listing, dict) or page_summary.get("page") != page:
        raise SnapshotError([Finding(layout.page_path(page), "", "snapshot-bad-value")])
    out = {}
    for key, rec in listing.items():
        path = rec.get("path") if isinstance(rec, dict) else None
        if not layout.section_name_usable(key) or path != layout.section_path(page, key):
            raise SnapshotError([Finding(layout.page_path(page), "/sections", "snapshot-bad-value")])
        p = os.path.join(dist_dir, *path.split("/"))
        if not os.path.isfile(p) or os.path.islink(p):
            raise SnapshotError([Finding(path, "", "snapshot-section-missing")])
        with open(p, "rb") as f:
            data = f.read(_READ_LIMITS["max_file_bytes"] + 1)
        if len(data) != rec.get("bytes") or hashlib.sha256(data).hexdigest() != rec.get("sha256"):
            raise SnapshotError([Finding(path, "", "snapshot-section-mismatch")])
        try:
            out[key] = _object(loads_bytes(data, _READ_LIMITS), path)
        except JsonError as e:
            raise SnapshotError([Finding(path, "", e.code)]) from None
    return out


def _page_dir_ok(d, page):
    """<out>/<page> is absent or holds only section scripts."""
    if not os.path.lexists(d):
        return True
    if os.path.islink(d) or not os.path.isdir(d):
        return False
    for n in os.listdir(d):
        p = os.path.join(d, n)
        if not (n.endswith(".js") and layout.section_name_usable(n[:-3])
                and os.path.isfile(p) and not os.path.islink(p)):
            return False
    return True


def export_snapshot(dist_dir, page, out_dir, limits_path=None):
    """Write the summary script and one script per section key.

    Returns {file name relative to out_dir: bytes}. Raises SnapshotError.
    """
    if not layout.page_ok(page):
        raise SnapshotError([Finding("", "", "usage")])
    page_path = os.path.join(dist_dir, "v1", "pages", page + ".json")
    manifest_path = os.path.join(dist_dir, "v1", "manifest.json")
    if not os.path.isfile(page_path):
        raise SnapshotError([Finding(layout.page_path(page), "", "snapshot-page-missing")])
    try:
        page_summary = read_json(page_path, _READ_LIMITS)
        manifest = (_object(read_json(manifest_path, _READ_LIMITS), "v1/manifest.json")
                    if os.path.isfile(manifest_path) else {})
    except JsonError as e:
        raise SnapshotError([Finding(layout.page_path(page), "", e.code)]) from None
    sections = _read_sections(dist_dir, page, page_summary)
    limits = _object(read_json(limits_path or os.path.join(TOOL_ROOT, "policy", "limits.json"), _READ_LIMITS),
                     limits_path or "policy/limits.json")
    dist = limits["dist"]
    summary, section_payloads = payloads(page_summary, sections, manifest)
    texts = {layout.summary_script(page): script_text(layout.summary_global(page), summary)}
    for key, payload in section_payloads.items():
        texts[layout.section_script(page, key)] = script_text(layout.section_global(page, key), payload)
    problems = []
    for name, text in sorted(texts.items()):
        kind = "snapshot_summary" if name == layout.summary_script(page) else "snapshot_section"
        if len(text.encode("utf-8")) > dist["page_side_max_bytes"][kind] * dist["fail_ratio"]:
            problems.append(Finding(name, "", "snapshot-too-large"))
    page_dir = os.path.join(out_dir, page)
    if not _page_dir_ok(page_dir, page):
        problems.append(Finding(page, "", "snapshot-out-unexpected-content"))
    if problems:
        raise SnapshotError(sorted(set(problems)))
    _write(out_dir, page, texts)
    return {name: len(text.encode("utf-8")) for name, text in texts.items()}


def export_overview(dist_dir, out_dir, limits_path=None):
    """Write <out>/overview.js: globalThis.iecCompatV1_overview = <content of v1/overview.json>;

    The file is checked against its manifest entry (size and SHA-256) when the
    manifest lists it, and against the snapshot_overview size limit. Returns
    {"overview.js": bytes}. Raises SnapshotError; nothing is written then.
    """
    return _export_whole(dist_dir, out_dir, limits_path, layout.OVERVIEW_PATH, layout.OVERVIEW_GLOBAL,
                         layout.OVERVIEW_SCRIPT, "snapshot_overview", "snapshot-overview-missing",
                         "snapshot-overview-mismatch")


def export_renames(dist_dir, out_dir, limits_path=None):
    """Write <out>/renames.js: globalThis.iecCompatV1_renames = <content of v1/renames.json>;

    Checked like overview.js (manifest entry, size); the size limit is the one of the summary scripts
    (snapshot_summary; policy/limits.json has no key of its own for it). Returns {"renames.js": bytes}.
    Raises SnapshotError; nothing is written then.
    """
    return _export_whole(dist_dir, out_dir, limits_path, layout.RENAMES_PATH, layout.RENAMES_GLOBAL,
                         layout.RENAMES_SCRIPT, "snapshot_summary", "snapshot-renames-missing",
                         "snapshot-renames-mismatch")


def _export_whole(dist_dir, out_dir, limits_path, rel, name, script, limit_kind, missing, mismatch):
    """Write <out>/<script>: one assignment of the whole content of the build file rel to the global name."""
    path = os.path.join(dist_dir, *rel.split("/"))
    if not os.path.isfile(path) or os.path.islink(path):
        raise SnapshotError([Finding(rel, "", missing)])
    with open(path, "rb") as f:
        data = f.read(_READ_LIMITS["max_file_bytes"] + 1)
    manifest_path = os.path.join(dist_dir, "v1", "manifest.json")
    try:
        manifest = (_object(read_json(manifest_path, _READ_LIMITS), "v1/manifest.json")
                    if os.path.isfile(manifest_path) else {})
        value = loads_bytes(data, _READ_LIMITS)
    except JsonError as e:
        raise SnapshotError([Finding(rel, "", e.code)]) from None
    files = manifest.get("files") if isinstance(manifest, dict) else None
    for entry in files if isinstance(files, list) else []:
        if isinstance(entry, dict) and entry.get("path") == rel:
            if len(data) != entry.get("bytes") or hashlib.sha256(data).hexdigest() != entry.get("sha256"):
                raise SnapshotError([Finding(rel, "", mismatch)])
    _object(value, rel)
    limits = _object(read_json(limits_path or os.path.join(TOOL_ROOT, "policy", "limits.json"), _READ_LIMITS),
                     limits_path or "policy/limits.json")
    dist = limits["dist"]
    text = script_text(name, value)
    if len(text.encode("utf-8")) > dist["page_side_max_bytes"][limit_kind] * dist["fail_ratio"]:
        raise SnapshotError([Finding(script, "", "snapshot-too-large")])
    target = os.path.join(out_dir, script)
    if os.path.lexists(target) and (os.path.islink(target) or not os.path.isfile(target)):
        raise SnapshotError([Finding(script, "", "snapshot-out-unexpected-content")])
    tmp = os.path.join(out_dir, ".%s-new-%d" % (script, os.getpid()))
    try:
        write_text(tmp, text)
        os.replace(tmp, target)
    except BaseException:
        if os.path.lexists(tmp):
            os.remove(tmp)
        raise
    return {script: len(text.encode("utf-8"))}


def _write(out_dir, page, texts):
    tag = str(os.getpid())
    summary_name = layout.summary_script(page)
    new_dir = os.path.join(out_dir, ".%s-new-%s" % (page, tag))
    old_dir = os.path.join(out_dir, ".%s-old-%s" % (page, tag))
    summary_tmp = os.path.join(out_dir, ".%s-new-%s" % (summary_name, tag))
    try:
        os.makedirs(new_dir)
        for name, text in texts.items():
            if name != summary_name:
                write_text(os.path.join(out_dir, ".%s-new-%s" % (page, tag), name.split("/", 1)[1]), text)
        write_text(summary_tmp, texts[summary_name])
    except BaseException:
        shutil.rmtree(new_dir, ignore_errors=True)
        if os.path.lexists(summary_tmp):
            os.remove(summary_tmp)
        raise
    page_dir = os.path.join(out_dir, page)
    if os.path.lexists(page_dir):
        os.rename(page_dir, old_dir)
    os.rename(new_dir, page_dir)
    os.replace(summary_tmp, os.path.join(out_dir, summary_name))
    if os.path.lexists(old_dir):
        shutil.rmtree(old_dir)


class SnapshotError(Exception):
    def __init__(self, findings):
        super().__init__(", ".join(f.code for f in findings))
        self.findings = findings
