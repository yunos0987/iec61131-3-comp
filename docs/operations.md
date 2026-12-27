# Operations / 運用

オーナー向けの日常の手順です。判定の規則は `policy/automerge.json` と `CONTRIBUTING.md`（規則 1〜12）に
あります。

## 1. ラベルと Issue

| ラベル | 意味 | 定期実行（1 時間ごと）の扱い |
|---|---|---|
| `merge-queued` | 判定はマージ。マージ用のジョブ待ち | 1 回 10 件まで（`automation.QUEUED_MAX`）、番号の小さいものから再判定してマージ。残りはラベルのまま、次の定期実行が先に処理する |
| `hold-temporary` | 一時保留（アカウント日数、件数の上限、下書きの pull request） | 1 回 20 件まで再判定（後始末と `merge-queued` の処理が枠を使った分だけ減る）。マージになったら `merge-queued` に変え、次の定期実行がマージする |
| `hold-retry` | API エラーなどで再試行待ち | 同上（`hold-temporary` と合わせて 20 件まで） |
| `hold-owner-review` | オーナーの確認待ち | 対象外 |
| `hold-host-pending` | 出典ホストの登録待ち。使っていない（一覧にないホストのアドレスも受け付け、文字として表示する。規則 5 は使わない） | 対象外 |
| `hold-halted` | 停止中（`enabled` が `false` の間を含む）に判定された投稿 | 対象外。オーナーがラベルを外すと再判定 |
| `rejected` | 却下。人が開いた pull request は開いたまま残り、投稿者が push し直すと再判定。フォームの Issue と、そこからボットが作った pull request は、ボットが閉じる（閉じた Issue と pull request にもこのラベルが残る。投稿者はフォームで新しい Issue を出し直す。下の「フォームの投稿の却下」） | 対象外（ただし intake が閉じ損ねたフォームの Issue は閉じる） |

保留の再判定は 1 回 20 件（`automation.SWEEP_MAX`）で、前回の判定が古いものから選ぶ。前回の判定の時刻は、
ボットが投稿ごとに編集し直すコメントの行 `Judged (UTC): <時刻>.` から読む（ボットのアカウントの
コメントだけを読み、ほかの人は書き換えられない）。この行がない投稿（この行を書く前に判定されたもの、
コメントを読めなかったもの）は最も古いものとして先に選ぶ。判定するたびに時刻が新しくなって列の後ろへ
回るので、n 件の保留はすべて ceil(n / 20) 回の定期実行のうちに再判定され、ほかの人の投稿が誰かの
投稿を窓から締め出すことはない（閉じた `merge-queued` の後始末と `merge-queued` の処理が窓の枠を使った
実行では、1 回の件数がその分減る。下の段落）。`merge-queued` の処理は窓より先に行う。前回の判定の時刻を知るため、
保留はすべて一覧に入れ、すべてのコメントを読む（件数が多いと呼び出しが増える。下の呼び出し回数の段落）。

1 回の定期実行の枠は 20（`automation.SWEEP_MAX`）で、閉じた `merge-queued` の後始末 1 件が 1 つ、intake が
閉じ損ねた却下のフォームの Issue を見た 1 件が 1 つ（後始末の件数に含める。下の「フォームの投稿の却下」）、
取り込まれなかったフォームの Issue を取り込んだ（または取り込みに失敗した）1 件が 1 つ（これも後始末の件数に
含める。下の「取り込まれなかったフォームの Issue」）、処理した
`merge-queued` 1 件が 2 つ（判定の分と、マージの呼び出しの分）使い、残りが保留の窓になる（保留の窓 =
max(20 − 後始末の件数 − 2 × 処理した `merge-queued` の件数, 0)）。`merge-queued` は 1 回の定期実行で番号の
小さいものから 10 件まで（`automation.QUEUED_MAX`）処理する。閉じていたもの、取り下げで閉じたもの、マージを
GitHub が断ったもの（下の段落）も処理した 1 件と数える。11 件目からはラベル `merge-queued` のまま残し、
次の定期実行が先に処理する（ログに `event` が `queued-deferred` の行を 1 行、残した件数 `count` 付きで出す）。
例: `merge-queued` を 3 件処理した実行では、保留の再判定は 14 件まで。押し出された保留は前回の判定の時刻が
古いままなので、次の定期実行の窓の先頭に入る。フォームの投稿の当て直し（下の段落）は 1 回につき窓の枠を
1 つ使い、枠が残っているときだけ行う（保留の判定は始める前に自分の枠を取るので、窓の最後の 1 件は当て直さず、
後の実行に回る）。

マージの要求に GitHub が「この pull request は今はマージできない」と答えたとき（405: マージできない状態、
409: 判定の後で head に新しいコミットが入った、422: 要求が受け付けられない）は、その pull request だけを
`hold-retry` にして（`merge-refused-not-mergeable`・`merge-refused-head-moved`・`merge-refused-invalid`）、
何もマージしていないことと次の定期実行が判定し直すことをコメントに書き、次の `merge-queued` に進む。
それ以外の失敗（権限の 401・403、404、5xx、通信の失敗）では、その実行を `api-error` で
止め、残りの `merge-queued` は次の定期実行が判定し直す。どちらの場合も続く発行は動くので、その実行が
それまでにマージしたものはその実行で発行される（発行も失敗したときは次の定期実行の発行が出す）。
`judge-pr --merge`（ワークフローは使っていない）も同じマージの処理を通る。

実行が `api-error` で止まるときは、最後の行（`api-error`）の直前に、`event` が `api-error` の行を 1 行出す。
失敗した要求の HTTP の状態コード `status`、`method`、`path`（問い合わせの部分は含まない）を書き、答えが
届く前に失敗したとき（送る前に断ったパス、通信の失敗、転送の拒否、JSON でない答え）は `status` を 0 にして
`detail` に `bad path`・`unreachable` などを書く。トークン、要求の本文、問い合わせの値（検索の語など）は
出さない。定期実行の `sweep-stopped` の行と、発行の `publish-ref-conflict` の行にも同じ項目を付ける。
GitHub の答えに `message` があれば、その先頭 200 文字（制御文字は空白にする）を `github_message` に、答えの
`Retry-After` と `x-ratelimit-remaining` が数字だけならその値を `retry_after` と `ratelimit_remaining` に書く。
`github_message` は GitHub が書いた文で、ツールが送ったもの（トークン、要求の本文）は行に入らない（行を作るのは
状態コード、方法、ツールが組み立てたパス、答えの `message`、2 つの見出しの数字だけ）。発行の書き込みの要求
（下の段落）が失敗したときは、その発行で先に済んだ書き込みの要求の数を `completed_requests` に書く。

発行（`publish`、`sweep` の最後）は `dist` に 2 つのコミットを足す（`docs/dist-v1.md`）。中身のファイルは
ファイルごとに blob を作る要求（`POST git/blobs`）では送らず、木を作る要求（`POST git/trees`）の項目に
ファイルの文字列（`content`）を入れて送り、blob は GitHub が作る。1 回の要求に入れる文字列は、送るときの長さ
（JSON の文字列としてのエスケープを含む）で 2 MiB（`automation.PUBLISH_CHUNK_BYTES`）まで、名前の順に
詰め、2 MiB より大きいファイルは 1 つで 1 回にする。最初の要求は `base_tree` なし（前の木にあって今の出力に
ないファイルを残さないため）、2 回目からは前の要求で GitHub が作った木を `base_tree` にする。2 MiB にしたのは、
いちばん大きい出力（`v1/overview.json`、約 1.6 MB）が入り、要求の大きさが、GitHub で通ることの分かっている
大きさ（約 2.1 MB）と同じくらいになるため。最後の木の id が、手元で
ビルドした出力から計算した木の id（`gh.git_tree_sha`）と違えば、そこで止め、`expected_tree` と
`returned_tree` を書いた行を出して `publish-tree-mismatch` で終わる（停止の Issue は開かない）。中身の木で
違ったときは、コミットも参照も書かず、`dist` は動かない。manifest の木で違ったときは、中身のコミットは
もうできていて `dist` はそれを指している（manifest は前のまま）。manifest のコミットは作らない。読み手は
manifest をたどる（`docs/dist-v1.md`: manifest だけをブランチから読み、ほかのファイルは manifest の
`content_commit` のコミットから読む）ので、どちらの場合も読み手は前の manifest と、それが指す前の中身の
コミットを読み続け、食い違った状態にはならない。文字列として送れるのは、UTF-8 として正しく（Python の
厳しい復号で通り、符号化し直すと同じバイト列になる）、先頭に BOM がなく、CR と NUL を含まないファイルだけ
（GitHub が受け取った文字列の UTF-8 を blob にするので、このときだけディスクのバイト列と同じ blob になる。
末尾の改行の有無はそのまま）。通らないファイルは、base64 の blob の要求で送る（今の出力では
0 件）。発行が済むと `event` が `publish-writes` の行を 1 行出す（木の要求の数 `tree_requests`、blob の
要求の数 `blob_requests`、送ったファイルのバイト数 `content_bytes`、書き込みの要求の数 `requests`）。
発行の書き込みの要求（blob、木、コミット、`dist` の参照）だけは、GitHub が 403 か 429 を返し、上限の印
（`Retry-After`、`x-ratelimit-remaining: 0`、または `message` に `rate limit`）があるとき、待ってから 1 回だけ
送り直す: `Retry-After` の秒数、`x-ratelimit-remaining` が 0 なら `x-ratelimit-reset` まで、`message` だけなら
60 秒（GitHub の文書「Rate limits for the REST API」の「Otherwise, wait for at least one minute before
retrying」）。90 秒を超える待ちはせず、上限の印のない 403 はすぐに失敗する（上の `api-error` の行）。判定と
マージの要求、コメントやラベル、発行の最後の確認の一覧（`review-queue`）の書き込みは送り直さない。
ファイルごとに blob の要求を送ると、発行 1 回の要求が 200 回近くになり、GitHub に 403 で断られることがあった。
上のように木の要求にまとめるのはこのため。

判定するのは、squash マージが作る木そのもの、つまり判定の中で読んだ main の先端のコミットの木に、
pull request の変更（マージ基点の木と head の木の違い）を当てた木（追加・変更したパスは head のモードと
blob、削除したパスはなくす）。読み出しはどれも sha で行う: main の参照、`compare/<main の sha>...<head の sha>`
の `merge_base_commit`（マージ基点。pull request の `base.sha` は使わない）、head のコミット、head・マージ基点・
main の先端の木（再帰の一覧）。木の一覧が切り詰められている（`truncated`）か、一覧から計算した木の id が
読んだ木の id と違えば、一部だけで判定せずに `hold-retry`（`tree-truncated`）、読み出しの失敗は `api-error`。
フォークの head も、このリポジトリの API で sha で読む。読めなければ `api-error` で保留にし、マージしない。
GitHub の試しのマージのコミット（pull request の `merge_commit_sha`）は読まない。main が動いた後も、開いている
pull request の `merge_commit_sha` と `base.sha` が古い main のまま残ることがあるため（閉じて開き直すか
`update-branch` を使うと作り直されるが、どちらも投稿者に見え、`update-branch` は投稿者のブランチにコミットを
足すので使わない）。
一方 `mergeable` は、main が動いた後の最初の読み出しで `null` になり、今の main に対して計算し直される
（`true`、本当に衝突するものは `false`）。マージの要求は、試しのマージのコミットにかかわらず今の main の上に
マージし、衝突するものには 405 を返す。`compare` はマージ基点と、マージ基点からの pull request の変更（状態と
blob）を返し、モードは木の一覧にある。これらは GitHub の動きを見て分かったことで、保証された仕様ではない。
試しのマージが作り直される場合でも、この判定は同じ結果になる。

pull request の変更の基準は木の違いで、files API の一覧（規則 1 が使う状態 `renamed`・`previous_filename` と
40 件の上限）は、名前の集合が木の違いと同じでなければならない（名前の変更は新旧の両方の名前で数える）。違えば
`hold-retry`（`files-mismatch`）にして何もマージしない。規則 1 のモードと種類（symlink の 120000、submodule の
160000）は head の木から取る。変更したパスのどれかで main の先端の内容（モードと blob、またはないこと）が
マージ基点と違うとき、つまりマージ基点の後で main が同じパスを変更・追加・削除したとき、または
変更したパスが main の側のファイルとディレクトリにぶつかるとき（一方でファイル、他方でその下のディレクトリ）は、
`hold-retry`（`base-conflict`）にする。追加・変更するパスの上のディレクトリがマージ基点の木にあって main の
先端の木にないとき（main がそのディレクトリを消したか、そのファイルを別のディレクトリへ移したとき）も
`base-conflict` にする。git はディレクトリの移動を見つけると、追加されたファイルを新しいディレクトリへ移すか
（`merge.directoryRenames=true`）、衝突として報告する（既定）ので、判定した木とマージされる木が違いうるため。
マージ基点になかったディレクトリ（新しい製品のフォルダなど）は対象外。git より厳しい: 同じファイルの別の行の
変更も、git が移動を見つけない場合（ディレクトリを消しただけ）も保留になる。コメントは
投稿者にブランチの更新（main をマージするか main の上に rebase して push）を求める。support のフォームの
Issue からの投稿は、定期実行が今の main の上にもう一度当てる（次の段落）。定期実行は毎時判定し直す。`mergeable` が `false` のときは、
GitHub が今の main に対して出した答えなので、ほかを読まずに `base-conflict` にする。`null` のときは、下の段落のとおり
読み直し、それでも `null` なら `merge-pending` にする。

