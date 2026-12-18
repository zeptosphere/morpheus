"""Shared fixtures for the RADAR-01 Title Radar experiment."""
import copy

RADAR_ID = "urn:uuid:80000000-0000-4000-8000-000000000008"
SCAN_ID = "urn:uuid:80000000-0000-4000-8000-000000000081"
SEARCH_ID = "urn:uuid:80000000-0000-4000-8000-000000000082"
DESCRIBE_ID = "urn:uuid:80000000-0000-4000-8000-000000000083"
DISCOVER_ID = "urn:uuid:80000000-0000-4000-8000-000000000093"

CONTEXT = "urn:example:radar:1"

NOTE_IDS = [
    ("urn:uuid:82000000-0000-4000-8000-000000000001", "Travelling in cold climates"),
    ("urn:uuid:82000000-0000-4000-8000-000000000002", "Cold storage of produce"),
    ("urn:uuid:82000000-0000-4000-8000-000000000003", "Sailing in warm weather"),
]
UNTITLED_ID = "urn:uuid:82000000-0000-4000-8000-000000000004"
RESTRICTED_ID = "urn:uuid:82000000-0000-4000-8000-000000000005"
DOCUMENT_ID = "urn:uuid:82000000-0000-4000-8000-000000000006"


def scan_payload():
    return {
        "language": "graphe/0.1",
        "instructions": [
            {"let": {"name": "notes", "value": {"query": {}}}},
            {"let": {"name": "titled", "value": {"filter": {
                "items": {"ref": {"root": "vars", "path": "/notes"}},
                "as": "note",
                "where": {"exists": {"ref": {"root": "vars", "path": "/note/title"}}},
            }}}},
            {"let": {"name": "index", "value": {"map": {
                "items": {"ref": {"root": "vars", "path": "/titled"}},
                "as": "note",
                "value": {"object": {
                    "entity": {"ref": {"root": "vars", "path": "/note/@id"}},
                    "type": {"ref": {"root": "vars", "path": "/note/@type"}},
                    "title": {"ref": {"root": "vars", "path": "/note/title"}},
                }},
            }}}},
            {"patch": {
                "target": {"literal": RADAR_ID},
                "document": {"array": [
                    {"object": {"op": "replace", "path": "/index",
                                "value": {"ref": {"root": "vars", "path": "/index"}}}},
                    {"object": {"op": "replace", "path": "/lastScan",
                                "value": {"now": {}}}},
                ]},
            }},
            {"return": {"count": {"ref": {"root": "vars", "path": "/index"}}}},
        ],
    }


def search_payload():
    return {
        "language": "graphe/0.1",
        "instructions": [
            {"return": {"filter": {
                "items": {"ref": {"root": "self", "path": "/index"}},
                "as": "entry",
                "where": {"contains": {
                    "text": {"ref": {"root": "vars", "path": "/entry/title"}},
                    "value": {"ref": {"root": "event", "path": "/text"}},
                    "ignoreCase": True,
                }},
            }}},
        ],
    }


def describe_payload():
    return {
        "language": "graphe/0.1",
        "instructions": [
            {"return": {"object": {
                "radar": {"ref": {"root": "self", "path": "/@id"}},
                "name": {"ref": {"root": "self", "path": "/name"}},
                "type": {"ref": {"root": "self", "path": "/@type"}},
                "scope": {"ref": {"root": "self", "path": "/scope"}},
                "capabilities": {"ref": {"root": "self", "path": "/capabilities"}},
                "indexSize": {"count": {"ref": {"root": "self", "path": "/index"}}},
                "lastScan": {"ref": {"root": "self", "path": "/lastScan"}},
                "discoveryCapabilities": {"literal": ["titleSearch"]},
                "search": {"literal": {
                    "hook": "search",
                    "parameter": "text",
                    "matching": "case-insensitive substring on title",
                }},
            }}},
        ],
    }




