"""Shared fixtures for the RADAR-01 Title Radar experiment."""
import copy

RADAR_ID = "urn:uuid:80000000-0000-4000-8000-000000000008"
SCAN_ID = "urn:uuid:80000000-0000-4000-8000-000000000081"
SEARCH_ID = "urn:uuid:80000000-0000-4000-8000-000000000082"
DESCRIBE_ID = "urn:uuid:80000000-0000-4000-8000-000000000083"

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
                "name": {"ref": {"root": "self", "path": "/name"}},
                "type": {"ref": {"root": "self", "path": "/@type"}},
                "scope": {"ref": {"root": "self", "path": "/scope"}},
                "capabilities": {"ref": {"root": "self", "path": "/capabilities"}},
                "indexSize": {"count": {"ref": {"root": "self", "path": "/index"}}},
                "lastScan": {"ref": {"root": "self", "path": "/lastScan"}},
                "search": {"literal": {
                    "hook": "search",
                    "parameter": "text",
                    "matching": "case-insensitive substring on title",
                }},
            }}},
        ],
    }


def behaviour_object(oid, name, payload):
    return {
        "@context": CONTEXT,
        "@type": "Behaviour",
        "@id": oid,
        "name": name,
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