フォームの投稿の当て直し: フォームの Issue からボットが作った pull request（作成者が `bot_logins`、head が
このリポジトリの `compat/issue-<番号>`、向け先が main、その Issue が開いていて取り下げでない）が定期実行の
判定で `base-conflict` だけで保留になると、定期実行はその投稿を今の main の上にもう一度当て、ブランチを
作り直して、同じ実行の中で判定し直す（ブランチはボットのものなので、投稿者は更新できない）。当てるのは
intake が作ったコミット（マージ基点との違い）で、Issue の本文（後から編集できる）は読まない。フォームが
書くのは、support のフォームなら `support/<製品>/<領域>.json` の `statements` の 1 件の記述と、その出典
（`sources` に足すか、同じ内容の出典を使う）だけで、記述やファイルを消すことはない（`forms.build_change`）。製品・新製品・項目・ホストのフォームが書く
`products/`・`items/`・`policy/` のファイルには記述の単位がないので当て直さない（保留のまま。`base-conflict` の
文のとおり、投稿者が Issue を閉じてもう一度投稿する）。「まとめて回答」のフォームは記述ごとに出典を 2 つ以上
付けられる（`forms.apply_statement_sources`）。当て直すのは、どの記述も出典が 1 つの投稿と、前からある回答に宣言
（`interface`）だけを足す投稿（`forms.add_interface`。前の出典に 1 つ足す）で、ほかに出典が 2 つ以上の
記述があると当て直さない（保留のまま。ログは `reapply-skipped`、`why` は `not-a-form-entry`）。
次のどれかが欠けると何も書かず、保留はそのまま（ログに `event` が `reapply-skipped` の行、理由の語 `why`
付き）: 定期実行で枠が残っている、その実行でまだ見ていない（1 件につき 1 回の実行で 1 回）、自動マージが
止まっていない（`enabled` が `true`、`hold-halted` がない、停止の Issue がない。停止の Issue は当て直しの直前に
読み直す）、ブランチがマージ基点の上の intake のコミット 1 つだけ（メッセージ `Submission from issue
#<番号>`、親がマージ基点、変えるのは上の記述のファイルだけで、どれも 100644 のファイル、その内容は
マージ基点のファイルに intake の関数でその記述を当てたものとバイト単位で同じ）、今の main のそのファイルが
JSON として読めてスキーマを通り、製品のファイルがある。今の main で、投稿が追加・変更する記述が
マージ基点と違う（先にマージされた投稿などが同じ記述を変えた）ときは当て直さず、`base-conflict-same-statement`
を足して保留にする（コメントは、今のページを見て、まだ必要なら Issue を閉じてからもう一度投稿するよう書く。
ログは `reapply-same-statement`）。
新しいファイルは、今の main のファイルに intake と同じ関数（`forms.apply_statement`）で記述を当て、intake と
同じ書き方で書いたもの（今の main で intake が書くものとバイト単位で同じ）。書く前に、今の main のファイルと
新しいファイルの記述単位の違いが、もとの intake のコミットの違いと同じ（同じ記述、同じ値。出典は番号でなく
内容で比べる）こと、記述と出典のほかと今の main の出典が変わっていないこと、GitHub が作った木の id が手元で
計算したものと同じことを確かめる。違えば何も書かず（木を作った後なら参照は動かさない）、
`reapply-check-failed` を足して保留にし、ログに `event` が `reapply-check-failed` の行を出す（オーナーが見る）。
通れば、今の main の先端を親とする intake と同じメッセージのコミットを 1 つ作り、ブランチを強制的に動かす
（`gh.force_update_issue_branch`。`policy/automerge.json` の `issue_branch_prefix` に Issue の番号が続く名前で
ないブランチは、送る前にコードで断る。ログは `reapplied`）。そのあと通常の判定がすべての規則で判定し直し、
マージするかを決めるのはその判定（当て直しは手間を省くだけ）。最初の判定は、当て直したときは何も書かない。
強制更新の直後は、GitHub が pull request の古い head や、計算し直す前の `mergeable` を返すことがある。そこで、
その実行が当て直した pull request とその新しい head に限って（実行の中で番号と新しい head を覚える。次の
実行には引き継がない）、当て直しの後の判定は次のようにする（`collect.collect_pull` の `reapplied`）:
pull request がまだ古い head を返す間は、`null` の読み直しと同じ間隔と回数（3 秒おきに最大 3 回、定期実行の
読み直しの枠 10 回から使う）で読み直し、それでも古い head なら判定せずに `hold-retry`（`merge-pending`）。
新しい head を返したら、GitHub の `mergeable`（`false` も `null` も）を答えとしない。GitHub は強制更新の後
`mergeable` を遅れて計算し直し、当て直したコミットの親は判定した main の先端なので、ツール自身の検査
（木の違い、重なり、モード、ファイルの一覧、規則）が決める。ほかはふだんの判定と同じ。別の番号の
pull request、head がさらに変わった（誰かが push した）もの、ほかの実行では、`mergeable` の
`false` で `base-conflict` になる。この判定はログに `event` が `judged-after-reapply` の行を出す（判定した
`head`、読んだ `mergeable`、それを答えとしなかったか `mergeable_waived`、古い head から変わったか
`head_changed`。どれも判定に使った最後の読み出しの値で、古い head のまま `merge-pending` にしたときは
`head_changed` が `false`）。
当て直しの後の判定が `merge` のとき、マージするのがどの実行かは、その実行の始めに pull request に付いていた
ラベルで決まる（`automation.sweep`）。始めから `merge-queued` だったもの（前半。`judge_pr` の `merge=True`）は、
同じ実行の中でマージの要求を送る。`hold-temporary`・`hold-retry` だったもの（後半の保留の窓。`merge=False`。
intake が付けた `hold-retry` のままのものもここに入る）は、その実行ではマージせず、`merge-queued` を付けて
次の定期実行を起動し、その定期実行が前半で判定し直してマージする（`compat-main` のグループなので、今の実行が
終わってから動く）。どちらのマージの要求も、GitHub が pull request の状態を
計算し直す前なら断られることがあり（405 など）、そのときは `hold-retry`（`merge-refused-*`）で、
次の毎時の定期実行が判定して `merge-queued` にし、その実行が起動する定期実行がマージする。どの場合も投稿者がすることはない。
コメント（pull request と Issue）には「同じファイルへの別の投稿が先にマージされたので、今のデータの上に
もう一度当てた。投稿者がすることはない」という 1 文を足す。一度この文を書いたボットのコメントは、後の実行で
書き直すとき（マージ、保留、閉じる）もこの文を残す。マージの直前の保留（`merge-refused-*`、`base-moved`、
`policy-changed`、停止）は pull request のコメントだけに書くので、その場合 Issue のコメントには文が付かないことが
ある。作り直した pull request は同じ Issue の投稿の
ままで、作成者の解決、1 日の件数、未処理の数え上げ、取り下げは変わらない（head ブランチの名前と
Issue で決まる）。`judge.yml`（`judge-pr`）では当て直さない。

マージは判定で読んだ main の先端の上にだけ行う。マージの直前に main の参照を読み直し、
判定のときと違えば、その実行の中でその pull request を新しい先端に対して判定し直す（ログに `event` が
`main-moved` の行。1 件につき 1 回の実行で 2 回まで: `automation.REJUDGE_MAX`）。3 回目に動いていれば
`hold-retry`（`base-moved`）にして何もマージしない。マージの要求には判定した head の `sha` を
付けるので、判定の後の push は 409（`merge-refused-head-moved`）になる。同じ定期実行の中で前の投稿をマージした
後の投稿は、もともと判定の最初に main を読むので、前のマージが残した先端に対して判定される。マージの後は、
GitHub が作った squash コミットの木の id と親を読み、判定した木（ツールが計算した git の木の id）と判定した
main の先端と比べる。違えば停止の Issue（`merged-tree-mismatch`）を開く。
main の参照を読み直してからマージの要求が届くまでの間に main が動くと、GitHub は新しい先端の上にマージするので、
この比較で停止になる（防げない時間の幅。読み出しでは閉じられない）。

ワークフローのチェックアウト（`judge.yml` は pull request のイベントの時点、`sweep.yml` は起動の時点の
既定ブランチ）は、判定の基準には使わない。使うのは `policy/`・`schema/`（判定の規則。マージの直前に main の
ものと同じかを確かめる、`policy-changed`）と、blob の id が一致するファイルの写し（API で読む代わり）だけで、
判定する木は上の API で読んだ main の先端の木から作る。定期実行がマージした後はチェックアウトより main が
進むが、id の違うファイルは API で読むので判定は変わらない。

下書き（draft）の pull request は、規則 1 の検査（ファイルの一覧と木の一覧まで）を通り、変える
ファイルがどれも自動マージのパスの種類なら、そこで `hold-temporary`（`pull-draft`）にする。コメントは
「Ready for review」にするよう書く。GitHub は下書きをマージしない（マージの要求に 405
「Pull Request is still a draft」と答える）ので、下書きは
`merge-queued` にならず、マージの要求も送らない。木の取り出し、検査、ビルドはしないので、判定より呼び出しが
少ない。保護パスを変える下書きは、続く規則で判定する（規則 4 の保留など）。規則 1 の却下
（拒否一覧を含む）は下書きでもそのまま却下になる。ファイルを読む前に決まる停止（規則 3）と規則 9 の上限は、
下書きでも先に当たる。ワークフローは変えていない。`judge.yml` は下書きの解除
（`ready_for_review`）では動かないので、解除された投稿は次の定期実行（`hold-temporary` として再判定）か、
新しい push で判定し直される。

マージは済んだのに答えが届かなかったとき（通信の失敗など）と、マージの後の比較で違いが見つかったのに停止の
Issue を開けなかったとき（Issue を作る要求の失敗）は、その実行は `api-error` で止まり、
pull request は閉じてマージ済みのまま `merge-queued` が残る。定期実行は最初に、`merge-queued` の付いた
閉じた pull request を古いもの（作られた順）から 5 件まで調べる（`automation.CLOSED_QUEUED_MAX`。一覧の
呼び出しは 1 回。古いものからなので、自分の投稿を閉じ続けても、それより前のものの後始末を止められない）。
pull request ではない閉じた Issue に `merge-queued` が付いていれば、そのラベルを外す（毎回一覧の枠を
取らないようにするため）。マージ済みのものは、まず squash コミットを、そのコミットのメッセージにある判定した
結果（`Compat-Judged-Tree` の木の id と `Compat-Judged-Tip` の親。自動マージのたびに書く）と比べる。違えば
停止の Issue（`merged-tree-mismatch`）を開く（マージの直後の比較と同じ）。コミットを読めないときと停止の
Issue を開けないときは、その実行を `api-error` で止め、何もマージしない（ラベルが残り、次の実行がもう一度
比べる）。一覧のマージ済みのものをすべて比べ終えたと言えない実行も、`merge-queued` の pull request を
判定もマージもしない（ログに `event` が `queued-deferred`、`reason` が `closed-queued-incomplete` の行を出し、
ラベルはそのまま次の実行に残す）。言えないのは、一覧の呼び出しが失敗したとき、403 か 429 で後始末を
打ち切ったとき、1 件の状態（マージ済みかどうか）を読めなかったとき、閉じた `merge-queued` が 5 件より多く
今回の枠に入らないものがあるときの 4 つ（一覧は 6 件まで読んで、続きがあるかを見る。呼び出しは 1 回のまま）。
そのため、定期実行（自動でマージするのは定期実行だけ）では、違いが見つかったマージは、停止の Issue が開くまで
次のマージを止める。ラベルを外せないものが 5 件を超えて残ると、それが片付くまでマージが止まる（`cleanup-failed`
の行とその実行の失敗の表示で気づく）。手でマージしたもの
（この 2 行がない）は比べない。続けて、マージ済みのコメントを pull request とその Issue に書き、Issue を
閉じ、最後にラベルを外す（途中で失敗したものはラベルが残り、次の実行がもう一度後始末する。コメントは
ボットの 1 件を書き直すので、やり直しても 2 件目はできない）。閉じた pull request は判定しないので、2 度マージすることはない。
`judge-pr --merge`（手で動かすコマンド）でマージした pull request に `merge-queued` が付いていなかったときは、
この一覧に入らないので比べ直さない（その実行の出力の `api-error` で気づく）。マージされずに閉じたもの（作成者やオーナーが閉じたもの、取り下げで閉じたもの）はラベルを
外すだけにする。ラベルを付けられるのはボットと共同作業者だけなので、ほかの人はこの一覧に入れられない。
後始末した 1 件ごとに（閉じた Issue のラベルを外したものも、後始末が失敗したものも含む）、その実行で再判定する
保留（窓の 20 件）が 1 件減る。押し出された保留は前回の判定の
時刻が古いままなので、次の定期実行の窓の先頭に入って再判定される（例: 後始末 2 件なら、その実行の保留の
再判定は 18 件まで）。

後始末の途中で API の呼び出しが失敗しても（`ApiError`）、上の比較と停止の Issue のほかは、その実行は止めない。後始末は 1 件ずつ扱い、
失敗した 1 件はログに `event` が `cleanup-failed` の行（番号 `number`、HTTP の状態コード `status`、失敗した
要求 `message`、その `method` と `path`）を出し、ラベル `merge-queued` を残したまま次の 1 件に進む。ラベルが残るので、その 1 件は次の
定期実行の一覧にも古いものとして入り、もう一度後始末される（一度だけの失敗なら、次の実行で済む）。403 か 429（上限や権限で断られた）のときは、その実行ではそれ以上の
後始末の要求を送らない。一覧の呼び出しが失敗したときも同じ行を出す（`number` は `null`）。どちらのときも、
保留の再判定と発行はいつもどおり動く（`merge-queued` の処理は、上の比べ終えたと言えない実行では次の実行に回す）。ただしその実行では、未処理の投稿の上限を
超えた投稿を閉じずに、`hold-temporary` で保留にする（マージ済みなのに Issue が開いたままのものを後始末が閉じ
られなかったかもしれず、それを数えて閉じることがないようにするため。下の段落）。発行の後、ログに
`cleanup-failed-summary` の行（失敗の件数 `count` と番号 `numbers`）を 1 行出し、`sweep-cleanup-failed` で
終了コード 1 にする。オーナーには Actions の「Sweep and merge」の実行が失敗の印で見え、2 つの行はその実行の
「Sweep, merge and publish」の手順のログにある。API 以外の例外では、実行が止まる。
同じ 1 件が毎時失敗するとき（たとえば Issue を消した、別のリポジトリに移した）は、オーナーには毎時の
「Sweep and merge」の実行が失敗の印で並び、どのログにも同じ番号の `cleanup-failed` の行が出る。オーナーは
その番号の pull request とその Issue を見て、マージ済みなら Issue を閉じ（Issue を読めないなら閉じるものは
ない）、pull request に残っている `merge-queued` を手で外す（外すと後始末の一覧に出なくなり、次の実行から
成功に戻る）。その 1 件が失敗し続けても、同じ実行のほかの後始末
（1 回 5 件の残りの 4 件）は毎回動く。

フォームの Issue から pull request を作れなかったとき（作る途中の API の失敗。たとえば Settings → Actions の
「Allow GitHub Actions to create and approve pull requests」が無効だと pull request の作成が 403 になる）は、
Issue に「受け付けたが、まだ pull request にできていない。オーナーの対応が要る」というコメントを 1 件書き
（`intake-pull-request-failed`）、ラベルを `hold-owner-review` と `submission` にしたうえで、実行を
`api-error` で失敗させる（Actions の画面に失敗した実行が残る）。コメントの書き込みも失敗したときは、
最初の失敗を報告する。オーナーの対応: 原因（設定など）を直し、失敗した intake の実行を再実行する。
前の実行が作ったブランチ `compat/issue-<番号>` が残っていて、そのブランチの pull request（開いている、閉じた、
マージ済みのどれも）がなければ、再実行はそのブランチから pull request を作る。その前に、ブランチが前の実行の
作ったコミットそのもの（メッセージ `Submission from issue #<番号>`、親が 1 つ、親の木にこの Issue の答えの
ファイルだけを書いた木）であることを確かめ、違えば pull request を作らずに `intake-branch-changed` で止まる
（終了コード 1。Issue のコメントとラベルは失敗のときと同じ）。このブランチに push できるのは、書き込み権限の
あるアカウント（オーナーと共同作業者）とワークフローのトークンだけ。再実行が成功するとコメントは
「Received」に書き換わり（コメントは 1 件のまま）、Issue から `hold-owner-review` が外れ、終了コードは 0。
pull request がすでにあるときは、`issue-already-processed` で何もしない。

