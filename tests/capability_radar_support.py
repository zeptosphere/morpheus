"""Shared fixtures for the CAPABILITY-RADAR-01 experiment."""
import copy

CAPABILITY_RADAR_ID = "urn:uuid:80000000-0000-4000-8000-000000000009"
CAP_SCAN_ID = "urn:uuid:80000000-0000-4000-8000-000000000084"
CAP_SEARCH_ID = "urn:uuid:80000000-0000-4000-8000-000000000085"
CAP_INSPECT_ID = "urn:uuid:80000000-0000-4000-8000-000000000086"
CAP_DESCRIBE_ID = "urn:uuid:80000000-0000-4000-8000-000000000087"
CAP_DISCOVER_ID = "urn:uuid:80000000-0000-4000-8000-000000000094"

CONTEXT = "urn:example:capability-radar:1"

TEXT_ID = "urn:uuid:83000000-0000-4000-8000-000000000001"
TRANSLATOR_ID = "urn:uuid:83000000-0000-4000-8000-000000000002"
STOCK_ID = "urn:uuid:83000000-0000-4000-8000-000000000003"
TRAVEL_ID = "urn:uuid:83000000-0000-4000-8000-000000000004"
LEGACY_ID = "urn:uuid:83000000-0000-4000-8000-000000000005"
HIDDEN_ID = "urn:uuid:83000000-0000-4000-8000-000000000006"
PLAIN_ID = "urn:uuid:83000000-0000-4000-8000-000000000007"


def radar_capabilities():
    return [
        {"hook": "scan",
         "description": "Discover entities declaring capabilities and rebuild the capability index.",
         "parameters": {}, "returns": "integer", "sideEffects": True},
        {"hook": "search",
         "description": "Find capabilities by hook name or description.",
         "parameters": {"text": "string"}, "returns": "array", "sideEffects": False},
        {"hook": "inspect",
         "description": "Return the interface of a particular capability.",
         "parameters": {"entity": "entityReference", "hook": "string"},
         "returns": "object", "sideEffects": False},
        {"hook": "describe",
         "description": "Describe the Capability Radar and its coverage.",
         "parameters": {}, "returns": "object", "sideEffects": False},
    ]


def scan_payload():
    return {
        "language": "graphe/0.1",
        "instructions": [
            {"let": {"name": "entities", "value": {"query": {}}}},
            {"let": {"name": "declared", "value": {"filter": {
                "items": {"ref": {"root": "vars", "path": "/entities"}},
                "as": "entity",
                "where": {"exists": {"ref": {"root": "vars",
                                             "path": "/entity/capabilities/0/hook"}}},
            }}}},
            {"let": {"name": "entries", "value": {"flatMap": {
                "items": {"ref": {"root": "vars", "path": "/declared"}},
                "as": "entity",
                "value": {"map": {
                    "items": {"ref": {"root": "vars", "path": "/entity/capabilities"}},
                    "as": "cap",
                    "value": {"object": {
                        "entity": {"ref": {"root": "vars", "path": "/entity/@id"}},
                        "type": {"ref": {"root": "vars", "path": "/entity/@type"}},
                        "hook": {"ref": {"root": "vars", "path": "/cap/hook"}},
                        "description": {"ref": {"root": "vars", "path": "/cap/description"}},
                        "parameters": {"ref": {"root": "vars", "path": "/cap/parameters"}},
                        "returns": {"ref": {"root": "vars", "path": "/cap/returns"}},
                        "sideEffects": {"ref": {"root": "vars", "path": "/cap/sideEffects"}},
                    }},
                }},
            }}}},
            {"patch": {
                "target": {"literal": CAPABILITY_RADAR_ID},
                "document": {"array": [
                    {"object": {"op": "replace", "path": "/index",
                                "value": {"ref": {"root": "vars", "path": "/entries"}}}},
                    {"object": {"op": "replace", "path": "/lastScan",
                                "value": {"now": {}}}},
                ]},
            }},
            {"return": {"count": {"ref": {"root": "vars", "path": "/entries"}}}},
        ],
    }


def search_payload():
    return {
        "language": "graphe/0.1",
        "instructions": [
            {"return": {"distinct": {"concat": [
                {"filter": {
                    "items": {"ref": {"root": "self", "path": "/index"}},
                    "as": "cap",
                    "where": {"contains": {
                        "text": {"ref": {"root": "vars", "path": "/cap/hook"}},
                        "value": {"ref": {"root": "event", "path": "/text"}},
                        "ignoreCase": True,
                    }},
                }},
                {"filter": {
                    "items": {"ref": {"root": "self", "path": "/index"}},
                    "as": "cap",
                    "where": {"contains": {
                        "text": {"ref": {"root": "vars", "path": "/cap/description"}},
                        "value": {"ref": {"root": "event", "path": "/text"}},
                        "ignoreCase": True,
                    }},
                }},
            ]}}},
        ],
    }


