# Morpheus — Functional design

**Sodea · 8 December 2026**  
**Companion documents:** [Architecture](ARCHITECTURE.md) · [SPEC-5](SPEC.md)  
**Status:** explanatory design of the server-only baseline; non-normative

> An object has a persistent identity and state. Morpheus provides the operations through which clients address that state, activate behaviour, coordinate changes and transfer the space between implementations.

## 1. Reading the design

The architecture explains why the object space exists. This document explains how its functional parts interact. SPEC-5 defines the exact observable contract, including wire formats, errors and precedence. The executable conformance suite judges compatibility under its declared profile.

The diagrams here describe logical operations, not required classes, threads or processes. Examples are constructed illustrations, not recorded HTTP exchanges. Where an illustration differs from the specification, correct the illustration; resolve any specification/suite discrepancy under SPEC-5 §0. The independent reconstruction reported by the project owner supports the tested contract; it does not establish every optional capability or failure case.

### 1.1 Functional map

```mermaid
flowchart TB
    C[Applications and agents] --> A[HTTP interface and access policy]
    A --> O[Object operations]
    A --> R[Rendering and explicit invocation]
    A --> M[Migrations]
    A --> B[Media and instrument data]
    A --> E[Event publication]
    O --> P[(Object state)]
    M --> P
    O --> H[Hook execution]
    R --> H
    M --> H
    E --> H
    T[Schedule and work activation] --> H
    H <--> P
    H --> E
    H --> X[External services]
    B --> P
    B --> F[(Media bytes)]
    B --> X
```

The functional centre is the combination of persistent state and execution. Object operations are not merely a database interface: they can activate behaviour. Conversely, behaviour can create and modify objects independently of a client request.

| Functional area | Design section | Contract |
|---|---|---|
| Object shape, naming and writes | 2–4 | SPEC-5 §§2, 4 |
| Authentication and access | 5 | §3 |
| Execution and representation | 6–7 | §§5–6 |
| Activation and coordination | 8 | §7 |
| Bulk evolution | 9 | §8 |
| Media and instrument data | 10 | §§9–10 |
| Persistence and portability | 11 | §§2, 11 |
| Deployment and operational boundaries | 12 | §§1, 12–13 |

## 2. Information model

### 2.1 Anatomy of an object

```mermaid
flowchart TB
    subgraph OBJ[JSON object]
        I[Identity envelope: @id, @type, @context]
        N[Optional slug]
        D[Open domain properties]
        V[Write metadata: version, lastModified]
        subgraph PRIV[_private]
            H[Hooks]
            A[ACL]
            L[Aliases and slugAliases]
            S[Schedule and subscriptions]
        end
    end
```

All groups are properties of a single JSON document. The private group is optional; the domain properties need not be declared in advance. A client can define a project, a note or an observation with the same base envelope.

| Group | Purpose | Who supplies it? |
|---|---|---|
| Identity | Identify and classify the document | Caller; HTTP PUT takes ID from path |
| Slug | Human-readable addressing | Caller |
| Domain state | Information and application-defined references | Clients and hooks |
| Write metadata | Track ordinary writes | HTTP write and migration operations; other paths differ |
| Behaviour | Named code or references to shared code | Clients and hooks |
| Activation | Event subscription and scheduling configuration | Clients and hooks |
| Access policy | Read/write allowlists | Object author or authorized editor |

An illustrative note before its initial PUT:

```json
{
  "@context": "https://sodea.org/context/1",
  "@type": "Note",
  "slug": "notes/experiment",
  "title": "Experiment",
  "text": "First observation",
  "tags": ["research"]
}
```

PUT to `/objects/urn:example:note:experiment` supplies the canonical ID, initial version and write timestamp. The server does not interpret the meaning of the title or text. The envelope resembles JSON-LD, but the server does not perform general JSON-LD expansion or graph reasoning.

### 2.2 References and shape evolution

```mermaid
flowchart LR
    P[Project object] -->|tasks field| T[Task object]
    T -->|owner field| U[Person object]
    T -. Hook reference .-> H[Shared behaviour object]
```

Solid edges in this illustration are application-defined data references; they carry no server-enforced referential integrity. The dotted edge is a hook reference with actual resolution semantics. Deleting a referenced record does not cascade to its referrers.

