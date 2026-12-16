# Morpheus quality attributes

**16 December 2026** · Experimental Python server · Proposed evaluation criteria  
[Concepts](CONCEPTS.md) · [Architecture](ARCHITECTURE.md) · [Functional design](DESIGN.md) · [SPEC-5](SPEC.md)

**What can a client depend on when an editor, server process or storage system changes?** Morpheus makes it possible to keep a note when its editor disappears. Whether the note remains usable depends on several independent properties. A new editor must find the right object, preserve unfamiliar fields and avoid overwriting someone else's work. If the note carries behaviour, the restored server must also be able to run it.

This register gives each property a stable identifier, a way to evaluate it and the evidence currently available. The criteria are proposals for engineering review. [SPEC-5](SPEC.md) remains the contract. No service level or production capacity is promised here.

## How to read the evidence

| Label | Meaning |
| --- | --- |
| **Observed** | A test or local exercise demonstrated the stated outcome under the conditions given. |
| **Partial** | There is evidence for part of the criterion. The remaining scope is identified. |
| **Gap** | A known behaviour or missing mechanism prevents relying on the proposed property. |
| **Open** | The workload, target or supporting evidence still needs to be established. |

The labels describe evidence for a specific scenario. They do not grade the server as a whole. A result for the file backend does not establish a result for MongoDB.

## 1. Continuity across change

### QA-01 · Application independence — Partial

**Criterion.** Close the original editor. From a different client, retrieve the same note, update the title and reopen it in a map. Its ID, parent references, coordinates and private behaviour should survive. No data export from the original editor should be necessary.

**Evidence.** A local API exercise preserved coordinates and parent references when the client retained unfamiliar fields. A separate update preserved omitted private metadata. The [PUT handler](../app/api.py) replaces public fields, so an editor that submits only the fields it displays can discard the map coordinates. Repeat with independently maintained clients before claiming interoperability between them.

### QA-02 · Identity stability — Partial

**Criterion.** Record a note's ID and slug, change its title, rename its slug and restore the space at a different address. The original ID should resolve to the intended note at the new address. An explicitly retained alias should still identify that note. Check every reference in the test collection for missing or incorrect targets.

**Evidence.** [Space tests](../tests/test_space.py) cover aliases, slug collisions and selected links after restoration. Clients must learn the new host separately. The server does not discover a relocated space or enforce the integrity of application-defined links. Deletion permits name reuse.

### QA-03 · Behavioural continuity — Partial

**Criterion.** Export a counter, its schedule and a shared hook definition. Restore them to an isolated instance with background work paused. Invoke the shared hook once and check that it updates the intended subject exactly once. Enable scheduling and verify that the next tick advances the saved count.

**Evidence.** [Hook and scheduler tests](../tests/test_smoke.py) and [restore tests](../tests/test_space.py) cover individual parts. The combined recovery exercise remains open. Definitions travel in full objects. Runtime dependencies, provider credentials and the last invocation time require separate consideration. Compare the counter itself because a direct save can leave the version unchanged.

### QA-04 · Evolution and backward compatibility — Partial

**Criterion.** Introduce a new field while an older client remains in service. Read and edit both old and new records, migrate a selected subset, introduce a conflicting write and attempt undo. Account for every target. Unselected records and newer conflicting edits should remain intact.

**Evidence.** Migration tests cover selection, protected paths, ordinary version conflicts and undo. A direct hook save may evade a version check. Rehearse the transition with the actual client versions and schema files before enforcing a stricter shape. An application-supplied `history` field in a fixture is distinct from a server-maintained revision archive.

## 2. State integrity and recovery

### QA-05 · Durability after process termination — Observed

**Criterion.** After a successful ordinary PUT with no subsequent writer, terminate the server process without a graceful shutdown. Restart against the same file store. Verify the acknowledged ID, domain fields, version, private definition and slug resolution.

