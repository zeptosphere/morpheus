"""GRAPHE-01 error types.

Structured, safe errors for the experimental Graphe runtime.  Messages never carry
event payloads, variables, instructions, private fields or credentials.
"""
from __future__ import annotations

DEFAULT_STATUS = {
    "GRAPHE_DISABLED": 403,
    "GRAPHE_INVALID": 400,
    "GRAPHE_UNSUPPORTED": 400,
    "GRAPHE_BEHAVIOUR_REVISION": 409,
    "GRAPHE_FORBIDDEN": 403,
    "GRAPHE_TYPE": 400,
    "GRAPHE_MISSING": 400,
    "GRAPHE_LIMIT": 400,
}


class GrapheConfigError(ValueError):
    """The server's graphe configuration is malformed (raised at startup)."""


class GrapheError(Exception):
    def __init__(self, code, msg, status=None, location=None, extra=None):
        self.code = str(code)
        self.msg = str(msg)
        self.status = int(status if status is not None else DEFAULT_STATUS.get(self.code, 400))
        self.location = location
        self.extra = dict(extra or {})
        super().__init__("%s: %s" % (self.code, self.msg))

    def body(self, hook=None, trace_id=None, location=None):
        out = {"msg": self.msg, "code": self.code}
        if hook is not None:
            out["hook"] = hook
        if trace_id:
            out["traceId"] = trace_id
        loc = location if location is not None else self.location
        if loc:
            out["location"] = loc
        for key, value in self.extra.items():
            if key not in ("msg", "code", "hook", "traceId", "location"):
                out[key] = value
        return out


def operation_error(status, body, location=None):
    """Turn an ordinary governed-operation failure into a safe Graphe error.

    The HTTP status is preserved.  A downstream code (for example PATCH or SYM)
    and an effect classification are carried through when present.
    """
    status = int(status)
    if isinstance(body, dict):
        msg = body.get("msg")
        code = body.get("code")
        extra = {}
        for key in ("effect", "details"):
            if key in body:
                extra[key] = body[key]
    else:
        msg = None
        code = None
        extra = {}
    if not isinstance(msg, str) or not msg:
        msg = "governed operation failed with status %d" % status
    if not isinstance(code, str) or not code:
        if status in (401, 403):
            code = "GRAPHE_FORBIDDEN"
        elif status == 404:
            code = "GRAPHE_MISSING"
        else:
            code = "GRAPHE_INVALID"
    return GrapheError(code, msg, status=status, location=location, extra=extra)
