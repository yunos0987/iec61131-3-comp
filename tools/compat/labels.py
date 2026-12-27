"""Every label name the tools write or read, with a one-line meaning (compat.py labels; docs/operations.md
chapter 1). GitHub's Issue forms do not create a label that does not exist, so the owner creates the missing ones
once with "compat.py labels --execute" before the first Issue or pull request.

The names are defined where the tools use them: the status labels of a judgment in judge.LABEL_OF, the label of
the page-proposal form in forms.PAGE_LABEL; the others are the constants below (the label of the data forms and
the three Issues the automation keeps). tests/test_labels.py checks that no other label name is used in the tools
or the Issue forms, and that the table of docs/operations.md equals this list.
"""

from .forms import PAGE_LABEL
from .judge import LABEL_OF

SUBMISSION = "submission"                   # the data forms (forms.form_yaml) and the Issue route
AUTOMERGE_HALTED = "automerge-halted"       # automation.halt, collect.halted_issue_open
REVIEW_QUEUE = "review-queue"               # automation.publish, review-queue command
UNFAVOURABLE_LIMIT = "unfavourable-limit"   # automation._owner_limit_issue

MEANINGS = {
    LABEL_OF[("merge", None)]: "pull request judged merge; the merge job merges it",
    LABEL_OF[("hold", "temporary")]: "held for now (by a limit, or a draft pull request); judged again every hour",
    LABEL_OF[("hold", "retry")]: "held after a temporary failure; judged again every hour",
    LABEL_OF[("hold", "owner-review")]: "waits for the owner",
    LABEL_OF[("hold", "host-pending")]: "not given (rule 5 is not used)",
    LABEL_OF[("hold", "halted")]: "judged while automatic merging was halted; the owner removes it to re-judge",
    LABEL_OF[("reject", None)]: "rejected; a form Issue and its bot pull request are closed; a new push or new "
                                "Issue is judged again",
    SUBMISSION: "a data submission made with an Issue form",
    PAGE_LABEL: "a proposal or a question about a page, or a correction or removal request (not a data submission)",
    AUTOMERGE_HALTED: "while an Issue with this label is open, automatic merging is halted",
    REVIEW_QUEUE: "the Issue that lists the changes since the owner's last review",
    UNFAVOURABLE_LIMIT: "the Issue of a product whose unfavourable changes exceed the daily limit",
}

# Colour of a label created by "labels --execute" (six hex digits, as the labels API takes them)
COLOURS = {
    "merge-queued": "0e8a16", "hold-temporary": "fbca04", "hold-retry": "fbca04", "hold-owner-review": "d4c5f9",
    "hold-host-pending": "d4c5f9", "hold-halted": "b60205", "rejected": "e11d21", "submission": "c5def5",
    "page-proposal": "bfdadc", "automerge-halted": "b60205", "review-queue": "1d76db", "unfavourable-limit": "d93f0b",
}

LABELS = tuple(sorted(MEANINGS))
