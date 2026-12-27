"""Turn GitHub REST responses into the judgment input (judge.JudgeInput).

Order: the cheap facts first (pull request, contributor,
counts, halted state); judge.precheck() may stop there. Only then, all by
sha: the default branch tip, the merge base of that tip and the pull
request's head (compare), the recursive trees of the head, the merge base
and the tip, the files list (paginated, at most 3000 entries), and the blobs
that differ from the base checkout.

What is judged is the tree that the squash merge produces: the tip's tree
with the pull request's changes (merge-base tree to head tree) applied
(overlay). GitHub's test merge commit is not read: GitHub does not rebuild it
when the default branch moves, while the merge itself is made onto the
current tip. The files list must name exactly the changed paths, and the tip
must have the merge base's entry at every changed path; otherwise the
judgment holds (files-mismatch, base-conflict).

Trees are materialized under a scratch directory:
  <scratch>/base   the data directories of the default branch tip
  <scratch>/merge  the data directories of the overlay result
Both get policy/ and schema/ copied from the base checkout, so the merge
result is validated and built with the base rules (never with the rules a
submission brings). The checkout is used only for these rules and as a cache
of blobs whose id matches.
"""

import datetime
import os
import re
import shutil

from .errors import code
from .gh import ApiError, LOGIN_RE, SHA_RE, TREE_LEAF_MODES, git_blob_sha, git_tree_sha
from .judge import FileChange, JudgeInput
from .validate import load_policy, load_schemas

DATA_DIRS = ("spec", "items", "products", "support")
RULE_DIRS = ("policy", "schema")
# applied with fullmatch only
_PATH_RE = re.compile(r"[A-Za-z0-9._-]{1,100}(?:/[A-Za-z0-9._-]{1,100}){0,7}")
# Large-Change and Weaker-Source name what a merge changed (review list, revert); they are not counted. No trailer
# names the contributor (automation.commit_message writes no login; day_counts reads the author from the pull
# request).
TRAILER_RE = re.compile(r"Compat-(Product|Unfavourable|New-Product|Submission|Large-Change|"
                        r"Weaker-Source|Judged-Tree|Judged-Tip): ([!-~][ -~]{0,79})")
TITLE_RE = re.compile(r"Compat data: submission #([1-9][0-9]{0,8})(?: \([a-z][a-z0-9]{0,19}(?:-[a-z0-9]{1,20}){0,4}\))?")
DAY_COMMITS_MAX = 1000          # 10 pages of 100 (gh.list_commits); reaching it means the day may be incomplete
PAGE_PROPOSAL_LABEL = "page-proposal"   # label of the page-proposal form (forms.py); not a data submission
SEARCH_MAX = 1000               # gh.search_issues_checked reads at most 10 pages of 100 (the search API's own limit)


class CollectError(Exception):
    def __init__(self, reason):
        super().__init__(reason)
        self.reason = code(reason)


class PolicyError(Exception):
    def __init__(self, findings):
        super().__init__(", ".join(f.code for f in findings))
        self.findings = findings


def load_base_policy(checkout):
    """Policy files of the base checkout, validated with its schemas. Raises PolicyError."""
    out = []
    sset = load_schemas(checkout, out)
    if not out:
        out.extend(sset.check_schemas(None))
    policy = None
    if not out:
        policy, _ctx = load_policy(checkout, sset, out)
    if out or policy is None:
        raise PolicyError(out)
    return policy


def parse_time(text):
    if not isinstance(text, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", text):
        raise ApiError(0, "time")
    return datetime.datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)


def day_start(now):
    n = now.astimezone(datetime.timezone.utc)
    return datetime.datetime(n.year, n.month, n.day, tzinfo=datetime.timezone.utc)


def iso(t):
    return t.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def automation_trailers(msg):
    """The trailers of a squash message written by automation.commit_message(), or None.

    The first line must be exactly the title that commit_message() writes; the
    final paragraph must consist only of known trailer lines (each matched as
    a whole line, no stripping); Compat-Submission must equal the title's number.
    Anything else is not counted (also a trailer that names a contributor: the automation writes no login).
    Returns {"submission": n, "unfavourable": [(pid, n)], "new_product": bool}.
    """
    if not isinstance(msg, str):
        return None
    lines = msg.split("\n")
    t = TITLE_RE.fullmatch(lines[0])
    if not t:
        return None
    paragraphs = [p for p in msg.rstrip("\n").split("\n\n")]
    if len(paragraphs) < 2:
        return None
    out = {"submission": int(t.group(1)), "unfavourable": [], "new_product": False}
    seen_submission = None
    for line in paragraphs[-1].split("\n"):
        m = TRAILER_RE.fullmatch(line)
        if not m:
            return None
        key, value = m.group(1), m.group(2)
        if key == "Submission":
            if not re.fullmatch(r"[1-9][0-9]{0,8}", value):
                return None
            seen_submission = int(value)
        elif key == "Unfavourable":
            mm = re.fullmatch(r"([a-z0-9-]{1,100}) ([0-9]{1,7})", value)
            if not mm:
                return None
            out["unfavourable"].append((mm.group(1), int(mm.group(2))))
        elif key == "New-Product":
            out["new_product"] = True
    if seen_submission != out["submission"]:
        return None
    return out


