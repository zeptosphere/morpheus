# Morpheus — Architecture

**Sodea · Architectural description · 8 December 2026**  
**Behavioural baseline:** Morpheus SPEC-5, server-only reconstruction contract  
**Status:** explanatory, non-normative; current architecture distinguished from proposed direction

> Morpheus provides a persistent space of independently identifiable objects that can hold information, execute behaviour and interact with other objects and external systems. Applications are clients of that space, rather than its owners.

## 1. Purpose and scope

Morpheus is the object server of Sodea. Its purpose is to make information and associated behaviour available independently of the applications through which people or agents use them. A note, a project item, a sensor reading or a research task can inhabit the same space without requiring the server to be redesigned for each application.

The architectural interest is not that Morpheus replaces a database with JSON, or that it makes application generation easier. Those capabilities exist elsewhere. The interesting proposition is that **persistent identity, evolving state and executable behaviour can be associated with the same object and remain available across application boundaries**. An agent can create an object that subsequently participates in a process without the original agent or application having to remain present.

This proposition is an architectural direction, not a claim that the current implementation provides arbitrary autonomous agents, universal interoperability or distributed computing.

### 1.1 System context

```mermaid
flowchart TB
    H[Human] --> F[Fountain: object editor]
    H --> A[Independent applications]
    E[Hermes: AI agent] --> API
    M[Mixer: scripted operations] --> API
    F --> API
    A --> API
    subgraph MORPHEUS[Morpheus server]
        API[HTTP object interface]
        OS[Persistent object space]
        EX[Behaviour execution]
        API --> OS
        API --> EX
        EX <--> OS
    end
    EX --> S[External APIs, AI and information services]
```

Fountain, Hermes and Mixer are shown as Sodea components based on the established project roles. The diagram does not specify their implementations or claim that all their operations use a particular endpoint. Independent applications, including Notes and other client interfaces, are outside the Morpheus reconstruction scope. Morpheus can optionally host configured directories; it does not require the bundled applications to exist.

### 1.2 Responsibilities

| Inside Morpheus | Outside Morpheus |
|---|---|
| Object addressing, storage and retrieval | Application presentation and interaction design |
| HTTP object operations and validation | Agent reasoning and overall task planning |
| Hook execution and external-service adapters | Domain-specific interpretation of object data |
| Event delivery, scheduling and work processing | External service availability and credentials provisioning |
| Access policy evaluation | Human governance and architectural decisions |
| Bulk object transformations and media management | Full deployment orchestration and disaster recovery |

Backup helpers operate through the HTTP interface rather than a dedicated backup endpoint. They belong to the portability tooling around the server.

## 2. Architectural principles

These principles are a synthesis of the existing design and the Sodea direction. They are not additional conformance requirements.

| Principle | Consequence | Qualification |
|---|---|---|
| Object-centred information | Data can outlive an application or agent. | Persistence requires operational storage and backups. |
| Identity before presentation | Clients address the same object through a stable identity; slugs are human-facing names. | The server does not enforce global identity across instances or prevent delete/recreate. |
| Open object shapes | Domain properties can be introduced incrementally without redesigning the base object model. | Configured type schemas constrain HTTP writes. |
| Behaviour associated with state | Objects can carry hooks or reference shared hook definitions. | Execution remains mediated by the server, not an independent process per object. |
| Application independence | Several clients can operate on the same information. | Shared domain semantics still need agreement. |
| Explicit interoperability | Portable formats and observable contracts define compatibility. | JSON-LD-like fields do not imply a full JSON-LD reasoning engine. |
| Replaceable implementation | Server implementations can be independently generated and tested. | Compatibility is established only within the tested domain. |

The principles favour gradual construction of useful object structures over a requirement to model the entire domain up front. They do not eliminate the need for schemas, coordination, ownership or change control when multiple clients depend on the same information.

## 3. The object space

### 3.1 The unit of composition

An object is a JSON document with a common identity envelope and domain-defined properties. Optional private metadata associates behaviour and policy with it.