def inspect_payload():
    return {
        "language": "graphe/0.1",
        "instructions": [
            {"let": {"name": "byEntity", "value": {"filter": {
                "items": {"ref": {"root": "self", "path": "/index"}},
                "as": "cap",
                "where": {"equal": [
                    {"ref": {"root": "vars", "path": "/cap/entity"}},
                    {"ref": {"root": "event", "path": "/entity"}},
                ]},
            }}}},
            {"let": {"name": "matches", "value": {"filter": {
                "items": {"ref": {"root": "vars", "path": "/byEntity"}},
                "as": "cap",
                "where": {"equal": [
                    {"ref": {"root": "vars", "path": "/cap/hook"}},
                    {"ref": {"root": "event", "path": "/hook"}},
                ]},
            }}}},
            {"if": {"greaterThan": [
                {"count": {"ref": {"root": "vars", "path": "/matches"}}}, 0]},
             "then": [{"return": {"ref": {"root": "vars", "path": "/matches/0"}}}],
             "else": [{"return": {"object": {}}}]},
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
                "coveredEntities": {"count": {"distinct": {"map": {
                    "items": {"ref": {"root": "self", "path": "/index"}},
                    "as": "cap",
                    "value": {"ref": {"root": "vars", "path": "/cap/entity"}},
                }}}},
                "lastScan": {"ref": {"root": "self", "path": "/lastScan"}},
                "discoveryCapabilities": {"literal": ["capabilitySearch"]},
            }}},
        ],
    }


def _capability_entry_descriptor():
    return {
        "type": "object",
        "description": "Capability index entry.",
        "properties": {
            "entity": {"type": "entityReference", "description": "Entity offering the capability."},
            "type": {"type": "string", "description": "Entity @type."},
            "hook": {"type": "string", "description": "Hook name (capability name)."},
            "description": {"type": "string", "description": "Capability description."},
            "parameters": {"type": "object", "description": "Parameter type declarations."},
            "returns": {"type": "string", "description": "Return type declaration."},
            "sideEffects": {"type": "boolean", "description": "Declared side-effect flag."},
        },
    }


def _radar_subject():
    return {
        "index": {"type": "array", "description": "Current capability index.", "required": True,
                  "items": _capability_entry_descriptor()},
        "lastScan": {"type": "any", "required": False,
                     "description": "UTC ISO 8601 time of the last completed scan, or null."},
    }


