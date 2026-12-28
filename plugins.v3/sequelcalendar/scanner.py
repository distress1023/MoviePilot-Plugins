"""Sequel discovery scanner: compares Emby libraries against TMDB collections (movies) and seasons (TV) with live logging."""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime
from typing import Any, Callable, Dict, List, Optional, Set

from app.log import logger

try:
    from app.modules.themoviedb import TmdbApi
    from app.schemas.types import MediaType
except ImportError:  # pragma: no cover
    TmdbApi = None
    MediaType = None

from .store import SequelStore, valid_day
from .feeds import Extensions, is_untitled_placeholder


def _parse_iso_date(s: str) -> Optional[date]:
    raw = str(s or "").strip()
    if len(raw) >= 10:
        try:
            return datetime.strptime(raw[:10], "%Y-%m-%d").date()
        except ValueError:
            return None
    return None


def _classify_bucket(release_date: str, today: date) -> str:
    dt = _parse_iso_date(release_date) if valid_day(release_date) else None
    if dt is None:
        return "tbd"
    return "upcoming" if dt > today else "released"


def _movie_cache_ttl(rec: Dict[str, Any], today: date) -> float:
    if int(rec.get("collection_id") or 0) > 0:
        return 3 * 86400.0
    dt = _parse_iso_date(rec.get("release_date") or "")
    if dt is not None and (today - dt).days > 5 * 365:
        return 30 * 86400.0
    return 7 * 86400.0


def _tv_cache_ttl(rec: Dict[str, Any]) -> float:
    status = str(rec.get("status") or "").strip().lower()
    if status in ("ended", "canceled", "cancelled"):
        return 30 * 86400.0
    return 24 * 3600.0


def build_active_subscribe_map(subscribes: List[Any]) -> Dict[str, int]:
    out: Dict[str, int] = {}
    for sub in subscribes or []:
        ms = str(getattr(sub, "media_source", None) or "").strip().lower()
        mid = str(getattr(sub, "media_id", None) or getattr(sub, "tmdbid", None) or "").strip()
        if not mid.isdigit():
            continue
        if ms and ms not in ("themoviedb", "tmdb"):
            continue
        tid = int(mid)
        sid = getattr(sub, "id", None)
        stype = str(getattr(sub, "type", "") or "").strip()
        season = getattr(sub, "season", None)
        if stype in ("电影", "movie", "Movie") and season is None:
            out[f"movie:{tid}"] = int(sid) if sid is not None else 0
        elif season is not None:
            try:
                out[f"tv:{tid}:s{int(season)}"] = int(sid) if sid is not None else 0
            except (TypeError, ValueError):
                pass
    return out


def build_owned_item_keys(movies: List[Dict[str, Any]], shows: List[Dict[str, Any]]) -> Set[str]:
    """Exact calendar keys confirmed owned by a complete Emby snapshot.

    Movies match by TMDB ID. Series match only explicitly held positive seasons;
    seasons for the same TMDB ID are unioned across directories. Never infer a
    season from titles, a maximum season number, or whole-show ownership.
    """
    keys: Set[str] = set()
    for movie in movies or []:
        try:
            tid = int(movie.get("tmdb_id") or 0)
        except (AttributeError, TypeError, ValueError):
            continue
        if tid > 0:
            keys.add(f"movie:{tid}")
    seasons_by_tid: Dict[int, Set[int]] = {}
    for show in shows or []:
        try:
            tid = int(show.get("tmdb_id") or 0)
        except (AttributeError, TypeError, ValueError):
            continue
        if tid <= 0:
            continue
        for raw in show.get("owned_seasons") or []:
            try:
                season = int(raw)
            except (TypeError, ValueError):
                continue
            if season > 0:
                seasons_by_tid.setdefault(tid, set()).add(season)
    for tid, seasons in seasons_by_tid.items():
        keys.update(f"tv:{tid}:s{season}" for season in seasons)
    return keys


