"""The real GitHub transport: the only module of this repository that opens a
network connection (checked by tests/test_p2_misc.py NegativeTest and
tests/test_core.py RepositoryRulesTest).

It is imported and constructed only by automation.py, and only when the
command line has --execute. The token is read from the GITHUB_TOKEN
environment variable and sent only to the API root (redirects are refused,
so the Authorization header never goes to another host). The request path is
checked by gh.check_path before anything is built (tests/test_transport_paths.py
sends every path shape of gh.GitHub through this class).
"""

import http.client
import json
import os
import urllib.error
import urllib.parse
import urllib.request

from .gh import ApiError, check_path
from .jsonio import JsonError, loads_bytes

API_ROOT = "https://api.github.com"
_READ_LIMITS = {"max_file_bytes": 64 * 1024 * 1024, "max_depth": 64, "max_number_chars": 32}
# The answer headers kept for the caller (gh.GitHub: the retry of a rate-limited publish request and the
# api-error line); no other header is kept
KEPT_HEADERS = ("retry-after", "x-ratelimit-remaining", "x-ratelimit-reset")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ApiError(code, "redirect refused")


class HttpTransport:
    def __init__(self, token=None, api_root=API_ROOT, timeout=30):
        token = token if token is not None else os.environ.get("GITHUB_TOKEN", "")
        if not token or "\n" in token or "\r" in token:
            raise ApiError(0, "GITHUB_TOKEN missing")
        if not api_root.startswith("https://"):
            raise ApiError(0, "api root must be https")
        self._token = token
        self._root = api_root.rstrip("/")
        self._timeout = timeout
        self._opener = urllib.request.build_opener(_NoRedirect())
        self.last_headers = {}      # KEPT_HEADERS of the last answer (lower-case names), set by every request

    @staticmethod
    def _kept(headers):
        out = {}
        for name in KEPT_HEADERS:
            value = headers.get(name) if headers is not None else None
            if isinstance(value, str):
                out[name] = value.strip()
        return out

    def request(self, method, path, params=None, body=None):
        self.last_headers = {}
        check_path(path)
        url = self._root + urllib.parse.quote(path, safe="/[]-._~")
        if params:
            url += "?" + urllib.parse.urlencode(sorted(params.items()))
        data = None
        headers = {"Accept": "application/vnd.github+json", "Authorization": "Bearer " + self._token,
                   "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "iec61131-3-compat-automation"}
        if body is not None:
            data = json.dumps(body, ensure_ascii=True, allow_nan=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with self._opener.open(req, timeout=self._timeout) as resp:
                status, raw = resp.status, resp.read(_READ_LIMITS["max_file_bytes"] + 1)
                self.last_headers = self._kept(getattr(resp, "headers", None))
        except urllib.error.HTTPError as e:
            status, raw = e.code, e.read(_READ_LIMITS["max_file_bytes"] + 1)
            self.last_headers = self._kept(e.headers)
        except (urllib.error.URLError, OSError, TimeoutError, http.client.HTTPException):
            # HTTPException: for example BadStatusLine or IncompleteRead of getresponse() or read()
            raise ApiError(0, "unreachable") from None
        if not raw.strip():
            return status, None
        try:
            return status, loads_bytes(raw, _READ_LIMITS)
        except JsonError:
            raise ApiError(status, "response is not JSON") from None
