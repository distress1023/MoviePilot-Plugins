"""双评分本地持久化存储（SQLite）：独立保存 TMDB 与豆瓣评分及变更历史。"""
from __future__ import annotations

import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


class RatingStore:
    """线程安全的本地 TMDB / 豆瓣双评分数据库。"""

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS media_ratings (
                    emby_server TEXT NOT NULL,
                    item_id TEXT NOT NULL,
                    library_name TEXT NOT NULL DEFAULT '',
                    title TEXT NOT NULL DEFAULT '',
                    original_title TEXT DEFAULT '',
                    year INTEGER,
                    media_type TEXT NOT NULL DEFAULT 'UNKNOWN',
                    tmdb_id TEXT DEFAULT '',
                    imdb_id TEXT DEFAULT '',
                    douban_id TEXT DEFAULT '',
                    tmdb_rating REAL,
                    tmdb_updated_at TEXT,
                    douban_rating REAL,
                    douban_status TEXT NOT NULL DEFAULT 'pending',
                    douban_updated_at TEXT,
                    active_source TEXT NOT NULL DEFAULT 'tmdb',
                    last_applied_rating REAL,
                    last_seen_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (emby_server, item_id)
                )
                """
            )
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_media_ratings_lib ON media_ratings (emby_server, library_name)"
            )
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_media_ratings_status ON media_ratings (douban_status, media_type)"
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS rating_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    emby_server TEXT NOT NULL DEFAULT '',
                    item_id TEXT NOT NULL DEFAULT '',
                    library_name TEXT NOT NULL DEFAULT '',
                    title TEXT NOT NULL DEFAULT '',
                    media_type TEXT NOT NULL DEFAULT 'UNKNOWN',
                    rating REAL,
                    rating_source TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'success',
                    description TEXT DEFAULT '',
                    error_message TEXT DEFAULT '',
                    timestamp TEXT NOT NULL
                )
                """
            )
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                self._conn.close()
                self._conn = None

    def get_item(self, emby_server: str, item_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            cur = self._conn.execute(
                "SELECT * FROM media_ratings WHERE emby_server = ? AND item_id = ?",
                (str(emby_server), str(item_id)),
            )
            row = cur.fetchone()
            return dict(row) if row is not None else None

    def upsert_scanned_item(
        self,
        *,
        emby_server: str,
        item_id: str,
        library_name: str,
        title: str,
        original_title: str = "",
        year: Optional[int] = None,
        media_type: str = "UNKNOWN",
        tmdb_id: str = "",
        imdb_id: str = "",
        current_rating: Optional[float] = None,
    ) -> Tuple[Dict[str, Any], bool]:
        """写入或更新扫描到的 Emby 条目；新条目自动备份当前正评分为 TMDB 原分。"""
        now = _now_iso()
        clean_rating: Optional[float] = None
        if current_rating is not None:
            try:
                val = round(float(current_rating), 1)
                if val > 0:
                    clean_rating = val
            except (TypeError, ValueError):
                clean_rating = None

        with self._lock:
            existing = self.get_item(emby_server, item_id)
            if existing is None:
                self._conn.execute(
                    """
                    INSERT INTO media_ratings (
                        emby_server, item_id, library_name, title, original_title,
                        year, media_type, tmdb_id, imdb_id, douban_id,
                        tmdb_rating, tmdb_updated_at, douban_rating, douban_status,
                        douban_updated_at, active_source, last_applied_rating,
                        last_seen_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, '', ?, ?, NULL, 'pending', NULL, 'tmdb', ?, ?, ?)
                    """,
                    (
                        str(emby_server),
                        str(item_id),
                        str(library_name or ""),
                        str(title or ""),
                        str(original_title or ""),
                        year,
                        str(media_type or "UNKNOWN"),
                        str(tmdb_id or ""),
                        str(imdb_id or ""),
                        clean_rating,
                        now if clean_rating is not None else None,
                        clean_rating,
                        now,
                        now,
                    ),
                )
                self._conn.commit()
                return self.get_item(emby_server, item_id) or {}, True

            # 已存在条目：保留双评分库，补充缺失的 tmdb_rating
            new_tmdb_rating = existing.get("tmdb_rating")
            new_tmdb_updated = existing.get("tmdb_updated_at")
            if (
                new_tmdb_rating is None
                and existing.get("active_source") == "tmdb"
                and clean_rating is not None
            ):
                new_tmdb_rating = clean_rating
                new_tmdb_updated = now

            self._conn.execute(
                """
                UPDATE media_ratings
                SET library_name = ?,
                    title = ?,
                    original_title = ?,
                    year = ?,
                    media_type = ?,
                    tmdb_id = ?,
                    imdb_id = ?,
                    tmdb_rating = ?,
                    tmdb_updated_at = ?,
                    last_seen_at = ?,
                    updated_at = ?
                WHERE emby_server = ? AND item_id = ?
                """,
                (
                    str(library_name or ""),
                    str(title or ""),
                    str(original_title or ""),
                    year,
                    str(media_type or "UNKNOWN"),
                    str(tmdb_id or ""),
                    str(imdb_id or ""),
                    new_tmdb_rating,
                    new_tmdb_updated,
                    now,
                    now,
                    str(emby_server),
                    str(item_id),
                ),
            )
            self._conn.commit()
            return self.get_item(emby_server, item_id) or {}, False

    def save_tmdb_rating(self, emby_server: str, item_id: str, rating: float) -> None:
        now = _now_iso()
        val = round(float(rating), 1)
        with self._lock:
            self._conn.execute(
                """
                UPDATE media_ratings
                SET tmdb_rating = ?, tmdb_updated_at = ?, updated_at = ?
                WHERE emby_server = ? AND item_id = ?
                """,
                (val, now, now, str(emby_server), str(item_id)),
            )
            self._conn.commit()

    def save_douban_result(
        self,
        emby_server: str,
        item_id: str,
        douban_rating: Optional[float],
        douban_id: Optional[str],
        status: str,
    ) -> None:
        now = _now_iso()
        clean_rating = round(float(douban_rating), 1) if (douban_rating and float(douban_rating) > 0) else None
        with self._lock:
            self._conn.execute(
                """
                UPDATE media_ratings
                SET douban_rating = ?, douban_id = COALESCE(NULLIF(?, ''), douban_id),
                    douban_status = ?, douban_updated_at = ?, updated_at = ?
                WHERE emby_server = ? AND item_id = ?
                """,
                (
                    clean_rating,
                    str(douban_id or ""),
                    str(status or "not_found"),
                    now,
                    now,
                    str(emby_server),
                    str(item_id),
                ),
            )
            self._conn.commit()

    def mark_applied(
        self,
        emby_server: str,
        item_id: str,
        active_source: str,
        applied_rating: Optional[float],
    ) -> None:
        now = _now_iso()
        with self._lock:
            self._conn.execute(
                """
                UPDATE media_ratings
                SET active_source = ?, last_applied_rating = ?, updated_at = ?
                WHERE emby_server = ? AND item_id = ?
                """,
                (
                    str(active_source),
                    round(float(applied_rating), 1) if applied_rating is not None else None,
                    now,
                    str(emby_server),
                    str(item_id),
                ),
            )
            self._conn.commit()

    def query_ratings(
        self,
        *,
        server: Optional[str] = None,
        library: str = "",
        search: str = "",
        media_type: str = "",
        douban_status: str = "",
        limit: int = 20,
        offset: int = 0,
    ) -> Tuple[List[Dict[str, Any]], int]:
        clauses: List[str] = []
        args: List[Any] = []
        if server:
            clauses.append("emby_server = ?")
            args.append(str(server))
        if library:
            clauses.append("library_name = ?")
            args.append(str(library))
        if media_type:
            clauses.append("media_type = ?")
            args.append(str(media_type).upper())
        if douban_status:
            clauses.append("douban_status = ?")
            args.append(str(douban_status))
        if search and search.strip():
            kw = f"%{search.strip()}%"
            clauses.append("(title LIKE ? OR original_title LIKE ? OR imdb_id LIKE ? OR douban_id LIKE ?)")
            args.extend([kw, kw, kw, kw])

        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        limit = min(max(int(limit or 20), 1), 100)
        offset = max(int(offset or 0), 0)

        with self._lock:
            total = self._conn.execute(
                f"SELECT COUNT(*) FROM media_ratings {where_sql}",
                args,
            ).fetchone()[0]
            rows = self._conn.execute(
                f"""
                SELECT * FROM media_ratings
                {where_sql}
                ORDER BY updated_at DESC, title ASC
                LIMIT ? OFFSET ?
                """,
                [*args, limit, offset],
            ).fetchall()
            return [dict(r) for r in rows], int(total)

    def get_stats(self, server: Optional[str] = None) -> Dict[str, Any]:
        clauses: List[str] = []
        args: List[Any] = []
        if server:
            clauses.append("emby_server = ?")
            args.append(str(server))
        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        with self._lock:
            row = self._conn.execute(
                f"""
                SELECT
                    COUNT(*) AS total,
                    SUM(CASE WHEN media_type = 'MOVIE' THEN 1 ELSE 0 END) AS movies,
                    SUM(CASE WHEN media_type = 'TV' THEN 1 ELSE 0 END) AS tvs,
                    SUM(CASE WHEN tmdb_rating IS NOT NULL AND tmdb_rating > 0 THEN 1 ELSE 0 END) AS tmdb_count,
                    SUM(CASE WHEN douban_rating IS NOT NULL AND douban_rating > 0 THEN 1 ELSE 0 END) AS douban_count,
                    SUM(CASE WHEN douban_status = 'pending' THEN 1 ELSE 0 END) AS douban_pending,
                    SUM(CASE WHEN douban_status = 'not_found' THEN 1 ELSE 0 END) AS douban_not_found,
                    SUM(CASE WHEN active_source = 'douban' THEN 1 ELSE 0 END) AS active_douban,
                    SUM(CASE WHEN active_source = 'tmdb' THEN 1 ELSE 0 END) AS active_tmdb
                FROM media_ratings
                {where_sql}
                """,
                args,
            ).fetchone()
            libs = [
                r[0]
                for r in self._conn.execute(
                    f"SELECT DISTINCT library_name FROM media_ratings {where_sql} ORDER BY library_name",
                    args,
                ).fetchall()
                if r[0]
            ]
        return {
            "total": int(row["total"] or 0),
            "movies": int(row["movies"] or 0),
            "tvs": int(row["tvs"] or 0),
            "tmdb_count": int(row["tmdb_count"] or 0),
            "douban_count": int(row["douban_count"] or 0),
            "douban_pending": int(row["douban_pending"] or 0),
            "douban_not_found": int(row["douban_not_found"] or 0),
            "active_douban": int(row["active_douban"] or 0),
            "active_tmdb": int(row["active_tmdb"] or 0),
            "libraries": libs,
        }

    def add_history(
        self,
        *,
        emby_server: str,
        item_id: str,
        library_name: str,
        title: str,
        media_type: str,
        rating: Optional[float],
        rating_source: str,
        status: str,
        description: str = "",
        error_message: str = "",
    ) -> None:
        now = _now_iso()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO rating_history (
                    emby_server, item_id, library_name, title, media_type,
                    rating, rating_source, status, description, error_message, timestamp
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(emby_server or ""),
                    str(item_id or ""),
                    str(library_name or ""),
                    str(title or ""),
                    str(media_type or "UNKNOWN"),
                    rating,
                    str(rating_source or ""),
                    str(status or "success"),
                    str(description or ""),
                    str(error_message or ""),
                    now,
                ),
            )
            # 最多保留最近 2000 条变更日志
            self._conn.execute(
                """
                DELETE FROM rating_history
                WHERE id NOT IN (
                    SELECT id FROM rating_history ORDER BY id DESC LIMIT 2000
                )
                """
            )
            self._conn.commit()

    def query_history(self, limit: int = 20, offset: int = 0) -> Tuple[List[Dict[str, Any]], int]:
        limit = min(max(int(limit or 20), 1), 100)
        offset = max(int(offset or 0), 0)
        with self._lock:
            total = self._conn.execute("SELECT COUNT(*) FROM rating_history").fetchone()[0]
            rows = self._conn.execute(
                """
                SELECT id, emby_server, item_id, library_name, library_name AS directory_alias,
                       title, media_type, rating, rating_source, status,
                       description, error_message, timestamp
                FROM rating_history
                ORDER BY id DESC
                LIMIT ? OFFSET ?
                """,
                (limit, offset),
            ).fetchall()
            return [dict(r) for r in rows], int(total)

    def clear_history(self) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM rating_history")
            self._conn.commit()
