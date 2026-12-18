"""GRAPHE-01 runtime adapter: binding, resolution, verification stage and delegation.

Morpheus remains the authority for validation, versioning, ACLs, private state and
lifecycle.  This module resolves an operator-approved behaviour entity, validates its
instructions, applies the binding policy, runs the bounded evaluator and delegates
every entity operation through the existing governed dispatcher.
"""
from __future__ import annotations

import copy
import datetime
import logging
import time
from contextvars import ContextVar
from typing import Optional

from ..sym.context import OpContext, bind, new_uuid
from ..sym.errors import SymError
from .errors import GrapheConfigError, GrapheError, operation_error
from .evaluator import Budget, Evaluator
from .grammar import (DEFAULT_LIMITS, check_json_value, json_size, pinned_copy,
                      validate_behaviour_payload)
from .policy import (check_operation, check_patch_document, check_query, find_binding,
                     is_exact_id, validate_binding, validate_create_payload)

logger = logging.getLogger("morpheus.graphe")

CONFIG_KEYS = {"enabled", "principal", "bindings"} | set(DEFAULT_LIMITS)
_current_budget: ContextVar[Optional[Budget]] = ContextVar("morpheus_graphe_budget", default=None)


class UnsignedOperatorApprovedVerifier:
    """The only verification stage in GRAPHE-01: explicit operator approval, unsigned.

    This is an interface, not cryptography.  A later implementation may add
    signatures or certificates behind the same `verify` method; GRAPHE-01 never
    represents its behaviour as cryptographically verified.
    """

    def verify(self, behaviour, binding, ctx):
        return {
            "approved": True,
            "mode": "operator-approved",
            "signature": "unsigned",
            "cryptographic": False,
        }


def _config_int(raw, key, minimum=1):
    value = raw.get(key, DEFAULT_LIMITS[key])
    if not isinstance(value, int) or isinstance(value, bool) or value < minimum:
        raise GrapheConfigError("graphe.%s must be an integer >= %d" % (key, minimum))
    return value


