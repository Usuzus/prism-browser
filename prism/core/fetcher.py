"""HTTP/HTTPS, local file, data, and prism:// page fetcher + download manager."""

from __future__ import annotations

import base64
import http.cookiejar
import mimetypes
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .blocker import AdBlocker
    from .storage import ProfileStore

MAX_BODY_BYTES = 5 * 1024 * 1024  # 5 MB safety limit for page parsing
MAX_DOWNLOAD_BYTES = 100 * 1024 * 1024  # 100 MB safety limit
ALLOWED_SCHEMES = {"http", "https", "file", "data", "prism"}


def resolve_input(raw: str, search_engine: str = "https://duckduckgo.com/?q={query}") -> str:
    """Turn omnibox text into a normalized URL or search query URL."""
    text = (raw or "").strip()
    if not text:
        return "prism://newtab"
    if text.startswith(("prism://", "http://", "https://", "file://", "data:")):
        return text
    if text == "about:blank":
        return "data:text/html,<html><body></body></html>"
    if text.startswith("about:"):
        return f"prism://{text[6:]}"
    if os.path.isabs(text) and os.path.exists(text):
        return Path(text).as_uri()
    # localhost or IP address with optional port
    if re.match(r"^(localhost|\d{1,3}(?:\.\d{1,3}){3})(:\d+)?(/.*)?$", text, re.IGNORECASE):
        return f"http://{text}"
    # Looks like a domain name without spaces
    if " " not in text and re.match(r"^[a-zA-Z0-9-]+(\.[a-zA-Z0-9-]+)+([/:?#].*)?$", text):
        return f"https://{text}"
    return search_engine.replace("{query}", urllib.parse.quote_plus(text))


def is_safe_url(url: str) -> bool:
    parsed = urllib.parse.urlparse(url)
    return parsed.scheme.lower() in ALLOWED_SCHEMES


def _sanitize_filename(name: str) -> str:
    base = os.path.basename(urllib.parse.unquote(name or "download"))
    base = re.sub(r"[^a-zA-Z0-9._ -]", "_", base).strip(" .")
    return base or "download"


@dataclass
class FetchResult:
    url: str
    final_url: str
    status: int = 200
    content_type: str = "text/html"
    charset: str = "utf-8"
    headers: dict[str, str] = field(default_factory=dict)
    body: bytes = b""
    text: str = ""
    elapsed_ms: float = 0.0
    error: str = ""
    blocked_rule: str = ""
    stripped_params: list[str] = field(default_factory=list)
    is_internal: bool = False
    network_log: list[dict[str, Any]] = field(default_factory=list)


