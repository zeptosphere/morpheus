"""Atomic JSON Patch (RFC 6902) for Morpheus PATCH /objects/{id}.

RFC 6902 operations over RFC 6901 pointers, applied to a working copy.  Identity,
server metadata and structural bindings are protected; the caller may change ordinary
public content (and, in the development profile, the authenticated operator retains
private authority).  The resulting state is validated by the caller before commit.
"""
from __future__ import annotations

import copy
import re

from .sym.errors import SymError

_SERVER_FIELDS = {"@id", "version", "lastModified"}
_STRUCTURAL_FIELDS = {"@type", "@context"}
_BAD_TILDE = re.compile(r"~(?![01])")
_INDEX = re.compile(r"(?:0|[1-9][0-9]*)\Z")


class PatchError(SymError):
    """An invalid patch or a patch that conflicts with the current state."""

    def __init__(self, status: int, msg: str, code: str = "PATCH_ERROR"):
        super().__init__(status, code, msg)


def _pointer(path):
    if not isinstance(path, str):
        raise PatchError(400, "path must be a string")
    if path == "":
        return []
    if not path.startswith("/"):
        raise PatchError(400, "invalid JSON Pointer: %r" % path)
    tokens = []
    for raw in path[1:].split("/"):
        if _BAD_TILDE.search(raw):
            raise PatchError(400, "invalid JSON Pointer escape in %r" % path)
        tokens.append(raw.replace("~1", "/").replace("~0", "~"))
    return tokens


def _protected_destination(tokens, original):
    """Refuse modification of server metadata and structural bindings."""
    if not tokens:
        raise PatchError(400, "the root cannot be replaced through PATCH")
    top = tokens[0]
    if top in _SERVER_FIELDS:
        raise PatchError(403, "field %s is controlled by the server" % top, "PATCH_PROTECTED")
    if top in _STRUCTURAL_FIELDS:
        old = original.get(top)
        # The caller may round-trip an unchanged value; a structural change needs an
        # authorised operation, and PATCH gives none.
        raise PatchError(403, "structural change to %s requires an authorised operation" % top,
                         "PATCH_PROTECTED")


def _array_index(token, length, allow_end=False):
    if token == "-":
        if allow_end:
            return length
        raise PatchError(400, "'-' is only valid when adding to an array")
    if not _INDEX.match(token):
        raise PatchError(400, "invalid array index %r" % token)
    index = int(token)
    limit = length if allow_end else length - 1
    if index > limit:
        raise PatchError(409, "array index %s is out of range" % token)
    return index


def _parent(document, tokens):
    current = document
    for token in tokens[:-1]:
        if isinstance(current, dict):
            if token not in current:
                raise PatchError(409, "path member %r does not exist" % token)
            current = current[token]
        elif isinstance(current, list):
            current = current[_array_index(token, len(current))]
        else:
            raise PatchError(409, "path passes through a scalar at %r" % token)
    return current


def _get(document, tokens):
    current = document
    for token in tokens:
        if isinstance(current, dict):
            if token not in current:
                raise PatchError(409, "path member %r does not exist" % token)
            current = current[token]
        elif isinstance(current, list):
            current = current[_array_index(token, len(current))]
        else:
            raise PatchError(409, "path passes through a scalar at %r" % token)
    return current


def _add(document, tokens, value):
    if not tokens:
        raise PatchError(400, "the root cannot be replaced through PATCH")
    parent = _parent(document, tokens)
    key = tokens[-1]
    if isinstance(parent, dict):
        parent[key] = copy.deepcopy(value)
    elif isinstance(parent, list):
        index = _array_index(key, len(parent), allow_end=True)
        if key == "-":
            parent.append(copy.deepcopy(value))
        else:
            parent.insert(index, copy.deepcopy(value))
    else:
        raise PatchError(409, "cannot add a member to a scalar")


def _remove(document, tokens):
    if not tokens:
        raise PatchError(400, "the root cannot be removed through PATCH")
    parent = _parent(document, tokens)
    key = tokens[-1]
    if isinstance(parent, dict):
        if key not in parent:
            raise PatchError(409, "cannot remove missing member %r" % key)
        return parent.pop(key)
    if isinstance(parent, list):
        return parent.pop(_array_index(key, len(parent)))
    raise PatchError(409, "cannot remove a member from a scalar")