class GrapheRuntime:
    def __init__(self, config=None, storage=None, sym=None):
        raw = dict(config or {})
        unknown = set(raw) - CONFIG_KEYS
        if unknown:
            raise GrapheConfigError("graphe: unknown configuration key %s" % sorted(unknown)[0])
        if not isinstance(raw.get("enabled", False), bool):
            raise GrapheConfigError("graphe.enabled must be boolean")
        self.enabled = bool(raw.get("enabled", False))
        if self.enabled and not logger.handlers:
            handler = logging.StreamHandler()
            handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
            logger.addHandler(handler)
            logger.setLevel(logging.INFO)
        principal = raw.get("principal", "graphe")
        if not isinstance(principal, str) or not principal or principal in ("operator", "hook"):
            raise GrapheConfigError("graphe.principal must name a restricted principal")
        self.principal = principal
        limits = {}
        for key in ("maxBehaviourBytes", "maxDepth", "maxNodes", "maxLoopItems",
                    "maxOperations", "maxResultBytes", "maxBindings", "maxEventBytes",
                    "maxOperationBytes", "maxValueBytes", "maxQueryResults"):
            limits[key] = _config_int(raw, key)
        timeout = raw.get("timeoutSeconds", DEFAULT_LIMITS["timeoutSeconds"])
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or timeout <= 0:
            raise GrapheConfigError("graphe.timeoutSeconds must be a positive number")
        limits["timeoutSeconds"] = float(timeout)
        self.limits = limits
        raw_bindings = raw.get("bindings", [])
        if not isinstance(raw_bindings, list):
            raise GrapheConfigError("graphe.bindings must be a list")
        self.bindings = [validate_binding(entry, i, self.principal, limits)
                         for i, entry in enumerate(raw_bindings)]
        self.storage = storage
        self.sym = sym
        self.dispatcher = None
        self.verifier = UnsignedOperatorApprovedVerifier()
        self.log = logger

    def bind(self, dispatcher):
        self.dispatcher = dispatcher

    def set_verifier(self, verifier):
        if not hasattr(verifier, "verify"):
            raise GrapheConfigError("verifier must provide verify(behaviour, binding, ctx)")
        self.verifier = verifier

    # ------------------------------------------------------------------ hook entry
    def execute(self, subject_obj, hook_name, descriptor, params, parent, depth):
        started = time.monotonic()
        invocation_start = datetime.datetime.now(datetime.timezone.utc).isoformat(
            timespec="seconds").replace("+00:00", "Z")
        trace_id = parent.trace_id if parent and parent.trace_id else new_uuid()
        ctx = OpContext(
            principal=self.principal,
            actor=self.principal,
            trace_id=trace_id,
            inbound=bool(parent.inbound) if parent else False,
            hook=True,
            depth=depth,
            admin=False,
            source="graphe",
            actor_attribution="runtime-established",
            observation_actor=subject_obj.get("@id") if isinstance(subject_obj, dict) else None,
        )
        stats = {"nodes": 0, "operations": 0, "local_ops": 0, "remote_ops": 0}
        outcome = "ok"
        verification = None
        budget = None
        try:
            result = self._execute(subject_obj, hook_name, descriptor, params, parent, ctx,
                                   stats, trace_id, invocation_start)
            return result
        except GrapheError as exc:
            outcome = exc.code
            raise
        except SymError as exc:
            outcome = exc.code
            raise operation_error(exc.status, exc.body()) from None
        except Exception:
            outcome = "GRAPHE_INVALID"
            self.log.exception("graphe internal error subject=%s hook=%s trace=%s",
                               subject_obj.get("@id") if isinstance(subject_obj, dict) else None,
                               hook_name, trace_id)
            raise GrapheError("GRAPHE_INVALID", "Graphe execution failed") from None
        finally:
            duration_ms = int((time.monotonic() - started) * 1000)
            self.log.info(
                "graphe subject=%s hook=%s behaviour=%s revision=%s principal=%s trace=%s "
                "outcome=%s duration_ms=%d nodes=%d operations=%d local_ops=%d remote_ops=%d "
                "verification=%s",
                subject_obj.get("@id") if isinstance(subject_obj, dict) else None,
                hook_name,
                descriptor.get("behaviour") if isinstance(descriptor, dict) else None,
                descriptor.get("revision") if isinstance(descriptor, dict) else None,
                self.principal, trace_id, outcome, duration_ms,
                stats["nodes"], stats["operations"], stats["local_ops"], stats["remote_ops"],
                stats.get("verification", "none"),
            )

    def _execute(self, subject_obj, hook_name, descriptor, params, parent, ctx, stats, trace_id,
                 invocation_start):
        if not self.enabled:
            raise GrapheError("GRAPHE_DISABLED", "Graphe execution is disabled", status=403)
        if not isinstance(subject_obj, dict) or not isinstance(subject_obj.get("@id"), str):
            raise GrapheError("GRAPHE_INVALID", "subject entity is invalid")
        if not isinstance(descriptor, dict) or descriptor.get("runtime") != "graphe":
            raise GrapheError("GRAPHE_INVALID", "hook descriptor is not a Graphe binding")
        behaviour_id = descriptor.get("behaviour")
        revision = descriptor.get("revision")
        if not is_exact_id(behaviour_id):
            raise GrapheError("GRAPHE_INVALID", "behaviour reference must be an exact entity id",
                              location="hook")
        if not isinstance(revision, int) or isinstance(revision, bool) or revision < 1:
            raise GrapheError("GRAPHE_INVALID", "behaviour revision must be a positive integer",
                              location="hook")
        if not isinstance(params, dict):
            raise GrapheError("GRAPHE_TYPE", "hook params must be a JSON object", location="event")
        try:
            check_json_value(params, self.limits, "event")
            if json_size(params) > self.limits["maxEventBytes"]:
                raise GrapheError("GRAPHE_LIMIT", "event exceeds the accepted size", location="event")
        except GrapheError:
            raise

        binding = find_binding(self.bindings, subject_obj["@id"], hook_name,
                               behaviour_id, revision, self.principal)
        if binding is None:
            raise GrapheError("GRAPHE_FORBIDDEN",
                              "no operator-approved binding for this subject, hook, behaviour and revision",
                              location="hook")

        # Public projection of the subject captured at invocation; never _private.
        public_self = copy.deepcopy({k: v for k, v in subject_obj.items() if k != "_private"})
        check_json_value(public_self, self.limits, "self")
        event = copy.deepcopy(params)
        caller = {
            "principal": parent.principal if parent else self.principal,
            "inbound": bool(parent.inbound) if parent else False,
        }

        with bind(ctx):
            behaviour_body, pinned, _nodes = self._resolve_behaviour(behaviour_id, binding, ctx)
            verification = self.verifier.verify(behaviour_body, binding, ctx)
            if not isinstance(verification, dict) or verification.get("approved") is not True:
                raise GrapheError("GRAPHE_FORBIDDEN", "behaviour is not approved for execution")
            stats["verification"] = verification.get("mode", "unsigned")

            parent_budget = _current_budget.get()
            budget = parent_budget if parent_budget is not None else Budget(self.limits)
            stats["budget"] = budget
            token = _current_budget.set(budget)
            session = _Session(self, binding, ctx, public_self, event, caller, budget,
                               invocation_start=invocation_start)
            try:
                evaluator = Evaluator(session, pinned["instructions"])
                result = evaluator.run()
            finally:
                _current_budget.reset(token)
                stats["nodes"] = budget.nodes
                stats["operations"] = budget.operations
                stats["local_ops"] = budget.local_ops
                stats["remote_ops"] = budget.remote_ops
            if result is not None:
                session.check_result(result, "return")
            return result

    def _resolve_behaviour(self, behaviour_id, binding, ctx):
        """Resolve one exact local behaviour through the ordinary governed read path."""
        if self.dispatcher is None or self.storage is None:
            raise GrapheError("GRAPHE_INVALID", "Graphe dispatcher is not configured")
        local = self.storage.load(behaviour_id)
        routed = bool(self.sym is not None and self.sym.enabled and self.sym.authority_of(behaviour_id))
        if routed:
            if local is not None:
                raise GrapheError("GRAPHE_UNSUPPORTED",
                                  "behaviour entity exists locally and is also routed to a peer",
                                  status=409)
            raise GrapheError("GRAPHE_UNSUPPORTED",
                              "remote behaviour references are not supported in GRAPHE-01",
                              status=400)
        if local is None:
            raise GrapheError("GRAPHE_FORBIDDEN", "behaviour entity is not available locally",
                              status=403)
        internal_ctx = OpContext(
            principal=ctx.principal,
            actor=ctx.actor,
            trace_id=ctx.trace_id,
            inbound=ctx.inbound,
            hook=True,
            depth=ctx.depth,
            admin=False,
            source="internal",
            actor_attribution="runtime-established",
            observation_actor="internal",
        )
        try:
            status, body = self.dispatcher.dispatch_get(behaviour_id, internal_ctx)
        except SymError as exc:
            raise operation_error(exc.status, exc.body(), "hook") from None
        if status != 200:
            if status in (401, 403):
                raise GrapheError("GRAPHE_FORBIDDEN", "behaviour read is not permitted",
                                  status=status)
            raise operation_error(status, body, "hook")
        if not isinstance(body, dict):
            raise GrapheError("GRAPHE_INVALID", "behaviour read returned an invalid entity")
        actual = body.get("version")
        if not isinstance(actual, int) or isinstance(actual, bool) or actual != binding["revision"]:
            raise GrapheError("GRAPHE_BEHAVIOUR_REVISION",
                              "behaviour revision does not match the approved revision",
                              status=409)
        payload = body.get("graphe")
        if not isinstance(payload, dict):
            raise GrapheError("GRAPHE_INVALID", "behaviour entity has no graphe payload")
        # Pin one immutable in-memory copy before validating and interpreting it.
        pinned = pinned_copy(payload)
        validate_behaviour_payload(pinned, self.limits)
        return body, pinned, 0


