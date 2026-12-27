"""GitHub REST access behind one small interface.

A transport has one method:

    request(method, path, params=None, body=None) -> (status, value)

path is relative to the API root and starts with "/"; params is a dict of
query parameters; body and value are JSON values (value None for an empty
response). The real transport is gh_http.HttpTransport, the only module that
opens a network connection; automation.py creates it only with --execute.
Tests and dry runs use a transport that serves recorded responses.

GitHub wraps a transport. Read methods always go to the transport. Every
mutating method goes through _mutate(): without execute=True it only records
and prints what it would send and returns None, so a dry run performs no
mutating call at all.
"""

import base64
import json
import re
import sys
import time

# Patterns without ^ and $: they are only ever applied with fullmatch.
LOGIN_RE = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})(?:\[bot\])?")
SHA_RE = re.compile(r"[0-9a-f]{40}")
BRANCH_RE = re.compile(r"[A-Za-z0-9._-]{1,64}(?:/[A-Za-z0-9._-]{1,64}){0,3}")
LABEL_RE = re.compile(r"[a-z][a-z0-9-]{0,49}")
MAX_PAGES = 30          # 30 pages of 100 = the 3000-entry cut of the files API
PER_PAGE = 100
# The answer's "message" field in a log line: at most this many characters (GitHub's own text)
MESSAGE_CHARS = 200
# A content-creating request of publishing (the rate_retry=True calls) that GitHub refuses with 403 or 429 and a
# rate-limit signature (Retry-After, x-ratelimit-remaining 0, or a message that contains "rate limit") is sent
# once more after a wait (rate_limit_wait): Retry-After seconds; with x-ratelimit-remaining 0, until
# x-ratelimit-reset; with only the message, RATE_RETRY_DEFAULT_WAIT seconds (GitHub's "Rate limits for the REST
# API": "Otherwise, wait for at least one minute before retrying"). A wait longer than RATE_RETRY_MAX_WAIT is not
# made, and any other refusal is not retried: the request fails as before.
RATE_RETRY_MAX_WAIT = 90
RATE_RETRY_DEFAULT_WAIT = 60
_HEADER_VALUE_RE = re.compile(r"[0-9]{1,10}")


class ApiError(Exception):
    """A failed GitHub request (status 0: refused or failed before an answer arrived). method and path name the
    request (path without the query; GitHub.* fills them in for errors of the transport); None when the error
    did not come from a request. github_message: the first MESSAGE_CHARS characters of the "message" field of
    GitHub's answer (control characters replaced by spaces); retry_after, ratelimit_remaining: the values of the
    answer's Retry-After and x-ratelimit-remaining headers (digits only; None when absent or of another form)."""

    def __init__(self, status, what="", method=None, path=None):
        super().__init__("%s %s" % (status, what))
        self.status = status
        self.what = what
        self.method = method
        self.path = path
        self.github_message = None
        self.retry_after = None
        self.ratelimit_remaining = None
        # for a refused content-creating publish request (rate_retry): the content-creating requests of this
        # publish that had succeeded before it (GitHub.content_writes)
        self.completed_requests = None

    def log_fields(self):
        """status, method and path for a log line (never the token, a request body or query values; the path
        is built by the tools from numbers, shas, branch names, logins and fixed words), plus detail when what
        says more than the method and the path (for example "bad path" or "unreachable"), and, when the answer
        had them, github_message (GitHub's own text from the answer, cut to MESSAGE_CHARS), retry_after and
        ratelimit_remaining (header values, digits only)."""
        rec = {"status": int(self.status) if isinstance(self.status, int) and not isinstance(self.status, bool)
               else 0, "method": self.method, "path": self.path}
        if isinstance(self.what, str) and self.what and self.what != "%s %s" % (self.method, self.path):
            rec["detail"] = self.what
        if isinstance(self.github_message, str) and self.github_message:
            rec["github_message"] = self.github_message
        for name in ("retry_after", "ratelimit_remaining"):
            value = getattr(self, name)
            if isinstance(value, str) and _HEADER_VALUE_RE.fullmatch(value):
                rec[name] = value
        if isinstance(self.completed_requests, int) and not isinstance(self.completed_requests, bool):
            rec["completed_requests"] = self.completed_requests
        return rec


