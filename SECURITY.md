# Security / セキュリティ

## English

Please report security problems privately with GitHub's "Report a vulnerability" button
(Security tab, private vulnerability reporting). Do not open a public Issue for them.

In scope: the workflows under `.github/workflows/`, the tools under `tools/`, and data that
could make the published files unsafe for the pages that read them (scripts, links, very large
or malformed files).

Out of scope: wrong support data. Use the Issue forms or a pull request to correct it.

If automatic merging misbehaves, the owner can stop it at once with the "Halt automatic merging"
workflow (see `docs/operations.md`).

## 日本語

セキュリティの問題は、公開の Issue ではなく、GitHub の「Report a vulnerability」（Security タブの
非公開の脆弱性報告）で知らせてください。

対象: `.github/workflows/` のワークフロー、`tools/` の道具、公開ファイルを読むページを危険にしうる
データ（スクリプト、リンク、巨大なファイルや壊れたファイル）。

対象外: 対応状況の誤り。Issue フォームか pull request で直してください。

自動マージがおかしいときは、オーナーが「Halt automatic merging」ワークフローですぐに止められます
（`docs/operations.md`）。
