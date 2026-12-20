# The Weather House

An autonomous Zeptosphere demonstration: a vintage Nixie clock, a real-world
weather station and a little Alpine chalet whose front door opens every five
minutes for a young couple dressed by their persistent entities.

**Live:** https://m1.zeptosphere.org/weather-house/

The application is only a window. The world lives in Morpheus entities on m1
and m2 and keeps running when the page is closed.

## Entity architecture

| Entity | Server | Responsibility |
|---|---|---|
| `Weather` | m1 | Open-Meteo observations for Divonne-les-Bains (46.328 N, 6.134 E); `onTick` every 15 min via `http_get()`; keeps the last good observation and marks stale on failure. |
| `House` | m2 | Departure schedule (normal: every 300 s, out for 75 s), occupancy, door state, departure history. `onTick` every 5 s. It always lets the couple out — no time-of-day or weather gate; only unavailable/stale weather can stop a clothing decision. |
| `Couple` | m2 | On `chooseOuting`, reads Weather through SYM and Wardrobe locally, selects clothing from the wardrobe rules, returns the choice. During the night window (23:00–07:00 local, rule on Wardrobe) it chooses nightwear — pyjamas, nightdress, slippers, dressing gown — and still adds weather accessories such as raincoats/umbrellas or a scarf. |
| `Wardrobe` | m2 | Configurable temperature bands, outfits (two variants each), rain/snow/sun/wind accessories and thresholds. |
| `Departure` | m2 | One entity per outing: time, status, weather snapshot, band, outfits, items; created and closed by House. |

Relationships use canonical `urn:uuid:` identities. The live manifest is
`weather-house.json`; the app reads the same ids from `config.js`.

## SYM configuration (one time, operator)

The Weather House uses SYM-02 Revision 2 generic entity introductions. There are no
per-entity `sym.routes` and no entity IDs listed in peer policies:

- both servers: `sym.enabled: true`, `sym.dynamic.enabled: true`, peers with `protocol: "sym/2"`
  and `inbound`/`outbound` policies using `targets: ["*"]`, the operations/hooks needed
  (Weather House uses `get` only; `hook` caller for m2→m1);
- the endpoint on each peer entry is the only address configuration; moving an authority needs
  only that endpoint changed, not entity routes.

Provision both servers, then introduce the relationships once with the Python SDK:

```sh
# m1 (owner): get the Weather reference {"id": ..., "authority": <m1 serverId>}
MORPHEUS_URL=https://m1.zeptosphere.org ... python3 provision.py reference-m1

# m2 (receiving space): verify and record the Weather route
MORPHEUS_URL=https://m2.zeptosphere.org ... \
  WEATHER_REFERENCE='<reference json>' python3 provision.py introduce-m2

# m2: get references for the entities m1's page reads
MORPHEUS_URL=https://m2.zeptosphere.org ... python3 provision.py references-m2

# m1: introduce House, Couple and Wardrobe from m2's authority
MORPHEUS_URL=https://m1.zeptosphere.org ... \
  python3 provision.py introduce-m1 --authority <m2 authority>
```

The front page is served from m1, so the browser reads House/Couple/Wardrobe through m1 and
Weather locally; Couple→Weather is the governed cross-server GET from m2 to m1. House→Couple is
local. Sharing a reference does not grant access: peer policy and each entity's ACL remain
separate and unchanged.

## Provisioning and removal

The script uses the Python SDK and reads `MORPHEUS_URL`, `MORPHEUS_API_KEY`,
`MORPHEUS_ACTOR`. Each role uses its own server's environment.

```sh
python3 provision.py plan --manifest weather-house.json   # ids + config.js + SYM checklist
MORPHEUS_URL=https://m1.zeptosphere.org ... python3 provision.py provision-m1
MORPHEUS_URL=https://m2.zeptosphere.org ... python3 provision.py provision-m2
```

Removal touches only the manifest's ids and the Departures owned by its House:

```sh
MORPHEUS_URL=https://m1.zeptosphere.org ... python3 provision.py remove-m1
MORPHEUS_URL=https://m2.zeptosphere.org ... python3 provision.py remove-m2
```

## Locations

Choose from the selector beside the date, or with the operator script on m1:

```sh
MORPHEUS_URL=https://m1.zeptosphere.org ... python3 provision.py set-location --place namur
```

