"""SYM-02 Revision 2: generic entity introduction, verified resolution and policy separation."""
import json
import os
import pathlib
import sys
import time
import urllib.parse
import uuid

import pytest

import sym_support as ss

SDK_ROOT = os.environ.get("MORPHEUS_SDK_PATH") or os.path.expanduser(
    "~/Dropbox/zeptosphere/python-sdk")
if os.path.isdir(SDK_ROOT):
    sys.path.insert(0, SDK_ROOT)
from morpheus_sdk import EntitySpace, MorpheusError  # noqa: E402

MESSAGE_CONTEXT = "urn:zeptosphere:example:messaging:1"
PING_HOOK = '''def run(obj, params, save, load, delete):
    obj["pings"] = int(obj.get("pings", 0)) + 1
    save(obj)
    return {"pong": True, "pings": obj["pings"]}
'''
LINK_HOOK = '''def run(obj, params, save, load, delete):
    introduced = entity.introduce(params["target"], params["authority"])
    remote = entity.get(params["target"])
    return {"introduced": introduced, "remote": remote}
'''


def object_file(data_dir, oid):
    return pathlib.Path(data_dir) / "objects" / (urllib.parse.quote(oid, safe="") + ".json")


def read_state(data_dir):
    import sqlite3
    path = pathlib.Path(data_dir, "sym-02.db")
    if not path.exists():
        return {"routes": {}, "grants": {}}
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    try:
        routes = {}
        for row in conn.execute("SELECT * FROM routes"):
            routes[row["entity_id"]] = {
                "entityId": row["entity_id"], "authorityId": row["authority_id"],
                "kind": row["kind"], "scopeId": row["scope_id"], "state": row["state"],
                "grantId": row["grant_id"], "lastVerifiedAt": row["last_verified_at"],
                "expiresAt": row["expires_at"],
            }
        grants = {row["grant_id"]: dict(row) for row in conn.execute("SELECT * FROM grants")}
        return {"routes": routes, "grants": grants}
    finally:
        conn.close()


