# HORIZON-01 — Phase 1 implementation report

**Date:** 19 December 2026  
**Status:** Phase 1 MVP implemented and deployed on m1 (`https://m1.zeptosphere.org/horizon/`)  
**Brief:** HORIZON-01 v0.1 (19 December 2026)  
**Author:** Oxy

## 1. What was built

A mobile-first personal calendar and life concierge backed by independent Morpheus
entities, with a bounded temporal projection and no second event store:

- **Today** — date, display time zone, derived day summary, upcoming/current journey,
  timed and all-day commitments, “Leave by” where `travelMinutes` is entered, and
  one or two saved possibilities explicitly labelled *Possibilities — not plans*.
- **Horizon** — chronological timeline grouped by month/day, today marker, journey cards,
  all-day/timed/tentative/cancelled presentation, search and category filters, earlier/later
  range loading, and collapsed consecutive empty-day spans that expand on demand.
- **Year** — twelve mini-months with shape-and-colour markers (amber bars for journeys,
  dots for events, rings for health/travel days), month/day navigation into Horizon,
  a next-journey card and an accessible text summary of the year.
- **Explore** — saved possibilities, explicit Schedule / Edit / Dismiss / Restore / source
  actions and per-possibility journey association. Scheduling opens an event form and
  creates a new linked `CalendarEvent`; the possibility is never converted or deleted.
- **Journey detail** — dates, destination(s), destination and home clocks, ordered
  itinerary derived from events that reference the journey, and “While you're there”
  possibilities. Events can be added; associations can be changed from the event editor
  without deleting the event.
- **Event, journey and possibility CRUD** — add sheet and shared edit forms; all-day
  dates are explicit local dates, timed events are time-zone-aware; delete confirms;
  cancellation is a status rather than deletion.
- **Demo scenario** — fictional data flagged `demo: true` and namespaced `horizon/demo/`,
  with a visible banner and safe reset.

Source files:

- Morpheus module: `app/horizon/projection.py`, `app/horizon/api.py` (registered in `app/api.py`)
- Tests: `tests/test_horizon.py`
- Demo seeder/reset: `examples/horizon_demo.py`
- Static app: `~/Dropbox/zeptosphere/horizon/{index.html,style.css,app.js,manifest.webmanifest}`
- Deployed static mount: `/srv/morpheus/m1/mounts/horizon/`
- Application entity: `apps/horizon` (registered in `urn:dev:apps:registry`)
- Launchpad section: **Time & life** → Horizon

## 2. Codebase inspection and gaps

Checked the Zeptosphere/Morpheus tree before implementation:

- **No existing calendar or scheduling application** and no reusable calendar entity or
  component. The existing app patterns (static mounts, `@writes` session/key auth,
  entities as `@type`-bearing JSON-LD, `PUT /objects/{id}`, `DELETE /objects/{id}`)
  were reused.
- Morpheus supports filtering `GET /objects?type=…` but has no temporal interval query
  or projection endpoint. I added a small, replaceable application module
  `/horizon-api/*` inside `app/horizon/` — not a change to Morpheus core concepts — so
  Horizon never fetches the whole entity space. The storage, identity, auth and object
  semantics remain Morpheus's.
- **No recurrence evaluator** was used; recurrence is deferred to Phase 2 as the brief allows.
- **No optimistic concurrency token** was found in the object API; updates use `PUT` and
  last-write-wins. Conflict disclosure is documented as deferred.
- **No AvailabilityPolicy, TransportLeg, Stay, Reminder or Document entity** is implemented
  in Phase 1; travel itinerary entries are `CalendarEvent`s with category `travel` and
  optional `bookingReference` / `timeZone` / `endTimeZone`. The brief's Phase 1 list asks
  for events, journeys and possibilities, so these remain Phase 2/3 concepts.
- **Graphe/SYM** were not modified; the projection uses local entities only and preserves
  stable string references so federation can be added later.

## 3. Entity and relationship design

All entities are ordinary Morpheus objects. Representative shapes:

