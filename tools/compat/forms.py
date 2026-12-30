"""Issue forms (CONTRIBUTING.md, Issue forms): one source for the YAML files under
.github/ISSUE_TEMPLATE/ and for the parser of submitted Issue bodies.

GitHub turns each answered field into "### <label>", a blank line and the
answer ("_No response_" when empty, "None" for a dropdown left unanswered; checkboxes as "- [X] <option>").
parse_body() requires exactly the heading sequence of one form, rejects a
heading line inside an answer (form-heading-in-value), treats these two as empty,
and checks dropdown answers against their options (and the answers a field still
accepts without offering them: the source type manual). build_change() turns a
parsed form into new contents of repository files, starting from the base
tree; the result is then judged like any pull request.
"""

import json
import os
import re

from .errors import code
from .jsonio import dumps_pretty, read_json

NO_RESPONSE = "_No response_"
NO_CHOICE = "None"  # what GitHub writes for a dropdown left unanswered; no field may offer it as an option
INPUT_MAX = 300
TEXTAREA_MAX = 2000
# The answers field of the form "several answers at once" (field "max"): every other field keeps INPUT_MAX or
# TEXTAREA_MAX. GitHub takes an Issue body of at most 65,536 characters; this field, the other fields at their
# limits (product 300, source fields 300 each, method 2000), the headings and the consent stay inside it
# (tests/test_d25_contributor_effort.py measures the body). The tools have no limit of the whole body.
LINES_MAX = 60000
# Lines that fit, measured on the repository: "statements.if.elsif yes" is 24 characters with its
# line break (2,500 lines). Whole answered rows of compat.py template --tsv (measured over the 2,147
# items, as LongAnswersTest of tests/test_d25_contributor_effort.py fills them: the first feature rows with yes
# and p. 1): 189 rows in 60,000 characters, written rounded down to 180. STATEMENTS_MAX:
# limits.max_statements_per_submission of policy/automerge.json (tests compare the two).
LINES_FIT = (2500, 180)
STATEMENTS_MAX = 2500
CONSENT_LABEL = "Consent / 同意"
CONSENT_OPTION = ("I provide this contribution under CC0 1.0, wrote the text in my own words and did not copy other "
                  "people's documents. / この投稿を CC0 1.0 で提供します。文章は自分の言葉で書き、他人の文書を"
                  "写していません。")
STATUSES = ["yes", "partial", "no"]
# The source types the forms offer: one for any document that the maker publishes, one for your own test, one for
# what you know from using the product (nothing else to fill in). SOURCE_TYPE_TEXTS: what the form's list shows
# after the type ("experience: ..."); the parser reads the type alone or with its text (parse: option_texts). The
# other name manual of the maker's document is accepted in an answer (SOURCE_TYPES_ACCEPTED) and stored
# as written; it counts as the same kind (judge.STRENGTH).
SOURCE_TYPES = ["vendor_statement", "tested", "experience"]
SOURCE_TYPE_TEXTS = {
    "vendor_statement": "vendor_statement: メーカーの資料 / a document of the maker",
    "tested": "tested: 自分で試した / I tested it",
    "experience": "experience: 使用経験から知っている（資料なし） / I know it from using the product (no document)",
}
SOURCE_TYPES_ACCEPTED = SOURCE_TYPES + ["manual"]
_READ = {"max_file_bytes": 67108864, "max_depth": 64, "max_number_chars": 64}

# Applied with fullmatch only (no ^ and $).
PRODUCT_ID_RE = re.compile(r"[a-z][a-z0-9]{0,19}(-[a-z0-9]{1,20}){0,4}")
ITEM_ID_RE = re.compile(r"[a-z][a-z0-9_]{0,31}(\.[a-z0-9_]{1,32}){1,7}")
VARIANT_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,31}")
VERSION_RE = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9. _+-]{0,22}[A-Za-z0-9._+-])?")   # common.schema.json version_id
DATE_RE = re.compile(r"[0-9]{4}-(0[1-9]|1[0-2])(-(0[1-9]|[12][0-9]|3[01]))?")
SECTION_RE = re.compile(r"[a-z][a-z0-9_]{0,31}(\.[a-z0-9_]{1,32}){0,7}")
PAGE_RE = re.compile(r"[a-z][a-z0-9_]{0,31}")
ROWREF_RE = re.compile(r"[a-z][a-z0-9_]{0,31}(\.[a-z0-9_]{1,32}){1,7}(/[a-z])?")   # common.schema.json row_id

# Longest value (in characters) that the validator accepts for the answer of a field: the max_length of the
# field's display type in policy/limits.json, or the schema's maxLength when it is smaller, or the length that
# the schema pattern allows (version ids). The form texts state these numbers; tests/test_d21_contributor_obstacles.py
# compares them with the schema and policy/limits.json, so a change there fails until this table is changed too
# (and the forms are written again: compat.py forms --write).
VALIDATOR_MAX = {
    "notes": 500,            # common.schema.json entry.notes, display text
    "interface": 300,        # common.schema.json entry.interface, display text, maxLength 300
    "method": 300,           # common.schema.json source.method, display text, maxLength 300
    "source_title": 120,     # common.schema.json source.title, display title
    "source_location": 60,   # common.schema.json src_ref.loc, display title, maxLength 60
    "value": 60,             # common.schema.json entry.value, display token
    "version": 24,           # common.schema.json version_id pattern
    "name": 80,              # product.schema.json vendor, name and each alias, display name
    "short_name": 24,        # product.schema.json short_name, maxLength 24
    "st_name": 24,           # product.schema.json st_name, maxLength 24
    "variant_name": 40,      # product.schema.json variants[].name, maxLength 40
    "item_title": 120,       # items.schema.json title, title_en, display title
    "criterion": 200,        # items.schema.json criterion, criterion_en, display text, maxLength 200
}
ALIASES_MAX = 10             # product.schema.json aliases, maxItems 10

# Links of the form texts. GitHub shows a form at <repository>/issues/new?template=<name>.yml, so these paths
# lead to the default branch (policy/automerge.json repository.default_branch) of the same repository.
CONTRIBUTING_LINK = "../blob/main/CONTRIBUTING.md"
JUDGING_LINK = "../blob/main/docs/judging.md"


def cell_intro():
    """The text at the top of the support form: how to choose the status (docs/judging.md, in short) and the links
    to the rest. What a field asks for (notes, the parts of a source, the own-words rule of the consent) is said at
    that field only."""
    en = ["### How to choose the status", "",
          "Compare the product with the criterion of the item (shown in the details of each table row).", "",
          "- `yes`: it works as the criterion says. Where the criterion says \"in the product's syntax\", another "
          "spelling or name is `yes` too.",
          "- `partial`: it works, but not fully as the criterion says: only some forms, types or places work, it "
          "needs a condition most users do not have, it behaves differently, or it has another name.",
          "- `no`: it does not work. Choose it when you know this from a document, your own test or your experience. If you "
          "only did not find it in the manual, send nothing.", "",
          "An item marked `restriction` asks whether the product rejects something the standard forbids: `yes` if it "
          "rejects it, `partial` if it does so only in some places or forms, `no` if it does not.", "",
          "Details and examples: [docs/judging.md](%s). Rules for submissions: [CONTRIBUTING.md](%s)."
          % (JUDGING_LINK, CONTRIBUTING_LINK)]
    ja = ["### yes・partial・no のどれを選ぶか", "",
          "項目の判定基準と製品の動作を比べて、次のどれかを選んでください。判定基準は、表の欄か項目名を押すと開く"
          "詳細の「判定基準（投稿する方へ）」に出ています。", "",
          "- `yes`: 判定基準のとおりに使えるとき。判定基準に「製品の書き方で」とある項目は、書き方や名前が違っても "
          "`yes` です。",
          "- `partial`: 使えるが、次のどれかに当たるとき。一部の形・型・位置でしか使えない、多くのユーザーの環境にはない"
          "条件が必要、動作が規格と違う、名前が違う。",
          "- `no`: 使えないことが、メーカーの資料・自分で試した結果・使用経験のどれかで分かっているとき。マニュアルに"
          "見当たらないというだけなら、この項目は投稿しないでください。", "",
          "`restriction` の印のある項目は、規格が禁じている書き方を製品がエラーにするかを問う項目です。"
          "エラーにするなら `yes`、一部の場所や書き方でだけエラーにするなら `partial`、受け付けてしまうなら `no` を"
          "選びます。", "",
          "詳しい説明と例は [docs/judging.md](%s)、投稿の規則は [CONTRIBUTING.md](%s) にあります。"
          % (JUDGING_LINK, CONTRIBUTING_LINK)]
    return "\n".join(en + ["", "---", ""] + ja)


