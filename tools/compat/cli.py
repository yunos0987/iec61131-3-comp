"""Command line entry point.

Run from the repository root:  python -I -B compat.py <command> [options]
(or python -B -m tools.compat <command> when the root is on sys.path).

Exit status: 0 success, 1 findings or failure (reason codes printed),
2 bad command line ("usage"; standard error then gets the message of the
parser with the argument names but without the values typed, and the line
"compat.py <command> --help shows the usage").
Findings are printed one per line as  code<TAB>file<TAB>pointer, or as JSON
with --format json: {"ok": false, "findings": [{"code", "file", "pointer"}]}.
A ref-renamed-item, ref-split-item or ref-renamed-section line has a fourth
column, the hint: the current id(s) (comma-separated) or the current key, read
from spec/renames.json. In JSON the same value is the "hint" member (omitted
when empty).
from-tsv lists the lines it left out ("left-out" lines, then "taken N, left
out M, skipped K") and ends with "left out M line(s): ..." when it left lines
out.
validate and build also print notes on policy/display.json to standard error
("note: ..." lines, codes product-order-unknown-id, product-order-unplaced and
own-products-unknown-id); notes never change the exit status. validate also
prints a note for each choice of an item without a label (code
item-choice-label-missing) and for each label given in one language only (code
item-choice-label-one-language).
rename-item prints, on success, the fields section_from, section_to, page_from
and page_to next to "renamed": true.
"""

import argparse
import json
import os
import re
import sys

from .errors import Finding

_COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")
_TIME_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")


class _UsageError(Exception):
    pass


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise _UsageError(message)


# The parts of argparse's messages that repeat what was typed (a value, an unknown word): they are cut off, so
# that the message keeps the names of the arguments only.
_TYPED_RE = [
    (re.compile(r"unrecognized arguments: .*", re.DOTALL), "unrecognized arguments"),
    (re.compile(r"ignored explicit argument .*", re.DOTALL), "ignored explicit argument"),
    (re.compile(r"invalid (\S+) value: .*", re.DOTALL), r"invalid \1 value"),
    (re.compile(r"invalid choice: .*? \(choose from ", re.DOTALL), "invalid choice (choose from "),
    (re.compile(r"invalid choice: (?!\(choose from ).*", re.DOTALL), "invalid choice"),
    (re.compile(r"ambiguous option: .*? could match ", re.DOTALL), "ambiguous option, could match "),
    (re.compile(r"unexpected option string: .*", re.DOTALL), "unexpected option string"),
]


def _usage_message(message):
    """The message of a usage error without the values typed (_TYPED_RE)."""
    text = str(message)
    for pattern, repl in _TYPED_RE:
        text = pattern.sub(repl, text)
    return " ".join(text.split())


def _emit(findings, fmt, ok_payload=None):
    findings = sorted(set(findings))
    if fmt == "json":
        payload = {"ok": not findings, "findings": [f.as_dict() for f in findings]}
        if ok_payload is not None and not findings:
            payload.update(ok_payload)
        sys.stdout.write(json.dumps(payload, ensure_ascii=True, allow_nan=False, sort_keys=True) + "\n")
    else:
        for f in findings:
            sys.stdout.write(f.as_line() + "\n")
        if ok_payload is not None and not findings:
            sys.stdout.write(json.dumps(ok_payload, ensure_ascii=True, allow_nan=False, sort_keys=True) + "\n")
    return 1 if findings else 0


