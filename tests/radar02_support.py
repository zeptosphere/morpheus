"""Shared fixtures for RADAR-02 — Relationship Radar."""
import copy

RADAR_ID = "urn:uuid:80000000-0000-4000-8000-000000000010"
SCAN_ID = "urn:uuid:80000000-0000-4000-8000-000000000088"
INCOMING_ID = "urn:uuid:80000000-0000-4000-8000-000000000089"
OUTGOING_ID = "urn:uuid:80000000-0000-4000-8000-000000000090"
UNRESOLVED_ID = "urn:uuid:80000000-0000-4000-8000-000000000091"
DESCRIBE_ID = "urn:uuid:80000000-0000-4000-8000-000000000092"
DISCOVER_ID = "urn:uuid:80000000-0000-4000-8000-000000000095"

CONTEXT = "urn:example:radar02:1"

CUSTOMER = "urn:uuid:22222222-2222-4222-8222-222222222222"
SHIPMENT = "urn:uuid:11111111-1111-4111-8111-111111111111"
PARTNER = "urn:uuid:33333333-3333-4333-8333-333333333333"
SUPPLIER = "urn:uuid:44444444-4444-4444-8444-444444444444"
INVOICE = "urn:uuid:66666666-6666-4666-8666-666666666666"
HIDDEN = "urn:uuid:55555555-5555-4555-8555-555555555555"
UNRESOLVED = "urn:uuid:99999999-9999-4999-8999-999999999999"

CAPABILITIES = ["incomingRelationships", "outgoingRelationships", "unresolvedRelationships"]

EXCLUDED_PATHS = ["/@id", "/@context", "/slug", "/route", "/source"]


def _ref(root, path):
    return {"ref": {"root": root, "path": path}}


def scan_payload():
    return {
        "language": "graphe/0.1",
        "instructions": [
            {"let": {"name": "entities", "value": {"filter": {
                "items": {"query": {}},
                "as": "entity",
                "where": {"not": {"equal": [
                    _ref("vars", "/entity/@id"), _ref("self", "/@id")]}},
            }}}},
            {"let": {"name": "identities", "value": {"map": {
                "items": _ref("vars", "/entities"), "as": "entity",
                "value": _ref("vars", "/entity/@id"),
            }}}},
            {"let": {"name": "excluded", "value": {"literal": EXCLUDED_PATHS}}},
            {"let": {"name": "leaves", "value": {"flatMap": {
                "items": _ref("vars", "/entities"),
                "as": "entity",
                "value": {"map": {
                    "items": {"walk": _ref("vars", "/entity")},
                    "as": "leaf",
                    "value": {"object": {
                        "source": _ref("vars", "/entity/@id"),
                        "path": _ref("vars", "/leaf/path"),
                        "value": _ref("vars", "/leaf/value"),
                    }},
                }},
            }}}},
            {"let": {"name": "publicLeaves", "value": {"filter": {
                "items": _ref("vars", "/leaves"),
                "as": "leaf",
                "where": {"not": {"member": {
                    "value": _ref("vars", "/leaf/path"),
                    "items": _ref("vars", "/excluded"),
                }}},
            }}}},
            {"let": {"name": "references", "value": {"filter": {
                "items": _ref("vars", "/publicLeaves"),
                "as": "leaf",
                "where": {"isReference": _ref("vars", "/leaf/value")},
            }}}},
            {"let": {"name": "entries", "value": {"map": {
                "items": _ref("vars", "/references"),
                "as": "reference",
                "value": {"object": {
                    "source": _ref("vars", "/reference/source"),
                    "target": _ref("vars", "/reference/value"),
                    "path": _ref("vars", "/reference/path"),
                    "resolved": {"member": {
                        "value": _ref("vars", "/reference/value"),
                        "items": _ref("vars", "/identities"),
                    }},
                }},
            }}}},
            {"let": {"name": "unresolved", "value": {"filter": {
                "items": _ref("vars", "/entries"),
                "as": "entry",
                "where": {"equal": [_ref("vars", "/entry/resolved"), {"literal": False}]},
            }}}},
            {"let": {"name": "statistics", "value": {"object": {
                "entitiesScanned": {"count": _ref("vars", "/entities")},
                "relationshipsFound": {"count": _ref("vars", "/entries")},
                "unresolvedRelationships": {"count": _ref("vars", "/unresolved")},
            }}}},
            {"patch": {
                "target": _ref("self", "/@id"),
                "document": {"array": [
                    {"object": {"op": "replace", "path": "/index",
                                "value": _ref("vars", "/entries")}},
                    {"object": {"op": "replace", "path": "/statistics",
                                "value": _ref("vars", "/statistics")}},
                    {"object": {"op": "replace", "path": "/lastScan",
                                "value": {"now": {}}}},
                ]},
            }},
            {"return": _ref("vars", "/statistics")},
        ],
    }


def _entity_filter(field):
    return {"filter": {
        "items": _ref("self", "/index"), "as": "entry",
        "where": {"equal": [_ref("vars", "/entry/" + field),
                            _ref("event", "/entity")]},
    }}


