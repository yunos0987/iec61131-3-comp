"""Every request path that gh.GitHub builds goes through the real transport (gh_http.HttpTransport) up to the point
where the HTTP library would send it; only the opener's network call is replaced. The transport's path check
(gh.check_path) once refused the compare path "<sha>...<sha>" while the tests' fake accepted it, so publishing
worked once and then failed at every later run. The fake now runs the same check (tests/fakegh.py).

No test here opens a network connection: the opener is a stub that records the request.
"""

import inspect
import json
import unittest

from tests.fakegh import FakeGitHub
from tools.compat import gh as gh_mod
from tools.compat.gh import ApiError, GitHub, check_path
from tools.compat.gh_http import API_ROOT, HttpTransport

REPO = "OWNER/REPO"
R = "/repos/" + REPO
SHA_A = "a" * 40
SHA_B = "b" * 40


class _Answer:
    def __init__(self, status, raw):
        self.status = status
        self._raw = raw

    def read(self, _n=-1):
        return self._raw

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class StubOpener:
    """Stands in for the opener's network call: records each request and answers with the given JSON value."""

    def __init__(self, value=None, status=200):
        self.requests = []
        self.value = value
        self.status = status

    def open(self, req, timeout=None):
        self.requests.append(req)
        return _Answer(self.status, json.dumps(self.value).encode("utf-8") if self.value is not None else b"")


def transport(value=None, status=200):
    t = HttpTransport(token="test-token-not-real")
    t._opener = StubOpener(value, status)
    return t


# method of gh.GitHub -> (arguments, HTTP method, path, query or None, answer of the stub)
# The table covers every public method of gh.GitHub that sends a request (checked by test_table_is_complete).
CASES = {
    "get_pull": ((7,), "GET", R + "/pulls/7", None, {}),
    "list_pull_files": ((7,), "GET", R + "/pulls/7/files", "page=1&per_page=100", []),
    "get_issue": ((7,), "GET", R + "/issues/7", None, {}),
    "list_issue_comments": ((7,), "GET", R + "/issues/7/comments", "page=1&per_page=100", []),
    "get_user": (("github-actions[bot]",), "GET", "/users/github-actions[bot]", None, {}),
    "get_ref": (("compat/issue-18",), "GET", R + "/git/ref/heads/compat/issue-18", None, {"object": {"sha": SHA_A}}),
    "get_commit": ((SHA_A,), "GET", R + "/git/commits/" + SHA_A, None, {}),
    "get_tree": ((SHA_A,), "GET", R + "/git/trees/" + SHA_A, "recursive=1", {}),
    "get_blob": ((SHA_A,), "GET", R + "/git/blobs/" + SHA_A, None, {"encoding": "base64", "content": ""}),
    "list_open_issues": (("merge-queued",), "GET", R + "/issues",
                         "labels=merge-queued&page=1&per_page=100&state=open", []),
    "list_closed_issues": (("merge-queued", 5), "GET", R + "/issues",
                           "direction=asc&labels=merge-queued&page=1&per_page=5&sort=created&state=closed", []),
    "search_issues": (("repo:OWNER/REPO is:open",), "GET", "/search/issues",
                      "page=1&per_page=100&q=repo%3AOWNER%2FREPO+is%3Aopen", {"items": []}),
    "search_issues_checked": (("repo:OWNER/REPO is:open",), "GET", "/search/issues",
                              "page=1&per_page=100&q=repo%3AOWNER%2FREPO+is%3Aopen",
                              {"items": [], "incomplete_results": False}),
    "list_open_pulls_from": (("compat/issue-18",), "GET", R + "/pulls",
                             "head=OWNER%3Acompat%2Fissue-18&page=1&per_page=100&state=open", []),
    "list_pulls_from": (("compat/issue-18",), "GET", R + "/pulls",
                        "head=OWNER%3Acompat%2Fissue-18&page=1&per_page=100&state=all", []),
    "list_labels": ((), "GET", R + "/labels", "page=1&per_page=100", []),
    "list_commits": (("main", "2026-11-21T00:00:00Z"), "GET", R + "/commits",
                     "page=1&per_page=100&sha=main&since=2026-11-21T00%3A00%3A00Z", []),
    "compare": ((SHA_A, SHA_B), "GET", R + "/compare/%s...%s" % (SHA_A, SHA_B), None, {"status": "ahead"}),
    "merge_base": ((SHA_A, SHA_B), "GET", R + "/compare/%s...%s" % (SHA_A, SHA_B), None,
                   {"merge_base_commit": {"sha": SHA_A, "commit": {"tree": {"sha": SHA_B}}}}),
    "create_comment": ((7, "text"), "POST", R + "/issues/7/comments", None, {}),
    "update_comment": ((6000001, "text"), "PATCH", R + "/issues/comments/6000001", None, {}),
    "set_labels": ((7, ["hold-retry"]), "PUT", R + "/issues/7/labels", None, []),
    "merge_pull": ((7, SHA_A, "title", "message"), "PUT", R + "/pulls/7/merge", None, {}),
    "close_pull": ((7,), "PATCH", R + "/pulls/7", None, {}),
    "create_label": (("hold-retry", "ededed", "held"), "POST", R + "/labels", None, {}),
    "create_issue": (("title", "body", ["review-queue"]), "POST", R + "/issues", None, {}),
    "update_issue": ((7,), "PATCH", R + "/issues/7", None, {}),
    "create_pull": (("title", "compat/issue-18", "main", "body"), "POST", R + "/pulls", None, {}),
    "create_blob": ((b"data",), "POST", R + "/git/blobs", None, {}),
    "create_tree": (([],), "POST", R + "/git/trees", None, {}),
    "create_commit": (("message", SHA_A, [SHA_B]), "POST", R + "/git/commits", None, {}),
    "create_ref": (("dist", SHA_A), "POST", R + "/git/refs", None, {}),
    "update_ref": (("dist", SHA_A), "PATCH", R + "/git/refs/heads/dist", None, {}),
    "force_update_issue_branch": (("compat/issue-", "compat/issue-18", SHA_A), "PATCH",
                                  R + "/git/refs/heads/compat/issue-18", None, {}),
    "dispatch_workflow": (("sweep.yml", "main"), "POST", R + "/actions/workflows/sweep.yml/dispatches", None, {}),
}


