"""Entry points called by the workflows (.github/workflows; docs/operations.md chapter 7).

    compat.py judge-pr      judge one pull request (labels, one comment; --merge also merges)
    compat.py sweep         re-judge the labelled queue and merge (scheduled, and after a merge decision)
    compat.py issue-to-pr   turn a newly opened form Issue into a pull request
    compat.py publish       build the default branch and publish dist with two fast-forward commits
    compat.py halt          open or update the single Issue labelled automerge-halted
    compat.py review-queue  list what changed since the owner's last review (and update its Issue)
    compat.py forms         generate (--write) or compare (--check) the Issue form files
    compat.py export-form-fields   form and field ids as JSON for the site's prefilled links
    compat.py site-keys     compare a homepage path's section keys with the sections used by items/
                            (--strict: one finding per drift problem, including the bundled snapshot)
    compat.py labels        list the labels the tools use (--execute: create the missing ones)

Every command that talks to GitHub needs --execute to send anything. Without
it the command uses recorded responses (--recorded <file>) and prints each
call it would make; without --recorded it prints that it would connect and
stops. The network module (gh_http) is imported only when --execute is given.
"""

import argparse
import copy
import datetime
import hashlib
import itertools
import json
import os
import re
import shutil
import sys
import tempfile

from . import history
from . import judge as J
from .collect import (CollectError, Keys, PolicyError, collect_pull, halted_issue_open, iso,
                      load_base_policy, materialize, parse_time, resolve_author, submission_kind)
from .errors import REASONS, Finding, code
from .gh import SHA_RE, ApiError, GitHub, git_blob_sha, git_tree_sha
from .jsonio import JsonError, dumps_compact, read_json, write_text

MARKER = "<!-- iec-compat-bot -->"
SWEEP_WORKFLOW = "sweep.yml"
SWEEP_MAX = 20                  # positions of one sweep run: a held judgment or a clean-up takes 1, a queued one 2
# Open pull requests labelled merge-queued processed per sweep run, the lowest numbers first (sweep); the others
# keep the label and come first in the next run. Each processed one takes 2 of the SWEEP_MAX positions (its
# judgment and the merge calls), so the held window of the run shrinks by 2 for each.
QUEUED_MAX = 10
# Answers of GitHub's "merge a pull request" that mean "this pull request cannot be merged now": the pull request
# is held (hold-retry) with the code, nothing was merged, and the sweep goes on with the next one. Any other failure
# of the merge request (401/403 permissions, 404, 5xx, network) stops the run with api-error as before.
MERGE_REFUSED = {405: "merge-refused-not-mergeable", 409: "merge-refused-head-moved", 422: "merge-refused-invalid"}
MERGE_REFUSED_NOTE = ("Nothing was merged and nothing you sent is lost. The next hourly run judges this submission "
                      "again.\n")
# Closed pull requests still labelled merge-queued looked at per sweep run (finish_closed_queued): one page of this
# size, so one list call plus at most this many finished pull requests per run; each finished one (also one whose
# clean-up failed) takes one of the SWEEP_MAX positions of the held window of that run.
CLOSED_QUEUED_MAX = 5
# Re-reads of a pull request whose mergeable is null (collect.MERGEABLE_REREADS per judgment) allowed in one
# sweep run in total, first come first served; when they are used up, a null gives merge-pending at once.
# A judgment started by a pull request event (judge-pr) keeps its own MERGEABLE_REREADS.
SWEEP_MERGEABLE_REREADS = 10
COMMAND_HELP = {
    "judge-pr": "judge one pull request (labels, one comment; --merge also merges)",
    "sweep": "re-judge the labelled queue and merge, then publish",
    "issue-to-pr": "turn a newly opened form Issue into a pull request",
    "publish": "build the default branch and publish dist with two fast-forward commits",
    "halt": "open or update the Issue labelled automerge-halted",
    "review-queue": "list what changed since the owner's last review",
    "forms": "generate (--write) or compare (--check) the Issue form files",
    "export-form-fields": "form and field ids as JSON for the site's prefilled links",
    "site-keys": "compare a homepage path's section keys with items/ (--strict: drift findings)",
    "labels": "list the labels the tools use (--execute: create the missing ones in the repository)",
}
COMMANDS = tuple(COMMAND_HELP)
_PID_RE = re.compile(r"[a-z][a-z0-9]{0,19}(-[a-z0-9]{1,20}){0,4}")     # applied with fullmatch
JUDGED_RE = re.compile(r"Judged \(UTC\): ([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z)\.")   # fullmatch
_EVENT_LIMITS = {"max_file_bytes": 26214400, "max_depth": 64, "max_number_chars": 32}


class DryRunStop(Exception):
    """A dry run reached a step that needs the result of a call it did not send."""


def _need(value):
    if value is None:
        raise DryRunStop()
    return value


class Ctx:
    def __init__(self, gh, checkout, policy, now, scratch, out=None):
        self.gh = gh
        self.checkout = checkout
        self.policy = policy
        self.now = now
        self.scratch = scratch
        self.out = out if out is not None else sys.stdout
        # {login: open submission keys} for this run (collect.open_submissions): several held submissions of one
        # author cost one count per sweep run; a merge removes the author's entry
        self.open_keys = {}
        # {commit sha: what it adds to the counts of the day} for this run (collect.day_counts cache): a squash
        # commit of the day confirmed once is not read again by the later judgments of the run
        self.day_cache = {}
        # [n]: re-reads of a null mergeable left for this run (set by sweep); None: each judgment has its own
        # collect.MERGEABLE_REREADS (judge-pr)
        self.reread_allowance = None
        # False in a sweep run whose clean-up recorded a failure: a submission over the per-author open limit is
        # held (hold-temporary) instead of closed (_close_over_limit)
        self.close_over_limit = True
        # [(number or None, status)] of the clean-ups that failed in this sweep run (finish_closed_queued)
        self.cleanup_failed = []
        # {pull request number: new judgments in this run because the default branch moved before the merge}
        # (judge_pr, REJUDGE_MAX)
        self.rejudged = {}
        # {pull request number: REBUILT, or the word of why it was not}: the form submissions that
        # reapply_submission looked at in this run (at most once per pull request and run)
        self.reapplied = {}
        # {pull request number: (head before, head after)} of the branches reapply_submission rebuilt in this run:
        # the judgment that follows waits for the new head and does not take GitHub's mergeable as its verdict
        # (collect.collect_pull reapplied); only for this pull request and this head, only in this run
        self.reapplied_heads = {}
        # [n]: positions of this sweep run left for held judgments and re-applications (set by sweep; each takes
        # one); None outside the sweep: nothing is re-applied
        self.positions = None

    @property
    def repo(self):
        return self.policy["automerge"]["repository"]

    def say(self, **rec):
        self.out.write(json.dumps(rec, ensure_ascii=True, sort_keys=True) + "\n")


# ---------------------------------------------------------------------------
# Text built by the tools: fixed text, reason codes, counts, safe locations, numbers (never a login)

def _pid(pid):
    return pid if isinstance(pid, str) and _PID_RE.fullmatch(pid) else "?"


_HEAD = {
    ("merge", None): "Result: merged.",
    ("merge-queued", None): "Result: accepted; waiting for the merge job.",
    ("reject", None): "Result: rejected. Push a corrected version (or open a new Issue) to be judged again.",
    # a submission made with an Issue form: nothing can be pushed to it, so the automation closes the rejected
    # Issue (and its pull request), and a corrected version is a new Issue (issue_to_pr, _close_rejected)
    ("reject", "issue"): "Result: rejected. This Issue was closed. To submit a corrected version, correct what "
                         "the reasons below name, then submit the form again as a new Issue.",
    ("hold", "halted"): "Result: on hold. Automatic merging is halted; the owner removes the label hold-halted "
                        "to re-judge this submission.",
    ("hold", "owner-review"): "Result: on hold until the owner reviews it.",
    ("hold", "host-pending"): "Result: on hold until the owner lists the source host (treated as a request to "
                              "add the host).",
    ("hold", "temporary"): "Result: on hold for now. It is judged again automatically every hour.",
    ("hold", "retry"): "Result: on hold after a temporary failure. It is judged again automatically every hour.",
    ("closed", "open-limit"): "Result: closed without merging, because this account already has an open "
                              "submission.",
}


# What the ids after a reason are, for the reasons whose ids are not current ids of a renamed one (English, then
# Japanese, as in the forms): a display finding names the offending character by its code point, or the url
# marker it found.
HINT_LEAD = {
    "display-url-like": "Found / 見つかった語",
}
HINT_LEAD.update({c: "Character / 文字" for c in ("display-control", "display-bidi", "display-zero-width",
                                                    "display-format", "display-private-use",
                                                    "display-unassigned", "display-charset")})


def _submission_line(number, login, issue=None):
    """"Submission #<n>.": n is the pull request number, or for the Issue route (issue: the number of the form
    Issue) the Issue number with the pull request named after it, so that the comment, which is written to both,
    names the submission as the open-submission count does (rule 9). The contributor's login is not written
    (CONTRIBUTING.md, "What is collected"): login is accepted for the callers and not used."""
    if issue:
        return "Submission #%d (pull request #%d)." % (int(issue), int(number))
    return "Submission #%d." % int(number)


def render_comment(decision, number, login, result_page=None, merged=False, queued=False, judged_at=None,
                   issue=None, issue_route=None):
    """judged_at: the time of this judgment; written as the line "Judged (UTC): <time>." that the sweep reads
    back (last_judged) to order the held submissions. issue: the form Issue of an automation pull request (the
    comment goes to both). issue_route: the submission came from an Issue form (default: issue is given); a
    rejection then says that it was closed and how to submit again with a form instead of "push" (the caller
    closes it: issue_to_pr, _close_rejected)."""
    if issue_route is None:
        issue_route = bool(issue)
    if merged:
        head = _HEAD[("merge", None)]
    elif queued:
        head = _HEAD[("merge-queued", None)]
    elif decision.outcome == J.REJECT and issue_route:
        head = _HEAD[("reject", "issue")]
        if issue:            # the same text goes to the pull request: name both
            head = head.replace("This Issue was closed.", "Issue #%d and pull request #%d were closed."
                                % (int(issue), int(number)))
    else:
        head = _HEAD[(decision.outcome, decision.kind)]
    lines = [MARKER, "**%s**" % head, "", _submission_line(number, login, issue)]
    if judged_at is not None:
        lines.append("Judged (UTC): %s." % iso(judged_at))
    if decision.reasons:
        lines += ["", "Reasons (codes are explained in CONTRIBUTING.md):"]
        hints = {(hc, J.safe_location(hl)): ids for hc, hl, ids in getattr(decision, "hints", [])}
        for c, loc in decision.reasons:
            c = c if c in REASONS else "?"
            loc = J.safe_location(loc)
            line = "- `%s`%s: %s" % (c, (" at `%s`" % loc) if loc else "", REASONS.get(c, ""))
            ids = [J.safe_hint(c, i) for i in hints.get((c, loc), [])]
            if ids and c in HINT_LEAD:
                line += ". %s: %s" % (HINT_LEAD[c], ", ".join("`%s`" % i for i in ids))
            elif ids:
                noun = "key" if c == "ref-renamed-section" else "id"
                line += ". Current %s%s: %s" % (noun, "" if len(ids) == 1 else "s",
                                               ", ".join("`%s`" % i for i in ids))
            lines.append(line)
    lines += ["", "Changed statements: %d. Unfavourable changes: %d." % (int(decision.statements),
                                                                       int(decision.unfavourable))]
    if decision.retry_after and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", decision.retry_after):
        lines.append("Not merged before %s (UTC)." % decision.retry_after)
    if merged and result_page:
        lines.append("The pages show the change in about 5 minutes: %s" % result_page)
    return "\n".join(lines) + "\n"


def commit_message(number, login, decision, judged=None):
    """(title, message) of the squash commit. The trailers feed collect.day_counts(). The contributor's login
    is not written (only the submission number; CONTRIBUTING.md, "What is collected"): login is accepted for
    the callers and not used; day_counts finds the contributor of a submission from its pull request.

    judged: (tree id, default branch tip) of the judged result (_merge), written last as Compat-Judged-Tree and
    Compat-Judged-Tip so that a later run can still compare the squash commit with it when the run that merged
    could not (finish_closed_queued, merged_differs); left out when either is not a commit or tree id."""
    pid = _pid(decision.product) if decision.product else None
    title = "Compat data: submission #%d%s" % (int(number), (" (%s)" % pid) if pid else "")
    body = ["Merged automatically after judgment (rule 11 of CONTRIBUTING.md).", "",
            "Compat-Submission: %d" % int(number)]
    if pid:
        body.append("Compat-Product: %s" % pid)
        if decision.unfavourable:
            body.append("Compat-Unfavourable: %s %d" % (pid, int(decision.unfavourable)))
        if decision.new_product:
            body.append("Compat-New-Product: %s" % pid)
        # Large changes and weaker-source changes merged by the switches of docs/operations.md chapter 6: named
        # so that the owner can find the commit (git log --grep) and revert it. Only fixed codes and a count.
        for c in decision.large:
            if c in J.LARGE_SWITCH:
                body.append("Compat-Large-Change: %s" % c)
        if decision.weaker:
            body.append("Compat-Weaker-Source: %d" % int(decision.weaker))
    if (judged is not None and len(judged) == 2
            and all(isinstance(v, str) and SHA_RE.fullmatch(v) for v in judged)):
        body.append("Compat-Judged-Tree: %s" % judged[0])
        body.append("Compat-Judged-Tip: %s" % judged[1])
    return title, "\n".join(body) + "\n"


def merged_differs(gh, pull):
    """True when the squash commit of a merged pull request is not the judged result that its own message names
    (Compat-Judged-Tree, Compat-Judged-Tip: written by commit_message for every automatic merge), False when it
    is, None when the message names no judged result (merged by hand, or a merge from before these trailers):
    nothing can be compared. Reads one commit; an ApiError is raised to the caller."""
    sha = pull.get("merge_commit_sha") if isinstance(pull, dict) else None
    if not isinstance(sha, str) or not SHA_RE.fullmatch(sha):
        return None
    commit = gh.get_commit(sha)
    msg = commit.get("message") if isinstance(commit, dict) else None
    if not isinstance(msg, str):
        return None
    found = {}
    for line in msg.rstrip("\n").split("\n\n")[-1].split("\n"):
        m = re.fullmatch(r"Compat-Judged-(Tree|Tip): ([0-9a-f]{40})", line)
        if m:
            found[m.group(1)] = m.group(2)
    if set(found) != {"Tree", "Tip"}:
        return None
    tree_sha = (commit.get("tree") or {}).get("sha")
    parents = [p.get("sha") for p in commit.get("parents", []) if isinstance(p, dict)]
    return tree_sha != found["Tree"] or parents != [found["Tip"]]


# ---------------------------------------------------------------------------
# GitHub helpers

def _bot_comment(ctx, number):
    """The comment of the automation on an Issue or pull request (author in bot_logins, body starting with
    MARKER), or None. Only the automation writes it (other accounts cannot edit it)."""
    bots = ctx.repo["bot_logins"]
    for c in ctx.gh.list_issue_comments(number):
        if (isinstance(c, dict) and (c.get("user") or {}).get("login") in bots
                and isinstance(c.get("body"), str) and c["body"].startswith(MARKER) and isinstance(c.get("id"), int)):
            return c
    return None