def _merge_author(gh, pull, repo):
    """The contributor of a merged pull request, lower case, or None: the author of the pull request, or for one
    that the bot built from a form Issue the author of that Issue (resolve_author; repo is
    policy/automerge.json repository). Without repo, the author of the pull request. None when it cannot be told
    (the Issue is gone: 404, or 410 for an Issue the owner deleted, as automation.py treats them; or it was opened
    by a bot account). Other API errors are raised."""
    if repo is None:
        login = (pull.get("user") or {}).get("login")
        return login.lower() if isinstance(login, str) and LOGIN_RE.fullmatch(login) else None
    try:
        login, _issue = resolve_author(gh, pull, {"automerge": {"repository": repo}})
    except ApiError as e:
        if e.status in (404, 410):
            return None
        raise
    return login.lower() if login else None


def day_counts(gh, branch, now, automation_login, bot_logins=None, repo=None, cache=None):
    """Counts of the UTC day from the squash commits of automatic merges on the default branch.

    bot_logins (policy/automerge.json repository.bot_logins): when given, by_author counts only the merges of
    pull requests that the automation built from form Issues (author in bot_logins): files that a person sent
    as a pull request are outside the per-person daily merge limit and do not count against it (CONTRIBUTING.md
    rule 9). Their merges still count for unfavourable and new_products.

    The commit message names no contributor (automation.commit_message); by_author takes the contributor from
    the merged pull request (_merge_author: for a pull request of the bot, the author of its form Issue, which
    needs repo, policy/automerge.json repository). A merge whose contributor cannot be told (its Issue is gone)
    is left out of by_author only.

    A commit counts only when
    1. its first line is exactly the title that automation.commit_message() writes
       (Compat data: submission #<n>, optional product id);
    2. the API reports pull request <n> as merged by the automation's identity
       (automation_login, policy/automerge.json repository.automation_login);
    3. the commit's sha equals that pull request's merge_commit_sha (so a commit that
       repeats the message of an automatic merge is not counted a second time);
    4. its final paragraph parses (automation_trailers) and names submission <n>.
    Commits failing 1, 2 or 3 (also: pull request <n> does not exist, 404) are not the
    automation's squash commit and are skipped without a finding:
    another account can write any message, but cannot make GitHub report its commit as
    the merge commit of a pull request merged by the automation. A commit passing 1-3
    whose trailers do not parse (4) IS the automation's own squash commit, so skipping it
    would silently lower the counts: CollectError day-count-incomplete instead. The same
    code when the API answer has no merge_commit_sha, and when the commit listing reaches
    its page cap. A failing API call raises ApiError (the judgment becomes hold/retry).

    cache: None, or a dict kept for one run (automation.Ctx.day_cache) with the result for each listed commit
    (by its sha) that was confirmed as an automatic merge in this run. The commits of the day are listed on every
    call (new merges appear), but a confirmed commit is not looked at again: its pull request and that pull
    request's Issue are not read a second time. What confirmed it does not change within a run (a merged pull
    request stays merged, by the same account, with the same merge commit; the author of a form Issue stays the
    same), so the counts are those without the cache. A commit that was not confirmed (another title, a pull
    request that does not exist, is not merged or was merged by another account) is not kept: it is looked at
    again on the next call, as without the cache. Errors (CollectError, ApiError) leave nothing in the cache.
    The cache is not kept between runs (each run of the workflows starts without it), and it is valid only for
    the same automation_login, bot_logins and repo (the policy of the run).
    Returns {"by_author": {login: n}, "unfavourable": {pid: n}, "new_products": n}.
    """
    res = {"by_author": {}, "unfavourable": {}, "new_products": 0}
    commits = gh.list_commits(branch, iso(day_start(now)))
    if len(commits) >= DAY_COMMITS_MAX:
        raise CollectError("day-count-incomplete")
    for c in commits:
        sha = c.get("sha") if isinstance(c, dict) else None
        key = sha if isinstance(sha, str) and SHA_RE.fullmatch(sha) else None
        if cache is not None and key is not None and key in cache:
            entry = cache[key]
        else:
            entry = _day_entry(gh, c, automation_login, bot_logins, repo)
            if cache is not None and key is not None and entry is not None:
                cache[key] = entry
        if entry is None:
            continue
        login, unfavourable, new_product = entry
        if login is not None:
            res["by_author"][login] = res["by_author"].get(login, 0) + 1
        for pid, n in unfavourable:
            res["unfavourable"][pid] = res["unfavourable"].get(pid, 0) + n
        if new_product:
            res["new_products"] += 1
    return res


