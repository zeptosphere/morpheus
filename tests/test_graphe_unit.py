"""GRAPHE-01 unit tests: grammar validation, evaluator semantics and policy checks."""
import copy
import math

import pytest

from app.graphe.errors import GrapheError
from app.graphe.evaluator import Budget, Evaluator, MISSING, json_equal
from app.graphe.grammar import (DEFAULT_LIMITS, GrammarValidator, json_size,
                                validate_behaviour_payload)
from app.graphe.policy import (check_patch_document, check_operation, check_query,
                               validate_create_payload)
from app.graphe.runtime import GrapheRuntime, UnsignedOperatorApprovedVerifier

LIMITS = dict(DEFAULT_LIMITS)


def _validate(instructions, limits=None):
    validate_behaviour_payload({"language": "graphe/0.1", "instructions": instructions},
                               dict(limits or LIMITS))


class FakeSession:
    def __init__(self, limits=None, public_self=None, event=None, caller=None,
                 get_result=None, get_error=None, query_result=None, query_error=None):
        self.limits = dict(limits or LIMITS)
        self.budget = Budget(self.limits)
        self.public_self = public_self or {}
        self.event = event or {}
        self.caller = caller or {"principal": "operator", "inbound": False}
        self.get_result = get_result
        self.get_error = get_error
        self.query_result = query_result if query_result is not None else []
        self.query_error = query_error
        self.now_iso = "2026-12-18T16:00:00Z"
        self.binding_view = {"principal": "graphe", "operations": ["invoke"],
                             "targets": ["urn:uuid:t1", "urn:uuid:t2"],
                             "hooks": ["describe"], "queryTypes": ["*"], "revision": 1}
        self.calls = []

    def check_value(self, value, location=None, max_bytes=None):
        cap = max_bytes or self.limits["maxValueBytes"]
        if json_size(value) > cap:
            raise GrapheError("GRAPHE_LIMIT", "value too large", location=location)

    def check_result(self, value, location=None):
        self.check_value(value, location, max_bytes=self.limits["maxResultBytes"])

    def delegate_get(self, target, location):
        self.calls.append(("get", target))
        if self.get_error:
            raise self.get_error
        self.budget.tick_operation(location)
        return copy.deepcopy(self.get_result if self.get_result is not None else {})

    def delegate_query(self, query_type, location):
        self.calls.append(("query", query_type))
        if self.query_error:
            raise self.query_error
        self.budget.tick_operation(location)
        return copy.deepcopy(self.query_result)

    def delegate_patch(self, target, document, location):
        self.calls.append(("patch", target, document))
        self.budget.tick_operation(location)
        return {"@id": target, "version": 2}

    def delegate_invoke(self, target, hook, params, location):
        self.calls.append(("invoke", target, hook, params))
        self.budget.tick_operation(location)
        return {"ok": True}

    def delegate_create(self, payload, location):
        self.calls.append(("create", payload))
        self.budget.tick_operation(location)
        return {"@id": "urn:uuid:new", "version": 1}


def _run(instructions, **session_kw):
    _validate(instructions)
    session = FakeSession(**session_kw)
    return Evaluator(session, instructions).run(), session


def _expr(expr, **session_kw):
    result, session = _run([{"return": expr}], **session_kw)
    return result, session


# ---------------------------------------------------------------------- grammar
def test_grammar_accepts_full_language_shape():
    instructions = [
        {"let": {"name": "x", "value": {"literal": {"a": [1, 2, None]}}}},
        {"if": {"equal": [{"ref": {"root": "vars", "path": "/x"}}, {"ref": {"root": "vars", "path": "/x"}}]},
         "then": [{"return": {"array": [True, False, "s", 1, 1.5]}}]},
    ]
    _validate(instructions)


@pytest.mark.parametrize("instructions, code", [
    ([{"bogus": 1}], "GRAPHE_INVALID"),
    ([{"let": {"name": "x", "value": {"nope": 1}}}], "GRAPHE_INVALID"),
    ([{"return": [1, 2]}], "GRAPHE_INVALID"),
    ([{"return": {"just": "raw object"}}], "GRAPHE_INVALID"),
    ([{"invoke": {"target": {"literal": "a"}, "hook": "h"}}], "GRAPHE_INVALID"),
    ([{"if": {"equal": [1, 2]}, "then": [{"return": {"bad": "branch"}}]}], "GRAPHE_INVALID"),
])
def test_grammar_rejects_invalid_even_unchosen_branch(instructions, code):
    with pytest.raises(GrapheError) as exc:
        _validate(instructions)
    assert exc.value.code == code


def test_grammar_rejects_arity_ref_pointer_and_depth():
    cases = [
        [{"return": {"equal": [1]}}],
        [{"return": {"greaterThan": [1, 2, 3]}}],
        [{"return": {"ref": {"root": "self", "path": "no-slash"}}}],
        [{"return": {"ref": {"root": "elsewhere", "path": ""}}}],
        [{"return": {"ref": {"root": "self", "path": "/~2"}}}],
    ]
    for instructions in cases:
        with pytest.raises(GrapheError) as exc:
            _validate(instructions)
    with pytest.raises(GrapheError) as exc:
        _validate([{"return": {"literal": 1}}], limits={**LIMITS, "maxDepth": 2})
    assert exc.value.code == "GRAPHE_LIMIT"


