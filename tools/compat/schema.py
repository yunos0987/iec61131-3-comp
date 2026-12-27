"""The one schema interpreter.

It implements a small, fixed subset of JSON Schema plus two keywords of this
project ("display" and "format": "https-url"). A schema that uses any other
keyword is an error, so a rule cannot be added to a schema file and then be
ignored silently.

Extra structural rules checked on the schema files (check_schemas):
- every string schema has display, enum, const, pattern or format;
- every object schema states additionalProperties;
- a map (additionalProperties is a schema) has propertyNames with a pattern;
- patterns are anchored with ^ and $ (and are applied with fullmatch, so a
  trailing newline never matches);
- oneOf branches each have one distinct type;
- $ref has no sibling keywords except annotations and resolves.
"""

import re

from .errors import Finding, ptr_join

KEYWORDS = frozenset([
    "$schema", "$id", "$comment", "$defs", "$ref", "title", "description", "default", "examples",
    "type", "properties", "required", "additionalProperties", "propertyNames",
    "minProperties", "maxProperties",
    "items", "minItems", "maxItems", "uniqueItems",
    "enum", "const", "pattern", "minLength", "maxLength", "minimum", "maximum",
    "oneOf", "display", "format",
])
ANNOTATIONS = frozenset(["$comment", "title", "description", "default", "examples"])
FORMATS = frozenset(["https-url"])
TYPES = frozenset(["string", "integer", "number", "boolean", "null", "object", "array"])
# Keywords whose value is a schema or a map / list of schemas.
_SUB_ONE = ("additionalProperties", "propertyNames", "items")
_SUB_MAP = ("properties", "$defs")
_SUB_LIST = ("oneOf",)


def _type_ok(value, t):
    if t == "string":
        return isinstance(value, str)
    if t == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if t == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if t == "boolean":
        return isinstance(value, bool)
    if t == "null":
        return value is None
    if t == "object":
        return isinstance(value, dict)
    if t == "array":
        return isinstance(value, list)
    return False


def _json_equal(a, b):
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_json_equal(x, y) for x, y in zip(a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_json_equal(a[k], b[k]) for k in a)
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a == b
    return type(a) is type(b) and a == b


def _types_of(schema):
    t = schema.get("type")
    if t is None:
        return None
    return [t] if isinstance(t, str) else list(t)


class ValidationContext:
    """Callbacks for the project keywords. Subclassed by the validator."""

    def display(self, value, type_name, max_length):
        return None

    def url(self, value):
        return None


