"""Read-only Emby client for SequelCalendar: reads selected libraries, movies, series, and owned seasons."""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Set, Tuple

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


DEFAULT_TRACKED_LIBRARIES: List[str] = [
    "外语影片",
    "外语剧集",
    "日韩剧集",
    "华语电影",
    "华语剧集",
    "动画电影",
    "动画剧集",
]


def _extract_tmdb_id(item: Dict[str, Any]) -> Optional[int]:
    pids = item.get("ProviderIds") or {}
    if not isinstance(pids, dict):
        return None
    for key in ("Tmdb", "tmdb", "TMDB", "TheMovieDb"):
        val = pids.get(key)
        if val is not None and str(val).strip().isdigit():
            tid = int(str(val).strip())
            if tid > 0:
                return tid
    return None


def _parse_date_str(raw: Any, fallback_year: Any = None) -> str:
    s = str(raw or "").strip()
    if len(s) >= 10 and s[4] == "-" and s[7] == "-":
        return s[:10]
    y = str(fallback_year or "").strip()
    if len(y) == 4 and y.isdigit():
        return f"{y}-01-01"
    return ""


class EmbyLibraryReader:
    """Lightweight read-only Emby HTTP client reusing MoviePilot configured Emby servers."""

    def __init__(self, name: str, host: str, api_key: str, user: str = "", timeout: int = 25):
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

    def _get_json(self, path: str, params: Optional[Dict[str, Any]] = None) -> Optional[Any]:
        if not self.ready:
            return None
        q: Dict[str, Any] = {"api_key": self.api_key}
        if params:
            for k, v in params.items():
                if v is not None:
                    q[k] = v
        try:
            resp = self._session.get(self._url(path), params=q, timeout=self.timeout)
            if resp.status_code >= 300:
                logger.warning(f"[SequelCalendar] Emby GET {path} HTTP {resp.status_code}")
                return None
            return resp.json()
        except Exception as exc:
            logger.warning(f"[SequelCalendar] Emby GET {path} 异常: {exc}")
            return None

    def resolve_user_id(self) -> str:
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
                pol = u.get("Policy") or {}
                if isinstance(pol, dict) and pol.get("IsAdministrator"):
                    chosen = str(u["Id"])
                    break
        if not chosen and users:
            chosen = str(users[0]["Id"])
        self._user_id = chosen
        return chosen

    def list_libraries(self) -> List[Dict[str, str]]:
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
        seen: Set[str] = set()
        for item in items:
            ctype = str(item.get("CollectionType") or "").strip().lower()
            if ctype in ("boxsets", "playlists", "music"):
                continue
            lib_id = str(item.get("Id") or item.get("ItemId") or "").strip()
            lib_name = str(item.get("Name") or "").strip()
            if not lib_id or not lib_name or lib_name in seen:
                continue
            seen.add(lib_name)
            libraries.append({"id": lib_id, "name": lib_name, "collection_type": ctype})
        return libraries

    def _fetch_items_paged(
        self,
        parent_id: str,
        include_types: str,
        fields: str,
        page_size: int = 300,
    ) -> List[Dict[str, Any]]:
        user_id = self.resolve_user_id()
        path = f"Users/{user_id}/Items" if user_id else "Items"
        out: List[Dict[str, Any]] = []
        start = 0
        while True:
            data = self._get_json(
                path,
                {
                    "ParentId": parent_id,
                    "Recursive": "true",
                    "IncludeItemTypes": include_types,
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
            out.extend(batch)
            if len(batch) < page_size:
                break
            start += len(batch)
        return out

    def fetch_series_seasons(self, series_id: str) -> Set[int]:
        """Fetch merged seasons for one Series via Emby Shows/{series_id}/Seasons (handles multi-folder merged shows)."""
        user_id = self.resolve_user_id()
        params: Dict[str, Any] = {"Fields": "IndexNumber,ChildCount"}
        if user_id:
            params["UserId"] = user_id
        data = self._get_json(f"Shows/{series_id}/Seasons", params)
        seasons: Set[int] = set()
        for sit in (data or {}).get("Items", []) or []:
            if not isinstance(sit, dict):
                continue
            idx = sit.get("IndexNumber")
            if idx is None:
                continue
            try:
                snum = int(idx)
            except (TypeError, ValueError):
                continue
            cc = sit.get("ChildCount")
            if cc is not None:
                try:
                    if int(cc) <= 0:
                        continue
                except (TypeError, ValueError):
                    pass
            seasons.add(snum)
        return seasons

    def _tracked_library_paths(self, library_names: Optional[List[str]]) -> Optional[List[str]]:
        """Return normalized library roots for tracked libraries, never persisted or logged."""
        wanted = {str(x).strip() for x in (library_names or []) if str(x).strip()}
        if not wanted:
            return None
        folders = self._get_json("Library/VirtualFolders")
        if not isinstance(folders, list) or not folders:
            return None
        paths: List[str] = []
        for folder in folders:
            if not isinstance(folder, dict) or str(folder.get("Name") or "").strip() not in wanted:
                continue
            for location in folder.get("Locations") or []:
                text = str(location or "").strip().replace("\\", "/").rstrip("/")
                if text:
                    paths.append(text.lower())
        return paths or None

    def lookup_tmdb_items(
        self,
        targets: List[Tuple[str, int]],
        library_names: Optional[List[str]] = None,
    ) -> Optional[Dict[Tuple[str, int], List[Dict[str, Any]]]]:
        """Targeted lookup by TMDB provider id; returns None when an Emby read fails."""
        user_id = self.resolve_user_id()
        paths = self._tracked_library_paths(library_names)
        out: Dict[Tuple[str, int], List[Dict[str, Any]]] = {}
        for media_type, tmdb_id in targets:
            tid = int(tmdb_id)
            if tid <= 0 or media_type not in ("movie", "tv"):
                continue
            kind = "Movie" if media_type == "movie" else "Series"
            data = self._get_json(
                f"Users/{user_id}/Items" if user_id else "Items",
                {
                    "Recursive": "true",
                    "IncludeItemTypes": kind,
                    "AnyProviderIdEquals": f"tmdb.{tid}",
                    "Fields": "ProviderIds,ProductionYear,PremiereDate,ChildCount,Path",
                    "Limit": 50,
                },
            )
            if not isinstance(data, dict) or not isinstance(data.get("Items"), list):
                return None
            matches: List[Dict[str, Any]] = []
            for item in data["Items"]:
                if not isinstance(item, dict) or str(item.get("Type") or "") != kind:
                    continue
                if _extract_tmdb_id(item) != tid:
                    continue
                if paths is not None:
                    item_path = str(item.get("Path") or "").replace("\\", "/").rstrip("/").lower()
                    if not any(item_path == root or item_path.startswith(root + "/") for root in paths):
                        continue
                matches.append(item)
            out[(media_type, tid)] = matches
        return out

    def fetch_series_season_episodes(self, series_id: str, season_number: int) -> Optional[List[Dict[str, Any]]]:
        """Read episode items for one series/season; None means the read was incomplete."""
        user_id = self.resolve_user_id()
        season = int(season_number)
        fields = "MediaSources,Path,LocationType,IsVirtualItem,MediaSourceCount,ProviderIds,IndexNumberEnd"
        data = self._get_json(
            f"Shows/{series_id}/Episodes",
            {"Season": season, "UserId": user_id, "Fields": fields},
        )
        if isinstance(data, dict) and isinstance(data.get("Items"), list):
            return list(data["Items"])
        # Fallback for merged multi-folder shows: resolve target seasons via Shows/{id}/Seasons.
        seasons_data = self._get_json(
            f"Shows/{series_id}/Seasons",
            {"Fields": "IndexNumber,ChildCount", "UserId": user_id},
        )
        if not isinstance(seasons_data, dict) or not isinstance(seasons_data.get("Items"), list):
            return None
        season_ids = []
        for season_item in seasons_data["Items"]:
            if not isinstance(season_item, dict) or not season_item.get("Id"):
                continue
            try:
                if int(season_item.get("IndexNumber")) == season:
                    season_ids.append(str(season_item["Id"]))
            except (TypeError, ValueError):
                continue
        if not season_ids:
            return []
        items: List[Dict[str, Any]] = []
        for season_id in season_ids:
            page = self._get_json(
                f"Users/{user_id}/Items" if user_id else "Items",
                {
                    "ParentId": season_id,
                    "IncludeItemTypes": "Episode",
                    "Recursive": "true",
                    "Fields": fields,
                    "EnableTotalRecordCount": "false",
                    "Limit": 500,
                },
            )
            if not isinstance(page, dict) or not isinstance(page.get("Items"), list):
                return None
            items.extend(page["Items"])
        return items

    def load_libraries_snapshot(
        self,
        selected_names: Optional[List[str]] = None,
    ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[str]]:
        """
        Return (movies, series_list, matched_library_names) from selected Emby libraries.
        - movies: [{tmdb_id, title, original_title, year, premiere_date, library, emby_id}]
        - series_list: [{tmdb_id, title, original_title, year, library, emby_id, owned_seasons: [int, ...]}]
        Handles Emby multi-folder merged series where newer seasons carry a hidden secondary SeriesId.
        """
        libs = self.list_libraries()
        wanted = {str(x).strip() for x in (selected_names or []) if str(x).strip()}
        target_libs = [lib for lib in libs if not wanted or lib["name"] in wanted]

        movies_by_tmdb: Dict[int, Dict[str, Any]] = {}
        series_by_tmdb: Dict[int, Dict[str, Any]] = {}
        matched_names: List[str] = []

        for lib in target_libs:
            lib_id = lib["id"]
            lib_name = lib["name"]
            matched_names.append(lib_name)

            raw_items = self._fetch_items_paged(
                parent_id=lib_id,
                include_types="Movie,Series",
                fields="ProviderIds,ProductionYear,PremiereDate,OriginalTitle,Name,Type,ChildCount",
            )
            series_emby_ids: Dict[str, int] = {}
            lib_series_meta: List[Tuple[str, int, str, int]] = []  # (emby_id, tmdb_id, title, child_count)

            for it in raw_items:
                tid = _extract_tmdb_id(it)
                if not tid:
                    continue
                itype = str(it.get("Type") or "").strip()
                title = str(it.get("Name") or "").strip()
                orig = str(it.get("OriginalTitle") or "").strip()
                year = str(it.get("ProductionYear") or "").strip()
                pdate = _parse_date_str(it.get("PremiereDate"), year)
                emby_id = str(it.get("Id") or "").strip()
                try:
                    emby_cc = int(it.get("ChildCount") or 0)
                except (TypeError, ValueError):
                    emby_cc = 0

                if itype == "Movie":
                    if tid not in movies_by_tmdb:
                        movies_by_tmdb[tid] = {
                            "tmdb_id": tid,
                            "title": title,
                            "original_title": orig,
                            "year": year,
                            "premiere_date": pdate,
                            "library": lib_name,
                            "emby_id": emby_id,
                        }
                elif itype == "Series":
                    if emby_id:
                        series_emby_ids[emby_id] = tid
                        lib_series_meta.append((emby_id, tid, title, emby_cc))
                    if tid not in series_by_tmdb:
                        series_by_tmdb[tid] = {
                            "tmdb_id": tid,
                            "title": title,
                            "original_title": orig,
                            "year": year,
                            "library": lib_name,
                            "emby_id": emby_id,
                            "owned_seasons_set": set(),
                        }

            # Fast bulk pass for Seasons in this library + detect orphan/merged-folder seasons
            if series_emby_ids:
                season_items = self._fetch_items_paged(
                    parent_id=lib_id,
                    include_types="Season",
                    fields="IndexNumber,SeriesId,ParentId,ChildCount,SeriesName",
                )
                orphan_series_names: Set[str] = set()
                matched_by_emby_id: Dict[str, Set[int]] = {}
                for sit in season_items:
                    sid = str(sit.get("SeriesId") or sit.get("ParentId") or "").strip()
                    tid = series_emby_ids.get(sid)
                    if not tid or tid not in series_by_tmdb:
                        sname = str(sit.get("SeriesName") or "").strip()
                        if sname:
                            orphan_series_names.add(sname)
                        continue
                    idx = sit.get("IndexNumber")
                    if idx is None:
                        continue
                    try:
                        snum = int(idx)
                    except (TypeError, ValueError):
                        continue
                    cc = sit.get("ChildCount")
                    if cc is not None:
                        try:
                            if int(cc) <= 0:
                                continue
                        except (TypeError, ValueError):
                            pass
                    series_by_tmdb[tid]["owned_seasons_set"].add(snum)
                    matched_by_emby_id.setdefault(sid, set()).add(snum)

                # For any multi-folder merged series (ChildCount > bulk matched, empty, or hit by orphan SeriesName),
                # query Emby's canonical aggregated Shows/{series_id}/Seasons endpoint.
                for emby_id, tid, title, emby_cc in lib_series_meta:
                    bulk_found = matched_by_emby_id.get(emby_id, set())
                    if (emby_cc > len(bulk_found)) or (not bulk_found) or (title in orphan_series_names):
                        merged_seasons = self.fetch_series_seasons(emby_id)
                        if merged_seasons:
                            series_by_tmdb[tid]["owned_seasons_set"].update(merged_seasons)

        series_out: List[Dict[str, Any]] = []
        for rec in series_by_tmdb.values():
            s_set = rec.pop("owned_seasons_set", set())
            rec["owned_seasons"] = sorted(s_set)
            series_out.append(rec)

        return list(movies_by_tmdb.values()), series_out, matched_names

    @staticmethod
    def from_moviepilot(preferred_server: str = "") -> Optional["EmbyLibraryReader"]:
        """Build an EmbyLibraryReader from MoviePilot v3 MediaServerHelper or SystemConfigOper."""
        candidates: List[Dict[str, Any]] = []
        if MediaServerHelper is not None:
            try:
                raw = MediaServerHelper().get_configs() or {}
                for name, item in raw.items():
                    stype = str(getattr(item, "type", "") or "").lower()
                    enabled = bool(getattr(item, "enabled", False))
                    cfg = getattr(item, "config", None) or {}
                    if stype == "emby" and enabled and isinstance(cfg, dict):
                        candidates.append(
                            {
                                "name": str(getattr(item, "name", None) or name),
                                "host": cfg.get("host") or "",
                                "apikey": cfg.get("apikey") or "",
                                "user": cfg.get("username") or cfg.get("user") or "",
                            }
                        )
            except Exception as exc:
                logger.debug(f"[SequelCalendar] MediaServerHelper 读取配置失败: {exc}")

        if not candidates and SystemConfigOper is not None and SystemConfigKey is not None:
            try:
                raw_list = SystemConfigOper().get(SystemConfigKey.MediaServers) or []
                for item in raw_list:
                    if not isinstance(item, dict):
                        continue
                    if str(item.get("type") or "").lower() != "emby" or not item.get("enabled"):
                        continue
                    cfg = item.get("config") or {}
                    candidates.append(
                        {
                            "name": str(item.get("name") or "EMBY"),
                            "host": cfg.get("host") or "",
                            "apikey": cfg.get("apikey") or "",
                            "user": cfg.get("username") or cfg.get("user") or "",
                        }
                    )
            except Exception as exc:
                logger.debug(f"[SequelCalendar] SystemConfigOper 读取 MediaServers 失败: {exc}")

        if not candidates:
            return None
        chosen = candidates[0]
        if preferred_server:
            for c in candidates:
                if c["name"] == preferred_server:
                    chosen = c
                    break
        reader = EmbyLibraryReader(
            name=chosen["name"],
            host=chosen["host"],
            api_key=chosen["apikey"],
            user=chosen["user"],
        )
        return reader if reader.ready else None
