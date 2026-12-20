"""Governed hook-side entity operations (SYM-01).

For trusted Python hooks the server injects one global object:

    entity.get(target_id)
    entity.patch(target_id, patch_document)
    entity.invoke(target_id, hook_name, params={})
    entity.introduce(entity_id, authority_id)

Each call is an ordinary governed operation: it resolves the target (local or remote),
checks the caller's authority and returns the same result as the corresponding HTTP
operation.  The hook cannot choose its own principal or supply an endpoint.

Success returns the operation's result body (the public projection for get/patch, the
hook's result for invoke).  Failure raises EntityError, never a successful null.
"""
from __future__ import annotations

from .context import get_context
from .errors import SymError


class EntityError(Exception):
    """A governed operation failed.  `status` and `body` match the HTTP answer."""

    def __init__(self, status: int, body):
        self.status = int(status)
        self.body = body
        if isinstance(body, dict):
            self.msg = str(body.get("msg") or "")
            self.code = body.get("code")
        else:
            self.msg = str(body)
            self.code = None
        label = str(self.status) + (" [" + self.code + "]" if self.code else "")
        super().__init__("EntityError %s: %s" % (label, self.msg or body))

    def __repr__(self):
        return "EntityError(%d, %r)" % (self.status, self.body)


class EntityHelper:
    def __init__(self, dispatcher=None):
        self._dispatcher = dispatcher

    def bind(self, dispatcher):
        self._dispatcher = dispatcher

    def _ctx(self):
        ctx = get_context()
        if ctx is None or not ctx.hook:
            raise RuntimeError("entity operations are only available inside a trusted hook execution")
        if self._dispatcher is None:
            raise RuntimeError("entity operations are not configured")
        return ctx

    def _call(self, status, body):
        if 200 <= int(status) < 300:
            return body
        raise EntityError(status, body)

    def get(self, target_id):
        ctx = self._ctx()
        try:
            status, body = self._dispatcher.dispatch_get(target_id, ctx)
        except SymError as exc:
            raise EntityError(exc.status, exc.body())
        return self._call(status, body)

    def patch(self, target_id, patch_document):
        ctx = self._ctx()
        try:
            status, body = self._dispatcher.dispatch_patch(target_id, patch_document, ctx)
        except SymError as exc:
            raise EntityError(exc.status, exc.body())
        return self._call(status, body)

    def invoke(self, target_id, hook_name, params=None):
        ctx = self._ctx()
        if params is None:
            params = {}
        try:
            status, body = self._dispatcher.dispatch_invoke(target_id, hook_name, params, ctx)
        except SymError as exc:
            raise EntityError(exc.status, exc.body())
        return self._call(status, body)

    def introduce(self, entity_id, authority_id):
        """Verify an entity reference at its authority and admit the route (SYM-02 R2)."""
        ctx = self._ctx()
        try:
            return self._dispatcher.dispatch_introduce(entity_id, authority_id, ctx)
        except SymError as exc:
            raise EntityError(exc.status, exc.body())