A project may acquire deadlines and status fields as its application evolves. If another client depends on those fields, an explicit shape contract becomes useful. The implemented validation mechanism is the base schema plus optional external type schemas. A Sodea Class object does not itself introduce inheritance, dynamic validation or automatic schema inference in this baseline.

**Contract reference:** SPEC-5 §2.

## 3. Identity and addressing

### 3.1 Read resolution

```mermaid
flowchart TD
    R[Requested reference] --> Q{Contains colon?}
    Q -->|Yes| I{Exact ID found?}
    I -->|Yes| F[Resolved object]
    I -->|No| A{Private aliases match?}
    Q -->|No| S{Live slug matches?}
    S -->|Yes| F
    S -->|No| L{Private slugAliases match?}
    A -->|Yes| F
    L -->|Yes| F
    A -->|No| N[Not found]
    L -->|No| N
```

An empty reference fails. Where multiple matches exist within a phase, the result is unspecified; there is no portable tie-break. Read resolution applies to normal object retrieval, rendering, instrument history and explicit hook calls. The public-prefix API instead uses its own exact-ID rules.

| Operation | Addressing model |
|---|---|
| GET, render, history, explicit hook | ID or resolved name as above |
| PUT and DELETE | Exact path ID |
| Python load/save/delete | Exact ID |
| Shared hook reference | Exact target ID, optional hook fragment |
| Migration explicit ID selection | Exact IDs |

A subtle consequence is that a colonless ID is not necessarily resolvable by normal GET unless it also has a matching slug or slug alias. Clients should not assume read and write addressing are interchangeable.

### 3.2 Naming lifecycle

```mermaid
flowchart LR
    A[Object with slug notes/old] -->|PUT same ID with new slug| B[Object with slug notes/new]
    B -->|Caller explicitly retains old alias| C[Both names resolve]
    B -->|No alias retained| D[Old name not found]
    C -->|DELETE exact ID| E[Object removed]
    D -->|DELETE exact ID| E
```

Slugs are checked on ordinary PUT: segments begin and end with lowercase alphanumeric characters and may contain hyphens and underscores internally. Null or omitted is allowed; empty string is not. A proposed live slug cannot take another object's live slug or slug alias. Alias uniqueness itself is not enforced. Deletion leaves no tombstone, and names may be reused. Stable identity is therefore a client discipline, not an irrevocable allocation enforced by the server.

**Contract reference:** SPEC-5 §2.

## 4. Object operations

### 4.1 Write pipeline

```mermaid
flowchart TD
    R[PUT exact ID] --> G[Global gate and write credential]
    G --> B[Take body and assign path ID]
    B --> H{Python hooks valid?}
    H -->|No| X[400: no replacement]
    H -->|Yes| S{Slug valid and available?}
    S -->|No| Y[400 or 409: no replacement]
    S -->|Yes| V{Base and type schema valid?}
    V -->|No| X
    V -->|Yes| A{Existing object write allowed?}
    A -->|No| Z[401 or 403]
    A -->|Yes or new object| W[Assign version and timestamp]
    W --> P[Persist replacement]
    P --> L{Lifecycle hook present and not suppressed?}
    L -->|Yes| E[Invoke onCreate or onUpdate]
    L -->|No| O[Return public projection]
    E --> O
```

The important ordering is not the choice of validator or parser but the observable precedence of checks. A rejected hook prevents persistence even when a parser could accept the source; module-level `return` is not valid executable hook code. A lifecycle hook runs after persistence. Its failure does not roll back the ordinary write.

The response is a projection of the incoming in-memory object after the hook, not necessarily a reread of the stored record. Python hook mutations without save can therefore appear in a response without becoming durable.

| Operation | State effect | Typical success |
|---|---|---|
| Initial PUT | Create, version 1 | 201 |
| Replacement PUT | Replace entire body, increment version | 200 |
| DELETE | Remove exact ID, no cascade or delete hook | 200 |
| GET | Retrieve readable projection | 200 |
| Missing object | No state change | 404 |

A PUT is not a patch. Fields omitted from the replacement disappear. The ordinary API has no optimistic version precondition. Versions are write metadata, not stored revision history.

### 4.2 Validation boundaries

```mermaid
flowchart LR
    C[HTTP PUT] --> H[Hook and slug checks]
    H --> V[Base and type schema]
    V --> W[Versioned write]
    M[Migration apply] --> MV[Schema check and versioned write]
    MV --> P[(Object space)]
    W --> P
    R[Raw hook save] --> P
    U[Migration undo and internal records] --> P
    P --> G[GET and collection projection]
```