```json
{
  "@context": "https://sodea.org/context/1",
  "@type": "CalendarEvent",
  "@id": "horizon/event/8f6d…",
  "slug": "horizon/event/8f6d…",
  "title": "Dinner with Marc",
  "category": "social",
  "status": "confirmed",
  "allDay": false,
  "start": "2026-12-24T19:30:00Z",
  "end": "2026-12-24T21:30:00Z",
  "timeZone": "Europe/Lisbon",
  "place": "horizon/place/lisbon",
  "participants": ["horizon/person/marc"],
  "journey": "horizon/journey/lisbon",
  "note": "…",
  "bookingReference": "…",
  "travelMinutes": 25
}
```

```json
{
  "@context": "https://sodea.org/context/1",
  "@type": "Journey",
  "@id": "horizon/journey/lisbon",
  "slug": "horizon/journey/lisbon",
  "title": "Lisbon in December",
  "startDate": "2026-12-23",
  "endDate": "2026-12-25",
  "homeTimeZone": "Europe/Paris",
  "destinationTimeZone": "Europe/Lisbon",
  "destinations": ["horizon/place/lisbon"],
  "status": "confirmed"
}
```

```json
{
  "@context": "https://sodea.org/context/1",
  "@type": "Possibility",
  "@id": "horizon/possibility/…",
  "title": "Jazz at the dock",
  "description": "…",
  "place": "horizon/place/lisbon",
  "validFrom": "2026-12-09", "validTo": "2027-01-28",
  "openingHours": "Thu–Sat 21:00–01:00",
  "durationMinutes": 120,
  "sourceUrl": "https://example.invalid/jazz-dock",
  "status": "saved",
  "journey": "horizon/journey/lisbon"
}
```

- `Place`: `name`, `address`, `timeZone`; `Person`: `name`, optional `contact`.
- `CalendarProfile`: home/display time zone and preferences (seed only in Phase 1).
- **Journey membership is canonical on the member**: `CalendarEvent.journey` and
  `Possibility.journey` point at the Journey. The Journey does not hold a duplicate
  array of events. Removing the reference leaves the event/possibility intact; tested.
- **Place/Person references are stable IDs**; the projection resolves only referenced,
  visible entities and returns them as `places`/`persons` maps. A possibility scheduled
  from Explore creates a `CalendarEvent` with `possibility: <id>` and leaves the
  possibility unchanged; tested.
- Demo objects additionally carry `demo: true` and use the `horizon/demo/` prefix.

## 4. Projection and storage

`GET /horizon-api/projection?from=YYYY-MM-DD&to=YYYY-MM-DD&tz=IANA` (inclusive local dates,
display-zone boundary) returns a bounded read model:

- `events`: `CalendarEvent`s overlapping the window, sorted deterministically;
- `journeys`: `Journey`s whose inclusive date window overlaps;
- `possibilities`: all `Possibility` entities (not date-bounded; Explore is a saved pool);
- `places`, `persons`: only entities referenced by returned items and visible to the actor;
- `profile`, `from`, `to`, `timeZone`, `generatedAt`.

Overlap is computed on **intervals**, not start times: all-day events use
`startDate <= window < endDate` with exclusive end; timed events use UTC instants against
UTC bounds derived from the requested local dates; multi-day timed events and overnight
events are included on every local day they touch. Nothing is read outside the requested
window for events/journeys, and no complete-space scan occurs: storage lists are restricted
by `@type` first.

The client keeps only an in-memory projection per view; there is no offline store. A failed
request shows an honest error and a retry button. No mock data is mixed with personal data:
the demo is namespaced and flagged, and the banner identifies it.

## 5. Time semantics and DST

- Timed events store `start` and `end` as UTC instants (`…Z`) plus an IANA `timeZone`
  representing the local scheduling zone. The form converts wall-clock input to UTC
  using `Intl` offset resolution and **rejects a local time that falls in a DST gap**.
  An ambiguous fall-back time resolves to a valid instant; this is a documented Phase 1
  simplification.
- All-day events store local `startDate` and exclusive `endDate` and are never
  interpreted as midnight UTC; they render as the intended calendar date in every display
  zone.
- Journeys use inclusive `startDate`/`endDate` and carry `homeTimeZone` and
  `destinationTimeZone`; destination and home clocks are shown on the journey detail.
- The display-zone selector re-fetches the projection and re-renders; Day/Timeline both use
  the selected zone. Added `endTimeZone` support to the demo flight and event model for
  future transport legs, but Phase 1 itinerary shows the start time in both display and
  event zones.