def upsert_comment(ctx, number, body):
    """Write the automation's single comment (edited in place). Once it says that the submission was applied
    again (REAPPLIED_NOTE, written by the run that rebuilt the branch), every later version keeps that sentence,
    also when a later run merges, holds or closes the submission."""
    c = _bot_comment(ctx, number)
    if c is not None:
        if REAPPLIED_NOTE.strip() in c["body"] and REAPPLIED_NOTE.strip() not in body:
            body += REAPPLIED_NOTE
        return ctx.gh.update_comment(c["id"], body)
    return ctx.gh.create_comment(number, body)


def last_judged(ctx, number):
    """The time of the last judgment of a pull request (ISO text, UTC), read from the line "Judged (UTC): ..."
    of the automation's own comment; None when there is no such comment or line (never judged since the line
    was introduced, or the comment could not be read)."""
    c = _bot_comment(ctx, number)
    if c is None:
        return None
    for line in c["body"].split("\n"):
        m = JUDGED_RE.fullmatch(line)
        if m:
            return m.group(1)
    return None


def set_status_label(ctx, number, current, new):
    labels = sorted((set(current) - J.STATUS_LABELS) | ({new} if new else set()))
    if sorted(current) != labels:
        ctx.gh.set_labels(number, labels)


def upsert_issue(ctx, label, title, body):
    for i in ctx.gh.list_open_issues(label):
        if isinstance(i, dict) and "pull_request" not in i and i.get("title") == title and isinstance(i.get("number"), int):
            return ctx.gh.update_issue(i["number"], body=body)
    return ctx.gh.create_issue(title, body, [label])


def halt(ctx, reason, detail=""):
    reason = code(reason)
    body = "\n".join([MARKER, "Automatic merging is halted. Close this Issue to resume.", "",
                      "Reason: `%s`: %s" % (reason, REASONS[reason]),
                      "Time (UTC): %s" % iso(ctx.now)] + (["Detail: `%s`" % J.safe_location(detail)] if detail else [])
                     + ["", "Submissions judged while this Issue is open get the label hold-halted. "
                            "See docs/operations.md."]) + "\n"
    ctx.say(event="halt", reason=reason)
    return upsert_issue(ctx, "automerge-halted", "Automatic merging is halted", body)


def _owner_limit_issue(ctx, pid, number, decision):
    """The owner Issue for a product whose unfavourable changes exceed the daily limit (docs/operations.md,
    label unfavourable-limit): one Issue per product (label + exact title), edited in place, never duplicated."""
    title = "Unfavourable-change limit reached: %s" % _pid(pid)
    codes = [c for c in decision.codes() if c in ("unfavourable-daily-limit", "submission-exceeds-daily-limit")]
    body = "\n".join([MARKER, "The unfavourable changes of product %s exceed the daily limit." % _pid(pid),
                      "A submission held with unfavourable-daily-limit carries hold-temporary and is re-judged "
                      "after the UTC day ends. A submission held with submission-exceeds-daily-limit has more "
                      "unfavourable changes than the daily limit by itself; it carries hold-owner-review and waits "
                      "for the owner.",
                      "Last held submission: #%d (%s)." % (int(number), ", ".join("`%s`" % c for c in codes)),
                      "Time (UTC): %s" % iso(ctx.now)]) + "\n"
    return upsert_issue(ctx, "unfavourable-limit", title, body)


def _rule_files_match_main(ctx, main_sha):
    """True when policy/ and schema/ of the default branch equal those of the checkout."""
    listing = ctx.gh.get_tree((ctx.gh.get_commit(main_sha).get("tree") or {}).get("sha"))
    seen = set()
    for e in listing.get("tree", []):
        path = e.get("path") if isinstance(e, dict) else None
        if not isinstance(path, str) or path.split("/", 1)[0] not in ("policy", "schema") or e.get("type") != "blob":
            continue
        seen.add(path)
        local = os.path.join(ctx.checkout, *path.split("/"))
        if not os.path.isfile(local):
            return False
        with open(local, "rb") as f:
            if git_blob_sha(f.read()) != e.get("sha"):
                return False
    for d in ("policy", "schema"):
        for name in os.listdir(os.path.join(ctx.checkout, d)):
            if d + "/" + name not in seen:
                return False
    return True


# ---------------------------------------------------------------------------
# judge-pr and sweep

MAIN_MOVED = "main-moved"
# New judgments of one pull request in one run when the default branch tip moved between its judgment and its merge
# (_merge): after REJUDGE_MAX of them, a further move holds it with base-moved.
REJUDGE_MAX = 2


def judge_pr(ctx, number, merge=False, close_withdrawn=False, reapply=False):
    """Judge one pull request; with merge=True a merge decision is carried out. Returns the Decision.

    The merge is made only onto the default branch tip that the judgment read (extra["main_sha"]): when _merge
    reads another tip right before the merge request, the pull request is judged again against the new tip (event
    main-moved), at most REJUDGE_MAX times per pull request in one run (ctx.rejudged); after that, base-moved
    (hold-retry). Nothing is written for a judgment that is repeated.

    reapply (the sweep only): a form submission held with base-conflict is applied again on the current default
    branch (reapply_submission, at most once per pull request and run); when its branch was rebuilt, the pull
    request is judged again in the same run by the normal judgment, which alone decides. A merge judgment is
    carried out as for any other judgment: merged in this run with merge=True (the sweep's queued phase), or, with
    merge=False (the held window), labelled merge-queued and merged by the sweep that this run starts."""
    while True:
        result = _judge_once(ctx, number, merge, close_withdrawn, reapply)
        if result is REBUILT:
            continue             # the head changed: the new head is judged with every rule
        if result is not MAIN_MOVED:
            return result
        ctx.rejudged[number] = ctx.rejudged.get(number, 0) + 1
        ctx.say(event="main-moved", number=number, rejudged=ctx.rejudged[number])


def _judge_once(ctx, number, merge, close_withdrawn, reapply=False):
    """One judgment of judge_pr (its docstring); MAIN_MOVED when _merge found that the tip moved; REBUILT when
    reapply_submission rebuilt the branch (nothing was written for this judgment).

    close_withdrawn (the sweep): an open automation pull request whose Issue its author or the owner closed
    (collect.withdrawn) is closed with a comment instead of being judged; returns WITHDRAWN.

    A judgment held with author-open-limit (rule 9) is turned into a close (_close_over_limit) when
    _confirmed_older reads that the account's older submissions are still open (in judge-pr and in the sweep;
    not while ctx.close_over_limit is false); the Decision is returned unchanged. Without that confirmation it is
    held as before (hold-temporary), and when a read of the confirmation fails it is held with api-error.

    A rejection of an automation pull request (Issue route: extra["issue"]) is turned into a close of the Issue and
    the pull request (_close_rejected); a pull request opened by a person and rejected stays open as before (its
    contributor pushes a corrected version)."""
    scratch = os.path.join(ctx.scratch, "pr-%d" % number)
    os.makedirs(scratch, exist_ok=True)
    inp, extra = collect_pull(ctx.gh, ctx.policy, number, ctx.checkout, scratch, ctx.now, precheck=J.precheck,
                              open_keys=ctx.open_keys, stop_withdrawn=close_withdrawn,
                              reread_allowance=ctx.reread_allowance,
                              reapplied=ctx.reapplied_heads.get(number), day_cache=ctx.day_cache)
    if extra.get("reapplied_read") is not None:
        # the judgment after this run's re-application: the head it judged and the mergeable GitHub answered, both
        # from the last read (the one the decision used); head_changed false: GitHub still showed the old head
        r = extra["reapplied_read"]
        ctx.say(event="judged-after-reapply", number=number,
                head=r["head"] if isinstance(r["head"], str) and SHA_RE.fullmatch(r["head"]) else None,
                mergeable=r["mergeable"] if r["mergeable"] in (True, False, None) else "?",
                mergeable_waived=bool(r["waived"]), head_changed=bool(r.get("head_changed")))
    pull = extra.get("pull")
    if isinstance(pull, dict) and pull.get("state") != "open":
        ctx.say(event="skip", number=number, why="not open")
        return None
    if close_withdrawn and extra.get("withdrawn"):
        shutil.rmtree(scratch, ignore_errors=True)
        return _close_withdrawn(ctx, number, inp.author, extra["issue"], inp.labels, extra.get("issue_labels"))
    decision = J.precheck(inp) if extra["stopped"] else J.judge(inp)
    shutil.rmtree(scratch, ignore_errors=True)
    ctx.say(event="decision", number=number, outcome=decision.outcome, kind=decision.kind, row=decision.row,
            reasons=[c for c, _ in decision.reasons])
    if pull is None:
        return decision          # the pull request could not be read: nothing to label
    issue = extra.get("issue")
    if (reapply and decision.outcome == J.HOLD and decision.kind == J.RETRY
            and decision.codes() == [code("base-conflict")]):
        result = reapply_submission(ctx, number, inp, extra)
        if result is REBUILT:
            return REBUILT
        if result is not None:   # a reason code for the hold (the same statement, a failed check)
            decision = J._d(J.HOLD, J.RETRY, decision.row, decision.reasons + [(code(result), "")])
    if decision.owner_issue and decision.product:
        _owner_limit_issue(ctx, decision.product, number, decision)
    if (ctx.close_over_limit and decision.outcome == J.HOLD and decision.kind == J.TEMP
            and code("author-open-limit") in decision.codes() and inp.author is not None):
        try:
            blocking = _confirmed_older(ctx, inp.author, issue if issue else number, {number, issue},
                                        submission_kind(issue))
        except ApiError as e:
            # a read of the confirmation failed: nothing is closed; held and retried like any failed read
            ctx.say(event="open-limit-not-confirmed", number=number,
                    status=int(e.status) if isinstance(e.status, int) else 0)
            blocking = None
            decision = J._d(J.HOLD, J.RETRY, 10, [(code("api-error"), "")])
        if blocking:
            return _close_over_limit(ctx, number, inp, extra, blocking, decision)
    if decision.outcome == J.REJECT and issue:
        # an Issue-route submission rejected by the rules: its contributor cannot push to the automation's branch
        return _close_rejected(ctx, number, inp, extra, decision)
    if decision.outcome == J.MERGE and merge:
        return _merge(ctx, number, inp, extra, decision)
    queued = decision.outcome == J.MERGE
    set_status_label(ctx, number, inp.labels, decision.label)
    body = _with_note(ctx, number, render_comment(decision, number, inp.author, queued=queued, judged_at=ctx.now,
                                                  issue=issue))
    upsert_comment(ctx, number, body)
    if issue:
        upsert_comment(ctx, issue, body)
    if queued:
        ctx.gh.dispatch_workflow(SWEEP_WORKFLOW, ctx.repo["default_branch"])
    return decision


WITHDRAWN = "withdrawn"


def _close_withdrawn(ctx, number, login, issue, pull_labels=(), issue_labels=()):
    """Close the automation's pull request of a withdrawn submission: one comment that says why (the automation's
    single comment, on the pull request and on the Issue, which held the last judgment's text until now), then
    the close, then the status labels (J.STATUS_LABELS: hold-*, merge-queued, rejected) are removed from the pull
    request and from the Issue (pull_labels, issue_labels: their labels as the judgment read them; a label write
    is sent only when one of them is there). The close comes before the label writes: when a label write fails,
    the pull request is closed (it is withdrawn) and only a status label is left behind; the other order could
    leave an open pull request without a status label, which no run would look at again. No judgment, no merge;
    the head branch is kept (the owner can reopen the pull request, and the branch keeps intake from building a
    second pull request for the same Issue)."""
    body = "\n".join([MARKER, "**Result: closed without merging. The contributor withdrew this submission by "
                              "closing Issue #%d.**" % int(issue), "",
                      _submission_line(number, login, issue),
                      "Nothing was merged. The branch is kept; the owner can reopen this pull request."]) + "\n"
    upsert_comment(ctx, number, body)
    upsert_comment(ctx, issue, body)
    ctx.gh.close_pull(number)
    for n, labels in ((number, pull_labels), (issue, issue_labels)):
        labels = list(labels or [])
        if any(lb in J.STATUS_LABELS for lb in labels):
            ctx.gh.set_labels(n, sorted(lb for lb in labels if lb not in J.STATUS_LABELS))
    ctx.say(event="withdrawn", number=number, issue=int(issue))
    return WITHDRAWN


# Status labels removed from a pull request (and its Issue) closed by _close_over_limit
CLOSE_CLEARS = ("hold-temporary", "hold-retry", "merge-queued")


def _pending(ctx, key):
    """True when the submission with this key is still pending, read directly (not through the search, which can
    lag): a pull request key when the pull request is open and not merged; an Issue key (Issue route) when the
    Issue is open and the pull request of its branch <issue_branch_prefix><key>, if there is one, is not merged
    (a merged pull request whose Issue is still open is not pending). A failed read raises ApiError."""
    issue = ctx.gh.get_issue(key)
    if not isinstance(issue, dict) or issue.get("state") != "open":
        return False
    if "pull_request" in issue:
        pull = ctx.gh.get_pull(key)
        return isinstance(pull, dict) and pull.get("state") == "open" and pull.get("merged") is not True
    branch = "%s%d" % (ctx.repo["issue_branch_prefix"], key)
    for p in ctx.gh.list_pulls_from(branch):
        if not isinstance(p, dict) or p.get("merged") is True or p.get("merged_at"):
            return False
    return True


def _confirmed_older(ctx, login, own_key, exclude, kind=None):
    """The keys of the account's older submissions confirmed pending (_pending), oldest first, when
    max_open_per_author of them are confirmed; None otherwise. Candidates: the older keys of the open-submission
    count of this judgment (ctx.open_keys, filled by collect.open_submissions) of the same kind (collect.PULL or
    collect.FORM; the open limit counts the two kinds separately), at most max_open_per_author + 2 of them, read
    one by one (one or two calls each)."""
    limit = ctx.policy["automerge"]["limits"]["max_open_per_author"]
    keys = ctx.open_keys.get(login.lower())
    if not keys:
        return None
    same = keys.of_kind(kind) if isinstance(keys, Keys) else set(keys)
    older = sorted(k for k in same if k not in exclude and k < own_key)
    confirmed = []
    for k in older[:limit + 2]:
        if _pending(ctx, k):
            confirmed.append(k)
            if len(confirmed) >= limit:
                return confirmed
    return None


def _closed_over_limit_comment(number, login, blocking, decision, issue=None):
    refs = ", ".join("#%d" % int(k) for k in blocking)
    one = len(blocking) == 1
    lines = [MARKER, "**%s**" % _HEAD[("closed", "open-limit")], "", _submission_line(number, login, issue),
             "Open submission%s of this account: %s." % ("" if one else "s", refs), "",
             "Reasons (codes are explained in CONTRIBUTING.md):"]
    for c in decision.codes():
        c = c if c in REASONS else "?"
        lines.append("- `%s`: %s" % (c, REASONS.get(c, "")))
    lines += ["", "Nothing was merged. You can submit again (a new pull request or a new Issue) when %s is "
                  "finished (merged or closed), or after you close %s." % (refs if one else "one of " + refs,
                                                                         refs if one else "one of them")]
    return "\n".join(lines) + "\n"


