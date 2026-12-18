"""GRAPHE-01 evaluator: expressions, statements and the bounded local budget."""
from __future__ import annotations

import copy
import math
import time

from .errors import GrapheError
from .grammar import is_entity_reference, parse_pointer, resolve_pointer

DEFAULT_TIMEOUT_SECONDS = 5.0
DEFAULT_MAX_NODES = 1000
DEFAULT_MAX_OPERATIONS = 32
DEFAULT_MAX_BINDINGS = 256
DEFAULT_MAX_LOOP_ITEMS = 100


class _Missing:
    def __repr__(self):
        return "<missing>"


MISSING = _Missing()


class ReturnSignal(Exception):
    def __init__(self, value):
        self.value = value


class Budget:
    """Local execution budget; shared by nested local Graphe calls."""

    def __init__(self, limits):
        self.limits = limits
        self.max_nodes = int(limits.get("maxNodes", DEFAULT_MAX_NODES))
        self.max_operations = int(limits.get("maxOperations", DEFAULT_MAX_OPERATIONS))
        self.max_bindings = int(limits.get("maxBindings", DEFAULT_MAX_BINDINGS))
        self.max_loop_items = int(limits.get("maxLoopItems", DEFAULT_MAX_LOOP_ITEMS))
        timeout = float(limits.get("timeoutSeconds", DEFAULT_TIMEOUT_SECONDS))
        self.deadline = time.monotonic() + timeout
        self.nodes = 0
        self.operations = 0
        self.bindings = 0
        self.local_ops = 0
        self.remote_ops = 0

    def check_time(self, location=None):
        if time.monotonic() > self.deadline:
            raise GrapheError("GRAPHE_LIMIT", "execution deadline exceeded", location=location)

    def tick_node(self, location=None, count=1):
        self.check_time(location)
        self.nodes += count
        if self.nodes > self.max_nodes:
            raise GrapheError("GRAPHE_LIMIT",
                              "evaluated nodes exceed %d" % self.max_nodes, location=location)

    def tick_operation(self, location=None):
        self.check_time(location)
        self.operations += 1
        if self.operations > self.max_operations:
            raise GrapheError("GRAPHE_LIMIT",
                              "dispatched operations exceed %d" % self.max_operations,
                              location=location)

    def tick_binding(self, location=None):
        self.bindings += 1
        if self.bindings > self.max_bindings:
            raise GrapheError("GRAPHE_LIMIT",
                              "bindings exceed %d" % self.max_bindings, location=location)

    def check_loop_items(self, count, location=None):
        if count > self.max_loop_items:
            raise GrapheError("GRAPHE_LIMIT",
                              "collection exceeds %d items" % self.max_loop_items, location=location)


