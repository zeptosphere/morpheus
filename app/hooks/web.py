"""Search and page fetching, from the same provider as the model.

DeepSeek exposes both as ordinary JSON endpoints behind the same key:
`POST /v1/tools/search` finds pages, `POST /v1/tools/fetch` returns a page as
Markdown. That means a hook can discover a page it was never told about, and read
it without hand-stripping HTML — which is what made the first version guess.
"""
import json
import urllib.error
import urllib.request


class WebError(Exception):
    pass


def _context():
    try:
        import ssl

        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return None


def _post(base_url, api_key, path, payload, timeout=40):
    request = urllib.request.Request(
        base_url + path,
        data=json.dumps(payload).encode(),
        headers={"Authorization": "Bearer " + api_key, "Content-Type": "application/json"},
    )
    options = {}
    context = _context()
    if context is not None:
        options["context"] = context
    try:
        with urllib.request.urlopen(request, timeout=timeout, **options) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as exc:
        raise WebError("%s answered %d: %s" % (path, exc.code, exc.read()[:200].decode("utf-8", "replace")))
    except Exception as exc:
        raise WebError("%s failed: %s" % (path, str(exc)[:160]))


def make_search(config):
    base_url = (getattr(config, "llm_base_url", "") or "https://api.deepseek.com").rstrip("/")
    api_key = getattr(config, "llm_api_key", "") or ""
    default_count = int(getattr(config, "search_count", 8) or 8)

    def search(query, count=None, need_content=False):
        """Find pages. Returns {results: [{title, url, summary, date, content}], query}."""
        if not api_key:
            raise WebError("search: no API key is configured on the server")
        payload = {"query": str(query)[:128], "count": int(count or default_count),
                   "need_content": bool(need_content)}
        body = _post(base_url, api_key, "/v1/tools/search", payload)
        results = []
        for item in body.get("results") or []:
            results.append({
                "title": item.get("title"),
                "url": item.get("url"),
                "summary": item.get("summary") or item.get("snippet"),
                "date": item.get("date"),
                "site": item.get("site_name"),
                "content": item.get("content") if need_content else None,
            })
        search.last = {"query": str(query), "results": len(results)}
        return {"query": str(query), "results": results, "count": len(results)}

    search.last = {}
    return search


def make_fetch(config):
    base_url = (getattr(config, "llm_base_url", "") or "https://api.deepseek.com").rstrip("/")
    api_key = getattr(config, "llm_api_key", "") or ""
    limit = int(getattr(config, "fetch_max_chars", 12000) or 12000)

    def fetch_page(url):
        """One page, as Markdown. Truncated: a hook does not need a whole newspaper."""
        if not api_key:
            raise WebError("fetch_page: no API key is configured on the server")
        target = str(url)
        if not target.startswith(("http://", "https://")):
            raise WebError("fetch_page: only http:// and https:// are allowed")
        body = _post(base_url, api_key, "/v1/tools/fetch", {"url": target})
        text = body.get("content") or ""
        fetch_page.last = {"url": target, "chars": len(text), "title": body.get("title")}
        return text[:limit]

    fetch_page.last = {}
    return fetch_page
