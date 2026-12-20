#!/usr/bin/env python3
"""Provision and remove the Weather House ecosystem.

The Weather entity lives on m1; House, Couple, Wardrobe and Departure live on m2.
All objects are ordinary Morpheus entities; this script only creates/removes the
manifest's exact IDs. It never deletes anything outside the manifest.

Run one role's environment at a time, like the other Morpheus examples:

    python3 provision.py plan --manifest weather-house.json
    MORPHEUS_URL=https://m1.zeptosphere.org ... python3 provision.py provision-m1
    MORPHEUS_URL=https://m2.zeptosphere.org ... python3 provision.py provision-m2

Other commands:
    remove-m1 / remove-m2      delete only the manifest's objects on that server
    accelerate / normal        House outing cadence (m2)
    weather-live / weather-simulate / weather-offline   Weather mode (m1)
    refresh-m1                 invoke Weather onTick immediately
    status-m1 / status-m2      print the managed objects
"""
import argparse
import json
import os
import sys
from pathlib import Path
from uuid import uuid4

_HERE = Path(__file__).resolve().parent
for _candidate in (_HERE.parent.parent / "python-sdk", _HERE.parent / "python-sdk"):
    if _candidate.is_dir() and str(_candidate) not in sys.path:
        sys.path.insert(0, str(_candidate))
from morpheus_sdk import EntitySpace, MorpheusError

CONTEXT = "https://zeptosphere.org"
DEFAULT_MANIFEST = "weather-house.json"
PLACES = {
    "divonne": {"label": "Divonne-les-Bains", "latitude": 46.3571, "longitude": 6.13494, "timezone": "Europe/Paris"},
    "namur": {"label": "Namur", "latitude": 50.4669, "longitude": 4.86746, "timezone": "Europe/Brussels"},
    "tannay": {"label": "Tannay", "latitude": 46.30876, "longitude": 6.17732, "timezone": "Europe/Zurich"},
    "london": {"label": "London", "latitude": 51.50853, "longitude": -0.12574, "timezone": "Europe/London"},
    "amsterdam": {"label": "Amsterdam", "latitude": 52.37403, "longitude": 4.88969, "timezone": "Europe/Amsterdam"},
    "saint-jean-cap-ferrat": {"label": "Saint-Jean-Cap-Ferrat", "latitude": 43.68843, "longitude": 7.33361, "timezone": "Europe/Paris"},
    "puerto-pollensa": {"label": "Puerto Pollensa", "latitude": 39.9075, "longitude": 3.0814, "timezone": "Europe/Madrid"},
    "sevilla": {"label": "Sevilla", "latitude": 37.38283, "longitude": -5.97317, "timezone": "Europe/Madrid"},
    "bangkok": {"label": "Bangkok", "latitude": 13.75398, "longitude": 100.50144, "timezone": "Asia/Bangkok"},
}
PLACE = PLACES["divonne"]
WEATHER_QUERY = (
    "&current=temperature_2m,apparent_temperature,precipitation,weather_code,wind_speed_10m"
    "&hourly=temperature_2m,weather_code,precipitation_probability"
    "&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max"
    "&forecast_days=2&timezone=auto&wind_speed_unit=kmh"
)
SOURCE_URL = (
    "https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s%s"
    % (PLACE["latitude"], PLACE["longitude"], WEATHER_QUERY)
)