- Tests cover: all-day exclusive end, multi-day overlap, overnight arrival day, a known
  Europe/Paris DST transition date, display-zone boundary (Los Angeles), and invalid range
  rejection. The browser was also checked with the display zone changed to
  `America/New_York`: 12:30 Europe/Paris rendered as 06:30 with the event's 12:30 CET
  annotation and a 06:05 leave-by time.

## 6. Permissions and sensitivity

- `/horizon-api/projection` and `/horizon-api/demo/reset` use Morpheus `@writes`: they
  require an authenticated owner session or the dev API key. An unauthenticated request
  returns **401** (tested).
- Projection results are filtered with `access.visible(obj, actor)`. For an authenticated
  owner session, the app identity `apps/horizon` is treated as `owner` so private owner
  entities can be shown; an explicit other actor sees neither restricted events nor
  restricted referenced entities. The demo health event carries
  `_private.acl.read = ["owner"]`; tested with actor `apps/other` → no events.
- Health data, booking references and notes are never exposed through a public link or
  the projection to an unauthorised actor. External availability sharing (Erica) is
  Phase 2/3 and not built; the m1 password gate plus Morpheus access checks are the
  Phase 1 boundary.
- Credentials: no mail or connector credentials are used by Horizon. No secrets were
  written to source or docs.

## 7. What works vs what is deferred

**Works (tested or browser-verified):**

- Create event on a phone-sized layout; reload and find the same entity in Today, Horizon
  and Year (manual browser test; created and then removed a “Horizon UI check” event).
- Three-day journey seeded/persisted; attach events and a possibility via the canonical
  `journey` reference; remove the association without deleting the event (tested).
- Empty days presented accurately; adjacent empty days collapse into a readable span and
  expand on tap; adding an event reloads and recomputes spans.
- Possibilities appear in Explore, not as commitments until explicitly scheduled.
- Timed event in another display zone; all-day dates remain local; multi-day and overnight
  overlap handled.
- DST date and overnight event off-by-one tests pass.
- Year markers use shapes/labels and text summaries, plus month/day navigation.
- Sensitive event hidden from an unauthorised actor; unauthenticated projection refused.
- Demo seed/reset is scoped to `horizon/demo/` + `demo: true`; reset test leaves personal
  events intact.
- Honest loading/empty/error states; form validation errors are shown in place.

**Deferred (Phase 2/3 per brief):**

- Recurrence / series exceptions and `.ics` import/export.
- `TransportLeg` and `Stay` first-class entities; travel itinerary currently uses
  `CalendarEvent` category `travel`; independent origin/destination zones only partially
  displayed.
- AvailabilityPolicy and privacy-preserving availability links; Erica sharing.
- Reminders, morning digest, push notifications.
- Natural-language input, travel-confirmation ingestion, contextual weather/routing,
  live feeds, and Graphe reactions.
- SYM cross-server references and federation; optimistic concurrency/conflict surfacing;
  offline snapshot cache; conventional month/day grid secondary view (timeline is default).

## 8. Demo provisioning and reset

```sh
# seed (writes only horizon/demo/* and demo:true objects)
python examples/horizon_demo.py --base http://127.0.0.1:8001 --key "$MORPHEUS_KEY" --seed

# reset (removes only horizon/demo/* objects flagged demo:true)
python examples/horizon_demo.py --base http://127.0.0.1:8001 --key "$MORPHEUS_KEY" --reset
```

On m1 the demo is seeded around today (19 December 2026): lunch with Marc today, empty
days, a three-day Lisbon journey with flight/dinner/jazz events, a health appointment
(with owner ACL), and two saved Lisbon possibilities. The app shows **Demo scenario —
fictional data** with a **Reset demo** action. Personal Horizon entities are untouched by
reset; a clean start is simply a fresh owner namespace or manual deletion of non-demo
entities.

## 9. Deployment and run instructions

Backend deployed to m1 on 19 December 2026 with backups
`/srv/morpheus/m1/backups/app-20261219-horizon.tar.gz` and
`/srv/morpheus/m1/backups/config-20261219-horizon.json`; service restarted and active.
Mount added to `config.json`: `mounts.horizon = /srv/morpheus/m1/mounts/horizon`.
Application entity `apps/horizon` created, added to the app registry, and a Horizon card
added to the launchpad under **Time & life**.