def incoming_payload():
    return {"language": "graphe/0.1", "instructions": [{"return": _entity_filter("target")}]}


def outgoing_payload():
    return {"language": "graphe/0.1", "instructions": [{"return": _entity_filter("source")}]}


def unresolved_payload():
    return {"language": "graphe/0.1", "instructions": [
        {"return": {"filter": {
            "items": _ref("self", "/index"), "as": "entry",
            "where": {"equal": [_ref("vars", "/entry/resolved"), {"literal": False}]},
        }}},
    ]}


def describe_payload():
    return {"language": "graphe/0.1", "instructions": [
        {"return": {"object": {
            "radar": _ref("self", "/@id"),
            "name": _ref("self", "/name"),
            "capabilities": _ref("self", "/capabilities"),
            "discoveryCapabilities": _ref("self", "/capabilities"),
            "scope": _ref("self", "/scope"),
            "lastScan": _ref("self", "/lastScan"),
            "statistics": _ref("self", "/statistics"),
        }}},
    ]}


def _subject():
    return {
        "index": {"type": "array", "description": "Current relationship index.", "required": True,
                  "items": {"type": "object", "description": "Relationship entry.",
                            "properties": {
                                "source": {"type": "entityReference"},
                                "target": {"type": "string"},
                                "path": {"type": "string"},
                                "resolved": {"type": "boolean"}}}},
        "statistics": {"type": "object", "required": True,
                       "description": "Scan statistics.",
                       "properties": {"entitiesScanned": {"type": "integer"},
                                      "relationshipsFound": {"type": "integer"},
                                      "unresolvedRelationships": {"type": "integer"}}},
        "lastScan": {"type": "any", "required": False,
                     "description": "UTC ISO 8601 time of the last completed scan, or null."},
    }


