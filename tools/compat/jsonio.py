"""The one JSON loader and writer used by every command.

Reading rejects: files over a size limit, a byte order mark, bytes that are
not UTF-8, nesting deeper than a limit, syntax errors, duplicate keys, NaN /
Infinity literals, over-long or overflowing numbers and unpaired surrogates.
Writing never emits NaN (allow_nan=False).
"""

import json
import os
import re

# Used to read limits.json itself and the schema files, before the real
# limits are known.
BOOTSTRAP_LIMITS = {"max_file_bytes": 1048576, "max_depth": 32, "max_number_chars": 32}

_STRING_RE = re.compile(r'"(?:[^"\\]|\\.)*"', re.S)
_BRACKET_RE = re.compile(r"[\[\]{}]")
_SURROGATE_RE = re.compile("[\ud800-\udfff]")


class JsonError(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def _pairs_hook(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise JsonError("json-duplicate-key")
        obj[key] = value
    return obj


def _constant(_name):
    raise JsonError("json-nan")


def _check_depth(text, max_depth):
    stripped = _STRING_RE.sub('""', text)
    depth = 0
    for m in _BRACKET_RE.finditer(stripped):
        if m.group(0) in "[{":
            depth += 1
            if depth > max_depth:
                raise JsonError("json-too-deep")
        else:
            depth -= 1


def _check_surrogates(value):
    stack = [value]
    while stack:
        v = stack.pop()
        if isinstance(v, str):
            if _SURROGATE_RE.search(v):
                raise JsonError("json-lone-surrogate")
        elif isinstance(v, dict):
            for k, x in v.items():
                if _SURROGATE_RE.search(k):
                    raise JsonError("json-lone-surrogate")
                stack.append(x)
        elif isinstance(v, list):
            stack.extend(v)


def loads_bytes(data, limits):
    """Parse bytes with the hardened rules. Raises JsonError."""
    if len(data) > limits["max_file_bytes"]:
        raise JsonError("json-too-large")
    if data.startswith(b"\xef\xbb\xbf"):
        raise JsonError("json-bom")
    if data.startswith(b"\xff\xfe") or data.startswith(b"\xfe\xff"):
        raise JsonError("json-not-utf8")
    try:
        text = data.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        raise JsonError("json-not-utf8") from None
    _check_depth(text, limits["max_depth"])
    max_num = limits["max_number_chars"]

    def parse_int(s):
        if len(s) > max_num:
            raise JsonError("json-number-too-long")
        return int(s)

    def parse_float(s):
        if len(s) > max_num:
            raise JsonError("json-number-too-long")
        f = float(s)
        if f in (float("inf"), float("-inf")):
            raise JsonError("json-number-range")
        return f

    try:
        value = json.loads(text, object_pairs_hook=_pairs_hook, parse_constant=_constant,
                           parse_int=parse_int, parse_float=parse_float)
    except JsonError:
        raise
    except (ValueError, RecursionError):
        raise JsonError("json-syntax") from None
    _check_surrogates(value)
    return value


def read_json(path, limits):
    """Read a file with the hardened rules. The size is checked before reading."""
    size = os.stat(path).st_size
    if size > limits["max_file_bytes"]:
        raise JsonError("json-too-large")
    with open(path, "rb") as f:
        data = f.read(limits["max_file_bytes"] + 1)
    return loads_bytes(data, limits)


def dumps_compact(value):
    """Compact UTF-8 JSON text for published files."""
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def dumps_pretty(value):
    """Indented JSON text with a final newline, for files in the repository."""
    return json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2) + "\n"


def dumps_ascii(value):
    """ASCII-only JSON text (used for JavaScript snapshot files)."""
    return json.dumps(value, ensure_ascii=True, allow_nan=False, separators=(",", ":"))


def write_text(path, text):
    """Write UTF-8 text without BOM and with LF line endings."""
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def canonical(value):
    """Stable text form used to compare two JSON values."""
    return json.dumps(value, ensure_ascii=True, allow_nan=False, sort_keys=True, separators=(",", ":"))
