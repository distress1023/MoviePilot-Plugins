"""MoviePilot v3 Plugin: SequelCalendar (续集日历) — Vue 3 Federation Poster Calendar with manual click-to-subscribe and live run logs."""
from __future__ import annotations

import math
import threading
import time
import urllib.parse
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from apscheduler.triggers.cron import CronTrigger
from fastapi import Body, Query

from app.chain.subscribe import SubscribeChain
from app.db.subscribe_oper import SubscribeOper
from app.log import logger
from app.plugins import _PluginBase
from app.schemas.types import MediaSource, MediaType, NotificationType

from .emby_reader import DEFAULT_TRACKED_LIBRARIES, EmbyLibraryReader
from .scanner import SequelScanner, build_active_subscribe_map, build_owned_item_keys
from .store import SequelStore, valid_day
from .subscriptions import (
    group_subscription_records,
    movie_progress,
    normalize_subscription,
    normalize_subscriptions,
    tv_progress,
)
from .feeds import settings, RECENT_GATES
from .cinema import Cinema, rebuild_shelves


def _proxy_poster(poster_path: str) -> str:
    p = str(poster_path or "").strip()
    if not p:
        return ""
    if p.startswith(("http://", "https://")):
        raw = p
    else:
        raw = f"https://image.tmdb.org/t/p/w342{p if p.startswith('/') else '/' + p}"
    return f"/api/v1/system/img/1?imgurl={urllib.parse.quote(raw, safe='')}&cache=true"


