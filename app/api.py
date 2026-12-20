"""The consolidated Morpheus application.

One contract, one storage interface, one authentication decision. Reads are public
within the whitelist; writes need the configured credential.
"""
import datetime
import hashlib
import json
import logging
import os
import re
import threading
import time
import uuid

from functools import wraps
from urllib.parse import quote

from flask import Flask, jsonify, request, Response, redirect, send_file, send_from_directory
from flask_cors import CORS

from .config import Config
from .auth import build_auth
from . import history
from . import session as sessions
from . import access
from .migrations.api import create_migrations_api
from .storage import build_storage
from .validation.schema import SchemaValidator
from .hooks.engine import HookEngine
from .hooks.llm import check_hooks, http_get, make_llm
from .hooks.web import make_fetch, make_search
from .events.engine import EventEngine
from .events.scheduler import Scheduler
from .workqueue import WorkQueue
from .events.api import create_events_api
from .patching import PatchError, apply_json_patch
from .sym import admission as sym_admission
from .sym.dynamic import is_uuid as sym_service_is_uuid
from .sym.context import bind as bind_sym_context, make_context, new_uuid
from .sym.dispatcher import Dispatcher
from .sym.errors import SymConfigError, SymError
from .sym.helper import EntityHelper
from .sym.messenger import MessengerAdapter
from .sym.service import SymService
from .graphe.errors import GrapheConfigError, GrapheError
from .graphe.policy import validate_create_payload
from .graphe.runtime import GrapheRuntime
from .observation.engine import ObservationEngine, normalise_actor
from .observation.overview import build_overview
from .mail.api import create_mail_api
from .horizon.api import create_horizon_api
from .activities.api import create_activities_api

logger = logging.getLogger(__name__)

SERVER_NAME = "Morpheus"
SERVER_VERSION = "1.0.0-consolidated"


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def _public(obj: dict) -> dict:
    return {k: v for k, v in obj.items() if k != "_private"}


def _default_text(obj: dict) -> str:
    """The rendering of an object that carries no to_text hook.

    Small and predictable: what it is, what it is called, and its scalar fields.
    Nested structures are named rather than dumped, so a long object cannot flood
    the pane it is rendered into.
    """
    lines = []
    title = obj.get("title") or obj.get("name")
    if title:
        lines.append(str(title))
    lines.append("%s · %s · version %s" % (obj.get("@type", "Object"), obj.get("@id"), obj.get("version")))
    for key, value in obj.items():
        if key.startswith("@") or key in ("version", "lastModified", "title", "name", "_private"):
            continue
        if isinstance(value, (str, int, float, bool)) or value is None:
            if isinstance(value, str) and len(value) > 400:
                value = value[:400] + "…"
            lines.append("%s: %s" % (key, value))
        elif isinstance(value, list):
            lines.append("%s: %d item(s)" % (key, len(value)))
        elif isinstance(value, dict):
            lines.append("%s: {%s}" % (key, ", ".join(list(value.keys())[:6])))
    return "\n".join(lines)


def _prefix_allowed(oid: str, prefixes) -> bool:
    """A prefix matches only on a separator boundary: urn:dev:sodea must not allow urn:dev:sodeaevil."""
    for p in prefixes:
        if oid == p:
            return True
        if oid.startswith(p) and len(oid) > len(p) and oid[len(p)] in ":/#":
            return True
    return False



# A slug is a name, so it is checked rather than normalised: lower-case ASCII,
# digits, '-' and '_' within segments, joined by single slashes.
SLUG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9_-]*[a-z0-9])?(?:/[a-z0-9](?:[a-z0-9_-]*[a-z0-9])?)*$")


def _check_slug(storage, data, oid):
    """Refuse a slug that is malformed or already spoken for.

    Uniqueness spans both live slugs and the slug aliases of objects that were
    renamed: a name that still resolves must not be handed to someone else.
    """
    slug = data.get("slug")
    if slug is None:
        return None, None
    if not isinstance(slug, str) or not SLUG_RE.match(slug):
        return ({"msg": "Invalid slug: lower-case letters, digits, '-' and '_' in segments "
                        "joined by '/', no empty segment, no leading or trailing '/'",
                 "slug": slug}, 400)
    for other in storage.list():
        if other.get("@id") == oid:
            continue
        private = other.get("_private") or {}
        if other.get("slug") == slug or slug in (private.get("slugAliases") or []):
            return {"msg": "Slug already in use", "slug": slug, "held_by": other["@id"]}, 409
    return None, None


def _resolve(storage, ref: str):
    """Find an object by absolute id, by an alias of one, or by slug path.

    An id contains a colon; a slug path does not (notes/help). Aliases let an old
    id keep working after a space is re-identified, so a reference in someone
    else's note does not die the day the namespace changes.
    """
    if not ref:
        return None
    if ":" in ref:
        obj = storage.load(ref)
        if obj is not None:
            return obj
        for candidate in storage.list():
            aliases = (candidate.get("_private") or {}).get("aliases") or []
            if ref in aliases:
                return candidate
        return None
    for candidate in storage.list():
        if candidate.get("slug") == ref:
            return candidate
    for candidate in storage.list():
        if ref in ((candidate.get("_private") or {}).get("slugAliases") or []):
            return candidate
    return None


def _mount(app, name, root):
    """Serve a static app at /<name>/ without opening a second server.

    Relative links are why this works: the apps refer to `assets/…` and `editions/…`,
    so they resolve under the prefix on their own. `/name` without the trailing slash
    is a 308 to `/name/`, because otherwise a relative link resolves one level too high.
    """
    def view(path=""):
        target = os.path.join(root, path or "index.html")
        if os.path.isdir(target):
            target = os.path.join(target, "index.html")
        if not os.path.isfile(target):
            return jsonify({"msg": "not found", "app": name, "path": path}), 404
        response = send_file(target, conditional=True)
        if target.endswith((".html", ".htm")):
            response.headers["Cache-Control"] = "no-store"
        return response

    view.__name__ = "mounted_%s" % name
    app.add_url_rule("/%s/" % name, "mounted_%s_index" % name, view, defaults={"path": ""})
    app.add_url_rule("/%s/<path:path>" % name, "mounted_%s" % name, view)


