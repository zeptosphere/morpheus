"""Price history, fetched rather than stored.

An object keeps its latest price; its past is asked for when it is wanted. That is
one call to the source, cached briefly, and nothing accumulates in the store for a
chart nobody is looking at.

Only the quote host is reachable from here, and only from a fixed vocabulary of
ranges and intervals, so this cannot become a proxy for arbitrary URLs.
"""
import json
import time
import urllib.error
import urllib.parse
import urllib.request

HOST = "https://query1.finance.yahoo.com/v8/finance/chart/"
RANGES = {"1d", "5d", "1mo", "3mo", "6mo", "1y", "2y", "5y", "10y", "max"}
INTERVALS = {"1m", "5m", "15m", "30m", "60m", "1d", "1wk", "1mo"}
INTRADAY = {"1m", "5m", "15m", "30m", "60m"}

_cache = {}          # (symbol, range, interval) -> (fetched_at, payload)
TTL_DAILY = 3600
TTL_INTRADAY = 300


class HistoryError(Exception):
    pass


def symbol_of(obj):
    """The quote symbol an object maps to, or None."""
    if obj.get("@type") == "ExchangeRate" and obj.get("pair"):
        return str(obj["pair"]) + "=X"
    if obj.get("symbol"):
        return str(obj["symbol"])
    return None


def fetch(symbol, range_="1y", interval="1d", timeout=10):
    if range_ not in RANGES:
        raise HistoryError("range must be one of: %s" % ", ".join(sorted(RANGES)))
    if interval not in INTERVALS:
        raise HistoryError("interval must be one of: %s" % ", ".join(sorted(INTERVALS)))

    key = (symbol, range_, interval)
    ttl = TTL_INTRADAY if interval in INTRADAY else TTL_DAILY
    hit = _cache.get(key)
    if hit and (time.time() - hit[0]) < ttl:
        payload = dict(hit[1])
        payload["cached"] = True
        return payload

    url = HOST + urllib.parse.quote(symbol, safe="") + "?range=%s&interval=%s" % (range_, interval)
    request = urllib.request.Request(url, headers={"User-Agent": "Morpheus/1.0"})
    # The python.org build on macOS ships no usable CA store, so a launchd service
    # that verifies TLS in a terminal can fail where a shell succeeds. certifi's bundle
    # is what the hook engine uses too — same source of truth for both.
    options = {}
    try:
        import ssl

        import certifi
        options["context"] = ssl.create_default_context(cafile=certifi.where())
    except Exception:
        options = {}
    try:
        with urllib.request.urlopen(request, timeout=timeout, **options) as response:
            raw = response.read(2_000_000)
    except urllib.error.HTTPError as exc:
        raise HistoryError("the quote source answered %d" % exc.code)
    except Exception as exc:
        raise HistoryError("the quote source could not be reached: %s" % str(exc)[:80])

    try:
        result = json.loads(raw)["chart"]["result"][0]
    except Exception:
        raise HistoryError("the quote source returned something unexpected")

    stamps = result.get("timestamp") or []
    closes = (result.get("indicators", {}).get("quote", [{}])[0].get("close") or [])
    points = [{"t": int(t), "c": round(float(c), 6)}
              for t, c in zip(stamps, closes) if c is not None]

    meta = result.get("meta") or {}
    payload = {
        "symbol": symbol,
        "range": range_,
        "interval": interval,
        "currency": meta.get("currency"),
        "exchange": meta.get("exchangeName"),
        "points": points,
        "source": "yahoo",
        "fetchedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "cached": False,
    }
    _cache[key] = (time.time(), {k: v for k, v in payload.items() if k != "cached"})
    return payload
