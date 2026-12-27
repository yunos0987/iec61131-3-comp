"""Publishing without one request per file, the retry of a rate-limited publish request, the api-error detail
line, and the judgment of a form submission right after this run applied it again.

Seen on GitHub: with one "create a blob" request per output file (almost 200), a publish can be refused with 403
at such a request. After the forced update of a
re-applied form submission, the judgment in the same run held it with base-conflict again (GitHub's mergeable was
false or the pull request still showed the old head), so it merged one run later.

Part 1 (automation.publish): the output tree is written with "create a tree" requests whose entries carry the file
text (GitHub writes the blobs), in chunks of automation.PUBLISH_CHUNK_BYTES chained through base_tree; the tree id
GitHub returns must equal the git tree id of the files on disk before any commit or ref is written; a file that
automation.inline_text refuses goes as a blob request; content-creating publish requests are retried once after a
rate-limit answer; the api-error line carries GitHub's message, the rate-limit headers and the requests done.
Part 2 (collect.collect_pull reapplied): only for the pull request and head this run re-applied: wait for the new
head; GitHub's mergeable is not the verdict; the tools' own checks decide.
"""

import base64
import copy
import email.message
import io
import json
import os
import unittest
from unittest import mock

from tests import helpers
from tests.fakegh import R, FakeGitHub, read_dir
from tests.p2util import NOW, Scenario
from tests.test_d14_reapply_form_submissions import Base, support
from tools.compat import automation, collect, gh as gh_mod
from tools.compat.collect import CollectError, load_base_policy
from tools.compat.gh import ApiError, GitHub, git_blob_sha, git_tree_sha
from tools.compat.gh_http import HttpTransport

NOTE = automation.REAPPLIED_NOTE.strip()
TREES = "POST " + R + "/git/trees"
BLOBS = "POST " + R + "/git/blobs"


def run_main(s, argv):
    out = io.StringIO()
    g = GitHub(s.fake, "OWNER/REPO", execute=True, out=out)
    with mock.patch.object(automation, "make_github", return_value=(g, s.now)):
        status = automation.main(argv + ["--checkout", s.checkout, "--scratch", s.scratch], out=out)
    return status, out.getvalue().splitlines()


def events_of(text):
    return [json.loads(line) for line in text.splitlines() if line.startswith("{")]


def calls(fake, prefix):
    return [c for c in fake.calls if c[1].split("?", 1)[0] == prefix or c[1].startswith(prefix + "?")]


# ---------------------------------------------------------------------------
class InlineTextTest(unittest.TestCase):
    """[P1-2] The text properties under which inline content gives the blob of the bytes on disk."""

    def test_accepted(self):
        for data in (b"", b"{}", b"{}\n", "café 中 \U0001f600\n".encode("utf-8"), b"a\tb\nc",
                     "﻿ not at the start".encode("utf-8")[3:]):
            with self.subTest(data):
                text = automation.inline_text(data)
                self.assertIsNotNone(text)
                self.assertEqual(text.encode("utf-8"), data)

    def test_refused(self):
        for data in (b"\xef\xbb\xbf{}",            # byte order mark
                     b"a\r\nb", b"a\rb",          # line endings other than LF
                     b"a\x00b",                    # NUL
                     b"\xff", b"\xc0\xaf",         # not UTF-8, overlong
                     b"\xed\xa0\x80",              # an encoded surrogate
                     b"\xe3\x81"):                 # cut in the middle of a character
            with self.subTest(data):
                self.assertIsNone(automation.inline_text(data))

    def test_sent_size_counts_escapes(self):
        self.assertEqual(automation.sent_size("ab"), 2)
        self.assertEqual(automation.sent_size("é"), 6)
        self.assertEqual(automation.sent_size("\U0001f600"), 12)
        self.assertEqual(automation.sent_size('"\n'), 4)

    def test_chunks(self):
        sizes = {"a": 4, "b": 6, "c": 10, "d": 11, "e": 1}
        self.assertEqual(automation.publish_chunks(sizes, 10), [["a", "b"], ["c"], ["d"], ["e"]])
        self.assertEqual(automation.publish_chunks({}, 10), [])
        self.assertEqual(automation.publish_chunks({"x": 3, "y": 7}, 10), [["x", "y"]])     # exactly the bound


