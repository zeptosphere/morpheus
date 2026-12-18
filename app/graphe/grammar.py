"""GRAPHE-01 grammar validation and JSON helpers.

The native representation is JSON.  Validation is static over the whole instruction
tree, including branches that may not be chosen at run time, and happens before any
instruction executes.
"""
from __future__ import annotations

import copy
import json
import math
import re

from .errors import GrapheError

SUPPORTED_LANGUAGE = "graphe/0.1"
STATEMENT_OPS = ("let", "if", "forEach", "patch", "invoke", "create", "return")
EXPRESSION_OPS = ("literal", "object", "array", "ref", "get", "query", "map", "flatMap",
                  "filter", "any", "walk", "isReference", "invoke", "contains", "count", "now",
                  "concat", "distinct", "entries", "typeOf", "member", "not", "equal",
                  "greaterThan", "lessThan", "exists")
REF_ROOTS = ("self", "caller", "event", "vars", "binding")
MAX_SAFE_INT = (1 << 53) - 1
IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")
HOOK_RE = re.compile(r"^[A-Za-z0-9_.-]{1,128}$")
QUERY_TYPE_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,128}$")
# Syntactic canonical entity-reference shapes: colon-qualified URN identifiers and
# Morpheus slug paths (the same lower-case segment rule as slug validation).
URN_REF_RE = re.compile(r"^urn:[A-Za-z0-9][A-Za-z0-9._-]*(?::[A-Za-z0-9][A-Za-z0-9._-]*)+$")
PATH_REF_RE = re.compile(r"^[a-z0-9](?:[a-z0-9_-]*[a-z0-9])?(?:/[a-z0-9](?:[a-z0-9_-]*[a-z0-9])?)+$")


def is_entity_reference(value):
    """Syntactic canonical entity-reference test; never resolves or fetches."""
    if not isinstance(value, str) or "://" in value:
        return False
    return bool(URN_REF_RE.match(value) or PATH_REF_RE.match(value))

DEFAULT_LIMITS = {
    "maxBehaviourBytes": 128 * 1024,
    "maxDepth": 32,
    "maxNodes": 1000,
    "maxLoopItems": 100,
    "maxOperations": 32,
    "maxResultBytes": 64 * 1024,
    "timeoutSeconds": 5.0,
    "maxBindings": 256,
    "maxEventBytes": 64 * 1024,
    "maxOperationBytes": 64 * 1024,
    "maxValueBytes": 64 * 1024,
    "maxQueryResults": 100,
}


def json_size(value):
    """Serialized UTF-8 byte size, rejecting non-JSON numeric values."""
    try:
        text = json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    except (TypeError, ValueError) as exc:
        raise GrapheError("GRAPHE_TYPE", "value is not JSON-serializable: %s" % exc)
    return len(text.encode("utf-8"))


def parse_pointer(pointer, location=None, code="GRAPHE_INVALID"):
    """RFC 6901 JSON Pointer -> tuple of decoded tokens."""
    if not isinstance(pointer, str):
        raise GrapheError(code, "JSON Pointer must be a string", location=location)
    if pointer == "":
        return []
    if not pointer.startswith("/"):
        raise GrapheError(code, "JSON Pointer must be empty or start with '/'", location=location)
    tokens = []
    for raw in pointer.split("/")[1:]:
        out = []
        i = 0
        while i < len(raw):
            ch = raw[i]
            if ch == "~":
                if i + 1 >= len(raw) or raw[i + 1] not in "01":
                    raise GrapheError(code, "malformed JSON Pointer escape", location=location)
                out.append("~" if raw[i + 1] == "0" else "/")
                i += 2
            else:
                out.append(ch)
                i += 1
        tokens.append("".join(out))
    return tuple(tokens)


