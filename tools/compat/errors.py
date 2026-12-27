"""Findings and the fixed list of reason codes.

A finding never contains a data value: only a reason code, a tree-relative
file path and a JSON-pointer-like location built from schema property names,
validated keys and array indexes. Findings about a renamed id or key also
carry a hint: the current id(s) or key, read from the tree's own rename
history (spec/renames.json) and checked against its items. A display finding's
hint names the offending character only by its code point (U+XXXX) or the
fixed url marker found (tools/compat/display.py explain), never the text.
"""

from dataclasses import dataclass

# code -> one-line description (English). Every code emitted by the tools is
# listed here; tests check that unknown codes are never produced.
REASONS = {
    # hardened JSON reading
    "json-too-large": "file is larger than limits.json json.max_file_bytes",
    "json-bom": "file starts with a byte order mark",
    "json-not-utf8": "file is not valid UTF-8",
    "json-too-deep": "nesting deeper than limits.json json.max_depth",
    "json-syntax": "JSON syntax error",
    "json-duplicate-key": "an object has the same key twice",
    "json-nan": "NaN, Infinity or -Infinity literal",
    "json-number-too-long": "a number literal is longer than limits.json json.max_number_chars",
    "json-number-range": "a number literal overflows to infinity",
    "json-lone-surrogate": "a string or key contains an unpaired surrogate code point",
    # schema files themselves
    "schema-missing": "a required schema file is missing",
    "schema-unknown-keyword": "a schema uses a keyword the validator does not implement",
    "schema-untyped-string": "a string schema has no display type, enum, const, pattern or format",
    "schema-object-open": "an object schema does not state additionalProperties",
    "schema-free-map-without-key-pattern": "a map schema has no propertyNames pattern",
    "schema-one-of-ambiguous": "oneOf branches must each have a distinct single type",
    "schema-pattern-unanchored": "a pattern does not start with ^ and end with $",
    "schema-bad-ref": "a $ref does not resolve or has sibling keywords",
    "schema-unknown-format": "unknown format value",
    "schema-unknown-display-type": "display names a type that limits.json does not define",
    "schema-bad-keyword-value": "a keyword has a value of the wrong kind",
    # schema validation of data
    "schema-type": "wrong JSON type",
    "schema-required": "a required property is missing",
    "schema-additional-property": "a property that the schema does not allow",
    "schema-property-name": "a map key does not match its pattern",
    "schema-enum": "value is not one of the allowed values",
    "schema-const": "value differs from the required constant",
    "schema-pattern": "string does not match its pattern",
    "schema-min-length": "string is too short",
    "schema-max-length": "string is too long",
    "schema-minimum": "number is too small",
    "schema-maximum": "number is too large",
    "schema-min-items": "array has too few items",
    "schema-max-items": "array has too many items",
    "schema-unique-items": "array items are not unique",
    "schema-min-properties": "object has too few properties",
    "schema-max-properties": "object has too many properties",
    # display strings
    "display-control": ("control character (the hint names it, for example U+0009 for a TAB): write a space "
                        "instead; a line break is allowed only in notes, method and criteria (the forms turn a TAB "
                        "or line break of a one-line answer into a space by themselves)"),
    "display-bidi": "bidirectional control character (the hint names it as U+XXXX): delete it; it can disguise text",
    "display-zero-width": ("zero-width or invisible character (the hint names it as U+XXXX): delete it; it can "
                           "disguise text"),
    "display-format": "other invisible format character (the hint names it as U+XXXX): delete it",
    "display-private-use": "private use character (the hint names it as U+XXXX): write the sign in words instead",
    "display-unassigned": "unassigned code point (the hint names it as U+XXXX): delete it",
    "display-not-nfc": "string is not in Unicode NFC: type the accented letters again, or paste the text as plain text",
    "display-empty": "empty string: write the text, or leave the field out",
    "display-whitespace": "leading or trailing whitespace: delete the spaces or line breaks at the start and end",
    "display-too-long": "string longer than its display type allows: shorten it (the forms state the limit of each field)",
    "display-charset": ("character outside the charset of the display type (the hint names it as U+XXXX): ids, "
                        "versions and values take ASCII only; texts take letters of living scripts and common "
                        "signs, but not, for example, the no-break space U+00A0 (write a space) or emoji (write "
                        "words)"),
    "display-url-like": ("text contains http, www. or :// (the hint names which); between backticks: ://, a www. "
                         "prefix, // before a host name or mailto:. Put an address in the source URL field, and "
                         "reword other text (the word http in any case is refused, also inside HTTPS)"),
    "display-host-like": ("text contains a sequence that looks like a host name or IP address; in notes, method and "
                          "other texts of several lines, put code such as `fb1.out` between backticks (also a version "
                          "such as `3.5.20.0`); titles and locations take it as it is"),
    # URLs
    "url-too-long": "URL longer than limits.json url.max_length (300 characters): leave out the part after # or "
                    "cite the page that contains the section",
    "url-non-ascii": "URL contains a non-ASCII character: send the address as the browser copies it (letters "
                     "such as ä written as %C3%A4)",
    "url-whitespace": "URL contains a space or control character: write each space as %20 (copy the address from "
                      "the address bar of the browser)",
    "url-backslash": "URL contains a backslash: write / instead",
    "url-scheme": "scheme is not https: send the https address of the page (most vendor pages have one)",
    "url-not-canonical": "URL differs from its canonical form: write the host in lower case, %xx with upper-case "
                         "letters (%2F, not %2f), no %xx for letters and digits, no empty ? or # at the end, no "
                         "/./ or /../ in the path",
    "url-userinfo": "URL contains user information (name@ before the host): leave it out",
    "url-port": "URL contains a port (:443 or similar after the host): leave it out",
    "url-host-invalid": "host is empty, an IP address or malformed: send the address with the host name of the "
                        "vendor's site",
    "url-encoded-slash": "URL contains an encoded slash or backslash (%2F or %5C): write / instead",
    "url-query": "the query (after ?) is not listed for this host: the address is accepted and shown as text, "
                 "not as a link (not a refusal; the owner can list the host so that it becomes a link)",
    "url-host-not-listed": "the host is not listed for this product in policy/source-hosts.json: the address is "
                           "accepted and shown as text, not as a link (not a refusal; the owner can list the host "
                           "so that it becomes a link)",
    "url-path-prefix": "the path does not start with a listed prefix for this host: the address is accepted and "
                       "shown as text, not as a link (not a refusal)",
    # tree layout
    "tree-missing-file": "a required data file is missing",
    "tree-unexpected-file": "a file or directory that the layout does not allow (support/<product>/ holds only "
                            "<area>.json and _rows.json: keep the list items.tsv and answers.tsv of template outside "
                            "it)",
    "tree-not-regular-file": "a symlink or other non-regular file",
    "policy-missing": "a required policy file is missing",
    # cross references and whole-tree rules
    "id-duplicate": "the same id appears twice",
    "mirror-self": "mirror_of names the row itself",
    "limits-unknown-charset": "a display type in limits.json names a charset that is not defined",
    # policy/display.json (optional; the order of the products arrays of the published files)
    "product-order-duplicate": "policy/display.json names a product id twice (in first, in last, or in both): "
                               "keep it once, in the list where the product is to be shown",
    "product-order-unknown-id": "[note] policy/display.json names an id that is not a product of products/ (the "
                                "hint names it); the id is ignored: correct the spelling or remove the id",
    "product-order-unplaced": "[note] a product is in neither first nor last of policy/display.json (the hint names "
                              "it), so it is shown between the two lists, sorted by id: add its id to first or last "
                              "where it is to be shown",
    "own-products-unknown-id": "[note] own_products of policy/display.json names an id that is not a product of "
                               "products/ (the hint names it); the id is ignored, so no product is marked as the "
                               "owner's own for it: correct the spelling or remove the id",
    "area-file-mismatch": "area field differs from the file name",
    "product-file-mismatch": "product id differs from the file name",
    "support-product-mismatch": "product field differs from the support directory name",
    "ref-unknown-row": "reference to a row that does not exist",
    "row-id-section-key": "spec/rows.json: a row id equals a section key (the section of an item or the key of a "
                          "heading of spec/headings-without-items.json, a dotted prefix of one, either with the page "
                          "id in front, or a page id): give the row another name",
    "ref-unknown-item": "statement for an item that does not exist",
    "ref-unknown-area": "support file for an area that does not exist",
    "ref-unknown-product": "reference to a product that does not exist",
    "ref-unknown-variant": "reference to a variant the product does not define",
    "ref-unknown-version": "version_added or version_removed names a version the product does not define: write "
                           "one of the version ids of products/<product>.json exactly, or leave the field empty",
    "ref-unknown-source": "src refers to a source key that the file does not define",
    "aspect-required": "reference to a row with aspects lacks an aspect",
    "aspect-unknown": "aspect is not one of the aspects of the row",
    "behavior-has-rows": "a behavior item refers to rows",
    "feature-rows-not-mirror-group": "a feature item refers to rows that are not one mirror group",
    "item-criterion-required": "a feature item lacks criterion or criterion_en",
    "item-choices-on-feature": "choices are only allowed on behavior items",
    "item-conforming-on-feature": "conforming is only allowed on behavior items",
    "item-conforming-not-a-choice": "an entry of conforming is not one of the item's choices (or the item has no choices)",
    "item-conforming-basis": "an item with conforming must have basis standard (the standard constrains its value)",
    "item-restriction-on-behavior": "restriction is only allowed on feature items",
    "item-choice-label-not-a-choice": ("a key of choice_labels or choice_labels_en is not one of the item's choices, "
                                       "or it is other (the build gives other a fixed label)"),
    "item-choice-label-missing": ("[note] a choice other than other has no label in choice_labels or "
                                  "choice_labels_en (the pointer names the field and the choice); the site shows "
                                  "the choice name instead: add a short label"),
    "item-choice-label-one-language": ("[note] a name has a label in choice_labels or in choice_labels_en but not "
                                       "in both (the pointer names the field that has it and the name), so the "
                                       "pages of the other language have no label of their own for it: add the "
                                       "label in the other language"),
    "row-restriction-only": ("[note] every feature item that refers to this row (or to this aspect of it, named "
                             "after the pointer) is marked restriction; such items take no part in row states, so "
                             "the row stays unknown for every product: add an item that is not a restriction, or "
                             "check the references"),
    "rename-conflict": "renamed_from names a current item or an id claimed twice",
    "rename-history-conflict": "an item uses an id that spec/renames.json records as an old id, or that file records "
                               "the same old id or key twice",
    "rename-history-cycle": "spec/renames.json renames an id or key back to one it was renamed from",
    "ref-renamed-item": "statement or exception for an item id that was renamed; the finding names the current id",
    "ref-split-item": "statement or exception for an item id that was split; the finding names the current ids "
                      "(state each one)",
    "ref-renamed-section": "an item uses a section key that was renamed; the finding names the current key",
    "ref-unknown-page": "an item names a page id that spec/pages.json does not list",
    "item-id-section-prefix": "an item id does not start with its section key followed by a dot",
    "statement-duplicate": "two statements for the same item or row in one product",
    "statement-wrong-area": "a statement is in the file of another area than its item's: move it to the file that "
                            "the hint names",
    "status-required": "a statement on a feature item or row lacks status",
    "status-on-behavior": "a statement on a behavior item has status",
    "value-on-feature": "a statement on a feature item has value",
    "value-not-in-choices": "value is not one of the choices of the item: use one of them; when none fits, write "
                            "other (when the item lists it) or leave value out, and say it in notes",
    "behavior-statement-empty": "a behavior statement has neither value nor notes",
    "variant-overlap": "two entries of one statement cover the same variant",
    "yes-with-alt-name": ("status yes together with alt_name (alternative names are partial; on an item whose "
                          "criterion says \"in the product's syntax\" another spelling is yes and needs no alt_name)"),
    "no-with-interface": ("status no together with an interface: the interface is the declaration of a function or "
                          "function block that the product has, so leave it out, or choose yes or partial"),
    "partial-without-notes": "status partial without notes",
    "status-no-without-notes": "status no without notes on an item marked restriction: say in notes what the product "
                               "does instead (for example it accepts the construct, or warns only)",
    "version-dates-not-monotonic": "version dates are not in non-decreasing order",
    "version-range-invalid": "version_removed is not later than version_added",
    "version-not-registered": "the product has no registered version yet: version_added and version_removed must "
                              "name a registered version, so leave them empty, or register one with the product "
                              "form (Correct product information) first (version_tested needs no registration)",
    "source-url-required": ("vendor_statement sources (also under the other name manual) need url, or title for a "
                            "document without an address (a manual, chapter or page is given by the title and the "
                            "location)"),
    "limit-without-fixed-limit": ("limit (the number of a limit) is only for an entry with value fixed_limit: write "
                                  "value fixed_limit, or leave limit out"),
    "item-limit-range-without-fixed-limit": "limit_range is only allowed on an item with the choice fixed_limit",
    "limit-on-range-item": ("this item asks for a range of two numbers (marked limit_range): write fixed_limit "
                            "alone and the range in notes, and leave the number (limit) out"),
    "form-bad-limit": ("the number after fixed_limit= in the value field is not a whole number from 1 (digits only, "
                       "no separators, at most 15 digits): write for example fixed_limit=255, or fixed_limit alone "
                       "when you do not know the number"),
    "statement-source-missing": ("a statement has an answer (status, value or notes) but src is []: name the source "
                                 "in src, for example [{\"ref\": \"s1\"}], or set the answer back to null to leave the "
                                 "placeholder unanswered (an unanswered placeholder is exactly {\"status\": null, "
                                 "\"src\": []} or {\"value\": null, \"src\": []})"),
    "source-tested-incomplete": "tested sources need version_tested (the version as the product's About box shows "
                                "it) and method (what you wrote and what the tool said)",
    "demo-product-outside-tests": "a product id starting with demo- outside the tests directory",
    # build and other commands
    "build-reviewed-tree-missing": ("build needs --reviewed-tree pointing to an existing directory: pass . (the data "
                                    "tree itself) to check a build without review marks, or the owner-reviewed tree "
                                    "when publishing (docs/operations.md)"),
    "build-validation-failed": "the tree does not validate; nothing was written",
    "build-output-too-large": "an output file exceeds half of the page-side limit",
    "build-output-schema": "an output file does not match schema/dist-v1.schema.json (tool bug)",
    "build-out-unexpected-content": "the output v1 directory holds files the build does not produce",
    "build-section-name-unusable": "a section key is longer than 120 characters or starts with a reserved device name, "
                                   "so its section file name cannot be written on every platform",
    "build-write-failed": "writing the output failed; <out>/v1 is the complete previous output (or absent when "
                          "there was none) or the complete new one",
    "build-restore-failed": "writing the output failed and renaming the previous output back failed too: the "
                            "finding names the directory under <out> that holds the complete previous output and "
                            "the command that renames it to v1",
    "unicode-version-mismatch": "the running Python has other Unicode tables than the Python version pinned in the "
                                "workflows, so display-unassigned and display-format verdicts may differ",
    "manifest-content-commit-missing": "manifest has no content_commit",
    "manifest-bad-value": "manifest value has the wrong form",
    "manifest-page-mismatch": "a page summary file does not match its manifest entry (size or SHA-256)",
    "snapshot-page-missing": "the page file does not exist in the build output",
    "snapshot-section-missing": "a section file listed in the page summary does not exist in the build output",
    "snapshot-section-mismatch": "a section file differs from its entry in the page summary (size or SHA-256)",
    "snapshot-bad-value": "the page summary lists a section with a bad key or path",
    "snapshot-out-unexpected-content": "the snapshot directory of the page holds files the export does not produce",
    "snapshot-too-large": "a snapshot file exceeds half of the page-side limit",
    "snapshot-overview-missing": "v1/overview.json does not exist in the build output",
    "snapshot-overview-mismatch": "v1/overview.json differs from its manifest entry (size or SHA-256)",
    "snapshot-renames-missing": "v1/renames.json does not exist in the build output",
    "snapshot-renames-mismatch": "v1/renames.json differs from its manifest entry (size or SHA-256)",
    "product-not-found": "the product named on the command line does not exist in the tree",
    "edit-not-found": "the item to rename or split does not exist",
    "edit-target-exists": "the new item id already exists",
    "edit-bad-id": "the new item id does not match the item id pattern",
    "edit-result-invalid": "the tree would not validate after the change; no file was changed",
    "edit-target-historical": "the new id or key was used before and is recorded as an old one in spec/renames.json",
    "edit-section-not-found": "the section key to move or rename is not used by any item",
    "edit-page-unknown": "the target page id is not listed in spec/pages.json",
    "edit-page-same": "the section is already on the target page",
    "edit-section-exists": "the new section key is in use; merging needs --merge",
    "edit-section-prefix": "the new section key is a dot-prefix of another key, or another key is a dot-prefix of it",
    "edit-area-missing": "the new id starts with an area that has no items file",
    "edit-merge-conflict": "rename-item --merge would lose something: the items differ in kind, the old item refers "
                           "to a row the kept item does not, has a mapping exception or renamed_from ids, or a "
                           "product states both items; nothing was written",
    "edit-write-failed": "an edit command could not write a file (read-only or locked); no data file was changed; "
                         "make the named file writable and run the command again",
    "template-exists": "the template output file already exists",
    "usage": "bad command line arguments",
    # submission judgment; the rule (CONTRIBUTING.md, rules 1-12) is given in brackets as "row"
    "base-not-main": "[row 1, reject] the pull request does not target the default branch",
    "author-denylisted": "[row 1, reject] the contributor is listed in policy/denylist.json",
    "too-many-files": "[row 1, reject] more changed files than limits.max_changed_files",
    "files-list-incomplete": "[row 1, reject] the changed-file list does not match the changed_files count",
    "file-status": "[row 1, reject] a file is renamed, copied or changed in mode (only added, modified, removed)",
    "path-not-allowed": "[row 1, reject] a path or extension that no path class of policy/automerge.json allows",
    "path-case-collision": "[row 1, reject] a path differs from another path of the tree only in letter case",
    "file-mode": "[row 1, reject] a file is a symlink, a submodule or executable (only mode 100644)",
    "file-too-large": "[row 1, reject] a file is larger than limits.json json.max_file_bytes",
    "multiple-products": "[row 1, reject] the submission touches more than one product",
    "merge-conflict": "[row 2, reject] the pull request cannot be merged into the default branch (not given by the "
                      "automation's judgments, which hold this case with base-conflict)",
    "too-many-statements": "[row 2, reject] more changed statements than limits.max_statements_per_submission",
    "halted-switch": "[row 3, hold halted] automatic merging is switched off (policy/automerge.json enabled is "
                     "false); once it is switched on, the owner removes hold-halted to have the submission judged "
                     "again",
    "halted-issue": "[row 3, hold halted] an open Issue labelled automerge-halted exists",
    "halted-label": "[row 3, hold halted] the submission carries hold-halted; the owner removes it to re-judge",
    "path-owner-review": "[row 4, hold owner-review] a path whose class waits for the owner (items, spec, policy, "
                         "schema, tools, tests, .github, documents)",
    "host-pending": "[row 5, not given] a source host is not in policy/source-hosts.json; such an address is "
                    "accepted and shown as text",
    "unfavourable-weaker-source": "[row 6, hold owner-review] the contributor's account, of a type other than a "
                                  "person's account (User), made an unfavourable change backed by a weaker source "
                                  "type while unfavourable_weaker_source is hold",
    "statements-deleted": "[row 7, hold owner-review] the contributor's account, of a type other than a person's "
                          "account (User), deleted more statements than limits.max_deleted_statements while "
                          "product_changes.statements_deleted is hold",
    "file-deleted": "[row 7, hold owner-review] a data file of an existing product is deleted while "
                    "product_changes.file_deleted is hold",
    "version-removed": "[row 7, hold owner-review] a version of an existing product is removed or renamed while "
                       "product_changes.version_removed is hold",
    "product-url-changed": "[row 7, hold owner-review] the url of an existing product changed while "
                           "product_changes.url_changed is hold",
    "product-variants-changed": "[row 7, hold owner-review] variants or default_variant of an existing product "
                                "changed while product_changes.variants_changed is hold",
    "product-name-changed": "[row 7, hold owner-review] vendor, name, short_name or st_name changed while "
                            "product_changes.display_names is hold",
    "product-aliases-changed": "[row 7, hold owner-review] aliases changed while product_changes.aliases is hold",
    "product-versions-added": "[row 7, hold owner-review] versions added while product_changes.versions_added is hold",
    "new-product-hold": "[row 7, hold owner-review] a new product while product_changes.new_product is hold",
    "build-failed": "[row 8, hold owner-review] the build of the merge result fails (for example output too large)",
    "author-too-new": "[row 9, hold temporary] the contributor's account, of a type other than a person's account "
                      "(User), is younger than limits.min_account_age_days",
    "author-open-limit": "[row 9] the contributor's account, of a type other than a person's account (User), has "
                         "an older open submission of the same kind (form submissions "
                         "and pull requests that the person opens are counted separately; max_open_per_author of "
                         "policy/automerge.json applies to each). When the automation confirms that it is still open, this submission is closed "
                         "without merging (submit again when the older one is merged or closed, or after closing "
                         "it); otherwise it is held (hold temporary) and judged again every hour",
    "author-daily-limit": "[row 9, hold temporary] the contributor's account, of a type other than a person's "
                          "account (User), reached the merges of this UTC day (form "
                          "submissions only: a pull request that a person opens is outside this limit)",
    "unfavourable-daily-limit": "[row 9, hold temporary] the contributor's account, of a type other than a "
                                "person's account (User): the unfavourable changes of this product today plus this "
                                "submission exceed the limit",
    "new-product-daily-limit": "[row 9, hold temporary] the new products of this UTC day reached the limit",
    "submission-exceeds-daily-limit": "[row 9, hold owner-review] this submission alone exceeds a daily limit "
                                      "(for example, from an account of a type other than a person's account "
                                      "(User), more unfavourable changes for one product than the per-product "
                                      "limit), so waiting would never let it merge",
    "day-count-incomplete": "[row 10, hold retry] the counts of the day are not complete: today's commits reached "
                            "the listing cap, the API did not report the merge commit of an automatic merge, or a "
                            "squash commit of the automation has a trailer paragraph that does not parse",
    "open-count-incomplete": "[row 10, hold retry] a search of the contributor's own Issues and pull requests "
                             "reached its result cap or was reported incomplete, so they cannot be counted",
    "api-error": "[row 10, hold retry] a GitHub API call failed or was rate limited",
    "validator-exception": "[row 10, hold retry] the validator or the build raised an exception",
    "merge-pending": "[row 10, hold retry] GitHub has not computed yet whether the pull request can be merged (also "
                     "after reading the pull request again 3 times, 3 seconds apart)",
    "pull-changed": "[row 10, hold retry] the head commit or the target branch of the pull request changed while it "
                    "was being judged; the new state is judged again",
    "base-conflict": "[row 10, hold retry] since the commit your branch starts from, the default branch changed, "
                     "added or removed a file that this pull request changes (also when git could merge the two "
                     "edits), removed or moved a directory in which this pull request adds or changes a file, or "
                     "GitHub reports that the pull request cannot be merged. Update your branch: merge the default "
                     "branch into it or rebase it onto the default branch, and push. A submission made with the "
                     "form \"Support status of an item\" or \"Several answers at once\" normally needs nothing from "
                     "you: the hourly run applies "
                     "it again on the current data and judges it again at once; when that judgment is merge, it is merged in that run or by the run that this "
                     "run starts right after (if GitHub refuses that merge, the next hourly run tries again); submit "
                     "again only when the comment also names base-conflict-same-statement. A submission made with "
                     "another Issue form, or a \"Several answers at once\" submission with a row that cites two or "
                     "more sources, is not applied again: close the Issue and, once the bot has closed its pull request, submit the form again. "
                     "Until then the hourly run judges it again and holds it",
    "base-conflict-same-statement": "[row 10, hold retry] this submission, made with an Issue form, changes a "
                                    "statement that another submission, merged first, changed too, so it is not "
                                    "applied again automatically. Look at the current page; if your change is still "
                                    "needed, close the Issue and, once the bot has closed its pull request, submit "
                                    "the form again",
    "reapply-check-failed": "[row 10, hold retry] the automation could not apply this Issue-form submission again "
                            "on the current default branch because one of its own checks failed (log event "
                            "reapply-check-failed); nothing was written, and the owner looks at it",
    "files-mismatch": "[row 10, hold retry] the changed-file list of the pull request does not name exactly the paths "
                      "that differ between its head and the commit its branch starts from; nothing was merged, and "
                      "the hourly run judges it again",
    "base-moved": "[row 10, hold retry] the default branch moved between the judgment and the merge, also after "
                  "2 new judgments in the same run; nothing was merged, and the next hourly run judges it again",
    "tree-truncated": "[row 10, hold retry] a tree listing (default branch, pull request head or merge base) was "
                      "truncated or does not match its tree id",
    "base-invalid": "[row 10, hold retry] the tree of the default branch does not validate",
    "policy-changed": "[row 10, hold retry] the policy on the default branch differs from the checked-out policy",
    "merge-refused-not-mergeable": "[row 10, hold retry] GitHub refused the merge because the pull request cannot be "
                                   "merged at the moment (answer 405); nothing was merged",
    "merge-refused-head-moved": "[row 10, hold retry] GitHub refused the merge because the pull request got a new "
                                "commit after it was judged (answer 409); nothing was merged",
    "merge-refused-invalid": "[row 10, hold retry] GitHub refused the merge request as invalid (answer 422); nothing "
                             "was merged",
    "pull-draft": "[after row 1, hold temporary] the pull request is a draft, and GitHub does not merge drafts: mark "
                  "it as ready for review; the next hourly run (or a new push) judges it again",
    "author-unknown": "[before row 1, hold owner-review] the contributor of a bot-created pull request cannot be "
                      "resolved from its Issue",
    "change-unclassified": "[row 12, hold owner-review] a change that no rule merges automatically",
    "merge-queued": "the judgment is merge; the merge runs in the merge job (label merge-queued)",
    "merged-tree-mismatch": "after the merge, the merged commit's tree or parent differs from the judged result (the "
                            "judged default branch tip with the pull request's changes) (halt)",
    "owner-kill-switch": "the owner started the kill-switch workflow (halt)",
    "sweep-cleanup-failed": "the sweep could not finish a closed merge-queued pull request, could not close a "
                            "form Issue that intake rejected, or could not take in a form Issue that intake never "
                            "processed (event cleanup-failed in the log); the judgments and the publish of the run "
                            "still ran",
    "config-placeholder": "policy/automerge.json repository.full_name is still OWNER/REPO; nothing was sent",
    "config-repository-mismatch": "GITHUB_REPOSITORY differs from policy/automerge.json repository.full_name",
    "event-bad": "the event file is missing, unreadable or of the wrong kind",
    "issue-event-ignored": "only newly opened Issues are processed; edits are ignored (open a new Issue)",
    "issue-already-processed": "a pull request for this Issue exists already (open, closed or merged)",
    "manual-issue-bad": "the Issue number given to the intake workflow started by hand is not a whole number from 1 "
                        "to 999999999; nothing was written",
    "manual-issue-missing": "no Issue with this number exists in the repository (or it was deleted); nothing was "
                            "written",
    "manual-issue-pull-request": "the number is that of a pull request, not of an Issue; nothing was written",
    "manual-issue-closed": "the Issue is closed; nothing was written (reopen it first if it is to be taken in)",
    "manual-issue-not-form": "the Issue carries neither the label submission nor page-proposal, so it was not made "
                             "with an Issue form; nothing was written",
    "intake-pull-request-failed": "[hold owner-review] the submission was received, but its pull request could not "
                                  "be created (for example the repository does not allow GitHub Actions to create "
                                  "pull requests); the owner has to act",
    "intake-branch-changed": "[hold owner-review] the branch of this Issue holds something other than the commit "
                             "the automation made for it, so no pull request was created; the owner has to act",
    "form-unknown": "the Issue body does not match the heading sequence of any form",
    "form-heading-in-value": "an answer contains a heading line",
    "form-unexpected-text": "text before the first heading of the form",
    "form-required-missing": "a required answer is empty",
    "form-bad-choice": "a dropdown answer is not one of its options",
    "form-value-multiline": "a choice (dropdown) answer contains a line break: choose one option (a line break in "
                            "a one-line text answer is taken as a space)",
    "form-value-too-long": "an answer is longer than the form allows",
    "form-consent-missing": "the CC0 and own-words consent is not ticked",
    "form-bad-value": "an answer does not have the required form (id, date, number, URL)",
    "form-unknown-product": "the product id does not exist",
    "form-unknown-item": "the item id does not exist",
    "form-unknown-area": "no items file exists for the first segment of the item id",
    "form-product-exists": "a product with this id exists already",
    "form-no-usable-line": ("no line of the answers could be taken (form \"several answers at once\"): correct the "
                            "lines named below and submit the form again as a new Issue"),
    "form-lines-too-long": ("the answers of the form \"several answers at once\" are longer than its 60000 "
                            "characters: send the lines in two or more forms, or paste only the first four columns "
                            "(key, answer, location, note) of the template rows"),
    "line-unknown-key": "the first column is not an item id: copy the item id from the details of the table row",
    "line-bad-answer": "the second column is not yes, partial or no (items with a status): write one of the three",
    "line-duplicate": ("a second line for the same item (named after the code): keep one line for it, or send the "
                       "other answer in a new form"),
    "line-not-checked": "the line could not be checked together with the others: send it again in a new form",
    "line-too-many-sources": ("a ninth source line in a row: one answer cites at most 8 sources; leave this source "
                              "line out, or put an answer line before it to start new sources"),
    "line-source-address-space": ("the address of the source line above seems to go on after a space (as in "
                                  "https://host/a b.html): write the space as %20, as the browser copies the "
                                  "address; the answers below that source line are left out"),
    "line-source-in-location": ("the location holds an address (http:// or https://): put the address on a source "
                                "line above the answer (source: https://... title) and keep only the place in the "
                                "source (chapter, page, table) in the location"),
    "line-limit-in-location": ("fixed_limit followed by a number (also = 255, 1,024 or (255)): the number would "
                               "become the location. Write the number right after an equals sign, without spaces "
                               "or separators, for example fixed_limit=255, or write a word before a location that "
                               "starts with a number (p. 12)"),
    "line-source-title-url-like": ("the title of the source line above holds http, www. or ://: write the address "
                                   "first and the title after it (source: https://... title), and no address in the "
                                   "title; the answers below that source line are left out"),
    "line-bad-limit": ("the number after fixed_limit= is not a whole number from 1 (digits only, no separators, at "
                       "most 15 digits): write for example fixed_limit=255, or fixed_limit alone when you do not know "
                       "the number"),
    "interface-without-answer": ("an interface was sent without an answer, and this product (or a variant you named) has "
                                 "no answer yes or partial to the item yet: send the answer too"),
    "line-interface-empty": ("the word interface without a declaration after it: write for example "
                             "stdfunc.len.len interface len(str: string(255)): int"),
    "form-item-split": "the item id was split into several items; open a new Issue for each current id that the "
                       "source supports (the comment lists them)",
    "publish-up-to-date": "dist already holds a build of this source commit; nothing to do",
    "publish-not-newer": "dist holds a build of a newer source commit; dist never moves backwards",
    "publish-diverged": "the source commit of dist is not an ancestor of the default branch (halt)",
    "publish-build-failed": "the default branch does not validate or build; dist was kept (halt)",
    "publish-content-mismatch": "a file reachable from the new manifest is missing or differs in the content "
                                "commit; the manifest was not updated (halt)",
    "publish-ref-conflict": "dist moved during publishing; nothing was forced",
    "publish-tree-mismatch": "the tree GitHub built from the published files does not have the tree id of the "
                             "build output. For the content tree nothing was committed and dist did not move; for "
                             "the manifest tree dist stays at the new content commit with the previous manifest and "
                             "no manifest commit was made. Readers follow the manifest, so both states are "
                             "consistent",
}


def code(name):
    """Return name when it is a registered reason code (raise KeyError otherwise)."""
    if name not in REASONS:
        raise KeyError(name)
    return name


@dataclass(frozen=True, order=True)
class Finding:
    file: str
    pointer: str
    code: str
    # The current id(s) or key of a renamed one (ref-renamed-*, ref-split-item): taken from spec/renames.json
    # and the items of the tree, never from the submission. Comma-separated for a split. The product-order-*
    # finding and notes of policy/display.json name a product id (checked by the product id pattern). A
    # display-* finding the offending character as U+XXXX or the url marker found (display.explain). A
    # statement-wrong-area finding the file of the item's area (support/<product>/<area>.json, from the tree's
    # product directory and items). "" otherwise.
    hint: str = ""

    def as_dict(self):
        d = {"code": self.code, "file": self.file, "pointer": self.pointer}
        if self.hint:
            d["hint"] = self.hint
        return d

    def as_line(self):
        return "%s\t%s\t%s" % (self.code, self.file, self.pointer) + ("\t" + self.hint if self.hint else "")


def ptr_join(pointer, token):
    token = str(token).replace("~", "~0").replace("/", "~1")
    return pointer + "/" + token
