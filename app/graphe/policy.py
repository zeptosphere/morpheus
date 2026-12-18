"""GRAPHE-01 binding policy and operation-level constraints.

The binding allowlist is operator-managed configuration: it names the subject, hook,
behaviour id, exact behaviour revision and restricted execution principal, and the
narrow operations, exact targets, hook names and public PATCH paths that binding may
use.  A behaviour never chooses its own authority or widens this policy.
"""
from __future__ import annotations

import math

from .errors import GrapheConfigError, GrapheError
from .grammar import (HOOK_RE, MAX_SAFE_INT, QUERY_TYPE_RE, check_json_value, parse_pointer)

ALLOWED_OPERATIONS = ("get", "patch", "invoke", "create", "query")
ALLOWED_FIELD_TYPES = ("string", "number", "integer", "boolean", "object", "array")
FORBIDDEN_PATCH_FIRST = {"graphe", "slug", "hooks", "acl"}
BINDING_KEYS = {"subject", "hook", "behaviour", "revision", "principal", "operations",
                "targets", "hooks", "patchPaths", "queryTypes", "create", "allowLegacyHooks"}
CREATE_KEYS = {"type", "fields", "required", "acl", "context"}


def is_exact_id(value):
    return (isinstance(value, str) and bool(value) and ":" in value
            and "://" not in value and not any(ch.isspace() for ch in value))


def _config_error(index, msg):
    raise GrapheConfigError("graphe binding %d: %s" % (index, msg))


def validate_binding(raw, index, default_principal, limits):
    if not isinstance(raw, dict):
        _config_error(index, "must be an object")
    unknown = set(raw) - BINDING_KEYS
    if unknown:
        _config_error(index, "unknown key %s" % sorted(unknown)[0])
    subject = raw.get("subject")
    behaviour = raw.get("behaviour")
    hook = raw.get("hook")
    revision = raw.get("revision")
    if not is_exact_id(subject):
        _config_error(index, "subject must be an exact canonical entity id")
    if not is_exact_id(behaviour):
        _config_error(index, "behaviour must be an exact canonical entity id")
    if not isinstance(hook, str) or not HOOK_RE.match(hook):
        _config_error(index, "hook must be a simple hook name")
    if not isinstance(revision, int) or isinstance(revision, bool) or revision < 1:
        _config_error(index, "revision must be a positive integer")
    principal = raw.get("principal", default_principal)
    if not isinstance(principal, str) or not principal or principal in ("operator", "hook"):
        _config_error(index, "principal must be the configured restricted principal")
    if principal != default_principal:
        _config_error(index, "principal must equal graphe.principal (%s)" % default_principal)
    operations = raw.get("operations", [])
    if not isinstance(operations, list) or any(not isinstance(op, str) or op not in ALLOWED_OPERATIONS
                                               for op in operations):
        _config_error(index, "operations must be a list of get/patch/invoke/create/query")
    operations = list(dict.fromkeys(operations))
    targets = raw.get("targets", [])
    if not isinstance(targets, list) or any(not is_exact_id(t) for t in targets):
        _config_error(index, "targets must be a list of exact canonical entity ids")
    targets = list(dict.fromkeys(targets))
    hooks = raw.get("hooks", [])
    if not isinstance(hooks, list) or any(not isinstance(h, str) or not HOOK_RE.match(h) for h in hooks):
        _config_error(index, "hooks must be a list of simple hook names")
    hooks = list(dict.fromkeys(hooks))
    if any(op in operations for op in ("get", "patch", "invoke")) and not targets:
        _config_error(index, "get/patch/invoke requires at least one exact target")
    if "invoke" in operations and not hooks:
        _config_error(index, "invoke requires at least one permitted hook name")
    allow_legacy = raw.get("allowLegacyHooks", False)
    if not isinstance(allow_legacy, bool):
        _config_error(index, "allowLegacyHooks must be boolean")
    patch_paths = raw.get("patchPaths", [])
    if not isinstance(patch_paths, list):
        _config_error(index, "patchPaths must be a list of JSON Pointers")
    patch_tokens = []
    for pointer in patch_paths:
        try:
            tokens = parse_pointer(pointer)
        except GrapheError as exc:
            _config_error(index, "patchPaths: %s" % exc.msg)
        if not tokens:
            _config_error(index, "patchPaths may not include the root")
        if _forbidden_patch_tokens(tokens):
            _config_error(index, "patchPaths may not name protected or private fields")
        patch_tokens.append(tokens)
    if "patch" in operations and not patch_tokens:
        _config_error(index, "patch requires at least one permitted patchPaths entry")
    query_types = raw.get("queryTypes", [])
    if not isinstance(query_types, list) or any(
            not isinstance(t, str) or (t != "*" and not QUERY_TYPE_RE.match(t))
            for t in query_types):
        _config_error(index, "queryTypes must be a list of simple entity type names or *")
    query_types = list(dict.fromkeys(query_types))
    if "query" in operations and not query_types:
        _config_error(index, "query requires at least one permitted queryTypes entry")
    create = raw.get("create")
    if create is not None:
        create = _validate_create_policy(create, index, limits)
    return {
        "subject": subject,
        "hook": hook,
        "behaviour": behaviour,
        "revision": revision,
        "principal": principal,
        "operations": operations,
        "targets": targets,
        "hooks": hooks,
        "patchPaths": list(patch_paths),
        "_patch_path_tokens": patch_tokens,
        "queryTypes": query_types,
        "create": create,
        "allowLegacyHooks": allow_legacy,
    }


