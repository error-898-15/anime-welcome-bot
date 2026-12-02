import copy
import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from bot.themes import PREDEFINED_THEMES, get_default_theme

DEFAULT_SETTINGS: dict[str, Any] = {
    "welcome_enabled": True,
    "banner_enabled": True,
    "pfp_enabled": True,
    "character_enabled": True,
    "logo_enabled": False,
    "channel_welcome_enabled": True,
    "welcome_bots": False,
    "delete_service_message": False,
    "invite_notice_enabled": True,
    "show_group_line": True,
    "group_display_override": "",
    "show_theme_badge": True,
    "sticker_outline": True,
    "random_caption_rotation": True,
    "banner_title": "WELCOME",
    "banner_subtitle": "Glad to have you with us!",
    "welcome_captions": [
        "{name} has fluttered in, like a butterfly on the wind.",
        "Welcome {mention} to {group}! Enjoy your stay.",
        "A new challenger appears! Welcome, {name}.",
    ],
    "active_theme_name": "Royal Purple",
    "active_theme_config": get_default_theme("Royal Purple"),
    "active_character_id": None,
    "active_background_id": None,
    "active_logo_id": None,
    "active_font": "serif",
    "layout": "classic",
    "border_style": "accent_frame",
    "pfp_size": "medium",
    "char_position": "right",
    "banner_width": 960,
    "banner_height": 480,
    "auto_delete_seconds": 0,
    "total_welcomed": 0,
    "admin_snapshot": None,
}

VISUAL_SNAPSHOT_KEYS = [
    "active_theme_name",
    "active_theme_config",
    "active_character_id",
    "active_background_id",
    "active_logo_id",
    "logo_enabled",
    "character_enabled",
    "pfp_enabled",
    "banner_title",
    "banner_subtitle",
    "show_group_line",
    "group_display_override",
    "show_theme_badge",
    "sticker_outline",
    "active_font",
    "layout",
    "border_style",
    "pfp_size",
    "char_position",
    "banner_width",
    "banner_height",
]


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _utc_today() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


