"""Display-string types (policy/limits.json display_types; reason codes display-* in CONTRIBUTING.md).

A display type is defined in policy/limits.json:
    "display_types": {"name": {"charsets": ["ascii", ...], "max_length": 80, "multiline": false}}
    "charsets": {"ascii": [[32, 126]], ...}          # inclusive code point ranges
The rules are applied in a fixed order and the first failing rule is the
result, so one bad string gives exactly one reason code. The same rules are
meant to be implemented by the site's JavaScript with the same vectors
(tests/vectors/display-string-cases.json).
"""

import bisect
import re
import unicodedata

# The verdicts display-unassigned and display-format (and the NFC / NFKC folding) depend on the Unicode
# tables of the running Python. The workflows pin this Python version (python-version of every
# .github/workflows/*.yml, checked by tests/test_p7b_hardening.py); Python keeps the Unicode version of a
# feature release for all its bugfix releases, and 3.12 has Unicode 15.0.0.
PINNED_PYTHON = "3.12"
PINNED_UNICODE = "15.0.0"


def unicode_mismatch(running=None):
    """None when the running interpreter has the pinned Unicode tables, else (running version, pinned version)."""
    running = unicodedata.unidata_version if running is None else running
    return None if running == PINNED_UNICODE else (running, PINNED_UNICODE)


BIDI = frozenset([0x061C, 0x200E, 0x200F, 0x202A, 0x202B, 0x202C, 0x202D, 0x202E,
                  0x2066, 0x2067, 0x2068, 0x2069])
ZERO_WIDTH = frozenset([0x00AD, 0x034F, 0x115F, 0x1160, 0x180E, 0x200B, 0x200C, 0x200D,
                        0x2060, 0x2061, 0x2062, 0x2063, 0x2064, 0x3164, 0xFEFF, 0xFFA0])

# Host-like: split the NFKC-folded text on characters other than ASCII
# letters, digits, dot and hyphen; strip dots and hyphens at both ends of
# each token; a token is host-like when it is labels joined by dots that end
# in a label of two or more ASCII letters, or a dotted IPv4 address.
_SPLIT_RE = re.compile(r"[^A-Za-z0-9.\-]+")
_HOST_RE = re.compile(r"^(?:[A-Za-z0-9\-]+\.)+[A-Za-z]{2,}$")
_IPV4_RE = re.compile(r"^[0-9]{1,3}(?:\.[0-9]{1,3}){3}$")
_URL_MARKERS = ("http", "www.", "://")
# Code in a text of several lines (display types with "multiline": true, today "text": notes, method, criteria,
# reasons): a pair of backticks on one line, `fb1.out`. Outside the spans the url-like and host-like rules (with
# IPv4) apply as before, to the value with each span replaced by one space. Inside a span the host-like rule and
# its IPv4 part are skipped (code such as fb1.out, a version 3.5.20.0 or 192.168.0.1:502 passes) and so is the bare
# marker http (httpGet() passes); a span is refused as url-like when it holds :// (any scheme), a token that starts
# with www., a // that starts a host-like token, or mailto: (see span_is_url_like). Spans are taken from left to
# right; a backtick without a partner on its line starts no span, so the text after it is checked. All other rules
# apply to the whole value.
_CODE_SPAN_RE = re.compile(r"`[^`\n]*`")
_SPAN_WWW_RE = re.compile(r"(?<![A-Za-z0-9_.\-])www\.")
_SPAN_SLASHES_RE = re.compile(r"(?<![:/])//([A-Za-z0-9.\-]+)")


def without_code_spans(text):
    """The text with every code span (a pair of backticks on one line and what is between) replaced by a space."""
    return _CODE_SPAN_RE.sub(" ", text)


def code_spans(text):
    """The texts between the backticks of every code span, from left to right."""
    return [m.group(0)[1:-1] for m in _CODE_SPAN_RE.finditer(text)]


def span_is_url_like(span):
    """True when the text of a code span holds an address: ://, a token starting with www., // followed by a
    host-like token (//example.invalid/x), or mailto:."""
    folded = unicodedata.normalize("NFKC", span).lower()
    if "://" in folded or "mailto:" in folded or _SPAN_WWW_RE.search(folded):
        return True
    return any(is_host_like(m.group(1)) for m in _SPAN_SLASHES_RE.finditer(folded))


class Charsets:
    def __init__(self, charsets):
        self._ranges = {}
        for name, ranges in charsets.items():
            rs = sorted((int(a), int(b)) for a, b in ranges)
            self._ranges[name] = ([a for a, _ in rs], [b for _, b in rs])

    def contains(self, names, cp):
        for name in names:
            starts, ends = self._ranges[name]
            i = bisect.bisect_right(starts, cp) - 1
            if i >= 0 and cp <= ends[i]:
                return True
        return False

    def names(self):
        return set(self._ranges)


