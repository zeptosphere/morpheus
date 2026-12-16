# Contributing to Morpheus

A useful contribution starts with something another engineer can observe.
For example, “After I edited a note, the map lost its coordinates” gives us
a starting point. Include the fields the client sent and what it read back.
That helps distinguish an incomplete replacement from a storage defect.

For sensitive concerns, follow the [private reporting instructions](SECURITY.md#report-a-security-concern).
Keep real object bodies, keys, cookies, backups and private logs out of issues,
test fixtures and pull requests.

## Find the right starting point

| If you are changing… | Read first | Check |
| --- | --- | --- |
| A client or example | [Developer guide](docs/DEVELOPER.md) and [API](docs/API.md) | Run the example against a disposable space. |
| Server responsibilities or trust boundaries | [Architecture](docs/ARCHITECTURE.md) and [security](SECURITY.md) | Explain who can initiate the operation and what state it can affect. |
| A write, hook, event or migration | [Functional design](docs/DESIGN.md) and [SPEC-5](docs/SPEC.md) | Test the result, stored state and relevant failure paths. |
| Reliability, scale or recovery | [Quality attributes](docs/QUALITY-ATTRIBUTES.md) and [operations](docs/OPERATIONS.md) | Identify the QA criterion, workload, measurement and limitations. |
| A compatibility rule | [Change register](docs/CHANGELOG.md) and [conformance](docs/CONFORMANCE.md) | Show what another implementation must reproduce. |

## Run the local suite

Use a clean checkout on macOS or Linux. Run these commands from the repository
root. Python 3.12 and Node.js on PATH were used for the full local example.
The JavaScript hook test can skip if Node.js is unavailable.

> **The HTTP harness deletes objects during setup.** Keep both remote target
> variables unset for routine local work. Use only newly created, disposable
> instances for HTTP conformance runs.

```bash
unset MORPHEUS_TARGET MORPHEUS_GUARDED
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt pytest
python -m pytest -q -rs
```

For a focused check, select a test by name and then run the full suite.

```bash
python -m pytest -q tests/test_smoke.py::test_create_then_update_versions
```

The [deployment examples](docs/DEPLOYMENT.md) use an optional dependency.
The core suite runs without it. Keep local data, generated credentials,
virtual environments and machine-specific configuration outside commits.

## Make the change reviewable

1. Reproduce the behaviour with a minimal synthetic fixture. For a defect,
   add a regression test that fails for the expected reason on the old code.
2. Keep the change focused. Follow nearby Python and JSON conventions.
   Explain any change in persisted fields, defaults, required dependencies,
   permissions or background activity.
3. Check observable results. For a hook that saves a value, assert the
   return value and read the subject again. For a refused update, confirm
   the original state remains intact.
4. Update examples and documentation affected by the change. Use relative
   links and run commands against a clean space. Keep prospective features
   visibly separate from working behaviour.
5. Review the diff for generated files and sensitive data. Include test
   results, skips and any profiles you could not exercise.

Use the HTTP-compatible fixtures in [tests/support.py](tests/support.py)
for behaviour that other implementations should support. Keep direct
filesystem, timing and Python-internal tests clearly identified. HTTP mode
can still run local tests, so report which checks actually reached the target.

## Decide whether the contract changes

An implementation fix that restores agreed behaviour usually needs a regression
test. A change to observable obligations also needs a specification decision.
For the [SPEC-6 transition](docs/SPEC-REVIEW.md#transition-plan), keep
current release tests separate from draft acceptance cases. Preserving
omitted private metadata on PUT is existing Python behaviour. Draft 2
uses PATCH for partial changes and reserves PUT for complete replacement.
A file formatting test can document a particular adapter, but cannot
determine general conformance. Under D2, approved SPEC-6 text will govern
disputed tests once adopted.

For a proposed amendment, edit [SPEC.md](docs/SPEC.md) in place, update
its revision and add the dated entry described in [CHANGELOG.md](docs/CHANGELOG.md).
Include the section, kind, before and after wording, rationale and affected
tests. Amend tests alongside changed obligations. Leave the specification
revision alone for an editorial change confined to a guide.

If the suite and specification disagree, record the discrepancy and follow
SPEC-5 §0 for the judged profile. Escalate a test requiring an excluded
defect. Avoid turning incidental behaviour into a compatibility requirement.

## Submit a pull request

Use a short branch for the change and target the repository's current default
branch. For a substantial design choice, describe the alternatives and their
consequences early. The following outline can be pasted into a pull request.

```markdown
## Problem
What did a user or operator observe? How can it be reproduced?

## Change
What changes for clients, stored objects and operators?

## Compatibility and recovery
Which existing behaviour is preserved? Is a migration or rollback step needed?

## Evidence
Which commands ran, on which configuration, and what passed or skipped?
Which risk or open question remains?
```
