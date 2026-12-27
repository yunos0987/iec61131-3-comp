"""No table numbers and no edition 3 numbering in the repository (packet D50).

- The repository's files hold none of these forms: a row id of the earlier form (the letter T, a number, a
  dot and a number, as a word; also with a lower-case t and in full-width letters and digits), the Japanese word
  for table followed by a number, the English word table (also in the plural, any case) followed by a number, and
  the short name of edition 3 (as a word or at the start of a word, any case). A number after the word for table
  may be in full-width digits, after any number of spaces, or on the next line (packet D51; scan() says which
  forms are left out). The files are those that git lists (tracked, and new ones that .gitignore does not exclude);
  in a copy of the repository without git, every file except those that .gitignore excludes. Binary files are
  skipped. The patterns are built from pieces here so that this file does not hold them; tests that keep an
  old mark to show that it is refused build it from pieces as well (for example "T" + "801.1").
- spec/rows.json: no part of a row id (or of a mirror_of) is the letter t followed only by digits; the id form
  of today would accept such a part.
- The sentence on the basis of the data (IEC 61131-3, edition 4 where editions 3 and 4 differ, the elements of
  edition 4 marked; D68) is followed by the number
  of those rows alone, without words on numbers, in the READMEs, CONTRIBUTING and docs/judging.md (both
  languages; tests/test_d39_repository_texts.py checks the sentence itself).
"""

import fnmatch
import os
import re
import shutil
import subprocess
import unittest

from tests import helpers

# the patterns, built from pieces (module docstring)
DIGIT = "[0-9" + chr(0xff10) + "-" + chr(0xff19) + "]"          # also the full-width digits
SPACE = r"[^\S\n]"                                              # a space within a line (also a tab, a full-width one)
# one line break with the spaces around it and a comment or quote mark at the start of the next line: the
# documents and comments are wrapped by hand at about 110 characters, so a number can land on the next line;
# two breaks (an empty line) end the search
BREAK = "(?:" + SPACE + r"*\n" + SPACE + r"*(?:#|//|\*|>)?" + SPACE + "*)"
OLD_ROW_ID = re.compile(r"(?<![A-Za-z0-9_])" + "[T" + "t" + chr(0xff34) + chr(0xff54) + "]" + DIGIT + "+"
                        + "[." + chr(0xff0e) + "]" + DIGIT + "+")
JA_TABLE_NUMBER = re.compile(chr(0x8868) + "(?:" + BREAK + "|" + SPACE + "*)" + DIGIT)
EN_TABLE_NUMBER = re.compile(r"(?<![A-Za-z])" + "tab" + "les?(?:" + BREAK + "|" + SPACE + "+)" + DIGIT, re.I)
EDITION_3_NAME = re.compile(r"(?<![A-Za-z0-9])" + "ed" + "3", re.I)
PATTERNS = {"old row id": OLD_ROW_ID, "table number (ja)": JA_TABLE_NUMBER, "table number (en)": EN_TABLE_NUMBER,
            "edition 3 name": EDITION_3_NAME}
T_NUMBER_PART = re.compile(r"t[0-9]+", re.I)

# what .gitignore excludes, for a copy without git (the walk below)
IGNORED_DIRS = {".git", "__pycache__"}
IGNORED_PATHS = {os.path.join("tests", ".tmp"), "out"}
IGNORED_NAMES = ("*.pyc", ".compat-edit-*", "*.compat-new-*")


