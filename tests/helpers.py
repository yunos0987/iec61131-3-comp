"""Shared test helpers.

Fixture trees are copied into a fresh directory before use. Policy files
that a fixture does not provide are copied from the repository's policy/,
so fixtures only hold what they change (the valid corpus provides its own
policy/source-hosts.json); policy/display.json is not copied (OWN_POLICY_ONLY). Copies go under tests/.tmp/ (inside tests/, where
demo- products are allowed) unless a case asks for a location outside tests.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIXTURES = os.path.join(REPO, "tests", "fixtures")
TMP_ROOT = os.path.join(REPO, "tests", ".tmp")
LAUNCHER = os.path.join(REPO, "compat.py")
# Optional policy files that describe the repository's own products (policy/display.json names them): a fixture
# tree has other products, so materialize() does not copy them; a test that needs one writes it into the tree.
OWN_POLICY_ONLY = frozenset(["display.json"])
TEST_REPOSITORY = "OWNER/REPO"


def new_tmp(outside_tests=False):
    if outside_tests:
        return tempfile.mkdtemp(prefix="compat-outside-")
    os.makedirs(TMP_ROOT, exist_ok=True)
    return tempfile.mkdtemp(prefix="t-", dir=TMP_ROOT)


def materialize(base="valid", outside_tests=False):
    """Copy a fixture tree into a new directory and return the tree path.

    The copy of policy/automerge.json gets "enabled": true, whatever the repository has: the judgment tests
    describe the behaviour with automatic merging switched on. Tests of the switched-off state set it to false
    themselves (tests/test_automerge_switch.py). It also gets the repository name of the fake GitHub
    (tests/fakegh.py). The copy of policy/review.json names no commit: the fake GitHub does not hold the one of
    the repository."""
    tmp = new_tmp(outside_tests)
    tree = os.path.join(tmp, "tree")
    shutil.copytree(os.path.join(FIXTURES, base), tree)
    pdir = os.path.join(tree, "policy")
    os.makedirs(pdir, exist_ok=True)
    for name in os.listdir(os.path.join(REPO, "policy")):
        if name in OWN_POLICY_ONLY:
            continue
        if not os.path.exists(os.path.join(pdir, name)):
            shutil.copyfile(os.path.join(REPO, "policy", name), os.path.join(pdir, name))
            if name == "automerge.json":
                enable_automerge(tree)
                name_test_repository(tree)
            elif name == "review.json":
                save(os.path.join(pdir, name), {"reviewed_through": None})
    return tree


def enable_automerge(tree):
    """Set policy/automerge.json "enabled" to true in a test tree."""
    p = os.path.join(tree, "policy", "automerge.json")
    doc = load(p)
    doc["enabled"] = True
    save(p, doc)


def name_test_repository(tree):
    """Set the repository of policy/automerge.json to the one the fake GitHub serves (tests/fakegh.py REPO)."""
    p = os.path.join(tree, "policy", "automerge.json")
    doc = load(p)
    doc["repository"]["full_name"] = TEST_REPOSITORY
    save(p, doc)


def cleanup(tree):
    shutil.rmtree(os.path.dirname(tree), ignore_errors=True)


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save(path, value):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def _tokens(pointer):
    return [t.replace("~1", "/").replace("~0", "~") for t in pointer.split("/")[1:]]


def json_set(path, pointer, value):
    doc = load(path)
    toks = _tokens(pointer)
    node = doc
    for t in toks[:-1]:
        node = node[int(t)] if isinstance(node, list) else node[t]
    last = toks[-1]
    if isinstance(node, list):
        if last == "-":
            node.append(value)
        else:
            node[int(last)] = value
    else:
        node[last] = value
    save(path, doc)


def json_remove(path, pointer):
    doc = load(path)
    toks = _tokens(pointer)
    node = doc
    for t in toks[:-1]:
        node = node[int(t)] if isinstance(node, list) else node[t]
    if isinstance(node, list):
        del node[int(toks[-1])]
    else:
        del node[toks[-1]]
    save(path, doc)


def apply_ops(tree, ops):
    for op in ops:
        kind = op["op"]
        path = os.path.join(tree, *op["file"].split("/")) if "file" in op else None
        if kind == "set":
            json_set(path, op["pointer"], op["value"])
        elif kind == "remove":
            json_remove(path, op["pointer"])
        elif kind == "write_text":
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(op["text"])
        elif kind == "prefix_hex":
            with open(path, "rb") as f:
                data = f.read()
            with open(path, "wb") as f:
                f.write(bytes.fromhex(op["hex"]) + data)
        elif kind == "pad_over_limit":
            limits = load(os.path.join(tree, "policy", "limits.json"))
            target = limits["json"]["max_file_bytes"] + op.get("extra", 1)
            with open(path, "rb") as f:
                data = f.read()
            data = data.rstrip(b"\n") + b" " * (target - len(data.rstrip(b"\n")))
            with open(path, "wb") as f:
                f.write(data)
        elif kind == "copy_schema":
            shutil.copytree(os.path.join(REPO, "schema"), os.path.join(tree, "schema"))
        elif kind == "copy_fixture_file":
            src = os.path.join(FIXTURES, *op["from"].split("/"))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            shutil.copyfile(src, path)
        elif kind == "delete":
            os.remove(path)
        else:
            raise ValueError(kind)


def run_cli(*args):
    """Run the command line entry point in a separate isolated interpreter."""
    proc = subprocess.run([sys.executable, "-I", "-B", LAUNCHER] + [str(a) for a in args],
                          cwd=REPO, capture_output=True, timeout=600)
    return proc.returncode, proc.stdout.decode("utf-8"), proc.stderr.decode("utf-8")


UNICODE_WARNING = "warning: unicode-version-mismatch: "


def stderr_without_unicode_warning(err):
    """Standard error of a validate run without the one warning line that a Python other than the pinned one
    prints (tools/compat/display.py PINNED_PYTHON; docs/operations.md chapter 7). Anything else stays."""
    return "".join(ln for ln in err.splitlines(True) if not ln.startswith(UNICODE_WARNING))


def run_cli_json(*args):
    code, out, err = run_cli(*(list(args) + ["--format", "json"]))
    try:
        return code, json.loads(out), err
    except ValueError:
        raise AssertionError("not JSON: %r %r" % (out, err)) from None


def snapshot_dir(path):
    """{relative path: (size, mtime_ns, bytes)} of every file under path."""
    out = {}
    for base, _dirs, files in os.walk(path):
        for name in files:
            p = os.path.join(base, name)
            st = os.stat(p)
            with open(p, "rb") as f:
                out[os.path.relpath(p, path).replace(os.sep, "/")] = (st.st_size, st.st_mtime_ns, f.read())
    return out
