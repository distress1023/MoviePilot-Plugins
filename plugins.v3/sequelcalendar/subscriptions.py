"""Pure helpers for MoviePilot subscription cache and Emby episode progress."""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional

UNMATCHED_LIBRARY = "未匹配栏目"
_UNMATCHED_LABEL = "待匹配"
_TMDB_SOURCES = {"themoviedb", "tmdb"}


def _get(obj: Any, *names: str, default: Any = None) -> Any:
    for name in names:
        if isinstance(obj, dict):
            if name in obj and obj[name] is not None:
                return obj[name]
        else:
            value = getattr(obj, name, None)
            if value is not None:
                return value
    return default


def _to_int(value: Any, default: Optional[int] = None) -> Optional[int]:
    if value is None or isinstance(value, bool):
        return default
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value) if value.is_integer() else default
    text = str(value).strip()
    if not text:
        return default
    try:
        return int(text)
    except ValueError:
        try:
            number = float(text)
            return int(number) if number.is_integer() else default
        except ValueError:
            return default


def _to_float(value: Any, default: float = 0.0) -> float:
    if value is None or isinstance(value, bool):
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _normalize_source(value: Any) -> str:
    text = str(value or "").strip().lower()
    if "." in text:
        text = text.rsplit(".", 1)[-1]
    if text in ("tmdb", "themoviedb"):
        return "themoviedb"
    return text


def _media_type(type_value: Any, media_type_value: Any = "") -> str:
    for raw in (type_value, media_type_value):
        text = str(raw or "").strip().lower()
        if text in ("movie", "film") or "电影" in text:
            return "movie"
        if text in ("tv", "series", "tvshow", "tvshows") or "电视" in text or "剧集" in text:
            return "tv"
    return ""


def normalize_subscription(sub: Any) -> Optional[Dict[str, Any]]:
    """Normalize one MoviePilot subscribe row (ORM object or dict)."""
    sub_id = _to_int(_get(sub, "id", "sub_id"))
    if sub_id is None:
        return None
    raw_type = _get(sub, "type", default="")
    media_type = _media_type(raw_type, _get(sub, "media_type", default=""))
    source_raw = _get(sub, "media_source", default="")
    source = _normalize_source(source_raw)
    media_id = str(_get(sub, "media_id", "tmdbid", default="") or "").strip()
    tmdb_id = 0
    if source in _TMDB_SOURCES and media_id.isdigit() and int(media_id) > 0:
        tmdb_id = int(media_id)
    season = _to_int(_get(sub, "season", "season_number"))
    season_number = season if (media_type == "tv" and season is not None and season > 0) else 0
    name = str(_get(sub, "name", "title", default="") or "").strip() or f"订阅 {sub_id}"
    year = str(_get(sub, "year", default="") or "").strip()
    poster = str(_get(sub, "poster", "poster_path", default="") or "").strip()
    backdrop = str(_get(sub, "backdrop", default="") or "").strip()
    vote = _to_float(_get(sub, "vote", "vote_average", default=0.0))
    description = str(_get(sub, "description", "overview", default="") or "")
    total_episode = _to_int(_get(sub, "total_episode", default=0), 0) or 0
    start_episode = _to_int(_get(sub, "start_episode", default=0), 0) or 0
    lack_raw = _get(sub, "lack_episode")
    lack_episode = _to_int(lack_raw)
    state = str(_get(sub, "state", default="") or "")
    last_update = str(_get(sub, "last_update", default="") or "")
    username = str(_get(sub, "username", default="") or "")

    exact = 0
    item_key = ""
    if source in _TMDB_SOURCES and media_type == "movie" and tmdb_id > 0:
        item_key = f"movie:{tmdb_id}"
        exact = 1
    elif source in _TMDB_SOURCES and media_type == "tv" and tmdb_id > 0 and season_number > 0:
        item_key = f"tv:{tmdb_id}:s{season_number}"
        exact = 1
    if not item_key:
        item_key = f"mp:{sub_id}"
    return {
        "sub_id": sub_id,
        "item_key": item_key,
        "exact": exact,
        "media_type": media_type,
        "tmdb_id": tmdb_id,
        "season_number": season_number,
        "name": name,
        "year": year,
        "type": str(raw_type or ""),
        "media_source": source,
        "media_id": media_id,
        "poster": poster,
        "backdrop": backdrop,
        "vote": vote,
        "description": description,
        "total_episode": total_episode,
        "start_episode": start_episode,
        "lack_episode": lack_episode,
        "state": state,
        "last_update": last_update,
        "username": username,
    }


