"""Prizm desktop app powered by a real Chromium/WebEngine backend (PyQt6/PySide6),
with the PrismEngine canvas and standalone app-window fallbacks."""

from __future__ import annotations

import html as html_mod
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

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
            "#150f20", "#1f1530", "#181026", "#0e0918", "#3b285c", "#f3e8ff", "#c4b5fd", "#a855f7"
        )
    elif dark:
        bg, bar, surf, inp, border, text, muted, accent = (
            "#0f1320", "#161b2e", "#111524", "#0c0f1a", "#262e49", "#e6ebf5", "#8b95b3", "#6366f1"
        )
    else:
        bg, bar, surf, inp, border, text, muted, accent = (
            "#dfe5f0", "#f4f6fb", "#ffffff", "#ffffff", "#cfd7e6", "#161c2d", "#5a6580", "#4f46e5"
        )
    return f"""
        QMainWindow, QDialog {{ background: {surf}; color: {text}; }}
        QToolBar {{ background: {bar}; border-bottom: 1px solid {border}; spacing: 5px; padding: 5px 8px; }}
        QToolButton {{
            background: transparent; color: {text}; border: none;
            border-radius: 7px; padding: 5px 8px; font-size: 13px;
        }}
        QToolButton:hover {{ background: {border}; }}
        QLineEdit {{
            background: {inp}; color: {text}; border: 1px solid {border};
            border-radius: 15px; padding: 5px 14px; font-size: 13px;
        }}
        QLineEdit:focus {{ border: 1px solid {accent}; }}
        QTabWidget::pane {{ border: none; }}
        QTabBar {{ background: {bg}; }}
        QTabBar::tab {{
            background: transparent; color: {muted}; padding: 7px 14px;
            border-top-left-radius: 8px; border-top-right-radius: 8px;
            margin-right: 2px; min-width: 110px; max-width: 220px;
        }}
        QTabBar::tab:selected {{ background: {bar}; color: {text}; font-weight: 600; }}
        QTabBar::tab:hover {{ background: {border}; color: {text}; }}
        QStatusBar {{ background: {bar}; color: {muted}; border-top: 1px solid {border}; font-size: 12px; }}
        QListWidget {{ background: {inp}; color: {text}; border: 1px solid {border}; border-radius: 8px; }}
        QPushButton {{
            background: {accent}; color: #ffffff; border: none;
            border-radius: 8px; padding: 6px 14px; font-weight: 600;
        }}
        QPushButton:hover {{ opacity: 0.9; }}
    """


def _newtab_html(store: ProfileStore, blocker: AdBlocker, dark: bool, incognito: bool) -> str:
    stats = store.stats()
    shortcuts = store.list_shortcuts()
    bg = "#150f20" if incognito else ("#0b1020" if dark else "#f4f6fb")
    card = "#221836" if incognito else ("#151b33" if dark else "#ffffff")
    border = "#4c2f7a" if incognito else ("#283252" if dark else "#d8dfec")
    text = "#f3e8ff" if incognito else ("#e6ebf5" if dark else "#111827")
    muted = "#c4b5fd" if incognito else ("#8b95b3" if dark else "#5a6580")
    accent = "#a855f7" if incognito else "#6366f1"
    search_tpl = str(store.get_setting("search_engine", "https://www.google.com/search?q={query}"))
    if "{query}" not in search_tpl:
        search_tpl = "https://www.google.com/search?q={query}"
    cards = "".join(
        f'<a class="sc" href="{html_mod.escape(s["url"])}" '
        f'style="background:{card};border-color:{border};color:{text}">'
        f'<div class="ic" style="background:{html_mod.escape(s["color"])}">{html_mod.escape(s["icon"])}</div>'
        f'<span>{html_mod.escape(s["title"])}</span></a>'
        for s in shortcuts
        if s["url"].startswith(("http://", "https://"))
    )
    if not cards:
        for title, url, icon, color in [
            ("Google", "https://www.google.com", "G", "#4285f4"),
            ("YouTube", "https://www.youtube.com", "▶", "#ef4444"),
            ("GitHub", "https://github.com", "⌘", "#6366f1"),
            ("Wikipedia", "https://www.wikipedia.org", "W", "#64748b"),
        ]:
            cards += (
                f'<a class="sc" href="{url}" style="background:{card};border-color:{border};color:{text}">'
                f'<div class="ic" style="background:{color}">{icon}</div><span>{title}</span></a>'
            )
    greeting = "Private Incognito Session" if incognito else str(store.get_setting("newtab_greeting", "Prizm Browser"))
    return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>New Tab</title>
