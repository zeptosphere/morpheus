"""Shared fixtures for RADAR-03 — Space Radar and Type Radar."""
import copy

import radar_support as title
import capability_radar_support as cap
import radar02_support as rel

SPACE_ID = "urn:uuid:80000000-0000-4000-8000-000000000011"
SPACE_SCAN_ID = "urn:uuid:80000000-0000-4000-8000-000000000098"
SPACE_CAPABILITIES_ID = "urn:uuid:80000000-0000-4000-8000-000000000099"
SPACE_DISCOVER_ID = "urn:uuid:80000000-0000-4000-8000-000000000100"
SPACE_RESEARCH_ID = "urn:uuid:80000000-0000-4000-8000-000000000101"
SPACE_DESCRIBE_ID = "urn:uuid:80000000-0000-4000-8000-000000000102"

TYPE_ID = "urn:uuid:80000000-0000-4000-8000-000000000012"
TYPE_DESCRIBE_ID = "urn:uuid:80000000-0000-4000-8000-000000000096"
TYPE_DISCOVER_ID = "urn:uuid:80000000-0000-4000-8000-000000000097"

CONTEXT = "urn:example:space-radar:1"
SPECIALIST_IDS = [title.RADAR_ID, cap.CAPABILITY_RADAR_ID, rel.RADAR_ID, TYPE_ID]

LIMITATIONS = [
    "Local entity space only.",
    "A fresh registry does not guarantee fresh specialist indices; specialist Radars are not rescanned automatically.",
    "Delegation is limited to operator-authorised Radar targets and the common describe and discover hooks.",
    "Discovery requests do not grant execution authority for any capability.",
]


def _ref(root, path):
    return {"ref": {"root": root, "path": path}}


def space_scan_payload():
    return {
        "language": "graphe/0.1",
        "instructions": [
            {"let": {"name": "scannedAt", "value": {"now": {}}}},
            {"let": {"name": "radars", "value": {"query": {"type": "Radar"}}}},
            {"let": {"name": "candidates", "value": {"filter": {
                "items": _ref("vars", "/radars"), "as": "radar",
                "where": {"not": {"equal": [_ref("vars", "/radar/@id"), _ref("self", "/@id")]}},
            }}}},
            {"let": {"name": "advertised", "value": {"filter": {
                "items": _ref("vars", "/candidates"), "as": "radar",
                "where": {"exists": _ref("vars", "/radar/capabilities")},
            }}}},
            {"let": {"name": "authorised", "value": {"filter": {
                "items": _ref("vars", "/advertised"), "as": "radar",
                "where": {"member": {
                    "value": _ref("vars", "/radar/@id"),
                    "items": _ref("binding", "/targets"),
                }},
            }}}},
            {"let": {"name": "described", "value": {"map": {
                "items": _ref("vars", "/authorised"), "as": "radar",
                "value": {"invoke": {
                    "target": _ref("vars", "/radar/@id"),
                    "hook": "describe",
                    "params": {"object": {}},
                }},
            }}}},
            {"let": {"name": "valid", "value": {"filter": {
                "items": _ref("vars", "/described"), "as": "desc",
                "where": {"exists": _ref("vars", "/desc/discoveryCapabilities")},
            }}}},
            {"let": {"name": "registry", "value": {"map": {
                "items": _ref("vars", "/valid"), "as": "desc",
                "value": {"object": {
                    "entity": _ref("vars", "/desc/radar"),
                    "name": _ref("vars", "/desc/name"),
                    "capabilities": _ref("vars", "/desc/discoveryCapabilities"),
                    "discoveredAt": _ref("vars", "/scannedAt"),
                    "providerLastScan": _ref("vars", "/desc/lastScan"),
                }},
            }}}},
            {"patch": {
                "target": _ref("self", "/@id"),
                "document": {"array": [
                    {"object": {"op": "replace", "path": "/registry",
                                "value": _ref("vars", "/registry")}},
                    {"object": {"op": "replace", "path": "/lastScan",
                                "value": _ref("vars", "/scannedAt")}},
                ]},
            }},
            {"return": {"count": _ref("vars", "/registry")}},
        ],
    }


def space_capabilities_payload():
    return {
        "language": "graphe/0.1",
        "instructions": [
            {"return": {"distinct": {"flatMap": {
                "items": _ref("self", "/registry"), "as": "radar",
                "value": _ref("vars", "/radar/capabilities"),
            }}}},
        ],
    }