def _day_entry(gh, c, automation_login, bot_logins, repo):
    """What one listed commit adds to day_counts: None (not an automation squash commit), or (contributor login
    counted in by_author or None, [(pid, n)] unfavourable, new product). Raises as day_counts describes."""
    msg = (c.get("commit") or {}).get("message") if isinstance(c, dict) else None
    t = TITLE_RE.fullmatch(msg.split("\n", 1)[0]) if isinstance(msg, str) else None
    if not t:
        return None
    number = int(t.group(1))
    try:
        pull = gh.get_pull(number)
    except ApiError as e:
        if e.status == 404:
            return None              # no such pull request: anyone can write this title, not an automation commit
        raise                        # a real API failure (network, 5xx, rate limit): api-error
    if not isinstance(pull, dict):
        return None
    merged_by = (pull.get("merged_by") or {}).get("login")
    if pull.get("merged") is not True or merged_by != automation_login:
        return None
    merge_sha = pull.get("merge_commit_sha")
    if not isinstance(merge_sha, str) or not SHA_RE.fullmatch(merge_sha):
        raise CollectError("day-count-incomplete")
    if c.get("sha") != merge_sha:
        return None
    tr = automation_trailers(msg)
    if tr is None or tr["submission"] != number:
        raise CollectError("day-count-incomplete")
    login = None
    if bot_logins is None or (pull.get("user") or {}).get("login") in bot_logins:
        login = _merge_author(gh, pull, repo)
    return login, list(tr["unfavourable"]), bool(tr["new_product"])


def halted_issue_open(gh):
    return any("pull_request" not in i for i in gh.list_open_issues("automerge-halted") if isinstance(i, dict))


def materialize(gh, tree_listing, checkout, out_dir, max_bytes, rules_from_tree=False):
    """Write the data directories of a git tree listing to out_dir.

    policy/ and schema/ are copied from the checkout (judgment: the base rules),
    or taken from the tree itself when rules_from_tree is true (publishing the
    default branch, whose own rules are the owner's). A blob identical to the
    checkout's file is copied locally; others are fetched and checked against
    their blob id.
    """
    if not isinstance(tree_listing, dict) or tree_listing.get("truncated") or not isinstance(tree_listing.get("tree"), list):
        raise CollectError("tree-truncated")
    if os.path.lexists(out_dir):
        shutil.rmtree(out_dir)
    os.makedirs(out_dir)
    dirs = DATA_DIRS + (RULE_DIRS if rules_from_tree else ())
    for e in tree_listing["tree"]:
        path = e.get("path") if isinstance(e, dict) else None
        if not isinstance(path, str) or path.split("/", 1)[0] not in dirs or e.get("type") == "tree":
            continue
        if (not _PATH_RE.fullmatch(path) or ".." in path.split("/") or e.get("type") != "blob"
                or e.get("mode") != "100644" or not isinstance(e.get("size"), int) or e["size"] > max_bytes):
            raise CollectError("base-invalid")
        local = os.path.join(checkout, *path.split("/"))
        data = None
        if os.path.isfile(local) and not os.path.islink(local):
            with open(local, "rb") as f:
                data = f.read()
            if git_blob_sha(data) != e.get("sha"):
                data = None
        if data is None:
            data = gh.get_blob(e.get("sha"))
            if git_blob_sha(data) != e.get("sha"):
                raise ApiError(0, "blob content")
        target = os.path.join(out_dir, *path.split("/"))
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "wb") as f:
            f.write(data)
    if not rules_from_tree:
        for d in RULE_DIRS:
            shutil.copytree(os.path.join(checkout, d), os.path.join(out_dir, d))


def resolve_author(gh, pull, policy, seen=None):
    """(login, issue number). A pull request created by the bot is attributed to the author of its Issue
    (head branch <issue_branch_prefix><n> in this repository); None when that fails. seen: an optional dict
    that receives the Issue as read ("issue"), so that the caller needs no second call."""
    repo = policy["automerge"]["repository"]
    login = ((pull.get("user") or {}).get("login"))
    if not isinstance(login, str) or not LOGIN_RE.fullmatch(login):
        return None, None
    if login not in repo["bot_logins"]:
        return login, None
    head = pull.get("head") or {}
    head_repo = (head.get("repo") or {}).get("full_name")
    m = re.fullmatch(re.escape(repo["issue_branch_prefix"]) + r"([1-9][0-9]{0,8})", head.get("ref") or "")
    if head_repo != repo["full_name"] or not m:
        return None, None
    issue = gh.get_issue(int(m.group(1)))
    if seen is not None:
        seen["issue"] = issue
    ilogin = (issue.get("user") or {}).get("login") if isinstance(issue, dict) else None
    if "pull_request" in (issue or {}) or not isinstance(ilogin, str) or not LOGIN_RE.fullmatch(ilogin) \
            or ilogin in repo["bot_logins"]:
        return None, int(m.group(1))
    return ilogin, int(m.group(1))