# ---------------------------------------------------------------------------
class OutputTreeTest(unittest.TestCase):
    """[P1-2] The tree the fake builds from the inline entries (blob = "blob <len>\\0" + UTF-8 bytes of the text
    received through JSON, as git and GitHub) is the tree of the files; generated edge cases."""

    def setUp(self):
        self.fake = FakeGitHub()
        self.gh = GitHub(self.fake, "OWNER/REPO", execute=True, out=io.StringIO())

    def write(self, files, fixed=(), base_tree=None):
        stats = {"tree_requests": 0, "blob_requests": 0, "content_bytes": 0}
        sha = automation._write_output_tree(self.gh, files, list(fixed), stats, base_tree)
        return sha, stats

    def expected(self, files):
        return git_tree_sha({p: ("100644", git_blob_sha(d)) for p, d in files.items()})

    def test_edge_cases(self):
        bound = 64
        at_bound = b"x" * bound
        files = {
            "v1/a.json": "{\"n\":\"café 中文 \U0001f600\"}\n".encode("utf-8"),
            "v1/b.json": b"{\"no\":\"final newline\"}",
            "v1/c.json": b"",
            "v1/d.json": at_bound,
            "v1/e.json": b"y" * (bound + 10),          # larger than the bound: alone
            "v1/sections/p/deep/k.json": b"[1]\n",
            "v1/sections/q.json": "é".encode("utf-8") * 5,
            "v1/x-crlf.txt": b"a\r\nb\r\n",           # refused by inline_text: a blob request
        }
        with mock.patch.object(automation, "PUBLISH_CHUNK_BYTES", bound):
            sha, stats = self.write(files)
        self.assertEqual(sha, self.expected(files))
        self.assertEqual(self.fake.trees[sha], {p: ("100644", git_blob_sha(d)) for p, d in files.items()})
        self.assertEqual(stats["blob_requests"], 1)
        trees = [c for c in self.fake.calls if c[1] == TREES]
        self.assertEqual(stats["tree_requests"], len(trees))
        self.assertNotIn("base_tree", trees[0][2])                    # the first chunk starts from nothing
        self.assertTrue(all(c[2]["base_tree"] for c in trees[1:]))
        for c in trees:
            sent = sum(automation.sent_size(e["content"]) for e in c[2]["tree"] if "content" in e)
            inline = [e for e in c[2]["tree"] if "content" in e]
            self.assertTrue(sent <= bound or len(inline) == 1, (sent, [e["path"] for e in inline]))
        self.assertEqual([e["path"] for c in trees for e in c[2]["tree"] if "content" not in e], ["v1/x-crlf.txt"])
        # the requests are the chunks of publish_chunks in order; the file at the bound and the larger one each
        # fill a request of their own
        texts = {p: automation.inline_text(d) for p, d in files.items() if automation.inline_text(d) is not None}
        chunks = automation.publish_chunks({p: automation.sent_size(t) for p, t in texts.items()}, bound)
        self.assertEqual([[e["path"] for e in c[2]["tree"] if "content" in e] for c in trees], chunks)
        self.assertIn(["v1/d.json"], chunks)
        self.assertIn(["v1/e.json"], chunks)

    def test_file_that_disappears_between_two_trees(self):
        first = {"v1/a.json": b"1", "v1/gone.json": b"2", "v1/s/x.json": b"3"}
        sha1, _ = self.write(first)
        second = {"v1/a.json": b"1", "v1/s/x.json": b"4"}
        sha2, _ = self.write(second)
        self.assertEqual(sha2, self.expected(second))
        self.assertNotIn("v1/gone.json", self.fake.trees[sha2])
        self.assertEqual(sha1, self.expected(first))

    def test_fixed_entries_and_base_tree(self):
        old = self.fake.put_blob(b"old manifest")
        sha, _ = self.write({"v1/a.json": b"a"}, [{"path": "v1/manifest.json", "mode": "100644", "type": "blob",
                                                   "sha": old}])
        sha2, _ = self.write({"v1/manifest.json": b"new"}, base_tree=sha)
        self.assertEqual(sha2, self.expected({"v1/a.json": b"a", "v1/manifest.json": b"new"}))


