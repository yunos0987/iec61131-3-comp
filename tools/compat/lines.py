"""Answers written as lines: the Issue form "several answers at once" (forms.py, form answers) and
compat.py from-tsv (a filled tab-separated template). One answer per line:

    <key> <answer> [location in the source] [| note]

key: an item id (statements.if.elsif); any other key is left out (line-unknown-key). answer: yes, partial or
no for a feature item; for a behaviour item one of its choices (or any value when it has none), or - for "no
value, see the note". A choice may be written in the words that the site shows for it instead of its name
(choice_in_words). Columns are separated by a TAB (a
line pasted from a spreadsheet: key, answer, location, note; cells after the fourth are ignored, the template
puts the item's title and criterion there) or, in a line without a TAB, by spaces: the first word is the key,
the second the answer, the rest up to "|" the location, the text after "|" the note. Empty lines, lines that
start with # and lines with a key but no answer (an unanswered row of the template) are skipped.

Source lines: a line that starts with "source:" (any case; SOURCE_MARK) names a source for the answer lines
below it, until the next source line after an answer line:

    source: [https address] [title] [| location in this source]

The first word after the colon is the address when it starts with http:// or https:// (the validator then
checks it like the address of the form; it ends at the first space, and when it seems to go on after it the
answers below are left out with line-source-address-space), the other words up to "|" are the title (a
document without an address is given by its title alone), the text after "|" is the location in that source
for the answers below that have no location of their own (an answer line's own location is the more specific
one and is used for all its sources). Source lines one after another (empty lines, # lines and unanswered
lines between them do not count) are all the sources of the answers below them, at most SOURCES_MAX (the src
limit of common.schema.json); a further one is left out (line-too-many-sources).
An answer line with no source line above it has the one source of the submission (the form's source fields,
or the options of compat.py from-tsv), as before. A source takes the source type of the submission, and with
tested its version_tested and method. Before, a line whose first word is "source:" had that word as its key,
which is no item id: it was left out (line-unknown-key), or skipped when its
second TAB cell was empty; it never gave a statement. A line "source:" alone is still skipped like a key
without an answer, and "source:" after the first word is part of the location or note as before.

The number of a limit: on an item whose choices hold fixed_limit (LIMIT_CHOICE), the answer fixed_limit=255
gives the value fixed_limit and the entry field limit 255 (digits only, at least 1; fixed_limit alone or
fixed_limit= without a number gives no number). Before, such an answer was refused as not one of the choices.
A location after fixed_limit whose first word starts with "=" or ":", a digit (also a full-width one) or "("
and a digit (fixed_limit = 255, fixed_limit 1,024, fixed_limit (255)) is refused (line-limit-in-location)
instead of being stored as the location, and so is an address in the location (line-source-in-location). On
an item marked limit_range (its limit is a range of two numbers, written in notes) a number is refused
(limit-on-range-item).

Interface lines: the word interface in the place of the answer (INTERFACE_MARK) adds the declaration of a
function or function block to the answer of the item, sent in the same text or given before:

    <key> interface <declaration> [| location in the source]

With TABs: key, interface, declaration, location. It cites the same source as an answer in its place would,
after the sources the answer has. Without a declaration it is left out (line-interface-empty), and without an
answer yes or partial (a value for a behaviour item) to add it to with interface-without-answer.

parse() only splits the text. resolve() checks each line against a tree (its items and rename history) and
builds() the files; a bad line is left out with a reason code, never the whole text.
The files are then checked by the validator (check_with_validator), and a line that the validator refuses is
left out too, so that the result always passes the validator. Nothing of a line is ever copied into a
comment: a left-out line is named by its number, a reason code and fixed text.
"""

import json
import os
import re
import tempfile
import unicodedata
from dataclasses import dataclass, field, replace

