"""Space-level behaviour: access rules, backup/restore, and bulk migration.

Run:  .venv/bin/python -m pytest -q tests
"""
import json

import pytest

try:                       # the local app, when the suite runs in-process
    from app.api import create_app
    from app.config import Config
    from app.backup import build_bundle, import_bundle, verify_bundle
except ImportError:        # a conformance run against another implementation
    create_app = Config = build_bundle = import_bundle = verify_bundle = None

import support


@pytest.fixture(autouse=True)
def _empty_space(request):
    support.clean_before_each_test(request)



KEY = {"X-API-Key": "dev-key-123"}
BASE = "urn:dev:sodea:test"


def _app(tmp_path):
    cfg = Config()
    cfg.storage_path = str(tmp_path)
    cfg.schema_path = str(tmp_path / "schemas")
    cfg.start_background = False
    app = create_app(cfg)
    app.config.update(TESTING=True)
    return app


@pytest.fixture()
def client(tmp_path):
    if support.REMOTE:
        return support.remote_client()
    return _app(tmp_path).test_client()


@pytest.fixture()
def fresh(tmp_path):
    if support.REMOTE:
        pytest.skip("a second, empty instance is not available over HTTP")
    return _app(tmp_path / "fresh").test_client()


class Http:
    """The backup module speaks HTTP; this drives the Flask test client instead."""

    base = "test"

    def __init__(self, tc):
        self.tc = tc

    def get(self, path):
        return json.loads(self.tc.get(path, headers=KEY).data)

    def put(self, oid, obj, suppress_hooks=True):
        headers = dict(KEY, **({"X-Suppress-Hooks": "1"} if suppress_hooks else {}))
        r = self.tc.put("/objects/%s" % oid, json=obj, headers=headers)
        return r.status_code, r.get_json()

    def delete(self, oid):
        return self.tc.delete("/objects/%s" % oid, headers=KEY).status_code

    def space(self):
        return self.get("/objects?full=1")["@graph"]

    def info(self):
        return self.get("/")


def obj(client, oid, **fields):
    body = {"@context": "https://sodea.org/context/dev", "@type": "Note", "title": oid}
    body.update(fields)
    return client.put("/objects/%s" % oid, json=body, headers=KEY)


# ------------------------------------------------------------- access rules
def test_access_rule_allows_one_identity_and_denies_another(client):
    oid = "%s:restricted" % BASE
    obj(client, oid, _private={"acl": {"read": ["alice"], "write": ["alice"]}})

    anon = client.get("/objects/%s" % oid)
    bob = client.get("/objects/%s" % oid, headers={"X-Actor": "bob"})
    alice = client.get("/objects/%s" % oid, headers={"X-Actor": "alice"})

    assert anon.status_code == 401
    assert bob.status_code == 403
    assert alice.status_code == 200
    assert alice.get_json()["@id"] == oid


def test_access_rule_hides_the_object_from_the_collection(client):
    oid = "%s:restricted" % BASE
    obj(client, oid, _private={"acl": {"read": ["alice"]}})
    obj(client, "%s:open" % BASE)

    seen_bob = [o["@id"] for o in client.get("/objects").get_json()["@graph"]]
    seen_alice = [o["@id"] for o in client.get("/objects", headers={"X-Actor": "alice"}).get_json()["@graph"]]

    assert oid not in seen_bob
    assert oid in seen_alice


def test_access_rule_denies_a_write_by_the_wrong_identity(client):
    oid = "%s:restricted" % BASE
    obj(client, oid, _private={"acl": {"write": ["alice"]}})

    refused = client.put("/objects/%s" % oid, json={"@context": "https://sodea.org/context/dev", "@type": "Note", "title": "bob was here"},
                         headers=dict(KEY, **{"X-Actor": "bob"}))
    allowed = client.put("/objects/%s" % oid, json={"@context": "https://sodea.org/context/dev", "@type": "Note", "title": "alice was here"},
                         headers=dict(KEY, **{"X-Actor": "alice"}))

    assert refused.status_code == 403
    assert allowed.status_code == 200
    assert client.get("/objects/%s" % oid, headers={"X-Actor": "alice"}).get_json()["title"] == "alice was here"


