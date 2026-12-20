"""Execution context for governed operations (SYM-01).

An operation carries the authenticated caller principal, the ACL actor, a trace ID and
whether it is being handled as an inbound peer request. A context is bound for the
duration of a client operation, an inbound SYM operation or a hook execution so that
nested governed operations inherit the trace ID and see the correct trusted identity.
"""
from __future__ import annotations

import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class OpContext:
    principal: str = "operator"
    actor: Optional[str] = None
    trace_id: str = ""
    inbound: bool = False
    hook: bool = False
    depth: int = 0
    admin: bool = False
    # OBSERVATION-01: where the operation originated and how its actor was established.
    source: str = "api"
    actor_attribution: Optional[str] = None
    observation_actor: Optional[str] = None
    peer_id: Optional[str] = None
    grant_id: Optional[str] = None
    protocol: str = "sym/1"
    introductions: list = field(default_factory=list)


_current: ContextVar[Optional[OpContext]] = ContextVar("morpheus_op_context", default=None)


def new_uuid() -> str:
    return str(uuid.uuid4())


def get_context() -> Optional[OpContext]:
    return _current.get()


@contextmanager
def bind(ctx: OpContext):
    token = _current.set(ctx)
    try:
        yield ctx
    finally:
        _current.reset(token)


def make_context(principal="operator", actor=None, **kw) -> OpContext:
    return OpContext(
        principal=principal,
        actor=actor,
        trace_id=kw.pop("trace_id", None) or new_uuid(),
        inbound=bool(kw.pop("inbound", False)),
        hook=bool(kw.pop("hook", False)),
        depth=int(kw.pop("depth", 0)),
        admin=bool(kw.pop("admin", False)),
        source=kw.pop("source", "api"),
        actor_attribution=kw.pop("actor_attribution", None),
        observation_actor=kw.pop("observation_actor", None),
        peer_id=kw.pop("peer_id", None),
        grant_id=kw.pop("grant_id", None),
        protocol=kw.pop("protocol", "sym/1"),
    )
