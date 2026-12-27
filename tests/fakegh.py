"""A fake GitHub for the automation tests (synthetic; see tests/fixtures/github/README.md).

FakeGitHub is a transport (request(method, path, params, body)) that
- serves the recorded-response templates of tests/fixtures/github/ filled in
  for each scenario (pull requests, files pages, users, issues, comments,
  search, commit lists, compare);
- keeps a small git object store (blobs, flat trees, commits, refs) so that
  git refs / commits / trees / blobs, the merge endpoint and the git data
  writes of publishing behave like the documented endpoints;
- records every call; mutating() lists the non-GET calls.

Scenario helpers build the default branch from a directory, add pull
requests (a head commit on top of the default branch tip of that moment, made
from file changes), and add Issues, comments and the commits of the day.

The pull requests behave as GitHub was seen to behave (docs/operations.md
chapter 1):
- the test merge commit (merge_commit_sha) and base.sha keep the values of the
  moment the pull request was added; they are not rebuilt when the default
  branch moves;
- mergeable is computed again against the current default branch tip on every
  read (a path-level three-way merge: false when both sides changed one path
  differently, or on a file/directory collision); with null_after_move the
  first read after the tip moved answers null, as GitHub's first read did;
- the merge request merges onto the current tip (the same three-way merge) and
  answers 405 when that merge conflicts; the squash commit's only parent is the
  tip;
- compare/<a>...<b> answers merge_base_commit (with its tree) and the files
  between the merge base and b;
- a pull request created through the API (the intake) gets the files list of
  its trees and a mergeable computed on each read; a ref update with force true
  moves the branch whatever its history, and every open pull request of that
  branch gets the new head and its files list (as after a push).
Tree ids are real git tree ids of the entries (tools.compat.gh.git_tree_sha).
"""

import base64
import copy
import hashlib
import json
import os
import re

from tests import helpers
from tools.compat.gh import ApiError, check_path, git_tree_sha

TEMPLATES = os.path.join(helpers.FIXTURES, "github")
REPO = "OWNER/REPO"
R = "/repos/" + REPO


def template(name):
    return helpers.load(os.path.join(TEMPLATES, name + ".json"))


def blob_sha(data):
    h = hashlib.sha1()
    h.update(b"blob %d\0" % len(data))
    h.update(data)
    return h.hexdigest()


def tree_id(flat):
    """The git tree id of {path: (mode, sha)}; a hash of the entries when they do not form a git tree (a scenario
    that writes such a tree on purpose)."""
    sha = git_tree_sha(dict(flat))
    return sha if sha is not None else hashlib.sha1(json.dumps(sorted(flat.items())).encode()).hexdigest()


def read_dir(root, tops=("spec", "items", "products", "support", "policy", "schema")):
    files = {}
    for top in tops:
        d = os.path.join(root, top)
        for base, _dirs, names in os.walk(d):
            for n in names:
                p = os.path.join(base, n)
                with open(p, "rb") as f:
                    files[os.path.relpath(p, root).replace(os.sep, "/")] = f.read()
    return files


