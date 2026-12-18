"""Helpers for the SYM-01 two-server tests: launch real Morpheus processes."""
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERVER = os.path.join(ROOT, "server.py")
TEST_KEY = "sym-test-key"

S_ID = "urn:uuid:11111111-1111-4111-8111-111111111111"
P_ID = "urn:uuid:22222222-2222-4222-8222-222222222222"
Q_ID = "urn:uuid:33333333-3333-4333-8333-333333333333"
R_ID = "urn:uuid:44444444-4444-4444-8444-444444444444"
MISSING_ID = "urn:uuid:55555555-5555-4555-8555-555555555555"
NO_ROUTE_ID = "urn:uuid:77777777-7777-4777-8777-777777777777"

S_HOOK = """def run(obj, params, save, load, delete):
    minutes = int(params.get("minutes", 0))
    result = entity.invoke(obj["packaging"], "receiveDelay", {"minutes": minutes})
    obj["lastFlightDelay"] = minutes
    save(obj)
    return {"flightDelay": minutes, "packaging": result}
"""

P_HOOK = """def run(obj, params, save, load, delete):
    minutes = int(params.get("minutes", 0))
    obj["executions"] = int(obj.get("executions", 0)) + 1
    obj["lastDelayMinutes"] = minutes
    obj["handlingRequested"] = bool(obj.get("handlingRequested", False)) or minutes >= int(obj.get("thresholdMinutes", 60))
    save(obj)
    return {"lastDelayMinutes": minutes, "handlingRequested": obj["handlingRequested"], "executions": obj["executions"]}
"""

P_FORWARD = """def run(obj, params, save, load, delete):
    return entity.invoke(params.get("target"), "noop", {})
"""


def free_port():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def http(base, method, path, json_body=None, headers=None, content_type=None, timeout=20):
    url = base + path
    hdrs = dict(headers or {})
    body = None
    if json_body is not None:
        body = json.dumps(json_body).encode("utf-8")
        hdrs.setdefault("Content-Type", content_type or "application/json")
    req = urllib.request.Request(url, data=body, headers=hdrs, method=method)
    opener = urllib.request.build_opener()
    try:
        with opener.open(req, timeout=timeout) as resp:
            raw = resp.read()
            status = resp.status
            rheaders = dict(resp.headers)
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        status = exc.code
        rheaders = dict(exc.headers)
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except Exception:
        parsed = raw.decode("utf-8", "replace")
    return status, parsed, rheaders


class Server:
    def __init__(self, name, base_dir, port, config, env):
        self.name = name
        self.base_dir = base_dir
        self.port = port
        self.base = "http://127.0.0.1:%d" % port
        self.data_dir = os.path.join(base_dir, name, "data")
        os.makedirs(self.data_dir, exist_ok=True)
        config = dict(config)
        config.setdefault("storage_backend", "file")
        config["storage_path"] = self.data_dir
        config["schema_path"] = os.path.join(self.data_dir, "schemas")
        config.setdefault("strict_schemas", False)
        config.setdefault("auth_mode", "dev")
        config["dev_api_key"] = TEST_KEY
        config["start_background"] = False
        config.setdefault("cors_enabled", False)
        config_path = os.path.join(base_dir, name, "config.json")
        with open(config_path, "w", encoding="utf-8") as fh:
            json.dump(config, fh, indent=2)
        self.log_path = os.path.join(base_dir, name, "server.log")
        self.config_path = config_path
        env = dict(env)
        env.setdefault("PYTHONUNBUFFERED", "1")
        self.proc = None
        self._start(env)

    def _start(self, env):
        with open(self.log_path, "ab") as log:
            self.proc = subprocess.Popen(
                [sys.executable, SERVER, "--config", self.config_path,
                 "--host", "127.0.0.1", "--port", str(self.port)],
                cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
                stdout=log, stderr=subprocess.STDOUT)
        end = time.time() + 15
        while time.time() < end:
            if self.proc.poll() is not None:
                raise RuntimeError("%s exited early:\n%s" % (self.name, self.log_text()))
            try:
                status, _, _ = http(self.base, "GET", "/health/live", timeout=1)
                if status == 200:
                    return
            except Exception:
                pass
            time.sleep(0.1)
        raise RuntimeError("%s did not become ready:\n%s" % (self.name, self.log_text()))

    def log_text(self):
        try:
            with open(self.log_path, "r", encoding="utf-8", errors="replace") as fh:
                return fh.read()
        except OSError:
            return ""

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=5)

    def restart(self, env):
        self.stop()
        self._start(env)