# ---------------------------------------------------------------------------
class RealOutputTest(unittest.TestCase):
    """[P1-1] [P1-2] The real repository published with the fake: request counts, chunks, and the tree of the
    files on disk."""

    @classmethod
    def setUpClass(cls):
        cls.fake = FakeGitHub()
        main = cls.fake.set_main(read_dir(helpers.REPO))
        # the commit policy/review.json names, here with the files of the default branch
        cls.reviewed = helpers.load(os.path.join(helpers.REPO, "policy", "review.json"))["reviewed_through"]
        if cls.reviewed is not None:
            cls.fake.commits[cls.reviewed] = dict(cls.fake.commits[main], parents=[])
        cls.scratch = helpers.new_tmp()
        cls.out = io.StringIO()
        cls.gh = GitHub(cls.fake, "OWNER/REPO", execute=True, out=cls.out)
        policy = load_base_policy(helpers.REPO)
        cls.ctx = automation.Ctx(cls.gh, helpers.REPO, policy, NOW, cls.scratch, cls.out)
        cls.start = len(cls.fake.calls)
        cls.result = automation.publish(cls.ctx)
        cls.calls = cls.fake.calls[cls.start:]
        cls.local = automation._read_out(os.path.join(cls.scratch, "publish", "out"))

    @classmethod
    def tearDownClass(cls):
        import shutil
        shutil.rmtree(cls.scratch, ignore_errors=True)

    def test_published_without_blob_requests(self):
        self.assertEqual(self.result, "published")
        self.assertEqual([c for c in self.calls if c[1] == BLOBS], [])
        content = {p: automation.inline_text(d) for p, d in self.local.items() if p != "v1/manifest.json"}
        self.assertNotIn(None, content.values())                   # the text check accepts every output file
        chunks = automation.publish_chunks({p: automation.sent_size(t) for p, t in content.items()})
        trees = [c for c in self.calls if c[1] == TREES]
        self.assertEqual(len(trees), len(chunks) + 1)               # the content chunks and the manifest's tree
        self.assertLessEqual(len(chunks), 6)
        # the whole publish: 21 with 6 content chunks (one more tree request per further chunk; docs/operations.md
        # chapter 1 gives this number), two of them for the reviewed commit and its tree
        self.assertEqual(len(self.calls), 21 if self.reviewed is not None else 19)

    def test_tree_is_the_tree_of_the_files_on_disk(self):
        dist = self.fake.refs["dist"]
        c1 = self.fake.commits[dist]["parents"][0]
        on_disk = {p: d for p, d in self.local.items() if p != "v1/manifest.json"}
        self.assertEqual(self.fake.tree_files(c1), on_disk)
        self.assertEqual(self.fake.commits[c1]["tree"],
                         git_tree_sha({p: ("100644", git_blob_sha(d)) for p, d in on_disk.items()}))
        self.assertEqual(self.fake.tree_files(dist)["v1/manifest.json"],
                         self.fake.blobs[self.fake.trees[self.fake.commits[dist]["tree"]]["v1/manifest.json"][1]])

    def test_summary_line(self):
        ev = [e for e in events_of(self.out.getvalue()) if e["event"] == "publish-writes"]
        trees = [c for c in self.calls if c[1] == TREES]
        manifest = self.fake.tree_files(self.fake.refs["dist"])["v1/manifest.json"]     # with content_commit
        self.assertEqual(ev, [{"event": "publish-writes", "tree_requests": len(trees), "blob_requests": 0,
                               "content_bytes": sum(len(d) for p, d in self.local.items()
                                                    if p != "v1/manifest.json") + len(manifest),
                               "requests": len(trees) + 4}])          # + 2 commits + 2 ref writes


# ---------------------------------------------------------------------------
class PublishTest(unittest.TestCase):
    """[P1-3] The checks around the trees."""

    def setUp(self):
        self.s = Scenario()
        self.fake = self.s.fake

    def tearDown(self):
        self.s.close()

    def test_first_and_later_publish(self):
        self.assertEqual(automation.publish(self.s.ctx()), "published")
        self.fake.set_main(self.fake.tree_files(self.fake.refs["main"]), "second")
        self.assertEqual(automation.publish(self.s.ctx()), "published")
        self.assertEqual(automation.publish(self.s.ctx()), "publish-up-to-date")
        self.assertEqual([c for c in self.fake.calls if c[1] == BLOBS], [])

    def test_mismatch_aborts_before_the_commit(self):
        real = self.fake._write

        def write(method, path, body):
            status, value = real(method, path, body)
            if method == "POST" and path.endswith("/git/trees"):
                value = dict(value, sha="e" * 40)          # GitHub built another tree
            return status, value
        self.fake._write = write
        status, lines = run_main(self.s, ["publish"])
        self.assertEqual(status, 1)
        self.assertEqual(lines[-1].split("\t")[0], "publish-tree-mismatch")
        rec = json.loads(lines[-2])
        self.assertEqual((rec["event"], rec["result"], rec["returned_tree"]),
                         ("publish", "publish-tree-mismatch", "e" * 40))
        self.assertRegex(rec["expected_tree"], r"^[0-9a-f]{40}$")
        self.assertNotEqual(rec["expected_tree"], rec["returned_tree"])
        self.assertFalse([c for c in self.fake.mutating() if c[1].endswith("/git/commits") or "/git/refs" in c[1]])
        self.assertNotIn("dist", self.fake.refs)

    def test_mismatch_of_the_manifest_tree(self):
        self.assertEqual(automation.publish(self.s.ctx()), "published")
        dist = self.fake.refs["dist"]
        self.fake.set_main(self.fake.tree_files(self.fake.refs["main"]), "second")
        real = self.fake._write

        def write(method, path, body):
            status, value = real(method, path, body)
            if method == "POST" and path.endswith("/git/trees") and any(
                    e["path"] == "v1/manifest.json" and "content" in e for e in body["tree"]):
                value = dict(value, sha="e" * 40)
            return status, value
        self.fake._write = write
        with self.assertRaises(CollectError) as cm:
            automation.publish(self.s.ctx())
        self.assertEqual(cm.exception.reason, "publish-tree-mismatch")
        # commit 1 moved dist (as before); the manifest commit was not made
        commits = [c for c in self.fake.mutating() if c[1].endswith("/git/commits")]
        self.assertEqual(self.fake.commits[self.fake.refs["dist"]]["parents"], [dist])
        self.assertEqual(commits[-1][2]["message"].split(" ")[:3], ["Publish", "content", "of"])

    def test_file_that_fails_the_text_check_takes_the_blob_path(self):
        real = automation._read_out

        def read_out(out_dir):
            files = real(out_dir)
            files["v1/crlf.txt"] = b"line\r\n"
            return files
        with mock.patch.object(automation, "_read_out", read_out):
            self.assertEqual(automation.publish(self.s.ctx()), "published")
        blobs = [c for c in self.fake.calls if c[1] == BLOBS]
        self.assertEqual([base64.b64decode(c[2]["content"]) for c in blobs], [b"line\r\n"])
        c1 = self.fake.commits[self.fake.refs["dist"]]["parents"][0]
        self.assertEqual(self.fake.tree_files(c1)["v1/crlf.txt"], b"line\r\n")
        ev = [e for e in events_of(self.s.out.getvalue()) if e["event"] == "publish-writes"]
        self.assertEqual(ev[0]["blob_requests"], 1)

    def test_file_that_disappears_between_two_publishes(self):
        real = automation._read_out
        extra = {"on": True}

        def read_out(out_dir):
            files = real(out_dir)
            if extra["on"]:
                files["v1/sections/index/zz-gone.json"] = b"{}"
            return files
        with mock.patch.object(automation, "_read_out", read_out):
            self.assertEqual(automation.publish(self.s.ctx()), "published")
            self.assertIn("v1/sections/index/zz-gone.json", self.fake.tree_files(self.fake.refs["dist"]))
            extra["on"] = False
            self.fake.set_main(self.fake.tree_files(self.fake.refs["main"]), "second")
            self.assertEqual(automation.publish(self.s.ctx()), "published")
        self.assertNotIn("v1/sections/index/zz-gone.json", self.fake.tree_files(self.fake.refs["dist"]))