ANSWERS_FORM = "answers"
# The field of the form "several answers at once" that holds the lines, and the ids of the source fields
# (_source_fields), for export-form-fields.
ANSWERS_LINES_FIELD = "lines"
SOURCE_FIELD_IDS = ("source_type", "source_url", "source_title", "source_location", "version_tested", "method")


def answers_intro():
    """The text at the top of the form "several answers at once": the grammar of a line in both languages with
    three examples (tools/compat/lines.py)."""
    examples = ["```", "statements.if.elsif yes Chapter 4.2",
                "statements.case.label_range\tno\tp. 12\tnot listed in the complete list",
                "source: https://www.example.com/manual/strings.html Programming manual, strings",
                "types.string.string_max_length fixed_limit=255 String types",
                "stdfunc.len.len yes len", "stdfunc.len.len interface len(str: string(255)): int",
                "source: Programming manual V2 (printed) | p. 120",
                "source: Release notes V2.1 | chapter 3",
                "types.enum.max_values no_fixed_limit", "```"]
    en = ["One answer per line, in this form: `key answer [location] [| note]` (the parts in [ ] may be left out).", "",
          "- key: an item id (shown in the details of each table row).",
          "- answer: `yes`, `partial` or `no` (items with a status); for a behaviour item one of its "
          "choices (its name or the words that the table shows), or `-` for no value (then the note is required).",
          "- Between the columns: a TAB (as a spreadsheet pastes them: key, answer, location, note; more cells are "
          "ignored) or spaces (the words after the answer are the location, the text after `|` is the note).",
          "- `partial`, and `no` on an item marked `restriction`, need a note; a line without it is left out. Lines "
          "that start with `#`, empty lines and lines without an answer are skipped.",
          "- Sources: a line `source: [address] [title] [| location]` gives the source of the answers below it, "
          "up to the next source line after an answer. Its source type is the one chosen in this form. A document without an address is given by its title "
          "(`source: Programming manual V2 (printed)`). Source lines one after another give the answers below "
          "all of them (at most 8). Answers above the first source line have the source of the fields above.",
          "- An item with the choice `fixed_limit` takes the number of the limit as `fixed_limit=255`; write "
          "`fixed_limit` alone when you do not know the number.",
          "- Interface (optional): `key interface declaration` adds the declaration of a function or function block "
          "in the product to its answer, sent here or given before. Write it on one line, in any form that shows the "
          "names and types.",
          "- A line that cannot be taken is left out and named in the reply with its number and what to send "
          "instead; the other lines become one pull request.",
          "- Which of yes, partial and no to choose: [docs/judging.md](%s)." % JUDGING_LINK,
          "", "Examples (the second one with TABs; the last answer has two sources):", ""] + examples
    ja = ["1 行に 1 項目ずつ、次の形で書きます: `キー 回答 [位置] [| 注記]`（[ ] の部分は省けます）。", "",
          "- キー: 項目 id（表の欄か項目名を押すと開く詳細の「項目 ID」に出ています）",
          "- 回答: `yes`・`partial`・`no`（機能の項目）。挙動の項目では選択肢のどれかを、名前か表に出ている"
          "言葉で書きます。値を書かないときは `-` と書き、注記を必ず付けます",
          "- 列の区切り: TAB か空白。表計算ソフトから貼り付けると TAB 区切りになります（キー・回答・位置・注記の順。5 列目"
          "以降は読みません）。空白で区切ったときは、回答の後の語を位置、`|` の後を注記として読みます",
          "- `partial` と、`restriction` の印のある項目の `no` には注記が必要です。注記のない行は取り込みません。"
          "`#` で始まる行、空行、回答のない行は読み飛ばします",
          "- 出典: `source: [URL] [題名] [| 位置]` の行は、その下の回答の出典になります。回答の後に次の出典の行が"
          "来るまで有効です。出典の種類は、このフォームで選んだものになります。URL のない資料は題名だけを書きます（`source: Programming manual V2 (printed)`）。"
          "出典の行を続けて書くと（8 行まで）、その下の回答にはそのすべてが付きます。最初の出典の行より上の回答には、"
          "このフォームの「出典の種類」などの欄の出典が付きます",
          "- 選択肢に `fixed_limit` のある項目では、上限の数を `fixed_limit=255` と書きます。数が分からなければ "
          "`fixed_limit` だけを書きます",
          "- インタフェース（任意）: `キー interface 宣言` と書くと、その製品でのファンクションや FB の宣言を回答に足します。"
          "回答は、同じ投稿に書いたものでも、前からあるものでも構いません。引数と戻り値の名前と型が分かれば、書き方は"
          "自由です（1 行で書きます）",
          "- 受け付けられない行は取り込まず、その行番号と、代わりに何を送ればよいかを返信でお知らせします。残りの行から "
          "pull request を 1 つ作ります",
          "- yes・partial・no のどれを選ぶか: [docs/judging.md](%s)" % JUDGING_LINK,
          "", "例（2 行目は TAB 区切り。最後の回答には出典が 2 つ付きます）:", ""] + examples
    return "\n".join(en + ["", "---", ""] + ja)


CODE_HINT = ("Put code between backticks on one line, for example `fb1.out := x;`: the check for host names and IP "
             "addresses skips it, but ://, www., // before a host name and mailto: are refused there too.",
             "コードは 1 行に収め、バッククォートで囲んでください（例: `fb1.out := x;`）。囲まないと、`fb1.out` のような"
             "部分がホスト名に見えて断られます。囲んだ部分はホスト名・IP アドレスの検査から外れますが、://、www.、"
             "ホスト名の前の //、mailto: は囲んでも書けません。")
# The method field of a form that also has the notes field (support): the Japanese text points to the notes field
# for the way to write code instead of repeating CODE_HINT.
CODE_HINT_SEE_NOTES = (CODE_HINT[0], "コードの書き方は「注記」の欄と同じです。")


def _desc(*parts, most=None):
    """A field description "English / 日本語" from (English, Japanese) parts, with the validator's length limit
    (VALIDATOR_MAX[most]) last."""
    parts = list(parts)
    if most is not None:
        n = VALIDATOR_MAX[most]
        parts.append(("At most %d characters." % n, "%d 文字まで。" % n))
    return " ".join(en for en, _ in parts) + " / " + "".join(ja for _, ja in parts)

R = {n: code(n) for n in ["form-unknown", "form-heading-in-value", "form-unexpected-text",
                          "form-required-missing", "form-bad-choice", "form-value-multiline",
                          "form-value-too-long", "form-consent-missing", "form-bad-value",
                          "form-unknown-product", "form-unknown-item",
                          "form-unknown-area", "form-product-exists", "form-no-usable-line", "form-lines-too-long",
                          "form-bad-limit", "limit-on-range-item", "interface-without-answer",
                          "value-not-in-choices"]}


class FormError(Exception):
    def __init__(self, reasons, hints=(), left_out=()):
        super().__init__(", ".join(c for c, _ in reasons))
        self.reasons = reasons      # [(code, field id)]
        # [(code, field id, [ids])]: what the comment names next to a reason
        self.hints = list(hints)
        # [lines.LeftOut] of the form "several answers at once" when no line was usable (listed in the comment)
        self.left_out = list(left_out)


def _f(kind, fid, label, description="", required=False, options=None, placeholder=""):
    return {"type": kind, "id": fid, "label": label, "description": description, "required": required,
            "options": options, "placeholder": placeholder}