def answer_message(value):
    """The first MESSAGE_CHARS characters of the "message" field of a GitHub answer, control characters replaced
    by spaces; None when the answer has no such text."""
    msg = value.get("message") if isinstance(value, dict) else None
    if not isinstance(msg, str) or not msg:
        return None
    return "".join(" " if ord(ch) < 32 or 127 <= ord(ch) < 160 else ch for ch in msg[:MESSAGE_CHARS])


def _header(headers, name):
    v = headers.get(name) if isinstance(headers, dict) else None
    return v if isinstance(v, str) and _HEADER_VALUE_RE.fullmatch(v) else None


def rate_limit_wait(status, value, headers, now):
    """Seconds to wait before the single retry of a refused content-creating publish request, or None (no retry).
    Only status 403 or 429 with a rate-limit signature, in this order: Retry-After (its seconds);
    x-ratelimit-remaining 0 (until x-ratelimit-reset, epoch seconds, compared with now; without a usable reset no
    retry); a message that contains "rate limit" (RATE_RETRY_DEFAULT_WAIT). A wait longer than RATE_RETRY_MAX_WAIT
    gives None."""
    if status not in (403, 429):
        return None
    retry_after = _header(headers, "retry-after")
    if retry_after is not None:
        seconds = int(retry_after)
    elif _header(headers, "x-ratelimit-remaining") == "0":
        reset = _header(headers, "x-ratelimit-reset")
        if reset is None:
            return None
        seconds = max(int(reset) - int(now), 1)
    elif "rate limit" in (answer_message(value) or "").casefold():
        seconds = RATE_RETRY_DEFAULT_WAIT
    else:
        return None
    return seconds if seconds <= RATE_RETRY_MAX_WAIT else None


def check_path(path):
    """Raise ApiError(0, "bad path") unless path is a request path the transport may send.

    Refused: a path that does not start with "/" (appended to the API root it could change the host, for
    example ".example.org/x"); an empty segment ("//" anywhere, or a trailing "/"); a "." or ".." segment (a
    dot-segment that a server or a proxy may resolve, so that the request reaches another endpoint than the one
    the tools built and checked). Accepted: ".." inside a segment, as in the compare form "<sha>...<sha>".
    "?", "#", "%" and other characters need no check here: the transport percent-encodes them, so they stay
    part of the path. Used by gh_http.HttpTransport and by the tests' fake transport."""
    if not isinstance(path, str) or not path.startswith("/"):
        raise ApiError(0, "bad path")
    if any(seg in ("", ".", "..") for seg in path[1:].split("/")):
        raise ApiError(0, "bad path")


def _check(cond, what):
    if not cond:
        raise ApiError(0, "bad-argument:" + what)


