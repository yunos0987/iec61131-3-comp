# iec61131-3-comp

Support status of IEC 61131-3 in PLC programming products, editable by anyone. The data is based on
IEC 61131-3; where editions 3 and 4 differ, it follows edition 4. The elements of edition 4 that edition 3
does not have are marked (80 rows). The row ids are names
(for example `stdfunc.time.add.add_durations`); `spec/rows.json` marks the elements of edition 4 with
`ed4_element`. Japanese: [README.ja.md](README.ja.md).

The [support table](https://www.graviness.com/iec_61131-3/en/compat.html) shows the data by product. It
belongs to the article [IEC 61131-3 ST言語](https://www.graviness.com/iec_61131-3/) (in Japanese).

This is not an IEC compliance statement and not an official statement of any vendor. The data
comes from contributors and can be wrong. Product names are trademarks of their owners.
Products are listed by name; the order says nothing about support.
Makers and others can ask for a correction or removal:
[Correction or removal requests](CONTRIBUTING.md#correction-or-removal-requests).

## Layout

| Path | Content |
|---|---|
| `spec/rows.json` | rows of the features (row ids as names, `ed4_element` true on the 80 elements of edition 4, labels in our own words; the denominator of the rates) |
| `items/` | fine-grained items, each belonging to a section of the article pages |
| `products/` | products, their variants and versions |
| `support/<product>/` | statements per item (`<area>.json`) and per row (`_rows.json`) |
| `policy/` | limits, rules of automatic merging, source hosts, review state |
| `schema/`, `tools/`, `tests/` | structure rules, validator, build, automation and their tests |

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Submissions that pass the checks are merged
automatically and reviewed by the owner afterwards; some kinds of change wait for the owner.
Automatic merging works only while `enabled` in `policy/automerge.json` is `true`. While it is
`false`, submissions are held (`halted-switch`) and judged again after the owner has switched it on.
Proposals for the text of the article pages use the Issue form "Propose a change to the page text".
A problem with an article page or a question about it goes to the Issue form "Problem or question about an
article page".
Many answers of one product at once (the form "Several answers at once", templates from
`compat.py template`, a complete example, the limits per pull request):
[Many answers at once](CONTRIBUTING.md#many-answers-at-once).
Makers and their staff: [For makers and their staff](CONTRIBUTING.md#for-makers-and-their-staff).

## Commands

Python 3.12 or later (standard library only).

- Validate: `python -I -B compat.py validate .`
- Test: `python -I -B -m unittest discover -s tests -t .`
- Build: `python -I -B compat.py build --tree . --reviewed-tree <dir> --out <dir>`
- Published format: `docs/dist-v1.md`. Judging rules: `docs/judging.md`.
- Owner's routine: `docs/operations.md` (in Japanese).
- Licence: CC0 1.0 for everything we wrote in this repository: the data (`items/`, `support/`, `products/`,
  `spec/`), the code and checks (`compat.py`, `tools/`, `tests/`, `schema/`, `policy/`) and the documents and
  forms (`docs/`, the README files, `CONTRIBUTING.md`, `SECURITY.md`, `.github/`). See `LICENSE`.
- What is collected from contributors and how to ask for removal:
  [What is collected](CONTRIBUTING.md#what-is-collected).
