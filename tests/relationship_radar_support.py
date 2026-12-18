"""Shared fixtures for the RELATIONSHIP-RADAR-01 experiment."""
import copy

REL_RADAR_ID = "urn:uuid:80000000-0000-4000-8000-000000000010"
REL_SCAN_ID = "urn:uuid:80000000-0000-4000-8000-000000000088"
REL_SEARCH_ID = "urn:uuid:80000000-0000-4000-8000-000000000089"
REL_INSPECT_ID = "urn:uuid:80000000-0000-4000-8000-000000000090"
REL_DESCRIBE_ID = "urn:uuid:80000000-0000-4000-8000-000000000091"

CONTEXT = "urn:example:relationship-radar:1"

TOPIC_1 = "urn:uuid:84000000-0000-4000-8000-000000000001"
TOPIC_2 = "urn:uuid:84000000-0000-4000-8000-000000000002"
NOTE_1 = "urn:uuid:84000000-0000-4000-8000-000000000010"
NOTE_2 = "urn:uuid:84000000-0000-4000-8000-000000000011"
DOC_1 = "urn:uuid:84000000-0000-4000-8000-000000000020"
PAGE_1 = "urn:uuid:84000000-0000-4000-8000-000000000021"
HIDDEN_ID = "urn:uuid:84000000-0000-4000-8000-000000000030"
MISSING_ID = "urn:uuid:84000000-0000-4000-8000-00000000ffff"


def radar_capabilities():
    return [
        {"hook": "scan",
         "description": "Discover relationships from public fields whose values are existing entity ids.",
         "parameters": {}, "returns": "integer", "sideEffects": True},
        {"hook": "search",
         "description": "Find relationships by source, predicate or target text.",
         "parameters": {"text": "string"}, "returns": "array", "sideEffects": False},
        {"hook": "inspect",
         "description": "Return outgoing and incoming relationships of an entity.",
         "parameters": {"entity": "entityReference"}, "returns": "object", "sideEffects": False},
        {"hook": "describe",
         "description": "Describe the Relationship Radar and its coverage.",
         "parameters": {}, "returns": "object", "sideEffects": False},
    ]


METADATA_FIELDS = ["@context", "@type", "@id", "slug", "route", "source", "body",
                   "lastModified", "version", "capabilities", "index"]


def _ref(root, path):
    return {"ref": {"root": root, "path": path}}


def scan_payload():
    return {
        "language": "graphe/0.1",
        "instructions": [
            {"let": {"name": "entities", "value": {"query": {}}}},
            {"let": {"name": "ids", "value": {"map": {
                "items": _ref("vars", "/entities"), "as": "entity",
                "value": _ref("vars", "/entity/@id"),
            }}}},
            {"let": {"name": "metadata", "value": {"literal": METADATA_FIELDS}}},
            {"let": {"name": "rawFields", "value": {"flatMap": {
                "items": _ref("vars", "/entities"),
                "as": "entity",
                "value": {"map": {
                    "items": {"entries": _ref("vars", "/entity")},
                    "as": "entry",
                    "value": {"object": {
                        "from": _ref("vars", "/entity/@id"),
                        "fromType": _ref("vars", "/entity/@type"),
                        "predicate": _ref("vars", "/entry/key"),
                        "value": _ref("vars", "/entry/value"),
                    }},
                }},
            }}}},
            {"let": {"name": "fields", "value": {"filter": {
                "items": _ref("vars", "/rawFields"),
                "as": "entry",
                "where": {"not": {"member": {
                    "value": _ref("vars", "/entry/predicate"),
                    "items": _ref("vars", "/metadata"),
                }}},
            }}}},
            {"let": {"name": "scalarFields", "value": {"filter": {
                "items": _ref("vars", "/fields"),
                "as": "entry",
                "where": {"equal": [
                    {"typeOf": _ref("vars", "/entry/value")},
                    {"literal": "string"},
                ]},
            }}}},
            {"let": {"name": "scalarEdges", "value": {"map": {
                "items": {"filter": {
                    "items": _ref("vars", "/scalarFields"),
                    "as": "entry",
                    "where": {"member": {
                        "value": _ref("vars", "/entry/value"),
                        "items": _ref("vars", "/ids"),
                    }},
                }},
                "as": "entry",
                "value": {"object": {
                    "from": _ref("vars", "/entry/from"),
                    "fromType": _ref("vars", "/entry/fromType"),
                    "predicate": _ref("vars", "/entry/predicate"),
                    "to": _ref("vars", "/entry/value"),
                }},
            }}}},
            {"let": {"name": "arrayFields", "value": {"filter": {
                "items": _ref("vars", "/fields"),
                "as": "entry",
                "where": {"equal": [
                    {"typeOf": _ref("vars", "/entry/value")},
                    {"literal": "array"},
                ]},
            }}}},
            {"let": {"name": "arrayEdges", "value": {"flatMap": {
                "items": _ref("vars", "/arrayFields"),
                "as": "entry",
                "value": {"map": {
                    "items": {"filter": {
                        "items": _ref("vars", "/entry/value"),
                        "as": "item",
                        "where": {"member": {
                            "value": _ref("vars", "/item"),
                            "items": _ref("vars", "/ids"),
                        }},
                    }},
                    "as": "target",
                    "value": {"object": {
                        "from": _ref("vars", "/entry/from"),
                        "fromType": _ref("vars", "/entry/fromType"),
                        "predicate": _ref("vars", "/entry/predicate"),
                        "to": _ref("vars", "/target"),
                    }},
                }},
            }}}},
            {"let": {"name": "allEdges", "value": {"concat": [
                _ref("vars", "/scalarEdges"), _ref("vars", "/arrayEdges"),
            ]}}},
            {"let": {"name": "edges", "value": {"distinct": {"filter": {
                "items": _ref("vars", "/allEdges"),
                "as": "edge",
                "where": {"not": {"equal": [_ref("vars", "/edge/from"),
                                            _ref("vars", "/edge/to")]}},
            }}}}},
            {"patch": {
                "target": {"literal": REL_RADAR_ID},
                "document": {"array": [
                    {"object": {"op": "replace", "path": "/index",
                                "value": _ref("vars", "/edges")}},
                    {"object": {"op": "replace", "path": "/lastScan",
                                "value": {"now": {}}}},
                ]},
            }},
            {"return": {"count": _ref("vars", "/edges")}},
        ],
    }