class Rev2Pair:
    """M1 = alpha (authority); M2 = beta (requester).  Only peer directories are configured."""

    def __init__(self, tmp_path, alpha_targets=None, beta_targets=None,
                 alpha_operations=None, beta_operations=None, hooks=None, limits=None):
        self.base_dir = str(tmp_path)
        os.makedirs(self.base_dir, exist_ok=True)
        self.alpha_id = str(uuid.uuid4())
        self.beta_id = str(uuid.uuid4())
        self.alpha_port = ss.free_port()
        self.beta_port = ss.free_port()
        self.secret_alpha_to_beta = uuid.uuid4().hex + uuid.uuid4().hex
        self.secret_beta_to_alpha = uuid.uuid4().hex + uuid.uuid4().hex
        self.env = dict(os.environ)
        self.env["ALPHA_TO_BETA_SECRET"] = self.secret_alpha_to_beta
        self.env["BETA_TO_ALPHA_SECRET"] = self.secret_beta_to_alpha
        hooks = hooks or ["ping"]

        def peer_entry(endpoint, out_ref, in_ref, principal, targets=None, operations=None):
            return {
                "endpoint": endpoint,
                "credentialRef": out_ref,
                "inboundCredentialRef": in_ref,
                "principal": principal,
                "protocol": "sym/2",
                "inbound": {
                    "targets": targets or ["*"],
                    "operations": operations or ["get", "patch", "invoke"],
                    "hooks": hooks,
                },
                "outbound": {
                    "callers": ["operator", "hook"],
                    "targets": targets or ["*"],
                    "operations": operations or ["get", "patch", "invoke"],
                    "hooks": hooks,
                },
            }

        dynamic_limits = {"maxIntroductionsPerRequest": 20, "maxRoutes": 100,
                          "maxRoutesPerScope": 50, "maxGrantLifetimeSeconds": 3600}
        dynamic_limits.update(limits or {})
        dynamic = {"enabled": True, "limits": dynamic_limits}
        alpha_sym = {
            "enabled": True, "serverId": self.alpha_id,
            "peers": {self.beta_id: peer_entry(
                "http://127.0.0.1:%d" % self.beta_port,
                "ALPHA_TO_BETA_SECRET", "BETA_TO_ALPHA_SECRET", "sym:beta",
                alpha_targets, alpha_operations)},
            "routes": {},
            "dynamic": dict(dynamic),
        }
        beta_sym = {
            "enabled": True, "serverId": self.beta_id,
            "peers": {self.alpha_id: peer_entry(
                "http://127.0.0.1:%d" % self.alpha_port,
                "BETA_TO_ALPHA_SECRET", "ALPHA_TO_BETA_SECRET", "sym:alpha",
                beta_targets, beta_operations)},
            "routes": {},
            "dynamic": dict(dynamic),
        }
        self.alpha = ss.Server("alpha", self.base_dir, self.alpha_port,
                               {"sym": alpha_sym}, self.env)
        try:
            self.beta = ss.Server("beta", self.base_dir, self.beta_port,
                                  {"sym": beta_sym}, self.env)
        except Exception:
            self.alpha.stop()
            raise

    def stop(self):
        for srv in (getattr(self, "alpha", None), getattr(self, "beta", None)):
            if srv:
                srv.stop()

    def restart(self):
        self.alpha.restart(self.env)
        self.beta.restart(self.env)

    def api_alpha(self, method, path, json_body=None, headers=None, content_type=None, key=True):
        h = {"X-API-Key": ss.TEST_KEY} if key else {}
        h.update(headers or {})
        return ss.http(self.alpha.base, method, path, json_body=json_body, headers=h,
                       content_type=content_type)

    def api_beta(self, method, path, json_body=None, headers=None, content_type=None, key=True):
        h = {"X-API-Key": ss.TEST_KEY} if key else {}
        h.update(headers or {})
        return ss.http(self.beta.base, method, path, json_body=json_body, headers=h,
                       content_type=content_type)

    def clients(self):
        return (EntitySpace(self.alpha.base, api_key=ss.TEST_KEY),
                EntitySpace(self.beta.base, api_key=ss.TEST_KEY))

    def change_authority_endpoint(self):
        """Move M1 to a new port; only its peer endpoint changes, never entity routes."""
        cfg_path = pathlib.Path(self.alpha.config_path)
        alpha_cfg = json.loads(cfg_path.read_text())
        self.alpha.stop()
        new_port = ss.free_port()
        self.alpha = ss.Server("alpha", self.base_dir, new_port, alpha_cfg, self.env)
        self.alpha_port = new_port
        self.beta.stop()
        beta_cfg_path = pathlib.Path(self.beta.config_path)
        beta_cfg = json.loads(beta_cfg_path.read_text())
        beta_cfg["sym"]["peers"][self.alpha_id]["endpoint"] = "http://127.0.0.1:%d" % new_port
        beta_cfg_path.write_text(json.dumps(beta_cfg, indent=2))
        self.beta.restart(self.env)


def widget(oid, name="Widget", acl=None, hooks=None):
    private = {"owner": "operator"}
    if acl is not None:
        private["acl"] = acl
    if hooks is not None:
        private["hooks"] = hooks
    return {"@context": MESSAGE_CONTEXT, "@type": "Widget", "@id": oid,
            "name": name, "pings": 0, "_private": private}


def new_urn():
    return "urn:uuid:" + str(uuid.uuid4())