def test_grammar_numeric_and_size_limits():
    for bad in (math.inf, -math.inf, float("nan"), 2 ** 53):
        with pytest.raises(GrapheError) as exc:
            _validate([{"return": {"literal": bad}}])
        assert exc.value.code in ("GRAPHE_INVALID", "GRAPHE_TYPE")
    with pytest.raises(GrapheError) as exc:
        _validate([{"return": {"literal": "x" * 100}}], limits={**LIMITS, "maxBehaviourBytes": 30})
    assert exc.value.code == "GRAPHE_LIMIT"
    with pytest.raises(GrapheError):
        _validate([{"return": {"literal": {str(i): i for i in range(20)}}},
                   {"return": {"literal": 1}}], limits={**LIMITS, "maxNodes": 3})


# ---------------------------------------------------------------------- evaluator
def test_literals_constructors_refs_and_equality():
    result, _ = _expr({"object": {
        "a": 1, "b": True, "c": None,
        "obj": {"literal": {"raw": [1, 2]}},
        "arr": {"array": [1, {"ref": {"root": "event", "path": "/minutes"}}]},
        "self": {"ref": {"root": "self", "path": "/packaging"}},
    }}, event={"minutes": 90}, public_self={"packaging": "urn:uuid:p"})
    assert result == {"a": 1, "b": True, "c": None, "obj": {"raw": [1, 2]},
                      "arr": [1, 90], "self": "urn:uuid:p"}

    assert json_equal(True, 1) is False
    assert json_equal(1, 1.0) is True
    assert json_equal([1, {"a": True}], [1, {"a": True}]) is True
    assert json_equal(None, None) is True
    assert json_equal("1", 1) is False

    result, _ = _expr({"equal": [True, 1]})
    assert result is False
    result, _ = _expr({"equal": [1, 1.0]})
    assert result is True


def test_comparisons_and_exists_null_vs_missing():
    assert _expr({"greaterThan": [3, 2]})[0] is True
    assert _expr({"lessThan": [2, 2]})[0] is False
    for expr in ({"greaterThan": [True, 1]}, {"lessThan": ["2", 1]},
                 {"greaterThan": [{"literal": math.inf}, 1]}):
        with pytest.raises(GrapheError) as exc:
            _expr(expr)
        assert exc.value.code == "GRAPHE_TYPE"

    result, _ = _expr({"exists": {"ref": {"root": "event", "path": "/present"}}},
                      event={"present": None})
    assert result is True
    result, _ = _expr({"exists": {"ref": {"root": "event", "path": "/missing"}}}, event={})
    assert result is False
    with pytest.raises(GrapheError) as exc:
        _expr({"ref": {"root": "event", "path": "/missing"}}, event={})
    assert exc.value.code == "GRAPHE_MISSING"


def test_get_path_selection_and_denied_get_inside_exists():
    payload = {"@id": "urn:uuid:p", "thresholdMinutes": 60, "flag": False}
    assert _expr({"get": {"target": "urn:uuid:p", "path": "/thresholdMinutes"}},
                 get_result=payload)[0] == 60
    assert _expr({"exists": {"get": {"target": "urn:uuid:p", "path": "/nope"}}},
                 get_result=payload)[0] is False
    denied = GrapheError("GRAPHE_FORBIDDEN", "denied")
    with pytest.raises(GrapheError) as exc:
        _expr({"exists": {"get": {"target": "urn:uuid:p", "path": "/nope"}}},
              get_error=denied)
    assert exc.value.code == "GRAPHE_FORBIDDEN"


def test_let_foreach_if_return_and_lexical_scoping():
    instructions = [
        {"let": {"name": "x", "value": 1}},
        {"if": True, "then": [
            {"let": {"name": "y", "value": {"ref": {"root": "vars", "path": "/x"}}}},
            {"return": {"object": {"x": {"ref": {"root": "vars", "path": "/x"}},
                                    "y": {"ref": {"root": "vars", "path": "/y"}}}}},
        ]},
        {"return": "unreachable"},
    ]
    result, _ = _run(instructions)
    assert result == {"x": 1, "y": 1}

    # Branch bindings disappear, and shadowing is not allowed.
    instructions = [
        {"let": {"name": "x", "value": 1}},
        {"if": True, "then": [{"let": {"name": "inner", "value": 2}}]},
        {"return": {"exists": {"get": {"target": "urn:uuid:p", "path": "/x"}}}},
    ]
    result, _ = _run(instructions, get_result={"x": 9})
    assert result is True
    with pytest.raises(GrapheError) as exc:
        _run([{"let": {"name": "x", "value": 1}}, {"let": {"name": "x", "value": 2}},
              {"return": 1}])
    assert exc.value.code == "GRAPHE_INVALID"

    # forEach order, early return, and a fresh child scope per iteration.
    instructions = [
        {"forEach": {"items": {"array": [1, 2, 3]}, "as": "item", "do": [
            {"if": {"equal": [{"ref": {"root": "vars", "path": "/item"}}, 2]},
             "then": [{"return": {"ref": {"root": "vars", "path": "/item"}}}]},
        ]}},
        {"return": 0},
    ]
    assert _run(instructions)[0] == 2

    with pytest.raises(GrapheError) as exc:
        _run([{"forEach": {"items": {"literal": [1] * 101}, "as": "i", "do": []}},
              {"return": 1}], limits={**LIMITS, "maxLoopItems": 100})[0]
    assert exc.value.code == "GRAPHE_LIMIT"