```mermaid
flowchart TB
    subgraph O[One object]
        I[Identity: @id, @type, @context, optional slug]
        D[Domain state: properties and application-defined links]
        V[Write metadata: version, lastModified]
        subgraph P[Optional _private]
            B[Hooks and references]
            T[Subscriptions and schedule]
            G[ACL and aliases]
        end
    end
```

These are logical groupings, not separate storage records. The following is an illustrative object, not a captured API exchange:

```json
{
  "@context": "https://sodea.org/context/1",
  "@id": "urn:example:project:one",
  "@type": "Project",
  "slug": "projects/one",
  "title": "Example project",
  "status": "active",
  "tasks": ["urn:example:task:one"],
  "_private": {
    "acl": {"read": ["alice"], "write": ["alice"]}
  }
}
```

The `tasks` field is an application convention: Morpheus does not automatically traverse it, enforce referential integrity or delete related objects. `version` and `lastModified` are assigned during ordinary HTTP PUT operations.

### 3.2 Identity, naming and relationships

```mermaid
flowchart LR
    A[Canonical ID] --> O[Object]
    B[Live slug] --> O
    C[Explicit alias] --> O
    O -. Application-defined reference .-> Q[Another object]
```

Canonical IDs are the intended stable reference for machine-to-machine interaction. Slugs make objects easier to find and address. Aliases can preserve alternative names, but are explicitly maintained by callers rather than automatically created on rename. Read resolution and exact-ID writes are deliberately different interfaces; details are in SPEC-5 §2.

The object space is not currently a graph database with enforced edges. It permits graph-like structures expressed through object values. Links have meaning because clients and hooks agree on that meaning.

### 3.3 Schema evolution

A project application might first record a title and a list of tasks, then add due dates, priorities and completion status. The base object model need not change. If a separate application later consumes these objects, a shared shape contract becomes increasingly valuable.

Morpheus distinguishes three levels:

| Level | Current role |
|---|---|
| Base envelope | Common minimum shape for HTTP object writes |
| Type schema | Optional external JSON Schema, enforced when configured for the type |
| Domain semantics | Meanings, relationships and invariants established by consuming applications |

Class objects are part of the wider Sodea direction for expressing shape contracts. SPEC-5 does not define a class-specific runtime, automatic inheritance or dynamic schema inference. Consequently, this architecture does not treat the class-object concept as an implemented validation mechanism. An inferred schema is a possible description of how usage evolves, not an automatic server feature.

## 4. Logical server architecture

```mermaid
flowchart TB
    C[Clients] --> H[HTTP interface]
    H --> A[Authentication and access policy]
    A --> O[Object operations]
    A --> M[Media operations]
    A --> G[Migration operations]
    A --> R[Rendering and explicit hook calls]
    A --> V[Event injection]
    O --> I[Identity and validation]
    I --> P[(Object persistence)]
    G --> P
    M --> P
    M --> B[(Media bytes)]
    O --> X[Hook execution]
    R --> X
    G --> X
    V --> X
    T[Scheduler and work processing] --> X
    X <--> P
    X --> V
    X --> S[External service adapters]
    S --> W[External providers]
```

The diagram expresses responsibilities and dependencies, not Python module structure, thread topology or guaranteed enforcement at every call site. The access layer is an intended trust boundary; the current baseline has known enforcement gaps. Instrument-history retrieval is another external-service operation, exposed directly through the object API.

| Responsibility | Architectural role | SPEC-5 |
|---|---|---|
| Configuration | Select capabilities and deployment profile | §1 |
| Object service | Manage object identity and state | §2, §4 |
| Security | Authenticate requests and evaluate access | §3 |
| Representation | Produce textual or JSON views | §5 |
| Execution | Run object-associated behaviour | §6 |
| Activation | Deliver events and initiate scheduled or pending work | §7 |
| Evolution | Coordinate bulk state changes | §8 |
| Media | Associate content-addressed bytes with records | §9 |
| Instrument data | Retrieve external financial time series | §10 |
| Portability | Export, restore and verify object state | §11 |
| Optional hosting and metrics | Deployment conveniences | §12 |

A different implementation may combine or split these responsibilities differently. The normative contract, not this decomposition, determines conformance.

