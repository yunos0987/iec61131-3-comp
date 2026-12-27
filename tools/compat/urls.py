"""Source URL rule (policy/source-hosts.json; reason codes url-* in CONTRIBUTING.md).

A URL passes when it is https, has no userinfo, port, backslash, space,
control or non-ASCII character, no encoded slash, is already in canonical
form, and its host and path prefix are listed for the product in
policy/source-hosts.json. The function is pure; the same cases are in
tests/vectors/url-cases.json for the site's JavaScript.

Checks run in a fixed order and the first failing check is the result.

The list of hosts decides only which addresses become links. The validator accepts an address that fails
nothing but the list (UNLISTED: its host is not listed, its path does not start with a listed prefix, or its
query is not listed for that host) and stores it; the build marks it in the published data ("url_linked":
false, docs/dist-v1.md) and the site shows it as text, not as a link. Every other code is a refusal.
"""

import re

# Codes of check_url that only say "not on the list of hosts that become links" (see the module text).
UNLISTED = frozenset(["url-host-not-listed", "url-path-prefix", "url-query"])

_UNRESERVED = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")
_SUBDELIMS = frozenset("!$&'()*+,;=")
_PATH_CHARS = _UNRESERVED | _SUBDELIMS | frozenset(":@/%")
_QUERY_CHARS = _UNRESERVED | _SUBDELIMS | frozenset(":@/?%")
_HEX = frozenset("0123456789ABCDEFabcdef")
_HOST_RE = re.compile(r"^[a-z0-9](?:[a-z0-9\-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9\-]*[a-z0-9])?)+$")


def _check_percent(part):
    i = 0
    while i < len(part):
        if part[i] == "%":
            hx = part[i + 1:i + 3]
            if len(hx) != 2 or not all(c in _HEX for c in hx):
                return "url-not-canonical"
            value = int(hx, 16)
            if value in (0x2F, 0x5C):
                return "url-encoded-slash"
            if hx != hx.upper():
                return "url-not-canonical"
            if chr(value) in _UNRESERVED:
                return "url-not-canonical"
            i += 3
        else:
            i += 1
    return None


def check_url(url, hosts, max_length):
    """Return a reason code or None.

    hosts: list of {"host": str, "path_prefix": str, "query_params": [str]}
    for the product that owns the file.
    """
    if len(url) > max_length:
        return "url-too-long"
    for ch in url:
        if ord(ch) > 0x7F:
            return "url-non-ascii"
    for ch in url:
        if ord(ch) <= 0x20 or ord(ch) == 0x7F:
            return "url-whitespace"
    if "\\" in url:
        return "url-backslash"
    colon = url.find(":")
    if colon <= 0:
        return "url-scheme"
    scheme = url[:colon]
    if scheme.lower() != "https":
        return "url-scheme"
    if scheme != "https":
        return "url-not-canonical"
    rest = url[colon + 1:]
    if not rest.startswith("//"):
        return "url-not-canonical"
    rest = rest[2:]
    cut = len(rest)
    for sep in "/?#":
        j = rest.find(sep)
        if j != -1 and j < cut:
            cut = j
    auth, tail = rest[:cut], rest[cut:]
    if "@" in auth:
        return "url-userinfo"
    if ":" in auth:
        return "url-port"
    if auth == "" or "%" in auth or "[" in auth or "]" in auth:
        return "url-host-invalid"
    if auth.endswith("."):
        return "url-not-canonical"
    host = auth.lower()
    if not _HOST_RE.fullmatch(host):
        return "url-host-invalid"
    if all(label.isdigit() for label in host.split(".")):
        return "url-host-invalid"
    if auth != host:
        return "url-not-canonical"
    frag = None
    if "#" in tail:
        tail, frag = tail.split("#", 1)
    query = None
    if "?" in tail:
        tail, query = tail.split("?", 1)
    path = tail
    if path == "":
        return "url-not-canonical"
    for part, allowed in ((path, _PATH_CHARS), (query, _QUERY_CHARS), (frag, _QUERY_CHARS)):
        if part is None:
            continue
        code = _check_percent(part)
        if code:
            return code
        if any(c not in allowed for c in part):
            return "url-not-canonical"
    if any(seg in (".", "..") for seg in path.split("/")):
        return "url-not-canonical"
    if query is not None and query == "":
        return "url-not-canonical"
    if frag is not None and frag == "":
        return "url-not-canonical"
    entries = [e for e in hosts if e["host"] == host]
    if not entries:
        return "url-host-not-listed"
    matching = [e for e in entries if path.startswith(e["path_prefix"])]
    if not matching:
        return "url-path-prefix"
    if query is not None:
        names = []
        for pair in query.split("&"):
            name = pair.split("=", 1)[0]
            if name == "" or "=" not in pair:
                return "url-query"
            names.append(name)
        if len(set(names)) != len(names):
            return "url-query"
        if not any(all(n in e.get("query_params", []) for n in names) for e in matching):
            return "url-query"
    return None


def check_stored(url, hosts, max_length):
    """The verdict of the validator: check_url, with the codes of UNLISTED taken as accepted (None)."""
    c = check_url(url, hosts, max_length)
    return None if c in UNLISTED else c


def linked(url, hosts, max_length):
    """True when an accepted address becomes a link (check_url passes with the listed hosts)."""
    return check_url(url, hosts, max_length) is None
