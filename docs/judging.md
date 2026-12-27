# Judging support status / 対応状況の判定基準

English first, Japanese below. The two sections say the same thing.

## English

The data is based on IEC 61131-3; where editions 3 and 4 differ, it follows
edition 4. The elements of edition 4 that edition 3 does not have are marked
(80 rows).

### What a statement says

An item is one question about a product. A row is one feature of the list
`spec/rows.json`; its state is made from the items that refer to it.

A statement says whether one product supports one item, at the product's
versions, for one or more variants. An item that has no statement is shown as
unknown. Do not write a statement to say "unknown".

Each feature item has a `criterion` (`criterion_en`): the test that decides
`yes`. Judge against the criterion, not against the item title alone.

Item ids can be renamed or split (`spec/renames.json`). A statement under an
old id is refused with the current id named (`ref-renamed-item`); when the
item was split (`ref-split-item`), judge each new item against its own
criterion instead of copying the old statement to all of them. A statement
with a `value` on a yes/no item is refused (`value-on-feature`): state the
item with a `status`.

An item asks one thing. "The construct can be written" and "a wrong use is
rejected" are two items, and the second is marked `restriction` (for example
`oop.method.private` and `oop.method.private_call_rejected`). State each on
its own: a product can accept `private` and still not reject a call from
outside (`yes` and `no`).

### yes

- The product accepts the construct described by the criterion, with the
  name and form the item describes, and it behaves as the criterion says.
- Small differences that do not change what a program means (for example a
  different error message) do not prevent `yes`.

### partial

Use `partial` and write `notes` (required) when:

- only some of the forms, data types or positions of the item work;
- the feature works only under a condition that most users do not have and
  that is not a simple setting (write the condition in `notes` as well);
- the behaviour differs from what the standard defines for the item (for
  example a different rounding or a different result for negative operands);