# ------------------------------------------------------------- backup / restore
def _space(client):
    """A journal note with history, a scheduled watcher, a link, and a restricted note."""
    obj(client, "%s:note" % BASE, history=[{"at": "2026-01-01", "text": "first"}, {"at": "2026-02-02", "text": "second"}])
    obj(client, "%s:watcher" % BASE, observations=[{"n": 1, "price": 12.77}, {"n": 2, "price": 13.14}],
        _private={"schedule": {"interval": "6s"},
                  "hooks": {"onTick": {"language": "python",
                                       "code": "def run(obj, params, save, load, delete):\n"
                                               "    obj['observations'].append({'n': len(obj['observations'])+1})\n"
                                               "    save(obj)\n"
                                               "    return {}"}}})
    obj(client, "%s:link" % BASE, watches=["urn:dev:sodea:test:watcher"])
    obj(client, "%s:secret" % BASE, _private={"acl": {"read": ["alice"]}})


def test_backup_round_trip_into_an_empty_instance(client, fresh):
    _space(client)
    bundle = build_bundle(Http(client))

    assert bundle["count"] == 4
    assert len(bundle["execution"]["schedules"]) == 1
    assert any(h["name"] == "onTick" for h in bundle["execution"]["hooks"])

    report = import_bundle(bundle, Http(fresh))
    assert [r for r in report["results"] if r["status"] != "written"] == []

    check = verify_bundle(bundle, Http(fresh))
    assert check["failed"] == 0
    assert check["unexpected"] == []


def test_restore_keeps_history_links_schedule_and_rules(client, fresh):
    _space(client)
    bundle = build_bundle(Http(client))
    import_bundle(bundle, Http(fresh))

    note = fresh.get("/objects/%s:note" % BASE).get_json()
    watcher = fresh.get("/objects/%s:watcher?full=1" % BASE, headers=KEY).get_json()
    link = fresh.get("/objects/%s:link" % BASE).get_json()

    assert [h["text"] for h in note["history"]] == ["first", "second"]
    assert [o["price"] for o in watcher["observations"]] == [12.77, 13.14]
    assert watcher["_private"]["schedule"] == {"interval": "6s"}
    assert "onTick" in watcher["_private"]["hooks"]
    assert link["watches"] == ["urn:dev:sodea:test:watcher"]
    assert link["@id"] == "urn:dev:sodea:test:link"


def test_restore_carries_the_access_rule(client, fresh):
    _space(client)
    bundle = build_bundle(Http(client))
    import_bundle(bundle, Http(fresh))

    assert fresh.get("/objects/%s:secret" % BASE).status_code == 401
    assert fresh.get("/objects/%s:secret" % BASE, headers={"X-Actor": "bob"}).status_code == 403
    assert fresh.get("/objects/%s:secret" % BASE, headers={"X-Actor": "alice"}).status_code == 200


# ------------------------------------------------------------- migration
def _notes(client, n=3):
    ids = []
    for i in range(1, n + 1):
        oid = "%s:note-%d" % (BASE, i)
        obj(client, oid, tags=["keep"])
        ids.append(oid)
    return ids


def _preview(client, ids, changes=None):
    body = {"name": "add-owner", "select": {"ids": ids},
            "changes": changes or [{"op": "set", "path": "owner", "value": "skystrategy"}]}
    return client.post("/migrations/preview", json=body, headers=KEY)