# ---------------------------------------------------------------------------
def answer(status, message=None, **headers):
    value = {"message": message} if message is not None else {}
    return (status, value, {k.replace("_", "-"): v for k, v in headers.items()})


class RetryTest(unittest.TestCase):
    """[P1-4] The single retry of a content-creating publish request after a rate-limit answer."""

    def setUp(self):
        self.s = Scenario()
        self.fake = self.s.fake

    def tearDown(self):
        self.s.close()

    def test_retry_after_on_a_tree_request(self):
        self.fake.answers[TREES] = [answer(403, "You have exceeded a secondary rate limit", retry_after="3")]
        self.assertEqual(automation.publish(self.s.ctx()), "published")
        self.assertEqual(self.fake.waits, [3])
        trees = [c for c in self.fake.calls if c[1] == TREES]
        self.assertEqual(trees[0][2], trees[1][2])                  # the same request once more
        self.assertEqual(len(trees), 3)

    def test_second_refusal_fails_with_the_detail_line(self):
        self.fake.answers[TREES] = [answer(403, "You have exceeded a secondary rate limit", retry_after="3",
                                           x_ratelimit_remaining="4321")] * 2
        status, lines = run_main(self.s, ["publish"])
        self.assertEqual((status, lines[-1].split("\t")[0]), (1, "api-error"))
        self.assertEqual(json.loads(lines[-2]), {
            "event": "api-error", "status": 403, "method": "POST", "path": R + "/git/trees",
            "github_message": "You have exceeded a secondary rate limit", "retry_after": "3",
            "ratelimit_remaining": "4321", "completed_requests": 0})
        self.assertEqual(self.fake.waits, [3])
        self.assertEqual(len([c for c in self.fake.calls if c[1] == TREES]), 2)
        self.assertNotIn("dist", self.fake.refs)

    def test_completed_requests_are_counted(self):
        # the first publish; then a refusal at the manifest commit of the second: 3 trees + 1 commit + 1 ref
        # write of this publish were done before it
        self.assertEqual(automation.publish(self.s.ctx()), "published")
        self.fake.set_main(self.fake.tree_files(self.fake.refs["main"]), "second")
        real = self.fake.request
        commits = []

        def request(method, path, params=None, body=None):
            if method == "POST" and path.endswith("/git/commits"):
                commits.append(1)
                if len(commits) == 2:
                    self.fake.calls.append((method, method + " " + path, body))
                    self.fake.last_headers = {}
                    return 403, {"message": "Resource not accessible by integration"}
            return real(method, path, params, body)
        self.fake.request = request
        status, lines = run_main(self.s, ["publish"])
        rec = json.loads(lines[-2])
        trees = 2       # this scenario's output fits one chunk: one content tree and the manifest's tree
        self.assertEqual((rec["status"], rec["path"], rec["completed_requests"]), (403, R + "/git/commits", trees + 2))
        self.assertEqual(self.fake.waits, [])                          # no rate-limit signature: no retry

    def test_no_retry_without_a_rate_limit_signature(self):
        self.fake.answers[TREES] = [answer(403, "Resource not accessible by integration")]
        status, lines = run_main(self.s, ["publish"])
        self.assertEqual(status, 1)
        self.assertEqual(self.fake.waits, [])
        self.assertEqual(len([c for c in self.fake.calls if c[1] == TREES]), 1)
        self.assertEqual(json.loads(lines[-2])["github_message"], "Resource not accessible by integration")

    def test_rate_limit_message_without_headers_waits_a_minute(self):
        self.fake.answers[TREES] = [answer(429, "API rate limit exceeded")]
        self.assertEqual(automation.publish(self.s.ctx()), "published")
        self.assertEqual(self.fake.waits, [60])

    def test_remaining_zero_waits_until_the_reset(self):
        self.fake.answers[TREES] = [answer(403, "x", x_ratelimit_remaining="0",
                                           x_ratelimit_reset=str(self.fake.now_epoch + 30))]
        self.assertEqual(automation.publish(self.s.ctx()), "published")
        self.assertEqual(self.fake.waits, [30])

    def test_waits_longer_than_the_bound_are_not_made(self):
        for a in (answer(403, "secondary rate limit", retry_after="91"),
                  answer(403, "x", x_ratelimit_remaining="0", x_ratelimit_reset=str(self.fake.now_epoch + 3600)),
                  answer(403, "x", x_ratelimit_remaining="0")):
            with self.subTest(a):
                self.fake.answers[TREES] = [a]
                self.fake.waits = []
                with self.assertRaises(ApiError):
                    automation.publish(self.s.ctx())
                self.assertEqual(self.fake.waits, [])

    def test_rate_limit_wait_table(self):
        w = gh_mod.rate_limit_wait
        self.assertEqual(w(403, {}, {"retry-after": "3"}, 0), 3)
        self.assertEqual(w(429, {}, {"retry-after": "90"}, 0), 90)
        self.assertIsNone(w(403, {}, {"retry-after": "91"}, 0))
        self.assertIsNone(w(500, {"message": "rate limit"}, {"retry-after": "3"}, 0))
        self.assertIsNone(w(403, {"message": "Forbidden"}, {}, 0))
        self.assertIsNone(w(403, {}, {"retry-after": "Wed, 21 Oct 2026 07:28:00 GMT"}, 0))
        self.assertEqual(w(403, {"message": "You have exceeded a secondary rate limit."}, {}, 0), 60)
        self.assertEqual(w(403, {}, {"x-ratelimit-remaining": "0", "x-ratelimit-reset": "100"}, 40), 60)
        self.assertEqual(w(403, {}, {"x-ratelimit-remaining": "0", "x-ratelimit-reset": "100"}, 120), 1)

    def test_no_retry_for_judging_and_merging_requests(self):
        """A merge request and a read of the judgment answered 403 with Retry-After: no wait, no second request,
        the failure handling as before (the merge: the run stops with api-error)."""
        s = Base("run")
        s.setUp()
        try:
            a = s.submit(10, "example-user", support("alpha.lit.two", "A"))
            automation.sweep(s.s.ctx())                                 # merge-queued
            key = "PUT " + R + "/pulls/%d/merge" % a
            s.fake.answers[key] = [answer(403, "secondary rate limit", retry_after="3")]
            with self.assertRaises(ApiError) as cm:
                automation.sweep(s.s.ctx())
            self.assertEqual((cm.exception.status, cm.exception.retry_after), (403, "3"))
            self.assertEqual(s.fake.waits, [])
            self.assertEqual(len([c for c in s.fake.calls if c[1] == key]), 1)
            g = GitHub(s.fake, "OWNER/REPO", execute=True, out=io.StringIO())
            s.fake.answers["GET " + R + "/pulls/%d" % a] = [answer(403, "secondary rate limit", retry_after="3")]
            with self.assertRaises(ApiError):
                g.get_pull(a)
            self.assertEqual(s.fake.waits, [])
        finally:
            s.tearDown()


