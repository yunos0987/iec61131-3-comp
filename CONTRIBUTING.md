# Contributing / 投稿の手引き

English first, Japanese below. Judging rules (what `yes`, `partial` and `no` mean, what a `no`
needs, alternative names) are in [docs/judging.md](docs/judging.md).
This data belongs to the article [IEC 61131-3 ST言語](https://www.graviness.com/iec_61131-3/).

## English

The data is based on IEC 61131-3; where editions 3 and 4 differ, it follows edition 4. The elements of
edition 4 that edition 3 does not have are marked (80 rows).

### The two shortest ways

1. **One fact.** On the [support table](https://www.graviness.com/iec_61131-3/en/compat.html), open a row's
   details and follow its link: the form "Support status of an item" opens with the product and the item
   filled in. Choose the status, paste the address of the maker's page (or, for your own test, the version
   as the About box shows it, for example `V3.5.20.0`, and what you did; nothing for `experience`), tick the consent, submit.
2. **Many facts** of one product: the form "Several answers at once", one line per answer:
   `statements.if.elsif yes Chapter 4.2` (cells pasted from a
   spreadsheet work too). A line `source: https://... title` (or `source: title` for a document without an
   address) gives the source of the answers below it, so one submission can hold answers from many pages.
   Lines that cannot be taken are left out and named in the reply; the rest is taken.

### What you can change

| Data | Where | What happens after the checks pass |
|---|---|---|
| Support of one product for an item | `support/<product>/<area>.json` (`statements`) | merged automatically, marked unreviewed |
| Names, aliases, new versions of a product | `products/<product>.json` | merged automatically, marked unreviewed |
| A new product | `products/<new id>.json` (+ its `support/<new id>/`) | merged automatically, marked unreviewed |
| Items, rows, policy, schema, tools, tests, workflows, documents | `items/`, `spec/`, `policy/`, `schema/`, `tools/`, `tests/`, `.github/`, `docs/`, README | wait for the owner (`path-owner-review`) |

One submission may touch one product only (its product file and its `support/` files).

Two ways to submit:

1. **Issue forms** (no git needed): "Support status of an item", "Several answers at once", "Correct
   product information", "Add a product", "Propose an item", "Request a source host". The workflow turns a newly opened form Issue into a pull request. Editing the Issue later
   does nothing: open a new Issue instead. When a form Issue is rejected (the form cannot be read, or
   the bot's pull request is rejected by rule 1 or 2), the bot comments and closes the Issue (and its
   pull request); correct what the comment names and submit the form again as a new Issue. For an account
   with the open-submission limit (not a person's account, rule 9), a closed Issue does not count as an open
   submission; a reopened rejected Issue counts again, and the account's next submission is closed without
   merging while it is open. Closing the Issue
   yourself withdraws the submission. After such a
   withdrawal, the hourly run closes the pull request without merging (with a comment on the pull request
   and on the Issue, and it removes the status label) only while it is
   in a state that the run judges again: `merge-queued`, `hold-temporary` or `hold-retry`. Each run takes
   a limited number of these (at most 10 labelled `merge-queued` and at most 20 held ones, those judged
   longest ago first), so when many submissions are on hold, this can take several hours. In any other state
   (`hold-owner-review` and `hold-halted`, which every submission
   gets after its first judgment while automatic merging is switched off) the pull request stays open
   and the owner sees the closed Issue and closes it by hand. Only the Issue's author (or the owner)
   can withdraw this way; a pull request that is already merged stays merged.
2. **Pull request** against `main`. Run `python -I -B compat.py validate .` first (Python 3.12 or
   later; exit code 0 and no findings). For a pull request that changes data only (`support/`,
   `products/`) this is all. A pull request that changes anything else (items, `spec/`, tools, tests,
   schemas, policy, workflows, documents) also needs the unit tests:
   `python -I -B -m unittest discover -s tests -t .`.

A person's account (GitHub account type `User`) may have any number of open submissions of both ways and
any number of merges per day (rule 9). A new account is not held for its age, and changes that lower a
state, delete statements or replace a source are not held for that (rules 6, 7 and 9): the project trusts
its contributors, and every merge stays in the history and in the owner's review list. The limits of one
open submission and of 3 merges per day, the account age of 7 days and the limit of unfavourable changes
remain for other account types, such as the account of a GitHub App (type `Bot`). The owner's switches of
rule 7 other than the one of deleted statements (for example deleted files) hold every account's submission
while set to `hold`.

To propose a change to the text of the article pages themselves (an error, a disagreement with the
standard, a missing or superfluous description, splitting or moving sections, items of a support
table), use the form "Propose a change to the page text" (`page.yml`; the links on the pages fill
in the page id and the section key). It is not a data submission: no pull request is made and it
is not judged; it gets the label `page-proposal` and the owner edits the page by hand. Give clause
numbers or the names of the features as the source, and do not paste text of the standard beyond
such short identifiers.
To report a problem with an article page or ask a question about it, use the form "Problem or question
about an article page" (`article.yml`); it is not a data submission either, and the owner answers in the
Issue or edits the page.

### Item statements

An item (`items/<area>.json`) is one fine-grained feature or one implementation-dependent behaviour
of a section of the article pages. A statement says whether one product supports it:

```json
"types.integer.sint": {"status": "yes", "version_added": "V13", "src": [{"ref": "s1", "loc": "p. 112"}]}
```

- `status`: `yes`, `partial` (needs `notes`) or `no`. No statement means unknown; never write a
  statement to say "unknown".
- Items marked `restriction` ask whether the product rejects something the standard forbids:
  `yes` means it rejects it. `no` (the product accepts it) needs `notes` that say what happens instead,
  for example "accepted, the value is read" or "a warning only" (`status-no-without-notes`). Your answer
  is kept, but these items do not count: the state of a row comes from the other items of the row, the
  ✓◐✗? counts and the totals of a product leave them out, and the site does not show them in the tables.
- Behaviour items take `value` (one of the item's `choices`) and/or `notes` instead of `status`. In the
  forms a choice may also be written in the words that the site shows for it ("no fixed limit", 「上限なし」),
  and a status chosen for such an item is not used; in the files write the name (`no_fixed_limit`). When
  no choice fits, write `other` (when the item lists it; it is accepted without `notes`, and the maker's
  specification goes into `notes` when you know it), or leave `value` out and say it in `notes`. When
  the item lists `conforming` choices, the page marks a value outside that list as not conforming.
- An item with `choices` may give each choice a short label that says what it means for that item, in
  `choice_labels` (Japanese) and `choice_labels_en` (English), keyed by the choice; the page shows the label
  instead of the name. `other` is not labelled there (it is always "その他" / "other"), and a missing label is
  only a note of `validate` (`item-choice-label-missing`), so a proposed item without labels still passes.
  Give a label in both fields: a label in one language only is a note as well (`item-choice-label-one-language`).
- On an item with the choice `fixed_limit` (a limit the product sets), the number of the limit goes into
  `limit` (a whole number from 1; `{"value": "fixed_limit", "limit": 255, ...}`), in a line or the form's value
  field as `fixed_limit=255`. It is optional: `fixed_limit` alone says that there is a limit whose number you
  do not know. `limit` with another value is refused (`limit-without-fixed-limit`). An item marked
  `limit_range` (`operators.array_access.max_index_range`) asks for a range of two numbers: write `fixed_limit` and the
  range in `notes`; a number in `limit` is refused there (`limit-on-range-item`).
- `interface` (optional) is the declaration of a function or function block in the product, on the item of the
  function itself: `{"status": "yes", "interface": "len(str: string(255)): int", ...}`. Any form that shows the
  names and types will do; for a function block write the inputs, a semicolon, then the outputs:
  `ctu(cu: bool, reset: bool, pv: word; q: bool, cv: word)`. The page lists the declarations of the products under
  the table. It may be sent alone when the product has an answer to the item already. When the
  variants of the product differ, name them in `variants`; without it the interface counts for all that have an
  answer. A later answer without an interface keeps the ones that are there, for each variant its own. It is
  refused with `no` (`no-with-interface`).
- `version_added` / `version_removed` name versions of the product (`versions[].id`).
- `conditions` (firmware, setting, library, licence, target) are shown as notes.
- Texts must not contain URLs (`display-url-like`); links go into the sources. Titles and locations take
  names with dots as they are (`Tc2_Standard.lib`, `manual.pdf`). In `notes` and `method` a host name is
  refused too (`display-host-like`), and code such as `fb1.out := x;`, `myTon.ET` or `obj.Method()` looks
  like one: put it between backticks on one line. Texts take the letters of living scripts (also Korean,
  Cyrillic, Greek) and common signs (`µs`, `§`, `²`, `℃`); a refused character is named in the reply by its
  code point (for example `U+00A0`). In `notes`, `method` and the other texts of several
  lines, the text between a pair of backticks is not checked for host names and IPv4 addresses, and the
  word `http` alone is allowed there (`3.5.20.0`, `192.168.0.1:502` and `httpGet()` pass as code); the
  rest is checked in the same way as other texts. Between backticks, `://`, a `www.` prefix, `//` before a host name and
  `mailto:` are refused.
- Item ids and section keys can be renamed by the owner (recorded in `spec/renames.json`). A statement
  that uses an old id is refused with `ref-renamed-item` or `ref-split-item`, and the comment names the
  current id(s). A form that names an old id is changed to the current id when there is exactly one, and
  held with `form-item-split` when the item was split.

### Variants

A product has one or more variants (controller series, conversion target). A statement without
`variants` covers every variant. To give different answers, write an array of entries, each with
its own `variants`; two entries may not cover the same variant.

### Sources

Every entry cites at least one source in the file's `sources` map (`s1`, `s2`, ...):

- `vendor_statement` is any document that the maker of the product publishes: a manual, online help, a
  compliance list, a release note, an application note. `manual` is another name of the same kind: it is
  accepted, stored as written and counted as `vendor_statement`. Write `vendor_statement`.
- `vendor_statement` needs `url`, or `title` for a document without an address (see below). `url` is an
  https address as the browser shows it (a space is `%20`). Any host
  is accepted. `policy/source-hosts.json` lists the hosts (and path prefixes) whose addresses become
  links on the pages; an address on another host is stored and shown as text, and the published data
  marks it with `"url_linked": false`. To have a host shown as links, use the "Request a source host" form.
- A maker's document without an address (a printed manual, a help file installed with the tool) is a
  `vendor_statement` with `title` and no `url`, for example
  `{"type": "vendor_statement", "title": "Programming manual V2 (printed)"}`; the chapter or page goes into
  `loc` of each `src`. The page shows the title as text. A `vendor_statement` with neither `url` nor `title`
  is refused (`source-url-required`).
- `tested` (your own test) needs `version_tested` and `method`. `version_tested` is the version exactly as
  the product's About box shows it (letters, digits, dot, space, `_`, `+`, `-`; at most 24 characters); it
  needs no registration in `products/<product>.json`.
- `experience`: you know the answer from using the product. Nothing else is needed: no document, version or
  method, for example `{"type": "experience"}`. The page shows it as known from experience.
- Strength: `vendor_statement` > `tested` > `experience`.
- `version_added` and `version_removed` order things, so they must name a version of
  `products/<product>.json` (`ref-unknown-version`); on a product without versions they are refused with
  `version-not-registered`. Leave them out, or register the version first with the form "Correct product
  information" (new version id and its release date).

### Licence and your own words (CC0)

CC0 1.0 covers everything we wrote in this repository (`LICENSE`): the data (`items/`, `support/`,
`products/`, `spec/`), the code and checks (`compat.py`, `tools/`, `tests/`, `schema/`, `policy/`) and the
documents and forms (`docs/`, the README files, `CONTRIBUTING.md`, `SECURITY.md`, `.github/`).

By submitting you agree that your contribution is released under CC0 1.0, and you confirm that the text
(notes, titles, criteria) is in your own words and that you did not copy other people's documents: do
not copy manuals, web pages or the IEC standard. The forms ask for this consent and the workflow checks it.

### Correction or removal requests

Makers and anybody else can ask for a correction or the removal of data: open the Issue form "Propose a
change to the page text", write `compat` as the page id and choose the kind "Correction or removal request
(makers and others)". Name the product, the item or row, and what is wrong. The owner reads it and corrects
or removes the data by hand. The published data gives the address of this form, so that the site can link
to it.

### What is collected

- What: your GitHub account (its login name, which GitHub shows on your Issues and pull requests) and what
  you submit (the answers, sources, notes and the text of the form).
- Why: to judge and merge the submission, to count the limits of rule 9, and to answer you on the Issue or
  pull request.
- Public: the repository is public, so your Issues, pull requests and the merged data can be read by
  anybody. The automation writes only the number of the submission into commit messages and its comments,
  never your login name.
- Whose login is shown: a pull request made from a form is opened by the bot, so it shows the bot's
  account, not yours; your login is shown on your form Issue and on pull requests you open yourself.
- Removal: ask with the form above (kind "Correction or removal request"). The owner can edit or delete
  the answers and the comments of the automation, and can delete Issues. The owner cannot delete pull
  requests; the author shown on a pull request stays. If you delete your GitHub account, GitHub shows the
  author of your Issues, pull requests and comments as "ghost".

### Order of the products

Products are listed by their short name in alphabetical order; the order says nothing about support.

### Many answers at once

**Without git**: the form "Several answers at once" takes one product and one answer per line,
`<key> <answer> [location] [| note]`:

- key: an item id;
- answer: `yes`, `partial` or `no`; for a behaviour item one of its choices (its name or the words that
  the site shows for it), or `-` for no value (then a note is required); `partial` needs a note; on an item with the choice `fixed_limit` the number of the
  limit may follow: `fixed_limit=255` (`fixed_limit` alone when you do not know it);
- interface (optional): a line `<key> interface <declaration> [| location]` adds the declaration of a function or
  function block to the answer of the item, in this submission or given before, for example
  `stdfunc.len.len interface len(str: string(255)): int`;
- columns: a TAB (cells pasted from a spreadsheet: key, answer, location, note; more cells are ignored) or
  spaces (the words after the answer are the location, the text after `|` the note). Empty lines, lines
  that start with one `#` and lines without an answer are skipped.
- sources: the answers take the source of the form's source fields, unless a source line stands above them.
  A source line is `source: [address] [title] [| location]`: the address (starting with `https://`) and the
  title of a document, and, after `|`, the place in it for the answers below that have no location of their
  own (an answer's own location is the more specific one and holds for all its sources). The address ends at
  the first space: write a space in it as `%20`, and the title after the address. A source line whose address
  seems to go on after a space (the next word holds a `/` or ends in a document name such as `.pdf`, or the
  address has no file extension and a later word ends in one) is refused with the answers below it
  (`line-source-address-space`); a space in the middle of a name without an extension cannot be told from a
  title. A document without an address is given by its title alone; an address in the title is refused
  (`line-source-title-url-like`). The source line holds for the answers below it up to the next source line
  after an answer; source lines one after another give the answers below all of them (at most 8; a ninth is
  left out with `line-too-many-sources`). Empty lines, `#` lines and lines without an answer between two
  source lines do not separate them: the answers below get both sources. The source type is that of the form
  (with `tested` also its version and method). An address in an answer's location is left out with
  `line-source-in-location`, and a bare `fixed_limit` whose location starts with a number, `=`, `:` or `(` and
  a number (`fixed_limit 255`, `fixed_limit = 255`, `fixed_limit 1,024`) with `line-limit-in-location`, so
  that neither becomes the location by mistake.

Example with two pages of an online help, one printed manual and an answer with two sources:

```
source: https://www.example.com/help/if.html Online help: IF
statements.if.if yes
statements.if.elsif yes
source: https://www.example.com/help/string.html Online help: STRING
types.string.string_max_length fixed_limit=255 Length
source: Programming manual V2 (printed) | p. 120
source: Release notes V2.1 | chapter 3
types.enum.max_values no_fixed_limit
```

The intake makes one pull request with every line it can take (one submission). A line that it cannot take
(an unknown key, a wrong answer, a `partial` without a note, a second line for the same item, a text the checks refuse, a source line whose address or title the checks refuse:
then the answers below it) is left out, and the reply names it by its line number with the reason code and
what to send instead; only when no line can be taken is the form refused (`form-no-usable-line`). The answers
field takes at most 60000 characters (measured: about 2,500 lines such as `statements.if.elsif yes`, or
about 180 whole rows of the TSV template below), and one submission at
most 2500 answers (`max_statements_per_submission`). Longer text is refused with `form-lines-too-long`: send
the lines in two or more forms (a person's account may have all of them open at the same time; repeat the
source lines that the answers of each form need), or paste only the first four columns of the template rows.

**With a clone** (Python 3.12 or later):

1. Write a template for the product, for all items or a part (`--area <area>`, `--page <page id>` or
   `--items <file of item ids>`, each repeatable or combined):
   `python -I -B compat.py template --tree . --product <product> --out <folder> --page oo`.
   You get one file per area (`<area>.json`) with an unanswered placeholder for each item (feature items
   `{"status": null, "src": []}`, behaviour items `{"value": null, "src": []}`), and `items.tsv`, the list of the items with their titles and criteria in both languages.
   When `support/<product>/<area>.json` already exists, the template of that area starts from it: the
   existing answers and sources stay as they are, and only the items without an answer get a placeholder.
2. Fill in the items you can answer: give the status (or value), add your sources to the file's `sources`
   map and cite them in `src`. Unanswered placeholders may stay: `validate` and the judgment skip exactly
   those two forms. An answer without a source (`src` still `[]`) is refused with
   `statement-source-missing`. Copy the `.json` files to `support/<product>/` (not `items.tsv`).
3. Check the result: `python -I -B compat.py validate .` (exit code 0 and no findings).
4. Push a branch and open a pull request against `main`.

With `--tsv` the template is one tab-separated file `answers.tsv` whose first four columns are those of
the form (key, answer, location, note), followed by the item's kind, choices, titles and criteria. Fill the
answer column in a spreadsheet, then paste the rows into the form, or turn them into the files with
`python -I -B compat.py from-tsv --tree . --product <product> --file answers.tsv --out <new folder>
--source-type vendor_statement --url <address>` (`--title`, and `--version-tested` and `--method` for
`tested`). `from-tsv` also takes a plain text file of answer lines as in the form (`--file answers.txt`,
with source lines too; then `--url` and `--title` are the source of the lines above the first source line).
It prints the left-out lines with what to do, `taken N, left out M, skipped K` and the written files, ends
with `left out M lines: listed above ...` when it left lines out, and writes the `.json` files to copy to
`support/<product>/`.

A complete file, `support/example-tool/types.json` (`example-tool` stands for your product id, and
`V2.1` is the version the tester's About box showed):

```json
{
  "product": "example-tool",
  "area": "types",
  "sources": {
    "s1": {"type": "vendor_statement", "url": "https://www.example.com/manual/data-types.html", "title": "Programming manual, data types"},
    "s2": {"type": "tested", "version_tested": "V2.1", "method": "Declared `x : sint := -128;` and `y : lint;` in a function block and compiled it. Assigning 30 characters to `s : string[24];` kept the first 24."}
  },
  "statements": {
    "types.integer.sint": {"status": "yes", "src": [{"ref": "s1", "loc": "Integer types"}]},
    "types.integer.lint": {"status": "partial", "notes": "Accepted in programs only. In a function block, `value : lint;` is refused, and `inst.value` cannot be read.", "src": [{"ref": "s2"}]},
    "types.string.assign_too_long": {"status": "no", "notes": "Keeps the first 24 characters without an error.", "src": [{"ref": "s2"}]}
  }
}
```

Limits per pull request (`policy/automerge.json`): one product only (its product file and its
`support/` files); at most 40 changed files (`max_changed_files`); at most 2500 changed statements
(`max_statements_per_submission`). Each file is at most 1048576 bytes (`policy/limits.json`,
`json.max_file_bytes`). More than that: split it into several pull requests (a person's account may open
them all at once). Three limits apply only to accounts other than a person's (GitHub account type `User`,
listed in `unlimited_account_types`), such as a GitHub App's account: at most 1 open pull request at a
time, besides 1 open form submission (`max_open_per_author`, counted for each of the two ways);
3 merges per UTC day (`max_merges_per_author_per_day`), which is for form submissions only: it does not apply to
such a pull request, and its merge does not count toward it; and at most 20 unfavourable changes per
product per UTC day (`max_unfavourable_per_product_per_day`; a single submission above it waits for the
owner, rule 9).

### For makers and their staff

Makers and their staff are welcome to fill in and correct the entries of their own products. The same
rules and checks apply to every contributor.

- Every document that you publish (manual, online help, compliance list, release note, application note)
  is cited as `vendor_statement` with its `url`. Any host is accepted; to have the addresses of your
  documentation host shown as links, ask with the form "Request a source host". A test that you ran
  yourself is `tested`, with `version_tested` (as the About box shows it) and `method`. A document without
  an address (a printed manual, a help file installed with the tool) is cited by its title.
- A person's account may send any number of pull requests and form submissions, open at the same time,
  has no daily merge limit and no limit of unfavourable changes, and is not held for the age of the
  account (rule 9). An account of another type (for example a GitHub App, type `Bot`) keeps those limits:
  one open pull request and one open form submission at a time, for form submissions 3 merges per day, 20
  unfavourable changes per product per day, and an account age of 7 days.
- The strength of the source types (`vendor_statement` > `tested` > `experience`) matters when a change
  lowers a state, or replaces a source, and is backed by a weaker source type: the owner's review list
  names it as a weaker-source change (and, for an account other than a person's, it is held while
  `unfavourable_weaker_source` is `hold`, rule 6). The strength does not decide which answer the page shows.
- What you enter is data from a contributor, not an official statement of your company (see the
  README); you speak for yourself.
- In `method`, a short message that the tool printed in your test may be quoted as what the tool said
  (docs/judging.md, Words).

### What merges automatically and what waits

The rules are applied in a fixed order; the first that applies decides:

1. Rejected: not against `main`; a path outside the allowed classes; renamed, copied or mode-changed
   files; symlinks, submodules; too many files; more than one product; a denylisted contributor.
   A draft pull request that passes these checks and changes only paths that merge automatically is
   then held for now (`hold-temporary`, `pull-draft`), because GitHub does not merge drafts: mark it
   as ready for review. The hourly run (or a new push) judges it again. A draft that changes other
   paths is judged by the rules below (for example it waits for the owner, rule 4).
2. Rejected: JSON or validation errors (fix and push again). A pull request that the bot made from a
   form Issue and that rules 1 or 2 reject is closed by the bot together with its Issue (nobody can push
   to the bot's branch): correct the answers and submit the form again as a new Issue.
3. Held while automatic merging is halted (label `hold-halted`): switched off with `enabled` false in
   `policy/automerge.json` (`halted-switch`), or stopped by the owner (`halted-issue`,
   `halted-label`). While it is switched off, only
   the first checks of rule 1 (target branch, denylist, number of files) run before the hold; the files are
   not checked yet. After it is switched on, the owner removes `hold-halted` and the submission is judged
   again by all rules.
4. Held for the owner: items, spec, policy, schema, tools, tests, workflows, documents.
5. (Not in use: an address whose host is not in `policy/source-hosts.json` is accepted and shown as
   text, so nothing waits for a host to be listed. The code `host-pending` is not given.)
6. A change that lowers a support state or replaces a source and is backed by a weaker source type
   (including deleting a well-sourced statement) is merged automatically. From an account other than a
   person's (rule 9) it counts toward the per-product limit of unfavourable changes, and it is held for
   the owner (`unfavourable-weaker-source`) only when the owner sets `unfavourable_weaker_source` to
   `hold`. From a person's account it is never held for this; the review list names it.
7. Large changes of an existing product are merged automatically: more than 5 deleted statements,
   deleted files (also the product file together with its `support/` files), removed or renamed
   versions, changes of `url`, `variants` or
   `default_variant`. Each has a switch in `policy/automerge.json` `product_changes`; set to `hold`, it
   waits for the owner with its reason code (`statements-deleted`, `file-deleted`, `version-removed`,
   `product-url-changed`, `product-variants-changed`). The switch of deleted statements
   (`statements-deleted`) does not apply to a person's account (rule 9); the review list names the
   deletion. Other product changes that no rule names
   (for example `based_on`) wait for the owner (rule 12).
8. Held for the owner: the published files cannot be built from the result (for example too large).
9. Held for now (re-judged every hour): 1 new product per UTC day (every account type), and, for
   accounts other than a person's: accounts younger than 7 days,
   3 merges per person per UTC day of form submissions (a pull request that a person opens is outside this
   limit and does not count toward it), more than 20 unfavourable changes per product per
   UTC day (today's total plus this submission). A submission that alone
   exceeds a daily limit waits for the owner instead (`submission-exceeds-daily-limit`). The counts
   of the day include only merges made by the automation; the unfavourable changes of a person's merges
   are counted too.
   The account age, the limit of 3 merges per day, the limit of unfavourable changes and the limit of
   open submissions below do not apply to a person's
   account, GitHub account type `User` (`unlimited_account_types` of `policy/automerge.json`); they
   apply to accounts of other types, such as a GitHub App's account (type `Bot`). The account type is the
   one GitHub reports for the contributor (for a form submission, the author of the Issue); an account
   whose type could not be read is treated as an account of another type.
   For those accounts, one open submission of each kind (`author-open-limit`): form submissions (the person's
   open Issues, and the pull requests the bot opened from that person's Issues while they are open) and the
   pull requests the person opened are counted separately, so one of each may be open at the same time. A
   later submission while the same person has an older open one of the same kind (the oldest is never
   affected by this rule) is closed without merging. The bot first reads the older one directly; its comment names it, and for a form Issue the
   Issue is closed together with its pull request. Submit again when the older one is merged or closed,
   or close it first. When the bot cannot confirm that the older one is still open, the later one is
   held for now instead and judged again every hour.
10. Held and retried every hour: API errors, GitHub has not computed yet whether the pull request
    can be merged, and `base-conflict`. The bot judges the current `main` with your changes applied
    (your changes are what differs between the commit your branch starts from and your last commit).
    When `main` has changed, added or removed one of the files you change since your branch started
    (also other lines of the same file, which git itself would merge), has removed or moved a directory
    in which you add or change a file, or GitHub reports that your pull request cannot be merged, it is
    held with `base-conflict`: merge `main` into your branch or rebase it onto `main`, and push. An
    Issue of the form "Support status of an item" or "Several answers at once" normally needs nothing from you: its branch belongs to the bot, and the hourly run applies your submission
    again on the current `main` and judges it again at once (the comment then says so). When that
    judgment is merge, the same run merges it if it was already waiting for the merge (label
    `merge-queued`) when the run started; otherwise the run labels it `merge-queued` and the run it
    starts right after merges it. If GitHub refuses that merge,
    the next hourly run tries again. Only when the comment
    also names `base-conflict-same-statement` (a submission merged first changed the same statement)
    look at the current page; if your change is still needed, close the Issue and, once the bot has
    closed its pull request, submit the form again. The other forms (product information, new product,
    item, source host), and a "Several answers at once" submission with a row that cites two or more
    sources, are not applied again: close the Issue and submit again in the same way. (An answer line and
    an interface line of one item with different locations also cite two sources.) The
    bot closes the pull request in a later hourly run;
    when many submissions are on hold, this can take several hours. When one of the checks of the
    re-application fails (`reapply-check-failed`), the owner looks at it.
11. Merged: checked `support/` changes, product names, aliases, added versions, new products, and the
    changes of rules 6 and 7 while their switches are on `auto` (from a person's account, the changes of
    rule 6 and the deleted statements of rule 7 also while their switches are on `hold`).
12. Anything else waits for the owner.

An "unfavourable change" lowers the effective state of an item or row for some variant (for example
`yes` to `partial`, a new `version_removed`, narrowing `variants`), or removes or replaces a source
that a remaining statement used. Unfavourable changes as such hold nothing that a person's account sends
(rules 6, 7 and 9); the switches in `product_changes` of `policy/automerge.json` other than
`statements_deleted` (for example `file_deleted`, `version_removed`, `variants_changed`) hold a
submission from any account while set to `hold`, even when its change is also unfavourable. Every merge is marked
unreviewed until the owner reviews it; the owner's review list names weaker-source changes and every large
change of rule 7, and the owner may revert them.

The bot answers with one comment per submission, edited in place. It lists only reason codes, data
locations, line numbers (form "Several answers at once"), ids that the repository itself holds, and a
refused character as its code point (`U+0009`) or the address marker found (`http`, `www.`, `://`), never
the submitted text.

### Reason codes

| Code | Meaning |
|---|---|
| `json-too-large` | file is larger than limits.json json.max_file_bytes |
| `json-bom` | file starts with a byte order mark |
| `json-not-utf8` | file is not valid UTF-8 |
| `json-too-deep` | nesting deeper than limits.json json.max_depth |
| `json-syntax` | JSON syntax error |
| `json-duplicate-key` | an object has the same key twice |
| `json-nan` | NaN, Infinity or -Infinity literal |
| `json-number-too-long` | a number literal is longer than limits.json json.max_number_chars |
| `json-number-range` | a number literal overflows to infinity |
| `json-lone-surrogate` | a string or key contains an unpaired surrogate code point |
| `schema-missing` | a required schema file is missing |
| `schema-unknown-keyword` | a schema uses a keyword the validator does not implement |
| `schema-untyped-string` | a string schema has no display type, enum, const, pattern or format |
| `schema-object-open` | an object schema does not state additionalProperties |
| `schema-free-map-without-key-pattern` | a map schema has no propertyNames pattern |
| `schema-one-of-ambiguous` | oneOf branches must each have a distinct single type |
| `schema-pattern-unanchored` | a pattern does not start with ^ and end with $ |
| `schema-bad-ref` | a $ref does not resolve or has sibling keywords |
| `schema-unknown-format` | unknown format value |
| `schema-unknown-display-type` | display names a type that limits.json does not define |
| `schema-bad-keyword-value` | a keyword has a value of the wrong kind |
| `schema-type` | wrong JSON type |
| `schema-required` | a required property is missing |
| `schema-additional-property` | a property that the schema does not allow |
| `schema-property-name` | a map key does not match its pattern |
| `schema-enum` | value is not one of the allowed values |
| `schema-const` | value differs from the required constant |
| `schema-pattern` | string does not match its pattern |
| `schema-min-length` | string is too short |
| `schema-max-length` | string is too long |
| `schema-minimum` | number is too small |
| `schema-maximum` | number is too large |
| `schema-min-items` | array has too few items |
| `schema-max-items` | array has too many items |
| `schema-unique-items` | array items are not unique |
| `schema-min-properties` | object has too few properties |
| `schema-max-properties` | object has too many properties |
| `display-control` | control character (the hint names it, for example U+0009 for a TAB): write a space instead; a line break is allowed only in notes, method and criteria (the forms turn a TAB or line break of a one-line answer into a space by themselves) |
| `display-bidi` | bidirectional control character (the hint names it as U+XXXX): delete it; it can disguise text |
| `display-zero-width` | zero-width or invisible character (the hint names it as U+XXXX): delete it; it can disguise text |
| `display-format` | other invisible format character (the hint names it as U+XXXX): delete it |
| `display-private-use` | private use character (the hint names it as U+XXXX): write the sign in words instead |
| `display-unassigned` | unassigned code point (the hint names it as U+XXXX): delete it |
| `display-not-nfc` | string is not in Unicode NFC: type the accented letters again, or paste the text as plain text |
| `display-empty` | empty string: write the text, or leave the field out |
| `display-whitespace` | leading or trailing whitespace: delete the spaces or line breaks at the start and end |
| `display-too-long` | string longer than its display type allows: shorten it (the forms state the limit of each field) |
| `display-charset` | character outside the charset of the display type (the hint names it as U+XXXX): ids, versions and values take ASCII only; texts take letters of living scripts and common signs, but not, for example, the no-break space U+00A0 (write a space) or emoji (write words) |
| `display-url-like` | text contains http, www. or :// (the hint names which); between backticks: ://, a www. prefix, // before a host name or mailto:. Put an address in the source URL field, and reword other text (the word http in any case is refused, also inside HTTPS) |
| `display-host-like` | text contains a sequence that looks like a host name or IP address; in notes, method and other texts of several lines, put code such as `fb1.out` between backticks (also a version such as `3.5.20.0`); titles and locations take it as it is |
| `url-too-long` | URL longer than limits.json url.max_length (300 characters): leave out the part after # or cite the page that contains the section |
| `url-non-ascii` | URL contains a non-ASCII character: send the address as the browser copies it (letters such as ä written as %C3%A4) |
| `url-whitespace` | URL contains a space or control character: write each space as %20 (copy the address from the address bar of the browser) |
| `url-backslash` | URL contains a backslash: write / instead |
| `url-scheme` | scheme is not https: send the https address of the page (most vendor pages have one) |
| `url-not-canonical` | URL differs from its canonical form: write the host in lower case, %xx with upper-case letters (%2F, not %2f), no %xx for letters and digits, no empty ? or # at the end, no /./ or /../ in the path |
| `url-userinfo` | URL contains user information (name@ before the host): leave it out |
| `url-port` | URL contains a port (:443 or similar after the host): leave it out |
| `url-host-invalid` | host is empty, an IP address or malformed: send the address with the host name of the vendor's site |
| `url-encoded-slash` | URL contains an encoded slash or backslash (%2F or %5C): write / instead |
| `url-query` | the query (after ?) is not listed for this host: the address is accepted and shown as text, not as a link (not a refusal; the owner can list the host so that it becomes a link) |
| `url-host-not-listed` | the host is not listed for this product in policy/source-hosts.json: the address is accepted and shown as text, not as a link (not a refusal; the owner can list the host so that it becomes a link) |
| `url-path-prefix` | the path does not start with a listed prefix for this host: the address is accepted and shown as text, not as a link (not a refusal) |
| `tree-missing-file` | a required data file is missing |
| `tree-unexpected-file` | a file or directory that the layout does not allow (support/<product>/ holds only <area>.json and _rows.json: keep the list items.tsv and answers.tsv of template outside it) |
| `tree-not-regular-file` | a symlink or other non-regular file |
| `policy-missing` | a required policy file is missing |
| `id-duplicate` | the same id appears twice |
| `mirror-self` | mirror_of names the row itself |
| `limits-unknown-charset` | a display type in limits.json names a charset that is not defined |
| `area-file-mismatch` | area field differs from the file name |
| `product-file-mismatch` | product id differs from the file name |
| `support-product-mismatch` | product field differs from the support directory name |
| `ref-unknown-row` | reference to a row that does not exist |
| `ref-unknown-item` | statement for an item that does not exist |
| `ref-unknown-area` | support file for an area that does not exist |
| `ref-unknown-product` | reference to a product that does not exist |
| `ref-unknown-variant` | reference to a variant the product does not define |
| `ref-unknown-version` | version_added or version_removed names a version the product does not define: write one of the version ids of products/<product>.json exactly, or leave the field empty |
| `ref-unknown-source` | src refers to a source key that the file does not define |
| `aspect-required` | reference to a row with aspects lacks an aspect |
| `aspect-unknown` | aspect is not one of the aspects of the row |
| `behavior-has-rows` | a behavior item refers to rows |
| `feature-rows-not-mirror-group` | a feature item refers to rows that are not one mirror group |
| `item-criterion-required` | a feature item lacks criterion or criterion_en |
| `item-choices-on-feature` | choices are only allowed on behavior items |
| `item-conforming-on-feature` | conforming is only allowed on behavior items |
| `item-conforming-not-a-choice` | an entry of conforming is not one of the item's choices (or the item has no choices) |
| `item-conforming-basis` | an item with conforming must have basis standard (the standard constrains its value) |
| `item-choice-label-not-a-choice` | a key of choice_labels or choice_labels_en is not one of the item's choices, or it is other (the build gives other a fixed label) |
| `item-choice-label-missing` | [note] a choice other than other has no label in choice_labels or choice_labels_en (the pointer names the field and the choice); the site shows the choice name instead: add a short label |
| `item-choice-label-one-language` | [note] a name has a label in choice_labels or in choice_labels_en but not in both (the pointer names the field that has it and the name), so the pages of the other language have no label of their own for it: add the label in the other language |
| `item-restriction-on-behavior` | restriction is only allowed on feature items |
| `item-limit-range-without-fixed-limit` | limit_range is only allowed on an item with the choice fixed_limit |
| `rename-conflict` | renamed_from names a current item or an id claimed twice |
| `rename-history-conflict` | an item uses an id that spec/renames.json records as an old id, or that file records the same old id or key twice |
| `rename-history-cycle` | spec/renames.json renames an id or key back to one it was renamed from |
| `ref-renamed-item` | statement or exception for an item id that was renamed; the comment names the current id (use it) |
| `ref-split-item` | statement or exception for an item id that was split; the comment names the current ids (state each one) |
| `ref-renamed-section` | an item uses a section key that was renamed; the comment names the current key |
| `ref-unknown-page` | an item names a page id that spec/pages.json does not list |
| `item-id-section-prefix` | an item id does not start with its section key followed by a dot |
| `statement-duplicate` | two statements for the same item or row in one product |
| `statement-wrong-area` | a statement is in the file of another area than its item's: move it to the file that the comment names (support/<product>/<area of the item>.json) |
| `status-required` | a statement on a feature item or row lacks status |
| `status-on-behavior` | a statement on a behavior item has status |
| `value-on-feature` | a statement on a feature item has value |
| `value-not-in-choices` | value is not one of the choices of the item: use one of them; when none fits, write other (when the item lists it) or leave value out, and say it in notes |
| `behavior-statement-empty` | a behavior statement has neither value nor notes |
| `variant-overlap` | two entries of one statement cover the same variant |
| `yes-with-alt-name` | status yes together with alt_name (alternative names are partial; on an item whose criterion says "in the product's syntax" another spelling is yes and needs no alt_name) |
| `no-with-interface` | status no together with an interface: the interface is the declaration of a function or function block that the product has, so leave it out, or choose yes or partial |
| `partial-without-notes` | status partial without notes |
| `status-no-without-notes` | status no without notes on an item marked restriction: say in notes what the product does instead (for example it accepts the construct, or warns only) |
| `version-dates-not-monotonic` | version dates are not in non-decreasing order |
| `version-range-invalid` | version_removed is not later than version_added |
| `version-not-registered` | the product has no registered version yet: version_added and version_removed must name a registered version, so leave them empty, or register one with the product form (Correct product information) first (version_tested needs no registration) |
| `source-url-required` | vendor_statement sources (also under the other name manual) need url, or title for a document without an address (a manual, chapter or page is given by the title and the location) |
| `limit-without-fixed-limit` | limit (the number of a limit) is only for an entry with value fixed_limit: write value fixed_limit, or leave limit out |
| `limit-on-range-item` | this item asks for a range of two numbers (marked limit_range): write fixed_limit alone and the range in notes, and leave the number (limit) out |
| `statement-source-missing` | a statement has an answer (status, value or notes) but src is []: name the source in src, for example [{"ref": "s1"}], or set the answer back to null to leave the placeholder unanswered (an unanswered placeholder is exactly {"status": null, "src": []} or {"value": null, "src": []}) |
| `source-tested-incomplete` | tested sources need version_tested (the version as the product's About box shows it) and method (what you wrote and what the tool said) |
| `demo-product-outside-tests` | a product id starting with demo- outside the tests directory |
| `base-not-main` | [row 1, reject] the pull request does not target the default branch |
| `author-denylisted` | [row 1, reject] the contributor is listed in policy/denylist.json |
| `too-many-files` | [row 1, reject] more changed files than limits.max_changed_files |
| `files-list-incomplete` | [row 1, reject] the changed-file list does not match the changed_files count |
| `file-status` | [row 1, reject] a file is renamed, copied or changed in mode (only added, modified, removed) |
| `path-not-allowed` | [row 1, reject] a path or extension that no path class of policy/automerge.json allows |
| `path-case-collision` | [row 1, reject] a path differs from another path of the tree only in letter case |
| `file-mode` | [row 1, reject] a file is a symlink, a submodule or executable (only mode 100644) |
| `file-too-large` | [row 1, reject] a file is larger than limits.json json.max_file_bytes |
| `multiple-products` | [row 1, reject] the submission touches more than one product |
| `pull-draft` | [after row 1, hold temporary] the pull request is a draft, and GitHub does not merge drafts: mark it as ready for review; the next hourly run (or a new push) judges it again |
| `merge-conflict` | [row 2, reject] the pull request cannot be merged into the default branch (not given by the automation's judgments, which hold this case with base-conflict) |
| `too-many-statements` | [row 2, reject] more changed statements than limits.max_statements_per_submission |
| `halted-switch` | [row 3, hold halted] automatic merging is switched off (policy/automerge.json enabled is false); once it is switched on, the owner removes hold-halted to have the submission judged again |
| `halted-issue` | [row 3, hold halted] an open Issue labelled automerge-halted exists |
| `halted-label` | [row 3, hold halted] the submission carries hold-halted; the owner removes it to re-judge |
| `path-owner-review` | [row 4, hold owner-review] a path whose class waits for the owner |
| `host-pending` | [row 5, not given] a source host is not in policy/source-hosts.json; such an address is accepted and shown as text |
| `unfavourable-weaker-source` | [row 6, hold owner-review] the contributor's account, of a type other than a person's account (User), made an unfavourable change backed by a weaker source type while unfavourable_weaker_source is hold |
| `statements-deleted` | [row 7, hold owner-review] the contributor's account, of a type other than a person's account (User), deleted more statements than limits.max_deleted_statements while product_changes.statements_deleted is hold |
| `file-deleted` | [row 7, hold owner-review] a data file of an existing product is deleted while product_changes.file_deleted is hold |
| `version-removed` | [row 7, hold owner-review] a version of an existing product is removed or renamed while product_changes.version_removed is hold |
| `product-url-changed` | [row 7, hold owner-review] the url of an existing product changed while product_changes.url_changed is hold |
| `product-variants-changed` | [row 7, hold owner-review] variants or default_variant of an existing product changed while product_changes.variants_changed is hold |
| `product-name-changed` | [row 7, hold owner-review] vendor, name, short_name or st_name changed while the switch is hold |
| `product-aliases-changed` | [row 7, hold owner-review] aliases changed while the switch is hold |
| `product-versions-added` | [row 7, hold owner-review] versions added while the switch is hold |
| `new-product-hold` | [row 7, hold owner-review] a new product while the switch is hold |
| `build-failed` | [row 8, hold owner-review] the build of the merge result fails (for example output too large) |
| `author-too-new` | [row 9, hold temporary] the contributor's account, of a type other than a person's account (User), is younger than limits.min_account_age_days |
| `author-open-limit` | [row 9] the contributor's account, of a type other than a person's account (User), has an older open submission of the same kind (form submissions and pull requests that the person opens are counted separately; max_open_per_author of policy/automerge.json applies to each). When the automation confirms that it is still open, this submission is closed without merging (submit again when the older one is merged or closed, or after closing it); otherwise it is held (hold temporary) and judged again every hour |
| `author-daily-limit` | [row 9, hold temporary] the contributor's account, of a type other than a person's account (User), reached the merges of this UTC day (form submissions only: a pull request that a person opens is outside this limit) |
| `unfavourable-daily-limit` | [row 9, hold temporary] the contributor's account, of a type other than a person's account (User): this product's unfavourable changes today plus this submission exceed the limit |
| `new-product-daily-limit` | [row 9, hold temporary] the new products of this UTC day reached the limit |
| `submission-exceeds-daily-limit` | [row 9, hold owner-review] this submission alone exceeds a daily limit (for example, from an account of a type other than a person's account (User), more unfavourable changes for one product than the per-product limit); waiting would never let it merge, so the owner decides (split it into smaller submissions to have it merged automatically) |
| `day-count-incomplete` | [row 10, hold retry] the counts of the day are not complete (too many commits today, or an automatic merge that could not be confirmed or read) |
| `open-count-incomplete` | [row 10, hold retry] a search of the contributor's own Issues and pull requests reached its result cap or was reported incomplete |
| `api-error` | [row 10, hold retry] a GitHub API call failed or was rate limited |
| `validator-exception` | [row 10, hold retry] the validator or the build raised an exception |
| `merge-pending` | [row 10, hold retry] GitHub has not computed yet whether the pull request can be merged (also after reading the pull request again 3 times, 3 seconds apart) |
| `pull-changed` | [row 10, hold retry] the head commit or the target branch of the pull request changed while it was being judged; the new state is judged again |
| `base-conflict` | [row 10, hold retry] since the commit your branch starts from, the default branch changed, added or removed a file that this pull request changes (also when git could merge the two edits), removed or moved a directory in which this pull request adds or changes a file, or GitHub reports that the pull request cannot be merged. Update your branch: merge the default branch into it or rebase it onto the default branch, and push. A submission made with the form "Support status of an item" or "Several answers at once" normally needs nothing from you: the hourly run applies it again on the current data and judges it again at once; when that judgment is merge, it is merged in that run or by the run that this run starts right after (if GitHub refuses that merge, the next hourly run tries again); submit again only when the comment also names base-conflict-same-statement. A submission made with another Issue form, or a "Several answers at once" submission with a row that cites two or more sources, is not applied again: close the Issue and, once the bot has closed its pull request, submit the form again. Until then the hourly run judges it again and holds it |
| `base-conflict-same-statement` | [row 10, hold retry] this submission, made with an Issue form, changes a statement that another submission, merged first, changed too, so it is not applied again automatically. Look at the current page; if your change is still needed, close the Issue and, once the bot has closed its pull request, submit the form again |
| `reapply-check-failed` | [row 10, hold retry] the automation could not apply this Issue-form submission again on the current default branch because one of its own checks failed (log event reapply-check-failed); nothing was written, and the owner looks at it |
| `files-mismatch` | [row 10, hold retry] the changed-file list of the pull request does not name exactly the paths that differ between its head and the commit its branch starts from; nothing was merged, and the hourly run judges it again |
| `base-moved` | [row 10, hold retry] the default branch moved between the judgment and the merge, also after 2 new judgments in the same run; nothing was merged, and the next hourly run judges it again |
| `tree-truncated` | [row 10, hold retry] a tree listing (default branch, pull request head or merge base) was truncated or does not match its tree id |
| `base-invalid` | [row 10, hold retry] the tree of the default branch does not validate |
| `policy-changed` | [row 10, hold retry] the policy on the default branch differs from the checked-out policy |
| `merge-refused-not-mergeable` | [row 10, hold retry] GitHub refused the merge because the pull request cannot be merged at the moment (answer 405); nothing was merged, and the next hourly run judges it again |
| `merge-refused-head-moved` | [row 10, hold retry] GitHub refused the merge because the pull request got a new commit after it was judged (answer 409); nothing was merged, and the next hourly run judges the new commit |
| `merge-refused-invalid` | [row 10, hold retry] GitHub refused the merge request as invalid (answer 422); nothing was merged, and the next hourly run judges it again |
| `author-unknown` | [hold owner-review] the contributor of a bot-created pull request cannot be resolved from its Issue |
| `change-unclassified` | [row 12, hold owner-review] a change that no rule merges automatically |
| `merge-queued` | the judgment is merge; the merge runs in the merge job (label merge-queued) |
| `form-unknown` | the Issue body does not match the heading sequence of any form |
| `form-heading-in-value` | an answer contains a heading line |
| `form-unexpected-text` | text before the first heading of the form |
| `form-required-missing` | a required answer is empty |
| `form-bad-choice` | a dropdown answer is not one of its options |
| `form-value-multiline` | a choice (dropdown) answer contains a line break: choose one option (a line break in a one-line text answer is taken as a space) |
| `form-value-too-long` | an answer is longer than the form allows |
| `form-consent-missing` | the CC0 and own-words consent is not ticked |
| `form-bad-value` | an answer does not have the required form (id, date, number, URL) |
| `form-unknown-product` | the product id does not exist |
| `form-unknown-item` | the item id does not exist |
| `form-unknown-area` | no items file exists for the first segment of the item id |
| `form-product-exists` | a product with this id exists already |
| `form-bad-limit` | the number after fixed_limit= in the value field is not a whole number from 1 (digits only, no separators, at most 15 digits): write for example fixed_limit=255, or fixed_limit alone when you do not know the number |
| `form-lines-too-long` | the answers of the form "several answers at once" are longer than its 60000 characters: send the lines in two or more forms, or paste only the first four columns (key, answer, location, note) of the template rows |
| `form-no-usable-line` | no line of the answers could be taken (form "several answers at once"): correct the lines named below and submit the form again as a new Issue |
| `line-unknown-key` | the first column is not an item id: copy the item id from the details of the table row |
| `line-bad-answer` | the second column is not yes, partial or no (items with a status): write one of the three |
| `line-duplicate` | a second line for the same item (named after the code): keep one line for it, or send the other answer in a new form |
| `line-not-checked` | the line could not be checked together with the others: send it again in a new form |
| `line-too-many-sources` | a ninth source line in a row: one answer cites at most 8 sources; leave this source line out, or put an answer line before it to start new sources |
| `line-source-address-space` | the address of the source line above seems to go on after a space (as in https://host/a b.html): write the space as %20, as the browser copies the address; the answers below that source line are left out |
| `line-source-in-location` | the location holds an address (http:// or https://): put the address on a source line above the answer (source: https://... title) and keep only the place in the source (chapter, page, table) in the location |
| `line-limit-in-location` | fixed_limit followed by a number (also = 255, 1,024 or (255)): the number would become the location. Write the number right after an equals sign, without spaces or separators, for example fixed_limit=255, or write a word before a location that starts with a number (p. 12) |
| `line-source-title-url-like` | the title of the source line above holds http, www. or ://: write the address first and the title after it (source: https://... title), and no address in the title; the answers below that source line are left out |
| `line-bad-limit` | the number after fixed_limit= is not a whole number from 1 (digits only, no separators, at most 15 digits): write for example fixed_limit=255, or fixed_limit alone when you do not know the number |
| `interface-without-answer` | an interface was sent without an answer, and this product (or a variant you named) has no answer yes or partial to the item yet: send the answer too |
| `line-interface-empty` | the word interface without a declaration after it: write for example stdfunc.len.len interface len(str: string(255)): int |
| `form-item-split` | the item id was split into several items; open a new Issue for each current id that the source supports (the comment lists them). An old id that was renamed to one id is replaced by the current id automatically |
| `issue-event-ignored` | only newly opened Issues are processed; edits are ignored (open a new Issue) |
| `issue-already-processed` | a pull request for this Issue exists already (open, closed or merged) |
| `intake-pull-request-failed` | [hold owner-review] the submission was received, but its pull request could not be created (for example the repository does not allow GitHub Actions to create pull requests); the owner has to act. Nothing you sent is lost; do not open the Issue again (label `hold-owner-review`) |
| `intake-branch-changed` | [hold owner-review] the branch of this Issue holds something other than the commit the automation made for it, so no pull request was created; the owner has to act (label `hold-owner-review`) |

Codes of the owner's tools (build, publishing, configuration) are explained in
[docs/operations.md](docs/operations.md).

## 日本語

データは IEC 61131-3 をもとにし、第 3 版と第 4 版で違うところは第 4 版に従います。第 3 版にない第 4 版の要素には印があります（80 行）。

### いちばん短い 2 つの方法

1. 1 件の回答: [対応表](https://www.graviness.com/iec_61131-3/compat.html)で行の詳細を開き、リンク
   「互換性の情報を投稿」か「修正を提案」を押すと、製品と項目が入ったフォーム「項目の対応状況」が開きます。
   状態を選び、メーカーのページのアドレスを書き、同意に印を付けて送ります。自分で試したときは、アドレスの
   代わりに、製品の「バージョン情報」に出るとおりのバージョン（たとえば `V3.5.20.0`）と、何をしたかを
   書きます。`experience` なら、どちらも必要ありません。
2. 1 つの製品の多くの回答: フォーム「まとめて回答」に 1 行に 1 つ書きます:
   `statements.if.elsif yes Chapter 4.2`（表計算ソフトから
   セルを貼り付けても構いません）。`source: https://... 題名` の行（アドレスのない資料は `source: 題名`）が、
   その下の回答の出典になるので、多くのページの回答を 1 回で送れます。受け取れない行は除いて返信に書き、
   残りの行を受け取ります。

### 変更できるもの

| データ | 場所 | 検査を通った後 |
|---|---|---|
| 項目ごとの製品の対応状況 | `support/<製品>/<領域>.json`（`statements`） | 自動マージ（未確認の印つき） |
| 製品の名前・別名・バージョンの追加 | `products/<製品>.json` | 自動マージ（未確認の印つき） |
| 新製品 | `products/<新 id>.json`（と `support/<新 id>/`） | 自動マージ（未確認の印つき） |
| 項目・行・policy・schema・tools・tests・ワークフロー・文書 | `items/`、`spec/` など | オーナーの確認待ち（`path-owner-review`） |

1 回の投稿で変更できる製品は 1 つです（製品定義とその製品の `support/`）。

投稿の方法は 2 つです。

1. **Issue フォーム**（git 不要）。「項目の対応状況」「まとめて回答」
   「製品情報の修正」「新製品の追加」「項目の提案」「出典ホストの追加依頼」があります。新しく開いた Issue を
   ワークフローが pull request にします。後から
   Issue を編集しても反映されません。直すときは新しい Issue を開いてください。フォームの Issue が却下される
   と（フォームとして読めないとき、またはボットの pull request が規則 1 か 2 で却下されたとき）、ボットが
   コメントを書いて Issue（と pull request）を閉じます。コメントが挙げた点を直し、フォームで新しい Issue と
   して出し直してください。未処理の投稿の上限があるアカウント（個人のアカウントではないもの。規則 9）では、
   閉じた Issue は未処理の投稿に数えません。却下された Issue を開き直すとまた数えられ、開いている間はその
   アカウントの次の投稿がマージされずに閉じられます。自分で Issue を閉じると投稿の
   取り下げになります。取り下げのとき、1 時間ごとの定期実行が pull request をマージせずに閉じる（pull request と
   Issue にコメントを付け、状態のラベルを外す）のは、定期実行が判定し直す状態（`merge-queued`、`hold-temporary`、`hold-retry`）にある間だけです。
   1 回の定期実行が扱う数には上限がある（`merge-queued` は 10 件まで、保留は前の判定が古いものから 20 件まで）
   ので、保留が多いときは閉じるまで数時間かかることがあります。ほかの状態
   （`hold-owner-review`、それに自動マージを止めている間は最初の判定の後に
   どの投稿も付く `hold-halted`）では pull request は開いたまま残り、オーナーが閉じた Issue を見て手で
   閉じます。この方法で取り下げられるのは Issue を開いた本人（とオーナー）だけです。マージ済みの
   pull request は戻りません。
2. `main` に向けた **pull request**。先に `python -I -B compat.py validate .` を実行してください
   （Python 3.12 以降。終了コード 0 で、指摘がないこと）。データ（`support/`、`products/`）だけを変える
   pull request はこれだけで足ります。それ以外（項目、`spec/`、ツール、テスト、スキーマ、ポリシー、
   ワークフロー、文書）を変える pull request では、単体テスト
   `python -I -B -m unittest discover -s tests -t .` も実行してください。

個人のアカウント（GitHub のアカウントの種類が `User`）は、どちらの方法でも未処理の投稿をいくつでも同時に
開いておけ、1 日のマージの数にも上限はありません（規則 9）。作成から間もないアカウントでも待たされず、
状態を下げる変更・記述を消す変更・出典を替える変更でも、そのことでは保留になりません（規則 6、7、9）。
投稿者を信頼する方針で、マージした変更はどれも履歴とオーナーの事後確認の一覧に残ります。未処理の投稿 1 件、
1 日 3 件のマージ、作成から 7 日、不利な変更の上限は、GitHub App のアカウント（種類 `Bot`）など、ほかの
種類のアカウントにだけ残ります。規則 7 の切り替えのうち記述の削除のもの以外（たとえばファイル削除）は、
オーナーが `hold` にすると、どの種類のアカウントの投稿も保留にします。

記事ページの文（誤り、規格との食い違い、文の追加・削除、節の分割・移動、対応表の項目）への
提案は、フォーム「ページの記述への提案」（`page.yml`。ページのリンクから開くとページ id と見出しキーが
入ります）を使ってください。データの投稿ではないので、pull request は作られず判定もされません。ラベル
`page-proposal` が付き、オーナーが読んでページを直します。根拠には箇条番号か機能の名前を書き、
規格の文はこうした短い識別子を超えて貼らないでください。
記事ページの問題の指摘や記事についての質問は、フォーム「記事ページへの問題の指摘・質問」（`article.yml`）を
使ってください。これもデータの投稿ではなく、オーナーが Issue で答えるかページを直します。

### 項目の記述

項目（`items/<領域>.json`）は、記事ページの節に属する細かい機能か実装依存の挙動です。記述は
`status`（`yes` / `partial`（`notes` 必須）/ `no`）で書きます。記述がないことが「不明」を表すので、
「不明」と書く記述は作りません。
挙動の項目は `value`（項目の `choices` のどれか）や `notes` で書きます。
フォームでは、選択肢を表に出ている言葉（「上限なし」など）で書いても構いません。挙動の項目で選んだ対応状況は
使いません。ファイルには選択肢の名前（`no_fixed_limit` など）を書きます。
合う選択肢がないときは、`other`（項目にあれば）を書きます。`other` は `notes` がなくても受け付け、メーカーの仕様が分かれば `notes` に書きます。`value` を書かない場合は、`notes` にそのことを書きます。
判定の基準は [docs/judging.md](docs/judging.md) にあります。

`choices` のある項目では、選択肢ごとにその項目での意味の短い説明を `choice_labels`（日本語）と
`choice_labels_en`（英語）に、選択肢をキーにして書けます。ページは選択肢の名前の代わりにこれを出します。
`other` には書きません（いつも「その他」/ "other"）。説明のない選択肢は `validate` の注意
（`item-choice-label-missing`）になるだけで、説明のない項目の提案も通ります。
説明は日本語と英語の両方に書きます。一方の言語にしかない説明も `validate` の注意
（`item-choice-label-one-language`）になります。

選択肢に `fixed_limit`（製品が決めた上限がある）のある項目では、上限の数を `limit` に書きます（1 以上の整数。
`{"value": "fixed_limit", "limit": 255, ...}`）。行やフォームの値の欄では `fixed_limit=255` と書きます。数は
省けます。`fixed_limit` だけなら「上限はあるが、数は分からない」という回答です。ほかの値に `limit` を付けると
断ります（`limit-without-fixed-limit`）。`limit_range` の印のある項目（`operators.array_access.max_index_range`）は、2 つの数の
範囲を問います。`fixed_limit` と書き、範囲は `notes` に書きます。この項目で `limit` に数を書くと断ります
（`limit-on-range-item`）。

`interface`（任意）は、その製品でのファンクションや FB の宣言です。ファンクションそのものを問う項目に書きます。
`{"status": "yes", "interface": "len(str: string(255)): int", ...}`。引数と戻り値の名前と型が分かれば、書き方は
自由です。FB では、入力、セミコロン、出力の順に `ctu(cu: bool, reset: bool, pv: word; q: bool, cv: word)` のように
書きます。ページは、製品ごとの宣言を表の下に並べて出します。回答が既にある項目には、宣言だけを送れます。派生によって
宣言が違うときは `variants` に派生を書きます。書かなければ、回答のあるすべての派生の宣言になります。後から宣言の
ない回答が届いても、前の宣言は派生ごとに残ります。`no` には付けられません（`no-with-interface`）。

`restriction` の印のある項目は、規格が禁じていることを製品が拒否するかを問います。`yes` は拒否すること
です。`no`（受け付けてしまう）には、代わりに何が起こるかを `notes` に書いてください（例: 「受け付けて値を
読む」「警告だけ」。書かないと `status-no-without-notes`）。回答は残りますが、この種の項目は数えません。
行の状態はその行のほかの項目から作り、○△×? の数と製品ごとの合計にも入れません。サイトは対応表に出しません。
挙動の項目に `conforming`（規格に合う選択肢）が
あるときは、それ以外の値がページで「規格に合わない」と示されます。

文章に URL を書くことはできません（`display-url-like`）。リンクは出典に書きます。題名と出典内の位置には、
ドットを含む名前をそのまま書けます（`Tc2_Standard.lib`、`manual.pdf`）。`notes` と `method` ではホスト名も
受け付けず（`display-host-like`）、`fb1.out := x;`、`myTon.ET`、`obj.Method()` のようなコードもこの検査には
ホスト名に見えます。`notes`、`method` など複数行の文章では、コードを 1 行の中でバッククォートで囲んで
ください。2 つのバッククォートの間はホスト名と
IPv4 アドレスの検査をせず、`http` という語だけなら受け付けます（`3.5.20.0`、`192.168.0.1:502`、`httpGet()` は
コードとして通ります）。それ以外の部分はほかの文章と同じように検査します。バッククォートの間でも、`://`、`www.` で
始まる語、ホスト名の前の `//`、`mailto:` は受け付けません。

文章には現在使われている文字体系の文字（ハングル、キリル文字、ギリシャ文字も）とよく使う記号（`µs`、`§`、
`²`、`℃`）を書けます。受け付けない文字は、返信でその符号位置（たとえば `U+00A0`）で示します。

項目 id と見出しキーはオーナーが変えることがあります（`spec/renames.json` に記録）。古い id の記述は
`ref-renamed-item` か `ref-split-item` で却下され、コメントに今の id が出ます。フォームで古い id を書いた
場合、今の id が 1 つならそれに置き換えて受け付け、項目が分割されていれば `form-item-split` で保留します。

### 派生（variants）

製品は 1 つ以上の派生（機種系列や変換ターゲット）を持ちます。`variants` のない記述は全派生に当たります。
派生ごとに違う場合は、`variants` を持つ記述の配列にします。1 つの派生に当たる記述は 1 つだけにします。

### 出典

`vendor_statement` は、製品のメーカーが公開している資料すべて（マニュアル、オンラインヘルプ、適合一覧、
リリースノート、アプリケーションノート）です。`manual` は同じ種類の別名で、受け付け、書いたとおりに
残し、`vendor_statement` として数えます。新しく書くときは `vendor_statement` にしてください。

`vendor_statement` には `url` か、アドレスのない資料なら `title`（下の段落）が必要です。`url` には、
ブラウザのアドレス欄に出る https のアドレスを書きます（空白は `%20`）。
どのホストのアドレスも受け付けます。`policy/source-hosts.json` は、ページでリンクにするホスト（とパスの
接頭辞）の一覧です。ほかのホストのアドレスはそのまま残して文字として表示し、公開データでは
`"url_linked": false` の印を付けます。リンクにしてほしいホストは「出典ホストの追加依頼」フォームで依頼します。

アドレスのないメーカーの資料（印刷のマニュアル、ツールに付くヘルプなど）は、`url` を書かずに `title` を書いた
`vendor_statement` です（例: `{"type": "vendor_statement", "title": "Programming manual V2 (printed)"}`）。章や
ページは各 `src` の `loc` に書きます。ページは題名を文字として表示します。`url` も `title` もない
`vendor_statement` は断ります（`source-url-required`）。

`tested`（自分で確かめた結果）は `version_tested` と `method` が必須です。`version_tested` は、製品の
「バージョン情報」に出るとおりのバージョンです（英数字・ドット・空白・`_`・`+`・`-`。24 文字まで）。
`products/<製品>.json` への登録は必要ありません。

`experience` は、製品を使った経験で知っている回答です。資料・バージョン・方法は必要ありません
（例: `{"type": "experience"}`）。ページには「投稿者の使用経験」と表示します。強さは
`vendor_statement` > `tested` > `experience` です。

`version_added` と `version_removed` は並びを決めるので、`products/<製品>.json` のバージョンを書きます
（`ref-unknown-version`）。バージョンが 1 つもない製品では `version-not-registered` で却下されます。書かずに
送るか、先にフォーム「製品情報の修正」（Correct product information）でバージョンとそのリリース日を登録して
ください。

### CC0 と自分の言葉

CC0 1.0 の対象は、このリポジトリで自分たちが書いたものすべてです（`LICENSE`）。データ（`items/`、`support/`、
`products/`、`spec/`）、コードと検査（`compat.py`、`tools/`、`tests/`、`schema/`、`policy/`）、文書とフォーム
（`docs/`、README、`CONTRIBUTING.md`、`SECURITY.md`、`.github/`）が入ります。

投稿は CC0 1.0 で提供することへの同意と、文章（注記・名前・基準）を自分の言葉で書き、他人の文書を
写していないことの確認を求めます。マニュアル、ウェブページ、IEC 規格の文を写さないでください。

### 訂正・削除の依頼

メーカーほかどなたでも、データの訂正や削除を頼めます。Issue フォーム「ページの記述への提案」を開き、
ページ id に `compat` と書き、種類「訂正・削除の依頼（メーカーほか）」を選んでください。製品、項目か行、
どこが違うかを書いてください。オーナーが読み、手でデータを直すか消します。公開するデータにこのフォームの
アドレスを入れてあり、サイトからリンクできます。

### 集める情報

- 何を: GitHub のアカウント（ログイン名。GitHub が Issue と pull request に表示します）と、送った内容
  （回答、出典、注記、フォームの文）。
- 何のために: 投稿を判定してマージするため、規則 9 の上限を数えるため、Issue や pull request で返事を
  するため。
- 公開: リポジトリは公開なので、Issue、pull request、マージしたデータはだれでも読めます。自動化が
  コミットのメッセージとコメントに書くのは投稿の番号だけで、ログイン名は書きません。
- だれのログイン名が出るか: フォームから作る pull request はボットが開くので、出るのはボットのアカウントで、
  あなたのものではありません。あなたのログイン名が出るのは、フォームの Issue と、自分で開いた pull request です。
- 削除: 上のフォーム（種類「訂正・削除の依頼」）で頼んでください。オーナーは回答と自動化のコメントを
  直したり消したりでき、Issue も消せます。pull request はオーナーには消せず、表示される作成者もそのまま
  残ります。GitHub のアカウントを削除すると、あなたの Issue、pull request、コメントの作成者は GitHub 上で
  "ghost" と表示されます。

### 製品の並び順

製品は短い名前のアルファベット順に並べます。並び順は対応の度合いを表しません。

### まとめて多くの回答を送る

git なしで送るとき: フォーム「まとめて回答」に、製品 1 つと、1 行に 1 つの回答
`<キー> <回答> [位置] [| 注記]` を書きます。

- キー: 項目 id
- 回答: `yes`・`partial`・`no`。挙動の項目では選択肢のどれか（名前か、表に出ている言葉）、値を書かないときは `-`（そのときは注記が必須）。
  `partial` には注記が必要です。選択肢に `fixed_limit` のある項目では、上限の数を続けて `fixed_limit=255` と
  書けます（数が分からなければ `fixed_limit` だけ）
- インタフェース（任意）: `<キー> interface <宣言> [| 位置]` の行は、その項目の回答（同じ投稿のものでも、前からあるもの
  でも）に、ファンクションや FB の宣言を足します。例: `stdfunc.len.len interface len(str: string(255)): int`
- 列の間: TAB（表計算ソフトから貼り付けたセル。キー・回答・位置・注記の順で、それより後のセルは読みません）か
  空白（回答の後の語が位置、`|` の後が注記）。空の行、`#` 1 つで始まる行、回答のない行は読み飛ばします
- 出典: 上に出典の行がなければ、回答の出典はフォームの出典の欄です。出典の行は `source: [アドレス] [題名] [| 位置]`
  です。資料のアドレス（`https://` で始まる）と題名を書き、`|` の後には資料の中の位置を書きます。この位置は、
  その下の回答のうち、行に位置を書いていない回答に使います（回答の行の位置のほうが細かいので、行に位置があれば、
  その回答のどの出典にもそれを使います）。アドレスは最初の空白で終わります。アドレスの中の空白は `%20` と書き、題名はアドレスの後に
  書きます。アドレスが空白の後も続いているように見える出典の行（次の語に `/` があるか `.pdf` などの資料名で
  終わる、またはアドレスに拡張子がなく後の語が拡張子で終わる）は、その下の回答と一緒に除きます
  （`line-source-address-space`）。拡張子のない名前の途中の空白は、題名と見分けられません。アドレスのない資料は
  題名だけで書きます。題名にアドレスを書くと断ります（`line-source-title-url-like`）。出典の行は、回答の後に次の
  出典の行が来るまで、その下の回答に当たります。出典の行を続けて書くと、その下の回答はそのすべてを出典にします
  （8 個まで。9 個目は `line-too-many-sources` で除きます）。2 つの出典の行の間にあるのが空の行、`#` の行、回答の
  ない行だけなら、続けて書いたものとして扱い、その下の回答は両方を出典にします。出典の種類はフォームのものです
  （`tested` なら確認したバージョンと方法も）。回答の位置にアドレスを書いた行は `line-source-in-location` で、
  `fixed_limit` だけの回答で位置が数・`=`・`:`・`(` と数で始まる行（`fixed_limit 255`、`fixed_limit = 255`、
  `fixed_limit 1,024`）は `line-limit-in-location` で除き、どちらも誤って位置にはしません

ヘルプの 2 ページ、印刷のマニュアル 1 冊、出典が 2 つの回答の例（行は英語の節の例と同じ）:

```
source: https://www.example.com/help/if.html Online help: IF
statements.if.if yes
statements.if.elsif yes
source: https://www.example.com/help/string.html Online help: STRING
types.string.string_max_length fixed_limit=255 Length
source: Programming manual V2 (printed) | p. 120
source: Release notes V2.1 | chapter 3
types.enum.max_values no_fixed_limit
```

受け取れる行をすべて 1 つの pull request にします（1 件の投稿）。受け取れない行（知られていないキー、誤った
回答、注記のない `partial`、同じ項目の 2 行目、検査が受け付けない文字列、検査が受け付けない
アドレスや題名の出典の行（そのときはその下の回答））は除き、返信にその行の番号、理由コード、代わりに送るものを
書きます。1 行も受け取れないときだけフォームを却下します（`form-no-usable-line`）。回答の欄は全体で 60000 文字
までです（測った値: `statements.if.elsif yes` のような行で約 2,500 行、
下の TSV のひな形の行そのままで約 180 行）。1 回の投稿の回答は 2500 件までです（`max_statements_per_submission`）。
長すぎると `form-lines-too-long` で断るので、行を 2 つ以上のフォームに分けるか（個人のアカウントはすべてを同時に
開いておけます。それぞれのフォームの回答に必要な出典の行は、そのフォームにも書きます）、ひな形の行の最初の 4 列
だけを貼り付けてください。

clone して送るとき（Python 3.12 以降）:

1. その製品のひな形を、すべての項目か一部（`--area <領域>`、`--page <ページ id>`、`--items <項目 id の
   ファイル>`。繰り返しや組み合わせができます）について書き出します:
   `python -I -B compat.py template --tree . --product <製品> --out <フォルダ> --page oo`。
   領域ごとに 1 つのファイル（`<領域>.json`）に項目ごとの未回答の仮の値（機能の項目は
   `{"status": null, "src": []}`、挙動の項目は `{"value": null, "src": []}`）が並び、
   項目の名前と判定基準を両方の言語で並べた一覧 `items.tsv` ができます。
   `support/<製品>/<領域>.json` がすでにあるときは、その領域のひな形はそのファイルをもとにします。既存の回答と
   出典はそのまま残り、回答のない項目にだけ仮の値が付きます。
2. 回答できる項目を埋めます。状態（または値）を書き、出典をファイルの `sources` に足して `src` で指します。
   未回答の仮の値は残しておいて構いません。`validate` と判定が読み飛ばすのは、値がこの 2 つの形とまったく同じ
   ときだけです。出典のない回答（`src` が `[]` のまま）は `statement-source-missing` で断ります。`.json`
   のファイルを `support/<製品>/` に写します（`items.tsv` は写しません）。
3. 結果を検査します: `python -I -B compat.py validate .`（終了コード 0 で、指摘がないこと）。
4. ブランチを push し、`main` に向けた pull request を開きます。

`--tsv` を付けると、ひな形は TAB 区切りの 1 つのファイル `answers.tsv` になります。最初の 4 列はフォームと
同じ（キー・回答・位置・注記）で、その後に項目の種類・選択肢・名前・判定基準が続きます。表計算ソフトで回答の
列を埋め、その行をフォームに貼り付けるか、`python -I -B compat.py from-tsv --tree . --product <製品>
--file answers.tsv --out <新しいフォルダ> --source-type vendor_statement --url <アドレス>`（`--title`、
`tested` なら `--version-tested` と `--method`）でファイルにします。`from-tsv` は、フォームと同じ回答の行を
書いただけのテキストのファイルも受け取ります（`--file answers.txt`。出典の行も使えます。そのとき `--url` と
`--title` は、最初の出典の行より上の行の出典です）。`from-tsv` は、`support/<製品>/` に写す `.json` ファイルを書き、除いた行とその直し方、
`taken N, left out M, skipped K` の行、書いたファイルの名前を出力します。行を除いたときは、最後に
`left out M lines: listed above ...` と出力します。

すべて書いたファイルの例は、英語の節の `support/example-tool/types.json` です（`example-tool` は自分の
製品 id に置き換えます。`V2.1` は試した人の「バージョン情報」に出たバージョンです）。

1 つの pull request の上限（`policy/automerge.json`）: 製品は 1 つだけ（その製品のファイルと `support/` の
ファイル）。変更するファイルは 40 個まで（`max_changed_files`）。変更する記述は 2500 件まで
（`max_statements_per_submission`）。
ファイルは 1 つ 1048576 バイトまで（`policy/limits.json` の `json.max_file_bytes`）。超えるときは、いくつかの
pull request に分けてください（個人のアカウントは同時に開いて構いません）。次の 2 つの上限は、個人のアカウント
（GitHub のアカウントの種類が `User`。`unlimited_account_types` に挙げた種類）ではないアカウント、たとえば
GitHub App のアカウントにだけ当たります。自分で開いた未処理の pull request は 1 件まで（フォームの投稿 1 件とは
別に数えます。`max_open_per_author`）。不利な変更は製品ごとに UTC の 1 日 20 件まで
（`max_unfavourable_per_product_per_day`。1 件だけでこれを超える投稿はオーナーの判断を待つ。規則 9）。
マージは UTC の 1 日 3 件まで（`max_merges_per_author_per_day`）
という上限はフォームの投稿だけのもので、この pull request には当たらず、そのマージも数えません。

### メーカーとその社員の方へ

メーカーとその社員の方が、自社製品の記述を埋めたり直したりすることを歓迎します。規則と検査は、どの投稿者にも
同じです。

- 自社が公開している資料（マニュアル、オンラインヘルプ、適合一覧、リリースノート、アプリケーションノート）は
  どれも、`url` を付けて `vendor_statement` として示します。どのホストのアドレスも受け付けます。自社の
  資料のホストをリンクとして表示してほしいときは、フォーム「出典ホストの追加依頼」で依頼します。自分で試した
  結果は `tested` で、`version_tested`（「バージョン情報」に出るとおり）と `method` を付けます。アドレスのない
  資料（印刷のマニュアル、ツールに付くヘルプなど）は題名で示します。
- 個人のアカウントは、pull request もフォームの投稿もいくつでも送れ、同時に開いておけます。1 日のマージの上限も、
  不利な変更の上限もなく、アカウントの作成からの日数でも待たされません（規則 9）。ほかの種類のアカウント
  （たとえば GitHub App、種類 `Bot`）には上限が残ります。未処理の pull request とフォームの投稿はそれぞれ
  1 件まで、フォームの投稿のマージは 1 日 3 件まで、不利な変更は製品ごとに 1 日 20 件までで、
  作成から 7 日たっていないアカウントの投稿は待たされます。
- 出典の種類の強さ（`vendor_statement` > `tested` > `experience`）が効くのは、状態を下げる変更や出典を替える
  変更が、前より弱い種類の出典によるときです。オーナーの事後確認の一覧に「出典が弱くなった変更」として出ます
  （個人のアカウントではないアカウントの投稿は、`unfavourable_weaker_source` が `hold` の間は保留。規則 6）。
  ページにどの回答を表示するかは、強さでは
  決まりません。
- 入れた内容は投稿者からのデータで、会社の公式な見解ではありません（README を参照）。投稿者は自分の立場で
  書きます。
- `method` では、試したときにツールが出した短いメッセージを「ツールが返したもの」として引用できます
  （docs/judging.md の「文章」）。

### 自動マージと保留

規則は決まった順に当て、最初に当たったもので決まります（英語の節の 1〜12）。主な点:

- 停止中の保留（`hold-halted`）: `policy/automerge.json` の `enabled` が `false` の間
  （`halted-switch`）と、オーナーが止めたとき。`false` の間は規則 1 のうち最初の検査（向け先の
  ブランチ、拒否一覧、ファイル数）だけを行って保留にし、ファイルの中身はまだ検査しません。`true` に
  なった後、オーナーがラベルを外すとすべての規則で判定し直します
- 却下: `main` 以外向け、許可外のパス、名前の変更・コピー、symlink・submodule、ファイル数の超過、
  2 つ以上の製品、拒否一覧の投稿者、JSON・検査の誤り。フォームの Issue からボットが作った pull request が
  却下されたときは、ボットがその Issue と一緒に閉じます（ボットのブランチには誰も push できない）。回答を
  直して、フォームで新しい Issue として出し直してください
- 下書き（draft）の pull request: 規則 1 の検査を通り、自動マージできるパスだけを変えるものは一時保留
  （`hold-temporary`、`pull-draft`）にします。GitHub は下書きをマージしないので、「Ready for review」に
  してください。次の定期実行（または新しい push）で判定し直します。ほかのパスを変える下書きは、続く
  規則で判定します（たとえばオーナー確認待ち、規則 4）
- オーナー確認待ち: 項目・行・policy などの変更、ビルドの失敗、どの規則にも当たらない製品の変更
  （`based_on` など）
- 自動マージ（事後確認の一覧に名前付きで出て、オーナーが戻すことがある）: 出典の弱い不利な変更（よい出典の
  ある記述の削除を含む。製品ごとの不利な変更の件数に数える）、既存製品の大きな変更（6 件以上の記述削除、
  ファイル削除（製品ファイルと `support/` をまとめて消す場合を含む）、バージョンの削除・改名、`url` の変更、
  `variants`・`default_variant` の変更）。それぞれ
  `policy/automerge.json` の切り替えを `hold` にすると、オーナー確認待ちに戻る。ただし、出典の弱い不利な変更
  （`unfavourable_weaker_source`）と記述の削除（`statements_deleted`）の切り替えは、個人のアカウントの投稿には
  当たりません。ほかの切り替え（`file_deleted`・`version_removed`・`variants_changed` など）は、不利な変更を
  含むかどうかによらず、個人のアカウントの投稿にも当たります
- 一時保留（1 時間ごとに再判定）: 新製品は全体で 1 日 1 件（どの種類のアカウントも）。個人のアカウントでは
  ないアカウントには、さらに次が当たる: 作成 7 日未満のアカウント、1 人 1 日 3 件
  （フォームの投稿だけ。自分で開いた pull request には当たらず、数えない）、
  製品ごとの不利な変更が 1 日 20 件超（その日の累計 + この投稿。個人のアカウントの投稿の不利な変更も累計に
  数える）
- 作成からの日数、1 日 3 件のマージの上限、不利な変更の上限と、次の未処理の投稿の上限は、個人のアカウント
  （GitHub のアカウントの種類が `User`。
  `policy/automerge.json` の `unlimited_account_types`）には当たりません。GitHub App のアカウント（種類 `Bot`）
  など、ほかの種類のアカウントにだけ当たります。種類は GitHub が投稿者について返すものです（フォームの投稿なら
  Issue を開いた人）。種類を読めなかったアカウントは、ほかの種類のアカウントとして扱います
- 規則 5（出典ホストの登録待ち、`host-pending`）は使っていません。一覧にないホストのアドレスも受け付け、
  文字として表示します
- 個人のアカウントではないアカウントの、2 件目の同じ種類の未処理投稿（`author-open-limit`）: フォームの投稿（その人の開いている Issue と、その
  Issue からボットが開いた pull request）と、その人が自分で開いた pull request は別々に数えるので、それぞれ 1 件
  ずつなら同時に開いていて構いません。同じ種類の 2 件目はマージせずに閉じます。ボットは先に古い投稿を直接読んで
  まだ開いていることを確かめ、コメントにその番号を書きます。フォームの Issue からの投稿なら、Issue も
  pull request と一緒に閉じます。古い投稿がマージされるか閉じられてから（または先に自分で閉じてから）、
  もう一度投稿してください。古い投稿がまだ開いていることを確かめられないときは、閉じずに一時保留にします。
  いちばん古い投稿はこの規則で閉じられも保留されもしません
- 再試行の保留（`hold-retry`、1 時間ごとに再判定）: API の失敗、マージできるかを GitHub がまだ計算して
  いないとき、`base-conflict`。ボットが判定するのは、今の `main` に投稿の変更（ブランチの起点のコミットから
  最後のコミットまでの違い）を当てたものです。ブランチの起点の後で `main` が、投稿が変えるファイルと同じ
  ファイルを変更・追加・削除していると（同じファイルの別の行で、git ならマージできる場合も）、投稿が
  ファイルを追加・変更するディレクトリを消すか別の場所へ移していると、または
  GitHub がマージできないと答えると、`base-conflict` で保留にします。`main` を自分のブランチにマージするか、
  ブランチを `main` の上に rebase して push してください。フォーム「項目の対応状況」と「まとめて回答」の
  Issue からの投稿は、ふつうは何もしなくてかまいません（ブランチはボットのもので、定期実行が
  投稿を今の `main` の上にもう一度当ててすぐ判定し直し、コメントにそう書きます）。判定がマージなら、実行の
  始めから `merge-queued`（マージ待ち）だった投稿はその実行の中で、そうでない投稿は `merge-queued` にして
  すぐ起動する次の定期実行でマージします。GitHub がそのマージを断ったときは、
  次の毎時の定期実行がもう一度試します。コメントに
  `base-conflict-same-statement`（先にマージされた投稿が同じ記述を変えた）もあるときだけ、今のページを見て、
  まだ必要なら Issue を閉じ、ボットがその pull request を閉じてから、フォームでもう一度投稿してください。
  ほかのフォーム（製品情報の修正、新製品の追加、項目の提案、出典ホストの追加依頼）の投稿と、出典を 2 つ以上
  付けた行のある「まとめて回答」の投稿はもう一度当てないので、同じように Issue を閉じてからもう一度投稿してください（同じ項目の回答の行と
  宣言の行で位置が違うときも、出典は 2 つになります）。閉じるのは後の定期実行で、保留が多いときは
  数時間かかることがあります。当て直しの検査が通らなかったとき（`reapply-check-failed`）はオーナーが見ます。
  変更したファイルの一覧が実際の違いと
  合わないときは `files-mismatch` で保留にし、何もマージしません
- 日付の境界は UTC です

ボットの返信は投稿ごとに 1 件で、編集し直されます。書くのは理由コード、データ上の位置、行番号（フォーム
「まとめて回答」）、リポジトリ自身が持つ id、受け付けない文字の符号位置（`U+0009`）か見つかったアドレスの印
（`http`、`www.`、`://`）だけで、投稿された文字列は再掲しません。理由コードの意味は英語の節の表にあります。
