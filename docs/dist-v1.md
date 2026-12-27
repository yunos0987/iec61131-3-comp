# Published format v1 (`dist` branch)

This document describes every file and field that the build publishes. The
structural rules are in `schema/dist-v1.schema.json` (definitions `manifest`,
`page`, `section`, `overview`, `renames`, `snapshot_summary`, `snapshot_section`; the
overview and renames scripts carry the `overview` and `renames` content unchanged); this document
explains them. All files are UTF-8 JSON without BOM, written compactly with
`allow_nan=False`.

## Rules for readers and writers

- **Add-only within v1.** A field may be added to v1, never removed or
  changed in meaning or type. Every field added after the first release of v1
  is optional and has a stated default (listed in this document). A change of
  meaning or type is a new format version `v2`; v1 keeps being built next to
  v2 until the site has switched, and the v1 manifest then points to v2 with
  `superseded_by`.
- **Readers ignore unknown fields** and draw an unknown state value as
  `unknown`. Readers pick the entries of the manifest's `files` by `kind` and
  ignore entries of a kind they do not use.
- **Map keys are checked identifiers.** Every object whose keys come from the
  data (product ids, item ids, section keys, variant ids, source keys) has a
  key pattern in the schema; keys such as `__proto__` cannot occur. Readers
  should still keep such maps in `Map` or `Object.create(null)`.
- **Strings from the data are text.** They passed the display-string rules of
  `policy/limits.json` (no control, bidirectional or zero-width characters, no
  host names or URLs inside text). Readers must still insert them as text,
  never as HTML.
- **The derivation is done by the build.** Readers display `effective`,
  `status` and counts; they do not recompute them.
- **Order of the products.** Every `products` array (page summary, section
  file, overview, and the snapshot scripts that copy them) lists the products
  in the display order that the owner sets in `policy/display.json`
  (`product_order`: the ids of `first` as written, then every product named in
  neither list sorted by id, then the ids of `last` as written; without that
  file, sorted by id). The owner's rule for that file: `first` in the
  alphabetical order of `short_name` (case ignored), `last` empty; the order says nothing about the support of a
  product. The array order is the column order the site is meant
  to show. Readers must not assume that the arrays are sorted by id, and should
  keep the array order when they line products up. Maps keyed by product id
  (`support`, `sources`, `summary` of a section file, `status` of an overview
  row) carry no order. The `basis` text of `policy/display.json` is not
  published.
- The build fails (and publishes nothing) when a file is larger than half of
  its page-side limit in `policy/limits.json` (`dist.page_side_max_bytes`).

## Files

| Path | Read from | Content |
|---|---|---|
| `v1/manifest.json` | branch URL | format version, commits, times, list of the page summaries, the overview and the rename history |
| `v1/pages/<page>.json` | URL with `content_commit` | page summary: products, one summary record per section key, list of the section files |
| `v1/sections/<page>/<key>.json` | URL with `content_commit` | detail of one section key; read when its `details` is first opened |
| `v1/overview.json` | URL with `content_commit` | data of the overview page |
| `v1/renames.json` | URL with `content_commit` | old section keys and item ids with their current ones, and the page of every current section key; read when a link names a key or id the page does not have |

The manifest is read from the branch (for example
`https://raw.githubusercontent.com/yunos0987/iec61131-3-comp/dist/v1/manifest.json`); every
other file is read from the commit named by `content_commit`, so that all files
of one view come from the same commit. An article page reads the manifest,
then its page summary, and a section file only when that section is opened.
The manifest does not list the section files (it is read on every view and
stays small); each page summary lists the section files of its page with
their sizes and SHA-256. `python -I -B compat.py manifest-urls` builds these
URLs; with `--dist <build output>` it also reads the page summaries and adds
the URLs of the section files (a page summary whose size or SHA-256 differs
from the manifest entry is refused with `manifest-page-mismatch`).

Section file names: `<key>` is the section key itself. Section keys are
checked identifiers (lower-case letters, digits, `_`, segments joined by
`.`), so a key cannot leave its directory. So that the name can be written on
every platform, the build fails with `build-section-name-unusable` when a key
is longer than 120 characters or its first segment is a reserved device name
of Windows (`con`, `prn`, `aux`, `nul`, `com0`..`com9`, `lpt0`..`lpt9`). The
validator does not check this; the build (which every contribution runs) does.

Publishing uses two fast-forward commits on `dist`: the first writes the
content files; the second rewrites only `v1/manifest.json` and records the
first commit as `content_commit`. The local build writes `content_commit:
null`; the publishing step in CI fills it.

## `v1/manifest.json`

```json
{"format":"iec61131-3-compat-dist","format_version":1,
 "generated_at":"2026-11-18T00:00:00Z","data_updated_at":"2026-11-17T21:30:00Z",
 "source_commit":"0123456789abcdef0123456789abcdef01234567","content_commit":null,
 "superseded_by":null,
 "files":[{"kind":"overview","path":"v1/overview.json","bytes":11055,"sha256":"3f..."},
          {"kind":"page","page":"index","path":"v1/pages/index.json","bytes":5689,"sha256":"9a..."},
          {"kind":"renames","path":"v1/renames.json","bytes":184,"sha256":"9e..."}]}
```