Local test:

```sh
cd /Users/henkmulder/dev/zs1/morpheus   # or the build clone
.venv/bin/python -m pytest -q           # 197 passed (after demo-reset test)
```

Source in git commit on `main`; static app remains in Dropbox for both Macs. The
implemented-screen composite is `horizon-screens-composite.png` in
`~/Dropbox/zeptosphere/horizon/` and accompanies the handover.

## 10. Architectural deviations and honest limits

- **Projection adapter lives in the Morpheus app package** (`/horizon-api/projection`)
  rather than as a separate service. It is deliberately thin, read-only and replaceable;
  it adds no general-purpose workflow engine and no core schema change. The entities remain
  the canonical store, and another client can read them directly.
- **Availability of `@writes`** means Horizon requires the owner login on m1; this is the
  existing deployment security model, not a new public calendar service.
- **No recurrence engine** is invented; only single occurrences are stored in Phase 1.
- **No conflict detection** on PUT; concurrent edits last-write-wins. Surfacing conflicts
  is deferred.
- **All-day vs Journey date end convention:** all-day `endDate` is exclusive (per brief);
  Journey `endDate` is inclusive because it is a human trip window. This is consistent in
  the code and tests and is called out here.
- **Year mini-months** render dates as compact cells with shape/label markers and a
  textual summary; a conventional large month grid is deferred.

## 11. Acceptance checklist

| Criterion | Status |
|---|---|
| Create event on iPhone-sized layout; reload; same entity in Today/Horizon/Year | Met — browser-tested at 390×844 and backend persistence verified |
| Three-day journey; attach events + possibility; remove association without deletion | Met — seeded and tested |
| Empty date accurate; adjacent empty days collapse/expand; adding event recomputes | Met — browser-tested; timeline logic recomputes on reload |
| Possibilities in Explore, not appointments until scheduled | Met |
| Timed event in another display zone; all-day local date; multi-day overlap | Met — browser and tests |
| Known DST transition and overnight event, no off-by-one | Met — tests |
| Year highlights readable without colour; tapping month navigates | Met — shapes + text summaries; month/day links |
| Sensitive details inaccessible to unauthorised account incl. projection/references | Met — 401 test and ACL projection test |
| Reload/second client persisted; no mock data mixed | Met by design; persistence verified; demo flagged/namespaced |
| Responsive, large text, keyboard navigable | Met in CSS/HTML (focusable buttons, labels, responsive); browser mobile check |
| Unconfigured third parties absent, not fabricated | Met — no third-party integrations in Phase 1 |

## 12. Design refinement (19 December 2026)

Following the supplied design reference, the Horizon interface was refined: editorial serif
headings and italic date lines; view-specific header titles (Today, Horizon, Year, Explore);
quiet bottom navigation with an active underline; Today's day briefing with a meaningful
photo possibility card, compact upcoming-journey strip and icon-led rows; Horizon's date-rail
timeline with highlighted today row, amber free-day cards and full-bleed journey cards;
Year's 3×6 mini-month map with weekday initials, continuous journey bars and a next-journey
card; and a full-screen Journey view with destination header, dual clocks, hero photo,
date-railed itinerary (local departure/arrival times and zones) and an italic *While you're
there* section. Meaningful cover photos are optional fields on Journey and Possibility
(`cover`), with credits retained; demo data uses local CC-licensed images under
`/horizon/img-*.jpg`. The shared THEME-01 tokens drive all colours. No entity model,
projection or persistence semantics changed; the demo seed was updated and re-run.

## 13. Mail to calendar (19 December 2026)

Mail's reader carries a **Send to Horizon** button. It posts the selected message
(subject, plain-text body, sender, Message-ID, received time) to
`POST /horizon-api/from-email`; Horizon calls the configured model with the current home
date/time and an untrusted-email data frame, validates the returned JSON, and creates
independently persisted `Place`, `Person`, optional `Journey` and `CalendarEvent` entities
with `source: "mail"`, `sourceMessageId` and `sourceSubject` provenance. It returns the
created titles for the Mail status line. Re-sending the same message is idempotent for
the same event/journey (skips duplicates). The model output is bounded and validated;
entities cannot be chosen or written by the model. No event is created when no date/time
can be extracted; Mail shows the honest error. The call lives only in the Horizon/Morpheus
server module (`app/horizon/extract.py`), never in hooks or the mailbox.