def _from_tsv(args):
    """compat.py from-tsv: exit 0 when at least one line was taken; the left-out lines as
    "left-out<TAB>line <n><TAB>code<TAB>what to do", then "taken N, left out M, skipped K", the written files and,
    when lines were left out, the last line "left out M line(s): listed above ..."; a refused source of the
    command line (for example a URL with a space): its findings, nothing written, exit 1 (a refused source of a
    source line leaves out only the lines below it)."""
    from . import edit
    from .errors import REASONS
    source = {"type": args.source_type}
    for k, v in (("url", args.url), ("title", args.title), ("version_tested", args.version_tested),
                 ("method", args.method)):
        if v:
            source[k] = v
    names, taken, left, skipped, faults = edit.from_tsv(args.tree, args.product, args.file, args.out, source)
    if faults:
        return _emit([Finding("", "/source/" + (fid or "type"), c) for c, fid in faults], args.format)
    rows = [{"line": lo.number, "code": lo.code, "ids": lo.ids,
             "what": REASONS.get(lo.code, "")} for lo in left]
    if args.format == "json":
        payload = {"ok": taken > 0, "written": names, "taken": taken, "left_out": rows, "skipped": skipped}
        sys.stdout.write(json.dumps(payload, ensure_ascii=True, allow_nan=False, sort_keys=True) + "\n")
    else:
        for r in rows:
            sys.stdout.write("left-out\tline %d\t%s\t%s\n" % (r["line"], r["code"], r["what"]))
        sys.stdout.write("taken %d, left out %d, skipped %d\n" % (taken, len(rows), skipped))
        if names:
            sys.stdout.write("written: %s\n" % ", ".join(names))
        if rows:
            # the last line names how many lines were left out and where they are listed (the exit status is 0
            # when at least one line was taken)
            sys.stdout.write("left out %d line%s: listed above as left-out lines (line numbers of %s); they are "
                             "not in the written files\n" % (len(rows), "" if len(rows) == 1 else "s",
                                                             os.path.basename(args.file)))
    return 0 if taken > 0 else 1