def _providers_for(capability_ref, allowed=True):
    base = {"filter": {
        "items": _ref("self", "/registry"), "as": "radar",
        "where": {"member": {
            "value": capability_ref,
            "items": _ref("vars", "/radar/capabilities"),
        }},
    }}
    if not allowed:
        return base
    return {"filter": {
        "items": base, "as": "radar",
        "where": {"member": {
            "value": _ref("vars", "/radar/entity"),
            "items": _ref("binding", "/targets"),
        }},
    }}


def space_discover_payload():
    return {
        "language": "graphe/0.1",
        "instructions": [
            {"let": {"name": "capability", "value": _ref("event", "/capability")}},
            {"let": {"name": "parameters", "value": _ref("event", "/parameters")}},
            {"let": {"name": "providers", "value": _providers_for(_ref("vars", "/capability"))}},
            {"let": {"name": "requestedAt", "value": {"now": {}}}},
            {"let": {"name": "responses", "value": {"map": {
                "items": _ref("vars", "/providers"), "as": "radar",
                "value": {"invoke": {
                    "target": _ref("vars", "/radar/entity"),
                    "hook": "discover",
                    "params": {"object": {
                        "capability": _ref("vars", "/capability"),
                        "parameters": _ref("vars", "/parameters"),
                    }},
                }},
            }}}},
            {"return": {"object": {
                "capability": _ref("vars", "/capability"),
                "requestedAt": _ref("vars", "/requestedAt"),
                "registryScannedAt": _ref("self", "/lastScan"),
                "providers": {"count": _ref("vars", "/providers")},
                "responses": _ref("vars", "/responses"),
            }}},
        ],
    }


def space_research_payload():
    return {
        "language": "graphe/0.1",
        "instructions": [
            {"let": {"name": "requestedAt", "value": {"now": {}}}},
            {"let": {"name": "results", "value": {"map": {
                "items": _ref("event", "/requests"), "as": "request",
                "value": {"object": {
                    "id": _ref("vars", "/request/id"),
                    "capability": _ref("vars", "/request/capability"),
                    "responses": {"map": {
                        "items": _providers_for(_ref("vars", "/request/capability")),
                        "as": "radar",
                        "value": {"invoke": {
                            "target": _ref("vars", "/radar/entity"),
                            "hook": "discover",
                            "params": {"object": {
                                "capability": _ref("vars", "/request/capability"),
                                "parameters": _ref("vars", "/request/parameters"),
                            }},
                        }},
                    }},
                }},
            }}}},
            {"return": {"object": {
                "requestedAt": _ref("vars", "/requestedAt"),
                "registryScannedAt": _ref("self", "/lastScan"),
                "results": _ref("vars", "/results"),
            }}},
        ],
    }


def _known_capabilities():
    return {"distinct": {"flatMap": {
        "items": _ref("self", "/registry"), "as": "radar",
        "value": _ref("vars", "/radar/capabilities"),
    }}}


def space_describe_payload():
    return {
        "language": "graphe/0.1",
        "instructions": [
            {"return": {"object": {
                "radar": _ref("self", "/@id"),
                "name": _ref("self", "/name"),
                "description": _ref("self", "/description"),
                "scope": _ref("self", "/scope"),
                "radars": _ref("self", "/registry"),
                "capabilities": _known_capabilities(),
                "lastScan": _ref("self", "/lastScan"),
                "limitations": {"literal": LIMITATIONS},
            }}},
        ],
    }


def type_describe_payload():
    return {
        "language": "graphe/0.1",
        "instructions": [
            {"return": {"object": {
                "radar": _ref("self", "/@id"),
                "name": _ref("self", "/name"),
                "description": _ref("self", "/description"),
                "scope": _ref("self", "/scope"),
                "capabilities": _ref("self", "/capabilities"),
                "discoveryCapabilities": {"literal": ["typeSearch"]},
                "lastScan": _ref("self", "/lastScan"),
            }}},
        ],
    }


def type_discover_payload():
    return {
        "language": "graphe/0.1",
        "instructions": [
            {"if": {"equal": [_ref("event", "/capability"), {"literal": "typeSearch"}]},
             "then": [
                 {"let": {"name": "results", "value": {"query": {
                     "type": _ref("event", "/parameters/type"),
                 }}}},
                 {"return": {"object": {
                     "capability": _ref("event", "/capability"),
                     "radar": _ref("self", "/@id"),
                     "lastScan": _ref("self", "/lastScan"),
                     "results": _ref("vars", "/results"),
                 }}},
             ],
             "else": [
                 {"return": {"object": {
                     "capability": _ref("event", "/capability"),
                     "radar": _ref("self", "/@id"),
                     "lastScan": _ref("self", "/lastScan"),
                     "results": {"array": []},
                     "error": {"literal": "unsupported capability"},
                 }}},
             ]},
        ],
    }


