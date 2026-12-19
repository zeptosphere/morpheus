# Radar Explorer — application for exploring the three Radars

**18 December 2026 · served on m1 at `https://m1.zeptosphere.org/radars/` behind the m1 login ·
source in `~/Dropbox/zeptosphere/radar-explorer/` · launch pad entry “Radar Explorer” ·
Application entity `apps/radar-explorer`**

## What it does

A single-page app that talks to the three live Radars through ordinary Morpheus hooks (same-origin
session, no key in the page):

- **Title Radar** — describe, scan, search titles (case-insensitive substring); sample prompts
  `Sri Lanka`, `cold`, `CNC`, `translator`.
- **Capability Radar** — describe, scan, search hook names/descriptions; click a result to call
  `inspect` and show the declared interface (parameters, returns, side effects, entity).
- **Relationship Radar** — describe, scan, incoming/outgoing for an entity, unresolved list;
  results show direction, source, JSON Pointer path, target and resolved flag; clicking an
  entity id in a row loads both directions.
- **Space Radar** — status card, scan/capabilities/describe, a capability selector with sample
  parameters and Discover, and Run research.
- **Combined question** — “Find my notes about Sri Lanka and identify a capability that can
  translate them into French.” It now runs through the Space Radar's `research` hook with three
  independent requests (`titleSearch` Sri Lanka, `capabilitySearch` translate,
  `outgoingRelationships` radar-demo/trip), falling back to the specialist Radars directly if
  Space is unavailable. Live test returned information 4, operation 1, connections 5.

The **Space Radar** tab shows the registry overview, scan/capabilities/describe, a capability
selector (titleSearch, capabilitySearch, typeSearch, incomingRelationships, …) with sample
parameters and a **Discover** button delegating through `discover`, and **Run research** issuing
two independent discovery requests through the Space Radar.

An overview strip shows each Radar's current `describe` summary (now including the Space Radar);
every action is logged in a console panel.

## Sample space

Eight objects were seeded under `radar-demo/…` (source:
`~/Dropbox/zeptosphere/radar-explorer/sample-objects.json`):

- `radar-demo/topic-sri-lanka` — Topic, title “Sri Lanka”
- `radar-demo/notes-sri-lanka` — Note, title “Notes about Sri Lanka”, `topic` and `mentions`
  references
- `radar-demo/translator` — Translator, title “French translator”, capability `translate`,
  reference to its guide
- `radar-demo/translator-guide` — Note, title “Translator guide”, reference `about` the translator
- `radar-demo/text-tools` — TextProcessor, title “Text tools”, capabilities `toMarkdown`,
  `summarise`
- `radar-demo/travel-planner` — TravelPlanner, title “Travel planner”, capability `createItinerary`
- `radar-demo/trip` — Trip, title “Sri Lanka itinerary”, nested `destination.topic`, array
  `notes`, nested array `services[].entity`, and an unresolved `backupTranslator` reference
- `radar-demo/old-map` — Note, title “Old map of Sri Lanka”, `supersededBy` the trip

After seeding, the live Radars were rescanned: Title Radar 466 titles; Capability Radar 11
capabilities across 6 entities; Relationship Radar 509 entities (after the Application entity was added; 508 before it), 1,593 relationships, 90
unresolved (the sample trip contributes 5 outgoing edges, one unresolved).

## Deployment

- Static files in `/srv/morpheus/m1/mounts/radars/` (`index.html`, `style.css`, `app.js`,
  `sample-objects.json`); m1 config mount `radars` (backup `config-20261218-radars-mount.json`).
- Launch pad gained an **Experiments → Radar Explorer** button.
- Application entity `apps/radar-explorer` (`@type: Application`, kind served, route `/radars/`).
- Checked with the m1 session: `/radars/`, `/radars/style.css`, `/radars/app.js`,
  `/launchpad/` all return 200; `node --check app.js` passes. Assets use `?v=20261218d`
  cache-busting so browsers pick up the Space Radar update.

## Entity space tab

The Explorer's default tab is **Entity space**, driven by `GET /observation/overview`.
It shows object counts and sizes by type, size distribution and largest objects, observation
totals, daily activity, X-Actor identities counted in both directions (calling and being
called), and a filterable table of observed objects with the X-Actors that called them and
the X-Actors they called. The four Radar tabs and the combined question follow after it.