class FakeGitHub:
    def __init__(self):
        self.routes = {}           # "GET path?query" -> (status, value)
        self.calls = []            # (method, key, body)
        self.fail = set()          # keys answered with 500
        self.blobs = {}            # sha -> bytes
        self.trees = {}            # sha -> {path: (mode, sha)}
        self.commits = {}          # sha -> {"tree", "parents", "message", "date"}
        self.refs = {}             # branch -> commit sha
        self.pulls = {}            # number -> pull JSON
        self.issues = {}           # number -> issue JSON (pull requests included, with "pull_request")
        self.deleted_issues = set()   # Issue numbers deleted by the owner: GET of the Issue answers 410 Gone
        self.comments = {}         # number -> [comment JSON]
        self.commit_lists = []     # commit list entries of the day (newest first)
        self.compare_status = {}   # (base, head) -> status
        self.search = {}           # login -> [items]
        self._next = 1
        self.merged = []
        self.merge_answers = {}    # pull request number -> [(status or None, merge first)] (see _write)
        self.after_merge = None    # optional callback(number) after a merge (a test recomputes other test merges)
        self.pull_reads = {}       # pull request number -> [{field: value}] applied to the next reads, one each
        self.waits = []            # seconds of every GitHub.wait (recorded, never slept)
        self.repo_labels = []      # labels of the repository ({"name", "color", "description"}), listing order
        self.unknown_labels = set()   # label names written or asked for that labels.LABELS does not list
        self.dynamic_mergeable = set()   # pull requests whose mergeable is computed on each read (add_pull)
        self.mergeable_at = {}     # pull request number -> default branch tip of its last mergeability computation
        self.null_after_move = False     # True: the first read after the tip moved answers mergeable null (GitHub)
        # scripted answers: request key ("METHOD path?query") or "METHOD path" -> [(status, value, headers)],
        # one per request, served before anything else (headers: the answer headers the transport keeps)
        self.answers = {}
        self.last_headers = {}     # headers of the last answer (gh.GitHub reads them as from gh_http)
        self.now_epoch = 1800000000      # clock() in epoch seconds (rate-limit reset times)
        # After the forced update of a form submission's branch GitHub answered stale values for a while
        # (2026-11-21: base-conflict again in the same run, so either mergeable false or the old head): the next
        # stale_after_force reads of each pull request of that branch still show the OLD head and mergeable false;
        # the first mergeable_false_after_force reads (counted the same way) answer mergeable false whatever the
        # head; a merge request answers 405 while fewer than merge_405_reads reads were made since the update.
        self.stale_after_force = 0
        self.mergeable_false_after_force = 0
        self.merge_405_reads = 0
        self.forced = {}           # pull request number -> {"old": head before the forced update, "reads": n}

    # ----- object store -----------------------------------------------
    def put_blob(self, data):
        sha = blob_sha(data)
        self.blobs[sha] = data
        return sha

    def put_tree(self, flat):
        """flat: {path: bytes or (mode, sha)}."""
        t = {}
        for path, v in flat.items():
            t[path] = ("100644", self.put_blob(v)) if isinstance(v, bytes) else v
        sha = tree_id(t)
        self.trees[sha] = t
        return sha

    def put_commit(self, tree, parents, message="synthetic", date="2026-11-10T08:00:00Z"):
        body = json.dumps([tree, parents, message, date, self._next]).encode()
        self._next += 1
        sha = hashlib.sha1(body).hexdigest()
        self.commits[sha] = {"tree": tree, "parents": list(parents), "message": message, "date": date}
        return sha

    def tree_files(self, commit_sha):
        t = self.trees[self.commits[commit_sha]["tree"]]
        return {p: self.blobs.get(s) for p, (m, s) in t.items()}

    def ancestors(self, sha):
        out, stack = set(), [sha]
        while stack:
            s = stack.pop()
            if s in out or s not in self.commits:
                continue
            out.add(s)
            stack.extend(self.commits[s]["parents"])
        return out

    def merge_base(self, a, b):
        """The best common ancestor of commits a and b (the deepest one), or None."""
        common = self.ancestors(a) & self.ancestors(b)
        if not common:
            return None
        return max(sorted(common), key=lambda c: len(self.ancestors(c)))

    def three_way(self, base, ours, theirs):
        """{path: (mode, sha)} of a path-level three-way merge of three commits, or None on a conflict (both sides
        changed one path differently, or the result is not a tree: a file/directory collision)."""
        b, o, t = (self.trees[self.commits[c]["tree"]] if c else {} for c in (base, ours, theirs))
        out = {}
        for p in set(b) | set(o) | set(t):
            bv, ov, tv = b.get(p), o.get(p), t.get(p)
            if ov == tv or bv == tv:
                r = ov
            elif bv == ov:
                r = tv
            else:
                return None
            if r is not None:
                out[p] = r
        return out if git_tree_sha(out) is not None else None

    def _mergeable_now(self, n, pull):
        """mergeable of an open pull request against the current tip (dynamic_mergeable): None on the first read
        after the tip moved when null_after_move is set, else whether three_way merges."""
        main, head = self.refs.get("main"), pull["head"]["sha"]
        if head not in self.commits or main not in self.commits:
            return pull.get("mergeable")
        moved = self.mergeable_at.get(n) != main
        self.mergeable_at[n] = main
        if moved and self.null_after_move:
            return None
        return self.three_way(self.merge_base(main, head), main, head) is not None

    # ----- scenario -----------------------------------------------------
    def set_main(self, files, message="base"):
        parent = [self.refs["main"]] if "main" in self.refs else []
        c = self.put_commit(self.put_tree(files), parent, message)
        self.refs["main"] = c
        return c

    def add_pull(self, number, changes, author="example-user", created_at="2020-01-01T00:00:00Z",
                 base_ref="main", statuses=None, previous=None, modes=None, labels=(), mergeable=True,
                 changed_files=None, head_ref="fix-1", head_repo="example-user/REPO", files_override=None,
                 user_type="User"):
        """changes: {path: bytes or None (removed)}; modes: {path: (mode, type)} overrides in the head tree;
        previous: {path: old path} for statuses renamed (the old path is removed in the head) or copied.

        The head commit's parent is the current default branch tip (the merge base); a second add_pull of the same
        number is a new push (a new head on the tip of that moment). The test merge commit (merge_commit_sha,
        parents [tip, head]) and base.sha are those of this moment and are never rebuilt (as on GitHub).
        mergeable True (the default) is computed on each read (_mergeable_now); any other value is served as
        given."""
        main = self.refs["main"]
        base_files = self.trees[self.commits[main]["tree"]]
        files = dict(base_files)
        for p, v in changes.items():
            if v is None:
                files.pop(p, None)
            else:
                files[p] = ("100644", self.put_blob(v))
        for p, old in (previous or {}).items():
            if (statuses or {}).get(p) == "renamed":
                files.pop(old, None)
        for p, (mode, typ) in (modes or {}).items():
            sha = files[p][1] if p in files else self.put_blob(b"x")
            files[p] = (mode, sha) if typ == "blob" else (mode, "c" * 40)
        tree = self.put_tree(files)
        head = self.put_commit(tree, [main], "head of pull request %d" % number)
        merge = self.put_commit(tree, [main, head], "test merge")
        pull = template("pull")
        pull.update({"number": number, "url": "https://api.github.com%s/pulls/%d" % (R, number),
                     "merge_commit_sha": merge, "mergeable": mergeable,
                     "labels": [{"name": lb} for lb in labels]})
        pull["user"] = {"login": author, "id": 1, "type": user_type}
        pull["base"]["ref"] = base_ref
        pull["base"]["sha"] = main
        pull["head"]["ref"] = head_ref
        pull["head"]["repo"]["full_name"] = head_repo
        pull["head"]["sha"] = head
        if mergeable is True:
            self.dynamic_mergeable.add(number)
        else:
            self.dynamic_mergeable.discard(number)
        self.mergeable_at[number] = main
        flist = []
        for p, v in changes.items():
            f = template("pull_file")
            f["filename"] = p
            f["status"] = (statuses or {}).get(p) or ("removed" if v is None else
                                                      "modified" if p in base_files else "added")
            if v is not None:
                f["sha"] = files[p][1]
            if previous and p in previous:
                f["previous_filename"] = previous[p]
            flist.append(f)
        if files_override is not None:
            flist = files_override
        pull["changed_files"] = len(flist) if changed_files is None else changed_files
        self.pulls[number] = pull
        self.files = getattr(self, "files", {})
        self.files[number] = flist
        issue = template("issue")
        issue.update({"number": number, "user": {"login": author, "type": user_type},
                      "labels": [{"name": lb} for lb in labels], "pull_request": {"url": "x"}})
        self.issues[number] = issue
        self.users = getattr(self, "users", {})
        if author not in self.users:
            self.add_user(author, created_at)
        return pull

    def add_user(self, login, created_at="2020-01-01T00:00:00Z", user_type="User"):
        """user_type: the account type GET /users/<login> answers ("User", a person's account; "Bot", a GitHub
        App; "Organization")."""
        self.users = getattr(self, "users", {})
        u = template("user")
        u.update({"login": login, "created_at": created_at, "type": user_type})
        self.users[login] = u

    def add_issue(self, number, author="example-user", body="", labels=("submission",), state="open",
                  closed_at=None):
        """closed_at: for state "closed", default an hour before the scenario clock (a recently closed Issue)."""
        issue = template("issue")
        issue.update({"number": number, "user": {"login": author, "type": "User"}, "body": body,
                      "labels": [{"name": lb} for lb in labels], "state": state})
        if state == "closed":
            issue["closed_at"] = closed_at or "2026-11-10T11:00:00Z"
        self.issues[number] = issue
        return issue

    def add_day_commit(self, message, merged_pull=None, merged_by="github-actions[bot]", merge_sha=None,
                       author=None, issue=None):
        """A commit of the day on main (with its own sha); merged_pull: also record that pull request as merged
        by merged_by (the merged_by confirmation of collect.day_counts) with this commit as its merge commit,
        or with merge_sha as its merge commit when given ("" leaves the field out of the API answer).
        The commit message names no contributor (automation.commit_message), so the contributor is the author of
        the merged pull request: author (a person's pull request; default the template's example-other), or with
        issue a pull request of the bot built from form Issue <issue> (head compat/issue-<issue> of this
        repository) whose author is author (default example-user); the Issue is added, closed, when missing."""
        e = template("commit_list_entry")
        e["commit"]["message"] = message
        e["sha"] = hashlib.sha1(("day-commit-%d" % self._next).encode()).hexdigest()
        self._next += 1
        self.commit_lists.append(e)
        if merged_pull is not None:
            p = template("pull_merged")
            p["number"] = merged_pull
            p["merged_by"] = {"login": merged_by, "type": "Bot" if merged_by.endswith("[bot]") else "User"}
            if merge_sha == "":
                del p["merge_commit_sha"]
            else:
                p["merge_commit_sha"] = merge_sha or e["sha"]
            if issue is not None:
                p["user"] = {"login": "github-actions[bot]", "type": "Bot"}
                p["head"] = {"ref": "compat/issue-%d" % issue, "sha": p["head"]["sha"],
                             "repo": {"id": 3000001, "name": "REPO", "full_name": "OWNER/REPO", "fork": False}}
                if issue not in self.issues:
                    self.add_issue(issue, author=author or "example-user", state="closed")
            elif author is not None:
                p["user"] = {"login": author, "type": "User"}
            self.pulls[merged_pull] = p
        return e["sha"]

    # ----- transport ----------------------------------------------------
    def mutating(self):
        return [c for c in self.calls if c[0] != "GET"]

    def request(self, method, path, params=None, body=None):
        # the same path check as the real transport (gh_http.HttpTransport): a path it refuses is refused here
        # too, before anything is recorded (nothing would have been sent)
        check_path(path)
        key = method + " " + path + ("?" + "&".join("%s=%s" % kv for kv in sorted((params or {}).items()))
                                     if params else "")
        self.calls.append((method, key, copy.deepcopy(body)))
        self.last_headers = {}
        for k in (key, method + " " + path):
            if self.answers.get(k):
                status, value, headers = self.answers[k].pop(0)
                self.last_headers = dict(headers or {})
                return status, copy.deepcopy(value)
        if key in self.fail or path in self.fail:
            return 500, {"message": "Server Error"}
        m = re.fullmatch(r"/repos/[^/]+/[^/]+/issues/([0-9]+)", path)
        if method == "GET" and m and int(m.group(1)) in self.deleted_issues:
            return 410, {"message": "This issue was deleted"}
        if key in self.routes:
            return self.routes[key]
        try:
            if method == "GET":
                return self._get(path, params or {})
            return self._write(method, path, body)
        except KeyError:
            return 404, {"message": "Not Found"}

    def _page(self, items, params):
        per = int(params.get("per_page", "30"))
        page = int(params.get("page", "1"))
        return 200, items[(page - 1) * per: page * per]

    def sleep(self, seconds):
        """The wait of gh.GitHub.wait (GitHub uses the transport's sleep): recorded, no time passes."""
        self.waits.append(seconds)
        self.now_epoch += seconds

    def clock(self):
        """The time of gh.GitHub's rate-limit wait (epoch seconds; moves only with sleep)."""
        return self.now_epoch

    def _get(self, path, params):
        m = re.fullmatch(R + r"/pulls/(\d+)", path)
        if m:
            n = int(m.group(1))
            value = copy.deepcopy(self.pulls[n])
            if n in self.dynamic_mergeable and value.get("state", "open") == "open" and not value.get("merged"):
                value["mergeable"] = self._mergeable_now(n, value)
                value["mergeable_state"] = {None: "unknown", True: "clean", False: "dirty"}.get(value["mergeable"],
                                                                                                "unknown")
            if n in self.forced:
                self.forced[n]["reads"] += 1
                if self.forced[n]["reads"] <= self.stale_after_force:
                    value["head"]["sha"] = self.forced[n]["old"]
                if self.forced[n]["reads"] <= max(self.stale_after_force, self.mergeable_false_after_force):
                    value["mergeable"], value["mergeable_state"] = False, "dirty"
            if self.pull_reads.get(n):
                # scripted read (for example mergeable null while GitHub computes the test merge)
                value.update(copy.deepcopy(self.pull_reads[n].pop(0)))
            return 200, value
        m = re.fullmatch(R + r"/pulls/(\d+)/files", path)
        if m:
            return self._page(self.files[int(m.group(1))], params)
        m = re.fullmatch(R + r"/issues/(\d+)", path)
        if m:
            return 200, self._with_count(self.issues[int(m.group(1))])
        m = re.fullmatch(R + r"/issues/(\d+)/comments", path)
        if m:
            return self._page(self.comments.get(int(m.group(1)), []), params)
        m = re.fullmatch(r"/users/([^/]+)", path)
        if m:
            return 200, copy.deepcopy(self.users[m.group(1)])
        if path == R + "/labels":
            return self._page(copy.deepcopy(self.repo_labels), params)
        if path == R + "/issues":
            label = params.get("labels")
            self._note_labels([label])
            state = params.get("state", "open")
            out = [i for i in self.issues.values() if i.get("state", "open") == state
                   and label in [lb["name"] for lb in i.get("labels", [])]]
            # numbers stand for creation order; direction asc (gh.list_closed_issues) or the open lists: oldest
            # first; direction desc (GitHub's default): newest first
            return self._page([self._with_count(i) for i in sorted(out, key=lambda i: i["number"],
                                                                    reverse=params.get("direction") == "desc")],
                              params)
        if path == R + "/pulls":
            # open pull requests by head "<owner>:<branch>" (collect.open_submissions)
            # (state=all: also closed and merged ones, gh.list_pulls_from)
            owner, _, branch = params.get("head", "").partition(":")
            every = params.get("state") == "all"
            out = [copy.deepcopy(p) for n, p in sorted(self.pulls.items())
                   if (every or (p.get("state", "open") == "open"
                                 and self.issues.get(n, {}).get("state", "open") == "open"))
                   and p["head"]["ref"] == branch and p["head"]["repo"]["full_name"].split("/")[0] == owner]
            return self._page(out, params)
        if path == "/search/issues":
            # qualifiers used by collect.open_submissions: repo:, is:open, is:closed, is:pr, is:issue, author:
            q = params.get("q", "").split()
            login = next((t[len("author:"):] for t in q if t.startswith("author:")), None)
            items = [{"number": i["number"], "labels": copy.deepcopy(i.get("labels", [])), "title": i.get("title"),
                      "user": copy.deepcopy(i["user"]), "state": i.get("state", "open"),
                      **({"pull_request": {"url": "x"}} if "pull_request" in i else {})}
                     for i in sorted(self.issues.values(), key=lambda i: i["number"])
                     if ("is:open" not in q or i.get("state", "open") == "open")
                     and ("is:closed" not in q or i.get("state", "open") == "closed")
                     and all((i.get("closed_at") or "") >= t[len("closed:>="):] for t in q
                             if t.startswith("closed:>="))
                     and (login is None or i["user"]["login"] == login)
                     and ("is:pr" not in q or "pull_request" in i)
                     and ("is:issue" not in q or "pull_request" not in i)]
            value = template("search_issues")
            value["incomplete_results"] = getattr(self, "search_incomplete", False)
            per = int(params.get("per_page", "30"))
            page = int(params.get("page", "1"))
            value["items"] = items[(page - 1) * per: page * per]
            value["total_count"] = len(items)
            return 200, value
        if path == R + "/commits":
            return self._page(self.commit_lists, params)
        m = re.fullmatch(R + r"/git/ref/heads/(.+)", path)
        if m:
            v = template("git_ref")
            v["ref"] = "refs/heads/" + m.group(1)
            v["object"]["sha"] = self.refs[m.group(1)]
            return 200, v
        m = re.fullmatch(R + r"/git/commits/([0-9a-f]{40})", path)
        if m:
            c = self.commits[m.group(1)]
            v = template("git_commit")
            v.update({"sha": m.group(1), "message": c["message"], "parents": [{"sha": p} for p in c["parents"]]})
            v["tree"]["sha"] = c["tree"]
            v["committer"]["date"] = c["date"]
            return 200, v
        m = re.fullmatch(R + r"/git/trees/([0-9a-f]{40})", path)
        if m:
            t = self.trees[m.group(1)]
            v = template("git_tree")
            v["sha"] = m.group(1)
            entries, dirs = [], set()
            for p, (mode, sha) in sorted(t.items()):
                parts = p.split("/")
                for k in range(1, len(parts)):
                    dirs.add("/".join(parts[:k]))
                typ = "commit" if mode == "160000" else "blob"
                e = {"path": p, "mode": mode, "type": typ, "sha": sha}
                if typ == "blob":
                    e["size"] = len(self.blobs.get(sha, b""))
                entries.append(e)
            entries += [{"path": d, "mode": "040000", "type": "tree", "sha": "9" * 40} for d in sorted(dirs)]
            v["tree"] = entries
            v["truncated"] = getattr(self, "truncate", False)
            return 200, v
        m = re.fullmatch(R + r"/git/blobs/([0-9a-f]{40})", path)
        if m:
            data = self.blobs[m.group(1)]
            v = template("git_blob")
            v.update({"sha": m.group(1), "size": len(data), "content": base64.encodebytes(data).decode("ascii")})
            return 200, v
        m = re.fullmatch(R + r"/compare/([0-9a-f]{40})\.\.\.([0-9a-f]{40})", path)
        if m:
            base, head = m.group(1), m.group(2)
            if base == head:
                status = "identical"
            elif base in self.ancestors(head):
                status = "ahead"
            elif head in self.ancestors(base):
                status = "behind"
            else:
                status = "diverged"
            v = template("compare")
            v["status"] = self.compare_status.get((base, head), status)
            mb = self.merge_base(base, head)
            if base in self.commits:
                v["base_commit"]["sha"] = base
                v["base_commit"]["commit"]["tree"]["sha"] = self.commits[base]["tree"]
            if mb is not None:
                v["merge_base_commit"]["sha"] = mb
                v["merge_base_commit"]["commit"]["tree"]["sha"] = self.commits[mb]["tree"]
                v["merge_base_commit"]["parents"] = [{"sha": p} for p in self.commits[mb]["parents"]]
                old, new = self.trees[self.commits[mb]["tree"]], self.trees[self.commits[head]["tree"]]
                v["files"] = [{"sha": new[p][1] if p in new else "0" * 40, "filename": p,
                               "status": "removed" if p not in new else "added" if p not in old else "modified"}
                              for p in sorted(set(old) | set(new)) if old.get(p) != new.get(p)]
            else:
                v.pop("merge_base_commit", None)
            return 200, v
        return 404, {"message": "Not Found"}

    def _with_count(self, issue):
        """A copy of an Issue as GitHub answers it: "comments" is the number of its comments now."""
        value = copy.deepcopy(issue)
        value["comments"] = len(self.comments.get(value.get("number"), []))
        return value

    def _note_labels(self, names):
        from tools.compat.labels import LABELS
        self.unknown_labels.update(n for n in names if n not in LABELS)

    def pull_files_from_tree(self, n):
        """The files list and changed_files of pull request n from its trees (merge base with the default branch
        tip to the head), as GitHub lists them after a push: added, modified or removed, with the blob id."""
        pull = self.pulls[n]
        head = pull["head"]["sha"]
        mb = self.merge_base(self.refs["main"], head)
        old = self.trees[self.commits[mb]["tree"]] if mb else {}
        new = self.trees[self.commits[head]["tree"]]
        flist = []
        for p in sorted(set(old) | set(new)):
            if old.get(p) == new.get(p):
                continue
            f = template("pull_file")
            f["filename"] = p
            f["status"] = "removed" if p not in new else "added" if p not in old else "modified"
            f["sha"] = new[p][1] if p in new else "0" * 40
            flist.append(f)
        self.files = getattr(self, "files", {})
        self.files[n] = flist
        pull["changed_files"] = len(flist)

    def merge_result(self, pull):
        """The squash merge onto the current tip: {path: (mode, sha)}, or None when it conflicts (GitHub: 405)."""
        main, head = self.refs["main"], pull["head"]["sha"]
        return self.three_way(self.merge_base(main, head), main, head)

    def _merge(self, n, pull, body, result=None):
        result = self.merge_result(pull) if result is None else result
        tree = self.put_tree(result)
        sha = self.put_commit(tree, [self.refs["main"]], body["commit_title"] + "\n\n" + body["commit_message"])
        self.refs["main"] = sha
        pull["state"] = "closed"
        pull["merged"] = True
        pull["merged_by"] = copy.deepcopy(template("pull_merged")["merged_by"])
        pull["merge_commit_sha"] = sha          # after a merge the API reports the squash commit
        self.commit_lists.insert(0, dict(template("commit_list_entry"), sha=sha))
        self.commit_lists[0]["commit"] = dict(self.commit_lists[0]["commit"],
                                              message=self.commits[sha]["message"])
        if n in self.issues:
            self.issues[n]["state"] = "closed"
        self.merged.append(n)
        if self.after_merge is not None:
            self.after_merge(n)
        v = template("merge_result")
        v["sha"] = sha
        return 200, v

    def _write(self, method, path, body):
        if method == "POST" and path == R + "/git/blobs":
            data = base64.b64decode(body["content"])
            return 201, {"sha": self.put_blob(data), "url": "x"}
        if method == "POST" and path == R + "/git/trees":
            flat = dict(self.trees[body["base_tree"]]) if body.get("base_tree") else {}
            for e in body["tree"]:
                if "content" in e:
                    # GitHub writes the blob of the text it received: its UTF-8 bytes. The body is sent through
                    # JSON as the real transport sends it (ensure_ascii), so the text is the one GitHub decodes.
                    if "sha" in e:
                        return 422, {"message": "Use either tree.sha or content"}
                    text = json.loads(json.dumps(e["content"], ensure_ascii=True))
                    flat[e["path"]] = (e["mode"], self.put_blob(text.encode("utf-8")))
                elif e.get("sha") is None:
                    flat.pop(e["path"], None)
                else:
                    flat[e["path"]] = (e["mode"], e["sha"])
            sha = tree_id(flat)
            self.trees[sha] = flat
            return 201, {"sha": sha, "tree": [], "truncated": False}
        if method == "POST" and path == R + "/git/commits":
            sha = self.put_commit(body["tree"], body["parents"], body["message"])
            return 201, {"sha": sha, "tree": {"sha": body["tree"]}, "parents": [{"sha": p} for p in body["parents"]]}
        if method == "POST" and path == R + "/git/refs":
            branch = body["ref"][len("refs/heads/"):]
            if branch in self.refs:
                return 422, {"message": "Reference already exists"}
            self.refs[branch] = body["sha"]
            return 201, {"ref": body["ref"], "object": {"sha": body["sha"]}}
        m = re.fullmatch(R + r"/git/refs/heads/(.+)", path)
        if method == "PATCH" and m:
            branch = m.group(1)
            if branch not in self.refs or body["sha"] not in self.commits:
                return 422, {"message": "Reference does not exist"}
            if not body.get("force") and self.refs.get(branch) not in self.ancestors(body["sha"]):
                return 422, {"message": "Update is not a fast forward"}
            self.refs[branch] = body["sha"]
            # GitHub moves the head of every open pull request of this branch (a push to the branch)
            for n, p in sorted(self.pulls.items()):
                if (p.get("state", "open") == "open" and not p.get("merged") and p["head"]["ref"] == branch
                        and p["head"]["repo"]["full_name"] == REPO):
                    if body.get("force"):
                        self.forced[n] = {"old": p["head"]["sha"], "reads": 0}
                    p["head"]["sha"] = body["sha"]
                    self.pull_files_from_tree(n)
                    self.mergeable_at.pop(n, None)       # computed again (null first with null_after_move)
            return 200, {"ref": "refs/heads/" + branch, "object": {"sha": body["sha"]}}
        m = re.fullmatch(R + r"/pulls/(\d+)/merge", path)
        if method == "PUT" and m:
            n = int(m.group(1))
            pull = self.pulls[n]
            if n in self.forced and self.forced[n]["reads"] < self.merge_405_reads:
                return 405, {"message": "Pull Request is not mergeable"}
            script = self.merge_answers.get(n)
            if script:
                # scripted answer of the merge request of this pull request (one entry per request):
                # (status, False): answer status, nothing merged;
                # (status, True): merge as usual, then answer status instead of 200 (the answer is lost);
                # status None: no answer at all (the transport's network failure)
                status, merge_first = script.pop(0)
                if merge_first:
                    self._merge(n, pull, body)
                if status is None:
                    raise ApiError(0, "unreachable")
                return status, {"message": "scripted answer %d" % status}
            if body["sha"] != pull["head"]["sha"]:
                return 409, {"message": "Head branch was modified"}
            result = self.merge_result(pull)
            if result is None:
                return 405, {"message": "Pull Request has merge conflicts"}
            return self._merge(n, pull, body, result)
        m = re.fullmatch(R + r"/issues/(\d+)/comments", path)
        if method == "POST" and m:
            c = template("issue_comment")
            c.update({"id": 6000000 + self._next, "body": body["body"], "user": {"login": "github-actions[bot]"}})
            self._next += 1
            self.comments.setdefault(int(m.group(1)), []).append(c)
            return 201, c
        m = re.fullmatch(R + r"/issues/comments/(\d+)", path)
        if method == "PATCH" and m:
            for cs in self.comments.values():
                for c in cs:
                    if c["id"] == int(m.group(1)):
                        c["body"] = body["body"]
                        return 200, c
            return 404, {"message": "Not Found"}
        if method == "POST" and path == R + "/labels":
            if any(lb["name"].casefold() == body["name"].casefold() for lb in self.repo_labels):
                return 422, {"message": "Validation Failed", "errors": [{"code": "already_exists"}]}
            self.repo_labels.append({"name": body["name"], "color": body.get("color", "ededed"),
                                     "description": body.get("description")})
            return 201, dict(self.repo_labels[-1])
        m = re.fullmatch(R + r"/issues/(\d+)/labels", path)
        if method == "PUT" and m:
            self._note_labels(body["labels"])
            n = int(m.group(1))
            labels = [{"name": lb} for lb in body["labels"]]
            if n in self.issues:
                self.issues[n]["labels"] = labels
            if n in self.pulls:
                self.pulls[n]["labels"] = labels
            return 200, labels
        if method == "POST" and path == R + "/issues":
            self._note_labels(body["labels"])
            n = max(list(self.issues) + list(self.pulls) + [100]) + 1
            issue = self.add_issue(n, author="github-actions[bot]", body=body["body"], labels=body["labels"])
            issue["title"] = body["title"]
            return 201, issue
        m = re.fullmatch(R + r"/pulls/(\d+)", path)
        if method == "PATCH" and m:
            # close or reopen a pull request (state only); its Issues-API twin follows
            n = int(m.group(1))
            pull = self.pulls[n]
            pull["state"] = body["state"]
            if n in self.issues:
                self.issues[n]["state"] = body["state"]
            return 200, copy.deepcopy(pull)
        m = re.fullmatch(R + r"/issues/(\d+)", path)
        if method == "PATCH" and m:
            issue = self.issues[int(m.group(1))]
            before = issue.get("state", "open")
            issue.update(body)
            # GitHub's fields of a state change (as for the token of the automation, which is the only account
            # that sends requests through this transport): a close names the closer (closed_by) and gives
            # state_reason "completed"; a reopen gives state_reason "reopened" (closed_by is left as it was)
            if body.get("state") == "closed" and before != "closed":
                issue["closed_by"] = {"login": "github-actions[bot]", "type": "Bot"}
                issue["state_reason"] = "completed"
            elif body.get("state") == "open" and before == "closed":
                issue["state_reason"] = "reopened"
                issue["closed_at"] = None
            return 200, issue
        if method == "POST" and path == R + "/pulls":
            n = max(list(self.issues) + list(self.pulls) + [100]) + 1
            pull = template("pull")
            pull.update({"number": n, "title": body["title"], "body": body["body"],
                         "user": {"login": "github-actions[bot]", "type": "Bot"}})
            pull["head"]["ref"] = body["head"]
            pull["head"]["repo"]["full_name"] = REPO
            if body["head"] in self.refs:
                pull["head"]["sha"] = self.refs[body["head"]]
            self.pulls[n] = pull
            if pull["head"]["sha"] in self.commits:
                # the files list and changed_files of the new head; mergeable computed on each read
                self.pull_files_from_tree(n)
                self.dynamic_mergeable.add(n)
                self.mergeable_at[n] = self.refs.get("main")
            self.issues[n] = {"number": n, "user": pull["user"], "labels": [], "pull_request": {"url": "x"},
                              "state": "open", "title": body["title"]}
            return 201, pull
        if method == "POST" and re.fullmatch(R + r"/actions/workflows/[a-z0-9-]+\.yml/dispatches", path):
            return 204, None
        return 404, {"message": "Not Found"}