def test_no_return_maps_to_none_and_budget_limits():
    assert _run([{"let": {"name": "x", "value": 1}}])[0] is None
    with pytest.raises(GrapheError) as exc:
        _run([{"return": 1}, {"return": 2}], limits={**LIMITS, "maxNodes": 1})
    assert exc.value.code == "GRAPHE_LIMIT"
    with pytest.raises(GrapheError) as exc:
        _expr("x" * 100, limits={**LIMITS, "maxResultBytes": 20})
    assert exc.value.code == "GRAPHE_LIMIT"


def test_ops_are_only_statements_and_order_and_results_bind():
    result, session = _run([
        {"invoke": {"target": "urn:uuid:t", "hook": "h", "params": {"object": {"a": 1}}}, "as": "r"},
        {"patch": {"target": "urn:uuid:t", "document": {"literal": [
            {"op": "replace", "path": "/flag", "value": True}]}}, "as": "p"},
        {"return": {"object": {"r": {"ref": {"root": "vars", "path": "/r"}},
                               "p": {"ref": {"root": "vars", "path": "/p"}}}}},
    ])
    assert result["r"] == {"ok": True}
    assert result["p"]["@id"] == "urn:uuid:t"
    assert [c[0] for c in session.calls] == ["invoke", "patch"]


def test_signature_stage_is_explicitly_unsigned_operator_approved():
    runtime = GrapheRuntime({"enabled": False})
    report = runtime.verifier.verify({}, {}, {})
    assert report == {"approved": True, "mode": "operator-approved",
                      "signature": "unsigned", "cryptographic": False}
    with pytest.raises(Exception):
        runtime.set_verifier(object())


# ---------------------------------------------------------------------- policy
BINDING = {
    "operations": ["get", "patch", "invoke", "create"],
    "targets": ["urn:uuid:t"],
    "hooks": ["receiveDelay"],
    "patchPaths": ["/lastDelayMinutes", "/handlingRequested"],
    "_patch_path_tokens": [("lastDelayMinutes",), ("handlingRequested",)],
    "create": {"type": "HandlingRequest", "fields": {"minutes": "integer"},
               "required": ["minutes"], "acl": {}, "context": "urn:graphe:0.1"},
}


def test_policy_checks_targets_hooks_and_patch_paths():
    check_operation(BINDING, "get", target="urn:uuid:t")
    for kwargs in ({"operation": "get", "target": "urn:uuid:other"},
                   {"operation": "get", "target": "t"},
                   {"operation": "invoke", "target": "urn:uuid:t", "hook": "other"},
                   {"operation": "delete", "target": "urn:uuid:t"}):
        op = kwargs.pop("operation")
        with pytest.raises(GrapheError) as exc:
            check_operation(BINDING, op, **kwargs)
        assert exc.value.code == "GRAPHE_FORBIDDEN" or exc.value.code == "GRAPHE_TYPE"
    check_patch_document([
        {"op": "replace", "path": "/lastDelayMinutes", "value": 90},
        {"op": "test", "path": "/handlingRequested", "value": False},
    ], BINDING)
    for document in (
        [{"op": "move", "from": "/lastDelayMinutes", "path": "/handlingRequested"}],
        [{"op": "copy", "from": "/lastDelayMinutes", "path": "/handlingRequested"}],
        [{"op": "replace", "path": "/_private/acl/write", "value": ["x"]}],
        [{"op": "replace", "path": "/@id", "value": "urn:uuid:evil"}],
        [{"op": "replace", "path": "/graphe", "value": "{}"}],
        [{"op": "replace", "path": "", "value": {}}],
        [{"op": "replace", "path": "/thresholdMinutes", "value": 1}],
        [{"op": "replace", "path": "/lastDelayMinutes/x", "value": 1}],
    ):
        with pytest.raises(GrapheError) as exc:
            check_patch_document(document, BINDING)
        assert exc.value.code in ("GRAPHE_FORBIDDEN", "GRAPHE_UNSUPPORTED", "GRAPHE_INVALID")


def test_create_payload_policy_blocks_control_and_wrong_types():
    policy = BINDING["create"]
    assert validate_create_payload({"minutes": 90}, policy, LIMITS) == {"minutes": 90}
    for payload, code in (
        ({"minutes": "90"}, "GRAPHE_TYPE"),
        ({"minutes": True}, "GRAPHE_TYPE"),
        ({"other": 1}, "GRAPHE_FORBIDDEN"),
        ({"@id": "urn:uuid:x", "minutes": 1}, "GRAPHE_FORBIDDEN"),
        ({"_private": {}, "minutes": 1}, "GRAPHE_FORBIDDEN"),
        ({"graphe": {}, "minutes": 1}, "GRAPHE_FORBIDDEN"),
    ):
        with pytest.raises(GrapheError) as exc:
            validate_create_payload(payload, policy, LIMITS)
        assert exc.value.code == code
    with pytest.raises(GrapheError) as exc:
        validate_create_payload({}, policy, LIMITS)
    assert exc.value.code == "GRAPHE_MISSING"