**Result.** Five successive write, termination and restart cycles passed on the same note, covering versions 1 to 5. The operating system and filesystem remained running. See [local checks](#local-checks) for the procedure.

**Boundary.** The [file backend](../app/storage/file.py) flushes and synchronises a temporary file, then replaces the destination. The code does not explicitly synchronise the parent directory after replacement. Power failure, disk failure, termination during a write and MongoDB durability require separate tests.

### QA-06 · Concurrent updates — Gap

**Criterion.** If two clients edit different fields of the same version, preserve both edits or signal a conflict before silently losing either one.

**Result.** Two clients read version 5. The first changed the title and received version 6. The second changed a coordinate in its version-5 copy and received version 7. Both writes succeeded. The final note retained the new coordinate and the old title.

The [concurrent file-save test](../tests/test_storage_concurrency.py) exercises six writers performing 40 saves each. It checks for write errors, a readable final record and leftover temporary files. That test can pass while a logical edit is lost. Any future concurrency policy needs to cover hooks, migrations and work claims as well as PUT.

**SPEC-6 acceptance target.** Compare two edits conditioned on the same
revision. Only one may commit against that revision. Repeat with an intervening
hook save and a migration. Check that a rejected patch has no partial effects.
This gap remains open until the [draft checks](SPEC-REVIEW.md#acceptance-cases)
pass across all supported writers.

### QA-07 · Recoverability and portability — Partial

**Criterion.** Restore a representative space into an empty installation. Compare canonical IDs, application fields, private rules, links and hook definitions. Check media by content digest. Exercise an authorised read, a denied read and one controlled hook. Repeat across supported storage backends.

**Evidence.** Object round trips are covered by the local suite. The [bundle verifier](../app/backup.py) ignores regenerated write metadata and can accept some growth in live values. Use an additional exact comparison of critical fields when recovery requires a point-in-time match. Media bytes, external schemas, credentials and mounted files need separate recovery. A cross-backend drill remains open.

Record the age of the newest recoverable change and elapsed time until the service passes these checks. Agree a recovery point objective (maximum acceptable data loss in time) and recovery time objective (maximum acceptable interruption) for each deployment before judging the result.

### QA-08 · Reliability of activation and external effects — Gap

**Criterion.** Interrupt a task after a simulated provider accepts its request but before the task records completion. On restart, identify the unfinished task and reconcile it without duplicating the effect.

**Evidence.** The [worker](../app/workqueue.py) records `working` before invocation. A stranded task can require intervention. [Event delivery](../app/events/engine.py) is synchronous and has no durable retry queue. A successful initiating request cannot establish that every subscriber succeeded. Use a test provider that records operation IDs and compare its log with stored task state.

## 3. Trust and service operation

| ID and objective | Proposed acceptance check | Current evidence and limit |
| --- | --- | --- |
| **QA-09 · Access control** | For each supported identity profile, compare permitted and denied reads, writes, full views, hooks, migrations and restores against a declared access matrix. | **Partial.** [Login tests](../tests/test_auth_gate.py) and selected ACL tests cover specific routes. Development actors are caller assertions. The single-user `shell_private` setting changes admission. Test each configuration separately. |
| **QA-10 · Execution isolation** | A hook should operate only within its assigned permissions and resource budget. An unrelated client should remain able to read a note during a failed task. | **Gap.** [Python hooks](../app/hooks/engine.py) execute in the server process without a hard execution deadline or memory boundary. Restrict hook installation and imported code to trusted sources. Untrusted multi-tenant operation is outside the demonstrated profile. |
| **QA-11 · Availability** | During a simulated external provider outage, measure successful unrelated reads, failure latency and recovery after the provider returns. | **Open.** Health routes are covered by tests. A readiness response alone says little about storage, schedulers or provider availability. Define the observation window and acceptable interruption per deployment. |
| **QA-12 · Observability** | Given a failed activation, identify its subject, trigger, time and outcome without exposing private fields or credentials. Reconcile request counts with a known workload. | **Partial.** Logs and optional [metric definitions](../app/observability/metrics.py) exist. The supplied Python code declares request count and latency metrics without updating those instruments on the request path. Check emitted values before relying on dashboards. |

## 4. Performance, scale and resource use

The first capacity question is which operations become slower as unrelated objects accumulate. On the file backend, a successful canonical-ID lookup can read one file. Slug resolution, event publication and background scans can enumerate the space. Measuring only direct reads would miss the cost of keeping a space active.

| ID | Evaluation | Status |
| --- | --- | --- |
| **QA-13 · Performance** | Measure median, p95 and p99 latency, completed operations per second and error rate for each operation separately. | **Open.** No representative latency budget or benchmark series yet. |
| **QA-14 · Scalability** | Increase object count and concurrent clients independently. Track scheduler lateness and event completion alongside foreground requests. | **Open.** Scan paths are visible in [resolution](../app/api.py), [scheduling](../app/events/scheduler.py) and [pending work](../app/workqueue.py). Their practical limits remain unmeasured. |
| **QA-15 · Resource efficiency** | Measure idle and loaded CPU, peak resident memory, disk growth, storage reads and writes per completed operation. | **Open.** Compare an inactive space with the same space running schedules and subscriptions. |

### First benchmark series

Use disposable data. The following sizes are proposed experiment inputs, not supported capacity claims.

1. Prepare 100, 1,000 and 10,000 notes of comparable size. Record the payload size, number of links and proportion carrying hooks. Keep the fixture generator and seed with the results.
2. With background work off, measure exact-ID hits, missing IDs, slug hits, replacements and filtered collections separately. Include response size for collections.
3. Enable background work. Repeat with a fixed set of scheduled objects, then increase that set. Publish events with zero, one and several matching subscribers. Measure time through subscriber completion.
4. Repeat with increasing client concurrency. Report warm-up, sample count, run duration and repeated-run variation. Separate cold starts from steady-state measurements.
5. Keep hardware, filesystem, runtime and configuration constant within each comparison. Report each storage backend separately. Choose targets after matching a measured workload to a deployment need.

## 5. Engineering and implementation independence

| ID and objective | Proposed acceptance check | Current evidence and limit |
| --- | --- | --- |
| **QA-16 · Interoperability** | Run the same HTTP profile against independently built servers. Exchange a fixture and check IDs, representations, hook results and refusals. | **Partial.** The [conformance harness](CONFORMANCE.md) supports remote HTTP targets. The local run below exercised one implementation. |
| **QA-17 · Extensibility** | Add a domain type with a schema and a hook without changing the server. Confirm existing types still pass their tests. | **Partial.** The [validator](../app/validation/schema.py) loads type schemas. A new type still needs agreed field semantics. A stored class object alone does not enforce them. |
| **QA-18 · Maintainability** | From a clean checkout, reproduce a reported failure, add a regression test and verify the change using repository documentation alone. | **Partial.** The [README](../README.md), design flows and local suite support this work. An independent contributor exercise remains open. |

## 6. Evidence and next decisions

### Local checks

On 16 December 2026 the supplied Python checkout passed **69 tests** with one dependency warning. Run `python -m pytest -q` from the repository root after following the [test setup](../README.md#tests-and-contributions). This was a local run. Remote compatibility, sustained load, host power loss and a production deployment were outside its scope.

Two additional exercises used a disposable file store, loopback HTTP, development credentials and `start_background: false`. These checks were run separately from the 69 tests.

- **QA-05.** Create a note with a slug, title, coordinate and private Python hook definition. After the first successful PUT and each of four replacements, kill only the disposable server process, restart it against the same directory and compare the full read with the submitted fields and expected version. Read by slug and compare IDs.
- **QA-06.** Take two independent ordinary reads of the recovered note. Change the title in one copy and PUT it. Change only the coordinate in the other copy and PUT that stale representation. Read back both fields and compare them with the intended edits.

### Which question to settle first?

1. **Before relying on multiple editors**, decide how to detect stale writes across all update paths (QA-06). The reproduced loss of an edit gives a concrete regression case.
2. **Before moving a live space**, rehearse restoration with media, access rules, shared hooks and paused background work (QA-03 and QA-07).
3. **Before admitting additional authors of executable objects**, define the execution principal and isolation model (QA-09 and QA-10).
4. **Before publishing capacity figures**, run the benchmark series and select a workload-specific service objective (QA-11 through QA-15).

When adding evidence, record the date, revision, effective configuration without secrets, workload, expected result, observed result and remaining limits. Update [Architecture](ARCHITECTURE.md) when a responsibility changes and [Design](DESIGN.md) when a mechanism changes. An accepted externally observable guarantee belongs in the specification and its tests.