class EveryPathShapeTest(unittest.TestCase):
    def test_table_is_complete(self):
        """A new request method of gh.GitHub needs a row here (so no path shape escapes the transport test)."""
        public = {n for n, f in inspect.getmembers(GitHub, inspect.isfunction) if not n.startswith("_")}
        self.assertEqual(public - {"wait"}, set(CASES))

    def test_each_path_reaches_the_network_call_with_its_url(self):
        for name, (args, method, path, query, answer) in sorted(CASES.items()):
            with self.subTest(name):
                t = transport(answer)
                g = GitHub(t, REPO, execute=True)
                getattr(g, name)(*args)
                self.assertEqual(len(t._opener.requests), 1)
                req = t._opener.requests[0]
                self.assertEqual(req.get_method(), method)
                self.assertEqual(req.full_url, API_ROOT + path + ("?" + query if query else ""))

    def test_forced_update_request_body(self):
        """The forced update of a form Issue's branch (automation.reapply_submission): the transport's path check
        accepts it and the body asks for force."""
        t = transport({})
        g = GitHub(t, REPO, execute=True)
        g.force_update_issue_branch("compat/issue-", "compat/issue-18", SHA_A)
        req = t._opener.requests[0]
        self.assertEqual((req.get_method(), json.loads(req.data.decode("utf-8"))),
                         ("PATCH", {"sha": SHA_A, "force": True}))

    def test_forced_update_refuses_branches_outside_the_prefix(self):
        """Nothing is sent for a branch that is not <prefix><Issue number>, or for an empty or odd prefix."""
        refused = [
            ("compat/issue-", "main", SHA_A),
            ("compat/issue-", "dist", SHA_A),
            ("compat/issue-", "compat/issue-", SHA_A),
            ("compat/issue-", "compat/issue-0", SHA_A),
            ("compat/issue-", "compat/issue-18x", SHA_A),
            ("compat/issue-", "compat/issue-18/x", SHA_A),
            ("compat/issue-", "compat/issue-1234567890", SHA_A),
            ("compat/issue-", "other/issue-18", SHA_A),
            ("compat/issue-", "compat/issue-../../main", SHA_A),
            ("", "18", SHA_A),
            ("", "main", SHA_A),
            (None, "compat/issue-18", SHA_A),
            ("compat/issue-", "compat/issue-18", "main"),
            ("compat/issue-", None, SHA_A),
        ]
        for args in refused:
            with self.subTest(args):
                t = transport({})
                g = GitHub(t, REPO, execute=True)
                with self.assertRaises(ApiError) as cm:
                    g.force_update_issue_branch(*args)
                self.assertTrue(cm.exception.what.startswith("bad-argument:"), cm.exception.what)
                self.assertEqual(t._opener.requests, [])

    def test_compare_request(self):
        """The compare request of publish (dist exists and its source commit differs from main)."""
        t = transport({"status": "behind"})
        g = GitHub(t, REPO, execute=True)
        self.assertEqual(g.compare(SHA_A, SHA_B), "behind")
        self.assertEqual(t._opener.requests[0].full_url,
                         "https://api.github.com/repos/OWNER/REPO/compare/%s...%s" % (SHA_A, SHA_B))


