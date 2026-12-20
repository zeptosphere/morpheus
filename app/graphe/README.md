# Graphe — superseded, never served

**Graphe is discontinued.** It was explored in December 2026 as a laboratory for structured,
persistent behaviour, and it was never enabled as a served product. This folder remains only
because the RADAR and BEHAVIOUR-INTERFACE experiments import parts of it.

Do not build on it, document it as a capability of Morpheus, or enable it in a new deployment.
The historical record is [docs/GRAPHE-01.md](../../docs/GRAPHE-01.md) and branch `graphe-01`.
When the dependent experiments are retired or migrated, delete this folder, its tests and the
`/graphe/admin/...` routes in `app/api.py`.
