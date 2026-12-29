"""Local HTTP server, REST API, safe HTML proxy, and static UI host for Prizm Browser."""

from __future__ import annotations

import html as html_mod
import json
import mimetypes
import re
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from prism import __version__
from prism.core.blocker import AdBlocker
from prism.core.fetcher import Fetcher, resolve_input
from prism.core.storage import ProfileStore
from prism.engine import PrismEngine

WEB_DIR = Path(__file__).parent / "web"

LINK_REWRITE_RE = re.compile(
    r"""(?P<prefix>\b(?:href|action)\s*=\s*)(?P<quote>["'])(?P<val>[^"']+)(?P=quote)""",
    re.IGNORECASE,
)
SRC_REWRITE_RE = re.compile(
    r"""(?P<prefix>\bsrc\s*=\s*)(?P<quote>["'])(?P<val>[^"']+)(?P=quote)""",
    re.IGNORECASE,
)
CSS_URL_RE = re.compile(r"""url\(\s*(?P<quote>["']?)(?P<val>[^"')]+)(?P=quote)\s*\)""", re.IGNORECASE)
META_CSP_RE = re.compile(
    r"""<meta\b[^>]*http-equiv\s*=\s*["']?(?:content-security-policy|x-frame-options)["']?[^>]*>""",
    re.IGNORECASE,
)
BASE_TAG_RE = re.compile(r"""<base\b[^>]*>""", re.IGNORECASE)
SRCSET_RE = re.compile(r"""\bsrcset\s*=\s*(?P<quote>["'])(?P<val>[^"']+)(?P=quote)""", re.IGNORECASE)


def rewrite_html_for_proxy(html: str, base_url: str, incognito: bool = False) -> str:
    """Rewrite links and asset URLs so proxied pages stay navigable inside the iframe."""
    inc_flag = "&incognito=1" if incognito else ""

    def _rewrite_link(match: re.Match[str]) -> str:
        prefix, quote, val = match.group("prefix"), match.group("quote"), match.group("val")
        if val.startswith(("#", "javascript:", "mailto:", "tel:", "data:", "prism://")):
            return match.group(0)
        abs_url = urllib.parse.urljoin(base_url, val)
        proxied = f"/api/proxy?url={urllib.parse.quote(abs_url, safe='')}{inc_flag}"
        return f"{prefix}{quote}{proxied}{quote}"

    def _rewrite_src(match: re.Match[str]) -> str:
        prefix, quote, val = match.group("prefix"), match.group("quote"), match.group("val")
        if val.startswith(("data:", "blob:", "about:", "/api/")):
            return match.group(0)
        abs_url = urllib.parse.urljoin(base_url, val)
        if abs_url.startswith(("http://", "https://")):
            return f"{prefix}{quote}{abs_url}{quote}"
        return match.group(0)

    def _rewrite_css_url(match: re.Match[str]) -> str:
        quote, val = match.group("quote"), match.group("val").strip()
        if not val or val.startswith(("data:", "blob:", "#", "http://", "https://")):
            return match.group(0)
        abs_url = urllib.parse.urljoin(base_url, val)
        return f"url({quote}{abs_url}{quote})"

    def _rewrite_srcset(match: re.Match[str]) -> str:
        quote, val = match.group("quote"), match.group("val")
        parts = []
        for entry in val.split(","):
            tokens = entry.strip().split()
            if not tokens:
                continue
            tokens[0] = urllib.parse.urljoin(base_url, tokens[0])
            parts.append(" ".join(tokens))
        return f"srcset={quote}{', '.join(parts)}{quote}"

    cleaned = META_CSP_RE.sub("", html)
    cleaned = BASE_TAG_RE.sub("", cleaned)
    rewritten = LINK_REWRITE_RE.sub(_rewrite_link, cleaned)
    rewritten = SRC_REWRITE_RE.sub(_rewrite_src, rewritten)
    rewritten = SRCSET_RE.sub(_rewrite_srcset, rewritten)
    rewritten = CSS_URL_RE.sub(_rewrite_css_url, rewritten)

    # Inject bridge script so clicking links tells parent browser UI to update omnibox/history
    bridge = """<script>
document.addEventListener('click', function(e) {
  var a = e.target.closest('a[href]');
  if (!a) return;
  var href = a.getAttribute('href') || '';
  if (href.startsWith('prism://')) {
    e.preventDefault();
    window.parent.postMessage({type:'prism-navigate', url: href}, '*');
    return;
  }
  if (href.startsWith('/api/proxy?url=')) {
    try {
      var u = new URL(href, location.origin).searchParams.get('url');
      if (u) window.parent.postMessage({type:'prism-proxy-url', url: u, title: document.title}, '*');
    } catch (_) {}
  }
}, true);
window.addEventListener('load', function() {
  window.parent.postMessage({type:'prism-proxy-loaded', title: document.title}, '*');
});
</script>"""
    if "</body>" in rewritten.lower():
        rewritten = re.sub(r"</body>", bridge + "</body>", rewritten, count=1, flags=re.IGNORECASE)
    else:
        rewritten += bridge
    return rewritten


