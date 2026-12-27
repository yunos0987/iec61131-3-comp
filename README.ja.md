# iec61131-3-comp

PLC のプログラミング製品が IEC 61131-3 にどこまで対応しているかのデータです。誰でも編集できます。
データは IEC 61131-3 をもとにし、第 3 版と第 4 版で違うところは第 4 版に従います。第 3 版にない第 4 版の要素には印があります（80 行）。行 id は番号ではなく名前です
（例: `stdfunc.time.add.add_durations`）。`spec/rows.json` では、第 4 版の要素の行に `ed4_element` の印があります。
English: [README.md](README.md)

データは[対応表](https://www.graviness.com/iec_61131-3/compat.html)で製品ごとに見られます。対応表は記事
[IEC 61131-3 ST言語](https://www.graviness.com/iec_61131-3/) の一部です。

IEC の適合宣言でも、メーカーの公式見解でもありません。不特定の投稿者による情報で、誤りを含むことが
あります。製品名は各社の商標です。
製品は名前の順に並べ、並び順は対応の度合いを表しません。
メーカーほかどなたでも訂正や削除を頼めます: [訂正・削除の依頼](CONTRIBUTING.md#訂正削除の依頼)。

## 構成

| 場所 | 内容 |
|---|---|
| `spec/rows.json` | 機能の行（行 id は番号ではなく名前。第 4 版の要素 80 行は `ed4_element` が true。見出しは自分たちの言葉。準拠率の分母） |
| `items/` | 記事ページの節に属する細かい項目 |
| `products/` | 製品、派生、バージョン |
| `support/<製品>/` | 項目ごとの記述（`<領域>.json`）と行ごとの記述（`_rows.json`） |
| `policy/` | 上限値、自動マージの規則、出典ホスト、確認の状態 |
| `schema/`、`tools/`、`tests/` | 構造の規則、検査器、ビルド、自動化とそのテスト |

## 投稿

[CONTRIBUTING.md](CONTRIBUTING.md) を読んでください。検査を通った投稿は自動でマージされ、オーナーが
後で確認します。一部の変更はオーナーの確認を待ちます。
自動マージが動くのは `policy/automerge.json` の `enabled` が `true` のときだけです。`false` の間の投稿は
保留（`halted-switch`）になり、オーナーが `true` にした後で判定し直します。
記事ページの記述への提案は、Issue フォーム「ページの記述への提案」を使ってください。
記事ページの問題の指摘や記事についての質問は、Issue フォーム「記事ページへの問題の指摘・質問」を使ってください。
1 つの製品の多くの回答をまとめて送るとき（フォーム「まとめて回答」、`compat.py template` で作るひな形、
すべて書いた例、1 つの pull request の上限）: [まとめて多くの回答を送る](CONTRIBUTING.md#まとめて多くの回答を送る)。
メーカーとその社員の方は、[メーカーとその社員の方へ](CONTRIBUTING.md#メーカーとその社員の方へ) を読んでください。

## コマンド

Python 3.12 以降（標準ライブラリだけを使います）。

- 検査: `python -I -B compat.py validate .`
- テスト: `python -I -B -m unittest discover -s tests -t .`
- ビルド: `python -I -B compat.py build --tree . --reviewed-tree <フォルダ> --out <フォルダ>`
- 公開形式: `docs/dist-v1.md`。判定基準: `docs/judging.md`
- オーナーの運用: `docs/operations.md`
- ライセンス: このリポジトリで自分たちが書いたものはすべて CC0 1.0。データ（`items/`、`support/`、`products/`、
  `spec/`）、コードと検査（`compat.py`、`tools/`、`tests/`、`schema/`、`policy/`）、文書とフォーム（`docs/`、
  README、`CONTRIBUTING.md`、`SECURITY.md`、`.github/`）が対象。`LICENSE` を見てください
- 投稿者から集める情報と削除の頼み方: [集める情報](CONTRIBUTING.md#集める情報)