class SequelScanner:
    def __init__(
        self,
        store: SequelStore,
        tmdb_api: Any = None,
        max_workers: int = 4,
    ):
        self.store = store
        self._tmdb_api = tmdb_api
        self.max_workers = max(1, min(8, int(max_workers or 4)))

    def _get_tmdb(self) -> Any:
        if self._tmdb_api is not None:
            return self._tmdb_api
        if TmdbApi is None:
            raise RuntimeError("MoviePilot TmdbApi 不可用")
        self._tmdb_api = TmdbApi()
        return self._tmdb_api

    def _log(self, msg: str, level: str = "INFO") -> None:
        self.store.append_log(msg, level=level)
        lvl = level.upper()
        if lvl == "ERROR":
            logger.error(f"[SequelCalendar] {msg}")
        elif lvl == "WARN":
            logger.warning(f"[SequelCalendar] {msg}")
        else:
            logger.info(f"[SequelCalendar] {msg}")

    def scan(
        self,
        movies: List[Dict[str, Any]],
        series_list: List[Dict[str, Any]],
        active_subscribe_map: Dict[str, int],
        *,
        extensions=None, owned=None, owned_keys: Optional[Set[str]] = None,
        preserve_flags: bool = False,
        only_newer_movies: bool = True,
        only_newer_seasons: bool = True,
        ignore_specials: bool = True,
        min_vote: float = 0.0,
        force_refresh_tmdb: bool = False,
        should_stop: Optional[Callable[[], bool]] = None,
        progress_cb: Optional[Callable[[Dict[str, Any]], None]] = None,
    ) -> Dict[str, Any]:
        started_at = time.time()
        today = date.today()
        tmdb = self._get_tmdb()

        def _stopped() -> bool:
            return bool(callable(should_stop) and should_stop())

        def _emit(stage: str, done: int, total: int, extra: Optional[Dict[str, Any]] = None) -> None:
            if callable(progress_cb):
                payload: Dict[str, Any] = {
                    "running": True,
                    "stage": stage,
                    "done": int(done),
                    "total": int(total),
                    "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                }
                if extra:
                    payload.update(extra)
                try:
                    progress_cb(payload)
                except Exception:
                    pass

        now_ts = time.time()
        movie_cache = self.store.get_movie_cache_map()
        tv_cache = self.store.get_tv_cache_map()
        legacy = self.store.missing_vote_families()

        movies_to_fetch: List[Dict[str, Any]] = []
        for m in movies:
            tid = int(m["tmdb_id"])
            cached = movie_cache.get(tid)
            if force_refresh_tmdb or not cached or (now_ts - float(cached.get("checked_at") or 0)) > _movie_cache_ttl(cached, today):
                movies_to_fetch.append(m)

        tv_to_fetch: List[Dict[str, Any]] = []
        for s in series_list:
            tid = int(s["tmdb_id"])
            cached = tv_cache.get(tid)
            if force_refresh_tmdb or not cached or (now_ts - float(cached.get("checked_at") or 0)) > _tv_cache_ttl(cached) or (
                f"tv:{tid}" in legacy and any("vote_count" not in s for s in cached.get("seasons", []))
            ):
                tv_to_fetch.append(s)

        total_steps = len(movies_to_fetch) + len(tv_to_fetch)
        done_steps = 0
        fetched_movies = 0
        fetched_tvs = 0
        fetched_collections = 0
        miss_count = 0
        aborted = False

        self._log(
            f"缓存命中：电影 {len(movies) - len(movies_to_fetch)}/{len(movies)}，剧集 {len(series_list) - len(tv_to_fetch)}/{len(series_list)}；"
            f"本次需查询 TMDB：剧集 {len(tv_to_fetch)} 部，电影 {len(movies_to_fetch)} 部"
        )
        _emit(
            "准备查询 TMDB 剧集与电影系列",
            0,
            max(1, total_steps),
            {"movies_total": len(movies), "tv_total": len(series_list), "to_fetch": total_steps},
        )

        # ---- Phase 1: TV series ----
        def _fetch_one_tv(s: Dict[str, Any]) -> Optional[Dict[str, Any]]:
            if _stopped():
                return None
            tid = int(s["tmdb_id"])
            info = tmdb.get_info(MediaType.TV if MediaType else None, tid)
            if not isinstance(info, dict) or not isinstance(info.get("seasons"), list):
                return {
                    "tmdb_id": tid,
                    "name": s.get("title") or "",
                    "original_name": s.get("original_title") or "",
                    "status": "",
                    "poster_path": "",
                    "vote_average": 0.0,
                    "seasons": [],
                    "checked_at": time.time(),
                    "_miss": True,
                }
            raw_seasons = info.get("seasons") or []
            clean_seasons: List[Dict[str, Any]] = []
            for se in raw_seasons:
                if not isinstance(se, dict):
                    continue
                snum = se.get("season_number")
                if snum is None:
                    continue
                clean_seasons.append(
                    {
                        "season_number": int(snum),
                        "name": str(se.get("name") or f"第 {snum} 季"),
                        "air_date": str(se.get("air_date") or ""),
                        "episode_count": int(se.get("episode_count") or 0),
                        "poster_path": str(se.get("poster_path") or ""),
                        "overview": str(se.get("overview") or ""),
                        "vote_count": int(info.get("vote_count") or 0),
                        "vote_average": float(se.get("vote_average") or 0.0),
                    }
                )
            return {
                "tmdb_id": tid,
                "name": str(info.get("name") or info.get("title") or s.get("title") or ""),
                "original_name": str(info.get("original_name") or s.get("original_title") or ""),
                "status": str(info.get("status") or ""),
                "poster_path": str(info.get("poster_path") or ""),
                "vote_average": float(info.get("vote_average") or 0.0),
                "seasons": clean_seasons,
                "checked_at": time.time(),
            }

        if tv_to_fetch and not _stopped():
            self._log(f"阶段 1/3：开始查询 {len(tv_to_fetch)} 部剧集/动画的 TMDB 最新季信息...")
            tv_done = 0
            pending = []
            with ThreadPoolExecutor(max_workers=self.max_workers, thread_name_prefix="seqcal_t") as pool:
                futs = [pool.submit(_fetch_one_tv, s) for s in tv_to_fetch]
                for fut in as_completed(futs):
                    if _stopped():
                        aborted = True
                        break
                    done_steps += 1
                    tv_done += 1
                    try:
                        rec = fut.result()
                        if rec:
                            if rec.pop("_miss", False):
                                miss_count += 1
                                # Keep stale data, never negative-cache a transient outage.
                                continue
                            pending.append(rec)
                            tv_cache[int(rec["tmdb_id"])] = rec
                            fetched_tvs += 1
                    except Exception:
                        miss_count += 1
                    if len(pending) >= 50:
                        self.store.upsert_tv_batch(pending)
                        pending.clear()
                    if tv_done % 100 == 0 or tv_done == len(tv_to_fetch):
                        self._log(f"剧集索引进度：{tv_done}/{len(tv_to_fetch)}（总进度 {done_steps}/{max(1, total_steps)}）")
                    if done_steps % 15 == 0 or tv_done == len(tv_to_fetch):
                        _emit(
                            f"索引剧集新季 {tv_done}/{len(tv_to_fetch)}",
                            done_steps,
                            max(1, total_steps),
                            {"movies_total": len(movies), "tv_total": len(series_list)},
                        )

            self.store.upsert_tv_batch(pending)

        def _collect_tv_sequels() -> Dict[str, Dict[str, Any]]:
            tv_found: Dict[str, Dict[str, Any]] = {}
            for s in series_list:
                tid = int(s["tmdb_id"])
                tc = tv_cache.get(tid)
                if not tc:
                    continue
                seasons = tc.get("seasons") or []
                if not seasons:
                    continue
                owned_raw: List[int] = list(s.get("owned_seasons") or [])
                owned_regular = [n for n in owned_raw if n > 0]
                owned_set = set(owned_raw)
                max_owned_season = max(owned_regular) if owned_regular else 0
                if owned_regular:
                    owned_desc = "、".join(f"S{n:02d}" for n in owned_regular[:4]) + ("等" if len(owned_regular) > 4 else "")
                else:
                    owned_desc = "在库"
                tv_status = str(tc.get("status") or "")
                tv_status_low = tv_status.lower()
                tv_name = str(tc.get("name") or s.get("title") or f"TMDB-{tid}")
                tv_vote = float(tc.get("vote_average") or 0.0)

                for se in seasons:
                    snum = int(se.get("season_number") or 0)
                    if ignore_specials and snum <= 0:
                        continue
                    if snum in owned_set:
                        continue
                    if only_newer_seasons and max_owned_season > 0 and snum <= max_owned_season:
                        continue
                    air_date = str(se.get("air_date") or "").strip()
                    ep_cnt = int(se.get("episode_count") or 0)
                    if not air_date and ep_cnt == 0 and tv_status_low in ("ended", "canceled", "cancelled"):
                        continue
                    bucket = _classify_bucket(air_date, today)
                    if bucket == "released" and 0 < tv_vote < min_vote:
                        continue
                    key = f"tv:{tid}:s{snum}"
                    season_poster = str(se.get("poster_path") or "") or str(tc.get("poster_path") or "")
                    se_vote = float(se.get("vote_average") or 0.0) or tv_vote
                    se_name = str(se.get("name") or f"第 {snum} 季")
                    tv_found[key] = {
                        "item_key": key,
                        "media_type": "tv",
                        "tmdb_id": tid,
                        "season_number": snum,
                        "title": tv_name,
                        "season_name": se_name,
                        "original_title": str(tc.get("original_name") or s.get("original_title") or ""),
                        "release_date": air_date,
                        "year": air_date[:4] if len(air_date) >= 4 else str(s.get("year") or ""),
                        "status": tv_status or ("即将开播" if bucket == "upcoming" else ("已开播" if bucket == "released" else "已续订")),
                        "poster_path": season_poster,
                        "vote_average": round(se_vote, 1),
                        "vote_count": int(se.get("vote_count") or 0),
                        "relation_label": "正统续集", "family_key": f"tv:{tid}", "family_name": tv_name,
                        "overview": str(se.get("overview") or "")[:240],
                        "episode_count": ep_cnt,
                        "collection_name": "",
                        "source_library": str(s.get("library") or ""),
                        "source_titles": f"已有《{s.get('title') or tv_name}》{owned_desc}",
                        "bucket": bucket,
                    }
            return tv_found

        tv_discovered = _collect_tv_sequels()
        early_new: List[Dict[str, Any]] = []
        if tv_discovered and not aborted:
            up_tv = sum(1 for x in tv_discovered.values() if x["bucket"] == "upcoming")
            rel_tv = sum(1 for x in tv_discovered.values() if x["bucket"] == "released")
            tbd_tv = sum(1 for x in tv_discovered.values() if x["bucket"] == "tbd")
            self._log(
                f"剧集新季比对完成：共发现 {len(tv_discovered)} 条（即将开播 {up_tv} / 已开播未入库 {rel_tv} / 待定档 {tbd_tv}），已先行写入日历"
            )
            if movies_to_fetch:
                early_new, _ = self.store.sync_sequel_items(
                    list(tv_discovered.values()),
                    active_subscribe_map=active_subscribe_map,
                    prune_missing=False,
                    preserve_flags=preserve_flags,
                )

        # ---- Phase 2: Movies ----
        def _fetch_one_movie(m: Dict[str, Any]) -> Optional[Dict[str, Any]]:
            if _stopped():
                return None
            tid = int(m["tmdb_id"])
            info = tmdb.get_info(MediaType.MOVIE if MediaType else None, tid)
            if not isinstance(info, dict) or "belongs_to_collection" not in info:
                return {
                    "tmdb_id": tid,
                    "collection_id": 0,
                    "collection_name": "",
                    "title": m.get("title") or "",
                    "release_date": m.get("premiere_date") or "",
                    "checked_at": time.time(),
                    "_miss": True,
                }
            col = info.get("belongs_to_collection") or {}
            cid = int(col.get("id") or 0) if isinstance(col, dict) else 0
            cname = str(col.get("name") or "") if isinstance(col, dict) else ""
            return {
                "tmdb_id": tid,
                "collection_id": cid,
                "collection_name": cname,
                "title": str(info.get("title") or m.get("title") or ""),
                "release_date": str(info.get("release_date") or m.get("premiere_date") or ""),
                "checked_at": time.time(),
            }

        if movies_to_fetch and not aborted and not _stopped():
            self._log(f"阶段 2/3：开始查询 {len(movies_to_fetch)} 部电影的 TMDB 系列归属...")
            m_done = 0
            pending = []
            with ThreadPoolExecutor(max_workers=self.max_workers, thread_name_prefix="seqcal_m") as pool:
                futs = [pool.submit(_fetch_one_movie, m) for m in movies_to_fetch]
                for fut in as_completed(futs):
                    if _stopped():
                        aborted = True
                        break
                    done_steps += 1
                    m_done += 1
                    try:
                        rec = fut.result()
                        if rec:
                            if rec.pop("_miss", False):
                                miss_count += 1
                                # Keep stale data, never negative-cache a transient outage.
                                continue
                            pending.append(rec)
                            movie_cache[int(rec["tmdb_id"])] = rec
                            fetched_movies += 1
                    except Exception:
                        miss_count += 1
                    if len(pending) >= 50:
                        self.store.upsert_movie_batch(pending)
                        pending.clear()
                    if m_done % 250 == 0 or m_done == len(movies_to_fetch):
                        self._log(f"电影索引进度：{m_done}/{len(movies_to_fetch)}（总进度 {done_steps}/{max(1, total_steps)}）")
                    if done_steps % 25 == 0 or m_done == len(movies_to_fetch):
                        _emit(
                            f"索引电影系列 {m_done}/{len(movies_to_fetch)}",
                            done_steps,
                            max(1, total_steps),
                            {"movies_total": len(movies), "tv_total": len(series_list)},
                        )

            self.store.upsert_movie_batch(pending)

        # ---- Phase 3: Collections ----
        owned_movie_ids: Set[int] = {int(m["tmdb_id"]) for m in movies}
        col_owned_movies: Dict[int, List[Dict[str, Any]]] = {}
        col_names: Dict[int, str] = {}

        for m in movies:
            tid = int(m["tmdb_id"])
            mc = movie_cache.get(tid)
            if not mc:
                continue
            cid = int(mc.get("collection_id") or 0)
            if cid <= 0:
                continue
            col_names[cid] = mc.get("collection_name") or col_names.get(cid, "")
            entry = dict(m)
            entry["release_date"] = mc.get("release_date") or m.get("premiere_date") or ""
            col_owned_movies.setdefault(cid, []).append(entry)

        discovered: Dict[str, Dict[str, Any]] = {}
        owned_movie_ids.update(n for kind, n in (owned or ()) if kind == "movie")
        col_ids = list(col_owned_movies.keys())

        if col_ids and not aborted and not _stopped():
            self._log(f"阶段 3/3：命中 {len(col_ids)} 个电影系列，开始拉取系列续集清单...")
            _emit(
                f"比对 {len(col_ids)} 个电影系列续集",
                total_steps,
                max(1, total_steps),
                {"collections_total": len(col_ids)},
            )

        collection_cache = (self.store.get_collection_cache_map(col_ids)
                            if col_ids and not aborted else {})
        pending_cols = []
        for idx_c, cid in enumerate(col_ids, 1):
            if _stopped():
                aborted = True
                break
            cached_col = collection_cache.get(cid)
            parts: List[Dict[str, Any]] = []
            stale_votes = f"collection:{cid}" in legacy and cached_col and any(
                "vote_count" not in p for p in cached_col["parts"])
            if not force_refresh_tmdb and not stale_votes and cached_col and (now_ts - float(cached_col.get("checked_at") or 0)) <= 24 * 3600:
                parts = cached_col.get("parts") or []
                col_name = cached_col.get("name") or col_names.get(cid, "")
            else:
                try:
                    raw_parts = tmdb.get_collection(cid) or []
                except Exception:
                    raw_parts = []
                parts = []
                if not raw_parts:
                    parts = (cached_col or {}).get("parts") or []
                    miss_count += 1
                for p in raw_parts:
                    if not isinstance(p, dict) or not p.get("id"):
                        continue
                    parts.append(
                        {
                            "id": int(p["id"]),
                            "title": str(p.get("title") or p.get("name") or ""),
                            "original_title": str(p.get("original_title") or ""),
                            "release_date": str(p.get("release_date") or ""),
                            "poster_path": str(p.get("poster_path") or ""),
                            "vote_count": int(p.get("vote_count") or 0),
                            "vote_average": float(p.get("vote_average") or 0.0),
                            "overview": str(p.get("overview") or ""),
                        }
                    )
                col_name = col_names.get(cid, "")
                if raw_parts:
                    pending_cols.append((cid, col_name, parts))
                if len(pending_cols) >= 25:
                    self.store.upsert_collection_batch(pending_cols)
                    pending_cols.clear()
                fetched_collections += 1
            if idx_c % 100 == 0:
                self._log(f"电影系列比对进度：{idx_c}/{len(col_ids)}")

            owned_in_col = col_owned_movies[cid]
            owned_dates = [_parse_iso_date(x.get("release_date") or "") for x in owned_in_col]
            valid_owned_dates = [d for d in owned_dates if d is not None]
            max_owned_date = max(valid_owned_dates) if valid_owned_dates else None

            owned_sorted = sorted(owned_in_col, key=lambda x: x.get("release_date") or "", reverse=True)
            primary_lib = owned_sorted[0].get("library") or ""
            src_names = [
                f"《{x['title']}》" for x in owned_sorted[:2]
            ]
            src_label = "、".join(src_names) + (f"等{len(owned_sorted)}部" if len(owned_sorted) > 2 else "")

            for part in parts:
                pid = int(part["id"])
                if pid in owned_movie_ids:
                    continue
                rdate = "" if is_untitled_placeholder(part.get("title") or "") else str(part.get("release_date") or "").strip()
                rdt = _parse_iso_date(rdate)
                if only_newer_movies and max_owned_date is not None and rdt is not None:
                    if rdt <= max_owned_date:
                        continue
                vote = float(part.get("vote_average") or 0.0)
                if rdt and rdt <= today and 0 < vote < min_vote:
                    continue
                bucket = _classify_bucket(rdate, today)
                key = f"movie:{pid}"
                discovered[key] = {
                    "item_key": key,
                    "media_type": "movie",
                    "tmdb_id": pid,
                    "season_number": 0,
                    "title": str(part.get("title") or "").strip() or f"TMDB-{pid}",
                    "season_name": "",
                    "original_title": str(part.get("original_title") or ""),
                    "release_date": rdate,
                    "year": rdate[:4] if len(rdate) >= 4 else "",
                    "status": "即将上映" if bucket == "upcoming" else ("已上映" if bucket == "released" else "已立项"),
                    "poster_path": str(part.get("poster_path") or ""),
                    "vote_average": round(vote, 1),
                    "vote_count": int(part.get("vote_count") or 0),
                    "relation_label": "正统续集", "family_key": f"collection:{cid}",
                    "family_name": col_name or owned_sorted[0]["title"],
                    "overview": str(part.get("overview") or "")[:240],
                    "episode_count": 0,
                    "collection_name": col_name,
                    "source_library": primary_lib,
                    "source_titles": f"已有 {src_label}",
                    "bucket": bucket,
                }

        self.store.upsert_collection_batch(pending_cols)
        movie_found_cnt = len(discovered)
        discovered.update(tv_discovered)

        aborted = aborted or _stopped()
        confirmed_owned = None if aborted or owned_keys is None else {str(k) for k in owned_keys if k}
        if miss_count and not aborted:
            self._log(f"TMDB 有 {miss_count} 次读取不完整，保留上轮未命中条目", level="WARN")
        sync_stats: Dict[str, Any] = {}
        newly_discovered, total_active = self.store.sync_sequel_items(
            list(discovered.values()),
            active_subscribe_map=active_subscribe_map,
            prune_missing=not aborted and not miss_count,
            preserve_flags=preserve_flags,
            owned_keys=confirmed_owned,
            stats=sync_stats,
        )
        owned_removed = int(sync_stats.get("owned_removed") or 0)
        owned_changed = int(sync_stats.get("owned_changed") or 0)
        if aborted:
            if owned_keys is not None:
                self._log("扫描已中止，未按 Emby 快照撤下待补齐条目", level="WARN")
        elif confirmed_owned is not None:
            self._log(f"待补齐核对：Emby 确认已入库撤下 {owned_removed} 条，TMDB 缺失 {miss_count} 条")
            if owned_changed:
                self._log(f"入库状态更新：{owned_changed} 条条目的 Emby 入库标记已更新")
        if early_new:
            seen_new = {x["item_key"] for x in newly_discovered}
            for x in early_new:
                key = str(x["item_key"])
                if key not in seen_new and (confirmed_owned is None or key not in confirmed_owned):
                    newly_discovered.append(x)

        if not aborted and extensions is not None:
            self._log(f"正统续集已落盘 {total_active} 条，开始扩展扫描")
            try:
                extras = Extensions(self.store, tmdb, extensions, self._log, _emit, _stopped, today)
                newly_discovered.extend(
                    extras.run(movies, series_list, owned, active_subscribe_map, owned_keys=confirmed_owned)
                )
            except Exception as exc:
                self._log(f"扩展扫描跳过（{type(exc).__name__}），保留正统续集", level="WARN")
            aborted = _stopped()
        elapsed = round(time.time() - started_at, 1)
        if aborted:
            self._log(f"扫描已提前停止（已用时 {elapsed}s），当前已保留 {total_active} 条续集记录", level="WARN")
        else:
            self._log(
                f"全部扫描完成（用时 {elapsed}s）：电影续集 {movie_found_cnt} 部 + 剧集新季 {len(tv_discovered)} 部 = "
                f"正统 {total_active} 条（含衍生共新增 {len(newly_discovered)} 条，TMDB 缺失/跳过 {miss_count} 条，"
                f"确认已入库撤下 {owned_removed} 条）",
                level="SUCCESS",
            )

        return {
            "aborted": aborted,
            "movies_scanned": len(movies),
            "series_scanned": len(series_list),
            "collections_matched": len(col_ids),
            "owned_removed": owned_removed,
            "owned_status_changed": owned_changed,
            "tmdb_misses": miss_count,
            "tmdb_fetched_movies": fetched_movies,
            "tmdb_fetched_tv": fetched_tvs,
            "tmdb_fetched_collections": fetched_collections,
            "movie_sequels": movie_found_cnt,
            "tv_sequels": len(tv_discovered),
            "sequels_total": total_active,
            "newly_discovered": len(newly_discovered),
            "new_items": newly_discovered,
            "elapsed_sec": elapsed,
            "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