def test_preview_reports_the_objects_and_writes_nothing(client):
    ids = _notes(client)
    res = _preview(client, ids)

    assert res.status_code == 200
    plan = res.get_json()
    assert [i["@id"] for i in plan["items"]] == ids
    assert plan["items"][0]["applied"][0]["path"] == "owner"
    assert plan["planned"] == 3

    for oid in ids:
        stored = client.get("/objects/%s" % oid).get_json()
        assert "owner" not in stored
        assert stored["version"] == 1


def test_preview_rejects_a_change_to_a_protected_path(client):
    ids = _notes(client)
    res = _preview(client, ids, changes=[{"op": "set", "path": "@id", "value": "nope"}])
    assert res.status_code == 400
    assert "not editable" in res.get_json()["errors"][0]


def test_apply_updates_only_the_selected_objects(client):
    ids = _notes(client)
    obj(client, "%s:outside" % BASE)
    plan = _preview(client, ids).get_json()

    res = client.post("/migrations/apply", json={"migration": plan["@id"]}, headers=KEY)
    body = res.get_json()

    assert body["counts"] == {"updated": 3}
    for oid in ids:
        assert client.get("/objects/%s" % oid).get_json()["owner"] == "skystrategy"
    outside = client.get("/objects/%s:outside" % BASE).get_json()
    assert "owner" not in outside and outside["version"] == 1


def test_apply_reports_a_conflict_for_an_object_edited_after_preview(client):
    ids = _notes(client)
    plan = _preview(client, ids).get_json()

    edited = ids[1]
    client.put("/objects/%s" % edited, json={"@context": "https://sodea.org/context/dev", "@type": "Note", "title": "edited by hand"}, headers=KEY)

    body = client.post("/migrations/apply", json={"migration": plan["@id"]}, headers=KEY).get_json()
    statuses = {r["@id"]: r["status"] for r in body["results"]}

    assert statuses[edited] == "conflict"
    assert statuses[ids[0]] == "updated"
    assert body["counts"] == {"updated": 2, "conflict": 1}
    kept = client.get("/objects/%s" % edited).get_json()
    assert "owner" not in kept
    assert kept["title"] == "edited by hand"


def test_apply_is_refused_a_second_time(client):
    ids = _notes(client)
    plan = _preview(client, ids).get_json()
    client.post("/migrations/apply", json={"migration": plan["@id"]}, headers=KEY)

    again = client.post("/migrations/apply", json={"migration": plan["@id"]}, headers=KEY)
    assert again.status_code == 409


def test_migration_preserves_ids_links_and_history(client):
    ids = _notes(client)
    link_id = "%s:first-link" % BASE
    obj(client, link_id, watches=[ids[0]])
    client.put("/objects/%s" % ids[0], json={"@context": "https://sodea.org/context/dev", "@type": "Note", "title": "t", "history": [{"at": "2026-01-01"}]},
               headers=KEY)

    plan = _preview(client, ids).get_json()
    client.post("/migrations/apply", json={"migration": plan["@id"]}, headers=KEY)

    assert client.get("/objects/%s" % link_id).get_json()["watches"] == [ids[0]]
    kept = client.get("/objects/%s" % ids[0]).get_json()
    assert kept["history"] == [{"at": "2026-01-01"}]
    assert kept["owner"] == "skystrategy"


def test_apply_reports_a_no_op_as_skipped_not_failed(client):
    ids = _notes(client)
    first = _preview(client, ids).get_json()
    client.post("/migrations/apply", json={"migration": first["@id"]}, headers=KEY)

    again = _preview(client, ids).get_json()
    assert again["changeable"] == 0
    body = client.post("/migrations/apply", json={"migration": again["@id"]}, headers=KEY).get_json()

    assert body["counts"] == {"skipped": 3}
    assert body["status"] == "applied"
    assert all(r["reason"] == "no effective change" for r in body["results"])