class Fetcher:
    """Fetches prism://, data:, file://, and HTTP/HTTPS resources with cookie isolation."""

    def __init__(
        self,
        store: "ProfileStore",
        blocker: "AdBlocker",
        timeout: float = 12.0,
    ) -> None:
        self.store = store
        self.blocker = blocker
        self.timeout = timeout
        self.cookie_jar = http.cookiejar.CookieJar()
        self._opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.cookie_jar))

    def _user_agent(self) -> str:
        return str(self.store.get_setting("user_agent", "PrismBrowser/1.0"))

    def fetch(self, url: str, allow_blocked: bool = False, resource_type: str = "document") -> FetchResult:
        t0 = time.perf_counter()
        normalized = resolve_input(url, str(self.store.get_setting("search_engine", "https://duckduckgo.com/?q={query}")))
        parsed = urllib.parse.urlparse(normalized)
        scheme = parsed.scheme.lower()

        if scheme == "prism":
            from prism.pages import render_internal_page

            html, status = render_internal_page(normalized, self.store, self.blocker)
            elapsed = (time.perf_counter() - t0) * 1000
            return FetchResult(
                url=url,
                final_url=normalized,
                status=status,
                content_type="text/html",
                headers={"Content-Type": "text/html; charset=utf-8", "X-Prism-Internal": "1"},
                body=html.encode("utf-8"),
                text=html,
                elapsed_ms=round(elapsed, 2),
                is_internal=True,
                network_log=[
                    {
                        "url": normalized,
                        "type": "internal",
                        "status": status,
                        "blocked": False,
                        "size": len(html.encode("utf-8")),
                        "elapsed_ms": round(elapsed, 2),
                    }
                ],
            )

        if scheme == "data":
            return self._fetch_data(normalized, t0)

        if scheme == "file":
            return self._fetch_file(normalized, t0)

        if scheme not in {"http", "https"}:
            return FetchResult(
                url=url,
                final_url=normalized,
                status=400,
                error=f"Unsupported URL scheme: {scheme or 'none'}",
                text=f"<html><body><h1>Unsupported URL scheme</h1><p>{scheme}</p></body></html>",
            )

        # Strip tracking parameters if enabled
        cleaned_url, stripped = self.blocker.strip_tracking_params(normalized)
        host = (urllib.parse.urlparse(cleaned_url).hostname or "").lower()

        # Check ad/tracker blocker
        if not allow_blocked:
            decision = self.blocker.should_block(cleaned_url, page_host=host, resource_type=resource_type, record=True)
            if decision.blocked:
                elapsed = (time.perf_counter() - t0) * 1000
                msg = f"""<!DOCTYPE html>
<html><head><title>Blocked by Prism Shield</title>
<style>
body {{ font-family: system-ui, sans-serif; background: #14121f; color: #f1f5f9; padding: 48px 24px; }}
.card {{ max-width: 600px; margin: 0 auto; background: #1e1b2e; border: 1px solid #ef4444; border-radius: 12px; padding: 28px; }}
h1 {{ color: #f87171; margin-top: 0; }}
code {{ background: #0f0d1a; padding: 3px 8px; border-radius: 4px; color: #fca5a5; }}
a {{ color: #818cf8; }}
</style></head>
<body><div class="card">
<h1>🛡 Request Blocked</h1>
<p>Prism Shield blocked navigation to <strong>{host}</strong> because it matched filter rule:</p>
<p><code>{decision.rule}</code></p>
<p><a href="prism://blocked">Open Ad Blocker Dashboard</a> · <a href="prism://newtab">Return to New Tab</a></p>
</div></body></html>"""
                return FetchResult(
                    url=url,
                    final_url=cleaned_url,
                    status=403,
                    content_type="text/html",
                    body=msg.encode("utf-8"),
                    text=msg,
                    elapsed_ms=round(elapsed, 2),
                    error=f"Blocked by rule: {decision.rule}",
                    blocked_rule=decision.rule,
                    stripped_params=stripped,
                    network_log=[
                        {
                            "url": cleaned_url,
                            "type": resource_type,
                            "status": 403,
                            "blocked": True,
                            "rule": decision.rule,
                            "size": 0,
                            "elapsed_ms": round(elapsed, 2),
                        }
                    ],
                )

        req = urllib.request.Request(
            cleaned_url,
            headers={
                "User-Agent": self._user_agent(),
                "Accept": "text/html,application/xhtml+xml,text/css,text/plain,*/*;q=0.8",
                "Accept-Language": "en-US,en;q=0.9",
                "DNT": "1",
            },
        )
        try:
            with self._opener.open(req, timeout=self.timeout) as resp:
                raw_bytes = resp.read(MAX_BODY_BYTES)
                status = getattr(resp, "status", 200)
                final_url = resp.geturl()
                headers = dict(resp.info().items())
                ctype = resp.info().get_content_type() or "text/html"
                charset = resp.info().get_content_charset() or "utf-8"
        except urllib.error.HTTPError as exc:
            raw_bytes = exc.read(MAX_BODY_BYTES) if exc.fp else b""
            status = exc.code
            final_url = exc.geturl() or cleaned_url
            headers = dict(exc.headers.items()) if exc.headers else {}
            ctype = exc.headers.get_content_type() if exc.headers else "text/html"
            charset = (exc.headers.get_content_charset() if exc.headers else None) or "utf-8"
            if not raw_bytes:
                raw_bytes = f"<html><body><h1>HTTP {status}</h1><p>{exc.reason}</p></body></html>".encode("utf-8")
        except Exception as exc:
            elapsed = (time.perf_counter() - t0) * 1000
            err_html = f"""<!DOCTYPE html>
<html><head><title>Could not load page</title>
<style>
body {{ font-family: system-ui, sans-serif; background: #0f172a; color: #e2e8f0; padding: 48px 24px; }}
.card {{ max-width: 620px; margin: 0 auto; background: #1e293b; border: 1px solid #334155; border-radius: 12px; padding: 28px; }}
h1 {{ color: #fbbf24; margin-top: 0; }}
code {{ background: #0f172a; padding: 2px 6px; border-radius: 4px; color: #cbd5e1; }}
a {{ color: #38bdf8; }}
</style></head>
<body><div class="card">
<h1>Unable to reach site</h1>
<p>Prism could not load <code>{cleaned_url}</code>.</p>
<p><strong>Reason:</strong> {exc}</p>
<p>You can still explore offline pages like <a href="prism://engine-demo">Engine Demo</a>, <a href="prism://welcome">Welcome</a>, or <a href="prism://newtab">New Tab</a>.</p>
</div></body></html>"""
            return FetchResult(
                url=url,
                final_url=cleaned_url,
                status=0,
                content_type="text/html",
                body=err_html.encode("utf-8"),
                text=err_html,
                elapsed_ms=round(elapsed, 2),
                error=str(exc),
                stripped_params=stripped,
                network_log=[
                    {
                        "url": cleaned_url,
                        "type": resource_type,
                        "status": 0,
                        "blocked": False,
                        "error": str(exc),
                        "size": 0,
                        "elapsed_ms": round(elapsed, 2),
                    }
                ],
            )

        elapsed = (time.perf_counter() - t0) * 1000
        try:
            text = raw_bytes.decode(charset, errors="replace")
        except LookupError:
            text = raw_bytes.decode("utf-8", errors="replace")

        return FetchResult(
            url=url,
            final_url=final_url,
            status=status,
            content_type=ctype,
            charset=charset,
            headers=headers,
            body=raw_bytes,
            text=text,
            elapsed_ms=round(elapsed, 2),
            stripped_params=stripped,
            network_log=[
                {
                    "url": final_url,
                    "type": resource_type,
                    "status": status,
                    "blocked": False,
                    "mime": ctype,
                    "size": len(raw_bytes),
                    "elapsed_ms": round(elapsed, 2),
                }
            ],
        )

    def _fetch_data(self, url: str, t0: float) -> FetchResult:
        rest = url[5:]
        if "," not in rest:
            return FetchResult(url=url, final_url=url, status=400, error="Invalid data URL")
        meta, payload = rest.split(",", 1)
        is_base64 = meta.lower().endswith(";base64")
        if is_base64:
            meta = meta[:-7]
        ctype = meta.split(";")[0].strip() or "text/plain"
        if is_base64:
            raw = base64.b64decode(payload)
        else:
            raw = urllib.parse.unquote_to_bytes(payload)
        text = raw.decode("utf-8", errors="replace")
        elapsed = (time.perf_counter() - t0) * 1000
        return FetchResult(
            url=url,
            final_url=url,
            status=200,
            content_type=ctype,
            body=raw,
            text=text,
            elapsed_ms=round(elapsed, 2),
            network_log=[
                {"url": "data:...", "type": "data", "status": 200, "blocked": False, "size": len(raw), "elapsed_ms": round(elapsed, 2)}
            ],
        )

    def _fetch_file(self, url: str, t0: float) -> FetchResult:
        parsed = urllib.parse.urlparse(url)
        file_path = urllib.request.url2pathname(parsed.path)
        elapsed_start = t0
        if os.path.isdir(file_path):
            entries = sorted(os.listdir(file_path))
            items = "".join(
                f'<li><a href="{Path(file_path, name).as_uri()}">{name}{"/" if os.path.isdir(os.path.join(file_path, name)) else ""}</a></li>'
                for name in entries
            )
            html = f"<!DOCTYPE html><html><head><title>Index of {file_path}</title></head><body><h1>Index of {file_path}</h1><ul>{items}</ul></body></html>"
            raw = html.encode("utf-8")
            elapsed = (time.perf_counter() - elapsed_start) * 1000
            return FetchResult(url=url, final_url=url, status=200, content_type="text/html", body=raw, text=html, elapsed_ms=round(elapsed, 2))
        if not os.path.isfile(file_path):
            elapsed = (time.perf_counter() - elapsed_start) * 1000
            return FetchResult(url=url, final_url=url, status=404, error=f"File not found: {file_path}", text=f"<h1>404 File not found</h1><p>{file_path}</p>", elapsed_ms=round(elapsed, 2))
        raw = Path(file_path).read_bytes()[:MAX_BODY_BYTES]
        ctype, _ = mimetypes.guess_type(file_path)
        ctype = ctype or "text/plain"
        text = raw.decode("utf-8", errors="replace")
        elapsed = (time.perf_counter() - elapsed_start) * 1000
        return FetchResult(
            url=url,
            final_url=url,
            status=200,
            content_type=ctype,
            body=raw,
            text=text,
            elapsed_ms=round(elapsed, 2),
            network_log=[
                {"url": url, "type": "file", "status": 200, "blocked": False, "mime": ctype, "size": len(raw), "elapsed_ms": round(elapsed, 2)}
            ],
        )

    def download(self, url: str, target_filename: str | None = None) -> dict[str, Any]:
        """Download a URL (or prism:// page) to the configured downloads directory."""
        downloads_dir = Path(str(self.store.get_setting("downloads_dir", Path.home() / ".prism-browser" / "downloads")))
        downloads_dir.mkdir(parents=True, exist_ok=True)
        normalized = resolve_input(url)
        parsed = urllib.parse.urlparse(normalized)

        guessed = target_filename or os.path.basename(parsed.path) or (
            f"{parsed.netloc or 'page'}.html" if parsed.scheme == "prism" else "download.html"
        )
        safe_name = _sanitize_filename(guessed)
        dest = downloads_dir / safe_name
        stem, suffix = dest.stem, dest.suffix
        counter = 1
        while dest.exists():
            dest = downloads_dir / f"{stem} ({counter}){suffix}"
            counter += 1

        dl_id = self.store.create_download(normalized, dest.name, str(dest))
        try:
            if parsed.scheme in {"prism", "data", "file"}:
                res = self.fetch(normalized, allow_blocked=True, resource_type="download")
                if res.status >= 400 or res.error:
                    raise RuntimeError(res.error or f"HTTP {res.status}")
                dest.write_bytes(res.body)
                self.store.update_download(
                    dl_id,
                    size_bytes=len(res.body),
                    status="completed",
                    mime_type=res.content_type,
                    finished=True,
                )
            else:
                req = urllib.request.Request(normalized, headers={"User-Agent": self._user_agent()})
                total = 0
                with self._opener.open(req, timeout=self.timeout) as resp, open(dest, "wb") as fp:
                    ctype = resp.info().get_content_type() or "application/octet-stream"
                    while True:
                        chunk = resp.read(65536)
                        if not chunk:
                            break
                        total += len(chunk)
                        if total > MAX_DOWNLOAD_BYTES:
                            raise RuntimeError("Download exceeded 100 MB safety limit")
                        fp.write(chunk)
                self.store.update_download(dl_id, size_bytes=total, status="completed", mime_type=ctype, finished=True)
            return {
                "id": dl_id,
                "url": normalized,
                "filename": dest.name,
                "path": str(dest),
                "size_bytes": dest.stat().st_size,
                "status": "completed",
            }
        except Exception as exc:
            if dest.exists():
                try:
                    dest.unlink()
                except OSError:
                    pass
            self.store.update_download(dl_id, status="failed", error=str(exc), finished=True)
            return {
                "id": dl_id,
                "url": normalized,
                "filename": dest.name,
                "path": str(dest),
                "status": "failed",
                "error": str(exc),
            }