WEATHER_TICK = """
def _condition(code):
    c = int(code)
    if c == 0:
        return "Clear sky"
    if c in (1, 2):
        return "Partly cloudy"
    if c == 3:
        return "Overcast"
    if c in (45, 48):
        return "Fog"
    if c in (51, 53, 55, 56, 57):
        return "Drizzle"
    if c in (61, 63, 65, 66, 67):
        return "Rain"
    if c in (71, 73, 75, 77):
        return "Snow"
    if c in (80, 81, 82):
        return "Rain showers"
    if c in (85, 86):
        return "Snow showers"
    if c >= 95:
        return "Thunderstorm"
    return "Cloudy"

def run(obj, params, save, load, delete):
    now = datetime_now()
    iso = now.isoformat()
    epoch = now.timestamp()
    obj["lastAttemptAt"] = iso
    mode = obj.get("mode") or "live"
    if mode == "offline":
        obj["consecutiveFailures"] = int(obj.get("consecutiveFailures") or 0) + 1
        obj["stale"] = True
        obj["lastError"] = "Weather provider unavailable (simulated)"
        save(obj)
        return
    if mode == "simulated":
        sim = obj.get("simulation") or {}
        try:
            temp = float(sim.get("temperature", 8))
            code = int(sim.get("weatherCode", 0))
            obj["temperature"] = temp
            obj["apparentTemperature"] = float(sim.get("apparentTemperature", temp))
            obj["weatherCode"] = code
            obj["condition"] = _condition(code)
            obj["precipitation"] = float(sim.get("precipitation", 0))
            obj["windSpeed"] = float(sim.get("windSpeed", 5))
            obj["forecast"] = sim.get("forecast") or []
            obj["lastSuccessAt"] = iso
            obj["lastSuccessEpoch"] = epoch
            obj["available"] = True
            obj["stale"] = False
            obj["lastError"] = None
            obj["consecutiveFailures"] = 0
            obj["observations"] = int(obj.get("observations") or 0) + 1
            save(obj)
        except Exception as exc:
            obj["consecutiveFailures"] = int(obj.get("consecutiveFailures") or 0) + 1
            obj["stale"] = True
            obj["lastError"] = "Simulation failed: " + str(exc)[:300]
            save(obj)
        return
    try:
        url = "https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s" % (obj.get("latitude"), obj.get("longitude"))
        url = url + "&current=temperature_2m,apparent_temperature,precipitation,weather_code,wind_speed_10m&hourly=temperature_2m,weather_code,precipitation_probability&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max&forecast_days=2&timezone=auto&wind_speed_unit=kmh"
        obj["sourceUrl"] = url
        data = http_get(url, as_json=True, timeout=12, ttl=0)
        cur = data.get("current") or {}
        obj["temperature"] = cur.get("temperature_2m")
        obj["apparentTemperature"] = cur.get("apparent_temperature")
        code = cur.get("weather_code")
        if code is None:
            code = 0
        obj["weatherCode"] = int(code)
        obj["condition"] = _condition(code)
        obj["precipitation"] = cur.get("precipitation")
        obj["windSpeed"] = cur.get("wind_speed_10m")
        hourly = data.get("hourly") or {}
        times = hourly.get("time") or []
        temps = hourly.get("temperature_2m") or []
        codes = hourly.get("weather_code") or []
        probs = hourly.get("precipitation_probability") or []
        cur_time = str(cur.get("time") or "")
        obj["currentTime"] = cur_time
        if len(cur_time) >= 13 and "T" in cur_time:
            now_key = cur_time[:13] + ":00"
        else:
            now_key = "%04d-%02d-%02dT%02d:00" % (now.year, now.month, now.day, now.hour)
        forecast = []
        for i in range(len(times)):
            if str(times[i]) >= now_key:
                forecast.append({
                    "time": times[i],
                    "temperature": temps[i] if i < len(temps) else None,
                    "weatherCode": codes[i] if i < len(codes) else None,
                    "condition": _condition(codes[i] if i < len(codes) else 0),
                    "precipitationProbability": probs[i] if i < len(probs) else None,
                })
            if len(forecast) >= 6:
                break
        obj["forecast"] = forecast
        daily = data.get("daily") or {}
        highs = daily.get("temperature_2m_max") or []
        lows = daily.get("temperature_2m_min") or []
        obj["todayHigh"] = highs[0] if highs else None
        obj["todayLow"] = lows[0] if lows else None
        obj["lastSuccessAt"] = iso
        obj["lastSuccessEpoch"] = epoch
        obj["available"] = True
        obj["stale"] = False
        obj["lastError"] = None
        obj["consecutiveFailures"] = 0
        obj["observations"] = int(obj.get("observations") or 0) + 1
        save(obj)
    except Exception as exc:
        obj["consecutiveFailures"] = int(obj.get("consecutiveFailures") or 0) + 1
        obj["stale"] = True
        obj["lastError"] = str(exc)[:400]
        save(obj)
"""