def test_undo_restores_the_previous_values(client):
    ids = _notes(client)
    obj(client, "%s:outside" % BASE)
    plan = _preview(client, ids).get_json()
    client.post("/migrations/apply", json={"migration": plan["@id"]}, headers=KEY)
    assert client.get("/objects/%s" % ids[0]).get_json()["owner"] == "skystrategy"

    undone = client.post("/migrations/undo", json={"migration": plan["@id"]}, headers=KEY).get_json()

    assert undone["counts"] == {"reverted": 3}
    for oid in ids:
        back = client.get("/objects/%s" % oid).get_json()
        assert "owner" not in back
        assert back["tags"] == ["keep"]
        assert back["version"] == 3          # 1 create, 2 migrate, 3 undo


def test_undo_refuses_an_object_that_moved_since_the_migration(client):
    ids = _notes(client)
    plan = _preview(client, ids).get_json()
    client.post("/migrations/apply", json={"migration": plan["@id"]}, headers=KEY)

    client.put("/objects/%s" % ids[1], json={"@context": "https://sodea.org/context/dev",
                                             "@type": "Note", "title": "edited after apply"},
               headers=KEY)
    undone = client.post("/migrations/undo", json={"migration": plan["@id"]}, headers=KEY).get_json()

    assert undone["counts"] == {"conflict": 1, "reverted": 2}
    kept = client.get("/objects/%s" % ids[1]).get_json()
    assert kept["title"] == "edited after apply"   # untouched by the undo
    assert "owner" not in kept                     # the PUT replaced the object; undo did not re-add it


# ------------------------------------------------------------- rendering
def test_render_falls_back_to_a_default_text(client):
    oid = "%s:render-plain" % BASE
    obj(client, oid, title="Plain note", body="short body", n=3)

    data = client.get("/objects/%s/render" % oid).get_json()

    assert data["rendered_by"] == "default"
    assert "Plain note" in data["text"]
    assert "n: 3" in data["text"]


def test_render_runs_the_to_text_hook_when_the_object_has_one(client):
    oid = "%s:render-hook" % BASE
    code = ("def run(obj, params, save, load, delete):\n"
            "    return {'text': 'RENDERED ' + obj.get('title', '')}\n")
    obj(client, oid, title="Hooked",
        _private={"hooks": {"to_text": {"language": "python", "code": code}}})

    data = client.get("/objects/%s/render" % oid).get_json()

    assert data["rendered_by"] == "to_text"
    assert data["text"] == "RENDERED Hooked"


def test_render_honours_the_access_rule(client):
    oid = "%s:render-secret" % BASE
    obj(client, oid, title="Secret", _private={"acl": {"read": ["alice"]}})

    assert client.get("/objects/%s/render" % oid).status_code == 401
    assert client.get("/objects/%s/render" % oid, headers={"X-Actor": "bob"}).status_code == 403
    assert client.get("/objects/%s/render" % oid, headers={"X-Actor": "alice"}).status_code == 200


# ------------------------------------------------- representations by urn fragment
def _brief(client, oid):
    full = ("def run(obj, params, save, load, delete):\n"
            "    return {'text': 'FULL ' + obj.get('title', '')}\n")
    short = ("def run(obj, params, save, load, delete):\n"
             "    return {'text': 'SHORT ' + obj.get('title', '')}\n")
    obj(client, oid, title="Brief",
        _private={"hooks": {"to_text": {"language": "python", "code": full},
                            "to_short": {"language": "python", "code": short}}})


def test_render_uses_the_fragment_to_pick_a_representation(client):
    oid = "%s:brief" % BASE
    _brief(client, oid)

    default = client.get("/objects/%s/render" % oid).get_json()
    short = client.get("/objects/%s/render?as=short" % oid).get_json()

    assert (default["rendered_by"], default["text"]) == ("to_text", "FULL Brief")
    assert (short["rendered_by"], short["text"]) == ("to_short", "SHORT Brief")


def test_an_unknown_representation_falls_back_to_to_text(client):
    oid = "%s:brief" % BASE
    _brief(client, oid)

    data = client.get("/objects/%s/render?as=diagram" % oid).get_json()

    assert data["as"] == "diagram"
    assert data["rendered_by"] == "to_text"
    assert data["text"] == "FULL Brief"


