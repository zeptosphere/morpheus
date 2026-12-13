"""Authentication.

Two modes, chosen by config:
  dev    - a shared API key in the X-API-Key header (default when no Auth0 domain is set)
  auth0  - a bearer JWT verified against the tenant's JWKS

The same decorator protects every write path, including /events.
"""
import logging
from functools import wraps

from flask import request, jsonify

logger = logging.getLogger(__name__)


def build_auth(config):
    """Return (decorator, mode)."""
    mode = config.resolved_auth_mode()
    if mode == "auth0":
        return _auth0_decorator(config), "auth0"
    return _dev_decorator(config), "dev"


def _dev_decorator(config):
    def decorator(f):
        @wraps(f)
        def wrapper(*args, **kwargs):
            supplied = request.headers.get("X-API-Key", "")
            if not supplied:
                header = request.headers.get("Authorization", "")
                if header.startswith("Bearer "):
                    supplied = header.split(" ", 1)[1]
            if not supplied or supplied != config.dev_api_key:
                return jsonify({"msg": "Missing or invalid credential (X-API-Key or Bearer dev key)"}), 401
            return f(*args, **kwargs)
        return wrapper
    return decorator


def _auth0_decorator(config):
    from jose import jwt
    import requests

    jwks_url = "https://%s/.well-known/jwks.json" % config.auth0_domain
    cache = {"keys": None}

    def keys():
        if cache["keys"] is None:
            resp = requests.get(jwks_url, timeout=5)
            resp.raise_for_status()
            cache["keys"] = resp.json().get("keys", [])
        return cache["keys"]

    def decorator(f):
        @wraps(f)
        def wrapper(*args, **kwargs):
            header = request.headers.get("Authorization", "")
            if not header.startswith("Bearer "):
                return jsonify({"msg": "Missing bearer token"}), 401
            token = header.split(" ", 1)[1]
            try:
                header_data = jwt.get_unverified_header(token)
                key = next((k for k in keys() if k.get("kid") == header_data.get("kid")), None)
                if not key:
                    return jsonify({"msg": "No matching signing key"}), 401
                jwt.decode(token, key, algorithms=["RS256"],
                           audience=config.auth0_audience,
                           issuer="https://%s/" % config.auth0_domain)
            except Exception as exc:
                logger.warning("JWT verification failed: %s", exc)
                return jsonify({"msg": "Invalid token"}), 401
            return f(*args, **kwargs)
        return wrapper
    return decorator