def _close_over_limit(ctx, number, inp, extra, blocking, decision):
    """Close a submission held with author-open-limit (alone or with other rule-9 reasons) whose older
    submission(s) were confirmed pending (_confirmed_older):
    the comment (on the pull request, and on the Issue for the Issue route), then for the Issue route the close of
    the Issue, then the close of the pull request, then the status labels CLOSE_CLEARS are removed from both. The
    Issue is closed before the pull request: when a later step fails, the pull request is still open and labelled,
    so the next sweep judges it again and finishes the close (an open Issue left behind by a failed Issue close
    after the pull request close would be looked at by nothing and would keep counting as an open submission of
    the account). The branch of the Issue route
    is kept (intake builds no second pull request for the Issue). The Issue closed here is not a withdrawal
    (collect.withdrawn: closed by the automation). Returns the Decision."""
    issue = extra.get("issue")
    body = _closed_over_limit_comment(number, inp.author, blocking, decision, issue)
    upsert_comment(ctx, number, body)
    if issue:
        upsert_comment(ctx, issue, body)
    if issue:
        ctx.gh.update_issue(issue, state="closed")
    ctx.gh.close_pull(number)
    for n, labels in ((number, inp.labels), (issue, extra.get("issue_labels") or [])):
        if n and any(lb in CLOSE_CLEARS for lb in labels):
            ctx.gh.set_labels(n, sorted(lb for lb in labels if lb not in CLOSE_CLEARS))
    keys = ctx.open_keys.get((inp.author or "").lower())
    if keys is not None:
        keys.discard(issue if issue else number)        # no longer an open submission of the account
    ctx.say(event="closed-open-limit", number=number, issue=int(issue) if issue else None,
            blocking=[int(k) for k in blocking])
    return decision


def _close_rejected(ctx, number, inp, extra, decision):
    """Close an automation pull request of the Issue route that the rules rejected, and its Issue: the
    contributor cannot push to the automation's branch, so a corrected version is a new form Issue.
    In the order of _close_over_limit: the comment (the same text on the pull request and on the Issue: both
    closed, submit the form again as a new Issue), the close of the Issue (when it is open), the close of the pull
    request, then the labels: on both the status labels are replaced by rejected (a hold or merge-queued label is
    removed). Until the pull request is closed it keeps the label of the judgment before (hold-retry, the
    intake's, or another one the sweep judges again), so when a step fails the next sweep judges it again and
    finishes the close; the comments are edited in place. The branch is kept (intake builds no second pull
    request for the Issue). The Issue closed here is not a withdrawal (collect.withdrawn: closed by the
    automation). Returns the Decision."""
    issue = extra.get("issue")
    body = _with_note(ctx, number, render_comment(decision, number, inp.author, judged_at=ctx.now, issue=issue))
    upsert_comment(ctx, number, body)
    upsert_comment(ctx, issue, body)
    if extra.get("issue_open"):
        ctx.gh.update_issue(issue, state="closed")
    ctx.gh.close_pull(number)
    set_status_label(ctx, number, inp.labels, decision.label)
    set_status_label(ctx, issue, extra.get("issue_labels") or [], decision.label)
    keys = ctx.open_keys.get((inp.author or "").lower())
    if keys is not None:
        keys.discard(issue)          # no longer an open submission of the account
    ctx.say(event="closed-rejected", number=number, issue=int(issue), reasons=decision.codes())
    return decision


def _merge(ctx, number, inp, extra, decision):
    gh = ctx.gh
    issue = extra.get("issue")

    def held(kind, row, reason):
        # a hold after a full judgment keeps the judgment's counts, so the comment shows the real number of
        # changed statements (not 0)
        return J._d(J.HOLD, kind, row, [(code(reason), "")], product=decision.product,
                    statements=decision.statements, unfavourable=decision.unfavourable)

    main_sha = gh.get_ref(ctx.repo["default_branch"])
    if main_sha != extra.get("main_sha"):
        # the tip moved after the judgment read it: GitHub would merge onto the new tip, which was not judged
        if ctx.rejudged.get(number, 0) < REJUDGE_MAX:
            return MAIN_MOVED
        hold = held(J.RETRY, 10, "base-moved")
        set_status_label(ctx, number, inp.labels, hold.label)
        upsert_comment(ctx, number, _with_note(ctx, number, render_comment(hold, number, inp.author, judged_at=ctx.now,
                                                                           issue=issue)))
        ctx.say(event="not-merged", number=number, reasons=hold.codes())
        return hold
    # Read the policy again just before merging (policy-changed) and the halted state.
    hold = None
    if not _rule_files_match_main(ctx, main_sha):
        hold = held(J.RETRY, 10, "policy-changed")
    elif halted_issue_open(gh):
        hold = held(J.HALTED, 3, "halted-issue")
    else:
        labels = [lb.get("name") for lb in gh.get_pull(number).get("labels", []) if isinstance(lb, dict)]
        if "hold-halted" in labels:
            hold = held(J.HALTED, 3, "halted-label")
    if hold is not None:
        set_status_label(ctx, number, inp.labels, hold.label)
        upsert_comment(ctx, number, _with_note(ctx, number, render_comment(hold, number, inp.author, judged_at=ctx.now,
                                                                           issue=issue)))
        ctx.say(event="not-merged", number=number, reasons=hold.codes())
        return hold
    title, message = commit_message(number, inp.author, decision, (extra["merge_tree_sha"], extra.get("main_sha")))
    try:
        res = gh.merge_pull(number, extra["head_sha"], title, message)
    except ApiError as e:
        if e.status not in MERGE_REFUSED:
            raise                # not an answer about this pull request: the run stops (api-error)
        hold = held(J.RETRY, 10, MERGE_REFUSED[e.status])
        set_status_label(ctx, number, inp.labels, hold.label)
        upsert_comment(ctx, number, _with_note(ctx, number, render_comment(hold, number, inp.author, judged_at=ctx.now,
                                                                           issue=issue) + MERGE_REFUSED_NOTE))
        ctx.say(event="merge-refused", number=number, status=int(e.status), reasons=hold.codes())
        return hold
    ctx.open_keys.pop((inp.author or "").lower(), None)      # the author's open submissions changed
    ctx.say(event="merge", number=number)
    if res is None:
        return decision          # dry run
    merged_sha = res.get("sha") if isinstance(res, dict) else None
    tree_sha, parents = None, None
    if isinstance(merged_sha, str) and SHA_RE.fullmatch(merged_sha):
        merged = gh.get_commit(merged_sha)
        tree_sha = (merged.get("tree") or {}).get("sha")
        parents = [p.get("sha") for p in merged.get("parents", []) if isinstance(p, dict)]
    # the squash commit must be exactly the judged result: its tree the tree id computed from the judged tip plus
    # the pull request's changes (collect.overlay), its only parent the judged tip
    if extra["merge_tree_sha"] is None or tree_sha != extra["merge_tree_sha"] or parents != [extra.get("main_sha")]:
        halt(ctx, "merged-tree-mismatch", "pull/%d" % number)
    body = _with_note(ctx, number, render_comment(decision, number, inp.author, ctx.repo["result_page"], merged=True,
                                                  issue=issue))
    set_status_label(ctx, number, inp.labels, None)
    upsert_comment(ctx, number, body)
    if issue:
        upsert_comment(ctx, issue, body)
        gh.update_issue(issue, state="closed")
    return decision


def held_window(judged, size=SWEEP_MAX):
    """The held submissions re-judged in this run: the `size` ones judged longest ago.

    judged: {pull request number: time of its last judgment (ISO text, UTC) or None}. A submission without a
    known time comes first (never judged, or its comment could not be read), ties go to the lower number.
    Every judgment writes a new time into the automation's own comment, which no other account can edit, so
    a re-judged submission moves to the end; n held submissions are all reached within ceil(n / size) runs,
    and nobody can keep another person's submission out of the window."""
    return sorted(judged, key=lambda n: (judged[n] or "", n))[:size]


def _merged_later_comment(number, login, result_page, issue=None):
    lines = [MARKER, "**%s**" % _HEAD[("merge", None)], "", _submission_line(number, login, issue),
             "A later run found the pull request merged (the answer to the merge request did not arrive, or it "
             "was merged by hand)."]
    if result_page:
        lines.append("The pages show the change in about 5 minutes: %s" % result_page)
    return "\n".join(lines) + "\n"


class _StopSweep(Exception):
    """A failed comparison of a merged pull request with its judged result, or a failed halt after it, in
    finish_closed_queued: the run stops (error: the ApiError)."""

    def __init__(self, error):
        super().__init__(error)
        self.error = error


def finish_closed_queued(ctx):
    """Phase 0 of the sweep: closed pull requests that still carry merge-queued (at most CLOSED_QUEUED_MAX per
    run, one list call), the oldest first (created ascending): an account that keeps closing new queued pull
    requests of its own cannot keep an older one from being finished. Every entry processed here (also a closed
    Issue that carries the label) takes one place of the held window of this run.

    A merged one is a merge whose answer was lost (the merge request failed on the way back, the run stopped
    with api-error before the labels and comments were written), a merge whose halt Issue could not be opened
    (the run found merged-tree-mismatch and the Issue request failed), or one merged by hand while it carried the
    label. First the squash commit is compared with the judged result that its message names (merged_differs:
    Compat-Judged-Tree and Compat-Judged-Tip, written for every automatic merge); when it differs, the halt Issue
    (merged-tree-mismatch) is opened, as _merge does right after a merge. When the commit cannot be read or the
    halt Issue cannot be opened, the run stops with api-error (nothing is merged in it; the entry keeps its label
    and is compared again by the next run). ctx.closed_queued_complete is set true only when every merged entry
    of the list was compared: the list call succeeded, it has no entry beyond this run's share (one more entry is
    asked for in the same call), no 403 or 429 stopped the loop, and every entry was settled (_finish_one); when
    it is false the sweep merges nothing in this run (sweep). So a mismatch stays a halt until the halt Issue
    exists. A merge by
    hand has no such trailers and is not compared. Then the merged comment is written to the pull request and its
    Issue, the Issue is closed, as after a normal merge, and the label is removed last (_finish_one). Nothing is
    merged again: a closed pull request is never judged (only open ones are listed) and GitHub does not merge a
    merged one. A closed pull request that was not merged (closed by its author, the owner, or a withdrawal) only
    loses the label. Only the automation and collaborators can set labels, so nobody else can add entries to this
    list.

    Any other failure (ApiError) does not stop the run: each entry is handled on its own. A failing entry is logged
    (event cleanup-failed with its number, the status and the request), keeps its label, still takes its place of
    the held window, and the next entry is handled; after a 403 or 429 (refused, for example rate limited) no
    further clean-up request is sent in this run. A failing list call is logged the same way (number null). Every
    failure is added to ctx.cleanup_failed (sweep_command makes the run exit non-zero after the publish). Other
    exceptions are not caught."""
    out = {}
    ctx.closed_queued_complete = False
    try:
        # one entry more than handled, in the same call: it tells whether the list goes on beyond this run's share
        entries = ctx.gh.list_closed_issues("merge-queued", CLOSED_QUEUED_MAX + 1)
    except ApiError as e:
        _cleanup_failed(ctx, None, e)
        return out
    listed = [i.get("number") if isinstance(i, dict) else None for i in entries]
    more = len(entries) > CLOSED_QUEUED_MAX
    entries = entries[:CLOSED_QUEUED_MAX]
    settled = set()
    stopped = False
    for i in entries:
        n = i.get("number") if isinstance(i, dict) else None
        if not isinstance(n, int) or isinstance(n, bool):
            continue
        try:
            result = _finish_one(ctx, n, i, settled)
        except _StopSweep as stop:
            _cleanup_failed(ctx, n, stop.error)
            raise stop.error from None
        except ApiError as e:
            _cleanup_failed(ctx, n, e)
            out[n] = "failed"
            if e.status in (403, 429):
                stopped = True
                break                # refused (rate limit or permissions): no further clean-up request this run
            continue
        if result is not None:
            out[n] = result
    numbers = [n for n in listed[:CLOSED_QUEUED_MAX] if isinstance(n, int) and not isinstance(n, bool)]
    ctx.closed_queued_complete = not more and not stopped and all(n in settled for n in numbers)
    if not ctx.closed_queued_complete:
        ctx.say(event="closed-queued-incomplete", more=more, stopped=stopped,
                unsettled=[n for n in numbers if n not in settled])
    return out


def _cleanup_failed(ctx, number, error):
    status = int(error.status) if isinstance(error.status, int) else 0
    ctx.cleanup_failed.append((number, status))
    ctx.say(event="cleanup-failed", number=number, status=status,
            message=error.what if isinstance(error.what, str) else "", method=error.method, path=error.path)


def _finish_one(ctx, n, i, settled=None):
    """One entry of finish_closed_queued: "issue", "closed", "merged", or None (not a closed pull request).
    The label merge-queued is removed last, after every other step of the entry succeeded: an entry whose step
    fails keeps the label, stays in the list and is tried again by the next run (the comments are the
    automation's single comments, edited in place, so a retry writes no second one).
    settled: a set that gets n once nothing about the entry can hold a merge any more: it is no pull request,
    is not merged, or is merged and was compared with its judged result (and the halt opened when it differs)."""
    settled = set() if settled is None else settled
    if "pull_request" not in i:
        settled.add(n)
        # a closed Issue (not a pull request) carrying the label, set by hand: the label is removed so that
        # it does not take a place of this list in every run
        set_status_label(ctx, n, [lb.get("name") for lb in i.get("labels", []) if isinstance(lb, dict)
                                  and isinstance(lb.get("name"), str)], None)
        ctx.say(event="closed-queued", number=n, merged=False)
        return "issue"
    pull = ctx.gh.get_pull(n)
    if not isinstance(pull, dict):
        return None                  # not settled: whether it was merged is not known
    if pull.get("state") == "open":
        settled.add(n)               # open again: not merged (phase 1 judges it before any merge)
        return None
    labels = [lb.get("name") for lb in pull.get("labels", []) if isinstance(lb, dict)
              and isinstance(lb.get("name"), str)]
    if pull.get("merged") is not True:
        settled.add(n)
        set_status_label(ctx, n, labels, None)
        ctx.say(event="closed-queued", number=n, merged=False)
        return "closed"
    try:
        if merged_differs(ctx.gh, pull):
            halt(ctx, "merged-tree-mismatch", "pull/%d" % n)
    except ApiError as e:
        raise _StopSweep(e) from None
    settled.add(n)                   # compared (and halted when it differs): the rest is the clean-up
    seen = {}
    login, issue = resolve_author(ctx.gh, pull, ctx.policy, seen)
    body = _merged_later_comment(n, login, ctx.repo["result_page"], issue)
    upsert_comment(ctx, n, body)
    if issue:
        upsert_comment(ctx, issue, body)
        if (seen.get("issue") or {}).get("state") == "open":
            ctx.gh.update_issue(issue, state="closed")
    set_status_label(ctx, n, labels, None)
    ctx.say(event="closed-queued", number=n, merged=True)
    return "merged"


# Open form Issues labelled rejected looked at per sweep run (finish_rejected_issues), the lowest numbers first;
# each one looked at takes one of the SWEEP_MAX positions of the run, like a clean-up.
REJECTED_ISSUES_MAX = 5


def _rejected_form_issue(i):
    """True for an Issue (as listed or read) that may be a form Issue whose rejection by intake was not closed:
    an open Issue (not a pull request) labelled rejected and submission, with no other status label (a hold or
    merge-queued: a submission somebody keeps on hold), no page proposal (label or body, forms.is_page_proposal),
    and never closed (GitHub's state_reason is not "reopened" and it names no closer: an Issue that its
    contributor opened again stays open)."""
    from . import forms
    if not isinstance(i, dict) or "pull_request" in i or i.get("state") != "open":
        return False
    labels = [lb.get("name") for lb in i.get("labels", []) if isinstance(lb, dict)] \
        if isinstance(i.get("labels"), list) else []
    if "rejected" not in labels or "submission" not in labels:
        return False
    if any(lb in J.STATUS_LABELS and lb != "rejected" for lb in labels):
        return False
    if forms.is_page_proposal(labels, i.get("body")):
        return False
    return i.get("state_reason") != "reopened" and i.get("closed_by") is None