- the feature exists under another name or with other parameter names. Write
  that name in `alt_name`. `alt_name` together with `yes` is rejected by the
  validator: a feature under another name is `partial`. Items whose criterion
  says "in the product's syntax" are the exception (see "Items of
  extensions" and "Items of meaning and items of form").

Some functions and function blocks have, next to the item for what they do,
separate items for one rule each: the input names (`input_names`, and for `sr`
and `rs` the items of the short and of the long names), the rounding of a
value halfway between two integers (for example
`stdfunc.conversion.numeric.real_to_int_half_even`), a data type (for example
`stdfb.counter.variants.plain_ctu_int` or `types.string.char_access_type`) or
`this` and `super` written without `^` (for example
`oop.method.this.no_dereference.fb`). State a
difference of names, rounding, type or notation only on the item that asks for
it (other names: `partial` with `alt_name`), and judge the other items by what
the function does, whatever its inputs are called. Example: a `ctu` whose
reset input is called `reset` is `yes` on `stdfb.ctu.ctu` and `partial` with
`alt_name` `reset` on `stdfb.ctu.input_names`.

The item that asks for a function or function block itself has an optional field `interface`: write there how
the product declares it. It does not change the judgment: another type or name in it is no reason for
`partial`.

### no

`no` needs evidence. Accepted evidence:

- a document of the vendor that says the feature is not supported, or a list
  of supported features that leaves it out where the list claims to be
  complete (`vendor_statement`, with `url`, or `title` for a document
  without an address, and `loc`);
- a test you ran (`tested`) with `version_tested` and `method`: what you
  wrote, and what the tool said;
- what you know from using the product (`experience`): you have seen that the
  product does not take it.

"I could not find it in the manual" is not evidence for `no`. Leave the item
without a statement instead.

### Items that state a restriction

An item marked `restriction` (a feature item) asks whether the product
rejects something the standard forbids or calls an error, for example a
keyword used as a variable name, or a read of `inst.in1` from outside a
function block. The answer says whether the product enforces the rule (reports
a violation as an error):

- `yes`: the product rejects it (an error message, the build fails).
- `no`: the product accepts it. `notes` are required and say what happens
  instead: the value is read, the value is written, a warning only, and so on
  (the validator reports `status-no-without-notes` otherwise). Exception: an
  entry with `version_removed` (written as `yes` for the versions before)
  shows as `no` from that version on without notes; the removal is the
  explanation.
- `partial`: the product rejects it in some places or forms only, or does
  something else than rejecting (for example it rejects it in functions but
  not in methods). `notes` are required, as for every `partial`.

The criterion of such an item usually says "is rejected" when the standard only
forbids the construct, and "is an error" when the standard calls it an error.
Both are judged in the same way.

These items stay in the data and you can answer them as usual, but they do
not count anywhere: the state of a row is made from the other items of the
row only, and the ✓◐✗? counts of a section and the totals of a product leave
them out. The site does not show them in the support tables. Example: a
product answers `yes` to "`shl` works" and nothing to "a negative shift count
is an error"; the row of `shl` is `yes`, not unknown.

### Items of extensions

An item with basis `extension` asks about something the standard does not
define. When its criterion says "in the product's syntax", it asks for the
capability: test it in the product's own syntax. The spellings the item gives
as examples (for example `__try` or `and_then`) are examples only; a product
that has the capability under another spelling is `yes`, without `alt_name`.
The other extension items ask for the form they show (for example
`x := y := 7;` or `ref=`), and the rules for `yes` and `partial` apply as
written.

### Items of meaning and items of form

Items of other bases can also say "in the product's syntax" (for example
`variables.var_external.declared_constant`). They ask what a program can
express, not how it is written, and are judged like the capability items
above. A declaration made on a screen of the tool counts as the product's
syntax, for example a variable table where an attribute is a check box. Such
an item usually stands next to an item of the text form (for example
`variables.var_external.constant`, "var_external constant ... end_var"),
which is judged by that text form: a product that declares only on a screen
does not have the text form. The field `asks` of the two items says which
is which (`function`, `syntax`); the site shows it as a mark before the title.

Many criteria contain a declaration that only prepares the test (for example
`var x: int := 5; end_var` before an operator is tested). Make such a
declaration in any way the product allows, a screen included; the item does
not ask about it.

An item on a temporary variable (for example
`pou.function_declaration.var_temp_any_form`) counts only variables that are
declared as temporary, with `var_temp` or in a place for temporary variables
of a variable table. Internal variables of a function that start anew at every
call do not count.

### Sources

- Every statement cites at least one source with `src`.
- `vendor_statement` is every document that the maker of the product
  publishes (manual, online help, compliance list, release note, application
  note). `manual` is another name of the same kind and is accepted.
- `experience`: you know it from using the product; no document, version or
  method is needed.
- Strength: `vendor_statement` > `tested` > `experience`. Use the strongest
  source you have; you need not look for a document first.
- `vendor_statement` needs `url`, an https address, or `title` for a document
  without an address. Any host is accepted; the hosts listed for the product in
  `policy/source-hosts.json` are shown as links, the others as text
  (the owner adds hosts to the list on request). A document without an
  address (a printed manual, a help file installed with the tool) is
  given by its `title` instead, and the chapter or page by `loc`; it is
  shown as text.
- One statement may cite two or more sources (at most 8 in `src`), for
  example the page that describes the function and the page with the
  table of initial values.
- A source of a product this product is based on (`based_on`) is not a source
  for this product.
- Replacing a source with a weaker one, or lowering a state on a weaker
  source, is merged automatically like other checked changes; the owner's
  review list names it as a weaker-source change and the owner may revert it.
  Give the reason in `notes` when you do this.

### Name form and symbol form

Some rows of the standard offer an operation both as a function name and as a
symbol (rows of the arithmetic, bitwise and comparison functions and of `eq`
and `ne` on enumeration values, and on durations and dates `add` and `+`,
`sub` and `-`, `mul` and `*`, `div` and `/` in the sections `stdfunc.time.add`,
`stdfunc.time.sub` and `stdfunc.time.mul_div`; the row master
`spec/rows.json` lists them with `aspects`). Such a row has
two aspects, `n` (name form) and `s` (symbol form), and each item refers to
the aspect it tests: the standard-function items to `n`, the operator items to
`s`. Judge each item only for its own form; a product that has `+` on
durations but not `add` is `yes` on the operator item and `no` on the
function item.

The rest of this part explains how the state of such a row is made. You do not
need it to answer an item.

How a row with aspects is derived: each aspect gets the combined state of
the items that refer to it (all `yes`: `yes`; all `no`: `no`; known but
mixed: `partial`; any item without a statement: unknown). The row is `yes`
when one aspect is `yes`; otherwise unknown when one aspect is unknown;
otherwise the better of the two aspects.

Durations and dates (the 36 rows with aspects in `stdfunc.time.add`,
`stdfunc.time.sub` and `stdfunc.time.mul_div`): every operand-type
combination that the standard gives a symbol for has its own operator item,
for example `time + time`, `ltime + ltime`, `tod + time`, `date - date`,
`dt - dt`, `time * number`, `time / number` and `time / time` (a `lint`
quotient), with the long types (`ltime`, `ltod`, `ldt`, `ldate`) as separate
items. A typed row (for example `stdfunc.time.add.add_time_function` and
`stdfunc.time.add.add_ltime_function`) has one function item on `n` and one
operator item on `s`. An overloaded-name row (for example
`stdfunc.time.add.add_durations`, `add` on time and ltime) has on `n` two
overloaded function items, one on the time set and one on the ltime set (for
that row: `add(t#1s, t#2s)` and `add(lt#1s, lt#2s)`), and on `s` the
operator items of both of its typed rows (for that row: `time + time` and
`ltime + ltime`). So every one of the 36 rows is `yes` for a product that has
only the function names or only the operators, and `no` for a product that
has neither (all its items stated `no`). On an overloaded-name row an aspect
is `partial` when one of its two items is `yes` and the other `no`. The rows
of `mod` and `div_time_lreal` on durations (from
`stdfunc.time.mul_div.mod_durations` to
`stdfunc.time.mul_div.div_ltime_lreal`) have no symbol in the standard and
only the function items; `stdfunc.time.mul_div.mod_durations` has the two
overloaded `mod` items, one per set.

### Variants and conditions

- A product has one or more variants (controller series, target). A statement
  without `variants` applies to all variants. If variants differ, write an
  array with one entry per group of variants; two entries must not cover the
  same variant. A variant that no entry covers is unknown.
- `conditions` (`firmware`, `setting`, `library`, `licence`, `target`) record
  what must be in place for the statement to hold. They do not change the
  state; they are shown as a note. If the condition is unusual, say `partial`
  instead and explain in `notes`.
- `version_added` and `version_removed` name versions of the product (or
  `≤` + version when only an upper bound is known). A feature removed at or
  before the latest version counts as `no`.

### Behaviour items

A behaviour item describes something the standard leaves to the implementer.
It has no `status` and does not count in the compliance rate.

- Write `value` (one of the item's `choices` when the item has them) and use
  `notes` for detail, for example a number or a code page from the maker's
  specification.
- When no choice fits what the product does, write `other`
  (when the item lists it) or leave `value` out, and say what happens in
  `notes`. Such an answer is never refused for the missing choice, and an
  `other` is accepted without `notes` too.
- On an item with the choice `fixed_limit`, the number of the limit goes into
  `limit` (`fixed_limit=255` in a line or in the form's value field). Leave it
  out when you do not know the number.
- An item marked `limit_range` (`operators.array_access.max_index_range`) asks
  for a range of two numbers: the range goes into `notes`, and `limit` is
  refused there.

A behaviour item with basis `standard` may also have a list `conforming`;
the page then marks a value outside the list as not conforming. No item has
such a list at present.

### Items on an outcome

For an overflow, a division by zero, a value outside a range and similar cases,
each item names one outcome, and you answer yes or no: does that happen? The
outcome is an error (titles "Error when ...", criteria "... is an error") or,
for a valid input, the usual result. Examples:

- `operators.add_sub.add_overflow`: with 127 and 1 given by the caller to
  the `sint` inputs `a` and `b` of a function block, `a + b` is an error
  (execution stops, `eno` is false, an error flag, and the like).
- `types.subrange.constant_value_out_of_range`: `pct := 150;` with `pct` of
  type `Percent: int (0..100)` is an error, when compiling or at run time.
  A value that comes from an input of the function block is
  `types.subrange.runtime_value_out_of_range`.
- `stdfunc.string.common.left_zero_length`: `left('pqr', 0)` returns the
  empty string `''` without an error.

Answer them with `status`:

- `yes`: the outcome happens. An error counts in any of the forms the
  criterion names, at compile time or at run time unless the criterion asks
  for one of them.
- `no`: something else happens. Say in `notes` what happens instead (for
  example "Wraps around without an error." or "Gives NaN without an error.").
- `partial`: the outcome happens only in some cases (for example an error at
  compile time for a constant, but the value wraps at run time); `notes` are
  required.

These items refer to no table row, so they change no row's state and no row
count. Like the other feature items, they are counted in the summary of their
section (restriction items are not).

Each of these items and each behaviour item asks about one operation in one
form: dividing a real by `0.0` with `/` and with the function `div` are two
items, and so are `5 / 0` and `5 mod 0`, the same overflow on real and on
lreal (for example `operators.add_sub.add_overflow_real` and
`operators.add_sub.add_overflow_lreal`), and the conversion of a NaN and of an
infinity to an integer. State each one on its own.

### Words

- Write `notes` and other texts in your own words. Do not copy sentences of the
  standard or of a manual. A short message that the tool printed in your test
  may be quoted in `method` as what the tool said.
- Do not write URLs or host names in these texts; put links into sources.
- Code such as `fb1.out`, a
  version such as `3.5.20.0` or `192.168.0.1:502` may be written between
  backticks: there the check skips host names and IPv4 addresses. URLs are
  refused with or without backticks (between backticks: `://`, a `www.` prefix,
  `//` before a host name, `mailto:`).

## 日本語

データは IEC 61131-3 をもとにし、第 3 版と第 4 版で違うところは第 4 版に従う。第 3 版にない第 4 版の要素には印がある（80 行）。

### 記述が表すもの

項目は、製品についての 1 つの問いである。行は、機能の一覧 `spec/rows.json` の 1 つの機能で、行の状態は、その行を参照する項目の答えから作る。

記述は、1 つの製品が 1 つの項目に対応しているかを、製品のバージョンと派生（1 つ以上）について述べる。記述のない項目は「不明」として表示する。「不明」と書くための記述は作らない。

`feature` 項目には `criterion`（`criterion_en`）がある。これが `yes` とするための条件である。項目名だけでなく、この条件で判定する。

項目 id は改名・分割されることがある（`spec/renames.json`）。古い id の記述は今の id を示して却下される（`ref-renamed-item`）。分割された項目（`ref-split-item`）では、古い記述を全部に写さず、新しい項目ごとにその条件で判定する。yes/no の項目に `value` を書いた記述は却下される（`value-on-feature`）ので、`status` で記述する。

項目は 1 つのことを問う。「書ける」と「誤った使い方が拒否される」は別の項目で、後のほうに `restriction` の印がある（たとえば `oop.method.private` と `oop.method.private_call_rejected`）。それぞれ別に記述する。`private` を受け付けても外からの呼び出しを拒否しない製品は、`yes` と `no` になる。

### yes（対応）

- 判定基準に書いてある書き方を、項目の名前と形のまま受け付け、判定基準のとおりに動く
- エラーメッセージの文面のように、プログラムの意味が変わらない小さな違いがあっても `yes` とする

### partial（一部対応）

次の場合は `partial` とし、`notes` を書く（必須）。

- 項目の書き方・データ型・使える位置の一部だけが使える
- 多くのユーザーが持たない条件の下でだけ使え、それが単純な設定ではない（条件も `notes` に書く）
- 挙動が、規格がその項目に定める意味と違う（丸め方や負の被演算子の結果が違うなど）
- 別の名前や別の引数名で存在する。その名前を `alt_name` に書く。`alt_name` と `yes` の組み合わせは検査で落ちる。別名での対応は `partial` である。判定基準に「製品の書き方で」とある項目は例外（「拡張の項目」「意味の項目と形式の項目」）

一部のファンクションと FB には、動きを問う項目とは別に、1 つの規則だけを問う項目がある。入力の名前（`input_names`。`sr` と `rs` では短い名前と長い名前の項目）、2 つの整数のちょうど中間の値の丸め（たとえば `stdfunc.conversion.numeric.real_to_int_half_even`）、データ型（たとえば `stdfb.counter.variants.plain_ctu_int` や `types.string.char_access_type`）、`this` と `super` を `^` なしで書くこと（たとえば `oop.method.this.no_dereference.fb`）である。名前・丸め・型・書き方の違いは、それを問う項目にだけ書き（名前の違いは `alt_name` 付きの `partial`）、ほかの項目は入力の名前によらず、ファンクションの動きで判定する。例: リセットの入力の名前が `reset` の `ctu` は、`stdfb.ctu.ctu` が `yes`、`stdfb.ctu.input_names` が `alt_name` に `reset` を書いた `partial` になる。

ファンクションや FB そのものを問う項目には、任意の欄 `interface` がある。その製品での宣言をここに書く。判定には影響しない。宣言の型や名前が違うことは `partial` の理由にならない。

### no（非対応）

`no` には根拠が必要。認める根拠:

- 対応しないと書いたメーカーの資料、またはすべてを載せたとしている対応一覧でその機能が抜けているもの（`vendor_statement`。`url`（アドレスのない資料なら `title`）と `loc` を付ける）
- 自分で試した結果（`tested`）。`version_tested` と `method`（何を書き、ツールが何を返したか）を付ける
- 製品を使った経験で、書けないと知っていること（`experience`）

「マニュアルで見つからなかった」は `no` の根拠にならない。その場合は記述を書かない。

### 禁止を問う項目

`restriction` の印のある項目（機能の項目）は、規格が禁じている、またはエラーとしていることを製品が拒否するかを問う。たとえばキーワードを変数名に使うこと、FB の外から `inst.in1` を読むこと。この項目の答えは、製品がその規則を守らせるか（違反をエラーとして報告するか）を表す。

- `yes`: 製品が拒否する（エラーメッセージが出る、ビルドが失敗する）
- `no`: 製品が受け付けてしまう。代わりに何が起こるかを `notes` に書く（必須。値を読む、値を書き込む、警告だけ、など。書かないと検査で `status-no-without-notes` になる）。例外: `version_removed` を書いた記述（それより前のバージョンでは `yes`）は、そのバージョンから注記なしで `no` と表示される。削除されたことが説明になる
- `partial`: 一部の場所や形でだけ拒否する、または拒否とは別のことをする（たとえばファンクションの中では拒否するがメソッドの中では受け付ける）。`partial` はいつもどおり `notes` 必須

この種の項目の判定基準は、ふつう、規格が禁じているだけのときは「拒否される」、規格がエラーと書いているときは「エラーになる」と書く。どちらも同じように判定する。

この種の項目はデータに残り、いつもどおり答えられるが、どこにも数えない。行の状態は、その行のほかの項目だけから作る。節の ○△×? の数と製品ごとの合計にも入れない。サイトは対応表にこの種の項目を出さない。例: ある製品が「`shl` が使える」に `yes` と答え、「シフト数が負ならエラーになる」には答えていないとき、`shl` の行は「不明」ではなく `yes` になる。

### 拡張の項目

根拠が `extension` の項目は、規格が定めていない事柄を問う。判定基準に「製品の書き方で」とある項目は、その機能があるかを問う。製品自身の書き方で試す。項目が例として挙げた書き方（`__try` や `and_then` など）は例にすぎず、別の書き方でその機能を持つ製品は `yes` で、`alt_name` は書かない。それ以外の `extension` の項目は、示した書き方そのもの（`x := y := 7;` や `ref=` など）を問い、`yes` と `partial` の規則がそのまま当たる。

### 意味の項目と形式の項目

ほかの根拠の項目にも、判定基準に「製品の書き方で」とあるものがある（たとえば `variables.var_external.declared_constant`）。プログラムで何を表せるかを問い、どう書くかは問わない。判定は上の「その機能があるか」を問う項目と同じである。ツールの画面での宣言も製品の書き方に含む（たとえば、属性をチェックボックスで指定する変数の表）。こうした項目の隣には、たいていテキストの書き方を問う項目がある（たとえば `variables.var_external.constant`、「var_external constant 〜 end_var」）。そちらはそのテキストの書き方で判定し、画面でしか宣言できない製品はその書き方を持たない。2 つの項目の `asks` が、どちらがどちらかを示す（`function`、`syntax`）。サイトは題名の前に「機能」「構文」の印として出す。

判定基準には、試す準備のためだけの宣言を含むものが多い（たとえば、演算子を試す前の `var x: int := 5; end_var`）。そうした宣言は、画面での宣言を含め、製品でできるどの方法でしてもよい。項目はその宣言のことを問うていない。

一時変数を問う項目（たとえば `pou.function_declaration.var_temp_any_form`）では、一時変数として宣言した変数だけを数える。`var_temp` での宣言か、変数の表にある一時変数の場所での宣言である。呼び出しごとに初期化されるファンクションの内部変数は数えない。

### 出典

- すべての記述は `src` で 1 つ以上の出典を示す
- `vendor_statement` は、製品のメーカーが公開している資料すべて（マニュアル、オンラインヘルプ、適合一覧、リリースノート、アプリケーションノート）。`manual` は同じ種類の別名で、受け付ける
- `experience` は、製品を使った経験で知っていること。資料・バージョン・方法は必要ない
- 強さは `vendor_statement` > `tested` > `experience`。手元で最も強い出典を使う。先に資料を探す必要はない
- `vendor_statement` には `url`（https のアドレス）か、アドレスのない資料なら `title` が必要。どのホストも受け付ける。`policy/source-hosts.json` のその製品の一覧にあるホストはリンクとして、ほかは文字として表示する（一覧には依頼を受けてオーナーが足す）。アドレスのない資料（印刷のマニュアル、ツールに付くヘルプなど）は、代わりに `title` で資料を、`loc` で章やページを示す。文字として表示する
- 1 つの記述は 2 つ以上の出典を示してよい（`src` に 8 個まで）。たとえば関数を説明するページと、初期値の表のページ
- 派生元の製品（`based_on`）の資料は、この製品の出典にならない
- 出典を弱いものに替える変更や、弱い出典で状態を下げる変更も、検査を通れば自動でマージされる。オーナーの事後確認の一覧に「出典が弱くなった変更」として出て、オーナーが戻すことがある。その場合は理由を `notes` に書く

### 名前の形と記号の形

規格の行には、同じ演算を関数名と記号の両方で示すものがある（算術・ビット演算・比較の関数の行、列挙値の `eq` と `ne` の行と、節 `stdfunc.time.add`・`stdfunc.time.sub`・`stdfunc.time.mul_div` の持続時間や日時の `add` と `+`、`sub` と `-`、`mul` と `*`、`div` と `/`。行マスタ `spec/rows.json` で `aspects` を持つ行）。この行は 2 つの aspect、`n`（名前の形）と `s`（記号の形）を持ち、項目は自分が確かめる形の aspect を参照する。標準ファンクションの項目は `n`、演算子の項目は `s`。項目はそれぞれ自分の形だけで判定する。持続時間の `+` は使えるが `add` は使えない製品は、演算子の項目が `yes`、関数の項目が `no` になる。

この部分の残りは、こうした行の状態の作り方の説明である。項目に答えるときに読む必要はない。

aspect を持つ行の導き方: aspect ごとに、参照する項目の状態をまとめる（すべて `yes` なら `yes`、すべて `no` なら `no`、既知だが混在なら `partial`、記述のない項目があれば「不明」）。どちらかの aspect が `yes` なら行は `yes`。そうでなく、どちらかが「不明」なら行は「不明」。それ以外は 2 つの aspect のよい方になる。

持続時間と日時（`stdfunc.time.add`・`stdfunc.time.sub`・`stdfunc.time.mul_div` の aspect を持つ 36 行）では、規格が記号を示す被演算子の型の組み合わせごとに演算子の項目がある。たとえば `time + time`、`ltime + ltime`、`tod + time`、`date - date`、`dt - dt`、`time * 数値`、`time / 数値`、`time / time`（商は `lint`）で、長い型（`ltime`、`ltod`、`ldt`、`ldate`）は別の項目にしている。型名付きの行（`stdfunc.time.add.add_time_function`、`stdfunc.time.add.add_ltime_function` など）は、`n` に関数の項目 1 つ、`s` に演算子の項目 1 つを持つ。多重定義名の行（time と ltime の `add` の `stdfunc.time.add.add_durations` など）は、`n` に多重定義名の関数の項目を time 系と ltime 系で 1 つずつ（この行なら `add(t#1s, t#2s)` と `add(lt#1s, lt#2s)`）、`s` にその 2 つの型名付きの行の演算子の項目（この行なら `time + time` と `ltime + ltime`）を持つ。このため 36 行のどれも、関数名だけ、または演算子だけを持つ製品で `yes`、どちらも持たない製品（項目をすべて `no` と記述）で `no` になる。多重定義名の行の aspect は、その 2 つの項目の一方が `yes`、もう一方が `no` なら `partial` になる。持続時間の `mod` と `div_time_lreal` の行（`stdfunc.time.mul_div.mod_durations` から `stdfunc.time.mul_div.div_ltime_lreal` まで）は規格に記号がなく、関数の項目だけを持つ。`stdfunc.time.mul_div.mod_durations` は多重定義名の `mod` の項目を系ごとに 1 つずつ持つ。

### 派生と条件

- 製品は 1 つ以上の派生（機種系列、ターゲット）を持つ。`variants` のない記述は全派生に当たる。派生で違うときは、派生のまとまりごとに 1 件ずつの配列にする。2 件が同じ派生に当たってはならない。どの記述にも当たらない派生は「不明」
- `conditions`（`firmware`、`setting`、`library`、`licence`、`target`）は、記述が成り立つために必要なものを記録する。状態は変えず、注記として表示する。条件が特殊なら `partial` にして `notes` で説明する
- `version_added` と `version_removed` には製品のバージョン（上限だけ分かるときは `≤` + バージョン）を書く。最新バージョン以前に削除された機能は `no` として数える

### 挙動の項目

挙動の項目は、規格が実装に任せている事柄を表す。`status` を持たず、準拠率に数えない。

- `value`（項目に `choices` があればそのどれか）を書き、詳しくは `notes` に書く。メーカーの仕様にある数やコードページなど
- 製品の動きに合う選択肢がないときは、`other`（項目にあれば）を書くか `value` を書かずに、何が起こるかを `notes` に書く。選択肢がないことを理由に断られることはない。`other` は `notes` がなくても受け付ける
- 選択肢に `fixed_limit` のある項目では、上限の数を `limit` に書く（行やフォームの値の欄では `fixed_limit=255`）。数が分からなければ省く
- `limit_range` の印のある項目（`operators.array_access.max_index_range`）は 2 つの数の範囲を問う。範囲は `notes` に書き、`limit` は断られる

根拠が `standard` の挙動の項目は、`conforming`（規格に合う選択肢）の一覧を持つことができる。ページは一覧にない値に「合わない」の印を付ける。いまこの一覧を持つ項目はない。

### 結果を問う項目

桁あふれ、0 による除算、範囲外の値などについては、項目ごとに結果を 1 つ書いてある。その結果になるかを yes か no で答える。結果はエラー（題名は「…のエラー」、判定基準は「…がエラーになる」）か、正しい入力なら通常の結果である。例:

- `operators.add_sub.add_overflow`: `sint` の FB の入力 `a`、`b` に呼び出し側が 127 と 1 を渡したとき、`a + b` がエラー（実行の停止、`eno` が false、エラーのフラグなど）になる
- `types.subrange.constant_value_out_of_range`: `Percent: int (0..100)` の変数 `pct` への `pct := 150;` がエラーになる（コンパイル時でも実行時でもよい）。FB の入力から来る値の場合は `types.subrange.runtime_value_out_of_range`
- `stdfunc.string.common.left_zero_length`: `left('pqr', 0)` を実行すると、エラーなしで空文字列 `''` が返る

`status` で答える。

- `yes`: その結果になる。エラーは判定基準に挙げたどの形でもよく、判定基準がどちらかを問うのでなければコンパイル時でも実行時でもよい
- `no`: 別のことが起こる。代わりに何が起こるかを `notes` に書く（たとえば「Wraps around without an error.」「Gives NaN without an error.」）
- `partial`: 一部の場合だけその結果になる（たとえば定数ならコンパイル時にエラーになるが、実行時は値が折り返す）。`notes` 必須

この項目は表の行を参照しないので、行の状態と行の数には効かない。ほかの機能の項目と同じく、節の集計には数える（`restriction` の印のある項目は数えない）。

この項目と挙動の項目は、どれも 1 つの演算を 1 つの形で問う。real を `0.0` で割る場合も、演算子 `/` と関数 `div` は別の項目で、`5 / 0` と `5 mod 0` も別の項目である。real と lreal の同じ桁あふれ（たとえば `operators.add_sub.add_overflow_real` と `operators.add_sub.add_overflow_lreal`）や、NaN と無限大の整数への変換も別の項目である。それぞれ別に記述する。

### 文章

- `notes` などの文章は自分の言葉で書く。規格やマニュアルの文をそのまま写さない。試したときにツールが出した短いメッセージは、ツールが返したものとして `method` に引用してよい
- URL とホスト名は文章に書かない。リンクは出典に書く
- `fb1.out` のようなコード、`3.5.20.0` のようなバージョン番号、`192.168.0.1:502` は、バッククォートで囲んで書いてよい。その中では、検査はホスト名と IPv4 アドレスを見ない。URL は、バッククォートで囲んでも囲まなくても受け付けない（バッククォートの中では `://`、`www.` で始まる語、ホスト名の前の `//`、`mailto:`）。