# ---------------------------------------------------------------------------
class DetailLineTest(unittest.TestCase):
    """[P1-5] What the api-error line carries, and that nothing the tools sent can enter it."""

    def test_message_and_headers(self):
        s = Scenario()
        try:
            long = "Secondary rate limit\nline two " + "x" * 300
            s.fake.answers["GET " + R + "/git/ref/heads/main"] = [answer(403, long, retry_after="3",
                                                                        x_ratelimit_remaining="12")]
            status, lines = run_main(s, ["publish"])
            rec = json.loads(lines[-2])
            self.assertEqual(rec["github_message"], ("Secondary rate limit line two " + "x" * 300)[:200])
            self.assertEqual(len(rec["github_message"]), 200)
            self.assertEqual((rec["retry_after"], rec["ratelimit_remaining"]), ("3", "12"))
            self.assertNotIn("completed_requests", rec)               # a read, not a content-creating request
            self.assertEqual(len(lines[-2].splitlines()), 1)
        finally:
            s.close()

    def test_headers_of_another_form_are_left_out(self):
        e = ApiError(403, "x", "POST", R + "/git/trees")
        e.retry_after, e.ratelimit_remaining, e.github_message = "3; token=abc", "12\n", ""
        self.assertEqual(e.log_fields(), {"status": 403, "method": "POST", "path": R + "/git/trees", "detail": "x"})

    def test_request_body_never_enters_the_line(self):
        """The line is built from the error's fields only: status, method, path (built by the tools), GitHub's
        message from the answer, two header values of digits; the request body is not an input of log_fields."""
        s = Scenario()
        try:
            s.fake.answers[TREES] = [answer(422, "Validation Failed")]
            status, lines = run_main(s, ["publish"])
            sent = [c for c in s.fake.calls if c[1] == TREES][0][2]
            some_text = sent["tree"][0]["content"][:40]
            self.assertTrue(some_text)
            self.assertNotIn(some_text, "\n".join(lines))
            self.assertEqual(sorted(json.loads(lines[-2])), ["completed_requests", "event", "github_message",
                                                             "method", "path", "status"])
        finally:
            s.close()

    def test_transport_keeps_only_three_headers(self):
        """The opener is a stub (no network module is imported by the tests, test_p2_misc NegativeTest): its
        answer has the headers object of an HTTP answer (case-insensitive get)."""
        class Answer:
            status = 403

            def __init__(self):
                self.headers = email.message.Message()
                for k, v in (("Retry-After", "3"), ("X-RateLimit-Remaining", "0"), ("X-RateLimit-Reset", "99"),
                             ("Set-Cookie", "secret"), ("Authorization", "Bearer x")):
                    self.headers[k] = v

            def read(self, _n=-1):
                return b'{"message": "secondary rate limit"}'

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        class Opener:
            def open(self, req, timeout=None):
                return Answer()
        t = HttpTransport(token="test-token-not-real")
        t._opener = Opener()
        status, value = t.request("POST", R + "/git/trees", None, {"tree": []})
        self.assertEqual((status, value), (403, {"message": "secondary rate limit"}))
        self.assertEqual(t.last_headers, {"retry-after": "3", "x-ratelimit-remaining": "0",
                                          "x-ratelimit-reset": "99"})


