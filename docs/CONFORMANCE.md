# Checking Morpheus compatibility

The suite can run against the Python implementation in-process or use HTTP
for portable cases. [SPEC-5 §0](SPEC.md) defines how to handle a disagreement.

> **Destructive setup.** The HTTP harness lists and deletes objects in its
> targets between tests. Use only two empty, disposable spaces with unique
> stores. Never point it at development data, recovery targets or live services.

## In-process run

Follow [the contributor setup](../CONTRIBUTING.md#run-the-local-suite).
Keep `MORPHEUS_TARGET` and `MORPHEUS_GUARDED` unset. Also unset `MORPHEUS_BEARER` for header precedence tests. This exercises the Python
implementation, including tests that require access to local state.

## HTTP run

For this checkout, use two dedicated development instances with the following
settings. The credentials below are public test fixtures. Bind to loopback
and retire both instances after testing. Choose unused ports and verify both
processes started successfully before pointing the suite at them.

| Setting | Open test space | Guarded test space |
| --- | --- | --- |
| Port | 5911 | 5912 |
| `auth_mode` | `dev` | `dev` |
| `dev_api_key` | `dev-key-123` | `dev-key-123` |
| `auth_password` | Empty string | `a-long-password-for-the-test` |
| `storage_backend` | `file` | `file` |
| `storage_path` | New empty directory A | New empty directory B |
| `start_background`, `shell_private`, `cors_enabled` | All false | All false |

Use independent session secrets. Check that environment overrides do not
redirect either instance to another backend. For a different implementation,
configure equivalent behaviour. From the repository root in the active
test environment, run the command only after verifying the targets.

```bash
MORPHEUS_TARGET=http://127.0.0.1:5911 \
MORPHEUS_GUARDED=http://127.0.0.1:5912 \
python -m pytest -q -rs tests -m "not local"
```

The variable assignments apply to that command alone. Stop the test servers
afterwards. Do not reuse the sample keys in a private installation.

## Interpret the results

On 16 December 2026 the Python checkout with six additional SPEC-5 checks produced **75 passed**
in-process and **65 passed, 10 skipped** with the HTTP configuration above.
These are observations for this revision. The HTTP-mode total includes the
[local file concurrency test](../tests/test_storage_concurrency.py), which
exercises Python storage directly even when HTTP targets are configured.

| Checks skipped in the observed HTTP run | How to cover them |
| --- | --- |
| Session expiry (1) | Exercise the local signed-cookie test or an equivalent controlled expiry test. |
| Scheduler operation and failure isolation (2) | Run the local timing cases with a scheduled `onTick` and a second faulty object. |
| Backup and recovery (3) | Use the local fixtures or rehearse into a separate empty destination using [Operations](OPERATIONS.md). |
| Static mounts (1) | Verify a configured directory, its index and relative resources. |
| Instrument history (3) | Exercise a controlled provider response, a missing symbol and interval or range validation. |

Report the revision, effective profile, runtime, pass and skip counts and
unresolved discrepancies. A passing run establishes evidence for exercised
cases. Capacity, long-term reliability and recovery objectives require
[separate measurements](QUALITY-ATTRIBUTES.md).

## SPEC-6 transition

The numbers above concern SPEC-5 and the supplied implementation.
[Historical draft 1 checks](RECONSTRUCTION.md) remain available for
reproduction only. The [draft 2 acceptance cases](SPEC-REVIEW.md#acceptance-cases)
cover full replacement, atomic partial edits and observable capabilities.

For each future report, name the approved revision, declared capabilities,
entity fixtures and results. Distinguish an inapplicable entity feature
from a failed server capability. Test a declared capability using a fixture
that exercises it. Universal migration and native storage are outside the
verdict. Under SPEC-6 the approved text governs. Record any discrepancy and
resolve it before certifying the disputed result.
