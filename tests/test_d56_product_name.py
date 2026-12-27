"""The product name Jiecc (packet D56).

The owner's product is named Jiecc: its short_name (the name the site shows in the table heads and the overview)
and its name. The id jiecc stays: file names, URLs, support/jiecc/, the ids in policy/*.json and the Issue forms'
lists of product ids, and the compiler command in code spans.

A text of the repository outside tests/ that writes jiecc (in lower case) must be one of these, by rule:
- a path, file name or URL (jiecc next to "/" or followed by a file extension);
- in a code span or a fenced code block of a Markdown file, or in a code span of a JSON string (the site shows a
  `...` span of a text such as notes or method as code; S70: the commands `jiecc -c` and `jiecc --run`);
- one id of a comma-separated list of product ids;
- in a JSON file, a string that is exactly a product id or an object key, except under the name keys (name,
  short_name, st_name, aliases); every other JSON string is checked as text.
"""

import json
import os
import re
import unittest

from tests import helpers

ID = "jiecc"
NAME = "Jiecc"
NAME_KEYS = frozenset(["name", "short_name", "st_name", "aliases"])
SKIP_DIRS = frozenset([".git", "tests", "__pycache__", "out"])
WORD = re.compile(r"(?<![A-Za-z0-9_-])jiecc(?![A-Za-z0-9_])")
FENCE = re.compile(r"^ {0,3}(```|~~~)", re.M)


def _product_ids():
    return sorted(n[:-5] for n in os.listdir(os.path.join(helpers.REPO, "products")) if n.endswith(".json"))


def _text_files():
    for root, dirs, files in os.walk(helpers.REPO):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith(".compat-edit-"))
        for name in sorted(files):
            path = os.path.join(root, name)
            try:
                with open(path, encoding="utf-8") as f:
                    text = f.read()
            except (UnicodeDecodeError, OSError):
                continue
            yield os.path.relpath(path, helpers.REPO).replace(os.sep, "/"), text


def _code_ranges(text):
    """Character ranges of fenced code blocks and code spans of a Markdown text."""
    ranges = []
    fences = [m.start() for m in FENCE.finditer(text)]
    for a, b in zip(fences[0::2], fences[1::2]):
        ranges.append((a, b))
    for m in re.finditer(r"(`+)(.+?)\1", text, re.S):
        ranges.append((m.start(), m.end()))
    return ranges


def _in_id_list(text, start, end, ids):
    """The word is one id of a comma-separated list whose neighbour is another product id."""
    others = "|".join(re.escape(i) for i in ids if i != ID)
    before = re.search(r"(?:^|[^A-Za-z0-9_-])(?:%s),\s*$" % others, text[max(0, start - 60):start])
    after = re.match(r",\s*(?:%s)(?![A-Za-z0-9_-])" % others, text[end:end + 60])
    return bool(before or after)


def _is_path(text, start, end):
    prev = text[start - 1] if start else ""
    rest = text[end:end + 6]
    return prev == "/" or rest.startswith("/") or re.match(r"\.[a-z]{2,5}(?![A-Za-z])", rest) is not None


def lowercase_names(rel, text, ids, json_string=False):
    """The places where a text writes the product as jiecc, other than an id, a path or a command (by rule)."""
    out = []
    if rel.endswith(".md"):
        code = _code_ranges(text)
    elif json_string:
        code = [(m.start(), m.end()) for m in re.finditer(r"(`+)(.+?)\1", text, re.S)]
    else:
        code = []
    for m in WORD.finditer(text):
        s, e = m.start(), m.end()
        if _is_path(text, s, e) or _in_id_list(text, s, e, ids):
            continue
        if any(a <= s and e <= b for a, b in code):
            continue
        out.append("%s: ...%s..." % (rel, text[max(0, s - 40):e + 40].replace("\n", " ")))
    return out


def lowercase_names_json(rel, doc, ids):
    out = []

    def walk(v, key, where):
        if isinstance(v, dict):
            for k, x in v.items():
                if WORD.search(k) and k not in ids:
                    out.extend(lowercase_names(rel + where + " (key)", k, ids))
                walk(x, k, where + "/" + k)
        elif isinstance(v, list):
            for i, x in enumerate(v):
                walk(x, key, "%s[%d]" % (where, i))
        elif isinstance(v, str) and WORD.search(v):
            if key in NAME_KEYS:
                out.append("%s%s: %r (a name key)" % (rel, where, v))
            elif v not in ids:
                out.extend(lowercase_names(rel + where, v, ids, json_string=True))

    walk(doc, None, "")
    return out


class ProductNameTest(unittest.TestCase):
    def test_product_file_names_jiecc(self):
        doc = helpers.load(os.path.join(helpers.REPO, "products", ID + ".json"))
        self.assertEqual(doc["id"], ID)
        self.assertEqual(doc["short_name"], NAME, "products/jiecc.json: the name the site shows is Jiecc")
        self.assertEqual(doc["name"], NAME)

    def test_no_text_writes_the_name_in_lower_case(self):
        ids = _product_ids()
        self.assertIn(ID, ids)
        found = []
        scanned = 0
        for rel, text in _text_files():
            if not WORD.search(text):
                continue
            scanned += 1
            if rel.endswith(".json"):
                found.extend(lowercase_names_json(rel, json.loads(text), ids))
            else:
                found.extend(lowercase_names(rel, text, ids))
        self.assertGreater(scanned, 0)
        self.assertEqual(found, [], "write the product name as Jiecc (the id jiecc only as an id, path or command)")

    def test_rules_tell_the_name_from_the_id(self):
        ids = _product_ids()
        md = "Jiecc is last; the id `jiecc` and support/jiecc/ and jiecc.html.\n```\njiecc -o x\n```\n"
        self.assertEqual(lowercase_names("a.md", md, ids), [])
        self.assertEqual(len(lowercase_names("a.md", "jiecc is made by the owner.", ids)), 1)
        self.assertEqual(lowercase_names("a.yml", "ids: gxworks3, jiecc, kv-studio", ids), [])
        self.assertEqual(len(lowercase_names("a.yml", "Products: jiecc, then others", ids)), 1)
        self.assertEqual(lowercase_names_json("a.json", {"id": "jiecc", "last": ["jiecc"], "jiecc": [1]}, ids), [])
        self.assertEqual(len(lowercase_names_json("a.json", {"short_name": "jiecc"}, ids)), 1)
        self.assertEqual(len(lowercase_names_json("a.json", {"basis": "The product jiecc is last."}, ids)), 1)


if __name__ == "__main__":
    unittest.main()
