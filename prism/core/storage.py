"""SQLite-backed browser profile storage with full incognito isolation."""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

DEFAULT_DATA_DIR = Path.home() / ".prism-browser"

DEFAULT_SETTINGS: dict[str, Any] = {
    "theme": "dark",
    "accent": "indigo",
    "newtab_greeting": "Welcome to Prizm",
    "newtab_background": "aurora",
    "show_clock": True,
    "show_stats": True,
    "show_bookmarks_bar": True,
    "search_engine": "https://duckduckgo.com/?q={query}",
    "homepage": "prism://newtab",
    "adblock_enabled": True,
    "strip_tracking_params": True,
    "default_render_mode": "proxy",
    "font_size": 15,
    "downloads_dir": str(DEFAULT_DATA_DIR / "downloads"),
    "user_agent": "PrizmBrowser/1.0 (Custom Engine; Python)",
}

DEFAULT_SHORTCUTS: list[dict[str, str]] = [
    {"title": "Engine Demo", "url": "prism://engine-demo", "icon": "⚡", "color": "#6366f1"},
    {"title": "Welcome", "url": "prism://welcome", "icon": "🌈", "color": "#ec4899"},
    {"title": "Example.com", "url": "https://example.com", "icon": "🌐", "color": "#0ea5e9"},
    {"title": "Bookmarks", "url": "prism://bookmarks", "icon": "★", "color": "#f59e0b"},
    {"title": "History", "url": "prism://history", "icon": "◷", "color": "#10b981"},
    {"title": "Downloads", "url": "prism://downloads", "icon": "↓", "color": "#8b5cf6"},
    {"title": "Ad Blocker", "url": "prism://blocked", "icon": "🛡", "color": "#ef4444"},
    {"title": "Settings", "url": "prism://settings", "icon": "⚙", "color": "#64748b"},
]

DEFAULT_BOOKMARKS: list[dict[str, str]] = [
    {"title": "Prizm Engine Demo", "url": "prism://engine-demo", "folder": "Prizm"},
    {"title": "Welcome to Prizm", "url": "prism://welcome", "folder": "Prizm"},
    {"title": "Keyboard Shortcuts & Help", "url": "prism://help", "folder": "Prizm"},
    {"title": "Example Domain", "url": "https://example.com", "folder": "Web"},
]