def test_query_grammar_and_evaluation():
    assert _expr({"query": {"type": "Note"}}, query_result=[{"@id": "urn:uuid:n1", "title": "A"}])[0] == [
        {"@id": "urn:uuid:n1", "title": "A"}]
    assert _expr({"query": {}}, query_result=[])[0] == []
    for bad in ({"query": {"type": ""}}, {"query": {"type": "Note", "status": "draft"}},
                {"query": {"type": 1}}, {"query": "Note"}):
        with pytest.raises(GrapheError) as exc:
            _validate([{"return": bad}])
        assert exc.value.code == "GRAPHE_INVALID"
    with pytest.raises(GrapheError) as exc:
        _expr({"query": {"type": "Note"}}, query_error=GrapheError("GRAPHE_FORBIDDEN", "denied"))
    assert exc.value.code == "GRAPHE_FORBIDDEN"


def test_query_policy_requires_allowlisted_type_and_operation():
    binding = {"operations": ["query"], "targets": [], "hooks": [], "queryTypes": ["Note"]}
    check_query(binding, "Note")
    wildcard = {"operations": ["query"], "targets": [], "hooks": [], "queryTypes": ["*"]}
    check_query(wildcard, None)
    check_query(wildcard, "Document")
    for kwargs in ({"binding": binding, "query_type": "Document"},
                   {"binding": binding, "query_type": None},
                   {"binding": {**binding, "operations": []}, "query_type": "Note"}):
        with pytest.raises(GrapheError) as exc:
            check_query(**kwargs)
        assert exc.value.code == "GRAPHE_FORBIDDEN"
    with pytest.raises(Exception) as exc:
        GrapheRuntime({"enabled": True, "bindings": [{
            "subject": "urn:uuid:s", "hook": "h", "behaviour": "urn:uuid:b",
            "revision": 1, "principal": "graphe", "operations": ["query"], "queryTypes": []}]})
    assert "query" in str(exc.value)


def test_map_transforms_arrays_and_preserves_order_duplicates_null():
    items = {"literal": [{"slug": "a"}, {"slug": "b"}, {"slug": None}, {"slug": "a"}]}
    expr = {"map": {"items": items, "as": "note",
                    "value": {"ref": {"root": "vars", "path": "/note/slug"}}}}
    assert _expr(expr)[0] == ["a", "b", None, "a"]
    assert _expr({"map": {"items": {"literal": []}, "as": "x", "value": {"ref": {"root": "vars", "path": "/x"}}}})[0] == []
    obj = {"map": {"items": {"literal": [1, 2]}, "as": "n", "value": {"object": {"n": {"ref": {"root": "vars", "path": "/n"}}}}}}
    assert _expr(obj)[0] == [{"n": 1}, {"n": 2}]
    nested = {"map": {"items": {"literal": [[1, 2], [3]]}, "as": "row",
                      "value": {"map": {"items": {"ref": {"root": "vars", "path": "/row"}}, "as": "x",
                                        "value": {"ref": {"root": "vars", "path": "/x"}}}}}}
    assert _expr(nested)[0] == [[1, 2], [3]]
    xs = [{"let": {"name": "xs", "value": {"literal": [1]}}},
          {"return": {"map": {"items": {"ref": {"root": "vars", "path": "/xs"}},
                              "as": "x", "value": {"ref": {"root": "vars", "path": "/x"}}}}}]
    assert _run(xs)[0] == [1]
    assert _expr({"exists": {"map": {"items": {"literal": [1]}, "as": "inner",
                                     "value": {"ref": {"root": "vars", "path": "/inner"}}}}})[0] is True
    # the temporary variable is not visible after the map and may not shadow
    result, _ = _expr({"object": {"mapped": {"map": {"items": {"literal": [1]}, "as": "inner",
                                                     "value": {"ref": {"root": "vars", "path": "/inner"}}}},
                                  "outside": {"exists": {"ref": {"root": "vars", "path": "/inner"}}}}})
    assert result == {"mapped": [1], "outside": False}
    with pytest.raises(GrapheError) as exc:
        _run([{"let": {"name": "note", "value": 1}},
              {"return": {"map": {"items": {"literal": [1]}, "as": "note",
                                  "value": {"ref": {"root": "vars", "path": "/note"}}}}}])
    assert exc.value.code == "GRAPHE_INVALID"


