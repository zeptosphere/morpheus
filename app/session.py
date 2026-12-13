"""A small signed-cookie session, so the apps can ask who you are.

No dependency beyond the standard library: the cookie is `payload.signature`, the
signature being an HMAC over the payload with a secret that lives beside the data.
The payload carries the expiry, so a stolen cookie dies on its own.
"""
import base64
import hashlib
import hmac
import time

COOKIE = "morpheus_session"
DEFAULT_DAYS = 30


def _secret(config):
    """The signing secret: from config, or a file created once beside the store."""
    configured = getattr(config, "session_secret", "") or ""
    if configured:
        return configured.encode()
    path = "%s/.session_secret" % getattr(config, "storage_path", ".")
    try:
        with open(path, "rb") as fh:
            return fh.read().strip()
    except OSError:
        secret = base64.urlsafe_b64encode(hashlib.sha256(str(time.time()).encode()).digest() * 2)
        try:
            with open(path, "wb") as fh:
                fh.write(secret)
            import os
            os.chmod(path, 0o600)
        except OSError:
            pass
        return secret


def _mac(secret, payload):
    return base64.urlsafe_b64encode(hmac.new(secret, payload.encode(), hashlib.sha256).digest()).decode().rstrip("=")


def make(config, user="owner", days=None):
    days = DEFAULT_DAYS if days is None else days
    expires = int(time.time()) + int(days * 86400)
    payload = "%s:%d" % (user, expires)
    token = "%s.%s" % (payload, _mac(_secret(config), payload))
    return token, expires


def valid(config, token, user="owner"):
    if not token or "." not in token:
        return False
    payload, signature = token.rsplit(".", 1)
    if not hmac.compare_digest(signature, _mac(_secret(config), payload)):
        return False
    claimed_user, _, expires = payload.partition(":")
    try:
        if int(expires) < time.time():
            return False
    except ValueError:
        return False
    return claimed_user == user


def password_matches(config, supplied):
    expected = getattr(config, "auth_password", "") or ""
    if not expected:
        return False
    return hmac.compare_digest(str(supplied or ""), str(expected))
