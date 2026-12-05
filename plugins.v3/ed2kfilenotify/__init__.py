"""MoviePilot V3 plugin for on-demand eD2k reports."""

import base64
import os
import tempfile
from io import BytesIO
from pathlib import Path
from threading import Event, Lock, Thread
from time import time

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.dependencies.auth import get_current_active_superuser
from app.schemas.types import MessageType
from app.sdk.config import settings
from app.sdk.logging import logger
from app.sdk.plugin import _PluginBase
from app.sdk.services import NotificationHelper

from .files import JobCancelled, check_cancelled, directory_entries, open_directory, video_link


PAGE_SIZE = 25
BATCH_LIMIT = 1000
REPORT_NAME = "ed2k-report.xlsx"
XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
SYSTEM_FOLDERS = tuple(Path("/" + name) for name in (
    "app", "boot", "config", "dev", "etc", "opt/venv", "proc", "root", "run", "sys",
))


class BrowseRequest(BaseModel):
    directory: str = Field(min_length=1, max_length=4096)
    page: int = Field(default=0, ge=0)


class CalculateRequest(BrowseRequest):
    filename: str | None = Field(default=None, max_length=255)


def create_workbook(results: list[tuple[str, str]]) -> bytes:
    from openpyxl import Workbook
    from openpyxl.cell import WriteOnlyCell

    workbook = Workbook(write_only=True)
    sheet = workbook.create_sheet("eD2k")
    sheet.column_dimensions["A"].width = 55
    sheet.column_dimensions["B"].width = 100
    sheet.freeze_panes = "A2"
    sheet.append(("文件名", "eD2k 链接"))
    for name, link in results:
        name_cell = WriteOnlyCell(sheet, value=name)
        name_cell.data_type = "s"
        sheet.append((name_cell, link))
    output = BytesIO()
    workbook.save(output)
    return output.getvalue()


