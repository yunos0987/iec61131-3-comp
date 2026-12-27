# Recorded GitHub REST responses (synthetic)

Every file here is hand-written to match the response shapes documented in
the GitHub REST API reference (pulls, pull files, users, issues, issue
comments, search, commits, git refs / commits / trees / blobs, compare,
merge). None of them was recorded from github.com: they are synthetic.
Logins are `example-user`, `example-other` and `github-actions[bot]`;
the repository is the placeholder `OWNER/REPO`.

`tests/fakegh.py` loads these templates, fills in numbers, logins and git
object ids for each test scenario, and serves them through the same
transport interface as the real HTTP client (`tools/compat/gh_http.py`).
The git objects (blobs, trees, commits, refs) are computed from the scenario
files, so the object ids are real git blob ids of those bytes, and the tree
ids are real git tree ids of their entries. `compare.json` has the
`merge_base_commit` (with its tree) that the judgment reads; the shape of its
fields follows a real answer of GitHub.
The fake does not rebuild a pull request's test merge commit
(`merge_commit_sha`) or `base.sha` after the default branch moves, as
GitHub does not always do so either (see `tests/fakegh.py`).

Some string fields hold hostile text on purpose (`title`, `body`, branch
names): the tests check that it never reaches a comment or a commit message.
