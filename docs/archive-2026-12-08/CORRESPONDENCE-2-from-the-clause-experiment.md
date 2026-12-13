# Correspondence — section 2

Source: **Morpheus-SPEC-5.md §2, as supplied 8 December 2026**.

46 fragments of the original, each mapped to the clause that carries it. A fragment with no clause is a gap; a clause with no fragment is an addition.

| fragment | original | clause | kind | rev | note |
|---|---|---|---|---|---|
| 2.1 | On HTTP PUT, validate against base and then against <schema_path>/<lowercase @type>.json if present. | `SC-2-01` | contract | 1 |  |
| 2.2 | Missing path/schema with strict=true fails; strict=false falls back to base. | `SC-2-02` | contract | 1 |  |
| 2.3 | Existing schemas are enforced even when strict=false. | `SC-2-02` | contract | 1 |  |
| 2.4 | Reads do not perform schema validation: GET and collection responses may contain records written by raw hook s | `SC-2-03` | contract | 2 |  |
| 2.5 | Apply access control and projection normally; do not reject or omit a readable record solely because it fails  | `SC-2-03` | contract | 2 |  |
| 2.6 | No general JSON-LD expansion, relationship checks or class inheritance. | `SC-2-04` | contract | 1 |  |
| 2.7 | slug is optional and may be null. | `SC-2-05` | contract | 1 |  |
| 2.8 | An explicit empty string is invalid and returns 400 on PUT. | `SC-2-05` | contract | 1 |  |
| 2.9 | ID need only be a string in validator, and HTTP PUT assigns it from path. | `SC-2-06` | contract | 1 |  |
| 2.10 | Top-level public projection removes exactly _private; nested keys remain untouched. | `SC-2-07` | contract | 1 |  |
| 2.11 | The base schema itself: @context, @id and @type required; additionalProperties true. | — none — | — | — | carried by the retained schema block in the document, not repeated as a clause |
| 2.12 | Storage primitives: load an exact ID or return None; delete an exact ID if present; list all or with exact top | `SC-2-12` | incidental | 1 |  |
| 2.13 | save replaces the entire object and requires @id (file backend: a bad request when missing). | `SC-2-25` | contract | 1 |  |
| 2.14 | Raw hook storage operations have no automatic validation, lifecycle hooks, version or timestamp assignment. | `SC-2-08` | contract | 2 |  |
| 2.15 | security exclusions still apply to authorization. | `SC-2-08` | contract | 2 |  |
| 2.16 | File backend creates <storage_path>/objects/. | `SC-2-09` | contract | 3 |  |
| 2.17 | One JSON document per object, filename is the URL percent-encoded ID (Python quote, safe="") plus .json. | `SC-2-09` | contract | 3 |  |
| 2.18 | UTF-8, indent 2, ensure_ascii=False. | `SC-2-09` | contract | 3 | conflict in the source: stated as part of the persisted-format contract, then labelled Incidental in the same paragraph. Resolved towards the Incidental label. |
| 2.19 | Save must publish a complete object atomically: a reader sees the old or the new complete document, never a pa | `SC-2-09` | contract | 3 |  |
| 2.20 | …assuming a successful replacement and no competing writer corrupting the staging file. | `SC-2-26` | contract | 1 |  |
| 2.21 | This is not a multi-writer consistency guarantee. | `SC-2-15` | contract | 1 |  |
| 2.22 | The reference writes a sibling .json.tmp and replaces the target. | `SC-2-10` | incidental | 1 |  |
| 2.23 | indentation and Unicode serialization style are incidental. | `SC-2-09` | contract | 3 |  |
| 2.24 | Read each *.json for list; unreadable files log a warning and are skipped; individual load errors propagate. | `SC-2-11` | incidental | 1 |  |
| 2.25 | No locking, uniqueness transaction, tombstone or history file. | `SC-2-14` | contract | 2 |  |
| 2.26 | Mongo: database mongo_db, collection objects, identity field @id; API projections omit Mongo _id. | `SC-2-13` | contract | 1 |  |
| 2.27 | Native query filters, replace_one upsert, delete_one, no explicitly established indexes. | `SC-2-24` | incidental | 1 |  |
| 2.28 | No cross-object transaction or concurrent read-modify-write consistency; stronger consistency is allowed. | `SC-2-15` | contract | 1 |  |
| 2.29 | Resolution for GET/render/history/hook: an empty reference fails. | `SC-2-16` | contract | 1 |  |
| 2.30 | If the reference contains a colon, load the exact ID first. | `SC-2-17` | contract | 1 |  |
| 2.31 | …then scan _private.aliases membership, first match. | `SC-2-17` | contract | 1 |  |
| 2.32 | Otherwise scan the live slug first, then _private.slugAliases, first match. | `SC-2-17` | contract | 1 |  |
| 2.33 | No fallback to an exact colonless ID. | `SC-2-17` | contract | 1 |  |
| 2.34 | PUT/DELETE and hook storage helpers use exact IDs, not this resolution. | `SC-2-18` | contract | 1 |  |
| 2.35 | Slug validation on PUT only, with the stated pattern and Python regex match semantics. | `SC-2-19` | contract | 1 |  |
| 2.36 | Segments start and end alphanumeric. | `SC-2-19` | contract | 1 |  |
| 2.37 | None bypasses the check. | `SC-2-19` | contract | 1 |  |
| 2.38 | Scan other objects for the same slug or membership in their slugAliases; conflicts return 409. | `SC-2-20` | contract | 1 |  |
| 2.39 | No automatic aliases on rename; the caller supplies them. | `SC-2-21` | contract | 1 |  |
| 2.40 | Aliases are not validated for uniqueness. | `SC-2-21` | contract | 1 |  |
| 2.41 | Within a resolution phase, if several objects match, the choice is unspecified. | `SC-2-22` | uncertainty | 2 |  |
| 2.42 | The reference scans filesystem glob order (Mongo enumeration order for Mongo). | `SC-2-22` | uncertainty | 2 |  |
| 2.43 | No stable ordering or tie-break is required. | `SC-2-22` | uncertainty | 2 |  |
| 2.44 | Clients must avoid ambiguous aliases. | `SC-2-22` | uncertainty | 2 |  |
| 2.45 | Deletion frees names; a later lookup returns 404 unless another object resolves. | `SC-2-23` | contract | 1 |  |
| 2.46 | No stored revision history. | `SC-2-14` | contract | 2 |  |

## Clauses with no fragment of their own

None: every clause in this section carries a fragment of the original.