Existing type schemas are enforced even when strict mode is false. Strict mode changes what happens when the type schema is missing. Raw hook writes do not automatically validate or increment version. Undo restores values with its own checks, without schema revalidation. Reads do not revalidate stored records.

This means shape constraints are enforced at particular entry points, not universally across all persistent state. That distinction is important when autonomous objects create records or when a schema evolves after records already exist.

### 4.3 Collection views

```mermaid
flowchart LR
    P[(Object space)] --> F[Type, ID prefix and tag filters]
    F --> A[Applicable access checks]
    A --> V{Requested view}
    V -->|Normal| N[Remove top-level _private]
    V -->|Authorized full view| D[Full records]
    N --> G[JSON object containing @graph]
    D --> G
```

The three filters combine conjunctively. The collection is always wrapped in an `@graph` property, even when empty. No general query language, pagination or portable ordering is defined. The public-prefix interface is a separate restricted namespace view, not a bypass of the deployment password gate. Historical ACL bypasses and prefix-boundary weaknesses are excluded defects rather than design guarantees.

**Contract reference:** SPEC-5 §§2–4.

## 5. Authentication and access control

Morpheus distinguishes request admission, operation credentials and object policy. These are separate decisions: possession of a valid key does not itself supply an actor for a restricted object.

```mermaid
flowchart TD
    C[HTTP request] --> G{Password gate enabled and route not exempt?}
    G -->|Yes| K{Valid owner cookie or credential?}
    K -->|No| R[Login redirect or 401]
    K -->|Yes| W
    G -->|No| W{Operation requires credential?}
    W -->|Yes| E{Valid owner cookie or credential?}
    E -->|No| U[401]
    E -->|Yes| A
    W -->|No| A{Applicable object ACL permits?}
    A -->|No actor when restricted| U
    A -->|Actor denied| F[403]
    A -->|Allowed or no restriction| O[Operation]
```

This is a logical policy view, not an assertion that the reference enforces every check on every route. PUT validates before checking an existing object's write ACL; collection reads filter unreadable objects rather than refusing the entire collection. SPEC-5 §§3–4 give the exact endpoint precedence and defect exclusions.

### 5.1 Credentials and trust

| Mechanism | Function | Boundary |
|---|---|---|
| Dev API key | Admit a credential-holding client | Shared secret; not individual identity |
| Auth0 Bearer JWT | Verify a token | Reference does not bind verified claims to ACL actor |
| Owner session | Admit browser or script with valid signed cookie | Password changes do not revoke issued cookies; secret changes do |
| X-Actor | Select actor for legacy ACL matching | Caller assertion, unauthenticated |
| Object ACL | Read/write allowlist | Security depends on reliable actor binding and enforcement |

All header names are case-insensitive; key values and the specified `Bearer ` scheme are case-sensitive. A nonempty X-API-Key takes precedence over Authorization in dev mode. The root and public routes are gated when a password is configured; health endpoints are exempt. Exact exemptions and response bodies are in the contract.

### 5.2 Projection is not isolation

Normal object responses hide the top-level `_private` property. A privileged full view can expose behaviour and policy definitions. This is a representation boundary, not a secure sandbox or general data classification mechanism. Hooks have raw persistence capabilities and may make external requests. A controlled deployment is the appropriate baseline assumption; hardened execution and identity binding require explicitly documented changes under SPEC-5 §0.

## 6. Behaviour execution

### 6.1 Hook definition and dispatch

A hook associates a named executable operation with an object. It can hold local code or reference a shared definition. For example, a counter object may hold the following Python hook under `_private.hooks.increment`:

```json
{
  "language": "python",
  "code": "def run(obj, params, save, load, delete):\n    obj['count'] = obj.get('count', 0) + params.get('step', 1)\n    save(obj)\n    return {'count': obj['count']}"
}
```

This is illustrative code, not a test result. The hook changes its subject and explicitly persists the new state. The subject's version does not automatically increase as a consequence of this raw save.