def _intake_rejection_digest(body):
    """The body digest of intake's rejection comment (the head of a rejected form Issue, then BODY_LINE_RE as
    the last line), or None for any other text."""
    if not isinstance(body, str):
        return None
    lines = body.rstrip("\n").split("\n")
    if len(lines) < 3 or lines[0] != MARKER or lines[1] != "**%s**" % _HEAD[("reject", "issue")]:
        return None
    m = BODY_LINE_RE.fullmatch(lines[-1])
    return m.group(1) if m else None


def finish_rejected_issues(ctx):
    """Phase 0 of the sweep, after finish_closed_queued: a form Issue that intake rejected and could not close
    (issue_to_pr: the comment and the labels were written, the close failed; there is no second intake run, its
    event is "opened" only) is closed. One list of the open Issues labelled rejected; of those that
    _rejected_form_issue accepts, at most REJECTED_ISSUES_MAX per run, the lowest numbers first, are looked at
    (each takes one position of the run). One is closed only when
    - the automation's comment on it (_bot_comment: an account of bot_logins, starting with MARKER) is intake's
      rejection comment (_intake_rejection_digest): a hold, a "Received" comment, a judgment, an older rejection
      text or a comment of another account is not;
    - the Issue read again is still accepted by _rejected_form_issue, and its body has the digest written in that
      comment (not edited since the rejection).
    Nothing else is written: the comment already says that the Issue was closed, and the labels stay. A failure
    (ApiError) is handled as a failed clean-up (_cleanup_failed: logged, the run goes on and exits non-zero, and
    in this run a submission over the per-author open limit is held instead of closed, because the Issue that was
    not closed still counts as an open submission); after a 403 or 429 no further request of this phase is sent.
    Returns {Issue number: "closed", "skipped" or "failed"}."""
    out = {}
    try:
        listed = ctx.gh.list_open_issues("rejected")
    except ApiError as e:
        _cleanup_failed(ctx, None, e)
        return out
    found = sorted((i for i in listed if _rejected_form_issue(i) and isinstance(i.get("number"), int)
                    and not isinstance(i.get("number"), bool)), key=lambda i: i["number"])
    for i in found[:REJECTED_ISSUES_MAX]:
        n = i["number"]
        try:
            out[n] = _finish_rejected(ctx, n)
        except ApiError as e:
            _cleanup_failed(ctx, n, e)
            out[n] = "failed"
            if e.status in (403, 429):
                break
    return out


def _finish_rejected(ctx, n):
    c = _bot_comment(ctx, n)
    digest = _intake_rejection_digest(c["body"]) if c is not None else None
    if digest is None:
        ctx.say(event="rejected-issue-left-open", issue=n, why="no-rejection-comment")
        return "skipped"
    issue = ctx.gh.get_issue(n)
    if not _rejected_form_issue(issue):
        ctx.say(event="rejected-issue-left-open", issue=n, why="changed")
        return "skipped"
    if body_digest(issue.get("body")) != digest:
        ctx.say(event="rejected-issue-left-open", issue=n, why="edited")
        return "skipped"
    ctx.gh.update_issue(n, state="closed")
    login = (issue.get("user") or {}).get("login")
    keys = ctx.open_keys.get(login.lower()) if isinstance(login, str) else None
    if keys is not None:
        keys.discard(n)
    ctx.say(event="rejected-issue-closed", issue=n)
    return "closed"


# Form Issues that intake never processed (intake_pickup): at most PICKUP_MAX per sweep run, the lowest numbers
# (the oldest) first; each one taken in (or failed) takes one of the SWEEP_MAX positions of the run, like a clean-up.
PICKUP_MAX = 5
# An Issue opened less than this long before the sweep is left to the intake of its "opened" event, which may still be
# running: an intake job usually ends within a minute, and intake.yml stops a job after 15 minutes; 30 minutes covers
# both with room for a late start.
PICKUP_WAIT_MINUTES = 30


def _pickup_listed(i, now):
    """For an Issue as listed: "candidate" when it may be a form Issue that intake never processed: open, not a
    pull request, labelled submission (the label the data forms set), no status label (J.STATUS_LABELS: intake's
    hold, rejection and failure write one) and no page-proposal label (intake labels page proposals so), opened at
    least PICKUP_WAIT_MINUTES before now; "young" when only the waiting time is missing (also an unreadable time);
    None otherwise."""
    from . import forms
    if not isinstance(i, dict) or "pull_request" in i or i.get("state") != "open":
        return None
    labels = [lb.get("name") for lb in i.get("labels", []) if isinstance(lb, dict)] \
        if isinstance(i.get("labels"), list) else []
    if "submission" not in labels or forms.PAGE_LABEL in labels or any(lb in J.STATUS_LABELS for lb in labels):
        return None
    try:
        opened = parse_time(i.get("created_at"))
    except ApiError:
        return "young"
    return "candidate" if now - opened >= datetime.timedelta(minutes=PICKUP_WAIT_MINUTES) else "young"


def _unprocessed(ctx, i):
    """True when a candidate of _pickup_listed shows no sign of intake: no comment of the automation (_bot_comment;
    read only when GitHub counts a comment) and no pull request of its branch, unless that pull request is one
    that intake created and could not label (_unlabelled_bot_pull; issue_to_pr finishes it)."""
    n = i["number"]
    count = i.get("comments")
    if not (isinstance(count, int) and not isinstance(count, bool) and count == 0) and _bot_comment(ctx, n) is not None:
        return False
    pulls = ctx.gh.list_pulls_from("%s%d" % (ctx.repo["issue_branch_prefix"], n))
    return not pulls or any(_unlabelled_bot_pull(ctx, p) for p in pulls)


def intake_pickup(ctx):
    """Phase 0 of the sweep, after finish_rejected_issues: a form Issue whose intake never started (Actions were
    off, the event was lost) or stopped before it wrote anything gets the intake that its "opened" event would have
    run (issue_to_pr with the Issue as listed). One list of the open Issues labelled submission; those that
    _pickup_listed and _unprocessed accept, the lowest numbers first, at most PICKUP_MAX per run; the others are
    taken by the next runs. Running intake twice for one Issue makes no second pull request (issue_to_pr reads the
    branch and its pull requests first). A failure (ApiError, or CollectError such as intake-branch-changed) is
    handled as a failed clean-up (_cleanup_failed: logged, the run goes on and exits non-zero); after a 403 or 429
    no further request of this phase is sent. One summary line (event intake-pickup-summary: the numbers taken in
    and failed, how many were left for the next runs, how many wait for PICKUP_WAIT_MINUTES) when there is
    anything to report. Returns {Issue number: "taken" or "failed"}."""
    out = {}
    try:
        listed = ctx.gh.list_open_issues("submission")
    except ApiError as e:
        _cleanup_failed(ctx, None, e)
        return out
    kinds = [(i, _pickup_listed(i, ctx.now)) for i in listed
             if isinstance(i, dict) and isinstance(i.get("number"), int) and not isinstance(i.get("number"), bool)]
    waiting = sum(1 for _i, kind in kinds if kind == "young")
    left = 0
    for i in sorted((i for i, kind in kinds if kind == "candidate"), key=lambda i: i["number"]):
        n = i["number"]
        try:
            if not _unprocessed(ctx, i):
                continue
            if len(out) >= PICKUP_MAX:
                left += 1
                continue
            out[n] = "taken"
            ctx.say(event="intake-pickup", issue=n)
            issue_to_pr(ctx, {"action": "opened", "issue": i})
        except DryRunStop:
            ctx.say(event="dry-run-stop", issue=n, note="the next step needs the result of a call that a dry run "
                                                         "does not send")
        except ApiError as e:
            _cleanup_failed(ctx, n, e)
            out[n] = "failed"
            if e.status in (403, 429):
                break
        except CollectError as e:
            ctx.cleanup_failed.append((n, 0))
            ctx.say(event="cleanup-failed", number=n, status=0, reason=e.reason)
            out[n] = "failed"
    if out or left or waiting:
        ctx.say(event="intake-pickup-summary", taken=sorted(n for n, r in out.items() if r == "taken"),
                failed=sorted(n for n, r in out.items() if r == "failed"), left=left, waiting=waiting)
    return out


# The number of the Issue that the owner names for the intake workflow started by hand (manual_intake)
MANUAL_ISSUE_RE = re.compile(r"[1-9][0-9]{0,8}")     # applied with fullmatch


def manual_intake(ctx, text):
    """compat.py issue-to-pr --manual (intake.yml started by hand with an Issue number, which reaches this function
    through the environment variable COMPAT_ISSUE_NUMBER, never through a shell line): the Issue is read and, when
    it is an open form Issue (labelled submission or page-proposal, not a pull request), gets the intake of its
    "opened" event (issue_to_pr). Otherwise nothing is written to GitHub and CollectError names why:
    manual-issue-bad (not a number from 1 to 999999999), manual-issue-missing (404 or 410), manual-issue-pull-request,
    manual-issue-closed, manual-issue-not-form."""
    from . import forms

    def refuse(reason, number=None):
        ctx.say(event="manual-intake-refused", issue=number, why=code(reason))
        raise CollectError(reason)
    if not isinstance(text, str) or not MANUAL_ISSUE_RE.fullmatch(text):
        refuse("manual-issue-bad")
    number = int(text)
    try:
        issue = ctx.gh.get_issue(number)
    except ApiError as e:
        if e.status in (404, 410):
            refuse("manual-issue-missing", number)
        raise
    if not isinstance(issue, dict) or issue.get("number") != number:
        refuse("manual-issue-missing", number)
    if "pull_request" in issue:
        refuse("manual-issue-pull-request", number)
    if issue.get("state") != "open":
        refuse("manual-issue-closed", number)
    labels = [lb.get("name") for lb in issue.get("labels", []) if isinstance(lb, dict)] \
        if isinstance(issue.get("labels"), list) else []
    if "submission" not in labels and forms.PAGE_LABEL not in labels:
        refuse("manual-issue-not-form", number)
    ctx.say(event="manual-intake", issue=number)
    return issue_to_pr(ctx, {"action": "opened", "issue": issue})


def sweep(ctx):
    """Phase 0: closed pull requests still labelled merge-queued are finished (finish_closed_queued), then form
    Issues that intake rejected and could not close are closed (finish_rejected_issues), then form Issues that
    intake never processed are taken in (intake_pickup; a pull request it creates carries hold-retry and so can be
    judged in phase 2 of the same run). A failing
    clean-up is logged and recorded (ctx.cleanup_failed) and the run goes on; in such a run a submission over the
    per-author open limit is held instead of closed (ctx.close_over_limit).
    Phase 1: at most QUEUED_MAX open pull requests labelled merge-queued, the lowest numbers first, are judged
    again and merged when the judgment is still merge; the others keep the label and come first in the next run
    (one log line, event queued-deferred). When phase 0 could not compare every merged pull request labelled
    merge-queued (ctx.closed_queued_complete false), phase 1 is skipped: all keep the label (event
    queued-deferred with reason closed-queued-incomplete) and their positions go to the held window. A pull request found closed or withdrawn and a merge that GitHub refuses
    for that pull request (MERGE_REFUSED: hold-retry, the phase goes on) count as processed.
    Phase 2: pull requests labelled hold-temporary or hold-retry, those judged longest ago (held_window,
    last_judged of every held one), are judged again without merging; a merge judgment re-labels them merge-queued
    and starts the next sweep. The run has SWEEP_MAX positions: each entry of phase 0 takes one (a finish costs
    fewer calls than a judgment; a rejected form Issue looked at and a form Issue taken in by intake_pickup count as
    entries), each processed queued pull
    request two (its judgment and its merge calls), and
    the held window gets the rest, max(SWEEP_MAX - clean-ups - 2 x queued, 0); the held ones displaced keep their
    old judgment time and so come first in the next run's window.
    In both phases an automation pull request whose Issue was withdrawn (closed by its author or the owner) is
    closed instead of judged (judge_pr close_withdrawn); this reads only what the judgment reads anyway.
    Re-reads of a null mergeable draw on one allowance for the whole run (SWEEP_MERGEABLE_REREADS).
    In both phases a form submission held with base-conflict may be applied again on the current default branch
    (judge_pr reapply, reapply_submission): each attempt takes one position (ctx.positions) of those left for the
    held window, and is made only while one is left; a held judgment takes its position before it starts. The
    new judgment after a re-application is merged in this run only in phase 1; in phase 2 (for example a form
    submission that still carries intake's hold-retry) a merge judgment is labelled merge-queued and merged by
    the sweep this run starts."""
    def numbers_of(label):
        return {i["number"] for i in ctx.gh.list_open_issues(label)
                if isinstance(i, dict) and "pull_request" in i and isinstance(i.get("number"), int)}
    ctx.reread_allowance = [SWEEP_MERGEABLE_REREADS]
    ctx.cleanup_failed = []
    ctx.close_over_limit = True
    ctx.reapplied = {}
    ctx.reapplied_heads = {}
    finished = finish_closed_queued(ctx)
    finished_rejected = finish_rejected_issues(ctx)
    picked = intake_pickup(ctx)
    if ctx.cleanup_failed:
        ctx.close_over_limit = False
    queued = numbers_of("merge-queued")
    held = set()
    for label in ("hold-temporary", "hold-retry"):
        held |= numbers_of(label)
    held -= queued
    results = {}
    order = sorted(queued)
    if not ctx.closed_queued_complete and order:
        # a merged pull request labelled merge-queued may not have been compared with its judged result in phase 0
        # (the list failed, a refusal stopped it, or the list goes on beyond this run's share): a mismatch found
        # there must stop the merges until its halt Issue exists, so this run merges nothing; the queued ones keep
        # the label and come first in the next run
        ctx.say(event="queued-deferred", count=len(order), reason="closed-queued-incomplete")
        order = []
    ctx.positions = [max(SWEEP_MAX - len(finished) - len(finished_rejected) - len(picked)
                         - 2 * min(len(order), QUEUED_MAX), 0)]
    try:
        for n in order[:QUEUED_MAX]:
            results[n] = judge_pr(ctx, n, merge=True, close_withdrawn=True, reapply=True)
        if len(order) > QUEUED_MAX:
            ctx.say(event="queued-deferred", count=len(order) - QUEUED_MAX)
        judged = {}
        now = iso(ctx.now)
        for n in sorted(held):
            try:
                judged[n] = last_judged(ctx, n)
            except ApiError:
                judged[n] = None             # unreadable: treated as never judged (first in the window)
            if judged[n] is not None and judged[n] > now:
                judged[n] = now              # a time in the future (clock skew) counts as now, never as "later"
        # the held window: the positions left after the clean-ups, the queued ones and their re-applications
        for n in held_window(judged, len(judged)):
            if ctx.positions[0] <= 0:
                break
            ctx.positions[0] -= 1
            results[n] = judge_pr(ctx, n, merge=False, close_withdrawn=True, reapply=True)
    finally:
        ctx.positions = None
    return results


def sweep_command(ctx):
    """compat.py sweep: the sweep, then publish. An API failure that stops the sweep (anything but a refused
    merge and a failing clean-up) does not skip the publish: what the run merged before the failure is published
    by this run. The sweep's error is raised after the publish (the run exits with api-error); a failing publish
    raises its own. A clean-up that failed (finish_closed_queued, finish_rejected_issues, intake_pickup; the
    judgments and the publish still ran) gives,
    after the publish, one summary line (event cleanup-failed-summary with the numbers) and the exit status 1 with
    sweep-cleanup-failed, so that the Actions run is shown as failed; its own log line (event cleanup-failed) names
    the entry, the status and the request."""
    error = None
    try:
        sweep(ctx)
    except ApiError as e:
        error = e
        ctx.say(event="sweep-stopped", **e.log_fields())
    try:
        publish(ctx)
    finally:
        if ctx.cleanup_failed:
            ctx.say(event="cleanup-failed-summary", count=len(ctx.cleanup_failed),
                    numbers=[n for n, _s in ctx.cleanup_failed])
    if error is not None:
        raise error
    if ctx.cleanup_failed:
        raise CollectError("sweep-cleanup-failed")