class _Session:
    """Per-execution policy + governed-operation delegation for the evaluator."""

    def __init__(self, runtime, binding, ctx, public_self, event, caller, budget,
                 invocation_start=None):
        self.runtime = runtime
        self.now_iso = invocation_start
        self.limits = runtime.limits
        self.binding = binding
        self.ctx = ctx
        self.budget = budget
        self.public_self = public_self
        self.event = event
        self.caller = caller
        self.binding_view = {
            "principal": binding.get("principal"),
            "operations": list(binding.get("operations") or []),
            "targets": list(binding.get("targets") or []),
            "hooks": list(binding.get("hooks") or []),
            "queryTypes": list(binding.get("queryTypes") or []),
            "revision": binding.get("revision"),
        }

    # ------------------------------------------------------------------ value checks
    def check_value(self, value, location=None, max_bytes=None):
        try:
            size = json_size(value)
        except GrapheError:
            raise
        limit = int(max_bytes if max_bytes is not None else self.limits["maxValueBytes"])
        if size > limit:
            raise GrapheError("GRAPHE_LIMIT", "value exceeds %d bytes" % limit, location=location)
        check_json_value(value, self.limits, location or "value")

    def check_result(self, value, location=None):
        self.check_value(value, location, max_bytes=self.limits["maxResultBytes"])

    # ------------------------------------------------------------------ helper
    def _mark_operation(self, target):
        local = self.runtime.storage.load(target) is not None
        if local:
            self.budget.local_ops += 1
        else:
            self.budget.remote_ops += 1

    def _dispatch_error(self, exc, location):
        return operation_error(exc.status, exc.body(), location)

    def _hook_runtime(self, target, hook, depth=0):
        """Classify the target hook locally when it exists; remote targets are unknown."""
        if depth > 4:
            return "unknown"
        obj = self.runtime.storage.load(target)
        if obj is None:
            return "unknown"
        descriptor = ((obj.get("_private") or {}).get("hooks") or {}).get(hook)
        if not isinstance(descriptor, dict):
            return "unknown"
        if "$ref" in descriptor:
            ref = descriptor.get("$ref")
            if not isinstance(ref, str):
                return "unknown"
            ref_id, _, ref_hook = ref.partition("#")
            return self._hook_runtime(ref_id, ref_hook or hook, depth + 1)
        if descriptor.get("runtime") == "graphe":
            return "graphe"
        if "code" in descriptor:
            return "legacy"
        return "unknown"

    # ------------------------------------------------------------------ operations
    def delegate_get(self, target, location):
        check_operation(self.binding, "get", target=target, location=location)
        self.budget.tick_operation(location)
        self._mark_operation(target)
        try:
            status, body = self.runtime.dispatcher.dispatch_get(target, self.ctx)
        except SymError as exc:
            raise self._dispatch_error(exc, location) from None
        if not (200 <= int(status) < 300):
            raise operation_error(status, body, location)
        self.check_value(body, location, max_bytes=self.limits["maxOperationBytes"])
        return body

    def delegate_patch(self, target, document, location):
        check_operation(self.binding, "patch", target=target, location=location)
        check_patch_document(document, self.binding, location)
        self.check_value(document, location, max_bytes=self.limits["maxOperationBytes"])
        self.budget.tick_operation(location)
        self._mark_operation(target)
        try:
            status, body = self.runtime.dispatcher.dispatch_patch(target, document, self.ctx)
        except SymError as exc:
            raise self._dispatch_error(exc, location) from None
        if not (200 <= int(status) < 300):
            raise operation_error(status, body, location)
        self.check_value(body, location, max_bytes=self.limits["maxOperationBytes"])
        return body

    def delegate_invoke(self, target, hook, params, location):
        check_operation(self.binding, "invoke", target=target, hook=hook, location=location)
        if not isinstance(params, dict):
            raise GrapheError("GRAPHE_TYPE", "invoke params must be a JSON object", location=location)
        self.check_value(params, location, max_bytes=self.limits["maxOperationBytes"])
        if not self.binding.get("allowLegacyHooks"):
            kind = self._hook_runtime(target, hook)
            if kind == "legacy":
                raise GrapheError("GRAPHE_FORBIDDEN",
                                  "legacy raw-code hooks are not permitted for this binding",
                                  location=location)
        self.budget.tick_operation(location)
        self._mark_operation(target)
        try:
            status, body = self.runtime.dispatcher.dispatch_invoke(target, hook, params, self.ctx)
        except SymError as exc:
            raise self._dispatch_error(exc, location) from None
        if not (200 <= int(status) < 300):
            raise operation_error(status, body, location)
        self.check_value(body, location, max_bytes=self.limits["maxOperationBytes"])
        return body

    def delegate_query(self, query_type, location):
        check_query(self.binding, query_type, location=location)
        self.budget.tick_operation(location)
        self.budget.local_ops += 1
        try:
            status, body = self.runtime.dispatcher.dispatch_query(query_type, self.ctx)
        except SymError as exc:
            raise self._dispatch_error(exc, location) from None
        if not (200 <= int(status) < 300):
            raise operation_error(status, body, location)
        items = body.get("@graph") if isinstance(body, dict) else None
        if not isinstance(items, list):
            raise GrapheError("GRAPHE_INVALID", "query returned an invalid collection",
                              location=location)
        self.check_value(items, location, max_bytes=self.limits["maxOperationBytes"])
        return items

    def delegate_create(self, payload, location):
        check_operation(self.binding, "create", location=location)
        create_policy = self.binding.get("create")
        if not isinstance(create_policy, dict):
            raise GrapheError("GRAPHE_FORBIDDEN",
                              "create is not permitted for this binding", location=location)
        cleaned = validate_create_payload(payload, create_policy, self.limits, location)
        self.check_value(cleaned, location, max_bytes=self.limits["maxOperationBytes"])
        self.budget.tick_operation(location)
        self.budget.local_ops += 1
        policy = dict(create_policy)
        policy["principal"] = self.binding["principal"]
        try:
            status, body = self.runtime.dispatcher.dispatch_create(cleaned, policy, self.ctx)
        except SymError as exc:
            raise self._dispatch_error(exc, location) from None
        if not (200 <= int(status) < 300):
            raise operation_error(status, body, location)
        self.check_value(body, location, max_bytes=self.limits["maxOperationBytes"])
        return body
