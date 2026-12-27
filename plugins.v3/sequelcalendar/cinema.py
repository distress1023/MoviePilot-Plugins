"""Read-only detail projections. The wall receives counts, never the full library."""
from __future__ import annotations

import re
import threading
import time

from .feeds import is_untitled_placeholder
from .store import valid_day


def rebuild_shelves(store, movies, shows):
    """Publish only from a complete Emby snapshot. A library season is not an episode audit."""
    owned = {int(m["tmdb_id"]) for m in movies}
    seasons = {}
    for show in shows:
        seasons.setdefault(int(show["tmdb_id"]), set()).update(
            int(n) for n in show.get("owned_seasons", []) if int(n) > 0)
    shelves = {}
    for cid, collection in store.get_collection_cache_map().items():
        members = {}
        for part in collection["parts"]:
            mid = int(part.get("id") or 0)
            title = part.get("title") or part.get("original_title") or ""
            if not mid or is_untitled_placeholder(title) or is_untitled_placeholder(part.get("original_title") or ""):
                continue
            day = part.get("release_date")
            members[mid] = {"key": f"movie:{mid}", "title": title or f"TMDB {mid}",
                            "day": day if valid_day(day) else "", "owned": mid in owned,
                            "poster_path": part.get("poster_path") or ""}
        if owned.intersection(members):
            shelves[f"collection:{cid}"] = sorted(members.values(), key=lambda x: x["day"] or "9999")
    for tid, tv in store.get_tv_cache_map().items():
        held = seasons.get(tid)
        if not held:
            continue
        members = {}
        for season in tv["seasons"]:
            number = int(season.get("season_number") or 0)
            if number <= 0:
                continue
            day = season.get("air_date")
            if (number not in held and not valid_day(day) and not season.get("episode_count")
                    and str(tv.get("status", "")).lower() in ("ended", "cancelled", "canceled")):
                continue
            members[number] = {"key": f"tv:{tid}:s{number}", "title": f"第 {number} 季",
                               "day": day if valid_day(day) else "", "owned": number in held,
                               "poster_path": season.get("poster_path") or tv.get("poster_path") or ""}
        # An incomplete TMDB season list must never make an Emby season disappear.
        for n in held - members.keys():
            members[n] = {"key": f"tv:{tid}:s{n}", "title": f"第 {n} 季", "day": "",
                          "owned": True, "poster_path": tv.get("poster_path") or ""}
        shelves[f"tv:{tid}"] = [members[n] for n in sorted(members)]
    store.replace_shelves(shelves)


def project_cinema(info, tv):
    credits = info.get("credits") or {}

    def names(records, limit):
        return list(dict.fromkeys(r["name"] for r in records or [] if r.get("name")))[:limit]

    directors = info.get("created_by") if tv else [
        p for p in credits.get("crew") or [] if p.get("job") == "Director"]
    runtime = ((info.get("episode_run_time") or [0])[0] if tv else info.get("runtime")) or 0
    trailers = [t for t in (info.get("videos") or {}).get("results") or []
                if t.get("official") and t.get("site") == "YouTube" and t.get("type") in ("Trailer", "Teaser")
                and re.fullmatch(r"[\w-]{11}", t.get("key") or "", re.ASCII)]
    trailers.sort(key=lambda t: t["type"] != "Trailer")
    path = info.get("backdrop_path") or ""
    return {"backdrop": path if re.fullmatch(r"/[A-Za-z0-9_-]+\.(?:jpg|png|webp)", path) else "",
            "creators": names(directors, 3), "cast": names(credits.get("cast"), 5),
            "synopsis": str(info.get("overview") or "")[:540],
            "genres": names(info.get("genres"), 4), "minutes": int(runtime),
            "trailer": trailers[0]["key"] if trailers else ""}


class Cinema:
    """Bound per-instance misses. A slow TMDB response cannot hold a DB transaction."""
    def __init__(self):
        self._flights = {}
        self._guard = threading.Lock()

    def fetch(self, store, item, api_factory):
        tv = item["media_type"] == "tv"
        tid = int(item["tmdb_id"])
        key = f"{item['media_type']}:{tid}"
        with self._guard:
            flight = self._flights.get(key)
            if not flight:
                cached = store.cinema_record(key)
                if cached and time.time() - cached[0] < (300 if not cached[1] or cached[1].get("stale") else 604800):
                    return cached[1]
                if len(self._flights) >= 3:
                    return cached[1] if cached else {}
                event = threading.Event()
                result = {}
                self._flights[key] = (event, result)
        if flight:
            return flight[1] if flight[0].wait(6) else {}
        try:
            try:
                api = api_factory()
                info = (api.tv if tv else api.movie).details(tid, "credits,videos")
                if info and info.get("id") == tid:
                    result.update(project_cinema(info, tv))
            except Exception:
                pass
            if not result and cached and cached[1]:
                result.update(cached[1], stale=True)
            store.cache_put("cinema_cache", {key: result})
            return result
        finally:
            with self._guard:
                self._flights.pop(key, None)
                event.set()
