"""Built-in internal prism:// pages rendered seamlessly in all browser modes."""

from __future__ import annotations

import datetime
import html as html_mod
from typing import TYPE_CHECKING
from urllib.parse import urlparse

if TYPE_CHECKING:
    from prism.core.blocker import AdBlocker
    from prism.core.storage import ProfileStore


def _base_style(dark: bool) -> str:
    if dark:
        return """
        body { background-color: #0b1020; color: #e2e8f0; font-family: system-ui, sans-serif; padding: 24px; margin: 0; }
        h1 { color: #f8fafc; font-size: 28px; margin: 0 0 8px 0; }
        h2 { color: #c7d2fe; font-size: 20px; margin: 18px 0 8px 0; }
        h3 { color: #93c5fd; font-size: 16px; margin: 12px 0 4px 0; }
        p { color: #cbd5e1; margin: 6px 0; }
        a { color: #818cf8; text-decoration: underline; }
        .hero { background-color: #151b33; border: 1px solid #312e81; border-radius: 10px; padding: 20px; margin-bottom: 16px; }
        .card { background-color: #111827; border: 1px solid #1e293b; border-radius: 8px; padding: 14px; margin: 10px 0; }
        .row { display: flex; gap: 10px; margin: 10px 0; }
        .badge { color: #a5b4fc; font-weight: bold; }
        .warn { background-color: #271a1a; border-left: 3px solid #ef4444; padding: 10px 14px; margin: 10px 0; }
        .ok { background-color: #0f2419; border-left: 3px solid #10b981; padding: 10px 14px; margin: 10px 0; }
        .muted { color: #94a3b8; font-size: 13px; }
        table { border: 1px solid #1e293b; margin: 10px 0; }
        th { background-color: #1e293b; color: #f8fafc; padding: 6px 10px; }
        td { padding: 6px 10px; color: #cbd5e1; }
        code { background-color: #1e293b; color: #93c5fd; padding: 2px 5px; border-radius: 3px; }
        """
    return """
    body { background-color: #f8fafc; color: #0f172a; font-family: system-ui, sans-serif; padding: 24px; margin: 0; }
    h1 { color: #0f172a; font-size: 28px; margin: 0 0 8px 0; }
    h2 { color: #3730a3; font-size: 20px; margin: 18px 0 8px 0; }
    h3 { color: #1d4ed8; font-size: 16px; margin: 12px 0 4px 0; }
    p { color: #334155; margin: 6px 0; }
    a { color: #4f46e5; text-decoration: underline; }
    .hero { background-color: #eef2ff; border: 1px solid #c7d2fe; border-radius: 10px; padding: 20px; margin-bottom: 16px; }
    .card { background-color: #ffffff; border: 1px solid #e2e8f0; border-radius: 8px; padding: 14px; margin: 10px 0; }
    .row { display: flex; gap: 10px; margin: 10px 0; }
    .badge { color: #4f46e5; font-weight: bold; }
    .warn { background-color: #fef2f2; border-left: 3px solid #ef4444; padding: 10px 14px; margin: 10px 0; }
    .ok { background-color: #ecfdf5; border-left: 3px solid #10b981; padding: 10px 14px; margin: 10px 0; }
    .muted { color: #64748b; font-size: 13px; }
    table { border: 1px solid #cbd5e1; margin: 10px 0; }
    th { background-color: #e2e8f0; color: #0f172a; padding: 6px 10px; }
    td { padding: 6px 10px; color: #334155; }
    code { background-color: #e2e8f0; color: #0f172a; padding: 2px 5px; border-radius: 3px; }
    """


def _wrap_page(title: str, body: str, dark: bool) -> str:
    return f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<title>{html_mod.escape(title)}</title>