def _parser():
    p = _Parser(prog="compat.py", description="IEC 61131-3 compat data tools")
    sub = p.add_subparsers(dest="command")

    def fmt(sp):
        sp.add_argument("--format", choices=["text", "json"], default="text")

    sp = sub.add_parser("validate", help="validate a whole tree")
    sp.add_argument("tree")
    fmt(sp)

    sp = sub.add_parser("build", help="build v1/ from a tree and the owner-reviewed tree")
    sp.add_argument("--tree", required=True)
    sp.add_argument("--reviewed-tree")
    sp.add_argument("--out", required=True)
    sp.add_argument("--source-commit")
    sp.add_argument("--generated-at")
    sp.add_argument("--data-updated-at")
    fmt(sp)

    sp = sub.add_parser("effective-state", help="effective state per product, variant, item and row")
    sp.add_argument("--tree", required=True)
    sp.add_argument("--reviewed-tree")
    sp.add_argument("--product")
    fmt(sp)

    sp = sub.add_parser("export-snapshot", help="write <page>.summary.js and <page>/<section key>.js "
                                                "(--page), overview.js (--overview) or renames.js (--renames)")
    sp.add_argument("--dist", required=True, help="build output directory (holds v1/)")
    sp.add_argument("--page")
    sp.add_argument("--overview", action="store_true", help="write overview.js instead of the page scripts")
    sp.add_argument("--renames", action="store_true",
                    help="write renames.js (the rename history for old links) instead of the page scripts")
    sp.add_argument("--out", required=True)
    sp.add_argument("--limits", help="limits.json (default: policy/limits.json of this repository)")
    fmt(sp)

    sp = sub.add_parser("manifest-urls", help="URLs a reader fetches for a manifest")
    sp.add_argument("--manifest", required=True)
    sp.add_argument("--base", required=True, help="for example https://raw.githubusercontent.com/OWNER/REPO")
    sp.add_argument("--branch", default="dist")
    sp.add_argument("--dist", help="build output directory (holds v1/); adds the section files listed in "
                                   "each page summary")
    fmt(sp)

    sp = sub.add_parser("rename-item", help="rename an item and its statements (recorded in spec/renames.json)",
                        description="Rename an item and its statements. When the new id joins an existing "
                                    "section (named with --section, or found because the new id starts with that "
                                    "section's key), the item takes that section and the page of that section. "
                                    "The result lists section_from, section_to, page_from and page_to.")
    sp.add_argument("--tree", required=True)
    sp.add_argument("--from", dest="old", required=True)
    sp.add_argument("--to", dest="new", required=True)
    sp.add_argument("--section", help="new section key of the item (default: kept, or the existing section "
                                      "the new id starts with); the item then also takes that section's page")
    sp.add_argument("--merge", action="store_true",
                    help="the new id may be an existing item: the old item is removed, its statements move to "
                         "that item and the old id resolves to it (refused with edit-merge-conflict when something "
                         "would be lost)")
    fmt(sp)

    sp = sub.add_parser("move-section", help="move a section (all its items) to another page id")
    sp.add_argument("--tree", required=True)
    sp.add_argument("--key", required=True)
    sp.add_argument("--to", dest="page", required=True)
    fmt(sp)

    sp = sub.add_parser("rename-section", help="change a section key and the ids of its items "
                                               "(recorded in spec/renames.json)")
    sp.add_argument("--tree", required=True)
    sp.add_argument("--from", dest="old", required=True)
    sp.add_argument("--to", dest="new", required=True)
    sp.add_argument("--merge", action="store_true", help="the new key may be an existing section")
    fmt(sp)

    sp = sub.add_parser("split-item", help="split an item into two or more items")
    sp.add_argument("--tree", required=True)
    sp.add_argument("--from", dest="old", required=True)
    sp.add_argument("--to", dest="new", action="append", required=True)
    fmt(sp)

    sp = sub.add_parser("template", help="support files with unanswered placeholders (or one TSV) for one product")
    sp.add_argument("--tree", required=True)
    sp.add_argument("--product", required=True)
    sp.add_argument("--out", required=True)
    sp.add_argument("--area", action="append", help="only the items of this area (items/<area>.json); repeatable")
    sp.add_argument("--page", action="append", help="only the items of this page id (index, oo, stdpou); repeatable")
    sp.add_argument("--items", help="only the item ids of this file (one per line, or the first column)")
    sp.add_argument("--tsv", action="store_true", help="write one tab-separated file answers.tsv instead (the "
                                                       "columns of the form \"several answers at once\")")
    fmt(sp)

    sp = sub.add_parser("from-tsv", help="statement files from a filled answers.tsv (or lines key answer "
                                         "[location] [| note], and source: [address] [title] [| location] lines "
                                         "for the source of the lines below)")
    sp.add_argument("--tree", required=True)
    sp.add_argument("--product", required=True)
    sp.add_argument("--file", required=True, help="the filled TSV or text of lines (not changed)")
    sp.add_argument("--out", required=True, help="folder for <area>.json (copy them to support/<product>/)")
    sp.add_argument("--source-type", required=True, choices=["vendor_statement", "tested", "experience"])
    sp.add_argument("--url")
    sp.add_argument("--title")
    sp.add_argument("--version-tested")
    sp.add_argument("--method")
    fmt(sp)

    sp = sub.add_parser("export-site-constants", help="limits and display rules as JSON for the site")
    sp.add_argument("--tree", required=True)
    sp.add_argument("--out")
    fmt(sp)

    # The automation commands are dispatched to automation.main() before this parser runs (main());
    # they are listed here so that --help names every command. Their options: compat.py <command> --help.
    from .automation import COMMAND_HELP
    for name, text in COMMAND_HELP.items():
        sub.add_parser(name, help=text, add_help=False)
    return p


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    from . import automation
    if argv and argv[0] in automation.COMMANDS:
        return automation.main(argv)
    fmt_guess = "json" if "--format=json" in argv or ("--format" in argv and "json" in argv) else "text"
    try:
        args = _parser().parse_args(argv)
        if not args.command:
            raise _UsageError("no command")
        return _run(args)
    except _UsageError as e:
        _emit([Finding("", "", "usage")], fmt_guess)
        sys.stderr.write("compat.py: %s\ncompat.py <command> --help shows the usage\n" % _usage_message(e))
        return 2