def withdrawn(issue, author, repo):
    """True when the Issue that an automation pull request was built from has been closed by its author or
    by the repository owner (the login before the slash of repository.full_name): the submission is
    withdrawn. The closer is GitHub's closed_by of the Issue. Not withdrawn when the Issue is open, when the
    closer is missing or one of bot_logins (the automation closes the Issue after a merge, after a clean-up of a
    merge whose answer was lost, when it closes a submission over the per-author open limit, and when it rejects a
    form submission: automation.issue_to_pr, _close_rejected, finish_rejected_issues), or when
    somebody else closed it (a collaborator with triage access: the pull request is judged as before).
    author: the Issue's author as resolved by resolve_author (None: not an automation pull request)."""
    if author is None or not isinstance(issue, dict) or issue.get("state") != "closed" or "pull_request" in issue:
        return False
    closer = (issue.get("closed_by") or {}).get("login") if isinstance(issue.get("closed_by"), dict) else None
    if not isinstance(closer, str) or not LOGIN_RE.fullmatch(closer) or closer in repo["bot_logins"]:
        return False
    owner = repo["full_name"].split("/", 1)[0]
    return closer.lower() in (author.lower(), owner.lower())


# Bound of the head-branch lookups of open_submission_keys (code constants, not in policy/):
# only the contributor's own Issues closed within the last RECENT_CLOSED_DAYS days are looked up (the daily merge
# limit of 3 lets at most 21 submissions of one person merge in 7 days), and at most RECENT_CLOSED_MAX of them;
# more than that holds THAT contributor's judgment with open-count-incomplete. One judgment therefore makes at
# most 10 + 1 + RECENT_CLOSED_MAX = 41 calls here, whatever anybody's history.
RECENT_CLOSED_DAYS = 7
RECENT_CLOSED_MAX = 30


class Keys(set):
    """The keys of open_submission_keys. pulls: the keys that are pull requests the contributor opened (files
    sent by hand); the others are form submissions (an Issue, with the automation's pull request if any) and any
    other open Issue of the contributor. The per-author open limit counts the two kinds separately
    (open_submissions kind)."""

    def __init__(self, items=()):
        super().__init__(items)
        self.pulls = set()

    def of_kind(self, kind):
        """The keys of one kind: PULL (a hand-made pull request) or FORM (everything else); None: all."""
        if kind is None:
            return set(self)
        return {k for k in self if (k in self.pulls) == (kind == PULL)}


PULL, FORM = "pull", "form"


def submission_kind(issue_no):
    """FORM for a pull request built from a form Issue (resolve_author found the Issue), PULL otherwise."""
    return FORM if issue_no else PULL


def open_submission_keys(gh, repo, login, now):
    """Keys of the contributor's open submissions: a pull request number, or the Issue number for the Issue
    route (an Issue and the pull request the automation opened from it are one key). Returns a Keys set, which
    also tells which keys are the contributor's own pull requests.

    Counted: the contributor's open Issues and pull requests, and the open pull requests that the automation
    created from the contributor's Issues (head branch <issue_branch_prefix><n> of this repository, author in
    bot_logins) while they are open, also after the Issue was closed, for Issues closed within the last
    RECENT_CLOSED_DAYS days (an Issue closed earlier whose pull request is still open is not counted: the price
    of the bound). Issues labelled page-proposal (proposals for the page text) are not counted.

    Every search is restricted to author:<login>, so only the contributor's own Issues and pull requests can
    fill it: nobody else can make it reach a cap for this contributor. Calls: the open search (at most 10 pages,
    the contributor's own volume), one page of the recently closed search, at most RECENT_CLOSED_MAX lookups.
    A search that reaches its cap or that GitHub reports as incomplete, and more than RECENT_CLOSED_MAX recently
    closed Issues, raise CollectError open-count-incomplete (hold and retry; never counted as complete).
    """
    def labels_of(i):
        labels = i.get("labels") if isinstance(i.get("labels"), list) else []
        return [lb.get("name") for lb in labels if isinstance(lb, dict)]

    def search(query, max_pages=10, cap=SEARCH_MAX):
        items, incomplete = gh.search_issues_checked(query, max_pages)
        if incomplete or len(items) >= cap:
            raise CollectError("open-count-incomplete")
        return [i for i in items if isinstance(i, dict) and isinstance(i.get("number"), int)
                and not isinstance(i.get("number"), bool) and PAGE_PROPOSAL_LABEL not in labels_of(i)]

    repo_full = repo["full_name"]
    found = search("repo:%s is:open author:%s" % (repo_full, login))
    keys = Keys(i["number"] for i in found)
    # the contributor's own open pull requests (files sent by hand); every other key is a form submission
    keys.pulls = {i["number"] for i in found if "pull_request" in i}
    since = (now.astimezone(datetime.timezone.utc) - datetime.timedelta(days=RECENT_CLOSED_DAYS)).date().isoformat()
    recent = search("repo:%s is:issue is:closed closed:>=%s author:%s" % (repo_full, since, login),
                    max_pages=1, cap=RECENT_CLOSED_MAX + 1)
    for i in recent:
        n = i["number"]
        if "pull_request" in i or n in keys:
            continue
        for p in gh.list_open_pulls_from("%s%d" % (repo["issue_branch_prefix"], n)):
            head = (p.get("head") or {}) if isinstance(p, dict) else {}
            if ((p.get("user") or {}).get("login") in repo["bot_logins"]
                    and (head.get("repo") or {}).get("full_name") == repo_full
                    and head.get("ref") == "%s%d" % (repo["issue_branch_prefix"], n)):
                keys.add(n)
    return keys


