"""Destination and hotel photos for Horizon travel appointments.

Cover images live under the Horizon static mount (`photos/`), with a small
`photos/index.json` manifest keyed by `city:<name>` or `hotel:<name>` and
carrying the Wikimedia Commons credit. Existing destination/hotel photos are
pre-seeded in the manifest; a missing city or hotel is looked up once through
the Wikimedia Commons API and downloaded (1200 px thumbnail) into the same
folder. Network failures or rate limits simply leave the event without a
photo; the calendar still renders.
"""
from __future__ import annotations

import hashlib
import html
import json
import os
import re
import time
import unicodedata
import urllib.parse
import urllib.request

UA = "ZeptosphereHorizonPhoto/1.0 (https://zeptosphere.org; mulder@skystrategy.com)"
HOTEL_RE = re.compile(
    r"\b(hotel|hostel|resort|guesthouse|guest house|auberge|riad|airbnb|accommodation|"
    r"stay at|check[ -]?in|check[ -]?out)\b", re.I)
FLIGHT_RE = re.compile(r"\bflight\b", re.I)
TO_RE = re.compile(r"\bto\s+([^,()]+?)(?:\s*\(|$)", re.I)


def _norm(text):
    text = html.unescape(str(text or ""))
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    text = text.lower()
    text = re.sub(r"^\s*the\s+", "", text)
    text = re.sub(r"[^a-z0-9]+", " ", text).strip()
    return text


def _slug(text):
    return re.sub(r"[^a-z0-9]+", "-", _norm(text)).strip("-")[:40] or "photo"


def _clean_meta(value):
    text = re.sub(r"<[^>]+>", "", str(value or ""))
    return html.unescape(text).replace("\n", " ").strip()


def _city_from_journey_title(title):
    """'Stay at Hotel X, Port de Pollença' -> 'Port de Pollença'."""
    text = str(title or "").strip()
    if not text:
        return ""
    if "stay at" in text.lower() and "," in text:
        return text.rsplit(",", 1)[1].strip()
    if " to " in text.lower() and not HOTEL_RE.search(text):
        m = re.search(r"\bto\s+([^,()]+?)(?:\s*\(|$)", text, re.I)
        if m:
            return m.group(1).strip()
    return ""


def _city_from_address(address):
    """Best-effort city from a printed postal address."""
    parts = [p.strip() for p in str(address or "").split(",") if p.strip()]
    for i, part in enumerate(parts):
        if re.match(r"^\d{4,6}\b", part):
            stripped = re.sub(r"^\d{4,6}\s*", "", part).strip()
            if stripped:
                return stripped
            if i > 0:
                return parts[i - 1]
    # Fallback: the part before the last two (postcode/region + country).
    for part in reversed(parts[:-2] if len(parts) > 2 else parts):
        if re.search(r"\d", part):
            continue
        if part.lower() in ("spain", "france", "switzerland", "italy", "united kingdom",
                            "uk", "germany", "portugal", "netherlands", "belgium"):
            continue
        return part
    return ""


def _hotel_target(name, city=""):
    target = {"kind": "hotel", "name": name, "key": "hotel:" + _norm(name),
              "query": name + " hotel"}
    if city:
        target["fallback"] = {"kind": "city", "name": city, "key": "city:" + _norm(city),
                              "query": city + " skyline"}
    return target


def _manifest_path(photo_dir):
    return os.path.join(photo_dir or "", "photos", "index.json")