COUPLE_SELECT = """
def run(obj, params, save, load, delete):
    occurrence = int(params.get("occurrence") or 0)
    try:
        weather = entity.get(obj["weather"])
    except Exception as exc:
        return {"ok": False, "reason": "Weather unavailable: " + str(exc)}
    if not isinstance(weather, dict) or not weather.get("available") or weather.get("stale"):
        return {"ok": False, "reason": "Weather is stale or unavailable"}
    try:
        wardrobe = entity.get(obj["wardrobe"])
    except Exception as exc:
        return {"ok": False, "reason": "Wardrobe unavailable: " + str(exc)}
    if not isinstance(wardrobe, dict):
        return {"ok": False, "reason": "Wardrobe is not readable"}
    rules = wardrobe.get("rules") or {}
    now_ts = datetime_now().timestamp()
    last_epoch = weather.get("lastSuccessEpoch") or 0
    stale_after = int(rules.get("staleAfterSeconds") or 2700)
    if not last_epoch or (now_ts - float(last_epoch)) > stale_after:
        return {"ok": False, "reason": "Weather observation is too old"}
    temp = weather.get("apparentTemperature")
    if temp is None:
        temp = weather.get("temperature")
    if temp is None:
        return {"ok": False, "reason": "Weather has no temperature"}
    temp = float(temp)
    code = int(weather.get("weatherCode") or 0)
    precip = float(weather.get("precipitation") or 0)
    wind = float(weather.get("windSpeed") or 0)

    bands = wardrobe.get("bands") or []
    chosen = None
    best = None
    for band in bands:
        if not isinstance(band, dict):
            continue
        minimum = band.get("minApparent")
        if minimum is None:
            continue
        minimum = float(minimum)
        if temp >= minimum and (best is None or minimum > best):
            best = minimum
            chosen = band
    if chosen is None and bands:
        chosen = bands[-1]
    if chosen is None:
        chosen = {"id": "casual", "label": "Casual clothes", "variants": [{}]}

    variants = chosen.get("variants") or [{}]
    variant_index = occurrence % len(variants)
    variant = variants[variant_index] if variants else {}
    names = obj.get("names") or ["Léa", "Tomas"]
    outfits = {}
    for name in names:
        outfits[name] = variant.get(name) or chosen.get("label") or "Clothes"
    items = [chosen.get("label") or "Clothes"]

    accessories = wardrobe.get("accessories") or {}
    keys = []
    rain_codes = rules.get("rainCodes") or []
    snow_codes = rules.get("snowCodes") or []
    sunny_codes = rules.get("sunnyCodes") or []
    is_snow = (code in snow_codes) or code in (71, 73, 75, 77, 85, 86)
    if is_snow:
        if chosen.get("id") != "winter":
            keys.append("winter")
    elif (code in rain_codes) or code >= 95 or precip > float(rules.get("rainPrecipitationMm") or 0.2):
        keys.append("rain")
    if temp >= float(rules.get("sunglassesMinApparent") or 16) and (code in sunny_codes):
        keys.append("sun")
    if wind >= float(rules.get("windyKmh") or 28):
        keys.append("wind")
    for key in keys:
        accessory = accessories.get(key)
        if not isinstance(accessory, dict):
            continue
        label = accessory.get("label")
        if label and label not in items:
            items.append(label)
        detail = accessory.get("items") or {}
        for name in names:
            extra = detail.get(name)
            if extra:
                outfits[name] = outfits[name] + ", " + extra

    snapshot = {
        "temperature": weather.get("temperature"),
        "apparentTemperature": weather.get("apparentTemperature"),
        "weatherCode": code,
        "condition": weather.get("condition"),
        "precipitation": weather.get("precipitation"),
        "windSpeed": weather.get("windSpeed"),
        "observedAt": weather.get("lastSuccessAt"),
        "source": weather.get("location"),
    }
    selection = {
        "band": chosen.get("id"),
        "bandLabel": chosen.get("label"),
        "variant": variant_index,
        "outfits": outfits,
        "items": items,
        "weather": snapshot,
    }
    obj["lastSelection"] = selection
    obj["lastSelectedAt"] = datetime_now().isoformat()
    obj["outings"] = int(obj.get("outings") or 0) + 1
    save(obj)
    result = {"ok": True, "occurrence": occurrence}
    result.update(selection)
    return result
"""

