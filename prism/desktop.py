"""Prizm desktop app powered by a real Chromium/WebEngine backend (PyQt6/PySide6),
with the PrismEngine canvas and standalone app-window fallbacks."""

from __future__ import annotations

import html as html_mod
import os
import re
import shutil
import subprocess
import sys
import threading
from pathlib import Path

from prism import __version__
from prism.core.blocker import AdBlocker
from prism.core.fetcher import resolve_input
from prism.core.storage import ProfileStore
from prism.engine import PrismEngine


def _binary_works(bin_name: str) -> bool:
    path = shutil.which(bin_name)
    if not path:
        return False
    try:
        res = subprocess.run([path, "--version"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=3)
        return res.returncode == 0
    except Exception:
        return False


def chromium_webengine_backend() -> str | None:
    """Return the installed Qt binding that provides the embedded Chromium engine."""
    for package in ("PyQt6", "PySide6"):
        try:
            __import__(f"{package}.QtWebEngineWidgets")
        except (ImportError, OSError) as exc:
            print(f"{package} QtWebEngine could not be loaded: {exc}", file=sys.stderr)
            continue
        return package
    return None


def detect_backend() -> str:
    """Detect the best available desktop GUI backend on this machine."""
    has_display = bool(
        os.environ.get("DISPLAY")
        or os.environ.get("WAYLAND_DISPLAY")
        or sys.platform in {"darwin", "win32"}
    )
    if not has_display:
        return "headless"
    for mod in ("PyQt6.QtWebEngineWidgets", "PySide6.QtWebEngineWidgets"):
        try:
            __import__(mod)
            return "qt"
        except Exception:
            pass
    for bin_name in ("chromium", "google-chrome", "brave-browser", "msedge", "firefox"):
        if _binary_works(bin_name):
            return f"app:{bin_name}"
    try:
        import tkinter  # noqa: F401

        return "tk"
    except Exception:
        pass
    return "headless"


def _qt_stylesheet(dark: bool, incognito: bool = False) -> str:
    if incognito:
        bg, bar, surf, inp, border, text, muted, accent = (
            "#100d19", "#191326", "#14101f", "#100d19", "#332449", "#f5efff", "#b7a8cb", "#b17cff"
        )
    elif dark:
        bg, bar, surf, inp, border, text, muted, accent = (
            "#090e18", "#101827", "#0c1320", "#101a29", "#243249", "#edf4ff", "#91a1ba", "#8b7cff"
        )
    else:
        bg, bar, surf, inp, border, text, muted, accent = (
            "#edf1f7", "#f8faff", "#ffffff", "#f1f5fb", "#d8e0eb", "#172235", "#66758d", "#6558e8"
        )
    return f"""
        QWidget {{ color: {text}; }}
        QMainWindow, QDialog {{ background: {surf}; }}
        QMenuBar {{ background: {bar}; color: {muted}; border: none; padding: 3px 8px; }}
        QMenuBar::item {{ padding: 5px 9px; border-radius: 6px; }}
        QMenuBar::item:selected, QMenu::item:selected {{ background: {border}; color: {text}; }}
        QMenu {{ background: {bar}; color: {text}; border: 1px solid {border}; padding: 5px; }}
        QMenu::item {{ padding: 7px 28px 7px 10px; border-radius: 5px; }}
        QMenu::separator {{ height: 1px; background: {border}; margin: 5px 7px; }}
        QToolBar {{ background: {bar}; border: none; border-bottom: 1px solid {border}; spacing: 5px; padding: 7px 10px; }}
        QToolButton {{
            background: transparent; color: {muted}; border: none;
            border-radius: 9px; padding: 7px 9px; font-size: 13px; font-weight: 600;
        }}
        QToolButton:hover {{ background: {border}; color: {text}; }}
        QToolButton:pressed {{ background: {accent}; color: white; }}
        QLineEdit {{
            background: {inp}; color: {text}; border: 1px solid {border};
            border-radius: 13px; padding: 8px 14px; font-size: 13px;
        }}
        QLineEdit:focus {{ border: 1px solid {accent}; background: {surf}; }}
        QTabWidget::pane {{ border: none; background: {surf}; }}
        QTabBar {{ background: {bg}; qproperty-drawBase: 0; }}
        QTabBar::tab {{
            background: transparent; color: {muted}; padding: 9px 16px;
            border-top-left-radius: 10px; border-top-right-radius: 10px;
            margin: 3px 2px 0; min-width: 112px; max-width: 240px;
        }}
        QTabBar::tab:selected {{ background: {surf}; color: {text}; font-weight: 600; }}
        QTabBar::tab:hover {{ background: {border}; color: {text}; }}
        QStatusBar {{ background: {bar}; color: {muted}; border-top: 1px solid {border}; font-size: 11px; }}
        QListWidget, QComboBox, QCheckBox {{ background: {inp}; color: {text}; }}
        QListWidget {{ border: 1px solid {border}; border-radius: 9px; padding: 4px; }}
        QListWidget::item {{ padding: 8px; border-radius: 6px; }}
        QListWidget::item:selected {{ background: {accent}; color: white; }}
        QComboBox {{ border: 1px solid {border}; border-radius: 8px; padding: 7px 10px; }}
        QComboBox QAbstractItemView {{ background: {bar}; selection-background-color: {accent}; }}
        QCheckBox {{ spacing: 8px; }}
        QCheckBox::indicator {{ width: 17px; height: 17px; }}
        QProgressBar {{ background: {inp}; color: {text}; border: 1px solid {border}; border-radius: 5px; text-align: center; }}
        QProgressBar::chunk {{ background: {accent}; border-radius: 4px; }}
        QPushButton {{
            background: {accent}; color: #ffffff; border: none;
            border-radius: 8px; padding: 8px 14px; font-weight: 600;
        }}
        QPushButton:hover {{ background: {accent}; }}
    """


def _newtab_html(store: ProfileStore, blocker: AdBlocker, dark: bool, incognito: bool) -> str:
    stats = store.stats()
    shortcuts = store.list_shortcuts()
    bg = "#100d19" if incognito else ("#090e18" if dark else "#edf1f7")
    card = "#171222" if incognito else ("#101a29" if dark else "#ffffff")
    border = "#332449" if incognito else ("#243249" if dark else "#d8e0eb")
    text = "#f5efff" if incognito else ("#edf4ff" if dark else "#172235")
    muted = "#b7a8cb" if incognito else ("#91a1ba" if dark else "#66758d")
    accent = "#b17cff" if incognito else "#8b7cff"
    search_tpl = str(store.get_setting("search_engine", "https://www.google.com/search?q={query}"))
    if "{query}" not in search_tpl or not search_tpl.startswith(("https://", "http://")):
        search_tpl = "https://www.google.com/search?q={query}"
    cards = "".join(
        f'<a class="shortcut" href="{html_mod.escape(s["url"], quote=True)}">'
        f'<div class="shortcut-icon" style="--shortcut-color:{s["color"]}">{html_mod.escape(s["icon"])}</div>'
        f'<span>{html_mod.escape(s["title"])}</span></a>'
        for s in shortcuts
        if s["url"].startswith(("http://", "https://"))
        and (s["color"] if re.fullmatch(r"#[0-9a-fA-F]{6}", s["color"]) else "")
    )
    if not cards:
        for title, url, icon, color in [
            ("DuckDuckGo", "https://duckduckgo.com", "D", "#de5833"),
            ("YouTube", "https://youtube.com", "▶", "#ee3e54"),
            ("GitHub", "https://github.com", "⌘", "#6979ec"),
            ("Wikipedia", "https://wikipedia.org", "W", "#718096"),
            ("Reddit", "https://reddit.com", "r", "#ff7043"),
            ("Proton", "https://proton.me", "P", "#7950d8"),
        ]:
            cards += (
                f'<a class="shortcut" href="{url}">'
                f'<div class="shortcut-icon" style="--shortcut-color:{color}">{icon}</div>'
                f'<span>{title}</span></a>'
            )
    greeting = "Private Incognito Session" if incognito else str(store.get_setting("newtab_greeting", "Prizm Browser"))
    clock = bool(store.get_setting("show_clock", True)) and not incognito
    show_stats = bool(store.get_setting("show_stats", True)) and not incognito
    search_value = html_mod.escape(search_tpl, quote=True)
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="{'dark' if dark or incognito else 'light'}"><title>New tab · Prizm</title>
<style>
  :root {{ color-scheme:{'dark' if dark or incognito else 'light'}; --bg:{bg}; --card:{card}; --border:{border};
           --text:{text}; --muted:{muted}; --accent:{accent}; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; min-height:100vh; font:15px/1.5 Inter,ui-sans-serif,system-ui,-apple-system,sans-serif;
          color:var(--text); background:radial-gradient(ellipse at 50% 20%,{('#281a3e' if incognito else '#182443') if dark or incognito else '#e2e9fb'} 0,transparent 42%),var(--bg); }}
  main {{ width:min(900px,calc(100% - 48px)); margin:0 auto; padding:clamp(42px,9vh,100px) 0 50px; }}
  header {{ display:flex; justify-content:space-between; align-items:center; margin-bottom:54px; }}
  .brand {{ display:flex; align-items:center; gap:11px; color:var(--text); text-decoration:none; font-weight:750; letter-spacing:-.03em; }}
  .mark {{ display:grid; place-items:center; width:36px; height:36px; border-radius:12px; color:white; font-size:18px;
           background:linear-gradient(140deg,#7774ff,#bb6df5 58%,#f06a9b); box-shadow:0 8px 24px #7568ff44; }}
  .brand-name {{ font-size:16px; }} .edition {{ color:var(--muted); font-size:11px; font-weight:600; letter-spacing:.1em; text-transform:uppercase; }}
  .privacy {{ display:flex; align-items:center; gap:8px; color:var(--muted); font-size:12px; }}
  .pulse {{ width:8px; height:8px; border-radius:50%; background:{'#c084fc' if incognito else ('#5bdb9b' if blocker.enabled else '#f2b34a')}; box-shadow:0 0 14px currentColor; }}
  .hero {{ max-width:690px; margin:0 auto 38px; text-align:center; }}
  .eyebrow {{ color:var(--accent); font-size:12px; font-weight:750; letter-spacing:.14em; text-transform:uppercase; }}
  h1 {{ margin:10px 0 5px; font-size:clamp(34px,6vw,54px); line-height:1.1; letter-spacing:-.055em; }}
  .date {{ min-height:24px; margin:0 0 27px; color:var(--muted); font-size:14px; }}
  .search {{ display:flex; align-items:center; gap:12px; padding:7px 8px 7px 17px; border:1px solid var(--border);
             border-radius:17px; background:var(--card); box-shadow:0 16px 50px #02061726; transition:.2s ease; }}
  .search:focus-within {{ border-color:var(--accent); box-shadow:0 0 0 4px color-mix(in srgb,var(--accent) 18%,transparent),0 18px 45px #02061726; }}
  .search-icon {{ color:var(--muted); font-size:20px; }}
  #q {{ flex:1; width:0; padding:12px 0; border:0; outline:0; color:var(--text); background:transparent; font:inherit; font-size:16px; }}
  #q::placeholder {{ color:var(--muted); }}
  .search button {{ border:0; border-radius:11px; padding:11px 18px; color:#fff; background:var(--accent); font:inherit; font-size:13px; font-weight:700; cursor:pointer; }}
  .hint {{ margin:12px 0 0; color:var(--muted); font-size:12px; }}
  .section-head {{ display:flex; justify-content:space-between; align-items:center; margin:0 0 14px; }}
  h2 {{ margin:0; color:var(--muted); font-size:12px; font-weight:750; letter-spacing:.12em; text-transform:uppercase; }}
  .grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(112px,1fr)); gap:12px; }}
  .shortcut {{ display:flex; align-items:center; gap:11px; min-width:0; padding:13px; border:1px solid var(--border);
               border-radius:14px; color:var(--text); background:var(--card); text-decoration:none; font-size:13px; font-weight:600;
               transition:transform .18s,border-color .18s,background .18s; }}
  .shortcut:hover {{ transform:translateY(-2px); border-color:var(--accent); }}
  .shortcut span {{ overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }}
  .shortcut-icon {{ display:grid; place-items:center; flex:0 0 34px; height:34px; border-radius:11px; color:white;
                    background:var(--shortcut-color); font-size:15px; font-weight:800; }}
  .stats {{ display:flex; justify-content:center; flex-wrap:wrap; gap:10px; margin-top:34px; }}
  .stat {{ padding:8px 13px; border:1px solid var(--border); border-radius:999px; color:var(--muted); background:var(--card); font-size:12px; }}
  .stat b {{ color:var(--text); font-weight:700; }}
  footer {{ margin-top:55px; color:var(--muted); text-align:center; font-size:11px; }}
  @media(max-width:560px) {{ main {{ width:calc(100% - 30px); padding-top:32px; }} header {{ margin-bottom:48px; }}
    .edition {{ display:none; }} .search {{ gap:8px; }} .search button {{ padding:10px 12px; }} }}
</style></head>
<body><main>
  <header><a class="brand" href="#"><span class="mark">◆</span><span><span class="brand-name">Prizm</span><br><span class="edition">Chromium edition</span></span></a>
    <div class="privacy"><span class="pulse"></span>{'Private session' if incognito else ('Shield active' if blocker.enabled else 'Shield paused')}</div></header>
  <section class="hero"><div class="eyebrow">{'Private browsing' if incognito else 'A clearer way to browse'}</div>
    <h1>{html_mod.escape(greeting)}</h1><p class="date" id="date"></p>
    <form class="search" id="search-form"><span class="search-icon">⌕</span>
      <input id="q" type="search" autocomplete="off" placeholder="Search or enter a web address" autofocus>
      <input id="search-template" type="hidden" value="{search_value}">
      <button type="submit">Search <span aria-hidden="true">↗</span></button>
    </form><p class="hint">Press <kbd>Ctrl</kbd> + <kbd>L</kbd> to jump to the address bar</p>
  </section>
  <section><div class="section-head"><h2>Your shortcuts</h2><h2>{'Private tab' if incognito else 'Quick access'}</h2></div>
    <div class="grid">{cards}</div>
  </section>
  {f'<section class="stats"><div class="stat">🛡 <b>{stats["blocked_count"]:,}</b> trackers blocked</div><div class="stat">◷ <b>{stats["history_count"]:,}</b> visits</div><div class="stat">★ <b>{stats["bookmarks_count"]:,}</b> bookmarks</div></section>' if show_stats else ''}
  <footer>Built for focus · Powered by Chromium</footer>
</main>
<script>
  const dateNode=document.getElementById('date');
  const updateClock=()=>{{const now=new Date();const options={{weekday:'long',month:'long',day:'numeric'}};const date=now.toLocaleDateString(undefined,options);const time=now.toLocaleTimeString(undefined,{{hour:'numeric',minute:'2-digit'}});dateNode.textContent={str(clock).lower()}?`${{date}} · ${{time}}`:date;}};
  updateClock();setInterval(updateClock,30000);
  document.getElementById('search-form').addEventListener('submit',event=>{{event.preventDefault();const query=document.getElementById('q').value.trim();if(!query)return;const template=document.getElementById('search-template').value;location.href=template.replace('{{query}}',encodeURIComponent(query));}});
</script></body></html>"""


def _launch_qt(start_url: str = "prism://newtab", window_title: str = "Prizm Browser") -> None:
    """Launch a full native Chromium/WebEngine desktop browser with tabs, incognito, Shield, and DevTools."""
    try:
        from PyQt6.QtCore import QPointF, QSize, QStringListModel, QUrl, Qt
        from PyQt6.QtGui import QAction, QColor, QDesktopServices, QIcon, QKeySequence, QLinearGradient, QPainter, QPixmap, QPolygonF
        from PyQt6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineUrlRequestInterceptor
        from PyQt6.QtWebEngineWidgets import QWebEngineView
        from PyQt6.QtWidgets import (
            QApplication,
            QCheckBox,
            QComboBox,
            QDialog,
            QDialogButtonBox,
            QFileDialog,
            QFormLayout,
            QHBoxLayout,
            QLabel,
            QLineEdit,
            QListWidget,
            QListWidgetItem,
            QMainWindow,
            QMenu,
            QMessageBox,
            QPushButton,
            QCompleter,
            QTabWidget,
            QToolBar,
            QWidget,
            QVBoxLayout,
        )
    except ImportError:
        from PySide6.QtCore import QPointF, QSize, QStringListModel, QUrl, Qt  # type: ignore
        from PySide6.QtGui import (  # type: ignore
            QAction,
            QColor,
            QDesktopServices,
            QIcon,
            QKeySequence,
            QLinearGradient,
            QPainter,
            QPixmap,
            QPolygonF,
        )
        from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineUrlRequestInterceptor  # type: ignore
        from PySide6.QtWebEngineWidgets import QWebEngineView  # type: ignore
        from PySide6.QtWidgets import (  # type: ignore
            QApplication,
            QCheckBox,
            QComboBox,
            QDialog,
            QDialogButtonBox,
            QFileDialog,
            QFormLayout,
            QHBoxLayout,
            QLabel,
            QLineEdit,
            QListWidget,
            QListWidgetItem,
            QMainWindow,
            QMenu,
            QMessageBox,
            QPushButton,
            QCompleter,
            QTabWidget,
            QToolBar,
            QWidget,
            QVBoxLayout,
        )

    store = ProfileStore()
    blocker = AdBlocker(store)
    incognito_store = ProfileStore(incognito=True, seed_from=store)
    incognito_blocker = AdBlocker(incognito_store)
    dark = [store.get_setting("theme", "dark") != "light"]
    downloads_dir = Path(str(store.get_setting("downloads_dir", Path.home() / "Downloads")))
    downloads_dir.mkdir(parents=True, exist_ok=True)

    app = QApplication(sys.argv)
    app.setApplicationName(window_title)
    app.setApplicationVersion(__version__)
    app.setOrganizationName("Abdelrahman HomeLabs")
    app.setStyle("Fusion")

    icon_image = QPixmap(64, 64)
    icon_image.fill(Qt.GlobalColor.transparent)
    icon_painter = QPainter(icon_image)
    icon_painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    icon_painter.setPen(Qt.PenStyle.NoPen)
    icon_painter.setBrush(QColor("#0f1320"))
    icon_painter.drawRoundedRect(0, 0, 64, 64, 16, 16)
    icon_gradient = QLinearGradient(10, 8, 54, 56)
    icon_gradient.setColorAt(0, QColor("#6366f1"))
    icon_gradient.setColorAt(0.55, QColor("#a855f7"))
    icon_gradient.setColorAt(1, QColor("#ec4899"))
    icon_painter.setBrush(icon_gradient)
    icon_painter.drawPolygon(
        QPolygonF([QPointF(32, 8), QPointF(54, 32), QPointF(32, 56), QPointF(10, 32)])
    )
    icon_painter.setBrush(QColor(15, 19, 32, 72))
    icon_painter.drawPolygon(QPolygonF([QPointF(32, 16), QPointF(46, 32), QPointF(32, 48), QPointF(18, 32)]))
    icon_painter.end()
    app.setWindowIcon(QIcon(icon_image))

    class PrismInterceptor(QWebEngineUrlRequestInterceptor):
        def __init__(self, request_blocker: AdBlocker) -> None:
            super().__init__()
            self.request_blocker = request_blocker

        def interceptRequest(self, info) -> None:  # noqa: N802
            url = info.requestUrl().toString()
            first_party = info.firstPartyUrl().host()
            if self.request_blocker.should_block(url, page_host=first_party, record=True).blocked:
                info.block(True)

    interceptor = PrismInterceptor(blocker)
    incognito_interceptor = PrismInterceptor(incognito_blocker)
    main_profile = QWebEngineProfile.defaultProfile()
    main_profile.setUrlRequestInterceptor(interceptor)

    # Off-the-record profile for true Incognito tabs (no cookies, cache, or history persisted)
    incognito_profile = QWebEngineProfile()
    incognito_profile.setUrlRequestInterceptor(incognito_interceptor)

    win = QMainWindow()
    win.setWindowTitle(window_title)
    win.setWindowIcon(QIcon(icon_image))
    win.resize(1280, 860)
    win.setMinimumSize(850, 560)
    win.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)

    tabs = QTabWidget()
    tabs.setTabsClosable(True)
    tabs.setMovable(True)
    tabs.setDocumentMode(True)

    center = QWidget()
    center_layout = QVBoxLayout(center)
    center_layout.setContentsMargins(0, 0, 0, 0)
    center_layout.setSpacing(0)
    center_layout.addWidget(tabs, 1)
    find_bar = QWidget()
    find_layout = QHBoxLayout(find_bar)
    find_layout.setContentsMargins(12, 8, 12, 8)
    find_layout.setSpacing(8)
    find_input = QLineEdit()
    find_input.setPlaceholderText("Find in page")
    find_result = QLabel("")
    find_close = QPushButton("Close")
    find_close.setFlat(True)
    find_layout.addWidget(find_input, 1)
    find_layout.addWidget(find_result)
    find_layout.addWidget(find_close)
    find_bar.hide()
    center_layout.addWidget(find_bar)
    win.setCentralWidget(center)

    tb = QToolBar("Navigation")
    tb.setMovable(False)
    tb.setIconSize(QSize(18, 18))
    tb.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
    win.addToolBar(tb)

    bm_bar = QToolBar("Bookmarks")
    bm_bar.setMovable(False)
    bm_bar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
    win.addToolBarBreak()
    win.addToolBar(bm_bar)

    url_bar = QLineEdit()
    url_bar.setPlaceholderText("Search or enter address")
    url_bar.setClearButtonEnabled(True)
    url_bar.setMinimumWidth(320)
    completion_model = QStringListModel([], win)
    completer = QCompleter(completion_model, win)
    completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
    completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
    completer.setFilterMode(Qt.MatchFlag.MatchContains)
    url_bar.setCompleter(completer)

    status = win.statusBar()
    status.setSizeGripEnabled(False)
    devtools_windows: dict[int, QWebEngineView] = {}
    reserved_downloads: set[Path] = set()

    def is_private_view(view=None) -> bool:
        target = view if view is not None else tabs.currentWidget()
        return bool(getattr(target, "_prism_incognito", False))

    def store_for(view=None) -> ProfileStore:
        return incognito_store if is_private_view(view) else store

    def blocker_for(view=None) -> AdBlocker:
        return incognito_blocker if is_private_view(view) else blocker

    def update_omnibox_suggestions(text: str) -> None:
        if not text.strip():
            completion_model.setStringList([])
            return
        suggestions = store_for().suggest(text, limit=8)
        completion_model.setStringList(
            list(dict.fromkeys(item["url"] for item in suggestions))
        )

    url_bar.textEdited.connect(update_omnibox_suggestions)

    def apply_theme() -> None:
        cur = tabs.currentWidget()
        is_inc = bool(getattr(cur, "_prism_incognito", False))
        win.setStyleSheet(_qt_stylesheet(dark[0], is_inc))

    def rebuild_bookmarks_bar() -> None:
        bm_bar.clear()
        bookmarks = [
            bm for bm in store.list_bookmarks()
            if bm["url"].startswith(("http://", "https://"))
        ]
        for bm in bookmarks[:11]:
            act = QAction(f"★ {bm['title'][:22]}", win)
            u = bm["url"]
            act.triggered.connect(lambda _c=False, url=u: navigate_current(url))
            bm_bar.addAction(act)
        if bookmarks:
            bm_bar.addSeparator()
            bm_bar.addAction(bm_manager_act)
        bm_bar.setVisible(bool(store.get_setting("show_bookmarks_bar", True)))

    def on_download(item, incognito: bool = False) -> None:
        filename = Path(item.downloadFileName() or "download").name
        if not filename:
            filename = "download"
        dest = downloads_dir / filename
        stem, suffix = dest.stem, dest.suffix
        sequence = 2
        while dest.exists() or dest in reserved_downloads:
            dest = downloads_dir / f"{stem} ({sequence}){suffix}"
            sequence += 1
        filename = dest.name
        reserved_downloads.add(dest)
        item.setDownloadDirectory(str(downloads_dir))
        item.setDownloadFileName(filename)
        dl_id = None if incognito else store.create_download(
            item.url().toString(), filename, str(dest), status="downloading"
        )
        item.accept()
        status.showMessage(f"{'Private download' if incognito else 'Downloading'} · {filename}", 4000)

        def _progress() -> None:
            received = item.receivedBytes()
            total = item.totalBytes()
            if total > 0:
                status.showMessage(f"Downloading {filename} · {received / total:.0%}", 4000)

        def _done() -> None:
            completed = "completed" in str(item.state()).lower()
            size = dest.stat().st_size if dest.exists() else 0
            state = "completed" if completed else "interrupted"
            reserved_downloads.discard(dest)
            if dl_id is not None:
                store.update_download(dl_id, size_bytes=size, status=state, finished=True)
            status.showMessage(
                f"{'Private download finished' if incognito and completed else ('Downloaded' if completed else 'Download interrupted')} · {filename}",
                5000,
            )

        item.receivedBytesChanged.connect(_progress)
        item.totalBytesChanged.connect(_progress)
        item.isFinishedChanged.connect(lambda: _done() if item.isFinished() else None)

    main_profile.downloadRequested.connect(on_download)
    incognito_profile.downloadRequested.connect(lambda item: on_download(item, incognito=True))

    def load_url_into(view: QWebEngineView, raw: str) -> None:
        is_inc = bool(getattr(view, "_prism_incognito", False))
        active_store = store_for(view)
        active_blocker = blocker_for(view)
        if not raw or raw == "prism://newtab":
            view.setHtml(_newtab_html(active_store, active_blocker, dark[0], is_inc), QUrl("prism://newtab"))
            url_bar.setText("")
            return
        search_tpl = str(active_store.get_setting("search_engine", "https://duckduckgo.com/?q={query}"))
        target = resolve_input(raw, search_tpl)
        target, _ = active_blocker.strip_tracking_params(target)
        view.setUrl(QUrl(target))

    def navigate_current(raw: str) -> None:
        cur = tabs.currentWidget()
        if isinstance(cur, QWebEngineView):
            load_url_into(cur, raw)

    def add_tab(url: str = "prism://newtab", incognito: bool = False) -> QWebEngineView:
        profile = incognito_profile if incognito else main_profile
        view = QWebEngineView()

        class BrowserPage(QWebEnginePage):
            def createWindow(self, _window_type):  # noqa: N802
                popup = add_tab("prism://newtab", incognito=incognito)
                return popup.page()

        page = BrowserPage(profile, view)
        view.setPage(page)
        view._prism_incognito = incognito  # type: ignore[attr-defined]

        idx = tabs.addTab(view, "🕶 Incognito" if incognito else "New Tab")
        tabs.tabBar().setTabData(idx, False)
        tabs.setCurrentIndex(idx)

        def _on_url(u: QUrl) -> None:
            s = u.toString()
            if tabs.currentWidget() is view:
                url_bar.setText("" if s == "prism://newtab" else s)
                bm_act.setText("★" if store.is_bookmarked(s) else "☆")
                bm_act.setEnabled(not incognito)
                site_act.setText("◆" if s.startswith("prism://") else ("🔒" if u.scheme() == "https" else "ⓘ"))
                site_act.setToolTip(
                    "Prizm internal page" if s.startswith("prism://")
                    else ("Encrypted connection — site privacy" if u.scheme() == "https" else "Site privacy")
                )

        def _on_title(t: str) -> None:
            prefix = "🕶 " if incognito else ("◆ " if tabs.tabBar().tabData(tabs.indexOf(view)) else "")
            tabs.setTabText(tabs.indexOf(view), (prefix + (t or "New Tab"))[:24])

        def _on_load_progress(p: int) -> None:
            if tabs.currentWidget() is view:
                if 0 < p < 100:
                    status.showMessage(f"Loading · {p}%")
                else:
                    active_blocker = blocker_for(view)
                    status.showMessage(
                        f"Shield {'on' if active_blocker.enabled else 'off'} · "
                        f"{active_blocker.session_blocked_count:,} blocked this session"
                    )

        def _on_loaded(success: bool) -> None:
            u = view.url().toString()
            if success and not incognito and u.startswith(("http://", "https://")):
                store.record_history(view.title() or u, u, mode="chromium", blocked_count=0)

        view.urlChanged.connect(_on_url)
        view.titleChanged.connect(_on_title)
        view.loadProgress.connect(_on_load_progress)
        view.loadFinished.connect(_on_loaded)
        view.iconChanged.connect(lambda icon: tabs.setTabIcon(tabs.indexOf(view), icon))

        load_url_into(view, url)
        apply_theme()
        return view

    def open_devtools() -> None:
        cur = tabs.currentWidget()
        if not isinstance(cur, QWebEngineView):
            return
        key = id(cur)
        dt = devtools_windows.get(key)
        if dt is None:
            dt = QWebEngineView()
            dt.setWindowTitle(f"DevTools — {cur.title()}")
            dt.resize(1000, 620)
            dt.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
            cur.page().setDevToolsPage(dt.page())
            devtools_windows[key] = dt
        dt.show()
        dt.raise_()

    def show_list_dialog(title: str, rows: list[tuple[str, str]], on_clear=None, on_remove=None) -> None:
        dlg = QDialog(win)
        dlg.setWindowTitle(title)
        dlg.resize(760, 500)
        layout = QVBoxLayout(dlg)
        search = QLineEdit()
        search.setPlaceholderText(f"Search {title.lower()}…")
        lw = QListWidget()
        layout.addWidget(search)
        layout.addWidget(lw)
        btn_row = QHBoxLayout()
        open_btn = QPushButton("Open")
        btn_row.addWidget(open_btn)
        remove_btn = QPushButton("Remove")
        if on_remove:
            btn_row.addWidget(remove_btn)
        btn_row.addStretch(1)
        if on_clear:
            clear_btn = QPushButton("Clear")
            btn_row.addWidget(clear_btn)
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(dlg.close)
        btn_row.addWidget(close_btn)
        layout.addLayout(btn_row)

        def refresh(query: str = "") -> None:
            lw.clear()
            needle = query.casefold()
            for label, url in rows:
                if needle and needle not in label.casefold() and needle not in url.casefold():
                    continue
                item = QListWidgetItem(label)
                item.setData(Qt.ItemDataRole.UserRole, url)
                lw.addItem(item)

        def _open_item() -> None:
            item = lw.currentItem()
            url = item.data(Qt.ItemDataRole.UserRole) if item else ""
            if url:
                navigate_current(url)
                dlg.close()

        def _remove_item() -> None:
            item = lw.currentItem()
            url = item.data(Qt.ItemDataRole.UserRole) if item else ""
            if not url or not on_remove:
                return
            on_remove(url)
            rows[:] = [row for row in rows if row[1] != url]
            refresh(search.text())

        def _clear_rows() -> None:
            on_clear()
            rows.clear()
            refresh(search.text())

        search.textChanged.connect(refresh)
        open_btn.clicked.connect(_open_item)
        if on_remove:
            remove_btn.clicked.connect(_remove_item)
        if on_clear:
            clear_btn.clicked.connect(_clear_rows)
        lw.itemDoubleClicked.connect(lambda _it: _open_item())
        refresh()
        dlg.exec()

    def show_settings() -> None:
        nonlocal downloads_dir
        dlg = QDialog(win)
        dlg.setWindowTitle("Prizm settings")
        dlg.setMinimumWidth(560)
        form = QFormLayout(dlg)
        theme_combo = QComboBox()
        theme_combo.addItem("Dark", "dark")
        theme_combo.addItem("Light", "light")
        theme_combo.setCurrentIndex(0 if dark[0] else 1)
        search_combo = QComboBox()
        search_combo.setEditable(True)
        search_combo.addItem("DuckDuckGo", "https://duckduckgo.com/?q={query}")
        search_combo.addItem("Google", "https://www.google.com/search?q={query}")
        search_combo.addItem("Bing", "https://www.bing.com/search?q={query}")
        search_combo.addItem("Brave Search", "https://search.brave.com/search?q={query}")
        search_combo.setCurrentText(str(store.get_setting("search_engine", "https://duckduckgo.com/?q={query}")))
        home_edit = QLineEdit(str(store.get_setting("homepage", "prism://newtab")))
        downloads_edit = QLineEdit(str(downloads_dir))
        browse_btn = QPushButton("Browse…")
        downloads_row = QWidget()
        downloads_layout = QHBoxLayout(downloads_row)
        downloads_layout.setContentsMargins(0, 0, 0, 0)
        downloads_layout.addWidget(downloads_edit, 1)
        downloads_layout.addWidget(browse_btn)
        show_bookmarks = QCheckBox("Show bookmarks toolbar")
        show_bookmarks.setChecked(bool(store.get_setting("show_bookmarks_bar", True)))
        show_clock = QCheckBox("Show clock on the new tab page")
        show_clock.setChecked(bool(store.get_setting("show_clock", True)))
        show_stats = QCheckBox("Show privacy and library stats")
        show_stats.setChecked(bool(store.get_setting("show_stats", True)))
        shield_enabled = QCheckBox("Block ads and trackers with Prizm Shield")
        shield_enabled.setChecked(blocker.enabled)
        strip_tracking = QCheckBox("Remove common tracking parameters")
        strip_tracking.setChecked(bool(store.get_setting("strip_tracking_params", True)))
        form.addRow("Appearance", theme_combo)
        form.addRow("Search engine URL", search_combo)
        form.addRow("Home page", home_edit)
        form.addRow("Downloads folder", downloads_row)
        form.addRow("", show_bookmarks)
        form.addRow("", show_clock)
        form.addRow("", show_stats)
        form.addRow("", shield_enabled)
        form.addRow("", strip_tracking)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        form.addRow(buttons)

        def browse_downloads() -> None:
            directory = QFileDialog.getExistingDirectory(dlg, "Choose download folder", downloads_edit.text())
            if directory:
                downloads_edit.setText(directory)

        def save_settings() -> None:
            search_template = search_combo.currentText().strip()
            search_probe = QUrl(search_template.replace("{query}", "prizm"))
            if (
                "{query}" not in search_template
                or search_probe.scheme() not in {"https", "http"}
                or not search_probe.host()
            ):
                QMessageBox.warning(dlg, "Invalid search URL", "Use an http(s) search URL containing {query}.")
                return
            home_url = home_edit.text().strip() or "prism://newtab"
            home_probe = QUrl(home_url)
            valid_home = home_url == "prism://newtab" or (
                home_probe.scheme() in {"https", "http"} and bool(home_probe.host())
            )
            if not valid_home:
                QMessageBox.warning(dlg, "Invalid home page", "Use an http(s) URL or prism://newtab.")
                return
            new_downloads_dir = Path(downloads_edit.text()).expanduser()
            try:
                new_downloads_dir.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                QMessageBox.warning(dlg, "Downloads folder unavailable", str(exc))
                return
            updates = {
                "theme": str(theme_combo.currentData()),
                "search_engine": search_template,
                "homepage": home_url,
                "downloads_dir": str(new_downloads_dir),
                "show_bookmarks_bar": show_bookmarks.isChecked(),
                "show_clock": show_clock.isChecked(),
                "show_stats": show_stats.isChecked(),
                "adblock_enabled": shield_enabled.isChecked(),
                "strip_tracking_params": strip_tracking.isChecked(),
            }
            store.update_settings(updates)
            incognito_store.update_settings(updates)
            downloads_dir = new_downloads_dir
            blocker.reload()
            incognito_blocker.reload()
            dark[0] = theme_combo.currentData() == "dark"
            shield_act.setText("Shield on" if blocker_for().enabled else "Shield off")
            apply_theme()
            rebuild_bookmarks_bar()
            if isinstance(tabs.currentWidget(), QWebEngineView) and tabs.currentWidget().url().toString() == "prism://newtab":
                navigate_current("prism://newtab")
            status.showMessage("Settings saved", 2500)
            dlg.accept()

        browse_btn.clicked.connect(browse_downloads)
        buttons.accepted.connect(save_settings)
        buttons.rejected.connect(dlg.reject)
        dlg.exec()

    def show_downloads() -> None:
        dlg = QDialog(win)
        dlg.setWindowTitle("Downloads")
        dlg.resize(760, 500)
        layout = QVBoxLayout(dlg)
        lw = QListWidget()
        layout.addWidget(lw)
        actions = QHBoxLayout()
        open_btn = QPushButton("Open file")
        folder_btn = QPushButton("Show in folder")
        remove_btn = QPushButton("Remove entry")
        clear_btn = QPushButton("Clear list")
        close_btn = QPushButton("Close")
        for button in (open_btn, folder_btn, remove_btn, clear_btn, close_btn):
            actions.addWidget(button)
        layout.addLayout(actions)

        def refresh_downloads() -> list[dict]:
            downloads = store.list_downloads()
            lw.clear()
            for download in downloads:
                size = f"{download['size_bytes'] / 1024:.0f} KB" if download["size_bytes"] else "—"
                label = f"{download['filename']}   ·   {download['status']}   ·   {size}"
                item = QListWidgetItem(label)
                item.setData(Qt.ItemDataRole.UserRole, download)
                lw.addItem(item)
            return downloads

        def selected_download():
            item = lw.currentItem()
            return item.data(Qt.ItemDataRole.UserRole) if item else None

        def open_download() -> None:
            download = selected_download()
            if not download:
                return
            path = Path(download["path"])
            if not path.is_file():
                status.showMessage("This download file is no longer available", 3000)
                return
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

        def show_download_folder() -> None:
            download = selected_download()
            if download:
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(download["path"]).parent)))

        def remove_download() -> None:
            download = selected_download()
            if download:
                store.delete_download(download["id"])
                refresh_downloads()

        def clear_download_list() -> None:
            store.clear_downloads()
            refresh_downloads()

        open_btn.clicked.connect(open_download)
        folder_btn.clicked.connect(show_download_folder)
        remove_btn.clicked.connect(remove_download)
        clear_btn.clicked.connect(clear_download_list)
        close_btn.clicked.connect(dlg.close)
        lw.itemDoubleClicked.connect(lambda _item: open_download())
        refresh_downloads()
        dlg.exec()

    def toggle_bookmark() -> None:
        cur = tabs.currentWidget()
        if not isinstance(cur, QWebEngineView):
            return
        if is_private_view(cur):
            status.showMessage("Bookmarks are not saved from private tabs", 3000)
            return
        u = cur.url().toString()
        if not u or u.startswith("prism://"):
            return
        res = store.toggle_bookmark(cur.title() or u, u)
        bm_act.setText("★" if res["bookmarked"] else "☆")
        rebuild_bookmarks_bar()
        status.showMessage("Bookmark saved" if res["bookmarked"] else "Bookmark removed", 2500)

    def toggle_shield() -> None:
        cur = tabs.currentWidget()
        active_blocker = blocker_for(cur)
        active_store = store_for(cur)
        active_blocker.enabled = not active_blocker.enabled
        active_store.update_settings({"adblock_enabled": active_blocker.enabled})
        shield_act.setText("Shield on" if active_blocker.enabled else "Shield off")
        status.showMessage(
            f"Prizm Shield {'enabled' if active_blocker.enabled else 'paused'}"
            f"{' for this private session' if is_private_view(cur) else ''}",
            2500,
        )
        if isinstance(cur, QWebEngineView):
            if cur.url().toString() == "prism://newtab":
                navigate_current("prism://newtab")
            else:
                cur.reload()

    def toggle_theme() -> None:
        dark[0] = not dark[0]
        store.update_settings({"theme": "dark" if dark[0] else "light"})
        apply_theme()
        cur = tabs.currentWidget()
        if isinstance(cur, QWebEngineView) and cur.url().toString() == "prism://newtab":
            navigate_current("prism://newtab")

    def find_in_page(text: str | None = None) -> None:
        cur = tabs.currentWidget()
        if not isinstance(cur, QWebEngineView):
            return
        query = find_input.text() if text is None else text
        if query:
            cur.findText(
                query,
                QWebEnginePage.FindFlag(0),
                lambda found: find_result.setText("Match found" if found else "No match")
                if tabs.currentWidget() is cur
                else None,
            )
            find_result.setText("Searching…")
        else:
            cur.findText("")
            find_result.clear()

    def open_find_bar() -> None:
        find_bar.show()
        find_input.setFocus()
        find_input.selectAll()
        find_in_page()

    def show_site_info() -> None:
        cur = tabs.currentWidget()
        if not isinstance(cur, QWebEngineView):
            return
        url = cur.url()
        host = url.host()
        if not host:
            QMessageBox.information(win, "Prizm site info", "This is a private Prizm browser page.")
            return
        secure = url.scheme().lower() == "https"
        active_store = store_for(cur)
        active_blocker = blocker_for(cur)
        allowlisted = active_blocker.is_host_allowlisted(host)
        message = (
            f"{host}\n\n"
            f"Connection: {'Encrypted (HTTPS)' if secure else 'Not encrypted (HTTP)'}\n"
            f"Prizm Shield: {'Paused for this site' if allowlisted else ('Active' if active_blocker.enabled else 'Paused globally')}"
        )
        answer = QMessageBox.question(
            win,
            "Site privacy",
            message + "\n\n" + ("Remove this site from the Shield allowlist?" if allowlisted else "Allow ads and trackers on this site?"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes:
            active_store.set_allowlisted(host, not allowlisted)
            active_blocker.reload()
            if isinstance(tabs.currentWidget(), QWebEngineView):
                tabs.currentWidget().reload()

    # Toolbar Actions
    back_act = QAction("←", win)
    back_act.setToolTip("Back (Alt+Left)")
    back_act.triggered.connect(lambda: tabs.currentWidget().back())
    fwd_act = QAction("→", win)
    fwd_act.setToolTip("Forward (Alt+Right)")
    fwd_act.triggered.connect(lambda: tabs.currentWidget().forward())
    rel_act = QAction("↻", win)
    rel_act.setToolTip("Reload (Ctrl+R)")
    rel_act.triggered.connect(lambda: tabs.currentWidget().reload())
    home_act = QAction("⌂", win)
    home_act.setToolTip("Home")
    home_act.triggered.connect(lambda: navigate_current(str(store.get_setting("homepage", "prism://newtab"))))

    bm_act = QAction("☆", win)
    bm_act.setToolTip("Bookmark (Ctrl+D)")
    bm_act.triggered.connect(toggle_bookmark)

    site_act = QAction("◆", win)
    site_act.setToolTip("Site privacy and connection information")
    site_act.triggered.connect(show_site_info)

    shield_act = QAction("Shield on" if blocker.enabled else "Shield off", win)
    shield_act.setToolTip("Toggle Prizm Shield ad and tracker blocking")
    shield_act.triggered.connect(toggle_shield)

    hist_act = QAction("◷", win)
    hist_act.setToolTip("History (Ctrl+H)")
    hist_act.triggered.connect(
        lambda: show_list_dialog(
            "History",
            [(f"{h['title']}  —  {h['url']}", h["url"]) for h in store.list_history(limit=200)],
            on_clear=store.clear_history,
        )
    )

    bm_manager_act = QAction("Manage", win)
    bm_manager_act.triggered.connect(
        lambda: show_list_dialog(
            "Bookmarks",
            [(f"{b['title']}  —  {b['url']}", b["url"]) for b in store.list_bookmarks() if b["url"].startswith(("http://", "https://"))],
            on_remove=lambda url: (store.remove_bookmark(url=url), rebuild_bookmarks_bar()),
        )
    )

    dl_act = QAction("⇩", win)
    dl_act.setToolTip("Downloads (Ctrl+J)")
    dl_act.triggered.connect(show_downloads)

    new_act = QAction("+", win)
    new_act.setToolTip("New Tab (Ctrl+T)")
    new_act.triggered.connect(lambda: add_tab("prism://newtab"))

    inc_act = QAction("🕶", win)
    inc_act.setToolTip("New Incognito Tab (Ctrl+Shift+N)")
    inc_act.triggered.connect(lambda: add_tab("prism://newtab", incognito=True))

    theme_act = QAction("◐", win)
    theme_act.setToolTip("Toggle Dark / Light Theme")
    theme_act.triggered.connect(toggle_theme)

    dt_act = QAction("</>", win)
    dt_act.setToolTip("DevTools (F12)")
    dt_act.triggered.connect(open_devtools)

    settings_act = QAction("⚙", win)
    settings_act.setToolTip("Settings")
    settings_act.triggered.connect(show_settings)

    for act in (back_act, fwd_act, rel_act, home_act):
        tb.addAction(act)
    tb.addSeparator()
    tb.addAction(site_act)
    tb.addWidget(url_bar)
    for act in (bm_act, shield_act, hist_act, dl_act, new_act, inc_act, theme_act, settings_act, dt_act):
        tb.addAction(act)

    menus = win.menuBar()
    file_menu = menus.addMenu("&File")
    file_menu.addAction("New tab", lambda: add_tab("prism://newtab"))
    file_menu.addAction("New private tab", lambda: add_tab("prism://newtab", incognito=True))
    file_menu.addSeparator()
    close_tab_act = QAction("Close tab", win)
    file_menu.addAction(close_tab_act)
    file_menu.addSeparator()
    file_menu.addAction("Exit", win.close)

    edit_menu = menus.addMenu("&Edit")
    find_act = QAction("Find in page…", win)
    find_act.setShortcut(QKeySequence("Ctrl+F"))
    find_act.triggered.connect(open_find_bar)
    edit_menu.addAction(find_act)
    clear_data_act = QAction("Clear browsing data…", win)
    edit_menu.addAction(clear_data_act)

    view_menu = menus.addMenu("&View")
    view_menu.addAction("Reload", lambda: tabs.currentWidget().reload() if tabs.currentWidget() else None)
    view_menu.addAction("Toggle dark / light theme", toggle_theme)
    view_menu.addAction("Developer tools", open_devtools)
    view_menu.addAction("Settings", show_settings)
    view_menu.addSeparator()
    zoom_in_act = QAction("Zoom in", win)
    zoom_out_act = QAction("Zoom out", win)
    zoom_reset_act = QAction("Reset zoom", win)
    view_menu.addActions([zoom_in_act, zoom_out_act, zoom_reset_act])
    view_menu.addSeparator()
    full_screen_act = QAction("Full screen", win)
    view_menu.addAction(full_screen_act)

    history_menu = menus.addMenu("&History")
    history_menu.addAction("Show browsing history", hist_act.trigger)
    reopen_act = QAction("Reopen closed tab", win)
    history_menu.addAction(reopen_act)

    bookmarks_menu = menus.addMenu("&Bookmarks")
    bookmarks_menu.addAction("Bookmark this page", toggle_bookmark)
    bookmarks_menu.addAction("Manage bookmarks", bm_manager_act.trigger)

    tools_menu = menus.addMenu("&Tools")
    tools_menu.addAction("Downloads", show_downloads)
    tools_menu.addAction("Toggle Prizm Shield", toggle_shield)
    tools_menu.addAction("Settings", show_settings)

    help_menu = menus.addMenu("&Help")
    shortcuts_act = QAction("Keyboard shortcuts", win)
    help_menu.addAction(shortcuts_act)
    about_act = QAction("About Prizm Browser", win)
    help_menu.addAction(about_act)

    url_bar.returnPressed.connect(lambda: navigate_current(url_bar.text()))
    find_input.textChanged.connect(find_in_page)
    find_close.clicked.connect(lambda: (find_in_page(""), find_bar.hide(), tabs.currentWidget().setFocus()))

    closed_tabs: list[str] = []

    def close_tab(index: int) -> None:
        if not (0 <= index < tabs.count()):
            return
        view = tabs.widget(index)
        if isinstance(view, QWebEngineView) and not getattr(view, "_prism_incognito", False):
            url = view.url().toString()
            if url and not url.startswith("prism://"):
                closed_tabs.append(url)
                del closed_tabs[:-10]
        tabs.removeTab(index)
        view.deleteLater()
        if tabs.count() == 0:
            add_tab("prism://newtab")

    def reopen_closed_tab() -> None:
        if closed_tabs:
            add_tab(closed_tabs.pop())
        else:
            status.showMessage("No recently closed tabs", 2500)

    def duplicate_tab(index: int) -> None:
        view = tabs.widget(index)
        if isinstance(view, QWebEngineView):
            add_tab(view.url().toString(), bool(getattr(view, "_prism_incognito", False)))

    def close_other_tabs(keep: int) -> None:
        for index in reversed(range(tabs.count())):
            if index != keep and not bool(tabs.tabBar().tabData(index)):
                close_tab(index)

    def show_tab_menu(position) -> None:
        index = tabs.tabBar().tabAt(position)
        menu = QMenu(tabs)
        if index < 0:
            menu.addAction(new_act)
        else:
            tabs.setCurrentIndex(index)
            pinned = bool(tabs.tabBar().tabData(index))
            pin_action = menu.addAction("Unpin tab" if pinned else "Pin tab")
            menu.addAction("Duplicate tab", lambda: duplicate_tab(index))
            menu.addSeparator()
            menu.addAction("Close tab", lambda: close_tab(index))
            menu.addAction("Close other tabs", lambda: close_other_tabs(index))
            selected = menu.exec(tabs.tabBar().mapToGlobal(position))
            if selected is pin_action:
                view = tabs.widget(index)
                tabs.tabBar().setTabData(index, not pinned)
                if isinstance(view, QWebEngineView):
                    title = view.title() or "New Tab"
                    prefix = "◆ " if not pinned else ""
                    tabs.setTabText(index, (prefix + title)[:24])
                return
            return
        menu.exec(tabs.tabBar().mapToGlobal(position))

    tabs.tabBar().setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
    tabs.tabBar().customContextMenuRequested.connect(show_tab_menu)

    def on_current_tab_changed(_index: int) -> None:
        cur = tabs.currentWidget()
        apply_theme()
        if not isinstance(cur, QWebEngineView):
            url_bar.clear()
            return
        url = cur.url()
        address = url.toString()
        url_bar.setText("" if address.startswith("prism://") else address)
        bm_act.setText("★" if store.is_bookmarked(address) else "☆")
        bm_act.setEnabled(not is_private_view(cur))
        site_act.setText("◆" if address.startswith("prism://") else ("🔒" if url.scheme() == "https" else "ⓘ"))
        shield_act.setText("Shield on" if blocker_for(cur).enabled else "Shield off")

    tabs.currentChanged.connect(on_current_tab_changed)
    tabs.tabCloseRequested.connect(close_tab)
    close_tab_act.triggered.connect(lambda: close_tab(tabs.currentIndex()))
    reopen_act.triggered.connect(reopen_closed_tab)
    full_screen_act.triggered.connect(lambda: win.showNormal() if win.isFullScreen() else win.showFullScreen())

    def zoom_by(delta: float) -> None:
        cur = tabs.currentWidget()
        if isinstance(cur, QWebEngineView):
            cur.setZoomFactor(max(0.5, min(2.5, cur.zoomFactor() + delta)))

    def reset_zoom() -> None:
        cur = tabs.currentWidget()
        if isinstance(cur, QWebEngineView):
            cur.setZoomFactor(1.0)

    zoom_in_act.triggered.connect(lambda: zoom_by(0.1))
    zoom_out_act.triggered.connect(lambda: zoom_by(-0.1))
    zoom_reset_act.triggered.connect(reset_zoom)

    def clear_browsing_data() -> None:
        answer = QMessageBox.question(
            win,
            "Clear browsing data",
            "Clear browsing history, cookies, cached files, and Prizm Shield activity?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        store.clear_history()
        store.clear_blocked_log()
        incognito_store.clear_history()
        incognito_store.clear_blocked_log()
        main_profile.cookieStore().deleteAllCookies()
        main_profile.clearHttpCache()
        incognito_profile.cookieStore().deleteAllCookies()
        incognito_profile.clearHttpCache()
        status.showMessage("Browsing data cleared", 3000)

    clear_data_act.triggered.connect(clear_browsing_data)
    about_act.triggered.connect(
        lambda: QMessageBox.about(
            win,
            "About Prizm Browser",
            f"<h2>Prizm Browser {__version__}</h2><p>Chromium edition by Abdelrahman HomeLabs.</p>"
            "<p>Private browsing, Prizm Shield, persistent bookmarks and history, and a customizable start page.</p>",
        )
    )
    shortcuts_act.triggered.connect(
        lambda: QMessageBox.information(
            win,
            "Keyboard shortcuts",
            "<b>Navigation</b><br>Ctrl+L — Address bar &nbsp; Ctrl+F — Find in page<br>"
            "Alt+Left/Right — Back/forward &nbsp; F5 — Reload<br><br>"
            "<b>Tabs</b><br>Ctrl+T — New tab &nbsp; Ctrl+Shift+N — Private tab<br>"
            "Ctrl+W — Close tab &nbsp; Ctrl+Shift+T — Reopen closed tab<br>"
            "Ctrl+Tab — Next tab &nbsp; Ctrl+Shift+Tab — Previous tab<br><br>"
            "<b>Browser</b><br>Ctrl+D — Bookmark &nbsp; Ctrl+H — History &nbsp; Ctrl+J — Downloads<br>"
            "Ctrl+= / Ctrl+- — Zoom &nbsp; Ctrl+0 — Reset zoom &nbsp; F11 — Full screen &nbsp; F12 — DevTools",
        )
    )

    # Shortcuts
    def cycle_tabs(delta: int) -> None:
        if tabs.count():
            tabs.setCurrentIndex((tabs.currentIndex() + delta) % tabs.count())

    for key, fn in [
        ("Ctrl+T", lambda: add_tab("prism://newtab")),
        ("Ctrl+Shift+N", lambda: add_tab("prism://newtab", incognito=True)),
        ("Ctrl+W", lambda: close_tab(tabs.currentIndex())),
        ("Ctrl+Shift+T", reopen_closed_tab),
        ("Ctrl+L", lambda: (url_bar.setFocus(), url_bar.selectAll())),
        ("Ctrl+K", lambda: (url_bar.setFocus(), url_bar.selectAll())),
        ("Ctrl+R", lambda: tabs.currentWidget().reload() if tabs.currentWidget() else None),
        ("Ctrl+F", find_act.trigger),
        ("Ctrl+H", lambda: hist_act.trigger()),
        ("Ctrl+J", lambda: dl_act.trigger()),
        ("Ctrl+D", toggle_bookmark),
        ("Ctrl+Tab", lambda: cycle_tabs(1)),
        ("Ctrl+Shift+Tab", lambda: cycle_tabs(-1)),
        ("Ctrl+PageDown", lambda: cycle_tabs(1)),
        ("Ctrl+PageUp", lambda: cycle_tabs(-1)),
        ("Ctrl+=", lambda: zoom_by(0.1)),
        ("Ctrl+-", lambda: zoom_by(-0.1)),
        ("Ctrl+0", reset_zoom),
        ("Alt+Left", lambda: tabs.currentWidget().back() if tabs.currentWidget() else None),
        ("Alt+Right", lambda: tabs.currentWidget().forward() if tabs.currentWidget() else None),
        ("Alt+Home", lambda: navigate_current(str(store.get_setting("homepage", "prism://newtab")))),
        ("F5", lambda: tabs.currentWidget().reload() if tabs.currentWidget() else None),
        ("F11", lambda: win.showNormal() if win.isFullScreen() else win.showFullScreen()),
        ("F12", open_devtools),
        ("Ctrl+Shift+I", open_devtools),
    ]:
        sc = QAction(win)
        sc.setShortcut(QKeySequence(key))
        sc.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        sc.triggered.connect(fn)
        win.addAction(sc)

    rebuild_bookmarks_bar()
    add_tab(start_url or "prism://newtab")
    win.show()
    try:
        app.exec()
    finally:
        for devtools in devtools_windows.values():
            devtools.close()
        app.processEvents()
        incognito_store.close()
        store.close()


def _launch_tk(start_url: str = "prism://newtab") -> None:
    """Native Tkinter desktop browser rendered by Prizm's from-scratch engine."""
    import tkinter as tk
    from tkinter import messagebox, scrolledtext

    store = ProfileStore()
    blocker = AdBlocker(store)
    engine = PrismEngine(store=store, blocker=blocker)

    root = tk.Tk()
    root.title("Prizm Browser — Desktop (Lite)")
    root.geometry("1080x760")

    tabs: list[dict] = []
    active_idx = [0]
    link_hits: list[tuple[float, float, float, float, str]] = []

    top = tk.Frame(root, bg="#161b2e")
    top.pack(fill=tk.X)
    tab_bar = tk.Frame(root, bg="#0f1320")
    tab_bar.pack(fill=tk.X)

    url_var = tk.StringVar(value=start_url)
    status_var = tk.StringVar(value="Ready (install PyQt6-WebEngine for full Chromium rendering)")

    canvas_frame = tk.Frame(root)
    canvas_frame.pack(fill=tk.BOTH, expand=True)
    canvas = tk.Canvas(canvas_frame, bg="#0b1020", highlightthickness=0)
    vscroll = tk.Scrollbar(canvas_frame, orient=tk.VERTICAL, command=canvas.yview)
    canvas.configure(yscrollcommand=vscroll.set)
    vscroll.pack(side=tk.RIGHT, fill=tk.Y)
    canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

    status_bar = tk.Label(root, textvariable=status_var, anchor="w", bg="#161b2e", fg="#cbd5e1", padx=8, pady=3)
    status_bar.pack(fill=tk.X)

    def paint_page(page) -> None:
        nonlocal link_hits
        canvas.delete("all")
        link_hits = []
        canvas.configure(bg=page._page_bg())
        for cmd in page.display_list:
            d = cmd.data
            if cmd.kind == "rect":
                canvas.create_rectangle(d["x"], d["y"], d["x"] + d["w"], d["y"] + d["h"], fill=d["fill"], outline="")
            elif cmd.kind == "line":
                canvas.create_line(d["x1"], d["y1"], d["x2"], d["y2"], fill=d["color"], width=max(1, d["width"]))
            elif cmd.kind == "img":
                canvas.create_rectangle(d["x"], d["y"], d["x"] + d["w"], d["y"] + d["h"], fill="#1e293b", outline="#475569", dash=(4, 3))
                canvas.create_text(d["x"] + 12, d["y"] + 20, text=f"🖼 {d['alt']}", fill="#94a3b8", anchor="nw")
            elif cmd.kind == "text":
                weight = "bold" if str(d.get("font_weight", "")).lower() in {"bold", "700", "800"} else "normal"
                slant = "italic" if str(d.get("font_style", "")).lower() == "italic" else "roman"
                family = "Courier" if "mono" in str(d.get("font_family", "")).lower() else "Helvetica"
                size = max(9, int(d.get("font_size", 14)))
                canvas.create_text(d["x"], d["y"], text=d["text"], fill=d["color"], anchor="nw", font=(family, size, weight, slant))
                if d.get("href"):
                    link_hits.append((d["x"], d["y"], d["x"] + d.get("w", 40), d["y"] + d.get("h", size * 1.4), d["href"]))
        canvas.configure(scrollregion=(0, 0, max(820, page.layout_root.content.width), max(600, page.layout_root.content.height + 40)))

    def refresh_tabs() -> None:
        for w in tab_bar.winfo_children():
            w.destroy()
        for i, t in enumerate(tabs):
            tk.Button(
                tab_bar,
                text=("🕶 " if t["incognito"] else "") + (t["title"][:20] or "New Tab"),
                bg="#161b2e" if i == active_idx[0] else "#0f1320",
                fg="#f8fafc" if i == active_idx[0] else "#94a3b8",
                relief=tk.FLAT,
                command=lambda idx=i: switch_tab(idx),
            ).pack(side=tk.LEFT, padx=2, pady=2)

    def navigate(url: str, push: bool = True) -> None:
        t = tabs[active_idx[0]]
        page = t["engine"].load(url, viewport_width=max(760, canvas.winfo_width() or 980), record_history=True)
        t["url"], t["title"], t["page"] = page.final_url, page.title, page
        if push:
            t["history"] = t["history"][: t["hist_idx"] + 1]
            t["history"].append(page.final_url)
            t["hist_idx"] = len(t["history"]) - 1
        url_var.set(page.final_url)
        paint_page(page)
        refresh_tabs()
        status_var.set(f"{page.title} · {len(page.blocked_items)} blocked · {page.timings_ms.get('total', 0)} ms")

    def switch_tab(idx: int) -> None:
        active_idx[0] = idx
        t = tabs[idx]
        url_var.set(t["url"])
        if t.get("page"):
            paint_page(t["page"])
        refresh_tabs()

    def add_tab(url: str = "prism://newtab", incognito: bool = False) -> None:
        eng = PrismEngine(store=ProfileStore(incognito=True, seed_from=store)) if incognito else engine
        tabs.append({"url": url, "title": "New Tab", "incognito": incognito, "history": [], "hist_idx": -1, "page": None, "engine": eng})
        active_idx[0] = len(tabs) - 1
        navigate(url)

    def show_source() -> None:
        p = tabs[active_idx[0]].get("page")
        if not p:
            return
        win = tk.Toplevel(root)
        win.title(f"Source — {p.title}")
        txt = scrolledtext.ScrolledText(win, width=100, height=34, bg="#0b1020", fg="#e2e8f0")
        txt.insert("1.0", p.source_html)
        txt.pack(fill=tk.BOTH, expand=True)

    canvas.bind("<Button-1>", lambda e: next((navigate(h) for x1, y1, x2, y2, h in link_hits if x1 <= canvas.canvasx(e.x) <= x2 and y1 <= canvas.canvasy(e.y) <= y2), None))
    tk.Button(top, text="←", command=lambda: navigate(tabs[active_idx[0]]["history"][max(0, tabs[active_idx[0]]["hist_idx"] - 1)], push=False)).pack(side=tk.LEFT, padx=2, pady=4)
    tk.Button(top, text="↻", command=lambda: navigate(tabs[active_idx[0]]["url"], push=False)).pack(side=tk.LEFT, padx=2)
    entry = tk.Entry(top, textvariable=url_var, font=("Helvetica", 11))
    entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=6, pady=4)
    entry.bind("<Return>", lambda _e: navigate(url_var.get()))
    tk.Button(top, text="Go", command=lambda: navigate(url_var.get())).pack(side=tk.LEFT, padx=2)
    tk.Button(top, text="★", command=lambda: messagebox.showinfo("Bookmark", str(store.toggle_bookmark(tabs[active_idx[0]]["title"], tabs[active_idx[0]]["url"])))).pack(side=tk.LEFT, padx=2)
    tk.Button(top, text="</>", command=show_source).pack(side=tk.LEFT, padx=2)
    tk.Button(top, text="+", command=lambda: add_tab("prism://newtab")).pack(side=tk.LEFT, padx=2)
    tk.Button(top, text="🕶", command=lambda: add_tab("prism://newtab", incognito=True)).pack(side=tk.LEFT, padx=2)

    add_tab(start_url)
    try:
        root.mainloop()
    finally:
        store.close()


def _launch_app_window(browser_bin: str, host: str = "127.0.0.1", port: int = 8765) -> None:
    """Start the local Prizm server and open it in a standalone desktop browser window."""
    from prism.web_server import create_server

    server, ctx = create_server(host=host, port=port)
    actual_port = server.server_address[1]
    url = f"http://{host}:{actual_port}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    print(f"Prizm Desktop Window ({browser_bin}) → {url}")
    try:
        cmd = [browser_bin, "--new-window", url] if "firefox" in browser_bin else [browser_bin, f"--app={url}"]
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        print("Press Ctrl+C to stop the desktop server.")
        thread.join()
    except KeyboardInterrupt:
        print("\nClosing Prizm Desktop...")
    finally:
        server.shutdown()
        server.server_close()
        ctx.close()


def run_desktop(start_url: str = "prism://newtab", port: int = 8765) -> None:
    backend = detect_backend()
    if backend == "qt":
        _launch_qt(start_url)
    elif backend == "tk":
        _launch_tk(start_url)
    elif backend.startswith("app:"):
        _launch_app_window(backend.split(":", 1)[1], port=port)
    else:
        print("No GUI display or Chromium/WebEngine backend detected here.")
        print("To run Prizm Browser with a real Chromium engine:")
        print("  pip install -r requirements-desktop.txt")
        print("  python3 -m prism desktop")
        print("(Works natively on Windows PowerShell/CMD and on Linux/WSL with a display.)")


def run_chromium(start_url: str = "prism://newtab") -> int:
    """Launch the custom Prizm desktop browser with Qt's embedded Chromium engine."""
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY") or sys.platform in {"darwin", "win32"}):
        print("Prizm Chromium Edition requires a graphical desktop session.", file=sys.stderr)
        return 1

    backend = chromium_webengine_backend()
    if not backend:
        print(
            "Prizm Chromium Edition needs PyQt6-WebEngine or PySide6 with QtWebEngine. "
            "Install the optional browser dependencies with: "
            "python3 -m pip install -r requirements-desktop.txt",
            file=sys.stderr,
        )
        return 1

    _launch_qt(start_url, window_title="Prizm Browser — Chromium Edition")
    return 0