def _entry_descriptor():
    return {
        "type": "object",
        "description": "Index entry.",
        "properties": {
            "entity": {"type": "entityReference", "description": "Canonical identity of the indexed entity."},
            "type": {"type": "string", "description": "Entity @type."},
            "title": {"type": "string", "description": "Indexed title."},
        },
    }


def _radar_subject():
    return {
        "index": {"type": "array", "description": "Current searchable index.", "required": True,
                  "items": _entry_descriptor()},
        "lastScan": {"type": "any", "required": False,
                     "description": "UTC ISO 8601 time of the last completed scan, or null before the first scan."},
    }


RADAR_INTERFACES = {
    DISCOVER_ID: {
        "description": "Executes a structured titleSearch discovery request through the Title Radar's existing search hook.",
        "interface": {
            "version": "1.0",
            "subject": {"index": {"type": "array", "required": True},
                        "lastScan": {"type": "any", "required": False}},
            "parameters": {"capability": {"type": "string", "required": True,
                                           "description": "Discovery capability, here titleSearch."},
                           "parameters": {"type": "object", "required": True,
                                          "description": "Capability parameters: text."}},
            "returns": {"type": "object", "description": "Discovery response with provenance."},
            "effects": ["invoke"],
        },
    },
    SCAN_ID: {
        "description": "Rebuilds the Title Radar index from all visible local objects carrying a title and records the scan time.",
        "interface": {
            "version": "1.0",
            "subject": _radar_subject(),
            "parameters": {},
            "returns": {"type": "integer", "description": "Number of indexed entities."},
            "effects": ["query", "patch"],
            "preconditions": ["The Graphe principal must be able to see local objects carrying a title."],
            "examples": [{"description": "Rebuild the index from the local object space.",
                          "parameters": {}, "result": 3}],
        },
    },
    SEARCH_ID: {
        "description": "Returns Title Radar index entries whose title contains the supplied text, ignoring case.",
        "interface": {
            "version": "1.0",
            "subject": _radar_subject(),
            "parameters": {"text": {"type": "string", "description": "Search text.", "required": True}},
            "returns": {"type": "array", "description": "Matching index entries.",
                        "items": _entry_descriptor()},
            "effects": [],
            "examples": [{"description": "Find entries about cold climates.",
                          "parameters": {"text": "COLD"},
                          "result": [{"entity": "urn:uuid:example", "type": "Note",
                                     "title": "Travelling in cold climates"}]}],
        },
    },
    DESCRIBE_ID: {
        "description": "Returns a structured description of the Title Radar, its capabilities and the current index state.",
        "interface": {
            "version": "1.0",
            "subject": _radar_subject(),
            "parameters": {},
            "returns": {
                "type": "object",
                "description": "Structured description of the Radar.",
                "properties": {
                    "name": {"type": "string", "description": "Radar name."},
                    "type": {"type": "string", "description": "Entity type."},
                    "scope": {"type": "string", "description": "Discovery scope."},
                    "capabilities": {"type": "array", "description": "Supported search capabilities.",
                                     "items": {"type": "string"}},
                    "indexSize": {"type": "integer", "description": "Number of entries in the index."},
                    "lastScan": {"type": "any", "description": "UTC ISO 8601 time of the last completed scan, or null."},
                    "search": {"type": "object", "description": "Search hook description.",
                               "properties": {"hook": {"type": "string"}, "parameter": {"type": "string"},
                                              "matching": {"type": "string"}}},
                },
            },
            "effects": [],
            "examples": [{"description": "Describe an indexed Radar.",
                          "parameters": {},
                          "result": {"name": "Title Radar", "type": "Radar", "scope": "local",
                                     "capabilities": ["titleSearch"], "indexSize": 3,
                                     "lastScan": "2026-12-18T17:06:47Z",
                                     "search": {"hook": "search", "parameter": "text",
                                                "matching": "case-insensitive substring on title"}}}],
        },
    },
}