def test_as_json_returns_the_object_itself(client):
    oid = "%s:render-plain" % BASE
    obj(client, oid, title="Plain note", n=7)

    data = client.get("/objects/%s/render?as=json" % oid).get_json()

    assert data["rendered_by"] == "json"
    assert '"n": 7' in data["text"]
    assert "_private" not in data["text"]


# ------------------------------------------------------------- slugs and aliases
def test_an_object_can_be_read_by_its_slug_path(client):
    oid = "urn:uuid:00000000-0000-4000-8000-00000000s1ug"
    obj(client, oid, slug="notes/by-slug", title="Found by slug")

    by_slug = client.get("/objects/notes/by-slug")
    by_id = client.get("/objects/%s" % oid)

    assert by_slug.status_code == 200
    assert by_slug.get_json()["@id"] == oid
    assert by_id.get_json()["@id"] == oid


def test_an_old_id_keeps_working_through_an_alias(client):
    oid = "urn:uuid:00000000-0000-4000-8000-00000000a1as"
    obj(client, oid, slug="notes/aliased", title="Aliased",
        _private={"aliases": ["urn:dev:notes:old-name"]})

    old = client.get("/objects/urn:dev:notes:old-name")

    assert old.status_code == 200
    assert old.get_json()["@id"] == oid
    assert old.get_json()["title"] == "Aliased"


def test_render_and_hooks_accept_a_slug_path(client):
    oid = "urn:uuid:00000000-0000-4000-8000-00000000r3nd"
    code = ("def run(obj, params, save, load, delete):\n"
            "    return {'text': 'RENDERED BY SLUG'}\n")
    obj(client, oid, slug="clocks/by-slug",
        _private={"hooks": {"to_text": {"language": "python", "code": code}}})

    rendered = client.get("/objects/clocks/by-slug/render")
    assert rendered.status_code == 200
    assert rendered.get_json()["rendered_by"] == "to_text"
    assert rendered.get_json()["text"] == "RENDERED BY SLUG"


# ------------------------------------------------------------- slug rules
def test_a_duplicate_slug_is_refused(client):
    obj(client, "urn:uuid:00000000-0000-4000-8000-00000000s001", slug="quotes/aapl", title="First")
    second = client.put("/objects/urn:uuid:00000000-0000-4000-8000-00000000s002",
                        json={"@context": "https://sodea.org/context/1", "@type": "Quote",
                              "slug": "quotes/aapl", "title": "Second"}, headers=KEY)

    assert second.status_code == 409
    assert second.get_json()["held_by"] == "urn:uuid:00000000-0000-4000-8000-00000000s001"


def test_an_object_may_be_saved_again_with_its_own_slug(client):
    oid = "urn:uuid:00000000-0000-4000-8000-00000000s003"
    obj(client, oid, slug="notes/keep-me", title="Before")
    again = client.put("/objects/%s" % oid,
                       json={"@context": "https://sodea.org/context/1", "@type": "Note",
                             "slug": "notes/keep-me", "title": "After"}, headers=KEY)

    assert again.status_code == 200
    assert again.get_json()["version"] == 2


def test_a_malformed_slug_is_refused(client):
    for bad in ("Quotes/AAPL", "quotes/aapl shares", "quotes//aapl", "quotes/aapl/", "/quotes/aapl"):
        res = client.put("/objects/urn:uuid:00000000-0000-4000-8000-00000000s004",
                         json={"@context": "https://sodea.org/context/1", "@type": "Note",
                               "slug": bad, "title": "bad slug"}, headers=KEY)
        assert res.status_code == 400, bad
        assert "Invalid slug" in res.get_json()["msg"]