class PrismAppContext:
    """Holds normal persistent profile and ephemeral incognito profile."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        self.store = ProfileStore(db_path=db_path, incognito=False)
        self.blocker = AdBlocker(self.store)
        self.fetcher = Fetcher(self.store, self.blocker)
        self.engine = PrismEngine(store=self.store, blocker=self.blocker)

        # Incognito ephemeral profile — zero disk persistence
        self.incognito_store = ProfileStore(incognito=True, seed_from=self.store)
        self.incognito_blocker = AdBlocker(self.incognito_store)
        self.incognito_fetcher = Fetcher(self.incognito_store, self.incognito_blocker)
        self.incognito_engine = PrismEngine(store=self.incognito_store, blocker=self.incognito_blocker)

    def pick(self, incognito: bool) -> tuple[ProfileStore, AdBlocker, Fetcher, PrismEngine]:
        if incognito:
            return (
                self.incognito_store,
                self.incognito_blocker,
                self.incognito_fetcher,
                self.incognito_engine,
            )
        return self.store, self.blocker, self.fetcher, self.engine

    def reset_incognito(self) -> None:
        self.incognito_store.close()
        self.incognito_store = ProfileStore(incognito=True, seed_from=self.store)
        self.incognito_blocker = AdBlocker(self.incognito_store)
        self.incognito_fetcher = Fetcher(self.incognito_store, self.incognito_blocker)
        self.incognito_engine = PrismEngine(store=self.incognito_store, blocker=self.incognito_blocker)

    def sync_blockers(self) -> None:
        self.blocker.reload()
        self.incognito_blocker.reload()

    def close(self) -> None:
        self.store.close()
        self.incognito_store.close()


def _make_handler(ctx: PrismAppContext) -> type[BaseHTTPRequestHandler]:
    class PrismRequestHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return  # Keep terminal output crisp

        def _send_json(self, data: Any, status: int = 200) -> None:
            payload = json.dumps(data).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(payload)

        def _send_html(self, html: str, status: int = 200, allow_frame: bool = True) -> None:
            payload = html.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            if allow_frame:
                self.send_header("X-Frame-Options", "SAMEORIGIN")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(payload)

        def _read_json(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0") or "0")
            if length <= 0:
                return {}
            raw = self.rfile.read(min(length, 4 * 1024 * 1024))
            try:
                return json.loads(raw.decode("utf-8"))
            except json.JSONDecodeError:
                return {}

        def _is_incognito(self, query: dict[str, list[str]], body: dict[str, Any] | None = None) -> bool:
            if body and body.get("incognito"):
                return True
            val = (query.get("incognito", ["0"])[0] or "0").lower()
            return val in {"1", "true", "yes"}

        def do_GET(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            query = urllib.parse.parse_qs(parsed.query)
            incognito = self._is_incognito(query)
            store, blocker, fetcher, engine = ctx.pick(incognito)

            # ── API Routes ────────────────────────────────────────────────
            if path == "/api/health":
                return self._send_json({"ok": True, "app": "Prizm Browser", "version": __version__})

            if path == "/api/bootstrap":
                return self._send_json(
                    {
                        "settings": store.get_settings(),
                        "shortcuts": store.list_shortcuts(),
                        "bookmarks": store.list_bookmarks(),
                        "stats": store.stats(),
                        "shield": {
                            "enabled": blocker.enabled,
                            "rule_count": blocker.rule_count,
                            "session_blocked": blocker.session_blocked_count,
                            "custom_rules": store.list_custom_block_rules(),
                            "allowlist": store.list_allowlist(),
                        },
                    }
                )

            if path == "/api/engine/load":
                raw_url = query.get("url", ["prism://newtab"])[0]
                width = float(query.get("width", ["860"])[0] or "860")
                width = max(320.0, min(2000.0, width))
                theme = query.get("theme", [str(store.get_setting("theme", "dark"))])[0]
                include_svg = query.get("svg", ["0"])[0] == "1"
                record = query.get("record", ["1"])[0] != "0"
                page = engine.load(raw_url, viewport_width=width, theme=theme, record_history=record)
                data = page.to_api_dict(include_svg=include_svg)
                data["bookmarked"] = store.is_bookmarked(page.final_url)
                data["incognito"] = incognito
                data["shield_enabled"] = blocker.enabled
                data["host_allowlisted"] = blocker.is_host_allowlisted(
                    (urllib.parse.urlparse(page.final_url).hostname or "").lower()
                )
                return self._send_json(data)

            if path == "/api/engine/svg":
                raw_url = query.get("url", ["prism://engine-demo"])[0]
                width = max(320.0, min(2000.0, float(query.get("width", ["860"])[0] or "860")))
                page = engine.load(raw_url, viewport_width=width, record_history=False)
                svg = page.to_svg().encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "image/svg+xml; charset=utf-8")
                self.send_header("Content-Length", str(len(svg)))
                self.end_headers()
                self.wfile.write(svg)
                return

            if path == "/api/proxy":
                raw_url = query.get("url", ["prism://welcome"])[0]
                normalized = resolve_input(raw_url, str(store.get_setting("search_engine")))
                res = fetcher.fetch(normalized, resource_type="document")
                page_host = (urllib.parse.urlparse(res.final_url).hostname or "").lower()
                sanitized, blocked_items = blocker.sanitize_html(res.text, res.final_url, page_host=page_host)
                if not res.error and not res.final_url.startswith("data:") and query.get("record", ["0"])[0] == "1":
                    title_match = re.search(r"<title[^>]*>(.*?)</title>", sanitized, re.IGNORECASE | re.DOTALL)
                    title = html_mod.unescape(title_match.group(1).strip()) if title_match else res.final_url
                    store.record_history(title=title, url=res.final_url, mode="proxy", blocked_count=len(blocked_items))
                if "html" in res.content_type or sanitized.lstrip().startswith("<"):
                    output = rewrite_html_for_proxy(sanitized, res.final_url, incognito=incognito)
                else:
                    output = f"<html><body><pre>{html_mod.escape(sanitized)}</pre></body></html>"
                return self._send_html(output, status=res.status if res.status >= 100 else 502)

            if path == "/api/suggest":
                q = query.get("q", [""])[0]
                return self._send_json({"suggestions": store.suggest(q, limit=8)})

            if path == "/api/bookmarks":
                q = query.get("q", [""])[0]
                return self._send_json({"bookmarks": store.list_bookmarks(query=q)})

            if path == "/api/history":
                q = query.get("q", [""])[0]
                limit = int(query.get("limit", ["200"])[0] or "200")
                return self._send_json({"history": store.list_history(query=q, limit=limit), "incognito": incognito})

            if path == "/api/downloads":
                return self._send_json(
                    {
                        "downloads": store.list_downloads(),
                        "downloads_dir": str(store.get_setting("downloads_dir", "")),
                    }
                )

            if path == "/api/blocked":
                return self._send_json(
                    {
                        "enabled": blocker.enabled,
                        "rule_count": blocker.rule_count,
                        "session_blocked": blocker.session_blocked_count,
                        "log": store.list_blocked_log(limit=150),
                        "custom_rules": store.list_custom_block_rules(),
                        "allowlist": store.list_allowlist(),
                    }
                )

            if path == "/api/settings":
                return self._send_json({"settings": store.get_settings(), "shortcuts": store.list_shortcuts()})

            if path == "/api/stats":
                return self._send_json({"stats": store.stats(), "session_blocked": blocker.session_blocked_count})

            # ── Static Web UI ─────────────────────────────────────────────
            rel = "index.html" if path in {"/", "/index.html"} else path.lstrip("/")
            if ".." in rel or rel.startswith("/"):
                return self._send_json({"error": "Forbidden"}, status=403)
            target = (WEB_DIR / rel).resolve()
            if not str(target).startswith(str(WEB_DIR.resolve())) or not target.is_file():
                target = WEB_DIR / "index.html"
            raw = target.read_bytes()
            ctype, _ = mimetypes.guess_type(str(target))
            ctype = ctype or "application/octet-stream"
            if ctype.startswith(("text/", "application/javascript")):
                ctype += "; charset=utf-8"
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_POST(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            query = urllib.parse.parse_qs(parsed.query)
            body = self._read_json()
            incognito = self._is_incognito(query, body)
            store, blocker, fetcher, engine = ctx.pick(incognito)

            if path == "/api/engine/render-html":
                html_src = str(body.get("html", ""))
                width = max(320.0, min(2000.0, float(body.get("width", 860))))
                theme = str(body.get("theme", store.get_setting("theme", "dark")))
                base_url = str(body.get("base_url", "prism://sandbox"))
                page = engine.render_html(html_src, base_url=base_url, viewport_width=width, theme=theme)
                return self._send_json(page.to_api_dict(include_svg=bool(body.get("svg"))))

            if path == "/api/bookmarks/toggle":
                url = str(body.get("url", "")).strip()
                title = str(body.get("title", url)).strip()
                folder = str(body.get("folder", "Bookmarks Bar")).strip()
                if not url:
                    return self._send_json({"error": "url is required"}, status=400)
                return self._send_json(store.toggle_bookmark(title, url, folder))

            if path == "/api/bookmarks":
                url = str(body.get("url", "")).strip()
                title = str(body.get("title", url)).strip()
                folder = str(body.get("folder", "Bookmarks Bar")).strip()
                if not url:
                    return self._send_json({"error": "url is required"}, status=400)
                return self._send_json({"bookmark": store.add_bookmark(title, url, folder)})

            if path == "/api/bookmarks/delete":
                bm_id = body.get("id")
                url = str(body.get("url", ""))
                ok = store.remove_bookmark(url=url, bookmark_id=int(bm_id) if bm_id is not None else None)
                return self._send_json({"deleted": ok})

            if path == "/api/history/clear":
                count = store.clear_history()
                return self._send_json({"cleared": count})

            if path == "/api/history/delete":
                ok = store.delete_history_item(int(body.get("id", 0)))
                return self._send_json({"deleted": ok})

            if path == "/api/history/record":
                url = str(body.get("url", "")).strip()
                title = str(body.get("title", url)).strip()
                mode = str(body.get("mode", "proxy"))
                hid = store.record_history(title, url, mode=mode)
                return self._send_json({"id": hid})

            if path == "/api/downloads":
                url = str(body.get("url", "")).strip()
                filename = body.get("filename")
                if not url:
                    return self._send_json({"error": "url is required"}, status=400)
                result = fetcher.download(url, target_filename=str(filename) if filename else None)
                return self._send_json({"download": result})

            if path == "/api/downloads/delete":
                dl_id = int(body.get("id", 0))
                remove_file = bool(body.get("remove_file", False))
                return self._send_json({"deleted": store.delete_download(dl_id, remove_file=remove_file)})

            if path == "/api/downloads/clear":
                return self._send_json({"cleared": store.clear_downloads()})

            if path == "/api/blocked/toggle":
                enabled = bool(body.get("enabled", not blocker.enabled))
                store.update_settings({"adblock_enabled": enabled})
                if not incognito:
                    ctx.sync_blockers()
                else:
                    blocker.reload()
                return self._send_json({"enabled": blocker.enabled})

            if path == "/api/blocked/allowlist":
                host = str(body.get("host", "")).strip().lower()
                allowed = bool(body.get("allowed", True))
                if not host:
                    return self._send_json({"error": "host is required"}, status=400)
                store.set_allowlisted(host, allowed)
                if not incognito:
                    ctx.sync_blockers()
                else:
                    blocker.reload()
                return self._send_json({"allowlist": store.list_allowlist()})

            if path == "/api/blocked/rules":
                rule = str(body.get("rule", "")).strip()
                if not rule:
                    return self._send_json({"error": "rule is required"}, status=400)
                created = store.add_custom_block_rule(rule)
                if not incognito:
                    ctx.sync_blockers()
                else:
                    blocker.reload()
                return self._send_json({"rule": created, "rule_count": blocker.rule_count})

            if path == "/api/blocked/rules/delete":
                ok = store.delete_custom_block_rule(int(body.get("id", 0)))
                if not incognito:
                    ctx.sync_blockers()
                else:
                    blocker.reload()
                return self._send_json({"deleted": ok, "rule_count": blocker.rule_count})

            if path == "/api/blocked/clear":
                return self._send_json({"cleared": store.clear_blocked_log()})

            if path == "/api/settings":
                updated = store.update_settings(body)
                if not incognito:
                    ctx.sync_blockers()
                else:
                    blocker.reload()
                return self._send_json({"settings": updated})

            if path == "/api/shortcuts":
                title = str(body.get("title", "")).strip()
                url = str(body.get("url", "")).strip()
                icon = str(body.get("icon", "🌐")).strip()
                color = str(body.get("color", "#6366f1")).strip()
                if not url:
                    return self._send_json({"error": "url is required"}, status=400)
                return self._send_json({"shortcut": store.add_shortcut(title or url, url, icon, color)})

            if path == "/api/shortcuts/delete":
                ok = store.delete_shortcut(int(body.get("id", 0)))
                return self._send_json({"deleted": ok})

            if path == "/api/incognito/reset":
                ctx.reset_incognito()
                return self._send_json({"ok": True})

            return self._send_json({"error": f"Unknown API endpoint: {path}"}, status=404)

    return PrismRequestHandler


def create_server(
    host: str = "127.0.0.1",
    port: int = 8765,
    db_path: str | Path | None = None,
) -> tuple[ThreadingHTTPServer, PrismAppContext]:
    ctx = PrismAppContext(db_path=db_path)
    server = ThreadingHTTPServer((host, port), _make_handler(ctx))
    server.daemon_threads = True
    return server, ctx


def run_web_server(
    host: str = "127.0.0.1",
    port: int = 8765,
    db_path: str | Path | None = None,
    open_browser: bool = False,
) -> None:
    server, ctx = create_server(host=host, port=port, db_path=db_path)
    actual_port = server.server_address[1]
    url = f"http://{host}:{actual_port}"
    print(f"Prizm Browser Web UI running at {url}")
    print("Press Ctrl+C to stop.")
    if open_browser:
        import webbrowser

        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down Prizm Browser...")
    finally:
        server.server_close()
        ctx.close()
