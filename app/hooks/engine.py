"""Hook execution.

A hook is named behaviour stored on the object: {"language": "python"|"javascript",
"code": "..."} or {"$ref": "urn:other#hookName"}.

This is the consolidated version: one code path, one result convention, and a
reduced global environment. It is NOT the sandbox described in the vision — that
is the next step, and until it exists a hook runs with the server's own privileges.
"""
import ast
import json
import os
import subprocess
import tempfile
import time

from ..sym.context import OpContext, bind, get_context, make_context, new_uuid


class HookError(Exception):
    pass


_HTTP_CACHE = {}
_HTTP_TTL = 60                 # seconds; a render loop must not hammer a public API
_HTTP_MAX_BYTES = 200_000


def http_get(url, as_json=False, timeout=5, ttl=None):
    """Read a URL on behalf of a hook.

    A hook cannot import, so this is how an object reads the world: a share price,
    a rate, a status page. http and https only, the body is capped, and the answer
    is cached briefly so that drawing a note twice does not make two requests.
    """
    import time
    import urllib.request

    target = str(url)
    if not target.startswith(("http://", "https://")):
        raise HookError("http_get: only http:// and https:// are allowed")
    ttl = _HTTP_TTL if ttl is None else ttl
    key = (bool(as_json), target)
    now = time.time()
    hit = _HTTP_CACHE.get(key)
    if hit and (now - hit[0]) < ttl:
        return hit[1]

    request = urllib.request.Request(target, headers={
        "User-Agent": "Morpheus/1.0 (object hook)",
        "Accept": "application/json, text/csv, text/plain, */*",
    })
    # The python.org build on macOS does not ship a usable CA store; use certifi's
    # when it is present, so a hook can reach an https endpoint at all.
    context = None
    try:
        import ssl
        import certifi
        context = ssl.create_default_context(cafile=certifi.where())
    except Exception:                       # no certifi: fall back to the default
        context = None
    options = {"timeout": timeout}
    if context is not None:
        options["context"] = context
    with urllib.request.urlopen(request, **options) as response:
        raw = response.read(_HTTP_MAX_BYTES)
    text = raw.decode("utf-8", "replace")
    value = json.loads(text) if as_json else text
    _HTTP_CACHE[key] = (now, value)
    return value


def check_python_source(code):
    """Compile a Python hook without running it.

    Returns None when it is storable, or a short reason when it is not. The
    'return outside function' class of damage is a SyntaxError here, so a bad
    hook is refused when it is written rather than when it is first called.
    """
    try:
        tree = ast.parse(code or "")
        # ast.parse accepts a bare 'return' on this interpreter; the compiler does not.
        compile(tree, "<hook>", "exec")
    except SyntaxError as exc:
        return "line %s: %s" % (exc.lineno, exc.msg)
    if not any(isinstance(n, ast.FunctionDef) and n.name == "run" for n in tree.body):
        return "must define run(obj, params, save, load, delete)"
    return None


def check_hooks(obj):
    """Check every hook an object carries. Returns an error body, or None."""
    hooks = (obj.get("_private") or {}).get("hooks") or {}
    if not isinstance(hooks, dict):
        return None
    for name, hook in hooks.items():
        if not isinstance(hook, dict):
            continue
        if "$ref" in hook:
            # A reference carries no code: it names another object's hook, which is
            # resolved and checked when the hook is called. Compiling it here is what
            # made hooks by reference unstorable.
            continue
        if isinstance(hook, dict) and hook.get("runtime") == "graphe":
            # GRAPHE-01 additive descriptor: {"runtime":"graphe","behaviour":id,"revision":n}
            if not isinstance(hook.get("behaviour"), str) or not hook.get("behaviour"):
                return {"msg": "Hook %r: graphe descriptor needs a behaviour id" % name, "hook": name}
            rev = hook.get("revision")
            if not isinstance(rev, int) or isinstance(rev, bool) or rev < 1:
                return {"msg": "Hook %r: graphe descriptor needs a positive revision" % name,
                        "hook": name}
            continue
        language = (hook.get("language") or "python").lower()
        if language != "python":
            continue
        problem = check_python_source(hook.get("code"))
        if problem:
            return {"msg": "Hook %r will not compile: %s" % (name, problem), "hook": name}
    return None