def _source_fields(code_hint=CODE_HINT):
    """The source fields of the statement forms. code_hint: the part of the method field's description that says
    how to write code (CODE_HINT, or CODE_HINT_SEE_NOTES in a form with the notes field)."""
    source_type = _f("dropdown", "source_type", "Source type / 出典の種類",
                     "vendor_statement: any document that the maker of the product publishes (manual, online help, "
                     "compliance list, release note, application note); it needs a URL, or the title for a document "
                     "without an address. tested: your own test; it needs the version tested and the method. "
                     "experience: you know it from using the product; no document, version or method is needed. / "
                     "vendor_statement: メーカーが公開している資料なら何でも（マニュアル、オンラインヘルプ、適合一覧、"
                     "リリースノート、アプリケーションノート）。URL を書きます。URL のない資料は題名を書きます。tested: "
                     "自分で試した結果。確認したバージョンと確認の方法を書きます。experience: 製品を使っていて知っていること。"
                     "資料・バージョン・方法は必要ありません。",
                     True, SOURCE_TYPES)
    source_type["accepted"] = SOURCE_TYPES_ACCEPTED
    source_type["option_texts"] = SOURCE_TYPE_TEXTS
    return [
        source_type,
        _f("input", "source_url", "Source URL / 出典の URL",
           "https only; copy it from the address bar of the browser (a space is written %20). An address whose "
           "host is not in policy/source-hosts.json is accepted and shown as text, not as a link. / "
           "https のみ。ブラウザのアドレス欄からコピーして貼り付けます（空白は %20 と書きます）。policy/source-hosts.json "
           "にないホストの URL も受け付けますが、リンクにはせず文字のまま表示します。"),
        _f("input", "source_title", "Source title / 出典の題名",
           _desc(("Required for a document without an address (a printed manual, a help file shipped with the "
                  "tool).", "URL のない資料（紙のマニュアル、ツール付属のヘルプなど）では必須です。"),
                 most="source_title")),
        _f("input", "source_location", "Location in the source / 資料の中の位置",
           _desc(("The page or chapter, for example.", "ページや章など。"), most="source_location"),
           placeholder="p. 12"),
        _f("input", "version_tested", "Version tested (tested only) / 確認したバージョン（tested のときだけ）", _VERSION_DESC),
        _f("textarea", "method", "How you tested (tested only) / 確認の方法（tested のときだけ）",
           _desc(("What you wrote and what the tool said.", "書いたコードと、それに対してツールが出したメッセージや結果。"), code_hint,
                 most="method")),
    ]


_VERSION_DESC = _desc(("Write the version exactly as the product's About box shows it (letters, digits, dot, "
                       "space, _, + and -; for example V3.5.20.0). It needs no registration.",
                       "製品の「バージョン情報」の画面に出るとおりに書きます（例: V3.5.20.0）。使える文字は英数字、"
                       "ドット、空白、`_`、`+`、`-` です。products/<製品>.json への登録は必要ありません。"), most="version")
_VERSION_REF_EN = ("A version id listed in products/<product>.json (versions), or ≤ and a version id when only an "
                   "upper bound is known; a product without versions needs one first (form Correct product "
                   "information).")
_VERSION_REF_DESC = _desc((_VERSION_REF_EN,
                           "products/<製品>.json の versions にあるバージョン id を書きます。「遅くともこのバージョンでは」と"
                           "しか言えないときは、≤ に続けてバージョン id を書きます。表の列見出しに「バージョンの登録なし」と"
                           "出る製品は、先にフォーム「製品情報の修正」でバージョンを登録してください。"),
                          most="version")
# The field "Version removed": the Japanese text points to the field "Version added" instead of repeating it.
_VERSION_REMOVED_DESC = _desc((_VERSION_REF_EN, "書き方は「対応したバージョン」と同じです。"), most="version")


def _consent():
    return _f("checkboxes", "consent", CONSENT_LABEL, required=True, options=[CONSENT_OPTION])


DEFAULT_PAGE_IDS = ["index", "oo", "stdpou"]     # used when a tree has no spec/pages.json


def page_ids(tree_dir):
    """Page ids of spec/pages.json in list order (the known pages), or DEFAULT_PAGE_IDS without it."""
    doc = _load(tree_dir, "spec/pages.json")
    if not isinstance(doc, dict) or not isinstance(doc.get("pages"), list):
        return list(DEFAULT_PAGE_IDS)
    return [p["id"] for p in doc["pages"] if isinstance(p, dict) and isinstance(p.get("id"), str)]