STATUSES = ("yes", "partial", "no")
NO_VALUE = "-"
# The most left-out lines that a comment lists one by one (the rest is counted).
LISTED_MAX = 50
# Source lines (module docstring): the mark (compared in lower case) and the most sources of one answer
# (common.schema.json entry.src maxItems).
SOURCE_MARK = "source:"
SOURCES_MAX = 8
# The choice whose answer may carry the number of the limit (fixed_limit=255), and the digits it takes (at most
# 15: policy/limits.json json.max_number_chars).
LIMIT_CHOICE = "fixed_limit"
LIMIT_DIGITS_MAX = 15
LIMIT_RE = re.compile(r"[0-9]{1,%d}" % LIMIT_DIGITS_MAX)
# The first word of a location after a bare fixed_limit that would carry the number into the location: "=" or
# ":", a digit (ASCII or full-width), or "(" and a digit (fullmatch).
_LIMIT_IN_LOC_RE = re.compile("(?:[=:]|[0-9０-９]|\\([0-9０-９]).*")
# The word in the place of the answer that marks an interface line (compared in lower case; no item has a choice
# of this name: tests/test_s80_interface.py).
INTERFACE_MARK = "interface"
# The most words of a choice's label that a line without a TAB is searched for (tests/test_choice_words.py compares
# it with the labels of the repository).
LABEL_WORDS_MAX = 16
# What the site shows for a limit besides the label: "上限 256" / "limit 256" in a table cell, and the label with the
# number, or with the remark that none is given, in brackets in the details (compat.js limit_short, limitText).
_LIMIT_CELL_RE = re.compile(r"(?:上限|limit)([0-9]{1,%d})" % LIMIT_DIGITS_MAX)
_LIMIT_LABEL_RE = re.compile(r"(.+)\((?:([0-9]{1,%d})|数の記入なし|nonumbergiven)\)" % LIMIT_DIGITS_MAX)
_URL_START_RE = re.compile(r"https?://\S*", re.IGNORECASE)      # a word that starts an address (fullmatch)


@dataclass
class LineSource:
    """A source named by a source line: its line number, address, title and location (each "" when absent)."""
    number: int
    url: str = ""
    title: str = ""
    loc: str = ""
    refused: str = ""            # a reason code: the answers that cite this source are left out with it


@dataclass
class Line:
    number: int                  # 1-based line number in the text
    key: str
    answer: str
    loc: str = ""
    note: str = ""
    # the sources of the source lines above the line ([]: the source of the submission)
    sources: list = field(default_factory=list)
    # a source line that is left out (its reason code); such a Line has no key and no answer
    refused: str = ""
    tabs: bool = False           # the columns are separated by TABs


@dataclass
class LeftOut:
    number: int
    code: str
    ids: list = field(default_factory=list)      # checked ids only (current item ids)


def _address_goes_on(url, words):
    """True when the address of a source line seems to go on after a space: the word right after it holds a "/"
    or ends in a document name (https://host/a b.html, https://host/dir sub/c.html), or the last path segment of
    the address has no extension and a later word ends in one (https://host/Manual Version 3.pdf). A space in
    the middle of a name without an extension (https://host/dir/my manual Help) cannot be told from a title;
    the documents say that the title follows an address without spaces (a space is written %20)."""
    if not words:
        return False
    if "/" in words[0] or _DOC_NAME_RE.fullmatch(words[0]):
        return True
    last = re.split(r"[?#]", url, maxsplit=1)[0].rsplit("/", 1)[-1]
    return bool(last) and "." not in last and any(_DOC_NAME_RE.fullmatch(w) for w in words)


_DOC_NAME_RE = re.compile(r"[^/\s]*\.(?:html?|pdf|php|aspx?|jsp|xml|txt|chm|docx?|xlsx?|zip)(?:[?#]\S*)?",
                          re.IGNORECASE)


def _source_line(number, s):
    """The LineSource of a source line s (stripped; its first word is SOURCE_MARK and another word follows). The
    address ends at the first space; when it seems to go on after it, the source is refused
    (line-source-address-space) and so are the answers below it, instead of reading a part of the address as
    the title."""
    rest = s.replace("\t", " ").split(None, 1)[1]
    left, _, loc = rest.partition("|")
    words = left.split()
    url = ""
    if words and _URL_START_RE.fullmatch(words[0]):
        url, words = words[0], words[1:]
    out = LineSource(number, url, " ".join(words), " ".join(loc.split()))
    if url and _address_goes_on(url, words):
        out.refused = "line-source-address-space"
    return out


