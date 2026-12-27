"""URLs a reader fetches for a manifest (docs/dist-v1.md). Pure function.

The manifest itself is read from the branch URL; every other file is read
from a URL that contains content_commit, so all files of one view come from
one commit.

The manifest lists the page summaries, the overview and the rename history
(v1/renames.json; absent in builds made before it was added). The section files
of a page are listed in its page summary (v1/pages/<page>.json, "sections"),
so their URLs need the page summaries: pass them as pages={path: bytes}.
Each page summary must have the size and SHA-256 that the manifest records
(manifest-page-mismatch otherwise); each listed section path must be the
path that layout.section_path gives for its page and key.
"""

import hashlib
import re

from . import layout
from .jsonio import JsonError, loads_bytes

_BASE_RE = re.compile(r"^https://[a-z0-9.-]+(/[A-Za-z0-9._-]+)*$")
_BRANCH_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}(/[A-Za-z0-9._-]{1,64}){0,3}$")
_COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")
_PATH_RE = re.compile(r"^v1/(overview|renames|pages/[a-z][a-z0-9_]{0,31})\.json$")
_SHA_RE = re.compile(r"^[0-9a-f]{64}$")
_PAGE_READ_LIMITS = {"max_file_bytes": 67108864, "max_depth": 64, "max_number_chars": 32}

MANIFEST_PATH = "v1/manifest.json"


class ManifestError(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def _section_paths(entry, page, data):
    """Section paths listed in one page summary (bytes), checked against the manifest entry."""
    size, sha = entry.get("bytes"), entry.get("sha256")
    if (data is None or not isinstance(size, int) or isinstance(size, bool) or not isinstance(sha, str)
            or not _SHA_RE.fullmatch(sha) or len(data) != size or hashlib.sha256(data).hexdigest() != sha):
        raise ManifestError("manifest-page-mismatch")
    try:
        summary = loads_bytes(data, _PAGE_READ_LIMITS)
    except JsonError:
        raise ManifestError("manifest-bad-value") from None
    if not isinstance(summary, dict):
        raise ManifestError("manifest-bad-value")
    sections = summary.get("sections")
    if summary.get("page") != page or not isinstance(sections, dict):
        raise ManifestError("manifest-bad-value")
    out = []
    for key, rec in sections.items():
        path = rec.get("path") if isinstance(rec, dict) else None
        if not layout.section_name_usable(key) or path != layout.section_path(page, key):
            raise ManifestError("manifest-bad-value")
        out.append(path)
    return out


def manifest_urls(manifest, base, branch="dist", pages=None):
    """Return {"manifest": {"path", "url"}, "files": [{"path", "url"}]}.

    base: for example https://raw.githubusercontent.com/OWNER/REPO
    pages: None, or {page summary path: bytes of that file}. When given, the
    section files listed in every page summary follow the entry of their page.
    """
    if not _BASE_RE.fullmatch(base or "") or not _BRANCH_RE.fullmatch(branch or ""):
        raise ManifestError("usage")
    if not isinstance(manifest, dict):
        raise ManifestError("manifest-bad-value")
    commit = manifest.get("content_commit")
    if commit is None:
        raise ManifestError("manifest-content-commit-missing")
    if not isinstance(commit, str) or not _COMMIT_RE.fullmatch(commit):
        raise ManifestError("manifest-bad-value")
    files = manifest.get("files")
    if not isinstance(files, list):
        raise ManifestError("manifest-bad-value")
    out = []
    for f in files:
        path = f.get("path") if isinstance(f, dict) else None
        if not isinstance(path, str) or not _PATH_RE.fullmatch(path):
            raise ManifestError("manifest-bad-value")
        out.append({"path": path, "url": "%s/%s/%s" % (base, commit, path)})
        m = layout.PAGE_PATH_RE.fullmatch(path)
        if pages is not None and m:
            for spath in _section_paths(f, m.group(1), pages.get(path)):
                out.append({"path": spath, "url": "%s/%s/%s" % (base, commit, spath)})
    return {"manifest": {"path": MANIFEST_PATH, "url": "%s/%s/%s" % (base, branch, MANIFEST_PATH)},
            "files": out}
