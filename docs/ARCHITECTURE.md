# Morpheus architecture

**16 December 2026** · Experimental Python implementation · Explanatory, non-normative  
[Concepts](CONCEPTS.md) · [Functional design](DESIGN.md) · [Server specification](SPEC.md)

**What must remain available when an application disappears?** For a note
shared by an editor and a map, the answer includes its identity, content and
relationships. For a scheduled task, it also includes the instructions that
change its state and the conditions under which they run.

Morpheus puts those responsibilities in a server that manages one **object
space**. Clients can come and go independently. The server and its operator
take on a corresponding obligation to preserve the space, govern execution
and make recovery possible.

This document describes how Morpheus divides that work. It covers the
implementation in this repository against the 8 December SPEC-5 baseline.
The final section identifies questions that remain open for Zeptosphere.

## 1. The server boundary

An **entity** is the thing people or software care about. Its **object** is
the JSON representation Morpheus stores. Applications agree on what the
fields mean. Morpheus gives them a shared place to address the object, read
and change its state, and invoke its behaviour.

```mermaid
flowchart TD
    A["Applications and editors"] --> H["HTTP interface"]
    P["Agents and provisioning tools"] --> H
    B["Backup and restore client"] --> H
    subgraph M["Morpheus"]
        H --> S["Object storage interface"]
        H --> E["Hook execution"]
        T["Scheduler and work queue"] --> E
        E --> S
    end
    S --> D["Files or MongoDB"]
    E --> X["External services"]
```

The arrows show which components use another component. The storage interface
belongs to Morpheus. The backing store holds the durable records. Media bytes
have a separate recovery path.

| Responsibility | Where it belongs |
| --- | --- |
| Decide how a note looks, which fields a map uses or what an agent should do next | Applications, editors and agents |
| Resolve names, serve representations, process writes and evaluate access rules | Morpheus HTTP interface |
| Associate code with an object and run it when triggered | Object definitions and the Morpheus execution engine |
| Provide credentials, choose trusted code, provision dependencies and recover the installation | Operator |
| Supply external data, search results or model responses | Independently operated services |

Iris edits objects. Proteus provisions them. An agent such as Hermes may
create a task and leave it for the server to process. Each is a client of
the space. Serving a client's static files from Morpheus is a deployment
convenience. The server contract does not require those clients to be bundled.