INTERFACES = {
    SPACE_SCAN_ID: ("Space Radar — scan",
                    "Discovers operator-authorised specialist Radars, invokes their describe hooks and refreshes the registry.",
                    ["query", "invoke", "patch"]),
    SPACE_CAPABILITIES_ID: ("Space Radar — capabilities",
                            "Returns the distinct discovery capabilities known from the registry.",
                            []),
    SPACE_DISCOVER_ID: ("Space Radar — discover",
                        "Delegates a structured discovery request to all authorised matching specialist Radars.",
                        ["invoke"]),
    SPACE_RESEARCH_ID: ("Space Radar — research",
                        "Executes several independent discovery requests and returns separately identified responses.",
                        ["invoke"]),
    SPACE_DESCRIBE_ID: ("Space Radar — describe",
                        "Describes the Space Radar, known specialist Radars, capabilities and limitations.",
                        []),
    TYPE_DESCRIBE_ID: ("Type Radar — describe",
                       "Describes the Type Radar and its typeSearch capability.",
                       []),
    TYPE_DISCOVER_ID: ("Type Radar — discover",
                       "Executes a typeSearch discovery request using an ordinary local query.",
                       ["query"]),
}


def space_behaviour_object(oid, payload, need_subject=None):
    name, description, effects = INTERFACES[oid]
    if need_subject is None:
        need_subject = ({"registry": {"type": "array", "required": True},
                         "lastScan": {"type": "any", "required": False}}
                        if oid != TYPE_DISCOVER_ID and oid != TYPE_DESCRIBE_ID
                        else {})
    return {
        "@context": CONTEXT,
        "@type": "Behaviour",
        "@id": oid,
        "name": name,
        "description": description,
        "interface": {
            "version": "1.0",
            "subject": need_subject,
            "parameters": {},
            "returns": {"type": "any", "description": "Result of the Space Radar hook."},
            "effects": effects,
        },
        "graphe": copy.deepcopy(payload),
    }


def type_behaviour_object(oid, payload):
    name, description, effects = INTERFACES[oid]
    return {
        "@context": CONTEXT,
        "@type": "Behaviour",
        "@id": oid,
        "name": name,
        "description": description,
        "interface": {
            "version": "1.0",
            "subject": ({"capabilities": {"type": "array", "required": True},
                         "lastScan": {"type": "any", "required": False}}
                        if oid == TYPE_DESCRIBE_ID else {}),
            "parameters": ({"capability": {"type": "string", "required": True},
                            "parameters": {"type": "object", "required": True}}
                           if oid == TYPE_DISCOVER_ID else {}),
            "returns": {"type": "any", "description": name},
            "effects": effects,
        },
        "graphe": copy.deepcopy(payload),
    }


def space_radar_object():
    return {
        "@context": CONTEXT,
        "@type": "Radar",
        "@id": SPACE_ID,
        "name": "Space Radar",
        "description": "Discovers and coordinates specialist Radars.",
        "scope": "local",
        "lastScan": None,
        "registry": [],
        "_private": {"hooks": {
            "scan": {"runtime": "graphe", "behaviour": SPACE_SCAN_ID, "revision": 1},
            "capabilities": {"runtime": "graphe", "behaviour": SPACE_CAPABILITIES_ID, "revision": 1},
            "discover": {"runtime": "graphe", "behaviour": SPACE_DISCOVER_ID, "revision": 1},
            "research": {"runtime": "graphe", "behaviour": SPACE_RESEARCH_ID, "revision": 1},
            "describe": {"runtime": "graphe", "behaviour": SPACE_DESCRIBE_ID, "revision": 1},
        }},
    }


def type_radar_object():
    return {
        "@context": CONTEXT,
        "@type": "Radar",
        "@id": TYPE_ID,
        "name": "Type Radar",
        "description": "Discovers entities by @type.",
        "scope": "local",
        "capabilities": ["typeSearch"],
        "lastScan": None,
        "_private": {"hooks": {
            "describe": {"runtime": "graphe", "behaviour": TYPE_DESCRIBE_ID, "revision": 1},
            "discover": {"runtime": "graphe", "behaviour": TYPE_DISCOVER_ID, "revision": 1},
        }},
    }