```mermaid
sequenceDiagram
    participant C as Client
    participant M as Morpheus
    participant S as Object space
    participant H as Hook runtime
    C->>M: POST objects/ref/hooks/increment
    M->>S: Resolve subject
    S-->>M: Object and hook definition
    opt Shared hook reference
        M->>S: Load exact target ID
        S-->>M: Target code
    end
    M->>H: Execute code on original subject and params
    opt Explicit Python save
        H->>S: Replace object state
    end
    H-->>M: Result or exception
    M-->>C: JSON result or refusal
```

Shared references are resolved at invocation time, one hop only. Editing a shared definition affects its referrers on the next call. The target supplies code, not the execution subject. The target may be absent or invalid when invoked; references are not guaranteed valid by PUT.

### 6.2 Python and JavaScript persistence semantics

| Aspect | Python | JavaScript |
|---|---|---|
| Entry point | `run(obj, params, save, load, delete)` | Expression or function receiving obj and params |
| Validation on PUT | Executable module code with top-level run | No equivalent compile check |
| State changes | Explicit save | Result containing updatedObject is saved by execution engine |
| Cross-object operations | Exact-ID load/save/delete | No Python helper injection |
| External helpers | HTTP, AI, search, fetch, publish | No equivalent injected Python helpers |
| Runtime limits | Baseline insufficient isolation and limits | Configured timeout; isolation remains insufficient |

Python mutation and return alone do not automatically persist. Some activation contexts interpret returned values separately (notably event processing). Neither language automatically increments version for raw persistence. Unknown languages can pass the PUT check but fail when invoked. Security limitations are exclusions, not requirements to reproduce.

### 6.3 External service adapters

```mermaid
flowchart LR
    H[Python hook] --> A[http_get]
    H --> L[llm]
    H --> S[search]
    H --> F[fetch_page]
    A --> W[HTTP resource]
    L --> P[Configured AI provider]
    S --> P
    F --> P
    W -. Content or JSON .-> H
    P -. Text or structured results .-> H
```

| Helper | Functional purpose | Returned information |
|---|---|---|
| http_get | Retrieve an HTTP resource | Text or parsed JSON; optional cached response |
| llm | Submit a prompt to configured model | Content text; last-call usage metadata separately |
| search | Search through configured provider | Query, result list, count |
| fetch_page | Retrieve page content through provider | Bounded content string |
| publish | Activate matching event subscriptions | Event processing side effects |

Provider credentials, allowlisted models, timeouts and limits are deployment concerns. The helpers do not constitute a generic agent planning framework. Provider errors propagate into the invoking context's failure policy. Shared last-call metadata is not durable per-object telemetry.

**Contract reference:** SPEC-5 §6.

## 7. Representation and rendering

Rendering provides an object-defined representation without requiring every client to understand its domain structure.

```mermaid
flowchart TD
    R[Render request] --> A[Resolve and check read access]
    A --> J{Requested as=json?}
    J -->|Yes| P[Public JSON serialized as text]
    J -->|No| H{Named to_as hook exists?}
    H -->|Yes| E[Execute named hook]
    H -->|No| T{to_text exists?}
    T -->|Yes| E
    T -->|No| D[Generic public description]
    E --> F{Execution failed?}
    F -->|Yes| X[500 naming failed hook]
    F -->|No| N{Result is null?}
    N -->|Yes| D
    N -->|No| S[Convert result to text]
    P --> O[JSON representation envelope]
    D --> O
    S --> O
```

A dictionary with a `text` key contributes that value; otherwise a non-null result is converted to text. The envelope identifies the object, version, requested representation, renderer and text. A null hook result uses generic text while retaining the invoked renderer name. A failure does not try the next renderer.

Rendering is not necessarily read-only because the chosen hook has execution capabilities. It is also not HTML execution: the server returns representation data, and clients determine presentation. The precise generic text formatting is incidental.

**Contract reference:** SPEC-5 §5.

## 8. Activation and coordination

A hook can be activated by an explicit client request, an object lifecycle transition, a representation request, an event, a schedule or the work processor. These are different invocation policies over the same execution model.

### 8.1 Activation matrix

| Activation | Hook | Parameters | Persistence and outcome |
|---|---|---|---|
| Explicit request | Named hook | Caller parameters | JSON result or 400 on execution failure |
| Initial PUT | onCreate | Empty object | After save; failure does not roll back |
| Replacement PUT | onUpdate | Empty object | After save; failure does not roll back |
| Migration apply | onUpdate | Empty object | After versioned save; failure does not roll back |
| Rendering | to_<as> or to_text | Empty object | Text envelope or 500 on hook failure |
| Event subscription | onEvent | eventType, payload | Event-specific returned updates and follow-up event processing |
| Schedule | onTick | Empty object | Explicit Python save; returned follow-up event supported |
| Pending work | work | Empty object | Hook owns completion; failure persisted |