def create_app(config: Config = None) -> Flask:
    config = config or Config()
    app = Flask(__name__)
    app.config["MORPHEUS"] = config

    if config.cors_enabled:
        CORS(app, resources={r"/*": {"origins": "*"}})

    storage = build_storage(config)
    validator = SchemaValidator(config.schema_path, strict=config.strict_schemas)
    auth, auth_mode = build_auth(config)
    sym = SymService(getattr(config, "sym", None) or {},
                     state_path=os.path.join(config.storage_path, "sym-02.db"),
                     storage=storage)
    if sym.enabled:
        for _peer in sym.peers.values():
            if config.dev_api_key and config.dev_api_key in (_peer.inbound_secret, _peer.outbound_secret):
                raise SymConfigError("peer secrets must not reuse the developer API key")
    graphe_runtime = GrapheRuntime(getattr(config, "graphe", None) or {}, storage=storage, sym=sym)
    observation = ObservationEngine(getattr(config, "observation", None) or {}, storage=storage,
                                    start_background=config.start_background)
    app.extensions["observation"] = observation
    write_lock = threading.RLock()
    messenger_adapter = MessengerAdapter(sym, storage, write_lock=write_lock, validator=validator)

    entity_helper = EntityHelper()
    event_engine = EventEngine(storage, hook_engine=None, observer=observation)
    llm_for_apps = make_llm(config)
    hook_engine = HookEngine(
        timeout_ms=config.hook_timeout,
        max_memory=config.max_hook_memory,
        injected_globals={
            "json": json,
            "publish": event_engine.publish,
            "logger": logger,
            "datetime_now": datetime.datetime.now,
            "http_get": http_get,
            "llm": llm_for_apps,
            "search": make_search(config),
            "fetch_page": make_fetch(config),
            "entity": entity_helper,
        },
        hook_principal=sym.hook_principal,
        max_hook_depth=sym.max_hook_depth,
        graphe_runtime=graphe_runtime,
        observer=observation,
    )
    event_engine.hook_engine = hook_engine
    scheduler = Scheduler(storage, hook_engine, event_engine)
    work_queue = WorkQueue(storage, hook_engine)
    event_engine.start()
    if config.start_background:
        work_queue.start()
        scheduler.start()

    def _request_context():
        # A local client authenticated by the dev key or owner session is the space's
        # administrator and may change private state; X-Actor alone is only an ACL actor.
        # OBSERVATION-01 keeps a separate, bounded observation actor: X-Actor is declared,
        # informational, and never used for authority.
        obs_actor = normalise_actor(request.headers.get("X-Actor"))
        return make_context(principal="operator", actor=access.actor_of(request, auth_mode),
                            admin=bool(_session_ok() or _authorised()),
                            source="api", observation_actor=obs_actor,
                            actor_attribution="declared" if obs_actor else "unknown")

    def _local_get(obj, ctx):
        refusal = access.check_read(obj, ctx.actor)
        if refusal:
            observation.record_operation("read", obj["@id"], ctx, success=False, entity=obj)
            return refusal[0], {"msg": refusal[1], "@id": obj["@id"]}
        observation.record_operation("read", obj["@id"], ctx, success=True, entity=obj)
        return 200, _public(obj)

    def _local_patch(oid, patch_document, ctx):
        actor = ctx.actor
        with write_lock:
            existing = storage.load(oid)
            if existing is None:
                return 404, {"msg": "Not Found", "@id": oid}
            refusal = access.check_write(existing, actor)
            if refusal:
                observation.record_operation("update", oid, ctx, success=False, entity=existing)
                return refusal[0], {"msg": refusal[1], "@id": oid}
            allow_private = bool(ctx.admin or access.private_authority(existing, actor))
            try:
                working, mutated = apply_json_patch(existing, patch_document,
                                                    allow_private=allow_private)
            except PatchError as exc:
                observation.record_operation("update", oid, ctx, success=False, entity=existing)
                return exc.status, exc.body()
            if not mutated:
                observation.record_operation("update", oid, ctx, success=True,
                                             old=existing, new=existing, entity=existing)
                return 200, _public(existing)
            if working.get("@id") != oid:
                observation.record_operation("update", oid, ctx, success=False, entity=existing)
                return 403, {"msg": "identity is controlled by the server", "code": "PATCH_PROTECTED"}
            problem = check_hooks(working)
            if problem:
                observation.record_operation("update", oid, ctx, success=False, entity=existing)
                return 422, problem
            problem, code = _check_slug(storage, working, oid)
            if problem:
                observation.record_operation("update", oid, ctx, success=False, entity=existing)
                return code, problem
            try:
                validator.validate(working)
            except Exception as exc:
                observation.record_operation("update", oid, ctx, success=False, entity=existing)
                return 422, {"msg": "Invalid object: %s" % exc}
            working["version"] = int(existing.get("version") or 0) + 1
            working["lastModified"] = _now()
            storage.save(working)
            observation.record_operation("update", oid, ctx, success=True,
                                         old=existing, new=working, entity=working)
        hooks = (working.get("_private") or {}).get("hooks", {}) or {}
        if "onUpdate" in hooks:
            try:
                hook_engine.execute_hook(working, "onUpdate", {}, storage.save, storage.load, storage.delete)
            except Exception as exc:
                logger.warning("onUpdate hook for %s failed: %s", oid, exc)
        return 200, _public(working)

    def _local_invoke(obj, hook, params, ctx):
        refusal = access.check_write(obj, ctx.actor)
        if refusal:
            observation.record_operation("invoke", obj["@id"], ctx, success=False, entity=obj)
            return refusal[0], {"msg": refusal[1], "@id": obj["@id"]}
        if messenger_adapter.is_room_hook(obj, hook):
            return messenger_adapter.invoke(obj, hook, params, ctx)
        try:
            result = hook_engine.execute_hook(obj, hook, params,
                                              storage.save, storage.load, storage.delete)
        except GrapheError as exc:
            return exc.status, exc.body(hook=hook, trace_id=ctx.trace_id)
        except Exception as exc:
            return 400, {"msg": str(exc), "hook": hook}
        return 200, (result if result is not None else {"status": "ok"})

    def _local_create(payload, policy, ctx):
        """Governed local-only creation for GRAPHE-01 (server assigns identity and ACL)."""
        if not isinstance(policy, dict) or ctx.principal != policy.get("principal") \
                or ctx.principal in ("operator", "hook") or ctx.admin:
            return 403, {"msg": "governed create requires the restricted execution principal",
                         "code": "GRAPHE_FORBIDDEN"}
        try:
            cleaned = validate_create_payload(payload, policy, graphe_runtime.limits, "create")
        except GrapheError as exc:
            return exc.status, exc.body()
        with write_lock:
            oid = None
            for _ in range(5):
                candidate = "urn:uuid:%s" % uuid.uuid4()
                if storage.load(candidate) is None and not (sym.enabled and sym.authority_of(candidate)):
                    oid = candidate
                    break
            if oid is None:
                return 409, {"msg": "could not allocate an unambiguous canonical id",
                             "code": "GRAPHE_LIMIT"}
            obj = {
                "@context": policy.get("context") or "urn:graphe:0.1",
                "@type": policy["type"],
                "@id": oid,
                "version": 1,
                "lastModified": _now(),
            }
            obj.update(cleaned)
            acl = policy.get("acl") or {}
            acl = {key: list(acl[key]) for key in ("read", "write", "private") if key in acl}
            if acl:
                obj["_private"] = {"acl": acl}
            try:
                validator.validate(obj)
            except Exception as exc:
                return 400, {"msg": "Invalid created object: %s" % exc, "code": "GRAPHE_INVALID"}
            if storage.load(oid) is not None or (sym.enabled and sym.authority_of(oid)):
                return 409, {"msg": "created id collided", "code": "GRAPHE_LIMIT"}
            storage.save(obj)
            observation.record_operation("create", oid, ctx, success=True, new=obj, entity=obj)
        return 201, _public(obj)

    def _local_query(query_type, ctx):
        """Local collection discovery for Graphe query (same rules as GET /objects)."""
        try:
            limit = int(graphe_runtime.limits.get("maxQueryResults", 100))
        except Exception:
            limit = 100
        objs = storage.list({"@type": query_type} if query_type else None)
        visible = [_public(o) for o in objs if access.visible(o, ctx.actor)]
        actor_id = ctx.observation_actor if getattr(ctx, "observation_actor", None) is not None else ctx.actor
        observation.record_query(actor_id, ctx)
        return 200, {"@graph": visible[:limit]}

    dispatcher = Dispatcher(sym, storage, lambda ref: _resolve(storage, ref),
                            _local_get, _local_patch, _local_invoke,
                            local_create=_local_create, local_query=_local_query,
                            observation=observation)
    entity_helper.bind(dispatcher)
    graphe_runtime.bind(dispatcher)

    def _session_ok():
        return sessions.valid(config, request.cookies.get(sessions.COOKIE), "owner")

    PASSWORD = (getattr(config, "auth_password", "") or "").strip()
    OPEN_PATHS = ("/login", "/logout", "/health/live", "/health/ready", "/favicon.ico",
                  "/mail/manifest.webmanifest", "/mail/apple-touch-icon.png",
                  "/mail/icon-192.png", "/mail/icon-512.png")

    def _authorised():
        """Run the write-path credential check without calling the handler.

        The full view of an object carries _private — hooks, subscriptions, the
        ownership record — so it needs the same credential as a write.

        One exception, and it is a deployment's own declaration: with `shell_private: true`
        the space is single-user (the Quickstart, the owner's machine), and the interfaces
        served from it — the shell, the object editor — read the operator view without a
        credential entering the page. The flag is false by default and stated in the config.
        """
        if bool(getattr(config, "shell_private", False)):
            return True
        if _session_ok():
            return True
        @auth
        def _ok():
            return None
        return _ok() is None

    def writes(f):
        """A write path accepts a signed-in session as well as the API key."""
        @wraps(f)
        def wrapper(*args, **kwargs):
            if _session_ok():
                return f(*args, **kwargs)
            return auth(f)(*args, **kwargs)
        return wrapper

    # ---------------------------------------------------------------- the login
    LOGIN_HTML = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="theme-color" content="#f4f1ea"><title>Sign in</title><style>