def _git_files():
    """The files git lists for the repository, or None when the repository is no git work tree of its own."""
    git = shutil.which("git")
    if not git:
        return None
    try:
        top = subprocess.run([git, "-C", helpers.REPO, "rev-parse", "--show-toplevel"], capture_output=True,
                             check=True).stdout.decode("utf-8").strip()
    except (OSError, subprocess.CalledProcessError):
        return None
    if os.path.normcase(os.path.realpath(top)) != os.path.normcase(os.path.realpath(helpers.REPO)):
        return None
    out = subprocess.run([git, "-C", helpers.REPO, "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                         capture_output=True, check=True).stdout.decode("utf-8")
    return sorted({p for p in out.split("\0") if p and os.path.isfile(os.path.join(helpers.REPO, p))})


def _walked_files():
    names = []
    for base, dirs, files in os.walk(helpers.REPO):
        rel_base = os.path.relpath(base, helpers.REPO)
        dirs[:] = [d for d in dirs if d not in IGNORED_DIRS
                   and os.path.normpath(os.path.join(rel_base, d)) not in IGNORED_PATHS
                   and not any(fnmatch.fnmatch(d, n) for n in IGNORED_NAMES)]
        for n in files:
            if not any(fnmatch.fnmatch(n, p) for p in IGNORED_NAMES):
                names.append(os.path.normpath(os.path.join(rel_base, n)).replace(os.sep, "/"))
    return sorted(names)


def repository_files():
    """(how the list was made, [relative path]) of the files to scan."""
    listed = _git_files()
    return ("git", listed) if listed is not None else ("walk", _walked_files())


def scan_text(rel, text, patterns=PATTERNS):
    """{pattern name: ["path:line: text"]} of one text, searched as a whole (a form wrapped onto the next line
    is found; the line is the one where it starts). Line ends are taken as LF (CR LF and CR too)."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    hits = {k: [] for k in patterns}
    for k, rx in patterns.items():
        for m in rx.finditer(text):
            n = text.count("\n", 0, m.start()) + 1
            hits[k].append("%s:%d: %s" % (rel, n, lines[n - 1].strip()[:160]))
    return hits


def scan(patterns=PATTERNS):
    """{pattern name: ["path:line: text"]} over the text files of repository_files().

    Left out on purpose (not forms a contributor or the owner writes by hand): files with a NUL byte (binary, and
    UTF-16 text), which the repository does not hold (.gitattributes keeps text files as text with LF, and the
    data files are refused unless they are UTF-8: jsonio json-not-utf8); Shift_JIS text, read here with
    replacement characters (the same reason); JSON escapes such as a backslash, u and the four hex digits of the
    Japanese word for table (the tools write JSON with the characters themselves); numbers in kanji after the
    Japanese word for table (the documents write numbers in digits)."""
    _how, names = repository_files()
    hits = {k: [] for k in patterns}
    for rel in names:
        with open(os.path.join(helpers.REPO, *rel.split("/")), "rb") as f:
            data = f.read()
        if b"\0" in data:
            continue
        for k, found in scan_text(rel, data.decode("utf-8", errors="replace"), patterns).items():
            hits[k] += found
    return hits


class PatternTest(unittest.TestCase):
    """The patterns find what they are meant to find (the samples are built from pieces)."""

    def test_samples(self):
        found = {"old row id": ["T" + "10.2", "(" + "T" + "40.6a)", "ed" + "3:" + "T" + "23.5"],
                 "table number (ja)": [chr(0x8868) + " 35", chr(0x8868) + "3", chr(0x8868) + chr(0xff13)],
                 "table number (en)": ["Tab" + "le 35", "tab" + "les 29, 31", "TAB" + "LE\t4"],
                 "edition 3 name": ["ed" + "3", "ED" + "3_checked", "by_" + "ed" + "3", "not_in_" + "ed" + "3",
                                    "x." + "Ed" + "3"]}
        missed = {"old row id": ["fr.0001", "Chapter 4.2", "XT" + "10.2", "t#1s", "2026-12-06" + "T" + "00:00"],
                  "table number (ja)": [chr(0x8868) + "示", chr(0x8868) + "の行"],
                  "table number (en)": ["table row", "stable 3", "the table of initial values"],
                  "edition 3 name": ["shar" + "ed" + "3", "a1" + "ed" + "3f", "edition 3", "ed4_element"]}
        wide = lambda s: "".join(chr(ord(c) + 0xfee0) if "0" <= c <= "9" or c in ".T" or "a" <= c <= "z" else c
                                 for c in s)
        found["old row id"] += ["t" + "10.2", wide("T" + "10.2"), wide("t" + "40.6")]
        found["table number (ja)"] += [chr(0x8868) + "  35", chr(0x8868) + "\n35", chr(0x8868) + " \n  # 35",
                                       chr(0x8868) + "\n// " + chr(0xff13)]
        found["table number (en)"] += ["Tab" + "le  35", "tab" + "le\n35", "tab" + "les\n# 29, 31",
                                       "Tab" + "le " + chr(0xff13) + chr(0xff15), "tab" + "le\n   > 4"]
        missed["table number (ja)"] += [chr(0x8868) + "\n\n35", chr(0x8868) + "\n" + "x 35"]
        missed["table number (en)"] += ["tab" + "le\n\n35", "tab" + "le\nrow 3"]
        for name, texts in found.items():
            for text in texts:
                with self.subTest(pattern=name, text=text):
                    self.assertIsNotNone(PATTERNS[name].search(text))
        for name, texts in missed.items():
            for text in texts:
                with self.subTest(pattern=name, text=text):
                    self.assertIsNone(PATTERNS[name].search(text))

    def test_a_wrapped_form_in_a_file_is_found(self):
        """scan_text reads a file as a whole: a number on the next line is found, at the line of the word."""
        text = "line one\nsee the " + "tab" + "le\n# 35 below\n" + chr(0x8868) + "\n" + chr(0xff13) + "\n"
        hits = scan_text("docs/x.md", text)
        self.assertEqual(len(hits["table number (en)"]), 1)
        self.assertTrue(hits["table number (en)"][0].startswith("docs/x.md:2: "))
        self.assertEqual(len(hits["table number (ja)"]), 1)
        self.assertTrue(hits["table number (ja)"][0].startswith("docs/x.md:4: "))
        self.assertEqual(scan_text("a.md", text.replace("\n", "\r\n"))["table number (en)"],
                         ["a.md:2: see the " + "tab" + "le"])

    def test_the_files_are_listed(self):
        how, names = repository_files()
        for rel in ("README.md", "README.ja.md", "CONTRIBUTING.md", "docs/judging.md", "docs/dist-v1.md",
                    "spec/rows.json", ".github/ISSUE_TEMPLATE/page.yml", "tools/compat/forms.py",
                    "tests/test_d50_no_table_numbers.py"):
            with self.subTest(how=how, file=rel):
                self.assertIn(rel, names)
        self.assertGreater(len(names), 200, how)
        self.assertFalse([n for n in names if n.startswith("tests/.tmp/") or n.endswith(".pyc")], how)


class RepositoryFilesTest(unittest.TestCase):
    """No old row id, no table number and no short name of edition 3 in any file of the repository."""

    def setUp(self):
        self.hits = scan()

    def test_no_old_row_id(self):
        self.assertEqual(self.hits["old row id"], [])

    def test_no_table_number_ja(self):
        self.assertEqual(self.hits["table number (ja)"], [])

    def test_no_table_number_en(self):
        self.assertEqual(self.hits["table number (en)"], [])

    def test_no_edition_3_name(self):
        self.assertEqual(self.hits["edition 3 name"], [])


class RowIdPartsTest(unittest.TestCase):
    def test_no_part_is_t_and_digits(self):
        rows = helpers.load(os.path.join(helpers.REPO, "spec", "rows.json"))["rows"]
        self.assertEqual(len(rows), 943)
        ids = [r["id"] for r in rows] + [r["mirror_of"]["row"] for r in rows if r.get("mirror_of")]
        bad = [i for i in ids if any(T_NUMBER_PART.fullmatch(part) for part in i.split("."))]
        self.assertEqual(bad, [])

    def test_the_check_finds_such_a_part(self):
        self.assertTrue(T_NUMBER_PART.fullmatch("t" + "35"))
        self.assertFalse(T_NUMBER_PART.fullmatch("t35a"))
        self.assertFalse(T_NUMBER_PART.fullmatch("time"))


class BasisSentenceTest(unittest.TestCase):
    """The bracket after the sentence on the basis of the data gives the number of rows alone."""

    def test_six_places(self):
        rows = helpers.load(os.path.join(helpers.REPO, "spec", "rows.json"))["rows"]
        n = sum(1 for r in rows if r["ed4_element"])
        english = re.compile(re.escape("based on IEC 61131-3; where editions 3 and 4 differ, it follows edition 4. "
                                       "The elements of edition 4 that edition 3 does not have are marked "
                                       "(%d rows)" % n) + r"[.;]")
        japanese = re.compile(re.escape("IEC 61131-3 をもとにし、第 3 版と第 4 版で違うところは第 4 版に従")
                              + "(?:います|う)" + re.escape("。第 3 版にない第 4 版の要素には印が")
                              + "(?:あります|ある)" + re.escape("（%d 行）。" % n))
        places = []
        for rel in ("README.md", "README.ja.md", "CONTRIBUTING.md", "docs/judging.md"):
            with open(os.path.join(helpers.REPO, *rel.split("/")), encoding="utf-8") as f:
                text = f.read()
            parts = text.split("## 日本語", 1) if rel in ("CONTRIBUTING.md", "docs/judging.md") else [text]
            for part in parts:
                places.append((rel, " ".join(part.split()), part.replace("\n", "")))
        self.assertEqual(len(places), 6)
        for rel, flat_en, flat_ja in places:
            with self.subTest(file=rel):
                self.assertTrue(english.search(flat_en) or japanese.search(flat_ja), rel)


if __name__ == "__main__":
    unittest.main()
