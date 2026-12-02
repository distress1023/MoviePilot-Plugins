"""115 Cloud transfer monitor (115 Life Events + MP u115 OpenAPI incremental snapshot) & cloud organizer."""
from __future__ import annotations

import sqlite3
import time
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Dict, List, Optional, Tuple

import requests

from .parser import is_video_file, parse_file
from .subtitles import SUB_EXTS

LIFE_HISTORY_URL = "https://life.115.com/api/1.0/web/1.0/life/life_list"
PREFERRED_115_STORAGES = ("115网盘Plus", "u115")


class Cloud115Watcher:
    """Monitors custom 115 directories for newly saved/transferred JAV files."""

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _init_db(self) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS cloud115_processed (
                    file_key TEXT PRIMARY KEY,
                    src_path TEXT NOT NULL,
                    dest_path TEXT,
                    status TEXT NOT NULL,
                    created_at INTEGER NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS cloud115_state (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def is_processed(self, file_key: str) -> bool:
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute(
                "SELECT 1 FROM cloud115_processed WHERE file_key = ?", (file_key,)
            ).fetchone()
        return row is not None

    def get_processed_record(self, file_key: str) -> Optional[Tuple[str, str, str]]:
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute(
                "SELECT src_path, dest_path, status FROM cloud115_processed WHERE file_key = ?",
                (file_key,),
            ).fetchone()
        return (str(row[0] or ""), str(row[1] or ""), str(row[2] or "")) if row else None

    def should_skip_processed(self, file_key: str, current_path: str, mode: str = "move") -> bool:
        rec = self.get_processed_record(file_key)
        if not rec:
            return False
        _, prev_dest, prev_status = rec
        norm = lambda p: "/" + str(p or "").strip().strip("/")
        if (
            (mode or "move").lower() == "move"
            and prev_status == "done"
            and prev_dest
            and norm(prev_dest) != norm(current_path)
        ):
            return False
        return True

    def mark_processed(self, file_key: str, src_path: str, dest_path: str, status: str) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO cloud115_processed (file_key, src_path, dest_path, status, created_at) VALUES (?, ?, ?, ?, ?)",
                (file_key, src_path, dest_path, status, int(time.time())),
            )
            conn.commit()

    def _get_state(self, key: str, default: str = "") -> str:
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute("SELECT value FROM cloud115_state WHERE key = ?", (key,)).fetchone()
        return row[0] if row else default

    def _set_state(self, key: str, value: str) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("INSERT OR REPLACE INTO cloud115_state (key, value) VALUES (?, ?)", (key, value))
            conn.commit()

    def has_life_baseline(self) -> bool:
        return bool(self._get_state("last_life_ts", ""))

    @staticmethod
    def _parse_cookie(cookie_str: str) -> Dict[str, str]:
        cookies: Dict[str, str] = {}
        for part in (cookie_str or "").split(";"):
            if "=" in part:
                k, v = part.split("=", 1)
                if k.strip():
                    cookies[k.strip()] = v.strip()
        return cookies

    def poll_life_events(self, cookie_str: str) -> List[Dict[str, Any]]:
        """Poll 115 Life Events API when cookie is configured. Returns raw event items."""
        if not cookie_str or not cookie_str.strip():
            return []
        cookies = self._parse_cookie(cookie_str)
        if not cookies:
            return []
        last_ts = int(self._get_state("last_life_ts", "0") or "0")
        if last_ts == 0:
            # First run: set baseline to 10 minutes ago to avoid scanning ancient history
            last_ts = int(time.time()) - 600
        try:
            r = requests.get(
                LIFE_HISTORY_URL,
                params={"limit": 50},
                cookies=cookies,
                headers={"User-Agent": "Mozilla/5.0", "Referer": "https://115.com/"},
                timeout=12,
            )
            if r.status_code != 200:
                return []
            data = r.json()
            if not isinstance(data, dict) or not data.get("state"):
                return []
            items = (data.get("data") or {}).get("list") or []
            new_events: List[Dict[str, Any]] = []
            max_ts = last_ts
            for it in items:
                if not isinstance(it, dict):
                    continue
                ev_time = int(it.get("update_time") or it.get("create_time") or 0)
                if ev_time <= last_ts:
                    continue
                max_ts = max(max_ts, ev_time)
                new_events.append(it)
            if max_ts > last_ts:
                self._set_state("last_life_ts", str(max_ts))
            return new_events
        except Exception:
            return []

    @classmethod
    def _select_plugin_storage_oper(cls, storage_name: str) -> Optional[Any]:
        """Resolve a plugin-backed storage operator (e.g. P115Disk '115网盘Plus') via event."""
        try:
            from app.core.event import eventmanager  # type: ignore
            from app.schemas.event import StorageOperSelectionEventData  # type: ignore
            from app.schemas.types import ChainEventType  # type: ignore

            event_data = StorageOperSelectionEventData(storage=storage_name)
            event = eventmanager.send_event(ChainEventType.StorageOperSelection, event_data)
            if event and event.event_data and getattr(event.event_data, "storage_oper", None):
                return event.event_data.storage_oper
        except Exception:
            pass
        return None

    @classmethod
    def resolve_storage_name(cls, storagechain: Any = None, preferred: str = "") -> str:
        """Prefer plugin storage '115网盘Plus' (P115Disk) when active, falling back to 'u115'."""
        pref = (preferred or "").strip()
        if pref:
            if pref == "u115":
                return "u115"
            if cls._select_plugin_storage_oper(pref) is not None:
                return pref
        if cls._select_plugin_storage_oper("115网盘Plus") is not None:
            return "115网盘Plus"
        return "u115"

    @staticmethod
    def ensure_u115_folder(storagechain: Any, folder_path: str, storage_name: Optional[str] = None) -> Optional[Any]:
        """Recursively resolve or create a directory on 115 ('115网盘Plus' or 'u115') via StorageChain."""
        from app.schemas import FileItem  # type: ignore

        storage = storage_name or Cloud115Watcher.resolve_storage_name(storagechain)
        clean = "/" + folder_path.strip().strip("/")
        existing = storagechain.get_item(FileItem(storage=storage, path=clean + "/"))
        if existing:
            return existing
        existing = storagechain.get_item(FileItem(storage=storage, path=clean))
        if existing:
            return existing

        parts = [p for p in clean.split("/") if p]
        cur_path = "/"
        cur_item = FileItem(storage=storage, path="/", fileid="0", type="dir")
        for part in parts:
            next_path = f"{cur_path.rstrip('/')}/{part}"
            found = storagechain.get_item(FileItem(storage=storage, path=next_path + "/")) or storagechain.get_item(
                FileItem(storage=storage, path=next_path)
            )
            if found:
                cur_item = found
                cur_path = next_path
            else:
                if not cur_item:
                    return None
                created = storagechain.create_folder(cur_item, part)
                if not created:
                    return None
                cur_item = created
                cur_path = next_path
        return cur_item

    @staticmethod
    def get_u115_oper(storagechain: Any, storage_name: Optional[str] = None) -> Optional[Any]:
        """Get underlying 115 storage operator ('115网盘Plus' P115Api or 'u115' U115Pan)."""
        storage = storage_name or Cloud115Watcher.resolve_storage_name(storagechain)
        if storage != "u115":
            return Cloud115Watcher._select_plugin_storage_oper(storage)
        try:
            oper = storagechain.run_module("storage_oper", storage="u115")
            if oper:
                return oper
        except Exception:
            pass
        try:
            from app.modules.filemanager.storages.u115 import U115Pan  # type: ignore
            from app.helper.storage import StorageHelper  # type: ignore

            conf = StorageHelper().get_storage("u115")
            if conf:
                pan = U115Pan()
                pan.init_storage()
                return pan
        except Exception:
            pass
        return None

    def scan_watch_dirs(
        self,
        storagechain: Any,
        watch_dirs: List[str],
        exclude_dirs: List[str],
        storage_name: Optional[str] = None,
        mode: str = "move",
        max_depth: int = 3,
        min_video_size_mb: int = 100,
    ) -> List[Tuple[Any, List[Any], Optional[Any]]]:
        """
        Scan custom 115 watch directories (top-level + up to max_depth nested sub-levels) for unprocessed JAV videos.
        Videos smaller than min_video_size_mb are skipped and left untouched in their source directory.
        Returns list of (video_fileitem, sibling_sub_items, parent_dir_item_if_sub).
        """
        from app.schemas import FileItem  # type: ignore

        storage = storage_name or self.resolve_storage_name(storagechain)
        exclude_set = {e.strip().lower() for e in exclude_dirs if e.strip()}
        min_size_bytes = max(0, int(min_video_size_mb or 0)) * 1024 * 1024
        candidates: List[Tuple[Any, List[Any], Optional[Any]]] = []

        def _walk(dir_item: Any, depth: int, parent_dir_for_item: Optional[Any], extra_ctx: str) -> None:
            entries = storagechain.list_files(dir_item, recursion=False) or []
            sibling_subs = [e for e in entries if e.type == "file" and Path(e.name).suffix.lower() in SUB_EXTS]

            for entry in entries:
                if entry.type == "file":
                    if not is_video_file(entry.name):
                        continue
                    if min_size_bytes > 0:
                        fsize = getattr(entry, "size", None)
                        if fsize is not None:
                            try:
                                if int(fsize) < min_size_bytes:
                                    continue
                            except (TypeError, ValueError):
                                pass
                    fkey = f"{storage}:{entry.fileid or entry.path}"
                    if self.should_skip_processed(fkey, entry.path, mode=mode):
                        continue
                    if parse_file(entry.path, extra_context=extra_ctx):
                        candidates.append((entry, sibling_subs, parent_dir_for_item))
                elif entry.type == "dir" and depth < max_depth:
                    dname = (entry.name or "").strip().lower()
                    if dname in exclude_set or dname.startswith("."):
                        continue
                    time.sleep(0.5)
                    _walk(entry, depth + 1, entry, entry.name or "")

        for raw_dir in watch_dirs:
            wdir = "/" + raw_dir.strip().strip("/")
            if wdir == "/":
                continue
            root_item = storagechain.get_item(FileItem(storage=storage, path=wdir + "/")) or storagechain.get_item(
                FileItem(storage=storage, path=wdir)
            )
            if not root_item:
                continue
            _walk(root_item, 0, None, "")
        return candidates