HOUSE_TICK = """
def _departure_id(house_id, count, epoch):
    micros = int(epoch * 1000000)
    seed_a = (micros * 1103515245 + count * 12345 + len(str(house_id)) * 97) & ((1 << 64) - 1)
    seed_b = ((micros ^ (count * 2654435761) ^ (len(str(house_id)) * 40503)) * 6364136223846793005) & ((1 << 64) - 1)
    hx = "%016x%016x" % (seed_a, seed_b)
    hx = hx[0:12] + "4" + hx[13:16] + "8" + hx[17:32]
    return "urn:uuid:%s-%s-%s-%s-%s" % (hx[0:8], hx[8:12], hx[12:16], hx[16:20], hx[20:32])

def _stay_in_reason(obj, weather):
    if weather.get("available") is not True or weather.get("stale") is not False:
        return "weather is stale — staying in"
    ct = str(weather.get("currentTime") or "")
    hour = None
    if len(ct) >= 13 and ct[10:11] == "T":
        try:
            hour = int(ct[11:13])
        except Exception:
            hour = None
    if hour is None:
        hour = datetime_now().hour
    start = int(obj.get("quietStartHour") if obj.get("quietStartHour") is not None else 22)
    end = int(obj.get("quietEndHour") if obj.get("quietEndHour") is not None else 7)
    if start > end:
        quiet = hour >= start or hour < end
    else:
        quiet = start <= hour < end
    if quiet:
        return "night — staying in"
    try:
        code = int(weather.get("weatherCode") or 0)
    except Exception:
        code = 0
    if code >= 95:
        return "thunderstorm — staying in"
    if code in (65, 67, 82):
        return "heavy rain — staying in"
    if code in (75, 77, 86):
        return "heavy snow — staying in"
    try:
        wind = float(weather.get("windSpeed") or 0)
    except Exception:
        wind = 0.0
    if wind >= float(obj.get("maxWindKmh") if obj.get("maxWindKmh") is not None else 45):
        return "strong wind — staying in"
    feel = weather.get("apparentTemperature")
    if feel is not None:
        try:
            feel = float(feel)
            if feel <= float(obj.get("minApparentTemperature") if obj.get("minApparentTemperature") is not None else -8):
                return "bitter cold — staying in"
            if feel >= float(obj.get("maxApparentTemperature") if obj.get("maxApparentTemperature") is not None else 33):
                return "heat — staying in"
        except Exception:
            pass
    return None

def run(obj, params, save, load, delete):
    now = datetime_now()
    iso = now.isoformat()
    epoch = now.timestamp()
    interval = int(obj.get("departureIntervalSeconds") or 300)
    duration = int(obj.get("outingDurationSeconds") or 75)
    occupancy = obj.get("occupancy") or "indoors"

    if occupancy == "outdoors":
        return_at = float(obj.get("returnAtEpoch") or 0)
        if return_at and epoch >= return_at:
            dep_id = obj.get("currentDepartureId")
            if dep_id:
                dep = load(dep_id)
                if isinstance(dep, dict):
                    dep["returnedAt"] = iso
                    dep["status"] = "returned"
                    dep["lastModified"] = iso
                    dep["version"] = int(dep.get("version") or 0) + 1
                    save(dep)
            history = obj.get("history") or []
            kept = []
            for row in history:
                if isinstance(row, dict) and row.get("id") == dep_id:
                    row["returnedAt"] = iso
                    row["status"] = "returned"
                kept.append(row)
            obj["history"] = kept[-20:]
            obj["occupancy"] = "indoors"
            obj["currentDepartureId"] = None
            obj["returnAt"] = None
            obj["returnAtEpoch"] = 0
            obj["lastReturnedAt"] = iso
            save(obj)
        return

    if occupancy == "leaving":
        started = float(obj.get("leavingAtEpoch") or 0)
        if epoch - started < 30:
            return
        obj["occupancy"] = "indoors"
        obj["leavingAtEpoch"] = 0
        obj["lastError"] = "Previous departure attempt timed out"
        save(obj)
        return

    next_epoch = float(obj.get("nextDepartureEpoch") or 0)
    if next_epoch and epoch < next_epoch:
        return

    # Check the place's own weather and local time before stepping out.
    try:
        weather_now = entity.get(obj["weather"])
    except Exception as exc:
        obj["skippedCount"] = int(obj.get("skippedCount") or 0) + 1
        obj["lastSkipReason"] = "weather unavailable — staying in"
        obj["lastError"] = str(exc)[:300]
        obj["nextDepartureEpoch"] = epoch + interval
        save(obj)
        return
    if not isinstance(weather_now, dict):
        weather_now = {}
    stay_reason = _stay_in_reason(obj, weather_now)
    if stay_reason:
        obj["skippedCount"] = int(obj.get("skippedCount") or 0) + 1
        obj["lastSkipReason"] = stay_reason
        obj["lastError"] = stay_reason
        obj["nextDepartureEpoch"] = epoch + interval
        save(obj)
        return

    # One scheduler thread, but persist 'leaving' before the remote call so a
    # crash mid-decision cannot start two outings.
    obj["occupancy"] = "leaving"
    obj["leavingAtEpoch"] = epoch
    save(obj)

    try:
        decision = entity.invoke(obj["couple"], "chooseOuting", {
            "occurrence": int(obj.get("departureCount") or 0) + 1,
        })
    except Exception as exc:
        obj["occupancy"] = "indoors"
        obj["leavingAtEpoch"] = 0
        obj["skippedCount"] = int(obj.get("skippedCount") or 0) + 1
        obj["lastSkipReason"] = "Couple unavailable: " + str(exc)[:300]
        obj["lastError"] = obj["lastSkipReason"]
        obj["nextDepartureEpoch"] = epoch + interval
        save(obj)
        return

    if not isinstance(decision, dict) or not decision.get("ok"):
        reason = "no clothing decision"
        if isinstance(decision, dict) and decision.get("reason"):
            reason = str(decision.get("reason"))
        obj["occupancy"] = "indoors"
        obj["leavingAtEpoch"] = 0
        obj["skippedCount"] = int(obj.get("skippedCount") or 0) + 1
        obj["lastSkipReason"] = reason[:400]
        obj["lastError"] = obj["lastSkipReason"]
        obj["nextDepartureEpoch"] = epoch + interval
        save(obj)
        return

    count = int(obj.get("departureCount") or 0) + 1
    dep_id = _departure_id(obj.get("@id"), count, epoch)
    expected_return_epoch = epoch + duration
    weather = decision.get("weather") or {}
    departure = {
        "@context": obj.get("@context") or "https://zeptosphere.org",
        "@type": "Departure",
        "@id": dep_id,
        "version": 1,
        "lastModified": iso,
        "house": obj.get("@id"),
        "couple": obj.get("couple"),
        "departedAt": iso,
        "returnedAt": None,
        "status": "outdoors",
        "durationSeconds": duration,
        "mode": obj.get("mode") or "normal",
        "band": decision.get("band"),
        "bandLabel": decision.get("bandLabel"),
        "outfits": decision.get("outfits") or {},
        "items": decision.get("items") or [],
        "weather": weather,
    }
    save(departure)
    summary = {
        "id": dep_id,
        "departedAt": iso,
        "returnedAt": None,
        "status": "outdoors",
        "band": decision.get("band"),
        "bandLabel": decision.get("bandLabel"),
        "outfits": decision.get("outfits") or {},
        "items": decision.get("items") or [],
        "weather": weather,
    }
    obj["departureCount"] = count
    obj["currentDepartureId"] = dep_id
    obj["occupancy"] = "outdoors"
    obj["leavingAtEpoch"] = 0
    obj["lastDepartureAt"] = iso
    obj["returnAtEpoch"] = expected_return_epoch
    obj["nextDepartureEpoch"] = epoch + interval
    history = list(obj.get("history") or [])
    history.append(summary)
    obj["history"] = history[-20:]
    obj["lastError"] = None
    obj["lastSkipReason"] = None
    save(obj)
"""


