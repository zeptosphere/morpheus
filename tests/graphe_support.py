"""Shared fixtures for GRAPHE-01 tests and the repeatable two-server example."""
import copy
import os
import pathlib
import sys
import uuid

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import sym_support as ss  # noqa: E402

S_ID = ss.S_ID
P_ID = ss.P_ID
FWD_ID = "urn:uuid:9a9a9a9a-9a9a-49a9-89a9-9a9a9a9a9a9a"
HANDLE_ID = "urn:uuid:66666666-6666-4666-8666-666666666666"
OTHER_ID = "urn:uuid:88888888-8888-4888-8888-888888888888"
MISSING_ID = "urn:uuid:55555555-5555-4555-8555-555555555555"

CONTEXT = "urn:example:graphe:1"


def fwd_payload():
    """Forward entity event.minutes to self.packaging.receiveDelay and return the result."""
    return {
        "language": "graphe/0.1",
        "instructions": [
            {"invoke": {"target": {"ref": {"root": "self", "path": "/packaging"}},
                        "hook": "receiveDelay",
                        "params": {"object": {"minutes": {"ref": {"root": "event", "path": "/minutes"}}}}},
             "as": "result"},
            {"return": {"ref": {"root": "vars", "path": "/result"}}},
        ],
    }


def handle_payload():
    """The packaging delay behaviour from GRAPHE-01 §7."""
    return {
        "language": "graphe/0.1",
        "instructions": [
            {"if": {"greaterThan": [
                {"ref": {"root": "event", "path": "/minutes"}},
                {"get": {"target": {"ref": {"root": "self", "path": "/@id"}},
                         "path": "/thresholdMinutes"}}]},
             "then": [{"patch": {
                 "target": {"ref": {"root": "self", "path": "/@id"}},
                 "document": {"array": [
                     {"object": {"op": "replace", "path": "/lastDelayMinutes",
                                 "value": {"ref": {"root": "event", "path": "/minutes"}}}},
                     {"literal": {"op": "replace", "path": "/handlingRequested", "value": True}},
                 ]}}}],
             "else": [{"patch": {
                 "target": {"ref": {"root": "self", "path": "/@id"}},
                 "document": {"array": [
                     {"object": {"op": "replace", "path": "/lastDelayMinutes",
                                 "value": {"ref": {"root": "event", "path": "/minutes"}}}},
                     {"literal": {"op": "replace", "path": "/handlingRequested", "value": False}},
                 ]}}}]},
            {"return": {"get": {"target": {"ref": {"root": "self", "path": "/@id"}},
                                "path": "/handlingRequested"}}},
        ],
    }


def fwd_interface():
    return {
        "version": "1.0",
        "subject": {"packaging": {"type": "entityReference",
                                  "description": "Associated packaging entity.",
                                  "required": True}},
        "parameters": {"minutes": {"type": "number",
                                    "description": "Flight delay in minutes.",
                                    "required": True}},
        "returns": {"type": "boolean", "description": "Whether handling was requested."},
        "effects": ["invoke"],
        "preconditions": ["The referenced packaging entity must be accessible.",
                          "The delay must be non-negative."],
        "examples": [{"description": "Notify packaging of a flight delay.",
                      "parameters": {"minutes": 90}, "result": True}],
    }


def handle_interface():
    return {
        "version": "1.0",
        "subject": {
            "thresholdMinutes": {"type": "number", "required": True,
                                 "description": "Delay threshold above which handling is requested."},
            "lastDelayMinutes": {"type": "number", "required": True,
                                 "description": "Most recent delay recorded on the packaging entity."},
            "handlingRequested": {"type": "boolean", "required": True,
                                  "description": "Whether handling is requested after the latest delay."},
        },
        "parameters": {"minutes": {"type": "number",
                                    "description": "Flight delay in minutes.",
                                    "required": True}},
        "returns": {"type": "boolean", "description": "Whether handling is requested."},
        "effects": ["get", "patch"],
        "preconditions": ["The delay must be non-negative."],
        "examples": [{"description": "Record a delay above the threshold.",
                      "parameters": {"minutes": 90}, "result": True}],
    }