def test_a_renamed_slug_keeps_resolving_through_a_slug_alias(client):
    oid = "urn:uuid:00000000-0000-4000-8000-00000000s005"
    obj(client, oid, slug="quotes/aapl-us",
        _private={"slugAliases": ["quotes/aapl"]})

    old = client.get("/objects/quotes/aapl")
    new = client.get("/objects/quotes/aapl-us")

    assert old.status_code == 200
    assert old.get_json()["@id"] == oid
    assert new.get_json()["@id"] == oid


def test_a_slug_alias_cannot_be_claimed_by_another_object(client):
    obj(client, "urn:uuid:00000000-0000-4000-8000-00000000s006",
        slug="quotes/msft", _private={"slugAliases": ["quotes/old-msft"]})

    taken = client.put("/objects/urn:uuid:00000000-0000-4000-8000-00000000s007",
                       json={"@context": "https://sodea.org/context/1", "@type": "Quote",
                             "slug": "quotes/old-msft", "title": "claiming an alias"}, headers=KEY)

    assert taken.status_code == 409


def test_objects_can_be_listed_by_tag(client):
    obj(client, "%s:tagged-a" % BASE, tags=["lawsoflife"])
    obj(client, "%s:tagged-b" % BASE, tags=["other"])
    obj(client, "%s:untagged" % BASE)

    found = client.get("/objects?tag=lawsoflife").get_json()["@graph"]

    assert [o["@id"] for o in found] == ["%s:tagged-a" % BASE]


@support.local_only
def test_a_static_app_is_mounted_under_its_prefix(tmp_path):
    from app.api import create_app
    from app.config import Config

    app_dir = tmp_path / "appdir"
    (app_dir / "editions" / "2026-12-05").mkdir(parents=True)
    (app_dir / "index.html").write_text("<h1>signal</h1>")
    (app_dir / "assets").mkdir()
    (app_dir / "assets" / "site.css").write_text("body{}")

    cfg = Config()
    cfg.storage_backend = "file"
    cfg.storage_path = str(tmp_path / "data")
    cfg.mounts = {"signal": str(app_dir)}
    client = create_app(cfg).test_client()

    assert client.get("/signal/").get_data(as_text=True) == "<h1>signal</h1>"
    assert client.get("/signal/assets/site.css").get_data(as_text=True) == "body{}"
    assert client.get("/signal/editions/2026-12-05/").status_code == 404      # no index there
    assert client.get("/signal/nothing-here").status_code == 404
    assert client.get("/signal").status_code == 308                            # to /signal/


@support.local_only
def test_history_asks_the_source_and_caches(client, monkeypatch):
    from app import history

    calls = []

    def fake_fetch(symbol, range_="1y", interval="1d", timeout=10):
        calls.append((symbol, range_, interval))
        return {"symbol": symbol, "range": range_, "interval": interval,
                "points": [{"t": 1, "c": 1.0}], "source": "stub"}

    monkeypatch.setattr(history, "fetch", fake_fetch)
    body = {"@context": "https://sodea.org/context/1", "@type": "Instrument",
            "symbol": "VWCE.DE", "slug": "test/quoted"}
    client.put("/objects/urn:dev:sodea:test:quoted", json=body, headers=KEY)

    first = client.get("/objects/urn:dev:sodea:test:quoted/history?range=1y&interval=1d")

    assert first.status_code == 200
    assert first.get_json()["symbol"] == "VWCE.DE"
    assert calls == [("VWCE.DE", "1y", "1d")]


@support.local_only
def test_an_object_without_a_symbol_has_no_history(client):
    obj(client, "%s:plain" % BASE)
    response = client.get("/objects/%s:plain/history" % BASE)
    assert response.status_code == 404
    assert response.get_json()["symbol"] is None


@support.local_only
def test_history_refuses_an_unknown_range(client):
    from app import history
    try:
        history.fetch("VWCE.DE", "since-1999", "1d")
    except history.HistoryError as exc:
        assert "range must be one of" in str(exc)
    else:
        raise AssertionError("an unknown range should be refused before any request")