:root{--paper:#f4f1ea;--ink:#1c1a17;--soft:#5b564d;--rule:#cdc6b8;--copper:#9a5b28;
--mono:ui-monospace,"SF Mono",Menlo,monospace}
*{box-sizing:border-box}body{margin:0;min-height:100svh;display:flex;align-items:center;
justify-content:center;background:var(--paper);color:var(--ink);padding:22px;
font-family:"Iowan Old Style","Palatino Linotype",Palatino,Georgia,serif}
form{width:100%;max-width:22rem}
p.label{font-family:var(--mono);font-size:.7rem;letter-spacing:.18em;text-transform:uppercase;
color:var(--copper);margin:0 0 14px}
h1{font-size:1.5rem;margin:0 0 18px;font-weight:600}
input{width:100%;background:#fff;border:1px solid var(--rule);border-radius:8px;padding:12px;
font:inherit;font-size:1rem;color:var(--ink)}
input:focus{outline:2px solid var(--copper);outline-offset:1px}
button{margin-top:14px;width:100%;padding:11px 16px;border-radius:999px;border:1px solid var(--ink);
background:var(--ink);color:var(--paper);font-family:var(--mono);font-size:.72rem;
letter-spacing:.12em;text-transform:uppercase;cursor:pointer}
p.err{font-family:var(--mono);font-size:.72rem;color:#8c2f2a;min-height:1.2em;margin:12px 0 0}
p.hint{font-size:.8rem;color:var(--soft);margin:14px 0 0}
</style></head><body><form method="post" action="/login{{nextq}}">
<p class="label">Object space</p><h1>Sign in</h1>
<input type="password" name="password" autocomplete="current-password" autofocus placeholder="Password">
<button type="submit">enter</button><p class="err">{{error}}</p>
<p class="hint">The password is in the server's config, under auth_password.</p>
</form></body></html>"""

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if not PASSWORD:
            return redirect("/notes/")
        nxt = request.args.get("next", "") or ""
        error = ""
        if request.method == "POST":
            if sessions.password_matches(config, request.form.get("password", "")):
                days = int(getattr(config, "session_days", 30) or 30)
                token, _ = sessions.make(config, "owner", days)
                resp = redirect(nxt if nxt.startswith("/") else "/notes/")
                resp.set_cookie(sessions.COOKIE, token, max_age=days * 86400, httponly=True,
                                samesite="Lax",
                                secure=request.is_secure or request.headers.get("X-Forwarded-Proto") == "https")
                return resp
            error = "That is not the password."
        page = (LOGIN_HTML.replace("{{error}}", error)
                .replace("{{nextq}}", "?next=" + quote(nxt, safe="/") if nxt else ""))
        return Response(page, mimetype="text/html")

    @app.route("/logout")
    def logout():
        resp = redirect("/login")
        resp.delete_cookie(sessions.COOKIE)
        return resp

    @app.before_request
    def _require_login():
        """With a password set, every path needs a session or the API key."""
        if not PASSWORD:
            return None
        path = request.path
        if path in ("/sym/v1/operations", "/sym/v2/operations", "/sym/v2/introductions",
                        "/sym/v2/verify"):
            return None
        if path in OPEN_PATHS or path.startswith("/static/"):
            return None
        if _session_ok() or _authorised():
            return None
        if request.method == "GET" and request.accept_mimetypes.accept_html:
            return redirect("/login?next=" + quote(path, safe="/"))
        return jsonify({"msg": "authentication required", "login": "/login"}), 401

    @app.before_request
    def _require_observation_actor():
        """OBSERVATION-01: when configured, external API requests must declare X-Actor."""
        if not (observation.enabled and observation.config["requireActor"]):
            return None
        path = request.path
        if path in OPEN_PATHS or path.startswith("/static/") or path in (
                "/sym/v1/operations", "/sym/v2/operations", "/sym/v2/introductions",
                "/sym/v2/verify"):
            return None
        if normalise_actor(request.headers.get("X-Actor")):
            return None
        return jsonify({"msg": "X-Actor header is required by observation.requireActor",
                        "code": "OBSERVATION_ACTOR_REQUIRED"}), 400

    # ---------------------------------------------------------------- Graphe approvals
    def _graphe_admin_ok():
        return _session_ok() or _authorised()

    @app.route("/graphe/admin/revisions", methods=["GET"])
    def graphe_admin_revisions():
        if not _graphe_admin_ok():
            return jsonify({"msg": "authentication required"}), 401
        rows = []
        for binding in graphe_runtime.bindings:
            behaviour = storage.load(binding["behaviour"])
            subject = storage.load(binding["subject"])
            desc = None
            if isinstance(subject, dict):
                desc = ((subject.get("_private") or {}).get("hooks") or {}).get(binding["hook"])
            rows.append({
                "subject": binding["subject"],
                "subject_name": subject.get("name") if isinstance(subject, dict) else None,
                "hook": binding["hook"],
                "behaviour": binding["behaviour"],
                "behaviour_name": behaviour.get("name") if isinstance(behaviour, dict) else None,
                "approved_revision": binding["revision"],
                "behaviour_version": behaviour.get("version") if isinstance(behaviour, dict) else None,
                "descriptor_revision": desc.get("revision") if isinstance(desc, dict) else None,
                "descriptor_behaviour": desc.get("behaviour") if isinstance(desc, dict) else None,
                "descriptor_runtime": desc.get("runtime") if isinstance(desc, dict) else None,
            })
        return jsonify({"bindings": rows})

    @app.route("/graphe/admin/approve", methods=["POST"])
    @writes
    def graphe_admin_approve():
        data = request.get_json(silent=True) or {}
        subject = data.get("subject")
        hook = data.get("hook")
        behaviour = data.get("behaviour")
        revision = data.get("revision")
        if (not isinstance(subject, str) or not isinstance(hook, str)
                or not isinstance(behaviour, str) or not isinstance(revision, int)
                or isinstance(revision, bool) or revision < 1):
            return jsonify({"msg": "subject, hook, behaviour and a positive revision are required"}), 400
        binding = None
        for candidate in graphe_runtime.bindings:
            if (candidate["subject"] == subject and candidate["hook"] == hook
                    and candidate["behaviour"] == behaviour):
                binding = candidate
                break
        if binding is None:
            return jsonify({"msg": "no configured Graphe binding for that subject, hook and behaviour"}), 404
        behaviour_obj = storage.load(behaviour)
        if not isinstance(behaviour_obj, dict):
            return jsonify({"msg": "behaviour entity is not available locally"}), 404
        actual = behaviour_obj.get("version")
        if not isinstance(actual, int) or isinstance(actual, bool) or actual != revision:
            return jsonify({"msg": "behaviour version does not match the requested revision",
                            "code": "GRAPHE_BEHAVIOUR_REVISION",
                            "behaviour_version": actual}), 409
        subject_obj = storage.load(subject)
        if not isinstance(subject_obj, dict):
            return jsonify({"msg": "subject entity is not available locally"}), 404
        hooks = ((subject_obj.get("_private") or {}).get("hooks") or {})
        desc = hooks.get(hook)
        if (not isinstance(desc, dict) or desc.get("runtime") != "graphe"
                or desc.get("behaviour") != behaviour):
            return jsonify({"msg": "subject hook descriptor does not reference this behaviour",
                            "code": "GRAPHE_FORBIDDEN"}), 409
        descriptor_updated = False
        if desc.get("revision") != revision:
            desc["revision"] = revision
            subject_obj["version"] = int(subject_obj.get("version", 1)) + 1
            subject_obj["lastModified"] = _now()
            problem = check_hooks(subject_obj)
            if problem:
                return jsonify({"msg": problem.get("msg", "hook check failed"), "hook": hook}), 422
            try:
                validator.validate(subject_obj)
            except Exception as exc:
                return jsonify({"msg": "Invalid subject update: %s" % exc}), 422
            storage.save(subject_obj)
            descriptor_updated = True
        path = getattr(config, "_config_path", None)
        if path:
            try:
                with open(path, "r", encoding="utf-8") as fh:
                    raw = json.load(fh)
                for entry in ((raw.get("graphe") or {}).get("bindings") or []):
                    if (entry.get("subject") == subject and entry.get("hook") == hook
                            and entry.get("behaviour") == behaviour):
                        entry["revision"] = revision
                st = os.stat(path)
                tmp = path + ".tmp"
                with open(tmp, "w", encoding="utf-8") as fh:
                    json.dump(raw, fh, indent=2)
                    fh.write("\n")
                os.chmod(tmp, st.st_mode & 0o777)
                try:
                    os.chown(tmp, st.st_uid, st.st_gid)
                except OSError:
                    pass
                os.replace(tmp, path)
            except OSError as exc:
                return jsonify({"msg": "could not persist the binding revision: %s" % exc}), 500
        binding["revision"] = revision
        return jsonify({"subject": subject, "hook": hook, "behaviour": behaviour,
                        "approved_revision": revision, "behaviour_version": actual,
                        "descriptor_updated": descriptor_updated})

    # ---------------------------------------------------------------- basics
    @app.route("/")
    def index():
        return {
            "name": SERVER_NAME,
            "version": SERVER_VERSION,
            "storage": config.storage_backend,
            "auth": auth_mode,
        }

    @app.route("/health/live")
    def live():
        return {"status": "ok"}

    @app.route("/health/ready")
    def ready():
        return {"status": "ready", "storage": config.storage_backend}

    # ---------------------------------------------------------------- objects
    @app.route("/objects", methods=["GET"])
    def list_objects():
        filters = {}
        if request.args.get("type"):
            filters["@type"] = request.args["type"]
        if request.args.get("prefix"):
            filters["@id__prefix"] = request.args["prefix"]
        tag = request.args.get("tag")

        objs = storage.list({k: v for k, v in filters.items() if k != "@id__prefix"})
        prefix = filters.get("@id__prefix")
        if prefix:
            objs = [o for o in objs if str(o.get("@id", "")).startswith(prefix)]
        if tag:
            objs = [o for o in objs if tag in (o.get("tags") or [])]

        full = request.args.get("full") == "1"
        if full and not _authorised():
            return jsonify({"msg": "full view requires the same credential as a write"}), 401

        # The full view is the operator view: it needs the write credential and it
        # shows everything, so that a restricted object can still be backed up and
        # administered. The public view is where the access rule does its work.
        if full:
            return {"@graph": objs}
        actor = access.actor_of(request, auth_mode)
        ctx = _request_context()
        obs_actor = ctx.observation_actor if ctx.observation_actor is not None else ctx.actor
        observation.record_query(obs_actor, ctx)
        return {"@graph": [_public(o) for o in objs if access.visible(o, actor)]}

    @app.route("/observation/overview", methods=["GET"])
    @writes
    def observation_overview():
        """Aggregated entity-space statistics for the dashboard; read-only."""
        objs = storage.list({})
        payload = build_overview(
            objs, observation.all_records(),
            {"enabled": observation.enabled, "diagnostics": observation.diagnostics()})
        return jsonify(payload), 200

    @app.route("/objects/<path:oid>/stats", methods=["GET"])
    @writes
    def object_stats(oid):
        """OBSERVATION-01 governed statistics retrieval; never observed itself."""
        obj = _resolve(storage, oid)
        if obj is None:
            if not observation.has_stats(oid):
                return jsonify({"msg": "Not Found", "@id": oid,
                                "observation": {"status": "unobserved"}}), 404
            return jsonify(observation.stats_response(oid, False)), 200
        canonical = obj["@id"]
        stats_acl = ((obj.get("_private") or {}).get("acl") or {}).get("stats")
        if isinstance(stats_acl, list):
            actor = access.actor_of(request, auth_mode)
            if actor not in stats_acl and not _session_ok():
                return jsonify({"msg": "statistics access is restricted", "@id": canonical,
                                "code": "OBSERVATION_FORBIDDEN"}), 403
        return jsonify(observation.stats_response(canonical, True)), 200

    @app.route("/objects/<path:oid>", methods=["GET"])
    def get_object(oid):
        ctx = _request_context()
        with bind_sym_context(ctx):
            if request.args.get("full") == "1":
                obj = _resolve(storage, oid)
                if obj is None:
                    if sym.enabled and ":" in oid and sym.authority_of(oid):
                        return jsonify({"msg": "a full view of a remote object is not supported",
                                        "code": "SYM_UNSUPPORTED"}), 400
                    return jsonify({"msg": "Not Found", "@id": oid}), 404
                if sym.enabled and sym.authority_of(obj["@id"]):
                    return jsonify({"msg": "entity %s exists locally and is also routed to a peer"
                                            % obj["@id"], "code": "SYM_ROUTE_CONFLICT"}), 409
                if not _authorised():
                    return jsonify({"msg": "full view requires the same credential as a write"}), 401
                observation.record_operation("read", obj["@id"], ctx, success=True, entity=obj)
                return obj
            try:
                status, body = dispatcher.dispatch_get(oid, ctx)
            except SymError as exc:
                return jsonify(exc.body()), exc.status
            return jsonify(body), status

    @app.route("/objects/<path:oid>", methods=["PUT"])
    @writes
    def put_object(oid):
        data = request.get_json(force=True, silent=True) or {}
        data["@id"] = oid
        ctx = _request_context()

        # Refuse to store a hook that cannot compile. A formatter once rewrote a
        # Python hook in the editor and the damage only surfaced when it was run;
        # checking here names the hook and the line at save time instead.
        problem = check_hooks(data)
        if problem:
            return jsonify(problem), 400

        problem, code = _check_slug(storage, data, oid)
        if problem:
            return jsonify(problem), code

        try:
            validator.validate(data)
        except Exception as exc:
            return jsonify({"msg": "Invalid object: %s" % exc}), 400

        existing = storage.load(oid)
        if sym.enabled and ":" in oid and sym.authority_of(oid):
            if existing is not None:
                return jsonify({"msg": "entity %s exists locally and is also routed to a peer" % oid,
                                "code": "SYM_ROUTE_CONFLICT"}), 409
            return jsonify({"msg": "PUT of an entity routed to a peer is not supported",
                            "code": "SYM_UNSUPPORTED"}), 400
        if existing is not None:
            refusal = access.check_write(existing, access.actor_of(request, auth_mode))
            if refusal:
                observation.record_operation("update", oid, ctx, success=False, entity=existing)
                return jsonify({"msg": refusal[1], "@id": oid}), refusal[0]
        is_create = existing is None
        # PUT replaces the object, and most clients never see _private: a note editor writes the
        # public view back, and would otherwise delete the hooks, the access rule and the ownership
        # record of an object it is only updating. Preserve them when the payload does not carry
        # them; a client that sends _private — the object editor does — still replaces it whole.
        if not is_create and "_private" not in data:
            stored_private = existing.get("_private")
            if stored_private:
                data["_private"] = stored_private
        data["version"] = 1 if is_create else int(existing.get("version", 0)) + 1
        data["lastModified"] = _now()
        storage.save(data)
        observation.record_operation("create" if is_create else "update", oid, ctx,
                                     success=True, old=existing, new=data, entity=data)

        hook_name = "onCreate" if is_create else "onUpdate"
        if request.headers.get("X-Suppress-Hooks") == "1":
            hook_name = None
        if hook_name and hook_name in data.get("_private", {}).get("hooks", {}):
            try:
                with bind_sym_context(ctx):
                    hook_engine.execute_hook(data, hook_name, {}, storage.save, storage.load, storage.delete)
            except Exception as exc:
                logger.warning("%s hook for %s failed: %s", hook_name, oid, exc)

        return (_public(data), 201) if is_create else _public(data)

    @app.route("/objects/<path:oid>", methods=["PATCH"])
    @writes
    def patch_object(oid):
        ctype = (request.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
        if ctype != "application/json-patch+json":
            return jsonify({"msg": "unsupported patch media type",
                            "accept-patch": "application/json-patch+json"}), 415
        patch_document = request.get_json(force=True, silent=True)
        if patch_document is None:
            return jsonify({"msg": "malformed patch body"}), 400
        ctx = _request_context()
        with bind_sym_context(ctx):
            try:
                status, body = dispatcher.dispatch_patch(oid, patch_document, ctx)
            except SymError as exc:
                return jsonify(exc.body()), exc.status
            return jsonify(body), status

    @app.after_request
    def _advertise_patch(response):
        if request.method == "OPTIONS" and request.path.startswith("/objects/"):
            response.headers["Accept-Patch"] = "application/json-patch+json"
        return response

    @app.route("/objects/<path:oid>", methods=["DELETE"])
    @writes
    def delete_object(oid):
        existing = storage.load(oid)
        ctx = _request_context()
        if existing is None:
            if sym.enabled and ":" in oid and sym.authority_of(oid):
                return jsonify({"msg": "DELETE of an entity routed to a peer is not supported",
                                "code": "SYM_UNSUPPORTED"}), 400
            return jsonify({"msg": "Not Found", "@id": oid}), 404
        if sym.enabled and sym.authority_of(oid):
            return jsonify({"msg": "entity %s exists locally and is also routed to a peer" % oid,
                            "code": "SYM_ROUTE_CONFLICT"}), 409
        refusal = access.check_write(existing, access.actor_of(request, auth_mode))
        if refusal:
            observation.record_operation("delete", oid, ctx, success=False, entity=existing)
            return jsonify({"msg": refusal[1], "@id": oid}), refusal[0]
        storage.delete(oid)
        observation.record_operation("delete", oid, ctx, success=True, old=existing, entity=existing)
        return {"status": "deleted", "@id": oid}

    # ---------------------------------------------------------------- rendering
    # ---------------------------------------------------------------- media
    # Bytes live beside the store, named by their own sha256; the JSON holds only the
    # record. A note points at an object, the object points at a file, and the file is
    # served from here behind the same login as everything else.
    MEDIA_DIR = os.path.join(os.path.expanduser(config.storage_path), "media")
    MEDIA_TYPES = {"image/jpeg": "jpg", "image/png": "png", "image/gif": "gif",
                   "image/webp": "webp", "image/heic": "heic", "image/tiff": "tif",
                   "image/svg+xml": "svg", "application/pdf": "pdf"}
    MEDIA_MAX = 40 * 1024 * 1024

    @app.route("/media", methods=["POST"])
    def upload_media():
        raw = request.get_data(cache=False)
        if not raw:
            return jsonify({"msg": "empty body"}), 400
        if len(raw) > MEDIA_MAX:
            return jsonify({"msg": "too large", "maxBytes": MEDIA_MAX}), 413
        mime = (request.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        ext = MEDIA_TYPES.get(mime)
        if not ext:
            return jsonify({"msg": "unsupported type", "type": mime,
                            "allowed": sorted(MEDIA_TYPES)}), 415
        digest = hashlib.sha256(raw).hexdigest()
        name = "%s.%s" % (digest, ext)
        os.makedirs(MEDIA_DIR, exist_ok=True)
        path = os.path.join(MEDIA_DIR, name)
        if not os.path.exists(path):
            part = path + ".part"
            with open(part, "wb") as handle:
                handle.write(raw)
            os.replace(part, path)
        slug = "media/" + digest[:16]
        original = (request.headers.get("X-Filename") or "").strip()[:200]
        record = storage.load(slug) or {
            "@context": "https://sodea.org/context/1",
            "@id": slug, "@type": "Media", "slug": slug,
            "sha256": digest, "file": name, "mime": mime, "bytes": len(raw),
            "uploaded": datetime.datetime.now().isoformat(timespec="seconds"),
            "url": "/media/" + name, "tags": ["media"],
        }
        if original:
            record["originalName"] = original
        record["version"] = int(record.get("version", 0)) + 1
        record["lastModified"] = datetime.datetime.now().isoformat(timespec="seconds")
        storage.save(record)
        return jsonify({"slug": slug, "url": "/media/" + name, "sha256": digest,
                        "bytes": len(raw), "mime": mime}), 201

    @app.route("/media/<path:filename>")
    def serve_media(filename):
        if "/" in filename or filename.startswith("."):
            return jsonify({"msg": "not found"}), 404
        if not os.path.exists(os.path.join(MEDIA_DIR, filename)):
            return jsonify({"msg": "not found"}), 404
        resp = send_from_directory(MEDIA_DIR, filename, max_age=31536000)
        resp.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return resp

    @app.route("/media/<path:filename>", methods=["DELETE"])
    def delete_media(filename):
        """Remove the file and the record that names it — one object per hash."""
        if "/" in filename or filename.startswith("."):
            return jsonify({"msg": "not found"}), 404
        path = os.path.join(MEDIA_DIR, filename)
        if not os.path.exists(path):
            return jsonify({"msg": "not found"}), 404
        digest_part = filename.split(".")[0][:16]
        storage.delete("media/" + digest_part)
        os.remove(path)
        return jsonify({"deleted": filename, "object": "media/" + digest_part})

    @app.route("/objects/<path:oid>/history", methods=["GET"])
    def object_history(oid):
        """The object's past, fetched when asked for rather than stored.

        A price object keeps its latest value; a chart asks this route for a series
        and the answer is cached briefly. Only the quote host is reachable, and only
        with a fixed range and interval vocabulary.
        """
        obj = _resolve(storage, oid)
        if obj is None:
            return jsonify({"msg": "Not Found", "@id": oid}), 404
        symbol = history.symbol_of(obj)
        if not symbol:
            return jsonify({"msg": "this object has no quoted symbol", "@id": obj["@id"],
                            "symbol": None}), 404
        try:
            payload = history.fetch(symbol,
                                    request.args.get("range", "1y"),
                                    request.args.get("interval", "1d"))
        except history.HistoryError as exc:
            return jsonify({"msg": str(exc), "@id": obj["@id"], "symbol": symbol}), 502
        payload["@id"] = obj["@id"]
        payload["slug"] = obj.get("slug")
        return jsonify(payload)

    @app.route("/objects/<path:oid>/render", methods=["GET"])
    def render_object(oid):
        """How this object wants to be read, as plain text, in a named representation.

        The representation is chosen two ways, and they compose:

          * the object's own hooks decide the default — `to_text` if it has one,
            otherwise a generic rendering;
          * the reference may ask for a particular one with a urn fragment, which
            arrives here as ?as=<name> — `urn:…:brief#short` asks for `to_short`.

        Chain: `to_<as>` → `to_text` → generic. `as=json` returns the object itself.
        Plain text only, never HTML: the client escapes it and applies its own rules.
        """
        obj = _resolve(storage, oid)
        if obj is None:
            return jsonify({"msg": "Not Found", "@id": oid}), 404
        oid = obj["@id"]
        refusal = access.check_read(obj, access.actor_of(request, auth_mode))
        if refusal:
            return jsonify({"msg": refusal[1], "@id": oid}), refusal[0]

        want = (request.args.get("as") or "text").strip().lower()
        hooks = (obj.get("_private") or {}).get("hooks", {}) or {}

        if want == "json":
            public = _public(obj)
            return {"@id": oid, "@type": obj.get("@type"), "version": obj.get("version"),
                    "as": "json", "rendered_by": "json",
                    "text": json.dumps(public, indent=2, ensure_ascii=False)}

        for name in ("to_" + want, "to_text"):
            if name not in hooks:
                continue
            try:
                result = hook_engine.execute_hook(obj, name, {},
                                                  storage.save, storage.load, storage.delete)
            except Exception as exc:
                return jsonify({"msg": "%s failed: %s" % (name, exc), "@id": oid}), 500
            if isinstance(result, dict) and "text" in result:
                text = str(result["text"])
            elif result is None:
                text = _default_text(obj)
            else:
                text = str(result)
            return {"@id": oid, "@type": obj.get("@type"), "version": obj.get("version"),
                    "as": want, "rendered_by": name, "text": text}

        return {"@id": oid, "@type": obj.get("@type"), "version": obj.get("version"),
                "as": want, "rendered_by": "default", "text": _default_text(obj)}

    # ---------------------------------------------------------------- hooks
    @app.route("/objects/<path:oid>/hooks/<hook>", methods=["POST"])
    @writes
    def run_hook(oid, hook):
        params = request.get_json(force=True, silent=True) or {}
        ctx = _request_context()
        with bind_sym_context(ctx):
            try:
                status, body = dispatcher.dispatch_invoke(oid, hook, params, ctx)
            except SymError as exc:
                return jsonify(exc.body()), exc.status
            return jsonify(body), status

    # ---------------------------------------------------------------- public view
    @app.route("/public/objects", methods=["GET"])
    def list_public_objects():
        prefix = request.args.get("prefix", "")
        if not prefix:
            return jsonify({"msg": "Missing prefix"}), 400
        if not any(prefix.startswith(p) for p in config.public_prefixes):
            return jsonify({"msg": "Prefix not allowed"}), 403
        objs = [o for o in storage.list() if str(o.get("@id", "")).startswith(prefix)]
        return {"@graph": [_public(o) for o in objs]}

    @app.route("/public/objects/<path:oid>", methods=["GET"])
    def get_public_object(oid):
        key = oid if oid.startswith("urn:") else "urn:%s" % oid
        if not _prefix_allowed(key, config.public_prefixes):
            return jsonify({"msg": "Object not public"}), 403
        obj = storage.load(key)
        if obj is None:
            return jsonify({"msg": "Not Found", "@id": key}), 404
        return _public(obj)

    # ---------------------------------------------------------------- the Iris editor
    iris_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "iris")

    @app.route("/iris")
    def iris_bare():
        return redirect("/iris/")

    @app.route("/iris/", defaults={"filename": "index.html"})
    @app.route("/iris/<path:filename>")
    def iris(filename="index.html"):
        if not os.path.isfile(os.path.join(iris_dir, filename)):
            filename = "index.html"          # a client-side route, not a file
        resp = send_from_directory(iris_dir, filename)
        resp.headers["Cache-Control"] = "no-store" if filename.endswith(".html") else "public, max-age=600"
        return resp


    def _app_dir(name):
        """Where a served app lives.

        The two exemplars — notes and map — sit in examples/apps/, where a reader of the repository
        will find them and their notes; the rest sit beside the server in app/static/. Either
        location is served, so a deployment keeps working whichever it holds.
        """
        static_root = os.path.join(app.static_folder, name)
        example_root = os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
            "examples", "apps", name,
        )
        return example_root if os.path.isdir(example_root) else static_root

    # ---------------------------------------------------------------- the notes app
    notes_dir = _app_dir("notes")

    @app.route("/notes")
    def notes_bare():
        return redirect("/notes/")

    # ---------------------------------------------------------------- the shell
    @app.route("/shell")
    def shell_bare():
        return redirect("/shell/")

    @app.route("/shell/")
    def shell_page():
        resp = send_from_directory(os.path.join(app.static_folder, "shell"), "index.html")
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.route("/shell/object/<path:oid>", methods=["GET"])
    def shell_object(oid):
        """One object for the shell, in full when the deployment allows it.

        _private is the operator view: the API returns it only to a request carrying the write
        credential. The shell is used by the owner alone, so a deployment may set
        `shell_private: true` and the shell — behind the session, like everything else here —
        receives that same view, without the key ever entering the browser.
        """
        obj = _resolve(storage, oid)
        if obj is None:
            return jsonify({"msg": "Not Found", "@id": oid}), 404
        if bool(getattr(config, "shell_private", False)):
            return obj
        return _public(obj)

    @app.route("/shell/<path:filename>")
    def shell_asset(filename):
        resp = send_from_directory(os.path.join(app.static_folder, "shell"), filename)
        resp.headers["Cache-Control"] = "no-store"
        return resp

    # ---------------------------------------------------------------- the edit app
    @app.route("/edit")
    def edit_bare():
        return redirect("/edit/")

    @app.route("/edit/")
    def edit_page():
        resp = send_from_directory(os.path.join(app.static_folder, "edit"), "index.html")
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.route("/edit/<path:filename>")
    def edit_asset(filename):
        resp = send_from_directory(os.path.join(app.static_folder, "edit"), filename)
        resp.headers["Cache-Control"] = "no-store"
        return resp

    # ---------------------------------------------------------------- mounted apps
    for _name, _root in (getattr(config, "mounts", {}) or {}).items():
        # A relative mount is relative to where the server was started, not to this package: a config
        # that says "./apps/notes" means the folder beside the config, and it has to keep meaning that
        # when the whole directory is moved. Previously "./apps/notes" resolved under app/, which is
        # never where an application lives.
        _path = os.path.expanduser(_root)
        if not os.path.isabs(_path):
            _path = os.path.abspath(_path)
        _mount(app, _name, _path)

    @app.route("/activities/")
    def activities_page():
        resp = send_from_directory(os.path.join(app.static_folder, "activities"), "index.html")
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.route("/activities/<path:filename>")
    def activities_asset(filename):
        resp = send_from_directory(os.path.join(app.static_folder, "activities"), filename)
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.route("/inspire")
    def inspire_bare():
        return redirect("/inspire/")

    @app.route("/inspire/")
    def inspire_page():
        resp = send_from_directory(os.path.join(app.static_folder, "inspire"), "index.html")
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.route("/inspire/<path:filename>")
    def inspire_asset(filename):
        resp = send_from_directory(os.path.join(app.static_folder, "inspire"), filename)
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.route("/library")
    def library_bare():
        return redirect("/library/")

    @app.route("/library/")
    def library_page():
        resp = send_from_directory(os.path.join(app.static_folder, "library"), "index.html")
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.route("/library/<path:filename>")
    def library_asset(filename):
        resp = send_from_directory(os.path.join(app.static_folder, "library"), filename)
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.route("/map")
    def map_bare():
        return redirect("/map/")

    @app.route("/map/")
    def map_page():
        resp = send_from_directory(_app_dir("map"), "index.html")
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.route("/map/<path:filename>")
    def map_asset(filename):
        resp = send_from_directory(_app_dir("map"), filename)
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.route("/portfolio/")
    def portfolio_page():
        resp = send_from_directory(app.static_folder, "portfolio/index.html")
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.route("/portfolio/<path:filename>")
    def portfolio_asset(filename):
        resp = send_from_directory(os.path.join(app.static_folder, "portfolio"), filename)
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.route("/laws/")
    def laws_page():
        return send_from_directory(app.static_folder, "laws/index.html")

    @app.route("/laws")
    def laws_page_bare():
        return redirect("/laws/")

    @app.route("/notes/")
    def notes_index():
        resp = send_from_directory(notes_dir, "index.html")
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.route("/notes/<path:filename>")
    def notes_asset(filename):
        # no-store: an app that is being edited must not be served from a browser
        # cache, or a fix made here never reaches the phone.
        resp = send_from_directory(notes_dir, filename)
        resp.headers["Cache-Control"] = "no-store, must-revalidate"
        return resp

    # ---------------------------------------------------------------- SYM peer endpoint
    @app.route("/sym/v1/operations", methods=["POST"])
    def sym_operations():
        if not sym.enabled:
            return jsonify({"msg": "Not Found"}), 404
        started = time.monotonic()
        raw = request.get_data(cache=False)
        if len(raw) > sym.max_request_bytes:
            return jsonify({"msg": "request too large", "code": "SYM_PROTOCOL_ERROR"}), 413
        peer = sym.authenticate_inbound(request.headers.get("Authorization"))
        if peer is None:
            return jsonify({"msg": "invalid peer credential"}), 401
        try:
            data = json.loads(raw.decode("utf-8"))
        except Exception:
            return jsonify({"msg": "malformed envelope: invalid JSON",
                            "code": "SYM_PROTOCOL_ERROR"}), 400
        request_id = data.get("requestId") if isinstance(data, dict) and isinstance(data.get("requestId"), str) else None

        def reply(status, body):
            envelope = {"protocol": "sym/1", "requestId": request_id or new_uuid(),
                        "status": int(status), "body": body}
            return jsonify(envelope), int(status)

        try:
            envelope = sym.parse_envelope(data)
        except SymError as exc:
            return jsonify(exc.body()), exc.status
        try:
            sender = str(uuid.UUID(envelope["from"]))
            recipient = str(uuid.UUID(envelope["to"]))
        except Exception:
            return jsonify({"msg": "malformed envelope: invalid server id",
                            "code": "SYM_PROTOCOL_ERROR"}), 400
        if sender != peer.id or recipient != sym.server_id:
            return jsonify({"msg": "envelope identities do not match this exchange",
                            "code": "SYM_PROTOCOL_ERROR"}), 400
        operation = envelope["operation"]
        target = envelope["target"]
        args = envelope["args"]
        hook_name = args.get("hook") if operation == "invoke" else None
        if not peer.allows_inbound(target, operation, hook_name):
            status, body = 403, {"msg": "peer %s is not authorised for %s on %s"
                                          % (peer.id, operation, target), "code": "SYM_FORBIDDEN"}
        else:
            ctx = make_context(principal=peer.principal, actor=peer.principal,
                               trace_id=envelope["traceId"], inbound=True, depth=1,
                               source="sym", actor_attribution="runtime-established",
                               observation_actor=peer.principal)
            with bind_sym_context(ctx):
                try:
                    status, body = dispatcher.dispatch_inbound(operation, target, args, ctx)
                except SymError as exc:
                    status, body = exc.status, exc.body()
                except Exception:
                    logger.exception("inbound SYM operation failed")
                    status, body = 500, {"msg": "internal server error"}
            op_name = {"get": "read", "patch": "update", "invoke": "invoke"}.get(operation, operation)
            observation.record_federation(target, op_name, "inbound", ctx,
                                          success=200 <= int(status) < 300,
                                          trace_id=envelope["traceId"], peer=peer.id)
        duration_ms = int((time.monotonic() - started) * 1000)
        sym.log.info("sym inbound trace=%s request=%s from=%s to=%s target=%s "
                     "operation=%s route=inbound status=%s duration_ms=%d",
                     envelope["traceId"], envelope["requestId"], peer.id, sym.server_id,
                     target, operation, status, duration_ms)
        return reply(status, body)

    # ---------------------------------------------------------------- SYM-02 endpoints
    @app.route("/sym/v2/operations", methods=["POST"])
    def sym_v2_operations():
        if not sym.enabled or not sym.dynamic.enabled:
            return jsonify({"msg": "Not Found"}), 404
        started = time.monotonic()
        raw = request.get_data(cache=False)
        if len(raw) > sym.max_request_bytes:
            return jsonify({"msg": "request too large", "code": "SYM_PROTOCOL_ERROR"}), 413
        peer = sym.authenticate_inbound(request.headers.get("Authorization"))
        if peer is None:
            return jsonify({"msg": "invalid peer credential"}), 401
        try:
            data = json.loads(raw.decode("utf-8"))
        except Exception:
            return jsonify({"msg": "malformed envelope: invalid JSON",
                            "code": "SYM_PROTOCOL_ERROR"}), 400
        request_id = data.get("requestId") if isinstance(data, dict) and isinstance(data.get("requestId"), str) else None
        try:
            envelope = sym.parse_envelope_v2(data)
        except SymError as exc:
            return jsonify(exc.body()), exc.status
        def reply(status, body, introductions=None):
            out = {"protocol": "sym/2", "requestId": request_id or new_uuid(),
                   "status": int(status), "body": body}
            if introductions:
                out["introductions"] = introductions
            return jsonify(out), int(status)
        if not peer.supports_v2:
            return reply(403, {"msg": "peer is not configured for SYM-02", "code": "SYM_FORBIDDEN"})
        try:
            sender = str(uuid.UUID(envelope["from"]))
            recipient = str(uuid.UUID(envelope["to"]))
        except Exception:
            return jsonify({"msg": "malformed envelope: invalid server id",
                            "code": "SYM_PROTOCOL_ERROR"}), 400
        if sender != peer.id or recipient != sym.server_id:
            return jsonify({"msg": "envelope identities do not match this exchange",
                            "code": "SYM_PROTOCOL_ERROR"}), 400
        operation = envelope["operation"]
        target = envelope["target"]
        args = envelope["args"]
        hook_name = args.get("hook") if operation == "invoke" else None
        grant_id = envelope.get("grantId")
        status = None
        body = None
        introductions = []
        if not grant_id and not peer.allows_inbound(target, operation, hook_name):
            status, body = 403, {"msg": "peer %s is not authorised for %s on %s"
                                         % (peer.id, operation, target), "code": "SYM_FORBIDDEN"}
        else:
            ctx = make_context(principal=peer.principal, actor=peer.principal,
                               trace_id=envelope["traceId"], inbound=True, depth=1,
                               peer_id=peer.id, grant_id=grant_id, protocol="sym/2")
            with bind_sym_context(ctx):
                try:
                    status, body = dispatcher.dispatch_inbound(operation, target, args, ctx)
                except SymError as exc:
                    status, body = exc.status, exc.body()
                except Exception:
                    logger.exception("inbound SYM-02 operation failed")
                    status, body = 500, {"msg": "internal server error"}
            if 200 <= int(status) < 300:
                introductions = list(ctx.introductions)
        duration_ms = int((time.monotonic() - started) * 1000)
        sym.log.info("sym inbound trace=%s request=%s from=%s to=%s target=%s "
                     "operation=%s route=inbound v2 status=%s introductions=%d duration_ms=%d",
                     envelope["traceId"], envelope["requestId"], peer.id, sym.server_id,
                     target, operation, status, len(introductions), duration_ms)
        return reply(status, body, introductions)

    @app.route("/sym/v2/introductions", methods=["POST"])
    def sym_v2_introductions():
        if not sym.enabled or not sym.dynamic.enabled:
            return jsonify({"msg": "Not Found"}), 404
        raw = request.get_data(cache=False)
        if len(raw) > sym.max_request_bytes:
            return jsonify({"msg": "request too large", "code": "SYM_PROTOCOL_ERROR"}), 413
        peer = sym.authenticate_inbound(request.headers.get("Authorization"))
        if peer is None:
            return jsonify({"msg": "invalid peer credential"}), 401
        try:
            data = json.loads(raw.decode("utf-8"))
        except Exception:
            return jsonify({"msg": "malformed envelope: invalid JSON",
                            "code": "SYM_PROTOCOL_ERROR"}), 400
        if not isinstance(data, dict):
            return jsonify({"msg": "malformed envelope", "code": "SYM_PROTOCOL_ERROR"}), 400
        request_id = data.get("requestId")
        def reply(status, results):
            return jsonify({"protocol": "sym/2", "requestId": request_id or new_uuid(),
                            "status": int(status), "results": results}), int(status)
        if set(data) != {"protocol", "requestId", "from", "to", "introductions"}:
            return jsonify({"msg": "malformed introduction envelope: wrong fields",
                            "code": "SYM_PROTOCOL_ERROR"}), 400
        if data.get("protocol") != "sym/2":
            return jsonify({"msg": "unsupported protocol", "code": "SYM_PROTOCOL_ERROR"}), 400
        if not sym_service_is_uuid(data.get("requestId")):
            return jsonify({"msg": "invalid requestId", "code": "SYM_PROTOCOL_ERROR"}), 400
        sender = data.get("from")
        if not sym_service_is_uuid(sender) or str(uuid.UUID(sender)) != peer.id:
            return jsonify({"msg": "envelope sender does not match peer",
                            "code": "SYM_PROTOCOL_ERROR"}), 400
        if not sym_service_is_uuid(data.get("to")) or str(uuid.UUID(data["to"])) != sym.server_id:
            return jsonify({"msg": "envelope recipient does not match this server",
                            "code": "SYM_PROTOCOL_ERROR"}), 400
        if not peer.supports_v2:
            return reply(403, [{"accepted": False, "status": 403, "code": "SYM_FORBIDDEN",
                                "msg": "peer is not configured for SYM-02"}])
        if not isinstance(data.get("introductions"), list):
            return jsonify({"msg": "introductions must be a list",
                            "code": "SYM_PROTOCOL_ERROR"}), 400
        ok, results, http_status = sym_admission.admit_introduction_envelope(sym, storage, peer, data)
        sym.log.info("sym introductions inbound request=%s from=%s count=%d status=%s admitted=%s",
                     request_id, peer.id, len(data["introductions"]), http_status, ok)
        return reply(http_status, results)

    @app.route("/sym/v2/introduce", methods=["POST"])
    def sym_v2_introduce():
        if not sym.enabled or not sym.dynamic.enabled:
            return jsonify({"msg": "Not Found"}), 404
        if not _authorised():
            return jsonify({"msg": "introduction requires the local owner credential"}), 401
        data = request.get_json(force=True, silent=True)
        if not isinstance(data, dict):
            return jsonify({"msg": "expected a JSON object"}), 400
        allowed = {"entityId", "authorityId", "id", "authority"}
        unknown = set(data) - allowed
        if unknown:
            return jsonify({"msg": "unknown fields: %s" % ", ".join(sorted(unknown))}), 400
        if ("entityId" in data and "id" in data) or ("authorityId" in data and "authority" in data):
            return jsonify({"msg": "give each identifier once"}), 400
        entity_id = data.get("entityId", data.get("id"))
        authority_id = data.get("authorityId", data.get("authority"))
        try:
            result = sym_admission.introduce_entity(sym, storage, entity_id, authority_id,
                                                    caller="operator")
        except SymError as exc:
            return jsonify(exc.body()), exc.status
        return jsonify(result), 200

    @app.route("/sym/v2/reference", methods=["POST"])
    def sym_v2_reference():
        if not sym.enabled:
            return jsonify({"msg": "Not Found"}), 404
        if not _authorised():
            return jsonify({"msg": "reference requires the local owner credential"}), 401
        data = request.get_json(force=True, silent=True)
        if not isinstance(data, dict):
            return jsonify({"msg": "expected a JSON object"}), 400
        unknown = set(data) - {"entityId", "id"}
        if unknown:
            return jsonify({"msg": "unknown fields: %s" % ", ".join(sorted(unknown))}), 400
        if "entityId" in data and "id" in data:
            return jsonify({"msg": "give the entity identifier once"}), 400
        entity_id = data.get("entityId", data.get("id"))
        if not isinstance(entity_id, str) or not entity_id or ":" not in entity_id or len(entity_id) > 2048:
            return jsonify({"msg": "entityId must be an exact ID containing a colon"}), 400
        obj = storage.load(entity_id)
        if obj is not None:
            if sym.authority_of(entity_id) is not None:
                return jsonify({"msg": "entity %s exists locally and is also routed to a peer"
                                        % entity_id, "code": "SYM_ROUTE_CONFLICT"}), 409
            authority = sym.server_id
        else:
            authority = sym.authority_of(entity_id)
            if authority is None:
                return jsonify({"msg": "Not Found", "@id": entity_id}), 404
        return jsonify({"id": entity_id, "authority": authority}), 200

    @app.route("/sym/v2/verify", methods=["POST"])
    def sym_v2_verify():
        if not sym.enabled or not sym.dynamic.enabled:
            return jsonify({"msg": "Not Found"}), 404
        raw = request.get_data(cache=False)
        if len(raw) > sym.max_request_bytes:
            return jsonify({"msg": "request too large", "code": "SYM_PROTOCOL_ERROR"}), 413
        peer = sym.authenticate_inbound(request.headers.get("Authorization"))
        if peer is None:
            return jsonify({"msg": "invalid peer credential"}), 401
        try:
            data = json.loads(raw.decode("utf-8"))
        except Exception:
            return jsonify({"msg": "malformed envelope: invalid JSON",
                            "code": "SYM_PROTOCOL_ERROR"}), 400
        if not isinstance(data, dict):
            return jsonify({"msg": "malformed envelope", "code": "SYM_PROTOCOL_ERROR"}), 400
        request_id = data.get("requestId") if isinstance(data.get("requestId"), str) else None

        def reply(status, body):
            return jsonify({"protocol": "sym/2", "requestId": request_id or new_uuid(),
                            "status": int(status), "body": body}), int(status)

        if set(data) != {"protocol", "requestId", "from", "to", "entityId", "authorityId"}:
            return reply(400, {"msg": "malformed verification envelope: wrong fields",
                               "code": "SYM_PROTOCOL_ERROR"})
        if data.get("protocol") != "sym/2":
            return reply(400, {"msg": "unsupported protocol", "code": "SYM_PROTOCOL_ERROR"})
        for name in ("requestId", "from", "to", "authorityId"):
            if not sym_service_is_uuid(data.get(name)):
                return reply(400, {"msg": "invalid %s" % name, "code": "SYM_PROTOCOL_ERROR"})
        if not peer.supports_v2:
            return reply(403, {"msg": "peer is not configured for SYM-02", "code": "SYM_FORBIDDEN"})
        if str(uuid.UUID(data["from"])) != peer.id:
            return reply(400, {"msg": "envelope sender does not match peer",
                               "code": "SYM_PROTOCOL_ERROR"})
        if str(uuid.UUID(data["to"])) != sym.server_id:
            return reply(400, {"msg": "envelope recipient does not match this server",
                               "code": "SYM_PROTOCOL_ERROR"})
        entity_id = data.get("entityId")
        if not isinstance(entity_id, str) or not entity_id or ":" not in entity_id or len(entity_id) > 2048:
            return reply(400, {"msg": "invalid entityId", "code": "SYM_PROTOCOL_ERROR"})
        claimed = str(uuid.UUID(data["authorityId"]))
        if claimed != sym.server_id:
            return reply(409, {"msg": "claimed authority does not match this server",
                               "code": "SYM_AUTHORITY_MISMATCH"})
        obj = storage.load(entity_id)
        if obj is None:
            return reply(404, {"msg": "Not Found", "code": "SYM_NOT_FOUND"})
        if sym.authority_of(entity_id) is not None:
            return reply(409, {"msg": "entity %s exists locally and is also routed to a peer"
                                    % entity_id, "code": "SYM_ROUTE_CONFLICT"})
        sym.log.info("sym verify inbound request=%s from=%s to=%s entity=%s status=200",
                     request_id, peer.id, sym.server_id, entity_id)
        return reply(200, {"verified": True, "entityId": entity_id,
                           "authorityId": sym.server_id})

    @app.route("/sym/v2/forget", methods=["POST"])
    def sym_v2_forget():
        if not sym.enabled or not sym.dynamic.enabled:
            return jsonify({"msg": "Not Found"}), 404
        if not _authorised():
            return jsonify({"msg": "forget requires the local owner credential"}), 401
        data = request.get_json(force=True, silent=True)
        if not isinstance(data, dict):
            return jsonify({"msg": "expected a JSON object"}), 400
        allowed = {"entityId", "authorityId", "kind", "scopeId", "state"}
        unknown = set(data) - allowed
        if unknown:
            return jsonify({"msg": "unknown fields: %s" % ", ".join(sorted(unknown))}), 400
        if not data:
            return jsonify({"msg": "give at least one route filter"}), 400
        filters = dict(data)
        if "authorityId" in filters and isinstance(filters["authorityId"], str):
            if not sym_service_is_uuid(filters["authorityId"]):
                return jsonify({"msg": "authorityId must be a UUID"}), 400
            filters["authorityId"] = str(uuid.UUID(filters["authorityId"]))
        try:
            removed = sym_admission.forget_routes(sym, **filters)
        except SymError as exc:
            return jsonify(exc.body()), exc.status
        return jsonify({"removed": removed}), 200

    @app.route("/sym/v2/invitations", methods=["POST"])
    def sym_v2_invitations():
        if not sym.enabled or not sym.dynamic.enabled:
            return jsonify({"msg": "Not Found"}), 404
        if not _authorised():
            return jsonify({"msg": "invitation requires the local owner credential"}), 401
        data = request.get_json(force=True, silent=True)
        if not isinstance(data, dict):
            return jsonify({"msg": "expected a JSON object"}), 400
        unknown = set(data) - {"room", "peer", "ttlSeconds", "grantId"}
        if unknown:
            return jsonify({"msg": "unknown fields: %s" % ", ".join(sorted(unknown))}), 400
        room = data.get("room")
        peer_id = data.get("peer")
        if not isinstance(room, str) or not room or ":" not in room:
            return jsonify({"msg": "room is required"}), 400
        if not isinstance(peer_id, str) or not peer_id:
            return jsonify({"msg": "peer is required"}), 400
        try:
            result = sym_admission.invite_room(sym, storage, room, peer_id,
                                               ttl_seconds=data.get("ttlSeconds"),
                                               grant_id=data.get("grantId"))
        except SymError as exc:
            return jsonify(exc.body()), exc.status
        return jsonify(result), 200

    @app.route("/sym/v2/revoke", methods=["POST"])
    def sym_v2_revoke():
        if not sym.enabled or not sym.dynamic.enabled:
            return jsonify({"msg": "Not Found"}), 404
        if not _authorised():
            return jsonify({"msg": "revocation requires the local owner credential"}), 401
        data = request.get_json(force=True, silent=True)
        if not isinstance(data, dict):
            return jsonify({"msg": "expected a JSON object"}), 400
        allowed = {"grantId", "scopeId", "entityId", "kind", "authorityId", "recipientServerId"}
        unknown = set(data) - allowed
        if unknown:
            return jsonify({"msg": "unknown fields: %s" % ", ".join(sorted(unknown))}), 400
        if not any(k in data for k in allowed):
            return jsonify({"msg": "give a grantId or at least one grant filter"}), 400
        if "grantId" in data:
            rec = sym.store.grant(data["grantId"])
            if rec is None:
                return jsonify({"msg": "Not Found"}), 404
            sym.store.revoke_grant(data["grantId"])
            revoked = [data["grantId"]]
        else:
            filters = {k: v for k, v in data.items() if k in allowed}
            revoked = sym.store.revoke_where(**filters)
        sym.log.info("sym revoke request filters=%s revoked=%d",
                     ",".join(sorted(k for k in data)), len(revoked))
        return jsonify({"revoked": revoked}), 200

    # ---------------------------------------------------------------- events + metrics
    app.register_blueprint(create_events_api(event_engine, writes, request_context=_request_context))
    app.register_blueprint(create_migrations_api(storage, writes, hook_engine=hook_engine, validator=validator))
    app.register_blueprint(create_mail_api(config, writes, storage))
    app.register_blueprint(create_horizon_api(storage, writes, _request_context, llm=llm_for_apps, validator=validator, observation=observation, photo_dir=(config.mounts or {}).get("horizon")))
    app.register_blueprint(create_activities_api())

    try:
        from .observability.metrics import create_metrics_bp
        app.register_blueprint(create_metrics_bp())
    except Exception:                       # prometheus_client is optional
        logger.info("metrics endpoint not available (prometheus_client not installed)")

    logger.info("Morpheus %s ready — storage=%s auth=%s", SERVER_VERSION, config.storage_backend, auth_mode)
    return app