フォームの投稿の却下: intake がフォームの Issue を投稿にできないとき（`form-` で始まる理由コード。
`form-item-split` は保留で、閉じない）は、Issue にコメントを 1 件書き、ラベルを `rejected` と `submission` に
してから、Issue を閉じる（`closed_by` はボット）。pull request もブランチも作らない。コメントは
「Result: rejected. This Issue was closed. To submit a corrected version, correct what the reasons below name,
then submit the form again as a new Issue.」で始まり、最後の行に、読んだ本文の SHA-256（改行を LF にしたもの）を
HTML のコメント（画面には出ない）で書く（`form-item-split` の保留のコメントにも書く）。フォームの Issue から
ボットが作った pull request が規則 1 か 2 で却下されたとき（投稿者はボットのブランチに push できない）は、
同じ文（「Issue #<番号> and pull request #<番号> were closed.」）を両方に書き、Issue を閉じてから
pull request を閉じ、両方の状態のラベルを `rejected` にする（`hold-*`・`merge-queued` は外す）。ブランチは残す。
人が開いた pull request は、却下されても開いたまま残る（投稿者が push し直す）。ボットが閉じた Issue は
取り下げではなく、未処理の投稿にも数えないので、同じ人の次の投稿はふつうに判定される。投稿者が却下された
Issue を開き直すと（intake は `opened` でしか動かない）、また未処理の投稿に数え、開いている間はその人の次の投稿が
未処理の投稿の上限で閉じられる（コメントに開き直した Issue の番号が出る。上限が当たるアカウントだけ。人の
アカウントには当たらない）。開き直した Issue をツールは閉じない。
止めている間（`enabled` が `false`、停止の Issue）も、intake は却下のコメントとラベルを書き
（intake は停止の状態を読まない）、Issue を閉じる。判定でも、規則 1 の費用の小さい検査（拒否一覧など）は
規則 3 の保留より先に当たるので、止めている間に却下されたボットの pull request も Issue と一緒に閉じる。

途中で止まったとき（どれも実行は `api-error` で失敗する）:

| 止まった所 | 書き終えたもの | 次に起こること |
|---|---|---|
| intake のコメント | なし | Issue は開いたまま、ボットのコメントもラベル `rejected` もない（未処理の投稿に数える）。オーナーが intake の実行を再実行すると、最初からやり直す。再実行しなくても、開いてから 30 分たった後の定期実行が取り込む（下の「取り込まれなかったフォームの Issue」） |
| intake のラベル | コメント（「閉じた」と書いてある） | Issue は開いたままで `rejected` がないので、定期実行は見ない。オーナーが intake の実行を再実行すると、コメントを書き直し（1 件のまま）、ラベルを書いて閉じる |
| intake の閉じる操作 | コメントとラベル | 次の定期実行が閉じる（次の段落）。それまでは未処理の投稿に数えるので、その間に判定された同じ人の投稿は上限で閉じられることがある（上限が当たるアカウントだけ） |
| 判定の Issue を閉じる操作 | 両方のコメント | pull request は判定の前のラベル（intake の `hold-retry` など）のまま開いているので、次の定期実行が判定し直して閉じ終える（コメントは書き直すので 1 件のまま） |
| 判定の pull request を閉じる操作 | 両方のコメント、Issue を閉じた | 同上。ボットが閉じた Issue なので取り下げにはならない。pull request が開いている間は、その人の未処理の投稿に数える |
| 判定のラベル | 両方のコメント、両方を閉じた | 閉じた pull request に前のラベルが残り、`rejected` が付かない（`merge-queued` なら次の後始末が外す）。ほかに起こることはない |

判定し直して閉じ終えるのは、pull request が定期実行の対象のラベル（`merge-queued`・`hold-temporary`・
`hold-retry`）を持つときで、ボットの pull request は intake の `hold-retry` から始まるので、ふつうはそうなる。
オーナーが閉じた pull request を開き直して `judge.yml` が判定したとき（ラベルが `rejected` のまま）に閉じる操作が
失敗すると、次の定期実行は見ないので、オーナーが閉じる。

intake が閉じ損ねた Issue は定期実行が閉じる。定期実行は毎回、閉じた `merge-queued` の後始末に続いて、開いている
`rejected` の一覧を 1 回読み（100 件ごとに 1 回増える）、次のすべてに当たるものを番号の小さいものから 5 件まで
（`automation.REJECTED_ISSUES_MAX`）見る: pull request でない、`rejected` と `submission` が付き、ほかの状態の
ラベル（`hold-*`・`merge-queued`。オーナーが保留にしたもの）も `page-proposal` もなく、本文もページの提案でない、
一度も閉じていない（GitHub の `state_reason` が `reopened` でなく、`closed_by` もない）。見たものは、ボットの
コメントが intake の却下のコメントで、その最後の行の SHA-256 が今の本文と同じ（却下の後に編集していない）ときに
限って、Issue をもう一度読んで同じ条件を確かめてから閉じる。コメントもラベルも書き換えない（ログは
`rejected-issue-closed`）。閉じなかったものはログに `rejected-issue-left-open` の行（理由 `why`:
`no-rejection-comment`・`changed`・`edited`）を出す。ボットのコメントがない、ほかのアカウントのコメント、
保留や「Received」のコメント、文の形の違うコメントは、却下のコメントとみなさない。
こうして開いたまま残るものは、オーナーが見て手で閉じるか、ラベルを直す（ラベルの条件に当たるものは、閉じ
なくても毎回の実行で見て枠を使う）。見た 1 件ごとに、その実行の枠を 1 つ使う（呼び出しは 1 件 3 回まで:
コメント、Issue、閉じる操作）。失敗は後始末の失敗と同じに扱う（`cleanup-failed` の行、その実行では上限を超えた
投稿を閉じずに保留にする、発行の後に終了コード 1 と `sweep-cleanup-failed`）。403 か 429 の後は、その実行では
この Issue への要求を送らない。

取り込まれなかったフォームの Issue: intake は Issue の `opened` でしか動かないので、Actions が止まっていた間に
開かれた Issue、イベントが届かなかった Issue、intake が何も書かないうちに失敗した Issue は、開いたまま誰にも
見られない。定期実行は毎回、閉じ損ねた却下の Issue に続いて、開いている `submission` の一覧を 1 回読み（100 件
ごとに 1 回増える）、intake の跡がないものを番号の小さい（古い）ものから 5 件まで（`automation.PICKUP_MAX`）
取り込む（`automation.intake_pickup`）。取り込みは `opened` のときと同じ intake（`issue_to_pr`）で、一覧で読んだ
Issue をそのまま渡す。intake の跡とみなすのは、intake が実際に書くものだけ:

- 状態のラベル（`hold-*`・`merge-queued`・`rejected`）。intake は保留（`form-item-split`）、却下、pull request を
  作れなかったとき（`intake-pull-request-failed`・`intake-branch-changed`）に書く。
- `page-proposal` のラベル。ページの提案に intake が付ける。
- ボットのコメント（`bot_logins` のアカウントで、`<!-- iec-compat-bot -->` で始まるもの）。上のどれでも、また
  pull request を作ったときの「Received」でも書く。GitHub の一覧の `comments` が 0 ならコメントは読まない。
  1 件以上あれば読み、ほかの人のコメントだけなら跡にしない。
- ブランチ `compat/issue-<番号>` の pull request（開いている、閉じた、マージ済みのどれでも）。ただし、intake が
  作ってラベルを付け損ねたもの（下）は跡にしない。

状態のラベルと `page-proposal` は一覧だけで決まる。残りは 1 件につき 1 回か 2 回読む（ボットのコメントがあれば
コメントの 1 回、なければブランチの pull request の一覧も読む）。ボットの pull request が判定を待つ間、その
Issue は状態のラベルなしで開いたままなので、Issue からの投稿が多いと、この読み出しは件数とともに増える（上限は
ない。下の呼び出し回数の段落）。取り込まないもの: `submission` のない Issue（フォームでない Issue、オーナーが
開く停止や確認の Issue）、pull request（`submission` が付いていても）、閉じた Issue、上の跡のどれかがあるもの。

待ち時間: 開いてから 30 分（`automation.PICKUP_WAIT_MINUTES`）たっていない Issue は取り込まない（`opened` の
intake がまだ動いているかもしれないため）。intake のジョブはふつう 1 分以内に終わり、`intake.yml` はジョブを
15 分で止める。30 分は両方より長く、始まりが遅れた分の余裕を見た値。定期実行は毎時なので、取り込まれるのは
開いてから 30 分〜1 時間半ほど後。

件数: 1 回に 5 件までで、取り込んだ（または失敗した）1 件ごとにその実行の枠を 1 つ使う（保留の窓が 1 件減る。
取り込み 1 件の呼び出しはファイル 1 つで 14 回。手元の模擬 GitHub で数えた値）。6 件目からは次の定期実行が古い
ものから取る。ログには 1 件ごとに `event` が `intake-pickup` の行、最後に `intake-pickup-summary` の行（取り込んだ
番号 `taken`、失敗した番号 `failed`、次に回した件数 `left`、待ち時間の内にある件数 `waiting`。どれかがあるとき
だけ）を出す。作った pull request は intake のとおり `hold-retry` なので、枠が残っていれば同じ実行の保留の窓で
判定される。intake は最後に定期実行を起動するので、取り込んだ実行の後にもう 1 回定期実行が動く。

2 回動いても pull request は 1 つ: intake は最初にブランチとその pull request を読み、pull request があれば何も
書かない（`issue-already-processed`）。`opened` の intake と取り込み（または手動の取り込み）が重なったときは、
GitHub が同じ名前のブランチの作成（422）と、同じブランチからの 2 つ目の pull request（422）を断る。後の方は
422 の後にブランチと pull request を読み直し、先の方のものがあれば、そこで Issue にも pull request にも何も
書かずに終わる（`issue-already-processed`）。順に 2 回でも重なっても、pull request は 1 つ、ラベルは 1 組、
コメントは 1 件（`tests/test_intake_pickup.py` の `TwiceTest`）。重なりで残りうるもの（コードからの
見立て）: 先の方が pull request を作ってからラベルを付けるまでの数秒に後の方が読むと、
後の方はラベルを付け損ねた pull request とみなして残りの手順を済ませるので、同じラベル `hold-retry` を 2 回書き、
どちらもまだコメントがないと読めば Issue に「Received」のコメントが 2 件できる。判定が書き直すのは 1 件目だけで、
2 件目は「Received」の文のまま残る（投稿の扱いは変わらない）。また、2 つが別々の main の先端の上で同じファイルを
書いたときは、後の方が `intake-branch-changed` で止まり、Issue にオーナー向けのコメントと `hold-owner-review` を
書く（pull request は先の方の 1 つ）。どちらも、`opened` の intake が 30 分より遅れて、取り込みと同じ時に動いた
ときだけ。手動の取り込みは `opened` の intake と同じ同時実行のグループ（`compat-issue-<番号>`）なので重ならない。

ラベルを付け損ねた pull request: intake が pull request を作った直後のラベルの書き込みが失敗すると、
pull request は状態のラベルなしで開いたまま（どの定期実行も一覧に入れない）、Issue にはコメントもない。取り込みは
この Issue も跡なしとみなす。intake はブランチの pull request のうち、開いていて、`bot_logins` のアカウントが
作り、状態のラベルのないものがあれば、2 つ目を作らずに残りの手順（`hold-retry`、Issue の「Received」の
コメント、Issue に `hold-owner-review` があれば外す、定期実行の起動）を済ませる（ログは `pull-opened`）。
フォームの古い id を今の id に置き換えたときの文は、このときのコメントには付かない。

失敗: 1 件の失敗（API の失敗、`intake-branch-changed`）は後始末の失敗と同じに扱い（ログに `cleanup-failed` の行、
その実行では上限を超えた投稿を閉じずに保留にする、発行の後に終了コード 1 と `sweep-cleanup-failed`）、次の 1 件に
進む。403 か 429 の後は、その実行では取り込みの要求を送らない。何も書かないうちに失敗した Issue は跡がないまま
なので、次の定期実行がもう一度取り込む。pull request を作れずに intake がコメントと `hold-owner-review` を書いた
Issue（`intake-pull-request-failed`）は跡があるので、もう取り込まない（オーナーが原因を直してから、下の手動の
取り込みをする）。

同じ Issue が毎回失敗するとき: 何も書かないうちに失敗し続ける Issue（たとえばそのブランチの読み出しが毎回
断られる）があると、オーナーには毎時の「Sweep and merge」の実行が失敗の印で並び、その実行の「Sweep, merge and
publish」の手順のログに、同じ番号の `cleanup-failed` の行（`status` と `path`）と、`intake-pickup-summary` の
`failed` が出る。番号の小さいものから取るので、こうした Issue が 5 件あると、それより新しい Issue は取り込まれない
（`left` が減らない）。オーナーはログの `status` と `path` から原因を直すか、その Issue に `hold-owner-review` を
付ける（状態のラベルがあれば定期実行は取り込まない。原因を直した後は下の手動の取り込みをする。pull request が
できると intake が `hold-owner-review` を外す）か、Issue を閉じる。

手動の取り込み: Actions の「Issue intake」を「Run workflow」で動かし（ブランチは main）、`issue` に Issue の
番号を入れる。番号は環境変数 `COMPAT_ISSUE_NUMBER` だけでスクリプトに渡り、シェルの行には入らない。
`compat.py issue-to-pr --execute --manual` が Issue を読み、開いていて、pull request でなく、`submission` か
`page-proposal` が付いていれば、`opened` のときと同じ intake をする（ジョブ、権限、同時実行のグループ
`compat-issue-<番号>` も同じ）。それ以外は GitHub に何も書かずに終了コード 1 で止まり、最後の行に理由コードを
出す（ログに `manual-intake-refused` の行）: `manual-issue-bad`（1〜999999999 の数でない）、
`manual-issue-missing`（その番号の Issue がない。GitHub の 404 か 410）、`manual-issue-pull-request`、
`manual-issue-closed`、`manual-issue-not-form`（`submission` も `page-proposal` もない）。別のリポジトリに
移した Issue は、GitHub がリダイレクトを返し、ツールはリダイレクトを追わないので `api-error` になる
（`tools/compat/gh_http.py`）。使う場面: 定期実行より早く取り込みたいとき、`intake-pull-request-failed` など
で止まった Issue を原因を直した後に取り込み直すとき（失敗した intake の実行の再実行と同じ働き）。pull request が
すでにあれば何も書かない（`issue-already-processed`。ラベルを付け損ねたものは残りの手順を済ませる）。

1 日の件数（1 人あたりのマージ、製品ごとの不利な変更、新製品）は、自動マージの squash コミットだけから
数える。題名が `Compat data: submission #<番号>` の形で、その pull request を `policy/automerge.json` の
`repository.automation_login` がマージしたことと、コミットの sha がその pull request の
`merge_commit_sha` と一致することを API で確かめたものに限る（同じ文面を繰り返したコミットは数えない）。
オーナーが手でマージしたコミットは数えない。1 人あたりのマージに数えるのは、フォームの Issue からボットが
作った pull request（作成者が `bot_logins`）のマージだけで、人が自分で開いた pull request（support の
ファイルごと送るものなど）は 1 人 1 日の上限（`max_merges_per_author_per_day`）の外にあり、そのマージも
数えない（`collect.day_counts`、`judge.JudgeInput.person_pull`）。コミットには投稿者の GitHub のログイン名を
書かない（投稿の番号だけ。CONTRIBUTING.md の「集める情報」）ので、だれのマージかは、その pull request の
作成者（ボットが作ったものはもとの Issue の作成者）を API で読んで決める。もとの Issue が消えていて
（API の答えが 404、またはオーナーが Issue を削除したときの 410）決まらないマージは、1 人あたりの数にだけ
入らない（不利な変更と新しい製品の数には入る。その日の判定はそのまま進む）。ほかの API の失敗は、その日の
数が決まらないので、判定を一時保留（`hold-retry`）にする。1 回の実行（定期実行など）の中では、自動マージと
確かめたコミットを覚えておき、後の判定ではその pull request と Issue を読み直さない（その日のコミットの一覧は
判定のたびに読むので、実行中のマージも数える。覚えておくのはその実行の間だけ。`automation.Ctx.day_cache`）。1 人 1 日のマージの上限、下の未処理の投稿の
上限、作成からの日数（`min_account_age_days`）、製品ごとの不利な変更の上限（`max_unfavourable_per_product_per_day`）
と、6 章の切り替え `unfavourable_weaker_source`・`product_changes.statements_deleted` は、
`limits.unlimited_account_types` にある種類のアカウント（既定 `["User"]`、人のアカウント）には当てない
（`judge.author_limited`。種類は `GET /users/<login>` の `type`。読めなかったときは当てる）。投稿者を信頼する
方針で、人のアカウントの投稿は、状態を下げる・記述を消す・出典を弱くする変更でも
そのことでは保留にしない。その変更は数えて、コミットの `Compat-Unfavourable` と事後確認の一覧には
出る。6 章のほかの切り替え（`product_changes` の `file_deleted`・`version_removed`・`variants_changed` など）は、
`hold` にするとどの種類のアカウントの投稿も保留にする（`judge.py` の規則 7）。
GitHub App のアカウント（種類 `Bot`）などには今の数と切り替えのまま当てる。新製品の 1 日の上限
（`max_new_products_per_day`）はどの種類にも当てる。
製品ごとの不利な変更と新製品の数には、どちらのマージも数える（人のアカウントの投稿のマージも数え、上限が当たる
アカウントの判定に使う）。確かめた自動マージのコミットの最後の段落が `Compat-...` の
行として読めないとき、API の答えに `merge_commit_sha` がないとき、確かめる呼び出しが失敗したとき、
その日のコミット一覧が上限（1,000 件）に達したときは、判定を `hold-retry` にする（`day-count-incomplete`、
`api-error`）。

