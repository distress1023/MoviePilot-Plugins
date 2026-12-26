"""MoviePilot v3 Plugin: SequelCalendar (续集日历) — Track upcoming & missing sequels for your Emby libraries with manual click-to-subscribe."""
from __future__ import annotations

import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from apscheduler.triggers.cron import CronTrigger
from fastapi import Body

from app.chain.subscribe import SubscribeChain
from app.db.subscribe_oper import SubscribeOper
from app.log import logger
from app.plugins import _PluginBase
from app.schemas.types import MediaSource, MediaType, NotificationType

from .emby_reader import DEFAULT_TRACKED_LIBRARIES, EmbyLibraryReader
from .scanner import SequelScanner, build_active_subscribe_map
from .store import SequelStore
from .ui import PAGE_SIZE, build_calendar_page


class SequelCalendar(_PluginBase):
    plugin_name = "续集日历"
    plugin_desc = (
        "面向个人 Emby 媒体库的专属影视续集日历：自动追踪库内电影系列续集与剧集/动画新季，"
        "按上映倒计时可视化展示；绝不擅自自动订阅，仅在您点击卡片「点击订阅」后加入 MoviePilot 订阅。"
    )
    plugin_icon = "mdi-calendar-star"
    plugin_version = "1.0.0"
    plugin_author = "distress1023"
    author_url = "https://github.com/distress1023/MoviePilot-Plugins"
    plugin_config_prefix = "sequelcalendar_"
    plugin_order = 18
    auth_level = 1

    def __init__(self):
        super().__init__()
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
        self._scan_lock = threading.Lock()
        self._stop_event = threading.Event()
        self._scan_thread: Optional[threading.Thread] = None
        self._progress: Dict[str, Any] = {"running": False}

    def _ensure_store(self) -> SequelStore:
        if self._store is None:
            data_dir = Path(self.get_data_path())
            self._store = SequelStore(data_dir / "sequel_calendar.db")
        return self._store

    def init_plugin(self, config: Optional[dict] = None) -> None:
        self._stop_event.clear()
        self._ensure_store()
        if config is None:
            config = {}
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

        run_once = bool(config.get("run_once", False))
        if run_once:
            updated = dict(config)
            updated["run_once"] = False
            self.update_config(updated)
            if self._enabled:
                self.start_scan_async(force_refresh_tmdb=False)

        logger.info(
            f"[SequelCalendar] 初始化完成 | enabled={self._enabled} | libraries={self._libraries} | 手动点击订阅模式"
        )

    def get_state(self) -> bool:
        return self._enabled

    def stop_service(self) -> None:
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

    def get_api(self) -> List[Dict[str, Any]]:
        return [
            {
                "path": "/action",
                "endpoint": self.handle_action,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "续集日历交互操作（筛选、扫描、手动订阅、忽略/恢复）",
            },
            {
                "path": "/status",
                "endpoint": self.get_status_api,
                "methods": ["GET"],
                "auth": "apikey",
                "summary": "读取续集日历统计与扫描进度",
            },
            {
                "path": "/scan",
                "endpoint": self.trigger_scan_api,
                "methods": ["POST"],
                "auth": "apikey",
                "summary": "触发一次后台续集扫描",
            },
        ]

    # ------------------------------------------------------------------
    # Config Form (Settings Page)
    # ------------------------------------------------------------------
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

    def get_form(self) -> Tuple[List[dict], Dict[str, Any]]:
        lib_options = self._available_emby_libraries()
        form = [
            {
                "component": "VForm",
                "content": [
                    {
                        "component": "VAlert",
                        "props": {
                            "type": "info",
                            "variant": "tonal",
                            "class": "mb-4",
                            "text": (
                                "本插件仅扫描您在下方勾选的 Emby 媒体库并生成专属「续集日历」，"
                                "绝不会擅自自动创建订阅；您可以在插件详情页（查看数据）中查看上映倒计时，"
                                "仅在手动点击「点击订阅」按钮后才会正式加入 MoviePilot 订阅。"
                            ),
                        },
                    },
                    {
                        "component": "VRow",
                        "content": [
                            {
                                "component": "VCol",
                                "props": {"cols": 12, "md": 4},
                                "content": [
                                    {
                                        "component": "VSwitch",
                                        "props": {"model": "enabled", "label": "启用续集日历"},
                                    }
                                ],
                            },
                            {
                                "component": "VCol",
                                "props": {"cols": 12, "md": 4},
                                "content": [
                                    {
                                        "component": "VSwitch",
                                        "props": {"model": "run_once", "label": "保存后立即扫描一次"},
                                    }
                                ],
                            },
                            {
                                "component": "VCol",
                                "props": {"cols": 12, "md": 4},
                                "content": [
                                    {
                                        "component": "VSwitch",
                                        "props": {"model": "notify_new", "label": "发现新续集时推送提醒（不自动订阅）"},
                                    }
                                ],
                            },
                        ],
                    },
                    {
                        "component": "VRow",
                        "content": [
                            {
                                "component": "VCol",
                                "props": {"cols": 12},
                                "content": [
                                    {
                                        "component": "VSelect",
                                        "props": {
                                            "model": "libraries",
                                            "label": "监控的 Emby 媒体库（默认已选 7 个影视动画栏目）",
                                            "items": lib_options,
                                            "multiple": True,
                                            "chips": True,
                                            "closable-chips": True,
                                            "hint": "只扫描选中的 Emby 栏目，自动排除其他媒体库",
                                            "persistent-hint": True,
                                        },
                                    }
                                ],
                            }
                        ],
                    },
                    {
                        "component": "VRow",
                        "content": [
                            {
                                "component": "VCol",
                                "props": {"cols": 12, "md": 4},
                                "content": [
                                    {
                                        "component": "VSwitch",
                                        "props": {
                                            "model": "only_newer_movies",
                                            "label": "电影仅追更新续集（跳过更早的前传/老片）",
                                        },
                                    }
                                ],
                            },
                            {
                                "component": "VCol",
                                "props": {"cols": 12, "md": 4},
                                "content": [
                                    {
                                        "component": "VSwitch",
                                        "props": {
                                            "model": "only_newer_seasons",
                                            "label": "剧集仅追高于库内最高季的新季",
                                        },
                                    }
                                ],
                            },
                            {
                                "component": "VCol",
                                "props": {"cols": 12, "md": 4},
                                "content": [
                                    {
                                        "component": "VSwitch",
                                        "props": {
                                            "model": "ignore_specials",
                                            "label": "忽略剧集特别篇 (S00)",
                                        },
                                    }
                                ],
                            },
                        ],
                    },
                    {
                        "component": "VRow",
                        "content": [
                            {
                                "component": "VCol",
                                "props": {"cols": 12, "md": 4},
                                "content": [
                                    {
                                        "component": "VCronField",
                                        "props": {
                                            "model": "cron",
                                            "label": "定时扫描周期 (Cron)",
                                            "placeholder": "30 4 * * *",
                                        },
                                    }
                                ],
                            },
                            {
                                "component": "VCol",
                                "props": {"cols": 12, "md": 4},
                                "content": [
                                    {
                                        "component": "VTextField",
                                        "props": {
                                            "model": "min_vote",
                                            "label": "最低 TMDB 评分过滤（0 为不过滤）",
                                            "type": "number",
                                            "placeholder": "0",
                                        },
                                    }
                                ],
                            },
                            {
                                "component": "VCol",
                                "props": {"cols": 12, "md": 4},
                                "content": [
                                    {
                                        "component": "VTextField",
                                        "props": {
                                            "model": "max_workers",
                                            "label": "TMDB 查询并发数（1-8）",
                                            "type": "number",
                                            "placeholder": "4",
                                        },
                                    }
                                ],
                            },
                        ],
                    },
                ],
            }
        ]
        defaults = {
            "enabled": True,
            "run_once": False,
            "notify_new": True,
            "libraries": list(DEFAULT_TRACKED_LIBRARIES),
            "only_newer_movies": True,
            "only_newer_seasons": True,
            "ignore_specials": True,
            "cron": "30 4 * * *",
            "min_vote": 0,
            "max_workers": 4,
            "emby_server": "",
        }
        return form, defaults

    # ------------------------------------------------------------------
    # Calendar Data Page & Interactive Actions
    # ------------------------------------------------------------------
    def _get_view_state(self) -> Dict[str, Any]:
        store = self._ensure_store()
        raw = store.get_meta_json("view_state", {}) or {}
        state = {"tab": "all", "media_type": "all", "library": "all", "page": 1}
        if isinstance(raw, dict):
            if raw.get("tab") in ("all", "upcoming", "released", "tbd", "subscribed", "ignored"):
                state["tab"] = raw["tab"]
            if raw.get("media_type") in ("all", "movie", "tv"):
                state["media_type"] = raw["media_type"]
            if isinstance(raw.get("library"), str) and raw["library"]:
                state["library"] = raw["library"]
            try:
                state["page"] = max(1, int(raw.get("page") or 1))
            except (TypeError, ValueError):
                state["page"] = 1
        return state

    def _set_notice(self, text: str, ntype: str = "info") -> None:
        store = self._ensure_store()
        if not text:
            store.set_meta_json("ui_notice", {})
        else:
            store.set_meta_json(
                "ui_notice",
                {"text": text, "type": ntype, "ts": datetime.now().strftime("%H:%M:%S")},
            )

    def _live_subscribe_map(self) -> Dict[str, int]:
        try:
            subs = SubscribeOper().list() or []
            return build_active_subscribe_map(subs)
        except Exception as exc:
            logger.debug(f"[SequelCalendar] 读取 MP 订阅列表失败: {exc}")
            return {}

    def get_page(self) -> List[dict]:
        store = self._ensure_store()
        view = self._get_view_state()
        counts = store.get_counts()
        lib_counts = store.get_library_counts()
        items, total_filtered = store.query_items(
            tab=view["tab"],
            media_type=view["media_type"],
            library=view["library"],
            page=view["page"],
            page_size=PAGE_SIZE,
        )
        # If current page exceeded total after filtering/ignoring, pull page 1
        if not items and total_filtered > 0 and view["page"] > 1:
            view["page"] = 1
            store.set_meta_json("view_state", view)
            items, total_filtered = store.query_items(
                tab=view["tab"],
                media_type=view["media_type"],
                library=view["library"],
                page=1,
                page_size=PAGE_SIZE,
            )

        last_summary = store.get_meta_json("last_summary", None)
        notice = store.get_meta_json("ui_notice", None)
        progress = dict(self._progress) if self._progress.get("running") else store.get_meta_json("scan_progress", None)
        if progress and progress.get("running") and not self._progress.get("running"):
            progress = None

        return build_calendar_page(
            counts=counts,
            lib_counts=lib_counts,
            tracked_libraries=self._libraries,
            items=items,
            total_filtered=total_filtered,
            view=view,
            progress=progress,
            last_summary=last_summary,
            notice=notice,
        )

    def subscribe_item(self, item_key: str) -> Tuple[bool, str]:
        """Explicitly subscribe one sequel item ONLY when triggered by user click."""
        store = self._ensure_store()
        item = store.get_item(item_key)
        if not item:
            return False, "未找到对应的续集条目，请先刷新页面"

        is_tv = str(item.get("media_type") or "") == "tv"
        mtype = MediaType.TV if is_tv else MediaType.MOVIE
        season = int(item.get("season_number") or 0) if is_tv else None
        if is_tv and (season is None or season <= 0):
            return False, "该剧集季号无效，无法创建订阅"

        title = str(item.get("title") or "")
        year = str(item.get("year") or "")
        tmdb_id = int(item["tmdb_id"])
        display_name = f"《{title}》第 {season} 季" if is_tv else f"《{title}》"

        # Check live MP subscribe first so we never create duplicates
        live_map = self._live_subscribe_map()
        if item_key in live_map:
            store.set_subscribed(item_key, live_map[item_key])
            return True, f"{display_name} 已在 MoviePilot 订阅列表中，已同步状态。"

        try:
            sub_id, err_msg = SubscribeChain().add(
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
            logger.error(f"[SequelCalendar] 创建订阅异常 ({display_name}): {exc}")
            return False, f"订阅 {display_name} 失败：{exc}"

        if sub_id:
            store.set_subscribed(item_key, int(sub_id))
            logger.info(f"[SequelCalendar] 用户手动订阅成功: {display_name} (subscribe_id={sub_id})")
            return True, f"已成功将 {display_name} 加入 MoviePilot 订阅！"
        return False, f"添加 {display_name} 订阅失败：{err_msg or '未知错误'}"

    def handle_action(self, payload: dict = Body(default={})) -> Dict[str, Any]:
        store = self._ensure_store()
        data = payload if isinstance(payload, dict) else {}
        action = str(data.get("action") or "").strip()

        if action == "filter":
            view = self._get_view_state()
            if data.get("tab") in ("all", "upcoming", "released", "tbd", "subscribed", "ignored"):
                view["tab"] = data["tab"]
            if data.get("media_type") in ("all", "movie", "tv"):
                view["media_type"] = data["media_type"]
            if isinstance(data.get("library"), str) and data["library"]:
                view["library"] = data["library"]
            if "page" in data:
                try:
                    view["page"] = max(1, int(data["page"]))
                except (TypeError, ValueError):
                    view["page"] = 1
            store.set_meta_json("view_state", view)
            return {"success": True, "message": "已切换筛选视图"}

        if action == "subscribe":
            key = str(data.get("key") or "").strip()
            ok, msg = self.subscribe_item(key)
            self._set_notice(msg, "success" if ok else "error")
            return {"success": ok, "message": msg}

        if action == "ignore":
            key = str(data.get("key") or "").strip()
            item = store.get_item(key)
            if item and store.set_ignored(key, True):
                self._set_notice(f"已忽略《{item['title']}》，后续扫描不再提醒（可在「已忽略」中随时恢复）。", "info")
                return {"success": True, "message": "已忽略"}
            return {"success": False, "message": "未找到目标条目"}

        if action == "restore":
            key = str(data.get("key") or "").strip()
            item = store.get_item(key)
            if item and store.set_ignored(key, False):
                self._set_notice(f"已恢复显示《{item['title']}》。", "success")
                return {"success": True, "message": "已恢复"}
            return {"success": False, "message": "未找到目标条目"}

        if action == "scan":
            started = self.start_scan_async(force_refresh_tmdb=False)
            if started:
                self._set_notice("已在后台启动 Emby 续集日历扫描，可稍后点击「刷新进度」查看实时结果。", "info")
            else:
                self._set_notice("当前已有扫描任务正在运行中，请稍候点击「刷新进度」。", "warning")
            return {"success": True, "started": started}

        if action == "stop_scan":
            self._stop_event.set()
            self._set_notice("已发送停止扫描请求，将在当前批次完成后停止。", "warning")
            return {"success": True}

        if action == "sync_subscribes":
            changed = store.refresh_subscribe_flags(self._live_subscribe_map())
            self._set_notice(f"已与 MoviePilot 订阅列表同步完成（更新 {changed} 条状态）。", "success")
            return {"success": True, "changed": changed}

        if action == "dismiss_notice":
            self._set_notice("")
            return {"success": True}

        if action == "refresh":
            return {"success": True}

        return {"success": False, "message": f"未知操作: {action}"}

    def get_status_api(self) -> Dict[str, Any]:
        store = self._ensure_store()
        return {
            "success": True,
            "data": {
                "enabled": self._enabled,
                "libraries": self._libraries,
                "counts": store.get_counts(),
                "library_counts": store.get_library_counts(),
                "progress": self._progress,
                "last_summary": store.get_meta_json("last_summary", None),
            },
        }

    def trigger_scan_api(self) -> Dict[str, Any]:
        started = self.start_scan_async(force_refresh_tmdb=False)
        return {"success": True, "started": started}

    # ------------------------------------------------------------------
    # Scanning Orchestration (Background + Scheduled)
    # ------------------------------------------------------------------
    def start_scan_async(self, force_refresh_tmdb: bool = False) -> bool:
        if self._scan_lock.locked():
            return False
        self._stop_event.clear()

        def _worker() -> None:
            self.run_scan_sync(force_refresh_tmdb=force_refresh_tmdb, send_notify=False)

        t = threading.Thread(target=_worker, name="sequel_calendar_scan", daemon=True)
        self._scan_thread = t
        t.start()
        return True

    def run_scan_sync(self, force_refresh_tmdb: bool = False, send_notify: bool = True) -> Dict[str, Any]:
        if not self._scan_lock.acquire(blocking=False):
            return {"skipped": True, "reason": "already_running"}

        store = self._ensure_store()
        self._stop_event.clear()

        def _on_progress(prog: Dict[str, Any]) -> None:
            self._progress = dict(prog)
            store.set_meta_json("scan_progress", prog)

        try:
            _on_progress({"running": True, "stage": "正在读取 Emby 媒体库...", "done": 0, "total": 1})
            reader = EmbyLibraryReader.from_moviepilot(self._emby_server)
            if not reader:
                err = "未检测到已启用的 Emby 媒体服务器配置，请先在 MoviePilot 系统设置中启用 Emby。"
                logger.warning(f"[SequelCalendar] {err}")
                self._set_notice(err, "error")
                return {"error": err}

            movies, series_list, matched_libs = reader.load_libraries_snapshot(self._libraries)
            logger.info(
                f"[SequelCalendar] Emby 读取完成: 命中栏目={matched_libs}, "
                f"电影={len(movies)}, 剧集={len(series_list)}"
            )

            live_subs = self._live_subscribe_map()
            scanner = SequelScanner(store=store, max_workers=self._max_workers)
            summary = scanner.scan(
                movies=movies,
                series_list=series_list,
                active_subscribe_map=live_subs,
                only_newer_movies=self._only_newer_movies,
                only_newer_seasons=self._only_newer_seasons,
                ignore_specials=self._ignore_specials,
                min_vote=self._min_vote,
                force_refresh_tmdb=force_refresh_tmdb,
                should_stop=self._stop_event.is_set,
                progress_cb=_on_progress,
            )
            summary["matched_libraries"] = matched_libs

            new_items = summary.pop("new_items", [])
            store.set_meta_json("last_summary", summary)
            logger.info(
                f"[SequelCalendar] 扫描完成: 续集总数={summary['sequels_total']}, "
                f"新增={summary['newly_discovered']}, 耗时={summary['elapsed_sec']}s"
            )

            # Optional notification ONLY (never auto-subscribe)
            if send_notify and self._notify_new and new_items and not summary.get("aborted"):
                # Don't spam on very first full index build (when >20 newly discovered at once), send concise summary
                lines: List[str] = []
                for it in new_items[:8]:
                    is_tv = it.get("media_type") == "tv"
                    name = f"{it['title']} S{int(it['season_number']):02d}" if is_tv else it["title"]
                    rdate = it.get("release_date") or "待定档"
                    lines.append(f"• {name}（{rdate}）[{it.get('source_library') or ''}]")
                if len(new_items) > 8:
                    lines.append(f"• … 共发现 {len(new_items)} 部新续集/新季")
                lines.append("\n👉 请打开 MoviePilot「续集日历」插件查看并手动点击订阅。")
                try:
                    self.post_message(
                        mtype=NotificationType.Plugin,
                        title=f"📅 续集日历发现 {len(new_items)} 部新续集/新季",
                        text="\n".join(lines),
                    )
                    store.mark_notified([it["item_key"] for it in new_items])
                except Exception as exc:
                    logger.debug(f"[SequelCalendar] 发送提醒通知失败: {exc}")

            self._set_notice(
                f"扫描完成（用时 {summary['elapsed_sec']} 秒）：追踪 {summary['movies_scanned']} 部电影 / "
                f"{summary['series_scanned']} 部剧集，发现 {summary['sequels_total']} 条续集/新季（本次新增 {summary['newly_discovered']} 条）。",
                "success",
            )
            return summary
        except Exception as exc:
            logger.error(f"[SequelCalendar] 扫描异常: {exc}")
            self._set_notice(f"扫描异常：{exc}", "error")
            return {"error": str(exc)}
        finally:
            self._progress = {"running": False}
            store.set_meta_json("scan_progress", {"running": False})
            self._scan_lock.release()
