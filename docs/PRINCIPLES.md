# Principles of persistent entity computing

**Zeptosphere · Active Persistent Entity Computing**  
Draft 0.4 · 17 December 2026 · Proposed architectural principles

> Identity persists. State evolves. Entities can act.

Imagine setting up a weekly search for publications on a research topic. Months later, you replace the application that created the search. What should happen to the search itself, the papers it has collected and the instructions for its next run?

Zeptosphere explores what becomes possible when the search has an identity and a life of its own. We call it a **research collector**. It is one example of a digital **entity**.

[Model](#the-model) · [Principles](#the-eleven-principles) · [Worked example](#the-collector-in-use) · [Morpheus today](#morpheus-today) · [Design review](#using-the-principles)

## The model

An **entity** is something we can identify and continue to work with over time. An **object** is its technical representation. An **entity space** provides the services through which people, applications, agents and other entities can find and interact with it, subject to permission.

| Aspect | Question | Research collector |
| --- | --- | --- |
| Identity | Which entity is this? | A stable identifier for this particular search |
| State | What is true of it now? | Search criteria and time of the last successful run |
| Relationships | What else does it refer to? | Publications, authors and reading lists |
| Behaviour | What can it do? | Refresh the collection on request or on a schedule |

A publication can be an entity in its own right, even if it has no behaviour. Several collectors can refer to the same publication while maintaining their own selection criteria.

## The eleven principles

These principles guide architectural decisions. Component specifications define the obligations of particular implementations. The identifiers P01–P11 provide stable references for discussion and design records.

### P01 — Identity precedes representation

Two collectors can start with identical search criteria and remain distinct. One collector can change every search term and retain its identity.

References should continue to identify the same entity when its name, representation or user interface changes. Each space needs explicit rules for copying, deleting and recreating entities.

### P02 — Existence is independent of participation

An entity can outlive the application, agent or conversation that created it. The environment preserves the state and references needed for another authorised participant to resume work.

Retention, deletion and recovery remain deliberate decisions. A persistent entity can be temporarily unavailable.

### P03 — Continuity permits change

An entity can acquire new properties, form relationships and change its behaviour while retaining its identity. A reader should be able to distinguish the entity from a particular revision of it.

Which earlier states remain available depends on the history policy. Where several participants can update the same entity, the contract should explain how conflicting changes are handled.

### P04 — Behaviour may belong to the entity

A collector can offer a refresh operation to every authorised application that uses it. Each application can invoke the same operation without supplying its own search logic.

Behaviour may be held directly or referenced elsewhere. When behaviour is shared, its version, availability and replacement matter to every entity that depends on it.

### P05 — Entities inhabit a common logical environment

A search tool, a reading application and an agent can all work with the same collection through a common interface. Each participant sees only what it is permitted to see.

A space can span many applications while keeping some entities private. Interaction across independently administered spaces is a further question for federation research.

### P06 — Structure may emerge through use

A reading list might begin with titles and links. Reviewers later add subjects, scores and comments. Once several tools depend on the meaning of a score, they need an agreed scale and rules for missing values.

A server may discover recurring structures and use them to optimise storage. Turning a recurring structure into a binding domain rule requires a separate decision. Identical field names alone tell us little about shared meaning.

### P07 — Activation is distinct from agency

An entity may respond to a request, an event or a schedule. Running a search every Monday requires a trigger and an operation. It says nothing about whether the collector can choose a research goal or revise its strategy.

Automatic actions need defined permissions, resource limits and a way to handle failure when no user is present.

### P08 — Participation is governed

Permission to discover an entity, read it, change it or invoke its behaviour can be granted separately. A reviewer might be allowed to refresh a collection while only its owner can change the search criteria.

The same questions apply to indirect actions. When a scheduled refresh invokes another entity, whose authority does it use? The environment should be able to identify the authority behind each consequential action.

### P09 — AI participates in the space

An AI agent may create a collector, suggest search terms or organise results. A person or a different agent should be able to continue the work using the information preserved in the space.

Ordinary operations should remain available when the originating conversation ends or a model is withdrawn. Features that require a model should identify that dependency and explain what happens when it is unavailable.

### P10 — Access to AI is controlled

Under this proposal, active entities request specific services through a defined interface. Prompts and direct language model calls stay outside entity behaviour, within curated external services.

For example, the collector could submit an approved set of abstracts and request a list of suggested topics. The service returns structured suggestions. The entity environment checks the result and enforces the rules governing any change to stored information. A suggestion carries no authority to alter the search criteria.

### P11 — The contract outlives the implementation

An independent server should be able to demonstrate compatibility for the capabilities it claims. The comparison covers observable results, including object structure, permitted operations, refusals, behaviour and effects on other entities.

Servers may use different databases and execution languages. A successful compatibility test does not guarantee that a destination can import every object or execute its original source code. Those questions require a separate transfer agreement.

## The collector in use

Consider a collector whose owner has authorised a weekly search and optional topic suggestions. In this example, the owner retains control of the criteria.

```mermaid
sequenceDiagram
    participant S as Scheduler
    participant C as Collector
    participant A as Topic service
    participant R as Reader
    S->>C: Request authorised refresh
    C->>C: Record results and link publications
    opt Topic suggestions enabled
        C->>A: Send permitted abstracts
        alt Valid response
            A-->>C: Return proposed topics
            C->>C: Store permitted suggestions separately
        else Service unavailable
            C->>C: Mark suggestions unavailable
        end
    end
    R->>C: Request current collection
    C-->>R: Return authorised results
```

The most revealing test comes later. Retire the original application, disconnect the topic service and open the collector in a second application. Can the reader still find the same collection? Can the scheduled search still run? Can the owner see which criteria are in force?

This is a proposed experiment. It illustrates how continuity, authority and optional intelligence can be tested together.

## Morpheus today

The following comparison uses the Morpheus SPEC-5 baseline of 8 December 2026. Section references refer to `docs/SPEC.md` in the Morpheus repository. The table identifies starting points and gaps. It makes no claim of full conformance to these principles.

| Principles | Existing basis | Further work |
| --- | --- | --- |
| P01–P03 | Identifiers, resolution, updates, migrations and backup (§§2, 4, 8, 11) | Continuity across authorities, concurrent change and recovery of dependencies |
| P04–P05 | Object API, hooks and shared behaviour references (§§4, 6) | Versioned behaviour and interaction between independent spaces |
| P06 | Open properties, validation and migrations (§§2, 8) | Consistent validation across write paths and agreement on emerging contracts |
| P07–P08 | Access rules, events, schedules and pending work (§§3, 6–7) | Reliable caller identity, delegated authority and execution limits |
| P09–P10 | Hook access to a model helper (§6) | A curated service interface with controlled inputs and structured responses |
| P11 | Written contract and conformance guidance (§§0, 13) | Reproducible tests against independent implementations and explicit coverage gaps |

Two differences matter when evaluating the prototype. Direct hook saves can bypass ordinary HTTP validation and revision increments. Hooks can also call a model helper directly. **P10 proposes a change to that execution model.** Publishing these principles leaves SPEC-5 unchanged.

## Using the principles

When proposing a change, identify the principle it advances, the assumptions it introduces and an observation that would show whether it works. Record any competing principle and the trade-off made.

For example, a server might infer a shared storage layout for thousands of publications under P06. To check continuity under P03, write records with an absent score, an explicit null and a score of zero. Reorganise the storage, restart the server and read the records through the same API. All three cases should remain distinguishable wherever the contract exposes that distinction.

Keep the P01–P11 identifiers stable when revising this document. Record changes in meaning explicitly. Give executable requirements their own identifiers in the relevant component specification.
