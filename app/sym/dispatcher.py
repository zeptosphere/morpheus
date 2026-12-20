"""One dispatcher for client, hook-originated and inbound SYM operations (SYM-01).

Resolution, authorization, execution and transport are separate stages.  Local
operations reuse the server's existing handlers; remote operations cross the SYM
transport only through an operator-configured route and peer.
"""
from __future__ import annotations

import logging

from . import admission
from .dynamic import GENERIC_KIND
from .errors import SymError

logger = logging.getLogger("morpheus.sym")


class Dispatcher:
    def __init__(self, sym, storage, resolve_local, local_get, local_patch, local_invoke,
                 local_create=None, local_query=None, observation=None):
        self.sym = sym
        self.storage = storage
        self.resolve_local = resolve_local
        self.local_get = local_get
        self.local_patch = local_patch
        self.local_invoke = local_invoke
        self.local_create = local_create
        self.local_query = local_query
        self.observation = observation

    def _observe_federation(self, target, operation, ctx, success, trace_id, peer_id):
        if self.observation is None:
            return
        op_name = {"get": "read", "patch": "update", "invoke": "invoke"}.get(operation, operation)
        self.observation.record_federation(target, op_name, "outbound", ctx,
                                           success=success, trace_id=trace_id,
                                           peer=peer_id, source="sym")

    # ------------------------------------------------------------------ conflicts

    def _check_conflict(self, oid):
        if self.sym.enabled and self.sym.authority_of(oid):
            raise SymError(409, "SYM_ROUTE_CONFLICT",
                           "entity %s exists locally and is also routed to a peer" % oid)

    def _route(self, ref):
        if not self.sym.enabled or not isinstance(ref, str) or ":" not in ref:
            return None
        return self.sym.authority_of(ref)

    # ------------------------------------------------------------------ client / hook operations

    def dispatch_get(self, ref, ctx):
        if not isinstance(ref, str) or not ref:
            return 404, {"msg": "Not Found", "@id": ref}
        obj = self.resolve_local(ref)
        if obj is not None:
            self._check_conflict(obj.get("@id"))
            return self.local_get(obj, ctx)
        authority = self._route(ref)
        if authority:
            return self._remote(authority, ref, "get", {}, ctx)
        return 404, {"msg": "Not Found", "@id": ref}

    def dispatch_patch(self, oid, patch, ctx):
        if not isinstance(oid, str) or not oid:
            return 404, {"msg": "Not Found", "@id": oid}
        existing = self.storage.load(oid)
        if existing is not None:
            self._check_conflict(oid)
            return self.local_patch(oid, patch, ctx)
        authority = self._route(oid)
        if authority:
            return self._remote(authority, oid, "patch", {"patch": patch}, ctx)
        return 404, {"msg": "Not Found", "@id": oid}

    def dispatch_invoke(self, ref, hook, params, ctx):
        if not isinstance(ref, str) or not ref:
            return 404, {"msg": "Not Found", "@id": ref}
        obj = self.resolve_local(ref)
        if obj is not None:
            self._check_conflict(obj.get("@id"))
            return self.local_invoke(obj, hook, params, ctx)
        authority = self._route(ref)
        if authority:
            return self._remote(authority, ref, "invoke", {"hook": hook, "params": params}, ctx)
        return 404, {"msg": "Not Found", "@id": ref}

    def dispatch_introduce(self, entity_id, authority_id, ctx):
        """Resolve an entity reference at its authority and persist the route (SYM-02 R2)."""
        if ctx.inbound:
            raise SymError(400, "SYM_UNSUPPORTED",
                           "nested remote forwarding is not supported")
        return admission.introduce_entity(self.sym, self.storage, entity_id, authority_id,
                                          caller=ctx.principal)

    def dispatch_create(self, payload, policy, ctx):
        """Additive local-only governed creation (GRAPHE-01); not a SYM wire opcode.

        There is no target, route lookup, authority selection or remote forwarding
        here.  The local handler owns ID assignment, validation and persistence.
        """
        if self.local_create is None:
            return 501, {"msg": "governed local create is not implemented",
                         "code": "GRAPHE_UNSUPPORTED"}
        return self.local_create(payload, policy, ctx)

    def dispatch_query(self, query_type, ctx):
        """Local-only collection discovery added for Graphe's query primitive.

        This never forwards across SYM: it uses the same local collection and
        visibility rules as GET /objects, and returns public projections only.
        A null query_type means every locally stored entity type.
        """
        if self.local_query is None:
            return 501, {"msg": "local query is not implemented", "code": "GRAPHE_UNSUPPORTED"}
        return self.local_query(query_type, ctx)

    # ------------------------------------------------------------------ inbound SYM operations

    def dispatch_inbound(self, operation, target, args, ctx):
        """Execute an authenticated inbound SYM operation on an exact local target only."""
        obj = self.storage.load(target)
        if obj is None:
            return 404, {"msg": "Not Found", "@id": target}
        # A local object that is also registered as belonging to another authority is a
        # routing conflict even for an inbound peer call; fail closed rather than pick a copy.
        if self.sym.enabled and self.sym.authority_of(target):
            raise SymError(409, "SYM_ROUTE_CONFLICT",
                           "entity %s exists locally and is also routed to a peer" % target)
        if ctx.protocol == "sym/2" and ctx.grant_id:
            hook_name = args.get("hook") if operation == "invoke" else None
            grant = self.sym.check_inbound_grant(ctx.grant_id, ctx.peer_id, target,
                                                 operation, hook_name)
            ok, reason = admission.check_scope_access(self.sym, self.storage,
                                                      ctx.peer_id, obj, grant)
            if not ok:
                raise SymError(403, "SYM_FORBIDDEN", reason)
        if operation == "get":
            return self.local_get(obj, ctx)
        if operation == "patch":
            return self.local_patch(target, args.get("patch"), ctx)
        if operation == "invoke":
            return self.local_invoke(obj, args.get("hook"), args.get("params") or {}, ctx)
        raise SymError(405, "SYM_UNSUPPORTED", "unsupported operation")

    # ------------------------------------------------------------------ remote exchange

    def _remote(self, authority, target, operation, args, ctx):
        if ctx.inbound:
            raise SymError(400, "SYM_UNSUPPORTED",
                           "nested remote forwarding is not supported")
        peer = self.sym.peer(authority)
        if peer is None:
            raise SymError(503, "SYM_UNAVAILABLE",
                           "no configured peer for authority %s" % authority)
        hook = args.get("hook") if operation == "invoke" else None
        if self.sym.static_authority_of(target) == authority:
            if not peer.allows_outbound(ctx.principal, target, operation, hook):
                raise SymError(403, "SYM_FORBIDDEN",
                               "principal %s may not use the peer mapping for %s on %s"
                               % (ctx.principal, operation, target))
            envelope = self.sym.build_envelope(authority, target, operation, args, ctx.trace_id)
            try:
                status, body = self.sym.exchange(peer, envelope)
            except SymError:
                self._observe_federation(target, operation, ctx, False, envelope.get("traceId"), peer.id)
                raise
            self._observe_federation(target, operation, ctx, 200 <= int(status) < 300,
                                     envelope.get("traceId"), peer.id)
            return status, body

        # Dynamic SYM-02 route: resolution is persisted; peer policy and the
        # authority's entity authorization still decide whether this operation is allowed.
        if not peer.supports_v2:
            raise SymError(403, "SYM_FORBIDDEN",
                           "peer %s is not configured for SYM-02" % authority)
        dynamic_rec = self.sym.dynamic_route(target)
        if dynamic_rec is not None and dynamic_rec.get("kind") == GENERIC_KIND:
            if not peer.allows_outbound(ctx.principal, target, operation, hook):
                raise SymError(403, "SYM_FORBIDDEN",
                               "principal %s may not use the peer mapping for %s on %s"
                               % (ctx.principal, operation, target))
            envelope = self.sym.build_envelope_v2(authority, target, operation, args,
                                                  ctx.trace_id)
        else:
            grant = self.sym.check_outbound_grant(authority, target, operation, hook, ctx.principal)
            envelope = self.sym.build_envelope_v2(authority, target, operation, args,
                                                  ctx.trace_id, grant["grantId"])
        try:
            status, body, introductions = self.sym.exchange_v2(peer, envelope)
        except SymError:
            self._observe_federation(target, operation, ctx, False, envelope.get("traceId"), peer.id)
            raise
        self._observe_federation(target, operation, ctx, 200 <= int(status) < 300,
                                 envelope.get("traceId"), peer.id)
        if 200 <= int(status) < 300 and introductions:
            expected_scope = target if operation == "invoke" else None
            try:
                ok, results, _http = admission.admit_operation_introductions(
                    self.sym, self.storage, peer, introductions, expected_scope,
                    result_body=body)
            except SymError as exc:
                ok, results = False, [{"accepted": False, "code": exc.code, "msg": exc.msg}]
            if not ok:
                first = results[0] if results else {}
                logger.warning("sym response introduction admission failed peer=%s target=%s code=%s msg=%s",
                               peer.id, target, first.get("code"), first.get("msg"))
                if isinstance(body, dict):
                    body = dict(body)
                    body["_symIntroductionFailure"] = {
                        "code": first.get("code", "SYM_INTRODUCTION_REJECTED"),
                        "msg": first.get("msg", "introduction admission failed"),
                    }
        return status, body