def _page_summaries(dist, manifest):
    """{path: bytes} of the page summaries named in the manifest that exist under dist.

    Only paths of the form v1/pages/<page>.json are read; a missing file is left
    out (manifest_urls then reports manifest-page-mismatch).
    """
    from .layout import PAGE_PATH_RE
    out = {}
    files = manifest.get("files") if isinstance(manifest, dict) else None
    for f in files if isinstance(files, list) else []:
        path = f.get("path") if isinstance(f, dict) else None
        if isinstance(path, str) and PAGE_PATH_RE.fullmatch(path):
            p = os.path.join(dist, *path.split("/"))
            if os.path.isfile(p) and not os.path.islink(p) and os.path.getsize(p) <= 67108864:
                with open(p, "rb") as fh:
                    out[path] = fh.read()
    return out


def _write_notes(notes):
    """Notes of validate.display_notes (and, for validate, validate.choice_label_notes and
    validate.restriction_only_notes) on standard error, one line
    each: "note: <code><TAB><file><TAB><pointer>[<TAB><product id>]: <what to change>". They never change the exit
    status (docs/operations.md, the chapter on the order of the products)."""
    from .errors import REASONS
    for f in sorted(set(notes)):
        sys.stderr.write("note: %s: %s\n" % (f.as_line(), REASONS[f.code]))


def _write_failed(error, tree):
    """edit-write-failed for an operating-system error of an edit command. The file is the data file (relative
    to the tree) even when the error came from the temporary copy (.compat-edit-<pid>/...) or the staged file
    (<file>.compat-new-<pid>) of that file."""
    name = error.filename if isinstance(error.filename, str) else ""
    if name:
        rel = os.path.relpath(os.path.abspath(name), os.path.abspath(tree))
        if not rel.startswith(".."):
            parts = rel.split(os.sep)
            if parts[0].startswith(".compat-edit-"):
                parts = parts[1:]
            name = "/".join(parts)
            name = re.sub(r"\.compat-new-[0-9]+$", "", name)
    return Finding(name, "", "edit-write-failed",
                   "make the file writable (it is read-only or locked) and run the command again")