def definitions(product_ids, pages=None):
    """Form definitions; product_ids (sorted) and pages (page ids, spec/pages.json) are the repository data
    shown in the forms."""
    pages = list(DEFAULT_PAGE_IDS if pages is None else pages)
    plist = ", ".join(product_ids) if product_ids else "(none yet)"
    pdesc = "Existing product ids / 既存の製品 id: %s" % plist
    common_intro = ("Rules: [CONTRIBUTING.md](%s). / "
                    "規則は [CONTRIBUTING.md](%s) にあります。" % (CONTRIBUTING_LINK, CONTRIBUTING_LINK))
    variants_desc = _desc(("Comma-separated variant ids. Empty means every variant of the product. The ids are "
                           "listed in products/<product>.json (variants).",
                           "派生 id をカンマで区切って書きます。空欄なら、その製品のすべての派生が対象です。id は "
                           "products/<製品>.json の variants にあります。"))
    return [
        {"name": "support", "title": "Support status of an item / 項目の対応状況",
         "description": "Add or correct the support status of one item for one product. / "
                        "1 つの製品の 1 つの項目について対応状況を追加・修正します。",
         "title_prefix": "[support] ", "intro": cell_intro(),
         "fields": [
             _f("input", "product", "Product id / 製品 id", pdesc, True),
             _f("input", "item", "Item id / 項目 id", "Shown in the details of each table row. / "
                "表の欄か項目名を押すと開く詳細の「項目 ID」に出ています。", True),
             _f("input", "variants", "Variants / 派生", variants_desc),
             _f("dropdown", "status", "Status (feature items) / 対応状況（機能の項目）",
                _desc(("Required for feature items (status-required), except when you only add an interface to an "
                       "answer that exists. Behaviour items have no status: a choice made here is not used for them.",
                       "機能の項目では必ず選びます。選ばないと検査でエラー（status-required）になります。ただし、前からある回答にインタフェースだけを足すときは空欄のままにします。yes は対応、"
                       "partial は一部対応、no は非対応として表に出ます。挙動の項目に対応状況は"
                       "ありません。選んでも使いません。")), False, STATUSES),
             _f("input", "value", "Value (behaviour items) / 値（挙動の項目）",
                _desc(("One of the item's choices when it has them, by its name or in the words that the table shows. "
                       "With the choice fixed_limit, the number of the limit may follow: fixed_limit=255.",
                       "項目に選択肢（詳細の「値の選択肢」）があれば、そのどれかを書きます。表に出ている言葉（「上限なし」など）でも、"
                       "その横の名前（no_fixed_limit など）でも構いません。fixed_limit を選ぶときは、"
                       "上限の数を fixed_limit=255 のように続けて書けます。"),
                      most="value")),
             _f("input", "version_added", "Version added / 対応したバージョン", _VERSION_REF_DESC),
             _f("input", "version_removed", "Version removed / 対応をやめたバージョン", _VERSION_REMOVED_DESC),
             _f("textarea", "notes", "Notes / 注記",
                _desc(("Required for partial: say how far it works. Required for no on an item marked restriction: "
                       "say what the product does instead (accepts it, warns only, ...).",
                       "partial のときは、どこまで使えるかを書きます（必須）。restriction の印のある項目で no のときは、"
                       "製品が代わりにどうするか（そのまま受け付ける、警告だけ出す、など）を書きます（必須）。"),
                      CODE_HINT, most="notes")),
             _f("input", "interface", "Interface (functions and FBs, optional) / インタフェース（ファンクションと FB。任意）",
                _desc(("The declaration in this product, on one line, in any form that shows the names and types. When the "
                       "item has an answer already, leave status, value and notes empty: only the interface is added. Without "
                       "variants it counts for the variants that have an answer.",
                       "その製品での宣言を 1 行で書きます。引数と戻り値の名前と型が分かれば、書き方は自由です。回答が"
                       "既にある項目では、対応状況・値・注記を空欄のままにすると、インタフェースだけが足されます。派生を書かなければ、"
                       "回答のある派生の宣言になります。"),
                      most="interface"),
                placeholder="len(str: string(255)): int"),
         ] + _source_fields(CODE_HINT_SEE_NOTES) + [_consent()]},
        {"name": ANSWERS_FORM, "title": "Several answers at once / まとめて回答",
         "description": "Many answers for one product: one answer per line, typed or pasted from a spreadsheet, "
                        "with the source of the fields below or of source lines (source: ...). / 1 つの製品について、"
                        "複数の項目の回答を 1 行に 1 項目ずつまとめて送ります（表計算ソフトから貼り付けても構いません）。出典は下の欄か、"
                        "出典の行（source: ...）に書きます。",
         "title_prefix": "[answers] ", "intro": answers_intro(),
         "fields": [
             _f("input", "product", "Product id / 製品 id", pdesc, True),
         ] + [f for f in _source_fields() if f["id"] != "source_location"] + [
             dict(_f("textarea", "lines", "Answers, one per line / 回答（1 行に 1 項目）",
                     "key answer [location] [| note]; TAB or spaces between the columns; source: [address] [title] "
                     "[| location] for the source of the answers below; at most %d characters "
                     "in all: about %d lines such as statements.if.elsif yes, or %d "
                     "whole rows of the TSV template (at most %d answers per submission). / 書き方は上の説明のとおり"
                     "です。全体で %d 文字、回答は %d 件までです（statements.if.elsif yes のような行なら約 %d 行、"
                     "TSV のひな形の行を丸ごと貼るなら約 %d 行）。"
                     % ((LINES_MAX,) + LINES_FIT + (STATEMENTS_MAX, LINES_MAX, STATEMENTS_MAX) + LINES_FIT),
                     True, placeholder="statements.if.elsif yes Chapter 4.2"), keep_tabs=True, max=LINES_MAX),
             _consent()]},
        {"name": "product", "title": "Correct product information / 製品情報の修正",
         "description": "Correct names or add a version of an existing product. Empty answers keep the current "
                        "value. / 登録済みの製品の名前を直したり、バージョンを足したりします。空の欄は変更しません。",
         "title_prefix": "[product] ", "intro": common_intro,
         "fields": [
             _f("input", "product", "Product id / 製品 id", pdesc, True),
             _f("input", "vendor", "Vendor / メーカー", _desc(most="name")),
             _f("input", "name", "Product name / 製品名", _desc(most="name")),
             _f("input", "short_name", "Short name / 短い名前", _desc(most="short_name")),
             _f("input", "st_name", "Name of the ST language / ST 言語の名前", _desc(most="st_name")),
             _f("textarea", "aliases", "Aliases (one per line; replaces the list) / 別名（1 行に 1 つ）",
                _desc(("Up to %d aliases of at most %d characters each." % (ALIASES_MAX, VALIDATOR_MAX["name"]),
                       "今の別名はすべて、ここに書いたものに置き換わります。%d 個まで。1 つ %d 文字まで。"
                       % (ALIASES_MAX, VALIDATOR_MAX["name"])))),
             _f("input", "version_id", "New version id / 追加するバージョン",
                _desc(("Letters, digits, dot, space, _, + and -, as the vendor writes it (for example V3.5.21.0, "
                       "Ver.1.130L).",
                       "メーカーの書き方のまま書きます（例: V3.5.21.0、Ver.1.130L）。使える文字は英数字、ドット、空白、"
                       "`_`、`+`、`-` です。"),
                      most="version")),
             _f("input", "version_date", "Release date of the new version / 追加するバージョンのリリース日",
                _desc(("YYYY-MM or YYYY-MM-DD. The version is placed among the others by this date.",
                       "YYYY-MM か YYYY-MM-DD。この日付でほかのバージョンとの並びが決まります。"))),
             _consent()]},
        {"name": "new-product", "title": "Add a product / 新製品の追加",
         "description": "Add a product that is not listed yet. / まだない製品を追加します。",
         "title_prefix": "[new product] ", "intro": common_intro,
         "fields": [
             _f("input", "product", "New product id / 新しい製品 id",
                "Lower-case letters, digits and hyphens, for example vendor-tool. / 使える文字は英小文字、数字、"
                "ハイフンです（例: vendor-tool）。", True),
             _f("input", "vendor", "Vendor / メーカー", _desc(most="name"), True),
             _f("input", "name", "Product name / 製品名", _desc(most="name"), True),
             _f("input", "short_name", "Short name / 短い名前", _desc(most="short_name"), True),
             _f("input", "st_name", "Name of the ST language / ST 言語の名前", _desc(most="st_name")),
             _f("input", "url", "Product page URL / 製品ページの URL",
                "Shown as text, not as a link, until the owner lists the host. / "
                "オーナーがホストを登録するまでは、リンクではなく文字として表示します。"),
             _f("textarea", "variants", "Variants (one per line: id name) / 派生（1 行に id と名前）",
                _desc(("Empty means one variant: default. A variant name has at most %d characters."
                       % VALIDATOR_MAX["variant_name"],
                       "空欄なら、派生は default の 1 つだけになります。派生の名前は %d 文字まで。"
                       % VALIDATOR_MAX["variant_name"]))),
             _f("textarea", "versions", "Versions (one per line, oldest first: id YYYY-MM) / "
                "バージョン（古い順に 1 行に id と年月）",
                _desc(("A version id has at most %d characters." % VALIDATOR_MAX["version"],
                       "バージョン id は %d 文字まで。" % VALIDATOR_MAX["version"]))),
             _consent()]},
        {"name": "item", "title": "Propose an item / 項目の提案",
         "description": "Propose a new item. The owner reviews every item change. / "
                        "項目を提案します。項目の変更はすべてオーナーが確認します。",
         "title_prefix": "[item] ", "intro": common_intro,
         "fields": [
             _f("input", "item", "Item id / 項目 id", "Starts with the section key and a dot, then a name, for "
                "example types.duration.ltime_max. / 見出しキーと点で始め、その後に名前を続けます"
                "（例: types.duration.ltime_max）。", True),
             _f("dropdown", "kind", "Kind / 種類",
                "feature: answered with yes, partial or no. behavior: answered with one of its choices. / "
                "feature: yes・partial・no で答える項目。behavior: 選択肢のどれかで答える項目。", True,
                ["feature", "behavior"]),
             _f("dropdown", "basis", "Basis / 根拠",
                "What the item rests on. / 項目の拠り所です。standard: 規格が定めていること。implementer_specific: "
                "規格が実装に任せていること。page_interpretation: 記事ページの解釈。extension: 規格にない拡張。", True,
                ["standard", "implementer_specific", "page_interpretation", "extension"]),
             _f("input", "title", "Title (Japanese) / 名前（日本語）", _desc(most="item_title"), True),
             _f("input", "title_en", "Title (English) / 名前（英語）", _desc(most="item_title"), True),
             _f("textarea", "criterion", "Criterion (Japanese) / 判定基準（日本語）",
                _desc(("Required for feature items. For behaviour items, write how to choose among the choices.",
                       "機能の項目では必須です。挙動の項目では、選択肢をどう選ぶかを書きます。"),
                      most="criterion")),
             _f("textarea", "criterion_en", "Criterion (English) / 判定基準（英語）",
                _desc(("Required for feature items. For behaviour items, write how to choose among the choices.",
                       "機能の項目では必須です。挙動の項目では、選択肢をどう選ぶかを書きます。"),
                      most="criterion")),
             _f("input", "page", "Page id / ページ id",
                (", ".join(pages[:-1]) + " or " + pages[-1] if len(pages) > 1 else pages[0]) + " / "
                + "、".join(pages) + (" のどれか。" if len(pages) > 1 else "。"), True),
             _f("input", "section", "Section key / 見出しキー", "The item id without its last dot and name, for "
                "example types.duration. / 項目 id の最後の点より前と同じです（例: types.duration）。", True),
             _f("input", "rows", "Rows / 行", "Comma-separated, for example types.integer.sint, "
                                              "stdfunc.arithmetic.extensible.multiplication/s. / カンマ区切り。"),
             _f("input", "choices", "Choices (behaviour items) / 選択肢（挙動の項目）",
                "Comma-separated. / カンマで区切って書きます。"),
             _consent()]},
        {"name": "host", "title": "Request a source host / 出典ホストの追加依頼",
         "description": "Ask the owner to show the addresses of a vendor documentation host as links (without it "
                        "they are accepted and shown as text). / メーカーの資料を置いているサイトのアドレスを、"
                        "リンクとして表示するよう依頼します。依頼しなくてもアドレスは受け付けますが、文字のまま"
                        "表示します。",
         "title_prefix": "[host] ", "intro": common_intro,
         "fields": [
             _f("input", "product", "Product id / 製品 id", pdesc, True),
             _f("input", "url", "Example URL / URL の例", "A page you want to cite. / 出典にしたいページの URL です。", True),
             _consent()]},
        page_form(pages),
        article_form(),
    ]