def discover_payload():
    return {
        "language": "graphe/0.1",
        "instructions": [
            {"if": {"equal": [{"ref": {"root": "event", "path": "/capability"}},
                              {"literal": "capabilitySearch"}]},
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


CAPABILITY_INTERFACES = {
    CAP_DISCOVER_ID: {
        "description": "Executes a structured capabilitySearch discovery request through the Capability Radar's existing search hook.",
        "interface": {
            "version": "1.0",
            "subject": {"index": {"type": "array", "required": True},
                        "lastScan": {"type": "any", "required": False}},
            "parameters": {"capability": {"type": "string", "required": True},
                           "parameters": {"type": "object", "required": True}},
            "returns": {"type": "object", "description": "Discovery response with provenance."},
            "effects": ["invoke"],
        },
    },
    CAP_SCAN_ID: {
        "description": "Discovers entities declaring capabilities and rebuilds the Capability Radar index.",
        "interface": {
            "version": "1.0", "subject": _radar_subject(), "parameters": {},
            "returns": {"type": "integer", "description": "Number of capability entries indexed."},
            "effects": ["query", "patch"],
            "preconditions": ["The Graphe principal must be able to see entities declaring capabilities."],
            "examples": [{"description": "Rebuild the capability index.", "parameters": {}, "result": 3}],
        },
    },
    CAP_SEARCH_ID: {
        "description": "Finds capability entries whose hook name or description contains the supplied text, ignoring case.",
        "interface": {
            "version": "1.0", "subject": _radar_subject(),
            "parameters": {"text": {"type": "string", "description": "Search text.", "required": True}},
            "returns": {"type": "array", "description": "Distinct matching capability entries.",
                        "items": _capability_entry_descriptor()},
            "effects": [],
            "examples": [{"description": "Find text translation capabilities.",
                          "parameters": {"text": "translate"},
                          "result": [{"entity": "urn:uuid:example", "type": "Translator",
                                      "hook": "translate", "description": "Translate text into another language",
                                      "parameters": {"text": "string", "language": "string"},
                                      "returns": "string", "sideEffects": False}]}],
        },
    },
    CAP_INSPECT_ID: {
        "description": "Returns the interface of a particular capability identified by entity and hook.",
        "interface": {
            "version": "1.0", "subject": _radar_subject(),
            "parameters": {
                "entity": {"type": "entityReference", "description": "Entity offering the capability.", "required": True},
                "hook": {"type": "string", "description": "Hook name of the capability.", "required": True},
            },
            "returns": {"type": "object", "description": "Matching capability entry, or an empty object if none matches."},
            "effects": [],
        },
    },
    CAP_DESCRIBE_ID: {
        "description": "Describes the Capability Radar and its coverage.",
        "interface": {
            "version": "1.0", "subject": _radar_subject(), "parameters": {},
            "returns": {"type": "object", "description": "Radar description and coverage.",
                        "properties": {
                            "name": {"type": "string"}, "type": {"type": "string"},
                            "scope": {"type": "string"}, "capabilities": {"type": "array"},
                            "indexSize": {"type": "integer"}, "coveredEntities": {"type": "integer"},
                            "lastScan": {"type": "any"}}},
            "effects": [],
        },
    },
}


def behaviour_object(oid, name, payload):
    meta = CAPABILITY_INTERFACES[oid]
    return {
        "@context": CONTEXT,
        "@type": "Behaviour",
        "@id": oid,
        "name": name,
        "description": meta["description"],
        "interface": copy.deepcopy(meta["interface"]),
        "graphe": copy.deepcopy(payload),
    }


def capability_radar_object():
    return {
        "@context": CONTEXT,
        "@type": "Radar",
        "@id": CAPABILITY_RADAR_ID,
        "name": "Capability Radar",
        "scope": "local",
        "capabilities": radar_capabilities(),
        "index": [],
        "lastScan": None,
        "_private": {"hooks": {
            "scan": {"runtime": "graphe", "behaviour": CAP_SCAN_ID, "revision": 1},
            "search": {"runtime": "graphe", "behaviour": CAP_SEARCH_ID, "revision": 1},
            "inspect": {"runtime": "graphe", "behaviour": CAP_INSPECT_ID, "revision": 1},
            "describe": {"runtime": "graphe", "behaviour": CAP_DESCRIBE_ID, "revision": 1},
        }},
    }


def capability_object(oid, typ, name, caps, extra=None):
    obj = {"@context": CONTEXT, "@type": typ, "@id": oid, "name": name, "capabilities": caps}
    if extra:
        obj.update(extra)
    return obj


def demo_capability_entities():
    return [
        capability_object(TEXT_ID, "TextProcessor", "Text tools", [
            {"hook": "toMarkdown", "description": "Convert plain text to Markdown",
             "parameters": {"text": "string"}, "returns": "string", "sideEffects": False},
            {"hook": "summarise", "description": "Summarise a long text into a short abstract",
             "parameters": {"text": "string"}, "returns": "string", "sideEffects": False},
        ]),
        capability_object(TRANSLATOR_ID, "Translator", "Translator", [
            {"hook": "translate", "description": "Translate text into another language",
             "parameters": {"text": "string", "language": "string"}, "returns": "string",
             "sideEffects": False},
        ]),
        capability_object(STOCK_ID, "StockQuote", "Stock quotes", [
            {"hook": "getQuote", "description": "Retrieve the current stock price for a ticker",
             "parameters": {"symbol": "string"}, "returns": "number", "sideEffects": False},
        ]),
        capability_object(TRAVEL_ID, "TravelPlanner", "Travel planner", [
            {"hook": "createItinerary",
             "description": "Create a travel itinerary for a destination and dates",
             "parameters": {"destination": "string", "days": "integer"},
             "returns": "object", "sideEffects": False},
        ]),
        capability_object(LEGACY_ID, "LegacyService", "Legacy service", ["legacySearch"]),
        capability_object(HIDDEN_ID, "HiddenService", "Hidden service", [
            {"hook": "secret", "description": "Hidden capability", "parameters": {},
             "returns": "string", "sideEffects": False},
        ], {"_private": {"acl": {"read": ["owner"], "write": ["owner"]}}}),
        {"@context": CONTEXT, "@type": "Plain", "@id": PLAIN_ID, "name": "Plain entity"},
    ]


def capability_bindings():
    return [
        {"subject": CAPABILITY_RADAR_ID, "hook": "scan", "behaviour": CAP_SCAN_ID, "revision": 1,
         "principal": "graphe", "operations": ["query", "patch"],
         "queryTypes": ["*"], "targets": [CAPABILITY_RADAR_ID],
         "patchPaths": ["/index", "/lastScan"]},
        {"subject": CAPABILITY_RADAR_ID, "hook": "search", "behaviour": CAP_SEARCH_ID,
         "revision": 1, "principal": "graphe", "operations": []},
        {"subject": CAPABILITY_RADAR_ID, "hook": "inspect", "behaviour": CAP_INSPECT_ID,
         "revision": 1, "principal": "graphe", "operations": []},
        {"subject": CAPABILITY_RADAR_ID, "hook": "describe", "behaviour": CAP_DESCRIBE_ID,
         "revision": 1, "principal": "graphe", "operations": []},
    ]


def graphe_config(extra=None):
    conf = {
        "enabled": True,
        "principal": "graphe",
        "maxNodes": 20000,
        "maxBindings": 4000,
        "maxQueryResults": 2000,
        "maxLoopItems": 2000,
        "maxOperationBytes": 4 * 1024 * 1024,
        "maxResultBytes": 4 * 1024 * 1024,
        "maxValueBytes": 4 * 1024 * 1024,
        "bindings": capability_bindings(),
    }
    conf.update(extra or {})
    return conf