class SequelCalendar(_PluginBase):
    plugin_name = "续集日历"
    plugin_desc = "追踪 Emby 续集与衍生宇宙，浏览七日排期与系列入库进度。仅手动点击订阅。"
    plugin_icon = "mdi-calendar-star"
    plugin_version = "1.8.0"
    plugin_author = "distress1023"
    author_url = "https://github.com/distress1023/MoviePilot-Plugins"
    plugin_config_prefix = "sequelcalendar_"
    plugin_order = 18
    auth_level = 1

    def __init__(self):
        super().__init__()
        self._extras = settings({})
        self._enabled: bool = False
        self._cron: str = "30 4 * * *"
        self._libraries: List[str] = list(DEFAULT_TRACKED_LIBRARIES)
        self._only_newer_movies: bool = True
        self._only_newer_seasons: bool = True
        self._ignore_specials: bool = True
        self._notify_new: bool = True
        self._min_vote: float = 0.0
        self._max_workers: int = 4
        self._emby_server: str = ""
        self._store: Optional[SequelStore] = None
        self._cinema = Cinema()
        self._scan_lock = threading.Lock()
        self._lifecycle = threading.RLock()
        self._sub_lock = threading.Lock()
        self._lib_lock = threading.Lock()
        self._library_cache = (None, 0.0, [])
        self._stop_event = threading.Event()
        self._progress: Dict[str, Any] = {"running": False}
        self._last_sub_sync_ts: float = 0.0
        self._fetched_subscribe_records: Optional[List[Any]] = None
        self._last_subscription_stats: Optional[Dict[str, Any]] = None

    def _ensure_store(self) -> SequelStore:
        if self._store is None:
            data_dir = Path(self.get_data_path())
            self._store = SequelStore(data_dir / "sequel_calendar.db")
        return self._store

    def _log(self, msg: str, level: str = "INFO") -> None:
        store = self._ensure_store()
        store.append_log(msg, level=level)
        lvl = level.upper()
        if lvl == "ERROR":
            logger.error(f"[SequelCalendar] {msg}")
        elif lvl == "WARN":
            logger.warning(f"[SequelCalendar] {msg}")
        else:
            logger.info(f"[SequelCalendar] {msg}")

    def _seed_initial_log_if_empty(self) -> None:
        """If upgraded from an earlier version that already scanned, seed one concise summary line so Logs tab isn't blank."""
        store = self._ensure_store()
        if store.list_logs(limit=1):
            return
        last_summary = store.get_meta_json("last_summary", None)
        if isinstance(last_summary, dict) and last_summary.get("finished_at"):
            store.append_log(
                f"历史同步记录：追踪 {last_summary.get('movies_scanned', 0)} 部电影 / "
                f"{last_summary.get('series_scanned', 0)} 部剧集，"
                f"当前共收录 {last_summary.get('sequels_total', 0)} 条续集/新季（用时 {last_summary.get('elapsed_sec', 0)}s）",
                level="SUCCESS",
                ts=str(last_summary.get("finished_at")),
            )

    def init_plugin(self, config: Optional[dict] = None) -> None:
        self._ensure_store()
        if config is None:
            config = {}
        self._extras = settings(config)
        self._enabled = bool(config.get("enabled", False))
        self._cron = str(config.get("cron") or "30 4 * * *").strip()
        raw_libs = config.get("libraries")
        if isinstance(raw_libs, list) and raw_libs:
            self._libraries = [str(x).strip() for x in raw_libs if str(x).strip()]
        else:
            self._libraries = list(DEFAULT_TRACKED_LIBRARIES)
        self._only_newer_movies = bool(config.get("only_newer_movies", True))
        self._only_newer_seasons = bool(config.get("only_newer_seasons", True))
        self._ignore_specials = bool(config.get("ignore_specials", True))
        self._notify_new = bool(config.get("notify_new", True))
        try:
            self._min_vote = max(0.0, min(10.0, float(config.get("min_vote") or 0.0)))
        except (TypeError, ValueError):
            self._min_vote = 0.0
        try:
            self._max_workers = max(1, min(8, int(config.get("max_workers") or 4)))
        except (TypeError, ValueError):
            self._max_workers = 4
        self._emby_server = str(config.get("emby_server") or "").strip()
        self._seed_initial_log_if_empty()

        run_once = bool(config.get("run_once", False))
        if run_once:
            updated = dict(config)
            updated["run_once"] = False
            self.update_config(updated)
            if self._enabled:
                self.start_scan_async(force_refresh_tmdb=False)

        logger.info(
            f"[SequelCalendar] v{self.plugin_version} 初始化完成 | enabled={self._enabled} | libraries={self._libraries}"
        )

    def get_state(self) -> bool:
        return self._enabled

    def stop_service(self) -> None:
        with self._lifecycle:
            self._stop_event.set()

    def get_service(self) -> List[Dict[str, Any]]:
        if not self._enabled or not self._cron:
            return []
        try:
            trigger = CronTrigger.from_crontab(self._cron)
        except Exception:
            trigger = CronTrigger.from_crontab("30 4 * * *")
        return [
            {
                "id": "SequelCalendarScan",
                "name": "续集日历定时同步扫描",
                "trigger": trigger,
                "func": self.run_scan_sync,
                "kwargs": {"force_refresh_tmdb": False, "send_notify": True},
            }
        ]

    @staticmethod
    def get_command() -> List[Dict[str, Any]]:
        return []

    @staticmethod
    def get_render_mode() -> Tuple[str, Optional[str]]:
        return "vue", "dist/assets"

    def get_form(self) -> Tuple[Optional[List[dict]], Dict[str, Any]]:
        return None, self._current_config_dict()

    def get_page(self) -> Optional[List[dict]]:
        return None

    def get_api(self) -> List[Dict[str, Any]]:
        return [
            {
                "path": "/config",
                "endpoint": self.get_config_api,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "获取续集日历配置与可用 Emby 栏目",
            },
            {
                "path": "/config",
                "endpoint": self.set_config_api,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "保存续集日历配置",
            },
            {"path": "/snapshot", "endpoint": self.get_snapshot_api, "methods": ["GET"],
             "auth": "bear", "summary": "精简日历与版本号"},
            {"path": "/detail", "endpoint": self.get_detail_api, "methods": ["GET"],
             "auth": "bear", "summary": "按需读取简介与系列"},
            {"path": "/cinema", "endpoint": self.get_cinema_api, "methods": ["GET"],
             "auth": "bear", "summary": "按需读取剧照与演职员"},
            {"path": "/progress", "endpoint": self.get_progress_api, "methods": ["GET"],
             "auth": "bear", "summary": "扫描进度和日历版本号"},
            {"path": "/libraries", "endpoint": self.get_libraries_api, "methods": ["GET"],
             "auth": "bear", "summary": "后台刷新 Emby 栏目"},
            {
                "path": "/items",
                "endpoint": self.get_items_api,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "分页或全量查询续集日历条目与三维联动统计",
            },
            {
                "path": "/logs",
                "endpoint": self.get_logs_api,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "读取实时运行日志",
            },
            {
                "path": "/logs/clear",
                "endpoint": self.clear_logs_api,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "清空插件运行日志",
            },
            {
                "path": "/subscribe",
                "endpoint": self.subscribe_api,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "手动点击加入 MoviePilot 订阅",
            },
            {
                "path": "/family", "endpoint": self.family_api,
                "methods": ["POST"], "auth": "bear", "summary": "忽略或恢复系列与宇宙",
            },
            {
                "path": "/ignore",
                "endpoint": self.ignore_api,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "忽略或恢复单条续集",
            },
            {
                "path": "/scan",
                "endpoint": self.scan_api,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "启动后台 Emby 续集扫描",
            },
            {
                "path": "/stop",
                "endpoint": self.stop_scan_api,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "停止当前后台扫描",
            },
            {
                "path": "/sync_subscribes",
                "endpoint": self.sync_subscribes_api,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "同步 MoviePilot 现有订阅状态",
            },
            {
                "path": "/status",
                "endpoint": self.get_status_api,
                "methods": ["GET"],
                "auth": "apikey",
                "summary": "读取续集日历状态汇总",
            },
        ]

    # ------------------------------------------------------------------
    # Config APIs
    # ------------------------------------------------------------------
    def _current_config_dict(self) -> Dict[str, Any]:
        return {
            **self._extras,
            "enabled": self._enabled,
            "run_once": False,
            "notify_new": self._notify_new,
            "libraries": list(self._libraries or DEFAULT_TRACKED_LIBRARIES),
            "only_newer_movies": self._only_newer_movies,
            "only_newer_seasons": self._only_newer_seasons,
            "ignore_specials": self._ignore_specials,
            "cron": self._cron,
            "min_vote": self._min_vote,
            "max_workers": self._max_workers,
            "emby_server": self._emby_server,
        }

    def _available_emby_libraries(self) -> List[str]:
        seen: List[str] = list(DEFAULT_TRACKED_LIBRARIES)
        for x in self._libraries:
            if x not in seen:
                seen.append(x)
        try:
            reader = EmbyLibraryReader.from_moviepilot(self._emby_server)
            if reader:
                for lib in reader.list_libraries():
                    name = lib.get("name") or ""
                    if name and name not in seen:
                        seen.append(name)
        except Exception:
            pass
        return seen

    def _cached_libraries(self):
        server, _, names = self._library_cache
        cached = names if server == self._emby_server else []
        return list(dict.fromkeys([*DEFAULT_TRACKED_LIBRARIES, *self._libraries, *cached]))

    def get_libraries_api(self) -> Dict[str, Any]:
        # Loaded separately, so Emby latency cannot block settings or replace edited form fields.
        with self._lib_lock:
            server, until, _ = self._library_cache
            if server != self._emby_server or time.monotonic() >= until:
                server = self._emby_server
                names = self._available_emby_libraries()
                if server == self._emby_server:
                    self._library_cache = (server, time.monotonic() + 300, names)
            return {"success": True, "data": {"available_libraries": self._cached_libraries()}}

    def get_config_api(self) -> Dict[str, Any]:
        return {
            "success": True,
            "data": {
                "config": self._current_config_dict(),
                "available_libraries": self._cached_libraries(),
                "default_libraries": list(DEFAULT_TRACKED_LIBRARIES),
                "version": self.plugin_version,
            },
        }

    def set_config_api(self, payload: dict = Body(default={})) -> Dict[str, Any]:
        if not isinstance(payload, dict):
            return {"success": False, "message": "配置参数无效"}
        with self._lifecycle:
            if self._scan_lock.locked():
                return {"success": False, "message": "正在扫描，请结束后再保存设置"}
            return self._save_config(payload)

    def _save_config(self, payload):
        cfg = self._current_config_dict()
        previous = cfg.copy()
        switches = [k for k, v in cfg.items() if isinstance(v, bool) and k != "run_once"]
        for k in switches + ["run_now", "force_refresh"]:
            if k in payload and type(payload[k]) is not bool:
                return {"success": False, "message": "开关值无效，请刷新设置"}
        cfg.update({k: payload[k] for k in switches if k in payload})
        limits = {"future_days": (1, 365), "movie_past_days": (14, 365), "tv_past_days": (14, 365),
                  "per_library": (1, 100), "min_vote": (0, 10), "max_workers": (1, 8)}
        for k, (lo, hi) in limits.items():
            if k not in payload:
                continue
            try:
                value = float(payload[k])
                if (isinstance(payload[k], bool) or not math.isfinite(value) or not lo <= value <= hi
                        or (k != "min_vote" and not value.is_integer())):
                    raise ValueError
                cfg[k] = value if k == "min_vote" else int(value)
            except (TypeError, ValueError, OverflowError):
                return {"success": False, "message": f"请检查输入范围（{lo}–{hi}）"}
        if "libraries" in payload:
            libs = payload["libraries"]
            if not isinstance(libs, list) or not libs or not all(isinstance(x, str) and x.strip() for x in libs):
                return {"success": False, "message": "至少选择一个有效的媒体库"}
            cfg["libraries"] = list(dict.fromkeys(x.strip() for x in libs))
        if "cron" in payload:
            try:
                cfg["cron"] = str(payload["cron"]).strip()
                CronTrigger.from_crontab(cfg["cron"])
            except (ValueError, TypeError):
                return {"success": False, "message": "请填写有效的五段式 Cron 表达式"}
        if "emby_server" in payload:
            cfg["emby_server"] = str(payload.get("emby_server") or "").strip()

        cfg.update(settings(cfg))
        run_now = bool(payload.get("run_now", False))
        force_refresh = bool(payload.get("force_refresh", False))
        self.update_config(cfg)
        self.init_plugin(cfg)
        self._log(
            f"配置已保存（监控 {len(self._libraries)} 个 Emby 栏目，电影仅追续集={'开' if self._only_newer_movies else '关'}，剧集仅追新季={'开' if self._only_newer_seasons else '关'}）"
        )
        scan_rules = ("only_newer_movies", "only_newer_seasons", "ignore_specials", "min_vote", "libraries",
                      "movie_past_days", "tv_past_days", "future_days", "per_library")
        changed = any(previous.get(k) != cfg.get(k) for k in scan_rules)
        started = (run_now or (changed and self._enabled)) and self.start_scan_async(force_refresh_tmdb=force_refresh)
        return {"success": True, "started": started, "message": "配置已保存，正在刷新日历" if started else "配置已保存", "data": self._current_config_dict()}

    # ------------------------------------------------------------------
    # Data & Action APIs
    # ------------------------------------------------------------------
    def _fetch_live_subscribes(self):
        try:
            subs = SubscribeOper().list()
            if subs is None:
                return None
            return list(subs)
        except Exception as exc:
            logger.debug(f"[SequelCalendar] 读取 MP 订阅列表失败: {type(exc).__name__}")
            return None

    def _live_subscribe_map(self) -> Optional[Dict[str, int]]:
        subs = self._fetch_live_subscribes()
        if subs is None:
            self._fetched_subscribe_records = None
            return None
        self._fetched_subscribe_records = subs
        return build_active_subscribe_map(subs)

    def _sync_flags(self):
        # The caller holds _sub_lock. None means unavailable, {} means definitely empty.
        self._last_sub_sync_ts = time.time()
        self._fetched_subscribe_records = None
        self._last_subscription_stats = None
        live = self._live_subscribe_map()
        store = self._ensure_store()
        if live is None:
            store.mark_subscription_sync_error("无法读取 MoviePilot 订阅列表，保留上次可信结果")
            return None, 0
        raw_subs = getattr(self, "_fetched_subscribe_records", None)
        if raw_subs is not None:
            records = normalize_subscriptions(raw_subs)
            valid_ids = set()
            incomplete = False
            for sub in raw_subs:
                rec = normalize_subscription(sub)
                if rec is None:
                    incomplete = True
                    break
                valid_ids.add(rec["sub_id"])
            if incomplete or valid_ids != {r["sub_id"] for r in records}:
                store.mark_subscription_sync_error("MoviePilot 订阅列表读取不完整，保留上次可信结果")
                return None, 0
            stats = store.sync_subscriptions(records)
            self._last_subscription_stats = stats
            return live, int(stats.get("flags_changed") or 0)
        # Compatibility path for callers/tests overriding _live_subscribe_map directly.
        return live, store.refresh_subscribe_flags(live)

    @staticmethod
    def _flatten_subscription_records(groups: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
        records: List[Dict[str, Any]] = []
        for card in (groups or {}).values():
            records.extend(card.get("records") or [])
        records.sort(key=lambda r: int(r.get("sub_id") or 0))
        return records

    def _refresh_subscription_progress_locked(
        self,
        records: List[Dict[str, Any]],
        reader: Any = None,
        snapshot: Any = None,
    ) -> Dict[str, Any]:
        """Refresh Emby progress for exact tracked subscriptions; never overwrite with failures."""
        exact_records = [r for r in (records or []) if int(r.get("exact") or 0) and r.get("item_key")]
        groups = {
            key: rows for key, rows in group_subscription_records(exact_records).items()
            if rows
        }
        if not groups:
            return {"updated": 0, "checked": 0}
        store = self._ensure_store()
        stop = getattr(self, "_stop_event", None)
        def _stopped() -> bool:
            return bool(stop is not None and stop.is_set())
        if _stopped():
            return {"updated": 0, "checked": 0, "aborted": True}
        tmdb_cache = store.get_tv_cache_map()

        def tmdb_total(tmdb_id: int, season: int) -> int:
            rec = tmdb_cache.get(int(tmdb_id)) or {}
            for item in rec.get("seasons") or []:
                try:
                    if int(item.get("season_number") or 0) == int(season):
                        count = int(item.get("episode_count") or 0)
                        return count if count > 0 else 0
                except (TypeError, ValueError):
                    continue
            return 0

        if reader is None and snapshot is None:
            try:
                reader = EmbyLibraryReader.from_moviepilot(getattr(self, "_emby_server", ""))
            except Exception:
                reader = None
            if reader is None:
                return {"updated": 0, "checked": 0, "skipped": True}

        updates: Dict[str, Dict[str, Any]] = {}
        if snapshot is not None:
            all_movies, all_shows, _matched = snapshot
            movies_by_tmdb = {int(m["tmdb_id"]): m for m in (all_movies or []) if m.get("tmdb_id")}
            shows_by_tmdb = {int(s["tmdb_id"]): s for s in (all_shows or []) if s.get("tmdb_id")}
            for key, rows in groups.items():
                if _stopped():
                    return {"updated": 0, "checked": 0, "aborted": True}
                rec = rows[0]
                mt = str(rec.get("media_type") or "")
                tid = int(rec.get("tmdb_id") or 0)
                if mt == "movie":
                    updates[key] = movie_progress(tid in movies_by_tmdb)
                elif mt == "tv" and tid > 0 and int(rec.get("season_number") or 0) > 0 and reader is not None:
                    season = int(rec.get("season_number") or 0)
                    show = shows_by_tmdb.get(tid)
                    if not show or not show.get("emby_id"):
                        episodes = []
                    else:
                        try:
                            episodes = reader.fetch_series_season_episodes(str(show["emby_id"]), season)
                        except Exception:
                            episodes = None
                    if episodes is None:
                        continue
                    updates[key] = tv_progress(episodes, season, rows, tmdb_total(tid, season))
        else:
            targets: List[Tuple[str, int]] = []
            for rows in groups.values():
                rec = rows[0]
                mt = str(rec.get("media_type") or "")
                tid = int(rec.get("tmdb_id") or 0)
                if mt in ("movie", "tv") and tid > 0 and (mt, tid) not in targets:
                    targets.append((mt, tid))
            library_names = list(dict.fromkeys([*DEFAULT_TRACKED_LIBRARIES, *getattr(self, "_libraries", [])]))
            try:
                lookup = reader.lookup_tmdb_items(targets, library_names=library_names)
            except Exception:
                lookup = None
            if lookup is None:
                return {"updated": 0, "checked": 0, "failed": True}
            for key, rows in groups.items():
                if _stopped():
                    return {"updated": 0, "checked": 0, "aborted": True}
                rec = rows[0]
                mt = str(rec.get("media_type") or "")
                tid = int(rec.get("tmdb_id") or 0)
                season = int(rec.get("season_number") or 0)
                if (mt, tid) not in lookup:
                    continue
                matches = lookup.get((mt, tid)) or []
                if mt == "movie":
                    updates[key] = movie_progress(bool(matches))
                elif mt == "tv" and season > 0:
                    episodes: List[Dict[str, Any]] = []
                    failed = False
                    for item in matches:
                        sid = str(item.get("Id") or "").strip()
                        if not sid:
                            continue
                        try:
                            chunk = reader.fetch_series_season_episodes(sid, season)
                        except Exception:
                            chunk = None
                        if chunk is None:
                            failed = True
                            break
                        episodes.extend(chunk)
                    if failed:
                        continue
                    updates[key] = tv_progress(episodes, season, rows, tmdb_total(tid, season))
        if _stopped():
            return {"updated": 0, "checked": 0, "aborted": True}
        if not updates:
            return {"updated": 0, "checked": len(groups)}
        changed = store.upsert_subscription_progress(updates)
        return {"updated": changed, "checked": len(updates)}

    def _sync_subscriptions_locked(
        self,
        refresh_progress: bool = True,
        force_progress: bool = False,
        reader: Any = None,
        snapshot: Any = None,
    ):
        self._last_subscription_stats = None
        live, changed = self._sync_flags()
        if live is None:
            return None, changed, {}
        store = self._ensure_store()
        stats = getattr(self, "_last_subscription_stats", None)
        progress_stats: Dict[str, Any] = {}
        if refresh_progress:
            groups = store.subscription_groups()
            records = self._flatten_subscription_records(groups)
            exact_keys = [k for k, card in groups.items() if int(card.get("exact") or 0)]
            changed_subs = bool(stats and (stats.get("cache_changed") or stats.get("added") or stats.get("removed")))
            missing = store.subscription_progress_missing(exact_keys)
            need = bool(force_progress or reader is not None or snapshot is not None or changed_subs or missing)
            if need and records:
                progress_stats = self._refresh_subscription_progress_locked(records, reader=reader, snapshot=snapshot)
        return live, changed, progress_stats

    def _auto_sync_subscribes_throttled(self, interval_sec: float = 20.0) -> None:
        if time.time() - self._last_sub_sync_ts < interval_sec:
            return
        if not self._sub_lock.acquire(blocking=False):
            return
        if time.time() - self._last_sub_sync_ts < interval_sec:
            self._sub_lock.release()
            return

        def refresh():
            try:
                self._sync_subscriptions_locked(refresh_progress=True)
            except Exception as exc:
                logger.warning(f"[SequelCalendar] 订阅同步失败，保留原状态 ({type(exc).__name__})")
            finally:
                self._sub_lock.release()

        try:
            threading.Thread(target=refresh, name="sequel_calendar_flags", daemon=True).start()
        except RuntimeError:
            self._sub_lock.release()

    def get_snapshot_api(self) -> Dict[str, Any]:
        store = self._ensure_store()
        self._auto_sync_subscribes_throttled()
        syncing = self._sub_lock.locked()
        data = store.snapshot()
        options = getattr(self, "_extras", settings({}))
        by_key: Dict[str, Dict[str, Any]] = {}
        for row in data.get("items") or []:
            ok = (bool(str(row.get("poster_path") or "").strip())
                  and (valid_day(row.get("release_date") or "")
                       or (options["show_undated"] and row.get("origin") != "premiere"))
                  and options.get(row.get("rel_type"), True))
            if ok:
                item = dict(row)
                item["discovery_visible"] = 1
                by_key[item["item_key"]] = item
            elif row.get("is_subscribed"):
                item = dict(row)
                item["discovery_visible"] = 0
                by_key[item["item_key"]] = item
        for card in data.get("subscriptions") or []:
            key = str(card.get("item_key") or "")
            if not key:
                continue
            if key in by_key:
                merged = dict(by_key[key])
                for field in ("is_subscribed", "subscribe_id", "subscription_ids", "subscription_only",
                              "exact", "match_status", "progress", "is_owned", "owned",
                              "total_episode", "start_episode", "lack_episode"):
                    if field in card:
                        merged[field] = card[field]
                merged["owned"] = bool(int(merged.get("is_owned") or 0))
                by_key[key] = merged
            else:
                item = dict(card)
                item["discovery_visible"] = 0
                by_key[key] = item
        data["items"] = list(by_key.values())
        libs = list(dict.fromkeys([*DEFAULT_TRACKED_LIBRARIES, *self._libraries]))
        data.update(version=self.plugin_version, tracked_libraries=libs, options={**options, "recent_gates": RECENT_GATES},
                    progress=dict(self._progress), syncing=syncing)
        return {"success": True, "data": data}

    def get_detail_api(self, key: str = Query(...)) -> Dict[str, Any]:
        store = self._ensure_store()
        item = store.get_item(key)
        if item is None:
            return {"success": False, "message": "条目已更新，请刷新日历"}
        family = store.family_detail(item)
        return {"success": True, "data": {
            "overview": item.get("overview") or "",
            **family,
            "progress": item.get("progress"),
            "match_status": item.get("match_status"),
            "subscription_ids": item.get("subscription_ids") or [],
            "is_subscribed": bool(item.get("is_subscribed")),
            "is_owned": bool(item.get("is_owned")),
            "media_type": item.get("media_type") or "",
            "title": item.get("title") or "",
            "year": item.get("year") or "",
            "poster_path": item.get("poster_path") or "",
            "vote_average": item.get("vote_average") or 0,
        }}

    def get_cinema_api(self, key: str = Query(...)) -> Dict[str, Any]:
        store = self._ensure_store()
        item = store.get_item(key)
        if item is None:
            return {"success": False, "message": "条目已更新，请刷新日历"}
        if str(item.get("media_type") or "") not in ("movie", "tv") or int(item.get("tmdb_id") or 0) <= 0:
            return {"success": True, "data": {}}
        data = self._cinema.fetch(store, item, SequelScanner(store=store)._get_tmdb)
        return {"success": True, "data": data}

    def get_progress_api(self) -> Dict[str, Any]:
        store = self._ensure_store()
        if not self._progress.get("running"):
            self._auto_sync_subscribes_throttled()
        syncing = self._sub_lock.locked()
        return {"success": True, "data": {
            "progress": dict(self._progress), "syncing": syncing,
            "revision": store.get_meta("revision", "0"),
        }}

    def get_items_api(
        self,
        tab: str = Query(default="calendar"),
        media_type: str = Query(default="all"),
        library: str = Query(default="all"),
        search: str = Query(default=""),
        sort: str = Query(default="smart"),
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=50, ge=0, le=5000),
    ) -> Dict[str, Any]:
        store = self._ensure_store()
        self._auto_sync_subscribes_throttled(20.0)
        valid_tab = tab if tab in ("calendar", "upcoming", "released", "tbd", "subscribed", "ignored") else "calendar"
        valid_mt = media_type if media_type in ("all", "movie", "tv") else "all"
        valid_sort = sort if sort in ("smart", "date_desc", "date_asc", "vote_desc") else "smart"

        with store.reader() as conn:
            items, total = store.query_items(
                conn=conn, tab=valid_tab,
                media_type=valid_mt,
                library=library,
                search=search,
                sort=valid_sort,
                page=page,
                page_size=page_size,
            )
            # If current page exceeded total after filtering, auto pull page 1
            actual_page = page
            if not items and total > 0 and page > 1 and page_size > 0:
                actual_page = 1
                items, total = store.query_items(
                    conn=conn, tab=valid_tab,
                    media_type=valid_mt,
                    library=library,
                    search=search,
                    sort=valid_sort,
                    page=1,
                    page_size=page_size,
                )

            facets = store.get_faceted_counts(
                conn=conn, tab=valid_tab,
                media_type=valid_mt,
                library=library,
                search=search,
            )
            summary = store.get_meta_json("last_summary", conn=conn)
        for it in items:
            it["poster_url"] = _proxy_poster(str(it.get("poster_path") or ""))

        # Keep backward-compatible merged counts dict while exposing explicit faceted breakdowns
        merged_counts = dict(facets["tab_counts"])
        merged_counts["movie"] = facets["type_counts"]["movie"]
        merged_counts["tv"] = facets["type_counts"]["tv"]

        progress = dict(self._progress) if self._progress.get("running") else {"running": False}
        return {
            "success": True,
            "data": {
                "items": items,
                "total": total,
                "page": actual_page,
                "page_size": page_size,
                "counts": merged_counts,
                "tab_counts": facets["tab_counts"],
                "type_counts": facets["type_counts"],
                "library_counts": facets["library_counts"],
                "tracked_libraries": list(self._libraries),
                "progress": progress,
                "last_summary": summary,
                "version": self.plugin_version,
            },
        }

    def get_logs_api(self, limit: int = Query(default=200, ge=10, le=400)) -> Dict[str, Any]:
        store = self._ensure_store()
        self._seed_initial_log_if_empty()
        return {
            "success": True,
            "data": {
                "logs": store.list_logs(limit=limit),
                "progress": dict(self._progress) if self._progress.get("running") else {"running": False},
            },
        }

    def clear_logs_api(self) -> Dict[str, Any]:
        store = self._ensure_store()
        store.clear_logs()
        self._log("日志已清空")
        return {"success": True, "message": "日志已清空"}

    def subscribe_item(self, item_key: str) -> Tuple[bool, str, Optional[int]]:
        """Explicitly subscribe one sequel item ONLY when triggered by user click."""
        store = self._ensure_store()
        item = store.get_item(item_key)
        if not item:
            return False, "未找到对应的续集条目，请刷新后再试", None
        if int(item.get("subscription_only") or 0) or str(item.get("origin") or "") == "subscription":
            return False, "该条目来自 MoviePilot 订阅清单，请直接在 MoviePilot 管理订阅", None
        if int(item.get("is_owned") or 0) and not int(item.get("is_subscribed") or 0):
            return False, "该作品已入库，无需再次订阅", None

        if item.get("is_ignored") or (item.get("family_key") and store.is_muted(item["family_key"])):
            return False, "请先恢复被忽略的作品或系列", None
        is_tv = str(item.get("media_type") or "") == "tv"
        mtype = MediaType.TV if is_tv else MediaType.MOVIE
        season = int(item.get("season_number") or 0) if is_tv else None
        if is_tv and (season is None or season <= 0):
            return False, "该剧集季号无效，无法创建订阅", None

        title = str(item.get("title") or "")
        year = str(item.get("year") or "")
        tmdb_id = int(item["tmdb_id"])
        display_name = f"《{title}》第 {season} 季" if is_tv else f"《{title}》"

        live_map = self._live_subscribe_map()
        if live_map is None:
            return False, "暂时无法核实 MoviePilot 订阅状态，请稍后重试", None
        if item_key in live_map:
            sid = live_map[item_key]
            store.set_subscribed(item_key, sid)
            self._log(f"{display_name} 已在 MoviePilot 订阅列表中，已同步状态")
            return True, f"{display_name} 已在 MoviePilot 订阅列表中", sid

        try:
            sub_id, _ = SubscribeChain().add(
                title=title,
                year=year,
                mtype=mtype,
                season=season,
                media_source=MediaSource.TMDB,
                media_id=str(tmdb_id),
                username="续集日历",
                message=True,
                exist_ok=True,
            )
        except Exception as exc:
            self._log(f"手动订阅 {display_name} 失败：{type(exc).__name__}", level="ERROR")
            return False, f"订阅 {display_name} 失败，请稍后重试", None

        if sub_id:
            store.set_subscribed(item_key, int(sub_id))
            record = {
                "id": int(sub_id),
                "name": title,
                "year": year,
                "type": "电视剧" if is_tv else "电影",
                "season": season if is_tv else None,
                "poster": item.get("poster_path") or "",
                "vote": item.get("vote_average") or 0,
                "description": item.get("overview") or "",
                "media_source": "themoviedb",
                "media_id": str(tmdb_id),
                "total_episode": int(item.get("episode_count") or 0),
                "start_episode": 0,
                "lack_episode": None,
                "state": "R",
                "last_update": "",
                "username": "续集日历",
            }
            try:
                store.upsert_subscription_record(record)
                grouped = store.subscription_groups()
                records = self._flatten_subscription_records(grouped)
                if records:
                    self._refresh_subscription_progress_locked(records)
            except Exception as exc:
                logger.debug(f"[SequelCalendar] 手动订阅缓存刷新失败: {type(exc).__name__}")
            self._last_sub_sync_ts = time.time()
            self._log(f"已手动订阅 {display_name}（订阅 ID: {sub_id}）", level="SUCCESS")
            return True, f"已将 {display_name} 加入 MoviePilot 订阅", int(sub_id)
        self._log(f"手动订阅 {display_name} 未成功：请检查 MoviePilot 订阅设置", level="WARN")
        return False, f"添加 {display_name} 订阅失败：请检查 MoviePilot 订阅设置", None

    def subscribe_api(self, payload: dict = Body(default={})) -> Dict[str, Any]:
        if not isinstance(payload, dict) or not isinstance(payload.get("key"), str) or not payload["key"].strip():
            return {"success": False, "message": "参数无效，请刷新日历后重试"}
        key = payload["key"].strip()
        with self._sub_lock:
            ok, msg, sid = self.subscribe_item(key)
        return {"success": ok, "message": msg, "subscribe_id": sid}

    def family_api(self, payload: dict = Body(default={})) -> Dict[str, Any]:
        if not isinstance(payload, dict) or type(payload.get("ignored", False)) is not bool:
            return {"success": False, "message": "参数无效，请刷新日历后重试"}
        store = self._ensure_store()
        if payload.get("ignored") is False:
            key = str(payload.get("family_key") or "")
            ok = store.mute_family(key, "", False)
            return {"success": ok, "message": "已恢复系列或宇宙" if ok else "缺少系列标识"}
        item = store.get_item(str(payload.get("key") or ""))
        if not item or not item["family_key"]:
            return {"success": False, "message": "未找到系列或宇宙"}
        name = item["family_name"] or item["title"]
        store.mute_family(item["family_key"], name, True)
        return {"success": True, "message": f"已忽略《{name}》所在系列或宇宙"}

    def ignore_api(self, payload: dict = Body(default={})) -> Dict[str, Any]:
        if not isinstance(payload, dict) or type(payload.get("ignored", False)) is not bool:
            return {"success": False, "message": "参数无效，请刷新日历后重试"}
        store = self._ensure_store()
        key = str((payload or {}).get("key") or "").strip()
        ignored = bool((payload or {}).get("ignored", True))
        item = store.get_item(key)
        if not item:
            return {"success": False, "message": "未找到目标条目"}
        if not store.set_ignored(key, ignored):
            return {"success": False, "message": "条目已更新，请刷新日历"}
        name = f"《{item['title']}》" + (f" S{int(item['season_number']):02d}" if item.get("media_type") == "tv" else "")
        self._log(f"{'已忽略' if ignored else '已恢复显示'} {name}")
        return {"success": True, "message": f"{'已忽略' if ignored else '已恢复'} {name}"}

    def scan_api(self, payload: dict = Body(default={})) -> Dict[str, Any]:
        if not isinstance(payload, dict) or type(payload.get("force", False)) is not bool:
            return {"success": False, "message": "参数无效，请刷新日历后重试"}
        force = bool((payload or {}).get("force", False))
        started = self.start_scan_async(force_refresh_tmdb=force)
        if started:
            return {"success": True, "started": True, "message": "已启动后台 Emby 扫描"}
        return {"success": True, "started": False, "message": "已有扫描任务正在运行中"}

    def stop_scan_api(self) -> Dict[str, Any]:
        with self._lifecycle:
            if not self._scan_lock.locked():
                return {"success": False, "message": "当前没有扫描任务"}
            self._stop_event.set()
        self._log("用户手动请求停止扫描", level="WARN")
        return {"success": True, "message": "已发送停止信号"}

    def sync_subscribes_api(self) -> Dict[str, Any]:
        with self._sub_lock:
            live, changed, progress_stats = self._sync_subscriptions_locked(
                refresh_progress=True, force_progress=True
            )
        if live is None:
            return {"success": False, "message": "无法读取订阅列表，已保留原有状态"}
        store = self._ensure_store()
        groups = store.subscription_groups()
        self._log(f"已与 MoviePilot 订阅列表同步状态（更新 {changed} 条）")
        return {
            "success": True,
            "changed": changed,
            "subscriptions_count": len(groups),
            "progress_updated": int((progress_stats or {}).get("updated") or 0),
            "message": f"订阅状态已同步（更新 {changed} 条）",
        }

    def get_status_api(self) -> Dict[str, Any]:
        store = self._ensure_store()
        self._auto_sync_subscribes_throttled(20.0)
        facets = store.get_faceted_counts()
        counts = dict(facets["tab_counts"])
        counts.update({k: facets["type_counts"][k] for k in ("movie", "tv")})
        return {
            "success": True,
            "data": {
                "enabled": self._enabled,
                "version": self.plugin_version,
                "libraries": self._libraries,
                "counts": counts,
                "tab_counts": facets["tab_counts"],
                "type_counts": facets["type_counts"],
                "library_counts": facets["library_counts"],
                "subscription_sync": {
                    "synced_at": store.get_meta("subscriptions_synced_at", ""),
                    "error": store.get_meta("subscriptions_sync_error", ""),
                },
                "progress": self._progress,
                "last_summary": store.get_meta_json("last_summary", None),
            },
        }

    # ------------------------------------------------------------------
    # Scanning Orchestration
    # ------------------------------------------------------------------
    def _claim_scan(self):
        # Reserve synchronously, before the worker can be scheduled or stopped.
        with self._lifecycle:
            if not self._scan_lock.acquire(blocking=False):
                return False
            self._stop_event.clear()
            self._progress = {"running": True, "stage": "准备扫描", "done": 0, "total": 1}
            return True

    def start_scan_async(self, force_refresh_tmdb: bool = False) -> bool:
        if not self._claim_scan():
            return False
        try:
            t = threading.Thread(target=self._execute_scan, args=(force_refresh_tmdb, False),
                                 name="sequel_calendar_scan", daemon=True)
            t.start()
        except Exception:
            self._progress = {"running": False, "error": True}
            self._scan_lock.release()
            raise
        return True

    def run_scan_sync(self, force_refresh_tmdb: bool = False, send_notify: bool = True) -> Dict[str, Any]:
        if not self._claim_scan():
            return {"skipped": True, "reason": "already_running"}
        return self._execute_scan(force_refresh_tmdb, send_notify)

    def _execute_scan(self, force_refresh_tmdb, send_notify):
        try:
            store = self._ensure_store()
            summary = self._scan_body(store, force_refresh_tmdb, send_notify)
            self._progress = {"running": False, "aborted": bool(summary.get("aborted")),
                              "error": bool(summary.get("error"))}
            store.set_meta_json("scan_progress", self._progress)
            return summary
        finally:
            if self._progress.get("running"):
                self._progress = {"running": False, "error": True}
            self._scan_lock.release()

    def _scan_body(self, store, force_refresh_tmdb, send_notify):
        if self._stop_event.is_set():
            return {"aborted": True}
        persisted_at = 0.0

        def _on_progress(prog: Dict[str, Any]) -> None:
            nonlocal persisted_at
            self._progress = dict(prog)
            if time.monotonic() - persisted_at >= 2.0:
                store.set_meta_json("scan_progress", prog)
                persisted_at = time.monotonic()

        try:
            self._log(
                f"开始扫描 Emby 媒体库（目标栏目：{', '.join(self._libraries)}，{'强制刷新 TMDB' if force_refresh_tmdb else '智能缓存增量'}）"
            )
            _on_progress({"running": True, "stage": "正在读取 Emby 媒体库...", "done": 0, "total": 1})
            reader = EmbyLibraryReader.from_moviepilot(self._emby_server)
            if not reader:
                err = "未检测到已启用的 Emby 媒体服务器配置，请先在 MoviePilot 系统设置中启用 Emby。"
                self._log(err, level="ERROR")
                return {"error": err}

            libraries = list(dict.fromkeys([*DEFAULT_TRACKED_LIBRARIES, *self._libraries]))
            # The reader is private to this scan. Fail closed on truncated Emby pages,
            # without changing the merged-season fallback in emby_reader.py.
            original_get = reader._get_json

            def checked_get(path, params=None):
                if self._stop_event.is_set():
                    raise InterruptedError()
                result = original_get(path, params)
                if path.startswith("Shows/") and not isinstance((result or {}).get("Items"), list):
                    raise RuntimeError("Emby 合并季读取不完整")
                if params and "StartIndex" in params and not isinstance((result or {}).get("Items"), list):
                    raise RuntimeError("Emby 分页读取不完整，保留上次日历")
                return result

            reader._get_json = checked_get
            all_movies, all_shows, matched_libs = reader.load_libraries_snapshot(libraries)
            if not set(self._libraries).issubset(matched_libs):
                raise RuntimeError("Emby 监控栏目未全部读取，保留上次日历")
            extensions = self._extras if set(DEFAULT_TRACKED_LIBRARIES).issubset(matched_libs) else None
            if extensions is None:
                self._log("Emby 七库未读取完整，本轮不新增扩展作品", level="WARN")
            owned = {(kind, int(i["tmdb_id"])) for kind, items in (("movie", all_movies), ("tv", all_shows)) for i in items}
            owned_keys = build_owned_item_keys(all_movies, all_shows)
            movies = [m for m in all_movies if m["library"] in self._libraries]
            series_list = [s for s in all_shows if s["library"] in self._libraries]
            self._log(
                f"Emby 读取完成：命中 {len(matched_libs)} 个栏目（{', '.join(matched_libs)}），电影 {len(movies)} 部，剧集 {len(series_list)} 部"
            )

            with self._sub_lock:
                live_subs, _ = self._sync_flags()
            scanner = SequelScanner(store=store, max_workers=self._max_workers)
            summary = scanner.scan(
                movies=movies,
                series_list=series_list,
                active_subscribe_map=live_subs or {},
                preserve_flags=True, extensions=extensions, owned=owned, owned_keys=owned_keys,
                only_newer_movies=self._only_newer_movies,
                only_newer_seasons=self._only_newer_seasons,
                ignore_specials=self._ignore_specials,
                min_vote=self._min_vote,
                force_refresh_tmdb=force_refresh_tmdb,
                should_stop=self._stop_event.is_set,
                progress_cb=_on_progress,
            )
            if extensions is not None and not summary.get("aborted") and not self._stop_event.is_set():
                try:
                    rebuild_shelves(store, all_movies, all_shows)
                except Exception:
                    self._log("系列持有进度未更新，保留上次结果", level="WARN")
            if extensions is not None and not summary.get("aborted") and not self._stop_event.is_set():
                try:
                    with self._sub_lock:
                        groups = store.subscription_groups()
                        records = self._flatten_subscription_records(groups)
                        if records:
                            self._refresh_subscription_progress_locked(
                                records, reader=reader, snapshot=(all_movies, all_shows, matched_libs)
                            )
                except Exception as exc:
                    logger.debug(f"[SequelCalendar] 订阅入库进度刷新失败: {type(exc).__name__}")
            summary["matched_libraries"] = matched_libs

            new_items = summary.pop("new_items", [])
            store.set_meta_json("last_summary", summary)

            if send_notify and self._notify_new:
                new_items = list({it["item_key"]: it for it in [*store.pending_dates(), *new_items]
                                  if self._extras.get(it.get("rel_type"), True)}.values())
            if send_notify and self._notify_new and new_items and not summary.get("aborted"):
                lines: List[str] = []
                for it in new_items[:8]:
                    is_tv = it.get("media_type") == "tv"
                    name = f"{it['title']} S{int(it['season_number']):02d}" if is_tv else it["title"]
                    rdate = it.get("release_date") or "待定档"
                    lines.append(f"• {name}（{rdate}）[{it.get('source_library') or ''}]")
                if len(new_items) > 8:
                    lines.append(f"• … 共发现 {len(new_items)} 部续集或衍生作品")
                lines.append("\n👉 请打开 MoviePilot「续集日历」查看并手动点击订阅。")
                try:
                    self.post_message(
                        mtype=NotificationType.Plugin,
                        title=f"续集日历发现 {len(new_items)} 部续集或衍生作品",
                        text="\n".join(lines),
                    )
                    store.mark_notified([it["item_key"] for it in new_items])
                except Exception as exc:
                    logger.debug(f"[SequelCalendar] 发送提醒通知失败: {type(exc).__name__}")

            return summary
        except Exception as exc:
            if self._stop_event.is_set():
                return {"aborted": True}
            reason = f"扫描过程异常（{type(exc).__name__}），请检查 Emby 与 TMDB 状态"
            self._log(reason, level="ERROR")
            return {"error": reason}