The [local server example](../README.md#run-morpheus-locally) needs only
Morpheus. The optional [Zeptosphere Quickstart](https://github.com/zeptosphere/quickstart)
assembles a separate installation with pinned dependencies and sample objects.

## 2. What the space preserves

### Identity and placement

The canonical `@id` is the reference clients should keep. A slug gives people
a readable route to the same object. Ordinary reads can also follow recorded
aliases. Writes use the ID in the request path, so a client that reads by
slug should write to the returned ID.

A server address answers a separate question, *where can I reach this
space?* Restoring a collection on a new host can preserve internal references
if its IDs stay intact. Clients still need the new address. The current
server cannot discover where another server now holds an object.

### Structure and meaning

Morpheus requires a common envelope of `@id`, `@type` and `@context` on
ordinary object writes. Beyond that envelope, three parties influence the
shape and meaning of an object.

| Party | What it determines |
| --- | --- |
| Client or hook author | Which fields to create, how to interpret them and which IDs represent relationships |
| Operator | Which type schemas are available and whether unknown types are accepted |
| HTTP write handler | Whether the proposed representation satisfies the configured checks |

The distinction is visible in the [shared note](CONCEPTS.md). A map interprets
`parents` as links and `x` and `y` as coordinates. An editor can preserve these
fields without understanding them. If it replaces the note using only its own
fields, the map loses information. The server cannot reconstruct the missing
relationships from the context or type.

An external JSON Schema can require a list of parent IDs. Checking that each
parent exists, maintaining inverse links and deciding what happens on deletion
remain domain responsibilities. Storing a `Class` object does not activate
schema inference, inheritance or runtime enforcement in this implementation.

## 3. Where changes enter the system

The main consistency boundary lies between an ordinary HTTP write and code
that saves directly through the storage interface.

```mermaid
flowchart TD
    P["Client PUT"] --> V["Request checks and validation"]
    V --> W["Assign version and modification time"]
    W --> D["Storage interface"]
    D -->|"After successful PUT, if configured"| L["Lifecycle hook"]
    L --> H["Hook execution"]
    A["Explicit calls, events and background work"] --> H
    H -->|"Direct save"| D
```

The two paths reach the same store. Only the ordinary PUT path automatically
applies the checks and metadata updates shown above. A direct save does not
start another HTTP write cycle.

| Operation | Consequence for the caller |
| --- | --- |
| Replace an object by PUT | Omitted public fields disappear. Existing `_private` survives if omitted. A supplied `_private` replaces the whole field. |
| Run a lifecycle hook | The initiating write has already been saved. A hook failure leaves that write in place. |
| Save from a hook | Stored values can change without a new version or a fresh type-schema check. |
| Read an existing object | A stricter schema introduced later does not retroactively validate stored records. |

An editor and a map can both read version 7, make different changes and save
in succession. The second writer can overwrite the first writer's changes.
An ordinary PUT has no expected-version precondition. Preserving unfamiliar
fields is useful, but concurrent editors also need a coordination policy.

A version number is therefore an incomplete indicator of change. Morpheus
keeps no general revision archive. The instrument history route fetches market
time series from an external provider. Applications requiring an audit trail
must arrange to retain the relevant events or revisions.

## 4. How an object becomes active

A stored hook associates a name with executable behaviour. The server supplies
the runtime. An object consumes no dedicated process while it waits. A hook
may be defined locally or reference a hook on another object. The engine
resolves shared definitions at invocation time, so editing one definition
can change the behaviour of many objects.

| Trigger | Who initiates execution | Operational consequence |
| --- | --- | --- |
| Explicit call or rendering | A client requests a method or representation | Execution contributes to request latency. |
| Creation or replacement | The HTTP handler invokes a configured lifecycle hook | The initiating write and later side effects can succeed independently. |
| Published event | The event engine scans the space for matching subscriptions | Delivery is synchronous. Slow subscribers delay the publisher. |
| Schedule | The scheduler checks intervals and invokes `onTick` | Saved counters survive restart. Last-run times live in memory. |
| Pending work | A worker selects a pending object with a `work` hook | The worker marks it working before execution. An interruption can leave work needing review. |

The Quickstart heartbeat illustrates the difference between state and
execution. Its Python hook increments `ticks` and explicitly saves the object.
Closing the browser has no effect on the scheduler. Stopping Morpheus pauses
execution. Restarting with the same store recovers the counter, but the
counter cannot tell you how many intervals passed while the server was down.

Python hooks can use storage helpers and configured adapters for publication,
HTTP requests, search and model calls. JavaScript hooks run in a subprocess
and can return `updatedObject` for the engine to save. The two runtimes
offer different capabilities. See [Design](DESIGN.md) for invocation and
persistence rules by trigger.

A business operation can span several of these boundaries. If a hook sends a
notification and then fails before recording completion, retrying it may send
a duplicate. Where that matters, the integration must provide a way to
recognise an operation that has already succeeded.

## 5. Trust and execution

**Use this implementation within a controlled trust boundary.** A principal
who can install Python hooks can supply code that runs in the server process.
Python execution lacks a reliable timeout, memory cap and isolation from the
host. A separate JavaScript process also needs an explicit security policy
before accepting untrusted code.

Three different decisions matter when reviewing a deployment.

- **Who made the request?** Configuration selects the authentication mechanism.
  In development mode a caller can supply `X-Actor`. That assertion alone
  cannot establish an individual's identity.
- **Which representation may they see or change?** Object access rules and
  route checks govern particular operations. Ordinary reads omit the top-level
  `_private` field. Privileged full reads can expose policies and executable
  definitions. Enforcement varies by route.
- **What can the invoked code do?** Hook storage helpers operate below the HTTP
  checks. A hook can affect other objects or contact external services.
  Review shared hook definitions and imported bundles as executable material.

These distinctions apply equally to code supplied by a person, a script or
an AI agent. SPEC-5 §0 identifies security defects that compatibility testing
must not require another implementation to reproduce.

## 6. Changing and recovering a space

### Storage and concurrent access

The file backend publishes each JSON record by replacing a file. This
protects readers from a partially written document. The supplied Unix
launcher also takes a lock in the configured storage directory to keep a
second launcher using that directory from starting. Neither measure makes
a read followed by a write atomic across concurrent requests.

MongoDB is an alternative storage backend. Changing the backend alone leaves
application-level update rules, background work ownership and external side
effects to be addressed separately.

### Planned changes

Suppose the note editor adopts `body` where older notes use `text`. Adding
a schema that requires `body` immediately could prevent clients from saving
older notes. A staged change lets clients read both shapes while the operator
examines and migrates existing records.

1. **Preview** records a plan without changing the selected target objects.
2. **Apply** checks current versions and reports outcomes per object. Inspect
   conflicts and failures before tightening the schema.
3. **Undo** attempts to restore recorded values where checks permit. A later
   version can block reversal. A direct hook save may escape that check.

A migration can finish partially. Undo covers the recorded transformations
within the limits of [SPEC-5 §8](SPEC.md). It cannot retract a notification
already delivered to another system.

### Recovery boundary

The [backup utility](../backup.py) uses the HTTP interface. It exports full
object representations and a manifest, allowing a different storage backend
to receive the same logical records.

| Included in the object bundle | Provision or check separately |
| --- | --- |
| IDs, fields and relationships | Client routing and references to other services |
| Hooks, subscriptions, schedules and access definitions | Trusted runtimes, credentials, type schemas and configuration |
| Media records | Media bytes, normally under `data/media` |
| Manifest describing the export | In-memory scheduler state and the outcome of interrupted external work |

Verification compares object content while ignoring server-assigned
`version` and `lastModified`. A successful comparison establishes a useful
but limited result. It cannot show that a restored hook can reach its
provider or that a media file opens. Review executable content before
restoring it, then check representative reads, media and controlled
activations before resuming normal work.

## 7. Finding the implementation and the contract

The Python modules below show where this implementation makes its choices.
Another server can organise its internals differently and still implement
the same observable contract.

| Concern | Implementation | SPEC-5 |
| --- | --- | --- |
| Startup and capability selection | [Launcher](../server.py), [configuration](../app/config.py) | §1 |
| Objects, naming and representations | [HTTP routes](../app/api.py), [validation](../app/validation/) | §§2, 4–5 |
| Authentication and object policy | [Authentication](../app/auth.py), [sessions](../app/session.py), [access](../app/access.py) | §3 |
| Behaviour and activation | [Hooks](../app/hooks/), [events and scheduler](../app/events/), [work queue](../app/workqueue.py) | §§6–7 |
| Bulk change | [Migrations](../app/migrations/) | §8 |
| Media and instrument data | [HTTP routes](../app/api.py), [instrument history](../app/history.py) | §§9–10 |
| Persistence and portability | [Storage](../app/storage/), [backup implementation](../app/backup.py) | §§2, 11 |
| Optional hosting and metrics | [Mounts](../app/api.py), [observability](../app/observability/) | §12 |

[Design](DESIGN.md) gives the order of operations. [SPEC-5](SPEC.md) defines
the contract. Correct explanatory examples when they conflict with the
specification. For a discrepancy between the specification and the
[conformance suite](../tests/), record it and follow §0 for the judged
profile. Escalate a test that requires an excluded security defect.

The [conformance guide](CONFORMANCE.md) describes how to test another
implementation over HTTP. Passing the suite establishes evidence for
the exercised cases. Record contract amendments in the
[specification change register](CHANGELOG.md).

## Compatibility boundary for SPEC-6

The [agreed decisions](SPEC-REVIEW.md) distinguish an entity's behaviour
from the code that delivers it. Compare client-visible structure, calls,
state changes, errors, events and subscriptions for the declared capabilities.
A static entity can require fewer capabilities than its host provides.
A Rust method can satisfy the same observable promise as a Python hook.

The storage descriptions above explain this implementation. A conforming
server may use graph storage, SQL or files. Moving a particular object to
a different runtime is a separate engineering decision. An unsupported
source language can prevent a migration without preventing interaction.

The target write boundary separates complete replacement from partial edits.
Authorise the operation and its scope, validate the resulting object and
commit the complete change atomically. The current implementation diagrams
describe the earlier PUT path.

## 8. Open architectural questions

The following questions concern possible extensions beyond the current
single-server implementation. They create no compatibility obligations.

- **Identity across servers.** If the fieldwork project moves but its notes
  stay behind, who can announce the new location, and how can clients verify
  the announcement when the old server has disappeared?
- **Consistency.** If two editors and a hook change the same object, which
  updates may be merged and which require explicit conflict resolution?
- **Execution authority.** If an agent installs a shared hook, whose permissions
  should it exercise when a schedule invokes it months later?
- **Recovery.** If two servers can resume the same pending task, how do they
  agree which one should act and recognise work completed before a failure?

These questions follow from the same aim as the shared note example. The
more freely clients and servers can change, the more precisely they must
agree on what it means to preserve an object and continue its work.