# ---------------------------------------------------------------------------
# issue-to-pr

def read_event(path):
    try:
        ev = read_json(path, _EVENT_LIMITS)
    except (JsonError, OSError):
        raise CollectError("event-bad") from None
    if not isinstance(ev, dict):
        raise CollectError("event-bad")
    return ev


def _page_proposal(ctx, number, labels):
    """A proposal for the page text (form page): not a data submission. No pull request, no judgment and
    no comment; the Issue keeps (or gets) the label page-proposal only, and the owner handles it by hand
    (docs/operations.md). The body is never parsed here, so a malformed body cannot fail the run."""
    from . import forms
    if sorted(set(labels)) != [forms.PAGE_LABEL]:
        ctx.gh.set_labels(number, [forms.PAGE_LABEL])
    ctx.say(event="page-proposal", issue=number)
    return None


INTAKE_FAILED_LABEL = J.LABEL_OF[(J.HOLD, J.OWNER)]      # hold-owner-review


def _intake_failed(ctx, number, login, error, reason="intake-pull-request-failed"):
    """A form Issue whose pull request could not be created (an API failure while building it; for example 403
    when the repository does not allow GitHub Actions to create pull requests; or, with reason
    intake-branch-changed, a branch of the Issue that does not hold the automation's commit): one comment on the
    Issue (the automation's single comment, edited in place on a re-run) and the label hold-owner-review with
    submission, so that the owner finds it. A failure of these writes is not reported in place of the original
    error (the caller raises that one)."""
    d = J._d(J.HOLD, J.OWNER, 0, [(code(reason), "")])
    body = "\n".join([MARKER, "**Result: received, but not turned into a pull request yet. The owner has to act.**",
                      "", _submission_line(number, login), "",
                      "Reasons (codes are explained in CONTRIBUTING.md):",
                      "- `%s`: %s" % (d.reasons[0][0], REASONS[d.reasons[0][0]]), "",
                      "Nothing you sent is lost: the answers stay in this Issue. Please do not open it again."]) + "\n"
    status = getattr(error, "status", 0)
    ctx.say(event="intake-failed", issue=number, reason=d.reasons[0][0],
            status=int(status) if isinstance(status, int) else 0)
    try:
        upsert_comment(ctx, number, body)
        ctx.gh.set_labels(number, [INTAKE_FAILED_LABEL, "submission"])
    except ApiError as e2:
        ctx.say(event="intake-failed-answer-not-written",
                status=int(e2.status) if isinstance(e2.status, int) else 0)
    return d


# The last line of intake's comments that answer a form body (a rejection, and the hold of a split item id): the
# SHA-256 of the Issue body that was read (line ends made "\n"; a missing body counts as empty), in an HTML comment
# (not shown). The sweep finishes an unfinished close of a rejection only while the body still has this digest
# (finish_rejected_issues): an Issue edited after the rejection is left open.
BODY_LINE_RE = re.compile(r"<!-- iec-compat-body-sha256: ([0-9a-f]{64}) -->")     # applied with fullmatch