def resolve_pointer(document, tokens):
    """Return (found, value).  Missing is distinct from a present JSON null."""
    current = document
    for token in tokens:
        if isinstance(current, dict):
            if token not in current:
                return False, None
            current = current[token]
        elif isinstance(current, list):
            if not token.isdigit() or (len(token) > 1 and token[0] == "0"):
                return False, None
            index = int(token)
            if index < 0 or index >= len(current):
                return False, None
            current = current[index]
        else:
            return False, None
    return True, current


def is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def check_json_value(value, limits, location="value", depth=0):
    """Validate a JSON value: finite numbers, safe integers, bounded nesting."""
    max_depth = limits.get("maxDepth", DEFAULT_LIMITS["maxDepth"])
    if depth > max_depth:
        raise GrapheError("GRAPHE_LIMIT", "JSON nesting exceeds %d" % max_depth, location=location)
    if value is None or isinstance(value, (str, bool)):
        return
    if isinstance(value, int):
        if abs(value) > MAX_SAFE_INT:
            raise GrapheError("GRAPHE_INVALID", "integer outside the interoperable safe range",
                              location=location)
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise GrapheError("GRAPHE_INVALID", "non-finite number", location=location)
        return
    if isinstance(value, list):
        for i, item in enumerate(value):
            check_json_value(item, limits, "%s[%d]" % (location, i), depth + 1)
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise GrapheError("GRAPHE_INVALID", "object keys must be strings", location=location)
            check_json_value(item, limits, "%s.%s" % (location, key), depth + 1)
        return
    raise GrapheError("GRAPHE_INVALID", "unsupported JSON value", location=location)


