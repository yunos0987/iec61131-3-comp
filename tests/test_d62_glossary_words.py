"""Glossary words in the Japanese texts, and the example of pou.function_call.output_assign (packet D62).

The site's glossary decides the Japanese words: ファンクション (not 関数), 標準ファンクション (not 標準関数),
型変換ファンクション / 変換ファンクション (not 型変換関数 / 変換関数), オーバーロード (not 多重定義). Every string
value that contains Japanese in items/*.json, spec/*.json, products/*.json and policy/*.json (tests/fixtures is
sample data and is not scanned) is checked for the discouraged words. 関数ブロック is not one of them (the
glossary has no decided word for it). A place that keeps 関数 for a function of another language or of
mathematics is listed in ALLOW as (owner, field); an entry that no longer holds a discouraged word fails as stale.

The owner of a string is the id of the nearest object around it that has one (an item, a row), or else the file
(for example "items/pou.json"). Its field is the path of keys from that object, joined with "." (for example
"criterion", "choice_labels.not_available").

The criterion of pou.function_call.output_assign (both languages) declares a function with a var_output as its
premise, calls that same function and receives the output with =>; it does not use move (move has no output
variable). No call of move in any item receives an output with =>.
"""

import glob
import json
import os
import re
import unittest

from tests import helpers

ROOTS = ("items", "spec", "products", "policy")
JAPANESE = re.compile(r"[぀-ヿ㐀-鿿＀-￯]")
DISCOURAGED = re.compile(r"関数(?!ブロック)|多重定義")
# (owner, field) pairs that keep a discouraged word, each with its reason; none at packet D62
ALLOW = {}
OUTPUT_ASSIGN = "pou.function_call.output_assign"


def strings(node, owner, path, out):
    if isinstance(node, dict):
        if isinstance(node.get("id"), str):
            owner, path = node["id"], []
        for k, v in node.items():
            strings(v, owner, path + [k], out)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            strings(v, owner, path + [str(i)], out)
    elif isinstance(node, str):
        out.append((owner, ".".join(path), node))


def japanese_strings():
    """(owner, field, text) of every string value with Japanese in the scanned files."""
    out = []
    for root in ROOTS:
        for f in sorted(glob.glob(os.path.join(helpers.REPO, root, "*.json"))):
            with open(f, encoding="utf-8") as fh:
                data = json.load(fh)
            found = []
            strings(data, root + "/" + os.path.basename(f), [], found)
            out.extend(t for t in found if JAPANESE.search(t[2]))
    return out


def load_items():
    items = {}
    for f in sorted(glob.glob(os.path.join(helpers.REPO, "items", "*.json"))):
        with open(f, encoding="utf-8") as fh:
            for it in json.load(fh)["items"]:
                items[it["id"]] = it
    return items


class GlossaryWords(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.texts = japanese_strings()
        cls.items = load_items()

    def test_the_scan_reaches_every_area(self):
        owners = {o for o, _, _ in self.texts}
        fields = {f.split(".")[0] for _, f, _ in self.texts}
        self.assertGreater(len(self.texts), 4000)
        self.assertTrue({"title", "criterion", "choice_labels", "label_ja"} <= fields, fields)
        self.assertTrue({"items/pou.json", "policy/display.json"} <= owners, "area titles and policy texts")

    def test_no_discouraged_word_outside_the_allow_list(self):
        hits = [(o, f, DISCOURAGED.findall(t)) for o, f, t in self.texts
                if DISCOURAGED.search(t) and (o, f) not in ALLOW]
        self.assertEqual(hits, [])

    def test_no_stale_allow_list_entry(self):
        by_key = {(o, f): t for o, f, t in self.texts}
        for key in ALLOW:
            self.assertIn(key, by_key, ("allow-list entry with no Japanese text", key))
            self.assertRegex(by_key[key], DISCOURAGED, ("stale allow-list entry", key))

    def test_output_assign_example(self):
        it = self.items[OUTPUT_ASSIGN]
        for key in ("criterion", "criterion_en"):
            text = it[key]
            self.assertNotIn("move(", text, key)
            decl = re.search(r"\bfunction (\w+)\b(.*?)\bend_function\b", text)
            self.assertTrue(decl, (key, "no function declaration"))
            name, body = decl.group(1), decl.group(2)
            out = re.search(r"\bvar_output (\w+) :", body)
            self.assertTrue(out, (key, "the declared function has no var_output"))
            rest = text[decl.end():]
            call = re.search(r"\b(\w+)\(([^()]*)\)", rest)
            self.assertTrue(call, (key, "no call after the declaration"))
            self.assertEqual(call.group(1), name, (key, "the call names another function"))
            self.assertRegex(call.group(2), r"\b%s => \w+" % out.group(1), (key, "the output is not received with =>"))

    def test_no_move_call_receives_an_output(self):
        for iid, it in self.items.items():
            for key in ("criterion", "criterion_en"):
                for args in re.findall(r"\bmove\(([^()]*)\)", it.get(key) or ""):
                    self.assertNotRegex(args, r"\bout =>", (iid, key))


if __name__ == "__main__":
    unittest.main()
