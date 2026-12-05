"""Multi-source scraper engine with type routing, per-field aggregation, and SQLite cache."""
from __future__ import annotations

import json
import re
import sqlite3
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..models import ActorInfo, JavMetadata, ParsedFile
from ..translator import to_simplified
from . import avbase, dmm, fc2, javbus, javdb, madou, mgstage, r18dev
from .base import HttpClient
from .gfriends import GfriendsResolver, extract_actor_aliases

_LOW_RES_COVER_RE = re.compile(
    r"(?:(?:p[st]|_s|js)\.jpg|/digital/amateur/[^/]+/[^/]+(?:jp|js)\.jpg)(?:\?|$)",
    re.IGNORECASE,
)


def _is_low_res_thumb(url: str) -> bool:
    return bool(url and _LOW_RES_COVER_RE.search(url))


def _is_preferred_hd_cover(url: str) -> bool:
    low = (url or "").lower()
    return bool(url and not _is_low_res_thumb(url) and "jdbstatic.com" not in low and "javdb" not in low)

DEFAULT_SOURCES = ["r18dev", "dmm", "javbus", "javdb", "avbase", "mgstage", "fc2", "madou"]

# Filter out low-value promotional tags
NOISE_GENRES = {
    "ハイビジョン", "独占配信", "単体作品", "サンプル動画", "4時間以上作品",
    "DMM exclusive", "Featured Actress", "Hi-Def",
}