PAGE_FORM = "page"
PAGE_LABEL = "page-proposal"
PAGE_KINDS = [
    "Error or disagreement with the standard / 誤り・規格との食い違い",
    "Add a description / 記述の追加",
    "Remove or shorten a description / 記述の削除・短縮",
    "Split, merge or move sections / 節の分割・統合・移動",
    "Add or change items of the support table / 対応表の項目の追加・変更",
    "Correction or removal request (makers and others) / 訂正・削除の依頼（メーカーほか）",
    "Other / その他",
]
# The kind of PAGE_KINDS that makers and others choose to ask for a correction or the removal of data
# (CONTRIBUTING.md; the notices of v1/overview.json give the address of this form, docs/dist-v1.md).
CORRECTION_KIND = PAGE_KINDS[5]


def page_form(pages=None):
    """The page-proposal form: a proposal for the text of an article page. It is not a data submission:
    the intake makes no pull request from it and only labels the Issue page-proposal (data=False)."""
    pages = list(DEFAULT_PAGE_IDS if pages is None else pages)
    return {"name": PAGE_FORM, "title": "Propose a change to the page text / ページの記述への提案",
            "description": "Propose a change to the text of an article page, or ask for a correction or the removal "
                           "of data. The owner reads it and edits the page or the data; no pull request is made. / "
                           "記事ページの記述への提案、データの訂正や削除の依頼です。オーナーが読んでページや"
                           "データを直します。pull request は作られません。",
            "title_prefix": "[page] ", "labels": [PAGE_LABEL], "data": False,
            "intro": ("Write in your own words and do not copy other people's documents. Do not paste text of the "
                      "standard beyond short identifiers (clause numbers, names of features, keywords). For a "
                      "correction or the removal of data, write compat as the page id and choose the kind "
                      "Correction or removal request. / 自分の言葉で書き、他人の文書を写さないでください。規格から"
                      "そのまま書いてよいのは、箇条の番号、機能の名前、キーワードのような短い識別子だけです。データの訂正や削除の"
                      "依頼は、ページ id に compat と書き、種類「訂正・削除の依頼」を選んでください。"),
            "fields": [
                _f("input", "page", "Page id / ページ id",
                   ", ".join(pages) + ", or compat for the list page; filled in when you come from a link on the "
                   "page. / 記事ページなら " + "、".join(pages) + (" のどれか" if len(pages) > 1 else "")
                   + "、一覧ページなら compat を書きます。ページのリンクから開くと入っています。",
                   True),
                _f("input", "section", "Section key / 見出しキー",
                   "Filled in when you come from the link of a heading; empty for the whole page. / "
                   "見出しのリンクから開くと入っています。ページ全体なら空のまま。"),
                _f("dropdown", "kind", "Kind of proposal / 提案の種類", "", True, PAGE_KINDS),
                _f("textarea", "proposal", "Proposed text or change / 提案する文や変更", "", True),
                _f("textarea", "reason", "Reason and source / 理由と根拠",
                   "Clause numbers or names of features of the standard, vendor documents. Do not paste "
                   "text of the standard beyond short identifiers. / 規格の箇条番号や機能の名前、メーカーの"
                   "資料など。規格の文の扱いは冒頭の説明のとおりです。", True),
            ]}


ARTICLE_FORM = "article"
ARTICLE_PAGE_FIELD = "page_url"     # the field a link at the end of an article page fills with the page address
ARTICLE_KINDS = [
    "Problem with the page / 問題の指摘",
    "Question / 質問",
]


def article_form():
    """The form for a problem with an article page or a question about it, opened from the link at the end of an
    article page (the site fills the field page_url). Like the page-proposal form it is not a data submission:
    it carries the label page-proposal, so the intake makes no pull request from it, the hourly run does not count
    it as an open submission, and the owner answers it by hand (data=False)."""
    return {"name": ARTICLE_FORM,
            "title": "Problem or question about an article page / 記事ページへの問題の指摘・質問",
            "description": "Report a problem with an article page, or ask a question about it. The owner reads it "
                           "and answers in the Issue or edits the page; no pull request is made. / 記事ページの問題の"
                           "指摘や、記事についての質問です。オーナーが読んで、Issue で答えるかページを直します。"
                           "pull request は作られません。",
            "title_prefix": "[article] ", "labels": [PAGE_LABEL], "data": False,
            "intro": ("Write in your own words and do not copy other people's documents. Do not paste text of the "
                      "standard beyond short identifiers (clause numbers, names of features, keywords). / "
                      "自分の言葉で書き、他人の文書を写さないでください。規格からそのまま書いてよいのは、箇条の番号、"
                      "機能の名前、キーワードのような短い識別子だけです。"),
            "fields": [
                _f("input", ARTICLE_PAGE_FIELD, "Page address / ページのアドレス",
                   "Filled in when you come from the link at the end of an article page. / "
                   "記事ページの最後のリンクから開くと入っています。", True),
                _f("dropdown", "kind", "Kind / 種類", "", True, ARTICLE_KINDS),
                _f("textarea", "text", "Problem or question / 指摘や質問の内容", "", True),
            ]}


def is_data_form(form):
    return form.get("data", True)


def is_page_proposal(issue_labels, body):
    """True when an opened Issue is a page proposal or an article problem or question: it carries the
    page-proposal label (set by both forms), or its body has a heading of a field that only those forms (the
    forms that are not data submissions) have. Such an Issue is never parsed as data, whatever else its body
    holds."""
    if PAGE_LABEL in issue_labels:
        return True
    if not isinstance(body, str):
        return False
    defs = definitions([])
    others = {f["label"] for form in defs if is_data_form(form) for f in form["fields"]}
    own = {f["label"] for form in defs if not is_data_form(form) for f in form["fields"]} - others
    heads = {ln[4:].strip() for ln in body.replace("\r\n", "\n").replace("\r", "\n").split("\n")
             if ln.startswith("### ")}
    return bool(heads & own)


def form_fields_json(product_ids):
    """Form and field ids for the site's prefilled links (export-form-fields). prefill: per form, the fields a
    link of the site may fill; for the form "several answers at once" also its source fields and the lines field
    (lines_field: its id), so that the site can open it with answers and source lines it collected."""
    out = {}
    for form in definitions(product_ids):
        out[form["name"]] = {"template": form["name"] + ".yml",
                             "fields": [f["id"] for f in form["fields"]]}
    answers = [f for f in definitions(product_ids) if f["name"] == ANSWERS_FORM][0]
    source_ids = [f["id"] for f in answers["fields"] if f["id"] in SOURCE_FIELD_IDS]
    return {"format_version": 1, "forms": out, "lines_field": ANSWERS_LINES_FIELD,
            "prefill": {"support": ["product", "item", "value", "interface"],
                        ANSWERS_FORM: ["product"] + source_ids + [ANSWERS_LINES_FIELD],
                        "product": ["product"], "host": ["product"], PAGE_FORM: ["page", "section"],
                        ARTICLE_FORM: [ARTICLE_PAGE_FIELD]}}