class Ed2kFileNotify(_PluginBase):
    plugin_name = "本地文件 eD2k 通知"
    plugin_desc = "为本地视频生成 eD2k 链接，支持目录批量、Excel 和消息通知。"
    plugin_icon = "mdi-link-variant"
    plugin_version = "1.0.0"
    plugin_author = "distress1023"
    author_url = "https://github.com/distress1023"
    plugin_config_prefix = "ed2kfilenotify_"
    plugin_order = 30
    auth_level = 1

    def __init__(self):
        super().__init__()
        self._lock = Lock()
        self._enabled = False
        self._roots: tuple[Path, ...] = ()
        self._config_errors = 0
        self._source = ""
        self._folder: Path | None = None
        self._page = 0
        self._job: Thread | None = None
        self._cancel = Event()
        self._status = ""
        self._link = ""
        self._workbook: bytes | None = None

    def init_plugin(self, config=None):
        config = config or {}
        roots = []
        invalid = 0
        protected = (*SYSTEM_FOLDERS, settings.CONFIG_PATH.resolve(), settings.ROOT_PATH.resolve())
        for line in (config.get("roots") or "").splitlines():
            raw = line.strip()
            if not raw:
                continue
            try:
                path = Path(raw)
                if not path.is_absolute():
                    raise ValueError
                path = path.resolve(strict=True)
                if any(path.is_relative_to(folder) or folder.is_relative_to(path) for folder in protected):
                    raise ValueError
                if not path.is_dir():
                    raise ValueError
            except (OSError, RuntimeError, ValueError):
                invalid += 1
                continue
            if path not in roots:
                roots.append(path)
        with self._lock:
            self._cancel.set()
            self._enabled = bool(config.get("enabled"))
            self._roots = tuple(roots)
            self._config_errors = invalid
            self._source = config.get("source") or ""
            self._folder = roots[0] if roots else None
            self._page = 0
            self._status = self._link = ""
            self._workbook = None

    def get_state(self):
        return self._enabled

    def stop_service(self):
        with self._lock:
            self._enabled = False
            self._cancel.set()

    def get_form(self):
        channels = sorted(NotificationHelper().get_configs(), key=str.casefold)
        fields = [
            {"component": "VSwitch", "props": {"model": "enabled", "label": "启用插件"}},
            {"component": "VTextarea", "props": {
                "model": "roots", "label": "允许读取的本地目录",
                "hint": "填写容器内的媒体挂载目录，每行一个绝对路径。",
                "persistent-hint": True, "rows": 3,
            }},
            {"component": "VSelect", "props": {
                "model": "source", "label": "通知渠道", "items": channels, "clearable": True,
                "hint": "留空只生成链接和 Excel。选择后需在该渠道启用插件通知。",
                "persistent-hint": True,
            }},
        ]
        return [{"component": "VForm", "content": fields}], {
            "enabled": False, "roots": "", "source": None,
        }

    def get_api(self):
        return [
            {"path": path, "endpoint": handler, "methods": ["POST"], "auth": "bear",
             "dependencies": [Depends(get_current_active_superuser)]}
            for path, handler in (("/browse", self.browse), ("/calculate", self.calculate))
        ]

    def _checked_directory(self, directory: str) -> Path:
        if not self._enabled:
            raise HTTPException(409, "请先启用插件")
        if os.name != "posix":
            raise HTTPException(409, "目录读取需要 Linux 容器")
        path = Path(directory)
        if ".." in path.parts or not any(path.is_relative_to(root) for root in self._roots):
            raise HTTPException(400, "目录不在读取范围内")
        return path

    def browse(self, request: BrowseRequest):
        with self._lock:
            self._folder = self._checked_directory(request.directory)
            self._page = request.page
        return {"success": True}

    def calculate(self, request: CalculateRequest):
        with self._lock:
            directory = self._checked_directory(request.directory)
            if self._job and self._job.is_alive():
                raise HTTPException(409, "已有 eD2k 任务，请稍后再试")
            cancel = self._cancel = Event()
            self._link = ""
            self._status = "正在准备计算"
            self._job = Thread(
                target=self._calculate, args=(directory, request.filename, self._source, cancel),
                daemon=True, name="Ed2kFileNotify",
            )
            self._job.start()
        return {"success": True}

    def _calculate(self, directory: Path, filename: str | None, source: str, cancel: Event):
        try:
            with open_directory(directory) as directory_fd:
                filenames = [filename] if filename is not None else directory_entries(directory_fd)[1]
                if len(filenames) > BATCH_LIMIT:
                    raise ValueError(f"目录中超过 {BATCH_LIMIT} 个视频，请分目录计算")
                results = []
                for index, name in enumerate(filenames, 1):
                    with self._lock:
                        check_cancelled(cancel)
                        self._status = f"正在计算 {index}/{len(filenames)}，已生成 {len(results)} 个"
                    try:
                        results.append((name, video_link(directory_fd, name, cancel)))
                    except (OSError, ValueError):
                        continue
            workbook = create_workbook(results) if filename is None and results else None
            done = f"已生成 {len(results)} 个链接，未生成 {len(filenames) - len(results)} 个"
            if not filenames:
                done = "目录内没有可计算的视频"
            with self._lock:
                check_cancelled(cancel)
                if len(results) == 1:
                    self._link = results[0][1]
                if workbook:
                    self._workbook = workbook
                self._status = done
            if not results or not source:
                return
            try:
                notice = self._notify(source, done, results, workbook, cancel)
            except JobCancelled:
                return
            except Exception as error:
                logger.warning(f"eD2k 通知提交失败（{type(error).__name__}）")
                notice = "。通知提交失败，仍可查看计算结果"
            with self._lock:
                if not cancel.is_set():
                    self._status += notice
        except JobCancelled:
            return
        except (OSError, ValueError) as error:
            with self._lock:
                if not cancel.is_set():
                    self._status = str(error) if isinstance(error, ValueError) else "无法读取目录"
        except Exception as error:
            logger.error(f"eD2k 计算失败（{type(error).__name__}）")
            with self._lock:
                if not cancel.is_set():
                    self._status = "计算失败，请查看插件日志"

    def _notify(self, source, summary, results, workbook, cancel):
        check_cancelled(cancel)
        if not NotificationHelper().get_config(source):
            return "。所选通知渠道当前不可用"
        files = {}
        if len(results) > 1 and workbook:
            folder = self.get_data_path() / "ed2k-reports"
            folder.mkdir(parents=True, exist_ok=True)
            cutoff = time() - 24 * 60 * 60
            for report in folder.glob("ed2k-*.xlsx"):
                try:
                    if report.is_file() and report.stat().st_mtime < cutoff:
                        report.unlink(missing_ok=True)
                except OSError:
                    continue
            with tempfile.NamedTemporaryFile(
                dir=folder, prefix="ed2k-", suffix=".xlsx", delete=False,
            ) as report:
                report.write(workbook)
            files = {"file_path": report.name, "file_name": REPORT_NAME}
        text = results[0][1] if len(results) == 1 else summary
        check_cancelled(cancel)
        self.post_message(
            source=source, mtype=MessageType.Plugin, title=self.plugin_name, text=text, **files,
        )
        return "。已提交 MoviePilot 通知"

    def _button(self, label, action, **params):
        return {
            "component": "VBtn", "text": label,
            "props": {"size": "small", "variant": "tonal", "class": "ma-1"},
            "events": {"click": {
                "api": f"plugin/{type(self).__name__}/{action}", "method": "POST", "params": params,
            }},
        }

    def get_page(self):
        with self._lock:
            if not self._enabled:
                return [{"component": "p", "text": "请先在插件设置中启用本插件。"}]
            if os.name != "posix":
                return [{"component": "p", "text": "目录读取需要 Linux 容器。"}]
            roots, folder, page = self._roots, self._folder, self._page
            status, link, workbook = self._status, self._link, self._workbook
            invalid, notify = self._config_errors, bool(self._source)
        view = []
        if invalid:
            view.append({"component": "p", "text": f"有 {invalid} 个目录无效，请核对容器挂载路径。"})
        if not folder:
            return view + [{"component": "p", "text": "请在插件设置中添加允许读取的本地目录。"}]
        view.append({"component": "div", "content": [
            self._button(str(root), "browse", directory=str(root)) for root in roots
        ]})
        view.append({"component": "p", "text": f"当前目录：{folder}"})
        if folder not in roots:
            view.append(self._button("返回上级", "browse", directory=str(folder.parent)))
        if status:
            view.extend([
                {"component": "p", "text": status},
                self._button("刷新计算状态", "browse", directory=str(folder), page=page),
            ])
        if link:
            view.append({"component": "VTextField", "props": {
                "label": "已生成链接", "model-value": link, "readonly": True,
            }})
        if workbook:
            data = base64.b64encode(workbook).decode("ascii")
            view.append({"component": "a", "text": "下载最近一次批量 Excel", "props": {
                "href": f"data:{XLSX_TYPE};base64,{data}", "download": REPORT_NAME,
            }})
        try:
            with open_directory(folder) as directory_fd:
                folders, videos = directory_entries(directory_fd)
        except OSError:
            return view + [{"component": "p", "text": "无法读取当前目录。"}]
        label = "生成并通知" if notify else "生成 eD2k"
        if videos:
            view.append(self._button(
                "批量生成并通知" if notify else "批量生成本目录 eD2k",
                "calculate", directory=str(folder),
            ))
        entries = [(name, True) for name in folders] + [(name, False) for name in videos]
        last_page = max(0, (len(entries) - 1) // PAGE_SIZE)
        page = min(page, last_page)
        offset = page * PAGE_SIZE
        for name, is_folder in entries[offset:offset + PAGE_SIZE]:
            if is_folder:
                view.append(self._button(f"打开 {name}", "browse", directory=str(folder / name)))
            else:
                view.append({"component": "div", "content": [
                    {"component": "span", "text": name},
                    self._button(label, "calculate", directory=str(folder), filename=name),
                ]})
        if not entries:
            view.append({"component": "p", "text": "当前目录没有子目录或可计算的视频。"})
        if page:
            view.append(self._button("上一页", "browse", directory=str(folder), page=page - 1))
        if page < last_page:
            view.append(self._button("下一页", "browse", directory=str(folder), page=page + 1))
        return view
