"""MoviePilot v3 Emby 直连客户端：读取媒体库、条目元数据并安全更新 CommunityRating。"""
from __future__ import annotations

import copy
from typing import Any, Dict, Iterator, List, Optional, Tuple

import requests

from app.log import logger

try:
    from app.helper.mediaserver import MediaServerHelper
except ImportError:  # pragma: no cover
    MediaServerHelper = None

try:
    from app.db.systemconfig_oper import SystemConfigOper
    from app.schemas.types import SystemConfigKey
except ImportError:  # pragma: no cover
    SystemConfigOper = None
    SystemConfigKey = None


class EmbyRatingClient:
    """轻量级 Emby HTTP 客户端，仅用于读取条目与写入 CommunityRating。"""

    def __init__(
        self,
        name: str,
        host: str,
        api_key: str,
        user: str = "",
        timeout: int = 20,
    ):
        self.name = str(name or "EMBY")
        raw_host = str(host or "").strip()
        if raw_host and not raw_host.startswith(("http://", "https://")):
            raw_host = f"http://{raw_host}"
        self.host = raw_host.rstrip("/")
        self.api_key = str(api_key or "").strip()
        self.user = str(user or "").strip()
        self.timeout = int(timeout)
        self._user_id: Optional[str] = None
        self._session = requests.Session()
        if self.api_key:
            self._session.headers.update({"X-Emby-Token": self.api_key})

    @property
    def ready(self) -> bool:
        return bool(self.host and self.api_key)

    def _url(self, path: str) -> str:
        clean = str(path or "").lstrip("/")
        if clean.startswith("emby/"):
            return f"{self.host}/{clean}"
        return f"{self.host}/emby/{clean}"

    def _params(self, extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        params: Dict[str, Any] = {"api_key": self.api_key}
        if extra:
            for k, v in extra.items():
                if v is not None:
                    params[k] = v
        return params

    def _get_json(self, path: str, params: Optional[Dict[str, Any]] = None) -> Optional[Any]:
        if not self.ready:
            return None
        try:
            resp = self._session.get(
                self._url(path),
                params=self._params(params),
                timeout=self.timeout,
            )
            if resp.status_code >= 300:
                logger.debug(f"Emby GET {path} 返回 HTTP {resp.status_code}")
                return None
            return resp.json()
        except Exception as exc:
            logger.debug(f"Emby GET {path} 请求异常: {exc}")
            return None

    def resolve_user_id(self) -> str:
        """解析管理员或指定用户名对应的 Emby UserId。"""
        if self._user_id:
            return self._user_id
        data = self._get_json("Users")
        users = [u for u in (data or []) if isinstance(u, dict) and u.get("Id")]
        chosen = ""
        if self.user:
            for u in users:
                if str(u.get("Name") or "").strip() == self.user:
                    chosen = str(u["Id"])
                    break
        if not chosen:
            for u in users:
                policy = u.get("Policy") or {}
                if isinstance(policy, dict) and policy.get("IsAdministrator"):
                    chosen = str(u["Id"])
                    break
        if not chosen and users:
            chosen = str(users[0]["Id"])
        self._user_id = chosen
        return chosen

    def list_libraries(self) -> List[Dict[str, str]]:
        """获取当前 Emby 服务器可见媒体库列表。"""
        user_id = self.resolve_user_id()
        items: List[Dict[str, Any]] = []
        if user_id:
            views = self._get_json(f"Users/{user_id}/Views")
            if isinstance(views, dict):
                items = [x for x in (views.get("Items") or []) if isinstance(x, dict)]
        if not items:
            folders = self._get_json("Library/VirtualFolders")
            if isinstance(folders, list):
                items = [x for x in folders if isinstance(x, dict)]

        libraries: List[Dict[str, str]] = []
        seen_names = set()
        for item in items:
            ctype = str(item.get("CollectionType") or "").strip().lower()
            if ctype in ("boxsets", "playlists"):
                continue
            lib_id = str(item.get("Id") or item.get("ItemId") or "").strip()
            lib_name = str(item.get("Name") or "").strip()
            if not lib_id or not lib_name or lib_name in seen_names:
                continue
            seen_names.add(lib_name)
            libraries.append(
                {
                    "id": lib_id,
                    "name": lib_name,
                    "collection_type": ctype,
                }
            )
        return libraries

    def iter_library_items(
        self,
        library_id: str,
        library_name: str,
        page_size: int = 200,
    ) -> Iterator[Dict[str, Any]]:
        """分页遍历指定媒体库内的 Movie 与 Series（绝不展开分集 Episode）。"""
        user_id = self.resolve_user_id()
        list_path = f"Users/{user_id}/Items" if user_id else "Items"
        fields = "ProviderIds,CommunityRating,ProductionYear,OriginalTitle,DateCreated,Name,Type"
        start = 0
        while True:
            data = self._get_json(
                list_path,
                {
                    "ParentId": library_id,
                    "Recursive": "true",
                    "IncludeItemTypes": "Movie,Series",
                    "Fields": fields,
                    "StartIndex": start,
                    "Limit": page_size,
                    "EnableTotalRecordCount": "false",
                    "ImageTypeLimit": 0,
                },
            )
            batch = [x for x in (data or {}).get("Items", []) if isinstance(x, dict)]
            if not batch:
                break
            for item in batch:
                item["_library_name"] = library_name
                yield item
            if len(batch) < page_size:
                break
            start += len(batch)

    def get_full_dto(self, item_id: str) -> Dict[str, Any]:
        """读取完整 Item DTO，避免更新评分时丢失其他可编辑字段。"""
        user_id = self.resolve_user_id()
        paths = [f"Users/{user_id}/Items/{item_id}"] if user_id else []
        paths.append(f"Items/{item_id}")
        for path in paths:
            data = self._get_json(path)
            if isinstance(data, dict) and data.get("Id"):
                return data
        return {}

    def get_item_summary(self, item_id: str) -> Dict[str, Any]:
        user_id = self.resolve_user_id()
        paths = [f"Users/{user_id}/Items/{item_id}"] if user_id else []
        paths.append(f"Items/{item_id}")
        for path in paths:
            data = self._get_json(path, {"Fields": "CommunityRating,Name,ProviderIds"})
            if isinstance(data, dict) and data.get("Id"):
                return data
        return {}

    def update_community_rating(
        self,
        item_id: str,
        rating: Optional[float],
        dto: Optional[Dict[str, Any]] = None,
    ) -> Tuple[bool, str]:
        """仅更新 Emby 条目的 CommunityRating 并回读校验，不动其他字段。"""
        if not self.ready:
            return False, "Emby 客户端未就绪"
        if rating is None or float(rating) <= 0:
            return False, "无效的目标评分"

        target_rating = round(float(rating), 1)
        payload = (
            copy.deepcopy(dto)
            if isinstance(dto, dict) and dto.get("Id")
            else self.get_full_dto(item_id)
        )
        if not payload:
            return False, "无法读取条目完整信息，已跳过写回"

        if not isinstance(payload.get("ProviderIds"), dict):
            payload["ProviderIds"] = {}
        payload.pop("UserData", None)
        payload["Id"] = str(item_id)
        payload["CommunityRating"] = target_rating

        try:
            resp = self._session.post(
                self._url(f"Items/{item_id}"),
                params=self._params(),
                json=payload,
                timeout=self.timeout,
            )
            if resp.status_code >= 300:
                body = (resp.text or "")[:160]
                return False, f"HTTP {resp.status_code}: {body}"
        except Exception as exc:
            return False, f"请求 Emby 更新异常: {exc}"

        verify = self.get_item_summary(str(item_id))
        if verify:
            if not verify.get("Name"):
                return False, "写回后校验发现条目标题丢失"
            actual = verify.get("CommunityRating")
            if actual is None or abs(float(actual) - target_rating) > 0.05:
                return False, f"写回后评分不一致 (期望={target_rating}, 实际={actual})"
        return True, ""

    @staticmethod
    def _extract_emby_configs() -> List[Dict[str, Any]]:
        configs: List[Dict[str, Any]] = []
        if MediaServerHelper is not None:
            try:
                raw = MediaServerHelper().get_configs() or {}
                for name, item in raw.items():
                    stype = str(getattr(item, "type", "") or "").lower()
                    enabled = bool(getattr(item, "enabled", False))
                    cfg = getattr(item, "config", None) or {}
                    if stype == "emby" and enabled and isinstance(cfg, dict):
                        configs.append(
                            {
                                "name": str(getattr(item, "name", None) or name),
                                "host": cfg.get("host") or "",
                                "apikey": cfg.get("apikey") or "",
                                "user": cfg.get("username") or cfg.get("user") or "",
                            }
                        )
            except Exception as exc:
                logger.debug(f"MediaServerHelper.get_configs 异常: {exc}")

        if not configs and SystemConfigOper is not None and SystemConfigKey is not None:
            try:
                raw_list = SystemConfigOper().get(SystemConfigKey.MediaServers) or []
                for item in raw_list:
                    if not isinstance(item, dict):
                        continue
                    if str(item.get("type") or "").lower() != "emby" or not item.get("enabled"):
                        continue
                    cfg = item.get("config") or {}
                    configs.append(
                        {
                            "name": str(item.get("name") or "EMBY"),
                            "host": cfg.get("host") or "",
                            "apikey": cfg.get("apikey") or "",
                            "user": cfg.get("username") or cfg.get("user") or "",
                        }
                    )
            except Exception as exc:
                logger.debug(f"SystemConfigOper 读取 MediaServers 异常: {exc}")
        return configs

    @classmethod
    def discover_emby_clients(
        cls, server_name: Optional[str] = None
    ) -> List["EmbyRatingClient"]:
        """发现 MoviePilot 中已启用的 Emby 服务器配置并构建客户端。"""
        clients: List[EmbyRatingClient] = []
        wanted = str(server_name or "").strip()
        for cfg in cls._extract_emby_configs():
            if wanted and cfg["name"] != wanted:
                continue
            client = cls(
                name=cfg["name"],
                host=cfg["host"],
                api_key=cfg["apikey"],
                user=cfg["user"],
            )
            if client.ready:
                clients.append(client)
        return clients