def json_equal(a, b):
    """Structural JSON equality with no type coercion (bool is not a number)."""
    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool) and a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return math.isfinite(a) and math.isfinite(b) and a == b
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, str) or isinstance(b, str):
        return isinstance(a, str) and isinstance(b, str) and a == b
    if isinstance(a, list) or isinstance(b, list):
        if not isinstance(a, list) or not isinstance(b, list) or len(a) != len(b):
            return False
        return all(json_equal(x, y) for x, y in zip(a, b))
    if isinstance(a, dict) or isinstance(b, dict):
        if not isinstance(a, dict) or not isinstance(b, dict) or set(a) != set(b):
            return False
        return all(json_equal(a[k], b[k]) for k in a)
    return False


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def type_name(value):
    """JSON type name for typeOf; booleans are not numbers."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, str):
        return "string"
    if isinstance(value, (int, float)) and math.isfinite(value):
        return "number"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    raise GrapheError("GRAPHE_TYPE", "unsupported value type")


class Evaluator:
    def __init__(self, session, instructions):
        self.session = session
        self.budget = session.budget
        self.instructions = instructions
        self.scopes = [{}]

    # ------------------------------------------------------------------ helpers
    def _tick(self, location):
        self.budget.tick_node(location)

    def _need(self, value, location, what="value"):
        if value is MISSING:
            raise GrapheError("GRAPHE_MISSING", "missing %s" % what, location=location)
        return value

    def _visible(self):
        merged = {}
        for scope in self.scopes:
            merged.update(scope)
        return merged

    def _bind(self, name, value, location):
        if name in self._visible():
            raise GrapheError("GRAPHE_INVALID", "variable %s is already bound" % name,
                              location=location)
        self.session.check_value(value, location)
        self.budget.tick_binding(location)
        self.scopes[-1][name] = value

    def _walk_scalars(self, value, path, out, location, depth, max_depth):
        self._tick(location)
        if depth > max_depth:
            raise GrapheError("GRAPHE_LIMIT", "walk exceeds depth %d" % max_depth,
                              location=location)
        if isinstance(value, dict):
            for key, child in value.items():
                token = str(key).replace("~", "~0").replace("/", "~1")
                self._walk_scalars(child, path + "/" + token, out, location, depth + 1, max_depth)
            return
        if isinstance(value, list):
            for index, child in enumerate(value):
                self._walk_scalars(child, "%s/%d" % (path, index), out, location,
                                   depth + 1, max_depth)
            return
        out.append({"path": path, "value": copy.deepcopy(value)})
        self.budget.check_loop_items(len(out), location)

    # ------------------------------------------------------------------ run
    def run(self):
        try:
            self._exec_block(self.instructions, "instructions")
        except ReturnSignal as signal:
            return signal.value
        return None

    # ------------------------------------------------------------------ statements
    def _exec_block(self, statements, location):
        for i, statement in enumerate(statements):
            self._exec_statement(statement, "%s[%d]" % (location, i))

    def _exec_statement(self, statement, location):
        self._tick(location)
        op = next(op for op in ("let", "if", "forEach", "patch", "invoke", "create", "return")
                  if op in statement)
        value = statement[op]
        if op == "let":
            self._tick(location + ".let")
            result = self._eval_expr(value["value"], location + ".let.value")
            self._need(result, location + ".let.value")
            self._bind(value["name"], copy.deepcopy(result), location + ".let")
            return
        if op == "if":
            condition = self._eval_expr(statement["if"], location + ".if")
            self._need(condition, location + ".if")
            if type(condition) is not bool:
                raise GrapheError("GRAPHE_TYPE", "if condition must be boolean", location=location + ".if")
            branch_name = "then" if condition else "else"
            branch = statement.get(branch_name)
            if branch is None:
                return
            self.scopes.append({})
            try:
                self._exec_block(branch, location + "." + branch_name)
            finally:
                self.scopes.pop()
            return
        if op == "forEach":
            items = self._eval_expr(value["items"], location + ".forEach.items")
            self._need(items, location + ".forEach.items")
            if not isinstance(items, list):
                raise GrapheError("GRAPHE_TYPE", "forEach items must be an array",
                                  location=location + ".forEach.items")
            self.budget.check_loop_items(len(items), location + ".forEach")
            name = value["as"]
            if name in self._visible():
                raise GrapheError("GRAPHE_INVALID", "variable %s is already bound" % name,
                                  location=location + ".forEach.as")
            for index, item in enumerate(items):
                self._tick("%s.forEach[%d]" % (location, index))
                scope = {name: copy.deepcopy(item)}
                self.budget.tick_binding(location + ".forEach")
                self.scopes.append(scope)
                try:
                    self._exec_block(value["do"], "%s.forEach.do" % location)
                finally:
                    self.scopes.pop()
            return
        if op == "patch":
            self._tick(location + ".patch")
            target = self._need(self._eval_expr(value["target"], location + ".patch.target"),
                                location + ".patch.target", "target")
            document = self._need(self._eval_expr(value["document"], location + ".patch.document"),
                                  location + ".patch.document", "patch document")
            if not isinstance(document, list):
                raise GrapheError("GRAPHE_INVALID", "patch document must be a JSON array",
                                  location=location + ".patch.document")
            result = self.session.delegate_patch(target, document, location + ".patch")
            if "as" in statement:
                self._bind(statement["as"], copy.deepcopy(result), location + ".as")
            return
        if op == "invoke":
            self._tick(location + ".invoke")
            target = self._need(self._eval_expr(value["target"], location + ".invoke.target"),
                                location + ".invoke.target", "target")
            params = self._need(self._eval_expr(value["params"], location + ".invoke.params"),
                                location + ".invoke.params", "params")
            if not isinstance(params, dict):
                raise GrapheError("GRAPHE_TYPE", "invoke params must be an object",
                                  location=location + ".invoke.params")
            result = self.session.delegate_invoke(target, value["hook"],
                                                  copy.deepcopy(params), location + ".invoke")
            if "as" in statement:
                self._bind(statement["as"], copy.deepcopy(result), location + ".as")
            return
        if op == "create":
            self._tick(location + ".create")
            payload = self._need(self._eval_expr(value["object"], location + ".create.object"),
                                 location + ".create.object", "create object")
            if not isinstance(payload, dict):
                raise GrapheError("GRAPHE_TYPE", "create object must be a JSON object",
                                  location=location + ".create.object")
            result = self.session.delegate_create(copy.deepcopy(payload), location + ".create")
            if "as" in statement:
                self._bind(statement["as"], copy.deepcopy(result), location + ".as")
            return
        if op == "return":
            self._tick(location + ".return")
            result = self._need(self._eval_expr(statement["return"], location + ".return"),
                                location + ".return", "return value")
            result = copy.deepcopy(result)
            self.session.check_result(result, location + ".return")
            raise ReturnSignal(result)
        raise GrapheError("GRAPHE_INVALID", "unknown statement", location=location)

    # ------------------------------------------------------------------ expressions
    def _eval_expr(self, expr, location):
        self._tick(location)
        if expr is None or isinstance(expr, (str, bool)):
            return copy.deepcopy(expr)
        if isinstance(expr, (int, float)) and not isinstance(expr, bool):
            return expr
        if isinstance(expr, list):
            raise GrapheError("GRAPHE_INVALID",
                              "raw array in expression position", location=location)
        if not isinstance(expr, dict) or len(expr) != 1:
            raise GrapheError("GRAPHE_INVALID", "invalid expression", location=location)
        op, value = next(iter(expr.items()))
        loc = "%s.%s" % (location, op)
        if op == "literal":
            return copy.deepcopy(value)
        if op == "object":
            out = {}
            for key, item in value.items():
                result = self._need(self._eval_expr(item, "%s.%s" % (loc, key)),
                                    "%s.%s" % (loc, key), "object field")
                out[key] = result
            return out
        if op == "array":
            out = []
            for i, item in enumerate(value):
                result = self._need(self._eval_expr(item, "%s[%d]" % (loc, i)),
                                    "%s[%d]" % (loc, i), "array element")
                out.append(result)
            return out
        if op == "ref":
            root = value["root"]
            tokens = parse_pointer(value["path"], loc + ".path")
            if root == "self":
                base = self.session.public_self
            elif root == "event":
                base = self.session.event
            elif root == "caller":
                base = self.session.caller
            elif root == "vars":
                base = self._visible()
            elif root == "binding":
                base = self.session.binding_view
            else:
                raise GrapheError("GRAPHE_INVALID", "unknown ref root", location=loc)
            found, selected = resolve_pointer(base, tokens)
            if not found:
                return MISSING
            return copy.deepcopy(selected)
        if op == "get":
            target = self._need(self._eval_expr(value["target"], loc + ".target"),
                                loc + ".target", "target")
            result = self.session.delegate_get(target, loc)
            if "path" in value:
                tokens = parse_pointer(value["path"], loc + ".path")
                found, selected = resolve_pointer(result, tokens)
                if not found:
                    return MISSING
                return copy.deepcopy(selected)
            return copy.deepcopy(result)
        if op == "query":
            qtype = value.get("type")
            if isinstance(qtype, dict):
                qtype = self._need(self._eval_expr(qtype, loc + ".type"), loc + ".type",
                                   "query type")
                if not isinstance(qtype, str):
                    raise GrapheError("GRAPHE_TYPE", "query type must evaluate to a string",
                                      location=loc + ".type")
            result = self.session.delegate_query(qtype, loc)
            return copy.deepcopy(result)
        if op == "flatMap":
            items = self._need(self._eval_expr(value["items"], loc + ".items"),
                               loc + ".items", "flatMap items")
            if not isinstance(items, list):
                raise GrapheError("GRAPHE_TYPE", "flatMap items must be an array",
                                  location=loc + ".items")
            self.budget.check_loop_items(len(items), loc)
            name = value["as"]
            if name in self._visible():
                raise GrapheError("GRAPHE_INVALID", "variable %s is already bound" % name,
                                  location=loc + ".as")
            out = []
            for index, item in enumerate(items):
                self._tick("%s.flatMap[%d]" % (location, index))
                self.budget.tick_binding(loc)
                self.scopes.append({name: copy.deepcopy(item)})
                try:
                    result = self._need(self._eval_expr(value["value"], "%s.value" % loc),
                                        "%s.value" % loc, "flatMap value")
                finally:
                    self.scopes.pop()
                if not isinstance(result, list):
                    raise GrapheError("GRAPHE_TYPE", "flatMap value must be an array",
                                      location="%s.value" % loc)
                out.extend(copy.deepcopy(result))
                self.budget.check_loop_items(len(out), loc)
            self.session.check_value(out, loc)
            return out
        if op == "concat":
            out = []
            for index, operand in enumerate(value):
                part = self._need(self._eval_expr(operand, "%s[%d]" % (loc, index)),
                                  "%s[%d]" % (loc, index), "concat operand")
                if not isinstance(part, list):
                    raise GrapheError("GRAPHE_TYPE", "concat operands must be arrays",
                                      location="%s[%d]" % (loc, index))
                out.extend(copy.deepcopy(part))
                self.budget.check_loop_items(len(out), loc)
            self.session.check_value(out, loc)
            return out
        if op == "distinct":
            items = self._need(self._eval_expr(value, loc), loc, "distinct value")
            if not isinstance(items, list):
                raise GrapheError("GRAPHE_TYPE", "distinct requires an array", location=loc)
            self.budget.check_loop_items(len(items), loc)
            out = []
            for item in items:
                if not any(json_equal(item, seen) for seen in out):
                    out.append(copy.deepcopy(item))
            self.session.check_value(out, loc)
            return out
        if op == "any":
            items = self._need(self._eval_expr(value["items"], loc + ".items"),
                               loc + ".items", "any items")
            if not isinstance(items, list):
                raise GrapheError("GRAPHE_TYPE", "any items must be an array",
                                  location=loc + ".items")
            self.budget.check_loop_items(len(items), loc)
            name = value["as"]
            if name in self._visible():
                raise GrapheError("GRAPHE_INVALID", "variable %s is already bound" % name,
                                  location=loc + ".as")
            for index, item in enumerate(items):
                self._tick("%s.any[%d]" % (location, index))
                self.budget.tick_binding(loc)
                self.scopes.append({name: copy.deepcopy(item)})
                try:
                    keep = self._need(self._eval_expr(value["where"], "%s.where" % loc),
                                      "%s.where" % loc, "any where")
                finally:
                    self.scopes.pop()
                if type(keep) is not bool:
                    raise GrapheError("GRAPHE_TYPE", "any where must be boolean",
                                      location="%s.where" % loc)
                if keep:
                    return True
            return False
        if op == "walk":
            root = self._need(self._eval_expr(value, loc), loc, "walk value")
            out = []
            max_depth = self.session.limits.get("maxDepth", 32)
            self._walk_scalars(root, "", out, loc, 0, max_depth)
            self.session.check_value(out, loc)
            return out
        if op == "isReference":
            item = self._need(self._eval_expr(value, loc), loc, "isReference value")
            return is_entity_reference(item)
        if op == "invoke":
            target = self._need(self._eval_expr(value["target"], loc + ".target"),
                                loc + ".target", "invoke target")
            params = self._need(self._eval_expr(value["params"], loc + ".params"),
                                loc + ".params", "invoke params")
            result = self.session.delegate_invoke(target, value["hook"], params, loc)
            return copy.deepcopy(result)
        if op == "filter":
            items = self._need(self._eval_expr(value["items"], loc + ".items"),
                               loc + ".items", "filter items")
            if not isinstance(items, list):
                raise GrapheError("GRAPHE_TYPE", "filter items must be an array",
                                  location=loc + ".items")
            self.budget.check_loop_items(len(items), loc)
            name = value["as"]
            if name in self._visible():
                raise GrapheError("GRAPHE_INVALID", "variable %s is already bound" % name,
                                  location=loc + ".as")
            out = []
            for index, item in enumerate(items):
                self._tick("%s.filter[%d]" % (location, index))
                self.budget.tick_binding(loc)
                self.scopes.append({name: copy.deepcopy(item)})
                try:
                    keep = self._need(self._eval_expr(value["where"], "%s.where" % loc),
                                      "%s.where" % loc, "filter where")
                finally:
                    self.scopes.pop()
                if type(keep) is not bool:
                    raise GrapheError("GRAPHE_TYPE", "filter where must be boolean",
                                      location="%s.where" % loc)
                if keep:
                    out.append(copy.deepcopy(item))
            self.session.check_value(out, loc)
            return out
        if op == "entries":
            obj = self._need(self._eval_expr(value, loc), loc, "entries value")
            if not isinstance(obj, dict):
                raise GrapheError("GRAPHE_TYPE", "entries requires an object", location=loc)
            out = [{"key": key, "value": copy.deepcopy(item)} for key, item in obj.items()]
            self.session.check_value(out, loc)
            return out
        if op == "typeOf":
            item = self._need(self._eval_expr(value, loc), loc, "typeOf value")
            return type_name(item)
        if op == "member":
            needle = self._need(self._eval_expr(value["value"], loc + ".value"),
                                loc + ".value", "member value")
            items = self._need(self._eval_expr(value["items"], loc + ".items"),
                               loc + ".items", "member items")
            if not isinstance(items, list):
                raise GrapheError("GRAPHE_TYPE", "member items must be an array",
                                  location=loc + ".items")
            self.budget.check_loop_items(len(items), loc)
            return any(json_equal(needle, item) for item in items)
        if op == "not":
            flag = self._need(self._eval_expr(value, loc), loc, "not value")
            if type(flag) is not bool:
                raise GrapheError("GRAPHE_TYPE", "not requires a boolean", location=loc)
            return not flag
        if op == "contains":
            text = self._need(self._eval_expr(value["text"], loc + ".text"), loc + ".text",
                              "contains text")
            needle = self._need(self._eval_expr(value["value"], loc + ".value"), loc + ".value",
                                "contains value")
            if not isinstance(text, str) or not isinstance(needle, str):
                raise GrapheError("GRAPHE_TYPE", "contains requires string text and value",
                                  location=loc)
            if value.get("ignoreCase", False):
                return needle.casefold() in text.casefold()
            return needle in text
        if op == "count":
            items = self._need(self._eval_expr(value, loc), loc, "count value")
            if not isinstance(items, list):
                raise GrapheError("GRAPHE_TYPE", "count requires an array", location=loc)
            return len(items)
        if op == "now":
            return self.session.now_iso
        if op == "map":
            items = self._need(self._eval_expr(value["items"], loc + ".items"),
                               loc + ".items", "map items")
            if not isinstance(items, list):
                raise GrapheError("GRAPHE_TYPE", "map items must be an array",
                                  location=loc + ".items")
            self.budget.check_loop_items(len(items), loc)
            name = value["as"]
            if name in self._visible():
                raise GrapheError("GRAPHE_INVALID", "variable %s is already bound" % name,
                                  location=loc + ".as")
            out = []
            for index, item in enumerate(items):
                self._tick("%s.map[%d]" % (location, index))
                self.budget.tick_binding(loc)
                self.scopes.append({name: copy.deepcopy(item)})
                try:
                    result = self._need(self._eval_expr(value["value"], "%s.value" % loc),
                                        "%s.value" % loc)
                finally:
                    self.scopes.pop()
                out.append(result)
            self.session.check_value(out, loc)
            return out
        if op == "equal":
            left = self._need(self._eval_expr(value[0], loc + "[0]"), loc + "[0]")
            right = self._need(self._eval_expr(value[1], loc + "[1]"), loc + "[1]")
            return json_equal(left, right)
        if op in ("greaterThan", "lessThan"):
            left = self._need(self._eval_expr(value[0], loc + "[0]"), loc + "[0]")
            right = self._need(self._eval_expr(value[1], loc + "[1]"), loc + "[1]")
            if not _is_number(left) or not _is_number(right):
                raise GrapheError("GRAPHE_TYPE", "%s requires finite numbers" % op, location=loc)
            return left > right if op == "greaterThan" else left < right
        if op == "exists":
            result = self._eval_expr(value, loc)
            return result is not MISSING
        raise GrapheError("GRAPHE_INVALID", "unknown expression operator", location=location)