def make_configs(alpha_id, beta_id, beta_port, routes_alpha=None, routes_beta=None,
                 outbound_alpha=None, inbound_alpha=None, inbound_beta=None,
                 outbound_beta=None):
    beta_endpoint = "http://127.0.0.1:%d" % beta_port
    alpha_inbound_default = {"targets": [S_ID], "operations": ["get"], "hooks": []}
    alpha_outbound_default = {"callers": ["operator", "hook"],
                              "targets": [P_ID, Q_ID, R_ID, MISSING_ID],
                              "operations": ["get", "patch", "invoke"],
                              "hooks": ["receiveDelay", "forward"]}
    beta_inbound_default = {"targets": [P_ID, Q_ID, R_ID, MISSING_ID],
                            "operations": ["get", "patch", "invoke"],
                            "hooks": ["receiveDelay", "forward"]}
    beta_outbound_default = {"callers": ["hook"], "targets": [S_ID],
                             "operations": ["invoke"], "hooks": ["noop"]}
    alpha = {
        "enabled": True,
        "serverId": alpha_id,
        "peers": {
            beta_id: {
                "endpoint": beta_endpoint,
                "credentialRef": "ALPHA_TO_BETA_SECRET",
                "inboundCredentialRef": "BETA_TO_ALPHA_SECRET",
                "principal": "sym:beta",
                "inbound": inbound_alpha or alpha_inbound_default,
                "outbound": outbound_alpha or alpha_outbound_default,
            }
        },
        "routes": routes_alpha if routes_alpha is not None else {
            P_ID: beta_id, Q_ID: beta_id, R_ID: beta_id, MISSING_ID: beta_id},
    }
    beta = {
        "enabled": True,
        "serverId": beta_id,
        "peers": {
            alpha_id: {
                "endpoint": "http://127.0.0.1:0",   # replaced by caller if needed
                "credentialRef": "BETA_TO_ALPHA_SECRET",
                "inboundCredentialRef": "ALPHA_TO_BETA_SECRET",
                "principal": "sym:alpha",
                "inbound": inbound_beta or beta_inbound_default,
                "outbound": outbound_beta or beta_outbound_default,
            }
        },
        "routes": routes_beta if routes_beta is not None else {S_ID: alpha_id},
    }
    return alpha, beta


class Pair:
    """Two disposable Morpheus servers (Alpha and Beta)."""

    def __init__(self, tmp_path, routes_alpha=None, routes_beta=None,
                 alpha_id=None, beta_id=None, extra_alpha=None, extra_beta=None, **config_kw):
        self.base_dir = str(tmp_path)
        self.alpha_id = alpha_id or str(uuid.uuid4())
        self.beta_id = beta_id or str(uuid.uuid4())
        self.alpha_port = free_port()
        self.beta_port = free_port()
        self.secret_alpha_to_beta = uuid.uuid4().hex + uuid.uuid4().hex
        self.secret_beta_to_alpha = uuid.uuid4().hex + uuid.uuid4().hex
        self.env = dict(os.environ)
        self.env["ALPHA_TO_BETA_SECRET"] = self.secret_alpha_to_beta
        self.env["BETA_TO_ALPHA_SECRET"] = self.secret_beta_to_alpha

        alpha_cfg, beta_cfg = make_configs(
            self.alpha_id, self.beta_id, self.beta_port,
            routes_alpha=routes_alpha, routes_beta=routes_beta, **config_kw)
        # Beta's peer entry for Alpha points at Alpha's port.
        beta_cfg["peers"][self.alpha_id]["endpoint"] = "http://127.0.0.1:%d" % self.alpha_port
        alpha_config = dict(extra_alpha or {})
        alpha_config["sym"] = alpha_cfg
        beta_config = dict(extra_beta or {})
        beta_config["sym"] = beta_cfg
        self.alpha = Server("alpha", self.base_dir, self.alpha_port, alpha_config, self.env)
        try:
            self.beta = Server("beta", self.base_dir, self.beta_port, beta_config, self.env)
        except Exception:
            self.alpha.stop()
            raise

    def stop(self):
        for srv in (getattr(self, "alpha", None), getattr(self, "beta", None)):
            if srv:
                srv.stop()

    def api(self, srv, method, path, json_body=None, headers=None, content_type=None):
        h = {"X-API-Key": TEST_KEY}
        h.update(headers or {})
        return http(srv.base, method, path, json_body=json_body, headers=h,
                    content_type=content_type)

    def client(self, method, path, json_body=None, headers=None, content_type=None):
        """The application's view: all operations go to Alpha, with no actor header."""
        return http(self.alpha.base, method, path, json_body=json_body, headers=headers or {},
                    content_type=content_type)


def provision(api, oid, obj, suppress_hooks=False):
    headers = {"X-Suppress-Hooks": "1"} if suppress_hooks else None
    status, body, _ = api("PUT", "/objects/" + oid, json_body=obj, headers=headers)
    if status not in (200, 201):
        raise AssertionError("provisioning %s failed: %s %s" % (oid, status, body))
    return body


def shipment_object():
    return {
        "@context": "urn:example:sym:1",
        "@type": "Shipment",
        "@id": S_ID,
        "packaging": P_ID,
        "_private": {"hooks": {"flightDelay": {"language": "python", "code": S_HOOK}}},
    }


def packaging_object(receive_code=P_HOOK, extra_private=None, acl=None):
    private = {"owner": "alice",
               "hooks": {"receiveDelay": {"language": "python", "code": receive_code}}}
    if extra_private:
        private.update(extra_private)
    if acl:
        private["acl"] = acl
    return {
        "@context": "urn:example:sym:1",
        "@type": "Packaging",
        "@id": P_ID,
        "description": "Initial packaging",
        "thresholdMinutes": 60,
        "lastDelayMinutes": 0,
        "handlingRequested": False,
        "executions": 0,
        "extra": {"keep": True},
        "_private": private,
    }