class SchemaSet:
    def __init__(self, schemas):
        """schemas: {file name: parsed schema}."""
        self.schemas = schemas
        self._re = {}

    # ----- schema checks -----------------------------------------------
    def check_schemas(self, display_types):
        out = []
        for name in sorted(self.schemas):
            self._check(self.schemas[name], name, "", out, display_types)
        return out

    def _check(self, sch, fname, ptr, out, display_types):
        path = "schema/" + fname
        if not isinstance(sch, dict):
            out.append(Finding(path, ptr, "schema-bad-keyword-value"))
            return
        for key in sch:
            if key not in KEYWORDS:
                out.append(Finding(path, ptr_join(ptr, key), "schema-unknown-keyword"))
        if "$ref" in sch:
            extra = [k for k in sch if k != "$ref" and k not in ANNOTATIONS]
            if extra or self._resolve(sch["$ref"], fname) is None:
                out.append(Finding(path, ptr, "schema-bad-ref"))
            return
        types = _types_of(sch)
        if types is not None and (not types or any(t not in TYPES for t in types)):
            out.append(Finding(path, ptr_join(ptr, "type"), "schema-bad-keyword-value"))
            types = []
        if types and "string" in types:
            if not any(k in sch for k in ("display", "enum", "const", "pattern", "format")):
                out.append(Finding(path, ptr, "schema-untyped-string"))
        if types and "object" in types and "additionalProperties" not in sch:
            out.append(Finding(path, ptr, "schema-object-open"))
        ap = sch.get("additionalProperties")
        if isinstance(ap, dict):
            pn = sch.get("propertyNames")
            if not isinstance(pn, dict) or "pattern" not in pn:
                out.append(Finding(path, ptr, "schema-free-map-without-key-pattern"))
        elif ap is not None and ap is not False:
            out.append(Finding(path, ptr_join(ptr, "additionalProperties"), "schema-bad-keyword-value"))
        if "pattern" in sch:
            p = sch["pattern"]
            if not isinstance(p, str) or not p.startswith("^") or not p.endswith("$"):
                out.append(Finding(path, ptr_join(ptr, "pattern"), "schema-pattern-unanchored"))
            else:
                try:
                    re.compile(p)
                except re.error:
                    out.append(Finding(path, ptr_join(ptr, "pattern"), "schema-bad-keyword-value"))
        if "format" in sch and sch["format"] not in FORMATS:
            out.append(Finding(path, ptr_join(ptr, "format"), "schema-unknown-format"))
        if "display" in sch and display_types is not None and sch["display"] not in display_types:
            out.append(Finding(path, ptr_join(ptr, "display"), "schema-unknown-display-type"))
        if "oneOf" in sch:
            seen = []
            for br in sch["oneOf"] if isinstance(sch["oneOf"], list) else []:
                bt = self._branch_type(br, fname)
                if not isinstance(bt, str) or bt in seen:
                    out.append(Finding(path, ptr_join(ptr, "oneOf"), "schema-one-of-ambiguous"))
                    break
                seen.append(bt)
        for key in ("minLength", "maxLength", "minItems", "maxItems", "minProperties", "maxProperties"):
            if key in sch and (not isinstance(sch[key], int) or isinstance(sch[key], bool) or sch[key] < 0):
                out.append(Finding(path, ptr_join(ptr, key), "schema-bad-keyword-value"))
        if "required" in sch and not (isinstance(sch["required"], list)
                                      and all(isinstance(x, str) for x in sch["required"])):
            out.append(Finding(path, ptr_join(ptr, "required"), "schema-bad-keyword-value"))
        if "enum" in sch and not isinstance(sch["enum"], list):
            out.append(Finding(path, ptr_join(ptr, "enum"), "schema-bad-keyword-value"))
        for key in _SUB_ONE:
            if isinstance(sch.get(key), dict):
                self._check(sch[key], fname, ptr_join(ptr, key), out, display_types)
        for key in _SUB_MAP:
            if key in sch:
                if not isinstance(sch[key], dict):
                    out.append(Finding(path, ptr_join(ptr, key), "schema-bad-keyword-value"))
                    continue
                for name, sub in sch[key].items():
                    self._check(sub, fname, ptr_join(ptr_join(ptr, key), name), out, display_types)
        for key in _SUB_LIST:
            if key in sch and isinstance(sch[key], list):
                for i, sub in enumerate(sch[key]):
                    self._check(sub, fname, ptr_join(ptr_join(ptr, key), i), out, display_types)

    def _branch_type(self, br, fname):
        if not isinstance(br, dict):
            return None
        if "$ref" in br:
            target = self._resolve(br["$ref"], fname)
            if target is None or not isinstance(target[1], dict):
                return None
            return target[1].get("type")
        return br.get("type")

    def _resolve(self, ref, fname):
        if not isinstance(ref, str) or "#" not in ref:
            return None
        file_part, frag = ref.split("#", 1)
        target_file = file_part or fname
        doc = self.schemas.get(target_file)
        if doc is None:
            return None
        if frag == "":
            return target_file, doc
        if not frag.startswith("/"):
            return None
        node = doc
        for tok in frag[1:].split("/"):
            tok = tok.replace("~1", "/").replace("~0", "~")
            if not isinstance(node, dict) or tok not in node:
                return None
            node = node[tok]
        return target_file, node

    # ----- instance validation -----------------------------------------
    def validate(self, instance, fname, ctx, pointer=""):
        """Validate instance against schema file fname. Returns [(pointer, code)]."""
        out = []
        self._v(instance, self.schemas[fname], fname, pointer, ctx, out)
        return out

    def validate_ref(self, instance, ref, fname, ctx, pointer=""):
        out = []
        f, sch = self._resolve(ref, fname)
        self._v(instance, sch, f, pointer, ctx, out)
        return out

    def _pattern(self, p):
        r = self._re.get(p)
        if r is None:
            r = self._re[p] = re.compile(p)
        return r

    def _v(self, inst, sch, fname, ptr, ctx, out):
        if "$ref" in sch:
            f, target = self._resolve(sch["$ref"], fname)
            self._v(inst, target, f, ptr, ctx, out)
            return
        types = _types_of(sch)
        if types is not None and not any(_type_ok(inst, t) for t in types):
            out.append((ptr, "schema-type"))
            return
        if "const" in sch and not _json_equal(inst, sch["const"]):
            out.append((ptr, "schema-const"))
            return
        if "enum" in sch and not any(_json_equal(inst, e) for e in sch["enum"]):
            out.append((ptr, "schema-enum"))
            return
        if "oneOf" in sch:
            branches = [b for b in sch["oneOf"] if _type_ok(inst, self._branch_type(b, fname))]
            if not branches:
                out.append((ptr, "schema-type"))
                return
            self._v(inst, branches[0], fname, ptr, ctx, out)
        if isinstance(inst, str):
            self._string(inst, sch, ptr, ctx, out)
        elif isinstance(inst, (int, float)) and not isinstance(inst, bool):
            if "minimum" in sch and inst < sch["minimum"]:
                out.append((ptr, "schema-minimum"))
            elif "maximum" in sch and inst > sch["maximum"]:
                out.append((ptr, "schema-maximum"))
        elif isinstance(inst, list):
            if "minItems" in sch and len(inst) < sch["minItems"]:
                out.append((ptr, "schema-min-items"))
            if "maxItems" in sch and len(inst) > sch["maxItems"]:
                out.append((ptr, "schema-max-items"))
                return
            if sch.get("uniqueItems"):
                seen = set()
                from .jsonio import canonical
                for x in inst:
                    c = canonical(x)
                    if c in seen:
                        out.append((ptr, "schema-unique-items"))
                        break
                    seen.add(c)
            if isinstance(sch.get("items"), dict):
                for i, x in enumerate(inst):
                    self._v(x, sch["items"], fname, ptr_join(ptr, i), ctx, out)
        elif isinstance(inst, dict):
            self._object(inst, sch, fname, ptr, ctx, out)

    def _string(self, inst, sch, ptr, ctx, out):
        # minLength applies to every string, including display strings (code points).
        # maxLength of a display string is the field-level override handed to the
        # display check (which reports display-too-long), so it is not checked here.
        if "minLength" in sch and len(inst) < sch["minLength"]:
            out.append((ptr, "schema-min-length"))
            return
        if "display" not in sch and "maxLength" in sch and len(inst) > sch["maxLength"]:
            out.append((ptr, "schema-max-length"))
            return
        # fullmatch, not match: "$" also matches before a final newline, so
        # match() would accept "s9\n" for "^s[0-9]{1,3}$".
        if "pattern" in sch and not self._pattern(sch["pattern"]).fullmatch(inst):
            out.append((ptr, "schema-pattern"))
            return
        if sch.get("format") == "https-url":
            code = ctx.url(inst)
            if code:
                out.append((ptr, code))
                return
        if "display" in sch:
            code = ctx.display(inst, sch["display"], sch.get("maxLength"))
            if code:
                out.append((ptr, code))

    def _object(self, inst, sch, fname, ptr, ctx, out):
        props = sch.get("properties", {})
        for name in sch.get("required", []):
            if name not in inst:
                out.append((ptr_join(ptr, name), "schema-required"))
        if "minProperties" in sch and len(inst) < sch["minProperties"]:
            out.append((ptr, "schema-min-properties"))
        if "maxProperties" in sch and len(inst) > sch["maxProperties"]:
            out.append((ptr, "schema-max-properties"))
            return
        ap = sch.get("additionalProperties", True)
        pn = sch.get("propertyNames")
        for key, value in inst.items():
            if key in props:
                self._v(value, props[key], fname, ptr_join(ptr, key), ctx, out)
                continue
            if ap is False:
                out.append((ptr, "schema-additional-property"))
                continue
            if isinstance(pn, dict):
                sub = []
                self._v(key, pn, fname, ptr, ctx, sub)
                if sub:
                    out.append((ptr, "schema-property-name"))
                    continue
            if isinstance(ap, dict):
                self._v(value, ap, fname, ptr_join(ptr, key), ctx, out)