def test_generic_introduction_sdk_get_patch_invoke_and_second_entity(tmp_path):
    pair = Rev2Pair(tmp_path)
    try:
        _, m2 = pair.clients()
        oid = new_urn()
        ss.provision(pair.api_alpha, oid, widget(
            oid, acl={"read": ["sym:beta"], "write": ["sym:beta"]},
            hooks={"ping": {"language": "python", "code": PING_HOOK}}))

        result = m2.introduce(oid, pair.alpha_id)
        assert result["verified"] is True and result["created"] is True, result
        assert result["authorityId"] == pair.alpha_id and result["kind"] == "entity"
        again = m2.introduce(oid, pair.alpha_id)
        assert again["verified"] is True and again["created"] is False, again
        assert object_file(pair.alpha.data_dir, oid).exists()
        assert not object_file(pair.beta.data_dir, oid).exists()

        got = m2.get(oid)
        assert got.identity == oid and got["name"] == "Widget"
        patched = m2.patch(oid, [{"op": "replace", "path": "/name", "value": "Patched through M2"}])
        assert patched["name"] == "Patched through M2"
        pong = m2.invoke(oid, "ping", {})
        assert pong == {"pong": True, "pings": 1}

        status, on_m1, _ = pair.api_alpha("GET", "/objects/" + oid + "?full=1")
        assert status == 200 and on_m1["name"] == "Patched through M2" and on_m1["pings"] == 1

        # A second arbitrary entity needs no configuration change on either server.
        oid2 = new_urn()
        ss.provision(pair.api_alpha, oid2, widget(
            oid2, name="Second", acl={"read": ["sym:beta"], "write": ["sym:beta"]}))
        assert m2.introduce(oid2, pair.alpha_id)["created"] is True
        assert m2.get(oid2)["name"] == "Second"

        state = read_state(pair.beta.data_dir)
        assert set(state["routes"]) == {oid, oid2}
        assert all(r["kind"] == "entity" and r["authorityId"] == pair.alpha_id
                   for r in state["routes"].values())
        assert state["grants"] == {}
    finally:
        pair.stop()


def test_hook_can_establish_a_remote_relationship(tmp_path):
    pair = Rev2Pair(tmp_path)
    try:
        oid = new_urn()
        ss.provision(pair.api_alpha, oid, widget(
            oid, name="From hook", acl={"read": ["sym:beta"], "write": ["sym:beta"]}))
        carrier = new_urn()
        ss.provision(pair.api_beta, carrier, {
            "@context": MESSAGE_CONTEXT, "@type": "Carrier", "@id": carrier,
            "_private": {"owner": "operator",
                         "hooks": {"link": {"language": "python", "code": LINK_HOOK}}}})
        status, body, _ = pair.api_beta(
            "POST", "/objects/%s/hooks/link" % carrier,
            json_body={"target": oid, "authority": pair.alpha_id})
        assert status == 200, body
        assert body["introduced"]["verified"] is True, body
        assert body["remote"]["name"] == "From hook"
        state = read_state(pair.beta.data_dir)
        assert oid in state["routes"] and state["routes"][oid]["kind"] == "entity"
        status, got, _ = pair.api_beta("GET", "/objects/" + oid, key=False)
        assert status == 200 and got["name"] == "From hook"
    finally:
        pair.stop()


def test_reject_unconfigured_authority_and_wrong_authority_claim(tmp_path):
    pair = Rev2Pair(tmp_path)
    try:
        _, m2 = pair.clients()
        oid = new_urn()
        ss.provision(pair.api_alpha, oid, widget(oid))
        # Unconfigured authority is refused locally and leaves no route.
        with pytest.raises(MorpheusError) as exc:
            m2.introduce(oid, str(uuid.uuid4()))
        assert exc.value.status == 403
        assert read_state(pair.beta.data_dir)["routes"] == {}
        # The authority itself rejects a verification claiming a different authority.
        env = {"protocol": "sym/2", "requestId": str(uuid.uuid4()),
               "from": pair.beta_id, "to": pair.alpha_id, "entityId": oid,
               "authorityId": str(uuid.uuid4())}
        status, body, _ = ss.http(
            pair.alpha.base, "POST", "/sym/v2/verify", json_body=env,
            headers={"Authorization": "Bearer " + pair.secret_beta_to_alpha})
        assert status == 409 and body["body"]["code"] == "SYM_AUTHORITY_MISMATCH", body
        # The legitimate verification for a non-existent ID is a 404 and leaves no route.
        missing = new_urn()
        with pytest.raises(MorpheusError) as exc:
            m2.introduce(missing, pair.alpha_id)
        assert exc.value.status == 404
        assert read_state(pair.beta.data_dir)["routes"] == {}
    finally:
        pair.stop()