# ---------------------------------------------------------------------------
class ReappliedJudgmentTest(Base):
    """[P2-1] [P2-2] The judgment right after this run re-applied a form submission."""

    def events_since(self, start):
        return events_of("\n".join(self.s.out.getvalue().splitlines()[start:]))

    def pair(self):
        return self.queued_pair(support("alpha.lit.two", "A"), support("alpha.func.name_form", "B"))

    def reads_of_old_head_after_the_update(self, old):
        """Requests after the forced update that read the old head's trees or merge base (a judgment of it)."""
        idx = [i for i, c in enumerate(self.fake.calls) if c[0] == "PATCH" and c[1].endswith("/compat/issue-11")]
        self.assertEqual(len(idx), 1)
        old_tree = self.fake.commits[old]["tree"]
        return [c for c in self.fake.calls[idx[0]:] if c[0] == "GET" and (
            c[1].split("?")[0].endswith("..." + old) or c[1].split("?")[0].endswith("/git/commits/" + old)
            or c[1].split("?")[0].endswith("/git/trees/" + old_tree))]

    def test_merged_in_the_same_run_when_github_answers_old_values(self):
        a, b = self.pair()
        old = self.fake.pulls[b]["head"]["sha"]
        self.fake.stale_after_force = 2                   # two reads with the old head, then the new head ...
        self.fake.mergeable_false_after_force = 6         # ... with mergeable still false
        start = len(self.s.out.getvalue().splitlines())
        res = automation.sweep(self.s.ctx())
        self.assertEqual(self.fake.merged, [a, b])
        self.assertEqual(res[b].outcome, "merge")
        new = self.fake.refs["compat/issue-11"]
        rec = [e for e in self.events_since(start) if e["event"] == "judged-after-reapply"]
        self.assertEqual(rec, [{"event": "judged-after-reapply", "number": b, "head": new, "mergeable": False,
                                "mergeable_waived": True, "head_changed": True}])
        self.assertEqual(self.fake.waits.count(collect.MERGEABLE_WAIT_SECONDS), 2)
        self.assertEqual(self.reads_of_old_head_after_the_update(old), [])      # never judged on the old head
        for n in (b, 11):
            self.assertIn(NOTE, self.s.comment(n))
        self.assertEqual(self.halt_issues(), [])

    def test_merge_refused_then_merged_by_the_next_runs(self):
        a, b = self.pair()
        self.fake.stale_after_force = 1
        self.fake.mergeable_false_after_force = 6
        self.fake.merge_405_reads = 100                  # GitHub refuses the merge until it has recomputed
        res = automation.sweep(self.s.ctx())
        self.assertEqual(self.fake.merged, [a])
        self.assertEqual(res[b].codes(), ["merge-refused-not-mergeable"])
        self.assertEqual(self.s.labels(b), ["hold-retry"])
        # the hold after a refused merge is written to the pull request (as before D15; the Issue keeps its
        # earlier comment)
        self.assertIn(NOTE, self.s.comment(b))
        # GitHub has computed the pull request again: the next run judges it merge (held window), the run it
        # starts merges it
        self.fake.mergeable_false_after_force = self.fake.merge_405_reads = 0
        res = automation.sweep(self.s.ctx())
        self.assertEqual((res[b].outcome, self.s.labels(b)), ("merge", ["merge-queued"]))
        automation.sweep(self.s.ctx())
        self.assertEqual(self.fake.merged, [a, b])
        # [P2-3] the sentence stays in the comment of the merge made in a later run (the pull request's comment
        # had it; the Issue's comment never had it in this sequence, see above)
        body = self.s.comment(b)
        self.assertIn("**Result: merged.**", body)
        self.assertIn(NOTE, body)
        self.assertIn("**Result: merged.**", self.s.comment(11))
        self.assertNotIn(NOTE, self.s.comment(a))

    def test_sentence_stays_on_both_comments_across_runs(self):
        """[P2-3] The run that re-applied it holds it (GitHub shows the old head for the whole bound; the hold is
        written to the pull request and the Issue with the sentence); the next runs merge it: the merged comment
        on both keeps the sentence."""
        a, b = self.pair()
        self.fake.stale_after_force = 1000
        automation.sweep(self.s.ctx())
        for n in (b, 11):
            self.assertIn(NOTE, self.s.comment(n))
        self.fake.stale_after_force = 0
        automation.sweep(self.s.ctx())                   # held window: merge, merge-queued
        automation.sweep(self.s.ctx())                   # merged
        self.assertEqual(self.fake.merged, [a, b])
        for n in (b, 11):
            body = self.s.comment(n)
            self.assertIn("**Result: merged.**", body)
            self.assertIn(NOTE, body)
            self.assertEqual(body.count(NOTE), 1)

    def test_old_head_for_the_whole_bound_is_held_without_a_judgment(self):
        a, b = self.pair()
        old = self.fake.pulls[b]["head"]["sha"]
        self.fake.stale_after_force = 1000
        start = len(self.s.out.getvalue().splitlines())
        res = automation.sweep(self.s.ctx())
        self.assertEqual(self.fake.merged, [a])
        self.assertEqual((res[b].outcome, res[b].codes()), ("hold", ["merge-pending"]))
        self.assertFalse([c for c in self.fake.calls if c[1].endswith("/pulls/%d/merge" % b)])
        self.assertEqual(self.reads_of_old_head_after_the_update(old), [])      # no judgment of the old head
        rec = [e for e in self.events_since(start) if e["event"] == "judged-after-reapply"]
        self.assertEqual(rec, [{"event": "judged-after-reapply", "number": b, "head": old, "mergeable": False,
                                "mergeable_waived": False, "head_changed": False}])
        self.assertEqual(self.fake.waits.count(collect.MERGEABLE_WAIT_SECONDS), collect.MERGEABLE_REREADS)

    def test_line_of_a_wait_that_ends_on_the_old_head_has_the_last_read(self):
        """Retry 1: the old head for the whole bound, the first read answers mergeable false and the last null:
        the line carries the last read's values (the ones the hold was decided on) and head_changed false."""
        a, b = self.pair()
        old = self.fake.pulls[b]["head"]["sha"]
        self.fake.stale_after_force = 1000
        real = self.fake._write

        def write(method, path, body):
            status, value = real(method, path, body)
            if method == "PATCH" and path.endswith("/git/refs/heads/compat/issue-11"):
                # the reads after the update: the judgment's first read, then the 3 re-reads; the last says null
                self.fake.pull_reads[b] = [{}, {}, {}, {"mergeable": None}]
            return status, value
        self.fake._write = write
        start = len(self.s.out.getvalue().splitlines())
        res = automation.sweep(self.s.ctx())
        self.assertEqual(res[b].codes(), ["merge-pending"])
        rec = [e for e in self.events_since(start) if e["event"] == "judged-after-reapply"]
        self.assertEqual(rec, [{"event": "judged-after-reapply", "number": b, "head": old, "mergeable": None,
                                "mergeable_waived": False, "head_changed": False}])

    def test_not_reapplied_pull_request_with_mergeable_false_is_held(self):
        """[P2-2] A pull request this run did not re-apply: mergeable false holds it at once (as before), also in
        a run that re-applied another one."""
        a, b = self.pair()
        self.s.pr(40, {"support/demo-alpha/alpha.json": self.s.edited(
            "support/demo-alpha/alpha.json", lambda d: d["statements"]["alpha.lit.one"].update(notes="x"))},
            author="example-third", mergeable=False, labels=("hold-retry",))
        self.fake.mergeable_false_after_force = 6
        res = automation.sweep(self.s.ctx())
        self.assertEqual(self.fake.merged, [a, b])
        self.assertEqual((res[40].outcome, res[40].codes()), ("hold", ["base-conflict"]))

    def test_another_pull_request_showing_the_reapplied_head_is_not_covered(self):
        """[P2-2] The exception is bound to the pull request number: another pull request whose head is the
        re-applied commit (here a second pull request of the branch, made by hand) is held on mergeable false."""
        a, b = self.pair()
        self.fake.stale_after_force = 1000                # b itself stays held (merge-pending) in this run
        ctx = self.s.ctx()
        automation.sweep(ctx)
        new = self.fake.refs["compat/issue-11"]
        self.assertIn(b, ctx.reapplied_heads)
        twin = copy.deepcopy(self.fake.pulls[b])
        twin.update(number=41, labels=[{"name": "hold-retry"}], mergeable=False)
        twin["user"] = {"login": "example-third", "id": 1, "type": "User"}
        twin["head"].update(ref="twin-branch", sha=new)
        twin["head"]["repo"]["full_name"] = "example-third/REPO"
        self.fake.pulls[41] = twin
        self.fake.files[41] = copy.deepcopy(self.fake.files[b])
        self.fake.issues[41] = {"number": 41, "user": twin["user"], "labels": [{"name": "hold-retry"}],
                                "pull_request": {"url": "x"}, "state": "open"}
        self.fake.add_user("example-third")
        d = automation.judge_pr(ctx, 41, merge=True)        # the same run (the same context)
        self.assertEqual((d.outcome, d.codes()), ("hold", ["base-conflict"]))
        self.assertNotIn(41, self.fake.merged)

    def test_head_changed_again_is_not_covered(self):
        """[P2-2] Someone pushes to the branch right after the re-application: the head differs from the one
        remembered, so GitHub's mergeable false holds it as before."""
        a, b = self.pair()
        self.fake.mergeable_false_after_force = 50
        real = self.fake._write

        def write(method, path, body):
            status, value = real(method, path, body)
            if method == "PATCH" and path.endswith("/git/refs/heads/compat/issue-11") and body.get("force"):
                new = body["sha"]
                files = self.fake.tree_files(new)
                files["support/demo-alpha/alpha.json"] = files["support/demo-alpha/alpha.json"] + b" "
                pushed = self.fake.put_commit(self.fake.put_tree(files), [new], "a push")
                self.fake.refs["compat/issue-11"] = pushed
                self.fake.pulls[b]["head"]["sha"] = pushed
                self.fake.pull_files_from_tree(b)
            return status, value
        self.fake._write = write
        start = len(self.s.out.getvalue().splitlines())
        res = automation.sweep(self.s.ctx())
        self.assertEqual(self.fake.merged, [a])
        self.assertEqual((res[b].outcome, res[b].codes()), ("hold", ["base-conflict"]))
        rec = [e for e in self.events_since(start) if e["event"] == "judged-after-reapply"]
        self.assertEqual([r["mergeable_waived"] for r in rec], [False])

    def test_a_later_run_does_not_inherit_the_exception(self):
        """[P2-2] The run that re-applied it holds it (GitHub shows the old head for the whole bound); a later
        run (here judge-pr, which never re-applies) reads the new head with mergeable false: held as before."""
        a, b = self.pair()
        self.fake.stale_after_force = 1 + collect.MERGEABLE_REREADS      # the first read and every re-read
        res = automation.sweep(self.s.ctx())
        self.assertEqual(res[b].codes(), ["merge-pending"])
        self.fake.stale_after_force = 0
        self.fake.mergeable_false_after_force = 1000
        d = self.s.judge(b, merge=True)
        self.assertEqual((d.outcome, d.codes()), ("hold", ["base-conflict"]))
        self.assertEqual(self.fake.merged, [a])

    def test_withdrawal_after_a_reapplication(self):
        """R3 with the re-application: the closed pull request and the Issue lose their status labels, both
        comments say withdrawn and keep the re-application sentence."""
        a, b = self.pair()
        self.fake.stale_after_force = 1000
        automation.sweep(self.s.ctx())                       # re-applied, held merge-pending
        self.assertEqual(self.s.labels(b), ["hold-retry"])
        self.fake.issues[11]["labels"] = [{"name": "submission"}, {"name": "hold-retry"}]
        self.fake.issues[11].update(state="closed", closed_by={"login": "example-other", "type": "User"})
        res = automation.sweep(self.s.ctx())
        self.assertEqual(res[b], automation.WITHDRAWN)
        self.assertEqual(self.s.labels(b), [])
        self.assertEqual([lb["name"] for lb in self.fake.issues[11]["labels"]], ["submission"])
        for n in (b, 11):
            body = self.s.comment(n)
            self.assertIn("withdrew this submission by closing Issue #11", body)
            self.assertIn("Submission #11 (pull request #%d)" % b, body)
            self.assertIn(NOTE, body)
            self.assertNotIn("on hold", body)


if __name__ == "__main__":
    unittest.main()