def open_submissions(gh, repo, login, exclude, own_key, now, cache=None, kind=None):
    """Open submissions of the contributor that are OLDER than this one (lower key), of the same kind as this
    one (kind PULL: the contributor's own pull requests; FORM: form submissions and other open Issues; None:
    all). The per-author open limit (max_open_per_author) applies to each kind on its own, so one account has at
    most that many open form submissions and that many open hand-made pull requests at a time.

    Only older ones count, so the contributor's oldest open submission is never held or closed by the
    per-author open limit (no deadlock); a later one over the limit is closed without merging when the
    automation confirms that the older ones are still open (automation._confirmed_older), and held for now
    otherwise (hold-temporary: not confirmed, or a sweep run whose clean-up failed; hold-retry when a read of
    the confirmation fails).
    own_key: the key of the submission being judged (Issue number for the Issue route, else the
    pull request number). cache: {login: keys} kept for one sweep run (automation.Ctx.open_keys),
    so that several held submissions of one author cost one count; a merge removes the author's
    entry. repo: policy/automerge.json repository.
    """
    k = login.lower()
    if cache is not None and k in cache:
        keys = cache[k]
    else:
        keys = open_submission_keys(gh, repo, login, now)
        if cache is not None:
            cache[k] = keys
    same = keys.of_kind(kind) if isinstance(keys, Keys) else set(keys)
    return sum(1 for n in same if n not in exclude and n < own_key)


# GitHub computes "mergeable" in the background after a pull request is opened or pushed to, and again after the
# default branch moved (the first read after the move answers null); until then "get a pull
# request" answers null. A judgment that reads null reads the pull request again
# at most MERGEABLE_REREADS times, MERGEABLE_WAIT_SECONDS apart (at most 9 seconds and 3 calls more per judgment),
# before it gives merge-pending (hold-retry).
MERGEABLE_REREADS = 3
MERGEABLE_WAIT_SECONDS = 3


def _reread_mergeable(gh, number, first, allowance=None):
    """The pull request read again until mergeable is not null (at most MERGEABLE_REREADS reads, each after a
    wait of MERGEABLE_WAIT_SECONDS through gh.wait). Every read must show the same head commit and target branch
    as the first read, otherwise CollectError pull-changed (hold-retry): the judgment never mixes two states.
    allowance: None, or a one-element list with the re-reads left for the whole run (the sweep): each re-read
    takes one; none left means no further re-read. Returns the last read (its mergeable may still be null)."""
    head = ((first.get("head") or {}).get("sha"), (first.get("base") or {}).get("ref"))
    pull = first
    for _ in range(MERGEABLE_REREADS):
        if allowance is not None:
            if allowance[0] <= 0:
                break
            allowance[0] -= 1
        gh.wait(MERGEABLE_WAIT_SECONDS)
        pull = gh.get_pull(number)
        if not isinstance(pull, dict) or ((pull.get("head") or {}).get("sha"),
                                          (pull.get("base") or {}).get("ref")) != head:
            raise CollectError("pull-changed")
        if pull.get("mergeable") is not None:
            break
    return pull


def _wait_for_new_head(gh, number, first, old_head, allowance=None):
    """The pull request read again while it still shows old_head (the head before this run's re-application,
    automation.reapply_submission): at most MERGEABLE_REREADS reads, MERGEABLE_WAIT_SECONDS apart, drawing on the
    run's allowance like _reread_mergeable. Returns the last read; CollectError merge-pending when it still shows
    old_head (nothing is judged on the old head), with that last read as its attribute last_read."""
    pull = first
    for _ in range(MERGEABLE_REREADS):
        if not isinstance(pull, dict) or (pull.get("head") or {}).get("sha") != old_head:
            break
        if allowance is not None:
            if allowance[0] <= 0:
                break
            allowance[0] -= 1
        gh.wait(MERGEABLE_WAIT_SECONDS)
        pull = gh.get_pull(number)
    if not isinstance(pull, dict) or (pull.get("head") or {}).get("sha") == old_head:
        e = CollectError("merge-pending")
        e.last_read = pull
        raise e
    return pull