No automatic onDelete or undo hook is defined. The PUT suppression header affects PUT lifecycle hooks only. JavaScript updatedObject auto-save applies at execution level; the matrix describes additional policies at the invocation level.

### 8.2 Synchronous event publication

```mermaid
sequenceDiagram
    participant C as Publisher
    participant E as Event service
    participant S as Object space
    participant H as Subscriber hook
    C->>E: Publish eventType and payload
    E->>S: Enumerate objects
    S-->>E: Snapshot of candidate objects
    loop Each matching subscription
        E->>H: onEvent with eventType and payload
        H-->>E: Result or exception
        opt Returned updatedObject
            E->>S: Raw save
        end
        opt Returned follow-up event within depth limit
            E->>E: Publish nested event
        end
    end
    E-->>C: Accepted after synchronous processing
```

A subscription connects an event type and optional payload filter to an object's onEvent behaviour. For example, an illustrative object configuration might include:

```json
{
  "subscriptions": [
    {"eventType": "task.completed", "filter": {"project": "alpha"}}
  ]
}
```

This fragment belongs inside `_private`. A matching event carries the eventType and a payload whose project field equals `alpha`. Each matching subscription can activate the hook; merely having an onEvent hook does not subscribe the object. Multiple matches may invoke the same object more than once. Hook failures do not prevent processing other subscriptions.

There is no durable event broker, delivery retry or deduplication contract. Returned follow-up events have a depth limit. The historical weakness in direct recursive publication is excluded; safe bounds may be imposed and documented. Event acceptance is not evidence that every subscriber succeeded.

### 8.3 Scheduled activation

```mermaid
flowchart TD
    T[Periodic evaluation] --> S[Objects with private schedule]
    S --> D{Interval elapsed since last invocation?}
    D -->|No| N[Continue]
    D -->|Yes| H[Invoke onTick]
    H --> R[Record invocation time even on failure]
    R --> E{Successful result contains follow-up event?}
    E -->|Yes| P[Publish event]
    E -->|No| N
    P --> N
```

The schedule lives in `_private.schedule`, for example `{"interval":"1h"}`. The server tracks invocation timing in memory; timing state does not travel in a backup and resets on restart. A failing object does not stop evaluation of the others. Python onTick must explicitly save state; returning updatedObject alone does not make it durable through the scheduler.

This is periodic activation, not a calendar scheduler or a durable execution guarantee. There is no catch-up mechanism, persistent lease or distributed ownership. The exact interval parser, defaults and returned-event handling are in SPEC-5 §7.

### 8.4 Pending work

```mermaid
stateDiagram-v2
    [*] --> pending: Client or hook creates work
    pending --> working: Processor claims and persists state
    working --> failed: Hook raises
    working --> completed: Hook explicitly saves completion
    working --> working: Hook returns without changing status
```

`completed` is an illustrative application-defined final status, not a mandatory server-defined success transition. The processor selects objects with top-level status `pending` and a private `work` hook. Before invocation it persists `working` and startedAt. A failed hook causes a persisted failed status, error and finishedAt. On success the hook is responsible for any desired final state. A Python return value alone does not mark completion.

A crash after the working state is written can leave the object stranded; working records are not automatically retried after restart. A new execution would require an explicit state change or an additional recovery mechanism. No exactly-once or multi-worker lease guarantee is made.

### 8.5 Example: a persistent information collector

```mermaid
flowchart LR
    A[Agent creates collector object] --> O[(Collector: query, hook, schedule)]
    T[Scheduler] --> H[onTick]
    O --> H
    H --> S[Search provider]
    S --> H
    H -->|Explicit save| O
    H -. Returned follow-up event .-> E[Event service]
    C[Independent app] -->|GET| O
```

This is a possible composition of existing features, not a built-in collector type. The originating agent can leave after defining the object. The server activates the hook periodically; the hook obtains information and explicitly stores results. A separate application reads the resulting state. The object can remain useful without the originating agent or app running continuously, provided Morpheus and its dependencies remain available.

**Contract reference:** SPEC-5 §§6–7.