def test_map_rejects_bad_inputs_and_enforces_limits():
    for items in ("not-array", 3, {"literal": {"a": 1}}, None):
        expr = {"map": {"items": items if isinstance(items, (str, int, type(None))) else items,
                        "as": "x", "value": {"ref": {"root": "vars", "path": "/x"}}}}
        with pytest.raises(GrapheError) as exc:
            _expr(expr)
        assert exc.value.code == "GRAPHE_TYPE"
    with pytest.raises(GrapheError) as exc:
        _expr({"map": {"items": {"literal": [{"a": 1}]}, "as": "x",
                       "value": {"ref": {"root": "vars", "path": "/x/missing"}}}})
    assert exc.value.code == "GRAPHE_MISSING"
    for bad in ({"map": {"items": {"literal": []}, "as": "x"}},
                {"map": {"items": {"literal": []}, "as": "x", "value": 1, "extra": 1}},
                {"map": {"items": {"literal": []}, "as": "not-valid!", "value": 1}}):
        with pytest.raises(GrapheError) as exc:
            _validate([{"return": bad}])
        assert exc.value.code == "GRAPHE_INVALID"
    with pytest.raises(GrapheError) as exc:
        _expr({"map": {"items": {"literal": list(range(101))}, "as": "x",
                       "value": {"ref": {"root": "vars", "path": "/x"}}}},
              limits={**LIMITS, "maxLoopItems": 100})
    assert exc.value.code == "GRAPHE_LIMIT"
    with pytest.raises(GrapheError) as exc:
        _expr({"map": {"items": {"literal": [1, 2, 3]}, "as": "x",
                       "value": {"ref": {"root": "vars", "path": "/x"}}}},
              limits={**LIMITS, "maxNodes": 4})
    assert exc.value.code == "GRAPHE_LIMIT"


def test_filter_selects_original_elements_and_enforces_types():
    data = {"literal": [{"t": "Alpha"}, {"t": "beta"}, {"t": "ALPINE"}, {"t": "beta"}]}
    expr = {"filter": {"items": data, "as": "it",
                       "where": {"contains": {"text": {"ref": {"root": "vars", "path": "/it/t"}},
                                              "value": "a", "ignoreCase": True}}}}
    got = _expr(expr)[0]
    assert [x["t"] for x in got] == ["Alpha", "beta", "ALPINE", "beta"]
    empty = {"filter": {"items": {"literal": []}, "as": "x", "where": True}}
    assert _expr(empty)[0] == []
    with pytest.raises(GrapheError) as exc:
        _expr({"filter": {"items": {"literal": "not-array"}, "as": "x", "where": True}})
    assert exc.value.code == "GRAPHE_TYPE"
    with pytest.raises(GrapheError) as exc:
        _expr({"filter": {"items": {"literal": [1]}, "as": "x", "where": 1}})
    assert exc.value.code == "GRAPHE_TYPE"
    with pytest.raises(GrapheError) as exc:
        _expr({"filter": {"items": {"literal": [{"a": 1}]}, "as": "x",
                          "where": {"ref": {"root": "vars", "path": "/x/missing"}}}}
              )
    assert exc.value.code == "GRAPHE_MISSING"
    with pytest.raises(GrapheError) as exc:
        _validate([{"return": {"filter": {"items": {"literal": []}, "as": "x"}}}])
    assert exc.value.code == "GRAPHE_INVALID"
    with pytest.raises(GrapheError) as exc:
        _expr({"filter": {"items": {"literal": list(range(101))}, "as": "x", "where": True}},
              limits={**LIMITS, "maxLoopItems": 100})
    assert exc.value.code == "GRAPHE_LIMIT"
    # loop variable is isolated and cannot shadow
    res, _ = _expr({"object": {"kept": {"filter": {"items": {"literal": [1, 2]}, "as": "inner",
                                                    "where": {"greaterThan": [
                                                        {"ref": {"root": "vars", "path": "/inner"}}, 1]}}},
                                 "outside": {"exists": {"ref": {"root": "vars", "path": "/inner"}}}}})
    assert res == {"kept": [2], "outside": False}
    with pytest.raises(GrapheError) as exc:
        _run([{"let": {"name": "x", "value": 1}},
              {"return": {"filter": {"items": {"literal": [1]}, "as": "x", "where": True}}}])
    assert exc.value.code == "GRAPHE_INVALID"


def test_contains_count_and_now_semantics():
    assert _expr({"contains": {"text": "Travelling in cold climates", "value": "COLD",
                               "ignoreCase": True}})[0] is True
    assert _expr({"contains": {"text": "Travelling in cold climates", "value": "COLD"}})[0] is False
    assert _expr({"contains": {"text": "Straße", "value": "STRASSE", "ignoreCase": True}})[0] is True
    assert _expr({"contains": {"text": "abc", "value": ""}})[0] is True
    for bad in ({"contains": {"text": 1, "value": "a"}},
                {"contains": {"text": "a", "value": None}}):
        with pytest.raises(GrapheError) as exc:
            _expr(bad)
        assert exc.value.code == "GRAPHE_TYPE"
    with pytest.raises(GrapheError) as exc:
        _validate([{"return": {"contains": {"text": "a", "value": "b", "ignoreCase": "yes"}}}])
    assert exc.value.code == "GRAPHE_INVALID"
    with pytest.raises(GrapheError) as exc:
        _validate([{"return": {"contains": {"text": "a", "value": "b", "regex": True}}}])
    assert exc.value.code == "GRAPHE_INVALID"

    assert _expr({"count": {"literal": [1, 2, 3]}})[0] == 3
    assert _expr({"count": {"literal": []}})[0] == 0
    for value in ("no", 1, None, {"literal": {"a": 1}}):
        with pytest.raises(GrapheError) as exc:
            _expr({"count": value})
        assert exc.value.code == "GRAPHE_TYPE"

    assert _expr({"now": {}})[0] == "2026-12-18T16:00:00Z"
    got, _ = _run([{"let": {"name": "a", "value": {"now": {}}}},
                   {"let": {"name": "b", "value": {"now": {}}}},
                   {"return": {"object": {"a": {"ref": {"root": "vars", "path": "/a"}},
                                          "b": {"ref": {"root": "vars", "path": "/b"}},
                                          "same": {"equal": [
                                              {"ref": {"root": "vars", "path": "/a"}},
                                              {"ref": {"root": "vars", "path": "/b"}}]}}}}])
    assert got == {"a": "2026-12-18T16:00:00Z", "b": "2026-12-18T16:00:00Z", "same": True}
    for bad in ({"now": 1}, {"now": {"x": 1}}):
        with pytest.raises(GrapheError) as exc:
            _validate([{"return": bad}])
        assert exc.value.code == "GRAPHE_INVALID"