class GitHub:
    def __init__(self, transport, repo, execute=False, out=None, sleep=None):
        _check(re.fullmatch(r"[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}", repo or "") is not None, "repo")
        self.t = transport
        self.repo = repo
        self.execute = execute
        self.planned = []          # mutating calls of a dry run, in order
        self.out = out if out is not None else sys.stdout
        # the wait between two reads (collect: mergeable not computed yet): sleep, else the transport's own
        # sleep(seconds) when it has one (the tests' fake records the wait instead of sleeping), else time.sleep
        self._sleep = sleep or getattr(transport, "sleep", None) or time.sleep
        # the time in epoch seconds (rate_limit_wait with x-ratelimit-reset): the transport's own clock() when it
        # has one (the tests' fake), else time.time
        self._clock = getattr(transport, "clock", None) or time.time
        # content-creating requests of publishing (rate_retry=True) that succeeded; automation.publish sets it to
        # 0 at its start, and a refused one carries the count (ApiError.completed_requests)
        self.content_writes = 0
        self._headers = {}

    def wait(self, seconds):
        self._sleep(seconds)

    # ----- plumbing ------------------------------------------------------
    def _send(self, method, path, params, body):
        """The transport's request; an ApiError of the transport (refused path, network, redirect, not JSON) gets
        the method and the path of the request. The answer's headers that the transport kept (its last_headers:
        retry-after, x-ratelimit-remaining, x-ratelimit-reset) are kept in self._headers."""
        self._headers = {}
        try:
            answer = self.t.request(method, path, params, body)
        except ApiError as e:
            if e.method is None:
                e.method, e.path = method, path
            raise
        headers = getattr(self.t, "last_headers", None)
        self._headers = dict(headers) if isinstance(headers, dict) else {}
        return answer

    def _error(self, status, method, path, value):
        """The ApiError of a refused request, with GitHub's message and the rate-limit headers of the answer."""
        e = ApiError(status, method + " " + path, method, path)
        e.github_message = answer_message(value)
        e.retry_after = _header(self._headers, "retry-after")
        e.ratelimit_remaining = _header(self._headers, "x-ratelimit-remaining")
        return e

    def _get(self, path, params=None, allow_404=False):
        status, value = self._send("GET", path, params, None)
        if allow_404 and status == 404:
            return None
        if not 200 <= status < 300:
            raise self._error(status, "GET", path, value)
        return value

    def _mutate(self, method, path, body, rate_retry=False):
        """rate_retry: a content-creating request of publishing; refused with a rate-limit signature
        (rate_limit_wait), it is sent once more after the wait. Other requests are never sent twice."""
        if not self.execute:
            rec = {"would": method, "path": path, "body": body}
            self.planned.append(rec)
            self.out.write(json.dumps(rec, ensure_ascii=True, sort_keys=True) + "\n")
            return None
        try:
            status, value = self._send(method, path, None, body)
            if rate_retry and not 200 <= status < 300:
                seconds = rate_limit_wait(status, value, self._headers, self._clock())
                if seconds is not None:
                    self.wait(seconds)
                    status, value = self._send(method, path, None, body)
            if not 200 <= status < 300:
                raise self._error(status, method, path, value)
        except ApiError as e:
            if rate_retry:
                e.completed_requests = self.content_writes
            raise
        if rate_retry:
            self.content_writes += 1
        return value

    def _r(self, tail):
        return "/repos/%s%s" % (self.repo, tail)

    def _pages(self, path, params=None, key=None, max_pages=MAX_PAGES):
        """All entries of a paginated list (page numbers; stops at a short page or max_pages)."""
        out = []
        for page in range(1, max_pages + 1):
            p = dict(params or {}, per_page=str(PER_PAGE), page=str(page))
            value = self._get(path, p)
            entries = value.get(key) if key else value
            if not isinstance(entries, list):
                raise ApiError(0, "not-a-list " + path, "GET", path)
            out.extend(entries)
            if len(entries) < PER_PAGE:
                break
        return out

    # ----- reads ---------------------------------------------------------
    def get_pull(self, number):
        return self._get(self._r("/pulls/%d" % number))

    def list_pull_files(self, number):
        return self._pages(self._r("/pulls/%d/files" % number))

    def get_issue(self, number):
        return self._get(self._r("/issues/%d" % number))

    def list_issue_comments(self, number):
        return self._pages(self._r("/issues/%d/comments" % number))

    def get_user(self, login):
        _check(LOGIN_RE.fullmatch(login or "") is not None, "login")
        return self._get("/users/%s" % login)

    def get_ref(self, branch):
        """Commit sha of a branch, or None when the branch does not exist."""
        _check(BRANCH_RE.fullmatch(branch or "") is not None, "branch")
        value = self._get(self._r("/git/ref/heads/%s" % branch), allow_404=True)
        if value is None:
            return None
        sha = value.get("object", {}).get("sha") if isinstance(value, dict) else None
        _check(isinstance(sha, str) and SHA_RE.fullmatch(sha) is not None, "ref sha")
        return sha

    def get_commit(self, sha):
        _check(SHA_RE.fullmatch(sha or "") is not None, "sha")
        return self._get(self._r("/git/commits/%s" % sha))

    def get_tree(self, sha):
        _check(SHA_RE.fullmatch(sha or "") is not None, "sha")
        return self._get(self._r("/git/trees/%s" % sha), {"recursive": "1"})

    def get_blob(self, sha):
        _check(SHA_RE.fullmatch(sha or "") is not None, "sha")
        path = self._r("/git/blobs/%s" % sha)
        value = self._get(path)
        if not isinstance(value, dict) or value.get("encoding") != "base64" or not isinstance(value.get("content"), str):
            raise ApiError(0, "blob encoding", "GET", path)
        try:
            return base64.b64decode(value["content"].replace("\n", ""), validate=True)
        except ValueError:
            raise ApiError(0, "blob base64", "GET", path) from None

    def list_open_issues(self, label):
        """Open Issues and pull requests with the label (the Issues API lists both)."""
        _check(LABEL_RE.fullmatch(label or "") is not None, "label")
        return self._pages(self._r("/issues"), {"state": "open", "labels": label})

    def list_closed_issues(self, label, limit):
        """The `limit` oldest closed Issues and pull requests with the label (sort created, direction asc): one
        page, so one call whatever their number."""
        _check(LABEL_RE.fullmatch(label or "") is not None, "label")
        _check(isinstance(limit, int) and not isinstance(limit, bool) and 1 <= limit <= PER_PAGE, "limit")
        value = self._get(self._r("/issues"), {"state": "closed", "labels": label, "sort": "created",
                                               "direction": "asc", "per_page": str(limit), "page": "1"})
        if not isinstance(value, list):
            raise ApiError(0, "not-a-list /issues", "GET", self._r("/issues"))
        return value

    def search_issues(self, query):
        return self._pages("/search/issues", {"q": query}, key="items", max_pages=10)

    def search_issues_checked(self, query, max_pages=10):
        """(items, incomplete): incomplete is true when any page reported incomplete_results (the search timed
        out on GitHub's side, so items may be missing). At most max_pages pages of 100 (10 = the search API's
        limit of 1,000 results)."""
        out, incomplete = [], False
        for page in range(1, max_pages + 1):
            value = self._get("/search/issues", {"q": query, "per_page": str(PER_PAGE), "page": str(page)})
            entries = value.get("items") if isinstance(value, dict) else None
            if not isinstance(entries, list):
                raise ApiError(0, "not-a-list /search/issues", "GET", "/search/issues")
            if value.get("incomplete_results") is not False:
                incomplete = True
            out.extend(entries)
            if len(entries) < PER_PAGE:
                break
        return out, incomplete

    def list_open_pulls_from(self, branch):
        """Open pull requests of this repository whose head is the branch `branch` of this repository."""
        _check(BRANCH_RE.fullmatch(branch or "") is not None, "branch")
        owner = self.repo.split("/", 1)[0]
        return self._pages(self._r("/pulls"), {"state": "open", "head": "%s:%s" % (owner, branch)}, max_pages=1)

    def list_pulls_from(self, branch):
        """Pull requests of this repository in any state (open, closed, merged) whose head is the branch `branch`
        of this repository (one page)."""
        _check(BRANCH_RE.fullmatch(branch or "") is not None, "branch")
        owner = self.repo.split("/", 1)[0]
        return self._pages(self._r("/pulls"), {"state": "all", "head": "%s:%s" % (owner, branch)}, max_pages=1)

    def list_labels(self):
        """The labels of the repository (name, color, description)."""
        return self._pages(self._r("/labels"))

    def list_commits(self, branch, since):
        _check(BRANCH_RE.fullmatch(branch or "") is not None, "branch")
        return self._pages(self._r("/commits"), {"sha": branch, "since": since}, max_pages=10)

    def compare(self, base, head):
        _check(SHA_RE.fullmatch(base or "") is not None and SHA_RE.fullmatch(head or "") is not None, "sha")
        value = self._get(self._r("/compare/%s...%s" % (base, head)))
        return value.get("status") if isinstance(value, dict) else None

    def merge_base(self, base, head):
        """(merge base commit sha, its tree sha) of two commits, both named by sha: the merge_base_commit of
        "compare <base>...<head>". An answer without both shas raises ApiError (the judgment holds and retries);
        the files and commits of the answer are not used."""
        _check(SHA_RE.fullmatch(base or "") is not None and SHA_RE.fullmatch(head or "") is not None, "sha")
        path = self._r("/compare/%s...%s" % (base, head))
        value = self._get(path)
        mb = value.get("merge_base_commit") if isinstance(value, dict) else None
        sha = mb.get("sha") if isinstance(mb, dict) else None
        tree = ((mb.get("commit") or {}).get("tree") or {}).get("sha") if isinstance(mb, dict) else None
        if not (isinstance(sha, str) and SHA_RE.fullmatch(sha) and isinstance(tree, str) and SHA_RE.fullmatch(tree)):
            raise ApiError(0, "compare merge base", "GET", path)
        return sha, tree

    # ----- mutating ------------------------------------------------------
    def create_comment(self, number, body):
        return self._mutate("POST", self._r("/issues/%d/comments" % number), {"body": body})

    def update_comment(self, comment_id, body):
        return self._mutate("PATCH", self._r("/issues/comments/%d" % comment_id), {"body": body})

    def set_labels(self, number, labels):
        for lb in labels:
            _check(isinstance(lb, str) and len(lb) <= 50, "label")
        return self._mutate("PUT", self._r("/issues/%d/labels" % number), {"labels": sorted(labels)})

    def merge_pull(self, number, sha, title, message):
        _check(SHA_RE.fullmatch(sha or "") is not None, "sha")
        return self._mutate("PUT", self._r("/pulls/%d/merge" % number),
                            {"sha": sha, "merge_method": "squash", "commit_title": title,
                             "commit_message": message})

    def close_pull(self, number):
        """Close a pull request without merging it (the head branch is not touched)."""
        return self._mutate("PATCH", self._r("/pulls/%d" % number), {"state": "closed"})

    def create_label(self, name, color, description):
        """Create one label (never edits or deletes one)."""
        _check(LABEL_RE.fullmatch(name or "") is not None, "label")
        _check(re.fullmatch(r"[0-9a-f]{6}", color or "") is not None, "color")
        _check(isinstance(description, str) and len(description) <= 100, "description")
        return self._mutate("POST", self._r("/labels"), {"name": name, "color": color, "description": description})

    def create_issue(self, title, body, labels):
        return self._mutate("POST", self._r("/issues"), {"title": title, "body": body, "labels": labels})

    def update_issue(self, number, body=None, state=None):
        b = {}
        if body is not None:
            b["body"] = body
        if state is not None:
            b["state"] = state
        return self._mutate("PATCH", self._r("/issues/%d" % number), b)

    def create_pull(self, title, head, base, body):
        _check(BRANCH_RE.fullmatch(head or "") is not None and BRANCH_RE.fullmatch(base or "") is not None, "branch")
        return self._mutate("POST", self._r("/pulls"), {"title": title, "head": head, "base": base, "body": body})

    # rate_retry (automation.publish only): see RATE_RETRY_MAX_WAIT and _mutate

    def create_blob(self, data, rate_retry=False):
        return self._mutate("POST", self._r("/git/blobs"),
                            {"content": base64.b64encode(data).decode("ascii"), "encoding": "base64"}, rate_retry)

    def create_tree(self, entries, base_tree=None, rate_retry=False):
        """entries: tree entries with "sha", or with "content" (a text; GitHub writes the blob of its UTF-8
        bytes: automation.inline_text says which files may be sent so)."""
        body = {"tree": entries}
        if base_tree is not None:
            body["base_tree"] = base_tree
        return self._mutate("POST", self._r("/git/trees"), body, rate_retry)

    def create_commit(self, message, tree, parents, rate_retry=False):
        return self._mutate("POST", self._r("/git/commits"), {"message": message, "tree": tree, "parents": parents},
                            rate_retry)

    def create_ref(self, branch, sha, rate_retry=False):
        _check(BRANCH_RE.fullmatch(branch or "") is not None, "branch")
        return self._mutate("POST", self._r("/git/refs"), {"ref": "refs/heads/" + branch, "sha": sha}, rate_retry)

    def update_ref(self, branch, sha, rate_retry=False):
        """Fast-forward only (force is always false)."""
        _check(BRANCH_RE.fullmatch(branch or "") is not None, "branch")
        return self._mutate("PATCH", self._r("/git/refs/heads/%s" % branch), {"sha": sha, "force": False},
                            rate_retry)

    def force_update_issue_branch(self, prefix, branch, sha):
        """Move the branch of a form Issue (<prefix><Issue number>, prefix: policy/automerge.json
        repository.issue_branch_prefix) to the commit sha, also when that is not a fast-forward (force true).
        Used by automation.reapply_submission (update_ref never forces). Refused before anything is sent: an
        empty prefix or one that is not a branch name, a branch that does not start with the prefix or whose rest
        is not an Issue number, a sha that is not 40 hex digits."""
        _check(isinstance(prefix, str) and prefix != ""
               and BRANCH_RE.fullmatch(prefix.rstrip("/-_.") or "") is not None, "prefix")
        _check(isinstance(branch, str) and branch.startswith(prefix)
               and re.fullmatch(r"[1-9][0-9]{0,8}", branch[len(prefix):]) is not None
               and BRANCH_RE.fullmatch(branch) is not None, "branch")
        _check(SHA_RE.fullmatch(sha or "") is not None, "sha")
        return self._mutate("PATCH", self._r("/git/refs/heads/%s" % branch), {"sha": sha, "force": True})

    def dispatch_workflow(self, workflow_file, ref):
        _check(re.fullmatch(r"[a-z][a-z0-9-]{0,40}\.yml", workflow_file or "") is not None, "workflow")
        return self._mutate("POST", self._r("/actions/workflows/%s/dispatches" % workflow_file), {"ref": ref})