## 9. Bulk state evolution

Migrations provide an inspectable way to transform groups of existing objects. A migration is itself an object, containing its selection, intended operations, preview and execution results.

### 9.1 The plan lifecycle

```mermaid
stateDiagram-v2
    [*] --> preview: Preview persists plan
    preview --> applied: Apply without failed or conflict items
    preview --> partial: Apply with failure or conflict
    partial --> partial: Reapply with failure or conflict
    partial --> applied: Reapply without failure or conflict
    applied --> reverted: Undo without conflict
    partial --> reverted: Undo without conflict
    applied --> UndoPartial: Undo with conflict
    partial --> UndoPartial: Undo with conflict
    state "undo-partial" as UndoPartial
```

Preview writes the plan, not the target objects. Apply changes eligible targets individually, with version checks and per-object outcomes. Undo considers updated results from the latest apply and checks target versions again. These states belong to the migration plan, not to all target records collectively. An applied plan can include missing or skipped targets; the exact aggregation rule is defined in SPEC-5 §8.

### 9.2 Transformation example

A caller wants to archive a collection of notes. An illustrative request to `/migrations/preview` is:

```json
{
  "name": "Archive example notes",
  "select": {"filter": {"@type": "Note", "prefix": "urn:example:"}},
  "changes": [
    {"op": "set", "path": "status", "value": "archived"},
    {"op": "add", "path": "tags", "value": "archive"},
    {"op": "remove", "path": "temporary"}
  ]
}
```

| Property | Before | Proposed result |
|---|---|---|
| status | active | archived |
| tags | ["research"] | ["research", "archive"] |
| temporary | true | Absent |
| @id | urn:example:note:one | Unchanged |
| version | 3 | Still 3 in storage until apply |

Preview records original values, effective changes, skipped operations, errors and original versions. It also computes a hash over the relevant plan data. The hash is not a signature or proof of authorization.

Operations address dictionary paths, not array indexes. Add is unique list append or singleton creation; set can create nested dictionary paths; remove deletes the named leaf. Identity, type, context, write metadata and private metadata are protected roots. Slug is not protected by this transformation mechanism; ordinary PUT slug checks are not performed during apply.

### 9.3 Apply precedence

```mermaid
flowchart TD
    P[Valid plan state and hash] --> M{Target missing?}
    M -->|Yes| A[Missing]
    M -->|No| E{Preview errors?}
    E -->|Yes| F[Failed]
    E -->|No| C{Effective changes in preview?}
    C -->|No| S[Skipped]
    C -->|Yes| L{Applicable write policy allows?}
    L -->|No| F
    L -->|Yes| V{Version matches preview?}
    V -->|No| K[Conflict]
    V -->|Yes| R[Recompute changes]
    R --> D{Errors or no changes?}
    D -->|Yes| S
    D -->|No| T{Proposed schema valid?}
    T -->|No| F
    T -->|Yes| W[Versioned save]
    W --> H[Invoke onUpdate if present]
    H --> U[Updated]
```

This flow is repeated per item. Outcomes are recorded in the plan; a per-item version conflict is not an HTTP 409 for the whole request. Plan-level state or hash refusals are separate. Schema validation occurs at apply, not preview. The historical actor-dependent access gaps are defect exclusions.

### 9.4 Undo and consistency limits

Undo reconstructs original path values for successfully updated targets recorded in the latest apply results. If a target has subsequently changed version, it reports conflict rather than overwriting that newer state. Undo increments metadata but does not invoke lifecycle hooks. Legacy loss of distinction between absent and explicit null values is an excluded defect.

Migrations are not multi-object transactions. A partial apply can leave some targets changed and others untouched. Raw hook saves can also change state without incrementing version, weakening version-based conflict detection. Reapplying a partial plan can overwrite its latest result set and therefore affect subsequent undo. These are significant operational considerations when designing automated maintenance.

**Contract reference:** SPEC-5 §8.

## 10. Associated content and external data

### 10.1 Media model

```mermaid
flowchart LR
    C[Client uploads raw bytes] --> M[Validate MIME and size]
    M --> D[Compute SHA-256]
    D --> F[(Full digest filename plus extension)]
    D --> O[(Media record: digest prefix ID)]
    N[Note or other object] -. Application-defined media URL .-> F
    O --> F
```