def _replace(document, tokens, value):
    if not tokens:
        raise PatchError(400, "the root cannot be replaced through PATCH")
    parent = _parent(document, tokens)
    key = tokens[-1]
    if isinstance(parent, dict):
        if key not in parent:
            raise PatchError(409, "cannot replace missing member %r" % key)
        parent[key] = copy.deepcopy(value)
        return
    if isinstance(parent, list):
        parent[_array_index(key, len(parent))] = copy.deepcopy(value)
        return
    raise PatchError(409, "cannot replace a member of a scalar")


def json_equal(left, right):
    """JSON equality: booleans are not numbers; numbers compare by value."""
    if isinstance(left, bool) or isinstance(right, bool):
        return isinstance(left, bool) and isinstance(right, bool) and left == right
    if left is None or right is None:
        return left is None and right is None
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return left == right
    if isinstance(left, str) and isinstance(right, str):
        return left == right
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(json_equal(a, b) for a, b in zip(left, right))
    if isinstance(left, dict) and isinstance(right, dict):
        return set(left) == set(right) and all(json_equal(left[k], right[k]) for k in left)
    return False


def _is_proper_prefix(a, b):
    return len(a) < len(b) and b[:len(a)] == a


def _touches_private(tokens):
    return bool(tokens) and tokens[0] == "_private"


def apply_json_patch(document, patch, allow_private=False):
    """Apply `patch` to a deep copy of `document`.

    Returns (new_document, mutated).  Raises PatchError with a status from the
    SPEC-6 response map (400/403/409).  The original document is never modified.
    Any instruction reading or changing `_private` needs `allow_private=True`
    (explicit private authority granted before the request).
    """
    if not isinstance(patch, list):
        raise PatchError(400, "the patch must be a JSON array")
    working = copy.deepcopy(document)
    mutated = False

    for index, instruction in enumerate(patch):
        if not isinstance(instruction, dict):
            raise PatchError(400, "patch instruction %d is not an object" % index)
        op = instruction.get("op")
        if not isinstance(op, str):
            raise PatchError(400, "patch instruction %d has no op" % index)
        path = instruction.get("path")
        tokens = _pointer(path)
        where = "patch instruction %d" % index
        if not allow_private and _touches_private(tokens):
            raise PatchError(403, "%s: private state requires explicit private authority" % where,
                             "PATCH_PRIVATE_FORBIDDEN")

        if op == "test":
            if "value" not in instruction:
                raise PatchError(400, "%s: test needs a value" % where)
            try:
                current = _get(working, tokens)
            except PatchError:
                raise PatchError(409, "%s: test failed at %s" % (where, path), "PATCH_TEST_FAILED")
            if not json_equal(current, instruction["value"]):
                raise PatchError(409, "%s: test failed at %s" % (where, path), "PATCH_TEST_FAILED")
            continue

        if op in ("add", "replace"):
            if "value" not in instruction:
                raise PatchError(400, "%s: %s needs a value" % (where, op))
            _protected_destination(tokens, working)
            if op == "add":
                _add(working, tokens, instruction["value"])
            else:
                _replace(working, tokens, instruction["value"])
            mutated = True
            continue

        if op == "remove":
            _protected_destination(tokens, working)
            _remove(working, tokens)
            mutated = True
            continue

        if op in ("move", "copy"):
            if "from" not in instruction:
                raise PatchError(400, "%s: %s needs a from member" % (where, op))
            source = _pointer(instruction["from"])
            if not tokens or not source:
                raise PatchError(400, "%s: the root cannot be %s" % (where, op))
            if not allow_private and _touches_private(source):
                raise PatchError(403, "%s: private state requires explicit private authority" % where,
                                 "PATCH_PRIVATE_FORBIDDEN")
            if op == "move" and _is_proper_prefix(source, tokens):
                raise PatchError(400, "%s: cannot move a value into one of its own children" % where)
            # Moving removes the source; copying reads it.  Both write the destination.
            if source[0] in _SERVER_FIELDS or source[0] in _STRUCTURAL_FIELDS:
                raise PatchError(403, "cannot %s a protected field (%s)" % (op, source[0]),
                                 "PATCH_PROTECTED")
            _protected_destination(tokens, working)
            if op == "move":
                if source == tokens:
                    continue
                value = _remove(working, source)
                _add(working, tokens, value)
            else:
                value = copy.deepcopy(_get(working, source))
                _add(working, tokens, value)
            mutated = True
            continue

        raise PatchError(400, "%s: unsupported op %r" % (where, op))

    return working, mutated
