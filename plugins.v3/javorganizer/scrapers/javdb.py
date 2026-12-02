"""JavDB scraper (supports Chinese title, rating/votes, optional cookie)."""
from __future__ import annotations

import re
import urllib.parse
from typing import Dict, List, Optional

from ..models import ActorInfo, JavMetadata
from .base import HttpClient, clean_text, parse_cookie_string


def _clean_actor_name(raw: str) -> str:
    return clean_text(raw or "").replace("♀", "").replace("♂", "").strip()


def _parse_javdb_actors(val_el: Any) -> List[ActorInfo]:
    """Prefer a.actor-female; fall back to skipping actor-male and male glyph siblings."""
    actors: List[ActorInfo] = []
    seen = set()
    female_links = val_el.select("a.actor-female")
    if female_links:
        for a in female_links:
            aname = _clean_actor_name(a.get_text())
            if aname and aname not in seen:
                seen.add(aname)
                actors.append(ActorInfo(name=aname, role="女优"))
        return actors

    for a in val_el.select("a"):
        classes = [str(c).lower() for c in (a.get("class") or [])]
        raw_txt = a.get_text() or ""
        if "actor-male" in classes or "♂" in raw_txt:
            continue
        nxt = a.find_next_sibling()
        if nxt is not None:
            nxt_txt = nxt.get_text() or ""
            nxt_cls = " ".join(str(c).lower() for c in (nxt.get("class") or []))
            if "♂" in nxt_txt or ("male" in nxt_cls and "female" not in nxt_cls):
                continue
        aname = _clean_actor_name(raw_txt)
        if aname and aname not in seen:
            seen.add(aname)
            actors.append(ActorInfo(name=aname, role="女优"))
    return actors


def scrape(client: HttpClient, number: str, cookie_str: str = "") -> Optional[JavMetadata]:
    cookies: Dict[str, str] = {"over18": "1", "locale": "zh"}
    cookies.update(parse_cookie_string(cookie_str))

    detail_href = ""
    upper_num = number.upper().strip()
    stripped_num = re.sub(r"^\d{3,4}([A-Z]{2,6}-\d{2,5})$", r"\1", upper_num)
    half_compact = re.sub(r"^([A-Z0-9]+)-(\d+)", r"\1\2", upper_num)
    queries = [upper_num, half_compact, upper_num.replace("-", "")]
    if stripped_num != upper_num:
        queries.extend([stripped_num, stripped_num.replace("-", "")])
    accepted_uids = {upper_num.replace("-", ""), stripped_num.replace("-", "")}
    for query in list(dict.fromkeys(queries)):
        q = urllib.parse.quote(query)
        search_url = f"https://javdb.com/search?q={q}&f=all"
        soup = client.get_soup(search_url, cookies=cookies)
        if not soup:
            continue
        for item in soup.select(".movie-list .item a.box"):
            uid_el = item.select_one(".video-title strong")
            uid_txt = clean_text(uid_el.get_text() if uid_el else "").upper()
            if uid_txt.replace("-", "") in accepted_uids:
                detail_href = item.get("href") or ""
                break
        if detail_href:
            break
    if not detail_href:
        return None

    detail_url = f"https://javdb.com{detail_href}" if detail_href.startswith("/") else detail_href
    dsoup = client.get_soup(detail_url, cookies=cookies)
    if not dsoup:
        return None

    title_el = dsoup.select_one("h2.title strong.current-title") or dsoup.select_one("h2.title")
    title = clean_text(title_el.get_text() if title_el else "")
    strip_pat = "|".join(re.escape(x) for x in dict.fromkeys([upper_num, stripped_num]) if x)
    title = re.sub(rf"^(?:{strip_pat})\s*", "", title, flags=re.IGNORECASE).strip()
    if not title:
        return None

    cover_el = dsoup.select_one("img.video-cover")
    cover_url = cover_el.get("src") if cover_el else ""

    release_date = ""
    runtime = 0
    director = ""
    studio = ""
    label = ""
    series = ""
    rating = 0.0
    votes = 0
    actors: List[ActorInfo] = []
    genres: List[str] = []

    for block in dsoup.select("nav.panel.movie-panel-info .panel-block"):
        strong = block.select_one("strong")
        val_el = block.select_one("span.value")
        if not strong or not val_el:
            continue
        k = clean_text(strong.get_text())
        v = clean_text(val_el.get_text())
        if "日期" in k:
            release_date = v[:10]
        elif "時長" in k or "时长" in k:
            m = re.search(r"(\d+)", v)
            if m:
                runtime = int(m.group(1))
        elif "導演" in k or "导演" in k:
            director = v
        elif "片商" in k:
            studio = v
        elif "發行" in k or "发行" in k:
            label = v
        elif "系列" in k:
            series = v
        elif "評分" in k or "评分" in k:
            rm = re.search(r"([0-9.]+)\s*分", v)
            if rm:
                # JavDB is 5-star scale -> convert to 10-point scale for Emby
                rating = round(float(rm.group(1)) * 2.0, 2)
            vm = re.search(r"(\d+)\s*人", v)
            if vm:
                votes = int(vm.group(1))
        elif "類別" in k or "类别" in k:
            for a in val_el.select("a"):
                g = clean_text(a.get_text())
                if g and g not in genres:
                    genres.append(g)
        elif "演員" in k or "演员" in k:
            for actor in _parse_javdb_actors(val_el):
                if not any(x.name == actor.name for x in actors):
                    actors.append(actor)

    sample_images = []
    for a in dsoup.select(".preview-images a.tile-item"):
        href = a.get("href") or ""
        if href:
            sample_images.append(href)

    year = release_date[:4] if len(release_date) >= 4 and release_date[:4].isdigit() else ""

    return JavMetadata(
        number=number.upper(),
        title=title,
        title_zh=title,
        release_date=release_date,
        year=year,
        runtime=runtime,
        director=director,
        studio=studio,
        maker=studio,
        label=label,
        series=series,
        rating=rating,
        votes=votes,
        actors=actors,
        genres=genres,
        cover_url=cover_url or "",
        sample_images=sample_images[:12],
        source="javdb",
        source_url=detail_url,
        sources_used=["javdb"],
    )
