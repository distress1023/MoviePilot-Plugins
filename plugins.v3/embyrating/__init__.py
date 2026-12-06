import json
import os
import platform
import re
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from xml.dom import minidom

from apscheduler.triggers.cron import CronTrigger
from watchdog.events import FileSystemEventHandler
from watchdog.observers.polling import PollingObserver

from app.chain.media import MediaChain
from app.core.event import Event, eventmanager
from app.core.metainfo import MetaInfo, MetaInfoPath
from app.log import logger
from app.plugins import _PluginBase
from app.schemas import FileItem
from app.schemas.types import EventType, MediaType

try:
    from app.chain.scraping import ScrapingChain
except ImportError:  # pragma: no cover
    ScrapingChain = None

try:
    from app.chain.douban import DoubanChain
except ImportError:  # pragma: no cover
    DoubanChain = None

try:
    from app.helper.mediaserver import MediaServerHelper
except ImportError:  # pragma: no cover
    MediaServerHelper = None

try:
    from app.schemas.types import MessageType as NotificationType
except ImportError:  # pragma: no cover
    from app.schemas import NotificationType

from .DoubanHelper import DoubanHelper


class NFOFileHandler(FileSystemEventHandler):
    """NFO文件监控处理器（支持新建与重命名移入）。"""

    _IGNORED_NAMES = {"fanart.nfo", "poster.nfo", "banner.nfo", "thumb.nfo"}

    def __init__(self, emby_rating_instance: "EmbyRating"):
        super().__init__()
        self.emby_rating = emby_rating_instance

    def _process_event_path(self, raw_path: Optional[str]) -> None:
        if not raw_path:
            return
        file_path = Path(raw_path)
        if file_path.suffix.lower() != ".nfo":
            return
        if file_path.name.lower() in self._IGNORED_NAMES:
            return
        if self.emby_rating._is_self_written(file_path):
            logger.debug(f"跳过插件自身写入触发的 NFO 事件: {file_path}")
            return

        logger.info(f"检测到新 NFO 文件: {file_path}")
        try:
            self.emby_rating._handle_new_nfo_file(file_path)
        except Exception as exc:
            logger.error(f"处理新 NFO 文件失败 ({file_path}): {exc}")

    def on_created(self, event):
        if event.is_directory:
            return
        self._process_event_path(getattr(event, "src_path", None))

    def on_moved(self, event):
        if event.is_directory:
            return
        self._process_event_path(getattr(event, "dest_path", None))


