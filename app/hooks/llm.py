"""A hook's way to ask a model a question.

A hook cannot import, so this is injected the same way `http_get` is: a function in
scope, with the credentials behind it rather than in reach of the object. The key
lives in the server's config; a hook sees a function and a token count, never a
secret.

Deliberately narrow: one provider, one model (allowlisted), a token ceiling, a
timeout, and a usage record the caller can write onto its object.
"""
import json
import urllib.error
import urllib.request

# The engine's own helpers are re-exported here because api.py has always imported
# them from this module; the model call is what is new.
from .engine import check_hooks, http_get  # noqa: F401


class LLMError(Exception):
    pass


def make_llm(config):
    base_url = (getattr(config, "llm_base_url", "") or "https://api.deepseek.com").rstrip("/")
    default_model = getattr(config, "llm_model", "") or "deepseek-chat"
    api_key = getattr(config, "llm_api_key", "") or ""
    default_max = int(getattr(config, "llm_max_tokens", 700) or 700)
    timeout = float(getattr(config, "llm_timeout", 40) or 40)
    allowed = {m.strip() for m in (getattr(config, "llm_models", "") or default_model).split(",") if m.strip()}

    def llm(prompt, system=None, max_tokens=None, model=None, temperature=0.2, web=False, images=None):
        """Ask the model. Returns text. `llm.last` says what it cost.

        `images` is an optional list of data URLs (data:image/...;base64,...) or
        https URLs; the caller decides which images are safe to attach.
        """
        if not api_key:
            raise LLMError("llm: no API key is configured on the server")
        # web=True declares DeepSeek's own server tools: the model decides what to
        # search, searching and reading happen on their side, nothing runs here.
        chosen = model or ("deepseek-flash" if web else default_model)
        if chosen not in allowed:
            raise LLMError("llm: model %r is not in the allowlist (%s)" % (chosen, ", ".join(sorted(allowed))))

        messages = []
        if system:
            messages.append({"role": "system", "content": str(system)})
        if images and not web:
            content = [{"type": "text", "text": str(prompt)}]
            for img in images:
                url = img.get("dataUrl") or img.get("url") if isinstance(img, dict) else img
                if not isinstance(url, str):
                    continue
                if not (url.startswith("data:image/") or url.startswith("https://") or url.startswith("http://")):
                    continue
                content.append({"type": "image_url", "image_url": {"url": url}})
            messages.append({"role": "user", "content": content})
        else:
            messages.append({"role": "user", "content": str(prompt)})

        payload = {"model": chosen, "messages": messages, "temperature": float(temperature),
                   "max_tokens": int(max_tokens or default_max), "stream": False}
        if web:
            payload["tools"] = [{"type": "deepseek_web_search"}, {"type": "deepseek_read_url"}]
            # thinking off for plain search: reasoning would eat the token budget and
            # leave the content empty, which is how the first attempt returned nothing
            payload["thinking"] = {"type": "disabled"}
            payload.pop("temperature", None)
        request = urllib.request.Request(
            base_url + "/chat/completions",
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json", "Authorization": "Bearer " + api_key},
        )
        # the python.org build ships no CA store: a terminal run verifies, a launchd
        # service does not. certifi is the same source the hook engine uses.
        options = {}
        try:
            import ssl

            import certifi
            options["context"] = ssl.create_default_context(cafile=certifi.where())
        except Exception:
            options = {}
        try:
            with urllib.request.urlopen(request, timeout=timeout, **options) as response:
                body = json.loads(response.read())
        except urllib.error.HTTPError as exc:
            raise LLMError("llm: the provider answered %d: %s" % (exc.code, exc.read()[:200].decode("utf-8", "replace")))
        except Exception as exc:
            raise LLMError("llm: request failed: %s" % str(exc)[:160])

        try:
            choice = body["choices"][0]
            message = choice.get("message") or {}
            text = message.get("content") or ""
        except Exception:
            raise LLMError("llm: unexpected answer from the provider")

        if not str(text).strip():
            reason = choice.get("finish_reason")
            thinking = (message.get("reasoning_content") or "")[:160]
            raise LLMError("llm: the model returned no content (finish_reason=%s, reasoning=%r)" % (reason, thinking))

        usage = body.get("usage") or {}
        llm.last = {
            "model": chosen,
            "promptTokens": usage.get("prompt_tokens"),
            "completionTokens": usage.get("completion_tokens"),
            "totalTokens": usage.get("total_tokens"),
            "cachedTokens": usage.get("prompt_cache_hit_tokens"),
            "toolUse": usage.get("server_tool_use"),
            "images": len(images) if images and not web else 0,
        }
        return text

    llm.last = {}
    return llm
