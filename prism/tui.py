"""Interactive terminal / text-based web browser (curses TUI) for Prizm Browser."""

from __future__ import annotations

import curses
import os
import re
import sys
from dataclasses import dataclass, field
from typing import Any

from prism.core.blocker import AdBlocker
from prism.core.storage import ProfileStore
from prism.engine import EnginePage, PrismEngine

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def _strip_ansi(s: str) -> str:
    return ANSI_RE.sub("", s)


def dump_page(url: str = "prism://newtab", width: int = 80, ansi: bool = True, incognito: bool = False) -> str:
    """Render a URL to plain or ANSI-colored terminal text (non-interactive)."""
    store = ProfileStore(incognito=incognito)
    blocker = AdBlocker(store)
    engine = PrismEngine(store=store, blocker=blocker)
    try:
        page = engine.load(url, viewport_width=float(width * 8))
        rendered, _ = page.to_text(width=width, ansi=ansi)
        header = f"═══ {page.title} ({page.final_url}) [blocked: {len(page.blocked_items)}, status: {page.status}] ═══"
        return f"{header}\n\n{rendered}\n"
    finally:
        store.close()


@dataclass
class TUITab:
    url: str
    title: str = "New Tab"
    incognito: bool = False
    history: list[str] = field(default_factory=list)
    history_index: int = -1
    scroll: int = 0
    selected_link: int = 0
    view_mode: str = "render"  # "render", "source", "inspector", "help"
    lines: list[str] = field(default_factory=list)
    links: list[dict[str, str]] = field(default_factory=list)
    page: EnginePage | None = None