class ScraperEngine:
    def __init__(
        self,
        cache_dir: Path,
        proxy: Optional[str] = None,
        use_mp_proxy: bool = True,
        javdb_cookie: str = "",
        enabled_sources: Optional[List[str]] = None,
        cache_ttl_days: int = 30,
    ):
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.cache_dir / "cache.db"
        self.client = HttpClient(proxy=proxy, use_mp_proxy=use_mp_proxy)
        self.javdb_cookie = javdb_cookie or ""
        self.enabled_sources = enabled_sources or DEFAULT_SOURCES
        self.cache_ttl_sec = max(cache_ttl_days, 1) * 86400
        self.gfriends = GfriendsResolver(self.cache_dir, self.client)
        self._init_db()

    def _init_db(self) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS metadata_cache (
                    number TEXT PRIMARY KEY,
                    payload TEXT NOT NULL,
                    updated_at INTEGER NOT NULL
                )
                """
            )
            conn.commit()

    def get_cached(self, number: str) -> Optional[JavMetadata]:
        key = number.upper().strip()
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute(
                "SELECT payload, updated_at FROM metadata_cache WHERE number = ?",
                (key,),
            ).fetchone()
        if not row:
            return None
        payload, ts = row
        if time.time() - ts > self.cache_ttl_sec:
            return None
        try:
            meta = JavMetadata.from_dict(json.loads(payload))
            if meta.source == "local":
                return None
            return meta
        except Exception:
            return None

    def save_cache(self, meta: JavMetadata) -> None:
        if not meta or meta.source == "local":
            return
        key = meta.number.upper().strip()
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO metadata_cache (number, payload, updated_at) VALUES (?, ?, ?)",
                (key, json.dumps(meta.to_dict(), ensure_ascii=False), int(time.time())),
            )
            conn.commit()

    def _route_sources(self, category: str) -> List[str]:
        if category == "domestic":
            order = ["madou", "javdb"]
        elif category == "fc2":
            order = ["fc2", "javdb", "javbus"]
        elif category == "amateur":
            order = ["mgstage", "avbase", "javdb", "javbus", "dmm", "r18dev"]
        elif category == "uncensored":
            order = ["javbus", "javdb", "avbase"]
        else:
            order = ["r18dev", "dmm", "javbus", "javdb", "avbase"]
        return [s for s in order if s in self.enabled_sources]

    def _call_source_once(self, source: str, number: str) -> Optional[JavMetadata]:
        try:
            if source == "madou":
                return madou.scrape(self.client, number)
            if source == "r18dev":
                return r18dev.scrape(self.client, number)
            if source == "dmm":
                return dmm.scrape(self.client, number)
            if source == "avbase":
                return avbase.scrape(self.client, number)
            if source == "javbus":
                return javbus.scrape(self.client, number)
            if source == "javdb":
                return javdb.scrape(self.client, number, cookie_str=self.javdb_cookie)
            if source == "mgstage":
                return mgstage.scrape(self.client, number)
            if source == "fc2":
                return fc2.scrape(self.client, number)
        except Exception:
            return None
        return None

    def _call_source(self, source: str, number: str) -> Optional[JavMetadata]:
        meta = self._call_source_once(source, number)
        if meta is not None:
            return meta
        if source == "javbus":
            stripped = re.sub(r"^\d{3,4}([A-Z]{2,6}-\d{2,5})$", r"\1", number.upper().strip())
            if stripped != number.upper().strip():
                meta = self._call_source_once(source, stripped)
                if meta is not None:
                    meta.number = number.upper()
                    return meta
        return None

    def _is_verified_hd_cover(self, url: str, check_cache: Dict[str, bool]) -> bool:
        if not _is_preferred_hd_cover(url):
            return False
        low = url.lower()
        if "dmm.co" in low or "dmm.com" in low:
            if url not in check_cache:
                check_cache[url] = not dmm.is_placeholder_image_response(self.client.get(url))
            return check_cache[url]
        return True

    def _aggregate(
        self,
        number: str,
        category: str,
        results: Dict[str, JavMetadata],
        cover_check_cache: Optional[Dict[str, bool]] = None,
    ) -> JavMetadata:
        """Per-field priority aggregation (learned from sqzw-x/amane & MDC-NGi)."""
        if cover_check_cache is None:
            cover_check_cache = {}
        merged = JavMetadata(number=number.upper(), category=category)
        merged.sources_used = list(results.keys())
        merged.source = merged.sources_used[0]

        def pick_first(prio: List[str], attr: str):
            for s in prio:
                if s in results:
                    val = getattr(results[s], attr, None)
                    if val:
                        return val
            for m in results.values():
                val = getattr(m, attr, None)
                if val:
                    return val
            return None

        merged.original_title = pick_first(["r18dev", "dmm", "mgstage", "javbus", "avbase", "fc2", "madou", "javdb"], "original_title") or ""
        merged.title = pick_first(["madou", "javdb", "r18dev", "dmm", "mgstage", "javbus", "avbase", "fc2"], "title") or merged.original_title
        merged.title_zh = pick_first(["madou", "javdb"], "title_zh") or ""
        merged.plot = pick_first(["r18dev", "dmm", "mgstage", "avbase", "javdb", "javbus", "madou"], "plot") or ""
        if not merged.plot and category in ("censored", "amateur"):
            merged.plot = dmm.fetch_xcity_plot(self.client, number) or dmm.fetch_jav321_plot(self.client, number) or ""
        merged.release_date = pick_first(["r18dev", "dmm", "javdb", "javbus", "mgstage", "fc2", "madou", "avbase"], "release_date") or ""
        merged.year = pick_first(["r18dev", "dmm", "javdb", "javbus", "mgstage", "fc2", "madou", "avbase"], "year") or ""
        merged.runtime = pick_first(["r18dev", "dmm", "javdb", "javbus", "mgstage", "avbase"], "runtime") or 0
        merged.director = pick_first(["r18dev", "dmm", "javbus", "avbase", "javdb"], "director") or ""
        merged.studio = pick_first(["madou", "r18dev", "dmm", "mgstage", "avbase", "javbus", "javdb", "fc2"], "studio") or ""
        merged.maker = pick_first(["madou", "r18dev", "dmm", "mgstage", "avbase", "javbus", "javdb", "fc2"], "maker") or merged.studio
        merged.label = pick_first(["r18dev", "dmm", "mgstage", "avbase", "javbus", "javdb"], "label") or ""
        merged.series = pick_first(["r18dev", "dmm", "mgstage", "avbase", "javbus", "javdb"], "series") or ""
        merged.cover_url = ""
        rejected_covers = set()
        # Strictly prefer unwatermarked HD sources first (avoid ps.jpg low-res, DMM now_printing, & javdb watermarked covers)
        for s in ["r18dev", "dmm", "mgstage", "avbase", "javbus", "madou", "fc2"]:
            if s in results:
                cu = results[s].cover_url
                if _is_preferred_hd_cover(cu):
                    if not self._is_verified_hd_cover(cu, cover_check_cache):
                        rejected_covers.add(cu)
                        continue
                    merged.cover_url = cu
                    break
        if not merged.cover_url and category in ("censored", "amateur"):
            merged.cover_url = (dmm.probe_dmm_cover(self.client, number)
                                or dmm.search_amazon_jp_cover(self.client, number)
                                or dmm.fetch_jav321_cover(self.client, number))
        if not merged.cover_url:
            for s in ["r18dev", "dmm", "mgstage", "avbase", "javbus", "madou", "fc2", "javdb"]:
                if s in results and results[s].cover_url and results[s].cover_url not in rejected_covers:
                    merged.cover_url = results[s].cover_url
                    break

        merged.poster_url = ""
        for s in ["r18dev", "dmm", "mgstage"]:
            if s in results:
                pu = results[s].poster_url
                if pu and not _is_low_res_thumb(pu):
                    merged.poster_url = pu
                    break
        merged.source_url = pick_first(merged.sources_used, "source_url") or ""

        # Rating & votes (prefer JavDB)
        if "javdb" in results and results["javdb"].rating > 0:
            merged.rating = results["javdb"].rating
            merged.votes = results["javdb"].votes

        # Merge actors: prioritize male-free sources, filter javdb extras via Gfriends, collapse bracket aliases
        def _alias_keys(raw_name: str) -> set[str]:
            return {to_simplified(re.sub(r"\s+", "", al)).lower() for al in extract_actor_aliases(raw_name) if al}

        actor_entries: List[Dict[str, Any]] = []

        def _merge_or_add(act: ActorInfo, allow_new: bool = True) -> bool:
            raw_name = act.name.strip()
            if not raw_name:
                return False
            keys = _alias_keys(raw_name)
            aliases = extract_actor_aliases(raw_name)
            for ent in actor_entries:
                if ent["keys"] & keys:
                    ent["keys"] |= keys
                    for al in aliases:
                        if al not in ent["aliases"]:
                            ent["aliases"].append(al)
                    if not ent["actor"].thumb and act.thumb:
                        ent["actor"].thumb = act.thumb
                    cur_name = ent["actor"].name
                    if ("(" in cur_name or "（" in cur_name) and "(" not in raw_name and "（" not in raw_name:
                        ent["actor"].name = raw_name
                    return True
            if not allow_new:
                return False
            actor_entries.append(
                {
                    "actor": ActorInfo(name=raw_name, thumb=act.thumb, role=act.role or "女优"),
                    "keys": keys,
                    "aliases": aliases,
                }
            )
            return True

        for s in ["r18dev", "dmm", "mgstage", "javbus", "avbase", "fc2", "madou"]:
            if s in results:
                for a in results[s].actors:
                    _merge_or_add(a, allow_new=True)

        if "javdb" in results:
            has_primary_actors = len(actor_entries) > 0
            for a in results["javdb"].actors:
                if not has_primary_actors:
                    _merge_or_add(a, allow_new=True)
                else:
                    if not _merge_or_add(a, allow_new=False):
                        gf_hit = self.gfriends.lookup(a.name)
                        if gf_hit:
                            _merge_or_add(ActorInfo(name=a.name.strip(), thumb=gf_hit, role=a.role or "女优"), allow_new=True)

        for ent in actor_entries:
            actor = ent["actor"]
            gf = self.gfriends.lookup(actor.name)
            if not gf:
                for al in ent["aliases"]:
                    gf = self.gfriends.lookup(al)
                    if gf:
                        break
            if gf:
                actor.thumb = gf
        merged.actors = [ent["actor"] for ent in actor_entries]

        # Merge genres deduplicated
        genres: List[str] = []
        for s in ["javdb", "r18dev", "dmm", "javbus", "mgstage", "avbase", "fc2"]:
            if s not in results:
                continue
            for g in results[s].genres:
                if g and g not in NOISE_GENRES and g not in genres:
                    genres.append(g)
        merged.genres = genres[:20]

        # Sample images
        for s in ["r18dev", "dmm", "mgstage", "avbase", "javbus", "javdb"]:
            if s in results and results[s].sample_images:
                merged.sample_images = results[s].sample_images
                break

        return merged

    def scrape(self, parsed: ParsedFile, force_refresh: bool = False) -> Optional[JavMetadata]:
        if not force_refresh:
            cached = self.get_cached(parsed.number)
            if cached:
                return cached

        sources = self._route_sources(parsed.category)
        results: Dict[str, JavMetadata] = {}
        cover_check_cache: Dict[str, bool] = {}
        for src in sources:
            meta = self._call_source(src, parsed.number)
            if meta:
                results[src] = meta
                has_plot = any(r.plot for r in results.values())
                has_hd_cover = any(self._is_verified_hd_cover(r.cover_url, cover_check_cache) for r in results.values())
                if parsed.category == "amateur" and ("mgstage" in results or "avbase" in results or "javdb" in results) and any(
                    r.title and self._is_verified_hd_cover(r.cover_url, cover_check_cache) for r in results.values()
                ):
                    break
                if "r18dev" in results and "javdb" in results and has_plot and has_hd_cover:
                    break
                if len(results) >= 2 and has_hd_cover and has_plot:
                    break

        if results and "avbase" in self.enabled_sources and "avbase" not in results and parsed.category in ("censored", "amateur", "uncensored"):
            has_plot = any(r.plot for r in results.values())
            has_hd_cover = any(self._is_verified_hd_cover(r.cover_url, cover_check_cache) for r in results.values())
            if not has_hd_cover or not has_plot:
                av_meta = self._call_source("avbase", parsed.number)
                if av_meta:
                    results["avbase"] = av_meta

        if not results:
            return None

        aggregated = self._aggregate(parsed.number, parsed.category, results, cover_check_cache=cover_check_cache)
        self.save_cache(aggregated)
        return aggregated
