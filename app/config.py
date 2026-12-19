"""Configuration for the consolidated Morpheus server.

Defaults are chosen so that `python server.py` works with no database, no identity
provider and no network. Everything else is opt-in through config.json or environment.
"""
import json
import os
from dataclasses import dataclass, field, asdict
from typing import List


@dataclass
class Config:
    # --- storage
    storage_backend: str = "file"          # "file" | "mongo"
    storage_path: str = "./data"           # used by the file backend
    mongo_uri: str = ""                    # used by the mongo backend
    mongo_db: str = "morpheus_db"

    # --- validation
    schema_path: str = "./schemas"         # one <type>.json per object type; optional
    strict_schemas: bool = False           # False: unknown @type falls back to the base schema
                                           # True : unknown @type is rejected

    # --- auth
    auth_mode: str = "auto"                # "auto" | "dev" | "auth0"
    dev_api_key: str = "dev-key-123"
    auth0_domain: str = ""
    auth0_audience: str = ""
    # The model a hook may call, and the ceiling on what one call may cost. The key
    # stays here, never in an object.
    llm_base_url: str = "https://api.deepseek.com"
    llm_model: str = "deepseek-chat"
    llm_models: str = "deepseek-chat,deepseek-flash"          # comma separated allowlist
    llm_api_key: str = ""
    llm_max_tokens: int = 700
    search_count: int = 8
    fetch_max_chars: int = 12000
    llm_timeout: float = 40.0

    # Read-only mail (IMAP over TLS). Credentials stay in the server config,
    # never in an object, a hook or the browser.
    mail_imap_host: str = "mail.infomaniak.com"
    mail_imap_port: int = 993
    mail_smtp_host: str = "mail.infomaniak.com"
    mail_smtp_port: int = 587
    mail_username: str = ""
    mail_password: str = ""
    mail_timeout: float = 20.0

    # A password turns the whole space into a login: the apps ask for it once and
    # keep a signed cookie for session_days. Empty means no login (development).
    # Static apps served under a path prefix: {"signal": "/path/to/signal"}. They sit
    # behind the same login as everything else, and each keeps its own relative links.
    mounts: dict = field(default_factory=dict)
    # The shell at /shell/ is the owner's tool. With this true it reads objects in full —
    # _private included — through the session rather than through the API key.
    shell_private: bool = False
    auth_password: str = ""
    session_secret: str = ""               # blank: created once beside the data
    session_days: int = 30

    # --- hooks
    hook_timeout: int = 2000               # milliseconds (JS subprocess; informative for python)
    max_hook_memory: int = 10 * 1024 * 1024

    # --- server
    cors_enabled: bool = True
    debug: bool = False
    start_background: bool = True          # False in tests: no scheduler or event threads
    public_prefixes: List[str] = field(default_factory=lambda: ["urn:dev:sodea", "urn:dev:demo"])

    # --- SYM-01 experimental multi-server layer; disabled unless sym.enabled is true
    sym: dict = field(default_factory=dict)

    # --- GRAPHE-01 experimental structured behaviour; disabled unless graphe.enabled is true
    # Independent of sym.enabled: single-server Graphe experiments work with SYM off.
    graphe: dict = field(default_factory=dict)

    # --- OBSERVATION-01 experimental entity observation and statistics; disabled unless
    # observation.enabled is true. Existing servers keep it off until the operator enables it.
    observation: dict = field(default_factory=dict)

    # ------------------------------------------------------------------ loading
    @classmethod
    def load(cls, path: str = None) -> "Config":
        cfg = cls()
        if path:
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)          # a JSON file must be JSON
            for key, val in data.items():
                if hasattr(cfg, key):
                    setattr(cfg, key, val)
                else:
                    raise ValueError(f"Unknown configuration key: {key}")
        cfg._apply_env()
        return cfg

    def _apply_env(self):
        env = os.environ
        if env.get("MONGO_URI"):
            self.mongo_uri = env["MONGO_URI"]
            if self.storage_backend == "file" and env.get("MORPHEUS_STORAGE") is None:
                self.storage_backend = "mongo"
        if env.get("MORPHEUS_STORAGE"):
            self.storage_backend = env["MORPHEUS_STORAGE"]
        if env.get("MORPHEUS_DEV_KEY"):
            self.dev_api_key = env["MORPHEUS_DEV_KEY"]
        if env.get("AUTH0_DOMAIN"):
            self.auth0_domain = env["AUTH0_DOMAIN"]
        if env.get("AUTH0_AUDIENCE"):
            self.auth0_audience = env["AUTH0_AUDIENCE"]

    # ------------------------------------------------------------------ helpers
    def resolved_auth_mode(self) -> str:
        if self.auth_mode == "auto":
            return "auth0" if self.auth0_domain else "dev"
        return self.auth_mode

    def as_dict(self) -> dict:
        d = asdict(self)
        d["dev_api_key"] = "***" if d.get("dev_api_key") else ""
        d["mongo_uri"] = "***" if d.get("mongo_uri") else ""
        return d