def title_radar_with_discover():
    obj = title.radar_object()
    obj["_private"]["hooks"]["discover"] = {
        "runtime": "graphe", "behaviour": title.DISCOVER_ID, "revision": 1}
    return obj


def capability_radar_with_discover():
    obj = cap.capability_radar_object()
    obj["_private"]["hooks"]["discover"] = {
        "runtime": "graphe", "behaviour": cap.CAP_DISCOVER_ID, "revision": 1}
    return obj


def relationship_radar_with_discover():
    obj = rel.radar_object()
    obj["_private"]["hooks"]["discover"] = {
        "runtime": "graphe", "behaviour": rel.DISCOVER_ID, "revision": 1}
    return obj


def all_bindings(include_type=True):
    bindings = []
    bindings.extend(title.graphe_config()["bindings"])
    bindings.extend(cap.capability_bindings())
    bindings.extend(rel.radar02_bindings() if hasattr(rel, "radar02_bindings") else rel.bindings())
    bindings.extend([
        {"subject": title.RADAR_ID, "hook": "discover", "behaviour": title.DISCOVER_ID,
         "revision": 1, "principal": "graphe", "operations": ["invoke"],
         "targets": [title.RADAR_ID], "hooks": ["search"]},
        {"subject": cap.CAPABILITY_RADAR_ID, "hook": "discover", "behaviour": cap.CAP_DISCOVER_ID,
         "revision": 1, "principal": "graphe", "operations": ["invoke"],
         "targets": [cap.CAPABILITY_RADAR_ID], "hooks": ["search"]},
        {"subject": rel.RADAR_ID, "hook": "discover", "behaviour": rel.DISCOVER_ID,
         "revision": 1, "principal": "graphe", "operations": ["invoke"],
         "targets": [rel.RADAR_ID], "hooks": ["incoming", "outgoing", "unresolved"]},
    ])
    targets = [title.RADAR_ID, cap.CAPABILITY_RADAR_ID, rel.RADAR_ID]
    if include_type:
        bindings.extend([
            {"subject": TYPE_ID, "hook": "describe", "behaviour": TYPE_DESCRIBE_ID,
             "revision": 1, "principal": "graphe", "operations": []},
            {"subject": TYPE_ID, "hook": "discover", "behaviour": TYPE_DISCOVER_ID,
             "revision": 1, "principal": "graphe", "operations": ["query"],
             "queryTypes": ["*"]},
        ])
        targets.append(TYPE_ID)
    bindings.extend([
        {"subject": SPACE_ID, "hook": "scan", "behaviour": SPACE_SCAN_ID, "revision": 1,
         "principal": "graphe", "operations": ["query", "invoke", "patch"],
         "queryTypes": ["Radar"], "targets": targets + [SPACE_ID], "hooks": ["describe"],
         "patchPaths": ["/registry", "/lastScan"]},
        {"subject": SPACE_ID, "hook": "capabilities", "behaviour": SPACE_CAPABILITIES_ID,
         "revision": 1, "principal": "graphe", "operations": []},
        {"subject": SPACE_ID, "hook": "discover", "behaviour": SPACE_DISCOVER_ID,
         "revision": 1, "principal": "graphe", "operations": ["invoke"],
         "targets": targets, "hooks": ["discover"]},
        {"subject": SPACE_ID, "hook": "research", "behaviour": SPACE_RESEARCH_ID,
         "revision": 1, "principal": "graphe", "operations": ["invoke"],
         "targets": targets, "hooks": ["discover"]},
        {"subject": SPACE_ID, "hook": "describe", "behaviour": SPACE_DESCRIBE_ID,
         "revision": 1, "principal": "graphe", "operations": []},
    ])
    return bindings


def graphe_config(extra=None, include_type=True):
    conf = {
        "enabled": True,
        "principal": "graphe",
        "maxNodes": 500000,
        "maxBindings": 300000,
        "maxQueryResults": 2000,
        "maxLoopItems": 100000,
        "maxOperations": 128,
        "maxOperationBytes": 16 * 1024 * 1024,
        "maxResultBytes": 16 * 1024 * 1024,
        "maxValueBytes": 16 * 1024 * 1024,
        "timeoutSeconds": 30.0,
        "bindings": all_bindings(include_type=include_type),
    }
    conf.update(extra or {})
    return conf
