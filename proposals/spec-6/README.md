# SPEC-6 · Object server proposal

**Draft 3 · 17 December 2026 · Implementation pending**

An editor should be able to replace a note without knowing which private rules govern it. A server should be able to implement those rules in a different language and still demonstrate the same observable behaviour.

| Review question | Document |
| --- | --- |
| What changes and what stays open? | [Decisions D1–D5](DECISIONS.md) |
| What would a server have to do? | [Proposed contract](SPEC.md) |
| How would we know it works? | [Traceability and evidence](TRACEABILITY.md) |
| How would existing clients move across? | [Migration rehearsal](MIGRATION.md) |
| Which rules are inherited? | [Frozen SPEC-5](references/SPEC-5.md) and [incorporation rules](SPEC.md#10-relationship-to-spec-5) |

The released server still follows SPEC-5 with the documented private omission exception. The proposal preserves draft 3's technical wording. The detailed patch format, responses, revision policy and capability declaration remain open for review.

Federation remains optional research. Sym can explore a shared interaction interface without making remote resolution a condition of core compatibility.