def git_blob_sha(data):
    """The git object id of a blob with this content (what tree listings show)."""
    import hashlib
    h = hashlib.sha1()
    h.update(b"blob %d\0" % len(data))
    h.update(data)
    return h.hexdigest()


TREE_LEAF_MODES = frozenset(["100644", "100755", "120000", "160000"])


def git_tree_sha(leaves):
    """The git object id of the root tree that holds exactly these entries, or None when they do not form a tree.

    leaves: {path: (mode, sha)} of every non-directory entry (a recursive tree listing without its "tree"
    entries): mode one of TREE_LEAF_MODES, sha a 40-digit object id. The directories follow from the paths.
    None when a path is empty or has an empty segment, when a path is both an entry and a directory of another
    entry, or when a mode or sha has another form. Git's own rules: entries sorted by name as bytes, a directory
    compared as its name followed by "/", directory mode written as "40000"."""
    import hashlib
    root = {}
    for path, value in leaves.items():
        if not isinstance(path, str) or not isinstance(value, tuple) or len(value) != 2:
            return None
        mode, sha = value
        if mode not in TREE_LEAF_MODES or not isinstance(sha, str) or not SHA_RE.fullmatch(sha):
            return None
        parts = path.split("/")
        if any(p in ("", ".", "..") for p in parts):
            return None
        node = root
        for p in parts[:-1]:
            child = node.setdefault(p, {})
            if not isinstance(child, dict):
                return None
            node = child
        if parts[-1] in node:
            return None
        node[parts[-1]] = (mode, sha)

    def write(node):
        items = []
        for name, child in node.items():
            raw = name.encode("utf-8")
            if isinstance(child, dict):
                items.append((raw + b"/", b"40000", raw, write(child)))
            else:
                items.append((raw, child[0].encode("ascii"), raw, child[1]))
        body = b"".join(mode + b" " + raw + b"\0" + bytes.fromhex(sha) for _key, mode, raw, sha in sorted(items))
        h = hashlib.sha1()
        h.update(b"tree %d\0" % len(body))
        h.update(body)
        return h.hexdigest()

    return write(root)