def discover_payload():
    return {
        "language": "graphe/0.1",
        "instructions": [
            {"if": {"equal": [{"ref": {"root": "event", "path": "/capability"}},
                              {"literal": "titleSearch"}]},
             "then": [
                 {"let": {"name": "results", "value": {"invoke": {
                     "target": {"ref": {"root": "self", "path": "/@id"}},
                     "hook": "search",
                     "params": {"object": {"text": {"ref": {"root": "event",
                                                            "path": "/parameters/text"}}}},
                 }}}},
                 {"return": {"object": {
                     "capability": {"ref": {"root": "event", "path": "/capability"}},
                     "radar": {"ref": {"root": "self", "path": "/@id"}},
                     "lastScan": {"ref": {"root": "self", "path": "/lastScan"}},
                     "results": {"ref": {"root": "vars", "path": "/results"}},
                 }}},
             ],
             "else": [
                 {"return": {"object": {
                     "capability": {"ref": {"root": "event", "path": "/capability"}},
                     "radar": {"ref": {"root": "self", "path": "/@id"}},
                     "lastScan": {"ref": {"root": "self", "path": "/lastScan"}},
                     "results": {"array": []},
                     "error": {"literal": "unsupported capability"},
                 }}},
             ]},
        ],
    }


def behaviour_object(oid, name, payload):
    meta = RADAR_INTERFACES[oid]
    return {
        "@context": CONTEXT,
        "@type": "Behaviour",
        "@id": oid,
        "name": name,
        "description": meta["description"],
        "interface": copy.deepcopy(meta["interface"]),
        "graphe": copy.deepcopy(payload),
    }


def radar_object(name="Title Radar", include_acl=False):
    obj = {
        "@context": CONTEXT,
        "@type": "Radar",
        "@id": RADAR_ID,
        "name": name,
        "scope": "local",
        "capabilities": ["titleSearch"],
        "index": [],
        "lastScan": None,
        "_private": {
            "hooks": {
                "scan": {"runtime": "graphe", "behaviour": SCAN_ID, "revision": 1},
                "search": {"runtime": "graphe", "behaviour": SEARCH_ID, "revision": 1},
                "describe": {"runtime": "graphe", "behaviour": DESCRIBE_ID, "revision": 1},
            },
        },
    }
    if include_acl:
        obj["_private"]["acl"] = {
            "read": ["owner", "graphe"], "write": ["owner", "graphe"]}
    return obj


def document_object(oid=DOCUMENT_ID, title="Cold chain documentation"):
    return {"@context": CONTEXT, "@type": "Document", "@id": oid, "title": title}


def note_object(oid, title=None, extra=None):
    obj = {"@context": CONTEXT, "@type": "Note", "@id": oid}
    if title is not None:
        obj["title"] = title
    if extra:
        obj.update(extra)
    return obj


def radar_bindings():
    return [
        {"subject": RADAR_ID, "hook": "scan", "behaviour": SCAN_ID, "revision": 1,
         "principal": "graphe", "operations": ["query", "patch"],
         "queryTypes": ["*"], "targets": [RADAR_ID],
         "patchPaths": ["/index", "/lastScan"]},
        {"subject": RADAR_ID, "hook": "search", "behaviour": SEARCH_ID, "revision": 1,
         "principal": "graphe", "operations": []},
        {"subject": RADAR_ID, "hook": "describe", "behaviour": DESCRIBE_ID, "revision": 1,
         "principal": "graphe", "operations": []},
    ]


def graphe_config(extra=None):
    conf = {
        "enabled": True,
        "principal": "graphe",
        "maxNodes": 10000,
        "maxBindings": 2000,
        "maxQueryResults": 2000,
        "maxLoopItems": 500,
        "maxOperationBytes": 2 * 1024 * 1024,
        "maxResultBytes": 2 * 1024 * 1024,
        "maxValueBytes": 2 * 1024 * 1024,
        "bindings": radar_bindings(),
    }
    conf.update(extra or {})
    return conf