class RefusedPathTest(unittest.TestCase):
    """What the path check still refuses: nothing reaches the network call."""

    REFUSED = [
        "repos/OWNER/REPO/pulls/1",          # no leading slash
        ".example.org/x",                    # appended to the root, this would change the host
        "/repos//OWNER/REPO",                # empty segment
        "/repos/OWNER/REPO/",                # trailing slash (empty last segment)
        "/repos/OWNER/REPO/./pulls/1",       # "." segment
        "/repos/OWNER/REPO/git/ref/heads/../../../../user",   # ".." segments
        "/..",
        "/repos/OWNER/REPO/..",
    ]

    def test_refused_before_sending(self):
        for path in self.REFUSED:
            with self.subTest(path):
                t = transport({})
                with self.assertRaises(ApiError) as cm:
                    t.request("GET", path)
                self.assertEqual((cm.exception.status, cm.exception.what), (0, "bad path"))
                self.assertEqual(t._opener.requests, [])

    def test_refused_path_names_the_request(self):
        """A branch name with a ".." segment passes gh.BRANCH_RE but is refused by the transport; the error
        carries the method and the path (for the api-error line)."""
        t = transport({})
        g = GitHub(t, REPO, execute=True)
        with self.assertRaises(ApiError) as cm:
            g.get_ref("a/../b")
        e = cm.exception
        self.assertEqual((e.status, e.method, e.path), (0, "GET", R + "/git/ref/heads/a/../b"))
        self.assertEqual(e.log_fields(), {"status": 0, "method": "GET", "path": R + "/git/ref/heads/a/../b",
                                          "detail": "bad path"})
        self.assertEqual(t._opener.requests, [])

    def test_accepted_forms(self):
        for path in ("/a/b...c", "/a/x..y", "/a/.x", "/a/x."):
            check_path(path)

    def test_special_characters_stay_in_the_path(self):
        """?, # and % are percent-encoded by the transport, so they cannot start a query or a fragment and an
        encoded dot-segment cannot be decoded by the server into a real one."""
        t = transport({})
        t.request("GET", "/a/b?c#d%2e%2e")
        self.assertEqual(t._opener.requests[0].full_url, API_ROOT + "/a/b%3Fc%23d%252e%252e")


class BrokenAnswerTest(unittest.TestCase):
    """An answer that breaks off (http.client.HTTPException, which is no OSError and is not wrapped by urllib) is
    ApiError(0, "unreachable") like a connection failure, not a traceback."""

    def test_http_exceptions_are_unreachable(self):
        from tools.compat import gh_http
        http = gh_http.http     # through gh_http: tests import no network module (tests/test_core.py)

        class _Broken(_Answer):
            def read(self, _n=-1):
                raise http.client.IncompleteRead(b"{")

        class _Opener(StubOpener):
            def __init__(self, error):
                super().__init__()
                self.error = error

            def open(self, req, timeout=None):
                if self.error == "status":
                    raise http.client.BadStatusLine("x")
                return _Broken(200, b"")

        for error in ("status", "read"):
            with self.subTest(error):
                t = HttpTransport(token="test-token-not-real")
                t._opener = _Opener(error)
                with self.assertRaises(ApiError) as cm:
                    t.request("GET", R + "/pulls/7")
                self.assertEqual((cm.exception.status, cm.exception.what), (0, "unreachable"))


class FakeRunsTheSameCheckTest(unittest.TestCase):
    def test_fake_refuses_what_the_transport_refuses(self):
        fake = FakeGitHub()
        for path in RefusedPathTest.REFUSED:
            with self.subTest(path):
                with self.assertRaises(ApiError):
                    fake.request("GET", path)
        self.assertEqual(fake.calls, [])

    def test_one_check_for_both(self):
        import tests.fakegh as fakegh
        from tools.compat import gh_http
        self.assertIs(fakegh.check_path, gh_mod.check_path)
        self.assertIs(gh_http.check_path, gh_mod.check_path)


if __name__ == "__main__":
    unittest.main()