1 人あたりの未処理の投稿は、上限が当たるアカウント（上の段落）についてだけ数える（人のアカウントでは検索も
しない）。数えるのは、その人の開いている Issue と pull request に加え、その人の Issue から
ボットが作った pull request（head ブランチ `compat/issue-<番号>`）を開いている間数える。数えるときは 2 つの
種類に分ける（`collect.Keys`、`collect.PULL` と `collect.FORM`）: その人が自分で開いた pull request（検索の
結果に `pull_request` があるもの）と、それ以外（フォームの投稿、つまりその人の Issue とそこからボットが作った
pull request、ほかの開いている Issue）。上限は種類ごとに当て、判定する投稿と同じ種類の古い投稿だけを数える
（`collect.open_submissions` の `kind`、`automation._confirmed_older` も同じ）。Issue を閉じても
pull request が開いていれば数える。ただし調べるのは、その人の Issue のうち直近 7 日に閉じたもの
（`collect.RECENT_CLOSED_DAYS`）で、最大 30 件（`collect.RECENT_CLOSED_MAX`）。31 件以上あると、その人の
判定だけが `hold-retry`（`open-count-incomplete`）になる。閉じてから 7 日を過ぎた Issue のボットの
pull request は、開いたままでも数えない。

未処理の投稿の上限（`limits.max_open_per_author`、既定 1。種類ごと）を超えた投稿（理由コード `author-open-limit`。
規則 9 のほかの理由と一緒でも）は、保留にせずにマージしないで閉じる。数え上げの検索は結果が遅れることが
あるので、閉じる前に、その人の古い投稿を検索を使わずに古い順に 1 件ずつ読み、上限の数だけ未処理だと確かめ
られたときに限って閉じる（読むのは上限 + 2 件まで、1 件につき 2 回まで）。未処理とみなすのは、pull request
なら開いていてマージされていないもの、フォームの Issue なら Issue が開いていて、そのブランチ
`compat/issue-<番号>` の pull request があってもマージされていないもの（マージ済みで Issue がまだ開いている
ものは未処理とみなさない）。確かめられないときは、`hold-temporary` で保留にし、読み出しが失敗
したときは `hold-retry`（`api-error`）にして、どちらも次の判定で確かめ直す。後始末が失敗した定期実行の中でも
閉じない（上の段落）。止めている間（`enabled` が `false`、停止の Issue、`hold-halted`）は規則 3 の保留が先に
当たるので、閉じない。判定は `judge.yml`（pull request のイベント）でも定期実行でも同じに働く。

閉じるときは、先にコメントを 1 件書いてから閉じる。人が開いた pull request（fork からでも、このリポジトリの
ブランチからでも）はその pull request にコメントを書いて閉じる。フォームの Issue からボットが作った
pull request は、Issue と pull request の両方に同じコメントを書き、Issue を閉じてから pull request を閉じる
（途中で失敗しても pull request は開いたままラベルも残るので、次の定期実行がもう一度判定して閉じ終える。
先に古い投稿が済んでいれば、ふつうに判定される）。
ブランチ `compat/issue-<番号>` は消さない（intake が同じ Issue から 2 つ目の pull request を作らないように
するため）。コメントには、この人に未処理の投稿があるので閉じたこと、その投稿の番号、それがマージされるか
閉じられたら（または先に自分で閉じれば）もう一度投稿できることを書く。例: 「Result: closed without merging,
because this account already has an open submission.」「Open submission of this account: #41.」。閉じた後は
`hold-temporary`・`hold-retry`・`merge-queued` を pull request と Issue から外す（`submission` は残す。新しい
ラベルは使わない）。ボットが閉じた Issue は取り下げではないので、次の定期実行はそれ以上何もしない。
コメントは 1 件を書き直すので、同じ判定が 2 回動いても 2 件目はできない。閉じた pull request を開き直すと
（`judge.yml` は `reopened` でも動く）もう一度判定され、まだ上限を超えていれば同じコメントを書き直して
また閉じる。

このため、上限が当たるアカウントでは、投稿が判定された後に開いている投稿は種類ごとに `max_open_per_author`
件まで、合わせてその 2 倍まで（古い投稿が未処理だと確かめられなかったものは、確かめられるまで保留のまま）になる。
人のアカウントには上限がないので、保留の数はその人の投稿の数に応じて増える（1 回の定期実行が再判定する数には
上の窓の上限がある）。

Issue を閉じることは投稿の取り下げになる。定期実行（`sweep`）は、すでに再判定の対象にしている pull request
（その実行で処理する `merge-queued` の 10 件までと、`hold-temporary`・`hold-retry` の窓）のうち、ボットが Issue から作った
もの（作成者が `bot_logins`、head がこのリポジトリの `compat/issue-<番号>`。未処理の数え上げと同じ規則）で、
その Issue が閉じていて、GitHub の `closed_by` が Issue の作成者かオーナー（`repository.full_name` の
スラッシュの前）のものを、判定せずに閉じる（1 回の実行が扱うのは `merge-queued` 10 件と保留の窓までなので、
保留が多いと、Issue を閉じてから pull request が閉じるまで数回の定期実行、つまり数時間かかることがある）。
理由を書いたコメントを pull request と Issue のボットのコメント（どちらも同じ文で、`Submission #<Issue の番号>
(pull request #<番号>)`）に書き、pull request を閉じてから、pull request と Issue から状態のラベル
（`hold-*`・`merge-queued`・`rejected`）を外す。マージはしない。ラベルを外すのは閉じた後なので、ラベルの書き込みが失敗しても残るのはラベルだけで、
開いたままラベルのない pull request（どの実行も見ない）にはならない（`merge-queued` が残ったものは、次の定期実行が
閉じた pull request からそのラベルを外す。上の段落）。
読むのは判定が先に読む pull request と Issue だけなので、窓の外に新しい一覧は取らない。増える呼び出しは
取り下げ 1 件につき最大 7 回（pull request と Issue のボットのコメントの照会とコメントで 4 回、閉じる操作、
ラベルの書き込み 2 回まで。状態のラベルがなければ書き込まない）で、取り下げでない投稿では増えない（手元の模擬
GitHub で数えた値: `hold-retry` の pull request と、ラベルのない Issue で 6 回。`tests/test_withdrawn_submission.py`）。
取り下げの pull request は判定の残り（数え上げ、ファイル、木）を読まないので、判定より少ない。
取り下げとして閉じないもの（未処理の投稿の上限で閉じるものは上の段落）: 作成者・オーナー以外が閉じた
Issue（GitHub で Issue を閉じられるのは作成者と triage 以上の
権限を持つアカウントだけ。共同作業者が閉じても取り下げにはしない）、ボットが閉じた Issue（マージの後、
後始末の後、未処理の投稿の上限で閉じた後、却下で閉じた後）、
`closed_by` のない Issue、人が開いた pull request、fork からの pull request、`judge.yml` だけで判定される
とき、`hold-owner-review`・`hold-host-pending`・`hold-halted`・`rejected` の pull request（定期実行の対象外。
オーナーが見て閉じる。`enabled` が `false` の間は取り下げとしては閉じない。ボットの pull request は却下のときに
Issue と一緒に閉じる（上の「フォームの投稿の却下」）。開いたままの `rejected` のボットの pull request は、
オーナーが開き直したものなど。例外は、まだ `hold-temporary` か
`hold-retry` の付いている pull request（intake が新しい pull request に付ける `hold-retry` と、API エラーなどで
止まった前の判定が残したもの）だけで、定期実行がそれを取り下げとして閉じる。ラベルのない pull request は
定期実行の対象外で、`judge-pr` で判定されると Issue が閉じていても `hold-halted` になって開いたまま残る）。閉じた pull request を定期実行が開き直すことはない（開いているものしか一覧に
出ない）。head ブランチは消さずに残す: オーナーが pull request を開き直せるようにするためと、同じ Issue の
番号で intake が 2 つ目の pull request を作らないようにするため（intake はブランチを読み、ブランチがあれば
そのブランチの pull request を探す。開いている、閉じた、マージ済みのどれかがあると `issue-already-processed`。
ブランチがないと探さない）。
Issue とその pull request は 1 件として数え、`page-proposal` の Issue は数えない。検索はどれもその人が
作成者のもの（`author:<ログイン名>`）に限るので、ほかの人の投稿の数は結果に入らない。その人自身の検索結果が
上限（1,000 件）に達したとき、または GitHub が結果を不完全（`incomplete_results`）と返したときも
`hold-retry`（`open-count-incomplete`）。

発行 1 回の呼び出し（手元の模擬 GitHub で、このリポジトリの出力を発行した値）: `dist` がない最初の発行で
21 回（木の要求 7 回: 中身 6 回と manifest 1 回。コミット 2、参照 2、読み出し 9、確認の一覧の Issue 1）。
読み出しのうち 2 回は `policy/review.json` の `reviewed_through` のコミットとその木で、そのコミットから中身の
変わったデータやポリシーのファイルがあれば、その分の読み出しが増える。`dist` があるときは、`compare` と
前の manifest の読み出しなどで数回増える。中身の木の要求の数は、出力の大きさとともに増える。

API の呼び出し回数（手元の模擬 GitHub で数えた値）: 以下の数は、
未処理の投稿の上限が当たるアカウント（人のアカウントではないもの）の最悪の場合。人のアカウントの判定は
未処理の数え上げをしないので、その分（最大 41 回）少ない。1 件の判定は未処理の数え上げに最大 41 回（未処理の検索 10 ページ + 直近に閉じた Issue の検索 1 ページ + ボットの
pull request の照会 30 回）、判定全体で 52 回（人が開いた pull request で、ファイル 1 つの投稿、直近 30 件で、
`mergeable` を 3 回読み直した場合の実測。読み直しの前は 49 回）。木の読み出しは、main の参照、`compare`
（マージ基点とその木の id）、head のコミットと木、マージ基点の木、main の先端のコミットと木の 7 回。フォームの Issue からボットが
作った pull request の判定は、Issue の読み出しと Issue へのコメントの分だけ多く、52 回（読み直すと 55 回）。
未処理の投稿の上限を超えて閉じる判定は、ファイルを読まない代わりに古い投稿の確認（最大 3 件、1 件 2 回まで）と
コメント・閉じる操作・ラベルを足して、人の pull request で 46 回、ボットの pull request で 50 回（Issue に
手で状態のラベルが付いていれば 51 回）で、どちらも同じ経路の判定より多くならない。`merge-queued` の 1 件の
再判定とマージは、人の pull request で 55 回（読み直すと 58 回）、ボットの pull request で 59 回（62 回）:
判定の読み出し 45 回（ボットは 46 回）に、マージの直前の読み直し 5 回（main の参照 1、`policy/`・`schema/` の
照合 2、停止の Issue の一覧 1、pull request 1）、マージ 1 回、マージ後のコミット 1 回、ラベル 1 回、コメント
2 回（ボットは Issue へのコメント 2 回と Issue を閉じる 1 回を足す）を足した数。マージの直前に main が動いていて
判定し直すときは、1 回につき判定の読み出し（45 回、ボットは 46 回）とマージの直前の main の参照 1 回が増える
（1 件につき 2 回まで。人の pull request で最大 58 + 2 × 46 = 150 回）。
フォームの投稿の当て直し 1 回は、ファイル 1 つ（フォームが書くのは 1 つ）で最大 17 回: 停止の Issue の一覧 1、
main の参照 1（判定がまだ読んでいないとき。`mergeable` が `false` の保留）、`compare` 1、head のコミットと木 2、
マージ基点の木 1、main の先端のコミットと木 2、blob の読み出し最大 5（記述のファイルのマージ基点・head・main と、
製品のファイルのマージ基点・main。同じ blob は 1 回）、書き込み 4（blob、木、コミット、ブランチの強制更新）。
実測（`tests/test_d14_reapply_form_submissions.py` の場面）: `mergeable` が `false` の保留から 16 回、判定が
main を読んだ後の `base-conflict` から 15 回（どちらも製品のファイルが同じ blob で読み出し 4 回）、同じ記述で
当て直さないときは書き込みなしの 12 回。当て直しの後の判定は、未処理の数え上げをその実行の中で覚えている
ので検索と照会（最大 41 回）を繰り返さず、残りの最大 11 回（ボットの pull request）。最初の判定は当て直したとき
何も書かない。手元の模擬 GitHub（数え上げの検索の結果なし）で、当て直してマージした `merge-queued` の 1 件の
`judge_pr` は全体で 53 回、保留の窓で当て直して `merge-queued` にした 1 件は 46 回だった。

1 回の定期実行の枠 1 つは、人の pull request の保留の判定なら最大 50 回（判定 49 回 + 窓を決めるコメントの
読み出し 1 回）、後始末なら 11 回まで（マージ済みの 1 件は squash コミットの読み出し 1 回を含み、判定した結果と違えば停止の
Issue の 2 回を足す。失敗した後始末は失敗した呼び出しまで）、閉じ損ねた却下のフォームの
Issue を見るなら 3 回まで（上の「フォームの投稿の却下」の段落）、取り込まれなかったフォームの Issue を
取り込むなら 14 回（ファイル 1 つ。上の「取り込まれなかったフォームの Issue」の段落）。`merge-queued` の 1 件は最大
58 回で、使う 2 つの枠の 100 回より少ない（main が外から動いて判定し直すときを除く。下の箇条）。読み直しは
実行全体で 10 回まで。このため 1 回の定期実行で、
作成者の違う保留 20 件がそれぞれ直近 30 件の閉じた Issue を持ち、読み直しの枠 10 回を使い切ると、合計 1,016 回
（20 × 50 + 保留と `merge-queued` のラベルの一覧 3 回 + 閉じた `merge-queued` の一覧 1 回 + 開いている
`rejected` の一覧 1 回 + 開いている `submission` の一覧 1 回 + 読み直し 10 回。照会が 600 回）で、後始末や
`merge-queued` が枠を使う実行はこれより少ない。実測（後始末 5 件、読み直しの枠を
使い切った場合）: `merge-queued` 10 件で 629 回、保留 20 件（窓 15 件）で 816 回、`merge-queued` 5 件と
保留 10 件（窓 5 件）で 605 回（後始末 2 件が失敗すると 595 回）、保留 20 件で後始末 5 件がすべて失敗すると
791 回（`tests/test_automation_limits.py`。失敗は比較の後の Issue の読み出しで起こした。pull request を読めない
後始末があると、その実行はマージしない（1 章）。後始末に失敗した 1 件ごとに、その開いたままの Issue のブランチの
pull request を取り込みの確かめで 1 回読む。マージ済みの後始末 1 件ごとに squash コミットを 1 回読み、
2 件目からの判定は、その日のコミットの pull request と Issue を、その実行でまだ確かめていないものだけ読む）。人の pull request の保留が 20 件以下なら 1,016 回が最大になる。
開いている
`rejected`（人が開いた却下の pull request も入る）と `submission` は、100 件を超えると、その一覧が 100 件ごとに
1 回増える。
ただし次の条件のときは、この数を超える:

- ボットの pull request だけなら、同じ条件で合計 1,096 回（判定 1 件が 3 回多く、開いているフォームの Issue
  20 件を取り込みの確かめで 1 回ずつ読む。閉じる判定は判定より少ないので、混ざっても増えない）。
- 開いているフォームの Issue（`submission`。状態のラベルのないもの）は、どれも毎回の定期実行の取り込みの確かめで
  1 回か 2 回読む（ボットのコメントがあれば 1 回、なければブランチの pull request も読んで 2 回。上の「取り込まれ
  なかったフォームの Issue」の段落）。ボットの pull request が判定を待つ間、その Issue は開いたままなので、
  この分は Issue からの投稿の数とともに増える。上の 1,096 回は、20 件ともコメントのない場合。
- マージの直前に main が判定のときから動いていると、その `merge-queued` は判定し直す（上の段落、1 件 2 回まで）。
  main を動かすのは、ワークフローでは `sweep.yml` のマージだけで（`compat-main` のグループで 1 本ずつ動き、
  自分のマージの後は次の判定が新しい main を読むので判定し直しにならない）、ほかはオーナーや共同作業者の
  push か手でのマージなので、この分は上の数に入れていない。最悪でも 1 件につき 92 回増える。
- フォームの投稿の当て直しは 1 回につき枠を 1 つ（50 回分）使い、当て直し（最大 17 回）とその後の判定の
  残り（最大 11 回）の 28 回はその中に収まるので、上の数は増えない（コードからの計算。当て直しの後の判定が
  `mergeable` を読み直す分は、実行全体の読み直しの枠 10 回に入る）。
- その UTC 日にすでに自動マージがあると、判定 1 件ごとに、その日の自動マージ 1 件につき 1 回増える
  （1 日の件数を数えるため、マージした pull request を 1 件ずつ読む）。
- 投稿が変えるファイルと、同じ実行の中のマージで main が変えたファイルは、判定 1 件ごとに、ファイル 1 つに
  つき最大 2 回（main の木とマージ結果の木の blob）読む。上の数はファイル 1 つの投稿で、実測の
  `merge-queued` の後の判定はこの分（1 回）を含む。

保留が 20 件を超えると、この数は一定ではない。前回の判定の時刻を知るためにすべての保留のコメントを
1 回ずつ読み、保留の一覧も 100 件ごとに 1 ページ増える（ちょうど 100 件でも次のページを 1 回読む）。
保留がすべて同じラベルのとき、最悪の場合の 1 回の定期実行の呼び出しは
1,016 + (保留の件数 − 20) + (保留の件数 ÷ 100 の切り捨て) 回（ラベルが 2 つに分かれると、ページの数は
ラベルごとに数える）。実測:

| 保留の件数 | 1 回の定期実行の呼び出し（最悪の場合） |
|---|---|
| 20 件 | 1,016 回 |
| 40 件 | 1,036 回 |
| 100 件 | 1,097 回 |
| 300 件 | 1,299 回 |

保留が 20 件以上で 1,000 回を超える（最悪の場合）。ワークフローの `GITHUB_TOKEN` の上限は、
GitHub の文書「Rate limits for the REST API」では、リポジトリごとに 1 時間 1,000 回である。実際の値は、ジョブの中の
応答の見出し `x-ratelimit-limit` で分かる。この枠はそのリポジトリのすべての実行で共有され、同じ時間に動く
`judge.yml` の判定や発行も使う。表は、未処理の投稿の上限が当たるアカウントの保留ばかりのときの数で、人の
アカウントの投稿の判定は未処理の数え上げをしないので、1 件につき最大 41 回少ない（保留 20 件なら 200 回ほど）。
定期実行の上限（枠 20、`merge-queued` 10 件、後始末 5 件、取り込み 5 件）は、1 回の実行の呼び出しを抑える
ための値。トークンの上限を超えると、
GitHub はそれ以降の要求を断る（403 または 429。ツールにとっては `api-error`）。1 回の定期実行の順番は、
閉じた `merge-queued` の後始末、intake が閉じ損ねた却下の Issue、取り込まれなかったフォームの Issue、`merge-queued` の再判定とマージ（番号の小さいものから 10 件まで）、保留の一覧とコメントの
読み出し、前回の判定が古い保留からの再判定なので、先に済むのは後始末、マージ待ちのもの、判定が最も古い
保留である。断られた後の判定は `hold-retry`（`api-error`）になるか、ラベルやコメントを書けずにその実行が
`api-error` で止まる（続く発行も同じく断られれば次の実行が発行する）。処理しなかった投稿はラベルが
そのまま残るので、次の定期実行が一覧に入れて扱う。マージは閉じた pull request には行わないので 2 度
マージすることはなく、マージ済みで答えが届かなかったものは次の実行の後始末が仕上げる。投稿が消えることは
ない。閉じた `merge-queued` の後始末は、保留の窓 20 件の枠を 1 件につき 1 つ使う（後始末は 1 件 11 回まで
で、判定より少ない）ので、後始末があるとこの数は減る。`merge-queued` の処理は 1 件につき枠を 2 つ使うので、
この表の数に足されることはない（表は `merge-queued` のない実行の数。`merge-queued` の一覧も 100 件ごとに
1 ページ増える）。同じ作成者の保留は 1 回の
定期実行の中で数え上げを 1 回にまとめる
（`tests/test_mergeable_null.py` の `CallBoundTest` が判定 1 件の数と、この表の数を数え、
`tests/test_automation_limits.py` が閉じる判定の数と、`merge-queued` と後始末の混ざった実行の数を数える）。

GitHub は pull request を開いた直後や push の直後、`mergeable` を裏で計算していて、しばらく `null` を返す
（main が動いた後の最初の読み出しも同じ）。
判定は `null` を読むと、3 秒おきに最大 3 回 pull request を読み直す（`collect.MERGEABLE_REREADS`・
`collect.MERGEABLE_WAIT_SECONDS`。待つのは合わせて 9 秒まで、呼び出しは 3 回まで増える）。定期実行の中では、
読み直しは実行全体で 10 回まで（`automation.SWEEP_MERGEABLE_REREADS`。先に判定したものから使う）で、
使い切った後の `null` はすぐに `merge-pending` になる。pull request のイベントで動く判定（`judge.yml`）は
それぞれ 3 回まで読み直す。それでも `null`
なら `hold-retry`（`merge-pending`）。読み直した pull request の head のコミットか向け先のブランチが最初に
読んだものと違えば、2 つの状態を混ぜて判定せずに `hold-retry`（`pull-changed`）にする。

| Issue のラベル | 意味 |
|---|---|
| `automerge-halted` | 開いている間は自動反映の停止状態。閉じると再開 |
| `review-queue` | 前回の確認以降の変更の一覧（製品別、不利な変更が先頭）。発行のたびに更新 |
| `unfavourable-limit` | 製品ごとの不利な変更が 1 日の上限を超えた（`unfavourable-daily-limit` の一時保留と、1 件だけで上限を超える `submission-exceeds-daily-limit` の保留。製品ごとに 1 件で、保留のたびに編集し直す。上限が当たらない人のアカウントの投稿では開かない） |
| `page-proposal` | 「ページの記述への提案」フォームの Issue（データの訂正・削除の依頼も含む）と、「記事ページへの問題の指摘・質問」フォームの Issue。データの投稿ではない（9 章） |

### ラベルの一覧（`compat.py labels`）

ツールが書き込み・読み取りするラベルは次の 12 個だけで、`tools/compat/labels.py` の `MEANINGS` と同じ
（`tests/test_labels.py` がこの表とコードを照合する）。ツールが Issue や pull request にリポジトリにない
ラベルを書き込むと、GitHub はそのラベルを灰色（`ededed`）・説明なしで作る。一方、Issue フォームは、
リポジトリにないラベルを Issue に付けない（GitHub の文書「Syntax for issue forms」）。`opened` の
intake は本文でフォームを見分けて自分でラベルを付けるが、定期実行の取り込みと手動の取り込みは、`submission` か
`page-proposal` のない Issue を扱わない。そこで、最初の Issue や pull request の前に、オーナーが
`compat.py labels --execute` で足りないものを作る。`--execute` なしでは一覧を表示するだけで、何も送らない。すでにあるラベルは、色や
説明が違っても変えず、消すこともしない。

| Label | Meaning |
|---|---|
| `automerge-halted` | while an Issue with this label is open, automatic merging is halted |
| `hold-halted` | judged while automatic merging was halted; the owner removes it to re-judge |
| `hold-host-pending` | not given (rule 5 is not used) |
| `hold-owner-review` | waits for the owner |
| `hold-retry` | held after a temporary failure; judged again every hour |
| `hold-temporary` | held for now (by a limit, or a draft pull request); judged again every hour |
| `merge-queued` | pull request judged merge; the merge job merges it |
| `page-proposal` | a proposal or a question about a page, or a correction or removal request (not a data submission) |
| `rejected` | rejected; a form Issue and its bot pull request are closed; a new push or new Issue is judged again |
| `review-queue` | the Issue that lists the changes since the owner's last review |
| `submission` | a data submission made with an Issue form |
| `unfavourable-limit` | the Issue of a product whose unfavourable changes exceed the daily limit |

## 2. 事後確認（review queue）

1. `review-queue` の Issue を開く。製品ごとに、確認済みの木（`policy/review.json` の
   `reviewed_through`）以降の変更が次の順に並ぶ。
   - `large change <理由コード>`: 既存製品の大きな変更。`file-deleted`（削除されたファイル。製品ファイル
     なら「the product is no longer published」と添える）、`version-removed`、`product-url-changed`、
     `product-variants-changed`、`statements-deleted`（削除された記述が `limits.max_deleted_statements`
     を超えた。件数を添える）。自動マージされる変更（6 章の切り替えが `auto` のとき。人のアカウントの
     `statements-deleted` は切り替えによらない）で、ここで見つけて必要なら 3 章の手順で戻す
   - `product definition changed`、`removed statements: <件数>`
   - 変わった記述。`unfavourable`（状態が下がった）と `weaker source`（使う出典が弱くなった。6 章の
     切り替えが `auto` なら自動マージされる。人のアカウントの投稿はこの切り替えでは保留にならない）の
     付いたものが先頭
   - `removed <キー>`: 消えた記述
   自動マージした記述はページでも未確認の印（`unreviewed`）が付く。概要のページの行の状態と製品ごとの
   合計は項目の答えで決まる。そのため項目ごとの記述 1 件の変更は、その項目の行の状態と合計も変えることが
   ある。
2. 手元で確かめる場合: 確認済みのコミットを別のディレクトリに取り出し、
   `python -I -B compat.py review-queue --tree . --reviewed-tree <そのディレクトリ>` を実行する
   （GitHub には何も送らない）。
3. 確認が終わったら `policy/review.json` の `reviewed_through` を確認したコミットに更新する
   （オーナーのコミット。`policy/` の変更は自動マージされない）。

## 3. 差し戻し（Reverting a merged submission）

自動マージは投稿 1 件を squash コミット 1 件にする。コミットの最後の段落に `Compat-Submission`
（pull request の番号）、`Compat-Product`、`Compat-Unfavourable` に加え、大きな変更には
`Compat-Large-Change: <理由コード>`（1 行に 1 つ）、出典が弱くなった変更には
`Compat-Weaker-Source: <件数>` が付く。最後の 2 行は、判定した結果の木の id（`Compat-Judged-Tree`）と、判定で
読んだ main の先端（`Compat-Judged-Tip`）で、後の定期実行がマージを比べ直すのに使う（1 章）。投稿者の GitHub の
ログイン名は付けない（ボットのコメントにも書かない）。

1. 戻すコミットを探す。事後確認の一覧（2 章）の製品名と、ファイル・記述のキーから、手元の clone で
   次のどれかを使う（GitHub には何も送らない）。
   - `git log --format="%H %s" -- products/<製品>.json support/<製品>/`（その製品に触れたコミット）
   - `git log --grep="Compat-Large-Change: file-deleted"`（理由コードで探す）
   - `git log --grep="Compat-Submission: <番号>"`（pull request の番号が分かっているとき）
2. `git revert <コミット>` で打ち消すコミットを作り、main に push する。後の投稿が同じファイルを
   変えていて衝突したときは、衝突を解いてからコミットする。オーナーの push は判定を通らないが、発行の
   ビルドが main 全体を検査し、通らなければ発行せずに停止する（4 章）。push の前に
   `python -I -B compat.py validate .` を実行する。
3. main への push で `publish.yml` が動き、`dist` を作り直す（次の発行で戻した内容が出る）。ページに
   出るまでの目安はビルドの時間 + 約 5 分（raw のキャッシュ）。
4. 戻した記述も、確認済みの木と違えば一覧に残る。確認が済んだら `policy/review.json` の
   `reviewed_through` を進める（2 章の 3）。
5. 同じ人が繰り返す場合は 5 章（拒否一覧）へ。

## 4. 停止と再開

- 止める: Actions の「Halt automatic merging」を実行する（`automerge-halted` の Issue が開く）。
  `policy/automerge.json` の `enabled` を `false` にするコミットでも止まる。
- 止めている間に判定された投稿には `hold-halted` が付き、再開しても自動ではマージされない。
- 再開: `automerge-halted` の Issue を閉じる（`enabled` を戻す）。`hold-halted` の付いた投稿は内容を
  見てからラベルを外す。外すと再判定される（`judge.yml` はラベルを外したときにも動く）。
- ビルドが失敗したとき（最後の関門）、マージ後の木が判定した木と違ったとき、`dist` の履歴が食い違った
  ときも、ツールが同じ Issue を開く。原因を直してから閉じる。

### `enabled` が `false` のとき

`enabled` が `false` の間、各ワークフローは次のように動く（`true` にするのは、そのためだけの 1 回のコミットで行う）:

- `judge.yml`（`judge-pr`）: 判定は動く。規則 1 のうち費用の小さい検査（`main` 向けか、拒否一覧、
  ファイル数）だけを先に行い、当たれば却下する。それ以外の投稿は、ファイルを読む前に規則 3 で保留に
  なる。理由コードは `halted-switch` の 1 つだけで（`hold-halted` がすでに付いた投稿の再判定でも同じ）、
  ラベルは `hold-halted`。JSON・検査の誤り（規則 2）や保護パス（規則 4）にはまだ当てないので、
  コメントに出ない。ボットのコメントは「Automatic merging is halted; the owner removes the label
  hold-halted to re-judge this submission.」と次に起こることを書く。マージはせず、保留の Issue も閉じない。