def test_flatmap_flattens_arrays_and_enforces_types_and_scope():
    items = {"literal": [
        {"name": "a", "caps": [{"h": "one"}, {"h": "two"}]},
        {"name": "b", "caps": []},
        {"name": "c", "caps": [{"h": "two"}, {"h": "three"}]},
    ]}
    expr = {"flatMap": {"items": items, "as": "row",
                        "value": {"map": {"items": {"ref": {"root": "vars", "path": "/row/caps"}},
                                          "as": "cap",
                                          "value": {"object": {
                                              "row": {"ref": {"root": "vars", "path": "/row/name"}},
                                              "h": {"ref": {"root": "vars", "path": "/cap/h"}}}}}}}}
    got = _expr(expr)[0]
    assert got == [
        {"row": "a", "h": "one"}, {"row": "a", "h": "two"},
        {"row": "c", "h": "two"}, {"row": "c", "h": "three"},
    ]
    assert _expr({"flatMap": {"items": {"literal": []}, "as": "x",
                              "value": {"literal": []}}})[0] == []
    with pytest.raises(GrapheError) as exc:
        _expr({"flatMap": {"items": {"literal": "no"}, "as": "x", "value": {"literal": []}}})
    assert exc.value.code == "GRAPHE_TYPE"
    with pytest.raises(GrapheError) as exc:
        _expr({"flatMap": {"items": {"literal": [1]}, "as": "x", "value": {"literal": 1}}})
    assert exc.value.code == "GRAPHE_TYPE"
    with pytest.raises(GrapheError) as exc:
        _expr({"flatMap": {"items": {"literal": [{"a": 1}]}, "as": "x",
                           "value": {"ref": {"root": "vars", "path": "/x/missing"}}}})
    assert exc.value.code == "GRAPHE_MISSING"
    with pytest.raises(GrapheError) as exc:
        _validate([{"return": {"flatMap": {"items": {"literal": []}, "as": "x"}}}])
    assert exc.value.code == "GRAPHE_INVALID"
    with pytest.raises(GrapheError) as exc:
        _expr({"flatMap": {"items": {"literal": list(range(101))}, "as": "x",
                           "value": {"literal": []}}})
    assert exc.value.code == "GRAPHE_LIMIT"
    with pytest.raises(GrapheError) as exc:
        _run([{"let": {"name": "x", "value": 1}},
              {"return": {"flatMap": {"items": {"literal": [1]}, "as": "x",
                                      "value": {"literal": [2]}}}}])
    assert exc.value.code == "GRAPHE_INVALID"
    res, _ = _expr({"object": {
        "kept": {"flatMap": {"items": {"literal": [1]}, "as": "inner",
                             "value": {"array": [{"ref": {"root": "vars", "path": "/inner"}}]}}},
        "outside": {"exists": {"ref": {"root": "vars", "path": "/inner"}}}}})
    assert res == {"kept": [1], "outside": False}


def test_concat_and_distinct_preserve_order_and_identity():
    assert _expr({"concat": [{"literal": [1, 2]}, {"literal": []}, {"literal": [2, 3]}]})[0] == [1, 2, 2, 3]
    assert _expr({"concat": [{"literal": []}, {"literal": []}]})[0] == []
    for bad in ({"literal": "no"}, {"literal": {"a": 1}}):
        with pytest.raises(GrapheError) as exc:
            _expr({"concat": [{"literal": [1]}, bad]})
        assert exc.value.code == "GRAPHE_TYPE"
    for bad in ({"concat": []}, {"concat": [{"literal": []}]}, {"concat": {"a": 1}}):
        with pytest.raises(GrapheError) as exc:
            _validate([{"return": bad}])
        assert exc.value.code == "GRAPHE_INVALID"

    distinct_expr = {"distinct": {"literal": [
        1, 2, 1, True, {"b": 1, "a": 2}, {"a": 2, "b": 1}, [1, 2], [1, 2], None, None,
        "1", 1.0,
    ]}}
    got = _expr(distinct_expr)[0]
    assert got == [1, 2, True, {"b": 1, "a": 2}, [1, 2], None, "1"]
    assert _expr({"distinct": {"literal": []}})[0] == []
    for bad in ({"literal": "no"}, {"literal": 1}, {"literal": None}, {"literal": {"a": 1}}):
        with pytest.raises(GrapheError) as exc:
            _expr({"distinct": bad})
        assert exc.value.code == "GRAPHE_TYPE"
    with pytest.raises(GrapheError) as exc:
        _validate([{"return": {"distinct": {"unknown": 1}}}])
    assert exc.value.code == "GRAPHE_INVALID"
    with pytest.raises(GrapheError) as exc:
        _expr({"distinct": {"literal": list(range(101))}})
    assert exc.value.code == "GRAPHE_LIMIT"
    original = [1, 2, 1]
    result, _ = _expr({"distinct": {"literal": original}})
    assert result == [1, 2] and original == [1, 2, 1]


