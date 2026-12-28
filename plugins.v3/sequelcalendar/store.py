"""SQLite persistence store for SequelCalendar TMDB cache, sequel entries, ignore list, and run logs."""
from __future__ import annotations

import json
from contextlib import contextmanager
import sqlite3
import threading
import time
from datetime import datetime, date
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple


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

    def snapshot(self):
        # Include ignored rows for local faceting. Keep synopses and internal fields server-side.
        with self.reader() as db:
            rev = self.get_meta("revision", "0", conn=db)
            summary = self.get_meta_json("last_summary", conn=db)
            coverage = self.get_meta_json("graph_coverage", conn=db)
            muted = dict(db.execute("SELECT family_key, name FROM muted_families"))
            rows = db.execute("""
                SELECT item_key, media_type, tmdb_id, season_number, title, original_title,
                       release_date, vote_average, source_library, source_titles, collection_name,
                       bucket, poster_path, is_subscribed, is_ignored, is_owned, updated_at, episode_count, first_seen_at,
                       origin, rel_type, relation_label, family_key, family_name, vote_count, popularity, digital_date
                FROM sequel_items ORDER BY rowid
            """).fetchall()
            shelves = {r[0]: {"held": r[1], "total": r[2], "last": r[3]} for r in db.execute(
                "SELECT family_key,held,total,last_key FROM series_shelves WHERE total>held")}
        return {"revision": rev, "shelves": shelves, "graph_coverage": coverage, "last_summary": summary, "muted": muted, "items": [self._item_dict(r) for r in rows]}

    @staticmethod
    def _item_dict(row) -> Dict[str, Any]:
        item = dict(row)
        if "is_owned" in item:
            item["is_owned"] = int(item.get("is_owned") or 0)
            item["owned"] = bool(item["is_owned"])
        return item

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
        with self.reader() as conn:
            row = conn.execute("SELECT * FROM sequel_items WHERE item_key=?", (str(item_key),)).fetchone()
            return self._item_dict(row) if row else None

    def set_ignored(self, item_key: str, ignored: bool) -> bool:
        with self._lock:
            conn = self._connect()
            try:
                cur = conn.execute(
                    "UPDATE sequel_items SET is_ignored=? WHERE item_key=?",
                    (1 if ignored else 0, str(item_key)),
                )
                if conn.total_changes:
                    self._touch(conn)
                conn.commit()
                return cur.rowcount > 0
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
            where.append("is_ignored = 0")
            where.append("family_key NOT IN (SELECT family_key FROM muted_families)")
            if tab == "subscribed":
                # Owned rows stay visible here while the MP subscription is valid.
                where.append("is_subscribed = 1")
            else:
                # Owned rows never mix into pending, upcoming, tbd or calendar views.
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
            where.append("source_library = ?")
            params.append(library)
        kw = str(search or "").strip()
        if kw:
            like = f"%{kw}%"
            where.append("(title LIKE ? OR original_title LIKE ? OR source_titles LIKE ? OR collection_name LIKE ?)")
            params.extend([like, like, like, like])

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
        """
        True faceted counts so every pill/tab number matches what the user will see when clicking it:
        - tab_counts: filtered by (media_type, library, search) -> matches switching top tabs
        - type_counts: filtered by (tab, library, search) -> matches switching all/movie/tv
        - library_counts: filtered by (tab, media_type, search) -> matches switching Emby libraries
        """
        tab_counts = {"total": 0, "upcoming": 0, "released": 0, "tbd": 0, "subscribed": 0, "ignored": 0}
        type_counts = {"all": 0, "movie": 0, "tv": 0}
        library_counts: Dict[str, int] = {}

        with self.reader(conn) as conn:
            # 1. Tab counts (filtered by media_type + library + search)
            w_tab, p_tab = self._build_where(tab=None, media_type=media_type, library=library, search=search)
            rows_tab = conn.execute(
                f"SELECT bucket, is_ignored, is_subscribed, is_owned, "
                "EXISTS(SELECT 1 FROM muted_families f WHERE f.family_key = sequel_items.family_key) AS is_muted, "
                f"count(*) AS cnt FROM sequel_items{w_tab} "
                "GROUP BY bucket, is_ignored, is_subscribed, is_owned, is_muted",
                p_tab,
            ).fetchall()
            for r in rows_tab:
                cnt = int(r["cnt"])
                if int(r["is_ignored"] or 0) or int(r["is_muted"] or 0):
                    tab_counts["ignored"] += cnt
                    continue
                if int(r["is_owned"] or 0):
                    if int(r["is_subscribed"] or 0):
                        tab_counts["subscribed"] += cnt
                    continue
                tab_counts["total"] += cnt
                if int(r["is_subscribed"] or 0):
                    tab_counts["subscribed"] += cnt
                bkt = str(r["bucket"] or "tbd")
                if bkt in ("upcoming", "released", "tbd"):
                    tab_counts[bkt] += cnt

            # 2. Media type counts (filtered by tab + library + search)
            w_mt, p_mt = self._build_where(tab=tab, media_type=None, library=library, search=search)
            rows_mt = conn.execute(
                f"SELECT media_type, count(*) AS cnt FROM sequel_items{w_mt} GROUP BY media_type",
                p_mt,
            ).fetchall()
            for r in rows_mt:
                mt = str(r["media_type"] or "")
                cnt = int(r["cnt"])
                type_counts["all"] += cnt
                if mt in ("movie", "tv"):
                    type_counts[mt] += cnt

            # 3. Library counts (filtered by tab + media_type + search)
            w_lib, p_lib = self._build_where(tab=tab, media_type=media_type, library=None, search=search)
            rows_lib = conn.execute(
                f"SELECT source_library, count(*) AS cnt FROM sequel_items{w_lib} GROUP BY source_library",
                p_lib,
            ).fetchall()
            for r in rows_lib:
                lib_name = str(r["source_library"] or "")
                if lib_name:
                    library_counts[lib_name] = int(r["cnt"])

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
        where_sql, params = self._build_where(tab=tab, media_type=media_type, library=library, search=search)

        if sort == "date_desc":
            order_sql = "ORDER BY CASE WHEN release_date='' THEN 1 ELSE 0 END ASC, release_date DESC, vote_average DESC, title ASC"
        elif sort == "date_asc":
            order_sql = "ORDER BY CASE WHEN release_date='' THEN 1 ELSE 0 END ASC, release_date ASC, vote_average DESC, title ASC"
        elif sort == "vote_desc":
            order_sql = "ORDER BY vote_average DESC, release_date DESC, title ASC"
        else:
            if tab == "released":
                order_sql = "ORDER BY is_subscribed ASC, release_date DESC, vote_average DESC, title ASC"
            elif tab == "tbd":
                order_sql = "ORDER BY is_subscribed ASC, vote_average DESC, updated_at DESC, title ASC"
            else:
                order_sql = (
                    "ORDER BY "
                    "CASE bucket WHEN 'upcoming' THEN 0 WHEN 'released' THEN 1 ELSE 2 END ASC, "
                    "CASE WHEN bucket='upcoming' THEN release_date ELSE '' END ASC, "
                    "CASE WHEN bucket='released' THEN release_date ELSE '' END DESC, "
                    "vote_average DESC, title ASC"
                )

        with self.reader(conn) as conn:
            total = int(conn.execute(f"SELECT count(*) FROM sequel_items{where_sql}", params).fetchone()[0])
            if int(page_size) <= 0:
                rows = conn.execute(f"SELECT * FROM sequel_items{where_sql} {order_sql}", params).fetchall()
            else:
                lim = max(1, int(page_size))
                offset = max(0, (max(1, int(page)) - 1) * lim)
                rows = conn.execute(
                    f"SELECT * FROM sequel_items{where_sql} {order_sql} LIMIT ? OFFSET ?",
                    params + [lim, offset],
                ).fetchall()
            return [self._item_dict(r) for r in rows], total