def discover_payload():
    return {
        "language": "graphe/0.1",
        "instructions": [
            {"if": {"equal": [_ref("event", "/capability"), {"literal": "incomingRelationships"}]},
             "then": [
                 {"let": {"name": "results", "value": {"invoke": {
                     "target": _ref("self", "/@id"), "hook": "incoming",
                     "params": {"object": {"entity": _ref("event", "/parameters/entity")}},
                 }}}},
                 {"return": {"object": {
                     "capability": _ref("event", "/capability"),
                     "radar": _ref("self", "/@id"),
                     "lastScan": _ref("self", "/lastScan"),
                     "results": _ref("vars", "/results"),
                 }}},
             ],
             "else": [
                 {"if": {"equal": [_ref("event", "/capability"),
                                    {"literal": "outgoingRelationships"}]},
                  "then": [
                      {"let": {"name": "results", "value": {"invoke": {
                          "target": _ref("self", "/@id"), "hook": "outgoing",
                          "params": {"object": {"entity": _ref("event", "/parameters/entity")}},
                      }}}},
                      {"return": {"object": {
                          "capability": _ref("event", "/capability"),
                          "radar": _ref("self", "/@id"),
                          "lastScan": _ref("self", "/lastScan"),
                          "results": _ref("vars", "/results"),
                      }}},
                  ],
                  "else": [
                      {"if": {"equal": [_ref("event", "/capability"),
                                         {"literal": "unresolvedRelationships"}]},
                       "then": [
                           {"let": {"name": "results", "value": {"invoke": {
                               "target": _ref("self", "/@id"), "hook": "unresolved",
                               "params": {"object": {}},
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
                  ]},
             ]},
        ],
    }


INTERFACES = {
    DISCOVER_ID: {
        "description": "Executes incomingRelationships, outgoingRelationships or unresolvedRelationships through the Relationship Radar's existing hooks.",
        "interface": {
            "version": "1.0",
            "subject": _subject(),
            "parameters": {"capability": {"type": "string", "required": True},
                           "parameters": {"type": "object", "required": True}},
            "returns": {"type": "object", "description": "Discovery response with provenance."},
            "effects": ["invoke"],
        },
    },
    SCAN_ID: {
        "description": "Rebuilds the Relationship Radar index by recursively walking public entity properties for canonical entity references.",
        "interface": {
            "version": "1.0", "subject": _subject(), "parameters": {},
            "returns": {"type": "object", "description": "Scan statistics.",
                        "properties": {"entitiesScanned": {"type": "integer"},
                                       "relationshipsFound": {"type": "integer"},
                                       "unresolvedRelationships": {"type": "integer"}}},
            "effects": ["query", "patch"],
            "preconditions": ["The Graphe principal must be able to see the entities in scope."],
        },
    },
    INCOMING_ID: {
        "description": "Finds all relationship entries whose target equals the supplied entity id.",
        "interface": {
            "version": "1.0", "subject": _subject(),
            "parameters": {"entity": {"type": "entityReference", "description": "Target entity id.", "required": True}},
            "returns": {"type": "array", "description": "Incoming relationship entries."},
            "effects": [],
        },
    },
    OUTGOING_ID: {
        "description": "Finds all relationship entries whose source equals the supplied entity id.",
        "interface": {
            "version": "1.0", "subject": _subject(),
            "parameters": {"entity": {"type": "entityReference", "description": "Source entity id.", "required": True}},
            "returns": {"type": "array", "description": "Outgoing relationship entries."},
            "effects": [],
        },
    },
    UNRESOLVED_ID: {
        "description": "Finds all relationship entries whose targets were not discovered within the scan scope.",
        "interface": {
            "version": "1.0", "subject": _subject(), "parameters": {},
            "returns": {"type": "array", "description": "Unresolved relationship entries."},
            "effects": [],
        },
    },
    DESCRIBE_ID: {
        "description": "Describes the Relationship Radar capabilities, scope and current knowledge.",
        "interface": {
            "version": "1.0", "subject": _subject(), "parameters": {},
            "returns": {"type": "object", "description": "Radar description and statistics."},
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


def radar_object(acl=None):
    obj = {
        "@context": CONTEXT,
        "@type": "Radar",
        "@id": RADAR_ID,
        "name": "Relationship Radar",
        "description": "Discovers and indexes relationships between entities.",
        "scope": "local",
        "capabilities": list(CAPABILITIES),
        "lastScan": None,
        "statistics": {"entitiesScanned": 0, "relationshipsFound": 0,
                       "unresolvedRelationships": 0},
        "index": [],
        "_private": {"hooks": {
            "scan": {"runtime": "graphe", "behaviour": SCAN_ID, "revision": 1},
            "incoming": {"runtime": "graphe", "behaviour": INCOMING_ID, "revision": 1},
            "outgoing": {"runtime": "graphe", "behaviour": OUTGOING_ID, "revision": 1},
            "unresolved": {"runtime": "graphe", "behaviour": UNRESOLVED_ID, "revision": 1},
            "describe": {"runtime": "graphe", "behaviour": DESCRIBE_ID, "revision": 1},
        }},
    }
    if acl is not None:
        obj["_private"]["acl"] = copy.deepcopy(acl)
    return obj


def demo_entities():
    return [
        {"@context": CONTEXT, "@type": "Customer", "@id": CUSTOMER, "name": "Acme Customer"},
        {"@context": CONTEXT, "@type": "Supplier", "@id": SUPPLIER, "name": "Supplier One"},
        {"@context": CONTEXT, "@type": "Supplier", "@id": HIDDEN, "name": "Hidden Supplier",
         "_private": {"acl": {"read": ["owner"], "write": ["owner"]},
                      "secretRef": CUSTOMER}},
        {"@context": CONTEXT, "@type": "Shipment", "@id": SHIPMENT,
         "name": "Shipment S-001", "slug": "shipments/s-001",
         "customer": CUSTOMER,
         "partner": PARTNER,
         "billing": {"payer": CUSTOMER, "address": {"country": "NL"}},
         "items": [{"sku": "A1", "supplier": SUPPLIER},
                   {"sku": "B2", "supplier": SUPPLIER}],
         "legacyOwner": UNRESOLVED,
         "website": "https://example.com/shipments/s-001",
         "code": "urn:bad",
         "_private": {"secretRef": CUSTOMER}},
        {"@context": CONTEXT, "@type": "Partner", "@id": PARTNER,
         "name": "Partner Co", "primaryShipment": SHIPMENT},
        {"@context": CONTEXT, "@type": "Invoice", "@id": INVOICE,
         "name": "Invoice 1", "issuedBy": PARTNER, "billedTo": CUSTOMER},
    ]


def bindings():
    return [
        {"subject": RADAR_ID, "hook": "scan", "behaviour": SCAN_ID, "revision": 1,
         "principal": "graphe", "operations": ["query", "patch"],
         "queryTypes": ["*"], "targets": [RADAR_ID],
         "patchPaths": ["/index", "/statistics", "/lastScan"]},
        {"subject": RADAR_ID, "hook": "incoming", "behaviour": INCOMING_ID,
         "revision": 1, "principal": "graphe", "operations": []},
        {"subject": RADAR_ID, "hook": "outgoing", "behaviour": OUTGOING_ID,
         "revision": 1, "principal": "graphe", "operations": []},
        {"subject": RADAR_ID, "hook": "unresolved", "behaviour": UNRESOLVED_ID,
         "revision": 1, "principal": "graphe", "operations": []},
        {"subject": RADAR_ID, "hook": "describe", "behaviour": DESCRIBE_ID,
         "revision": 1, "principal": "graphe", "operations": []},
    ]


def graphe_config(extra=None):
    conf = {
        "enabled": True,
        "principal": "graphe",
        "maxNodes": 300000,
        "maxBindings": 150000,
        "maxQueryResults": 2000,
        "maxLoopItems": 30000,
        "maxOperationBytes": 8 * 1024 * 1024,
        "maxResultBytes": 8 * 1024 * 1024,
        "maxValueBytes": 8 * 1024 * 1024,
        "timeoutSeconds": 30.0,
        "bindings": bindings(),
    }
    conf.update(extra or {})
    return conf