Places: Divonne-les-Bains, Namur, Tannay (Vaud), London, Amsterdam,
Saint-Jean-Cap-Ferrat, Puerto Pollensa, Sevilla, Bangkok. The selector patches the
Weather entity's place/coordinates and invokes its own `onTick`; the browser
still never calls Open-Meteo, and House/Couple decisions continue through the
same entities. Each place uses Open-Meteo local time (`timezone=auto`) for its
hourly forecast.

## Modes

Normal mode is real weather and five-minute departures. Demonstration modes
change only entity fields; the application is unchanged.

```sh
# m2: shorter cadence (20 s interval, 10 s outing)
python3 provision.py accelerate --interval 20 --outing 10
python3 provision.py normal

# m1: configurable simulated weather, or simulated provider failure
python3 provision.py weather-simulate --preset rain   # clear|rain|snow|cold|storm
python3 provision.py weather-offline                   # stale; Couple refuses; House skips
python3 provision.py weather-live
python3 provision.py refresh-m1                        # invoke Weather onTick now
```

## Inspection

Departure history is a separate read-only script aimed at m2:

```sh
MORPHEUS_URL=https://m2.zeptosphere.org ... python3 inspect_departures.py --limit 5
```

## Presentation layer

The page is designed around the little house alone: the house scene is the full
hero, with a small frosted weather badge on the landscape (temperature and
condition), a quiet caption plaque beneath it (house, occupancy, outings), and an
open almanac below: the air right now (feels like, wind, rain, today's high/low)
and the next five hours. No Nixie clock: local place time sits small in the
header beside the location selector and the live indicator. The scene is the
only fixed design element; everything else is quiet furniture around it. Assets
are versioned and `Cache-Control: no-store` is set so a stale tab cannot freeze it.

`index.html`, `style.css`, `app.js` are static files mounted at
`/srv/morpheus/m1/mounts/weather-house` (`m1` mount `weather-house`). The page:

- reads the six objects through the Morpheus API; it never calls Open-Meteo and
  never selects clothing or starts an outing;
- uses the browser clock only for the Nixie tubes and local lighting;
- animates the door and couple from House occupancy and shows the outfits
  recorded on the latest Departure;
- shows rain, snow, cloud, wind and time-of-day from the Weather entity;
- adapts the whole scene to the selected place (`scenes.js`): Alpine chalet and
  snowy meadow (Divonne, Tannay with Lake Geneva), brick house above the Meuse
  (Namur), London terrace with Big Ben and the Eye, Amsterdam canal gables and
  bridge, ochre villa with sea and cypresses (Saint-Jean-Cap-Ferrat), whitewashed
  villa on a Pollensa beach, Seville courtyard with orange tree and Giralda,
  and a teak stilt house by a Bangkok river with palms and temple spires;
- uses the selected place's local time for its lighting and sun/moon position
  (the Nixie tubes stay on the viewer's clock);
- refuses to present a stale observation as current;
- shows both figures side by side (0.8 scale inside, 1.6 outside, 30-unit spacing);
- the couple always comes out, whatever the weather or hour; at night the
  Wardrobe dresses them in pyjamas/nightdress and slippers, with umbrellas when
  it rains (verified: nightwear + raincoats + scarves in a Bangkok thunderstorm,
  and a Saint-Jean departure during a simulated thunderstorm).

## What was verified live (20 December 2026)

- Weather fetched real Open-Meteo data for Divonne-les-Bains; 15-minute
  scheduler refresh tested (temporary 8 s schedule changed `lastAttemptAt`).
- m2 resolved Weather over SYM; Couple returned winter clothes + umbrellas at
  2.7 °C apparent, rain; snow simulation returned winter coats/hats/boots; clear
  24 °C returned summer clothes + sunglasses, with alternating variants.
- Simulated provider failure: Weather kept 5.8 °C marked stale; Couple returned
  `ok: false, "Weather is stale or unavailable"`; House skipped the outing.
- Normal cadence: departure at 16:13:57, next departure 300.0 s later, return
  75.0 s later; canonical UUIDs.
- Accelerated departures continued with the browser closed, and resumed after
  restarting `morpheus-m2` (departure count 10 → 11); reopening the page
  reconstructed the scene from the entities.
- Departure history inspected with `inspect_departures.py`.