def test_successful_resolution_does_not_bypass_entity_authorization(tmp_path):
    pair = Rev2Pair(tmp_path)
    try:
        _, m2 = pair.clients()
        oid = new_urn()
        ss.provision(pair.api_alpha, oid, widget(
            oid, name="Restricted", acl={"read": ["operator"], "write": ["operator"]},
            hooks={"ping": {"language": "python", "code": PING_HOOK}}))
        assert m2.introduce(oid, pair.alpha_id)["verified"] is True
        assert oid in read_state(pair.beta.data_dir)["routes"]
        with pytest.raises(MorpheusError) as exc:
            m2.get(oid)
        assert exc.value.status == 403
        with pytest.raises(MorpheusError) as exc:
            m2.patch(oid, [{"op": "replace", "path": "/name", "value": "hijack"}])
        assert exc.value.status == 403
        with pytest.raises(MorpheusError) as exc:
            m2.invoke(oid, "ping", {})
        assert exc.value.status == 403
        status, obj, _ = pair.api_alpha("GET", "/objects/" + oid, headers={"X-Actor": "operator"})
        assert status == 200 and obj["name"] == "Restricted" and obj["pings"] == 0
        assert oid in read_state(pair.beta.data_dir)["routes"]
    finally:
        pair.stop()


def test_exact_peer_policy_remains_available_alongside_wildcard(tmp_path):
    listed = new_urn()
    pair = Rev2Pair(tmp_path, alpha_targets=[listed], beta_targets=[listed])
    try:
        _, m2 = pair.clients()
        oid = new_urn()
        ss.provision(pair.api_alpha, oid, widget(
            oid, acl={"read": ["sym:beta"], "write": ["sym:beta"]}))
        # Resolution succeeds for an arbitrary entity...
        assert m2.introduce(oid, pair.alpha_id)["verified"] is True
        assert oid in read_state(pair.beta.data_dir)["routes"]
        # ...but this pair uses restrictive exact-ID policies, so operations are refused.
        with pytest.raises(MorpheusError) as exc:
            m2.get(oid)
        assert exc.value.status == 403
    finally:
        pair.stop()


def test_routes_persist_across_restart_and_endpoint_change(tmp_path):
    pair = Rev2Pair(tmp_path)
    try:
        _, m2 = pair.clients()
        oid = new_urn()
        ss.provision(pair.api_alpha, oid, widget(
            oid, name="Survivor", acl={"read": ["sym:beta"], "write": ["sym:beta"]}))
        assert m2.introduce(oid, pair.alpha_id)["verified"] is True
        assert m2.get(oid)["name"] == "Survivor"

        pair.restart()
        m2 = EntitySpace(pair.beta.base, api_key=ss.TEST_KEY)
        assert m2.get(oid)["name"] == "Survivor"
        state = read_state(pair.beta.data_dir)
        assert state["routes"][oid]["authorityId"] == pair.alpha_id

        pair.change_authority_endpoint()
        m2 = EntitySpace(pair.beta.base, api_key=ss.TEST_KEY)
        assert m2.get(oid)["name"] == "Survivor"
        assert read_state(pair.beta.data_dir)["routes"][oid]["authorityId"] == pair.alpha_id
        assert pair.alpha_port != pair.beta_port
    finally:
        pair.stop()


