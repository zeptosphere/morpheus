"""The login gate: with a password set, nothing is served without a session or the key."""
import pytest

try:                       # the local app, when the suite runs in-process
    from app.api import create_app
    from app.config import Config
except ImportError:        # a conformance run against another implementation
    create_app = Config = None

try:                       # the local app, when the suite runs in-process
    from app import session as sessions
except ImportError:        # a conformance run: the cookie name is part of the spec
    class _Sessions:
        COOKIE = "morpheus_session"

    sessions = _Sessions()

import support


@pytest.fixture(autouse=True)
def _empty_space(request):
    support.clean_before_each_test(request)



KEY = {"X-API-Key": "dev-key-123"}
PASSWORD = "a-long-password-for-the-test"


@pytest.fixture()
def client(tmp_path):
    if support.REMOTE:
        yield support.remote_client(guarded=True)
        return
    cfg = Config()
    cfg.storage_backend = "file"
    cfg.storage_path = str(tmp_path / "data")
    cfg.auth_password = PASSWORD
    cfg.debug = False
    app = create_app(cfg)
    app.config.update(TESTING=True)
    app.cfg = cfg
    with app.test_client() as c:
        yield c


def test_an_anonymous_browser_is_sent_to_the_login_page(client):
    r = client.get("/objects", headers={"Accept": "text/html"})
    assert r.status_code == 302
    assert r.headers["Location"].startswith("/login")


def test_an_anonymous_script_gets_401_with_a_pointer_to_the_login(client):
    r = client.get("/objects", headers={"Accept": "application/json"})
    assert r.status_code == 401
    assert r.get_json()["login"] == "/login"


def test_the_login_page_itself_is_open(client):
    assert client.get("/login").status_code == 200


def test_health_stays_open_so_a_supervisor_can_see_the_server(client):
    assert client.get("/health/live").status_code == 200


def test_the_wrong_password_is_refused_and_sets_no_cookie(client):
    r = client.post("/login", data={"password": "wrong"})
    assert r.status_code == 200
    assert "not the password" in r.get_data(as_text=True)
    assert sessions.COOKIE not in r.headers.get("Set-Cookie", "")


def test_the_right_password_sets_a_cookie_that_opens_the_space(client):
    r = client.post("/login", data={"password": PASSWORD})
    assert r.status_code == 302
    assert sessions.COOKIE in "; ".join(r.headers.getlist("Set-Cookie"))
    assert client.get("/objects").status_code == 200


def test_the_cookie_survives_a_second_request_and_authorises_a_write(client):
    client.post("/login", data={"password": PASSWORD})
    body = {"@context": "https://sodea.org/context/1", "@type": "Note", "title": "written in a session"}
    r = client.put("/objects/urn:dev:sodea:auth:note", json=body)
    assert r.status_code in (200, 201)
    assert client.get("/objects/urn:dev:sodea:auth:note").status_code == 200


def test_a_key_still_works_without_a_session(client):
    assert client.get("/objects", headers=KEY).status_code == 200


def test_a_forged_cookie_is_refused(client):
    client.set_cookie(sessions.COOKIE, "owner:9999999999.bm90LWEtc2lnbmF0dXJl")
    assert client.get("/objects", headers={"Accept": "application/json"}).status_code == 401


@support.local_only
def test_an_expired_cookie_is_refused(client, monkeypatch):
    token, _ = sessions.make(client.application.cfg, days=-1)
    client.set_cookie(sessions.COOKIE, token)
    assert client.get("/objects", headers={"Accept": "application/json"}).status_code == 401


def test_logout_clears_the_cookie(client):
    client.post("/login", data={"password": PASSWORD})
    r = client.get("/logout")
    assert r.status_code == 302
    assert client.get("/objects", headers={"Accept": "application/json"}).status_code == 401