def normalize_subscriptions(subs: Iterable[Any]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    seen = set()
    for sub in subs or []:
        rec = normalize_subscription(sub)
        if rec is None or rec["sub_id"] in seen:
            continue
        seen.add(rec["sub_id"])
        out.append(rec)
    out.sort(key=lambda r: r["sub_id"])
    return out


def group_subscription_records(records: Iterable[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for rec in records or []:
        groups.setdefault(str(rec.get("item_key") or ""), []).append(rec)
    for rows in groups.values():
        rows.sort(key=lambda r: int(r.get("sub_id") or 0))
    return groups


def _valid_episode_record(item: Any) -> bool:
    if not isinstance(item, dict):
        return False
    if item.get("Type") is not None and str(item.get("Type")) != "Episode":
        return False
    if item.get("IsVirtualItem") is True or str(item.get("IsVirtualItem")).strip().lower() in ("true", "1"):
        return False
    location = str(item.get("LocationType") or "").strip().lower()
    if location in ("virtual", "missing", "offline", "placeholder"):
        return False
    if "MediaSources" in item:
        sources = item.get("MediaSources")
        if not isinstance(sources, list):
            return False
        valid = False
        for source in sources:
            if not isinstance(source, dict):
                continue
            protocol = str(source.get("Protocol") or "").strip().lower()
            if protocol in ("virtual", "missing"):
                continue
            if source.get("Id") or source.get("Path") or source.get("Container"):
                valid = True
                break
        if not valid:
            return False
    elif not str(item.get("Path") or "").strip():
        return False
    return True


def extract_owned_episodes(items: Iterable[Any], season_number: int) -> tuple[set[int], bool]:
    """Return owned regular episode numbers and whether an episode range was unreliable."""
    owned: set[int] = set()
    unreliable = False
    season = _to_int(season_number)
    if season is None:
        return owned, True
    for item in items or []:
        if not _valid_episode_record(item):
            continue
        parent = _to_int(item.get("ParentIndexNumber"))
        if parent is not None and parent != season:
            continue
        index = _to_int(item.get("IndexNumber"))
        if index is None or index <= 0:
            continue
        end_raw = item.get("IndexNumberEnd")
        end = _to_int(end_raw) if end_raw not in (None, "") else None
        if end is None:
            if end_raw not in (None, ""):
                unreliable = True
            owned.add(index)
        elif end < index or end - index > 100:
            unreliable = True
            owned.add(index)
        else:
            owned.update(range(index, end + 1))
    return owned, unreliable


def format_episode_ranges(numbers: Iterable[int]) -> str:
    values = sorted({int(n) for n in numbers or []})
    if not values:
        return ""
    parts: List[str] = []
    start = prev = values[0]
    for value in values[1:]:
        if value == prev + 1:
            prev = value
            continue
        parts.append(f"{start}-{prev}" if prev > start else str(start))
        start = prev = value
    parts.append(f"{start}-{prev}" if prev > start else str(start))
    return "第 " + "、".join(parts) + " 集"


def _base_progress(media_type: str, status: str, **fields: Any) -> Dict[str, Any]:
    progress = {
        "status": status,
        "media_type": media_type or "",
        "owned_count": int(fields.get("owned_count") or 0),
        "total_known": bool(fields.get("total_known")),
        "total_episodes": int(fields.get("total_episodes") or 0),
        "complete": bool(fields.get("complete")),
        "missing_count": fields.get("missing_count"),
        "missing_episodes": list(fields.get("missing_episodes") or []),
        "conflict": bool(fields.get("conflict")),
        "out_of_range": bool(fields.get("out_of_range")),
        "unreliable_range": bool(fields.get("unreliable_range")),
    }
    return finalize_progress(progress)


def finalize_progress(progress: Dict[str, Any]) -> Dict[str, Any]:
    progress["text"] = format_progress_text(progress)
    progress["detail"] = format_progress_detail(progress)
    return progress


def unverified_progress(media_type: str = "") -> Dict[str, Any]:
    return _base_progress(media_type, "unverified")


def movie_progress(owned: bool) -> Dict[str, Any]:
    return _base_progress("movie", "ok", owned_count=1 if owned else 0)


def tv_progress(
    episode_items: Iterable[Any],
    season_number: int,
    mp_records: Iterable[Dict[str, Any]],
    tmdb_total: Any = 0,
) -> Dict[str, Any]:
    owned, unreliable = extract_owned_episodes(episode_items, season_number)
    mp_totals = []
    for rec in mp_records or []:
        total_raw = _to_int(rec.get("total_episode"), 0) or 0
        start = _to_int(rec.get("start_episode"), 0) or 0
        if total_raw > 0:
            mp_totals.append((total_raw, start))
    total = _to_int(tmdb_total, 0) or 0
    total_known = False
    conflict = False
    if total > 0:
        total_known = True
        for mp_total, start in mp_totals:
            if mp_total > total or start > total:
                conflict = True
            elif start <= 1 and mp_total != total:
                conflict = True
            elif start > 1 and start + mp_total - 1 > total:
                conflict = True
    elif mp_totals:
        totals = {item[0] for item in mp_totals}
        if len(totals) == 1 and all(start <= 1 for _, start in mp_totals):
            total = next(iter(totals))
            total_known = True
        elif len(totals) > 1:
            conflict = True
    owned_count = len(owned)
    out_of_range = bool(total_known and any(ep > total for ep in owned))
    complete = bool(
        total_known and not conflict and not out_of_range and not unreliable
        and all(ep in owned for ep in range(1, total + 1))
    )
    missing: List[int] = []
    if total_known and not conflict and not unreliable and not out_of_range:
        missing = [ep for ep in range(1, total + 1) if ep not in owned]
    return _base_progress(
        "tv",
        "ok",
        owned_count=owned_count,
        total_known=total_known,
        total_episodes=total if total_known else 0,
        complete=complete,
        missing_count=len(missing) if (total_known and not conflict and not unreliable and not out_of_range) else None,
        missing_episodes=missing,
        conflict=conflict,
        out_of_range=out_of_range,
        unreliable_range=unreliable,
    )


def _prefix_unmatched(text: str, match_status: Optional[str]) -> str:
    if match_status == "unmatched":
        return f"{_UNMATCHED_LABEL} · {text}"
    return text


def format_progress_text(progress: Optional[Dict[str, Any]], match_status: Optional[str] = None) -> str:
    p = progress or {}
    status = str(p.get("status") or "unverified")
    media_type = str(p.get("media_type") or "")
    owned = int(p.get("owned_count") or 0)
    total = int(p.get("total_episodes") or 0)
    if status != "ok":
        text = "进度待核实"
    elif media_type == "movie":
        text = "已入库" if owned > 0 else "未入库"
    elif not p.get("total_known"):
        text = f"已入库 {owned} 集 · 总集数待定"
    elif p.get("complete"):
        text = f"已收齐 {total}/{total} 集"
    else:
        text = f"已入库 {owned}/{total} 集"
    return _prefix_unmatched(text, match_status)


def format_progress_detail(progress: Optional[Dict[str, Any]], match_status: Optional[str] = None) -> str:
    p = progress or {}
    status = str(p.get("status") or "unverified")
    media_type = str(p.get("media_type") or "")
    owned = int(p.get("owned_count") or 0)
    total = int(p.get("total_episodes") or 0)
    if status != "ok":
        text = "入库进度待核实"
    elif media_type == "movie":
        text = "已入库" if owned > 0 else "未入库"
    elif not p.get("total_known"):
        text = f"已入库 {owned} 集 · 总集数待定"
    elif p.get("complete"):
        text = f"已收齐 {total}/{total} 集"
    else:
        text = f"已入库 {owned}/{total} 集"
        if p.get("conflict") or p.get("out_of_range") or p.get("unreliable_range"):
            text += " · 暂不判定收齐"
        elif p.get("missing_count"):
            text += f" · 还缺 {int(p['missing_count'])} 集"
            numbers = p.get("missing_episodes") or []
            if numbers:
                text += f"（{format_episode_ranges(numbers)}）"
        elif p.get("missing_count") == 0:
            text += " · 暂不判定收齐"
    return _prefix_unmatched(text, match_status)