# ---------------------------------------------------------------------------
# YAML generation (a fixed subset: every scalar is a JSON string, which YAML reads as a double-quoted scalar)

def _q(text):
    return json.dumps(text, ensure_ascii=False)


def form_yaml(form):
    lines = ["# Generated by: python -I -B compat.py forms --write   (do not edit by hand)",
             "name: " + _q(form["title"]),
             "description: " + _q(form["description"]),
             "title: " + _q(form["title_prefix"]),
             "labels: [" + ", ".join(_q(lb) for lb in form.get("labels", ["submission"])) + "]",
             "body:",
             "  - type: markdown",
             "    attributes:",
             "      value: " + _q(form["intro"])]
    for f in form["fields"]:
        lines += ["  - type: " + f["type"], "    id: " + f["id"], "    attributes:", "      label: " + _q(f["label"])]
        if f["description"]:
            lines.append("      description: " + _q(f["description"]))
        if f["placeholder"]:
            lines.append("      placeholder: " + _q(f["placeholder"]))
        if f["type"] == "dropdown":
            lines.append("      options:")
            lines += ["        - " + _q(f.get("option_texts", {}).get(o, o)) for o in f["options"]]
        if f["type"] == "checkboxes":
            lines.append("      options:")
            lines += ["        - label: " + _q(o) for o in f["options"]]
            lines += ["          required: true"] if f["required"] else []
        if f["type"] != "checkboxes":
            lines += ["    validations:", "      required: " + ("true" if f["required"] else "false")]
    return "\n".join(lines) + "\n"


CONFIG_YAML = ("# Generated by: python -I -B compat.py forms --write   (do not edit by hand)\n"
               "blank_issues_enabled: false\n")


def generated_files(product_ids, pages=None):
    """{path relative to the repository: text} of every generated form file."""
    out = {}
    for form in definitions(product_ids, pages):
        out["/".join([".github", "ISSUE_TEMPLATE", form["name"] + ".yml"])] = form_yaml(form)
    out[".github/ISSUE_TEMPLATE/config.yml"] = CONFIG_YAML
    return out


def product_ids(tree_dir):
    d = os.path.join(tree_dir, "products")
    if not os.path.isdir(d):
        return []
    return sorted(n[:-5] for n in os.listdir(d) if n.endswith(".json") and PRODUCT_ID_RE.fullmatch(n[:-5]))


# ---------------------------------------------------------------------------
# Parsing

def parse_body(body, forms):
    """Return (form, {field id: value}). Raises FormError."""
    if not isinstance(body, str):
        raise FormError([(R["form-unknown"], "")])
    lines = body.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    heads = [i for i, ln in enumerate(lines) if ln.startswith("### ")]
    labels = [lines[i][4:].strip() for i in heads]
    form = None
    for cand in forms:
        if labels == [f["label"] for f in cand["fields"]]:
            form = cand
            break
    if form is None:
        # A heading injected into an answer makes the sequence longer than a form's sequence.
        for cand in forms:
            exp = [f["label"] for f in cand["fields"]]
            if len(labels) > len(exp) and all(lb in labels for lb in exp):
                raise FormError([(R["form-heading-in-value"], "")])
        raise FormError([(R["form-unknown"], "")])
    if any(ln.strip() for ln in lines[:heads[0]]):
        raise FormError([(R["form-unexpected-text"], "")])
    values = {}
    errors = []
    for k, f in enumerate(form["fields"]):
        start = heads[k] + 1
        end = heads[k + 1] if k + 1 < len(heads) else len(lines)
        chunk = lines[start:end]
        # a heading line in an answer is refused; in the answers of the form "several answers at once" (keep_tabs)
        # a line with one # is a comment line of tools/compat/lines.py, so only ## to ###### count there
        heading = r"\s{0,3}#{2,6}(\s.*)?" if f.get("keep_tabs") else r"\s{0,3}#{1,6}(\s.*)?"
        if any(re.fullmatch(heading, ln) for ln in chunk):
            errors.append((R["form-heading-in-value"], f["id"]))
            continue
        text = "\n".join(chunk).strip()
        if text == NO_RESPONSE or (f["type"] == "dropdown" and text == NO_CHOICE):
            text = ""
        if f["type"] == "checkboxes":
            ticked = []
            for ln in [x for x in chunk if x.strip()]:
                m = re.fullmatch(r"- \[([ xX])\] (.+)", ln.strip())
                if not m or m.group(2) not in f["options"]:
                    errors.append((R["form-bad-choice"], f["id"]))
                    break
                if m.group(1) in "xX":
                    ticked.append(m.group(2))
            values[f["id"]] = ticked
            if f["id"] == "consent" and ticked != [CONSENT_OPTION]:
                errors.append((R["form-consent-missing"], f["id"]))
            continue
        limit = f.get("max") or (TEXTAREA_MAX if f["type"] == "textarea" else INPUT_MAX)
        if len(text) > limit:
            # the answers field of the form "several answers at once" says what to do (two forms, or only the
            # first four columns of the template rows)
            errors.append((R["form-lines-too-long" if f.get("keep_tabs") else "form-value-too-long"], f["id"]))
            continue
        # a pasted TAB becomes a space (except in a field whose TABs separate columns, keep_tabs), and so does a
        # line break pasted into a one-line answer (each line trimmed): no refusal for what a paste brings along
        if not f.get("keep_tabs"):
            text = text.replace("\t", " ")
        if f["type"] == "input" and "\n" in text:
            text = " ".join(x.strip() for x in text.split("\n") if x.strip())
        if f["type"] == "dropdown" and "\n" in text:
            errors.append((R["form-value-multiline"], f["id"]))
            continue
        # an option shown with its text ("experience: ...") is read as the option
        text = {v: k for k, v in f.get("option_texts", {}).items()}.get(text, text)
        # a dropdown answer is one of its options, or of the answers it still accepts (the source type manual)
        if f["type"] == "dropdown" and text and text not in f.get("accepted", f["options"]):
            errors.append((R["form-bad-choice"], f["id"]))
            continue
        if f["required"] and not text:
            errors.append((R["form-required-missing"], f["id"]))
            continue
        values[f["id"]] = text
    if errors:
        raise FormError(errors)
    return form, values


def render_body(form, values):
    """The body GitHub would produce for these answers (tests and documentation)."""
    parts = []
    for f in form["fields"]:
        if f["type"] == "checkboxes":
            ticked = values.get(f["id"], [])
            v = "\n".join("- [%s] %s" % ("X" if o in ticked else " ", o) for o in f["options"])
        else:
            v = values.get(f["id"], "") or (NO_CHOICE if f["type"] == "dropdown" else NO_RESPONSE)
        parts.append("### %s\n\n%s" % (f["label"], v))
    return "\n\n".join(parts) + "\n"


# ---------------------------------------------------------------------------
# Change building (base tree -> {path: new text})

def _need(cond, reason, fid):
    if not cond:
        raise FormError([(R[reason], fid)])


def _csv(text):
    return [x.strip() for x in text.split(",") if x.strip()] if text else []


def _load(tree, rel):
    """The parsed file, or None when it is absent. A file that holds only null is not taken for an absent one
    (no empty document, no default page list): collect.PolicyError with schema-type naming the file."""
    p = os.path.join(tree, *rel.split("/"))
    if not os.path.isfile(p):
        return None
    doc = read_json(p, _READ)
    if doc is None:
        from .collect import PolicyError
        from .errors import Finding
        raise PolicyError([Finding(rel, "", "schema-type")])
    return doc


def _source_from(values):
    s = {"type": values["source_type"]}
    if values.get("source_url"):
        s["url"] = values["source_url"]
    if values.get("source_title"):
        s["title"] = values["source_title"]
    if values.get("version_tested"):
        _need(VERSION_RE.fullmatch(values["version_tested"]), "form-bad-value", "version_tested")
        s["version_tested"] = values["version_tested"]
    if values.get("method"):
        s["method"] = values["method"]
    return s