def parse(text):
    """([Line], skipped) of a text; skipped counts the unanswered lines (a key and no answer). The answer lines
    carry the sources of the source lines above them (module docstring); a source line beyond SOURCES_MAX is a
    Line with refused set (resolve leaves it out)."""
    out, skipped = [], 0
    current, group_open = [], False
    for i, raw in enumerate((text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n"), 1):
        s = raw.strip()
        if not s or s.startswith("#"):
            continue
        first = s.split(None, 1)
        if first[0].lower() == SOURCE_MARK and len(first) > 1:
            if not group_open:
                current, group_open = [], True
            if len(current) >= SOURCES_MAX:
                out.append(Line(i, "", "", refused="line-too-many-sources"))
            else:
                current.append(_source_line(i, s))
            continue
        # TAB columns only when the first cell is one word (a key never holds a space): a line typed with spaces
        # that ends in a stray TAB is read by its spaces
        tabs = "\t" in raw and len(raw.split("\t")[0].split()) == 1
        if tabs:
            cells = [c.strip() for c in raw.split("\t")] + ["", "", "", ""]
            key, answer, loc, note = cells[0], cells[1], cells[2], cells[3]
            if not note and "|" in loc:
                loc, note = (x.strip() for x in loc.split("|", 1))
            elif note.startswith("|"):
                note = note[1:].strip()
        else:
            left, _, note = s.replace("\t", " ").partition("|")
            words = left.split()
            key = words[0] if words else ""
            answer = words[1] if len(words) > 1 else ""
            loc = " ".join(words[2:])
            note = note.strip()
        if key and not answer:
            skipped += 1
            continue
        group_open = False
        out.append(Line(i, key, answer, " ".join(loc.split()), note, list(current), tabs=tabs))
    return out, skipped


def _plain(text):
    """text for a comparison: full-width forms as ASCII, no difference of case, and no spaces except between two
    digits (two numbers are never read as one)."""
    text = " ".join(unicodedata.normalize("NFKC", text).split())
    return re.sub(r"(?<![0-9]) | (?![0-9])", "", text).casefold()


def choice_in_words(item, text):
    """(choice, number of the limit or None) when text is what the site shows for a choice of the item: its label
    in Japanese or English, with or without the brackets at its end ("上限なし（メモリしだい）", "上限なし"), and for
    fixed_limit also with the number ("上限 256", "上限の数がある（256）"). Spaces (but not between two digits), case and
    full-width forms do not count. None when it is no such text, or when it fits more than one choice."""
    from .build import OTHER_CHOICE_TEXT
    choices = item.get("choices") or []
    words = {}
    for fld, other in OTHER_CHOICE_TEXT.items():
        labels = dict(item.get(fld) or {})
        if "other" in choices:
            labels["other"] = other
        for choice, label in labels.items():
            label = _plain(label)
            for form in (label, re.sub(r"(?<=.)\([^()]*\)$", "", label)):
                words.setdefault(form, set()).add(choice)
    text = _plain(text)
    found, number = words.get(text), None
    if found is None and LIMIT_CHOICE in choices:
        cell, label = _LIMIT_CELL_RE.fullmatch(text), _LIMIT_LABEL_RE.fullmatch(text)
        if cell or (label and words.get(label.group(1)) == {LIMIT_CHOICE}):
            digits = cell.group(1) if cell else label.group(2)
            number = int(digits) if digits else None
            found = {LIMIT_CHOICE} if number != 0 else None
    return (min(found), number) if found and len(found) == 1 else None


def _line_in_words(item, ln):
    """(choice, number or None, location) when the answer of a line is a choice in the words of the site, else None.
    Without TABs a label may be more than one word: the longest run of words that is one is the answer and the rest
    is the location."""
    words = [ln.answer] if ln.tabs else [ln.answer] + ln.loc.split()
    for n in range(min(len(words), LABEL_WORDS_MAX), 0, -1):
        if n == 1 and words[0].lower() in item["choices"]:
            return None                      # the name of a choice
        found = choice_in_words(item, " ".join(words[:n]))
        if found:
            return found + (ln.loc if ln.tabs else " ".join(words[n:]),)
    return None


class Target:
    """Where one line goes: the statement file (rel), its container (statements), the key, the entry. interface: an
    interface line (the entry holds only the interface); needs: the number of the answer line of the same text
    that it adds to, None when it adds to an answer the product has already."""

    def __init__(self, rel, key_field, key, entry, interface=False, needs=None):
        self.rel, self.key_field, self.key, self.entry = rel, key_field, key, entry
        self.interface, self.needs = interface, needs


def _item_of(tree, key):
    """(current item id, None) or (None, LeftOut code and ids) for an item id."""
    if key in tree.items:
        return key, None
    if tree.history is not None and tree.history.is_old("item", key):
        ids, cycle = tree.history.resolve("item", key)
        current = [i for i in ids if i in tree.items]
        if current and not cycle:
            if len(current) == 1:
                return current[0], None
            return None, ("form-item-split", current)
    if key in tree.rename:
        return tree.rename[key], None
    return None, ("line-unknown-key", [])


def resolve(tree, product, lines):
    """([(Line, Target)], [LeftOut]) of parsed lines for a product of a loaded tree (validate.Tree)."""
    from . import forms
    from .forms import ITEM_ID_RE
    taken, left, seen, declared = [], [], {}, {}
    for ln in lines:
        key, answer = ln.key, ln.answer
        note = ln.note
        if ln.refused:
            left.append(LeftOut(ln.number, ln.refused))
            continue
        bad_source = next((ls.refused for ls in ln.sources if ls.refused), "")
        if bad_source:
            left.append(LeftOut(ln.number, bad_source))
            continue
        # the key is looked up as an item id: a row id that is no item id (for example
        # stdfunc.arithmetic.extensible.multiplication) or any other text is left out with line-unknown-key;
        # the rows of the tree are not read
        if ITEM_ID_RE.fullmatch(key):
            iid, bad = _item_of(tree, key)
            if bad:
                left.append(LeftOut(ln.number, bad[0], bad[1]))
                continue
            target_key, kind = iid, tree.items[iid]["kind"]
        else:
            left.append(LeftOut(ln.number, "line-unknown-key"))
            continue
        rel, key_field = "support/%s/%s.json" % (product, tree.item_area[target_key]), "statements"
        if answer.lower() == INTERFACE_MARK:
            if not ln.loc:
                left.append(LeftOut(ln.number, "line-interface-empty"))
            elif (rel, target_key) in declared:
                left.append(LeftOut(ln.number, "line-duplicate", [target_key]))
            else:
                # the text after the mark is the declaration, the text after "|" the location
                declared[(rel, target_key)] = (replace(ln, loc=" ".join(note.split()), note=""),
                                               Target(rel, key_field, target_key, {"interface": ln.loc}, True))
            continue
        entry = {}
        if kind == "feature":
            status = answer.lower()
            if status not in STATUSES:
                left.append(LeftOut(ln.number, "line-bad-answer"))
                continue
            entry["status"] = status
        else:
            choices = tree.items[target_key].get("choices") or []
            if answer == NO_VALUE:
                if not note:
                    left.append(LeftOut(ln.number, "behavior-statement-empty"))
                    continue
            elif choices:
                value = answer if answer in choices else answer.lower()
                in_words = _line_in_words(tree.items[target_key], ln)
                if in_words:
                    value, limit = in_words[:2]
                    if limit is not None and not ln.tabs and _LIMIT_IN_LOC_RE.fullmatch(in_words[2]):
                        # 上限 1 000, 上限 256 3: the second number may belong to the limit
                        left.append(LeftOut(ln.number, "line-limit-in-location"))
                        continue
                    ln = replace(ln, loc=in_words[2])
                elif value not in choices and LIMIT_CHOICE in choices and value.startswith(LIMIT_CHOICE + "="):
                    # the number of the limit (module docstring); before, refused as value-not-in-choices
                    number = value[len(LIMIT_CHOICE) + 1:]
                    if number and (not LIMIT_RE.fullmatch(number) or int(number) < 1):
                        left.append(LeftOut(ln.number, "line-bad-limit"))
                        continue
                    value = LIMIT_CHOICE
                    limit = int(number) if number else None
                else:
                    limit = None
                if limit is not None and tree.items[target_key].get("limit_range"):
                    # the limit of this item is a range of two numbers: it goes into the note
                    left.append(LeftOut(ln.number, "limit-on-range-item"))
                    continue
                if value not in choices:
                    left.append(LeftOut(ln.number, "value-not-in-choices"))
                    continue
                entry["value"] = value
                if limit is not None:
                    entry["limit"] = limit
            else:
                entry["value"] = answer
        if note:
            entry["notes"] = note
        if (rel, target_key) in seen:
            left.append(LeftOut(ln.number, "line-duplicate", [target_key]))
            continue
        seen[(rel, target_key)] = ln.number
        # after the duplicate check, so that a later line for the same key is still a duplicate, as when the
        # validator refused such a location before
        words = ln.loc.split()
        if any(_URL_START_RE.fullmatch(w) for w in words):
            # an address belongs on a source line (before, the validator refused it as display-url-like)
            left.append(LeftOut(ln.number, "line-source-in-location"))
            continue
        if entry.get("value") == LIMIT_CHOICE and "limit" not in entry and words and _LIMIT_IN_LOC_RE.fullmatch(words[0]):
            # fixed_limit 255 ..., fixed_limit = 255, fixed_limit (255): the number would be stored as the location
            left.append(LeftOut(ln.number, "line-limit-in-location"))
            continue
        taken.append((ln, Target(rel, key_field, target_key, entry)))
    # interface lines, wherever they stand: the answer of the same text comes first, then the one of the tree
    answers = {(t.rel, t.key): (ln, t) for ln, t in taken}
    for at, (ln, t) in declared.items():
        if at in answers:
            t.needs = answers[at][0].number
            usable = forms.takes_interface(answers[at][1].entry)
        else:
            doc = forms._load(tree.root, t.rel) or forms.empty_statement_doc(t.rel)
            usable = forms.takes_interface(doc[t.key_field].get(t.key))
        if usable:
            taken.append((ln, t))
        else:
            left.append(LeftOut(ln.number, "interface-without-answer"))
    return taken, left


def line_source(source, ls):
    """The source of a source line (LineSource ls) in a submission whose own source is `source`: the type of the
    submission, the address and title of the line, and for tested the version and method of the submission."""
    out = {"type": source["type"]}
    if ls.url:
        out["url"] = ls.url
    if ls.title:
        out["title"] = ls.title
    if source["type"] == "tested":
        for k in ("version_tested", "method"):
            if k in source:
                out[k] = source[k]
    return out


def sources_of(source, ln):
    """[(source, location or None)] that the line cites: the sources of its source lines, each with the line's own
    location (the more specific one) or, when the line has none, the location of its source line; or the
    submission's source with the line's location."""
    if not ln.sources:
        return [(source, ln.loc or None)]
    return [(line_source(source, ls), ln.loc or ls.loc or None) for ls in ln.sources]


def build(tree_dir, product, source, taken):
    """{repository path: new text} of the statement files for the taken lines, starting from the files of
    tree_dir; each file gets each source once (forms.apply_statement_sources reuses an identical one). The lines
    of one file are applied in the order of their keys, an interface after the answer of its item."""
    from . import forms
    from .jsonio import dumps_pretty
    prod = forms._load(tree_dir, "products/%s.json" % product)
    variants = [v["id"] for v in prod["variants"]]
    docs = {}
    for ln, t in sorted(taken, key=lambda x: (x[1].rel, x[1].key, x[1].interface)):
        doc = docs.get(t.rel)
        if doc is None:
            doc = docs[t.rel] = forms._load(tree_dir, t.rel) or forms.empty_statement_doc(t.rel)
        if t.interface:
            forms.add_interface(doc, t.key_field, t.key, t.entry, sources_of(source, ln), variants)
            continue
        forms.apply_statement_sources(doc, t.key_field, t.key, t.entry, sources_of(source, ln), variants)
    return {rel: dumps_pretty(doc) for rel, doc in docs.items()}


# Fields of the form for findings on the shared source (the whole form then has no usable line).
SOURCE_FIELDS = {"url": "source_url", "title": "source_title", "version_tested": "version_tested",
                 "method": "method"}


def _validate_with(tree_dir, changes, scratch):
    """Findings of the validator on a copy of tree_dir with the changes written into it. The copy is made in
    scratch, by default inside tree_dir (.compat-edit-lines-*, ignored by .gitignore and removed at the end), so
    that the copy of a tree under tests/ is still under tests/ (demo products, validate.inside_tests). The copy
    and its removal are those of the edit commands (edit.validate_in_copy)."""
    from .edit import validate_in_copy
    work = tempfile.mkdtemp(prefix=".compat-edit-lines-", dir=scratch or tree_dir)
    return validate_in_copy(tree_dir, changes, work)


def _of_interface(parts, answer_sources):
    """True when the pointer parts of a finding name a src of a statement after those of its answer line: the
    location of its interface line."""
    return (len(parts) > 4 and parts[3] == "src" and parts[4].isdigit()
            and int(parts[4]) >= len(answer_sources))


def check_with_validator(tree_dir, product, source, taken, scratch=None, rounds=3):
    """Build the files of the taken lines and validate tree_dir with them (in a copy); the lines whose statements
    have findings are left out with the code of their first finding, and the rest is built and validated again
    (at most `rounds` times). Returns (changes, taken, [LeftOut], faults): faults are [(code, form field id)] of
    the findings that belong to no line (the shared source, for example a URL with a space): they do not leave
    lines out; the judgment of the pull request reports them as for any form submission. Lines still refused
    after the last round are left out with line-not-checked, so the statements of the changes pass the
    validator."""
    from .jsonio import canonical
    left = []
    own = canonical(source)
    for _ in range(rounds):
        if not taken:
            return {}, [], left, []
        changes = build(tree_dir, product, source, taken)
        by_target = {(t.rel, t.key): ln for ln, t in taken if not t.interface}
        by_interface = {(t.rel, t.key): ln for ln, t in taken if t.interface}
        # the lines of each file that cite a source of a source line, by the content of that source
        by_source = {}
        for ln, t in taken:
            for s, _loc in (sources_of(source, ln) if ln.sources else []):
                by_source.setdefault((t.rel, canonical(s)), []).append(ln)
        docs = {}
        bad, faults = {}, []
        for f in _validate_with(tree_dir, changes, scratch):
            parts = f.pointer.split("/")
            hint = [f.hint] if f.hint and f.code.startswith("display-") else []
            if f.file in changes and len(parts) >= 3 and parts[1] == "statements":
                at = (f.file, parts[2].replace("~1", "/").replace("~0", "~"))
                ln = by_target.get(at)
                if at in by_interface and (ln is None or "interface" in parts[3:]
                                           or _of_interface(parts, sources_of(source, ln))):
                    ln = by_interface[at]
                if ln is not None:
                    # the code of the first finding, with the code point of a refused character
                    # (display.explain; never other text of the line)
                    bad.setdefault(ln.number, (f.code, hint))
                    continue
            if f.file in changes and len(parts) >= 3 and parts[1] == "sources":
                if f.file not in docs:
                    docs[f.file] = json.loads(changes[f.file])
                s = docs[f.file]["sources"].get(parts[2].replace("~1", "/").replace("~0", "~"))
                cited = by_source.get((f.file, canonical(s))) if s is not None and canonical(s) != own else None
                if cited:
                    # a source of a source line (an address with a space, a title too long, ...): the lines that
                    # cite it are left out with its code; the other lines and the submission's source stay. An
                    # address marker in its title (www., http, ://) gets the code that says how to write a source
                    # line (the address first), not the advice of the form's fields
                    code = f.code
                    if code == "display-url-like" and len(parts) > 3 and parts[3] == "title":
                        code, hint = "line-source-title-url-like", []
                    for ln in cited:
                        bad.setdefault(ln.number, (code, hint))
                    continue
                faults.append((f.code, SOURCE_FIELDS.get(parts[3] if len(parts) > 3 else "", "source_type")))
            else:
                faults.append((f.code, ""))
        if not bad:
            return changes, taken, left, sorted(set(faults))
        for ln, t in taken:
            if t.needs in bad:            # the answer that the interface belongs to is left out
                bad.setdefault(ln.number, ("interface-without-answer", []))
        left += [LeftOut(n, c, ids) for n, (c, ids) in sorted(bad.items())]
        taken = [(ln, t) for ln, t in taken if ln.number not in bad]
    return {}, [], left + [LeftOut(ln.number, "line-not-checked") for ln, _t in taken], []
