# BEHAVIOUR-INTERFACE-01 — Graphe behaviour interface declaration

**18 December 2026 · declarative convention for Graphe behaviour entities · no Morpheus API,
execution-authority or Graphe-expression change · `docs/SPEC.md` remains SPEC-5**

This document records the interface declaration convention introduced for Graphe behaviour
entities. A behaviour entity is the authoritative source of its interface. The declaration lets
applications, agents and other entities discover, understand and eventually reuse a behaviour
without inspecting its executable `graphe` instructions. It is a declarative convention at the
entity level, not an enforced protocol contract; runtime enforcement of parameter/return types,
automatic effect verification and the Behaviour Radar are out of scope for this phase.

Legacy JavaScript and Python hooks are unchanged.

## 1. Entity shape

Every Graphe behaviour entity carries identity/description, interface and implementation:

```json
{
  "@context": "urn:example:radar:1",
  "@type": "Behaviour",
  "@id": "urn:uuid:80000000-0000-4000-8000-000000000081",
  "name": "Title Radar — scan",
  "description": "Rebuilds the Title Radar index from all visible local objects carrying a title and records the scan time.",
  "interface": {
    "version": "1.0",
    "subject": { "...": "value descriptors" },
    "parameters": {},
    "returns": { "type": "integer", "description": "Number of indexed entities." },
    "effects": ["query", "patch"]
  },
  "graphe": {
    "language": "graphe/0.1",
    "instructions": [ "... existing instructions preserved ..." ]
  }
}
```

Entity-level fields:

| Field | Type | Required | Meaning |
|---|---|---|---|
| `name` | string | yes | Short, human-readable behaviour name. |
| `description` | string | yes | Functional purpose of the behaviour. |
| `interface` | object | yes | Interface contract (below). |
| `graphe` | object | yes | Existing Graphe implementation, preserved unchanged. |

Interface fields:

| Field | Type | Required | Meaning |
|---|---|---|---|
| `version` | string | yes | Format version of the interface declaration (currently `"1.0"`), not the entity revision. |
| `subject` | object | yes | Required or optional properties of the entity the behaviour is attached to. |
| `parameters` | object | yes | Expected content of the Graphe event root (invocation parameters). |
| `returns` | object | yes | Declaration of the returned value. |
| `effects` | array of strings | yes | Governed operations the behaviour may perform. |
| `preconditions` | array of strings | no | Human-readable conditions for successful execution. |
| `examples` | array of objects | no | Informational example invocations and expected results. |

Use empty objects for `subject` and `parameters` when there are no requirements.

## 2. Value descriptors

`subject`, `parameters` and `returns` use one descriptor shape:

```json
{
  "type": "string",
  "description": "Search text.",
  "required": true
}
```

Supported types: `string`, `number` (finite JSON number), `integer` (whole number within
Graphe's numeric range), `boolean`, `null`, `object`, `array`, `entityReference` (canonical
entity reference), `any` (any supported JSON value).

Additional descriptor fields: `properties` (nested descriptors for an object), `items` (element
descriptor for an array), `required` (boolean, default `false`), `description` (human-readable).
This is deliberately not a comprehensive schema language.

## 3. Semantics

- **Subject requirements** describe structural compatibility, not membership of a predefined
  entity class: a behaviour should be reusable across different entity types satisfying its
  `subject` declaration.
- **Parameters** describe the Graphe event root so an application or agent can construct an
  invocation without inspecting `graphe.instructions`.
- **Effects** are descriptive only and use the initial vocabulary `get`, `query`, `patch`,
  `create`, `invoke`. They do not grant permissions and do not replace Morpheus execution
  policies or binding allowlists. An `invoke` effect alone does not prove the invoked behaviour
  is side-effect free.
- **Preconditions and examples** are informational during this experiment, not executable
  assertions.

## 4. Versioning, governance and discovery

- The interface is an ordinary persisted part of the behaviour entity. Editing it creates a new
  entity revision under existing Morpheus versioning.
- Existing revision pinning and behaviour-approval requirements remain applicable: after an
  interface-only edit, the behaviour version is ahead of the operator-approved binding revision
  until the owner approves the new revision through `POST /graphe/admin/approve`. The approval
  updates the binding revision and the subject's hook descriptor as before.
- Discovering a behaviour grants no authority to bind or execute it; discovery obeys ordinary
  entity access permissions.
- `GET /objects?type=Behaviour` and an ordinary Graphe `{"query": {"type": "Behaviour"}}` return
  public projections including `description` and `interface`. An in-process test proves the
  Graphe-query path; the live m1 store holds the implemented behaviours with their interfaces.

## 5. Representative declarations

### Forward flight delay (existing GRAPHE-01 fixture)

```json
{
  "name": "Forward flight delay",
  "description": "Forwards a flight delay notification to the packaging entity.",
  "interface": {
    "version": "1.0",
    "subject": {
      "packaging": {
        "type": "entityReference",
        "description": "Associated packaging entity.",
        "required": true
      }
    },
    "parameters": {
      "minutes": {
        "type": "number",
        "description": "Flight delay in minutes.",
        "required": true
      }
    },
    "returns": {
      "type": "boolean",
      "description": "Whether handling was requested."
    },
    "effects": ["invoke"],
    "preconditions": [
      "The referenced packaging entity must be accessible.",
      "The delay must be non-negative."
    ],
    "examples": [
      {"description": "Notify packaging of a flight delay.", "parameters": {"minutes": 90}, "result": true}
    ]
  }
}
```