def _entry_from(values, item):
    """The entry of a support form for an item. On a behaviour item a chosen status is left out (such an item has
    none), and the value is one of the choices, by its name or in the words that the site shows for it
    (lines.choice_in_words); another text is refused with value-not-in-choices. On an item whose choices hold
    fixed_limit the value fixed_limit=255 gives value fixed_limit and limit 255, as in a line (tools/compat/lines.py);
    another text after = is refused with form-bad-limit, a number on an item marked limit_range with
    limit-on-range-item."""
    from .lines import LIMIT_CHOICE, LIMIT_RE, choice_in_words
    e = {}
    choices = item.get("choices") or []
    variants = _csv(values.get("variants", ""))
    for v in variants:
        _need(VARIANT_RE.fullmatch(v), "form-bad-value", "variants")
    if variants:
        e["variants"] = variants
    if values.get("status") and item.get("kind") != "behavior":
        e["status"] = values["status"]
    if values.get("value"):
        value = values["value"]
        low = value.lower()
        if LIMIT_CHOICE in choices and value not in choices and low.startswith(LIMIT_CHOICE + "="):
            number = low[len(LIMIT_CHOICE) + 1:]
            _need(not number or (LIMIT_RE.fullmatch(number) and int(number) >= 1), "form-bad-limit", "value")
            _need(not number or not item.get("limit_range"), "limit-on-range-item", "value")
            e["value"] = LIMIT_CHOICE
            if number:
                e["limit"] = int(number)
        elif choices:
            found = (low, None) if low in choices else choice_in_words(item, value)
            _need(found is not None, "value-not-in-choices", "value")
            _need(found[1] is None or not item.get("limit_range"), "limit-on-range-item", "value")
            e["value"] = found[0]
            if found[1] is not None:
                e["limit"] = found[1]
        else:
            e["value"] = value
    for k in ("version_added", "version_removed"):
        if values.get(k):
            _need(VERSION_RE.fullmatch(values[k].lstrip("≤")), "form-bad-value", k)
            e[k] = values[k]
    for k in ("notes", "interface"):
        if values.get(k):
            e[k] = values[k]
    return e


def _with_interface(entry, text):
    """entry with the interface text, src kept last (automation.reapply_submission reads entries of that form)."""
    out = {k: v for k, v in entry.items() if k not in ("interface", "src")}
    out["interface"] = text
    out["src"] = entry["src"]
    return out


def _for_variants(entry, variants):
    """entry for these variants (named first, as a form writes them)."""
    return dict({"variants": variants}, **{k: v for k, v in entry.items() if k != "variants"})


def _merge_statement(old, entry, all_variants):
    """New statement value: entry replaces what it covers; other variants keep their entries. An unanswered
    placeholder of compat.py template (validate.is_placeholder) counts as no statement. When the new entry gives no
    interface and is not a no, each variant keeps the one it has (a corrected status or note must not drop it without
    a word): the new entry is then written once per interface, with the variants that have it."""
    from .validate import is_placeholder
    covered = entry.get("variants")
    earlier = [] if old is None or is_placeholder(old) else [old] if isinstance(old, dict) else old
    parts = [entry]
    if "interface" not in entry and entry.get("status") != "no":
        have = {v: e["interface"] for e in earlier if "interface" in e for v in (e.get("variants") or all_variants)}
        groups = {}
        for v in covered or all_variants:
            groups.setdefault(have.get(v), []).append(v)
        if len(groups) > 1:
            parts = [_for_variants(entry if text is None else _with_interface(entry, text), vs)
                     for text, vs in groups.items()]
        elif groups and None not in groups:
            parts = [_with_interface(entry, text) for text in groups]
    out = []
    if covered:
        for e in earlier:
            keep = [v for v in (e.get("variants") or all_variants) if v not in covered]
            if keep:
                e2 = dict(e)
                e2["variants"] = keep
                out.append(e2)
    out += parts
    return out[0] if len(out) == 1 else out


def _add_source(doc, source):
    for k, s in doc["sources"].items():
        if json.dumps(s, sort_keys=True) == json.dumps(source, sort_keys=True):
            return k
    n = 1
    while "s%d" % n in doc["sources"]:
        n += 1
    doc["sources"]["s%d" % n] = source
    return "s%d" % n


# The files a statement form (support, several answers at once) writes: support/<product>/<area>.json (container
# "statements", key: item id). Applied with fullmatch only. automation.reapply_submission uses the same rule for
# the files it may write again.
STATEMENT_FILE_RE = re.compile(r"support/([a-z][a-z0-9]{0,19}(?:-[a-z0-9]{1,20}){0,4})/"
                               r"([a-z][a-z0-9_]{0,31})\.json")


def statement_file(rel):
    """(product id, area, container key) of a statement file path, or None."""
    m = STATEMENT_FILE_RE.fullmatch(rel or "")
    if not m:
        return None
    return m.group(1), m.group(2), "statements"


def empty_statement_doc(rel):
    """The document a statement form starts from when the file does not exist yet."""
    pid, area, _field = statement_file(rel)
    return {"product": pid, "area": area, "sources": {}, "statements": {}}


def apply_statement(doc, key_field, key, entry, source, loc, all_variants):
    """Apply one statement of a form to a parsed statement file, in place: the source is added to the file's
    sources (or an identical one reused), the entry cites it (with loc when given), and the entry replaces what
    it covers of the statement `key` (_merge_statement). The intake (build_change) and the sweep's re-application
    of a form submission on the current default branch (automation.reapply_submission) both use this function."""
    apply_statement_sources(doc, key_field, key, entry, [(source, loc)], all_variants)


def apply_statement_sources(doc, key_field, key, entry, sources, all_variants):
    """apply_statement with one or more sources: sources is [(source, loc or None)] in the order the entry cites
    them (the source lines of the form "several answers at once", tools/compat/lines.py); a source and location
    given twice is cited once."""
    entry = dict(entry)
    refs = []
    for source, loc in sources:
        src = {"ref": _add_source(doc, source)}
        if loc:
            src["loc"] = loc
        if src not in refs:
            refs.append(src)
    entry["src"] = refs
    container = doc[key_field]
    container[key] = _merge_statement(container.get(key), entry, all_variants)


def interface_only(entry):
    """True for an entry of a form that gives an interface and no answer (at most variants besides it)."""
    return "interface" in entry and set(entry) <= {"interface", "variants"}


def takes_interface(st, named=None, all_variants=()):
    """True when a statement (or None) has an entry that an interface can be added to: an answer other than no. With
    named (variants the contributor wrote), every one of them needs such an answer: a declaration that reaches only
    some of the variants it was sent for would be lost for the others without a word."""
    from .validate import is_placeholder
    if st is None or is_placeholder(st):
        return False
    usable = [e for e in ([st] if isinstance(st, dict) else st) if e.get("status") != "no"]
    if not named:
        return bool(usable)
    return set(named) <= {v for e in usable for v in (e.get("variants") or all_variants)}


def add_interface(doc, key_field, key, entry, sources, all_variants):
    """Add the interface of entry (interface_only) to the existing answers of the statement key, in place, and cite
    sources ([(source, loc or None)]) there after the sources they have. Only the variants of entry (none: every
    variant) and only answers other than no are changed. Returns False when there is no such answer, or none for one
    of the variants that entry names."""
    old = doc[key_field].get(key)
    if not takes_interface(old, entry.get("variants"), all_variants):
        return False
    out, hit = [], False
    for e in ([old] if isinstance(old, dict) else old):
        own = e.get("variants") or all_variants
        inside = [v for v in own if v in (entry.get("variants") or all_variants)]
        if not inside or e.get("status") == "no":
            out.append(e)
            continue
        rest = [v for v in own if v not in inside]
        if rest:
            out.append(_for_variants(e, rest))
            e = _for_variants(e, inside)
        src = list(e["src"])
        for source, loc in sources:
            ref = {"ref": _add_source(doc, source)}
            if loc:
                ref["loc"] = loc
            # a source without a location adds nothing when the answer cites it already
            if ref not in src and (loc or all(s["ref"] != ref["ref"] for s in src)):
                src.append(ref)
        out.append(_with_interface(dict(e, src=src), entry["interface"]))
        hit = True
    if hit:
        doc[key_field][key] = out[0] if len(out) == 1 else out
    return hit