class PrismTUI:
    """Curses-based multi-tab terminal browser sharing Prizm's core engine & profile."""

    def __init__(self, start_url: str = "prism://newtab", incognito: bool = False, db_path: str | None = None) -> None:
        self.store = ProfileStore(db_path=db_path, incognito=False)
        self.blocker = AdBlocker(self.store)
        self.engine = PrismEngine(store=self.store, blocker=self.blocker)

        self.inc_store = ProfileStore(incognito=True, seed_from=self.store)
        self.inc_blocker = AdBlocker(self.inc_store)
        self.inc_engine = PrismEngine(store=self.inc_store, blocker=self.inc_blocker)

        self.theme = str(self.store.get_setting("theme", "dark"))
        self.tabs: list[TUITab] = []
        self.active_idx = 0
        self.status_msg = "Press ? for help · g to open URL · q to quit"
        self.new_tab(start_url, incognito=incognito)

    def _ctx(self, tab: TUITab) -> tuple[ProfileStore, AdBlocker, PrismEngine]:
        if tab.incognito:
            return self.inc_store, self.inc_blocker, self.inc_engine
        return self.store, self.blocker, self.engine

    @property
    def active(self) -> TUITab:
        return self.tabs[self.active_idx]

    def new_tab(self, url: str = "prism://newtab", incognito: bool = False) -> None:
        tab = TUITab(url=url, incognito=incognito)
        self.tabs.append(tab)
        self.active_idx = len(self.tabs) - 1
        self.navigate(url, push_history=True, width=80)

    def close_tab(self) -> bool:
        if len(self.tabs) <= 1:
            return False
        self.tabs.pop(self.active_idx)
        self.active_idx = min(self.active_idx, len(self.tabs) - 1)
        return True

    def navigate(self, url: str, push_history: bool = True, width: int = 80) -> None:
        tab = self.active
        store, blocker, engine = self._ctx(tab)
        page = engine.load(url, viewport_width=float(max(40, width) * 8), theme=self.theme, record_history=True)
        tab.url = page.final_url
        tab.title = page.title or page.final_url
        tab.page = page
        tab.view_mode = "render"
        tab.scroll = 0
        tab.selected_link = 0
        if push_history:
            tab.history = tab.history[: tab.history_index + 1]
            if not tab.history or tab.history[-1] != tab.url:
                tab.history.append(tab.url)
                tab.history_index = len(tab.history) - 1
        self._rebuild_lines(tab, width)
        self.status_msg = f"Loaded {tab.url} ({page.timings_ms.get('total', 0)} ms, {len(page.blocked_items)} blocked)"

    def _rebuild_lines(self, tab: TUITab, width: int) -> None:
        if tab.view_mode == "help":
            tab.lines = [
                "PRIZM TERMINAL BROWSER — KEYBOARD SHORTCUTS",
                "═══════════════════════════════════════════",
                "",
                "  g / o / l     Open URL or search query",
                "  1 - 9         Follow numbered link directly",
                "  Tab / n       Cycle through links on page",
                "  Enter         Open selected link",
                "  j / k / ↑ / ↓ Scroll down / up",
                "  Space / PgDn  Page down      PgUp  Page up",
                "  b / f / r     Back / Forward / Reload",
                "  t / x         New tab / Close tab",
                "  [ / ]         Previous / Next tab",
                "  I             Open new Incognito tab",
                "  d / B         Toggle bookmark / Open Bookmarks",
                "  y / D         Open History / Download current page",
                "  s             View raw HTML source",
                "  i             Inspect DOM, CSS rules & layout metrics",
                "  a             Toggle Prizm Shield (ad/tracker blocker)",
                "  T             Toggle Dark / Light theme",
                "  ?             Toggle this Help screen",
                "  q             Quit Prizm TUI",
            ]
            return
        if not tab.page:
            tab.lines = ["(empty tab)"]
            return
        if tab.view_mode == "source":
            tab.lines = [f"{i + 1:4d} │ {ln}" for i, ln in enumerate(tab.page.source_html.splitlines())]
            return
        if tab.view_mode == "inspector":
            p = tab.page
            lines = [
                "PRIZM ENGINE INSPECTOR",
                "══════════════════════",
                f"URL:          {p.final_url}",
                f"Title:        {p.title}",
                f"Status:       {p.status}  ({p.content_type})",
                f"Elements:     {p.dom.element_count()}",
                f"CSS Rules:    {len(p.author_css_rules)} author rules",
                f"Display Cmds: {len(p.display_list)}",
                f"Links:        {len(p.links)}",
                f"Blocked:      {len(p.blocked_items)}",
                f"Timings (ms): {p.timings_ms}",
                "",
                "BLOCKED REQUESTS:",
            ]
            if p.blocked_items:
                for bi in p.blocked_items:
                    lines.append(f"  ✖ [{bi['type']}] {bi['host']}  (rule: {bi['rule']})")
            else:
                lines.append("  (none)")
            lines.append("")
            lines.append("AUTHOR CSS RULES:")
            for r in p.author_css_rules[:25]:
                decls = "; ".join(f"{d.prop}: {d.value}" for d in r.declarations[:6])
                lines.append(f"  {', '.join(r.selectors)} {{ {decls} }}")
            lines.append("")
            lines.append("PARSER WARNINGS:")
            for w in p.warnings[:15] or ["(none)"]:
                lines.append(f"  • {w}")
            tab.lines = lines
            return

        rendered, links = tab.page.to_text(width=max(30, width - 2), ansi=False)
        tab.lines = rendered.splitlines()
        tab.links = links

    def _init_colors(self) -> None:
        curses.start_color()
        curses.use_default_colors()
        if self.theme == "light":
            curses.init_pair(1, curses.COLOR_BLACK, curses.COLOR_WHITE)
            curses.init_pair(2, curses.COLOR_WHITE, curses.COLOR_BLUE)
            curses.init_pair(3, curses.COLOR_WHITE, curses.COLOR_MAGENTA)
            curses.init_pair(4, curses.COLOR_BLUE, -1)
        else:
            curses.init_pair(1, curses.COLOR_WHITE, curses.COLOR_BLACK)
            curses.init_pair(2, curses.COLOR_WHITE, curses.COLOR_BLUE)
            curses.init_pair(3, curses.COLOR_WHITE, curses.COLOR_MAGENTA)
            curses.init_pair(4, curses.COLOR_CYAN, -1)

    def _prompt(self, stdscr: Any, label: str, initial: str = "") -> str | None:
        h, w = stdscr.getmaxyx()
        curses.echo()
        curses.curs_set(1)
        try:
            stdscr.move(h - 1, 0)
            stdscr.clrtoeol()
            prompt_str = f"{label}: "
            stdscr.addnstr(h - 1, 0, prompt_str, w - 1, curses.A_BOLD)
            if initial:
                stdscr.addnstr(h - 1, len(prompt_str), initial, w - len(prompt_str) - 1)
            stdscr.refresh()
            raw = stdscr.getstr(h - 1, len(prompt_str), max(10, w - len(prompt_str) - 2))
            val = raw.decode("utf-8", errors="replace").strip()
            return val or None
        except Exception:
            return None
        finally:
            curses.noecho()
            curses.curs_set(0)

    def run(self, stdscr: Any) -> None:
        curses.curs_set(0)
        stdscr.keypad(True)
        self._init_colors()

        while True:
            h, w = stdscr.getmaxyx()
            tab = self.active
            store, blocker, _ = self._ctx(tab)
            body_h = max(3, h - 4)
            stdscr.erase()

            # Row 0: Tab bar
            bar_attr = curses.color_pair(3) if tab.incognito else curses.color_pair(2)
            stdscr.addnstr(0, 0, " " * w, w - 1, bar_attr)
            col = 1
            prefix = "◈ PRIZM [INCOGNITO]" if tab.incognito else "◈ PRIZM"
            stdscr.addnstr(0, col, prefix, w - col - 1, bar_attr | curses.A_BOLD)
            col += len(prefix) + 2
            for idx, t in enumerate(self.tabs):
                label = f" [{'*' if idx == self.active_idx else ' '}{idx + 1}:{'🕶' if t.incognito else ''}{t.title[:16]}] "
                attr = (bar_attr | curses.A_REVERSE) if idx == self.active_idx else bar_attr
                if col + len(label) < w:
                    stdscr.addnstr(0, col, label, w - col - 1, attr)
                col += len(label) + 1

            # Row 1: Address bar
            bm = "★" if store.is_bookmarked(tab.url) else "☆"
            sh = f"🛡{len(tab.page.blocked_items) if tab.page else 0}" if blocker.enabled else "🛡OFF"
            addr = f" {bm} {tab.url}   [{tab.view_mode.upper()}]  {sh} "
            stdscr.addnstr(1, 0, addr, w - 1, curses.color_pair(4) | curses.A_BOLD)

            # Body
            max_scroll = max(0, len(tab.lines) - body_h)
            tab.scroll = max(0, min(tab.scroll, max_scroll))
            for row_i in range(body_h):
                li = tab.scroll + row_i
                if li < len(tab.lines):
                    stdscr.addnstr(2 + row_i, 1, _strip_ansi(tab.lines[li]), max(1, w - 2), curses.color_pair(1))

            # Selected link preview & status bar
            link_hint = ""
            if tab.links and 0 <= tab.selected_link < len(tab.links):
                lk = tab.links[tab.selected_link]
                link_hint = f"Link [{lk['index']}]: {lk['href']}  "
            pct = 100 if max_scroll == 0 else int((tab.scroll / max_scroll) * 100)
            footer = f" {pct:3d}% │ {link_hint}{self.status_msg}"
            stdscr.addnstr(h - 2, 0, "─" * max(1, w - 1), w - 1, curses.color_pair(4))
            stdscr.addnstr(h - 1, 0, footer, w - 1, curses.A_REVERSE)
            stdscr.refresh()

            ch = stdscr.getch()
            if ch in (ord("q"), ord("Q")):
                break
            if ch in (ord("j"), curses.KEY_DOWN):
                tab.scroll += 1
            elif ch in (ord("k"), curses.KEY_UP):
                tab.scroll -= 1
            elif ch in (ord(" "), curses.KEY_NPAGE):
                tab.scroll += max(3, body_h - 2)
            elif ch in (curses.KEY_PPAGE,):
                tab.scroll -= max(3, body_h - 2)
            elif ch == curses.KEY_HOME:
                tab.scroll = 0
            elif ch == curses.KEY_END:
                tab.scroll = max_scroll
            elif ch in (ord("g"), ord("o"), ord("l")):
                entered = self._prompt(stdscr, "Go to URL or search")
                if entered:
                    self.navigate(entered, width=w)
            elif ch == ord("r"):
                self.navigate(tab.url, push_history=False, width=w)
            elif ch in (ord("b"), ord("H")):
                if tab.history_index > 0:
                    tab.history_index -= 1
                    self.navigate(tab.history[tab.history_index], push_history=False, width=w)
            elif ch in (ord("f"), ord("L")):
                if tab.history_index < len(tab.history) - 1:
                    tab.history_index += 1
                    self.navigate(tab.history[tab.history_index], push_history=False, width=w)
            elif ch == ord("t"):
                self.new_tab("prism://newtab", incognito=False)
            elif ch == ord("I"):
                self.new_tab("prism://newtab", incognito=True)
                self.status_msg = "Opened Incognito tab (in-memory only)"
            elif ch == ord("x"):
                if not self.close_tab():
                    break
            elif ch == ord("["):
                self.active_idx = (self.active_idx - 1) % len(self.tabs)
            elif ch == ord("]"):
                self.active_idx = (self.active_idx + 1) % len(self.tabs)
            elif ch in (9, ord("n")):  # Tab / n
                if tab.links:
                    tab.selected_link = (tab.selected_link + 1) % len(tab.links)
            elif ch in (10, 13, curses.KEY_ENTER):
                if tab.links and 0 <= tab.selected_link < len(tab.links):
                    self.navigate(tab.links[tab.selected_link]["href"], width=w)
            elif ord("1") <= ch <= ord("9"):
                idx = ch - ord("1")
                if idx < len(tab.links):
                    self.navigate(tab.links[idx]["href"], width=w)
            elif ch == ord("d"):
                res = store.toggle_bookmark(tab.title, tab.url)
                self.status_msg = "Bookmark saved ★" if res.get("bookmarked") else "Bookmark removed"
            elif ch == ord("B"):
                self.navigate("prism://bookmarks", width=w)
            elif ch == ord("y"):
                self.navigate("prism://history", width=w)
            elif ch == ord("D"):
                _, _, engine = self._ctx(tab)
                res = engine.fetcher.download(tab.url)
                self.status_msg = f"Downloaded: {res['filename']}" if res["status"] == "completed" else f"Download failed: {res.get('error')}"
            elif ch == ord("s"):
                tab.view_mode = "render" if tab.view_mode == "source" else "source"
                tab.scroll = 0
                self._rebuild_lines(tab, w)
            elif ch == ord("i"):
                tab.view_mode = "render" if tab.view_mode == "inspector" else "inspector"
                tab.scroll = 0
                self._rebuild_lines(tab, w)
            elif ch == ord("?"):
                tab.view_mode = "render" if tab.view_mode == "help" else "help"
                tab.scroll = 0
                self._rebuild_lines(tab, w)
            elif ch == ord("a"):
                blocker.enabled = not blocker.enabled
                self.status_msg = f"Prizm Shield {'ENABLED' if blocker.enabled else 'DISABLED'}"
                if tab.page:
                    self.navigate(tab.url, push_history=False, width=w)
            elif ch == ord("T"):
                self.theme = "light" if self.theme == "dark" else "dark"
                self.store.update_settings({"theme": self.theme})
                self._init_colors()
                self.status_msg = f"Theme switched to {self.theme}"

    def close(self) -> None:
        self.store.close()
        self.inc_store.close()


def run_tui(start_url: str = "prism://newtab", incognito: bool = False) -> None:
    if not sys.stdout.isatty() or not sys.stdin.isatty():
        print(dump_page(start_url, width=88, ansi=False, incognito=incognito))
        return
    app = PrismTUI(start_url=start_url, incognito=incognito)
    try:
        curses.wrapper(app.run)
    finally:
        app.close()
