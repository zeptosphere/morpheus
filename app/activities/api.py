"""Activities link resolver.

The Nearby/Activities app shows a source link per result. The research model can
return a stale, generic or unreachable URL, so clicking "open the page" goes
through this endpoint: it checks the URL server-side and redirects to the page
when it answers, otherwise to a Google search built from the result's title and
place. Redirect targets are limited to public http(s) hosts (no loopback,
private or link-local addresses), with a small in-memory cache.
"""
from __future__ import annotations

import ipaddress
import socket
import time
import urllib.error
import urllib.parse
import urllib.request

from flask import Blueprint, redirect, request

_CACHE = {}
_CACHE_TTL = 3600
_CACHE_MAX = 300
_TIMEOUT = 6
_UA = "Mozilla/5.0 (compatible; ZeptosphereNearbyLinkCheck/1.0)"
GOOGLE = "https://www.google.com/search?q="


def _host_is_safe(url):
    """True if url is http(s) and every resolved address is public."""
    try:
        parts = urllib.parse.urlsplit(url)
        if parts.scheme not in ("http", "https"):
            return False
        if parts.username or parts.password:
            return False
        host = parts.hostname
        if not host:
            return False
        infos = socket.getaddrinfo(host, parts.port or (443 if parts.scheme == "https" else 80),
                                   type=socket.SOCK_STREAM)
        if not infos:
            return False
        for info in infos:
            ip = ipaddress.ip_address(info[4][0])
            if (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast
                    or ip.is_reserved or ip.is_unspecified):
                return False
        return True
    except Exception:
        return False


class _SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _host_is_safe(newurl):
            raise urllib.error.HTTPError(newurl, code, "unsafe redirect", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _fetch_ok(url):
    """Return the final URL if it answers with a success status, otherwise None."""
    try:
        opener = urllib.request.build_opener(_SafeRedirect())
        req = urllib.request.Request(url, headers={
            "User-Agent": _UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        }, method="GET")
        with opener.open(req, timeout=_TIMEOUT) as resp:
            status = getattr(resp, "status", 200)
            final = resp.geturl()
            ctype = (resp.headers.get("Content-Type") or "").lower()
            resp.read(256)
        if not (200 <= status < 400):
            return None
        if not _host_is_safe(final):
            return None
        # A login/park page served as text is still a page; only reject explicit errors
        # and non-web payloads that browsers would download instead of showing.
        if ctype and not (ctype.startswith("text/") or "html" in ctype or "xml" in ctype
                          or "json" in ctype or "pdf" in ctype or ctype.startswith("image/")):
            return None
        return final
    except Exception:
        return None


def check_url(url):
    """Cached link check; returns (final_url or None, checked)."""
    now = time.time()
    hit = _CACHE.get(url)
    if hit and hit[0] > now:
        return hit[1], hit[2]
    if not isinstance(url, str) or not url.strip():
        return None, False
    url = url.strip()
    if not url.lower().startswith(("http://", "https://")):
        url = "https://" + url
    if not _host_is_safe(url):
        result = None
    else:
        result = _fetch_ok(url)
    if len(_CACHE) >= _CACHE_MAX:
        _CACHE.clear()
    _CACHE[url] = (now + _CACHE_TTL, result, True)
    return result, True


def _fallback(query, url=""):
    text = (query or "").strip() or url or ""
    return GOOGLE + urllib.parse.quote(text, safe="")


def create_activities_api():
    bp = Blueprint("activities_api", __name__)

    @bp.route("/activities-api/go", methods=["GET"])
    def go():
        url = (request.args.get("url") or "").strip()
        query = (request.args.get("q") or "").strip()
        target = None
        if url:
            if not url.lower().startswith(("http://", "https://")):
                url = "https://" + url
            target, _ = check_url(url)
        if not target:
            target = _fallback(query, url)
        return redirect(target, code=302)

    return bp