def _search_branch(field):
    return {"filter": {
        "items": _ref("self", "/index"),
        "as": "edge",
        "where": {"contains": {
            "text": _ref("vars", "/edge/" + field),
            "value": _ref("event", "/text"),
            "ignoreCase": True,
        }},
    }}


def search_payload():
    return {
        "language": "graphe/0.1",
        "instructions": [
            {"return": {"distinct": {"concat": [
                _search_branch("from"), _search_branch("fromType"),
                _search_branch("predicate"), _search_branch("to"),
            ]}}},
        ],
    }


def inspect_payload():
    return {
        "language": "graphe/0.1",
        "instructions": [
            {"return": {"object": {
                "entity": _ref("event", "/entity"),
                "outgoing": {"filter": {
                    "items": _ref("self", "/index"), "as": "edge",
                    "where": {"equal": [_ref("vars", "/edge/from"),
                                        _ref("event", "/entity")]},
                }},
                "incoming": {"filter": {
                    "items": _ref("self", "/index"), "as": "edge",
                    "where": {"equal": [_ref("vars", "/edge/to"),
                                        _ref("event", "/entity")]},
                }},
            }}},
        ],
    }


def describe_payload():
    return {
        "language": "graphe/0.1",
        "instructions": [
            {"return": {"object": {
                "name": _ref("self", "/name"),
                "type": _ref("self", "/@type"),
                "scope": _ref("self", "/scope"),
                "capabilities": _ref("self", "/capabilities"),
                "indexSize": {"count": _ref("self", "/index")},
                "coveredEntities": {"count": {"distinct": {"concat": [
                    {"map": {"items": _ref("self", "/index"), "as": "edge",
                             "value": _ref("vars", "/edge/from")}},
                    {"map": {"items": _ref("self", "/index"), "as": "edge",
                             "value": _ref("vars", "/edge/to")}},
                ]}}},
                "predicates": {"distinct": {"map": {
                    "items": _ref("self", "/index"), "as": "edge",
                    "value": _ref("vars", "/edge/predicate"),
                }}},
                "lastScan": _ref("self", "/lastScan"),
            }}},
        ],
    }


def _edge_entry_descriptor():
    return {
        "type": "object",
        "description": "Relationship index entry.",
        "properties": {
            "from": {"type": "entityReference", "description": "Source entity id."},
            "fromType": {"type": "string", "description": "Source entity @type."},
            "predicate": {"type": "string", "description": "Field name that carries the reference."},
            "to": {"type": "entityReference", "description": "Target entity id."},
        },
    }


def _radar_subject():
    return {
        "index": {"type": "array", "description": "Current relationship index.", "required": True,
                  "items": _edge_entry_descriptor()},
        "lastScan": {"type": "any", "required": False,
                     "description": "UTC ISO 8601 time of the last completed scan, or null."},
    }