def test_entries_typeof_member_and_not():
    obj = {"a": 1, "b": ["x", "y"], "c": None, "d": True, "e": {"k": "v"}}
    got = _expr({"entries": {"literal": obj}})[0]
    assert got == [
        {"key": "a", "value": 1}, {"key": "b", "value": ["x", "y"]},
        {"key": "c", "value": None}, {"key": "d", "value": True},
        {"key": "e", "value": {"k": "v"}},
    ]
    assert _expr({"entries": {"literal": {}}})[0] == []
    for bad in ({"literal": []}, {"literal": "x"}, {"literal": 1}, {"literal": None}):
        with pytest.raises(GrapheError) as exc:
            _expr({"entries": bad})
        assert exc.value.code == "GRAPHE_TYPE"

    cases = [
        (None, "null"), (True, "boolean"), (False, "boolean"), ("x", "string"),
        (1, "number"), (1.5, "number"), ([], "array"), ({}, "object"),
    ]
    for value, name in cases:
        assert _expr({"typeOf": {"literal": value}})[0] == name

    assert _expr({"member": {"value": {"literal": "b"},
                             "items": {"literal": ["a", "b", "c"]}}})[0] is True
    assert _expr({"member": {"value": {"literal": "d"},
                             "items": {"literal": ["a", "b", "c"]}}})[0] is False
    assert _expr({"member": {"value": {"literal": 1},
                             "items": {"literal": [1.0, True]}}})[0] is True
    assert _expr({"member": {"value": {"literal": True},
                             "items": {"literal": [1, "true"]}}})[0] is False
    assert _expr({"member": {"value": {"literal": {"a": 1, "b": 2}},
                             "items": {"literal": [{"b": 2, "a": 1}]}}})[0] is True
    for bad in ({"value": {"literal": "a"}, "items": {"literal": "abc"}},
                {"value": {"literal": "a"}, "items": {"literal": {}}}):
        with pytest.raises(GrapheError) as exc:
            _expr({"member": bad})
        assert exc.value.code == "GRAPHE_TYPE"
    with pytest.raises(GrapheError) as exc:
        _validate([{"return": {"member": {"value": {"literal": 1}}}}])
    assert exc.value.code == "GRAPHE_INVALID"

    assert _expr({"not": {"literal": True}})[0] is False
    assert _expr({"not": {"literal": False}})[0] is True
    assert _expr({"not": {"equal": [{"literal": 1}, {"literal": 2}]}})[0] is True
    for bad in ({"literal": 1}, {"literal": "false"}, {"literal": None}):
        with pytest.raises(GrapheError) as exc:
            _expr({"not": bad})
        assert exc.value.code == "GRAPHE_TYPE"
    with pytest.raises(GrapheError) as exc:
        _validate([{"return": {"not": {"unknown": 1}}}])
    assert exc.value.code == "GRAPHE_INVALID"


def test_walk_returns_scalar_leaves_with_json_pointers():
    obj = {
        "customer": "urn:uuid:11111111-1111-4111-8111-111111111111",
        "items": [{"weight": 25, "note": None}, ["x", True]],
        "a/b": {"m~n": 1},
        "empty": {},
        "nothing": None,
    }
    got = _expr({"walk": {"literal": obj}})[0]
    assert got == [
        {"path": "/customer", "value": "urn:uuid:11111111-1111-4111-8111-111111111111"},
        {"path": "/items/0/weight", "value": 25},
        {"path": "/items/0/note", "value": None},
        {"path": "/items/1/0", "value": "x"},
        {"path": "/items/1/1", "value": True},
        {"path": "/a~1b/m~0n", "value": 1},
        {"path": "/nothing", "value": None},
    ]
    assert _expr({"walk": {"literal": "leaf"}})[0] == [{"path": "", "value": "leaf"}]
    assert _expr({"walk": {"literal": 7}})[0] == [{"path": "", "value": 7}]
    assert _expr({"walk": {"literal": None}})[0] == [{"path": "", "value": None}]
    assert _expr({"walk": {"literal": {}}})[0] == []
    assert _expr({"walk": {"literal": []}})[0] == []
    with pytest.raises(GrapheError) as exc:
        _expr({"walk": {"literal": {"a": {"b": {"c": 1}}}}},
              limits={**LIMITS, "maxDepth": 2})
    assert exc.value.code == "GRAPHE_LIMIT"
    with pytest.raises(GrapheError) as exc:
        _expr({"walk": {"literal": list(range(101))}},
              limits={**LIMITS, "maxLoopItems": 100})
    assert exc.value.code == "GRAPHE_LIMIT"
    with pytest.raises(GrapheError) as exc:
        _validate([{"return": {"walk": {"unknown": 1}}}])
    assert exc.value.code == "GRAPHE_INVALID"


