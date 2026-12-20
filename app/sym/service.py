"""SYM-01 service: configuration, peer authentication, policy and transport.

The service is enabled only when `sym.enabled` is true in the configuration. Server
identity, peer endpoints, credentials, policies and routes are all operator
configuration; nothing in entity content can create a peer, a route or a network
destination.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

from .context import new_uuid
from .dynamic import (DynamicConfig, GrantStore, PROTOCOL2, is_uuid,
                      new_grant_id, now_utc, iso_utc, parse_utc)
from .errors import SymConfigError, SymError

logger = logging.getLogger("morpheus.sym")

PROTOCOL = "sym/1"
OPERATIONS = ("get", "patch", "invoke")

# Fixed bounds even if configuration omits them; a test deployment can lower them.
DEFAULT_TIMEOUT = 5.0
DEFAULT_MAX_RESPONSE = 1_000_000
DEFAULT_MAX_REQUEST = 1_000_000


def _is_uuid(value) -> bool:
    if not isinstance(value, str) or not value:
        return False
    try:
        uuid.UUID(value)
        return True
    except (ValueError, AttributeError, TypeError):
        return False


def _canonical_uuid(value, label) -> str:
    if not _is_uuid(value):
        raise SymConfigError("%s must be a UUID" % label)
    return str(uuid.UUID(value))


def _str_list(value, label) -> list:
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
        raise SymConfigError("%s must be a list of non-empty strings" % label)
    return list(value)


def _endpoint(value, label) -> str:
    if not isinstance(value, str) or not value:
        raise SymConfigError("%s must be a URL" % label)
    parsed = urllib.parse.urlsplit(value)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise SymConfigError("%s must be an http(s) URL with a host" % label)
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise SymConfigError("%s must not contain credentials, a query or a fragment" % label)
    if parsed.path not in ("", "/"):
        raise SymConfigError("%s must be a base URL without a path" % label)
    if parsed.scheme == "http" and parsed.hostname not in ("127.0.0.1", "localhost", "::1"):
        raise SymConfigError("%s: plain HTTP is permitted only on loopback; use HTTPS elsewhere" % label)
    return value.rstrip("/")


def _policy(value, label, outbound=False) -> dict:
    if value is None:
        value = {}
    if not isinstance(value, dict):
        raise SymConfigError("%s must be an object" % label)
    allowed = {"targets", "operations", "hooks"}
    if outbound:
        allowed.add("callers")
    unknown = set(value) - allowed
    if unknown:
        raise SymConfigError("%s has unknown keys: %s" % (label, ", ".join(sorted(unknown))))
    policy = {
        "targets": _str_list(value.get("targets"), "%s.targets" % label),
        "operations": _str_list(value.get("operations"), "%s.operations" % label),
        "hooks": _str_list(value.get("hooks"), "%s.hooks" % label),
    }
    for op in policy["operations"]:
        if op not in OPERATIONS:
            raise SymConfigError("%s.operations: unsupported operation %r" % (label, op))
    for target in policy["targets"]:
        if target != "*" and ":" not in target:
            raise SymConfigError("%s.targets must contain exact entity IDs or \"*\"" % label)
    if "*" in policy["targets"] and len(policy["targets"]) > 1:
        raise SymConfigError("%s.targets must use either \"*\" alone or exact entity IDs" % label)
    if outbound:
        policy["callers"] = _str_list(value.get("callers"), "%s.callers" % label)
    return policy


def _scope_allows(policy: dict, target: str, operation: str, hook=None) -> bool:
    targets = policy.get("targets", [])
    if target not in targets and "*" not in targets:
        return False
    if operation not in policy.get("operations", []):
        return False
    if operation == "invoke" and hook not in policy.get("hooks", []):
        return False
    return True


class Peer:
    def __init__(self, peer_id, endpoint, outbound_secret, inbound_secret,
                 principal, inbound_policy, outbound_policy, protocol="sym/1"):
        self.id = peer_id
        self.endpoint = endpoint
        self.outbound_secret = outbound_secret
        self.inbound_secret = inbound_secret
        self.principal = principal
        self.inbound_policy = inbound_policy
        self.outbound_policy = outbound_policy
        self.protocol = protocol

    @property
    def supports_v2(self):
        return self.protocol == PROTOCOL2

    def allows_inbound(self, target: str, operation: str, hook=None) -> bool:
        return _scope_allows(self.inbound_policy, target, operation, hook)

    def allows_outbound(self, caller: str, target: str, operation: str, hook=None) -> bool:
        if caller not in self.outbound_policy.get("callers", []):
            return False
        return _scope_allows(self.outbound_policy, target, operation, hook)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect is a refusal, not an instruction: SYM never follows one."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _secret_from_env(ref, env, label) -> str:
    if not isinstance(ref, str) or not ref:
        raise SymConfigError("%s must name an environment variable" % label)
    secret = env.get(ref)
    if not isinstance(secret, str) or len(secret) < 16:
        raise SymConfigError(
            "%s: environment variable %s is missing or shorter than 16 characters; "
            "use a dedicated high-entropy peer secret" % (label, ref))
    return secret


class SymService:
    def __init__(self, conf=None, environ=None, state_path=None, storage=None):
        self.log = logger
        self.enabled = False
        self.server_id = None
        self.peers = {}
        self._routes = {}
        self._inbound_secrets = {}
        self.dynamic = DynamicConfig()
        self.store = GrantStore(None)
        self.storage = storage
        self.timeout = DEFAULT_TIMEOUT
        self.max_response_bytes = DEFAULT_MAX_RESPONSE
        self.max_request_bytes = DEFAULT_MAX_REQUEST
        self.hook_principal = "hook"
        self.max_hook_depth = 8
        if conf is None:
            return
        if not isinstance(conf, dict):
            raise SymConfigError("sym must be an object")
        if not conf:
            return
        enabled = conf.get("enabled", False)
        if not isinstance(enabled, bool):
            raise SymConfigError("sym.enabled must be a boolean")
        if not enabled:
            return

        known = {"enabled", "serverId", "peers", "routes", "timeoutSeconds",
                 "maxResponseBytes", "maxRequestBytes", "hookPrincipal", "maxHookDepth",
                 "dynamic"}
        unknown = set(conf) - known
        if unknown:
            raise SymConfigError("sym has unknown keys: %s" % ", ".join(sorted(unknown)))

        if "serverId" not in conf:
            raise SymConfigError("sym.serverId is required when SYM is enabled")
        self.server_id = _canonical_uuid(conf["serverId"], "sym.serverId")
        self.enabled = True
        if not logger.handlers:
            handler = logging.StreamHandler()
            handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
            logger.addHandler(handler)
            logger.setLevel(logging.INFO)
            logger.propagate = False

        timeout = conf.get("timeoutSeconds", DEFAULT_TIMEOUT)
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or timeout <= 0 or timeout > 300:
            raise SymConfigError("sym.timeoutSeconds must be a positive number up to 300")
        self.timeout = float(timeout)

        value = conf.get("maxResponseBytes", DEFAULT_MAX_RESPONSE)
        if isinstance(value, bool) or not isinstance(value, int) or value < 256 or value > 16_000_000:
            raise SymConfigError("sym.maxResponseBytes must be an integer between 256 and 16000000")
        self.max_response_bytes = value
        value = conf.get("maxRequestBytes", DEFAULT_MAX_REQUEST)
        if isinstance(value, bool) or not isinstance(value, int) or value < 256 or value > 16_000_000:
            raise SymConfigError("sym.maxRequestBytes must be an integer between 256 and 16000000")
        self.max_request_bytes = value

        if "hookPrincipal" in conf:
            if not isinstance(conf["hookPrincipal"], str) or not conf["hookPrincipal"].strip():
                raise SymConfigError("sym.hookPrincipal must be a non-empty string")
            self.hook_principal = conf["hookPrincipal"].strip()
        depth = conf.get("maxHookDepth", 8)
        if isinstance(depth, bool) or not isinstance(depth, int) or depth < 1 or depth > 64:
            raise SymConfigError("sym.maxHookDepth must be an integer between 1 and 64")
        self.max_hook_depth = depth

        env = os_environ() if environ is None else environ
        used_secrets = {}

        peers = conf.get("peers", {})
        if not isinstance(peers, dict):
            raise SymConfigError("sym.peers must be an object")
        for raw_id, entry in peers.items():
            peer_id = _canonical_uuid(raw_id, "sym.peers key")
            if peer_id == self.server_id:
                raise SymConfigError("a server cannot be its own peer")
            if peer_id in self.peers:
                raise SymConfigError("duplicate peer id in sym.peers: %s" % peer_id)
            if not isinstance(entry, dict):
                raise SymConfigError("sym.peers[%s] must be an object" % peer_id)
            allowed = {"endpoint", "credentialRef", "inboundCredentialRef", "principal",
                       "inbound", "outbound", "protocol"}
            extra = set(entry) - allowed
            if extra:
                raise SymConfigError("sym.peers[%s] has unknown keys: %s"
                                     % (peer_id, ", ".join(sorted(extra))))
            endpoint = _endpoint(entry.get("endpoint"), "sym.peers[%s].endpoint" % peer_id)
            outbound = _secret_from_env(entry.get("credentialRef"), env,
                                        "sym.peers[%s].credentialRef" % peer_id)
            inbound = _secret_from_env(entry.get("inboundCredentialRef"), env,
                                       "sym.peers[%s].inboundCredentialRef" % peer_id)
            for label, secret in (("outbound", outbound), ("inbound", inbound)):
                if secret in used_secrets:
                    raise SymConfigError(
                        "peer secrets must be unique per direction; %s secret for %s duplicates %s"
                        % (label, peer_id, used_secrets[secret]))
                used_secrets[secret] = "%s %s" % (label, peer_id)
            principal = entry.get("principal")
            if not isinstance(principal, str) or not principal.strip():
                raise SymConfigError("sym.peers[%s].principal must be a non-empty string" % peer_id)
            in_policy = _policy(entry.get("inbound"), "sym.peers[%s].inbound" % peer_id)
            out_policy = _policy(entry.get("outbound"), "sym.peers[%s].outbound" % peer_id,
                                 outbound=True)
            protocol = entry.get("protocol", "sym/1")
            if protocol not in ("sym/1", PROTOCOL2):
                raise SymConfigError("sym.peers[%s].protocol must be sym/1 or sym/2" % peer_id)
            self.peers[peer_id] = Peer(peer_id, endpoint, outbound, inbound,
                                       principal.strip(), in_policy, out_policy, protocol)
            self._inbound_secrets[peer_id] = inbound

        routes = conf.get("routes", {})
        if not isinstance(routes, dict):
            raise SymConfigError("sym.routes must be an object")
        for target, authority in routes.items():
            if not isinstance(target, str) or not target or ":" not in target:
                raise SymConfigError("sym.routes keys must be exact entity IDs containing a colon")
            auth = _canonical_uuid(authority, "sym.routes[%s]" % target)
            self._routes[target] = auth

        self.dynamic = DynamicConfig(conf.get("dynamic"), known_peer_ids=set(self.peers))
        if self.dynamic.enabled:
            for peer_id, policy in self.dynamic.peers.items():
                peer = self.peers.get(peer_id)
                if peer is None:
                    raise SymConfigError("sym.dynamic.peers[%s] has no matching peer" % peer_id)
                if (policy.admit_enabled or policy.export_enabled) and not peer.supports_v2:
                    raise SymConfigError(
                        "sym.peers[%s].protocol must be sym/2 for dynamic admit/export policy" % peer_id)
            for peer_id in self.dynamic.messenger_peers:
                peer = self.peers.get(peer_id)
                if peer is None or not peer.supports_v2:
                    raise SymConfigError(
                        "sym.dynamic.messenger.peers[%s] requires a sym/2 peer" % peer_id)
            self.store = GrantStore(state_path)

    # ------------------------------------------------------------------ lookups

    def static_authority_of(self, ref):
        """The statically configured authority for an exact entity ID, or None."""
        if not self.enabled or not isinstance(ref, str) or ":" not in ref:
            return None
        return self._routes.get(ref)

    def dynamic_route(self, ref):
        if not self.enabled or not self.dynamic.enabled or not isinstance(ref, str) or ":" not in ref:
            return None
        return self.store.route(ref)

    def authority_of(self, ref):
        """The static or admitted dynamic authority for an exact entity ID, or None."""
        auth = self.static_authority_of(ref)
        if auth:
            return auth
        rec = self.dynamic_route(ref)
        return rec.get("authorityId") if rec else None

    def peer(self, authority_id):
        return self.peers.get(authority_id)

    # ------------------------------------------------------------------ peer auth

    def authenticate_inbound(self, header):
        """Map an Authorization header to the one configured peer it belongs to."""
        if not self.enabled or not isinstance(header, str):
            return None
        parts = header.strip().split(None, 1)
        if len(parts) != 2 or parts[0].lower() != "bearer":
            return None
        token = parts[1].strip()
        if not token:
            return None
        matched = None
        for peer_id, secret in self._inbound_secrets.items():
            if hmac.compare_digest(token, secret):
                if matched is not None:
                    return None          # configuration forbids duplicates; fail closed
                matched = peer_id
        return self.peers.get(matched) if matched else None

    # ------------------------------------------------------------------ envelopes

    def build_envelope(self, authority_id, target, operation, args, trace_id=None):
        return {
            "protocol": PROTOCOL,
            "requestId": new_uuid(),
            "traceId": trace_id or new_uuid(),
            "from": self.server_id,
            "to": authority_id,
            "target": target,
            "operation": operation,
            "args": args,
        }

    def parse_envelope(self, data):
        """Validate an inbound envelope shape; returns it or raises SymError(400)."""
        if not isinstance(data, dict):
            raise SymError(400, "SYM_PROTOCOL_ERROR", "malformed envelope: expected a JSON object")
        required = {"protocol", "requestId", "traceId", "from", "to",
                    "target", "operation", "args"}
        if set(data) != required:
            raise SymError(400, "SYM_PROTOCOL_ERROR", "malformed envelope: wrong fields")
        if data.get("protocol") != PROTOCOL:
            raise SymError(400, "SYM_PROTOCOL_ERROR", "unsupported protocol")
        for name in ("requestId", "traceId"):
            if not _is_uuid(data.get(name)):
                raise SymError(400, "SYM_PROTOCOL_ERROR", "invalid %s" % name)
        for name in ("from", "to"):
            if not _is_uuid(data.get(name)):
                raise SymError(400, "SYM_PROTOCOL_ERROR", "invalid %s server id" % name)
        target = data.get("target")
        if not isinstance(target, str) or not target or len(target) > 2048:
            raise SymError(400, "SYM_PROTOCOL_ERROR", "invalid target id")
        operation = data.get("operation")
        if not isinstance(operation, str) or not operation:
            raise SymError(400, "SYM_PROTOCOL_ERROR", "missing operation")
        if operation not in OPERATIONS:
            raise SymError(405, "SYM_UNSUPPORTED", "unsupported operation: %s" % operation)
        args = data.get("args")
        if not isinstance(args, dict):
            raise SymError(400, "SYM_PROTOCOL_ERROR", "args must be an object")
        if operation == "get":
            if args:
                raise SymError(400, "SYM_PROTOCOL_ERROR", "get takes no arguments")
        elif operation == "patch":
            if set(args) != {"patch"} or not isinstance(args.get("patch"), list):
                raise SymError(400, "SYM_PROTOCOL_ERROR", "patch requires a patch array")
            if len(args["patch"]) > 1000:
                raise SymError(400, "SYM_PROTOCOL_ERROR", "patch has too many operations")
        elif operation == "invoke":
            if set(args) != {"hook", "params"}:
                raise SymError(400, "SYM_PROTOCOL_ERROR", "invoke requires hook and params")
            if not isinstance(args.get("hook"), str) or not args["hook"] or len(args["hook"]) > 200:
                raise SymError(400, "SYM_PROTOCOL_ERROR", "invalid hook name")
            if not isinstance(args.get("params"), dict):
                raise SymError(400, "SYM_PROTOCOL_ERROR", "params must be an object")
        return data

    # ------------------------------------------------------------------ transport

    def exchange(self, peer: Peer, envelope: dict):
        """POST one envelope to the peer and return (status, body) from a valid reply.

        Raises SymError with a SYM code for transport, timeout and protocol failures.
        Never follows redirects and never retries.
        """
        url = peer.endpoint + "/sym/v1/operations"
        payload = json.dumps(envelope, separators=(",", ":")).encode("utf-8")
        request = urllib.request.Request(url, data=payload, method="POST", headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Authorization": "Bearer " + peer.outbound_secret,
            "User-Agent": "Morpheus/SYM-01",
        })
        operation = envelope.get("operation")
        mutation = operation in ("patch", "invoke")
        started = time.monotonic()
        status = None
        raw = b""
        error = None
        opener = urllib.request.build_opener(_NoRedirect())
        try:
            try:
                with opener.open(request, timeout=self.timeout) as response:
                    status = response.status
                    raw = response.read(self.max_response_bytes + 1)
            except urllib.error.HTTPError as exc:
                # SYM operation errors use the same HTTP status as the contained result.
                status = exc.code
                raw = exc.read(self.max_response_bytes + 1)
        except (socket.timeout, TimeoutError) as exc:
            error = SymError(504, "SYM_TIMEOUT", "peer %s timed out: %s" % (peer.id, exc),
                             effect="unknown" if mutation else None)
        except urllib.error.URLError as exc:
            reason = exc.reason
            if isinstance(reason, (socket.timeout, TimeoutError)):
                error = SymError(504, "SYM_TIMEOUT", "peer %s timed out: %s" % (peer.id, reason),
                                 effect="unknown" if mutation else None)
            else:
                error = SymError(503, "SYM_UNAVAILABLE", "peer %s is unavailable: %s" % (peer.id, reason),
                                 effect="none" if mutation else None)
        except OSError as exc:
            error = SymError(503, "SYM_UNAVAILABLE", "peer %s is unavailable: %s" % (peer.id, exc),
                             effect="none" if mutation else None)

        duration_ms = int((time.monotonic() - started) * 1000)

        if error is None:
            if len(raw) > self.max_response_bytes:
                error = SymError(502, "SYM_PROTOCOL_ERROR", "peer response exceeded the size limit",
                                 effect="unknown" if mutation else None)
            else:
                try:
                    message = json.loads(raw.decode("utf-8"))
                except Exception:
                    message = None
                if not isinstance(message, dict):
                    if status in (301, 302, 303, 307, 308):
                        error = SymError(502, "SYM_PROTOCOL_ERROR",
                                         "peer answered with a redirect; SYM refuses redirects")
                    elif status == 401:
                        error = SymError(502, "SYM_PROTOCOL_ERROR",
                                         "peer rejected the configured peer credential")
                    else:
                        error = SymError(502, "SYM_PROTOCOL_ERROR",
                                         "peer returned a malformed response (HTTP %s)" % status,
                                         effect="unknown" if mutation else None)
                elif set(message) != {"protocol", "requestId", "status", "body"} \
                        or message.get("protocol") != PROTOCOL \
                        or message.get("requestId") != envelope.get("requestId") \
                        or message.get("status") != status:
                    error = SymError(502, "SYM_PROTOCOL_ERROR",
                                     "peer response did not match the request",
                                     effect="unknown" if mutation else None)
                else:
                    self.log.info(
                        "sym outbound trace=%s request=%s from=%s to=%s target=%s "
                        "operation=%s route=remote status=%s duration_ms=%d",
                        envelope.get("traceId"), envelope.get("requestId"),
                        self.server_id, envelope.get("to"), envelope.get("target"),
                        operation, status, duration_ms)
                    return status, message["body"]

        self.log.info(
            "sym outbound trace=%s request=%s from=%s to=%s target=%s "
            "operation=%s route=remote status=%s duration_ms=%d result=error code=%s",
            envelope.get("traceId"), envelope.get("requestId"),
            self.server_id, envelope.get("to"), envelope.get("target"),
            operation, error.status if error else None, duration_ms,
            error.code if error else None)
        raise error


    # ------------------------------------------------------------------ SYM-02 grants

    def check_inbound_grant(self, grant_id, peer_id, target, operation, hook=None):
        """Validate an authority-side grant for an authenticated inbound SYM-02 operation."""
        if not self.dynamic.enabled:
            raise SymError(403, "SYM_UNSUPPORTED", "dynamic SYM operations are not enabled")
        if not isinstance(grant_id, str) or not is_uuid(grant_id):
            raise SymError(403, "SYM_FORBIDDEN", "dynamic operation requires a grant id")
        rec = self.store.grant(grant_id)
        if rec is None:
            raise SymError(403, "SYM_FORBIDDEN", "unknown grant")
        if rec.get("authorityId") != self.server_id or rec.get("recipientServerId") != peer_id:
            raise SymError(403, "SYM_FORBIDDEN", "grant does not belong to this peer exchange")
        if rec.get("entityId") != target:
            raise SymError(403, "SYM_FORBIDDEN", "grant does not cover this entity")
        if rec.get("state") == "revoked":
            raise SymError(403, "SYM_GRANT_REVOKED", "grant has been revoked")
        from .dynamic import grant_expired
        if grant_expired(rec):
            raise SymError(403, "SYM_GRANT_EXPIRED", "grant has expired")
        if operation not in rec.get("operations", []):
            raise SymError(403, "SYM_FORBIDDEN", "grant does not allow %s" % operation)
        if operation == "invoke" and hook not in rec.get("hooks", []):
            raise SymError(403, "SYM_FORBIDDEN", "grant does not allow hook %s" % hook)
        policy = self.dynamic.peer(peer_id)
        peer = self.peer(peer_id)
        if policy is None or not policy.export_enabled or peer is None or not peer.supports_v2:
            raise SymError(403, "SYM_FORBIDDEN", "peer is not enabled for dynamic export")
        if rec.get("kind") not in policy.export_kinds:
            raise SymError(403, "SYM_FORBIDDEN", "introduction kind is outside export policy")
        if operation not in policy.export_operations:
            raise SymError(403, "SYM_FORBIDDEN", "operation is outside export policy")
        if operation == "invoke" and hook not in policy.export_hooks:
            raise SymError(403, "SYM_FORBIDDEN", "hook is outside export policy")
        return rec

    def check_outbound_grant(self, authority_id, target, operation, hook, caller):
        """Validate a recipient-side dynamic grant for a local caller."""
        if not self.dynamic.enabled:
            raise SymError(403, "SYM_UNSUPPORTED", "dynamic SYM operations are not enabled")
        peer = self.peer(authority_id)
        policy = self.dynamic.peer(authority_id)
        if peer is None or not peer.supports_v2 or policy is None or not policy.admit_enabled:
            raise SymError(403, "SYM_FORBIDDEN", "peer is not enabled for dynamic admission")
        if caller not in policy.admit_callers:
            raise SymError(403, "SYM_FORBIDDEN",
                           "principal %s may not use dynamic routes from %s" % (caller, authority_id))
        if operation not in policy.admit_operations:
            raise SymError(403, "SYM_FORBIDDEN", "operation is outside admission policy")
        if operation == "invoke" and hook not in policy.admit_hooks:
            raise SymError(403, "SYM_FORBIDDEN", "hook is outside admission policy")
        all_grants = self.store.grants_for(entityId=target, authorityId=authority_id,
                                           recipientServerId=self.server_id)
        if not all_grants:
            raise SymError(403, "SYM_FORBIDDEN", "no admitted grant for %s on %s"
                           % (operation, target))
        from .dynamic import grant_expired
        active = [r for r in all_grants if r.get("state") != "revoked"]
        matching = []
        for rec in active:
            if operation not in rec.get("operations", []):
                continue
            if operation == "invoke" and hook not in rec.get("hooks", []):
                continue
            if grant_expired(rec):
                continue
            matching.append(rec)
        if matching:
            return matching[0]
        if any(rec.get("state") == "revoked" for rec in all_grants):
            raise SymError(403, "SYM_GRANT_REVOKED", "grant has been revoked")
        if any(grant_expired(rec) for rec in active):
            raise SymError(403, "SYM_GRANT_EXPIRED", "grant has expired")
        raise SymError(403, "SYM_FORBIDDEN", "grant does not allow %s" % operation)

    # ------------------------------------------------------------------ SYM-02 envelopes

    def build_envelope_v2(self, authority_id, target, operation, args, trace_id=None, grant_id=None):
        envelope = {
            "protocol": PROTOCOL2,
            "requestId": new_uuid(),
            "traceId": trace_id or new_uuid(),
            "from": self.server_id,
            "to": authority_id,
            "target": target,
            "operation": operation,
            "args": args,
        }
        if grant_id is not None:
            envelope["grantId"] = grant_id
        return envelope

    def parse_envelope_v2(self, data):
        if not isinstance(data, dict):
            raise SymError(400, "SYM_PROTOCOL_ERROR", "malformed envelope: expected a JSON object")
        required = {"protocol", "requestId", "traceId", "from", "to",
                    "target", "operation", "args"}
        optional = {"grantId"}
        if not required.issubset(set(data)) or set(data) - required - optional:
            raise SymError(400, "SYM_PROTOCOL_ERROR", "malformed envelope: wrong fields")
        if data.get("protocol") != PROTOCOL2:
            raise SymError(400, "SYM_PROTOCOL_ERROR", "unsupported protocol")
        for name in ("requestId", "traceId"):
            if not is_uuid(data.get(name)):
                raise SymError(400, "SYM_PROTOCOL_ERROR", "invalid %s" % name)
        for name in ("from", "to"):
            if not is_uuid(data.get(name)):
                raise SymError(400, "SYM_PROTOCOL_ERROR", "invalid %s server id" % name)
        target = data.get("target")
        if not isinstance(target, str) or not target or len(target) > 2048:
            raise SymError(400, "SYM_PROTOCOL_ERROR", "invalid target id")
        operation = data.get("operation")
        if not isinstance(operation, str) or not operation:
            raise SymError(400, "SYM_PROTOCOL_ERROR", "missing operation")
        if operation not in OPERATIONS:
            raise SymError(405, "SYM_UNSUPPORTED", "unsupported operation: %s" % operation)
        args = data.get("args")
        if not isinstance(args, dict):
            raise SymError(400, "SYM_PROTOCOL_ERROR", "args must be an object")
        if operation == "get":
            if args:
                raise SymError(400, "SYM_PROTOCOL_ERROR", "get takes no arguments")
        elif operation == "patch":
            if set(args) != {"patch"} or not isinstance(args.get("patch"), list):
                raise SymError(400, "SYM_PROTOCOL_ERROR", "patch requires a patch array")
            if len(args["patch"]) > 1000:
                raise SymError(400, "SYM_PROTOCOL_ERROR", "patch has too many operations")
        elif operation == "invoke":
            if set(args) != {"hook", "params"}:
                raise SymError(400, "SYM_PROTOCOL_ERROR", "invoke requires hook and params")
            if not isinstance(args.get("hook"), str) or not args["hook"] or len(args["hook"]) > 200:
                raise SymError(400, "SYM_PROTOCOL_ERROR", "invalid hook name")
            if not isinstance(args.get("params"), dict):
                raise SymError(400, "SYM_PROTOCOL_ERROR", "params must be an object")
        if "grantId" in data and not is_uuid(data.get("grantId")):
            raise SymError(400, "SYM_PROTOCOL_ERROR", "invalid grantId")
        return data

    def build_introduction_envelope(self, to_peer_id, introductions):
        return {
            "protocol": PROTOCOL2,
            "requestId": new_uuid(),
            "from": self.server_id,
            "to": to_peer_id,
            "introductions": introductions,
        }

    # ------------------------------------------------------------------ SYM-02 transport

    def exchange_v2(self, peer: Peer, envelope: dict):
        """POST a sym/2 operation; return (status, body, introductions)."""
        url = peer.endpoint + "/sym/v2/operations"
        payload = json.dumps(envelope, separators=(",", ":")).encode("utf-8")
        request = urllib.request.Request(url, data=payload, method="POST", headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Authorization": "Bearer " + peer.outbound_secret,
            "User-Agent": "Morpheus/SYM-02",
        })
        operation = envelope.get("operation")
        mutation = operation in ("patch", "invoke")
        started = time.monotonic()
        status = None
        raw = b""
        error = None
        opener = urllib.request.build_opener(_NoRedirect())
        try:
            try:
                with opener.open(request, timeout=self.timeout) as response:
                    status = response.status
                    raw = response.read(self.max_response_bytes + 1)
            except urllib.error.HTTPError as exc:
                status = exc.code
                raw = exc.read(self.max_response_bytes + 1)
        except (socket.timeout, TimeoutError) as exc:
            error = SymError(504, "SYM_TIMEOUT", "peer %s timed out: %s" % (peer.id, exc),
                             effect="unknown" if mutation else None)
        except urllib.error.URLError as exc:
            reason = exc.reason
            if isinstance(reason, (socket.timeout, TimeoutError)):
                error = SymError(504, "SYM_TIMEOUT", "peer %s timed out: %s" % (peer.id, reason),
                                 effect="unknown" if mutation else None)
            else:
                error = SymError(503, "SYM_UNAVAILABLE", "peer %s is unavailable: %s" % (peer.id, reason),
                                 effect="none" if mutation else None)
        except OSError as exc:
            error = SymError(503, "SYM_UNAVAILABLE", "peer %s is unavailable: %s" % (peer.id, exc),
                             effect="none" if mutation else None)

        duration_ms = int((time.monotonic() - started) * 1000)
        if error is None:
            if len(raw) > self.max_response_bytes:
                error = SymError(502, "SYM_PROTOCOL_ERROR", "peer response exceeded the size limit",
                                 effect="unknown" if mutation else None)
            else:
                try:
                    message = json.loads(raw.decode("utf-8"))
                except Exception:
                    message = None
                allowed = {"protocol", "requestId", "status", "body", "introductions"}
                if not isinstance(message, dict):
                    if status in (301, 302, 303, 307, 308):
                        error = SymError(502, "SYM_PROTOCOL_ERROR",
                                         "peer answered with a redirect; SYM refuses redirects")
                    elif status == 401:
                        error = SymError(502, "SYM_PROTOCOL_ERROR",
                                         "peer rejected the configured peer credential")
                    else:
                        error = SymError(502, "SYM_PROTOCOL_ERROR",
                                         "peer returned a malformed response (HTTP %s)" % status,
                                         effect="unknown" if mutation else None)
                elif not {"protocol", "requestId", "status", "body"}.issubset(set(message)) \
                        or set(message) - allowed \
                        or message.get("protocol") != PROTOCOL2 \
                        or message.get("requestId") != envelope.get("requestId") \
                        or message.get("status") != status:
                    error = SymError(502, "SYM_PROTOCOL_ERROR",
                                     "peer response did not match the request",
                                     effect="unknown" if mutation else None)
                else:
                    introductions = message.get("introductions", [])
                    if not isinstance(introductions, list):
                        error = SymError(502, "SYM_PROTOCOL_ERROR",
                                         "peer returned malformed introductions",
                                         effect="unknown" if mutation else None)
                    else:
                        self.log.info(
                            "sym outbound trace=%s request=%s from=%s to=%s target=%s "
                            "operation=%s route=remote v2 status=%s introductions=%d duration_ms=%d",
                            envelope.get("traceId"), envelope.get("requestId"),
                            self.server_id, envelope.get("to"), envelope.get("target"),
                            operation, status, len(introductions), duration_ms)
                        return status, message["body"], introductions

        self.log.info(
            "sym outbound trace=%s request=%s from=%s to=%s target=%s "
            "operation=%s route=remote v2 status=%s duration_ms=%d result=error code=%s",
            envelope.get("traceId"), envelope.get("requestId"),
            self.server_id, envelope.get("to"), envelope.get("target"),
            operation, error.status if error else None, duration_ms,
            error.code if error else None)
        raise error

    def build_verify_envelope(self, authority_id, entity_id):
        return {
            "protocol": PROTOCOL2,
            "requestId": new_uuid(),
            "from": self.server_id,
            "to": authority_id,
            "entityId": entity_id,
            "authorityId": authority_id,
        }

    def verify_reference(self, peer: Peer, entity_id: str, authority_id: str):
        """Authenticated resolution check for a generic introduction.

        Returns the authority's verification record on 2xx; raises SymError on
        transport/protocol/authority errors.  This never creates a route.
        """
        if not peer.supports_v2:
            raise SymError(403, "SYM_UNSUPPORTED", "peer %s is not SYM-02 capable" % peer.id)
        envelope = self.build_verify_envelope(authority_id, entity_id)
        url = peer.endpoint + "/sym/v2/verify"
        payload = json.dumps(envelope, separators=(",", ":")).encode("utf-8")
        request = urllib.request.Request(url, data=payload, method="POST", headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Authorization": "Bearer " + peer.outbound_secret,
            "User-Agent": "Morpheus/SYM-02",
        })
        started = time.monotonic()
        opener = urllib.request.build_opener(_NoRedirect())
        try:
            with opener.open(request, timeout=self.timeout) as response:
                status = response.status
                raw = response.read(self.max_response_bytes + 1)
        except urllib.error.HTTPError as exc:
            status = exc.code
            raw = exc.read(self.max_response_bytes + 1)
        except (socket.timeout, TimeoutError) as exc:
            raise SymError(504, "SYM_TIMEOUT", "peer %s timed out: %s" % (peer.id, exc))
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, (socket.timeout, TimeoutError)):
                raise SymError(504, "SYM_TIMEOUT", "peer %s timed out: %s" % (peer.id, exc.reason))
            raise SymError(503, "SYM_UNAVAILABLE", "peer %s is unavailable: %s" % (peer.id, exc.reason))
        except OSError as exc:
            raise SymError(503, "SYM_UNAVAILABLE", "peer %s is unavailable: %s" % (peer.id, exc))
        duration_ms = int((time.monotonic() - started) * 1000)
        if len(raw) > self.max_response_bytes:
            raise SymError(502, "SYM_PROTOCOL_ERROR", "peer response exceeded the size limit")
        try:
            message = json.loads(raw.decode("utf-8"))
        except Exception:
            message = None
        if not isinstance(message, dict) or set(message) != {"protocol", "requestId", "status", "body"} \
                or message.get("protocol") != PROTOCOL2 \
                or message.get("requestId") != envelope.get("requestId") \
                or message.get("status") != status:
            raise SymError(502, "SYM_PROTOCOL_ERROR",
                           "peer verification response did not match the request")
        self.log.info("sym verify trace=%s request=%s from=%s to=%s target=%s status=%s duration_ms=%d",
                      envelope.get("requestId"), envelope.get("requestId"), self.server_id,
                      peer.id, entity_id, status, duration_ms)
        if 200 <= int(status) < 300:
            body = message.get("body")
            if not isinstance(body, dict) or body.get("verified") is not True \
                    or body.get("entityId") != entity_id or body.get("authorityId") != authority_id:
                raise SymError(502, "SYM_PROTOCOL_ERROR", "peer verification response was malformed")
            return body
        body = message.get("body") if isinstance(message.get("body"), dict) else {}
        raise SymError(int(status), body.get("code") or "SYM_VERIFICATION_FAILED",
                       body.get("msg") or "authority did not verify the reference")

    def send_introductions(self, peer: Peer, envelope: dict):
        """POST an authenticated introduction batch; return (status, body)."""
        url = peer.endpoint + "/sym/v2/introductions"
        payload = json.dumps(envelope, separators=(",", ":")).encode("utf-8")
        request = urllib.request.Request(url, data=payload, method="POST", headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Authorization": "Bearer " + peer.outbound_secret,
            "User-Agent": "Morpheus/SYM-02",
        })
        started = time.monotonic()
        opener = urllib.request.build_opener(_NoRedirect())
        try:
            with opener.open(request, timeout=self.timeout) as response:
                status = response.status
                raw = response.read(self.max_response_bytes + 1)
        except urllib.error.HTTPError as exc:
            status = exc.code
            raw = exc.read(self.max_response_bytes + 1)
        except (socket.timeout, TimeoutError) as exc:
            raise SymError(504, "SYM_TIMEOUT", "peer %s timed out: %s" % (peer.id, exc),
                           effect="unknown")
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, (socket.timeout, TimeoutError)):
                raise SymError(504, "SYM_TIMEOUT", "peer %s timed out: %s" % (peer.id, exc.reason),
                               effect="unknown")
            raise SymError(503, "SYM_UNAVAILABLE", "peer %s is unavailable: %s" % (peer.id, exc.reason),
                           effect="none")
        except OSError as exc:
            raise SymError(503, "SYM_UNAVAILABLE", "peer %s is unavailable: %s" % (peer.id, exc),
                           effect="none")
        if len(raw) > self.max_response_bytes:
            raise SymError(502, "SYM_PROTOCOL_ERROR", "peer response exceeded the size limit",
                           effect="unknown")
        try:
            message = json.loads(raw.decode("utf-8"))
        except Exception:
            message = None
        if not isinstance(message, dict) or set(message) != {"protocol", "requestId", "status", "results"} \
                or message.get("protocol") != PROTOCOL2 \
                or message.get("requestId") != envelope.get("requestId") \
                or message.get("status") != status:
            raise SymError(502, "SYM_PROTOCOL_ERROR", "peer response did not match the introduction request",
                           effect="unknown")
        self.log.info("sym introductions trace=%s request=%s from=%s to=%s count=%d status=%s duration_ms=%d",
                      envelope.get("requestId"), envelope.get("requestId"), self.server_id,
                      peer.id, len(envelope.get("introductions", [])), status,
                      int((time.monotonic() - started) * 1000))
        return status, message["results"]


def os_environ():
    import os
    return os.environ