<style>{_base_style(dark)}</style>
</head>
<body>
{body}
</body>
</html>"""


def _fmt_time(ts: float | None) -> str:
    if not ts:
        return "—"
    return datetime.datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M")


def _fmt_bytes(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{n / 1024:.1f} KB"
    return f"{n / (1024 * 1024):.2f} MB"


def render_internal_page(url: str, store: "ProfileStore", blocker: "AdBlocker") -> tuple[str, int]:
    """Render any prism:// internal URL to (html, status_code)."""
    parsed = urlparse(url)
    name = (parsed.netloc or parsed.path.lstrip("/") or "newtab").lower()
    settings = store.get_settings()
    dark = settings.get("theme", "dark") != "light"
    stats = store.stats()

    if name in {"newtab", "home", "start"}:
        greeting = html_mod.escape(str(settings.get("newtab_greeting", "Welcome to Prism")))
        incognito_note = (
            '<div class="warn"><strong>Incognito Tab:</strong> History, cookies, and blocked logs stay strictly in memory and vanish when closed.</div>'
            if store.incognito
            else ""
        )
        shortcuts = store.list_shortcuts()
        links_html = "".join(
            f'<p><span class="badge">{html_mod.escape(s["icon"])}</span> '
            f'<a href="{html_mod.escape(s["url"])}">{html_mod.escape(s["title"])}</a> '
            f'<span class="muted">({html_mod.escape(s["url"])})</span></p>'
            for s in shortcuts
        )
        body = f"""
        <div class="hero">
          <h1>{greeting}</h1>
          <p>Prism Browser combines a from-scratch HTML/CSS/layout engine, a terminal TUI browser, a desktop launcher, and a full modern web browser UI.</p>
          <p class="muted">Shield: {'ON' if blocker.enabled else 'OFF'} · {blocker.rule_count} rules · {stats['blocked_count']} blocked · {stats['history_count']} visited · {stats['bookmarks_count']} bookmarks</p>
        </div>
        {incognito_note}
        <div class="card">
          <h2>Quick Shortcuts</h2>
          {links_html}
        </div>
        <div class="card">
          <h2>Explore Prism Pages</h2>
          <p>
            <a href="prism://engine-demo">Engine Demo</a> ·
            <a href="prism://welcome">Welcome Guide</a> ·
            <a href="prism://bookmarks">Bookmarks</a> ·
            <a href="prism://history">History</a> ·
            <a href="prism://downloads">Downloads</a> ·
            <a href="prism://blocked">Ad Blocker</a> ·
            <a href="prism://settings">Settings</a> ·
            <a href="prism://help">Help</a>
          </p>
        </div>
        """
        return _wrap_page("New Tab — Prism Browser", body, dark), 200

    if name == "welcome":
        body = """
        <div class="hero">
          <h1>Welcome to Prism Browser</h1>
          <p>One modular Python codebase powering <strong>four complete browsing experiences</strong> with zero external installs required.</p>
        </div>
        <div class="row">
          <div class="card">
            <h3>1. Web Browser UI</h3>
            <p>Modern multi-tab browser interface with omnibox, bookmarks bar, downloads, history, incognito tabs, DevTools, and dual Engine/Proxy rendering.</p>
          </div>
          <div class="card">
            <h3>2. From-Scratch Engine</h3>
            <p>Custom HTML tokenizer, DOM builder, CSS parser, specificity cascade, box-model layout engine, and SVG/Canvas/Text painter.</p>
          </div>
        </div>
        <div class="row">
          <div class="card">
            <h3>3. Terminal TUI Browser</h3>
            <p>Interactive curses-based terminal browser with tabs, numbered links, scrolling, bookmarks, history, source viewer, and ad blocking.</p>
          </div>
          <div class="card">
            <h3>4. Desktop App Launcher</h3>
            <p>Auto-selects native PyQt/PySide WebEngine, GTK/WebKit2, Tkinter PrismEngine canvas, or desktop app-window mode.</p>
          </div>
        </div>
        <blockquote>Tip: Try opening <a href="prism://engine-demo">prism://engine-demo</a> and toggle DevTools to inspect the live DOM tree, matched CSS rules, and layout boxes!</blockquote>
        """
        return _wrap_page("Welcome to Prism Browser", body, dark), 200

    if name in {"engine-demo", "demo"}:
        # Deliberately includes sample ad/tracker URLs & ad-banner container so Prism Shield demonstrates live blocking!
        body = """
        <div class="hero">
          <h1>Prism Engine Showcase</h1>
          <p>Everything on this page is parsed, styled, laid out, and painted by Prism's <strong>from-scratch browser engine</strong>.</p>
        </div>
        <script src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js"></script>
        <img src="https://pixel.facebook.com/tr?id=123456" alt="tracker" />
        <div class="ad-banner"><p>Simulated Ad Banner — Prism Shield should block this element!</p></div>
        <div class="card">
          <h2>Typography &amp; Inline Formatting</h2>
          <p>Prism handles <strong>bold text</strong>, <em>italic text</em>, <code>inline code</code>, <mark>highlighted spans</mark>, and clickable <a href="prism://welcome">internal links</a> or <a href="https://example.com">external web links</a>.</p>
          <blockquote>"A browser engine turns plain text bytes into pixels through Tokenize → Parse → Style → Layout → Paint."</blockquote>
        </div>
        <div class="row">
          <div class="card">
            <h3>Ordered Pipeline</h3>
            <ol>
              <li>Fetch bytes &amp; block ads</li>
              <li>Tokenize HTML into DOM</li>
              <li>Parse CSS &amp; cascade styles</li>
              <li>Compute box-model layout</li>
              <li>Paint SVG, Canvas, or ANSI</li>
            </ol>
          </div>
          <div class="card">
            <h3>Engine Features</h3>
            <ul>
              <li>Specificity cascade &amp; inheritance</li>
              <li>Margin, padding &amp; border boxes</li>
              <li>Flex row layout for cards</li>
              <li>Live ad &amp; tracker stripping</li>
              <li>Box-model DevTools inspection</li>
            </ul>
          </div>
        </div>
        <div class="card">
          <h2>Code Block &amp; Table</h2>
          <pre>def render(html, css):
    dom = parse_html(html)
    styles = build_style_tree(dom, [css])
    layout = compute_layout(styles, width=820)
    return build_display_list(layout)</pre>
          <table>
            <tr><th>Stage</th><th>Module</th><th>Output</th></tr>
            <tr><td>HTML Parser</td><td>html_parser.py</td><td>DOMNode tree</td></tr>
            <tr><td>CSS Engine</td><td>css_engine.py</td><td>StyledNode tree</td></tr>
            <tr><td>Layout</td><td>layout.py</td><td>LayoutBox rects</td></tr>
            <tr><td>Painter</td><td>painter.py</td><td>DisplayList / SVG / Text</td></tr>
          </table>
        </div>
        <hr>
        <div class="ok">
          <p><strong>Try DevTools:</strong> Inspect Elements, CSS Rules, Network/Blocked Requests, and Layout Box Overlays to see how Prism rendered this page!</p>
        </div>
        <p><input placeholder="Search Prism..." /> <button>Submit</button></p>
        <img src="prism://sample.png" alt="Sample Placeholder Illustration" />
        <p class="muted">Back to <a href="prism://newtab">New Tab</a> · View <a href="prism://blocked">Blocked Trackers</a></p>
        """
        return _wrap_page("Prism Engine Demo", body, dark), 200

    if name == "bookmarks":
        bms = store.list_bookmarks()
        rows = "".join(
            f'<tr><td><a href="{html_mod.escape(b["url"])}">{html_mod.escape(b["title"])}</a></td>'
            f'<td>{html_mod.escape(b["folder"])}</td><td class="muted">{html_mod.escape(b["url"])}</td></tr>'
            for b in bms
        ) or '<tr><td colspan="3">No bookmarks yet.</td></tr>'
        body = f"""
        <h1>★ Bookmarks</h1>
        <p class="muted">{len(bms)} saved bookmarks</p>
        <table>
          <tr><th>Title</th><th>Folder</th><th>URL</th></tr>
          {rows}
        </table>
        <p><a href="prism://newtab">← Back to New Tab</a></p>
        """
        return _wrap_page("Bookmarks — Prism", body, dark), 200

    if name == "history":
        items = store.list_history(limit=100)
        rows = "".join(
            f'<tr><td class="muted">{_fmt_time(h["visited_at"])}</td>'
            f'<td><a href="{html_mod.escape(h["url"])}">{html_mod.escape(h["title"])}</a></td>'
            f'<td>{html_mod.escape(h["mode"])}</td><td>{h["blocked_count"]}</td></tr>'
            for h in items
        ) or '<tr><td colspan="4">No browsing history recorded yet.</td></tr>'
        note = '<div class="warn"><p>Incognito mode active: only ephemeral tab entries are shown here.</p></div>' if store.incognito else ""
        body = f"""
        <h1>◷ Browsing History</h1>
        {note}
        <p class="muted">Showing last {len(items)} visits</p>
        <table>
          <tr><th>Visited</th><th>Page</th><th>Mode</th><th>Blocked</th></tr>
          {rows}
        </table>
        <p><a href="prism://newtab">← Back to New Tab</a></p>
        """
        return _wrap_page("History — Prism", body, dark), 200

    if name == "downloads":
        items = store.list_downloads(limit=100)
        rows = "".join(
            f'<tr><td>{html_mod.escape(d["filename"])}</td><td>{html_mod.escape(d["status"])}</td>'
            f'<td>{_fmt_bytes(int(d["size_bytes"] or 0))}</td><td class="muted">{_fmt_time(d["started_at"])}</td></tr>'
            for d in items
        ) or '<tr><td colspan="4">No downloads yet.</td></tr>'
        body = f"""
        <h1>↓ Downloads</h1>
        <p class="muted">Download folder: <code>{html_mod.escape(str(settings.get("downloads_dir", "")))}</code></p>
        <table>
          <tr><th>File</th><th>Status</th><th>Size</th><th>Date</th></tr>
          {rows}
        </table>
        <p><a href="prism://newtab">← Back to New Tab</a></p>
        """
        return _wrap_page("Downloads — Prism", body, dark), 200

    if name in {"blocked", "shield", "adblock"}:
        logs = store.list_blocked_log(limit=60)
        rows = "".join(
            f'<tr><td class="muted">{_fmt_time(b["blocked_at"])}</td><td>{html_mod.escape(b["host"])}</td>'
            f'<td>{html_mod.escape(b["resource_type"])}</td><td><code>{html_mod.escape(b["rule"])}</code></td></tr>'
            for b in logs
        ) or '<tr><td colspan="4">No trackers blocked yet. Visit <a href="prism://engine-demo">Engine Demo</a> to test Shield!</td></tr>'
        body = f"""
        <h1>🛡 Prism Shield — Ad &amp; Tracker Blocker</h1>
        <div class="ok">
          <p>Status: <strong>{'Enabled' if blocker.enabled else 'Disabled'}</strong> · Active Rules: <strong>{blocker.rule_count}</strong> · Total Blocked: <strong>{len(logs)}</strong></p>
        </div>
        <h2>Recent Blocked Requests</h2>
        <table>
          <tr><th>Time</th><th>Host</th><th>Type</th><th>Matched Rule</th></tr>
          {rows}
        </table>
        <p><a href="prism://engine-demo">Test Shield on Engine Demo</a> · <a href="prism://newtab">← New Tab</a></p>
        """
        return _wrap_page("Ad Blocker — Prism", body, dark), 200

    if name == "settings":
        rows = "".join(
            f'<tr><td><code>{html_mod.escape(k)}</code></td><td>{html_mod.escape(str(v))}</td></tr>'
            for k, v in sorted(settings.items())
        )
        body = f"""
        <h1>⚙ Settings</h1>
        <p class="muted">Profile storage: <code>{'in-memory (incognito)' if store.incognito else str(store.db_path)}</code></p>
        <table>
          <tr><th>Setting</th><th>Value</th></tr>
          {rows}
        </table>
        <p>In the Web UI, open the Settings panel to toggle Dark/Light theme, accents, New Tab shortcuts, ad blocker, and more interactively.</p>
        <p><a href="prism://newtab">← Back to New Tab</a></p>
        """
        return _wrap_page("Settings — Prism", body, dark), 200

    if name == "help":
        body = """
        <h1>Prism Browser Help &amp; Shortcuts</h1>
        <div class="card">
          <h2>Web Browser UI Shortcuts</h2>
          <ul>
            <li><code>Ctrl+T</code> — New tab</li>
            <li><code>Ctrl+Shift+N</code> — New incognito tab</li>
            <li><code>Ctrl+W</code> — Close active tab</li>
            <li><code>Ctrl+L</code> — Focus address bar</li>
            <li><code>Ctrl+R</code> — Reload page</li>
            <li><code>Ctrl+D</code> — Toggle bookmark</li>
            <li><code>Ctrl+H</code> — Open History</li>
            <li><code>Ctrl+J</code> — Open Downloads</li>
            <li><code>F12</code> / <code>Ctrl+Shift+I</code> — Toggle DevTools</li>
            <li><code>Ctrl+U</code> — View Page Source</li>
          </ul>
        </div>
        <div class="card">
          <h2>Terminal TUI Shortcuts</h2>
          <ul>
            <li><code>g</code> / <code>o</code> / <code>l</code> — Open URL or search</li>
            <li><code>1</code>-<code>9</code> or <code>Enter</code> — Follow numbered link</li>
            <li><code>Tab</code> / <code>Shift+Tab</code> — Select next/prev link</li>
            <li><code>j</code> / <code>k</code> / Arrows / <code>Space</code> — Scroll page</li>
            <li><code>b</code> / <code>f</code> / <code>r</code> — Back / Forward / Reload</li>
            <li><code>t</code> / <code>x</code> / <code>[</code> / <code>]</code> — New / Close / Switch tab</li>
            <li><code>I</code> — Open Incognito tab</li>
            <li><code>d</code> / <code>B</code> / <code>y</code> / <code>D</code> — Bookmark / Bookmarks / History / Downloads</li>
            <li><code>s</code> / <code>i</code> / <code>a</code> / <code>T</code> — Source / Inspector / AdBlock / Theme</li>
            <li><code>q</code> — Quit</li>
          </ul>
        </div>
        <div class="card">
          <h2>CLI Commands</h2>
          <pre>python3 -m prism web
python3 -m prism desktop
python3 -m prism tui [url]
python3 -m prism engine &lt;url&gt; --dump text|dom|css|layout|svg</pre>
        </div>
        """
        return _wrap_page("Help — Prism Browser", body, dark), 200

    body = f"""
    <h1>404 — Unknown internal page</h1>
    <p>No built-in page found for <code>{html_mod.escape(url)}</code>.</p>
    <p><a href="prism://newtab">Return to New Tab</a> · <a href="prism://help">Help</a></p>
    """
    return _wrap_page("Not Found — Prism", body, dark), 404