- `sweep.yml`（`sweep`）: `merge-queued` の投稿も（1 回 10 件まで）、`hold-temporary`・`hold-retry` の投稿も
  再判定され、同じく `hold-halted` になって以後の定期実行の対象から外れる。何もマージせず、未処理の投稿の上限を
  超えた投稿も閉じない。続く発行は動く。規則 1 の費用の小さい検査で却下されたボットの pull request は、
  止めていないときと同じく Issue と一緒に閉じ、intake が閉じ損ねた却下のフォームの Issue も閉じる（1 章の
  「フォームの投稿の却下」）。取り込まれなかったフォームの Issue も、止めていないときと同じく取り込む（intake と
  同じく停止の状態を読まない。1 章の「取り込まれなかったフォームの Issue」）。
- `intake.yml`（`issue-to-pr`）: フォームの Issue は、止めていないときと同じく pull request になり（`hold-retry`）、
  定期実行の判定で `hold-halted` になる。判定のコメントは Issue にも付く。投稿にできないフォームの Issue は、
  止めていないときと同じく却下して閉じる（intake は停止の状態を読まない）。ページの記述への提案は変わらない。
- `publish.yml`（`publish`）: 変わらない。オーナーが main に入れたコミットは発行される。
- `halt.yml`: 変わらない（停止の Issue を開く）。
- `true` にした後: `hold-halted` の付いた投稿は自動では再判定されない。内容を見てラベルを外すと
  再判定され、マージの判定ならマージされる。

## 5. 利用者の制限

- 拒否一覧: `policy/denylist.json` の `logins` にログイン名を足す（大文字小文字は区別しない）。その人の
  投稿は却下される。
- ユーザーのブロック: GitHub の個人設定からブロックする。
- 急増したとき: リポジトリの Settings → Moderation options → Interaction limits で、期間を決めて
  投稿を制限する（24 時間〜6 か月。期限で自動的に解除される）。
- 制限値（アカウント日数、件数）は `policy/automerge.json` の `limits` で変える。日付の境界は UTC。

## 6. 切り替え

| 事項 | 既定 | 変える場所 |
|---|---|---|
| 項目定義（`items/`）の変更の自動反映 | しない | `classes.items` を `auto` |
| 出典が弱くなる不利な変更 | する（事後確認の一覧に `weaker source` と出る。製品ごとの不利な変更の 1 日の上限に数える） | `unfavourable_weaker_source` を `hold`（人のアカウントの投稿には当たらない） |
| 既存製品の大きな変更: 記述の大量削除 | する（`limits.max_deleted_statements` を超えた削除を一覧に `statements-deleted` と出す） | `product_changes.statements_deleted` を `hold`（上限を超えた削除を保留。人のアカウントの投稿には当たらない） |
| 既存製品の大きな変更: ファイル削除（製品ファイルを含む） | する（一覧に `file-deleted`） | `product_changes.file_deleted` を `hold` |
| 既存製品の大きな変更: バージョンの削除・改名 | する（一覧に `version-removed`） | `product_changes.version_removed` を `hold` |
| 既存製品の大きな変更: `url` の変更 | する（一覧に `product-url-changed`。一覧にないホストのアドレスは文字として表示する） | `product_changes.url_changed` を `hold` |
| 既存製品の大きな変更: `variants`・`default_variant` の変更 | する（一覧に `product-variants-changed`） | `product_changes.variants_changed` を `hold` |
| 新製品（URL なし）の自動反映 | する | `product_changes.new_product` を `hold` |
| 製品名の変更の自動反映 | する | `product_changes.display_names` を `hold` |
| 制限値 | `CONTRIBUTING.md` の規則 9 の値 | `limits` |
| 作成からの日数、1 人 1 日のマージ、未処理の投稿、製品ごとの不利な変更の上限と、`unfavourable_weaker_source`・`product_changes.statements_deleted` の切り替えを当てないアカウントの種類 | `User`（人のアカウント） | `limits.unlimited_account_types`（`[]` にすると、すべての種類に当てる） |

どの切り替えでも変わらないもの: 保護パス（`items/`、`spec/`、`policy/`、`schema/`、`tools/`、`tests/`、
`.github/`、文書）の保留、`change-unclassified`（`based_on` の変更
など）の保留、拒否一覧・表示文字列・スキーマの検査、投稿者ごとと 1 日の件数の上限（1 人 1 日のマージの
上限はフォームの投稿だけに当たる）、未処理の投稿の上限（フォームの投稿と人の pull request を別々に数える）。
ただし作成からの日数、投稿者ごとの 2 つの上限と製品ごとの不利な変更の上限は、`limits.unlimited_account_types`
の種類のアカウントには当たらない（上の表）。
出典ホストの一覧（`policy/source-hosts.json`）は、ページでリンクにするアドレスだけを決める。一覧にない
ホスト・パス・クエリのアドレスも検査は受け付けて残し（`tools/compat/urls.py` の `UNLISTED`）、ビルドが公開データの
その出典（と製品）に `"url_linked": false` を付ける。オーナーがホストを一覧に足すと、次のビルドから印が消えて
リンクになる。
製品ファイルだけを消す投稿は、残る `support/<製品>/` が存在しない製品を指すので検査で却下される
（`ref-unknown-product`）。製品ファイルと `support/<製品>/` をまとめて消す投稿は `file-deleted` として
自動マージされ、事後確認の一覧にその製品が「the product is no longer published」と出る。

## 7. ツールのコマンド

GitHub に送るコマンドは `--execute` がないと何も送らない（`--recorded <file>` で記録した応答を使った
試行だけ）。ワークフローは Python を `python -I -B compat.py ...` で起動する。

ツールは Python 3.12 以降で動く（`tools/compat/edit.py` が 3.12 で入った `shutil.rmtree` の `onexc` を
使う）。ワークフローの Python は 3.12 に固定している（Unicode 15.0.0。`tools/compat/display.py` の
`PINNED_PYTHON`・`PINNED_UNICODE`）。表示文字列の `display-unassigned`・`display-format` は実行する Python の
Unicode の表で決まるので、ほかの版の Python では `validate` が標準エラーに `unicode-version-mismatch` の
警告を出す（終了コードは変えない）。GitHub Actions の中（`GITHUB_ACTIONS=true`）では検査の結果として出して
失敗し、`--execute` のコマンドは何も送らずに止まる。版を上げるときは、ワークフローの `python-version` と
2 つの定数を一緒に変える。

`compat.py --help` はすべてのコマンドを示す。

| コマンド | 使う場面 |
|---|---|
| `judge-pr` | pull request の判定（`judge.yml`）。`--merge` でマージまで |
| `sweep` | 待ち行列の再判定とマージ、続けて発行（`sweep.yml`） |
| `issue-to-pr` | フォームの Issue を pull request にする（`intake.yml`）。ページの記述への提案はラベルを付けるだけ（9 章）。`--manual` で環境変数 `COMPAT_ISSUE_NUMBER` の番号の Issue を取り込む（`intake.yml` を手で動かしたとき。1 章の「手動の取り込み」） |
| `publish` | `dist` の発行（`publish.yml`） |
| `halt` | 停止の Issue を開く（`halt.yml`） |
| `review-queue` | 事後確認の一覧 |
| `forms --write` / `--check` | Issue フォームの生成と照合（製品を足したら `--write`） |
| `export-form-fields` | フォームの欄 id をサイト用の JSON で出す。`prefill` はリンクが埋めてよい欄で、まとめて回答のフォーム（`answers`）では製品、出典の欄（`source_type`・`source_url`・`source_title`・`version_tested`・`method`）と行の欄（`lines`。`lines_field` にもその id）。行の欄には出典の行（`source: ...`）も書ける |
| `site-keys <homepage>` | 記事ページの見出しキーと `items/` の節の照合。`--strict` で厳密な照合（10 章） |
| `labels` | ツールが使うラベルの一覧（1 章）。`--execute` でリポジトリにないものだけを作る |
| `move-section` / `rename-section` / `rename-item`（`--merge` を含む）/ `split-item` | ページの変更にデータを合わせる（10 章） |
| `export-snapshot --page` / `--overview` / `--renames` | サイトに同梱するスナップショットを書く（10 章の仕上げ、`docs/dist-v1.md`） |
| `template --tree . --product <製品> --out <フォルダ>` | 未回答の仮の値を並べた support のファイル（`support/<製品>/<領域>.json` があればそれをもとにし、回答のない項目にだけ仮の値を足す）と項目の一覧 `items.tsv`。`--area`・`--page`・`--items <ファイル>` で一部だけ、`--tsv` で TAB 区切りの `answers.tsv`（CONTRIBUTING.md の「Many answers at once」） |
| `from-tsv --tree . --product <製品> --file <TSV> --out <フォルダ> --source-type ...` | 埋めた `answers.tsv`（または `キー 答え [位置] [\| 注記]` の行）から support のファイルを書く。受け取れない行は除いて一覧にする（`tools/compat/lines.py`、フォーム「まとめて回答」と同じ規則） |
| `validate` / `build` | 木の検査とビルド。`policy/display.json` について知らせることがあれば、標準エラーに `note: ...` の行を出す（終了コードは変えない。11 章）。`validate` は、選択肢に日本語か英語の短い説明（`choice_labels` / `choice_labels_en`）がない項目にも `note: item-choice-label-missing` を出す。これも止める理由にはならない（終了コード 0 のまま）。サイトは説明の代わりに選択肢の名前を出すので、説明を足す。日本語と英語の一方にしか説明がない選択肢には、`note: item-choice-label-one-language` も出す（もう一方の言語の説明を足す）。`policy/display.json` の `own_products` に製品でない id があれば `note: own-products-unknown-id` を出す（その id には印が付かない。綴りを直すか消す）。行（aspect のある行ではその aspect）を指す機能の項目がどれも `restriction`（「拒否するか」の項目）なら `note: row-restriction-only` を出す（その行はどの製品でも「不明」のままで、未参照の行の一覧にも載らない。`restriction` でない項目を足すか、参照を確かめる） |

## 8. Reason codes of the tools (owner side)

Codes a contributor can meet are in `CONTRIBUTING.md`. These come from the build, publishing,
configuration and the helper commands:

| Code | Meaning |
|---|---|
| `row-id-section-key` | spec/rows.json: a row id equals a section key (the section of an item or the key of a heading of spec/headings-without-items.json, a dotted prefix of one, either with the page id in front, or a page id): give the row another name |
| `build-reviewed-tree-missing` | build needs --reviewed-tree pointing to an existing directory: pass . (the data tree itself) to check a build without review marks, or the owner-reviewed tree when publishing (docs/operations.md) |
| `build-validation-failed` | the tree does not validate; nothing was written |
| `build-output-too-large` | an output file exceeds half of the page-side limit |
| `build-output-schema` | an output file does not match schema/dist-v1.schema.json (tool bug) |
| `build-out-unexpected-content` | the output v1 directory holds files the build does not produce |
| `build-section-name-unusable` | a section key (or page id) is too long or starts with a reserved device name |
| `build-write-failed` | writing the build output failed; `<out>/v1` is the complete previous output (or absent when there was none) or the complete new one, and no `.v1-new-*` directory is left |
| `build-restore-failed` | the final rename and the renaming back of the previous output both failed; the finding names `<out>/.v1-old-<pid>` (the complete previous output) and, after it, the command that renames it to `<out>/v1` |
| `unicode-version-mismatch` | the running Python has other Unicode tables than the pinned Python 3.12 (section 7); `validate` warns locally and fails in GitHub Actions, `--execute` commands stop |
| `product-order-duplicate` | `policy/display.json` names a product id twice (in `first`, in `last`, or in both); validation fails; keep the id once, in the list where the product is to be shown (chapter 11) |
| `product-order-unknown-id` | note, not a failure (`validate` and `build` print it on standard error as `note: ...`; the exit status does not change): `policy/display.json` names an id that is not a product (the fourth column names it); the id is ignored; correct the spelling or remove the id (chapter 11) |
| `product-order-unplaced` | note, not a failure (as above): a product is in neither `first` nor `last` of `policy/display.json` (the fourth column names it), so it is shown between the two lists, sorted by id; add its id where it is to be shown (chapter 11) |
| `own-products-unknown-id` | note, not a failure (as above): `own_products` of `policy/display.json` names an id that is not a product (the fourth column names it); the id is ignored, so no product gets the owner's mark for it; correct the spelling or remove the id (chapter 11) |
| `item-choice-label-missing` | note, not a failure (`validate` prints it on standard error as `note: ...`; the exit status does not change): a choice other than other has no short label in `choice_labels` or `choice_labels_en` of its item (the pointer names the field and the choice); the site shows the choice name instead; add a short label. A contributor can meet it too (`CONTRIBUTING.md`) |
| `item-choice-label-one-language` | note, not a failure (as above): a name has a short label in `choice_labels` or in `choice_labels_en` but not in both (the pointer names the field that has it and the name); the same choice also gets `item-choice-label-missing` for the other field; add the label in the other language. A contributor can meet it too (`CONTRIBUTING.md`) |
| `row-restriction-only` | note, not a failure (as above): every feature item that refers to a row of `spec/rows.json` (or to one aspect of it; the pointer ends with `/aspects/<aspect>`) is marked `restriction`; such items take no part in row states, so the row (or aspect) stays unknown for every product and is not listed in `unreferenced_rows` either; add an item that is not a restriction, or check the references |
| `manifest-content-commit-missing` | manifest has no content_commit |
| `manifest-bad-value` | manifest value has the wrong form |
| `manifest-page-mismatch` | a page summary file does not match its manifest entry (size or SHA-256) |
| `snapshot-page-missing` | the page file does not exist in the build output |
| `snapshot-section-missing` | a section file listed in the page summary does not exist in the build output |
| `snapshot-section-mismatch` | a section file differs from its entry in the page summary |
| `snapshot-bad-value` | the page summary lists a section with a bad key or path |
| `snapshot-out-unexpected-content` | the snapshot directory holds files the export does not produce |
| `snapshot-too-large` | a snapshot file exceeds half of the page-side limit |
| `snapshot-overview-missing` | v1/overview.json does not exist in the build output |
| `snapshot-overview-mismatch` | v1/overview.json differs from its manifest entry (size or SHA-256) |
| `snapshot-renames-missing` | v1/renames.json does not exist in the build output (`export-snapshot --renames`) |
| `snapshot-renames-mismatch` | v1/renames.json differs from its manifest entry (size or SHA-256) |
| `product-not-found` | the product named on the command line does not exist in the tree |
| `edit-not-found` | the item to rename or split does not exist |
| `edit-target-exists` | the new item id already exists |
| `edit-bad-id` | the new item id does not match the item id pattern |
| `edit-result-invalid` | the tree would not validate after the change; no file was changed |
| `edit-target-historical` | the new id or key was used before and is recorded as an old one in spec/renames.json |
| `edit-section-not-found` | the section key to move or rename is not used by any item |
| `edit-page-unknown` | the target page id is not listed in spec/pages.json |
| `edit-page-same` | the section is already on the target page |
| `edit-section-exists` | the new section key is in use; merging needs --merge |
| `edit-section-prefix` | the new section key is a dot-prefix of another key, or another key is a dot-prefix of it |
| `edit-area-missing` | the new id starts with an area that has no items file |
| `edit-merge-conflict` | `rename-item --merge` would lose something; the line points at the cause: the items differ in `kind`, the old item refers to a row or aspect the kept item does not (`rows`), has `renamed_from` ids, has a mapping exception, or a product has statements on both items (each statement on the old item is named). Nothing was written; resolve the cause first (chapter 10.10) |
| `edit-write-failed` | an edit command could not write a file for an operating-system reason (a read-only or locked file); the line names the file and the fourth column says to make it writable and run the command again; no data file was changed and the temporary directory is removed |
| `drift-tree-invalid` | `site-keys --strict`: the tree does not validate; fix the findings of `validate` first |
| `drift-page-problem` | `site-keys --strict`: a key problem on a page (malformed key, keyed heading without content of its own, a key that is a dot-prefix of another, stray `data-compat` attribute, wrong body `data-compat-page`). On a generated page of the split site the same problems except the two that need a whole manuscript (keyed heading without content of its own, dot-prefix); the fix there is to regenerate the pages |
| `drift-page-without-file` | `site-keys --strict`: a page id of `spec/pages.json` or of an item has no page file on the site |
| `drift-page-unreadable` | `site-keys --strict`: a page file (also a generated page) is not valid UTF-8 or cannot be read; its keys are not checked, so the findings that depend on them are left out until it is fixed (for a generated page: `drift-generated-key-missing` of its data page) |
| `drift-file-without-page` | `site-keys --strict`: a file under `iec_61131-3/` or `iec_61131-3/ref/` whose body has a `data-compat-page` id that `spec/pages.json` does not list |
| `drift-key-duplicate` | `site-keys --strict`: a key on two pages of `spec/pages.json` (the manuscripts), or twice on one; the generated pages are not counted here |
| `drift-generated-key-missing` | `site-keys --strict`, split site: a key of the manuscript is on no generated page of its data page; regenerate the pages with the site's generator (chapter 10) |
| `drift-generated-key-extra` | `site-keys --strict`, split site: a key on a generated page that the manuscript does not have; regenerate the pages |
| `drift-generated-key-duplicate` | `site-keys --strict`, split site: a key on two generated pages of a data page, or twice on one (also a stray keyed copy of a page left in the folder); regenerate the pages, remove the copy |
| `drift-generated-heading-differs` | `site-keys --strict`, split site: the heading with the key has another tag or text on a generated page than in the manuscript; regenerate the pages |
| `drift-key-without-section` | `site-keys --strict`: a heading key without a data section that is not in `spec/headings-without-items.json` |
| `drift-allow-stale` | `site-keys --strict`: an entry of `spec/headings-without-items.json` whose heading is gone or now has items |
| `drift-section-without-heading` | `site-keys --strict`: a data section whose key no page has |
| `drift-page-mismatch` | `site-keys --strict`: the items of a section name another page than the page that holds its key (`move-section`) |
| `drift-snapshot-missing` | `site-keys --strict`: the bundled snapshot directory or one of its expected scripts is missing (`renames.js` is always expected) |
| `drift-snapshot-extra` | `site-keys --strict`: a file in the snapshot directory that `export-snapshot` does not write |
| `drift-snapshot-differs` | `site-keys --strict`: snapshot scripts of a page (or `overview.js`, `renames.js`) differ from what `export-snapshot` writes for this tree (stale data; also reported when the policy does not count unreviewed statements and the snapshot was built against another reviewed tree) |
| `drift-snapshot-reviewed-state` | `site-keys --strict`: snapshot scripts that differ only in the review marks (`unreviewed`, `unreviewed_statements`, `unreviewed_removed`): the snapshot was built against another reviewed tree than the one compared with; pass the tree of that build with `--reviewed-tree` (chapter 10) |
| `template-exists` | the template output file already exists |
| `usage` | bad command line arguments |
| `merged-tree-mismatch` | after the merge, the merged commit's tree or parent differs from the judged result (the judged default branch tip with the pull request's changes; the tree id is computed by `gh.git_tree_sha`) (halt). Also when the default branch moved between the last read before the merge request and the merge itself: look at the commit and revert it if needed. A later sweep makes the same comparison for a merged pull request that still carries `merge-queued` (from the `Compat-Judged-Tree` and `Compat-Judged-Tip` lines of the squash commit), so a halt Issue that could not be opened is opened by the next run (chapter 1) |
| `owner-kill-switch` | the owner started the kill-switch workflow (halt) |
| `submission-exceeds-daily-limit` | a submission alone exceeds a daily limit; it is held for the owner (merge it by hand, or ask for smaller submissions). When the per-product limit of unfavourable changes is the cause, the Issue labelled `unfavourable-limit` of that product is opened or updated. That limit does not apply to a person's account (`limits.unlimited_account_types`) |
| `day-count-incomplete` | the counts of the UTC day are not complete: the commits reached the listing cap of 1,000 (judgments hold and retry until the next day or until the cap is raised), the API answer for an automatic merge has no `merge_commit_sha`, or a squash commit of the automation (confirmed by `merge_commit_sha`) has a final paragraph that does not parse as `Compat-...` trailers (compare `automation.commit_message` with `collect.TRAILER_RE`) |
| `open-count-incomplete` | a search of the contributor's own Issues and pull requests returned 1,000 results (the search API's limit) or `incomplete_results`; the judgment holds and retries. Only the contributor's own volume can reach it |
| `sweep-cleanup-failed` | `sweep`: a clean-up of a closed `merge-queued` pull request failed, the close of a form Issue that intake rejected and could not close failed, or a form Issue that intake never processed could not be taken in (log lines `cleanup-failed` and `cleanup-failed-summary`); the judgments and the publish of the run still ran, and the run exits with 1 (chapter 1) |
| `config-placeholder` | `repository.full_name` is still OWNER/REPO; nothing was sent |
| `config-repository-mismatch` | GITHUB_REPOSITORY differs from `repository.full_name` |
| `event-bad` | the event file is missing, unreadable or of the wrong kind |
| `manual-issue-bad` | `issue-to-pr --manual` (intake.yml started by hand): the number in `COMPAT_ISSUE_NUMBER` is not a whole number from 1 to 999999999; nothing was read or written (chapter 1) |
| `manual-issue-missing` | `issue-to-pr --manual`: GitHub answered 404 or 410 for the Issue (no such Issue, or it was deleted); nothing was written |
| `manual-issue-pull-request` | `issue-to-pr --manual`: the number is that of a pull request; nothing was written |
| `manual-issue-closed` | `issue-to-pr --manual`: the Issue is closed; nothing was written (reopen it first if it is to be taken in) |
| `manual-issue-not-form` | `issue-to-pr --manual`: the Issue carries neither `submission` nor `page-proposal`; nothing was written |
| `publish-up-to-date` | dist already holds a build of this source commit |
| `publish-not-newer` | dist holds a build of a newer source commit; dist never moves backwards |
| `publish-diverged` | the source commit of dist is not an ancestor of the default branch (halt) |
| `publish-build-failed` | the default branch does not validate or build; dist was kept (halt) |
| `publish-content-mismatch` | a file reachable from the new manifest is missing or differs in the content commit; the manifest was not updated (halt) |
| `publish-ref-conflict` | dist moved during publishing; nothing was forced (the next run publishes) |
| `publish-tree-mismatch` | the tree GitHub built from the published files does not have the tree id computed from the build output (log line with `expected_tree` and `returned_tree`), and the run exits with 1. For the content tree nothing was committed and dist did not move; for the manifest tree dist stays at the new content commit with the previous manifest and no manifest commit was made. Readers follow the manifest (`docs/dist-v1.md`), so both states are consistent: they keep reading the previous content commit. Not a halt: merging goes on, and the next publish tries again |

## 9. ページの記述への提案（page-proposal）

フォーム「Propose a change to the page text / ページの記述への提案」（`.github/ISSUE_TEMPLATE/page.yml`）
で開いた Issue は、データの投稿ではない。`issue-to-pr` は pull request を作らず、判定もコメントもせず、
ラベルを `page-proposal` だけにする（本文が壊れていても失敗しない）。このラベルの Issue は、1 人あたりの
未処理の投稿の数にも数えない。フォームの欄は、ページ id（`page`）、見出しキー（`section`）、提案の種類、
提案する文や変更、理由と根拠。サイトのリンクはページ id と見出しキーを入れて開く。

オーナーの対応:

1. 提案を読み、採るかを決める。規格の文が貼られていたら、その部分を Issue から消す。
2. 採る場合は、サイトのリポジトリ（homepage）で記事ページを直す。公開の手順はそのリポジトリの手順に従う。
3. 見出しを分けた・まとめた・移した、または見出しキーを変えた場合は、10 章の手順でデータを合わせる
   （`items/` を手で書き換えず、コマンドを使う）。項目の追加・変更が要る場合は `items/` を直す
   （`items/` の変更はオーナーのコミット）。
4. Issue に結果を書いて閉じる。

メーカーほかからのデータの訂正・削除の依頼も、このフォームで受ける（種類「Correction or removal request
(makers and others) / 訂正・削除の依頼（メーカーほか）」、ページ id は `compat`。CONTRIBUTING.md の
「訂正・削除の依頼」）。公開ファイル `v1/overview.json` の `notices.contact_url` がこのフォームを指す
（`docs/dist-v1.md`）。オーナーの対応: 依頼を読み、該当する記述を直すか消す（`support/` の変更はオーナーの
コミット）。投稿者の名前の削除を頼まれたときは、ボットのコメントや Issue にその名前が残っていないかを見て、
残っていれば消す（コミットには名前を書かないので、履歴は書き換えない）。Issue はオーナーが削除できるが、
pull request は削除できず、表示される作成者も残る（CONTRIBUTING.md の「集める情報」に書いたとおり）。Issue に結果を書いて閉じる。

フォーム「Problem or question about an article page / 記事ページへの問題の指摘・質問」
（`.github/ISSUE_TEMPLATE/article.yml`）も、データの投稿ではない。ラベルは同じ `page-proposal` で、`issue-to-pr`
と定期実行の扱いは上の提案と同じ（タイトルは `[article] ` で始まる）。フォームの欄は、ページのアドレス
（`page_url`）、種類（問題の指摘・質問）、内容。サイトは、互換性の表のある記事ページの最後のリンクで、
ページのアドレスを入れて開く（`?template=article.yml&page_url=<アドレス>`）。オーナーの対応: 読んで、Issue で
答えるか、上の手順 2〜3 でページやデータを直し、Issue に結果を書いて閉じる。

`page-proposal` ラベルは、最初の Issue の前にリポジトリに作っておく（1 章の「ラベルの一覧」）。

## 10. ページが変わったとき（When the page changes）

### 決まりごと

- 見出しの文は自由に変えてよい。データは見出しの文ではなく見出しキー（`data-compat` 属性）で結び付く。
- 見出しキー、項目 id、項目の `page` は、`items/` を手で書き換えず、次のコマンドだけで変える。
  `move-section`（ページの移動。`page` だけが変わる）、`rename-section`（キーの変更・統合）、
  `rename-item`（項目 id の変更。`--section` で別の節へ移す。`--merge` で既存の項目にまとめる）、
  `split-item`（項目の分割）。
- 項目 id は「見出しキー + `.` + 名前」の形にする（検査 `item-id-section-prefix`）。
- `rename-section`・`rename-item`・`split-item` は `spec/renames.json`（改名の履歴）に 1 件ずつ追記する。
  古い id を使う投稿は、検査で今の id を示す理由コード（`ref-renamed-item`・`ref-split-item`・
  `ref-renamed-section`）になり、フォームからの投稿は今の id に置き換えられる（分割のときは
  `form-item-split` で保留）。履歴にある古い id・キーは新しい id・キーとして使えない
  （`edit-target-historical`）。`spec/renames.json` は手で書き換えない。
- 履歴は、たどった先の今の id・キーと今の節キーごとのページとともに、公開ファイル `v1/renames.json`
  （`docs/dist-v1.md`）とスナップショット `renames.js` に載る。ページはこれで古い
  `#compat-section:<キー>`・`#compat-item:<id>` へのリンクを今の場所へ送る。
- 記事ページの一覧は `spec/pages.json`（ページ id とファイル）。ファイルは、そのページ id の見出しキーを
  決めるサイトのファイルで、オーナーが直す原稿（`iec_61131-3/index.src.html`・`oo.src.html`・
  `stdpou.src.html`）を書く。読者が開くページ（入口ページ `iec_61131-3/index.html` や
  `iec_61131-3/ref/<名前>.html`）は書かない。項目の `page` はここにある id だけ
  （`ref-unknown-page`）。Issue フォームのページ id の説明もここから作る（`forms --write`）。
- サイトのページは、サイトの生成ツール `gen_pages.py` が原稿から作る（入口ページ 1 つと `ref/` の
  ページ。使い方はサイトの `AGENTS.md`）。見出しとキーは原稿で直し、作られたページは手で直さない。
  この章の手順の「サイトで見出しを直す」「サイトで `data-compat` を変える」などは、どれも「原稿を直し、
  `gen_pages.py` を実行してページを作り直す」ことを指す。
- データの節を持たない見出しキーは、理由を添えて `spec/headings-without-items.json` に書く。
- `spec/` の 3 つのファイルは保護パス（パスの種類 `spec`、オーナーの確認待ち）。

作業の順番は、原稿を直す、`gen_pages.py` を実行する、データを変える（各節のコマンド）、仕上げ（最後に
`site-keys --strict`）。例: 原稿 `index.src.html` で見出しキーを変えたら、`gen_pages.py` を実行し、
`rename-section` を実行し、仕上げの最後に `site-keys --strict` を実行する。

どの手順も、データの変更の後に次の「仕上げ」を行う。`<homepage>` はサイトの作業ツリー、`<build>` は
空のディレクトリ。`<reviewed>` は公開のときは確認済みの木（2 章の `reviewed_through` のコミットを取り出したもの）。手元で確認済みの印を
付けずに確かめるだけなら `.`（データの木そのもの）でよい。`build` と最後の `site-keys` には同じ木を渡す。

```
python -I -B compat.py validate .
python -I -B compat.py build --tree . --reviewed-tree <reviewed> --out <build>
python -I -B compat.py export-snapshot --dist <build> --page <page> --out <homepage>/iec_61131-3/compat/snapshot/v1
python -I -B compat.py export-snapshot --dist <build> --overview --out <homepage>/iec_61131-3/compat/snapshot/v1
python -I -B compat.py export-snapshot --dist <build> --renames --out <homepage>/iec_61131-3/compat/snapshot/v1
python -I -B compat.py site-keys <homepage> --tree . --reviewed-tree <reviewed> --strict
```

`--reviewed-tree` は `build` と同じ意味（確認済みの印を比べる木）で、`--strict` のときだけ使える。省くと
データの木そのものになる。同梱スナップショットが別の確認済みの木でビルドされている（未確認の印が付いている）
ときに省くと、印の付いたスクリプトが `drift-snapshot-reviewed-state`（確認済みの印だけが違う。古いデータでは
ない）になる。そのときは、そのビルドに渡した木を `--reviewed-tree` に渡す。内容が違う（データが古い）ときは
`drift-snapshot-differs` で、木を合わせても残る。`--dist`（既存のビルド出力と比べる）は用意していない:
ビルド出力がデータの木より古いと、古いスナップショットも古いビルドと一致して通ってしまうため。

`export-snapshot --page` は変わったページごとに実行する（ページ移動では移動元と移動先の 2 ページ）。
`--overview` は同梱スナップショットに `overview.js` があるときに実行する（一覧は項目のページと節を持つので、
どのデータ変更でも変わる）。`--renames` は毎回実行する（`renames.js` は節キーごとのページを持つので、
節を足す・移す変更でも変わる。厳密な照合はこのファイルがないと `drift-snapshot-missing` を出す）。厳密な照合
（`--strict`）は問題 1 件につき 1 行を出し、行の末尾に直し方を書く。0 件なら終了コード 0。行の先頭の
コード（`drift-*`）は 8 章の表にある。ページのファイルが UTF-8 として読めないときは、そのファイルに
ついて `drift-page-unreadable` の行を出す（トレースバックは出さない）。

