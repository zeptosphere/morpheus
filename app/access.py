"""Identity and per-object access rules.

Reads are public by default. A write always needs the configured credential; an
access rule can further restrict *who* may read or write a named object.

An object may carry

    "_private": {"acl": {"read": ["alice"], "write": ["alice"]}}

The identity of the caller is taken from `X-Actor` in dev mode (asserted, not
verified — it is a development header) and from the token subject when Auth0 is
configured. An object without an `acl` block behaves exactly as before.
"""

RESTRICTED = "restricted"


def actor_of(request, auth_mode="dev", claims=None):
    """The caller's identity, or None when anonymous."""
    if claims and claims.get("sub"):
        return claims["sub"]
    return (request.headers.get("X-Actor") or "").strip() or None


def _acl(obj):
    acl = (obj.get("_private") or {}).get("acl")
    return acl if isinstance(acl, dict) else None


def check_read(obj, actor):
    """Return (status, message) when the read must be refused, else None."""
    acl = _acl(obj)
    if not acl:
        return None
    allowed = acl.get("read")
    if not allowed:
        return None
    if not actor:
        return (401, "object is restricted: an identity is required (X-Actor)")
    if actor not in allowed:
        return (403, "object is restricted: %s may not read %s" % (actor, obj.get("@id")))
    return None


def check_write(obj, actor):
    """Return (status, message) when the write must be refused, else None."""
    acl = _acl(obj)
    if not acl:
        return None
    allowed = acl.get("write")
    if not allowed:
        return None
    if not actor:
        return (401, "object is restricted: an identity is required (X-Actor)")
    if actor not in allowed:
        return (403, "object is restricted: %s may not write %s" % (actor, obj.get("@id")))
    return None


def visible(obj, actor):
    """True when `actor` may see this object at all — used by the collection."""
    return check_read(obj, actor) is None


def private_authority(obj, actor):
    """True when `actor` is explicitly granted private authority over this object.

    The object declares it in `_private.acl.private` (a list of principals, like read and
    write).  A peer principal or a hook principal is not private by virtue of being able
    to write public content; private state, ACLs and executable hooks need this grant.
    """
    acl = _acl(obj) or {}
    allowed = acl.get("private")
    return bool(actor and isinstance(allowed, list) and actor in allowed)