Morpheus separates binary content from JSON object state. Upload accepts supported raw image and PDF bytes subject to a 40 MiB limit. It does not interpret multipart form uploads or sniff contents. The full digest determines the filename with a MIME-derived extension; the first 16 hex characters determine the ordinary media record ID and slug. Repeated uploads of the same content can reuse stored bytes while updating record metadata.

| Concern | Functional consequence |
|---|---|
| Content addressing | Ordinary duplicate uploads avoid rewriting identical existing files |
| Media record | Provides metadata and a URL for clients |
| GET media | Returns bytes; reference advertises immutable caching |
| DELETE media | Removes file and corresponding record |
| DELETE object record | Does not delete the associated file |
| References | No reference counting or automatic cleanup |
| Backup | Object metadata travels; binary bytes must be copied separately |

Digest-prefix collisions, unsafe protected-resource caching and missing access checks are defect exclusions. Identical bytes uploaded under different MIME types can have different filenames but share a record identity in the baseline. This is not a general-purpose document lifecycle or content governance service.

### 10.2 Instrument history

```mermaid
sequenceDiagram
    participant C as Client
    participant M as Morpheus
    participant O as Object space
    participant P as Quote provider
    C->>M: GET objects/ref/history with range and interval
    M->>O: Resolve instrument object
    O-->>M: Symbol or exchange-rate pair
    alt Cached data still valid
        M->>M: Reuse normalized series
    else Cache miss
        M->>P: Request chart for symbol
        P-->>M: Provider chart data
        M->>M: Normalize timestamps and closing values
    end
    M-->>C: Series, source and requesting object identity
```

The history endpoint is a financial data adapter, not an object revision history. An ExchangeRate object with a pair uses the provider's `=X` symbol convention; other objects use their symbol field. Returned points contain timestamps and closing values; null closes are omitted. Cached data is keyed by symbol, range and interval and gets the requesting object's identity when returned. It is not durable object state. Missing symbol, invalid range, provider failures and applicable access checks are handled under SPEC-5 §10.

**Contract reference:** SPEC-5 §§9–10.

## 11. Persistence, transfer and recovery

### 11.1 Storage abstraction and guarantees

```mermaid
flowchart TB
    A[Versioned object operations] --> S[Persistent object operations]
    H[Raw hook operations] --> S
    M[Internal records and migrations] --> S
    S --> B{Configured backend}
    B -->|file| F[(One JSON document per encoded ID)]
    B -->|mongo| D[(Mongo objects collection)]
```

Both backends support the same logical object space. The file backend publishes each object by atomic file replacement; readers of a successfully replaced existing object ordinarily see the old or the new complete document. That guarantee is not a transaction across files or competing writers. Mongo storage uses the object ID as the logical identity and hides the database's native `_id` from API projections.

| Guarantee | Baseline scope |
|---|---|
| Persistent object identity and body | Individual stored object |
| Complete-file read visibility | File replacement with stated concurrency caveat |
| Write version | Ordinary PUT and specified internal operations |
| Revision history | Not provided |
| Cross-object atomicity | Not guaranteed |
| Distributed ownership | Not defined |

### 11.2 Export and restore

```mermaid
sequenceDiagram
    participant B as Backup tool
    participant S as Source server
    participant F as Bundle file
    participant T as Target server
    B->>S: GET full collection and server info
    S-->>B: Objects and server metadata
    B->>B: Compute content digests and execution inventory
    B->>F: Write morpheus-backup/1
    B->>F: Read bundle
    loop Each object entry
        B->>T: PUT exact ID with lifecycle suppression
        T-->>B: Written or failed
    end
    B->>T: Read full collection
    T-->>B: Restored state
    B->>B: Compare identity, content and execution declarations
```

Backup helpers use the ordinary HTTP interface; there are no dedicated server backup routes. The bundle includes object bodies, content digests, execution inventories and dependency notes. Content digests ignore top-level version and lastModified because import regenerates those values. Verification can accept some state advancement, including appended list contents and compatible dictionary growth, rather than demanding byte-for-byte equality.

Two canonical encodings serve different purposes: migration plan hashes use ASCII-escaped compact sorted JSON; backup digests use unescaped Unicode compact sorted JSON. Do not substitute one for the other. Exact canonicalization and comparison rules are in SPEC-5 §§8 and 11.

### 11.3 Recovery boundary