def _validate_create_policy(raw, index, limits):
    if not isinstance(raw, dict):
        _config_error(index, "create must be an object")
    unknown = set(raw) - CREATE_KEYS
    if unknown:
        _config_error(index, "create: unknown key %s" % sorted(unknown)[0])
    obj_type = raw.get("type")
    if not isinstance(obj_type, str) or not obj_type.strip():
        _config_error(index, "create.type must be a non-empty string")
    fields = raw.get("fields")
    if not isinstance(fields, dict) or not fields:
        _config_error(index, "create.fields must be a non-empty object")
    for name, field_type in fields.items():
        if not isinstance(name, str) or not name or name.startswith(("@", "_")):
            _config_error(index, "create.fields names must be plain public field names")
        if name in ("graphe", "hooks", "acl"):
            _config_error(index, "create.fields may not name control fields")
        if field_type not in ALLOWED_FIELD_TYPES:
            _config_error(index, "create.fields type must be one of %s" % ", ".join(ALLOWED_FIELD_TYPES))
    required = raw.get("required", [])
    if not isinstance(required, list) or any(not isinstance(r, str) or r not in fields for r in required):
        _config_error(index, "create.required must list configured fields")
    acl = raw.get("acl", {})
    if not isinstance(acl, dict) or any(k not in ("read", "write", "private") or
                                        not isinstance(v, list) or
                                        any(not isinstance(x, str) for x in v)
                                        for k, v in acl.items()):
        _config_error(index, "create.acl must contain read/write/private lists of principals")
    context = raw.get("context", "urn:graphe:0.1")
    if not isinstance(context, str) or not context:
        _config_error(index, "create.context must be a non-empty string")
    return {"type": obj_type, "fields": dict(fields), "required": list(required),
            "acl": {k: list(v) for k, v in acl.items()}, "context": context}


def _forbidden_patch_tokens(tokens):
    first = tokens[0]
    return first.startswith("_") or first.startswith("@") or first in FORBIDDEN_PATCH_FIRST


def find_binding(bindings, subject_id, hook, behaviour_id, revision, principal):
    for binding in bindings:
        if (binding["subject"] == subject_id and binding["hook"] == hook
                and binding["behaviour"] == behaviour_id
                and binding["revision"] == revision
                and binding["principal"] == principal):
            return binding
    return None


def check_operation(binding, operation, target=None, hook=None, location=None):
    if operation not in binding["operations"]:
        raise GrapheError("GRAPHE_FORBIDDEN",
                          "operation %s is not permitted for this binding" % operation,
                          location=location)
    if operation not in ("create", "query"):
        if not is_exact_id(target):
            raise GrapheError("GRAPHE_TYPE", "target must be an exact canonical entity id",
                              location=location)
        if target not in binding["targets"]:
            raise GrapheError("GRAPHE_FORBIDDEN",
                              "target %s is not in this binding's allowlist" % target,
                              location=location)
    if operation == "invoke":
        if hook not in binding["hooks"]:
            raise GrapheError("GRAPHE_FORBIDDEN",
                              "hook %s is not in this binding's allowlist" % hook,
                              location=location)