def body_digest(body):
    text = body if isinstance(body, str) else ""
    return hashlib.sha256(text.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8", "surrogatepass")).hexdigest()


def body_line(body):
    return "<!-- iec-compat-body-sha256: %s -->\n" % body_digest(body)


def issue_to_pr(ctx, event):
    from . import forms
    if event.get("action") != "opened":
        ctx.say(event="ignored", why=code("issue-event-ignored"))
        return None
    issue = event.get("issue")
    number = issue.get("number") if isinstance(issue, dict) else None
    if not isinstance(number, int) or isinstance(number, bool) or "pull_request" in issue:
        raise CollectError("event-bad")
    labels = [lb.get("name") for lb in (issue.get("labels") if isinstance(issue.get("labels"), list) else [])
              if isinstance(lb, dict)]
    if forms.is_page_proposal(labels, issue.get("body")):
        return _page_proposal(ctx, number, labels)
    branch = "%s%d" % (ctx.repo["issue_branch_prefix"], number)
    existing = ctx.gh.get_ref(branch)
    pulls = ctx.gh.list_pulls_from(branch) if existing is not None else []
    if pulls:
        # a pull request (open, closed or merged) exists for this Issue already. When an earlier run created it and
        # failed right after (its labelling), that run is finished here: hold-retry, the comment, the sweep.
        unlabelled = [p for p in pulls if _unlabelled_bot_pull(ctx, p)]
        if unlabelled:
            return _pull_opened(ctx, number, unlabelled[0]["number"], [])
        ctx.say(event="ignored", why=code("issue-already-processed"))
        return None
    login = (issue.get("user") or {}).get("login")
    try:
        form, values = forms.parse_body(issue.get("body"), forms.definitions(forms.product_ids(ctx.checkout)))
        if not forms.is_data_form(form):
            return _page_proposal(ctx, number, labels)
        # Old item ids and section keys (spec/renames.json): one current id -> rewritten; a split -> held.
        values, rewritten, held = history.resolve_form_values(ctx.checkout, form["name"], values)
        if held:
            d = J._d(J.HOLD, J.OWNER, 0, [(code("form-item-split"), f) for f, _ids in held],
                     hints=[(code("form-item-split"), f, ids) for f, ids in held])
            # held, not rejected: the Issue stays open (the owner looks at it); the body digest as on a rejection
            upsert_comment(ctx, number, render_comment(d, number, login) + body_line(issue.get("body")))
            ctx.gh.set_labels(number, [d.label, "submission"])
            ctx.say(event="form-held", number=number, reasons=d.codes())
            return d
        report = {}
        changes, _pid_ = forms.build_change(ctx.checkout, form, values, report)
    except forms.FormError as e:
        # the form cannot become a submission: the comment (with the digest of the body it judged), the labels,
        # then the Issue is closed (a corrected version is a new Issue); when the close fails, the next sweep
        # finishes it (finish_rejected_issues)
        d = J._d(J.REJECT, None, 0, e.reasons, hints=e.hints)
        upsert_comment(ctx, number, render_comment(d, number, login, issue_route=True)
                       + left_out_text(e.left_out) + body_line(issue.get("body")))
        ctx.gh.set_labels(number, ["rejected", "submission"])
        ctx.gh.update_issue(number, state="closed")
        ctx.say(event="form-rejected", number=number, reasons=d.codes())
        return d
    gh = ctx.gh
    try:
        if existing is None:
            main_sha = _need(gh.get_ref(ctx.repo["default_branch"]))
            base_tree = (gh.get_commit(main_sha).get("tree") or {}).get("sha")
            entries = []
            for path, text in sorted(changes.items()):
                blob = _need(gh.create_blob(text.encode("utf-8")))
                entries.append({"path": path, "mode": "100644", "type": "blob", "sha": blob["sha"]})
            tree = _need(gh.create_tree(entries, base_tree=base_tree))
            commit = _need(gh.create_commit("Submission from issue #%d" % number, tree["sha"], [main_sha]))
            try:
                _need(gh.create_ref(branch, commit["sha"]))
            except ApiError as e:
                # 422: another run of this Issue made the branch first (the intake of "opened" and the sweep's
                # intake_pickup can overlap); go on from that branch as a re-run does
                existing = gh.get_ref(branch) if e.status == 422 else None
                if existing is None:
                    raise
        if existing is not None and not _is_intake_commit(gh, number, existing, changes):
            # an earlier run made the branch and then failed; the branch must still hold exactly that commit
            # (only accounts with write access and the workflow token can push to a branch of this repository)
            _intake_failed(ctx, number, login, None, "intake-branch-changed")
            raise CollectError("intake-branch-changed")
        try:
            pull = _need(gh.create_pull("Submission from issue #%d" % number, branch, ctx.repo["default_branch"],
                                        "Created from issue #%d by the intake workflow." % number))
        except ApiError as e:
            # 422 with a pull request of the branch: another run of this Issue created it; that run writes the rest
            if e.status == 422 and gh.list_pulls_from(branch):
                ctx.say(event="ignored", why=code("issue-already-processed"))
                return None
            raise
    except ApiError as e:
        _intake_failed(ctx, number, login, e)
        raise                    # the original error: the run fails (api-error) so that the owner sees it
    return _pull_opened(ctx, number, pull.get("number"), rewritten, report)


def left_out_text(left, taken=None, skipped=0):
    """The part of an intake comment about the lines of the form "several answers at once" (tools/compat/lines.py):
    the counts, then each left-out line (at most lines.LISTED_MAX, the rest counted) by its number, its reason
    code with the fixed text of REASONS and the checked ids of the hint (safe_location). Nothing of the line
    itself. "" when there is nothing to say."""
    from .lines import LISTED_MAX
    if not left and taken is None:
        return ""
    out = [""]
    if taken is not None:
        out.append("Lines taken: %d. Lines left out: %d. Lines without an answer (skipped): %d."
                   % (int(taken), len(left), int(skipped)))
    if left:
        out += ["", "Lines left out (send them again, corrected, in a new form; codes are explained in "
                    "CONTRIBUTING.md) / 除いた行（直して新しいフォームで送ってください。理由コードの意味は "
                    "CONTRIBUTING.md にあります）:"]
        for lo in left[:LISTED_MAX]:
            c = lo.code if lo.code in REASONS else "?"
            ids = [J.safe_hint(c, i) for i in lo.ids]
            line = "- Line %d: `%s`: %s" % (int(lo.number), c, REASONS.get(c, ""))
            if ids and c in HINT_LEAD:
                line += ". %s: %s" % (HINT_LEAD[c], ", ".join("`%s`" % i for i in ids))
            elif ids:
                line += ": %s" % ", ".join("`%s`" % i for i in ids)
            out.append(line)
        if len(left) > LISTED_MAX:
            out.append("- ... and %d more lines left out." % (len(left) - LISTED_MAX))
    return "\n".join(out) + "\n"


def _unlabelled_bot_pull(ctx, p):
    """True for a pull request (as listed) that intake created and could not label: open, not merged, opened by an
    account of bot_logins, with no status label (J.STATUS_LABELS). No sweep phase lists such a pull request."""
    if (not isinstance(p, dict) or p.get("state") != "open" or p.get("merged") is True or p.get("merged_at")
            or not isinstance(p.get("number"), int) or isinstance(p.get("number"), bool)
            or (p.get("user") or {}).get("login") not in ctx.repo["bot_logins"]):
        return False
    labels = [lb.get("name") for lb in p.get("labels", []) if isinstance(lb, dict)] \
        if isinstance(p.get("labels"), list) else []
    return not any(lb in J.STATUS_LABELS for lb in labels)


def _pull_opened(ctx, number, pnum, rewritten, report=None):
    """The steps of issue_to_pr after the pull request of Issue `number` exists: hold-retry on it, the "Received"
    comment on the Issue (edited in place; for the form "several answers at once" with the counts and the left-out
    lines of report, left_out_text), hold-owner-review removed from the Issue, the sweep started."""
    gh = ctx.gh
    gh.set_labels(pnum, ["hold-retry"])
    note = J._d(J.HOLD, J.RETRY, 0, [])
    text = MARKER + "\n**Received. Pull request #%d was opened and will be judged.**\n" % pnum
    for field_id, old, new in rewritten:
        text += "\nThe %s `%s` was renamed; the pull request uses `%s`.\n" % (
            "section key" if field_id == "section" else "item id", J.safe_location(old), J.safe_location(new))
    if report and "taken" in report:
        text += left_out_text(report.get("left_out", []), report["taken"], report.get("skipped", 0))
    upsert_comment(ctx, number, text)
    # an earlier failed run of this Issue put hold-owner-review on it (_intake_failed): removed again
    now_labels = [lb.get("name") for lb in (gh.get_issue(number) or {}).get("labels", []) if isinstance(lb, dict)
                  and isinstance(lb.get("name"), str)]
    if INTAKE_FAILED_LABEL in now_labels:
        gh.set_labels(number, [lb for lb in now_labels if lb != INTAKE_FAILED_LABEL])
    gh.dispatch_workflow(SWEEP_WORKFLOW, ctx.repo["default_branch"])
    ctx.say(event="pull-opened", issue=number, pull=pnum)
    return note


def _blob_entries(listing):
    if not isinstance(listing, dict) or listing.get("truncated") or not isinstance(listing.get("tree"), list):
        return None
    return {e.get("path"): (e.get("mode"), e.get("sha")) for e in listing["tree"]
            if isinstance(e, dict) and e.get("type") == "blob"}


def _is_intake_commit(gh, number, sha, changes):
    """True when commit `sha` is the commit issue_to_pr makes for Issue `number`: its message, one parent, and a
    tree that equals the parent's tree with exactly the files of `changes` (this Issue's answers) written."""
    c = gh.get_commit(sha)
    parents = [p.get("sha") for p in c.get("parents", []) if isinstance(p, dict)] if isinstance(c, dict) else []
    if c.get("message") != "Submission from issue #%d" % number or len(parents) != 1 \
            or not isinstance(parents[0], str) or not SHA_RE.fullmatch(parents[0]):
        return False
    parent = gh.get_commit(parents[0])
    new = _blob_entries(gh.get_tree((c.get("tree") or {}).get("sha")))
    old = _blob_entries(gh.get_tree((parent.get("tree") or {}).get("sha")))
    if new is None or old is None:
        return False
    expected = dict(old)
    for path, text in changes.items():
        expected[path] = ("100644", git_blob_sha(text.encode("utf-8")))
    return new == expected


# ---------------------------------------------------------------------------
# Re-application of a form submission on the current default branch (sweep only)
#
# A form submission's branch <issue_branch_prefix><n> belongs to the automation, so its contributor cannot update
# it when the default branch changed the same file (base-conflict). The sweep applies the ORIGINAL submission (the
# automation's own intake commit, not the Issue body as it reads now) again on the current tip, statement by
# statement, with the function the intake uses (forms.apply_statement), checks the result, writes one new intake
# commit on the tip and moves the branch to it; the pull request is then judged again by the normal judgment.

REBUILT = "rebuilt"
REAPPLIED_NOTE = ("\nThis submission was applied again on the current data because another submission to the same "
                  "file was merged first. You have nothing to do.\n")


class _NoReapply(Exception):
    """No re-application, and the hold stays as it is: why is a fixed word for the log."""

    def __init__(self, why):
        super().__init__(why)
        self.why = why


def _with_note(ctx, number, body):
    """The comment body with REAPPLIED_NOTE when this run rebuilt the pull request's branch."""
    return body + REAPPLIED_NOTE if ctx.reapplied.get(number) is REBUILT else body


def _resolved_statements(doc, key_field):
    """{key: canonical text of the statement with every src ref replaced by the source it names} of a parsed
    statement file; None when the file does not have that shape or a ref names no source of the file. Two files
    that number the same sources differently give the same text for the same statement."""
    from .jsonio import canonical
    if not isinstance(doc, dict):
        return None
    sources, container = doc.get("sources"), doc.get(key_field)
    if not isinstance(sources, dict) or not isinstance(container, dict):
        return None
    out = {}
    for key, value in container.items():
        entries = value if isinstance(value, list) else [value]
        res = []
        for e in entries:
            if not isinstance(e, dict):
                return None
            e2 = dict(e)
            if "src" in e:
                if not isinstance(e["src"], list):
                    return None
                refs = []
                for s in e["src"]:
                    if not isinstance(s, dict) or not isinstance(s.get("ref"), str) or s["ref"] not in sources:
                        return None
                    refs.append(dict(s, ref=sources[s["ref"]]))
                e2["src"] = refs
            res.append(e2)
        out[key] = canonical(res if isinstance(value, list) else res[0])
    return out


def statement_changes(old, new):
    """{key: (old text or None, new text or None)} of the statements that differ between two results of
    _resolved_statements: the statement-level difference (added, changed, removed)."""
    return {k: (old.get(k), new.get(k)) for k in sorted(set(old) | set(new)) if old.get(k) != new.get(k)}


def _frame(doc, key_field):
    """Everything of a statement file except its statements and sources (canonical text)."""
    from .jsonio import canonical
    return canonical({k: v for k, v in doc.items() if k not in (key_field, "sources")})


def _form_sources(src):
    """True for a non-empty src list as a form writes it: each item {ref[, loc]}."""
    return isinstance(src, list) and src != [] and all(
        isinstance(x, dict) and set(x) <= {"ref", "loc"} and isinstance(x.get("ref"), str)
        and ("loc" not in x or x["loc"]) for x in src)


def _form_candidates(entries, all_variants):
    """Every (entry without src, src item) a form may have sent, given the entries of the statement the intake wrote.

    An answer: forms._merge_statement writes it at the end, once per interface, with the variants of each in the
    order they were sent; so it is the last entry, or the last ones when only variants and interface differ, with
    or without the interface (which may have been there before) and with or without the variants.
    An interface alone (forms.add_interface): any interface of the entries, for any of the variants, with any source
    the entries cite (one without a location adds nothing to an answer that cites it already)."""
    def without(entry, *keys):
        return {k: v for k, v in entry.items() if k not in keys}

    last = entries[-1]
    if len(last["src"]) == 1:
        src = last["src"][0]
        answers = [without(last, "src"), without(last, "src", "variants")]
        same, rest = [last], without(last, "variants", "interface")
        for e in reversed(entries[:-1]):
            if without(e, "variants", "interface") != rest or "variants" not in e or "variants" not in last:
                break
            same.insert(0, e)
            answers.append(dict({"variants": [v for x in same for v in x["variants"]]}, **without(last, "src", "variants")))
        for a in answers:
            yield a, src
            if "interface" in a:
                yield without(a, "interface"), src
    sources = []
    for s in [s for e in entries for s in reversed(e["src"])]:
        for one in (s, {"ref": s["ref"]}):
            if one not in sources:
                sources.append(one)
    if len(all_variants) <= 6:
        chosen = [list(c) for n in range(1, len(all_variants) + 1) for c in itertools.combinations(all_variants, n)]
    else:                                # too many to try each: one, or below those that have the interface now
        chosen = [[v] for v in all_variants]
    for text in dict.fromkeys(e["interface"] for e in entries if "interface" in e):
        having = [v for e in entries if e.get("interface") == text for v in e.get("variants", [])]
        for vs in [None] + chosen + ([having] if having and having not in chosen else []):
            for s in sources:
                yield (dict({"variants": vs}, interface=text) if vs else {"interface": text}), s


def _written(doc, key_field, key):
    """The text of one statement as the file has it (the order of the keys counts), each src ref replaced by the
    source it names."""
    def named(e):
        return dict(e, src=[dict(s, ref=doc["sources"][s["ref"]]) for s in e["src"]])

    value = doc[key_field][key]
    return json.dumps([named(e) for e in value] if isinstance(value, list) else named(value), ensure_ascii=False)


def _form_statements(base_doc, head_doc, changes, key_field, all_variants):
    """[(key, entry without src, source, loc)] of the statements a form submission set, read back from the file
    the intake wrote; raises _NoReapply when a changed statement does not have the form the intake writes (a form
    never removes a statement). Of the possible submissions (_form_candidates) the first one that writes the head's
    statement, key by key in the same order, on the merge base's file is taken (the statement is in the merge base's
    state where it is applied again, so two such submissions write the same there); without one the statement is not
    a form's."""
    out = []
    for key, (_old, new) in sorted(changes.items()):
        if new is None:
            raise _NoReapply("removes-a-statement")
        value = head_doc[key_field][key]
        entries = value if isinstance(value, list) else [value]
        if not entries or not all(isinstance(e, dict) and _form_sources(e.get("src")) for e in entries):
            raise _NoReapply("not-a-form-entry")
        want = _written(head_doc, key_field, key)
        there = base_doc[key_field].get(key)
        # only this statement and the sources: the rest of the file does not matter here
        small = dict(base_doc, **{key_field: {} if there is None else {key: there}})
        for entry, src in _form_candidates(entries, all_variants):
            one = (key, entry, head_doc["sources"][src["ref"]], src.get("loc"))
            _text, doc = _apply_form_statements(small, key_field, [one], all_variants)
            if key in doc[key_field] and _written(doc, key_field, key) == want:
                out.append(one)
                break
        else:
            raise _NoReapply("not-a-form-entry")
    return out


def _apply_form_statements(doc, key_field, statements, all_variants):
    """The text the intake writes for this file: doc (not changed) with the statements applied by
    forms.apply_statement (an interface alone: forms.add_interface), in key order, written with
    jsonio.dumps_pretty."""
    from . import forms
    from .jsonio import dumps_pretty
    doc = copy.deepcopy(doc)
    for key, entry, source, loc in statements:
        entry, source = copy.deepcopy(entry), copy.deepcopy(source)
        if forms.interface_only(entry):
            forms.add_interface(doc, key_field, key, entry, [(source, loc)], all_variants)
        else:
            forms.apply_statement(doc, key_field, key, entry, source, loc, all_variants)
    return dumps_pretty(doc), doc


def _variants_of(doc):
    if not isinstance(doc, dict) or not isinstance(doc.get("variants"), list):
        raise _NoReapply("no-usable-product-file")
    ids = [v.get("id") if isinstance(v, dict) else None for v in doc["variants"]]
    if not all(isinstance(i, str) for i in ids):
        raise _NoReapply("no-usable-product-file")
    return ids


def _schema_findings(ctx, rel, doc, pid):
    """Schema findings of one statement file of the default branch (phase C of validate, with the rules of the
    checkout)."""
    from .validate import _ROLE_SCHEMA, _Ctx, load_schemas, without_placeholders
    out = []
    sset = load_schemas(ctx.checkout, out)
    if out:
        return out
    doc = without_placeholders(doc)          # unanswered placeholders of compat.py template are skipped
    vctx = _Ctx(ctx.policy["limits"], ctx.policy["source-hosts"])
    vctx.product = pid
    return list(sset.validate(doc, _ROLE_SCHEMA["support"], vctx))


def rebuild_statement_files(paths, base, head, main, limits, main_ok=None):
    """The data part of reapply_submission, without GitHub.

    paths: the statement files the intake commit changes; base, head, main: {path: bytes or None (absent)} of
    those files and of products/<product>.json at the merge base, at the head and at the default branch tip;
    limits: the hardened-JSON limits (policy/limits.json json); main_ok(path, doc, product id): whether the tip's
    file passes the schema (None: not checked). Returns ("rebuilt", {path: new bytes}), ("same-statement", path)
    or ("check-failed", path); raises _NoReapply (why) when a precondition fails.

    For each file: the statements the submission set are read back from the head (_form_statements), and applying
    them to the merge base's file with forms.apply_statement must give exactly the head's bytes; at the tip every
    statement the submission adds or changes must be in the merge base's state (sources compared by content),
    else same-statement; the tip's file must parse (and pass main_ok); the new file is the tip's file with the
    statements applied the same way; its statement-level difference to the tip's file must equal the head's to
    the merge base's (same statements, same values), the rest of the file must be unchanged and no source of the
    tip's file may change, else check-failed."""
    from . import forms
    from .jsonio import loads_bytes

    def parse(data, why):
        try:
            doc = loads_bytes(data, limits)
        except JsonError:
            raise _NoReapply(why) from None
        if not isinstance(doc, dict):
            raise _NoReapply(why)
        return doc

    todo = {}
    for path in sorted(paths):
        parts = forms.statement_file(path)
        if parts is None:
            raise _NoReapply("not-a-statement-file")
        pid, _area, key_field = parts
        product = "products/%s.json" % pid
        if base.get(product) is None or main.get(product) is None:
            raise _NoReapply("no-usable-product-file")
        base_data, head_data, main_data = base.get(path), head.get(path), main.get(path)
        if head_data is None:
            raise _NoReapply("removes-a-statement")
        base_doc = parse(base_data, "not-the-intake-commit") if base_data is not None \
            else forms.empty_statement_doc(path)
        head_doc = parse(head_data, "not-the-intake-commit")
        base_res, head_res = _resolved_statements(base_doc, key_field), _resolved_statements(head_doc, key_field)
        if base_res is None or head_res is None:
            raise _NoReapply("not-the-intake-commit")
        changes = statement_changes(base_res, head_res)
        variants = _variants_of(parse(base[product], "no-usable-product-file"))
        statements = _form_statements(base_doc, head_doc, changes, key_field, variants)
        # the intake commit is exactly what the intake function writes for these statements on the merge base
        text, _doc = _apply_form_statements(base_doc, key_field, statements, variants)
        if text.encode("utf-8") != head_data:
            raise _NoReapply("not-the-intake-commit")
        if main_data is not None:
            main_doc = parse(main_data, "default-branch-file")
            if main_ok is not None and not main_ok(path, main_doc, pid):
                raise _NoReapply("default-branch-file")
        else:
            main_doc = forms.empty_statement_doc(path)
        main_res = _resolved_statements(main_doc, key_field)
        if main_res is None:
            raise _NoReapply("default-branch-file")
        if any(main_res.get(k) != base_res.get(k) for k in changes):
            return "same-statement", path
        todo[path] = (key_field, main_doc, main_res, statements, changes, pid)
    # the new files, then the self-check: same statement-level difference, nothing else changed
    new_files = {}
    for path, (key_field, main_doc, main_res, statements, changes, pid) in sorted(todo.items()):
        variants = _variants_of(parse(main["products/%s.json" % pid], "no-usable-product-file"))
        text, new_doc = _apply_form_statements(main_doc, key_field, statements, variants)
        new_res = _resolved_statements(new_doc, key_field)
        kept = all(new_doc["sources"].get(k) == v for k, v in main_doc["sources"].items())
        if (new_res is None or statement_changes(main_res, new_res) != changes
                or _frame(new_doc, key_field) != _frame(main_doc, key_field) or not kept):
            return "check-failed", path
        new_files[path] = text.encode("utf-8")
    return "rebuilt", new_files


def reapply_submission(ctx, number, inp, extra):
    """Apply a form submission held with base-conflict again on the current default branch (sweep only).

    Returns REBUILT when the branch <issue_branch_prefix><Issue> was moved to a new intake commit on the tip (the
    caller judges the pull request again), None when nothing was done and the hold stays as it is, or a reason code
    added to the hold: base-conflict-same-statement (the default branch changed a statement the submission
    changes) or reapply-check-failed (the result did not pass the self-check; nothing was written). Every attempt
    (a position taken) writes one log line (event reapplied, reapply-skipped, reapply-same-statement or
    reapply-check-failed); without a position, or for a pull request looked at before in this run, nothing is
    done and nothing is logged.

    Done only when all of these hold (otherwise nothing is written):
    - this is a sweep run with a position left (ctx.positions), the pull request was not looked at before in this
      run (ctx.reapplied), automatic merging is switched on, the pull request does not carry hold-halted, and no
      Issue labelled automerge-halted is open (read again here);
    - the pull request is the automation's own (author in bot_logins, head branch <issue_branch_prefix><n> of this
      repository, target the default branch) and its Issue n is open and not withdrawn;
    - the branch is exactly one commit on its merge base with the default branch tip: the intake commit
      ("Submission from issue #<n>", one parent, the merge base), which changes only statement files
      (forms.STATEMENT_FILE_RE) as 100644 files, and whose files are exactly what forms.apply_statement writes for
      the statements it changes on the merge base's files (so the statements are read back exactly);
    - at the tip, every statement the submission adds or changes is in the same state as at the merge base
      (absent in both, or identical), else base-conflict-same-statement;
    - the tip's version of each file parses and passes the schema, and the product file exists.
    The new files are the tip's files with the statements applied by forms.apply_statement (what the intake
    writes on this tip); their statement-level difference to the tip's files must equal the submission's
    (same statements, same values, sources compared by content), the rest of each file must be unchanged, and the
    tree GitHub creates must have the tree id computed here (else reapply-check-failed, nothing pushed). Then one
    commit with the intake's message on the tip, and the forced update of the branch (gh.force_update_issue_branch,
    which refuses any branch outside the prefix). A failing request: nothing more is sent, the hold stays."""
    from . import forms
    from .collect import leaf_entries, pull_changes
    gh = ctx.gh
    repo = ctx.repo
    pull = extra.get("pull") if isinstance(extra.get("pull"), dict) else {}
    issue = extra.get("issue")
    prefix = repo["issue_branch_prefix"]
    head = pull.get("head") or {}

    def skip(why):
        ctx.reapplied[number] = why
        ctx.say(event="reapply-skipped", number=number, why=why)
        return None

    if ctx.positions is None or ctx.positions[0] <= 0:
        return None              # outside the sweep, or no position left in this run (not marked: a later run)
    if number in ctx.reapplied:
        return None
    ctx.positions[0] -= 1
    ctx.reapplied[number] = "started"
    if not ctx.policy["automerge"]["enabled"] or "hold-halted" in inp.labels:
        return skip("halted")
    if ((pull.get("user") or {}).get("login") not in repo["bot_logins"] or not isinstance(issue, int)
            or (head.get("repo") or {}).get("full_name") != repo["full_name"]
            or head.get("ref") != "%s%d" % (prefix, issue) or inp.base_ref != repo["default_branch"]
            or inp.author is None):
        return skip("not-a-form-submission")
    if not extra.get("issue_open") or extra.get("withdrawn"):
        return skip("issue-not-open")
    head_sha = head.get("sha")
    if not isinstance(head_sha, str) or not SHA_RE.fullmatch(head_sha) or head_sha != extra.get("head_sha"):
        return skip("head")
    limits = ctx.policy["limits"]["json"]
    try:
        if halted_issue_open(gh):
            return skip("halted")
        main_sha = extra.get("main_sha") or gh.get_ref(repo["default_branch"])
        if not isinstance(main_sha, str) or not SHA_RE.fullmatch(main_sha):
            return skip("default-branch")
        base_sha, base_tree_sha = gh.merge_base(main_sha, head_sha)
        # the branch: exactly the automation's intake commit on the merge base
        commit = gh.get_commit(head_sha)
        if not isinstance(commit, dict) or not isinstance(commit.get("parents"), list):
            return skip("not-the-intake-commit")
        parents = [p.get("sha") for p in commit["parents"] if isinstance(p, dict)]
        if commit.get("message") != "Submission from issue #%d" % issue or parents != [base_sha]:
            return skip("not-the-intake-commit")
        head_tree_sha = (commit.get("tree") or {}).get("sha")
        head_leaves = leaf_entries(gh.get_tree(head_tree_sha), head_tree_sha)
        base_leaves = leaf_entries(gh.get_tree(base_tree_sha), base_tree_sha)
        changed = pull_changes(base_leaves, head_leaves)
        if not changed:
            return skip("not-the-intake-commit")
        for path, e in changed.items():
            if forms.statement_file(path) is None or e is None or e[0] != "100644" or e[1] != "blob":
                return skip("not-a-statement-file")
        main_commit = gh.get_commit(main_sha)
        main_tree_sha = ((main_commit.get("tree") if isinstance(main_commit, dict) else None) or {}).get("sha")
        main_leaves = leaf_entries(gh.get_tree(main_tree_sha), main_tree_sha)
        blobs = {}

        def read(leaves, path):
            e = leaves.get(path)
            if e is None:
                return None
            if e[0] != "100644" or e[1] != "blob":
                raise _NoReapply("not-a-statement-file")
            if e[2] not in blobs:
                data = gh.get_blob(e[2])
                if git_blob_sha(data) != e[2]:
                    raise ApiError(0, "blob content")
                blobs[e[2]] = data
            return blobs[e[2]]

        files = {"base": {}, "head": {}, "main": {}}
        for path in sorted(changed):
            product = "products/%s.json" % forms.statement_file(path)[0]
            for side, leaves in (("base", base_leaves), ("head", head_leaves), ("main", main_leaves)):
                for p in (path, product):
                    files[side][p] = read(leaves, p)
        try:
            kind, value = rebuild_statement_files(sorted(changed), files["base"], files["head"], files["main"],
                                                  limits,
                                                  lambda path, doc, pid: not _schema_findings(ctx, path, doc, pid))
        except (KeyError, IndexError, TypeError, ValueError, AttributeError) as e:
            # a file of an unexpected shape that the checks above let through: nothing is written, the hold
            # stays, and the log names the kind of error (never a value)
            raise _NoReapply("unexpected-" + type(e).__name__) from None
        if kind == "same-statement":
            ctx.reapplied[number] = "same-statement"
            ctx.say(event="reapply-same-statement", number=number, file=value)
            return code("base-conflict-same-statement")
        if kind == "check-failed":
            ctx.reapplied[number] = "check-failed"
            ctx.say(event="reapply-check-failed", number=number, why="difference", file=value)
            return code("reapply-check-failed")
        new_files = value
        expected = {p: (e[0], e[2]) for p, e in main_leaves.items()}
        for path, data in new_files.items():
            expected[path] = ("100644", git_blob_sha(data))
        expected_tree = git_tree_sha(expected)
        # writing: blobs, a tree on the tip's tree, one intake commit on the tip, the branch moved to it
        entries = []
        for path, data in sorted(new_files.items()):
            blob = _need(gh.create_blob(data))
            if blob.get("sha") != git_blob_sha(data):
                ctx.reapplied[number] = "check-failed"
                ctx.say(event="reapply-check-failed", number=number, why="blob", file=path)
                return code("reapply-check-failed")
            entries.append({"path": path, "mode": "100644", "type": "blob", "sha": blob["sha"]})
        tree = _need(gh.create_tree(entries, base_tree=main_tree_sha))
        if expected_tree is None or tree.get("sha") != expected_tree:
            ctx.reapplied[number] = "check-failed"
            ctx.say(event="reapply-check-failed", number=number, why="tree")
            return code("reapply-check-failed")
        new = _need(gh.create_commit("Submission from issue #%d" % issue, tree["sha"], [main_sha]))
        new_sha = new.get("sha")
        if not isinstance(new_sha, str) or not SHA_RE.fullmatch(new_sha):
            raise ApiError(0, "commit sha")
        _need(gh.force_update_issue_branch(prefix, "%s%d" % (prefix, issue), new_sha))
    except _NoReapply as e:
        return skip(e.why)
    except CollectError as e:
        return skip(e.reason)
    except ApiError as e:
        ctx.reapplied[number] = "api-error"
        ctx.say(event="reapply-skipped", number=number, why="api-error", **e.log_fields())
        return None
    ctx.reapplied[number] = REBUILT
    ctx.reapplied_heads[number] = (head_sha, new_sha)
    ctx.say(event="reapplied", number=number, issue=int(issue), head=new_sha, tip=main_sha)
    return REBUILT


# ---------------------------------------------------------------------------
# publish (docs/dist-v1.md: two fast-forward commits; dist never moves backwards)

def _tree_files(listing):
    return {e["path"]: e for e in listing.get("tree", []) if isinstance(e, dict) and e.get("type") == "blob"}


def verify_content_commit(manifest, local, entries):
    """Problems (list of paths) when a file reachable from the manifest is not in the content commit
    with the listed size and SHA-256.

    manifest: the new manifest (dict); local: {path: bytes} of the build output; entries: {path: tree entry}
    of the content commit. Each reachable file must exist in the tree with the size of the local bytes and
    the blob id of the local bytes (so its content is those bytes), and the local bytes must have the size
    and SHA-256 that the manifest (or the page summary listing it) records.
    """
    from .layout import PAGE_PATH_RE
    from .manifest_urls import ManifestError, manifest_urls
    problems = []

    def check(path, size, sha256):
        data = local.get(path)
        e = entries.get(path)
        if (data is None or e is None or e.get("size") != len(data) or e.get("sha") != git_blob_sha(data)
                or len(data) != size or hashlib.sha256(data).hexdigest() != sha256):
            problems.append(path)

    pages = {p: local[p] for p in local if PAGE_PATH_RE.fullmatch(p)}
    if not manifest.get("files"):
        return ["manifest:empty"]          # nothing reachable is not a pass
    try:
        manifest_urls(manifest, "https://raw.githubusercontent.com/OWNER/REPO", "dist", pages)
    except ManifestError as e:
        return ["manifest:" + e.code]
    for f in manifest.get("files", []):
        check(f["path"], f["bytes"], f["sha256"])
        if PAGE_PATH_RE.fullmatch(f["path"]) and f["path"] in local:
            summary = json.loads(local[f["path"]].decode("utf-8"))
            for _key, rec in sorted(summary.get("sections", {}).items()):
                check(rec["path"], rec["bytes"], rec["sha256"])
    return sorted(set(problems))


# The output is written with "create a tree" requests whose entries carry the file text ("content"; GitHub writes
# each blob itself), not with one "create a blob" request per file. One request carries at most this much text,
# counted as sent (the JSON string with its escapes, sent_size); a file larger than that goes alone. 2 MiB: the
# largest output file (v1/overview.json, about 1.6 MB) fits, and a request body stays about the size of the
# largest blob request that publishing already sent successfully on GitHub (that file in base64, about 2.1 MB).
PUBLISH_CHUNK_BYTES = 2 * 1024 * 1024


def inline_text(data):
    """The text to send as the "content" of a tree entry for a file with these bytes, or None when the file is
    sent as a blob request (base64) instead. GitHub writes the UTF-8 bytes of the text it receives, so the bytes
    must be exactly the UTF-8 encoding of a text: valid UTF-8 (Python's strict decoder: no overlong forms, no
    encoded surrogates), and the encoding of the decoded text gives the same bytes. Refused as well, because it
    is not known whether GitHub keeps them as they are: a byte order mark at the start, a carriage return (any
    line ending other than LF) and a NUL character. A final newline, or none, is kept as it is (the text holds
    exactly the bytes); an empty file is the empty text."""
    if not isinstance(data, bytes) or data.startswith(b"\xef\xbb\xbf") or b"\r" in data or b"\x00" in data:
        return None
    try:
        text = data.decode("utf-8", "strict")
    except UnicodeDecodeError:
        return None
    return text if text.encode("utf-8") == data else None


def sent_size(text):
    """Characters of the text in the request body (the transport writes JSON with ensure_ascii)."""
    return len(json.dumps(text, ensure_ascii=True)) - 2


def publish_chunks(sizes, bound=None):
    """[[path, ...], ...]: the paths in name order, cut into requests of at most `bound` (default
    PUBLISH_CHUNK_BYTES; sizes: {path: sent size}); a path whose size alone exceeds the bound gets a request of
    its own."""
    bound = PUBLISH_CHUNK_BYTES if bound is None else bound
    chunks, current, used = [], [], 0
    for path in sorted(sizes):
        if current and used + sizes[path] > bound:
            chunks.append(current)
            current, used = [], 0
        current.append(path)
        used += sizes[path]
    if current:
        chunks.append(current)
    return chunks


def _write_output_tree(gh, files, fixed, stats, base_tree=None):
    """Write a tree that holds `files` ({path: bytes}) and the entries `fixed` (with "sha"), on base_tree (None:
    only these entries). Files that inline_text accepts go as "content" in chunks of publish_chunks, chained
    through base_tree (the first without one when base_tree is None, so that nothing of an older tree survives);
    the others as blob requests, their entries with the first tree request. Returns the sha GitHub gave the last
    tree. stats: counts of tree and blob requests and the bytes of the files sent, updated here."""
    entries = list(fixed)
    texts = {}
    for path in sorted(files):
        text = inline_text(files[path])
        if text is None:
            blob = _need(gh.create_blob(files[path], rate_retry=True))
            stats["blob_requests"] += 1
            stats["content_bytes"] += len(files[path])
            entries.append({"path": path, "mode": "100644", "type": "blob", "sha": blob.get("sha")})
        else:
            texts[path] = text
    chunks = publish_chunks({p: sent_size(t) for p, t in texts.items()}) or [[]]
    sha = base_tree
    for i, chunk in enumerate(chunks):
        body = (entries if i == 0 else []) + [{"path": p, "mode": "100644", "type": "blob", "content": texts[p]}
                                              for p in chunk]
        tree = _need(gh.create_tree(body, base_tree=sha, rate_retry=True))
        stats["tree_requests"] += 1
        stats["content_bytes"] += sum(len(files[p]) for p in chunk)
        sha = tree.get("sha")
        if not isinstance(sha, str) or not SHA_RE.fullmatch(sha):
            raise ApiError(0, "tree sha", "POST", gh._r("/git/trees"))
    return sha


def _tree_mismatch(ctx, expected, returned):
    """The tree GitHub built is not the tree of the files on disk: one log line with both ids, nothing more is
    written (no commit, no ref), and the run fails with publish-tree-mismatch."""
    ctx.say(event="publish", result=code("publish-tree-mismatch"), expected_tree=expected,
            returned_tree=returned if isinstance(returned, str) and SHA_RE.fullmatch(returned) else None)
    raise CollectError("publish-tree-mismatch")


def _read_out(out_dir):
    files = {}
    for base, _dirs, names in os.walk(os.path.join(out_dir, "v1")):
        for n in names:
            p = os.path.join(base, n)
            rel = os.path.relpath(p, out_dir).replace(os.sep, "/")
            with open(p, "rb") as f:
                files[rel] = f.read()
    return files


def publish(ctx):
    from . import build as build_mod
    gh = ctx.gh
    repo = ctx.repo
    main_sha = _need(gh.get_ref(repo["default_branch"]))
    dist_sha = gh.get_ref(repo["dist_branch"])
    old_entries = {}
    if dist_sha is not None:
        old_entries = _tree_files(gh.get_tree((gh.get_commit(dist_sha).get("tree") or {}).get("sha")))
        m = old_entries.get("v1/manifest.json")
        if m is not None:
            old_manifest = json.loads(gh.get_blob(m["sha"]).decode("utf-8"))
            if not isinstance(old_manifest, dict):
                # for example the file holds only null: named in the output, then handled like a manifest without
                # source_commit (this publish replaces it)
                ctx.say(event="publish-old-manifest-not-an-object", file="v1/manifest.json")
                old_manifest = {}
            src = old_manifest.get("source_commit")
            if src == main_sha:
                ctx.say(event="publish", result=code("publish-up-to-date"))
                return "publish-up-to-date"
            if isinstance(src, str) and SHA_RE.fullmatch(src):
                status = gh.compare(main_sha, src)
                if status in ("ahead", "identical"):
                    ctx.say(event="publish", result=code("publish-not-newer"))
                    return "publish-not-newer"
                if status != "behind":
                    halt(ctx, "publish-diverged")
                    return "publish-diverged"
    main_commit = gh.get_commit(main_sha)
    work = os.path.join(ctx.scratch, "publish")
    shutil.rmtree(work, ignore_errors=True)
    tree_dir = os.path.join(work, "tree")
    listing = gh.get_tree((main_commit.get("tree") or {}).get("sha"))
    max_bytes = ctx.policy["limits"]["json"]["max_file_bytes"]
    materialize(gh, listing, ctx.checkout, tree_dir, max_bytes, rules_from_tree=True)
    reviewed_dir = os.path.join(work, "reviewed")
    review_doc = read_json(os.path.join(tree_dir, "policy", "review.json"), _EVENT_LIMITS)
    if not isinstance(review_doc, dict):
        # for example the file holds only null: the default branch does not validate (validate gives schema-type);
        # the halt Issue names the file, dist is kept
        halt(ctx, "publish-build-failed", "policy/review.json")
        return "publish-build-failed"
    rt = review_doc.get("reviewed_through")
    if isinstance(rt, str) and SHA_RE.fullmatch(rt):
        rlisting = gh.get_tree((gh.get_commit(rt).get("tree") or {}).get("sha"))
        materialize(gh, rlisting, ctx.checkout, reviewed_dir, max_bytes, rules_from_tree=True)
    else:
        os.makedirs(reviewed_dir)
    out_dir = os.path.join(work, "out")
    committed = ((main_commit.get("committer") or {}).get("date"))
    data_time = iso(parse_time(committed)) if isinstance(committed, str) else None
    try:
        build_mod.build(tree_dir, reviewed_dir, out_dir, main_sha, iso(ctx.now), data_time)
    except build_mod.BuildError as e:
        halt(ctx, "publish-build-failed", e.findings[0].code if e.findings else "")
        return "publish-build-failed"
    except OSError:
        # writing the build output failed: nothing is sent to dist (same as a failed build)
        halt(ctx, "publish-build-failed", "build-write-failed")
        return "publish-build-failed"
    local = _read_out(out_dir)
    manifest = json.loads(local["v1/manifest.json"].decode("utf-8"))
    # Commit 1: the content files; the manifest stays the old one (readers keep reading the old content commit).
    # The tree is written from the file texts (_write_output_tree) and must have the tree id of the files on disk
    # (computed here) before any commit or ref is written.
    gh.content_writes = 0
    stats = {"tree_requests": 0, "blob_requests": 0, "content_bytes": 0}
    content = {p: d for p, d in local.items() if p != "v1/manifest.json"}
    fixed = []
    expected = {p: ("100644", git_blob_sha(d)) for p, d in content.items()}
    if "v1/manifest.json" in old_entries:
        fixed.append({"path": "v1/manifest.json", "mode": "100644", "type": "blob",
                      "sha": old_entries["v1/manifest.json"]["sha"]})
        expected["v1/manifest.json"] = ("100644", old_entries["v1/manifest.json"]["sha"])
    tree1_sha = _write_output_tree(gh, content, fixed, stats)
    expected_tree1 = git_tree_sha(expected)
    if expected_tree1 is None or tree1_sha != expected_tree1:
        _tree_mismatch(ctx, expected_tree1, tree1_sha)
    c1 = _need(gh.create_commit("Publish content of %s" % main_sha, tree1_sha, [dist_sha] if dist_sha else [],
                                rate_retry=True))
    try:
        if dist_sha is None:
            _need(gh.create_ref(repo["dist_branch"], c1["sha"], rate_retry=True))
        else:
            _need(gh.update_ref(repo["dist_branch"], c1["sha"], rate_retry=True))
    except ApiError as e:
        if e.status != 422:
            raise
        ctx.say(event="publish", result=code("publish-ref-conflict"), **e.log_fields())
        return "publish-ref-conflict"
    # Check before the second commit: every file reachable from the new manifest is in commit 1.
    manifest["content_commit"] = c1["sha"]
    new_manifest = (dumps_compact(manifest)).encode("utf-8")
    c1_entries = _tree_files(gh.get_tree((gh.get_commit(c1["sha"]).get("tree") or {}).get("sha")))
    problems = verify_content_commit(manifest, local, c1_entries)
    if problems:
        halt(ctx, "publish-content-mismatch", problems[0])
        return "publish-content-mismatch"
    tree2_sha = _write_output_tree(gh, {"v1/manifest.json": new_manifest}, [], stats, base_tree=tree1_sha)
    expected["v1/manifest.json"] = ("100644", git_blob_sha(new_manifest))
    expected_tree2 = git_tree_sha(expected)
    if expected_tree2 is None or tree2_sha != expected_tree2:
        _tree_mismatch(ctx, expected_tree2, tree2_sha)
    c2 = _need(gh.create_commit("Publish manifest of %s" % main_sha, tree2_sha, [c1["sha"]], rate_retry=True))
    try:
        _need(gh.update_ref(repo["dist_branch"], c2["sha"], rate_retry=True))
    except ApiError as e:
        if e.status != 422:
            raise
        ctx.say(event="publish", result=code("publish-ref-conflict"), **e.log_fields())
        return "publish-ref-conflict"
    # one line per successful publish: what it sent (for the diagnosis of refused publishes, docs/operations.md)
    ctx.say(event="publish-writes", tree_requests=stats["tree_requests"], blob_requests=stats["blob_requests"],
            content_bytes=stats["content_bytes"], requests=gh.content_writes)
    ctx.say(event="publish", result="published", source_commit=main_sha, content_commit=c1["sha"])
    upsert_issue(ctx, "review-queue", "Review queue", review_queue_text(tree_dir, reviewed_dir))
    return "published"


# ---------------------------------------------------------------------------
# review-queue (docs/operations.md chapter 2)

def large_changes_since(tree, reviewed_dir):
    """product id -> [(reason code, location)] of the large changes of rule 7 (CONTRIBUTING.md) between the
    reviewed tree and the current tree (merged automatically while their switches are auto, listed for the
    owner). The reviewed tree is read
    loosely (review.load_loose); a product file that cannot be read there is left out of the comparison."""
    from .review import load_loose
    old = load_loose(reviewed_dir, tree.old_ids)
    limit = tree.policy["automerge"]["limits"]["max_deleted_statements"]
    out = {}
    for pid, text in sorted(old["products"].items()):
        found = []
        if pid not in tree.products:
            found.append((J.C["file-deleted"], "products/%s.json" % pid))
        else:
            d = J.Diff(product=pid)
            try:
                J._product_diff(json.loads(text), tree.products[pid], d)
            except (KeyError, TypeError, ValueError):
                d.product_changes = set()
            found += [(c, "products/%s.json" % pid) for c in sorted(d.product_changes) if c in J.LARGE_SWITCH]
        rdir = os.path.join(reviewed_dir, "support", pid)
        cdir = os.path.join(tree.root, "support", pid)
        before = set(os.listdir(rdir)) if os.path.isdir(rdir) else set()
        now = set(os.listdir(cdir)) if os.path.isdir(cdir) else set()
        for name in sorted(n for n in before - now if n.endswith(".json")):
            found.append((J.C["file-deleted"], "support/%s/%s" % (pid, name)))
        removed = sum(1 for (p, _k) in old["statements"] if p == pid and _k not in tree.statements.get(pid, {}))
        if removed > limit:
            found.append((J.C["statements-deleted"], "%d statements" % removed))
        if found:
            out[pid] = found
    return out


def review_queue_text(tree_dir, reviewed_dir):
    """Markdown list per product: what changed since the reviewed tree. Large changes of an existing product
    (deleted files or products, removed versions, changed url or variants, mass deletion) come first, then
    the changed statements with unfavourable and weaker-source ones first, then the removed statements."""
    from .review import Review
    from .validate import load_tree
    tree, findings = load_tree(tree_dir)
    if findings or tree is None:
        raise PolicyError(findings)
    rtree, _rf = load_tree(reviewed_dir)
    review = Review(tree, reviewed_dir)
    large = large_changes_since(tree, reviewed_dir)
    old_ids = tree.old_ids
    lines = [MARKER, "Changes since the owner's last review (policy/review.json reviewed_through).", ""]
    for pid in sorted(set(tree.products) | set(large) | set(review.removed)):
        changed = sorted(i for (p, i), v in review.statements.items() if p == pid and v)
        unfav, weaker, gone = set(), set(), []
        if rtree is not None and pid in rtree.products:
            # the judge's comparison (judge.statement_change): variants of the product before the change
            variants = [x["id"] for x in rtree.products[pid]["variants"]]
            bversions = [x["id"] for x in rtree.products[pid]["versions"]]
            mversions = [x["id"] for x in tree.products[pid]["versions"]] if pid in tree.products else []
            disabled = J.derive.disabled_source_types(tree.compliance)
            # statements of renamed items under their current ids
            b = {old_ids.get(k, k): v for k, v in rtree.statements.get(pid, {}).items()}
            m = tree.statements.get(pid, {})
            gone += sorted(set(b) - set(m))
            for key in set(b) & set(m):
                is_unfav, is_weaker = J.statement_change(b[key], m[key], variants, bversions, mversions, disabled)
                if is_unfav:
                    unfav.add(key)
                if is_weaker:
                    weaker.add(key)
        if not (changed or review.products.get(pid) or review.removed.get(pid) or large.get(pid)):
            continue
        lines.append("## %s" % pid)
        for c, loc in large.get(pid, []):
            note = " (the product is no longer published)" if loc == "products/%s.json" % pid and \
                pid not in tree.products else ""
            lines.append("- large change `%s`: `%s`%s" % (c, loc, note))
        if review.products.get(pid):
            lines.append("- product definition changed")
        if review.removed.get(pid):
            lines.append("- removed statements: %d" % review.removed[pid])
        flagged = unfav | weaker
        for key in sorted(changed, key=lambda k: (k not in flagged, k)):
            flags = [w for w, s in (("unfavourable", unfav), ("weaker source", weaker)) if key in s]
            lines.append("- %s`%s`" % ((", ".join(flags) + ": ") if flags else "", key))
        for key in sorted(set(gone)):
            lines.append("- removed `%s`" % key)
        lines.append("")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# labels

def ensure_labels(ctx):
    """Create the labels of labels.LABELS that the repository does not have. The existing labels are read
    first; names are compared without case (GitHub's label names are case-insensitive); an existing label is
    never edited or deleted, also when its colour or description differs. Returns the missing names (in a dry
    run they are only printed as calls it would make)."""
    from .labels import COLOURS, LABELS, MEANINGS
    existing = {lb["name"].casefold() for lb in ctx.gh.list_labels()
                if isinstance(lb, dict) and isinstance(lb.get("name"), str)}
    missing = [name for name in LABELS if name.casefold() not in existing]
    for name in missing:
        ctx.gh.create_label(name, COLOURS[name], MEANINGS[name])
    ctx.say(event="labels", missing=missing, created=missing if ctx.gh.execute else [])
    return missing


# ---------------------------------------------------------------------------
# Command line

def _parser():
    p = argparse.ArgumentParser(prog="compat.py")
    sub = p.add_subparsers(dest="command")

    def gh_opts(sp):
        sp.add_argument("--execute", action="store_true", help="send requests to GitHub (otherwise a dry run)")
        sp.add_argument("--recorded", help="dry run: JSON file of recorded responses")
        sp.add_argument("--now", help="dry run only: the current time, YYYY-MM-DDTHH:MM:SSZ")
        sp.add_argument("--checkout", default=".", help="the base checkout (default: current directory)")
        sp.add_argument("--scratch", help="work directory (default: a new temporary directory)")

    sp = sub.add_parser("judge-pr")
    sp.add_argument("--number", type=int)
    sp.add_argument("--event-file", default=os.environ.get("GITHUB_EVENT_PATH"))
    sp.add_argument("--merge", action="store_true")
    gh_opts(sp)
    gh_opts(sub.add_parser("sweep"))
    sp = sub.add_parser("issue-to-pr")
    sp.add_argument("--event-file", default=os.environ.get("GITHUB_EVENT_PATH"))
    sp.add_argument("--manual", action="store_true",
                    help="take in the Issue whose number is in the environment variable COMPAT_ISSUE_NUMBER "
                         "(intake.yml started by hand) instead of the Issue of the event file")
    gh_opts(sp)
    gh_opts(sub.add_parser("publish"))
    sp = sub.add_parser("halt")
    sp.add_argument("--reason", default="owner-kill-switch", choices=["owner-kill-switch"])
    gh_opts(sp)
    sp = sub.add_parser("review-queue")
    sp.add_argument("--tree", default=".")
    sp.add_argument("--reviewed-tree", required=True)
    gh_opts(sp)
    sp = sub.add_parser("forms")
    sp.add_argument("--tree", default=".")
    g = sp.add_mutually_exclusive_group(required=True)
    g.add_argument("--write", action="store_true")
    g.add_argument("--check", action="store_true")
    sp = sub.add_parser("export-form-fields")
    sp.add_argument("--tree", default=".")
    sp.add_argument("--out")
    sp = sub.add_parser("site-keys")
    sp.add_argument("homepage")
    sp.add_argument("--tree", default=".")
    sp.add_argument("--strict", action="store_true",
                    help="one line per drift finding (drift-* codes, each with a fix), then 'strict: <n> finding(s)'; "
                         "exit 1 when there is any; also compares the bundled snapshot with this tree")
    sp.add_argument("--reviewed-tree", default=None,
                    help="with --strict: the owner-reviewed tree the bundled snapshot was built against (as for "
                         "'build'; default: the data tree itself). A snapshot built against another reviewed tree "
                         "is reported as drift-snapshot-reviewed-state")
    gh_opts(sub.add_parser("labels"))
    return p


class _Usage(Exception):
    pass


class RecordedTransport:
    """Read-only transport for dry runs: {"GET <path>?<sorted query>": [status, value]}."""

    def __init__(self, path):
        self.responses = read_json(path, {"max_file_bytes": 268435456, "max_depth": 64, "max_number_chars": 32})
        if not isinstance(self.responses, dict):
            # for example the file holds only null: one finding line naming the file (main), no traceback
            raise PolicyError([Finding(path, "", "schema-type")])
        self.calls = []

    def request(self, method, path, params=None, body=None):
        key = method + " " + path + ("?" + "&".join("%s=%s" % kv for kv in sorted((params or {}).items()))
                                     if params else "")
        self.calls.append(key)
        if method != "GET":
            raise ApiError(0, "recorded transport is read-only")
        if key not in self.responses:
            return 404, {"message": "Not Found"}
        status, value = self.responses[key]
        return status, value


def make_github(args, policy, out=None):
    """(GitHub or None, now). None: no responses were given for a dry run (nothing is contacted)."""
    repo = policy["automerge"]["repository"]["full_name"]
    if args.execute:
        if args.recorded or args.now:
            raise _Usage("--execute excludes --recorded and --now")
        if repo == "OWNER/REPO":
            raise CollectError("config-placeholder")
        if os.environ.get("GITHUB_REPOSITORY") != repo:
            raise CollectError("config-repository-mismatch")
        from .gh_http import HttpTransport    # the only network module; imported only here
        return GitHub(HttpTransport(), repo, execute=True, out=out), datetime.datetime.now(datetime.timezone.utc)
    now = parse_time(args.now) if args.now else datetime.datetime.now(datetime.timezone.utc)
    if not args.recorded:
        return None, now
    return GitHub(RecordedTransport(args.recorded), repo, execute=False, out=out), now


def _emit_codes(reasons, out):
    for c in reasons:
        out.write(Finding("", "", c).as_line() + "\n")


def main(argv, out=None):
    out = out if out is not None else sys.stdout
    try:
        args = _parser().parse_args(argv)
    except SystemExit as e:
        if e.code == 0:     # --help: argparse has printed the help
            return 0
        _emit_codes(["usage"], out)
        return 2
    try:
        return _run(args, out)
    except _Usage:
        _emit_codes(["usage"], out)
        return 2
    except PolicyError as e:
        for f in e.findings:
            out.write(f.as_line() + "\n")
        return 1
    except CollectError as e:
        _emit_codes([e.reason], out)
        return 1


def _run(args, out):
    from . import forms
    if args.command == "forms":
        files = forms.generated_files(forms.product_ids(args.tree), forms.page_ids(args.tree))
        if args.write:
            for rel, text in files.items():
                write_text(os.path.join(args.tree, *rel.split("/")), text)
            out.write(json.dumps({"written": sorted(files)}, sort_keys=True) + "\n")
            return 0
        diff = []
        for rel, text in files.items():
            p = os.path.join(args.tree, *rel.split("/"))
            cur = None
            if os.path.isfile(p):
                with open(p, encoding="utf-8", newline="") as fh:
                    cur = fh.read()
            if cur != text:
                diff.append(rel)
        out.write(json.dumps({"different": diff}, sort_keys=True) + "\n")
        return 1 if diff else 0
    if args.command == "export-form-fields":
        text = json.dumps(forms.form_fields_json(forms.product_ids(args.tree)), ensure_ascii=True, indent=2,
                          sort_keys=True) + "\n"
        if args.out:
            write_text(args.out, text)
        else:
            out.write(text)
        return 0
    if args.command == "site-keys":
        from ..site_keys import compare_command
        return compare_command(args.homepage, args.tree, out, args.strict, args.reviewed_tree)
    checkout = os.path.abspath(args.checkout)
    policy = load_base_policy(checkout)
    gh, now = make_github(args, policy, out)
    if args.execute:
        from .display import unicode_mismatch
        if unicode_mismatch() is not None:
            # judgments with other Unicode tables than the pinned Python may differ (display-unassigned,
            # display-format): a run that would act on GitHub stops before it sends anything
            raise CollectError("unicode-version-mismatch")
    if args.command == "review-queue":
        text = review_queue_text(args.tree, args.reviewed_tree)
        if gh is None:
            out.write(text)
            return 0
    if args.command == "labels":
        from .labels import LABELS, MEANINGS
        for name in LABELS:
            out.write("%s\t%s\n" % (name, MEANINGS[name]))
    if gh is None:
        out.write(json.dumps({"would": "connect", "command": args.command,
                              "repository": policy["automerge"]["repository"]["full_name"],
                              "note": "dry run without --recorded: nothing was contacted"}, sort_keys=True) + "\n")
        return 0
    scratch = args.scratch or tempfile.mkdtemp(prefix="compat-", dir=os.environ.get("RUNNER_TEMP") or None)
    ctx = Ctx(gh, checkout, policy, now, scratch, out)
    try:
        if args.command == "judge-pr":
            number = args.number
            if number is None:
                ev = read_event(args.event_file) if args.event_file else {}
                number = (ev.get("pull_request") or {}).get("number")
                if not isinstance(number, int) or isinstance(number, bool):
                    raise CollectError("event-bad")
            judge_pr(ctx, number, merge=args.merge)
        elif args.command == "sweep":
            sweep_command(ctx)
        elif args.command == "issue-to-pr" and args.manual:
            manual_intake(ctx, os.environ.get("COMPAT_ISSUE_NUMBER"))
        elif args.command == "issue-to-pr":
            if not args.event_file:
                raise CollectError("event-bad")
            issue_to_pr(ctx, read_event(args.event_file))
        elif args.command == "publish":
            publish(ctx)
        elif args.command == "halt":
            halt(ctx, args.reason)
        elif args.command == "review-queue":
            upsert_issue(ctx, "review-queue", "Review queue", text)
        elif args.command == "labels":
            ensure_labels(ctx)
    except DryRunStop:
        ctx.say(event="dry-run-stop", note="the next step needs the result of a call that a dry run does not send")
    except ApiError as e:
        # the failing request (status, method, path; never the token, a body or query values), then the code
        ctx.say(event="api-error", **e.log_fields())
        _emit_codes(["api-error"], out)
        return 1
    finally:
        if not args.scratch:
            shutil.rmtree(scratch, ignore_errors=True)
    return 0