INTERFACES = {
    REL_SCAN_ID: {
        "description": "Discovers relationships in public fields whose string values are existing entity ids.",
        "interface": {
            "version": "1.0", "subject": _radar_subject(), "parameters": {},
            "returns": {"type": "integer", "description": "Number of relationship entries indexed."},
            "effects": ["query", "patch"],
            "preconditions": ["The Graphe principal must be able to see both endpoints of a relationship."],
        },
    },
    REL_SEARCH_ID: {
        "description": "Finds relationship entries whose source, source type, predicate or target contains the supplied text, ignoring case.",
        "interface": {
            "version": "1.0", "subject": _radar_subject(),
            "parameters": {"text": {"type": "string", "description": "Search text.", "required": True}},
            "returns": {"type": "array", "description": "Distinct matching relationship entries.",
                        "items": _edge_entry_descriptor()},
            "effects": [],
        },
    },
    REL_INSPECT_ID: {
        "description": "Returns outgoing and incoming relationships for one entity.",
        "interface": {
            "version": "1.0", "subject": _radar_subject(),
            "parameters": {"entity": {"type": "entityReference",
                                      "description": "Entity id to inspect.", "required": True}},
            "returns": {"type": "object", "description": "Outgoing and incoming relationship entries."},
            "effects": [],
        },
    },
    REL_DESCRIBE_ID: {
        "description": "Describes the Relationship Radar and its coverage.",
        "interface": {
            "version": "1.0", "subject": _radar_subject(), "parameters": {},
            "returns": {"type": "object", "description": "Radar description and coverage.",
                        "properties": {
                            "name": {"type": "string"}, "type": {"type": "string"},
                            "scope": {"type": "string"}, "capabilities": {"type": "array"},
                            "indexSize": {"type": "integer"},
                            "coveredEntities": {"type": "integer"},
                            "predicates": {"type": "array"},
                            "lastScan": {"type": "any"}}},
            "effects": [],
        },
    },
}


def behaviour_object(oid, name, payload):
    meta = INTERFACES[oid]
    return {
        "@context": CONTEXT,
        "@type": "Behaviour",
        "@id": oid,
        "name": name,
        "description": meta["description"],
        "interface": copy.deepcopy(meta["interface"]),
        "graphe": copy.deepcopy(payload),
    }


def relationship_radar_object():
    return {
        "@context": CONTEXT,
        "@type": "Radar",
        "@id": REL_RADAR_ID,
        "name": "Relationship Radar",
        "scope": "local",
        "capabilities": radar_capabilities(),
        "index": [],
        "lastScan": None,
        "_private": {"hooks": {
            "scan": {"runtime": "graphe", "behaviour": REL_SCAN_ID, "revision": 1},
            "search": {"runtime": "graphe", "behaviour": REL_SEARCH_ID, "revision": 1},
            "inspect": {"runtime": "graphe", "behaviour": REL_INSPECT_ID, "revision": 1},
            "describe": {"runtime": "graphe", "behaviour": REL_DESCRIBE_ID, "revision": 1},
        }},
    }


def demo_entities():
    return [
        {"@context": CONTEXT, "@type": "Topic", "@id": TOPIC_1, "name": "Cold climates"},
        {"@context": CONTEXT, "@type": "Topic", "@id": TOPIC_2, "name": "Travel"},
        {"@context": CONTEXT, "@type": "Note", "@id": NOTE_1, "title": "Travelling in cold climates",
         "slug": "notes/travelling-cold-climates", "route": NOTE_2, "topic": TOPIC_1,
         "related": [NOTE_2, TOPIC_2], "secret": HIDDEN_ID,
         "nested": {"target": TOPIC_1}},
        {"@context": CONTEXT, "@type": "Note", "@id": NOTE_2, "title": "Sri Lanka notes",
         "topic": TOPIC_2, "parents": [NOTE_1]},
        {"@context": CONTEXT, "@type": "Document", "@id": DOC_1, "title": "Travel guide",
         "children": [PAGE_1], "dependsOn": [TOPIC_1, MISSING_ID]},
        {"@context": CONTEXT, "@type": "DocumentSection", "@id": PAGE_1, "title": "Section",
         "parent": DOC_1},
        {"@context": CONTEXT, "@type": "Secret", "@id": HIDDEN_ID, "name": "Hidden",
         "_private": {"acl": {"read": ["owner"], "write": ["owner"]}}},
    ]


def relationship_bindings():
    return [
        {"subject": REL_RADAR_ID, "hook": "scan", "behaviour": REL_SCAN_ID, "revision": 1,
         "principal": "graphe", "operations": ["query", "patch"],
         "queryTypes": ["*"], "targets": [REL_RADAR_ID],
         "patchPaths": ["/index", "/lastScan"]},
        {"subject": REL_RADAR_ID, "hook": "search", "behaviour": REL_SEARCH_ID,
         "revision": 1, "principal": "graphe", "operations": []},
        {"subject": REL_RADAR_ID, "hook": "inspect", "behaviour": REL_INSPECT_ID,
         "revision": 1, "principal": "graphe", "operations": []},
        {"subject": REL_RADAR_ID, "hook": "describe", "behaviour": REL_DESCRIBE_ID,
         "revision": 1, "principal": "graphe", "operations": []},
    ]


def graphe_config(extra=None):
    conf = {
        "enabled": True,
        "principal": "graphe",
        "maxNodes": 200000,
        "maxBindings": 100000,
        "maxQueryResults": 2000,
        "maxLoopItems": 20000,
        "maxOperationBytes": 8 * 1024 * 1024,
        "maxResultBytes": 8 * 1024 * 1024,
        "maxValueBytes": 8 * 1024 * 1024,
        "timeoutSeconds": 30.0,
        "bindings": relationship_bindings(),
    }
    conf.update(extra or {})
    return conf