class GrammarValidator:
    """Validate a behaviour's instruction tree against the supported grammar."""

    def __init__(self, limits):
        self.limits = limits
        self.nodes = 0
        self.max_nodes = int(limits.get("maxNodes", DEFAULT_LIMITS["maxNodes"]))
        self.max_depth = int(limits.get("maxDepth", DEFAULT_LIMITS["maxDepth"]))

    def validate_instructions(self, instructions):
        self.nodes = 0
        if not isinstance(instructions, list):
            raise GrapheError("GRAPHE_INVALID", "instructions must be an array", location="instructions")
        self._statements(instructions, 1, "instructions")
        return self.nodes

    def _tick(self, location):
        self.nodes += 1
        if self.nodes > self.max_nodes:
            raise GrapheError("GRAPHE_LIMIT", "instruction tree exceeds %d nodes" % self.max_nodes,
                              location=location)

    def _depth(self, depth, location):
        if depth > self.max_depth:
            raise GrapheError("GRAPHE_LIMIT", "instruction depth exceeds %d" % self.max_depth,
                              location=location)

    # ------------------------------------------------------------------ statements
    def _statements(self, statements, depth, location):
        self._depth(depth, location)
        if not isinstance(statements, list):
            raise GrapheError("GRAPHE_INVALID", "statements must be an array", location=location)
        for i, statement in enumerate(statements):
            self._statement(statement, depth + 1, "%s[%d]" % (location, i))

    def _statement(self, statement, depth, location):
        self._tick(location)
        self._depth(depth, location)
        if not isinstance(statement, dict):
            raise GrapheError("GRAPHE_INVALID", "statement must be an object", location=location)
        present = [op for op in STATEMENT_OPS if op in statement]
        if len(present) != 1:
            raise GrapheError("GRAPHE_INVALID",
                              "statement must have exactly one statement operator", location=location)
        op = present[0]
        allowed_keys = {
            "let": {"let"},
            "if": {"if", "then", "else"},
            "forEach": {"forEach"},
            "patch": {"patch", "as"},
            "invoke": {"invoke", "as"},
            "create": {"create", "as"},
            "return": {"return"},
        }[op]
        unknown = set(statement) - allowed_keys
        if unknown:
            raise GrapheError("GRAPHE_INVALID", "unknown key in %s statement: %s"
                              % (op, sorted(unknown)[0]), location=location)
        value = statement[op]
        if op == "let":
            if not isinstance(value, dict) or set(value) != {"name", "value"}:
                raise GrapheError("GRAPHE_INVALID", "let requires exactly name and value",
                                  location=location + ".let")
            self._identifier(value["name"], location + ".let.name")
            self._expr(value["value"], depth + 1, location + ".let.value")
        elif op == "if":
            self._expr(statement["if"], depth + 1, location + ".if")
            if "then" not in statement:
                raise GrapheError("GRAPHE_INVALID", "if requires a then branch", location=location + ".if")
            self._statements(statement["then"], depth + 1, location + ".then")
            if "else" in statement:
                self._statements(statement["else"], depth + 1, location + ".else")
        elif op == "forEach":
            if not isinstance(value, dict) or set(value) != {"items", "as", "do"}:
                raise GrapheError("GRAPHE_INVALID", "forEach requires exactly items, as and do",
                                  location=location + ".forEach")
            self._expr(value["items"], depth + 1, location + ".forEach.items")
            self._identifier(value["as"], location + ".forEach.as")
            self._statements(value["do"], depth + 1, location + ".forEach.do")
        elif op == "patch":
            if not isinstance(value, dict) or set(value) != {"target", "document"}:
                raise GrapheError("GRAPHE_INVALID", "patch requires exactly target and document",
                                  location=location + ".patch")
            self._expr(value["target"], depth + 1, location + ".patch.target")
            self._expr(value["document"], depth + 1, location + ".patch.document")
            if "as" in statement:
                self._identifier(statement["as"], location + ".as")
        elif op == "invoke":
            if not isinstance(value, dict) or set(value) != {"target", "hook", "params"}:
                raise GrapheError("GRAPHE_INVALID",
                                  "invoke requires exactly target, hook and params",
                                  location=location + ".invoke")
            self._expr(value["target"], depth + 1, location + ".invoke.target")
            hook = value["hook"]
            if not isinstance(hook, str) or not HOOK_RE.match(hook):
                raise GrapheError("GRAPHE_INVALID", "invoke hook must be a simple hook name",
                                  location=location + ".invoke.hook")
            self._expr(value["params"], depth + 1, location + ".invoke.params")
            if "as" in statement:
                self._identifier(statement["as"], location + ".as")
        elif op == "create":
            if not isinstance(value, dict) or set(value) != {"object"}:
                raise GrapheError("GRAPHE_INVALID", "create requires exactly an object expression",
                                  location=location + ".create")
            self._expr(value["object"], depth + 1, location + ".create.object")
            if "as" in statement:
                self._identifier(statement["as"], location + ".as")
        elif op == "return":
            self._expr(statement["return"], depth + 1, location + ".return")

    def _identifier(self, name, location):
        if not isinstance(name, str) or not IDENT_RE.match(name):
            raise GrapheError("GRAPHE_INVALID", "invalid variable name", location=location)

    # ------------------------------------------------------------------ expressions
    def _expr(self, expr, depth, location):
        self._tick(location)
        self._depth(depth, location)
        # JSON literals
        if expr is None or isinstance(expr, (str, bool)):
            return
        if isinstance(expr, (int, float)) and not isinstance(expr, bool):
            check_json_value(expr, self.limits, location)
            return
        if isinstance(expr, list):
            raise GrapheError("GRAPHE_INVALID",
                              "raw array in expression position; use {\"array\": [...]} or {\"literal\": ...}",
                              location=location)
        if not isinstance(expr, dict):
            raise GrapheError("GRAPHE_INVALID", "invalid expression", location=location)
        if len(expr) != 1:
            raise GrapheError("GRAPHE_INVALID",
                              "expression object must have exactly one operator", location=location)
        op, value = next(iter(expr.items()))
        if op not in EXPRESSION_OPS:
            raise GrapheError("GRAPHE_INVALID", "unknown expression operator: %s" % op,
                              location=location)
        loc = "%s.%s" % (location, op)
        if op == "literal":
            check_json_value(value, self.limits, loc, depth)
        elif op == "object":
            if not isinstance(value, dict):
                raise GrapheError("GRAPHE_INVALID", "object constructor requires an object",
                                  location=loc)
            for key, item in value.items():
                if not isinstance(key, str):
                    raise GrapheError("GRAPHE_INVALID", "object keys must be strings", location=loc)
                self._expr(item, depth + 1, "%s.%s" % (loc, key))
        elif op == "array":
            if not isinstance(value, list):
                raise GrapheError("GRAPHE_INVALID", "array constructor requires an array",
                                  location=loc)
            for i, item in enumerate(value):
                self._expr(item, depth + 1, "%s[%d]" % (loc, i))
        elif op == "ref":
            if not isinstance(value, dict) or set(value) != {"root", "path"}:
                raise GrapheError("GRAPHE_INVALID", "ref requires exactly root and path", location=loc)
            if value["root"] not in REF_ROOTS:
                raise GrapheError("GRAPHE_INVALID", "unknown ref root", location=loc + ".root")
            parse_pointer(value["path"], loc + ".path")
        elif op == "get":
            if not isinstance(value, dict) or "target" not in value \
                    or set(value) - {"target", "path"}:
                raise GrapheError("GRAPHE_INVALID", "get requires target and optional path",
                                  location=loc)
            self._expr(value["target"], depth + 1, loc + ".target")
            if "path" in value:
                parse_pointer(value["path"], loc + ".path")
        elif op in ("equal", "greaterThan", "lessThan"):
            if not isinstance(value, list) or len(value) != 2:
                raise GrapheError("GRAPHE_INVALID", "%s requires exactly two operands" % op,
                                  location=loc)
            self._expr(value[0], depth + 1, loc + "[0]")
            self._expr(value[1], depth + 1, loc + "[1]")
        elif op == "exists":
            self._expr(value, depth + 1, loc)
        elif op == "query":
            if not isinstance(value, dict) or set(value) - {"type"}:
                raise GrapheError("GRAPHE_INVALID",
                                  "query takes an optional type only", location=loc)
            if "type" in value:
                qtype = value["type"]
                if isinstance(qtype, str):
                    if not QUERY_TYPE_RE.match(qtype):
                        raise GrapheError("GRAPHE_INVALID", "query type must be a simple type name",
                                          location=loc + ".type")
                elif isinstance(qtype, dict):
                    self._expr(qtype, depth + 1, loc + ".type")
                else:
                    raise GrapheError("GRAPHE_INVALID", "query type must be a string or expression",
                                      location=loc + ".type")
        elif op == "map":
            if not isinstance(value, dict) or set(value) != {"items", "as", "value"}:
                raise GrapheError("GRAPHE_INVALID", "map requires exactly items, as and value",
                                  location=loc)
            self._expr(value["items"], depth + 1, loc + ".items")
            self._identifier(value["as"], loc + ".as")
            self._expr(value["value"], depth + 1, loc + ".value")
        elif op == "flatMap":
            if not isinstance(value, dict) or set(value) != {"items", "as", "value"}:
                raise GrapheError("GRAPHE_INVALID", "flatMap requires exactly items, as and value",
                                  location=loc)
            self._expr(value["items"], depth + 1, loc + ".items")
            self._identifier(value["as"], loc + ".as")
            self._expr(value["value"], depth + 1, loc + ".value")
        elif op == "concat":
            if not isinstance(value, list) or len(value) < 2:
                raise GrapheError("GRAPHE_INVALID", "concat requires at least two array expressions",
                                  location=loc)
            for i, item in enumerate(value):
                self._expr(item, depth + 1, "%s[%d]" % (loc, i))
        elif op == "distinct":
            self._expr(value, depth + 1, loc)
        elif op == "filter":
            if not isinstance(value, dict) or set(value) != {"items", "as", "where"}:
                raise GrapheError("GRAPHE_INVALID", "filter requires exactly items, as and where",
                                  location=loc)
            self._expr(value["items"], depth + 1, loc + ".items")
            self._identifier(value["as"], loc + ".as")
            self._expr(value["where"], depth + 1, loc + ".where")
        elif op == "any":
            if not isinstance(value, dict) or set(value) != {"items", "as", "where"}:
                raise GrapheError("GRAPHE_INVALID", "any requires exactly items, as and where",
                                  location=loc)
            self._expr(value["items"], depth + 1, loc + ".items")
            self._identifier(value["as"], loc + ".as")
            self._expr(value["where"], depth + 1, loc + ".where")
        elif op == "walk":
            self._expr(value, depth + 1, loc)
        elif op == "isReference":
            self._expr(value, depth + 1, loc)
        elif op == "invoke":
            if not isinstance(value, dict) or set(value) != {"target", "hook", "params"}:
                raise GrapheError("GRAPHE_INVALID",
                                  "invoke expression requires exactly target, hook and params",
                                  location=loc)
            self._expr(value["target"], depth + 1, loc + ".target")
            hook = value["hook"]
            if not isinstance(hook, str) or not HOOK_RE.match(hook):
                raise GrapheError("GRAPHE_INVALID", "invoke hook must be a simple hook name",
                                  location=loc + ".hook")
            self._expr(value["params"], depth + 1, loc + ".params")
        elif op == "member":
            if not isinstance(value, dict) or set(value) != {"value", "items"}:
                raise GrapheError("GRAPHE_INVALID", "member requires exactly value and items",
                                  location=loc)
            self._expr(value["value"], depth + 1, loc + ".value")
            self._expr(value["items"], depth + 1, loc + ".items")
        elif op == "entries":
            self._expr(value, depth + 1, loc)
        elif op == "typeOf":
            self._expr(value, depth + 1, loc)
        elif op == "not":
            self._expr(value, depth + 1, loc)
        elif op == "contains":
            if not isinstance(value, dict) or not {"text", "value"} <= set(value) \
                    or set(value) - {"text", "value", "ignoreCase"}:
                raise GrapheError("GRAPHE_INVALID",
                                  "contains requires text, value and optional ignoreCase",
                                  location=loc)
            self._expr(value["text"], depth + 1, loc + ".text")
            self._expr(value["value"], depth + 1, loc + ".value")
            if "ignoreCase" in value and not isinstance(value["ignoreCase"], bool):
                raise GrapheError("GRAPHE_INVALID", "contains.ignoreCase must be boolean",
                                  location=loc + ".ignoreCase")
        elif op == "count":
            self._expr(value, depth + 1, loc)
        elif op == "now":
            if not isinstance(value, dict) or value:
                raise GrapheError("GRAPHE_INVALID", "now takes an empty object", location=loc)


def validate_behaviour_payload(payload, limits):
    """Validate the public `graphe` payload and return the static node count."""
    if not isinstance(payload, dict) or set(payload) != {"language", "instructions"}:
        raise GrapheError("GRAPHE_INVALID",
                          "graphe payload requires exactly language and instructions",
                          location="graphe")
    if payload.get("language") != SUPPORTED_LANGUAGE:
        raise GrapheError("GRAPHE_UNSUPPORTED", "unsupported graphe language",
                          location="graphe.language")
    size = json_size(payload)
    limit = int(limits.get("maxBehaviourBytes", DEFAULT_LIMITS["maxBehaviourBytes"]))
    if size > limit:
        raise GrapheError("GRAPHE_LIMIT", "behaviour payload exceeds %d bytes" % limit,
                          location="graphe")
    validator = GrammarValidator(limits)
    validator.validate_instructions(payload.get("instructions"))
    return validator.nodes


def pinned_copy(value):
    return copy.deepcopy(value)