def leaf_entries(listing, tree_sha):
    """{path: (mode, type, sha, size)} of every non-directory entry of a recursive tree listing (git/trees/<sha>
    with recursive=1); size is None for a submodule. CollectError tree-truncated when the listing is truncated or
    malformed, or when its entries do not form exactly the tree tree_sha (git_tree_sha): the judgment never uses
    part of a tree."""
    if not isinstance(listing, dict) or listing.get("truncated") is not False or not isinstance(listing.get("tree"),
                                                                                             list):
        raise CollectError("tree-truncated")
    out = {}
    for e in listing["tree"]:
        if not isinstance(e, dict):
            raise CollectError("tree-truncated")
        path, mode, typ, sha, size = e.get("path"), e.get("mode"), e.get("type"), e.get("sha"), e.get("size")
        if typ == "tree":
            continue
        if (not isinstance(path, str) or path in out or mode not in TREE_LEAF_MODES or not isinstance(sha, str)
                or not SHA_RE.fullmatch(sha) or typ != ("commit" if mode == "160000" else "blob")
                or (typ == "blob" and (not isinstance(size, int) or isinstance(size, bool)))):
            raise CollectError("tree-truncated")
        out[path] = (mode, typ, sha, size if typ == "blob" else None)
    if not isinstance(tree_sha, str) or git_tree_sha({p: (e[0], e[2]) for p, e in out.items()}) != tree_sha:
        raise CollectError("tree-truncated")
    return out


def _key(entry):
    return None if entry is None else (entry[0], entry[2])         # mode and object id


def pull_changes(base, head):
    """{path: head entry, or None for a removed path} of every path whose entry differs between the merge-base
    tree and the head tree (added, removed, other content, other mode or type): what the squash merge applies."""
    return {p: head.get(p) for p in sorted(set(base) | set(head)) if _key(base.get(p)) != _key(head.get(p))}


def overlay(main, base, changes):
    """(result, clean): the tree of the squash merge, the default branch tip `main` with `changes` applied (added
    and changed paths take the head's entry, removed paths disappear), and whether that is exact.

    clean is False when the default branch has another entry than the merge base at any changed path (it
    changed, added or removed the same path since the merge base; this is stricter than git, which merges
    edits of different lines of one file), or when a path the pull request adds or changes is a directory of
    the result or lies under a file of the result (a file/directory collision), or when a directory above a path
    the pull request adds or changes exists in the merge base and not at the tip (the default branch removed or
    moved that directory: git's directory-rename detection may put the file elsewhere or report a conflict).
    When clean, the result is the tree that git's three-way merge gives (tests/test_d13_judge_main_plus_files.py
    and tests/test_d14_reapply_form_submissions.py check this with git on generated trees, with git's default
    configuration and with merge.directoryRenames true)."""
    clean = all(_key(main.get(p)) == _key(base.get(p)) for p in changes)
    result = dict(main)
    for p, e in changes.items():
        if e is None:
            result.pop(p, None)
        else:
            result[p] = e
    dirs = {p.rsplit("/", k)[0] for p in result for k in range(1, p.count("/") + 1)}
    for p, e in changes.items():
        if e is not None and (p in dirs or any(p.rsplit("/", k)[0] in result for k in range(1, p.count("/") + 1))):
            clean = False
    base_dirs = {p.rsplit("/", k)[0] for p in base for k in range(1, p.count("/") + 1)}
    main_dirs = {p.rsplit("/", k)[0] for p in main for k in range(1, p.count("/") + 1)}
    for p, e in changes.items():
        if e is not None and any(p.rsplit("/", k)[0] in base_dirs and p.rsplit("/", k)[0] not in main_dirs
                                 for k in range(1, p.count("/") + 1)):
            clean = False
    return result, clean


def as_listing(result):
    """A tree listing (the shape of git/trees) of an overlay result, for materialize()."""
    return {"truncated": False,
            "tree": [{"path": p, "mode": e[0], "type": e[1], "sha": e[2], **({"size": e[3]} if e[1] == "blob" else {})}
                     for p, e in sorted(result.items())]}