## 5. From passive data to active objects

### 5.1 Execution model

An object need not be active: most objects can simply store information. A hook is a named behaviour that the server executes against a subject object. Shared hook references allow several objects to use one definition; resolution at invocation time means changing that definition changes subsequent behaviour of its consumers.

```mermaid
sequenceDiagram
    participant C as Client
    participant M as Morpheus
    participant O as Object space
    participant H as Hook runtime
    participant S as External service
    C->>M: Invoke named hook
    M->>O: Resolve subject and hook definition
    O-->>M: State and code or reference
    M->>H: Execute with subject and parameters
    opt External information required
        H->>S: Request information
        S-->>H: Result
    end
    opt Explicit Python save or JS updatedObject
        H->>O: Persist object state
    end
    H-->>M: Return value or failure
    M-->>C: HTTP response
```

Python hooks have storage, publication and external-service capabilities. JavaScript hooks have a different, narrower interface: object and parameter inputs with a JSON result, including an optional updated object. These runtimes are not interchangeable without adapting the hook. Exact signatures, error policies and persistence rules belong to SPEC-5 §6.

### 5.2 Activation without a client present

| Activation | Example use | Current model |
|---|---|---|
| Explicit call | Ask an object to refresh its state | HTTP hook invocation |
| Lifecycle | Initialize a new record | After successful HTTP persistence |
| Representation | Request a textual description | Render hook |
| Event | React to an observation | Matching subscriptions |
| Schedule | Refresh data periodically | Private interval and onTick |
| Pending work | Process a stored task | Work hook and status fields |

```mermaid
flowchart LR
    A[Scheduled observation object] -->|publish event| B[Event delivery]
    B -->|matching subscription| C[Analysis object]
    C -->|save| D[Persistent result]
    D -->|read| E[Application or agent]
```

The second diagram illustrates a possible composition, not a predefined workflow. The originating client need not stay connected, but the Morpheus server must remain available for scheduled or pending work to execute. The reference does not provide durable event delivery, exactly-once execution, automatic retries or distributed scheduling. A successful work hook owns its completion state; the server does not automatically mark every successful invocation completed.

### 5.3 Autonomy and orchestration

The distinction between an agent and an object is important. Hermes can reason about a task, select tools and create objects. Morpheus can persist those objects and execute configured behaviours. Storing an object does not itself give it reasoning ability or a goal. AI calls within hooks make model-assisted behaviour possible, while reasoning policy remains the responsibility of the hook or agent.

This creates a possible bridge between transient AI interactions and persistent operational systems: an agent can leave behind state, procedures and triggers that other clients can inspect and use later. Whether that bridge is useful, reliable and governable remains a question for application experiments, rather than a consequence proven by the server architecture alone.

## 6. State, consistency and evolution

### 6.1 Two write paths

```mermaid
flowchart TB
    A[HTTP PUT] --> B[Credential, validation and applicable ACL checks]
    B --> C[Assign write metadata]
    C --> D[(Persisted object)]
    D -. After HTTP save .-> E[Lifecycle hook]
    F[Hook storage save] --> D
    D --> G[Read: projection and applicable access checks]
```

The normal HTTP path validates the object and increments its version. A raw hook save does neither automatically. Reads do not revalidate stored records against current schemas. Thus a type schema is presently an **entry-point contract**, not an invariant of every persisted state. Media records and migration plans also use lower-level storage operations. Migration apply has its own validation and version rules.

The separation is useful for flexible execution, but creates important risks: ordinary version metadata does not detect every change, and valid HTTP input does not guarantee all subsequent states remain valid. A failed lifecycle hook does not roll back the preceding HTTP write. No automatic revision history exists; the history endpoint is for instrument time series, not historical object bodies.

### 6.2 Controlled evolution through migrations

```mermaid
flowchart LR
    A[Select objects and transformations] --> B[Preview]
    B --> P[(Persisted migration plan)]
    P --> C[Inspect plan]
    C --> D[Apply]
    D --> E{Per-object checks}
    E -->|Eligible| F[Save changed object]
    E -->|Conflict or error| G[Report outcome]
    F --> H[Optional undo]
```