厳密な照合は、原稿と、`gen_pages.py` が作ったページ（以下、生成ページ）も比べる。ページ id ごとに、
`iec_61131-3/*.html` と `iec_61131-3/ref/*.html` のうち、body の `data-compat-page` がその id で、
`spec/pages.json` のファイル（原稿）でないものを、その id の生成ページとして扱う。生成ページが 1 つもない
id は、原稿との照合だけを行う（分けていないサイトの場合）。生成ページがあれば次を調べる。

- 原稿のキーは、生成ページのどれか 1 つにちょうど 1 回ある（どこにもない: `drift-generated-key-missing`、
  2 か所以上: `drift-generated-key-duplicate`）。
- 生成ページに、原稿にないキーがない（`drift-generated-key-extra`）。
- キーの付いた見出しのタグ（`h3` など）と文が、原稿と生成ページで同じ（`drift-generated-heading-differs`）。
- 生成ページのキーの書き方（キーの形、1 つのタグに 2 回、二重引用符でない、見出し以外の置き場所、body の
  タグとその値）。`drift-page-problem` で出す。原稿全体を見ないと決まらない 2 つ（キーの付いた見出しが
  自分の本文を持つこと、キーがほかのキーの先頭部分にならないこと）は原稿だけで調べる。

これらの行の直し方は、どれも「原稿から `gen_pages.py` でページを作り直す。生成ページは手で直さない」。
生成ページが全部古くても読めるように、これらのコードの行はページ id ごとに 50 行までにし、残りは
`... and <n> more` の 1 行にまとめる（最後の `strict: <n> finding(s)` はまとめた分も数える）。節との照合、
`spec/headings-without-items.json`、ページの食い違い、キーの重複（`drift-key-duplicate`）、スナップショットの
照合は、原稿のキーで行う。生成ページは原稿のキーを繰り返すので、`drift-key-duplicate` には
数えない。

照合するのはキーとキーの付いた見出しだけで、記事の本文は比べない。本文が原稿と同じかは、サイトの
生成ツールの `--check` で確かめる。

フォルダに残ったページのコピー（例: バックアップの `index_old.html`）も、body が `spec/pages.json` にある
ページ id を持てば生成ページとして扱う。分けたサイトでは、キーの
あるコピーは `drift-generated-key-duplicate` や `drift-generated-key-extra` で出るが、キーのないコピーは
何も出ないので、`site-keys` では見つからない。分けていないサイト（ほかに生成ページがない）では、そのコピーが
ただ 1 つの生成ページになるので、原稿のキーが `drift-generated-key-missing` で出る。

`validate` の文字の出力は 1 行を `コード<TAB>ファイル<TAB>位置` で出す。`ref-renamed-item`・
`ref-split-item`・`ref-renamed-section` の行には 4 列目（ヒント）が付く。中身は今の id（複数のときは
コンマ区切り）または今のキー。`--format json` では `hint` の項目。

### 10.1 見出しの文を変えた

1. サイトで見出しの文を直す。`data-compat` はそのまま。
2. データは変えない。仕上げを行う（スナップショットは見出しの文を含まないので差は出ない）。

なお `article.js` は見出しの文から `#Header.<文>` のアンカーを作るので、文を変えると古い
`#Header.` へのリンクは切れる。`#compat-section:<キー>` と `#compat-item:<id>` は変わらない。

### 10.2 節を別のページへ移した

1. サイトで見出し（`data-compat` 付き）と本文を移動先のページへ移す。
2. `python -I -B compat.py move-section --tree . --key <key> --to <page>`
3. 仕上げ（移動元と移動先の両方のページで `export-snapshot`）。

公開されるファイルの場所が変わる: `v1/sections/<移動元>/<key>.json` がなくなり
`v1/sections/<移動先>/<key>.json` ができる（`docs/dist-v1.md` の「Moving a section」）。移動元のページの
`#compat-section:<key>` へのリンクは、そのページだけでは解決しない。`v1/renames.json` の `section_pages`
が移動先のページを示す。

### 10.3 見出しキーを変えた

1. サイトで `data-compat` を新しいキーにする。
2. `python -I -B compat.py rename-section --tree . --from <old key> --to <new key>`
   （節の項目 id の先頭、全製品の記述のキー、`spec/mapping-exceptions.json` が変わり、履歴に残る）
3. 仕上げ。

見出しキーを変えたが、その見出しがデータの節を持たない（`spec/headings-without-items.json` にある）ときは、
データに節がないので `rename-section` は使えない（`edit-section-not-found`）。`spec/headings-without-items.json`
のその項目の `key` を新しいキーに手で書き換える。

### 10.4 節をまとめた

1. サイトで残す見出しに本文をまとめ、なくす見出しを消す（または `data-compat` を外す）。
2. `python -I -B compat.py rename-section --tree . --from <なくすキー> --to <残すキー> --merge`
   （項目は残す節とそのページに移る）。項目 id がぶつかると `edit-target-exists` で何も書かない。その
   ときは先に `rename-item` でぶつかる項目の名前を変える。
3. 仕上げ。

### 10.5 節を分けた

1. サイトで新しい見出し（新しいキーの `data-compat`）を作り、本文を分ける。
2. 新しい節へ移す項目ごとに
   `python -I -B compat.py rename-item --tree . --from <old key>.<name> --to <new key>.<name> --section <new key>`
   （新しい節がすでにあるときは `--section` を省いてもその節に入る。入った項目は、その節の既存の項目と
   同じページになる。コマンドの出力の `section_from` / `section_to` / `page_from` / `page_to` が、移る前と
   後の節とページを示す。新しい節がまだ項目を持たないときは項目のページは変わらず、別のページに置くなら
   最後に `move-section` で移す）。
3. 仕上げ。

### 10.6 節を足した

1. サイトに見出しを作り、`data-compat="<key>"` を付ける。
2. 項目を `items/<area>.json` に足す（`section` が `<key>`、id が `<key>.<name>`）。項目をまだ作らない
   ときは、`spec/headings-without-items.json` に `page`・`key`・`reason` を足す。
3. 仕上げ。

### 10.7 節を消した

1. サイトで見出しを消す。
2. 項目を残したいときは 10.4 のとおり別の節へまとめる。項目も消すときは、その節の項目を
   `items/<area>.json` から、その記述を `support/<製品>/<area>.json` から、例外を
   `spec/mapping-exceptions.json` から消す（`validate` が `ref-unknown-item` で残りを示す）。
   `spec/headings-without-items.json` にあったキーなら、その行も消す。
3. 仕上げ（`export-snapshot` は節がなくなったページの古いスクリプトを消す）。

### 10.8 ページを足した

1. サイトに新しいページの原稿を作る（`iec_61131-3/<file>.src.html`、`<body data-compat-page="<page>">`）。
   `gen_pages.py` の設定に原稿を足して実行し、入口ページ `iec_61131-3/<file>.html` と `ref/` のページを
   作る（サイトの `AGENTS.md`）。`compat/trust.js` の `pages` にも足す。
2. `spec/pages.json` に `{"id": "<page>", "file": "iec_61131-3/<file>.src.html"}`（原稿）を足し、
   `python -I -B compat.py forms --write` でフォームのページ id の説明を作り直す。生成ページは
   `spec/pages.json` に書かない（`site-keys --strict` が body の `data-compat-page` から見つける）。
3. 移す節ごとに 10.2 を行う（`move-section --to <page>`）。
4. 仕上げ（新しいページと移動元のページで `export-snapshot`）。

### 10.9 ページを消した

1. そのページの節を、10.2 で残るページへすべて移す。
2. `spec/pages.json` からページ（原稿の行）を消し、`python -I -B compat.py forms --write` を実行する。
3. サイトでページの原稿と、`gen_pages.py` が作った入口ページと `ref/` のページ（`gen_pages.py` の設定からも
   消す）と、`compat/trust.js` の `pages` の行を消し、同梱スナップショットの
   `<page>.summary.js` と `<page>/` を消す（`export-snapshot` は消さない。残ると厳密な照合が
   `drift-snapshot-extra` を出す）。
4. 仕上げ。

### 10.10 同じことを問う 2 つの項目をまとめた

1. 残す項目を決める（ページの記述がいちばん直接に説明している節の項目）。
2. `python -I -B compat.py rename-item --tree . --from <なくす項目> --to <残す項目> --merge`
   （なくす項目を `items/` から消し、各製品のその記述を残す項目へ移し（出典ごと）、履歴に
   `<なくす項目> -> [<残す項目>]` を足す。古い id は改名と同じく残す項目へ解決される）
3. 何かが失われるときは何も書かずに `edit-merge-conflict` を出す（項目の `kind` が違う、なくす項目にしか
   ない表の行・aspect、マッピングの例外、`renamed_from`、両方の項目に記述のある製品）。その原因を先に
   片づけてから（例: 製品ごとにどちらの記述を残すか決めて片方を消す）もう一度実行する。
4. 仕上げ。

## 11. 製品の並び順（`policy/display.json`）

公開するファイルの `products` の並び（サイトの対応表で、IEC 61131-3 の列の右に製品の列が並ぶ順）は、
`policy/display.json` に書いたとおりになる。この並びはオーナーが書く一覧で、データから計算したものでは
ない。投稿で対応状況や対応率が変わっても、並びは変わらない。並びを変えるのは、オーナーがこのファイルを
書き換えたときだけ。

ファイルの中身（`product_order`）:

- `first`: 左から並べる製品の id を、左から順に書く。決まり: 製品の `short_name`（サイトに出る名前）の
  アルファベット順（大文字小文字を区別しない）に書く。対応の度合いや評価で並べない（テスト
  `RepositoryDisplayPolicyTest` が確かめる）。
- `last`: 右端に並べる製品の id を、左から順に書く。どの製品も名前の順に並べるので、空にしておく
  （テスト `RepositoryDisplayPolicyTest` が確かめる）。
- どちらにも書いていない製品は、`first` と `last` の間に id の順で並ぶ。
- `basis`: 並びの根拠のメモ（英語、300 文字まで）。公開するファイルには入らない。
- `own_products`: オーナーが作った製品の id。今は空で、どの製品にも印を付けない。書くと、公開するファイルの製品に `"own_product": true`
  が付き、サイトがそのことを示せる（`docs/dist-v1.md`）。製品でない id（綴りの誤りなど）は印が付かないまま
  無視され、`validate` と `build` が標準エラーに `own-products-unknown-id` の `note:` 行を出す（失敗では
  なく、終了コードも変わらない）。綴りを直すか、id を消す。
- `notices`: サイトに出す文（英語・日本語）。`own_product_en`・`own_product_ja`（省略できる。今は書いていない）はオーナーの製品であること、
  `contact_en`・`contact_ja` は訂正・削除の依頼の仕方。`v1/overview.json` の `notices` に入り（サイトが同梱する
  `overview.js` に届く）、ビルドが依頼のフォームのアドレス（`contact_url`）を足す。

このファイルを変えるのはオーナーだけ。pull request でこのファイルを変えても自動マージされず、オーナーの
確認待ち（`path-owner-review`、規則 4）になる。

### 並び順を変える

例: 製品の `short_name` が変わり、名前の順が変わった（`studio5000` の `short_name` を `Logix Designer` にしたとする）。

1. `policy/display.json` の `first` で、`"studio5000"` を名前の順の位置（`"kv-studio"` の後、
   `"machine-expert"` の前）へ移す。
2. 検査とビルドをして、サイトの同梱データを書き出し直す（10 章の仕上げと同じコマンド。`<page>` は
   `spec/pages.json` のページ id ごとに 1 回）。

```
python -I -B compat.py validate .
python -I -B compat.py build --tree . --reviewed-tree <reviewed> --out <build>
python -I -B compat.py export-snapshot --dist <build> --page <page> --out <homepage>/iec_61131-3/compat/snapshot/v1
python -I -B compat.py export-snapshot --dist <build> --overview --out <homepage>/iec_61131-3/compat/snapshot/v1
python -I -B compat.py export-snapshot --dist <build> --renames --out <homepage>/iec_61131-3/compat/snapshot/v1
python -I -B compat.py site-keys <homepage> --tree . --reviewed-tree <reviewed> --strict
```

3. `<build>/v1/pages/<page>.json` の `products` の id が新しい順に並んでいることを見る。
4. `policy/display.json` とサイトの同梱データをそれぞれのリポジトリでコミットする。公開している `dist` は、
   次の発行（`publish`）で新しい並びになる。

同梱データを書き出し直すまで、`file:` で開いたページや公開ファイルを取れないときのページは前の並びのまま。
書き出し直していないと、最後の `site-keys --strict` が `drift-snapshot-differs` を出す。

### 製品が増えたとき・消えたとき

投稿者が新しい製品を足すと（URL のない新製品は自動マージされる）、その製品は `first` と `last` の間に
id の順で出る。このとき `validate` と `build` は標準エラーに次のような行を出す。失敗ではなく、終了コードも
変わらない。

```
note: product-order-unplaced	policy/display.json	/product_order	kv-studio: [note] a product is in neither first nor last ...
```

答え方: その製品の id を `first` の名前の順の位置へ書き足し、
上の手順でビルドし直す。フォームは製品 id の一覧を埋め込んで生成するので、`python -I -B compat.py forms --write`
でフォームも作り直し、`policy/display.json` と一緒にコミットする。

単体テストのうち次のものは、新しい製品が入ると、オーナーが直すまで失敗する:
`test_d26_products_choices` の `test_validate_prints_no_note` と `test_forms_list_the_new_products`、
`test_d42_small_fixes` の `test_the_repository_names_only_products`、`test_d7_product_order` の
`test_new_product_in_a_copy_gets_a_note_not_a_finding`、`test_p2_misc` の `test_generated_yaml_equals_committed_files`
と `test_eight_products_validate`（製品の一覧を固定している）、`test_d70_experience_and_product_pages` の
`test_every_product_has_a_page_that_becomes_a_link`（製品の URL が必要）。データ以外を変える投稿者は
pull request の前にテストを実行する（CONTRIBUTING.md の「投稿の方法は 2 つです」の 2）ので、直すまでの間、
その投稿者には自分では直せない失敗が出る。製品を足す投稿がマージされたら、早めに上の手順で直す。

製品が消えた（製品ファイルと `support/<製品>/` をまとめて消す投稿が自動マージされた）後は、
`policy/display.json` に残ったその id について `product-order-unknown-id` の `note:` 行が出る。その id は
並びでは無視される。id を消す。`own_products` に残っていれば、`own-products-unknown-id` の `note:` 行も出る。
そこからも消す。フォームの製品 id の一覧にも残っているので、`python -I -B compat.py forms --write` で作り直す。

### ファイルが壊れているとき・ないとき

同じ id を 2 回書いた（`product-order-duplicate`）、型が違う、知らないキーがある、`basis` が長すぎる、
などのときは `validate` が失敗し、`build` は何も書かない。既定ブランチがこの状態だと、ワークフローの
コマンド（`judge-pr`、`sweep`、`publish` など）はポリシーの検査の行を出して終了コード 1 で止まり、投稿の
判定も発行もしない。直してからコミットする。

ファイルを消すと、並びは id の順になる。このリポジトリではファイルがないと
テスト `RepositoryDisplayPolicyTest` が失敗する。
