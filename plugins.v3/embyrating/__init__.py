"""Emby 评分管理插件 v1.1.0：Emby API 直连 + 本地双评分库（TMDB & 豆瓣）。"""
from __future__ import annotations

import threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from apscheduler.triggers.cron import CronTrigger

from app.chain.media import MediaChain
from app.core.event import Event, eventmanager
from app.log import logger
from app.plugins import _PluginBase
from app.schemas.types import EventType, MediaType

try:
    from app.schemas.types import MessageType as NotificationType
except ImportError:  # pragma: no cover
    from app.schemas import NotificationType

from .douban_provider import DoubanRatingProvider
from .emby_client import EmbyRatingClient
from .rating_store import RatingStore


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


class EmbyRating(_PluginBase):
    """Emby 评分管理插件（MoviePilot v3 双评分库直连版）。"""

    plugin_name = "Emby评分管理"
    plugin_desc = "Emby API 直连维护本地 TMDB/豆瓣双评分库，支持自由切换评分源并增量补齐新片（不写 NFO / 不下图片）"
    plugin_icon = "https://raw.githubusercontent.com/distress1023/MoviePilot-Plugins/main/icons/emby_rating.png"
    plugin_version = "1.1.0"
    plugin_author = "distress1023"
    author_url = "https://github.com/distress1023"
    plugin_config_prefix = "embyrating_"
    plugin_order = 20
    auth_level = 1

    _enabled: bool = False
    _emby_server: str = ""
    _libraries: List[str] = []
    _rating_source: str = "tmdb"
    _update_interval: int = 30
    _request_interval: float = 0.8
    _keep_original_on_miss: bool = True
    _cron: Optional[str] = None
    _notify: bool = False
    _onlyonce: bool = False
    _douban_cookie: str = ""

    def __init__(self):
        super().__init__()
        self._ensure_runtime_state()

    def _ensure_runtime_state(self) -> None:
        if not hasattr(self, "_run_lock") or self._run_lock is None:
            self._run_lock = threading.Lock()
        if not hasattr(self, "_stop_event") or self._stop_event is None:
            self._stop_event = threading.Event()
        if not hasattr(self, "_store") or self._store is None:
            self._store: Optional[RatingStore] = None
        if not hasattr(self, "_libraries") or self._libraries is None:
            self._libraries = []
        if not hasattr(self, "_task_status") or self._task_status is None:
            self._task_status: Dict[str, Any] = {
                "running": False,
                "mode": "",
                "target_source": "",
                "phase": "idle",
                "total": 0,
                "processed": 0,
                "new_items": 0,
                "updated": 0,
                "skipped": 0,
                "failed": 0,
                "current_title": "",
                "started_at": "",
                "finished_at": "",
                "message": "就绪",
            }

    @staticmethod
    def _normalize_interval(value: Any, default: int = 30) -> int:
        try:
            iv = int(value)
            return iv if iv >= 1 else 1
        except (TypeError, ValueError):
            return default

    @staticmethod
    def _normalize_req_interval(value: Any, default: float = 0.8) -> float:
        try:
            fv = float(value)
            return max(0.0, min(10.0, fv))
        except (TypeError, ValueError):
            return default

    @staticmethod
    def _normalize_libraries(value: Any) -> List[str]:
        if not value:
            return []
        if isinstance(value, str):
            raw = [x.strip() for x in value.replace("\n", ",").split(",")]
            return [x for x in raw if x]
        if isinstance(value, (list, tuple, set)):
            out: List[str] = []
            for x in value:
                s = str(x or "").strip()
                if s and s not in out:
                    out.append(s)
            return out
        return []

    def _get_store(self) -> RatingStore:
        self._ensure_runtime_state()
        if self._store is None:
            db_path = Path(self.get_data_path()) / "emby_ratings.db"
            self._store = RatingStore(db_path)
        return self._store

    def init_plugin(self, config: dict = None) -> None:
        self._ensure_runtime_state()
        self.stop_service()

        if config is not None:
            self._enabled = bool(config.get("enabled", False))
            self._emby_server = str(config.get("emby_server", "") or "").strip()
            self._libraries = self._normalize_libraries(config.get("libraries"))
            src = str(config.get("rating_source", "tmdb") or "tmdb").strip().lower()
            self._rating_source = src if src in ("tmdb", "douban") else "tmdb"
            self._update_interval = self._normalize_interval(config.get("update_interval", 30), 30)
            self._request_interval = self._normalize_req_interval(config.get("request_interval", 0.8), 0.8)
            self._keep_original_on_miss = bool(config.get("keep_original_on_miss", True))
            self._cron = (config.get("cron") or "").strip() or None
            self._notify = bool(config.get("notify", False))
            self._onlyonce = bool(config.get("onlyonce", False))
            self._douban_cookie = str(config.get("douban_cookie", "") or "").strip()

        # 初始化数据库结构
        self._get_store()

        if self._enabled and self._onlyonce:
            self._onlyonce = False
            self._update_config()
            self._start_background_task(target_source=self._rating_source, sync_only=False)

        logger.info("Emby评分管理 v1.1.0 (Emby API 直连双评分库) 初始化完成")

    def get_state(self) -> bool:
        return bool(self._enabled)

    def _current_config_dict(self) -> Dict[str, Any]:
        return {
            "enabled": bool(self._enabled),
            "emby_server": self._emby_server,
            "libraries": list(self._libraries),
            "rating_source": self._rating_source,
            "update_interval": int(self._update_interval),
            "request_interval": float(self._request_interval),
            "keep_original_on_miss": bool(self._keep_original_on_miss),
            "cron": self._cron or "",
            "notify": bool(self._notify),
            "onlyonce": bool(self._onlyonce),
            "douban_cookie": self._douban_cookie,
        }

    def _update_config(self) -> None:
        self.update_config(self._current_config_dict())

    def get_service(self) -> List[Dict[str, Any]]:
        if not self.get_state() or not self._cron:
            return []
        try:
            trigger = CronTrigger.from_crontab(self._cron)
            return [
                {
                    "id": "EmbyRatingSync",
                    "name": "Emby评分库增量同步与应用",
                    "trigger": trigger,
                    "func": self.sync_and_apply,
                    "kwargs": {"sync_only": False},
                }
            ]
        except Exception as exc:
            logger.error(f"定时任务 Cron 表达式无效 ({self._cron}): {exc}")
            return []

    def stop_service(self) -> None:
        self._ensure_runtime_state()
        self._stop_event.set()

    def close(self) -> None:
        self.stop_service()
        if getattr(self, "_store", None) is not None:
            try:
                self._store.close()
            except Exception:
                pass
            self._store = None

    # ------------------------------------------------------------------ Emby 客户端发现与读取

    def _resolve_emby_client(self, server_name: Optional[str] = None) -> Optional[EmbyRatingClient]:
        target_name = str(server_name or self._emby_server or "").strip() or None
        clients = EmbyRatingClient.discover_emby_clients(target_name)
        if not clients and target_name:
            # 指定服务器名不存在时尝试回退全部可用列表确认
            return None
        return clients[0] if clients else None

    @staticmethod
    def _is_douban_expired(row: Dict[str, Any], interval_days: int) -> bool:
        status = row.get("douban_status") or "pending"
        if status == "pending":
            return True
        if status != "ok":
            # 未命中的条目允许在刷新间隔后重新尝试一次
            pass
        ts = row.get("douban_updated_at")
        if not ts:
            return True
        try:
            dt = datetime.fromisoformat(str(ts))
            return (datetime.now() - dt) >= timedelta(days=int(interval_days))
        except Exception:
            return True

    def _lookup_tmdb_rating_via_chain(self, tmdb_id: str, media_type: str) -> Optional[float]:
        if not tmdb_id:
            return None
        try:
            tid = int(str(tmdb_id).strip())
        except ValueError:
            return None
        try:
            mtype = MediaType.TV if str(media_type).upper() == "TV" else MediaType.MOVIE
            info = MediaChain().tmdb_info(tmdbid=tid, mtype=mtype)
            if info:
                vote = getattr(info, "vote_average", None)
                if vote and float(vote) > 0:
                    return round(float(vote), 1)
        except Exception as exc:
            logger.debug(f"TMDB 补查评分异常 (tmdbid={tmdb_id}): {exc}")
        return None

    # ------------------------------------------------------------------ 核心：双库同步与评分切换

    def _start_background_task(
        self, target_source: Optional[str] = None, sync_only: bool = False
    ) -> bool:
        self._ensure_runtime_state()
        if self._run_lock.locked():
            return False
        t = threading.Thread(
            target=self.sync_and_apply,
            kwargs={"target_source": target_source, "sync_only": sync_only},
            name="EmbyRating-SyncWorker",
            daemon=True,
        )
        t.start()
        return True

    def sync_and_apply(
        self, target_source: Optional[str] = None, sync_only: bool = False
    ) -> Dict[str, Any]:
        """扫描已选 Emby 媒体库，维护 TMDB/豆瓣双评分库并按需写回 Emby 评分。"""
        self._ensure_runtime_state()
        if not self._run_lock.acquire(blocking=False):
            return {"success": False, "message": "已有任务正在运行中"}

        effective_source = str(target_source or self._rating_source or "tmdb").lower()
        if effective_source not in ("tmdb", "douban"):
            effective_source = "tmdb"

        store = self._get_store()
        self._stop_event.clear()
        self._task_status = {
            "running": True,
            "mode": "sync_only" if sync_only else f"apply_{effective_source}",
            "target_source": effective_source,
            "phase": "scanning",
            "total": 0,
            "processed": 0,
            "new_items": 0,
            "updated": 0,
            "skipped": 0,
            "failed": 0,
            "current_title": "",
            "started_at": _now_iso(),
            "finished_at": "",
            "message": "正在扫描 Emby 媒体库...",
        }

        try:
            client = self._resolve_emby_client()
            if client is None:
                msg = f"未找到可用的 Emby 服务器{f' ({self._emby_server})' if self._emby_server else ''}"
                self._task_status["message"] = msg
                logger.warning(msg)
                return {"success": False, "message": msg}

            selected_libs = list(self._libraries or [])
            if not selected_libs:
                msg = "尚未在配置中勾选任何 Emby 媒体库，已安全跳过"
                self._task_status["message"] = msg
                logger.warning(msg)
                return {"success": False, "message": msg}

            all_libs = client.list_libraries()
            target_libs = [lib for lib in all_libs if lib["name"] in selected_libs]
            if not target_libs:
                msg = f"在服务器 {client.name} 中未匹配到所选媒体库: {', '.join(selected_libs)}"
                self._task_status["message"] = msg
                logger.warning(msg)
                return {"success": False, "message": msg}

            # Phase 1: 扫描 Emby 选中媒体库并写入/刷新本地双库索引
            scanned_pairs: List[Tuple[Dict[str, Any], Optional[float], bool]] = []
            for lib in target_libs:
                if self._stop_event.is_set():
                    break
                for raw_item in client.iter_library_items(lib["id"], lib["name"]):
                    if self._stop_event.is_set():
                        break
                    item_id = str(raw_item.get("Id") or "").strip()
                    title = str(raw_item.get("Name") or "").strip()
                    if not item_id or not title:
                        continue
                    raw_type = str(raw_item.get("Type") or "").lower()
                    media_type = "TV" if raw_type == "series" else "MOVIE"
                    pids = raw_item.get("ProviderIds") or {}
                    tmdb_id = str(pids.get("Tmdb") or pids.get("tmdb") or "").strip()
                    imdb_id = str(pids.get("Imdb") or pids.get("imdb") or "").strip()
                    year = raw_item.get("ProductionYear")
                    try:
                        year_int = int(year) if year else None
                    except (TypeError, ValueError):
                        year_int = None

                    emby_rating: Optional[float] = None
                    if raw_item.get("CommunityRating") is not None:
                        try:
                            val = round(float(raw_item["CommunityRating"]), 1)
                            if val > 0:
                                emby_rating = val
                        except (TypeError, ValueError):
                            emby_rating = None

                    row, is_new = store.upsert_scanned_item(
                        emby_server=client.name,
                        item_id=item_id,
                        library_name=lib["name"],
                        title=title,
                        original_title=str(raw_item.get("OriginalTitle") or ""),
                        year=year_int,
                        media_type=media_type,
                        tmdb_id=tmdb_id,
                        imdb_id=imdb_id,
                        current_rating=emby_rating,
                    )
                    if is_new:
                        self._task_status["new_items"] += 1
                    scanned_pairs.append((row, emby_rating, is_new))

            self._task_status["total"] = len(scanned_pairs)
            self._task_status["phase"] = "updating"
            self._task_status["message"] = (
                f"已扫描 {len(scanned_pairs)} 部影片（新增 {self._task_status['new_items']} 部），正在同步评分..."
            )

            provider = (
                DoubanRatingProvider(
                    douban_cookie=self._douban_cookie,
                    request_interval_sec=self._request_interval,
                    stop_event=self._stop_event,
                )
                if effective_source == "douban"
                else None
            )

            # Phase 2: 逐片同步缺失分数并仅在需要变化时写回 Emby
            for row, emby_rating, is_new in scanned_pairs:
                if self._stop_event.is_set():
                    self._task_status["message"] = "任务已手动停止（已完成进度已自动保存）"
                    break

                item_id = row["item_id"]
                title = row["title"]
                lib_name = row["library_name"]
                media_type = row["media_type"]
                self._task_status["current_title"] = title
                self._task_status["processed"] += 1

                if effective_source == "douban":
                    need_fetch = self._is_douban_expired(row, self._update_interval)
                    douban_rating = row.get("douban_rating")
                    if need_fetch and provider is not None:
                        fetched_rating, douban_id, _src = provider.fetch_rating(
                            title=title,
                            original_title=row.get("original_title") or None,
                            year=row.get("year"),
                            media_type=media_type,
                            imdb_id=row.get("imdb_id") or None,
                        )
                        if self._stop_event.is_set():
                            self._task_status["message"] = "任务已手动停止（已完成进度已自动保存）"
                            break
                        if fetched_rating is not None:
                            store.save_douban_result(client.name, item_id, fetched_rating, douban_id, "ok")
                            douban_rating = fetched_rating
                        else:
                            store.save_douban_result(client.name, item_id, None, douban_id, "not_found")
                            douban_rating = None

                    if douban_rating is not None and float(douban_rating) > 0:
                        target_r = round(float(douban_rating), 1)
                        if sync_only and not is_new and row.get("active_source") != "douban":
                            # 仅同步新片模式下，已有片不强行覆盖当前激活源
                            self._task_status["skipped"] += 1
                            continue
                        if emby_rating is not None and abs(emby_rating - target_r) < 0.05:
                            store.mark_applied(client.name, item_id, "douban", target_r)
                            self._task_status["skipped"] += 1
                            continue
                        ok, err = client.update_community_rating(item_id, target_r)
                        if ok:
                            store.mark_applied(client.name, item_id, "douban", target_r)
                            store.add_history(
                                emby_server=client.name,
                                item_id=item_id,
                                library_name=lib_name,
                                title=title,
                                media_type=media_type,
                                rating=target_r,
                                rating_source="douban",
                                status="success",
                                description=f"切换为豆瓣评分: {target_r}",
                            )
                            self._task_status["updated"] += 1
                        else:
                            store.add_history(
                                emby_server=client.name,
                                item_id=item_id,
                                library_name=lib_name,
                                title=title,
                                media_type=media_type,
                                rating=None,
                                rating_source="douban",
                                status="error",
                                description=f"写入 Emby 失败: {err}",
                                error_message=err,
                            )
                            self._task_status["failed"] += 1
                    else:
                        # 豆瓣无评分时默认保留原 TMDB 分数不动
                        self._task_status["skipped"] += 1

                else:
                    # 切回 / 同步 TMDB 模式：绝不请求豆瓣
                    tmdb_rating = row.get("tmdb_rating")
                    if tmdb_rating is None and row.get("tmdb_id"):
                        looked_up = self._lookup_tmdb_rating_via_chain(row["tmdb_id"], media_type)
                        if looked_up is not None:
                            store.save_tmdb_rating(client.name, item_id, looked_up)
                            tmdb_rating = looked_up

                    if tmdb_rating is not None and float(tmdb_rating) > 0:
                        target_r = round(float(tmdb_rating), 1)
                        if sync_only and not is_new and row.get("active_source") != "tmdb":
                            self._task_status["skipped"] += 1
                            continue
                        if emby_rating is not None and abs(emby_rating - target_r) < 0.05:
                            store.mark_applied(client.name, item_id, "tmdb", target_r)
                            self._task_status["skipped"] += 1
                            continue
                        ok, err = client.update_community_rating(item_id, target_r)
                        if ok:
                            store.mark_applied(client.name, item_id, "tmdb", target_r)
                            store.add_history(
                                emby_server=client.name,
                                item_id=item_id,
                                library_name=lib_name,
                                title=title,
                                media_type=media_type,
                                rating=target_r,
                                rating_source="tmdb",
                                status="success",
                                description=f"恢复 TMDB 评分: {target_r}",
                            )
                            self._task_status["updated"] += 1
                        else:
                            store.add_history(
                                emby_server=client.name,
                                item_id=item_id,
                                library_name=lib_name,
                                title=title,
                                media_type=media_type,
                                rating=None,
                                rating_source="tmdb",
                                status="error",
                                description=f"恢复 TMDB 失败: {err}",
                                error_message=err,
                            )
                            self._task_status["failed"] += 1
                    else:
                        self._task_status["skipped"] += 1

            summary_msg = (
                f"完成：扫描 {self._task_status['total']} 部"
                f"（新增 {self._task_status['new_items']}），"
                f"更新 {self._task_status['updated']}，"
                f"跳过 {self._task_status['skipped']}，"
                f"失败 {self._task_status['failed']}"
            )
            if not self._stop_event.is_set():
                self._task_status["message"] = summary_msg

            if self._notify and (self._task_status["updated"] > 0 or self._task_status["failed"] > 0):
                self._send_summary_message(effective_source, summary_msg)

            logger.info(f"Emby评分管理：{summary_msg}")
            return {"success": True, "message": summary_msg, "status": dict(self._task_status)}
        finally:
            self._task_status["running"] = False
            self._task_status["phase"] = "idle"
            self._task_status["current_title"] = ""
            self._task_status["finished_at"] = _now_iso()
            self._run_lock.release()

    def _send_summary_message(self, source: str, summary_msg: str) -> None:
        try:
            source_label = "豆瓣评分" if source == "douban" else "TMDB评分"
            self.post_message(
                mtype=NotificationType.MediaServer,
                title=f"🎬 Emby评分管理 - {source_label}同步完成",
                text=summary_msg,
            )
        except Exception as exc:
            logger.error(f"发送汇总通知失败: {exc}")

    # ------------------------------------------------------------------ 远程命令与事件

    @staticmethod
    def get_command() -> List[Dict[str, Any]]:
        return [
            {
                "cmd": "/embyrating_update",
                "event": EventType.PluginAction,
                "desc": "同步并应用Emby评分",
                "category": "媒体管理",
                "data": {"action": "update_ratings"},
            },
            {
                "cmd": "/embyrating_switch_tmdb",
                "event": EventType.PluginAction,
                "desc": "切换到TMDB评分",
                "category": "媒体管理",
                "data": {"action": "switch_to_tmdb"},
            },
            {
                "cmd": "/embyrating_switch_douban",
                "event": EventType.PluginAction,
                "desc": "切换到豆瓣评分",
                "category": "媒体管理",
                "data": {"action": "switch_to_douban"},
            },
        ]

    @eventmanager.register(EventType.PluginAction)
    def handle_commands(self, event: Event) -> None:
        if not self._enabled or not event or not event.event_data:
            return
        action = event.event_data.get("action")
        if action == "update_ratings":
            self._start_background_task(target_source=self._rating_source, sync_only=False)
        elif action == "switch_to_tmdb":
            self._rating_source = "tmdb"
            self._update_config()
            self._start_background_task(target_source="tmdb", sync_only=False)
        elif action == "switch_to_douban":
            self._rating_source = "douban"
            self._update_config()
            self._start_background_task(target_source="douban", sync_only=False)

    # ------------------------------------------------------------------ API 路由（Vue 前端调用）

    def get_api(self) -> List[Dict[str, Any]]:
        return [
            {
                "path": "/config",
                "endpoint": self.get_config_api,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "获取插件配置",
            },
            {
                "path": "/config",
                "endpoint": self.set_config_api,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "保存插件配置",
            },
            {
                "path": "/libraries",
                "endpoint": self.get_libraries_api,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "读取 Emby 服务器与媒体库清单",
            },
            {
                "path": "/status",
                "endpoint": self.get_status_api,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "获取任务运行状态与双库统计",
            },
            {
                "path": "/ratings",
                "endpoint": self.get_ratings_api,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "分页查询本地双评分库",
            },
            {
                "path": "/switch",
                "endpoint": self.switch_source_api,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "切换激活评分源并扫描增量",
            },
            {
                "path": "/sync",
                "endpoint": self.sync_new_api,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "增量扫描新入库影片并补齐评分",
            },
            {
                "path": "/run",
                "endpoint": self.run_now_api,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "按当前配置立即全量同步",
            },
            {
                "path": "/stop",
                "endpoint": self.stop_task_api,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "停止当前评分同步任务",
            },
            {
                "path": "/history",
                "endpoint": self.get_history_api,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "分页获取评分变更历史",
            },
            {
                "path": "/history",
                "endpoint": self.clear_history_api,
                "methods": ["DELETE"],
                "auth": "bear",
                "summary": "清空评分变更历史",
            },
        ]

    def get_config_api(self) -> Dict[str, Any]:
        return {"success": True, "data": self._current_config_dict()}

    def set_config_api(self, config_data: dict) -> Dict[str, Any]:
        try:
            merged = self._current_config_dict()
            if isinstance(config_data, dict):
                for key in merged:
                    if key in config_data:
                        merged[key] = config_data[key]
            merged["libraries"] = self._normalize_libraries(merged.get("libraries"))
            merged["update_interval"] = self._normalize_interval(merged.get("update_interval"), 30)
            merged["request_interval"] = self._normalize_req_interval(merged.get("request_interval"), 0.8)
            self.update_config(merged)
            self.init_plugin(merged)
            return {"success": True, "message": "配置保存成功"}
        except Exception as exc:
            return {"success": False, "message": f"保存配置失败: {exc}"}

    def get_libraries_api(self, server: str = "") -> Dict[str, Any]:
        try:
            clients = EmbyRatingClient.discover_emby_clients()
            server_names = [c.name for c in clients]
            chosen_name = str(server or self._emby_server or (server_names[0] if server_names else "")).strip()
            chosen_client = next((c for c in clients if c.name == chosen_name), clients[0] if clients else None)
            libraries = chosen_client.list_libraries() if chosen_client else []
            return {
                "success": True,
                "data": {
                    "servers": server_names,
                    "selected_server": chosen_client.name if chosen_client else "",
                    "libraries": libraries,
                },
            }
        except Exception as exc:
            logger.error(f"读取 Emby 媒体库失败: {exc}")
            return {"success": False, "message": f"读取 Emby 媒体库失败: {exc}"}

    def get_status_api(self) -> Dict[str, Any]:
        try:
            store = self._get_store()
            server_filter = self._emby_server or None
            stats = store.get_stats(server=server_filter)
            return {
                "success": True,
                "data": {
                    "task": dict(self._task_status),
                    "stats": stats,
                    "config": self._current_config_dict(),
                },
            }
        except Exception as exc:
            return {"success": False, "message": f"获取状态失败: {exc}"}

    def get_ratings_api(
        self,
        limit: int = 20,
        offset: int = 0,
        search: str = "",
        library: str = "",
        media_type: str = "",
        douban_status: str = "",
    ) -> Dict[str, Any]:
        try:
            store = self._get_store()
            limit = min(max(int(limit or 20), 10), 100)
            offset = max(int(offset or 0), 0)
            rows, total = store.query_ratings(
                server=self._emby_server or None,
                library=str(library or ""),
                search=str(search or ""),
                media_type=str(media_type or ""),
                douban_status=str(douban_status or ""),
                limit=limit,
                offset=offset,
            )
            return {
                "success": True,
                "data": rows,
                "pagination": {
                    "total": total,
                    "offset": offset,
                    "limit": limit,
                    "has_more": (offset + len(rows)) < total,
                    "current_count": len(rows),
                },
            }
        except Exception as exc:
            return {"success": False, "message": f"查询双评分库失败: {exc}"}

    def switch_source_api(self, payload: Optional[dict] = None, source: str = "") -> Dict[str, Any]:
        target = str(source or (payload or {}).get("source") or "").strip().lower()
        if target not in ("tmdb", "douban"):
            return {"success": False, "message": "无效的评分源，仅支持 tmdb 或 douban"}
        self._rating_source = target
        self._update_config()
        started = self._start_background_task(target_source=target, sync_only=False)
        if not started:
            return {"success": False, "message": f"已保存评分源为 {target}，但当前有任务正在运行，请稍后点击运行"}
        label = "豆瓣评分" if target == "douban" else "TMDB评分"
        return {"success": True, "message": f"已切换为 {label}，正在扫描新增影片并应用评分"}

    def sync_new_api(self) -> Dict[str, Any]:
        started = self._start_background_task(target_source=self._rating_source, sync_only=True)
        if not started:
            return {"success": False, "message": "已有任务正在运行中，请勿重复启动"}
        return {"success": True, "message": "已启动增量扫描，正在补齐新入库影片评分"}

    def run_now_api(self) -> Dict[str, Any]:
        started = self._start_background_task(target_source=self._rating_source, sync_only=False)
        if not started:
            return {"success": False, "message": "已有任务正在运行中，请勿重复启动"}
        return {"success": True, "message": "评分同步与应用任务已启动"}

    def stop_task_api(self) -> Dict[str, Any]:
        self._stop_event.set()
        return {"success": True, "message": "已发送停止信号，当前影片处理完后将安全保存进度并停止"}

    def get_history_api(self, limit: int = 20, offset: int = 0) -> Dict[str, Any]:
        try:
            store = self._get_store()
            limit = min(max(int(limit or 20), 10), 100)
            offset = max(int(offset or 0), 0)
            rows, total = store.query_history(limit=limit, offset=offset)
            return {
                "success": True,
                "data": rows,
                "pagination": {
                    "total": total,
                    "offset": offset,
                    "limit": limit,
                    "has_more": (offset + len(rows)) < total,
                    "current_count": len(rows),
                },
            }
        except Exception as exc:
            return {"success": False, "message": f"获取历史记录失败: {exc}"}

    def clear_history_api(self) -> Dict[str, Any]:
        try:
            self._get_store().clear_history()
            return {"success": True, "message": "历史记录已清除"}
        except Exception as exc:
            return {"success": False, "message": f"清除历史记录失败: {exc}"}

    def get_form(self) -> Tuple[Optional[List[dict]], Dict[str, Any]]:
        return None, self._current_config_dict()

    def get_page(self) -> Optional[List[dict]]:
        return None

    @staticmethod
    def get_render_mode() -> Tuple[str, Optional[str]]:
        return "vue", "dist/assets"