def test_isreference_is_syntactic_only():
    truthy = [
        "urn:uuid:11111111-1111-4111-8111-111111111111",
        "urn:example:radar:1",
        "urn:dev:sodea:migration:abc",
        "notes/help",
        "topics/open-multiclass",
        "instruments/phau",
        "media/0123456789abcdef",
    ]
    falsy = [
        "", "hello", "hello world", "notes/", "/notes/help", "notes//x",
        "Notes/Help", "notes/hello world", "http://example/notes/help",
        "urn:", "urn:uuid:", "urn:uuid:bad space", "123", 12, True, None,
        ["notes/help"], {"id": "notes/help"},
    ]
    for value in truthy:
        assert _expr({"isReference": {"literal": value}})[0] is True, value
    for value in falsy:
        assert _expr({"isReference": {"literal": value}})[0] is False, value
    with pytest.raises(GrapheError) as exc:
        _validate([{"return": {"isReference": {"unknown": 1}}}])
    assert exc.value.code == "GRAPHE_INVALID"


def test_any_short_circuits_and_enforces_types_and_scope():
    ids = {"literal": ["a", "b", "c"]}
    assert _expr({"any": {"items": ids, "as": "id",
                          "where": {"equal": [{"ref": {"root": "vars", "path": "/id"}},
                                              {"literal": "b"}]}}})[0] is True
    assert _expr({"any": {"items": ids, "as": "id",
                          "where": {"equal": [{"ref": {"root": "vars", "path": "/id"}},
                                              {"literal": "z"}]}}})[0] is False
    assert _expr({"any": {"items": {"literal": []}, "as": "x",
                          "where": {"literal": True}}})[0] is False
    with pytest.raises(GrapheError) as exc:
        _expr({"any": {"items": {"literal": "abc"}, "as": "x", "where": {"literal": True}}})
    assert exc.value.code == "GRAPHE_TYPE"
    with pytest.raises(GrapheError) as exc:
        _expr({"any": {"items": {"literal": [1]}, "as": "x", "where": {"literal": 1}}})
    assert exc.value.code == "GRAPHE_TYPE"
    with pytest.raises(GrapheError) as exc:
        _expr({"any": {"items": {"literal": [{"a": 1}]}, "as": "x",
                       "where": {"ref": {"root": "vars", "path": "/x/missing"}}}})
    assert exc.value.code == "GRAPHE_MISSING"
    with pytest.raises(GrapheError) as exc:
        _expr({"any": {"items": {"literal": list(range(101))}, "as": "x",
                       "where": {"literal": False}}})
    assert exc.value.code == "GRAPHE_LIMIT"
    with pytest.raises(GrapheError) as exc:
        _run([{"let": {"name": "x", "value": 1}},
              {"return": {"any": {"items": {"literal": [1]}, "as": "x",
                                  "where": {"literal": True}}}}])
    assert exc.value.code == "GRAPHE_INVALID"
    with pytest.raises(GrapheError) as exc:
        _validate([{"return": {"any": {"items": {"literal": []}, "as": "x"}}}])
    assert exc.value.code == "GRAPHE_INVALID"


def test_binding_ref_dynamic_query_and_invoke_expression_collection():
    assert _expr({"ref": {"root": "binding", "path": "/targets"}})[0] == ["urn:uuid:t1", "urn:uuid:t2"]
    assert _expr({"ref": {"root": "binding", "path": "/hooks"}})[0] == ["describe"]
    assert _expr({"member": {"value": {"literal": "urn:uuid:t1"},
                             "items": {"ref": {"root": "binding", "path": "/targets"}}}})[0] is True

    result, session = _expr(
        {"query": {"type": {"ref": {"root": "event", "path": "/kind"}}}},
        event={"kind": "Note"}, query_result=[{"@id": "urn:uuid:n1"}])
    assert result == [{"@id": "urn:uuid:n1"}]
    assert ("query", "Note") in session.calls
    with pytest.raises(GrapheError) as exc:
        _expr({"query": {"type": {"ref": {"root": "event", "path": "/kind"}}}},
              event={"kind": 1})
    assert exc.value.code == "GRAPHE_TYPE"

    # invoke as an expression lets map collect results without mutable variables
    collected, session = _expr({"map": {
        "items": {"literal": ["urn:uuid:t1", "urn:uuid:t2"]},
        "as": "target",
        "value": {"invoke": {
            "target": {"ref": {"root": "vars", "path": "/target"}},
            "hook": "describe",
            "params": {"object": {}},
        }},
    }})
    assert collected == [{"ok": True}, {"ok": True}]
    assert [c for c in session.calls if c[0] == "invoke"] == [
        ("invoke", "urn:uuid:t1", "describe", {}),
        ("invoke", "urn:uuid:t2", "describe", {}),
    ]
    with pytest.raises(GrapheError) as exc:
        _validate([{"return": {"invoke": {"target": {"literal": "x"}, "hook": "describe"}}}])
    assert exc.value.code == "GRAPHE_INVALID"
    with pytest.raises(GrapheError) as exc:
        _validate([{"return": {"invoke": {
            "target": {"literal": "x"}, "hook": "bad hook", "params": {"object": {}}}}}])
    assert exc.value.code == "GRAPHE_INVALID"
