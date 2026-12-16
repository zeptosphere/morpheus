# Morpheus reconstruction evidence

**16 December 2026** · Historical record and local verification

The original question was whether an independent implementation could be
built from the written contract and judged through observable behaviour.
This report separates the evidence from the requirements.

> **Historical evidence for draft 1.** The opt-in file named
> `tests/spec6_candidate.py` checks the former omission proposal and a
> Python storage detail. Neither is a draft 2 conformance test. The
> [new acceptance cases](SPEC-REVIEW.md#acceptance-cases) need separate
> implementation and measurement.

## Baseline provenance

The [archived SPEC-5](baselines/SPEC-5.md) is a byte-for-byte copy of
`morpheus/docs/SPEC.md` in `morpheus-main-2026-12-16.zip`. Its baseline date
is 8 December 2026. SHA-256 of the original file and the archive copy:

```text
63558cede7988ce6bb342e2793d25830e60960c78134765273e500b8e289d4e3
```

The original text describes a reconstruction-informed candidate. Its §13.3
records a previous build reported at 57 of 58 assertions. The record discusses
header casing, rejected hook source and a collection envelope error in earlier
attempts. It does not identify the last failed assertion. The submitted
checkout lacks the original traffic captures and full historical harness.
The historical count cannot be compared directly with today's pytest cases.

## What was exercised

The source and HTTP target were the same Python implementation, reporting
`1.0.0-consolidated`. Tests ran under Python 3.12.16 with Node.js 24.24.0
and a fresh virtual environment containing the repository dependencies and
pytest. The HTTP run started two separate loopback processes using temporary
file stores, the development credential fixture, one password-gated profile,
independent session secrets, disabled cross-origin sharing, disabled background
work and default operator-view protection. See [Conformance](CONFORMANCE.md)
for the configuration and commands.

| Run | Passed | Skipped | Interpretation |
| --- | ---: | ---: | --- |
| Supplied suite, in-process | 69 | 0 | Existing behaviour before adding tests |
| Supplied suite, HTTP mode | 59 | 10 | Includes one direct Python storage test |
| Extended SPEC-5 suite, in-process | 75 | 0 | Six additional cases |
| Extended SPEC-5 suite, HTTP mode | 65 | 10 | 64 HTTP cases and one direct storage test |
| Draft 1 candidate, in-process | 4 | 0 | Three replacement cases and native JSON interchange |
| Draft 1 candidate, HTTP mode | 3 | 1 | File interchange requires local access |

The rows overlap. Do not sum them to obtain a coverage figure.

### Reproduce the additional checks

From the repository root with the test environment active:

```bash
unset MORPHEUS_TARGET MORPHEUS_GUARDED MORPHEUS_BEARER
python -m pytest -q -rs tests/test_spec5_contract.py
python -m pytest -q -rs tests/spec6_candidate.py
```

For HTTP checks, first prepare the **two empty disposable targets** in
[Conformance](CONFORMANCE.md). The regular HTTP suite deletes objects in
test setup. Never use a working or recovery space. With those fixtures running:

```bash
MORPHEUS_TARGET=http://127.0.0.1:5911 \
MORPHEUS_GUARDED=http://127.0.0.1:5912 \
python -m pytest -q -rs tests/spec6_candidate.py
```

The candidate module is intentionally named outside normal pytest discovery.
Its success demonstrates agreement with the current Python implementation.
Only a review decision can make those expectations obligations.

## What the evidence supports

- **Header names.** Three variants of the API key header admitted a full
  collection read. A request without a credential was refused. The wire
  test preserves spelling because the usual adapter can recase the header.
- **Precedence.** A valid bearer key succeeded alone. Adding a nonempty
  invalid API key caused refusal under the development profile.
- **Replacement.** A public field omitted from a valid replacement disappeared.
  An invalid Python hook prevented a replacement and left the prior full
  representation unchanged.
- **Private state.** Omitting a populated private section retained the hook.
  An explicit empty section or an aliases-only section replaced it. The test
  invoked the hook after the write to check the consequence.
- **Native encoding.** The reader loaded the same Unicode object from two
  equivalent UTF-8 encodings of the JSON text under the same encoded filename.
  This exercise says nothing about power failure or concurrent durability.

## Next independent experiment

Declare the operations and entity capabilities under test. Run the same
client against two implementations using controlled inputs. Compare responses,
state transitions, failures and applicable events. Use an entity with no
subscriptions as a control, then test a subscribing entity separately.
Record any runtime-specific source requirements. Attempt transfer only for
an agreed migration scenario and report it separately. The experiment
requires no shared backend or universal source interpreter.