def check_query(binding, query_type, location=None):
    if "query" not in binding["operations"]:
        raise GrapheError("GRAPHE_FORBIDDEN",
                          "operation query is not permitted for this binding",
                          location=location)
    allowed = binding.get("queryTypes") or []
    if "*" in allowed:
        return
    if query_type is None or query_type not in allowed:
        raise GrapheError("GRAPHE_FORBIDDEN",
                          "query type %s is not in this binding's allowlist" % query_type,
                          location=location)


def check_patch_document(document, binding, location=None):
    """Narrow Graphe PATCH policy: public add/replace/remove/test on allowlisted paths."""
    if not isinstance(document, list):
        raise GrapheError("GRAPHE_INVALID", "patch document must be a JSON array", location=location)
    allowed = binding.get("_patch_path_tokens") or []
    for i, instruction in enumerate(document):
        loc = "%s[%d]" % (location or "patch", i)
        if not isinstance(instruction, dict):
            raise GrapheError("GRAPHE_INVALID", "patch instruction must be an object", location=loc)
        op = instruction.get("op")
        if op in ("move", "copy"):
            raise GrapheError("GRAPHE_UNSUPPORTED",
                              "move/copy is not permitted in a Graphe patch", location=loc)
        if op not in ("add", "replace", "remove", "test"):
            raise GrapheError("GRAPHE_INVALID", "unsupported patch op", location=loc)
        raw_path = instruction.get("path")
        if not isinstance(raw_path, str):
            raise GrapheError("GRAPHE_INVALID", "patch instruction requires a string path",
                              location=loc)
        tokens = parse_pointer(raw_path, loc)
        if not tokens:
            raise GrapheError("GRAPHE_FORBIDDEN", "the root may not be patched", location=loc)
        if _forbidden_patch_tokens(tokens):
            raise GrapheError("GRAPHE_FORBIDDEN",
                              "protected, private or control paths may not be patched",
                              location=loc)
        if tokens not in allowed:
            raise GrapheError("GRAPHE_FORBIDDEN",
                              "path is not in this binding's permitted public PATCH paths",
                              location=loc)


def _check_field_type(value, field_type, limits, location):
    if field_type == "string":
        ok = isinstance(value, str)
    elif field_type == "boolean":
        ok = isinstance(value, bool)
    elif field_type == "number":
        ok = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    elif field_type == "integer":
        ok = isinstance(value, int) and not isinstance(value, bool) and abs(value) <= MAX_SAFE_INT
    elif field_type == "object":
        ok = isinstance(value, dict)
    elif field_type == "array":
        ok = isinstance(value, list)
    else:
        ok = False
    if not ok:
        raise GrapheError("GRAPHE_TYPE", "field has the wrong type (expected %s)" % field_type,
                          location=location)
    check_json_value(value, limits, location)


def validate_create_payload(payload, create_policy, limits, location=None):
    """Validate and return the plain public data payload for a governed create."""
    if not isinstance(payload, dict):
        raise GrapheError("GRAPHE_TYPE", "create object must be a JSON object", location=location)
    fields = create_policy.get("fields") or {}
    out = {}
    for key, value in payload.items():
        if not isinstance(key, str):
            raise GrapheError("GRAPHE_INVALID", "create field names must be strings", location=location)
        if key.startswith(("@", "_")) or key in ("graphe", "hooks", "acl"):
            raise GrapheError("GRAPHE_FORBIDDEN",
                              "create may not set server-managed or control fields", location=location)
        if key not in fields:
            raise GrapheError("GRAPHE_FORBIDDEN",
                              "field %s is not allowed for this create binding" % key,
                              location=location)
        _check_field_type(value, fields[key], limits, location)
        out[key] = value
    for name in create_policy.get("required") or []:
        if name not in out:
            raise GrapheError("GRAPHE_MISSING", "required create field %s is missing" % name,
                              location=location)
    return out
