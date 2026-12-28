"""SQLite persistence store for SequelCalendar TMDB cache, sequel entries, ignore list, and run logs."""
from __future__ import annotations

import json
from contextlib import contextmanager
import sqlite3
import threading
import time
from datetime import datetime, date
from functools import cmp_to_key
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from .subscriptions import (
    UNMATCHED_LIBRARY,
    finalize_progress,
    format_progress_detail,
    format_progress_text,
    normalize_subscriptions,
    unverified_progress,
)


def valid_day(value):
    if not isinstance(value, str) or len(value) != 10:
        return False
    try:
        return date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


class SequelStore:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=30)
        conn.row_factory = sqlite3.Row
        return conn

    @contextmanager
    def reader(self, conn=None):
        """One short, consistent snapshot per request. Never share connections across threads."""
        if conn is not None:
            yield conn
            return
        db = self._connect()
        try:
            db.execute("PRAGMA query_only=ON")
            db.execute("BEGIN")
            yield db
        finally:
            db.close()

    @staticmethod
    def _touch(conn):
        conn.execute("INSERT INTO meta_state(key,value) VALUES('revision','1') "
                     "ON CONFLICT(key) DO UPDATE SET value=CAST(value AS INTEGER)+1")

    @staticmethod
    def _item_dict(row) -> Dict[str, Any]:
        item = dict(row)
        if "is_owned" in item:
            item["is_owned"] = int(item.get("is_owned") or 0)
            item["owned"] = bool(item["is_owned"])
        return item

    def _subscription_cache_active(self, conn=None) -> bool:
        return bool(self.get_meta("subscriptions_synced_at", "", conn=conn))

    def _subscription_groups(self, conn) -> Dict[str, Dict[str, Any]]:
        groups: Dict[str, Dict[str, Any]] = {}
        try:
            rows = conn.execute("SELECT * FROM subscriptions ORDER BY sub_id").fetchall()
        except sqlite3.OperationalError:
            rows = []
        for raw in rows:
            row = dict(raw)
            key = str(row.get("item_key") or "")
            if not key:
                continue
            card = groups.get(key)
            if card is None:
                exact = int(row.get("exact") or 0)
                card = {
                    "item_key": key,
                    "subscription_ids": [],
                    "subscribe_id": int(row["sub_id"]),
                    "is_subscribed": 1,
                    "exact": exact,
                    "match_status": "matched" if exact else "unmatched",
                    "media_type": str(row.get("media_type") or ""),
                    "tmdb_id": int(row.get("tmdb_id") or 0),
                    "season_number": int(row.get("season_number") or 0),
                    "name": str(row.get("name") or ""),
                    "title": str(row.get("name") or ""),
                    "year": str(row.get("year") or ""),
                    "type": str(row.get("type") or ""),
                    "media_source": str(row.get("media_source") or ""),
                    "media_id": str(row.get("media_id") or ""),
                    "poster": str(row.get("poster") or ""),
                    "backdrop": str(row.get("backdrop") or ""),
                    "vote": float(row.get("vote") or 0),
                    "description": str(row.get("description") or ""),
                    "total_episode": int(row.get("total_episode") or 0),
                    "start_episode": int(row.get("start_episode") or 0),
                    "lack_episode": row.get("lack_episode"),
                    "state": str(row.get("state") or ""),
                    "last_update": str(row.get("last_update") or ""),
                    "records": [],
                }
                groups[key] = card
            card["subscription_ids"].append(int(row["sub_id"]))
            card["records"].append(row)
            for field, source in (("poster", "poster"), ("backdrop", "backdrop"),
                                  ("description", "description"), ("year", "year"),
                                  ("name", "name"), ("title", "name")):
                if not card.get(field) and row.get(source):
                    card[field] = row.get(source)
            if not float(card.get("vote") or 0) and float(row.get("vote") or 0):
                card["vote"] = float(row.get("vote") or 0)
            if not int(card.get("total_episode") or 0) and int(row.get("total_episode") or 0):
                card["total_episode"] = int(row.get("total_episode") or 0)
        return groups

    def subscription_groups(self, conn=None) -> Dict[str, Dict[str, Any]]:
        with self.reader(conn) as db:
            return self._subscription_groups(db)

    def _progress_map(self, conn) -> Dict[str, Dict[str, Any]]:
        out: Dict[str, Dict[str, Any]] = {}
        try:
            rows = conn.execute("SELECT item_key, payload, checked_at FROM subscription_progress").fetchall()
        except sqlite3.OperationalError:
            rows = []
        for row in rows:
            try:
                payload = json.loads(row["payload"])
            except (TypeError, ValueError):
                continue
            if not isinstance(payload, dict):
                continue
            payload = finalize_progress(payload)
            payload["checked_at"] = float(row["checked_at"] or 0)
            out[str(row["item_key"])] = payload
        return out

    def _ignore_overrides(self, conn) -> Dict[str, int]:
        try:
            return {str(r["item_key"]): int(r["is_ignored"] or 0)
                    for r in conn.execute("SELECT item_key, is_ignored FROM ignored_overrides").fetchall()}
        except sqlite3.OperationalError:
            return {}

    @staticmethod
    def _effective_library(row: Dict[str, Any]) -> str:
        return str(row.get("source_library") or "").strip() or UNMATCHED_LIBRARY

    def _card_progress(self, card: Dict[str, Any], progress: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        prog = dict(progress) if isinstance(progress, dict) else unverified_progress(str(card.get("media_type") or ""))
        prog.setdefault("media_type", str(card.get("media_type") or ""))
        if card.get("match_status") == "unmatched":
            prog = finalize_progress(prog)
            prog["text"] = format_progress_text(prog, "unmatched")
            prog["detail"] = format_progress_detail(prog, "unmatched")
        else:
            prog = finalize_progress(prog)
        return prog

    def _overlay_subscription_row(
        self, row: Dict[str, Any], card: Dict[str, Any],
        progress: Optional[Dict[str, Any]], override_ignored: Optional[int] = None,
    ) -> Dict[str, Any]:
        out = dict(row)
        out["is_subscribed"] = 1
        out["subscribe_id"] = card["subscribe_id"]
        out["subscription_ids"] = list(card["subscription_ids"])
        out["subscription_only"] = 0
        out["exact"] = bool(card["exact"])
        out["match_status"] = card["match_status"]
        out["total_episode"] = int(card["total_episode"] or 0)
        out["start_episode"] = int(card["start_episode"] or 0)
        out["lack_episode"] = card.get("lack_episode")
        if not str(out.get("poster_path") or "").strip() and card["poster"]:
            out["poster_path"] = card["poster"]
        if not str(out.get("overview") or "").strip() and card["description"]:
            out["overview"] = card["description"]
        if not float(out.get("vote_average") or 0) and card["vote"]:
            out["vote_average"] = round(float(card["vote"]), 1)
        if not str(out.get("year") or "").strip() and card["year"]:
            out["year"] = card["year"]
        if not str(out.get("title") or "").strip() and card["title"]:
            out["title"] = card["title"]
        prog = self._card_progress(card, progress)
        out["progress"] = prog
        if prog.get("status") == "ok" and int(prog.get("owned_count") or 0) > 0:
            out["is_owned"] = 1
        out["owned"] = bool(int(out.get("is_owned") or 0))
        if override_ignored is not None:
            out["is_ignored"] = 1 if override_ignored else 0
        return out

    def _synthetic_subscription_row(
        self, card: Dict[str, Any], progress: Optional[Dict[str, Any]],
        override_ignored: Optional[int] = None,
    ) -> Dict[str, Any]:
        media_type = str(card.get("media_type") or "")
        season = int(card.get("season_number") or 0)
        prog = self._card_progress(card, progress)
        is_owned = 1 if (prog.get("status") == "ok" and int(prog.get("owned_count") or 0) > 0) else 0
        row = {
            "item_key": card["item_key"],
            "media_type": media_type,
            "tmdb_id": int(card.get("tmdb_id") or 0),
            "season_number": season,
            "title": card.get("title") or card.get("name") or "",
            "season_name": f"第 {season} 季" if media_type == "tv" and season > 0 else "",
            "original_title": "",
            "release_date": "",
            "year": card.get("year") or "",
            "status": "待匹配" if card.get("match_status") == "unmatched" else "已订阅",
            "poster_path": card.get("poster") or "",
            "vote_average": round(float(card.get("vote") or 0), 1),
            "overview": card.get("description") or "",
            "episode_count": int(card.get("total_episode") or 0),
            "collection_name": "",
            "source_library": "",
            "source_titles": "",
            "bucket": "tbd",
            "is_ignored": 1 if override_ignored else 0,
            "is_subscribed": 1,
            "is_owned": is_owned,
            "owned": bool(is_owned),
            "subscribe_id": card["subscribe_id"],
            "subscribed_at": "",
            "first_seen_at": "",
            "updated_at": card.get("last_update") or "",
            "notified": 0,
            "origin": "subscription",
            "rel_type": "",
            "relation_label": "",
            "family_key": "",
            "family_name": "",
            "vote_count": 0,
            "popularity": 0.0,
            "digital_date": "",
            "subscription_ids": list(card["subscription_ids"]),
            "subscription_only": 1,
            "exact": bool(card["exact"]),
            "match_status": card["match_status"],
            "progress": prog,
            "total_episode": int(card.get("total_episode") or 0),
            "start_episode": int(card.get("start_episode") or 0),
            "lack_episode": card.get("lack_episode"),
        }
        return row

    def _unified_state(self, conn) -> Dict[str, Any]:
        raw_rows = [self._item_dict(r) for r in conn.execute("SELECT * FROM sequel_items ORDER BY rowid").fetchall()]
        groups = self._subscription_groups(conn)
        progress = self._progress_map(conn)
        overrides = self._ignore_overrides(conn)
        cache_active = self._subscription_cache_active(conn)
        by_key: Dict[str, Dict[str, Any]] = {}
        items: List[Dict[str, Any]] = []
        for row in raw_rows:
            key = str(row["item_key"])
            if key in overrides:
                row["is_ignored"] = 1 if overrides[key] else 0
            if cache_active and key not in groups:
                row["is_subscribed"] = 0
                row["subscribe_id"] = None
                row["subscribed_at"] = ""
            card = groups.get(key)
            if card:
                row = self._overlay_subscription_row(row, card, progress.get(key), overrides.get(key))
            elif row.get("is_subscribed") and key in progress:
                row["progress"] = progress[key]
            row["subscription_only"] = 0
            by_key[key] = row
            items.append(row)
        subscriptions: List[Dict[str, Any]] = []
        for key, card in groups.items():
            if key in by_key:
                view = dict(by_key[key])
                view["subscription_only"] = 0
            else:
                view = self._synthetic_subscription_row(card, progress.get(key), overrides.get(key))
                by_key[key] = view
            subscriptions.append(view)
        subscriptions.sort(key=lambda r: (int(r.get("subscribe_id") or 0), str(r.get("item_key") or "")))
        muted = {r[0] for r in conn.execute("SELECT family_key FROM muted_families").fetchall()}
        return {
            "items": items,
            "subscriptions": subscriptions,
            "rows": list(by_key.values()),
            "groups": groups,
            "progress": progress,
            "overrides": overrides,
            "cache_active": cache_active,
            "muted": muted,
        }

    def snapshot(self):
        # Include ignored rows for local faceting. Keep synopses and internal fields server-side.
        with self.reader() as db:
            rev = self.get_meta("revision", "0", conn=db)
            summary = self.get_meta_json("last_summary", conn=db)
            coverage = self.get_meta_json("graph_coverage", conn=db)
            muted_map = dict(db.execute("SELECT family_key, name FROM muted_families"))
            shelves = {r[0]: {"held": r[1], "total": r[2], "last": r[3]} for r in db.execute(
                "SELECT family_key,held,total,last_key FROM series_shelves WHERE total>held")}
            state = self._unified_state(db)
            sync_state = {
                "synced_at": self.get_meta("subscriptions_synced_at", "", conn=db),
                "error": self.get_meta("subscriptions_sync_error", "", conn=db),
                "active": len(state["subscriptions"]),
            }
        items = []
        for row in state["items"]:
            item = dict(row)
            item.pop("overview", None)
            items.append(item)
        subscriptions = []
        for row in state["subscriptions"]:
            item = dict(row)
            item.pop("overview", None)
            subscriptions.append(item)
        return {
            "revision": rev,
            "shelves": shelves,
            "graph_coverage": coverage,
            "last_summary": summary,
            "muted": muted_map,
            "items": items,
            "subscriptions": subscriptions,
            "subscription_sync": sync_state,
        }

    def _init_db(self) -> None:
        with self._lock:
            conn = self._connect()
            try:
                try:
                    conn.execute("PRAGMA journal_mode=WAL").fetchone()
                except sqlite3.OperationalError:
                    # Busy or unsupported filesystem. Keep the existing journal mode.
                    pass
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS tmdb_movie_cache (
                        tmdb_id INTEGER PRIMARY KEY,
                        collection_id INTEGER NOT NULL DEFAULT 0,
                        collection_name TEXT NOT NULL DEFAULT '',
                        title TEXT NOT NULL DEFAULT '',
                        release_date TEXT NOT NULL DEFAULT '',
                        checked_at REAL NOT NULL DEFAULT 0
                    );
                    CREATE TABLE IF NOT EXISTS tmdb_collection_cache (
                        collection_id INTEGER PRIMARY KEY,
                        name TEXT NOT NULL DEFAULT '',
                        parts_json TEXT NOT NULL DEFAULT '[]',
                        checked_at REAL NOT NULL DEFAULT 0
                    );
                    CREATE TABLE IF NOT EXISTS tmdb_tv_cache (
                        tmdb_id INTEGER PRIMARY KEY,
                        name TEXT NOT NULL DEFAULT '',
                        original_name TEXT NOT NULL DEFAULT '',
                        status TEXT NOT NULL DEFAULT '',
                        poster_path TEXT NOT NULL DEFAULT '',
                        vote_average REAL NOT NULL DEFAULT 0,
                        seasons_json TEXT NOT NULL DEFAULT '[]',
                        checked_at REAL NOT NULL DEFAULT 0
                    );
                    CREATE TABLE IF NOT EXISTS sequel_items (
                        item_key TEXT PRIMARY KEY,
                        media_type TEXT NOT NULL,
                        tmdb_id INTEGER NOT NULL,
                        season_number INTEGER NOT NULL DEFAULT 0,
                        title TEXT NOT NULL,
                        season_name TEXT NOT NULL DEFAULT '',
                        original_title TEXT NOT NULL DEFAULT '',
                        release_date TEXT NOT NULL DEFAULT '',
                        year TEXT NOT NULL DEFAULT '',
                        status TEXT NOT NULL DEFAULT '',
                        poster_path TEXT NOT NULL DEFAULT '',
                        vote_average REAL NOT NULL DEFAULT 0,
                        overview TEXT NOT NULL DEFAULT '',
                        episode_count INTEGER NOT NULL DEFAULT 0,
                        collection_name TEXT NOT NULL DEFAULT '',
                        source_library TEXT NOT NULL DEFAULT '',
                        source_titles TEXT NOT NULL DEFAULT '',
                        bucket TEXT NOT NULL DEFAULT 'tbd',
                        is_ignored INTEGER NOT NULL DEFAULT 0,
                        is_subscribed INTEGER NOT NULL DEFAULT 0,
                        is_owned INTEGER NOT NULL DEFAULT 0,
                        subscribe_id INTEGER,
                        subscribed_at TEXT NOT NULL DEFAULT '',
                        first_seen_at TEXT NOT NULL DEFAULT '',
                        updated_at TEXT NOT NULL DEFAULT '',
                        notified INTEGER NOT NULL DEFAULT 0
                    );
                    CREATE INDEX IF NOT EXISTS ix_sequel_bucket ON sequel_items(bucket, is_ignored, is_subscribed);
                    CREATE INDEX IF NOT EXISTS ix_sequel_date ON sequel_items(release_date);
                    CREATE TABLE IF NOT EXISTS meta_state (
                        key TEXT PRIMARY KEY,
                        value TEXT NOT NULL DEFAULT ''
                    );
                    CREATE TABLE IF NOT EXISTS relation_cache (
                        key TEXT PRIMARY KEY, payload TEXT NOT NULL, checked REAL NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS premiere_cache (
                        key TEXT PRIMARY KEY, payload TEXT NOT NULL, checked REAL NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS enrichment_cache (
                        key TEXT PRIMARY KEY, payload TEXT NOT NULL, checked REAL NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS series_shelves (
                        family_key TEXT PRIMARY KEY, held INTEGER NOT NULL, total INTEGER NOT NULL,
                        last_key TEXT NOT NULL, members TEXT NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS cinema_cache (
                        key TEXT PRIMARY KEY, payload TEXT NOT NULL, checked REAL NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS pending_dates (item_key TEXT PRIMARY KEY);
                    CREATE TABLE IF NOT EXISTS muted_families (
                        family_key TEXT PRIMARY KEY, name TEXT NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS subscriptions (
                        sub_id INTEGER PRIMARY KEY,
                        item_key TEXT NOT NULL DEFAULT '',
                        exact INTEGER NOT NULL DEFAULT 0,
                        media_type TEXT NOT NULL DEFAULT '',
                        tmdb_id INTEGER NOT NULL DEFAULT 0,
                        season_number INTEGER NOT NULL DEFAULT 0,
                        name TEXT NOT NULL DEFAULT '',
                        year TEXT NOT NULL DEFAULT '',
                        type TEXT NOT NULL DEFAULT '',
                        media_source TEXT NOT NULL DEFAULT '',
                        media_id TEXT NOT NULL DEFAULT '',
                        poster TEXT NOT NULL DEFAULT '',
                        backdrop TEXT NOT NULL DEFAULT '',
                        vote REAL NOT NULL DEFAULT 0,
                        description TEXT NOT NULL DEFAULT '',
                        total_episode INTEGER NOT NULL DEFAULT 0,
                        start_episode INTEGER NOT NULL DEFAULT 0,
                        lack_episode INTEGER,
                        state TEXT NOT NULL DEFAULT '',
                        last_update TEXT NOT NULL DEFAULT '',
                        username TEXT NOT NULL DEFAULT ''
                    );
                    CREATE INDEX IF NOT EXISTS ix_subscriptions_item_key ON subscriptions(item_key);
                    CREATE TABLE IF NOT EXISTS subscription_progress (
                        item_key TEXT PRIMARY KEY,
                        payload TEXT NOT NULL,
                        checked_at REAL NOT NULL DEFAULT 0
                    );
                    CREATE TABLE IF NOT EXISTS ignored_overrides (
                        item_key TEXT PRIMARY KEY,
                        is_ignored INTEGER NOT NULL DEFAULT 0
                    );
                    CREATE TABLE IF NOT EXISTS run_logs (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        ts TEXT NOT NULL,
                        level TEXT NOT NULL DEFAULT 'INFO',
                        message TEXT NOT NULL
                    );
                    """
                )
                columns = {r["name"] for r in conn.execute("PRAGMA table_info(sequel_items)")}
                for name, spec in {
                    "origin": "TEXT NOT NULL DEFAULT 'sequel'",
                    "rel_type": "TEXT NOT NULL DEFAULT ''",
                    "relation_label": "TEXT NOT NULL DEFAULT ''",
                    "family_key": "TEXT NOT NULL DEFAULT ''",
                    "family_name": "TEXT NOT NULL DEFAULT ''",
                    "vote_count": "INTEGER NOT NULL DEFAULT 0",
                    "popularity": "REAL NOT NULL DEFAULT 0",
                    "digital_date": "TEXT NOT NULL DEFAULT ''",
                    "is_owned": "INTEGER NOT NULL DEFAULT 0",
                }.items():
                    if name not in columns:
                        conn.execute(f"ALTER TABLE sequel_items ADD COLUMN {name} {spec}")
                conn.commit()
            finally:
                conn.close()

    # ---- run logs ----
    def append_log(self, message: str, level: str = "INFO", ts: Optional[str] = None) -> None:
        log_ts = ts or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        lvl = str(level or "INFO").upper()
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    "INSERT INTO run_logs(ts, level, message) VALUES(?, ?, ?)",
                    (log_ts, lvl, str(message)),
                )
                conn.execute(
                    "DELETE FROM run_logs WHERE id NOT IN (SELECT id FROM run_logs ORDER BY id DESC LIMIT 400)"
                )
                conn.commit()
            finally:
                conn.close()

    def list_logs(self, limit: int = 200) -> List[Dict[str, Any]]:
        lim = max(1, min(400, int(limit or 200)))
        with self.reader() as conn:
            rows = conn.execute(
                "SELECT id, ts, level, message FROM run_logs ORDER BY id DESC LIMIT ?",
                (lim,),
            ).fetchall()
            return [dict(r) for r in rows]

    def clear_logs(self) -> None:
        with self._lock:
            conn = self._connect()
            try:
                conn.execute("DELETE FROM run_logs")
                conn.commit()
            finally:
                conn.close()

    # ---- meta state ----
    def get_meta(self, key: str, default: str = "", conn=None) -> str:
        with self.reader(conn) as conn:
            row = conn.execute("SELECT value FROM meta_state WHERE key=?", (key,)).fetchone()
            return str(row["value"]) if row else default

    def set_meta(self, key: str, value: str) -> None:
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    "INSERT INTO meta_state(key, value) VALUES(?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (key, str(value)),
                )
                if key in ("last_summary", "graph_coverage"):
                    self._touch(conn)
                conn.commit()
            finally:
                conn.close()

    def get_meta_json(self, key: str, default: Any = None, conn=None) -> Any:
        raw = self.get_meta(key, "", conn=conn)
        if not raw:
            return default
        try:
            return json.loads(raw)
        except Exception:
            return default

    def set_meta_json(self, key: str, data: Any) -> None:
        self.set_meta(key, json.dumps(data, ensure_ascii=False, separators=(",", ":")))

    # ---- TMDB caches ----
    def get_movie_cache_map(self) -> Dict[int, Dict[str, Any]]:
        with self.reader() as conn:
            rows = conn.execute("SELECT * FROM tmdb_movie_cache").fetchall()
            return {int(r["tmdb_id"]): dict(r) for r in rows}

    def upsert_movie_cache(self, rec: Dict[str, Any]) -> None:
        self.upsert_movie_batch([rec])

    def upsert_movie_batch(self, records) -> None:
        if not records:
            return
        with self._lock:
            conn = self._connect()
            try:
                conn.executemany(
                    """
                    INSERT INTO tmdb_movie_cache(tmdb_id, collection_id, collection_name, title, release_date, checked_at)
                    VALUES(?, ?, ?, ?, ?, ?)
                    ON CONFLICT(tmdb_id) DO UPDATE SET
                        collection_id=excluded.collection_id,
                        collection_name=excluded.collection_name,
                        title=excluded.title,
                        release_date=excluded.release_date,
                        checked_at=excluded.checked_at
                    """,
                    (
                        (
                            int(rec["tmdb_id"]),
                            int(rec.get("collection_id") or 0),
                            str(rec.get("collection_name") or ""),
                            str(rec.get("title") or ""),
                            str(rec.get("release_date") or ""),
                            float(rec.get("checked_at") or time.time()),
                        )
                        for rec in records
                    ),
                )
                conn.commit()
            finally:
                conn.close()

    def get_collection_cache_map(self, ids=None):
        with self.reader() as conn:
            if ids is None:
                rows = conn.execute("SELECT * FROM tmdb_collection_cache").fetchall()
            else:
                keys = list(ids)
                rows = []
                for i in range(0, len(keys), 800):
                    batch = keys[i:i + 800]
                    marks = ",".join("?" for _ in batch)
                    rows.extend(conn.execute(
                        f"SELECT * FROM tmdb_collection_cache WHERE collection_id IN ({marks})", batch
                    ).fetchall())
        result = {}
        for row in rows:
            out = dict(row)
            try:
                out["parts"] = json.loads(out.get("parts_json") or "[]")
            except (ValueError, TypeError):
                out["parts"] = []
            result[out["collection_id"]] = out
        return result

    def get_collection_cache(self, collection_id: int) -> Optional[Dict[str, Any]]:
        return self.get_collection_cache_map([int(collection_id)]).get(int(collection_id))

    def upsert_collection_cache(self, collection_id: int, name: str, parts: List[Dict[str, Any]]) -> None:
        self.upsert_collection_batch([(collection_id, name, parts)])

    def upsert_collection_batch(self, records) -> None:
        if not records:
            return
        with self._lock:
            conn = self._connect()
            try:
                conn.executemany(
                    """
                    INSERT INTO tmdb_collection_cache(collection_id, name, parts_json, checked_at)
                    VALUES(?, ?, ?, ?)
                    ON CONFLICT(collection_id) DO UPDATE SET
                        name=excluded.name,
                        parts_json=excluded.parts_json,
                        checked_at=excluded.checked_at
                    """,
                    (
                        (
                            int(collection_id),
                            str(name or ""),
                            json.dumps(parts, ensure_ascii=False, separators=(",", ":")),
                            time.time(),
                        )
                        for collection_id, name, parts in records
                    ),
                )
                conn.commit()
            finally:
                conn.close()

    def get_tv_cache_map(self) -> Dict[int, Dict[str, Any]]:
        with self.reader() as conn:
            rows = conn.execute("SELECT * FROM tmdb_tv_cache").fetchall()
            out: Dict[int, Dict[str, Any]] = {}
            for r in rows:
                d = dict(r)
                try:
                    d["seasons"] = json.loads(d.get("seasons_json") or "[]")
                except Exception:
                    d["seasons"] = []
                out[int(d["tmdb_id"])] = d
            return out

    def upsert_tv_cache(self, rec: Dict[str, Any]) -> None:
        self.upsert_tv_batch([rec])

    def upsert_tv_batch(self, records) -> None:
        if not records:
            return
        with self._lock:
            conn = self._connect()
            try:
                conn.executemany(
                    """
                    INSERT INTO tmdb_tv_cache(
                        tmdb_id, name, original_name, status, poster_path, vote_average, seasons_json, checked_at
                    ) VALUES(?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(tmdb_id) DO UPDATE SET
                        name=excluded.name,
                        original_name=excluded.original_name,
                        status=excluded.status,
                        poster_path=excluded.poster_path,
                        vote_average=excluded.vote_average,
                        seasons_json=excluded.seasons_json,
                        checked_at=excluded.checked_at
                    """,
                    (
                        (
                            int(rec["tmdb_id"]),
                            str(rec.get("name") or ""),
                            str(rec.get("original_name") or ""),
                            str(rec.get("status") or ""),
                            str(rec.get("poster_path") or ""),
                            float(rec.get("vote_average") or 0.0),
                            json.dumps(rec.get("seasons") or [], ensure_ascii=False, separators=(",", ":")),
                            float(rec.get("checked_at") or time.time()),
                        )
                        for rec in records
                    ),
                )
                conn.commit()
            finally:
                conn.close()

    def replace_shelves(self, shelves):
        records = []
        for family, members in shelves.items():
            missing = [m["key"] for m in members if not m["owned"]]
            records.append((family, len(members) - len(missing), len(members),
                            missing[0] if len(missing) == 1 else "",
                            json.dumps(members, ensure_ascii=False, separators=(",", ":"))))
        with self._lock:
            db = self._connect()
            try:
                db.execute("DELETE FROM series_shelves")
                db.executemany("INSERT INTO series_shelves VALUES(?,?,?,?,?)", records)
                self._touch(db)
                db.commit()
            finally:
                db.close()

    def family_detail(self, item, conn=None):
        family = item["family_key"]
        if not family:
            return {"members": [], "branches": []}
        with self.reader(conn) as db:
            row = db.execute("SELECT members FROM series_shelves WHERE family_key=?", (family,)).fetchone()
            members = json.loads(row[0]) if row else []
            branches = db.execute("""
                SELECT item_key AS key, title, release_date AS day, poster_path, relation_label
                FROM sequel_items WHERE family_key=? AND origin='related' AND item_key<>?
                AND poster_path<>'' AND release_date<>'' ORDER BY release_date DESC LIMIT 32
            """, (family, item["item_key"])).fetchall()
        return {"members": members, "branches": [dict(r) for r in branches]}

    def cinema_record(self, key):
        with self.reader() as db:
            row = db.execute("SELECT checked, payload FROM cinema_cache WHERE key=?", (key,)).fetchone()
            if row:
                try:
                    return row[0], json.loads(row[1])
                except ValueError:
                    return None

    def cache_rows(self, table):
        if table not in ("relation_cache", "premiere_cache", "enrichment_cache", "cinema_cache"):
            raise ValueError("invalid cache")
        with self.reader() as conn:
            rows = conn.execute(f"SELECT * FROM {table}").fetchall()
        result = {}
        for row in rows:
            try:
                result[row["key"]] = (row["checked"], json.loads(row["payload"]))
            except ValueError:
                continue
        return result

    def cache_put(self, table, values):
        if table not in ("relation_cache", "premiere_cache", "enrichment_cache", "cinema_cache"):
            raise ValueError("invalid cache")
        if not values:
            return
        stamp = time.time()
        records = [(k, json.dumps(v, ensure_ascii=False, separators=(",", ":")), stamp)
                   for k, v in values.items()]
        with self._lock:
            conn = self._connect()
            try:
                conn.executemany(f"INSERT OR REPLACE INTO {table}(key,payload,checked) VALUES(?,?,?)", records)
                conn.execute(f"DELETE FROM {table} WHERE checked < ?", (stamp - 120 * 86400,))
                conn.commit()
            finally:
                conn.close()

    def is_muted(self, key):
        with self.reader() as db:
            return db.execute("SELECT 1 FROM muted_families WHERE family_key=?", (key,)).fetchone() is not None

    def mute_family(self, key, name, muted):
        if not key:
            return False
        with self._lock:
            conn = self._connect()
            try:
                if muted:
                    conn.execute("INSERT OR REPLACE INTO muted_families VALUES(?,?)", (key, name))
                else:
                    conn.execute("DELETE FROM muted_families WHERE family_key=?", (key,))
                self._touch(conn)
                conn.commit()
                return True
            finally:
                conn.close()

    def remove_owned_extras(self, owned, owned_keys=None):
        # Never prune a new season from an owned show. Only whole-show/film suggestions.
        # Prefer exact item keys from the complete Emby snapshot when provided.
        # Keep explicit ignore, family mute and subscription state intact.
        owned_set = None if owned_keys is None else {str(k) for k in owned_keys if k}
        with self._lock:
            conn = self._connect()
            try:
                conn.execute("BEGIN IMMEDIATE")
                muted = {r[0] for r in conn.execute("SELECT family_key FROM muted_families")}
                stale = []
                for r in conn.execute(
                    "SELECT item_key, media_type, tmdb_id, is_ignored, is_subscribed, family_key "
                    "FROM sequel_items WHERE origin!='sequel'"
                ):
                    key = str(r["item_key"])
                    is_owned = (key in owned_set) if owned_set is not None else (
                        (r["media_type"], r["tmdb_id"]) in owned
                    )
                    if (is_owned
                            and not int(r["is_ignored"] or 0)
                            and not int(r["is_subscribed"] or 0)
                            and str(r["family_key"] or "") not in muted):
                        stale.append((key,))
                if stale:
                    conn.executemany("DELETE FROM sequel_items WHERE item_key=?", stale)
                    self._touch(conn)
                    conn.commit()
            finally:
                conn.close()

    # ---- sequel items ----
    def sync_sequel_items(
        self,
        items: List[Dict[str, Any]],
        active_subscribe_map: Dict[str, int],
        prune_missing: bool = True,
        preserve_flags: bool = False,
        origin: str = "sequel",
        owned_keys: Optional[Iterable[str]] = None,
        stats: Optional[Dict[str, Any]] = None,
    ) -> Tuple[List[Dict[str, Any]], int]:
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        newly_discovered: List[Dict[str, Any]] = []
        keep_keys = set()
        owned_set = None if owned_keys is None else {str(k) for k in owned_keys if k}
        removed_owned: List[str] = []
        owned_changed = 0

        with self._lock:
            conn = self._connect()
            try:
                conn.execute("BEGIN IMMEDIATE")
                existing = {
                    str(r["item_key"]): dict(r)
                    for r in conn.execute("SELECT * FROM sequel_items").fetchall()
                }
                muted = {r[0] for r in conn.execute("SELECT family_key FROM muted_families")}
                for it in items:
                    key = str(it["item_key"])
                    keep_keys.add(key)
                    prev = existing.get(key)
                    family_key = str(it.get("family_key") or "")
                    # A scan can take minutes. Live/manual writes since its start take precedence.
                    sub_id = prev["subscribe_id"] if preserve_flags and prev else active_subscribe_map.get(key)
                    is_sub = 1 if sub_id is not None else 0
                    is_ignored = int(prev["is_ignored"]) if prev else 0
                    first_seen = str(prev["first_seen_at"]) if (prev and prev.get("first_seen_at")) else now_str
                    notified = int(prev["notified"]) if prev else 0
                    sub_at = (
                        str(prev["subscribed_at"])
                        if (prev and prev.get("subscribed_at") and is_sub)
                        else (now_str if is_sub else "")
                    )

                    conn.execute(
                        """
                        INSERT INTO sequel_items(
                            item_key, media_type, tmdb_id, season_number, title, season_name, original_title,
                            release_date, year, status, poster_path, vote_average, overview, episode_count,
                            collection_name, source_library, source_titles, bucket,
                            is_ignored, is_subscribed, subscribe_id, subscribed_at,
                            first_seen_at, updated_at, notified,
                            origin, rel_type, relation_label, family_key, family_name, vote_count, popularity, digital_date
                        ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(item_key) DO UPDATE SET
                            title=excluded.title,
                            season_name=excluded.season_name,
                            original_title=excluded.original_title,
                            release_date=excluded.release_date,
                            year=excluded.year,
                            status=excluded.status,
                            poster_path=excluded.poster_path,
                            vote_average=excluded.vote_average,
                            overview=excluded.overview,
                            episode_count=excluded.episode_count,
                            collection_name=excluded.collection_name,
                            source_library=excluded.source_library,
                            source_titles=excluded.source_titles,
                            bucket=excluded.bucket,
                            is_subscribed=excluded.is_subscribed,
                            subscribe_id=excluded.subscribe_id,
                            subscribed_at=excluded.subscribed_at,
                            updated_at=excluded.updated_at,
                            origin=excluded.origin, rel_type=excluded.rel_type,
                            relation_label=excluded.relation_label,
                            family_key=excluded.family_key, family_name=excluded.family_name,
                            vote_count=excluded.vote_count, popularity=excluded.popularity, digital_date=excluded.digital_date
                        WHERE (title, season_name, original_title, release_date, year, status,
                               poster_path, vote_average, overview, episode_count, collection_name,
                               source_library, source_titles, bucket, is_subscribed, subscribe_id,
                               origin, rel_type, relation_label, family_key, family_name, vote_count, popularity, digital_date)
                           IS NOT (excluded.title, excluded.season_name, excluded.original_title,
                                   excluded.release_date, excluded.year, excluded.status,
                                   excluded.poster_path, excluded.vote_average, excluded.overview,
                                   excluded.episode_count, excluded.collection_name, excluded.source_library,
                                   excluded.source_titles, excluded.bucket, excluded.is_subscribed,
                                   excluded.subscribe_id, excluded.origin, excluded.rel_type,
                                   excluded.relation_label, excluded.family_key, excluded.family_name,
                                   excluded.vote_count, excluded.popularity, excluded.digital_date)
                        """,
                        (
                            key,
                            str(it["media_type"]),
                            int(it["tmdb_id"]),
                            int(it.get("season_number") or 0),
                            str(it["title"]),
                            str(it.get("season_name") or ""),
                            str(it.get("original_title") or ""),
                            str(it.get("release_date") or ""),
                            str(it.get("year") or ""),
                            str(it.get("status") or ""),
                            str(it.get("poster_path") or ""),
                            round(float(it.get("vote_average") or 0.0), 1),
                            str(it.get("overview") or ""),
                            int(it.get("episode_count") or 0),
                            str(it.get("collection_name") or ""),
                            str(it.get("source_library") or ""),
                            str(it.get("source_titles") or ""),
                            str(it.get("bucket") or "tbd"),
                            is_ignored,
                            is_sub,
                            sub_id,
                            sub_at,
                            first_seen,
                            now_str,
                            notified,
                            origin, it.get("rel_type", ""), it.get("relation_label", ""),
                            family_key, it.get("family_name", ""), int(it.get("vote_count") or 0),
                            float(it.get("popularity") or 0),
                            str(it.get("digital_date") or ""),
                        ),
                    )
                    ready = valid_day(it.get("release_date")) and bool(it.get("poster_path"))
                    was_ready = prev and valid_day(prev["release_date"]) and prev["poster_path"]
                    if (origin != "premiere" and ready and not was_ready and not is_ignored
                            and not is_sub and family_key not in muted):
                        if prev:
                            conn.execute("INSERT OR IGNORE INTO pending_dates VALUES(?)", (key,))
                        newly_discovered.append(dict(it))

                # Emby-confirmed owned keys are tracked per exact key and retired in the
                # same transaction even when TMDB misses keep prune_missing disabled.
                if owned_set is not None:
                    for r in conn.execute("SELECT item_key, is_owned FROM sequel_items").fetchall():
                        key = str(r["item_key"])
                        flag = 1 if key in owned_set else 0
                        if int(r["is_owned"] or 0) != flag:
                            conn.execute(
                                "UPDATE sequel_items SET is_owned=? WHERE item_key=?",
                                (flag, key),
                            )
                            owned_changed += 1
                    conn.execute(
                        "DELETE FROM pending_dates WHERE item_key IN "
                        "(SELECT item_key FROM sequel_items WHERE is_owned=1)"
                    )
                    owned_rows = conn.execute(
                        "SELECT item_key, is_ignored, is_subscribed, family_key "
                        "FROM sequel_items WHERE origin=?",
                        (origin,),
                    ).fetchall()
                    removed_owned = [
                        str(r["item_key"])
                        for r in owned_rows
                        if str(r["item_key"]) in owned_set
                        and not int(r["is_ignored"] or 0)
                        and not int(r["is_subscribed"] or 0)
                        and str(r["family_key"] or "") not in muted
                    ]
                    if removed_owned:
                        conn.executemany(
                            "DELETE FROM sequel_items WHERE item_key=?",
                            [(k,) for k in removed_owned],
                        )
                    if owned_set:
                        newly_discovered = [
                            it for it in newly_discovered
                            if str(it.get("item_key")) not in owned_set
                        ]
                removed_set = set(removed_owned)

                if prune_missing:
                    stale_keys = [
                        k for k, r in existing.items() if r["origin"] == origin
                        and k not in keep_keys and k not in removed_set
                        and not int(r.get("is_ignored") or 0)
                        and not int(r.get("is_subscribed") or 0)
                        and str(r.get("family_key") or "") not in muted
                    ]
                    if stale_keys:
                        conn.executemany("DELETE FROM sequel_items WHERE item_key=?", [(k,) for k in stale_keys])

                if conn.total_changes:
                    self._touch(conn)
                    conn.execute("DELETE FROM pending_dates WHERE item_key NOT IN (SELECT item_key FROM sequel_items)")
                conn.commit()
                total_cnt = conn.execute("SELECT count(*) FROM sequel_items WHERE origin='sequel' AND is_ignored=0").fetchone()[0]
                if stats is not None:
                    stats["owned_removed"] = len(removed_owned)
                    stats["owned_changed"] = owned_changed
                return newly_discovered, int(total_cnt)
            finally:
                conn.close()

    def missing_vote_families(self):
        # v1.3.x did not persist vote counts. Refresh only affected cached families.
        with self.reader() as db:
            return {r[0] for r in db.execute("""
                SELECT DISTINCT family_key FROM sequel_items
                WHERE origin='sequel' AND bucket='released' AND vote_average>0 AND vote_count=0
            """) if r[0]}

    def pending_dates(self):
        with self.reader() as db:
            return [dict(r) for r in db.execute("""
                SELECT i.* FROM sequel_items i JOIN pending_dates p ON i.item_key=p.item_key
                WHERE NOT i.is_ignored AND NOT i.is_subscribed AND NOT i.is_owned
                AND i.origin != 'premiere'
                AND i.family_key NOT IN (SELECT family_key FROM muted_families)
            """) if valid_day(r["release_date"]) and r["poster_path"]]

    def mark_notified(self, item_keys: Iterable[str]) -> None:
        keys = [(str(k),) for k in item_keys if k]
        if not keys:
            return
        with self._lock:
            conn = self._connect()
            try:
                conn.executemany("DELETE FROM pending_dates WHERE item_key=?", keys)
                conn.executemany("UPDATE sequel_items SET notified=1 WHERE item_key=?", keys)
                conn.commit()
            finally:
                conn.close()

    def get_item(self, item_key: str) -> Optional[Dict[str, Any]]:
        key = str(item_key)
        with self.reader() as conn:
            row = conn.execute("SELECT * FROM sequel_items WHERE item_key=?", (key,)).fetchone()
            groups = self._subscription_groups(conn)
            card = groups.get(key)
            progress = self._progress_map(conn)
            overrides = self._ignore_overrides(conn)
            cache_active = self._subscription_cache_active(conn)
            if row is not None:
                item = self._item_dict(row)
                if key in overrides:
                    item["is_ignored"] = 1 if overrides[key] else 0
                if cache_active and card is None:
                    item["is_subscribed"] = 0
                    item["subscribe_id"] = None
                    item["subscribed_at"] = ""
                if card:
                    item = self._overlay_subscription_row(item, card, progress.get(key), overrides.get(key))
                elif item.get("is_subscribed") and key in progress:
                    item["progress"] = progress[key]
                return item
            if card:
                return self._synthetic_subscription_row(card, progress.get(key), overrides.get(key))
            return None

    def set_ignored(self, item_key: str, ignored: bool) -> bool:
        key = str(item_key)
        with self._lock:
            conn = self._connect()
            try:
                conn.execute("BEGIN IMMEDIATE")
                cur = conn.execute(
                    "UPDATE sequel_items SET is_ignored=? WHERE item_key=?",
                    (1 if ignored else 0, key),
                )
                exists = cur.rowcount > 0
                if not exists:
                    sub = conn.execute("SELECT 1 FROM subscriptions WHERE item_key=? LIMIT 1", (key,)).fetchone()
                    if sub is not None:
                        exists = True
                        old = conn.execute(
                            "SELECT is_ignored FROM ignored_overrides WHERE item_key=?", (key,)
                        ).fetchone()
                        new_value = 1 if ignored else 0
                        if old is None:
                            conn.execute(
                                "INSERT INTO ignored_overrides(item_key,is_ignored) VALUES(?,?)",
                                (key, new_value),
                            )
                        elif int(old["is_ignored"] or 0) != new_value:
                            conn.execute(
                                "UPDATE ignored_overrides SET is_ignored=? WHERE item_key=?",
                                (new_value, key),
                            )
                if conn.total_changes:
                    self._touch(conn)
                conn.commit()
                return exists
            finally:
                conn.close()

    def set_subscribed(self, item_key: str, subscribe_id: Optional[int]) -> bool:
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self._lock:
            conn = self._connect()
            try:
                cur = conn.execute(
                    "UPDATE sequel_items SET is_subscribed=1, subscribe_id=?, subscribed_at=?, is_ignored=0 WHERE item_key=?",
                    (subscribe_id, now_str, str(item_key)),
                )
                if conn.total_changes:
                    self._touch(conn)
                conn.commit()
                return cur.rowcount > 0
            finally:
                conn.close()

    def refresh_subscribe_flags(self, active_subscribe_map: Dict[str, int]) -> int:
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        changed = 0
        with self._lock:
            conn = self._connect()
            try:
                conn.execute("BEGIN IMMEDIATE")
                rows = conn.execute(
                    "SELECT item_key, is_subscribed, subscribe_id, subscribed_at FROM sequel_items"
                ).fetchall()
                for r in rows:
                    k = str(r["item_key"])
                    sid = active_subscribe_map.get(k)
                    new_sub = 1 if sid is not None else 0
                    if int(r["is_subscribed"] or 0) != new_sub or r["subscribe_id"] != sid:
                        sub_at = (str(r["subscribed_at"] or "") or now_str) if new_sub else ""
                        conn.execute(
                            "UPDATE sequel_items SET is_subscribed=?, subscribe_id=?, subscribed_at=? WHERE item_key=?",
                            (new_sub, sid, sub_at, k),
                        )
                        changed += 1
                if conn.total_changes:
                    self._touch(conn)
                conn.commit()
            finally:
                conn.close()
        return changed

    _SUB_FIELDS = (
        "sub_id", "item_key", "exact", "media_type", "tmdb_id", "season_number",
        "name", "year", "type", "media_source", "media_id", "poster", "backdrop",
        "vote", "description", "total_episode", "start_episode", "lack_episode",
        "state", "last_update", "username",
    )

    def sync_subscriptions(self, records, synced_at: Optional[str] = None) -> Dict[str, Any]:
        normalized = normalize_subscriptions(records or [])
        fields = self._SUB_FIELDS
        columns = ", ".join(fields)
        placeholders = ", ".join("?" for _ in fields)
        updates = ", ".join(f"{name}=excluded.{name}" for name in fields if name != "sub_id")
        now_str = synced_at or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self._lock:
            conn = self._connect()
            try:
                conn.execute("BEGIN IMMEDIATE")
                existing = {
                    int(r["sub_id"]): dict(r)
                    for r in conn.execute("SELECT * FROM subscriptions").fetchall()
                }
                incoming = {int(rec["sub_id"]): rec for rec in normalized}
                added = removed = updated = 0
                for sub_id in sorted(set(existing) - set(incoming)):
                    conn.execute("DELETE FROM subscriptions WHERE sub_id=?", (sub_id,))
                    removed += 1
                for sub_id in sorted(incoming):
                    rec = incoming[sub_id]
                    old = existing.get(sub_id)
                    values = tuple(rec.get(name) for name in fields)
                    if old is None:
                        conn.execute(
                            f"INSERT INTO subscriptions({columns}) VALUES({placeholders})", values
                        )
                        added += 1
                    else:
                        old_values = tuple(old.get(name) for name in fields)
                        if old_values != values:
                            conn.execute(
                                f"INSERT INTO subscriptions({columns}) VALUES({placeholders}) "
                                f"ON CONFLICT(sub_id) DO UPDATE SET {updates}",
                                values,
                            )
                            updated += 1
                active_map: Dict[str, int] = {}
                for rec in normalized:
                    if int(rec.get("exact") or 0) and rec.get("item_key"):
                        active_map[str(rec["item_key"])] = int(rec["sub_id"])
                now_ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                flags_changed = 0
                for row in conn.execute(
                    "SELECT item_key, is_subscribed, subscribe_id, subscribed_at FROM sequel_items"
                ).fetchall():
                    key = str(row["item_key"])
                    sid = active_map.get(key)
                    new_sub = 1 if sid is not None else 0
                    if int(row["is_subscribed"] or 0) != new_sub or row["subscribe_id"] != sid:
                        sub_at = (str(row["subscribed_at"] or "") or now_ts) if new_sub else ""
                        conn.execute(
                            "UPDATE sequel_items SET is_subscribed=?, subscribe_id=?, subscribed_at=? WHERE item_key=?",
                            (new_sub, sid, sub_at, key),
                        )
                        flags_changed += 1
                old_error = self.get_meta("subscriptions_sync_error", "", conn=conn)
                error_changed = bool(old_error)
                conn.execute(
                    "INSERT INTO meta_state(key,value) VALUES('subscriptions_synced_at',?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (now_str,),
                )
                if old_error:
                    conn.execute(
                        "INSERT INTO meta_state(key,value) VALUES('subscriptions_sync_error','') "
                        "ON CONFLICT(key) DO UPDATE SET value=''"
                    )
                cache_changed = bool(added or removed or updated)
                if cache_changed or flags_changed or error_changed:
                    self._touch(conn)
                conn.commit()
                return {
                    "added": added,
                    "removed": removed,
                    "updated": updated,
                    "cache_changed": cache_changed,
                    "flags_changed": flags_changed,
                    "error_changed": error_changed,
                    "changed": bool(cache_changed or flags_changed or error_changed),
                    "total": len(normalized),
                    "active_keys": len(active_map),
                    "synced_at": now_str,
                }
            finally:
                conn.close()

    def upsert_subscription_record(self, record: Dict[str, Any], now: Optional[str] = None) -> bool:
        normalized = normalize_subscriptions([record])
        if not normalized:
            return False
        rec = normalized[0]
        fields = self._SUB_FIELDS
        columns = ", ".join(fields)
        placeholders = ", ".join("?" for _ in fields)
        updates = ", ".join(f"{name}=excluded.{name}" for name in fields if name != "sub_id")
        values = tuple(rec.get(name) for name in fields)
        now_ts = now or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self._lock:
            conn = self._connect()
            try:
                conn.execute("BEGIN IMMEDIATE")
                cache_active = bool(self.get_meta("subscriptions_synced_at", "", conn=conn))
                old = conn.execute("SELECT * FROM subscriptions WHERE sub_id=?", (rec["sub_id"],)).fetchone()
                changed = old is None or tuple(dict(old).get(name) for name in fields) != values
                if changed:
                    conn.execute(
                        f"INSERT INTO subscriptions({columns}) VALUES({placeholders}) "
                        f"ON CONFLICT(sub_id) DO UPDATE SET {updates}",
                        values,
                    )
                flags_changed = 0
                if cache_active and int(rec.get("exact") or 0) and rec.get("item_key"):
                    cur = conn.execute(
                        "UPDATE sequel_items SET is_subscribed=1, subscribe_id=?, "
                        "subscribed_at=CASE WHEN subscribed_at='' THEN ? ELSE subscribed_at END "
                        "WHERE item_key=? AND (is_subscribed=0 OR subscribe_id IS NOT ?)",
                        (int(rec["sub_id"]), now_ts, str(rec["item_key"]), int(rec["sub_id"])),
                    )
                    flags_changed = cur.rowcount if cur.rowcount > 0 else 0
                if changed or flags_changed:
                    self._touch(conn)
                conn.commit()
                return bool(changed or flags_changed)
            finally:
                conn.close()

    def mark_subscription_sync_error(self, message: str) -> bool:
        text = str(message or "").strip()[:300]
        with self._lock:
            conn = self._connect()
            try:
                old = self.get_meta("subscriptions_sync_error", "", conn=conn)
                if old == text:
                    return False
                conn.execute(
                    "INSERT INTO meta_state(key,value) VALUES('subscriptions_sync_error',?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (text,),
                )
                self._touch(conn)
                conn.commit()
                return True
            finally:
                conn.close()

    def upsert_subscription_progress(self, progress_map: Dict[str, Dict[str, Any]], checked_at: Optional[float] = None) -> int:
        stamp = float(checked_at or time.time())
        entries = {}
        for key, value in (progress_map or {}).items():
            if not key or not isinstance(value, dict):
                continue
            payload = dict(value)
            payload.pop("checked_at", None)
            entries[str(key)] = finalize_progress(payload)
        if not entries:
            if progress_map is not None:
                stamp_value = stamp
                with self._lock:
                    conn = self._connect()
                    try:
                        conn.execute("BEGIN IMMEDIATE")
                        conn.execute(
                            "INSERT INTO meta_state(key,value) VALUES('subscription_progress_at',?) "
                            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                            (str(stamp_value),),
                        )
                        conn.commit()
                    finally:
                        conn.close()
            return 0
        with self._lock:
            conn = self._connect()
            try:
                conn.execute("BEGIN IMMEDIATE")
                existing = {}
                for row in conn.execute("SELECT item_key, payload, checked_at FROM subscription_progress").fetchall():
                    try:
                        existing[str(row["item_key"])] = (json.loads(row["payload"]), float(row["checked_at"] or 0))
                    except (TypeError, ValueError):
                        existing[str(row["item_key"])] = (None, 0.0)
                changed = 0
                for key, payload in entries.items():
                    old = existing.get(key)
                    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
                    old_payload = old[0] if old else None
                    if not isinstance(old_payload, dict) or finalize_progress(dict(old_payload)) != payload:
                        conn.execute(
                            "INSERT INTO subscription_progress(item_key,payload,checked_at) VALUES(?,?,?) "
                            "ON CONFLICT(item_key) DO UPDATE SET payload=excluded.payload, checked_at=excluded.checked_at",
                            (key, text, stamp),
                        )
                        changed += 1
                    elif old and abs(old[1] - stamp) > 1e-6:
                        conn.execute(
                            "UPDATE subscription_progress SET checked_at=? WHERE item_key=?",
                            (stamp, key),
                        )
                conn.execute(
                    "INSERT INTO meta_state(key,value) VALUES('subscription_progress_at',?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (str(stamp),),
                )
                if changed:
                    self._touch(conn)
                conn.commit()
                return changed
            finally:
                conn.close()

    def subscription_progress_missing(self, exact_keys: Iterable[str]) -> List[str]:
        keys = {str(k) for k in (exact_keys or []) if k}
        if not keys:
            return []
        with self.reader() as conn:
            have = {str(r[0]) for r in conn.execute("SELECT item_key FROM subscription_progress").fetchall()}
        return sorted(keys - have)

    @staticmethod
    def _matches_search(row: Dict[str, Any], search: str) -> bool:
        needle = str(search or "").strip().casefold()
        if not needle:
            return True
        for field in ("title", "original_title", "source_titles", "collection_name", "family_name"):
            if needle in str(row.get(field) or "").casefold():
                return True
        return False

    @staticmethod
    def _matches_media_library(row: Dict[str, Any], media_type: str, library: str) -> bool:
        if media_type in ("movie", "tv") and str(row.get("media_type") or "") != media_type:
            return False
        if library and library != "all" and (str(row.get("source_library") or "").strip() or UNMATCHED_LIBRARY) != library:
            return False
        return True

    @staticmethod
    def _effective_ignored(row: Dict[str, Any], muted: set) -> bool:
        return bool(int(row.get("is_ignored") or 0)) or str(row.get("family_key") or "") in muted

    def _row_in_tab(self, row: Dict[str, Any], tab: str, muted: set) -> bool:
        if tab == "subscribed":
            return bool(row.get("is_subscribed"))
        ignored = self._effective_ignored(row, muted)
        if tab == "ignored":
            return ignored
        if ignored or int(row.get("subscription_only") or 0) or int(row.get("is_owned") or 0):
            return False
        if tab in ("upcoming", "released", "tbd"):
            return str(row.get("bucket") or "") == tab
        return True

    @staticmethod
    def _sort_rows(rows: List[Dict[str, Any]], tab: str, sort: str) -> List[Dict[str, Any]]:
        def text(v):
            return str(v or "")

        def vote(r):
            return float(r.get("vote_average") or 0)

        def title_cmp(a, b):
            ta, tb = text(a.get("title")), text(b.get("title"))
            return -1 if ta < tb else (1 if ta > tb else 0)

        def cmp_date_desc(a, b):
            da, db = text(a.get("release_date")), text(b.get("release_date"))
            if (not da) != (not db):
                return 1 if not da else -1
            if da != db:
                return -1 if da > db else 1
            if vote(a) != vote(b):
                return -1 if vote(a) > vote(b) else 1
            return title_cmp(a, b)

        def cmp_date_asc(a, b):
            da, db = text(a.get("release_date")), text(b.get("release_date"))
            if (not da) != (not db):
                return 1 if not da else -1
            if da != db:
                return -1 if da < db else 1
            if vote(a) != vote(b):
                return -1 if vote(a) > vote(b) else 1
            return title_cmp(a, b)

        def cmp_vote(a, b):
            if vote(a) != vote(b):
                return -1 if vote(a) > vote(b) else 1
            da, db = text(a.get("release_date")), text(b.get("release_date"))
            if da != db:
                return -1 if da > db else 1
            return title_cmp(a, b)

        def cmp_smart(a, b):
            if tab == "released":
                sa, sb = int(a.get("is_subscribed") or 0), int(b.get("is_subscribed") or 0)
                if sa != sb:
                    return sa - sb
                return cmp_date_desc(a, b)
            if tab == "tbd":
                sa, sb = int(a.get("is_subscribed") or 0), int(b.get("is_subscribed") or 0)
                if sa != sb:
                    return sa - sb
                if vote(a) != vote(b):
                    return -1 if vote(a) > vote(b) else 1
                ua, ub = text(a.get("updated_at")), text(b.get("updated_at"))
                if ua != ub:
                    return -1 if ua > ub else 1
                return title_cmp(a, b)
            rank = {"upcoming": 0, "released": 1}
            ra, rb = rank.get(text(a.get("bucket")), 2), rank.get(text(b.get("bucket")), 2)
            if ra != rb:
                return ra - rb
            if ra == 0:
                da, db = text(a.get("release_date")), text(b.get("release_date"))
                if da != db:
                    return -1 if da < db else 1
            elif ra == 1:
                da, db = text(a.get("release_date")), text(b.get("release_date"))
                if da != db:
                    return -1 if da > db else 1
            if vote(a) != vote(b):
                return -1 if vote(a) > vote(b) else 1
            return title_cmp(a, b)

        if sort == "date_desc":
            key = cmp_to_key(cmp_date_desc)
        elif sort == "date_asc":
            key = cmp_to_key(cmp_date_asc)
        elif sort == "vote_desc":
            key = cmp_to_key(cmp_vote)
        else:
            key = cmp_to_key(cmp_smart)
        return sorted(rows, key=key)

    @staticmethod
    def _build_where(
        *,
        tab: Optional[str] = None,
        media_type: Optional[str] = None,
        library: Optional[str] = None,
        search: str = "",
    ) -> Tuple[str, List[Any]]:
        where: List[str] = []
        params: List[Any] = []
        if tab == "ignored":
            where.append("(is_ignored = 1 OR family_key IN (SELECT family_key FROM muted_families))")
        elif tab is not None:
            if tab == "subscribed":
                where.append("is_subscribed = 1")
            else:
                where.append("is_ignored = 0")
                where.append("family_key NOT IN (SELECT family_key FROM muted_families)")
                where.append("is_owned = 0")
                if tab == "upcoming":
                    where.append("bucket = 'upcoming'")
                elif tab == "released":
                    where.append("bucket = 'released'")
                elif tab == "tbd":
                    where.append("bucket = 'tbd'")
        if media_type in ("movie", "tv"):
            where.append("media_type = ?")
            params.append(media_type)
        if library and library != "all":
            if library == UNMATCHED_LIBRARY:
                where.append("(source_library IS NULL OR source_library = '')")
            else:
                where.append("source_library = ?")
                params.append(library)
        kw = str(search or "").strip()
        if kw:
            like = f"%{kw}%"
            where.append("(title LIKE ? OR original_title LIKE ? OR source_titles LIKE ? OR collection_name LIKE ? OR family_name LIKE ?)")
            params.extend([like, like, like, like, like])
        return (" WHERE " + " AND ".join(where) if where else ""), params

    def get_counts(self) -> Dict[str, int]:
        """Global unfiltered counts (used by /status)."""
        facets = self.get_faceted_counts(tab="calendar", media_type="all", library="all", search="")
        out = dict(facets["tab_counts"])
        out["movie"] = facets["type_counts"]["movie"]
        out["tv"] = facets["type_counts"]["tv"]
        return out

    def get_library_counts(self) -> Dict[str, int]:
        facets = self.get_faceted_counts(tab="calendar", media_type="all", library="all", search="")
        return facets["library_counts"]

    def get_faceted_counts(
        self,
        *,
        tab: str = "calendar",
        media_type: str = "all",
        library: str = "all",
        search: str = "",
        conn=None,
    ) -> Dict[str, Any]:
        tab_counts = {"total": 0, "upcoming": 0, "released": 0, "tbd": 0, "subscribed": 0, "ignored": 0}
        type_counts = {"all": 0, "movie": 0, "tv": 0}
        library_counts: Dict[str, int] = {}
        with self.reader(conn) as db:
            state = self._unified_state(db)
        rows = state["rows"]
        muted = state["muted"]
        for row in rows:
            if not self._matches_search(row, search):
                continue
            if not self._matches_media_library(row, media_type, library):
                continue
            if row.get("is_subscribed"):
                tab_counts["subscribed"] += 1
            if self._effective_ignored(row, muted):
                tab_counts["ignored"] += 1
                continue
            if int(row.get("subscription_only") or 0) or int(row.get("is_owned") or 0):
                continue
            tab_counts["total"] += 1
            bucket = str(row.get("bucket") or "tbd")
            if bucket in ("upcoming", "released", "tbd"):
                tab_counts[bucket] += 1
        for row in rows:
            if not self._matches_search(row, search) or not self._row_in_tab(row, tab, muted):
                continue
            if library and library != "all":
                if (str(row.get("source_library") or "").strip() or UNMATCHED_LIBRARY) != library:
                    continue
            type_counts["all"] += 1
            mt = str(row.get("media_type") or "")
            if mt in ("movie", "tv"):
                type_counts[mt] += 1
        for row in rows:
            if not self._matches_search(row, search) or not self._row_in_tab(row, tab, muted):
                continue
            if media_type in ("movie", "tv") and str(row.get("media_type") or "") != media_type:
                continue
            lib_name = str(row.get("source_library") or "").strip() or UNMATCHED_LIBRARY
            library_counts[lib_name] = library_counts.get(lib_name, 0) + 1
        return {
            "tab_counts": tab_counts,
            "type_counts": type_counts,
            "library_counts": library_counts,
        }

    def query_items(
        self,
        tab: str = "calendar",
        media_type: str = "all",
        library: str = "all",
        search: str = "",
        sort: str = "smart",
        page: int = 1,
        page_size: int = 50,
        conn=None,
    ) -> Tuple[List[Dict[str, Any]], int]:
        with self.reader(conn) as db:
            state = self._unified_state(db)
        rows = [
            row for row in state["rows"]
            if self._row_in_tab(row, tab, state["muted"])
            and self._matches_search(row, search)
            and self._matches_media_library(row, media_type, library)
        ]
        rows = self._sort_rows(rows, tab, sort)
        total = len(rows)
        if int(page_size) <= 0:
            page_rows = rows
        else:
            lim = max(1, int(page_size))
            offset = max(0, (max(1, int(page)) - 1) * lim)
            page_rows = rows[offset:offset + lim]
        return [dict(r) for r in page_rows], total