def default_interface():
    return {
        "version": "1.0",
        "subject": {},
        "parameters": {},
        "returns": {"type": "any", "description": "Behaviour-specific result."},
        "effects": [],
    }


def behaviour_object(oid, name, payload, owner="owner", graphe_principal="graphe",
                     description=None, interface=None):
    return {
        "@context": CONTEXT,
        "@type": "Behaviour",
        "@id": oid,
        "name": name,
        "description": description if description is not None else "Graphe behaviour: %s." % name,
        "interface": copy.deepcopy(interface if interface is not None else default_interface()),
        "graphe": copy.deepcopy(payload),
        "_private": {"acl": {"read": [owner, graphe_principal],
                             "write": [owner, graphe_principal]}},
    }


def simple_behaviour_object(oid, instructions, name="Test behaviour", owner="owner",
                            graphe_principal="graphe"):
    return behaviour_object(oid, name, {"language": "graphe/0.1", "instructions": instructions},
                            owner=owner, graphe_principal=graphe_principal)


def packaging_object(acl=None, hooks=None, **extra):
    if acl is None:
        acl = {"read": ["owner", "hook", "graphe", "sym:alpha"],
               "write": ["owner", "hook", "graphe", "sym:alpha"]}
    if hooks is None:
        hooks = {"receiveDelay": {"runtime": "graphe", "behaviour": HANDLE_ID, "revision": 1}}
    obj = {
        "@context": CONTEXT,
        "@type": "Packaging",
        "@id": P_ID,
        "description": "Initial packaging",
        "thresholdMinutes": 60,
        "lastDelayMinutes": 0,
        "handlingRequested": False,
        "_private": {"owner": "alice", "acl": acl, "hooks": copy.deepcopy(hooks)},
    }
    obj.update(extra)
    return obj


def shipment_object(acl=None, hooks=None, packaging=P_ID, **extra):
    if acl is None:
        acl = {"read": ["owner", "graphe"], "write": ["owner", "graphe"]}
    if hooks is None:
        hooks = {"flightDelay": {"runtime": "graphe", "behaviour": FWD_ID, "revision": 1}}
    obj = {
        "@context": CONTEXT,
        "@type": "Shipment",
        "@id": S_ID,
        "packaging": packaging,
        "_private": {"acl": acl, "hooks": copy.deepcopy(hooks)},
    }
    obj.update(extra)
    return obj


def p_binding(**overrides):
    obj = {
        "subject": P_ID, "hook": "receiveDelay", "behaviour": HANDLE_ID, "revision": 1,
        "principal": "graphe", "operations": ["get", "patch"], "targets": [P_ID],
        "patchPaths": ["/lastDelayMinutes", "/handlingRequested"],
    }
    obj.update(overrides)
    return obj


def s_binding(**overrides):
    obj = {
        "subject": S_ID, "hook": "flightDelay", "behaviour": FWD_ID, "revision": 1,
        "principal": "graphe", "operations": ["invoke"], "targets": [P_ID],
        "hooks": ["receiveDelay"],
    }
    obj.update(overrides)
    return obj


def graphe_config(bindings=None, enabled=True, **extra):
    obj = {"enabled": enabled, "principal": "graphe",
           "bindings": copy.deepcopy(bindings if bindings is not None else [s_binding(), p_binding()])}
    obj.update(extra)
    return obj


def provision(put, oid, obj):
    """put(oid, obj) helper supplied by tests; the two-server helper passes an HTTP adapter."""
    return put(oid, obj)


def write_objects(api_put, objects):
    for oid, obj in objects:
        api_put(oid, obj)


def std_behaviours(alpha=True, beta=True, include_p=True):
    """Return (fwd_obj, handle_obj) with fixed identities and interface declarations."""
    return (behaviour_object(FWD_ID, "Forward flight delay", fwd_payload(),
                             description="Forwards a flight delay notification to the packaging entity.",
                             interface=fwd_interface()),
            behaviour_object(HANDLE_ID, "Handle delay", handle_payload(),
                             description="Records a delay on the packaging entity and decides whether handling is requested.",
                             interface=handle_interface()))