def hook(code):
    compile(code, "<weather-house-hook>", "exec")
    return {"language": "python", "code": code}


def load_manifest(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def save_manifest(path, ids):
    with Path(path).open("x", encoding="utf-8") as fh:
        json.dump(ids, fh, indent=2)
        fh.write("\n")


def plan(args):
    path = Path(args.manifest)
    ids = {k: "urn:uuid:" + str(uuid4()) for k in
           ("weather", "house", "couple", "wardrobe", "departure_seed")}
    ids.pop("departure_seed")
    save_manifest(path, ids)
    config_js = Path(__file__).resolve().parent / "config.js"
    config_js.write_text("window.WEATHER_HOUSE_IDS = " + json.dumps(
        {k: ids[k] for k in ("weather", "house", "couple", "wardrobe")}, indent=2) + ";\n", encoding="utf-8")
    print(json.dumps(ids, indent=2))
    print()
    print("Required SYM configuration (operator, one time):")
    print("  m2.sym.routes[weather] = <m1 serverId>")
    print("  m2 peer m1 outbound.targets += [weather]")
    print("  m1 peer m2 inbound.targets += [weather]")
    print("  m1.sym.routes[house|couple|wardrobe] = <m2 serverId>")
    print("  m1 peer m2 outbound.targets += [house, couple, wardrobe]")
    print("  m2 peer m1 inbound.targets += [house, couple, wardrobe]")
    print("  Operations: get (hooks none for these static routes)")


def documents(ids, accelerated=False):
    weather = {
        "@context": CONTEXT, "@id": ids["weather"], "@type": "Weather",
        "location": PLACE["label"], "place": "divonne",
        "latitude": PLACE["latitude"], "longitude": PLACE["longitude"],
        "timezone": PLACE["timezone"], "sourceUrl": SOURCE_URL,
        "mode": "live", "simulation": None,
        "temperature": None, "apparentTemperature": None,
        "weatherCode": None, "condition": "Waiting for first observation",
        "precipitation": None, "windSpeed": None,
        "forecast": [], "todayHigh": None, "todayLow": None,
        "available": False, "stale": True,
        "lastAttemptAt": None, "lastSuccessAt": None, "lastSuccessEpoch": 0,
        "consecutiveFailures": 0, "lastError": None, "observations": 0,
        "_private": {"hooks": {"onTick": hook(WEATHER_TICK)},
                     "schedule": {"interval": "15m"}},
    }
    couple = {
        "@context": CONTEXT, "@id": ids["couple"], "@type": "Couple",
        "names": ["Léa", "Tomas"],
        "weather": ids["weather"], "wardrobe": ids["wardrobe"],
        "lastSelection": None, "lastSelectedAt": None, "outings": 0,
        "_private": {"hooks": {"chooseOuting": hook(COUPLE_SELECT)}},
    }
    wardrobe = {
        "@context": CONTEXT, "@id": ids["wardrobe"], "@type": "Wardrobe",
        "rules": {
            "staleAfterSeconds": 2700,
            "rainPrecipitationMm": 0.2,
            "rainCodes": [51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82, 95, 96, 99],
            "snowCodes": [71, 73, 75, 77, 85, 86],
            "sunnyCodes": [0, 1, 2],
            "sunglassesMinApparent": 16,
            "windyKmh": 28,
        },
        "bands": [
            {"id": "summer", "label": "Summer clothes", "minApparent": 20,
             "variants": [
                 {"Léa": "linen dress and sandals", "Tomas": "shorts and a light shirt"},
                 {"Léa": "sundress and straw hat", "Tomas": "linen shirt and shorts"},
             ]},
            {"id": "casual", "label": "Casual clothes", "minApparent": 13,
             "variants": [
                 {"Léa": "cotton jumper and jeans", "Tomas": "sweatshirt and chinos"},
                 {"Léa": "light cardigan and trousers", "Tomas": "shirt and light jacket"},
             ]},
            {"id": "jackets", "label": "Jackets and scarves", "minApparent": 5,
             "variants": [
                 {"Léa": "wool coat and long scarf", "Tomas": "dark jacket and scarf"},
                 {"Léa": "quilted jacket and scarf", "Tomas": "field jacket and scarf"},
             ]},
            {"id": "winter", "label": "Winter coats, hats and boots", "minApparent": -100,
             "variants": [
                 {"Léa": "long winter coat, wool hat and boots", "Tomas": "heavy coat, beanie and boots"},
                 {"Léa": "padded coat, fur hat and snow boots", "Tomas": "parka, wool hat and boots"},
             ]},
        ],
        "accessories": {
            "rain": {"label": "Raincoats and umbrellas",
                     "items": {"Léa": "yellow raincoat and umbrella", "Tomas": "navy raincoat and umbrella"}},
            "sun": {"label": "Sunglasses",
                    "items": {"Léa": "round sunglasses", "Tomas": "wayfarer sunglasses"}},
            "wind": {"label": "Scarves in the wind",
                     "items": {"Léa": "windproof scarf", "Tomas": "windproof scarf"}},
            "winter": {"label": "Hats and boots",
                       "items": {"Léa": "wool hat and boots", "Tomas": "beanie and boots"}},
        },
    }
    house = {
        "@context": CONTEXT, "@id": ids["house"], "@type": "House",
        "name": "The little chalet",
        "location": "Alpine meadow above Divonne-les-Bains",
        "weather": ids["weather"], "couple": ids["couple"],
        "occupancy": "indoors", "mode": "accelerated" if accelerated else "normal",
        "departureIntervalSeconds": 20 if accelerated else 300,
        "outingDurationSeconds": 10 if accelerated else 75,
        "departureCount": 0, "skippedCount": 0,
        "quietStartHour": 22, "quietEndHour": 7,
        "maxWindKmh": 45, "minApparentTemperature": -8, "maxApparentTemperature": 33,
        "outdoorPolicy": "daylight and fair weather; in by 22:00, out after 07:00",
        "lastDepartureAt": None, "lastReturnedAt": None,
        "currentDepartureId": None,
        "nextDepartureEpoch": 0, "returnAtEpoch": 0, "leavingAtEpoch": 0,
        "lastSkipReason": None, "lastError": None, "history": [],
        "_private": {"hooks": {"onTick": hook(HOUSE_TICK)},
                     "schedule": {"interval": "5s"}},
    }
    return {"weather": weather, "house": house, "couple": couple, "wardrobe": wardrobe}


def provision(space, doc):
    identity = doc["@id"]
    try:
        space.get(identity)
    except MorpheusError as exc:
        if exc.status != 404:
            raise
    else:
        raise RuntimeError("Refusing to overwrite existing entity %s" % identity)
    status, _ = space._request("PUT", space._path(identity), data=doc)
    if status != 201:
        raise RuntimeError("Expected creation of %s; got HTTP %s" % (identity, status))
    print("Created %s: %s" % (doc["@type"], identity))


def remove(space, ids, keys):
    for key in keys:
        identity = ids[key]
        try:
            status, _ = space._request("DELETE", space._path(identity))
            print("Deleted %s (%s): HTTP %s" % (key, identity, status))
        except MorpheusError as exc:
            if exc.status == 404:
                print("Already absent: %s" % identity)
            else:
                raise


def patch_object(space, identity, fields):
    entity = space.get(identity)
    entity.patch(fields)
    print("Updated %s" % identity)


def set_location(space, weather_id, place_key):
    place = PLACES[place_key]
    patch_object(space, weather_id, {
        "location": place["label"], "place": place_key,
        "latitude": place["latitude"], "longitude": place["longitude"],
        "timezone": place["timezone"], "mode": "live", "simulation": None,
    })
    status, body = space._request("POST", space._path(weather_id) + "/hooks/onTick", data={})
    print("Weather refreshed for %s: HTTP %s" % (place["label"], status))


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=[
        "plan", "provision-m1", "provision-m2", "remove-m1", "remove-m2",
        "accelerate", "normal", "weather-live", "weather-simulate", "weather-offline",
        "refresh-m1", "set-location", "status-m1", "status-m2",
    ])
    parser.add_argument("--manifest", type=Path, default=Path(DEFAULT_MANIFEST))
    parser.add_argument("--interval", type=int, default=20, help="accelerated departure interval (s)")
    parser.add_argument("--outing", type=int, default=10, help="accelerated outing duration (s)")
    parser.add_argument("--preset", choices=["clear", "rain", "snow", "cold", "storm"],
                        default="rain", help="simulated weather preset")
    parser.add_argument("--place", choices=list(PLACES), default="divonne",
                        help="weather location")
    args = parser.parse_args()
    if args.command == "plan":
        plan(args)
        return

    ids = load_manifest(args.manifest)
    space = EntitySpace.from_env()
    if args.command == "provision-m1":
        docs = documents(ids)
        provision(space, docs["weather"])
        return
    if args.command == "provision-m2":
        docs = documents(ids)
        for key in ("wardrobe", "couple", "house"):
            provision(space, docs[key])
        return
    if args.command == "remove-m1":
        remove(space, ids, ["weather"])
        return
    if args.command == "remove-m2":
        house_id = ids["house"]
        try:
            departures = [e for e in space.query(type="Departure") if e.get("house") == house_id]
        except Exception as exc:  # noqa: BLE001
            departures = []
            print("Could not list Departure entities before removal: %s" % exc, file=sys.stderr)
        for entity in departures:
            try:
                status, _ = space._request("DELETE", space._path(entity.identity))
                print("Deleted departure (%s): HTTP %s" % (entity.identity, status))
            except MorpheusError as exc:
                if exc.status != 404:
                    raise
        remove(space, ids, ["house", "couple", "wardrobe"])
        return
    if args.command == "accelerate":
        patch_object(space, ids["house"], {
            "mode": "accelerated", "departureIntervalSeconds": args.interval,
            "outingDurationSeconds": args.outing, "nextDepartureEpoch": 0,
        })
        return
    if args.command == "normal":
        patch_object(space, ids["house"], {
            "mode": "normal", "departureIntervalSeconds": 300,
            "outingDurationSeconds": 75,
        })
        return
    if args.command == "weather-live":
        patch_object(space, ids["weather"], {"mode": "live", "simulation": None})
        return
    if args.command in ("weather-simulate", "weather-offline"):
        if args.command == "weather-offline":
            patch_object(space, ids["weather"], {"mode": "offline"})
            return
        presets = {
            "clear": {"temperature": 24, "apparentTemperature": 25, "weatherCode": 0,
                      "precipitation": 0, "windSpeed": 6},
            "rain": {"temperature": 13, "apparentTemperature": 12, "weatherCode": 63,
                     "precipitation": 3.2, "windSpeed": 14},
            "snow": {"temperature": -1, "apparentTemperature": -4, "weatherCode": 73,
                     "precipitation": 1.4, "windSpeed": 12},
            "cold": {"temperature": 3, "apparentTemperature": 0, "weatherCode": 3,
                     "precipitation": 0, "windSpeed": 20},
            "storm": {"temperature": 10, "apparentTemperature": 8, "weatherCode": 95,
                      "precipitation": 8.0, "windSpeed": 46},
        }
        patch_object(space, ids["weather"], {
            "mode": "simulated", "simulation": presets[args.preset],
        })
        return
    if args.command == "refresh-m1":
        status, body = space._request("POST", space._path(ids["weather"]) + "/hooks/onTick", data={})
        print(json.dumps({"status": status, "body": body}, indent=2)[:1000])
        return
    if args.command == "set-location":
        set_location(space, ids["weather"], args.place)
        return
    if args.command == "status-m1":
        e = space.get(ids["weather"])
        print(json.dumps({"@id": e.identity, "@type": e.type, **e.payload}, indent=2, ensure_ascii=False))
        return
    if args.command == "status-m2":
        for key in ("house", "couple", "wardrobe"):
            e = space.get(ids[key])
            print(json.dumps({"@id": e.identity, "@type": e.type, **e.payload}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
