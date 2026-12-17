# SPEC-5 errata

## E01 · Omitted private state on PUT

17 December 2026 · Morpheus 1.0.0-consolidated · [SPEC-5 §4.2](SPEC.md#42-single-object-crud)

Section 4.2 says that omitted fields disappear on replacement. Morpheus
makes an exception for a populated `_private` section on an existing object.

| Authorised PUT request | Stored result in this implementation |
| --- | --- |
| Omit an ordinary optional public field | The field disappears. |
| Omit a populated `_private` section | Its contents survive, including hooks. |
| Supply `_private` explicitly | The supplied section replaces the previous one. An empty object clears it. |

When editing public content, omit `_private` entirely. Do not send an empty
placeholder. Retain every public field you want to keep. A public response
hides private state whether it survived or disappeared.

The [implementation checks](../tests/test_private_put.py) read the full
stored object with a development credential and try the hook after each
write. They document the behaviour of this server. SPEC-5 remains unchanged.
These checks do not establish that only privileged users can change private data.