class HookEngine:
    def __init__(self, timeout_ms=2000, max_memory=10 * 1024 * 1024, injected_globals=None,
                 hook_principal="hook", max_hook_depth=8, graphe_runtime=None, observer=None):
        self.timeout_ms = timeout_ms
        self.max_memory = max_memory
        self.injected_globals = injected_globals or {}
        self.hook_principal = hook_principal
        self.max_hook_depth = max_hook_depth
        self.graphe_runtime = graphe_runtime
        self.observer = observer

    # ------------------------------------------------------------------ resolve
    def resolve(self, obj, hook_name, load_func):
        hooks = obj.get("_private", {}).get("hooks", {})
        hook = hooks.get(hook_name)
        if hook is None:
            raise HookError("Hook '%s' not found on %s" % (hook_name, obj.get("@id")))
        if isinstance(hook, dict) and "$ref" in hook:
            ref = hook["$ref"]
            ref_obj_id, _, ref_hook = ref.partition("#")
            ref_hook = ref_hook or hook_name
            ref_obj = load_func(ref_obj_id)
            if ref_obj is None:
                raise HookError("Cannot resolve $ref: %s" % ref_obj_id)
            hook = ref_obj.get("_private", {}).get("hooks", {}).get(ref_hook)
            if hook is None:
                raise HookError("$ref target '%s#%s' not found" % (ref_obj_id, ref_hook))
        if isinstance(hook, dict) and (hook.get("runtime") == "graphe" or "code" in hook):
            return hook
        raise HookError("Hook '%s' has no code" % hook_name)

    # ------------------------------------------------------------------ observation wrappers
    def _observe_legacy_funcs(self, obj, ctx, save_func, load_func, delete_func):
        """Wrap a legacy hook's save/load/delete so its entity operations are observable."""
        observer = self.observer
        if observer is None or not observer.enabled:
            return save_func, load_func, delete_func

        def wrapped_load(entity_id):
            value = load_func(entity_id)
            if value is not None:
                observer.record_operation("read", entity_id, ctx, success=True, entity=value)
            return value

        def wrapped_save(value):
            old = load_func(value.get("@id")) if isinstance(value, dict) else None
            success = False
            try:
                save_func(value)
                success = True
            finally:
                if isinstance(value, dict) and value.get("@id"):
                    observer.record_operation("update" if old is not None else "create",
                                              value["@id"], ctx, success=success,
                                              old=old, new=value, entity=value)
            return None

        def wrapped_delete(entity_id):
            old = load_func(entity_id)
            success = False
            try:
                delete_func(entity_id)
                success = True
            finally:
                observer.record_operation("delete", entity_id, ctx, success=success,
                                          old=old, entity=old)
            return None

        return wrapped_save, wrapped_load, wrapped_delete

    # ------------------------------------------------------------------ execute
    def execute_hook(self, obj, hook_name, params, save_func, load_func, delete_func):
        started = time.monotonic()
        parent = get_context()
        hook = None
        success = False
        try:
            hook = self.resolve(obj, hook_name, load_func)
            depth = (parent.depth if parent else 0) + 1
            if depth > self.max_hook_depth:
                raise HookError("maximum hook execution depth exceeded")
            if isinstance(hook, dict) and hook.get("runtime") == "graphe":
                if self.graphe_runtime is None:
                    raise HookError("Graphe runtime is not configured")
                result = self.graphe_runtime.execute(obj, hook_name, hook, params, parent, depth)
                success = True
                return result
            language = (hook.get("language") or "python").lower()
            code = hook["code"]
            ctx = OpContext(
                principal=self.hook_principal,
                actor=self.hook_principal,
                trace_id=parent.trace_id if parent and parent.trace_id else new_uuid(),
                inbound=bool(parent and parent.inbound),
                hook=True,
                depth=depth,
                source="legacyHooks",
                actor_attribution="runtime-established",
                observation_actor=obj.get("@id") if isinstance(obj, dict) else None,
            )
            with bind(ctx):
                if language == "python":
                    ws, wl, wd = self._observe_legacy_funcs(obj, ctx, save_func, load_func, delete_func)
                    result = self._run_python(obj, code, params, ws, wl, wd)
                    success = True
                    return result
                if language in ("js", "javascript"):
                    ws, wl, wd = self._observe_legacy_funcs(obj, ctx, save_func, load_func, delete_func)
                    result = self._run_javascript(obj, code, params, ws)
                    success = True
                    return result
                raise HookError("Unsupported hook language: %s" % language)
        finally:
            if self.observer is not None:
                duration_ms = int((time.monotonic() - started) * 1000)
                self.observer.record_invocation(obj, hook_name, hook, parent, success,
                                                duration_ms)

    # ------------------------------------------------------------------ python
    def _run_python(self, obj, code, params, save_func, load_func, delete_func):
        safe_builtins = {
            "len": len, "list": list, "dict": dict, "str": str, "int": int, "float": float,
            "bool": bool, "print": print, "range": range, "sorted": sorted, "sum": sum,
            "min": min, "max": max, "enumerate": enumerate, "isinstance": isinstance,
            "Exception": Exception, "ValueError": ValueError, "KeyError": KeyError,
        }
        scope = {"__builtins__": safe_builtins}
        scope.update(self.injected_globals)
        exec(code, scope)                                    # noqa: S102 - see module docstring
        run = scope.get("run")
        if not callable(run):
            raise HookError("Python hook must define run(obj, params, save, load, delete)")
        return run(obj, params, save_func, load_func, delete_func)

    # ------------------------------------------------------------------ javascript
    def _run_javascript(self, obj, code, params, save_func):
        program = """
const obj = %s;
const params = %s;
const hook = %s;
let result;
try {
  result = (typeof hook === 'function') ? hook(obj, params) : hook;
} catch (e) {
  process.stderr.write('HOOK_ERROR:' + (e && e.message ? e.message : String(e)));
  process.exit(2);
}
process.stdout.write('__RESULT__' + JSON.stringify(result === undefined ? null : result));
""" % (json.dumps(obj), json.dumps(params), code)

        fd, path = tempfile.mkstemp(suffix=".js")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(program)
            proc = subprocess.run(["node", path], capture_output=True, text=True,
                                  timeout=self.timeout_ms / 1000.0)
        except subprocess.TimeoutExpired:
            raise HookError("JavaScript hook timed out after %d ms" % self.timeout_ms)
        except FileNotFoundError:
            raise HookError("node is not installed")
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass

        if proc.returncode != 0:
            raise HookError("JavaScript hook failed: %s" % (proc.stderr or proc.stdout).strip()[:500])

        marker = "__RESULT__"
        if marker not in proc.stdout:
            raise HookError("JavaScript hook produced no result")
        result = json.loads(proc.stdout.split(marker, 1)[1])

        if isinstance(result, dict) and "updatedObject" in result:
            save_func(result["updatedObject"])
        return result
