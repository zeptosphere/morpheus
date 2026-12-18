"""Errors for SYM configuration, policy and transport."""
from __future__ import annotations
from typing import Optional


class SymConfigError(ValueError):
    """The SYM configuration is invalid; the server should refuse to start."""


class SymError(Exception):
    """A SYM-layer failure with an HTTP status and a safe client message."""

    def __init__(self, status: int, code: str, msg: str, effect: Optional[str] = None):
        super().__init__(msg)
        self.status = int(status)
        self.code = code
        self.msg = msg
        self.effect = effect

    def body(self) -> dict:
        body = {"msg": self.msg, "code": self.code}
        if self.effect:
            body["effect"] = self.effect
        return body