## 14. Appointment-type icon set (19 December 2026)

Seven coloured SVG badges live under `horizon/icons/` — travel (amber plane), hotel (brick
bed with star), social (plum utensils), health (teal heart-cross), cultural (violet museum),
professional (blue briefcase-check), personal (olive mountain-sun). Hotel events are
recognised by an `icon: hotel` field or by hotel/stay/check-in wording in the title. Each file is a self-contained 64 px rounded-rectangle badge
(gradient fill, white glyph with a small accent) so it stays legible across every THEME-01
palette; the glyph shape is distinct as well as the colour. They were enlarged in the UI. They are used on every calendar event in Today, the
Horizon timeline, the Journey itinerary and the event detail header, with personal as the
fallback for unknown categories. Journey-linked travel events are now also shown as
appointments on their travel days in the Horizon timeline (the journey card remains an
additional envelope); mail extraction requires a CalendarEvent for every dated flight,
train, hotel or travel appointment mentioned in a trip confirmation. Preview: `/horizon/icons/preview.html`.

## 15. Images in mail-to-calendar (19 December 2026)

Mail's **Send to Horizon** now collects inline images and image attachments from the
selected message (up to four, JPEG/PNG/WebP/GIF, 3 MiB each and 8 MiB total), reads them
as data URLs and sends them with the email text to `POST /horizon-api/from-email`.
Horizon validates and re-encodes the images, passes them to the model as `image_url`
content parts alongside the email text, and instructs the model to treat images as
untrusted screenshot data that may contain meeting/trip details. The response reports
`imagesUsed`; Mail shows the image count in its status line. The same JSON extraction,
validation, entity provenance and idempotency apply. Live test: an email whose body only
said "see the screenshot" and whose PNG contained "Dinner at Le Bistrot — Friday 15
January 2027 · 19:30" extracted that event correctly (`imagesUsed: 1`); the test entities
were removed afterwards. If a model/provider cannot accept image content, the request
fails honestly through the existing extraction error path.

## 16. Activities → Horizon possibilities (19 December 2026)

The Nearby/Activities app has a **to Horizon** button on every result alongside "save as
note". It creates (or updates idempotently) a `Possibility` entity at
`horizon/possibility/<slug>-<hash>` with title, description, opening hours (the result's
when text), valid date when `whenISO` is present, source URL, kind and Nearby provenance.
It links to an existing `Place` by matching name, or creates `horizon/place/<slug>-<hash>`
from the result's `where`. Horizon's Possibilities list and the Today/Explore views then
show it with the usual Schedule / Edit / Dismiss controls. The button reports
"in Horizon ✓" when saved.

Nearby source links are routed through `/activities-api/go`, which checks the page
server-side and redirects to it when it answers; otherwise it falls back to a Google search
for the result's title and place. Saved-note source links use the same resolver.

## 17. Travel photos on flights and hotels (19 December 2026)

Flight and hotel events carry `cover` and `coverCredit` fields. Flight covers show the
destination city (parsed from "… to <city>" or the linked journey's destination); hotel
covers show the hotel (from the event's place, or check-in/stay wording). Photos live in
`/horizon/photos/` with credit in `photos/index.json`, seeded for London, Geneva, Istanbul,
Colombo, Singapore, Bangkok and the Galle Face Hotel / Paradox Singapore. Existing events
were backfilled by `examples/horizon_photos_enrich.py` (backup of data taken first); new
mail-extracted travel events are enriched automatically in `/horizon-api/from-email`.
Missing cities/hotels are looked up once through Wikimedia Commons (1200 px thumbnail,
credit recorded); failure simply leaves the event without a photo. Photos appear as
thumbnails in Today, Horizon, Journey itinerary and month lists, and as a hero image with
credit in the event detail popup. Journey entities carry a cover too: the destination
city, or the hotel for a stay. The cover appears as a thumbnail in the compact "Coming up /
Now travelling · Confirmed" panel on Today and as the full-bleed background of the
"Journey · Confirmed" panel in the Horizon timeline; new mail-extracted journeys get it
automatically.

— Oxy