def _run(args):
    from . import build as build_mod
    from . import display, edit, snapshot
    from .manifest_urls import ManifestError, manifest_urls
    from .jsonio import JsonError, read_json, write_text
    from .validate import choice_label_notes, display_notes, load_tree, restriction_only_notes

    if args.command == "validate":
        if not os.path.isdir(args.tree):
            raise _UsageError("tree")
        tree, found = load_tree(args.tree)
        findings = list(found)
        _write_notes(display_notes(tree) + choice_label_notes(tree) + restriction_only_notes(tree))
        mismatch = display.unicode_mismatch()
        if mismatch is not None:
            # CI (GitHub Actions) fails; a local run warns on standard error and keeps its exit status
            if os.environ.get("GITHUB_ACTIONS") == "true":
                findings.append(Finding("", "", "unicode-version-mismatch"))
            else:
                sys.stderr.write("warning: unicode-version-mismatch: this Python has Unicode %s, the workflows pin "
                                 "Python %s with Unicode %s; display-unassigned and display-format verdicts may "
                                 "differ from CI\n" % (mismatch[0], display.PINNED_PYTHON, mismatch[1]))
        return _emit(findings, args.format)

    if args.command == "build":
        if args.source_commit is not None and not _COMMIT_RE.fullmatch(args.source_commit):
            raise _UsageError("source-commit")
        for t in (args.generated_at, args.data_updated_at):
            if t is not None and not _TIME_RE.fullmatch(t):
                raise _UsageError("time")
        notes = []
        try:
            sizes = build_mod.build(args.tree, args.reviewed_tree, args.out, args.source_commit,
                                    args.generated_at, args.data_updated_at, notes=notes)
            _write_notes(notes)
        except build_mod.BuildError as e:
            return _emit(e.findings, args.format)
        except OSError:
            # build._write left <out>/v1 complete (previous or new) and removed its staging directory
            return _emit([Finding("v1", "", "build-write-failed")], args.format)
        return _emit([], args.format, {"written": sizes})

    if args.command == "effective-state":
        try:
            data = build_mod.effective_state_json(args.tree, args.reviewed_tree)
        except build_mod.BuildError as e:
            return _emit(e.findings, args.format)
        if args.product is not None:
            # An unknown product id is an error, not an empty result: a typo in the
            # automation must not read as "no state change".
            if args.product not in data:
                return _emit([Finding("", "", "product-not-found")], args.format)
            data = {args.product: data[args.product]}
        sys.stdout.write(json.dumps(data, ensure_ascii=True, allow_nan=False, sort_keys=True) + "\n")
        return 0

    if args.command == "export-snapshot":
        if [args.page is not None, args.overview, args.renames].count(True) != 1:
            raise _UsageError("export-snapshot needs exactly one of --page, --overview and --renames")
        try:
            if args.overview:
                sizes = snapshot.export_overview(args.dist, args.out, args.limits)
            elif args.renames:
                sizes = snapshot.export_renames(args.dist, args.out, args.limits)
            else:
                sizes = snapshot.export_snapshot(args.dist, args.page, args.out, args.limits)
        except snapshot.SnapshotError as e:
            return _emit(e.findings, args.format)
        return _emit([], args.format, {"written": sizes})

    if args.command == "manifest-urls":
        try:
            manifest = read_json(args.manifest, {"max_file_bytes": 1048576, "max_depth": 16,
                                                 "max_number_chars": 32})
            pages = None
            if args.dist is not None:
                if not os.path.isdir(args.dist):
                    raise _UsageError("dist")
                pages = _page_summaries(args.dist, manifest)
            result = manifest_urls(manifest, args.base, args.branch, pages)
        except JsonError as e:
            return _emit([Finding("", "", e.code)], args.format)
        except ManifestError as e:
            if e.code == "usage":
                raise _UsageError("manifest-urls") from None
            return _emit([Finding("", "", e.code)], args.format)
        sys.stdout.write(json.dumps(result, ensure_ascii=True, allow_nan=False, sort_keys=True) + "\n")
        return 0

    if args.command in ("rename-item", "split-item", "move-section", "rename-section", "template",
                        "export-site-constants", "from-tsv"):
        try:
            if args.command == "rename-item":
                info = {}
                findings = edit.rename_item(args.tree, args.old, args.new, args.section, info=info, merge=args.merge)
                return _emit(findings, args.format, dict(info, renamed=True))
            if args.command == "move-section":
                findings = edit.move_section(args.tree, args.key, args.page)
                return _emit(findings, args.format, {"moved": True})
            if args.command == "rename-section":
                findings = edit.rename_section(args.tree, args.old, args.new, args.merge)
                return _emit(findings, args.format, {"renamed": True})
            if args.command == "split-item":
                findings = edit.split_item(args.tree, args.old, args.new)
                return _emit(findings, args.format, {"split": True})
            if args.command == "template":
                items = edit.read_item_list(args.items) if args.items else None
                names = edit.template(args.tree, args.product, args.out, areas=args.area, pages=args.page,
                                      items=items, tsv=args.tsv)
                return _emit([], args.format, {"written": names})
            if args.command == "from-tsv":
                return _from_tsv(args)
            data = edit.site_constants(args.tree)
        except edit.EditError as e:
            return _emit(e.findings, args.format)
        except OSError as e:
            return _emit([_write_failed(e, args.tree)], args.format)
        text = json.dumps(data, ensure_ascii=True, allow_nan=False, indent=2, sort_keys=True) + "\n"
        if args.out:
            try:
                write_text(args.out, text)
            except OSError as e:
                return _emit([_write_failed(e, args.tree)], args.format)
        else:
            sys.stdout.write(text)
        return 0
    raise _UsageError(args.command)