class Database:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL;")
        self._conn.execute("PRAGMA foreign_keys=ON;")

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def init_db(self) -> None:
        with self._lock:
            cur = self._conn.cursor()
            cur.executescript(
                """
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS custom_themes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT UNIQUE NOT NULL,
                    config_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS assets (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    asset_type TEXT NOT NULL,
                    name TEXT NOT NULL,
                    file_path TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS chats (
                    chat_id INTEGER PRIMARY KEY,
                    title TEXT NOT NULL,
                    chat_type TEXT NOT NULL,
                    is_admin INTEGER NOT NULL DEFAULT 0,
                    can_delete INTEGER NOT NULL DEFAULT 0,
                    can_post INTEGER NOT NULL DEFAULT 1,
                    settings_json TEXT NOT NULL DEFAULT '{}',
                    welcomed_count INTEGER NOT NULL DEFAULT 0,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS admins (
                    user_id INTEGER PRIMARY KEY,
                    username TEXT NOT NULL DEFAULT '',
                    added_by INTEGER,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS stats (
                    date TEXT PRIMARY KEY,
                    welcomed_count INTEGER NOT NULL DEFAULT 0
                );
                """
            )
            for key, default_val in DEFAULT_SETTINGS.items():
                cur.execute(
                    "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
                    (key, json.dumps(default_val)),
                )
            self._conn.commit()

    # -------------------- SETTINGS --------------------
    def get_setting(self, key: str, default: Any = None) -> Any:
        with self._lock:
            row = self._conn.execute(
                "SELECT value FROM settings WHERE key = ?", (key,)
            ).fetchone()
            if row is None:
                return copy.deepcopy(default if default is not None else DEFAULT_SETTINGS.get(key))
            return json.loads(row["value"])

    def set_setting(self, key: str, value: Any) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO settings (key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """,
                (key, json.dumps(value)),
            )
            self._conn.commit()

    def get_all_settings(self) -> dict[str, Any]:
        result = copy.deepcopy(DEFAULT_SETTINGS)
        with self._lock:
            rows = self._conn.execute("SELECT key, value FROM settings").fetchall()
            for row in rows:
                result[row["key"]] = json.loads(row["value"])
        return result

    def toggle_setting(self, key: str) -> bool:
        with self._lock:
            current = bool(self.get_setting(key, False))
            new_val = not current
            self.set_setting(key, new_val)
            return new_val

    def ensure_snapshot(self) -> None:
        with self._lock:
            if self.get_setting("admin_snapshot") is not None:
                return
            all_s = self.get_all_settings()
            snap = {k: all_s[k] for k in VISUAL_SNAPSHOT_KEYS if k in all_s}
            self.set_setting("admin_snapshot", snap)

    def apply_snapshot(self) -> None:
        self.set_setting("admin_snapshot", None)

    def revert_snapshot(self) -> bool:
        with self._lock:
            snap = self.get_setting("admin_snapshot")
            if not isinstance(snap, dict):
                return False
            for k, v in snap.items():
                self.set_setting(k, v)
            self.set_setting("admin_snapshot", None)
            return True

    # -------------------- CUSTOM THEMES --------------------
    def save_custom_theme(self, name: str, config: dict[str, Any]) -> int:
        payload = copy.deepcopy(config)
        payload["name"] = name
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO custom_themes (name, config_json, created_at)
                VALUES (?, ?, ?)
                ON CONFLICT(name) DO UPDATE SET config_json = excluded.config_json
                """,
                (name, json.dumps(payload), _utc_now()),
            )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT id FROM custom_themes WHERE name = ?", (name,)
            ).fetchone()
            return int(row["id"]) if row else int(cur.lastrowid)

    def list_custom_themes(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, name, config_json, created_at FROM custom_themes ORDER BY id DESC"
            ).fetchall()
            return [
                {
                    "id": r["id"],
                    "name": r["name"],
                    "config": json.loads(r["config_json"]),
                    "created_at": r["created_at"],
                }
                for r in rows
            ]

    def get_custom_theme(self, theme_id: int) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT id, name, config_json FROM custom_themes WHERE id = ?",
                (theme_id,),
            ).fetchone()
            if not row:
                return None
            return {
                "id": row["id"],
                "name": row["name"],
                "config": json.loads(row["config_json"]),
            }

    def delete_custom_theme(self, theme_id: int) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM custom_themes WHERE id = ?", (theme_id,))
            self._conn.commit()

    def set_active_predefined_theme(self, theme_name: str) -> None:
        cfg = get_default_theme(theme_name)
        self.set_setting("active_theme_name", theme_name)
        self.set_setting("active_theme_config", cfg)

    # -------------------- ASSETS --------------------
    def add_asset(self, asset_type: str, name: str, file_path: str) -> int:
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO assets (asset_type, name, file_path, created_at) VALUES (?, ?, ?, ?)",
                (asset_type, name, file_path, _utc_now()),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def list_assets(self, asset_type: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, asset_type, name, file_path, created_at FROM assets WHERE asset_type = ? ORDER BY id DESC",
                (asset_type,),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_asset(self, asset_id: int | None) -> dict[str, Any] | None:
        if asset_id is None:
            return None
        with self._lock:
            row = self._conn.execute(
                "SELECT id, asset_type, name, file_path, created_at FROM assets WHERE id = ?",
                (asset_id,),
            ).fetchone()
            return dict(row) if row else None

    def delete_asset(self, asset_id: int) -> dict[str, Any] | None:
        with self._lock:
            asset = self.get_asset(asset_id)
            if asset:
                self._conn.execute("DELETE FROM assets WHERE id = ?", (asset_id,))
                self._conn.commit()
            return asset

    # -------------------- CHATS & PER-GROUP SETTINGS --------------------
    def upsert_chat(
        self,
        chat_id: int,
        title: str,
        chat_type: str,
        is_admin: bool | None = None,
        can_delete: bool | None = None,
        can_post: bool | None = None,
        is_active: bool = True,
    ) -> None:
        with self._lock:
            existing = self._conn.execute(
                "SELECT is_admin, can_delete, can_post FROM chats WHERE chat_id = ?",
                (chat_id,),
            ).fetchone()
            final_admin = int(is_admin) if is_admin is not None else (existing["is_admin"] if existing else 0)
            final_del = int(can_delete) if can_delete is not None else (existing["can_delete"] if existing else 0)
            final_post = int(can_post) if can_post is not None else (existing["can_post"] if existing else 1)

            self._conn.execute(
                """
                INSERT INTO chats (chat_id, title, chat_type, is_admin, can_delete, can_post, is_active, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(chat_id) DO UPDATE SET
                    title = excluded.title,
                    chat_type = excluded.chat_type,
                    is_admin = excluded.is_admin,
                    can_delete = excluded.can_delete,
                    can_post = excluded.can_post,
                    is_active = excluded.is_active,
                    updated_at = excluded.updated_at
                """,
                (
                    chat_id,
                    title or str(chat_id),
                    chat_type,
                    final_admin,
                    final_del,
                    final_post,
                    int(is_active),
                    _utc_now(),
                ),
            )
            self._conn.commit()

    def get_chat(self, chat_id: int) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM chats WHERE chat_id = ?", (chat_id,)
            ).fetchone()
            if not row:
                return None
            data = dict(row)
            data["overrides"] = json.loads(data.pop("settings_json") or "{}")
            return data

    def list_chats(self, active_only: bool = True) -> list[dict[str, Any]]:
        with self._lock:
            sql = "SELECT * FROM chats"
            if active_only:
                sql += " WHERE is_active = 1"
            sql += " ORDER BY updated_at DESC"
            rows = self._conn.execute(sql).fetchall()
            out: list[dict[str, Any]] = []
            for row in rows:
                d = dict(row)
                d["overrides"] = json.loads(d.pop("settings_json") or "{}")
                out.append(d)
            return out

    def update_chat_override(self, chat_id: int, key: str, value: Any) -> None:
        with self._lock:
            chat = self.get_chat(chat_id)
            overrides = chat["overrides"] if chat else {}
            if value is None:
                overrides.pop(key, None)
            else:
                overrides[key] = value
            self._conn.execute(
                "UPDATE chats SET settings_json = ?, updated_at = ? WHERE chat_id = ?",
                (json.dumps(overrides), _utc_now(), chat_id),
            )
            self._conn.commit()

    def reset_chat_overrides(self, chat_id: int) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE chats SET settings_json = '{}', updated_at = ? WHERE chat_id = ?",
                (_utc_now(), chat_id),
            )
            self._conn.commit()

    def get_effective_chat_settings(self, chat_id: int) -> dict[str, Any]:
        settings = self.get_all_settings()
        chat = self.get_chat(chat_id)
        if chat and chat.get("overrides"):
            for k, v in chat["overrides"].items():
                if v is not None:
                    settings[k] = v
        return settings

    # -------------------- ADMINS --------------------
    def add_admin(self, user_id: int, added_by: int, username: str = "") -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO admins (user_id, username, added_by, created_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET username = excluded.username
                """,
                (user_id, username, added_by, _utc_now()),
            )
            self._conn.commit()

    def remove_admin(self, user_id: int) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM admins WHERE user_id = ?", (user_id,))
            self._conn.commit()

    def list_db_admins(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT user_id, username, added_by, created_at FROM admins ORDER BY created_at ASC"
            ).fetchall()
            return [dict(r) for r in rows]

    def is_db_admin(self, user_id: int) -> bool:
        with self._lock:
            row = self._conn.execute(
                "SELECT 1 FROM admins WHERE user_id = ?", (user_id,)
            ).fetchone()
            return row is not None

    # -------------------- STATS --------------------
    def record_welcome(self, chat_id: int) -> None:
        today = _utc_today()
        with self._lock:
            total = int(self.get_setting("total_welcomed", 0)) + 1
            self.set_setting("total_welcomed", total)
            self._conn.execute(
                "UPDATE chats SET welcomed_count = welcomed_count + 1 WHERE chat_id = ?",
                (chat_id,),
            )
            self._conn.execute(
                """
                INSERT INTO stats (date, welcomed_count) VALUES (?, 1)
                ON CONFLICT(date) DO UPDATE SET welcomed_count = welcomed_count + 1
                """,
                (today,),
            )
            self._conn.commit()

    def get_today_welcomed(self) -> int:
        with self._lock:
            row = self._conn.execute(
                "SELECT welcomed_count FROM stats WHERE date = ?", (_utc_today(),)
            ).fetchone()
            return int(row["welcomed_count"]) if row else 0

    def create_backup_copy(self, dest_path: Path) -> None:
        with self._lock:
            backup_conn = sqlite3.connect(str(dest_path))
            self._conn.backup(backup_conn)
            backup_conn.close()