class EmbyRating(_PluginBase):
    """Emby 评分管理插件（MoviePilot v3 适配版）。"""

    plugin_name = "Emby评分管理"
    plugin_desc = "修改Emby媒体评分，支持豆瓣评分和TMDB评分切换（MP v3 适配版）"
    plugin_icon = "https://raw.githubusercontent.com/distress1023/MoviePilot-Plugins/main/icons/emby_rating.png"
    plugin_version = "1.0.0"
    plugin_author = "distress1023"
    author_url = "https://github.com/distress1023"
    plugin_config_prefix = "embyrating_"
    plugin_order = 20
    auth_level = 1

    MEDIA_EXTENSIONS = {".mkv", ".mp4", ".avi", ".mov", ".wmv", ".flv", ".webm", ".strm"}

    _enabled: bool = False
    _cron: Optional[str] = None
    _notify: bool = False
    _onlyonce: bool = False
    _rating_source: str = "tmdb"
    _update_interval: int = 7
    _auto_scrape: bool = True
    _cache_enabled: bool = True
    _media_dirs: str = ""
    _refresh_library: bool = True
    _douban_cookie: str = ""
    _file_monitor_enabled: bool = False

    def __init__(self):
        super().__init__()
        self._ensure_runtime_state()

    def _ensure_runtime_state(self) -> None:
        """惰性初始化实例级可变状态，兼容直接 __new__ 的单元测试。"""
        if not hasattr(self, "_history_lock") or self._history_lock is None:
            self._history_lock = threading.Lock()
        if not hasattr(self, "_run_lock") or self._run_lock is None:
            self._run_lock = threading.Lock()
        if not hasattr(self, "_cache_lock") or self._cache_lock is None:
            self._cache_lock = threading.Lock()
        if not hasattr(self, "_helper_lock") or self._helper_lock is None:
            self._helper_lock = threading.Lock()
        if not hasattr(self, "_stop_event") or self._stop_event is None:
            self._stop_event = threading.Event()
        if not hasattr(self, "_self_written_nfo") or self._self_written_nfo is None:
            self._self_written_nfo: Dict[str, float] = {}
        if not hasattr(self, "_file_observers") or self._file_observers is None:
            self._file_observers: List[Any] = []
        if not hasattr(self, "_rating_cache") or self._rating_cache is None:
            self._rating_cache: Dict[str, Dict[str, Any]] = {}
        if not hasattr(self, "_monitor_thread"):
            self._monitor_thread: Optional[threading.Thread] = None
        if not hasattr(self, "_monitor_stop_event"):
            self._monitor_stop_event: Optional[threading.Event] = None
        if not hasattr(self, "_douban_helper"):
            self._douban_helper: Optional[DoubanHelper] = None
        if not hasattr(self, "_history_file"):
            self._history_file: Optional[Path] = None

    @staticmethod
    def _normalize_interval(value: Any, default: int = 7) -> int:
        try:
            iv = int(value)
            return iv if iv >= 1 else 1
        except (TypeError, ValueError):
            return default

    @staticmethod
    def _normalize_media_type(media_type: Any) -> str:
        """统一将 MediaType 枚举/中英文字符串归并为 MOVIE / TV / UNKNOWN。"""
        if media_type is None:
            return "UNKNOWN"
        if isinstance(media_type, MediaType):
            if media_type == MediaType.MOVIE:
                return "MOVIE"
            if media_type == MediaType.TV:
                return "TV"
        raw = str(media_type).strip()
        if not raw:
            return "UNKNOWN"
        if "." in raw:
            raw = raw.split(".")[-1].strip()
        upper = raw.upper()
        if upper in ("MOVIE", "MOVIES", "FILM") or raw == "电影":
            return "MOVIE"
        if upper in ("TV", "TELEVISION", "SERIES", "SHOW", "TVSHOW", "TV_SHOW", "EPISODE") or raw == "电视剧":
            return "TV"
        return "UNKNOWN"

    @staticmethod
    def _is_season_dirname(name: str) -> bool:
        lower = (name or "").strip().lower()
        return "season" in lower or (lower.startswith("s") and len(lower) > 1 and lower[1:].isdigit())

    def _choose_observer(self, force_polling: bool = False):
        if force_polling:
            return PollingObserver()
        sys_name = platform.system()
        try:
            if sys_name == "Linux":
                from watchdog.observers.inotify import InotifyObserver
                return InotifyObserver()
            if sys_name == "Darwin":
                from watchdog.observers.fsevents import FSEventsObserver
                return FSEventsObserver()
            if sys_name == "Windows":
                from watchdog.observers.read_directory_changes import WindowsApiObserver
                return WindowsApiObserver()
        except Exception as exc:
            logger.warning(f"加载原生文件监控失败 ({exc})，降级使用 PollingObserver")
        return PollingObserver()

    def init_plugin(self, config: dict = None) -> None:
        """初始化插件配置与后台监控服务。"""
        self._ensure_runtime_state()
        if self._history_file is None:
            self._history_file = Path(self.get_data_path()) / "rating_history.json"

        self.stop_service()

        if config is not None:
            self._enabled = bool(config.get("enabled", False))
            self._cron = (config.get("cron") or "").strip() or None
            self._notify = bool(config.get("notify", False))
            self._onlyonce = bool(config.get("onlyonce", False))
            source = str(config.get("rating_source", "tmdb") or "tmdb").strip().lower()
            self._rating_source = source if source in ("tmdb", "douban") else "tmdb"
            self._update_interval = self._normalize_interval(config.get("update_interval", 7), default=7)
            self._auto_scrape = bool(config.get("auto_scrape", True))
            self._media_dirs = str(config.get("media_dirs", "") or "")
            if hasattr(self, "_parsed_media_dirs"):
                delattr(self, "_parsed_media_dirs")
            self._refresh_library = bool(config.get("refresh_library", True))
            self._douban_cookie = str(config.get("douban_cookie", "") or "")
            self._file_monitor_enabled = bool(config.get("file_monitor_enabled", False))
            self._douban_helper = None

        self._load_cache_data()

        if self._enabled:
            if self._file_monitor_enabled and self._rating_source == "douban":
                self._start_file_monitor()

            if self._onlyonce:
                self._onlyonce = False
                self._update_config()
                self._start_background_run()

        logger.info("Emby评分管理插件初始化完成")

    def _start_background_run(self) -> bool:
        """在后台守护线程中启动一次全量更新（防重入）。"""
        self._ensure_runtime_state()
        if self._run_lock.locked():
            logger.info("Emby评分更新任务已在运行中，忽略重复触发")
            return False
        thread = threading.Thread(
            target=self.update_all_ratings,
            name="EmbyRating-Worker",
            daemon=True,
        )
        thread.start()
        return True

    def get_state(self) -> bool:
        return bool(self._enabled)

    def _current_config_dict(self) -> Dict[str, Any]:
        return {
            "enabled": bool(self._enabled),
            "cron": self._cron or "",
            "notify": bool(self._notify),
            "onlyonce": bool(self._onlyonce),
            "rating_source": self._rating_source,
            "update_interval": int(self._update_interval),
            "auto_scrape": bool(self._auto_scrape),
            "media_dirs": self._media_dirs,
            "refresh_library": bool(self._refresh_library),
            "douban_cookie": self._douban_cookie,
            "file_monitor_enabled": bool(self._file_monitor_enabled),
        }

    def _update_config(self) -> None:
        self.update_config(self._current_config_dict())

    def get_service(self) -> List[Dict[str, Any]]:
        """注册 MoviePilot v3 原生定时任务。"""
        if not self.get_state() or not self._cron:
            return []
        try:
            trigger = CronTrigger.from_crontab(self._cron)
            return [
                {
                    "id": "EmbyRatingUpdate",
                    "name": "Emby评分定时更新",
                    "trigger": trigger,
                    "func": self.update_all_ratings,
                    "kwargs": {},
                }
            ]
        except Exception as exc:
            logger.error(f"定时任务 Cron 表达式无效 ({self._cron}): {exc}")
            return []

    def stop_service(self) -> None:
        """停止后台监控与运行中任务。"""
        self._ensure_runtime_state()
        self._stop_event.set()
        try:
            self._stop_file_monitor()
        except Exception as exc:
            logger.error(f"停止文件监控失败: {exc}")
        try:
            self._stop_monitor_thread()
        except Exception as exc:
            logger.error(f"停止监控线程失败: {exc}")

    # ------------------------------------------------------------------ 媒体目录与别名解析

    def _parse_media_dir_entries(self) -> List[Dict[str, Optional[str]]]:
        """解析 `路径[#服务器名[#别名]]` 多行配置。"""
        entries: List[Dict[str, Optional[str]]] = []
        if not self._media_dirs:
            return entries
        for raw_line in self._media_dirs.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            parts = [p.strip() for p in line.split("#", 2)]
            path_part = parts[0]
            if not path_part:
                continue
            server_part = parts[1] if len(parts) >= 2 and parts[1] else None
            alias_part = parts[2] if len(parts) >= 3 and parts[2] else None
            entries.append(
                {
                    "path": path_part,
                    "server": server_part,
                    "alias": alias_part,
                }
            )
        return entries

    def _match_dir_entry(self, file_path: Optional[str]) -> Optional[Dict[str, Optional[str]]]:
        """按最长路径前缀匹配所属媒体目录配置条目。"""
        if not file_path:
            return None
        entries = self._parse_media_dir_entries()
        if not entries:
            return None

        target_path = Path(str(file_path))
        try:
            target_resolved = target_path.resolve(strict=False)
        except Exception:
            target_resolved = target_path

        best_entry: Optional[Dict[str, Optional[str]]] = None
        best_len = -1
        for entry in entries:
            cfg_str = entry["path"] or ""
            cfg_path = Path(cfg_str)
            try:
                cfg_resolved = cfg_path.resolve(strict=False)
            except Exception:
                cfg_resolved = cfg_path

            matched = False
            try:
                matched = target_resolved.is_relative_to(cfg_resolved)
            except Exception:
                matched = False

            if not matched:
                norm_target = os.path.normpath(str(target_path))
                norm_cfg = os.path.normpath(cfg_str).rstrip("\\/")
                matched = norm_target == norm_cfg or norm_target.startswith(norm_cfg + os.sep)

            if matched:
                cand_len = len(str(cfg_resolved))
                if cand_len > best_len:
                    best_len = cand_len
                    best_entry = entry
        return best_entry

    def _get_directory_alias(self, file_path: Optional[str]) -> Optional[str]:
        entry = self._match_dir_entry(file_path)
        return entry.get("alias") if entry else None

    def _get_server_for_path(self, file_path: Optional[str]) -> Optional[str]:
        entry = self._match_dir_entry(file_path)
        return entry.get("server") if entry else None

    def _get_media_servers_from_config(self) -> set:
        return {
            entry["server"]
            for entry in self._parse_media_dir_entries()
            if entry.get("server")
        }

    # ------------------------------------------------------------------ 历史与缓存

    def _get_history_path(self) -> Path:
        if self._history_file is None:
            self._history_file = Path(self.get_data_path()) / "rating_history.json"
        return self._history_file

    def _load_history_records(self) -> List[Dict[str, Any]]:
        history_path = self._get_history_path()
        try:
            if not history_path.exists():
                return []
            content = history_path.read_text(encoding="utf-8").strip()
            if not content:
                return []
            data = json.loads(content)
            return data if isinstance(data, list) else []
        except json.JSONDecodeError as exc:
            logger.error(f"历史记录 JSON 格式错误: {exc}")
            try:
                backup_file = history_path.with_suffix(".json.backup")
                if backup_file.exists():
                    backup_file.unlink()
                history_path.rename(backup_file)
            except Exception as backup_exc:
                logger.error(f"备份损坏历史文件失败: {backup_exc}")
            try:
                self._write_text_atomic(history_path, "[]")
            except Exception as create_exc:
                logger.error(f"重建空历史文件失败: {create_exc}")
            return []
        except Exception as exc:
            logger.error(f"加载历史记录失败: {exc}")
            return []

    def _save_history_records_batch(self, new_records: List[Dict[str, Any]]) -> None:
        if not new_records:
            return
        with self._history_lock:
            history_data = self._load_history_records()
            history_data.extend(new_records)
            if len(history_data) > 1000:
                history_data = history_data[-1000:]
            try:
                payload = json.dumps(history_data, ensure_ascii=False, indent=2)
                self._write_text_atomic(self._get_history_path(), payload)
            except Exception as exc:
                logger.error(f"保存历史记录失败: {exc}")

    def _save_history_record(self, record: Dict[str, Any]) -> None:
        self._save_history_records_batch([record])

    def _build_success_record(
        self,
        title: str,
        rating: Any,
        source: str,
        media_type: Any,
        file_path: Optional[str] = None,
        directory_alias: Optional[str] = None,
    ) -> Dict[str, Any]:
        if directory_alias is None and file_path:
            directory_alias = self._get_directory_alias(file_path)
        return {
            "title": title,
            "rating": rating,
            "rating_source": source,
            "media_type": self._normalize_media_type(media_type),
            "status": "success",
            "timestamp": datetime.now().isoformat(),
            "description": f"评分更新成功: {rating} ({source})",
            "directory_alias": directory_alias,
        }

    def _build_failed_record(
        self,
        title: str,
        reason: str,
        media_type: Any,
        file_path: Optional[str] = None,
        directory_alias: Optional[str] = None,
    ) -> Dict[str, Any]:
        if directory_alias is None and file_path:
            directory_alias = self._get_directory_alias(file_path)
        return {
            "title": title,
            "rating": None,
            "rating_source": self._rating_source,
            "media_type": self._normalize_media_type(media_type),
            "status": "error",
            "timestamp": datetime.now().isoformat(),
            "description": f"评分更新失败: {reason}",
            "error_message": reason,
            "directory_alias": directory_alias,
        }

    def _add_success_record(
        self,
        title: str,
        rating: Any,
        source: str,
        media_type: Any,
        file_path: Optional[str] = None,
        directory_alias: Optional[str] = None,
    ) -> None:
        self._save_history_record(
            self._build_success_record(title, rating, source, media_type, file_path, directory_alias)
        )

    def _add_failed_record(
        self,
        title: str,
        reason: str,
        media_type: Any,
        file_path: Optional[str] = None,
        directory_alias: Optional[str] = None,
    ) -> None:
        self._save_history_record(
            self._build_failed_record(title, reason, media_type, file_path, directory_alias)
        )

    def _cleanup_cache(self) -> None:
        try:
            current_time = time.time()
            max_cache_age = self._update_interval * 24 * 3600 * 2
            with self._cache_lock:
                expired_keys = [
                    k for k, v in self._rating_cache.items()
                    if current_time - v.get("last_update", 0) > max_cache_age
                ]
                for key in expired_keys:
                    del self._rating_cache[key]
                if expired_keys:
                    logger.info(f"清理了 {len(expired_keys)} 个过期评分缓存")
            self._save_cache_data()
        except Exception as exc:
            logger.error(f"清理缓存失败: {exc}")

    def _load_cache_data(self) -> None:
        try:
            cache_data = self.get_data("rating_cache")
            if isinstance(cache_data, dict):
                with self._cache_lock:
                    self._rating_cache = cache_data
            self._cleanup_cache()
        except Exception as exc:
            logger.error(f"加载缓存数据失败: {exc}")

    def _save_cache_data(self) -> None:
        try:
            with self._cache_lock:
                snapshot = dict(self._rating_cache)
            self.save_data("rating_cache", snapshot)
        except Exception as exc:
            logger.error(f"保存缓存数据失败: {exc}")

    def get_media_key(
        self, title: str, year: Optional[int] = None, media_type: Any = None
    ) -> str:
        parts = [title]
        if year:
            parts.append(str(year))
        norm_type = self._normalize_media_type(media_type)
        if media_type is not None and norm_type != "UNKNOWN":
            parts.append(norm_type)
        return "|".join(parts)

    # ------------------------------------------------------------------ XML / NFO 读写

    def _read_nfo_xml(self, nfo_path: Path) -> Optional[ET.Element]:
        content: Optional[str] = None
        for enc in ("utf-8", "utf-8-sig", "gbk"):
            try:
                content = nfo_path.read_text(encoding=enc)
                break
            except UnicodeDecodeError:
                continue
            except Exception as exc:
                logger.error(f"读取 NFO 文件失败 ({nfo_path}): {exc}")
                return None
        if content is None:
            logger.error(f"无法识别 NFO 文件编码: {nfo_path}")
            return None
        try:
            return ET.fromstring(content)
        except ET.ParseError as exc:
            logger.error(f"XML 解析失败 ({nfo_path}): {exc}")
            return None

    @staticmethod
    def _write_text_atomic(target_path: Path, text: str) -> None:
        target_path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(
            prefix=f".{target_path.name}.",
            suffix=".tmp",
            dir=str(target_path.parent),
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(text)
                fh.flush()
            os.replace(tmp_name, target_path)
        except Exception:
            try:
                if os.path.exists(tmp_name):
                    os.unlink(tmp_name)
            except OSError:
                pass
            raise

    def _write_nfo_atomic(self, nfo_path: Path, xml_str: str) -> None:
        self._ensure_runtime_state()
        self._write_text_atomic(nfo_path, xml_str)
        try:
            key = str(nfo_path.resolve(strict=False))
        except Exception:
            key = str(nfo_path)
        now = time.time()
        self._self_written_nfo[key] = now
        # 清理超过 30 秒的自身写入防抖记录
        stale = [k for k, ts in self._self_written_nfo.items() if now - ts > 30.0]
        for k in stale:
            self._self_written_nfo.pop(k, None)

    def _is_self_written(self, file_path: Path, window_sec: float = 5.0) -> bool:
        self._ensure_runtime_state()
        try:
            key = str(file_path.resolve(strict=False))
        except Exception:
            key = str(file_path)
        ts = self._self_written_nfo.get(key)
        if ts is None:
            return False
        if time.time() - ts <= window_sec:
            return True
        self._self_written_nfo.pop(key, None)
        return False

    def format_xml(self, root: ET.Element) -> str:
        try:
            xml_str = minidom.parseString(ET.tostring(root, encoding="unicode")).toprettyxml(indent="  ")
            lines = xml_str.split("\n")
            formatted_lines: List[str] = []
            for i, line in enumerate(lines):
                if line.strip():
                    formatted_lines.append(line)
                elif 0 < i < len(lines) - 1:
                    prev_line = lines[i - 1].strip()
                    next_line = lines[i + 1].strip()
                    if (
                        prev_line.startswith("<") and prev_line.endswith(">")
                        and next_line.startswith("<") and next_line.endswith(">")
                    ):
                        formatted_lines.append("")
            return "\n".join(formatted_lines)
        except Exception as exc:
            logger.error(f"XML 格式化失败: {exc}")
            return ET.tostring(root, encoding="unicode", xml_declaration=True)

    @staticmethod
    def find_elem_ignore_ns(root: ET.Element, tag_name: str) -> Optional[ET.Element]:
        target_lower = tag_name.lower().strip()
        for elem in root.iter():
            local_tag = elem.tag.split("}", 1)[-1].lower().strip()
            if local_tag == target_lower:
                return elem
        return None

    # ------------------------------------------------------------------ 评分读写与切换

    def get_tmdb_rating_from_nfo(self, nfo_path: Path) -> Optional[float]:
        root = self._read_nfo_xml(nfo_path)
        if root is None:
            return None
        emby_rating_elem = root.find("EmbyRating")
        if emby_rating_elem is not None:
            tmdb_elem = emby_rating_elem.find("tmdb")
            if tmdb_elem is not None and tmdb_elem.text and tmdb_elem.text.strip().lower() != "none":
                try:
                    return float(tmdb_elem.text)
                except ValueError:
                    pass
        rating_elem = root.find("rating")
        if rating_elem is not None and rating_elem.text:
            try:
                return float(rating_elem.text)
            except ValueError:
                pass
        return None

    def backup_tmdb_rating(self, nfo_path: Path, media_key: str) -> None:
        """备份原始 TMDB 评分到 <EmbyRating><tmdb>。"""
        root = self._read_nfo_xml(nfo_path)
        if root is None:
            return

        emby_rating_elem = root.find("EmbyRating")
        if emby_rating_elem is None:
            emby_rating_elem = ET.SubElement(root, "EmbyRating")

        tmdb_elem = emby_rating_elem.find("tmdb")
        if tmdb_elem is not None and tmdb_elem.text:
            return

        current_rating: Optional[float] = None
        rating_elem = root.find("rating")
        if rating_elem is not None and rating_elem.text:
            try:
                current_rating = float(rating_elem.text)
            except ValueError:
                pass

        if tmdb_elem is None:
            tmdb_elem = ET.SubElement(emby_rating_elem, "tmdb")

        if current_rating is None:
            tmdb_elem.text = "none"
            logger.info(f"原 NFO 无评分，备份为 none: {nfo_path}")
        else:
            tmdb_elem.text = str(current_rating)
            logger.info(f"备份 TMDB 评分: {media_key} = {current_rating}")

        update_elem = emby_rating_elem.find("update")
        if update_elem is None:
            update_elem = ET.SubElement(emby_rating_elem, "update")
        update_elem.text = datetime.now().strftime("%Y-%m-%d")

        try:
            self._write_nfo_atomic(nfo_path, self.format_xml(root))
        except Exception as exc:
            logger.error(f"保存 NFO 备份失败 ({nfo_path}): {exc}")

    def _get_douban_helper(self) -> DoubanHelper:
        with self._helper_lock:
            if self._douban_helper is None:
                self._douban_helper = DoubanHelper(user_cookie=self._douban_cookie)
            return self._douban_helper

    def _get_douban_rating_via_chain(
        self, title: str, year: Optional[int] = None, media_type: Any = MediaType.MOVIE
    ) -> Optional[float]:
        """当网页抓取无果时，回退尝试 MoviePilot v3 内置 DoubanChain。"""
        if DoubanChain is None:
            return None
        try:
            chain = DoubanChain()
            meta = MetaInfo(title=str(title))
            if year:
                meta.year = str(year)
            norm_type = self._normalize_media_type(media_type)
            if norm_type == "MOVIE":
                meta.type = MediaType.MOVIE
            elif norm_type == "TV":
                meta.type = MediaType.TV

            info = None
            if hasattr(chain, "match_doubaninfo"):
                info = chain.match_doubaninfo(name=str(title), year=str(year) if year else None, mtype=meta.type)
            if not info and hasattr(chain, "search_medias"):
                medias = chain.search_medias(meta)
                if medias:
                    info = medias[0]

            if info:
                vote = getattr(info, "vote_average", None) or getattr(info, "rating", None)
                if vote and float(vote) > 0:
                    return float(vote)
        except Exception as exc:
            logger.debug(f"DoubanChain 回退获取评分异常 ({title}): {exc}")
        return None

    def get_douban_rating(
        self, title: str, year: Optional[int] = None, media_type: Any = MediaType.MOVIE
    ) -> Optional[float]:
        """获取豆瓣评分（优先缓存，再网页搜索 + MP DoubanChain 回退）。"""
        try:
            cache_key = self.get_media_key(title, year, media_type)
            if self._cache_enabled:
                with self._cache_lock:
                    cache_data = self._rating_cache.get(cache_key)
                if cache_data:
                    last_update = cache_data.get("last_update", 0)
                    if time.time() - last_update < self._update_interval * 24 * 3600:
                        logger.info(f"使用缓存豆瓣评分: {title} = {cache_data['rating']}")
                        return cache_data["rating"]

            rating: Optional[float] = None
            helper = self._get_douban_helper()
            found_title, subject_id, score = helper.get_subject_id(title, year=year)
            if subject_id and score and score != "0":
                try:
                    val = float(score)
                    if val > 0:
                        rating = val
                except (ValueError, TypeError):
                    rating = None

            if rating is None:
                rating = self._get_douban_rating_via_chain(title, year=year, media_type=media_type)

            if rating is not None and rating > 0:
                if self._cache_enabled:
                    with self._cache_lock:
                        self._rating_cache[cache_key] = {
                            "rating": rating,
                            "last_update": time.time(),
                        }
                logger.info(
                    f"获取豆瓣评分成功: {title} = {rating}"
                    + (f" (找到: {found_title})" if found_title else " (MP内置兜底)")
                )
                return rating

            logger.warning(f"未找到豆瓣评分: {title}")
            return None
        except Exception as exc:
            logger.error(f"获取豆瓣评分失败 ({title}): {exc}")
            return None

    def should_skip_rating_update(self, nfo_path: Path, rating_source: str) -> bool:
        if rating_source != "douban":
            return False
        root = self._read_nfo_xml(nfo_path)
        if root is None:
            return False
        emby_rating_elem = root.find("EmbyRating")
        if emby_rating_elem is None:
            return False
        current_source_elem = emby_rating_elem.find("rating_source")
        if current_source_elem is None or current_source_elem.text != rating_source:
            return False
        update_elem = emby_rating_elem.find("update")
        if update_elem is None or not update_elem.text:
            return False
        try:
            last_update = datetime.strptime(update_elem.text.strip(), "%Y-%m-%d")
            return (datetime.now() - last_update).days < self._update_interval
        except ValueError:
            return False

    def get_existing_douban_rating(self, nfo_path: Path) -> Optional[float]:
        root = self._read_nfo_xml(nfo_path)
        if root is None:
            return None
        emby_rating_elem = root.find("EmbyRating")
        if emby_rating_elem is None:
            return None
        douban_elem = emby_rating_elem.find("douban")
        if douban_elem is None or not douban_elem.text:
            return None
        try:
            rating = float(douban_elem.text)
            return rating if rating > 0 else None
        except ValueError:
            return None

    def is_existing_douban_rating_valid(self, nfo_path: Path) -> bool:
        root = self._read_nfo_xml(nfo_path)
        if root is None:
            return False
        emby_rating_elem = root.find("EmbyRating")
        if emby_rating_elem is None:
            return False
        douban_elem = emby_rating_elem.find("douban")
        if douban_elem is None or not douban_elem.text:
            return False
        try:
            if float(douban_elem.text) <= 0:
                return False
        except ValueError:
            return False
        update_elem = emby_rating_elem.find("update")
        if update_elem is None or not update_elem.text:
            return False
        try:
            last_update = datetime.strptime(update_elem.text.strip(), "%Y-%m-%d")
            return (datetime.now() - last_update).days < self._update_interval
        except ValueError:
            return False

    def update_nfo_rating(
        self,
        nfo_path: Path,
        new_rating: float,
        rating_source: str = "douban",
        title: Optional[str] = None,
        media_type: Any = None,
        results_bucket: Optional[Dict[str, List[Dict[str, Any]]]] = None,
    ) -> bool:
        if self.should_skip_rating_update(nfo_path, rating_source):
            logger.info(f"跳过评分更新: {nfo_path}")
            if title and results_bucket is not None:
                results_bucket["skipped"].append(
                    {
                        "title": title,
                        "reason": "距离上次更新时间过短",
                        "media_type": self._normalize_media_type(media_type),
                    }
                )
            return True
        return self._update_nfo_rating_direct(nfo_path, new_rating, rating_source)

    def _update_nfo_rating_direct(
        self, nfo_path: Path, new_rating: float, rating_source: str = "douban"
    ) -> bool:
        root = self._read_nfo_xml(nfo_path)
        if root is None:
            return False

        emby_rating_elem = root.find("EmbyRating")
        if emby_rating_elem is None:
            emby_rating_elem = ET.SubElement(root, "EmbyRating")

        if rating_source == "douban":
            tmdb_elem = emby_rating_elem.find("tmdb")
            if tmdb_elem is None:
                traditional_rating_elem = root.find("rating")
                if traditional_rating_elem is not None and traditional_rating_elem.text:
                    try:
                        original_rating = float(traditional_rating_elem.text)
                        if original_rating > 0 and abs(original_rating - new_rating) > 0.1:
                            tmdb_elem = ET.SubElement(emby_rating_elem, "tmdb")
                            tmdb_elem.text = str(original_rating)
                    except (ValueError, TypeError):
                        pass

        rating_elem = emby_rating_elem.find(rating_source)
        if rating_elem is None:
            rating_elem = ET.SubElement(emby_rating_elem, rating_source)
        rating_elem.text = str(new_rating)

        rating_source_elem = emby_rating_elem.find("rating_source")
        if rating_source_elem is None:
            rating_source_elem = ET.SubElement(emby_rating_elem, "rating_source")
        rating_source_elem.text = rating_source

        traditional_rating_elem = root.find("rating")
        if traditional_rating_elem is None:
            traditional_rating_elem = ET.SubElement(root, "rating")
        traditional_rating_elem.text = str(new_rating)

        update_elem = emby_rating_elem.find("update")
        if update_elem is None:
            update_elem = ET.SubElement(emby_rating_elem, "update")
        update_elem.text = datetime.now().strftime("%Y-%m-%d")

        try:
            self._write_nfo_atomic(nfo_path, self.format_xml(root))
            logger.info(f"更新 NFO 评分成功: {nfo_path} = {new_rating} ({rating_source})")
            return True
        except Exception as exc:
            logger.error(f"保存 NFO 文件失败 ({nfo_path}): {exc}")
            return False

    def restore_tmdb_rating(self, nfo_path: Path, media_key: str) -> Optional[float]:
        """从 <EmbyRating><tmdb> 恢复 TMDB 评分，无原评分时移除 <rating> 并落盘返回 0.0。"""
        root = self._read_nfo_xml(nfo_path)
        if root is None:
            return None

        emby_rating_elem = root.find("EmbyRating")
        if emby_rating_elem is None:
            logger.warning(f"未找到 EmbyRating 标签: {media_key}")
            return None

        tmdb_elem = emby_rating_elem.find("tmdb")
        tmdb_text = (tmdb_elem.text or "").strip() if tmdb_elem is not None else ""

        if not tmdb_text or tmdb_text.lower() == "none":
            if tmdb_elem is None:
                tmdb_elem = ET.SubElement(emby_rating_elem, "tmdb")
            tmdb_elem.text = "none"

            for elem in list(root.findall("rating")):
                root.remove(elem)

            rating_source_elem = emby_rating_elem.find("rating_source")
            if rating_source_elem is None:
                rating_source_elem = ET.SubElement(emby_rating_elem, "rating_source")
            rating_source_elem.text = "tmdb"

            update_elem = emby_rating_elem.find("update")
            if update_elem is None:
                update_elem = ET.SubElement(emby_rating_elem, "update")
            update_elem.text = datetime.now().strftime("%Y-%m-%d")

            try:
                self._write_nfo_atomic(nfo_path, self.format_xml(root))
                logger.info(f"恢复 TMDB 状态成功（原无评分，已移除 rating 标签）: {media_key}")
                return 0.0
            except Exception as exc:
                logger.error(f"保存 NFO 文件失败 ({nfo_path}): {exc}")
                return None

        try:
            rating = float(tmdb_text)
        except ValueError:
            logger.error(f"TMDB 评分备份格式无效: {tmdb_text}")
            return None

        traditional_rating_elem = root.find("rating")
        if traditional_rating_elem is None:
            traditional_rating_elem = ET.SubElement(root, "rating")
        traditional_rating_elem.text = str(rating)

        rating_source_elem = emby_rating_elem.find("rating_source")
        if rating_source_elem is None:
            rating_source_elem = ET.SubElement(emby_rating_elem, "rating_source")
        rating_source_elem.text = "tmdb"

        update_elem = emby_rating_elem.find("update")
        if update_elem is None:
            update_elem = ET.SubElement(emby_rating_elem, "update")
        update_elem.text = datetime.now().strftime("%Y-%m-%d")

        try:
            self._write_nfo_atomic(nfo_path, self.format_xml(root))
            logger.info(f"恢复 TMDB 评分成功: {media_key} = {rating}")
            return rating
        except Exception as exc:
            logger.error(f"保存 NFO 文件失败 ({nfo_path}): {exc}")
            return None

    # ------------------------------------------------------------------ 媒体服务器刷新 (MP v3)

    def _refresh_media_servers(self, server_names: set) -> None:
        if not self._refresh_library or not server_names:
            return

        if MediaServerHelper is not None:
            try:
                helper = MediaServerHelper()
                services = helper.get_services(name_filters=list(server_names))
                if services:
                    for server_name in server_names:
                        service_info = services.get(server_name)
                        if not service_info or not getattr(service_info, "instance", None):
                            logger.warning(f"未找到媒体服务器实例: {server_name}")
                            continue
                        instance = service_info.instance
                        if hasattr(instance, "is_inactive") and instance.is_inactive():
                            logger.warning(f"媒体服务器未连接: {server_name}")
                            continue
                        if hasattr(instance, "refresh_root_library"):
                            ok = instance.refresh_root_library()
                            if ok:
                                logger.info(f"成功刷新媒体库: {server_name}")
                            else:
                                logger.warning(f"刷新媒体库失败: {server_name}")
                    return
            except Exception as exc:
                logger.warning(f"通过 MediaServerHelper 刷新失败 ({exc})，尝试降级 ModuleManager")

        try:
            from app.core.module import ModuleManager
            from app.schemas.types import ModuleType

            module_manager = ModuleManager()
            media_server_modules = list(module_manager.get_running_type_modules(ModuleType.MediaServer))
            for server_name in server_names:
                for module in media_server_modules:
                    try:
                        instances = module.get_instances()
                    except Exception:
                        continue
                    if server_name in instances:
                        inst = module.get_instance(server_name)
                        if inst and hasattr(inst, "refresh_root_library"):
                            inst.refresh_root_library()
                            logger.info(f"成功刷新媒体库: {server_name}")
                        break
        except Exception as exc:
            logger.error(f"刷新媒体库异常: {exc}")

    # ------------------------------------------------------------------ 批量执行与通知

    def update_all_ratings(self) -> None:
        """全量扫描并更新媒体库评分。"""
        self._ensure_runtime_state()
        if not self._run_lock.acquire(blocking=False):
            logger.warning("Emby评分更新已在运行中，跳过本次触发")
            return

        bucket: Dict[str, List[Dict[str, Any]]] = {
            "success": [],
            "failed": [],
            "skipped": [],
        }
        try:
            logger.info("开始更新所有媒体评分")
            self._stop_event.clear()

            entries = self._parse_media_dir_entries()
            if not entries:
                logger.warning("未配置有效的媒体目录")
                return

            for entry in entries:
                if self._stop_event.is_set():
                    logger.info("检测到停止信号，中断评分更新任务")
                    break
                media_dir = Path(entry["path"] or "")
                alias = entry.get("alias")
                if not media_dir.exists():
                    logger.warning(f"媒体目录不存在: {media_dir}")
                    continue
                logger.info(f"处理媒体目录: {media_dir} (别名: {alias or '无'})")
                self.process_media_directory(media_dir, alias, results_bucket=bucket)

            self._persist_and_notify_batch(bucket)
            self._save_cache_data()
            self._cleanup_cache()

            if self._refresh_library:
                server_names = self._get_media_servers_from_config()
                if server_names:
                    logger.info(f"开始刷新媒体服务器: {', '.join(sorted(server_names))}")
                    self._refresh_media_servers(server_names)

            logger.info("评分更新完成")
        finally:
            self._run_lock.release()

    def _persist_bucket_history(self, bucket: Dict[str, List[Dict[str, Any]]]) -> None:
        new_records: List[Dict[str, Any]] = []
        for item in bucket.get("success", []):
            new_records.append(
                self._build_success_record(
                    item["title"],
                    item["rating"],
                    item["source"],
                    item["media_type"],
                    item.get("file_path"),
                    item.get("directory_alias"),
                )
            )
        for item in bucket.get("failed", []):
            new_records.append(
                self._build_failed_record(
                    item["title"],
                    item["reason"],
                    item["media_type"],
                    item.get("file_path"),
                    item.get("directory_alias"),
                )
            )
        self._save_history_records_batch(new_records)

    def _persist_and_notify_batch(self, bucket: Dict[str, List[Dict[str, Any]]]) -> None:
        """无论是否开启通知，先持久化历史记录，再按配置决定是否推送汇总消息。"""
        self._persist_bucket_history(bucket)

        if not self._notify:
            return

        try:
            success_list = bucket.get("success", [])
            failed_list = bucket.get("failed", [])
            skipped_list = bucket.get("skipped", [])
            total_count = len(success_list) + len(failed_list) + len(skipped_list)
            if total_count == 0:
                return

            douban_count = sum(1 for r in success_list if r.get("source") == "douban")
            tmdb_count = sum(1 for r in success_list if r.get("source") == "tmdb")

            movie_ok = sum(1 for r in success_list if self._normalize_media_type(r.get("media_type")) == "MOVIE")
            tv_ok = sum(1 for r in success_list if self._normalize_media_type(r.get("media_type")) == "TV")
            movie_fail = sum(1 for r in failed_list if self._normalize_media_type(r.get("media_type")) == "MOVIE")
            tv_fail = sum(1 for r in failed_list if self._normalize_media_type(r.get("media_type")) == "TV")
            movie_skip = sum(1 for r in skipped_list if self._normalize_media_type(r.get("media_type")) == "MOVIE")
            tv_skip = sum(1 for r in skipped_list if self._normalize_media_type(r.get("media_type")) == "TV")

            title = "🎬 评分更新完成" if not failed_list else "🎬 评分更新完成（部分失败）"
            text_parts: List[str] = []

            total_movies = movie_ok + movie_fail + movie_skip
            total_tvs = tv_ok + tv_fail + tv_skip
            if total_movies > 0 and total_tvs > 0:
                text_parts.append(f"📊 共处理 {total_count} 部影片（🎥 电影 {total_movies} 部，📺 电视剧 {total_tvs} 部）")
            elif total_movies > 0:
                text_parts.append(f"📊 共处理 {total_count} 部电影")
            elif total_tvs > 0:
                text_parts.append(f"📊 共处理 {total_count} 部电视剧")
            else:
                text_parts.append(f"📊 共处理 {total_count} 部影片")

            if success_list:
                parts = []
                if movie_ok > 0:
                    parts.append(f"🎥 电影 {movie_ok} 部")
                if tv_ok > 0:
                    parts.append(f"📺 电视剧 {tv_ok} 部")
                text_parts.append(f"✅ 成功更新：{' | '.join(parts)}" if parts else f"✅ 成功更新 {len(success_list)} 部")
                src_parts = []
                if douban_count > 0:
                    src_parts.append(f"豆瓣 {douban_count} 部")
                if tmdb_count > 0:
                    src_parts.append(f"TMDB {tmdb_count} 部")
                if src_parts:
                    text_parts.append(f"📈 评分源：{' | '.join(src_parts)}")

            if failed_list:
                parts = []
                if movie_fail > 0:
                    parts.append(f"🎥 电影 {movie_fail} 部")
                if tv_fail > 0:
                    parts.append(f"📺 电视剧 {tv_fail} 部")
                text_parts.append(f"❌ 失败：{' | '.join(parts)}" if parts else f"❌ 失败 {len(failed_list)} 部")

            if skipped_list:
                parts = []
                if movie_skip > 0:
                    parts.append(f"🎥 电影 {movie_skip} 部")
                if tv_skip > 0:
                    parts.append(f"📺 电视剧 {tv_skip} 部")
                text_parts.append(f"⏭️ 跳过：{' | '.join(parts)}" if parts else f"⏭️ 跳过 {len(skipped_list)} 部")

            self.post_message(
                mtype=NotificationType.MediaServer,
                title=title,
                text="\n".join(text_parts),
            )
        except Exception as exc:
            logger.error(f"发送批量通知失败: {exc}")

    # ------------------------------------------------------------------ 远程命令与事件

    @staticmethod
    def get_command() -> List[Dict[str, Any]]:
        return [
            {
                "cmd": "/embyrating_update",
                "event": EventType.PluginAction,
                "desc": "更新Emby评分",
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
            self._start_background_run()
        elif action == "switch_to_tmdb":
            self._rating_source = "tmdb"
            self._update_config()
            self._start_background_run()
        elif action == "switch_to_douban":
            self._rating_source = "douban"
            self._update_config()
            self._start_background_run()

    # ------------------------------------------------------------------ API 接口

    def get_api(self) -> List[Dict[str, Any]]:
        return [
            {
                "path": "/history",
                "endpoint": self.get_history_endpoint,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "获取评分更新历史记录",
                "description": "返回评分更新的历史记录，支持分页参数(limit, offset)",
            },
            {
                "path": "/history",
                "endpoint": self.clear_history_endpoint,
                "methods": ["DELETE"],
                "auth": "bear",
                "summary": "清除评分更新历史记录",
                "description": "删除所有评分更新历史记录",
            },
            {
                "path": "/config",
                "endpoint": self.get_config_api,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "获取插件配置",
                "description": "返回当前插件配置信息",
            },
            {
                "path": "/config",
                "endpoint": self.set_config_api,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "设置插件配置",
                "description": "保存插件配置信息",
            },
            {
                "path": "/run",
                "endpoint": self.run_now_api,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "立即运行评分更新",
                "description": "立即执行一次评分更新任务",
            },
            {
                "path": "/monitor_dirs",
                "endpoint": self.get_monitor_dirs_api,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "获取监控目录",
                "description": "返回当前监控的目录列表",
            },
        ]

    def get_history_endpoint(self, limit: int = 20, offset: int = 0) -> Dict[str, Any]:
        try:
            return self.get_history_api(limit, offset)
        except Exception as exc:
            logger.error(f"获取历史记录端点失败: {exc}")
            return {"success": False, "message": str(exc)}

    def clear_history_endpoint(self) -> Dict[str, Any]:
        try:
            return self.clear_history_api()
        except Exception as exc:
            logger.error(f"清除历史记录端点失败: {exc}")
            return {"success": False, "message": str(exc)}

    def get_monitor_dirs_api(self) -> Dict[str, Any]:
        try:
            monitor_dirs = []
            for entry in self._parse_media_dir_entries():
                mon_path = entry["path"] or ""
                monitor_dirs.append(
                    {
                        "path": mon_path,
                        "server": entry.get("server") or "未指定",
                        "alias": entry.get("alias"),
                        "exists": Path(mon_path).exists(),
                    }
                )
            return {"success": True, "data": monitor_dirs}
        except Exception as exc:
            logger.error(f"获取监控目录失败: {exc}")
            return {"success": False, "message": f"获取监控目录失败: {exc}"}

    def get_history_api(self, limit: int = 20, offset: int = 0) -> Dict[str, Any]:
        try:
            try:
                limit = int(limit) if limit is not None else 20
                offset = int(offset) if offset is not None else 0
            except (ValueError, TypeError):
                limit, offset = 20, 0

            limit = min(max(limit, 10), 100)
            offset = max(offset, 0)

            with self._history_lock:
                all_history = self._load_history_records()
            all_history.reverse()
            total = len(all_history)
            history_data = all_history[offset: offset + limit]
            return {
                "success": True,
                "data": history_data,
                "pagination": {
                    "total": total,
                    "offset": offset,
                    "limit": limit,
                    "has_more": (offset + len(history_data)) < total,
                    "current_count": len(history_data),
                },
            }
        except Exception as exc:
            logger.error(f"获取历史记录失败: {exc}")
            return {"success": False, "message": f"获取历史记录失败: {exc}"}

    def clear_history_api(self) -> Dict[str, Any]:
        try:
            with self._history_lock:
                self._write_text_atomic(self._get_history_path(), "[]")
            logger.info("历史记录已清除")
            return {"success": True, "message": "历史记录已清除"}
        except Exception as exc:
            logger.error(f"清除历史记录失败: {exc}")
            return {"success": False, "message": f"清除历史记录失败: {exc}"}

    def get_config_api(self) -> Dict[str, Any]:
        try:
            return {"success": True, "data": self._current_config_dict()}
        except Exception as exc:
            return {"success": False, "message": f"获取配置失败: {exc}"}

    def set_config_api(self, config_data: dict) -> Dict[str, Any]:
        try:
            merged = self._current_config_dict()
            if isinstance(config_data, dict):
                for key in merged:
                    if key in config_data:
                        merged[key] = config_data[key]
            merged["update_interval"] = self._normalize_interval(merged.get("update_interval"), default=7)
            self.update_config(merged)
            self.init_plugin(merged)
            return {"success": True, "message": "配置保存成功"}
        except Exception as exc:
            return {"success": False, "message": f"保存配置失败: {exc}"}

    def run_now_api(self) -> Dict[str, Any]:
        try:
            if not self._start_background_run():
                return {"success": False, "message": "评分更新任务正在运行中，请勿重复启动"}
            return {"success": True, "message": "评分更新任务已启动"}
        except Exception as exc:
            return {"success": False, "message": f"启动任务失败: {exc}"}

    def switch_rating_source(self, source: str) -> Dict[str, Any]:
        if source not in ("tmdb", "douban"):
            return {"success": False, "message": "无效的评分源"}
        self._rating_source = source
        self._update_config()
        self._start_background_run()
        return {"success": True, "message": f"已切换到{source}评分"}

    def get_form(self) -> Tuple[Optional[List[dict]], Dict[str, Any]]:
        return None, self._current_config_dict()

    def get_page(self) -> Optional[List[dict]]:
        return None

    @staticmethod
    def get_render_mode() -> Tuple[str, Optional[str]]:
        return "vue", "dist/assets"

    # ------------------------------------------------------------------ 目录扫描与 NFO 处理

    def process_media_directory(
        self,
        media_dir: Path,
        directory_alias: Optional[str] = None,
        results_bucket: Optional[Dict[str, List[Dict[str, Any]]]] = None,
    ) -> None:
        if results_bucket is None:
            results_bucket = {"success": [], "failed": [], "skipped": []}
        try:
            if not media_dir.exists():
                logger.warning(f"媒体目录不存在: {media_dir}")
                return

            processed_shows = set()
            for item in media_dir.rglob("*"):
                if self._stop_event.is_set():
                    logger.info("检测到停止信号，中断媒体目录扫描")
                    break
                if not item.is_file() or item.suffix.lower() not in self.MEDIA_EXTENSIONS:
                    continue

                if self._is_tv_show_structure(item):
                    show_root = self._get_tv_show_root(item)
                    if show_root and show_root not in processed_shows:
                        processed_shows.add(show_root)
                        self._process_tv_show(show_root, directory_alias, results_bucket=results_bucket)
                else:
                    nfo_path = item.with_suffix(".nfo")
                    if not nfo_path.exists():
                        if not self.scrape_media_if_needed(item.parent, False, item) or not nfo_path.exists():
                            continue
                    self.process_nfo_file(
                        nfo_path,
                        MediaType.MOVIE,
                        directory_alias,
                        results_bucket=results_bucket,
                    )
        except Exception as exc:
            logger.error(f"处理媒体目录失败 ({media_dir}): {exc}")

    def _is_tv_show_structure(self, media_file: Path) -> bool:
        try:
            parts = media_file.parts
            if len(parts) < 3:
                return False
            return any(self._is_season_dirname(part) for part in parts[:-1])
        except Exception:
            return False

    def _get_tv_show_root(self, media_file: Path) -> Optional[Path]:
        """定位电视剧根目录：先向上找 tvshow.nfo，若未刮削则定位季目录的上一级。"""
        try:
            current = media_file.parent
            season_parent: Optional[Path] = None
            while current and current.name:
                if (current / "tvshow.nfo").exists():
                    return current
                if season_parent is None and self._is_season_dirname(current.name) and current.parent.name:
                    season_parent = current.parent
                current = current.parent
            return season_parent
        except Exception:
            return None

    def _process_tv_show(
        self,
        show_root: Path,
        directory_alias: Optional[str] = None,
        results_bucket: Optional[Dict[str, List[Dict[str, Any]]]] = None,
    ) -> None:
        if results_bucket is None:
            results_bucket = {"success": [], "failed": [], "skipped": []}
        try:
            tvshow_nfo = show_root / "tvshow.nfo"
            if not tvshow_nfo.exists():
                if self._is_tv_show_directory(show_root):
                    if not self.scrape_media_if_needed(show_root, is_tv_show=True) or not tvshow_nfo.exists():
                        logger.warning(f"未找到且无法刮削生成 tvshow.nfo: {show_root}")
                        return
                else:
                    logger.warning(f"目录结构不符合电视剧格式，跳过: {show_root}")
                    return

            self.process_nfo_file(
                tvshow_nfo,
                MediaType.TV,
                directory_alias,
                results_bucket=results_bucket,
            )
        except Exception as exc:
            logger.error(f"处理电视剧失败 ({show_root}): {exc}")
            results_bucket["failed"].append(
                {
                    "title": f"{show_root.name} (电视剧)" if show_root else "未知电视剧",
                    "reason": f"处理异常: {exc}",
                    "media_type": "TV",
                }
            )

    def _is_tv_show_directory(self, directory: Path) -> bool:
        try:
            season_dirs = [
                item for item in directory.iterdir()
                if item.is_dir() and self._is_season_dirname(item.name)
            ]
            if season_dirs:
                return True
            media_files = [
                item for item in directory.iterdir()
                if item.is_file() and item.suffix.lower() in self.MEDIA_EXTENSIONS
            ]
            if media_files:
                return False
            return True
        except Exception as exc:
            logger.error(f"检查电视剧目录结构失败 ({directory}): {exc}")
            return False

    def _get_first_season_rating(self, base_title: str, year: Optional[int]) -> Optional[float]:
        rating = self.get_douban_rating(base_title, year=year, media_type=MediaType.TV)
        if rating:
            return rating
        for fmt in (
            f"{base_title} 第一季",
            f"{base_title} 第 一 季",
            f"{base_title} Season 1",
            f"{base_title} S1",
            f"{base_title} S01",
        ):
            rating = self.get_douban_rating(fmt, year=year, media_type=MediaType.TV)
            if rating:
                return rating
        return None

    def process_nfo_file(
        self,
        nfo_path: Path,
        media_type: MediaType = MediaType.UNKNOWN,
        directory_alias: Optional[str] = None,
        results_bucket: Optional[Dict[str, List[Dict[str, Any]]]] = None,
    ) -> None:
        if results_bucket is None:
            results_bucket = {"success": [], "failed": [], "skipped": []}
        norm_type = self._normalize_media_type(media_type)
        title = nfo_path.stem
        try:
            if self._stop_event.is_set() or not nfo_path.exists() or nfo_path.stat().st_size == 0:
                return

            root = self._read_nfo_xml(nfo_path)
            if root is None:
                return

            title_text: Optional[str] = None
            for tag_name in ("title", "originaltitle", "sorttitle", "name", "showname"):
                elem = self.find_elem_ignore_ns(root, tag_name)
                if elem is not None and elem.text and elem.text.strip():
                    title_text = elem.text.strip()
                    break

            if not title_text:
                inferred = re.sub(r"\s*\(\d{4}\)\s*.*$", "", nfo_path.stem)
                inferred = re.sub(r"\s*-\s*(?:\d+p|2160p).*$", "", inferred).strip()
                title_text = inferred or None

            if not title_text:
                logger.warning(f"无法提取 NFO 标题: {nfo_path}")
                return
            title = title_text

            year: Optional[int] = None
            year_elem = self.find_elem_ignore_ns(root, "year")
            if year_elem is not None and year_elem.text and year_elem.text.strip():
                try:
                    year = int(year_elem.text.strip())
                except ValueError:
                    pass
            if year is None:
                year_match = re.search(r"\((\d{4})\)", nfo_path.name)
                if year_match:
                    try:
                        year = int(year_match.group(1))
                    except ValueError:
                        pass

            media_key = self.get_media_key(title, year, media_type)
            self.backup_tmdb_rating(nfo_path, media_key)

            if self._rating_source == "douban":
                if self.should_skip_rating_update(nfo_path, "douban"):
                    results_bucket["skipped"].append(
                        {"title": title, "reason": "距离上次更新时间过短", "media_type": norm_type}
                    )
                    return

                douban_rating: Optional[float] = None
                if self.is_existing_douban_rating_valid(nfo_path):
                    douban_rating = self.get_existing_douban_rating(nfo_path)

                if not douban_rating:
                    if norm_type == "TV":
                        douban_rating = self._get_first_season_rating(title, year)
                    else:
                        douban_rating = self.get_douban_rating(title, year=year, media_type=media_type)

                if douban_rating:
                    if self._update_nfo_rating_direct(nfo_path, douban_rating, "douban"):
                        results_bucket["success"].append(
                            {
                                "title": title,
                                "rating": douban_rating,
                                "source": "douban",
                                "media_type": norm_type,
                                "file_path": str(nfo_path),
                                "directory_alias": directory_alias,
                            }
                        )
                else:
                    results_bucket["failed"].append(
                        {
                            "title": title,
                            "reason": "无法获取豆瓣评分",
                            "media_type": norm_type,
                            "file_path": str(nfo_path),
                            "directory_alias": directory_alias,
                        }
                    )

            elif self._rating_source == "tmdb":
                restored = self.restore_tmdb_rating(nfo_path, media_key)
                if restored is not None:
                    results_bucket["success"].append(
                        {
                            "title": title,
                            "rating": "无评分" if restored == 0.0 else restored,
                            "source": "tmdb",
                            "media_type": norm_type,
                            "file_path": str(nfo_path),
                            "directory_alias": directory_alias,
                        }
                    )
                else:
                    results_bucket["failed"].append(
                        {
                            "title": title,
                            "reason": "无法恢复TMDB评分",
                            "media_type": norm_type,
                            "file_path": str(nfo_path),
                            "directory_alias": directory_alias,
                        }
                    )
        except Exception as exc:
            logger.error(f"处理 NFO 文件失败 ({nfo_path}): {exc}")
            results_bucket["failed"].append(
                {
                    "title": title,
                    "reason": f"处理异常: {exc}",
                    "media_type": norm_type,
                    "file_path": str(nfo_path),
                    "directory_alias": directory_alias,
                }
            )

    def scrape_media_if_needed(
        self,
        media_path: Path,
        is_tv_show: bool = False,
        target_media_file: Optional[Path] = None,
    ) -> bool:
        if not self._auto_scrape:
            return True
        try:
            if is_tv_show:
                if (media_path / "tvshow.nfo").exists():
                    return True
                return self._scrape_directory(media_path)
            if target_media_file is not None:
                if target_media_file.with_suffix(".nfo").exists():
                    return True
                return self._scrape_directory(target_media_file.parent)
            return self._scrape_directory(media_path)
        except Exception as exc:
            logger.error(f"刮削检查失败 ({media_path}): {exc}")
            return False

    def _scrape_directory(self, media_path: Path) -> bool:
        """调用 MoviePilot v3 ScrapingChain 执行目录刮削。"""
        try:
            logger.info(f"开始刮削目录: {media_path}")
            mediachain = MediaChain()
            fileitem = FileItem(path=str(media_path), type="dir", storage="local")
            meta = MetaInfoPath(media_path)
            mediainfo = mediachain.recognize_media(meta)
            if not mediainfo:
                logger.warning(f"无法识别媒体信息: {media_path}")
                return False

            if ScrapingChain is not None:
                ok, msg = ScrapingChain().scrape_metadata(
                    fileitem=fileitem,
                    meta=meta,
                    mediainfo=mediainfo,
                    overwrite=True,
                )
                if not ok:
                    logger.warning(f"刮削目录未完成 ({media_path}): {msg}")
                return bool(ok)

            if hasattr(mediachain, "scrape_metadata"):
                mediachain.scrape_metadata(
                    fileitem=fileitem,
                    meta=meta,
                    mediainfo=mediainfo,
                    overwrite=True,
                )
                return True

            logger.error("当前运行环境缺少 ScrapingChain.scrape_metadata")
            return False
        except Exception as exc:
            logger.error(f"刮削目录失败 ({media_path}): {exc}")
            return False

    # ------------------------------------------------------------------ 实时监控线程

    def _start_file_monitor(self) -> None:
        if not self._media_dirs:
            logger.warning("未配置媒体目录，无法启用文件监控")
            return
        self._stop_monitor_thread()
        self._monitor_stop_event = threading.Event()
        self._monitor_thread = threading.Thread(
            target=self._monitor_thread_worker,
            name="EmbyRating-FileMonitor",
            daemon=True,
        )
        self._monitor_thread.start()

    def _stop_monitor_thread(self) -> None:
        if self._monitor_stop_event is not None:
            self._monitor_stop_event.set()
        if self._monitor_thread is not None and self._monitor_thread.is_alive():
            self._monitor_thread.join(timeout=5.0)
        self._monitor_thread = None
        self._monitor_stop_event = None

    def _monitor_thread_worker(self) -> None:
        try:
            self._stop_file_monitor()
            entries = self._parse_media_dir_entries()
            for entry in entries:
                if self._monitor_stop_event and self._monitor_stop_event.is_set():
                    break
                mon_path = entry["path"] or ""
                if not mon_path or not Path(mon_path).exists():
                    continue
                observer = self._choose_observer(force_polling=False)
                self._file_observers.append(observer)
                try:
                    observer.schedule(NFOFileHandler(self), mon_path, recursive=True)
                    observer.daemon = True
                    observer.start()
                    logger.info(f"文件监控已启动: {mon_path}")
                except Exception as exc:
                    logger.error(f"启动文件监控失败 ({mon_path}): {exc}")
                    if observer in self._file_observers:
                        self._file_observers.remove(observer)
                    try:
                        observer.stop()
                        if observer.is_alive():
                            observer.join(timeout=2.0)
                    except Exception:
                        pass
        except Exception as exc:
            logger.error(f"监控线程异常: {exc}")

    def _stop_file_monitor(self) -> None:
        for observer in list(self._file_observers):
            try:
                observer.stop()
                if hasattr(observer, "is_alive") and observer.is_alive():
                    observer.join(timeout=3.0)
            except Exception as exc:
                logger.error(f"停止目录监控失败: {exc}")
        self._file_observers = []

    def _determine_nfo_type(self, nfo_path: Path) -> Optional[str]:
        root = self._read_nfo_xml(nfo_path)
        if root is None:
            return None
        tag = root.tag.split("}", 1)[-1].lower()
        if tag in ("movie", "tvshow"):
            return tag
        return None

    def _handle_new_nfo_file(self, nfo_path: Path) -> None:
        time.sleep(2)
        if not nfo_path.exists() or self._is_self_written(nfo_path):
            return
        nfo_type = self._determine_nfo_type(nfo_path)
        if not nfo_type or self._rating_source == "tmdb":
            return

        bucket: Dict[str, List[Dict[str, Any]]] = {"success": [], "failed": [], "skipped": []}
        alias = self._get_directory_alias(str(nfo_path))
        media_type = MediaType.MOVIE if nfo_type == "movie" else MediaType.TV
        self.process_nfo_file(nfo_path, media_type, directory_alias=alias, results_bucket=bucket)
        self._send_single_file_notification(bucket)

        if bucket["success"] and self._refresh_library:
            server_name = self._get_server_for_path(str(nfo_path))
            if server_name:
                self._refresh_media_servers({server_name})

    def _send_single_file_notification(self, bucket: Dict[str, List[Dict[str, Any]]]) -> None:
        self._persist_bucket_history(bucket)
        if not self._notify:
            return
        try:
            success_list = bucket.get("success", [])
            failed_list = bucket.get("failed", [])
            skipped_list = bucket.get("skipped", [])
            if success_list:
                r = success_list[0]
                title = "🎬 文件监控 - 评分更新成功"
                text = f"✅ {r['title']}\n📈 评分: {r['rating']} ({r['source']})"
            elif skipped_list:
                r = skipped_list[0]
                title = "🎬 文件监控 - 跳过更新"
                text = f"⏭️ {r['title']}\n💡 原因: {r['reason']}"
            elif failed_list:
                r = failed_list[0]
                title = "🎬 文件监控 - 更新失败"
                text = f"❌ {r['title']}\n💡 原因: {r['reason']}"
            else:
                return

            self.post_message(
                mtype=NotificationType.Plugin,
                title=title,
                text=text,
            )
        except Exception as exc:
            logger.error(f"发送文件监控通知失败: {exc}")