def test_unknown_urn_never_triggers_network_resolution(tmp_path):
    pair = Rev2Pair(tmp_path)
    try:
        _, m2 = pair.clients()
        unknown = new_urn()
        before = pair.beta.log_text()
        with pytest.raises(MorpheusError) as exc:
            m2.get(unknown)
        assert exc.value.status == 404
        after = pair.beta.log_text()[len(before):]
        assert "sym outbound" not in after and "sym verify" not in after
        assert read_state(pair.beta.data_dir)["routes"] == {}
        assert not object_file(pair.beta.data_dir, unknown).exists()
    finally:
        pair.stop()


def test_forget_removes_resolution_without_touching_grants(tmp_path):
    pair = Rev2Pair(tmp_path)
    try:
        _, m2 = pair.clients()
        oid = new_urn()
        ss.provision(pair.api_alpha, oid, widget(
            oid, acl={"read": ["sym:beta"], "write": ["sym:beta"]}))
        assert m2.introduce(oid, pair.alpha_id)["verified"] is True
        status, body, _ = pair.api_beta("POST", "/sym/v2/forget", json_body={"entityId": oid})
        assert status == 200 and body["removed"] == [oid], body
        assert read_state(pair.beta.data_dir)["routes"] == {}
        with pytest.raises(MorpheusError) as exc:
            m2.get(oid)
        assert exc.value.status == 404
        # A forgotten route can be introduced again (idempotent recovery).
        assert m2.introduce(oid, pair.alpha_id)["verified"] is True
        assert m2.get(oid)["name"] == "Widget"
    finally:
        pair.stop()


def test_route_capacity_limit_is_enforced(tmp_path):
    pair = Rev2Pair(tmp_path, limits={"maxRoutes": 1})
    try:
        _, m2 = pair.clients()
        first, second = new_urn(), new_urn()
        for oid in (first, second):
            ss.provision(pair.api_alpha, oid, widget(
                oid, acl={"read": ["sym:beta"], "write": ["sym:beta"]}))
        assert m2.introduce(first, pair.alpha_id)["created"] is True
        with pytest.raises(MorpheusError) as exc:
            m2.introduce(second, pair.alpha_id)
        assert exc.value.status == 409
        assert exc.value.code == "SYM_INTRODUCTION_REJECTED"
        assert set(read_state(pair.beta.data_dir)["routes"]) == {first}
        # Idempotent re-introduction does not consume another slot.
        assert m2.introduce(first, pair.alpha_id)["created"] is False
    finally:
        pair.stop()


def test_reference_round_trip_and_remote_entity_keeps_real_authority(tmp_path):
    pair = Rev2Pair(tmp_path)
    try:
        alpha_client = EntitySpace(pair.alpha.base, api_key=ss.TEST_KEY, actor="operator")
        beta_plain = EntitySpace(pair.beta.base, api_key=ss.TEST_KEY)
        oid = new_urn()
        ss.provision(pair.api_alpha, oid, widget(
            oid, name="Reference demo",
            acl={"read": ["operator", "sym:beta"], "write": ["operator", "sym:beta"]}))
        ref = alpha_client.get(oid).reference()
        assert ref == {"id": oid, "authority": pair.alpha_id}, ref
        result = beta_plain.introduce(ref)
        assert result["verified"] is True and result["authorityId"] == pair.alpha_id
        assert beta_plain.get(oid)["name"] == "Reference demo"
        # A remote entity resolved through M2 reports the real authority (M1), not M2.
        assert beta_plain.get(oid).reference() == ref
        # A local entity on M2 reports M2's authority.
        local = new_urn()
        ss.provision(pair.api_beta, local, widget(local))
        assert beta_plain.get(local).reference() == {"id": local, "authority": pair.beta_id}
        with pytest.raises(MorpheusError) as exc:
            beta_plain.reference(new_urn())
        assert exc.value.status == 404
    finally:
        pair.stop()