| Field | Type | Meaning |
|---|---|---|
| `format` | string | always `iec61131-3-compat-dist` |
| `format_version` | integer | `1` |
| `generated_at` | string or null | build time, UTC, `YYYY-MM-DDTHH:MM:SSZ` (given to the build; null when not given) |
| `data_updated_at` | string or null | time of the last data change on main (given to the build) |
| `source_commit` | string or null | main commit the build read (40 hex digits) |
| `content_commit` | string or null | `dist` commit that holds the content files; null until the publishing step fills it |
| `superseded_by` | object or null | null in v1; otherwise `format_version` of the newer format and `manifest_path` of its manifest |
| `files` | array | one entry per page summary, one for the overview and one for the rename history (section files are listed in the page summaries) |

Entry of `files`:

| Field | Type | Meaning |
|---|---|---|
| `kind` | string | `page` (a page summary), `overview` or `renames` |
| `page` | string | page name; only for `kind` = `page` |
| `path` | string | path relative to the branch root, `v1/...` |
| `bytes` | integer | file size in bytes |
| `sha256` | string | SHA-256 of the file, lower-case hex |

## `v1/pages/<page>.json`

One page summary per article page (`index`, `oo`, `stdpou`, named by the
items' `page`; validation allows only the page ids of `spec/pages.json`). It holds what the closed `details` elements need: the
products and one summary record per section key, plus the list of the
section files of the page. The table of a section is in its section file.

```json
{"format_version":1,"page":"index","source_commit":"0123...","generated_at":"2026-11-18T00:00:00Z",
 "data_updated_at":null,
 "products":[{"id":"demo-alpha","vendor":"Demo Vendor A","name":"Demo PLC Studio A","short_name":"Demo A",
   "aliases":["DPS A"],"st_name":"DST","based_on":null,"url":"https://docs.demo-alpha.example/manual/index.html",
   "variants":[{"id":"std","name":"Standard"},{"id":"lite","name":"Lite"}],"default_variant":"std",
   "versions":[{"id":"V1","date":"2020-01"},{"id":"V3","date":"2023-02"}],"latest_version":"V3",
   "unreviewed":false}],
 "sections":{"alpha.lit":{"item_count":4,"feature_count":3,"shown_count":4,"path":"v1/sections/index/alpha.lit.json",
   "bytes":3901,"sha256":"5c..."}},
 "summary":{"alpha.lit":{"demo-alpha":{"yes":2,"partial":0,"no":1,"unknown":0}}}}
```

Top level:

| Field | Type | Meaning |
|---|---|---|
| `format_version` | integer | `1` |
| `page` | string | page name |
| `source_commit`, `generated_at`, `data_updated_at` | | as in the manifest |
| `products` | array | every product, in the display order of `policy/display.json` (see "Order of the products" above; sorted by id when the data has no such file), also those without statements on this page |
| `sections` | object | heading key (the `data-compat` attribute) -> section listing, in data order of the first item of each key |
| `summary` | object | heading key -> product id -> counts of feature items in the default variant by their effective state (`yes`, `partial`, `no`, `unknown`). Items marked `restriction` are not counted (see Item below) |

Section listing (`sections` value):

| Field | Type | Meaning |
|---|---|---|
| `item_count` | integer | items of the section (feature and behavior) |
| `feature_count` | integer | feature items of the section that are counted in `summary` (items marked `restriction` are left out) |
| `shown_count` | integer | Items of the section that the site shows in its support table: all items (feature and behavior) except those marked `restriction`. A closed heading can show it as the number of items, for example "6 項目・14 製品" for a section of 8 items of which 2 are marked `restriction`. It is 0 when every item of the section is marked `restriction` |
| `path` | string | `v1/sections/<page>/<key>.json`; read it with the same `content_commit` as the page summary |
| `bytes` | integer | size of the section file |
| `sha256` | string | SHA-256 of the section file, lower-case hex |

## `v1/sections/<page>/<key>.json`

One file per section key of a page. It is enough to draw the table of that
section without another file: it repeats the product list of the page
summary.

```json
{"format_version":1,"page":"index","section":"alpha.lit","source_commit":"0123...",
 "generated_at":"2026-11-18T00:00:00Z","data_updated_at":null,
 "products":[{"id":"demo-alpha","...":"as in the page summary"}],
 "items":[{"id":"alpha.lit.two","area":"alpha","kind":"feature","basis":"standard",
   "title":"デモ項目 2","title_en":"Demo item two","criterion":"...","criterion_en":"...",
   "section":"alpha.lit","group":null,
   "rows":[{"row":"alpha.lit.two","row_state":"active","ed4_element":false}]}],
 "support":{"demo-alpha":{"alpha.lit.two":{
   "entries":[{"variants":["std"],"status":"yes","src":[{"ref":"alpha:s1"}]},
              {"variants":["lite"],"status":"no","src":[{"ref":"alpha:s2"}]}],
   "unreviewed":false,
   "effective":{"std":{"state":"yes"},"lite":{"state":"no"}}}}},
 "sources":{"demo-alpha":{"alpha:s1":{"type":"manual","url":"https://docs.demo-alpha.example/manual/ch1.html",
   "title":"Demo manual A","revision":"2023-02"}}},
 "summary":{"demo-alpha":{"yes":2,"partial":0,"no":1,"unknown":0}}}
```

Top level:

| Field | Type | Meaning |
|---|---|---|
| `format_version`, `page`, `source_commit`, `generated_at`, `data_updated_at` | | as in the page summary |
| `section` | string | the heading key |
| `products` | array | every product, as in the page summary (same display order) |
| `items` | array | the items of the section, in data order |
| `support` | object | product id -> item id -> statement, for the items of this section; an item without a statement here is unknown for that product |
| `sources` | object | product id -> qualified source key -> source; only sources used in this section (by the statements in `support`) |
| `summary` | object | product id -> counts, the same record as in the page summary |

Every item of a page is in exactly one section file of that page.

Product:

| Field | Type | Meaning |
|---|---|---|
| `id` | string | fixed product id |
| `vendor`, `name`, `short_name` | string | display names (`short_name` is the column header) |
| `aliases` | array of string | other names; empty array when none |
| `st_name` | string or null | the vendor's name for ST |
| `based_on` | string or null | product id this product is based on (display only; no inheritance) |
| `url` | string or null | product page |
| `variants` | array | `id` and `name` of each variant (series, target) |
| `default_variant` | string | variant used for the main figures |
| `versions` | array | `id` and `date` (`YYYY-MM` or `YYYY-MM-DD`), oldest first; empty when no version of the product is confirmed yet |
| `latest_version` | string or null | id of the last version; states are derived for this version; null when `versions` is empty |
| `unreviewed` | boolean | the product definition changed since the owner's last review |
| `url_linked` | boolean | present only as `false`, when `url` is not on the product's list of hosts that become links (as for a source) |
| `own_product` | boolean | default `false` (absent). Present only as `true` on a product listed in `own_products` of `policy/display.json` (products made by the owner of the data; the list is empty now). The site can say so next to the product, with the text `notices.own_product_en` / `own_product_ja` of `v1/overview.json` |

Item:

| Field | Type | Meaning |
|---|---|---|
| `id` | string | item id |
| `area` | string | file of the item in `items/` |
| `kind` | string | `feature` (has a status) or `behavior` (has a value) |
| `basis` | string | `standard`, `implementer_specific`, `page_interpretation`, `extension` |
| `title`, `title_en` | string | Japanese and English name |
| `criterion`, `criterion_en` | string | feature items: what counts as `yes`. Behaviour items with `conforming` also have one: the situation and which choice fits which outcome (show it like a feature item's criterion). Other behaviour items may have one with the same meaning (shown the same way); absent when the item has none |
| `choices` | array of string | allowed values of a behavior item; absent when the value is free |
| `choice_labels`, `choice_labels_en` | object | absent by default. Items with `choices` only: a short Japanese and English label for each choice, keyed by the choice (part of `choice_labels` of `operators.call.argument_evaluation_order`: `{"left_to_right": "左の実引数から評価する", "other": "その他"}`); show the label in place of a value. `other` always has the fixed label `その他` / `other` from the build; another choice without a label in the item file has none here, so show its name |
| `conforming` | array of string | absent by default. Behavior items with `choices` and basis `standard` only: the choices that conform to the standard (the standard limits the outcome, for example it calls the outcome an error and leaves the way of reporting it open). A value outside the list does not conform; show the value and mark it (the statement's `effective` says it in `conforms`) |
| `restriction` | boolean | default `false` (absent). Feature items only: the item asks whether the product rejects something the standard forbids, so `yes` means "rejects it" and a stated `no` or a `partial` entry carries `notes` saying what the product does instead. Exception: an entry with `version_removed` is `no` from that version on (`effective` has `removed: true`) and may have no notes; show the removal as the explanation. Such an item stays in the section file with its statements, but it counts nowhere: it is left out of `summary`, `feature_count` and `shown_count`, and of the state of its rows in the overview (so also of the totals). The site does not show it in the support table |
| `asks` | string | absent for an item that is not one of a pair. `function`: the item asks what a program can express, in any syntax or on a screen of the tool. `syntax`: the item asks for the text form it names. The two items of a pair stand in the same section, `function` first; show the mark next to the title, since the titles can be alike |
| `renamed_from` | array of string | earlier ids of the item; absent when never renamed |
| `section` | string | heading key |
| `group` | string or null | sub-table inside a section |
| `rows` | array | feature-table rows of the item: `row` (row id), `row_state` (`active`, `deprecated`, `deleted`), `aspect` (only for rows with aspects, for example `n` name form, `s` symbol form), `ed4_element` (boolean: the row is an element of edition 4; the same value as `ed4_element` of the row in the overview, so a page can mark it from the section file alone). |

What the standard says about an item (the "IEC 61131-3" column of a support
table) is read from these fields of the section file alone; no field was
added for it. `kind` and `basis` say whether the item is a feature of the
standard (`standard`), left to the implementer (`implementer_specific`), an
extension (`extension`) or the page's reading (`page_interpretation`);
`rows` lists the feature-table rows with row id, row state, aspect and the
edition 4 element mark. A `standard` feature item with an empty `rows` is
specified in the text of the standard only. Example from a build of the
repository (section `operators.add_sub`, rows with the name / symbol aspects
of `add` on durations):

```json
{"id":"operators.add_sub.add_duration","kind":"feature","basis":"standard",
 "rows":[{"row":"stdfunc.time.add.add_durations","row_state":"active","aspect":"s","ed4_element":false},
         {"row":"stdfunc.time.add.add_time_function","row_state":"active","aspect":"s","ed4_element":false}]}
{"id":"stdfunc.conversion.naming.bcd_to_int_typed","kind":"feature","basis":"standard",
 "rows":[{"row":"stdfunc.conversion.naming.bcd_to_int_typed","row_state":"deprecated","ed4_element":false}]}
{"id":"operators.add_sub.sub_tod_tod_out_of_range","kind":"behavior","basis":"implementer_specific","rows":[]}
```

No item of the repository has `conforming` at present, so a build writes none.
`restriction`, as built from the repository (fields other than these left out):

```json
{"id":"pou.function_block_member_access.input_read_rejected","kind":"feature","basis":"standard","restriction":true,"rows":[]}
```

Statement (`support` value):

| Field | Type | Meaning |
|---|---|---|
| `entries` | array | the stated entries, always an array here (a single entry in the source file becomes a one-element array) |
| `unreviewed` | boolean | new or changed since the owner's last review (including a change of a cited source) |
| `effective` | object | variant id -> derived effective state at the latest version |

Entry (fields as written by the contributor; absent fields are absent):

| Field | Type | Default when absent | Meaning |
|---|---|---|---|
| `variants` | array | all variants | variants the entry applies to |
| `status` | string | (feature items always have it) | `yes`, `partial`, `no` |
| `value` | string | none | value of a behavior item |
| `limit` | integer | the number is not known | the number of a limit (a whole number from 1), only with `value` `fixed_limit`; a page shows for example "上限あり（255）" / "limited to 255", and without it "上限あり（数は記述なし）" / "limited, no number given". Example: `{"value":"fixed_limit","limit":255,"src":[{"ref":"types:s1"}]}` |
| `version_added` | string | unknown | version id, or `≤` + version id |
| `version_removed` | string | not removed | version id, or `≤` + version id |
| `notes` | string | none | free text; required with `partial` |
| `alt_name` | string | none | the feature exists under another name (never with `yes`; an item whose criterion says "in the product's syntax" takes another spelling as `yes` without `alt_name`, docs/judging.md) |
| `interface` | string | not given | the declaration of the function or function block in this product, as the contributor wrote it (display text, at most 300 characters; never with `no`). It is for reading only: no state, count or comparison uses it, and its form is not checked. Example: `{"status":"yes","interface":"len(str: string(255)): int","src":[{"ref":"stdfunc:s1"}]}` |
| `conditions` | array | none | `type` (`firmware`, `setting`, `library`, `licence`, `target`) and `value`; shown as a note, does not change the state |
| `split_from` | string | none | the item this entry was copied from when an item was split |
| `src` | array | (always present) | `ref`: qualified source key; `loc`: place in the source (optional; display type `title`, at most 60 characters, so it may hold letters of other scripts, signs and names with dots) |

Effective state (`effective` value):

| Field | Type | Default when absent | Meaning |
|---|---|---|---|
| `state` | string | | `yes`, `partial`, `no`, `unknown` |
| `value` | string | none | value of a behavior item for this variant |
| `conditions` | boolean | false | the entry has conditions |
| `removed` | boolean | false | the state is `no` because of `version_removed` |
| `conforms` | boolean | absent | only when the item has `conforming` and the entry has a `value`; `true` when the value is one of the conforming choices, `false` otherwise. Behavior items count nowhere, so no summary or rate changes with it. Example (test fixture with `conforming` `["error"]`): `{"std":{"state":"unknown","value":"wrap","conforms":false}}` |

Source (`sources` value). The qualified key is `<file>:<key>`, where `<file>`
is the area file name.

| Field | Type | Meaning |
|---|---|---|
| `type` | string | `vendor_statement` (any document that the maker of the product publishes), `manual` (another name of the same kind, kept as the data wrote it; read it as `vendor_statement`), `tested` (the contributor's own test), `experience` (known from using the product; it may have no other field). Strength: `vendor_statement` > `tested` > `experience` |
| `url` | string | https URL; present for `vendor_statement` and `manual` that have an address. Absent: a document without an address (a printed manual, a help file installed with the tool), given by `title` alone; a page shows the title as text |
| `url_linked` | boolean | present only as `false`, when the host, path prefix or query of `url` is not listed for the product in `policy/source-hosts.json`; a page shows such an address as text, not as a link. Absent: the address passes the list (a page still checks it with its own copy of the list). Example: `{"type":"vendor_statement","url":"https://docs.other.example/a.html","url_linked":false}` |
| `title` | string | document title (always present on a `vendor_statement` or `manual` without `url`) |
| `revision` | string | document revision |
| `version_tested` | string | for `tested`: version that was tried, as the product's About box shows it (a version id by its pattern; it need not be one of the product's `versions`, and orders nothing) |
| `method` | string | for `tested`: how it was tried |

### Row states

The state of an item for a product and variant comes from its item statement alone:
`support[<product>][<item>].effective[<variant>]` when present, else `unknown`. The state of a row in the
overview, for a product and a variant (`tools/compat/derive.py`, `row_result`), is derived from the states of
the row's items that are not marked `restriction` (`derive.counted`; an item marked `restriction` keeps its own
state but does not make its row unknown or partial). No row state is used for an item, so nothing loops back.
The row statements of `support/<product>/_rows.json` take no part in any published state and are not
published, and the counts `unreviewed_statements` and `unreviewed_removed` of an overview product do not
count them (Product below).

Comparing two products by rows needs no new field: the overview has, for every row, product and variant,
the row state (Row status below). A comparison by items uses the item states of the section files
(`support`, as above).

## `v1/overview.json`

```json
{"format_version":1,"source_commit":null,"generated_at":null,"data_updated_at":null,"edition":"4",
 "denominator_states":["active","deprecated","deleted"],"data_insufficient_below":0.5,
 "count_unreviewed":true,"accept_tested":true,
 "categories":[{"id":"literals","rows":4}],"row_counts":{"rows":9,"ed4_element":0,"other":9},
 "rows":[{"id":"alpha.lit.two","order":2,"main_section":"alpha.lit","category":"literals",
   "ed4_element":false,"row_state":"active",
   "label_en":"demo literal form two","label_ja":"デモのリテラル形式 2","in_denominator":true,
   "items":[{"item":"alpha.lit.two","page":"index","section":"alpha.lit"}],
   "status":{"demo-alpha":{"std":{"state":"yes","basis":"items"},
                           "lite":{"state":"no","basis":"items"}}}}],
 "products":[{"id":"demo-alpha","vendor":"Demo Vendor A","name":"Demo PLC Studio A","short_name":"Demo A",
   "default_variant":"std","latest_version":"V3","unreviewed":false,"unreviewed_statements":0,
   "unreviewed_removed":0,
   "variants":{"std":{"totals":{"total":9,"yes":6,"partial":0,"no":1,"unknown":2,
     "unknown_at_most_partial":0,"unknown_at_least_partial":0,"conflicts":0,"known":7,
     "compliance":0.6667,"known_ratio":0.7778,"data_insufficient":false},
     "categories":{"literals":{"total":4,"...":0}},
     "by_ed4_element":{"ed4_element":{"total":0,"...":0},"other":{"total":9,"...":0}}}}}],
 "unreferenced_rows":{"off_page":["demo.sfc.step","demo.sfc.step_removed"],"other":["demo.type.without_item"]}}
```

Top level:

| Field | Type | Meaning |
|---|---|---|
| `format_version`, `source_commit`, `generated_at`, `data_updated_at` | | as in a page file |
| `edition` | string | `4`: the rows are the features of IEC 61131-3 edition 4. The data is based on IEC 61131-3; where editions 3 and 4 differ, it follows edition 4. `ed4_element` marks the rows that edition 3 does not have. The labels are our own words. |
| `denominator_states` | array | row states counted in the denominator (`policy/compliance.json`) |
| `data_insufficient_below` | number | known ratio below which a product is marked as having too little data |
| `count_unreviewed` | boolean | unreviewed statements are counted |
| `accept_tested` | boolean | `tested` and `experience` sources are accepted |
| `categories` | array | `id` of each category present and its number of denominator `rows` |
| `row_counts` | object | denominator rows: `rows` (all of them), `ed4_element` (those that are elements of edition 4) and `other` (the rest; `ed4_element` + `other` = `rows`). Example from the repository: `{"rows":943,"ed4_element":80,"other":863}` |
| `rows` | array | every row of the row master, in master order |
| `products` | array | per product figures, in the same display order as the `products` of a page file |
| `unreferenced_rows` | object | rows that no item refers to: `off_page` (categories without a section on the pages, expected) and `other` (to be explained) |
| `notices` | object | absent by default (a build without `notices` in `policy/display.json`). Texts for the site: `own_products` (the ids of the owner's own products, as marked by `own_product`), `own_product_en`, `own_product_ja` (that such a product is the owner's own), `contact_en`, `contact_ja` (how makers and others ask for a correction or the removal of data) and `contact_url` (the address of that Issue form on the repository of `policy/automerge.json`, `https://github.com/<repository>/issues/new?template=page.yml&page=compat`). It is in the overview because the site bundles the overview (`overview.js`), not the manifest |

Row:

| Field | Type | Meaning |
|---|---|---|
| `id` | string | row id |
| `order` | integer | position of the row in the row master `spec/rows.json`, from 1 (the `rows` array has the same order); a page lists the rows of a group in this order |
| `main_section` | string or null | the section key under which a page lists the row; null when no item refers to the row, exactly for the rows of `unreferenced_rows` (a page then lists it under its `category`). A row that one item refers to, when that item refers to no other row, has the section of that item. Otherwise it is the section with the most items that refer to the row; on a tie the build takes, in this order, a section whose first part fits the row's category, then a section with an item whose last id part names the row's `label_en`, then the section whose key begins the row's id, then the first by name (`tools/compat/build.py` `main_sections`). Example: `"stdfunc.arithmetic.extensible"` |
| `category` | string | one of 16 categories |
| `ed4_element` | boolean | the row is an element of edition 4 (edition 3 does not have the feature). Example: `true` on 80 rows of the repository. |
| `row_state` | string | `active`, `deprecated`, `deleted` |
| `label_en`, `label_ja` | string | short label in our own words |
| `in_denominator` | boolean | the row is counted in the denominator |
| `aspects` | array | aspects of the row (absent when none) |
| `mirror_of` | object | `row` and optional `aspect` this row repeats (absent when none); the state is still derived separately |
| `items` | array | items that refer to the row: `item`, `page`, `section`, `aspect` |
| `status` | object | product id -> variant id -> row status |

Row status:

| Field | Type | Default when absent | Meaning |
|---|---|---|---|
| `state` | string | | `yes`, `partial`, `no`, `unknown` |
| `basis` | string | | where the state comes from: always `items` (derived from the item states of the row, as in "Row states") |
| `bound` | string | none | for `unknown`: `at_most_partial` (some item is known to be partial or no) or `at_least_partial` (an aspect is known to be partial) |
| `conflict` | boolean | false | not written (an item answer decides its row); a reader can ignore it |

Product:

| Field | Type | Meaning |
|---|---|---|
| `id`, `vendor`, `name`, `short_name`, `default_variant`, `latest_version`, `unreviewed` | | as in a page file |
| `unreviewed_statements` | integer | item statements new or changed since the owner's last review |
| `unreviewed_removed` | integer | item statements present at the last review and gone now |
| `url`, `url_linked` | | as in a page file |
| `own_product` | boolean | as in a page file (present only as `true` on the owner's own product) |
| `variants` | object | variant id -> `totals`, `categories` (category id -> counts) and `by_ed4_element`: `ed4_element` (counts over the denominator rows that are elements of edition 4) and `other` (counts over the other denominator rows). The two records add up to `totals` (`total`, `yes`, `partial`, `no`, `unknown`, the unknown bounds and `conflicts`); `compliance` and `known_ratio` of each record are taken over its own `total`, so `other.compliance` is the share over the rows that edition 3 has. Example: `"by_ed4_element":{"ed4_element":{"total":80,"yes":0,"...":0},"other":{"total":863,"yes":0,"...":0}}`. |

Counts:

| Field | Type | Meaning |
|---|---|---|
| `total` | integer | rows in the denominator (N) |
| `yes`, `partial`, `no`, `unknown` | integer | rows by state |
| `unknown_at_most_partial`, `unknown_at_least_partial` | integer | unknown rows with a bound |
| `conflicts` | integer | always 0 (no row is marked as a conflict) |
| `known` | integer | yes + partial + no (Y) |
| `compliance` | number or null | yes / total, 4 decimals; null when total is 0 |
| `known_ratio` | number or null | known / total, 4 decimals; null when total is 0 |
| `data_insufficient` | boolean | `known_ratio` is below `data_insufficient_below` (true when total is 0). The figures are shown anyway |

### Elements of edition 4

The data is based on IEC 61131-3; where editions 3 and 4 differ, it follows edition 4. The row
master `spec/rows.json` marks each row with `ed4_element`: `true` on the 80 rows of the repository that are
elements of edition 4 (features that edition 3 does not have), `false` on the others. The build publishes
the mark on every row of the overview and on every row reference of a section file, so a page can mark a
row from either file alone. Each denominator row is in one of two groups:

| Group | Meaning |
|---|---|
| `ed4_element` | the row is an element of edition 4 (`ed4_element` is `true`) |
| `other` | every other row (edition 3 has the feature) |

`row_counts` gives the number of denominator rows of each group and of all of them. `by_ed4_element` has,
per product and variant, the counts record of the rows of each group (only denominator rows, as in
`totals`). The two records add up to `totals` (`total`, `yes`, `partial`, `no`, `unknown`, the unknown
bounds and `conflicts`); `compliance` and `known_ratio` of each record are taken over that record's own
`total`. Both groups are always written, also a group with no row (`total` 0, `compliance` and
`known_ratio` null). `totals` and `categories` count every
denominator row. A page can show the share over the rows that edition 3 has
(`by_ed4_element.other.compliance`) next to or instead of the share over all rows, and count the elements
of edition 4 apart (`row_counts.ed4_element`), so that a product that follows edition 3 is not read as
missing them.
Example (repository build; two rows and one product, fields other than these left out):

```json
{"row_counts":{"rows":943,"ed4_element":80,"other":863},
 "rows":[{"id":"common.character_set.iso10646","ed4_element":false},
         {"id":"literals.u_prefix_one_character","ed4_element":true}],
 "products":[{"id":"codesys","variants":{"default":{"by_ed4_element":{
   "ed4_element":{"total":80,"yes":4,"...":0},"other":{"total":863,"yes":412,"...":0}}}}}]}
```

## `v1/renames.json`

Optional (see "What an absent file means" below). It lets a
page follow an old link `#compat-section:<key>` or `#compat-item:<id>` after
`rename-section`, `rename-item` (also `--merge`), `split-item` or
`move-section` (`docs/operations.md` chapter 10). Example: the output of a
build of the test fixture `tests/fixtures/valid` after `rename-section
alpha.func -> alpha.function`, `rename-item alpha.lit.one -> alpha.lit.first`,
`rename-item alpha.lit.first -> alpha.lit.uno`, `split-item beta.obj.make ->
beta.obj.make_class, beta.obj.make_block` and `rename-item --merge
beta.obj.call -> beta.obj.make_class` (the file exactly as written;
`tests/test_rename_history_output.py` compares it):

```json
{"format_version":1,"source_commit":null,"generated_at":null,"data_updated_at":null,"sections":{"alpha.func":["alpha.function"]},"items":{"alpha.func.name_form":["alpha.function.name_form"],"alpha.func.symbol_form":["alpha.function.symbol_form"],"alpha.lit.first":["alpha.lit.uno"],"alpha.lit.one":["alpha.lit.uno"],"beta.obj.call":["beta.obj.make_class"],"beta.obj.make":["beta.obj.make_class","beta.obj.make_block"]},"section_pages":{"alpha.function":"index","alpha.lit":"index","beta.obj":"oo"}}
```

| Field | Type | Meaning |
|---|---|---|
| `format_version`, `source_commit`, `generated_at`, `data_updated_at` | | as in a page file |
| `sections` | object | old section key -> array of the current section keys it leads to (one in practice; a key is renamed or merged into one key). Empty object when no key was renamed |
| `items` | object | old item id -> array of the current item ids it leads to: one after a rename or a merge (`rename-item --merge`), two or more after a split, in the order of the split |
| `section_pages` | object | every current section key -> page id of the page that holds it (the page of the first item of the key in data order) |

Rules (the build guarantees them; a reader may rely on them):

- The values are final: chains (a -> b, later b -> c) are followed by the
  build, so `items["a"]` is `["c"]`. Every value names a current key or id;
  an old key or id none of whose targets exists any more is left out.
- No key of `sections` is a key of `section_pages`, and no key of `items` is
  a current item id: an old id or key is never reused.
- The section of a current item id is the longest key of `section_pages`
  that is a dot-prefix of the id (an item id is `<key>.` + name). `rename-section`
  and the strict drift check keep section keys from being dot-prefixes of each
  other, so normally only one key matches.
- Map keys match the patterns of section keys and item ids (lower-case letter
  first; at most 20,000 entries per map; at most 2,000 ids per array); values
  are keys, ids and page ids only, no text of the data. Keys such as
  `constructor` or `toString` are valid ids, so look them up only as own
  properties (`Map`, `Object.create(null)` or `hasOwnProperty`), never as
  `obj[key]` on a plain object: the key comes from the address bar.
- Size: the page-side limit of a page summary (`page` in
  `dist.page_side_max_bytes`); the build fails above half of it, like for the
  other files.

How a page resolves a link (`<key>` or `<id>` from the address):

1. `#compat-section:<key>`: when the page has the key, that section. Otherwise,
   when `section_pages` has the key, open `<that page>.html#compat-section:<key>`.
   Otherwise, when `sections` has the key, do the same with its (first) current
   key. Otherwise the link is not resolved.
2. `#compat-item:<id>`: when the page has the item, the item itself. Otherwise the
   current ids are `items[<id>]` when present, else `[<id>]`. With one current
   id, find its section key (longest dot-prefix, rule above) and its page in `section_pages`, and
   open `<page>.html#compat-item:<current id>`. With two or more (a split),
   show the list of the current ids, each linked the same way. When no
   section key is found the link is not resolved.

What an absent file means: a manifest without a `renames` entry or a bundled
snapshot without `renames.js` gives no rename data; old links stay
unresolved. It is not an error, and a reader that does not use `renames` can
leave it out.

## Snapshot files (bundled with the site)

`python -I -B compat.py export-snapshot --dist <build output> --page <page> --out <dir>`
writes one summary script and one script per section key of the page. Each
file is exactly one statement: `globalThis.<name> = <JSON>;` where `<JSON>`
is `json.dumps(payload, ensure_ascii=True, allow_nan=False)` (compact
separators), so the file is ASCII and no string can end the statement. The
summary script is loaded with `defer`; a section script is loaded when its
`details` is first opened under `file:` or when the published files cannot be
fetched.

| File | Global name | Payload |
|---|---|---|
| `<page>.summary.js` | `iecCompatV1_<page>_summary` | `format_version`, `kind` = `summary`, `page`, `source_commit`, `generated_at`, `products` (`id`, `short_name`, `default_variant`, `unreviewed`; in the order of the page summary's `products`), `sections` (key -> `item_count`, `feature_count`, and `shown_count` when the page summary has it), `summary` (as in the page summary) |
| `<page>/<key>.js` | `iecCompatV1_<page>$<key>` with every `.` of the key written as `$` | `format_version`, `kind` = `section`, `page`, `section` (the key), `source_commit`, `generated_at`, `section_data` (the whole section file) |

Each section script assigns its own global name; there is no registration
function. Page ids and keys never contain `$`, so the first `$` separates the
page from the key, two keys never share a name, and no section name equals a
summary name. The exporter checks every key and path listed in the page
summary (key pattern with a full match, the limits above, path equal to
`v1/sections/<page>/<key>.json`, size and SHA-256 equal to the listing) and
refuses the page otherwise (`snapshot-bad-value`, `snapshot-section-missing`,
`snapshot-section-mismatch`). The section scripts are written into a new
directory that then replaces `<out>/<page>/`, so scripts of removed keys do
not stay behind; it refuses (`snapshot-out-unexpected-content`) when
`<out>/<page>/` holds anything other than section scripts.

The snapshot carries the product order of the build it was exported from.
After the owner changes `policy/display.json`, the bundled snapshot keeps the
old order until it is exported again; `site-keys --strict` reports such a
snapshot as `drift-snapshot-differs`.

Export from a build of the owner-reviewed tree
(`build --tree R --reviewed-tree R --source-commit <reviewed_through>`), so that
the snapshot holds reviewed content and records that commit.

### Overview script (opt-in)

`python -I -B compat.py export-snapshot --dist <build output> --overview --out <dir>`
writes `<dir>/overview.js` (and nothing else; `--page` and `--overview` exclude
each other). It is one statement with the same serialisation as above:

| File | Global name | Payload |
|---|---|---|
| `overview.js` | `iecCompatV1_overview` | the whole content of `v1/overview.json`, unchanged |

The name is checked with a full match (`tools/compat/layout.py`
`OVERVIEW_GLOBAL_RE`); it cannot equal a summary name (no `_summary` suffix) or a
section name (no `$`). When the manifest lists `v1/overview.json`, the file must
have the listed size and SHA-256 (`snapshot-overview-mismatch`); a missing file
is `snapshot-overview-missing`. The size limit is `snapshot_overview` in
`policy/limits.json` (4 x the 20-product measurement, refused above half,
`snapshot-too-large`). The script replaces an existing `overview.js` in one
rename; nothing is written on failure.

### Rename script

`python -I -B compat.py export-snapshot --dist <build output> --renames --out <dir>`
writes `<dir>/renames.js` (and nothing else; `--page`, `--overview` and
`--renames` exclude each other), with the same serialisation as above:

| File | Global name | Payload |
|---|---|---|
| `renames.js` | `iecCompatV1_renames` | the whole content of `v1/renames.json`, unchanged |

The name is checked with a full match (`RENAMES_GLOBAL_RE`); it cannot equal a
summary or section name (same argument as for the overview), and a page id
`renames` gives `renames.summary.js` and `renames/`, not `renames.js`. The file
must have the size and SHA-256 of its manifest entry
(`snapshot-renames-mismatch`); a missing file is `snapshot-renames-missing`.
The size limit is that of the summary scripts (`snapshot_summary`; refused
above half, `snapshot-too-large`). Unlike `overview.js`, the strict drift
check (`site-keys --strict`) expects `renames.js` on every site and reports
it missing (`drift-snapshot-missing`) or stale (`drift-snapshot-differs`).

## Moving a section, renaming keys

The paths follow the data (`docs/operations.md` chapter 10):

- `move-section` changes only the items' `page`. After the next build the section file is
  `v1/sections/<new page>/<key>.json`; `v1/sections/<old page>/<key>.json` is no longer written, and the
  key leaves the `sections` of `v1/pages/<old page>.json` and joins those of `v1/pages/<new page>.json`.
  Item ids, statements and the global names of the snapshot scripts other than the page part stay.
- `rename-section` changes the key: the section file, the snapshot script `<page>/<key>.js`, its global name
  and every item id of the section change. `rename-item` and `split-item` change item ids;
  `rename-item --merge` removes an item id in favour of another existing one.
- The rename history of the data repository (`spec/renames.json`) is published, resolved, as
  `v1/renames.json` (above) and bundled as `renames.js`; with it a reader resolves an old
  `#compat-section:<key>` or `#compat-item:<id>` and finds the page that now holds a key. The
  commands do not write `renamed_from` on items (the field is for items that carry it already; such old ids
  are also listed in `items` of `v1/renames.json`).

## Demo data

The published files have no demo flag. Product ids starting with `demo-` are
reserved for fixtures: the validator reports `demo-product-outside-tests` for a
product file whose id starts with `demo-` when the tree lies outside the
repository's `tests/` directory, so such a product (and, through
`ref-unknown-product`, any support directory for it) cannot reach a published
build of the real tree. A reader may therefore treat a `demo-` product id as
demo data.