<style>
  body {{ margin:0; font-family:system-ui,-apple-system,sans-serif; background:{bg}; color:{text};
          min-height:100vh; display:flex; flex-direction:column; align-items:center; justify-content:center; gap:22px; }}
  h1 {{ margin:0; font-size:44px; letter-spacing:-0.03em; }}
  .sub {{ color:{muted}; margin-top:-14px; font-size:15px; }}
  form {{ display:flex; width:min(620px,90vw); background:{card}; border:1px solid {border};
          border-radius:999px; padding:6px 8px 6px 20px; box-shadow:0 12px 30px rgba(0,0,0,.28); }}
  input {{ flex:1; border:none; outline:none; background:transparent; color:{text}; font-size:16px; }}
  button {{ background:{accent}; color:#fff; border:none; border-radius:999px; padding:10px 20px; font-weight:600; cursor:pointer; }}
  .grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(112px,1fr)); gap:12px; width:min(640px,90vw); }}
  .sc {{ display:flex; flex-direction:column; align-items:center; gap:8px; padding:16px 10px; border:1px solid;
         border-radius:14px; text-decoration:none; font-size:13px; font-weight:500; }}
  .sc:hover {{ border-color:{accent}; transform:translateY(-2px); }}
  .ic {{ width:42px; height:42px; border-radius:12px; display:grid; place-items:center; color:#fff; font-size:18px; }}
  .stats {{ color:{muted}; font-size:12.5px; }}
</style></head>
<body>
  <h1>{html_mod.escape(greeting)}</h1>
  <div class="sub">Powered by real Chromium/WebEngine · Prizm Shield {'ON' if blocker.enabled else 'OFF'}</div>
  <form onsubmit="location.href='{search_tpl}'.replace('{{query}}', encodeURIComponent(document.getElementById('q').value)); return false;">
    <input id="q" placeholder="Search Google or type a URL..." autofocus />
    <button type="submit">Search</button>
  </form>
  <div class="grid">{cards}</div>
  <div class="stats">🛡 {stats['blocked_count']} blocked · ◷ {stats['history_count']} visited · ★ {stats['bookmarks_count']} bookmarks</div>
</body></html>"""


def _launch_qt(start_url: str = "prism://newtab", window_title: str = "Prizm Browser") -> None:
    """Launch a full native Chromium/WebEngine desktop browser with tabs, incognito, Shield, and DevTools."""
    try:
        from PyQt6.QtCore import QPointF, QSize, QUrl, Qt
        from PyQt6.QtGui import QAction, QColor, QIcon, QKeySequence, QLinearGradient, QPainter, QPixmap, QPolygonF
        from PyQt6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineUrlRequestInterceptor
        from PyQt6.QtWebEngineWidgets import QWebEngineView
        from PyQt6.QtWidgets import (
            QApplication,
            QDialog,
            QHBoxLayout,
            QLineEdit,
            QListWidget,
            QMainWindow,
            QMessageBox,
            QPushButton,
            QTabWidget,
            QToolBar,
            QVBoxLayout,
        )
    except ImportError:
        from PySide6.QtCore import QPointF, QSize, QUrl, Qt  # type: ignore
        from PySide6.QtGui import (  # type: ignore
            QAction,
            QColor,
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
            QDialog,
            QHBoxLayout,
            QLineEdit,
            QListWidget,
            QMainWindow,
            QMessageBox,
            QPushButton,
            QTabWidget,
            QToolBar,
            QVBoxLayout,
        )

    store = ProfileStore()
    blocker = AdBlocker(store)
    dark = [store.get_setting("theme", "dark") != "light"]
    downloads_dir = Path(str(store.get_setting("downloads_dir", Path.home() / "Downloads")))
    downloads_dir.mkdir(parents=True, exist_ok=True)

    app = QApplication(sys.argv)
    app.setApplicationName(window_title)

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
        def interceptRequest(self, info) -> None:  # noqa: N802
            url = info.requestUrl().toString()
            first_party = info.firstPartyUrl().host()
            if blocker.should_block(url, page_host=first_party, record=True).blocked:
                info.block(True)

    interceptor = PrismInterceptor()
    main_profile = QWebEngineProfile.defaultProfile()
    main_profile.setUrlRequestInterceptor(interceptor)

    # Off-the-record profile for true Incognito tabs (no cookies, cache, or history persisted)
    incognito_profile = QWebEngineProfile()
    incognito_profile.setUrlRequestInterceptor(interceptor)

    win = QMainWindow()
    win.setWindowTitle(window_title)
    win.setWindowIcon(QIcon(icon_image))
    win.resize(1280, 860)

    tabs = QTabWidget()
    tabs.setTabsClosable(True)
    tabs.setMovable(True)
    tabs.setDocumentMode(True)
    win.setCentralWidget(tabs)

    tb = QToolBar("Navigation")
    tb.setMovable(False)
    tb.setIconSize(QSize(18, 18))
    win.addToolBar(tb)

    bm_bar = QToolBar("Bookmarks")
    bm_bar.setMovable(False)
    win.addToolBarBreak()
    win.addToolBar(bm_bar)

    url_bar = QLineEdit()
    url_bar.setPlaceholderText("Search or enter address (e.g. google.com, youtube.com)...")

    status = win.statusBar()
    devtools_windows: dict[int, QWebEngineView] = {}

    def apply_theme() -> None:
        cur = tabs.currentWidget()
        is_inc = bool(getattr(cur, "_prism_incognito", False))
        win.setStyleSheet(_qt_stylesheet(dark[0], is_inc))

    def rebuild_bookmarks_bar() -> None:
        bm_bar.clear()
        for bm in store.list_bookmarks()[:12]:
            act = QAction(f"★ {bm['title'][:22]}", win)
            u = bm["url"]
            act.triggered.connect(lambda _c=False, url=u: navigate_current(url))
            bm_bar.addAction(act)
        bm_bar.setVisible(bool(store.get_setting("show_bookmarks_bar", True)))

    def on_download(item) -> None:
        filename = item.downloadFileName() or "download"
        dest = downloads_dir / filename
        item.setDownloadDirectory(str(downloads_dir))
        item.setDownloadFileName(filename)
        dl_id = store.create_download(item.url().toString(), filename, str(dest), status="downloading")
        item.accept()
        status.showMessage(f"Downloading {filename}...", 4000)

        def _done() -> None:
            store.update_download(dl_id, size_bytes=dest.stat().st_size if dest.exists() else 0, status="completed", finished=True)
            status.showMessage(f"Downloaded {filename}", 4000)

        item.isFinishedChanged.connect(lambda: _done() if item.isFinished() else None)

    main_profile.downloadRequested.connect(on_download)
    incognito_profile.downloadRequested.connect(on_download)

    def load_url_into(view: QWebEngineView, raw: str) -> None:
        is_inc = bool(getattr(view, "_prism_incognito", False))
        if not raw or raw.startswith("prism://newtab"):
            view.setHtml(_newtab_html(store, blocker, dark[0], is_inc), QUrl("prism://newtab"))
            url_bar.setText("")
            return
        search_tpl = str(store.get_setting("search_engine", "https://www.google.com/search?q={query}"))
        target = resolve_input(raw, search_tpl)
        target, _ = blocker.strip_tracking_params(target)
        view.setUrl(QUrl(target))

    def navigate_current(raw: str) -> None:
        cur = tabs.currentWidget()
        if isinstance(cur, QWebEngineView):
            load_url_into(cur, raw)

    def add_tab(url: str = "prism://newtab", incognito: bool = False) -> QWebEngineView:
        profile = incognito_profile if incognito else main_profile
        view = QWebEngineView()
        page = QWebEnginePage(profile, view)
        view.setPage(page)
        view._prism_incognito = incognito  # type: ignore[attr-defined]

        idx = tabs.addTab(view, "🕶 Incognito" if incognito else "New Tab")
        tabs.setCurrentIndex(idx)

        def _on_url(u: QUrl) -> None:
            s = u.toString()
            if tabs.currentWidget() is view:
                url_bar.setText("" if s.startswith("prism://newtab") else s)
                bm_act.setText("★" if store.is_bookmarked(s) else "☆")

        def _on_title(t: str) -> None:
            prefix = "🕶 " if incognito else ""
            tabs.setTabText(tabs.indexOf(view), (prefix + (t or "New Tab"))[:24])
            u = view.url().toString()
            if not incognito and u.startswith(("http://", "https://")):
                store.record_history(t or u, u, mode="chromium", blocked_count=0)

        def _on_load_progress(p: int) -> None:
            if tabs.currentWidget() is view:
                if 0 < p < 100:
                    status.showMessage(f"Loading... {p}%")
                else:
                    status.showMessage(f"Shield {'ON' if blocker.enabled else 'OFF'} · {blocker.session_blocked_count} blocked this session")

        view.urlChanged.connect(_on_url)
        view.titleChanged.connect(_on_title)
        view.loadProgress.connect(_on_load_progress)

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
            cur.page().setDevToolsPage(dt.page())
            devtools_windows[key] = dt
        dt.show()
        dt.raise_()

    def show_list_dialog(title: str, rows: list[tuple[str, str]], on_clear=None) -> None:
        dlg = QDialog(win)
        dlg.setWindowTitle(title)
        dlg.resize(680, 440)
        layout = QVBoxLayout(dlg)
        lw = QListWidget()
        for label, _url in rows:
            lw.addItem(label)
        layout.addWidget(lw)
        btn_row = QHBoxLayout()
        if on_clear:
            clear_btn = QPushButton("Clear")
            clear_btn.clicked.connect(lambda: (on_clear(), lw.clear()))
            btn_row.addWidget(clear_btn)
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(dlg.close)
        btn_row.addWidget(close_btn)
        layout.addLayout(btn_row)

        def _open_item() -> None:
            row = lw.currentRow()
            if 0 <= row < len(rows) and rows[row][1]:
                navigate_current(rows[row][1])
                dlg.close()

        lw.itemDoubleClicked.connect(lambda _it: _open_item())
        dlg.exec()

    def toggle_bookmark() -> None:
        cur = tabs.currentWidget()
        if not isinstance(cur, QWebEngineView):
            return
        u = cur.url().toString()
        if not u or u.startswith("prism://"):
            return
        res = store.toggle_bookmark(cur.title() or u, u)
        bm_act.setText("★" if res["bookmarked"] else "☆")
        rebuild_bookmarks_bar()
        status.showMessage("Bookmark saved" if res["bookmarked"] else "Bookmark removed", 2500)

    def toggle_shield() -> None:
        blocker.enabled = not blocker.enabled
        store.update_settings({"adblock_enabled": blocker.enabled})
        shield_act.setText("🛡 ON" if blocker.enabled else "🛡 OFF")
        status.showMessage(f"Prizm Shield {'enabled' if blocker.enabled else 'paused'}", 2500)

    def toggle_theme() -> None:
        dark[0] = not dark[0]
        store.update_settings({"theme": "dark" if dark[0] else "light"})
        apply_theme()

    # Toolbar Actions
    back_act = QAction("←", win)
    back_act.triggered.connect(lambda: tabs.currentWidget().back())
    fwd_act = QAction("→", win)
    fwd_act.triggered.connect(lambda: tabs.currentWidget().forward())
    rel_act = QAction("↻", win)
    rel_act.triggered.connect(lambda: tabs.currentWidget().reload())
    home_act = QAction("⌂", win)
    home_act.triggered.connect(lambda: navigate_current("prism://newtab"))

    bm_act = QAction("☆", win)
    bm_act.setToolTip("Bookmark (Ctrl+D)")
    bm_act.triggered.connect(toggle_bookmark)

    shield_act = QAction("🛡 ON" if blocker.enabled else "🛡 OFF", win)
    shield_act.setToolTip("Toggle Prizm Shield Ad/Tracker Blocker")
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

    dl_act = QAction("↓", win)
    dl_act.setToolTip("Downloads (Ctrl+J)")
    dl_act.triggered.connect(
        lambda: show_list_dialog(
            "Downloads",
            [(f"{d['filename']} ({d['status']}) — {d['path']}", "") for d in store.list_downloads()],
            on_clear=store.clear_downloads,
        )
    )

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

    for act in (back_act, fwd_act, rel_act, home_act):
        tb.addAction(act)
    tb.addWidget(url_bar)
    for act in (bm_act, shield_act, hist_act, dl_act, new_act, inc_act, theme_act, dt_act):
        tb.addAction(act)

    url_bar.returnPressed.connect(lambda: navigate_current(url_bar.text()))
    tabs.currentChanged.connect(lambda _i: (apply_theme(), url_bar.setText("" if not tabs.currentWidget() or tabs.currentWidget().url().toString().startswith("prism://") else tabs.currentWidget().url().toString())))
    tabs.tabCloseRequested.connect(
        lambda i: tabs.removeTab(i) if tabs.count() > 1 else win.close()
    )

    # Shortcuts
    for key, fn in [
        ("Ctrl+T", lambda: add_tab("prism://newtab")),
        ("Ctrl+Shift+N", lambda: add_tab("prism://newtab", incognito=True)),
        ("Ctrl+W", lambda: tabs.removeTab(tabs.currentIndex()) if tabs.count() > 1 else win.close()),
        ("Ctrl+L", lambda: (url_bar.setFocus(), url_bar.selectAll())),
        ("Ctrl+R", lambda: tabs.currentWidget().reload()),
        ("Ctrl+D", toggle_bookmark),
        ("F12", open_devtools),
        ("Ctrl+Shift+I", open_devtools),
    ]:
        sc = QAction(win)
        sc.setShortcut(QKeySequence(key))
        sc.triggered.connect(fn)
        win.addAction(sc)

    rebuild_bookmarks_bar()
    add_tab(start_url if start_url.startswith(("http://", "https://", "prism://newtab")) else "prism://newtab")
    win.show()
    try:
        app.exec()
    finally:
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