def collect_pull(gh, policy, number, checkout, scratch, now, precheck=None, open_keys=None, stop_withdrawn=False,
                 reread_allowance=None, reapplied=None, day_cache=None):
    """Return (JudgeInput, pull JSON or None, extra dict). Never raises for API errors: they become inp.error.

    precheck: judge.precheck; when it decides, the files are not collected (extra["stopped"] = True).
    A draft whose files pass rule 1 (judge.draft_hold) also stops (extra["stopped"] = True) after the files list
    and the tree listings, before any tree is materialized; judge.precheck then gives its hold.
    mergeable false (GitHub's verdict against the current default branch) gives base-conflict at once; true goes
    on to the overlay (module docstring); a changed path that the default branch also changed since the merge
    base, or a file/directory collision, gives base-conflict after rule 1 (a rule-1 rejection comes first).
    extra["main_sha"], extra["head_sha"], extra["merge_base"]: the shas this judgment read;
    extra["merge_tree_sha"]: the git tree id of the judged result (automation._merge compares the merged
    commit with it and with extra["main_sha"]).
    open_keys: per-run cache of open_submissions ({login: keys}) or None.
    day_cache: per-run cache of day_counts (its cache argument) or None.
    reread_allowance: re-reads of a null mergeable left for the run ([n], the sweep) or None (_reread_mergeable).
    extra["withdrawn"]: the Issue of an automation pull request was closed by its author or the owner
    (withdrawn()); read from the Issue that resolve_author fetches anyway. stop_withdrawn: return right
    there for such a pull request (nothing else is collected; the sweep closes it).
    extra["issue_labels"]: the label names of that Issue as read (automation._close_over_limit removes the status
    labels from it). extra["issue_open"]: that Issue was read and is open (automation.reapply_submission).
    reapplied: (old head, new head) when THIS run re-applied this pull request (automation.reapply_submission,
    Ctx.reapplied_heads), else None. Then, after the precheck, the pull request is read again while it still shows
    the old head (_wait_for_new_head; still the old head: merge-pending, nothing judged on it). When it shows the
    new head, GitHub's mergeable (false or null; GitHub computes it again with a delay after the forced update)
    is not the verdict: the re-applied commit's parent is a judged default branch tip, so the checks below (tree
    difference, overlap, modes, files list, rules) decide, and inp.mergeable is set to True for the judgment.
    A pull request that shows another head (someone pushed) is judged as any other. extra["reapplied_read"]:
    {"head", "mergeable", "waived", "head_changed"} of the read used, the last read when the head did not change
    (head_changed false: still the old head, merge-pending) (only when reapplied is given and the precheck
    passed).
    """
    am = policy["automerge"]
    repo = am["repository"]
    inp = JudgeInput(now=now, policy=policy, number=number, base_ref="", author=None)
    extra = {"issue": None, "pull": None, "stopped": False, "merge_tree_sha": None, "head_sha": None,
             "main_sha": None, "merge_base": None, "withdrawn": False, "issue_labels": [], "issue_open": False}
    try:
        pull = gh.get_pull(number)
        extra["pull"] = pull
        inp.base_ref = (pull.get("base") or {}).get("ref") or ""
        inp.labels = sorted(lb.get("name") for lb in pull.get("labels", []) if isinstance(lb, dict)
                            and isinstance(lb.get("name"), str))
        cf = pull.get("changed_files")
        inp.changed_files = cf if isinstance(cf, int) and not isinstance(cf, bool) else 10 ** 9
        inp.mergeable = pull.get("mergeable")
        inp.draft = pull.get("draft") is True
        extra["head_sha"] = (pull.get("head") or {}).get("sha")
        seen = {}
        author, issue_no = resolve_author(gh, pull, policy, seen)
        extra["issue"] = issue_no
        inp.author = author
        extra["withdrawn"] = withdrawn(seen.get("issue"), author, repo)
        extra["issue_open"] = (isinstance(seen.get("issue"), dict) and seen["issue"].get("state") == "open"
                               and "pull_request" not in seen["issue"])
        if isinstance(seen.get("issue"), dict) and isinstance(seen["issue"].get("labels"), list):
            extra["issue_labels"] = sorted(lb.get("name") for lb in seen["issue"]["labels"]
                                           if isinstance(lb, dict) and isinstance(lb.get("name"), str))
        if stop_withdrawn and extra["withdrawn"]:
            return inp, extra
        # a person's own pull request (resolve_author found no form Issue behind it): outside the daily merge
        # limit (judge.JudgeInput.person_pull)
        inp.person_pull = author is not None and issue_no is None
        if author is not None:
            user = gh.get_user(author)
            inp.author_created_at = parse_time(user.get("created_at"))
            inp.author_type = user.get("type") if isinstance(user.get("type"), str) else None
            # the open submissions are counted only for an account that the open limit applies to (not for the
            # types of limits.unlimited_account_types, a person's account): no search for the others
            from .judge import author_limited
            if author_limited(am, inp.author_type):
                inp.open_other = open_submissions(gh, repo, author, {number, issue_no},
                                                  issue_no if issue_no else number, now, open_keys,
                                                  submission_kind(issue_no))
            counts = day_counts(gh, repo["default_branch"], now, repo["automation_login"], repo["bot_logins"], repo,
                                day_cache)
            inp.merged_today = counts["by_author"].get(author.lower(), 0)
            inp.unfavourable_today = counts["unfavourable"]
            inp.new_products_today = counts["new_products"]
        inp.halted_issue = halted_issue_open(gh)
        if precheck is not None and precheck(inp) is not None:
            extra["stopped"] = True
            return inp, extra
        waived = False
        if reapplied is not None:
            old_head, new_head = reapplied
            first = pull
            try:
                pull = _wait_for_new_head(gh, number, pull, old_head, reread_allowance)
            except CollectError as e:
                # the values of the last read (the one the hold is decided on); the head did not change
                last = getattr(e, "last_read", None)
                last = last if isinstance(last, dict) else first
                extra["reapplied_read"] = {"head": (last.get("head") or {}).get("sha"),
                                           "mergeable": last.get("mergeable"), "waived": False,
                                           "head_changed": False}
                raise
            extra["pull"] = pull
            waived = (pull.get("head") or {}).get("sha") == new_head
            extra["reapplied_read"] = {"head": (pull.get("head") or {}).get("sha"), "mergeable": pull.get("mergeable"),
                                       "waived": waived, "head_changed": True}
            if pull is not first:
                # the fields of the precheck taken again from the read that is judged
                inp.base_ref = (pull.get("base") or {}).get("ref") or ""
                inp.labels = sorted(lb.get("name") for lb in pull.get("labels", []) if isinstance(lb, dict)
                                    and isinstance(lb.get("name"), str))
                cf = pull.get("changed_files")
                inp.changed_files = cf if isinstance(cf, int) and not isinstance(cf, bool) else 10 ** 9
                inp.mergeable = pull.get("mergeable")
                inp.draft = pull.get("draft") is True
                extra["head_sha"] = (pull.get("head") or {}).get("sha")
                if precheck is not None and precheck(inp) is not None:
                    extra["stopped"] = True
                    return inp, extra
            if waived:
                inp.mergeable = True
        if inp.mergeable is None:
            pull = _reread_mergeable(gh, number, pull, reread_allowance)
            extra["pull"] = pull
            inp.mergeable = pull.get("mergeable")
        if inp.mergeable is None:
            raise CollectError("merge-pending")
        if inp.mergeable is not True:
            # GitHub's own verdict against the current default branch (it recomputes mergeable after the branch
            # moved): nothing else is read
            raise CollectError("base-conflict")
        head_sha = (pull.get("head") or {}).get("sha")
        if not isinstance(head_sha, str) or not SHA_RE.fullmatch(head_sha):
            raise ApiError(0, "head sha")
        extra["head_sha"] = head_sha
        # Everything below is read by sha: the default branch tip of this read, the head of the pull request read
        # above, their merge base. GitHub's test merge commit (merge_commit_sha) is not read: it is not rebuilt
        # when the default branch moves.
        main_sha = gh.get_ref(repo["default_branch"])
        if not isinstance(main_sha, str):
            raise ApiError(404, "default branch")
        extra["main_sha"] = main_sha
        base_sha, base_tree_sha = gh.merge_base(main_sha, head_sha)
        extra["merge_base"] = base_sha
        head_tree_sha = (gh.get_commit(head_sha).get("tree") or {}).get("sha")
        head = leaf_entries(gh.get_tree(head_tree_sha), head_tree_sha)
        base = leaf_entries(gh.get_tree(base_tree_sha), base_tree_sha)
        main_tree_sha = (gh.get_commit(main_sha).get("tree") or {}).get("sha")
        main_listing = gh.get_tree(main_tree_sha)
        main = leaf_entries(main_listing, main_tree_sha)
        files = gh.list_pull_files(number)
        changes = pull_changes(base, head)
        # the names of the files list: each filename, and the old name of a rename (a copy keeps its old path,
        # which is no change; rule 1 rejects every entry with a previous_filename)
        named = set()
        for f in files:
            f = f if isinstance(f, dict) else {}
            named.add(f.get("filename"))
            if f.get("status") == "renamed":
                named.add(f.get("previous_filename"))
        if named != set(changes):
            raise CollectError("files-mismatch")
        result, consistent = overlay(main, base, changes)
        extra["merge_tree_sha"] = git_tree_sha({p: (e[0], e[2]) for p, e in result.items()})
        dirs = {p.rsplit("/", k)[0] for p in result for k in range(1, p.count("/") + 1)}
        inp.merge_paths = sorted(set(result) | dirs)
        inp.files = []
        for f in files:
            name = f.get("filename") if isinstance(f, dict) else None
            e = head.get(name) if isinstance(name, str) else None
            mode, typ, _sha, size = e if e is not None else (None, None, None, None)
            inp.files.append(FileChange(filename=name, status=f.get("status"),
                                        previous_filename=f.get("previous_filename"),
                                        mode=mode, type=typ, size=size))
        from .judge import _row1_cheap, _row1_files, draft_hold
        if _row1_cheap(inp) or _row1_files(inp):
            return inp, extra          # judge() rejects; nothing is fetched
        if not consistent or extra["merge_tree_sha"] is None:
            raise CollectError("base-conflict")
        if draft_hold(inp) is not None:
            extra["stopped"] = True    # a draft that passed rule 1: held (judge.draft_hold); nothing is fetched
            return inp, extra
        max_bytes = policy["limits"]["json"]["max_file_bytes"]
        inp.scratch = scratch
        inp.base_dir = os.path.join(scratch, "base")
        inp.merge_dir = os.path.join(scratch, "merge")
        materialize(gh, main_listing, checkout, inp.base_dir, max_bytes)
        materialize(gh, as_listing(result), checkout, inp.merge_dir, max_bytes)
    except ApiError:
        inp.error = code("api-error")
    except CollectError as e:
        inp.error = e.reason
    return inp, extra