Preview creates a plan but does not modify the selected target objects. Apply checks the plan and current object versions, then reports individual outcomes. Undo restores recorded values subject to the specified checks and limitations. Bulk transformations are not a single atomic transaction across the object space. Raw hook writes can also weaken version-based conflict detection.

This is the architectural role of migrations: make deliberate evolution of an existing collection inspectable and operationally manageable, instead of treating every change as a database schema redesign. The exact transformation language and refusal precedence are defined in SPEC-5 §8.

### 6.3 Persistence and recovery

```mermaid
flowchart LR
    subgraph Source[Source instance]
        O[(Object records)]
        M[(Media files)]
    end
    O -->|HTTP export| B[Object backup bundle]
    B -->|HTTP import| T[(Target object space)]
    T --> V[Verification]
    B --> V
    M -. Separate copy required .-> N[(Target media files)]
    C[Separate schemas, credentials and configuration] -. Provision .-> T
```

The current storage choices are file-backed JSON records and MongoDB. File replacement protects ordinary readers from partially published JSON; it is not a multi-writer transaction. Neither the architecture nor the conformance result establishes throughput, latency, concurrent writer safety or large-scale capacity.

Backup portability is central to application independence: hooks, explicit links, policies and schedule definitions are contained in exported objects. But the backup is not a complete deployment image. Media, secrets, external schemas, runtime caches and scheduling progress are not fully captured. Restore regenerates HTTP write metadata; verification permits some state advancement. See SPEC-5 §11 for the portable format and verification semantics.

## 7. Trust and governance

```mermaid
flowchart TB
    subgraph Untrusted[Client boundary]
        C[Human application or agent]
    end
    C --> A[Credential verification]
    C -. Caller-asserted X-Actor in legacy profile .-> P[Access policy evaluation]
    A --> P
    P --> O[Object API]
    O --> X[Hook execution boundary]
    X --> D[(Persistent state)]
    X --> E[External network and AI services]
```

Authentication answers whether a credential is accepted; access policy answers whether an operation is permitted for an identity. They are distinct concerns. In the baseline dev profile, `X-Actor` is a caller assertion rather than proof of identity. An ACL entry cannot therefore be interpreted as a strong security guarantee against a credential-holding client. The reference also has endpoint-specific enforcement gaps and incomplete hook isolation.

The architecture should be understood as a trusted or controlled deployment baseline, not a secure multi-tenant execution platform. `_private` is a projection boundary, not a general confidentiality guarantee. The ability to store executable behaviour introduces an additional trust boundary: hooks can alter persistent state and interact with external services, and model-generated code should be treated as potentially untrusted.

SPEC-5 explicitly excludes requirements to reproduce these defects. Hardened behaviour must be documented and tested rather than silently substituted for the compatibility profile. The exact security policy for a future multi-user or autonomous environment remains an architectural decision.

## 8. Architectural trade-offs and decision areas

The following table explains the consequences of existing choices. It is an inferred design analysis, not a historical record of why each choice was originally made.

| Existing choice | Benefit | Cost or question |
|---|---|---|
| Open JSON documents | Low initial modelling overhead | Semantic drift across clients; when should a shared schema become mandatory? |
| Identity separate from slug | Stable machine references and readable names | Alias ambiguity; responsibility for name lifecycle |
| Behaviour stored with objects | Portable, composable procedures | Code trust, resource limits, change impact and reproducibility |
| Late-bound shared hooks | Central updates to common behaviour | A single edit can affect many objects; when should versions be pinned? |
| Raw hook storage access | Simple cross-object operations | Validation and version consistency gaps |
| Synchronous event publication | Straightforward causal processing | Latency coupling and failure isolation; durable delivery is absent |
| In-memory scheduler tracking | Simple activation model | No durable timing state or distributed ownership |
| Object-state backup | Easy transfer between implementations | Incomplete full-service recovery |
| Server-independent clients | Flexible presentation and reuse | Clients need shared semantic conventions |

These are the places where human architectural understanding matters most. An AI can implement either side of a design choice; the architect determines which consequences are acceptable for Sodea.