def _statement_change(tree, values, rel, key_field, key, item):
    pid = values["product"]
    if statement_file(rel) is None:
        raise FormError([(R["form-bad-value"], "product")])
    product = _load(tree, "products/%s.json" % pid)
    doc = _load(tree, rel) or empty_statement_doc(rel)
    entry = _entry_from(values, item)
    variants = [v["id"] for v in product["variants"]]
    if interface_only(entry):
        _need(add_interface(doc, key_field, key, entry, [(_source_from(values), values.get("source_location"))], variants),
              "interface-without-answer", "interface")
        return {rel: dumps_pretty(doc)}, pid
    apply_statement(doc, key_field, key, entry, _source_from(values), values.get("source_location"), variants)
    return {rel: dumps_pretty(doc)}, pid


def _answers_change(tree, values, report):
    """The files of the form "several answers at once" (tools/compat/lines.py): every usable line, with the
    source of the form or of the source lines above it; the left-out lines (number, reason code, ids) go to
    report["left_out"], the counts to report["taken"] and report["skipped"]. Raises FormError
    (form-no-usable-line, with the left-out lines in FormError.left_out) when no line can be taken. A refused
    source of the form fields (for example a URL with a space) leaves no line out: the judgment of the pull
    request rejects it with the code, as for the other forms; a refused source of a source line leaves out the
    lines that cite it."""
    from . import lines as lines_mod
    from .validate import load_tree
    pid = values["product"]
    base, found = load_tree(tree)
    if base is None or found:
        from .collect import PolicyError
        raise PolicyError(list(found))
    parsed, skipped = lines_mod.parse(values.get("lines", ""))
    taken, left = lines_mod.resolve(base, pid, parsed)
    changes, taken, more, _faults = lines_mod.check_with_validator(tree, pid, _source_from(values), taken)
    left = sorted(left + more, key=lambda x: x.number)
    if report is not None:
        report.update(taken=len(taken), left_out=left, skipped=skipped)
    if not changes:
        raise FormError([(R["form-no-usable-line"], "lines")], left_out=left)
    return changes, pid


def build_change(tree, form, values, report=None):
    """Return ({repository path: new text}, product id or None). Raises FormError. report: a dict that receives
    the counts and the left-out lines of the form "several answers at once" (_answers_change)."""
    name = form["name"]
    pid = values.get("product", "")
    if name in ("support", "product", "host", ANSWERS_FORM):
        _need(PRODUCT_ID_RE.fullmatch(pid), "form-bad-value", "product")
        _need(_load(tree, "products/%s.json" % pid) is not None, "form-unknown-product", "product")
    if name == ANSWERS_FORM:
        return _answers_change(tree, values, report)
    if name == "support":
        iid = values["item"]
        _need(ITEM_ID_RE.fullmatch(iid), "form-bad-value", "item")
        area, item = None, {}
        idir = os.path.join(tree, "items")
        for fn in sorted(os.listdir(idir)) if os.path.isdir(idir) else []:
            doc = _load(tree, "items/" + fn)
            if doc and any(it.get("id") == iid for it in doc.get("items", [])):
                area = fn[:-5]
                item = [it for it in doc["items"] if it.get("id") == iid][0]
                break
        _need(area is not None, "form-unknown-item", "item")
        rel = "support/%s/%s.json" % (pid, area)
        return _statement_change(tree, values, rel, "statements", iid, item)
    if name == "product":
        rel = "products/%s.json" % pid
        doc = _load(tree, rel)
        for k in ("vendor", "name", "short_name", "st_name"):
            if values.get(k):
                doc[k] = values[k]
        if values.get("aliases"):
            doc["aliases"] = [x.strip() for x in values["aliases"].split("\n") if x.strip()]
        if values.get("version_id") or values.get("version_date"):
            _need(VERSION_RE.fullmatch(values.get("version_id", "")), "form-bad-value", "version_id")
            _need(DATE_RE.fullmatch(values.get("version_date", "")), "form-bad-value", "version_date")
            # By release date, with the comparison of the validator (version-dates-not-monotonic: string order):
            # after every version with the same or an earlier date, so that equal dates keep submission order.
            at = len(doc["versions"])
            while at > 0 and doc["versions"][at - 1]["date"] > values["version_date"]:
                at -= 1
            doc["versions"].insert(at, {"id": values["version_id"], "date": values["version_date"]})
        return {rel: dumps_pretty(doc)}, pid
    if name == "new-product":
        _need(PRODUCT_ID_RE.fullmatch(pid), "form-bad-value", "product")
        rel = "products/%s.json" % pid
        _need(_load(tree, rel) is None, "form-product-exists", "product")
        variants = []
        for ln in [x.strip() for x in values.get("variants", "").split("\n") if x.strip()]:
            parts = ln.split(None, 1)
            _need(len(parts) == 2 and VARIANT_RE.fullmatch(parts[0]), "form-bad-value", "variants")
            variants.append({"id": parts[0], "name": parts[1]})
        if not variants:
            variants = [{"id": "default", "name": "Default"}]
        versions = []
        for ln in [x.strip() for x in values.get("versions", "").split("\n") if x.strip()]:
            parts = ln.rsplit(None, 1)
            _need(len(parts) == 2 and VERSION_RE.fullmatch(parts[0]) and DATE_RE.fullmatch(parts[1]),
                  "form-bad-value", "versions")
            versions.append({"id": parts[0], "date": parts[1]})
        doc = {"id": pid, "vendor": values["vendor"], "name": values["name"], "short_name": values["short_name"],
               "aliases": [], "st_name": values.get("st_name") or None, "based_on": None,
               "url": values.get("url") or None, "variants": variants, "default_variant": variants[0]["id"],
               "versions": versions}
        return {rel: dumps_pretty(doc)}, pid
    if name == "item":
        iid = values["item"]
        _need(ITEM_ID_RE.fullmatch(iid), "form-bad-value", "item")
        _need(PAGE_RE.fullmatch(values["page"]), "form-bad-value", "page")
        _need(SECTION_RE.fullmatch(values["section"]), "form-bad-value", "section")
        area = iid.split(".", 1)[0]
        rel = "items/%s.json" % area
        doc = _load(tree, rel)
        _need(doc is not None, "form-unknown-area", "item")
        item = {"id": iid, "kind": values["kind"], "basis": values["basis"], "title": values["title"],
                "title_en": values["title_en"]}
        for k in ("criterion", "criterion_en"):
            if values.get(k):
                item[k] = values[k]
        if values.get("choices"):
            item["choices"] = _csv(values["choices"])
        item.update({"page": values["page"], "section": values["section"], "group": None, "rows": []})
        for r in _csv(values.get("rows", "")):
            _need(ROWREF_RE.fullmatch(r), "form-bad-value", "rows")
            ref = {"row": r.split("/")[0]}
            if "/" in r:
                ref["aspect"] = r.split("/")[1]
            item["rows"].append(ref)
        doc["items"].append(item)
        return {rel: dumps_pretty(doc)}, None
    if name == "host":
        url = values["url"]
        m = re.fullmatch(r"https://([a-z0-9.-]{1,253})(/[A-Za-z0-9._~%/-]{0,300})?", url)
        _need(m is not None, "form-bad-value", "url")
        path = m.group(2) or "/"
        prefix = path[:path.rfind("/") + 1]
        if not re.fullmatch(r"/([A-Za-z0-9._~-]+/)*", prefix):
            prefix = "/"
        rel = "policy/source-hosts.json"
        doc = _load(tree, rel)
        doc["products"].setdefault(pid, []).append({"host": m.group(1), "path_prefix": prefix})
        return {rel: dumps_pretty(doc)}, None
    raise FormError([(R["form-unknown"], "")])