The packaging-side `Handle delay` behaviour declares its required `thresholdMinutes`,
`lastDelayMinutes` and `handlingRequested` subject properties, the `minutes` parameter, a
boolean return and effects `["get", "patch"]`.

### Title Radar — scan

```json
{
  "description": "Rebuilds the Title Radar index from all visible local objects carrying a title and records the scan time.",
  "interface": {
    "version": "1.0",
    "subject": {
      "index": {
        "type": "array",
        "description": "Current searchable index.",
        "required": true,
        "items": {
          "type": "object",
          "description": "Index entry.",
          "properties": {
            "entity": {"type": "entityReference", "description": "Canonical identity of the indexed entity."},
            "type": {"type": "string", "description": "Entity @type."},
            "title": {"type": "string", "description": "Indexed title."}
          }
        }
      },
      "lastScan": {
        "type": "any",
        "required": false,
        "description": "UTC ISO 8601 time of the last completed scan, or null before the first scan."
      }
    },
    "parameters": {},
    "returns": {"type": "integer", "description": "Number of indexed entities."},
    "effects": ["query", "patch"],
    "preconditions": [
      "The Graphe principal must be able to see local objects carrying a title."
    ],
    "examples": [
      {"description": "Rebuild the index from the local object space.", "parameters": {}, "result": 3}
    ]
  }
}
```

### Title Radar — search

```json
{
  "description": "Returns Title Radar index entries whose title contains the supplied text, ignoring case.",
  "interface": {
    "version": "1.0",
    "subject": {"index": {"type": "array", "required": true, "description": "Current searchable index."}},
    "parameters": {
      "text": {"type": "string", "description": "Search text.", "required": true}
    },
    "returns": {
      "type": "array",
      "description": "Matching index entries.",
      "items": {
        "type": "object",
        "description": "Index entry.",
        "properties": {
          "entity": {"type": "entityReference", "description": "Canonical identity of the indexed entity."},
          "type": {"type": "string", "description": "Entity @type."},
          "title": {"type": "string", "description": "Indexed title."}
        }
      }
    },
    "effects": [],
    "examples": [
      {"description": "Find entries about cold climates.", "parameters": {"text": "COLD"},
       "result": [{"entity": "urn:uuid:example", "type": "Note", "title": "Travelling in cold climates"}]}
    ]
  }
}
```

### Title Radar — describe

```json
{
  "description": "Returns a structured description of the Title Radar, its capabilities and the current index state.",
  "interface": {
    "version": "1.0",
    "subject": {"index": {"type": "array", "required": true}, "lastScan": {"type": "any", "required": false}},
    "parameters": {},
    "returns": {
      "type": "object",
      "description": "Structured description of the Radar.",
      "properties": {
        "name": {"type": "string", "description": "Radar name."},
        "type": {"type": "string", "description": "Entity type."},
        "scope": {"type": "string", "description": "Discovery scope."},
        "capabilities": {"type": "array", "description": "Supported search capabilities.", "items": {"type": "string"}},
        "indexSize": {"type": "integer", "description": "Number of entries in the index."},
        "lastScan": {"type": "any", "description": "UTC ISO 8601 time of the last completed scan, or null."},
        "search": {"type": "object", "description": "Search hook description."}
      }
    },
    "effects": [],
    "examples": [
      {"description": "Describe an indexed Radar.", "parameters": {},
       "result": {"name": "Title Radar", "type": "Radar", "scope": "local",
                  "capabilities": ["titleSearch"], "indexSize": 3,
                  "lastScan": "2026-12-18T17:06:47Z"}}
    ]
  }
}
```

Two further live behaviours carry declarations: **Query notes** (subject `{}`, parameters `{}`,
returns an array of integer Note versions, effects `["query"]`) and **Fetch hello world
messages** (optional `messages` object on the subject, no parameters, object return with
`fromM2`, `fromM3` and `subjectVersion`, effects `["get", "patch"]`).

## 6. Retrofit and tests

- Live m1 Graphe behaviour entities were updated through ordinary `PUT` followed by
  `POST /graphe/admin/approve` for the new revision; instructions were not changed.
- Test and demo fixtures (`tests/graphe_support.py`, `tests/radar_support.py`) now carry
  declarations; the Forward flight delay, Handle delay and three Title Radar behaviours have
  accurate declarations, and generic test scaffolds carry a minimal declaration.
- `tests/test_radar.py` includes `test_behaviour_interfaces_are_discoverable_via_graphe_query`
  (ordinary Graphe `query` of `Behaviour`, assert description/interface fields) and
  `test_interface_update_is_a_new_revision_subject_to_approval` (interface edit → entity
  revision bump → `GRAPHE_BEHAVIOUR_REVISION` until approval → approval updates the binding and
  hook descriptor).
- Full suite: **161 passed** (previously 159; two new acceptance tests).