def load_manifest(photo_dir):
    try:
        with open(_manifest_path(photo_dir), "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_manifest(photo_dir, manifest):
    try:
        path = _manifest_path(photo_dir)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(manifest, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
    except Exception:
        pass


def event_photo_target(event, places_by_id=None, journeys_by_id=None):
    """Return a photo target for a flight or hotel event, or None."""
    if not isinstance(event, dict):
        return None
    title = str(event.get("title") or "")
    t = title.lower()
    places_by_id = places_by_id or {}
    journeys_by_id = journeys_by_id or {}
    if event.get("icon") == "hotel" or HOTEL_RE.search(t):
        place = places_by_id.get(event.get("place")) or {}
        name = str(place.get("name") or "").strip()
        if not name:
            m = re.search(r"(?:check[- ]?in at|check[- ]?out (?:of|from)|stay at)\s+(.+)$", title, re.I)
            if m:
                name = m.group(1).strip().split(",")[0].strip()
        if not name:
            return None
        journey = journeys_by_id.get(event.get("journey")) or {}
        city = (_city_from_journey_title(journey.get("title"))
                or _city_from_journey_title(title)
                or _city_from_address(place.get("address")))
        return _hotel_target(name, city)
    if FLIGHT_RE.search(t) or (event.get("category") == "travel" and " to " in t):
        m = TO_RE.search(title)
        dest = m.group(1).strip() if m else ""
        if not dest:
            journey = journeys_by_id.get(event.get("journey")) or {}
            for pid in (journey.get("destinations") or []):
                p = places_by_id.get(pid) or {}
                if p.get("name"):
                    dest = str(p["name"]).strip()
                    break
        if not dest:
            return None
        return {"kind": "city", "name": dest, "key": "city:" + _norm(dest), "query": dest + " skyline"}
    return None


def journey_photo_target(journey, places_by_id=None):
    """Return a photo target for a journey: the hotel for a stay, else the destination."""
    if not isinstance(journey, dict):
        return None
    title = str(journey.get("title") or "")
    t = title.lower()
    places_by_id = places_by_id or {}
    if HOTEL_RE.search(t):
        name = ""
        city = ""
        m = re.search(r"stay at\s+(.+)$", title, re.I)
        if m:
            raw = m.group(1).strip()
            if "," in raw:
                name, city = [x.strip() for x in raw.split(",", 1)]
            else:
                name = raw
        places = []
        for pid in (journey.get("destinations") or []):
            p = places_by_id.get(pid) or {}
            if p.get("name"):
                places.append(p)
        if not name and places:
            name = str(places[0].get("name") or "").strip()
        if not name:
            return None
        if not city:
            for p in places:
                city = _city_from_address(p.get("address"))
                if city:
                    break
        if not city:
            city = _city_from_journey_title(title)
        return _hotel_target(name, city)
    dest = ""
    m = re.search(r"\bto\s+([^,()]+?)(?:\s*\(|$)", title, re.I)
    if m:
        dest = m.group(1).strip()
    if not dest:
        for pid in (journey.get("destinations") or []):
            p = places_by_id.get(pid) or {}
            if p.get("name"):
                dest = str(p["name"]).strip()
                break
    if not dest:
        return None
    return {"kind": "city", "name": dest, "key": "city:" + _norm(dest), "query": dest + " skyline"}


def apply_journey_photo(journey, places_by_id, photo_dir):
    """Set cover/coverCredit on a journey; returns True if set."""
    if not isinstance(journey, dict) or journey.get("cover"):
        return False
    target = journey_photo_target(journey, places_by_id)
    if not target:
        return False
    result = ensure_photo(target, photo_dir)
    if not result:
        return False
    journey["cover"] = result["cover"]
    journey["coverCredit"] = result["coverCredit"]
    return True


def _commons_search(query):
    """Return (thumb_url, credit) for the first landscape bitmap result, or (None, None)."""
    params = {
        "action": "query", "format": "json", "generator": "search",
        "gsrsearch": query, "gsrnamespace": "6", "gsrlimit": "6",
        "prop": "imageinfo", "iiprop": "url|size|mime|extmetadata", "iiurlwidth": "1200",
    }
    url = "https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode(params)
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read())
            pages = (data.get("query") or {}).get("pages") or {}
            candidates = []
            for page in pages.values():
                ii = (page.get("imageinfo") or [{}])[0]
                mime = str(ii.get("mime") or "")
                width, height = ii.get("width") or 0, ii.get("height") or 0
                thumb = ii.get("thumburl")
                if not thumb or mime not in ("image/jpeg", "image/png"):
                    continue
                if width and height and width < height:
                    continue
                em = ii.get("extmetadata") or {}
                artist = _clean_meta((em.get("Artist") or {}).get("value")) or "Wikimedia Commons"
                lic = _clean_meta((em.get("LicenseShortName") or {}).get("value"))
                credit = "Wikimedia Commons — " + artist + ((" (" + lic + ")") if lic else "")
                score = (1 if width >= 1200 else 0, width * height)
                candidates.append((score, thumb, credit, page.get("title") or query))
            if candidates:
                candidates.sort(key=lambda x: x[0], reverse=True)
                return candidates[0][1], candidates[0][2]
            return None, None
        except Exception as exc:
            if "429" in str(exc) or "Too Many" in str(exc):
                time.sleep(3 + attempt * 3)
                continue
            return None, None
    return None, None


def _download(url, dest):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = resp.read()
        if len(data) < 2000:
            return False
        with open(dest, "wb") as fh:
            fh.write(data)
        return True
    except Exception:
        return False


def ensure_photo(target, photo_dir):
    """Return {cover, coverCredit} for a target, fetching from Commons if needed."""
    if not target or not photo_dir:
        return None
    manifest = load_manifest(photo_dir)
    key = target.get("key")
    entry = manifest.get(key)
    if isinstance(entry, dict) and entry.get("cover"):
        rel = entry["cover"].replace("/horizon/", "", 1)
        if os.path.exists(os.path.join(photo_dir, rel)):
            return {"cover": entry["cover"], "coverCredit": entry.get("credit") or ""}
    thumb, credit = _commons_search(target.get("query") or target.get("name") or "")
    if not thumb:
        fallback = target.get("fallback")
        if isinstance(fallback, dict):
            return ensure_photo(fallback, photo_dir)
        return None
    digest = hashlib.sha1(str(target.get("key")).encode()).hexdigest()[:6]
    filename = "%s-%s.jpg" % (target.get("kind", "photo"), _slug(target.get("name")), digest)
    photos_dir = os.path.join(photo_dir, "photos")
    try:
        os.makedirs(photos_dir, exist_ok=True)
    except Exception:
        return None
    if not _download(thumb, os.path.join(photos_dir, filename)):
        return None
    cover = "/horizon/photos/" + filename
    manifest[key] = {"cover": cover, "credit": credit, "file": target.get("name"), "license": ""}
    save_manifest(photo_dir, manifest)
    return {"cover": cover, "coverCredit": credit}


def apply_event_photo(event, places_by_id, journeys_by_id, photo_dir):
    """Set cover/coverCredit on a flight or hotel event; returns True if set."""
    if not isinstance(event, dict) or event.get("cover"):
        return False
    target = event_photo_target(event, places_by_id, journeys_by_id)
    if not target:
        return False
    result = ensure_photo(target, photo_dir)
    if not result:
        return False
    event["cover"] = result["cover"]
    event["coverCredit"] = result["coverCredit"]
    return True
