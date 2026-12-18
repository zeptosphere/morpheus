"""A client that speaks to this app, or to any other implementation of it.

By default the tests drive the Flask app in-process. With MORPHEUS_TARGET set they
speak HTTP to a running server instead, so the same assertions can judge a second
implementation. Tests that reach into the app or the disk are marked `local` and are
skipped in that mode.

    MORPHEUS_TARGET=http://127.0.0.1:5011 \
    MORPHEUS_GUARDED=http://127.0.0.1:5012 \
    .venv/bin/python -m pytest -q tests -m "not local"

The first is an open space with only a dev key; the second carries a password, for the
login tests. Both must start empty.
"""
import http.cookiejar
import json as jsonlib
import os
import urllib.error
import urllib.parse
import urllib.request

import pytest

REMOTE = os.environ.get("MORPHEUS_TARGET", "").strip()
GUARDED = os.environ.get("MORPHEUS_GUARDED", "").strip()
local_only = pytest.mark.skipif(bool(REMOTE), reason="reaches into the app or the disk")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A 302 is an answer, not an instruction: the tests assert on it."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class _Headers:
    """Flask's Headers, to the extent the tests use it."""

    def __init__(self, message):
        self._message = message

    def __getitem__(self, name):
        return self._message[name]

    def get(self, name, default=None):
        return self._message.get(name, default)

    def getlist(self, name):
        return self._message.get_all(name, []) or []

    def items(self):
        return self._message.items()

    def __contains__(self, name):
        return name in self._message


class RemoteResponse:
    """The parts of a Flask response the tests use."""

    def __init__(self, status, headers, body):
        self.status_code = status
        self.headers = _Headers(headers)
        self.data = body

    def get_data(self, as_text=False):
        return self.text if as_text else self.data

    @property
    def text(self):
        return self.data.decode("utf-8", "replace")

    @property
    def json(self):
        return self.get_json()

    def get_json(self, force=False):
        try:
            return jsonlib.loads(self.text)
        except ValueError:
            if force:
                raise
            return None

    def __repr__(self):
        return "<RemoteResponse %s %d bytes>" % (self.status_code, len(self.data))


class RemoteClient:
    """A browser-ish HTTP session: it keeps cookies and sends the key when given."""

    def __init__(self, base, key=None):
        self.base = base.rstrip("/")
        self.key = key
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.jar), _NoRedirect)

    def _send(self, method, path, json=None, data=None, headers=None, **_ignored):
        url = self.base + path
        hdrs = dict(headers or {})
        body = None
        if json is not None:
            body = jsonlib.dumps(json).encode("utf-8")
            hdrs.setdefault("Content-Type", "application/ld+json")
        elif data is not None:
            if isinstance(data, dict):
                body = urllib.parse.urlencode(data).encode("utf-8")
                hdrs.setdefault("Content-Type", "application/x-www-form-urlencoded")
            elif isinstance(data, (bytes, bytearray)):
                body = bytes(data)
            else:
                body = str(data).encode("utf-8")
        if os.environ.get("MORPHEUS_BEARER") and "X-API-Key" in hdrs:
            hdrs["Authorization"] = "Bearer " + hdrs.pop("X-API-Key")
        if self.key and "X-API-Key" not in hdrs:
            if os.environ.get("MORPHEUS_BEARER"):
                hdrs["Authorization"] = "Bearer " + self.key
            else:
                hdrs["X-API-Key"] = self.key
        request = urllib.request.Request(url, data=body, headers=hdrs, method=method)
        try:
            with self.opener.open(request, timeout=60) as response:
                return RemoteResponse(response.status, response.headers, response.read())
        except urllib.error.HTTPError as exc:
            return RemoteResponse(exc.code, exc.headers, exc.read())

    def get(self, path, **kwargs):
        return self._send("GET", path, **kwargs)

    def put(self, path, **kwargs):
        return self._send("PUT", path, **kwargs)

    def patch(self, path, **kwargs):
        return self._send("PATCH", path, **kwargs)

    def post(self, path, **kwargs):
        return self._send("POST", path, **kwargs)

    def delete(self, path, **kwargs):
        return self._send("DELETE", path, **kwargs)

    def set_cookie(self, name, value, domain="127.0.0.1"):
        cookie = http.cookiejar.Cookie(
            0, name, value, None, False, domain, False, False, "/", True,
            False, None, True, None, None, {})
        self.jar.set_cookie(cookie)


def remote_client(guarded=False):
    """No key of its own: a test that wants one passes it, and one that tests the
    absence of credentials must be able to send none."""
    target = GUARDED if (guarded and GUARDED) else REMOTE
    return RemoteClient(target)


def make_client(local_factory):
    """A fixture body: the remote session when MORPHEUS_TARGET is set, else the app's."""
    if REMOTE:
        return lambda tmp_path=None: remote_client()
    return local_factory


def wipe(client, key="dev-key-123"):
    """Empty the space: a conformance run must not inherit the last test's objects."""
    listing = client.get("/objects", headers={"X-API-Key": key}).get_json() or {}
    if isinstance(listing, dict):
        objects = listing.get("@graph", [])
    else:                      # an implementation that answers with a bare array
        objects = list(listing)
    for obj in objects:
        client.delete("/objects/" + obj["@id"], headers={"X-API-Key": key})


def clean_before_each_test(request):
    """An autouse body: over HTTP the space is shared, so each test starts empty."""
    if not REMOTE:
        return
    key = "client" if "client" in request.fixturenames else None
    if key is None:
        return
    wipe(request.getfixturevalue("client"))