class ProfileStore:
    """Thread-safe SQLite store for bookmarks, history, downloads, settings, and blocker state.

    When ``incognito=True``, an in-memory database is used so nothing is persisted to disk.
    """

    def __init__(
        self,
        db_path: str | Path | None = None,
        incognito: bool = False,
        seed_from: "ProfileStore | None" = None,
    ) -> None:
        self.incognito = incognito
        self._lock = threading.RLock()
        if incognito or db_path == ":memory:":
            self.db_path: Path | None = None
            self._conn = sqlite3.connect(":memory:", check_same_thread=False)
        else:
            path = Path(db_path) if db_path else DEFAULT_DATA_DIR / "profile.db"
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                self.db_path = path
                self._conn = sqlite3.connect(str(path), check_same_thread=False)
            except OSError:
                self.db_path = None
                self.incognito = True
                self._conn = sqlite3.connect(":memory:", check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()
        if seed_from is not None:
            self._seed_from(seed_from)
        else:
            self._seed_defaults()

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS bookmarks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    url TEXT NOT NULL UNIQUE,
                    folder TEXT NOT NULL DEFAULT 'Bookmarks Bar',
                    created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    url TEXT NOT NULL,
                    visited_at REAL NOT NULL,
                    mode TEXT NOT NULL DEFAULT 'engine',
                    blocked_count INTEGER NOT NULL DEFAULT 0
                );
                CREATE INDEX IF NOT EXISTS idx_history_visited ON history(visited_at DESC);
                CREATE INDEX IF NOT EXISTS idx_history_url ON history(url);
                CREATE TABLE IF NOT EXISTS downloads (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    url TEXT NOT NULL,
                    filename TEXT NOT NULL,
                    path TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'completed',
                    error TEXT NOT NULL DEFAULT '',
                    mime_type TEXT NOT NULL DEFAULT 'application/octet-stream',
                    started_at REAL NOT NULL,
                    finished_at REAL
                );
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS shortcuts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    url TEXT NOT NULL,
                    icon TEXT NOT NULL DEFAULT '🌐',
                    color TEXT NOT NULL DEFAULT '#6366f1',
                    position INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS custom_block_rules (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    rule TEXT NOT NULL UNIQUE,
                    enabled INTEGER NOT NULL DEFAULT 1,
                    created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS allowlist (
                    host TEXT PRIMARY KEY,
                    created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS blocked_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    url TEXT NOT NULL,
                    host TEXT NOT NULL,
                    page_host TEXT NOT NULL,
                    rule TEXT NOT NULL,
                    resource_type TEXT NOT NULL,
                    blocked_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_blocked_at ON blocked_log(blocked_at DESC);
                """
            )
            self._conn.commit()

    def _seed_defaults(self) -> None:
        with self._lock:
            existing_settings = {
                row["key"] for row in self._conn.execute("SELECT key FROM settings").fetchall()
            }
            for key, value in DEFAULT_SETTINGS.items():
                if key not in existing_settings:
                    self._conn.execute(
                        "INSERT INTO settings (key, value) VALUES (?, ?)",
                        (key, json.dumps(value)),
                    )
            if self._conn.execute("SELECT COUNT(*) FROM shortcuts").fetchone()[0] == 0:
                for idx, sc in enumerate(DEFAULT_SHORTCUTS):
                    self._conn.execute(
                        "INSERT INTO shortcuts (title, url, icon, color, position) VALUES (?, ?, ?, ?, ?)",
                        (sc["title"], sc["url"], sc["icon"], sc["color"], idx),
                    )
            if self._conn.execute("SELECT COUNT(*) FROM bookmarks").fetchone()[0] == 0:
                now = time.time()
                for bm in DEFAULT_BOOKMARKS:
                    self._conn.execute(
                        "INSERT OR IGNORE INTO bookmarks (title, url, folder, created_at) VALUES (?, ?, ?, ?)",
                        (bm["title"], bm["url"], bm["folder"], now),
                    )
            self._conn.commit()

    def _seed_from(self, other: "ProfileStore") -> None:
        """Copy non-tracking preferences (settings, bookmarks, shortcuts, rules) for incognito."""
        with self._lock:
            for key, value in other.get_settings().items():
                self._conn.execute(
                    "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                    (key, json.dumps(value)),
                )
            for bm in other.list_bookmarks():
                self._conn.execute(
                    "INSERT OR IGNORE INTO bookmarks (title, url, folder, created_at) VALUES (?, ?, ?, ?)",
                    (bm["title"], bm["url"], bm["folder"], bm["created_at"]),
                )
            for idx, sc in enumerate(other.list_shortcuts()):
                self._conn.execute(
                    "INSERT INTO shortcuts (title, url, icon, color, position) VALUES (?, ?, ?, ?, ?)",
                    (sc["title"], sc["url"], sc["icon"], sc["color"], idx),
                )
            for rule in other.list_custom_block_rules():
                self._conn.execute(
                    "INSERT OR IGNORE INTO custom_block_rules (rule, enabled, created_at) VALUES (?, ?, ?)",
                    (rule["rule"], 1 if rule["enabled"] else 0, rule["created_at"]),
                )
            for host in other.list_allowlist():
                self._conn.execute(
                    "INSERT OR IGNORE INTO allowlist (host, created_at) VALUES (?, ?)",
                    (host, time.time()),
                )
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # ── Settings ─────────────────────────────────────────────────────────────
    def get_settings(self) -> dict[str, Any]:
        with self._lock:
            result = dict(DEFAULT_SETTINGS)
            for row in self._conn.execute("SELECT key, value FROM settings").fetchall():
                try:
                    result[row["key"]] = json.loads(row["value"])
                except json.JSONDecodeError:
                    result[row["key"]] = row["value"]
            return result

    def get_setting(self, key: str, default: Any = None) -> Any:
        return self.get_settings().get(key, default)

    def update_settings(self, updates: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            for key, value in updates.items():
                if key in DEFAULT_SETTINGS:
                    self._conn.execute(
                        "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                        (key, json.dumps(value)),
                    )
            self._conn.commit()
        return self.get_settings()

    # ── Shortcuts ────────────────────────────────────────────────────────────
    def list_shortcuts(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, title, url, icon, color, position FROM shortcuts ORDER BY position ASC, id ASC"
            ).fetchall()
            return [dict(r) for r in rows]

    def add_shortcut(self, title: str, url: str, icon: str = "🌐", color: str = "#6366f1") -> dict[str, Any]:
        with self._lock:
            max_pos = self._conn.execute("SELECT COALESCE(MAX(position), -1) FROM shortcuts").fetchone()[0]
            cur = self._conn.execute(
                "INSERT INTO shortcuts (title, url, icon, color, position) VALUES (?, ?, ?, ?, ?)",
                (title.strip() or url, url.strip(), icon.strip() or "🌐", color.strip() or "#6366f1", max_pos + 1),
            )
            self._conn.commit()
            return {
                "id": cur.lastrowid,
                "title": title.strip() or url,
                "url": url.strip(),
                "icon": icon.strip() or "🌐",
                "color": color.strip() or "#6366f1",
                "position": max_pos + 1,
            }

    def delete_shortcut(self, shortcut_id: int) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM shortcuts WHERE id = ?", (shortcut_id,))
            self._conn.commit()
            return cur.rowcount > 0

    # ── Bookmarks ────────────────────────────────────────────────────────────
    def list_bookmarks(self, query: str = "", folder: str = "") -> list[dict[str, Any]]:
        with self._lock:
            sql = "SELECT id, title, url, folder, created_at FROM bookmarks WHERE 1=1"
            params: list[Any] = []
            if query:
                sql += " AND (title LIKE ? OR url LIKE ?)"
                q = f"%{query}%"
                params.extend([q, q])
            if folder:
                sql += " AND folder = ?"
                params.append(folder)
            sql += " ORDER BY created_at DESC, id DESC"
            return [dict(r) for r in self._conn.execute(sql, params).fetchall()]

    def is_bookmarked(self, url: str) -> bool:
        with self._lock:
            row = self._conn.execute("SELECT 1 FROM bookmarks WHERE url = ?", (url,)).fetchone()
            return row is not None

    def add_bookmark(self, title: str, url: str, folder: str = "Bookmarks Bar") -> dict[str, Any]:
        now = time.time()
        clean_title = (title or url).strip()
        clean_url = url.strip()
        clean_folder = (folder or "Bookmarks Bar").strip()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO bookmarks (title, url, folder, created_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(url) DO UPDATE SET title=excluded.title, folder=excluded.folder
                """,
                (clean_title, clean_url, clean_folder, now),
            )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT id, title, url, folder, created_at FROM bookmarks WHERE url = ?",
                (clean_url,),
            ).fetchone()
            return dict(row)

    def remove_bookmark(self, url: str = "", bookmark_id: int | None = None) -> bool:
        with self._lock:
            if bookmark_id is not None:
                cur = self._conn.execute("DELETE FROM bookmarks WHERE id = ?", (bookmark_id,))
            else:
                cur = self._conn.execute("DELETE FROM bookmarks WHERE url = ?", (url,))
            self._conn.commit()
            return cur.rowcount > 0

    def toggle_bookmark(self, title: str, url: str, folder: str = "Bookmarks Bar") -> dict[str, Any]:
        if self.is_bookmarked(url):
            self.remove_bookmark(url=url)
            return {"bookmarked": False, "url": url}
        bm = self.add_bookmark(title, url, folder)
        return {"bookmarked": True, "bookmark": bm}

    # ── History ──────────────────────────────────────────────────────────────
    def record_history(
        self,
        title: str,
        url: str,
        mode: str = "engine",
        blocked_count: int = 0,
    ) -> int | None:
        if not url or url.startswith("data:"):
            return None
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO history (title, url, visited_at, mode, blocked_count) VALUES (?, ?, ?, ?, ?)",
                ((title or url).strip(), url.strip(), time.time(), mode, blocked_count),
            )
            self._conn.commit()
            return cur.lastrowid

    def list_history(self, query: str = "", limit: int = 200) -> list[dict[str, Any]]:
        with self._lock:
            if query:
                q = f"%{query}%"
                rows = self._conn.execute(
                    """
                    SELECT id, title, url, visited_at, mode, blocked_count
                    FROM history
                    WHERE title LIKE ? OR url LIKE ?
                    ORDER BY visited_at DESC, id DESC
                    LIMIT ?
                    """,
                    (q, q, limit),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    """
                    SELECT id, title, url, visited_at, mode, blocked_count
                    FROM history
                    ORDER BY visited_at DESC, id DESC
                    LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
            return [dict(r) for r in rows]

    def delete_history_item(self, item_id: int) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM history WHERE id = ?", (item_id,))
            self._conn.commit()
            return cur.rowcount > 0

    def clear_history(self) -> int:
        with self._lock:
            cur = self._conn.execute("DELETE FROM history")
            self._conn.commit()
            return cur.rowcount

    def suggest(self, prefix: str, limit: int = 8) -> list[dict[str, str]]:
        q = f"%{prefix.strip()}%"
        results: list[dict[str, str]] = []
        seen: set[str] = set()
        with self._lock:
            for row in self._conn.execute(
                "SELECT title, url FROM bookmarks WHERE title LIKE ? OR url LIKE ? LIMIT ?",
                (q, q, limit),
            ).fetchall():
                if row["url"] not in seen:
                    seen.add(row["url"])
                    results.append({"title": row["title"], "url": row["url"], "source": "bookmark"})
            for row in self._conn.execute(
                """
                SELECT title, url, MAX(visited_at) as last_visit
                FROM history
                WHERE title LIKE ? OR url LIKE ?
                GROUP BY url
                ORDER BY last_visit DESC
                LIMIT ?
                """,
                (q, q, limit),
            ).fetchall():
                if row["url"] not in seen:
                    seen.add(row["url"])
                    results.append({"title": row["title"], "url": row["url"], "source": "history"})
        return results[:limit]

    # ── Downloads ────────────────────────────────────────────────────────────
    def create_download(
        self,
        url: str,
        filename: str,
        path: str,
        mime_type: str = "application/octet-stream",
        status: str = "downloading",
    ) -> int:
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO downloads (url, filename, path, size_bytes, status, error, mime_type, started_at)
                VALUES (?, ?, ?, 0, ?, '', ?, ?)
                """,
                (url, filename, path, status, mime_type, time.time()),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def update_download(
        self,
        download_id: int,
        size_bytes: int | None = None,
        status: str | None = None,
        error: str | None = None,
        mime_type: str | None = None,
        finished: bool = False,
    ) -> None:
        fields: list[str] = []
        params: list[Any] = []
        if size_bytes is not None:
            fields.append("size_bytes = ?")
            params.append(size_bytes)
        if status is not None:
            fields.append("status = ?")
            params.append(status)
        if error is not None:
            fields.append("error = ?")
            params.append(error)
        if mime_type is not None:
            fields.append("mime_type = ?")
            params.append(mime_type)
        if finished:
            fields.append("finished_at = ?")
            params.append(time.time())
        if not fields:
            return
        params.append(download_id)
        with self._lock:
            self._conn.execute(f"UPDATE downloads SET {', '.join(fields)} WHERE id = ?", params)
            self._conn.commit()

    def list_downloads(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM downloads ORDER BY started_at DESC, id DESC LIMIT ?",
                (limit,),
            ).fetchall()
            out = []
            for r in rows:
                item = dict(r)
                item["exists"] = os.path.exists(item["path"]) if item.get("path") else False
                out.append(item)
            return out

    def delete_download(self, download_id: int, remove_file: bool = False) -> bool:
        with self._lock:
            row = self._conn.execute("SELECT path FROM downloads WHERE id = ?", (download_id,)).fetchone()
            if not row:
                return False
            if remove_file and row["path"] and os.path.isfile(row["path"]):
                try:
                    os.remove(row["path"])
                except OSError:
                    pass
            self._conn.execute("DELETE FROM downloads WHERE id = ?", (download_id,))
            self._conn.commit()
            return True

    def clear_downloads(self) -> int:
        with self._lock:
            cur = self._conn.execute("DELETE FROM downloads")
            self._conn.commit()
            return cur.rowcount

    # ── Blocker rules, allowlist, logs ───────────────────────────────────────
    def list_custom_block_rules(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, rule, enabled, created_at FROM custom_block_rules ORDER BY created_at DESC"
            ).fetchall()
            return [
                {"id": r["id"], "rule": r["rule"], "enabled": bool(r["enabled"]), "created_at": r["created_at"]}
                for r in rows
            ]

    def add_custom_block_rule(self, rule: str) -> dict[str, Any]:
        clean = rule.strip()
        now = time.time()
        with self._lock:
            self._conn.execute(
                "INSERT OR REPLACE INTO custom_block_rules (rule, enabled, created_at) VALUES (?, 1, ?)",
                (clean, now),
            )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT id, rule, enabled, created_at FROM custom_block_rules WHERE rule = ?",
                (clean,),
            ).fetchone()
            return {"id": row["id"], "rule": row["rule"], "enabled": bool(row["enabled"]), "created_at": row["created_at"]}

    def delete_custom_block_rule(self, rule_id: int) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM custom_block_rules WHERE id = ?", (rule_id,))
            self._conn.commit()
            return cur.rowcount > 0

    def list_allowlist(self) -> list[str]:
        with self._lock:
            rows = self._conn.execute("SELECT host FROM allowlist ORDER BY host ASC").fetchall()
            return [r["host"] for r in rows]

    def set_allowlisted(self, host: str, allowed: bool) -> None:
        clean = host.strip().lower()
        if not clean:
            return
        with self._lock:
            if allowed:
                self._conn.execute(
                    "INSERT OR IGNORE INTO allowlist (host, created_at) VALUES (?, ?)",
                    (clean, time.time()),
                )
            else:
                self._conn.execute("DELETE FROM allowlist WHERE host = ?", (clean,))
            self._conn.commit()

    def record_blocked(
        self,
        url: str,
        host: str,
        page_host: str,
        rule: str,
        resource_type: str = "other",
    ) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO blocked_log (url, host, page_host, rule, resource_type, blocked_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (url, host, page_host, rule, resource_type, time.time()),
            )
            # Keep bounded log
            self._conn.execute(
                "DELETE FROM blocked_log WHERE id NOT IN (SELECT id FROM blocked_log ORDER BY id DESC LIMIT 500)"
            )
            self._conn.commit()

    def list_blocked_log(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM blocked_log ORDER BY blocked_at DESC, id DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    def clear_blocked_log(self) -> int:
        with self._lock:
            cur = self._conn.execute("DELETE FROM blocked_log")
            self._conn.commit()
            return cur.rowcount

    def stats(self) -> dict[str, int]:
        with self._lock:
            return {
                "history_count": self._conn.execute("SELECT COUNT(*) FROM history").fetchone()[0],
                "bookmarks_count": self._conn.execute("SELECT COUNT(*) FROM bookmarks").fetchone()[0],
                "downloads_count": self._conn.execute("SELECT COUNT(*) FROM downloads").fetchone()[0],
                "blocked_count": self._conn.execute("SELECT COUNT(*) FROM blocked_log").fetchone()[0],
                "custom_rules_count": self._conn.execute("SELECT COUNT(*) FROM custom_block_rules").fetchone()[0],
                "allowlist_count": self._conn.execute("SELECT COUNT(*) FROM allowlist").fetchone()[0],
            }
