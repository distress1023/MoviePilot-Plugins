"""115 Cloud transfer monitor (115 Life Events + MP u115 OpenAPI incremental snapshot) & cloud organizer."""
from __future__ import annotations

import re
import sqlite3
import time
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Dict, List, Optional, Tuple

import requests

from .parser import extract_number, is_video_file, parse_file
from .subtitles import SUB_EXTS

LIFE_HISTORY_URL = "https://life.115.com/api/1.0/web/1.0/life/life_list"
PREFERRED_115_STORAGES = ("115网盘Plus", "u115")
MIN_VIDEO_SIZE_BYTES = 50 * 1024 * 1024

SYSTEM_JUNK_DIRS = {"@eadir", ".@__thumb", "#recycle", "__macosx"}
SYSTEM_JUNK_FILES = {".ds_store", "thumbs.db", "desktop.ini"}
PROTECTED_WATCH_DIRS = {"115bot", "download", "downloads", "temp", "tmp"}

JUNK_EXTS = {
    ".mht", ".mhtml", ".chm", ".apk", ".url", ".lnk", ".html", ".htm",
    ".torrent", ".exe", ".bat", ".cmd", ".scr", ".vbs", ".rtf", ".doc", ".docx",
}
JUNK_TEXT_EXTS = {".txt", ".nfo", ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp"}
_ARTWORK_PROTECTED_NAMES = {
    "poster.jpg", "fanart.jpg", "thumb.jpg", "folder.jpg",
    "banner.jpg", "landscape.jpg", "clearart.png", "disc.png",
}
_ARTWORK_PROTECTED_SUFFIXES = (
    "-poster.jpg", "-fanart.jpg", "-thumb.jpg", "-landscape.jpg", "-clearart.png", "-disc.png",
)
JUNK_NAME_RE = re.compile(
    r"(?:1024|社区|最新地址|免翻墙|发布器|bt合集|合集发布|98t|98堂|草榴|核基地|2048|"
    r"宣传|推广|扫码|网址|地址发布|回家|防走失|av解说|美女荷官|澳门|葡京|威尼斯|"
    r"彩票|棋牌|直播app|下载app|www\.[a-z0-9-]+\.[a-z]{2,})",
    re.IGNORECASE,
)


def is_junk_ad_file(name: str, size: Optional[int] = None) -> bool:
    """Return True if filename/size looks like a bundled forum ad or tiny promo clip."""
    raw = str(name or "").strip()
    if not raw:
        return False
    low = PurePosixPath(raw).name.lower()
    ext = Path(low).suffix
    if ext in SUB_EXTS:
        return False
    if low in _ARTWORK_PROTECTED_NAMES or low.endswith(_ARTWORK_PROTECTED_SUFFIXES):
        return False
    if ext in JUNK_EXTS:
        return True
    if ext in JUNK_TEXT_EXTS and JUNK_NAME_RE.search(low):
        return True
    if is_video_file(low):
        if size is not None and 0 < int(size) < MIN_VIDEO_SIZE_BYTES and JUNK_NAME_RE.search(low):
            return True
        return False
    return False


def is_disposable_cloud_entry(item: Any, allow_subtitles: bool = False) -> bool:
    """Return True if a 115 directory entry is system/ad junk (and optionally a leftover subtitle)."""
    itype = str(getattr(item, "type", "") or "").lower()
    name = str(getattr(item, "name", "") or "").strip()
    low = PurePosixPath(name).name.lower() if name else ""
    if not low:
        return False
    if itype == "dir":
        return low in SYSTEM_JUNK_DIRS
    if itype == "file":
        if low in SYSTEM_JUNK_FILES or is_junk_ad_file(name, getattr(item, "size", None)):
            return True
        if allow_subtitles and Path(low).suffix in SUB_EXTS:
            return True
    return False


def is_cleanable_watch_subfolder(dir_name: str, sub_entries: List[Any], clean_junk: bool = True) -> bool:
    """
    Return True when a 115 watch subfolder should be auto-removed:
    - completely empty, OR only Synology/macOS/Windows metadata (@eaDir/.DS_Store),
    - OR (when clean_junk=True) only ad junk and/or leftover subtitles of a JAV release.
    """
    dname = str(dir_name or "").strip()
    if not dname or dname.startswith(".") or dname.lower() in PROTECTED_WATCH_DIRS:
        return False

    for entry in sub_entries:
        etype = str(getattr(entry, "type", "") or "").lower()
        ename = str(getattr(entry, "name", "") or "").strip()
        elow = PurePosixPath(ename).name.lower() if ename else ""
        if etype == "dir":
            if elow not in SYSTEM_JUNK_DIRS:
                return False
        elif etype == "file":
            if is_video_file(ename) and not is_junk_ad_file(ename, getattr(entry, "size", None)):
                return False

    if not sub_entries:
        return True

    if all(
        (str(getattr(x, "type", "") or "").lower() == "dir" and str(getattr(x, "name", "") or "").strip().lower() in SYSTEM_JUNK_DIRS)
        or (str(getattr(x, "type", "") or "").lower() == "file" and str(getattr(x, "name", "") or "").strip().lower() in SYSTEM_JUNK_FILES)
        for x in sub_entries
    ):
        return True

    if not clean_junk:
        return False

    if not all(is_disposable_cloud_entry(x, allow_subtitles=True) for x in sub_entries):
        return False

    file_entries = [x for x in sub_entries if str(getattr(x, "type", "") or "").lower() == "file"]
    if not file_entries:
        return True
    if extract_number(dname) is not None:
        return True
    if any(extract_number(str(getattr(f, "name", "") or "")) is not None for f in file_entries):
        return True
    return all(
        str(getattr(f, "name", "") or "").strip().lower() in SYSTEM_JUNK_FILES
        or is_junk_ad_file(str(getattr(f, "name", "") or ""), getattr(f, "size", None))
        for f in file_entries
    )
NO_METADATA_RETRY_SECONDS = 1800
_SUBTITLE_TAGS = re.compile(
    r"[._-](zh[-_](?:cn|tw|hans|hant)|chs|cht|chi|zho|zh|en[-_](?:us|gb)|eng|en|ja|jpn|jp|ko|kor|"
    r"fr|fra|es|spa|ru|rus|und|forced|sdh|cc|中字|简体|繁体|双语)$", re.IGNORECASE,
)
_CHINESE_SUBTITLE_TAGS = {"chs", "cht", "chi", "zho", "zh", "zh-cn", "zh-tw", "zh-hans", "zh-hant", "中字", "简体", "繁体", "双语"}


def split_cloud_subtitle(name: str) -> Tuple[str, str, bool]:
    subtitle = PurePosixPath(name)
    stem = subtitle.stem
    tags = []
    while match := _SUBTITLE_TAGS.search(stem):
        tags.append(match[1].lower().replace("_", "-"))
        stem = stem[:match.start()]
    suffix = "".join(f".{tag}" for tag in reversed(tags)) + subtitle.suffix.lower()
    return stem, suffix, any(tag in _CHINESE_SUBTITLE_TAGS for tag in tags)


def match_cloud_subtitles(entries: List[Any]) -> Dict[str, List[Any]]:
    """Index subtitles by the one sibling video they can be matched to unambiguously."""
    videos_by_stem: Dict[str, List[Any]] = {}
    videos_by_part: Dict[Tuple[str, str], List[Any]] = {}
    for entry in entries:
        if entry.type != "file" or not is_video_file(entry.name):
            continue
        videos_by_stem.setdefault(PurePosixPath(entry.name).stem.casefold(), []).append(entry)
        parsed = parse_file(entry.name)
        if parsed:
            videos_by_part.setdefault((parsed.number, parsed.part_suffix), []).append(entry)

    matched: Dict[str, List[Any]] = {}
    for entry in entries:
        if entry.type != "file" or PurePosixPath(entry.name).suffix.lower() not in SUB_EXTS:
            continue
        stem, _, _ = split_cloud_subtitle(entry.name)
        matches = videos_by_stem.get(stem.casefold(), [])
        if not matches:
            parsed = parse_file(f"{stem}.mp4")
            if parsed:
                matches = videos_by_part.get((parsed.number, parsed.part_suffix), [])
        if len(matches) == 1:
            matched.setdefault(matches[0].path, []).append(entry)
    return matched


class Cloud115Watcher:
    """Monitors custom 115 directories for newly saved/transferred JAV files."""

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.last_cleanable_dirs: List[Tuple[Any, List[Any]]] = []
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

    def _processed_row(self, file_key: str) -> Optional[Tuple[str, str, str, int]]:
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute(
                "SELECT src_path, dest_path, status, created_at FROM cloud115_processed WHERE file_key = ?",
                (file_key,),
            ).fetchone()
        return (str(row[0] or ""), str(row[1] or ""), str(row[2] or ""), int(row[3])) if row else None

    def get_processed_record(self, file_key: str) -> Optional[Tuple[str, str, str]]:
        row = self._processed_row(file_key)
        return (row[0], row[1], row[2]) if row else None

    def should_skip_processed(
        self, file_key: str, current_path: str, mode: str = "move", retry_no_meta: bool = False
    ) -> bool:
        rec = self._processed_row(file_key)
        if not rec:
            return False
        _, prev_dest, prev_status, tried_at = rec
        if prev_status == "skipped_no_meta":
            return not retry_no_meta and time.time() - tried_at < NO_METADATA_RETRY_SECONDS
        norm = lambda p: "/" + str(p or "").strip().strip("/")
        if (
            (mode or "move").lower() == "move"
            and prev_status == "done"
            and prev_dest
            and norm(prev_dest) != norm(current_path)
        ):
            return False
        return True

    def pending_moves(self, storage: str) -> List[Tuple[str, str, str]]:
        prefix = f"{storage}:"
        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute(
                "SELECT file_key, src_path, dest_path FROM cloud115_processed "
                "WHERE status = 'move_pending' AND substr(file_key, 1, ?) = ? ORDER BY created_at",
                (len(prefix), prefix),
            ).fetchall()
        return [(key[len(prefix):], source, dest) for key, source, dest in rows if dest]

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
        retry_no_meta: bool = False,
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
        self.last_cleanable_dirs = []

        def _should_skip_video(item: Any) -> bool:
            sz = getattr(item, "size", None)
            sz_int: Optional[int] = None
            if isinstance(sz, (int, float)) and sz is not None:
                sz_int = int(sz)
            elif sz is not None:
                try:
                    sz_int = int(sz)
                except (TypeError, ValueError):
                    sz_int = None
            if is_junk_ad_file(getattr(item, "name", ""), sz_int):
                return True
            if min_size_bytes > 0 and sz_int is not None and sz_int < min_size_bytes:
                return True
            return False

        def _walk(dir_item: Any, depth: int, parent_dir_for_item: Optional[Any], extra_ctx: str) -> bool:
            entries = storagechain.list_files(dir_item, recursion=False) or []
            subtitles = match_cloud_subtitles(entries)
            found_any = False

            for entry in entries:
                if entry.type == "file":
                    if not is_video_file(entry.name) or _should_skip_video(entry):
                        continue
                    fkey = f"{storage}:{entry.fileid or entry.path}"
                    if self.should_skip_processed(fkey, entry.path, mode=mode, retry_no_meta=retry_no_meta):
                        continue
                    if parse_file(entry.path, extra_context=extra_ctx):
                        candidates.append((entry, subtitles.get(entry.path, []), parent_dir_for_item))
                        found_any = True
                elif entry.type == "dir" and depth < max_depth:
                    dname = (entry.name or "").strip().lower()
                    if dname in exclude_set or dname.startswith(".") or dname in SYSTEM_JUNK_DIRS:
                        continue
                    time.sleep(0.5)
                    if _walk(entry, depth + 1, entry, entry.name or ""):
                        found_any = True

            if (
                parent_dir_for_item is not None
                and not found_any
                and is_cleanable_watch_subfolder(getattr(dir_item, "name", ""), entries, clean_junk=True)
            ):
                self.last_cleanable_dirs.append((dir_item, entries))
            return found_any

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