## 9. Direction of evolution

The following is prospective and deliberately outside the current reconstruction contract.

```mermaid
flowchart LR
    A[Current: single server object space] -. Proposed .-> B[Stronger object invariants and execution controls]
    B -. Proposed .-> C[Durable coordination and operational recovery]
    C -. Proposed .-> D[Multiple servers sharing a logical space]
```

This diagram represents a possible dependency sequence, not a committed roadmap. Moving towards autonomous object creation or a multi-server space would require decisions about:

- **Identity and placement:** how global identity, resolution and object ownership work across servers.
- **Consistency:** what state transitions are atomic, how conflicting writes are detected, and whether every write path preserves declared invariants.
- **Execution:** which principal a hook acts for, how resource limits and isolation work, and who owns a scheduled or pending task.
- **Coordination:** event delivery guarantees, retry policy, idempotency and failure recovery.
- **Governance:** shared shape contracts, behaviour provenance, discoverability, authorization and safe evolution.

The current server has no federation protocol or distributed execution contract. A million-object space is a design exploration, not a measured capability. It would be premature to select a distributed algorithm in this document without explicit requirements for ownership, consistency and scale.

## 10. The implementation-independent engineering model

```mermaid
flowchart TB
    A[ARCHITECTURE.md: intention and boundaries] --> D[DESIGN.md: functional understanding]
    D --> S[SPEC.md: observable contract]
    S --> T[Conformance suite]
    S --> I[Independent implementation]
    I --> T
    T --> R[Classify differences]
    R -. Specification gaps .-> S
    R -. Implementation errors .-> I
    Q[Decision and uncertainty registers] -. Trace decisions .-> A
    Q -. Record open contracts .-> S
```

The documentation layers serve different purposes but must not establish competing contracts.

| Asset | Authority and purpose |
|---|---|
| ARCHITECTURE.md | Architectural intention, responsibilities, boundaries and trade-offs; explanatory |
| DESIGN.md | Detailed functional flows, models and diagrams; explanatory, to be developed |
| SPEC.md (currently SPEC-5) | Normative observable compatibility contract |
| DECISIONS.md | Approved decisions and rationale; proposed companion asset |
| UNCERTAINTIES.json | Open specification questions and evidence gaps |
| Conformance suite | Executable arbiter for the judged compatibility profile, with discrepancies recorded |
| Implementation | Runnable realization of the contract |

The user reports that the server generated from SPEC-5 works correctly. This is evidence that the contract can be understood and implemented independently by an AI. It is not evidence that every optional profile or edge case was exercised. The exact passing suite, configuration and execution logs were not supplied for this document. No new compatibility claim is made here.

The goal is not to make implementation details unimportant; it is to avoid making one implementation the only durable expression of the design. Changes should start with the intended behaviour, be reflected in the relevant architecture and functional design, become precise contractual requirements, and be verified through execution.

## 11. Reading map and document maintenance

For understanding the system, read §§1–5. For assessing reliability, security or potential evolution, read §§6–9. For independent implementation, use SPEC-5 and the declared conformance suite rather than translating these diagrams into requirements.

This document is derived from Morpheus-SPEC-5.md, particularly §§0–12, and the established Sodea component roles discussed in the project. Diagrams are author-created Mermaid representations of logical relationships, not captured traces. Examples are illustrative. Design principles, trade-offs and future directions are architectural synthesis and require owner review; they are not claims of historically recorded design intent.

When a contract changes, review the corresponding architectural explanation and diagrams. Keep wire examples, exact errors, header matching, timing grammars and other detailed acceptance criteria in the specification or functional design, not duplicated here. If a diagram conflicts with the contract, correct the diagram rather than silently changing the contract. The conformance and defect-exclusion precedence rules remain those of SPEC-5 §0.

---

**Summary:** Morpheus is the persistent, executable object-space substrate of Sodea. Its architectural value lies in separating information and associated behaviour from individual applications, while retaining a testable, replaceable server implementation. The next architectural challenge is to decide how much autonomy and interoperability that space should support, and under what consistency and governance guarantees.
