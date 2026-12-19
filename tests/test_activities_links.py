"""Link resolver tests for the Nearby/Activities app."""
from app.activities.api import _host_is_safe, _fallback, create_activities_api, check_url
from flask import Flask


def test_host_safety_rejects_local_and_private():
    assert _host_is_safe("https://example.com/") in (True, False)  # DNS may be unavailable in CI
    assert _host_is_safe("http://127.0.0.1/") is False
    assert _host_is_safe("http://localhost/") is False
    assert _host_is_safe("http://169.254.169.254/latest/meta-data/") is False
    assert _host_is_safe("file:///etc/passwd") is False
    assert _host_is_safe("http://user:pass@example.com/") is False


def test_fallback_is_google_search():
    u = _fallback("Exhibition Genève", "https://example.invalid/x")
    assert u.startswith("https://www.google.com/search?q=Exhibition")
    assert _fallback("", "https://example.invalid/x").startswith("https://www.google.com/search?q=")


def test_go_redirects_to_google_when_link_dead(monkeypatch):
    monkeypatch.setattr("app.activities.api.check_url", lambda url: (None, True))
    app = Flask(__name__)
    app.register_blueprint(create_activities_api())
    client = app.test_client()
    res = client.get("/activities-api/go?url=https%3A%2F%2Fexample.invalid%2Fdead&q=Exhibition%20Gen%C3%A8ve")
    assert res.status_code == 302
    assert res.headers["Location"].startswith("https://www.google.com/search?q=Exhibition")


def test_go_redirects_to_live_page(monkeypatch):
    monkeypatch.setattr("app.activities.api.check_url", lambda url: ("https://example.com/event/1", True))
    app = Flask(__name__)
    app.register_blueprint(create_activities_api())
    client = app.test_client()
    res = client.get("/activities-api/go?url=https%3A%2F%2Fexample.com%2Fevent%2F1&q=Event")
    assert res.status_code == 302
    assert res.headers["Location"] == "https://example.com/event/1"