def is_host_like(text):
    folded = unicodedata.normalize("NFKC", text)
    for token in _SPLIT_RE.split(folded):
        token = token.strip(".-")
        if "." not in token:
            continue
        if _HOST_RE.fullmatch(token) or _IPV4_RE.fullmatch(token):
            return True
    return False


def is_url_like(text):
    folded = unicodedata.normalize("NFKC", text).lower()
    return any(m in folded for m in _URL_MARKERS)


def check(value, type_def, charsets, max_length=None):
    """Return a reason code or None."""
    multiline = bool(type_def.get("multiline", False))
    for ch in value:
        cp = ord(ch)
        cat = unicodedata.category(ch)
        if cat == "Cc" and not (multiline and ch == "\n"):
            return "display-control"
        if cp in BIDI:
            return "display-bidi"
        if cp in ZERO_WIDTH:
            return "display-zero-width"
        if cat == "Cf":
            return "display-format"
        if cat in ("Co", "Cs"):
            return "display-private-use"
        if cat == "Cn":
            return "display-unassigned"
    if not unicodedata.is_normalized("NFC", value):
        return "display-not-nfc"
    if value == "":
        return "display-empty"
    if value != value.strip(" \n"):
        return "display-whitespace"
    limit = type_def["max_length"]
    if max_length is not None:
        limit = min(limit, max_length)
    if len(value) > limit:
        return "display-too-long"
    names = type_def["charsets"]
    for ch in value:
        if ch == "\n":
            continue
        if not charsets.contains(names, ord(ch)):
            return "display-charset"
    outside = without_code_spans(value) if multiline else value
    if is_url_like(outside) or (multiline and any(span_is_url_like(s) for s in code_spans(value))):
        return "display-url-like"
    # "host_like": false in the type (today title, also used for the location in a source): a one-line text such
    # as "Tc2_Standard.lib" or "manual.pdf" passes; the url-like rule above still applies
    if type_def.get("host_like", True) and is_host_like(outside):
        return "display-host-like"
    return None


# Codes whose hint names the first offending character as U+XXXX (CODEPOINT_RE); display-url-like names the
# marker it found (one of URL_MARKER_HINTS). The hint holds no other text of the value.
CHAR_CODES = frozenset(["display-control", "display-bidi", "display-zero-width", "display-format",
                        "display-private-use", "display-unassigned", "display-charset"])
URL_MARKER_HINTS = ("http", "www.", "://", "//", "mailto:")
CODEPOINT_RE = re.compile(r"U\+[0-9A-F]{4,6}")      # applied with fullmatch


def codepoint(ch):
    return "U+%04X" % ord(ch)


def explain(value, code, type_def, charsets):
    """The hint of a display finding: the offending character as U+XXXX for the codes of CHAR_CODES (the
    first character that gives the code, in the order of check), the marker for display-url-like, "" for the
    others. Never any other part of the value."""
    multiline = bool(type_def.get("multiline", False))
    if code in CHAR_CODES:
        for ch in value:
            cp = ord(ch)
            cat = unicodedata.category(ch)
            if code == "display-control" and cat == "Cc" and not (multiline and ch == "\n"):
                return codepoint(ch)
            if code == "display-bidi" and cp in BIDI:
                return codepoint(ch)
            if code == "display-zero-width" and cp in ZERO_WIDTH:
                return codepoint(ch)
            if code == "display-format" and cat == "Cf" and cp not in BIDI and cp not in ZERO_WIDTH:
                return codepoint(ch)
            if code == "display-private-use" and cat in ("Co", "Cs"):
                return codepoint(ch)
            if code == "display-unassigned" and cat == "Cn":
                return codepoint(ch)
            if code == "display-charset" and ch != "\n" and not charsets.contains(type_def["charsets"], cp):
                return codepoint(ch)
        return ""
    if code == "display-url-like":
        outside = unicodedata.normalize("NFKC", without_code_spans(value) if multiline else value).lower()
        for m in ("://", "www.", "http"):
            if m in outside:
                return m
        for span in code_spans(value) if multiline else []:
            folded = unicodedata.normalize("NFKC", span).lower()
            for m in ("://", "mailto:", "www."):
                if m in folded:
                    return m
            if any(is_host_like(x.group(1)) for x in _SPAN_SLASHES_RE.finditer(folded)):
                return "//"
        return ""
    return ""