| Travels in object bundle | Provision separately or recover operationally |
|---|---|
| Object IDs and application-defined references | External schemas and configuration |
| Domain state and private declarations | API credentials and session secrets |
| Hook definitions and references | Media bytes and configured directories |
| Schedules and subscriptions | Scheduler invocation tracking and runtime caches |
| Work status stored in objects | Recovery policy for stranded working objects |

Import is sequential and subject to HTTP validation and access rules. Suppressing lifecycle hooks does not suspend scheduled work or event activation. A controlled restore should therefore consider disabling background activity while rebuilding the space. This is operational guidance, not an additional server requirement. Verification does not traverse all links or independently prove that every external dependency works.

**Contract reference:** SPEC-5 §§2, 11.

## 12. Deployment and functional boundaries

### 12.1 Configuration as a capability selection

```mermaid
flowchart TB
    D[Defaults] --> J[JSON configuration overlay]
    J --> E[Recognized environment overrides]
    E --> P[Effective configuration]
    P --> S[Storage and schemas]
    P --> A[Authentication and access profile]
    P --> H[Hook and provider settings]
    P --> B[Background activation]
    P --> M[Optional directory mounting and CORS]
```

Configuration determines the available storage backend, validation policy, authentication profile and external execution capabilities. Setting start_background false disables scheduled and pending work processing, not synchronous event publication. The configuration profile used by a conformance harness is part of the test context; the proposed deterministic profile in SPEC-5 is not a record of the user's actual passing test configuration.

Health endpoints expose liveness and readiness information. Baseline readiness is not a deep backend probe. Metrics may be available depending on deployment; the reference instrumentation gap is an excluded defect. Generic directory mounting is optional; it does not make the bundled client applications part of the server design. The legacy login redirect is a compatibility detail, not a dependency on Notes.

### 12.2 Functional interfaces at a glance

| Interface family | Principal operations |
|---|---|
| Object service | GET collection; GET/PUT/DELETE object |
| Representation | GET object render; GET instrument history |
| Execution | POST named hook; POST events |
| Evolution | POST migration preview/apply/undo; GET migration plan |
| Content | POST media; GET/DELETE media file |
| Public views | GET public collection or exact public object |
| Session | GET/POST login; GET logout |
| Operational | GET root and health; optional metrics and directory mounts |

This map intentionally omits literal error bodies and request header syntax beyond explanatory examples. SPEC-5 §§3–12 are the source for exact route contracts and refusal semantics.

## 13. Design consequences and change impact

The functional model makes visible a set of dependencies that become important when changing Morpheus. The following is design analysis, not a commitment to implement changes.

| Potential change | Functional areas to revisit |
|---|---|
| Universal schema invariants | Raw hook saves, media records, migration preview/apply/undo, restore, read behaviour |
| Strong authenticated actors | Request admission, ACL evaluation, hook execution principal, background activation and backup clients |
| Optimistic concurrency | All state-writing paths, version semantics, migration conflict checks, work claims |
| Durable events | Subscription matching, retries, deduplication, returned events and failure reporting |
| Distributed object space | Identity resolution, alias uniqueness, storage ownership, shared hook references and coordination |
| Portable complete recovery | Media transfer, external schemas, credentials, execution state and backup verification |

Three distinctions are particularly important: identity is not naming; execution is not necessarily persistence; and an accepted operation is not always evidence that all associated behaviour succeeded. The architecture depends on those distinctions being understood by human designers even when an AI implements the code.

## 14. Maintenance and traceability

This document is derived from ARCHITECTURE.md and the server-only SPEC-5, inspected for this revision. It uses Mermaid as editable, implementation-neutral notation. The diagrams and examples are authored explanations, not captured traces or new acceptance criteria. They have not been independently render-tested. No executable suite or deployed profile was supplied for this document; no new tests were run. Open specification questions remain in the SPEC-5 uncertainty register.

When a behavioural contract changes, update the affected functional diagram, explanatory table and examples; update the architecture only if the change affects a principle or system boundary. Preserve the contract and conformance suite as the authority for exact behaviour. Where a design choice is proposed rather than implemented, mark it explicitly as prospective.

---

**Summary:** the functional design connects object identity and state, controlled access, execution, activation, evolution and portability. It explains how these capabilities compose, which state changes are durable, and where the current guarantees end. The implementation can be regenerated; this understanding is needed to decide what the next implementation should do.
