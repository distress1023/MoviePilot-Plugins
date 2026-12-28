"""Isolated sources for spin-offs and dated premieres. No subscription dependencies."""
from __future__ import annotations

import re
import time
import unicodedata
from datetime import date, timedelta
from itertools import zip_longest

import requests
from app.schemas.types import MediaType

from .store import valid_day

DAY = 86400
DISCOVER_FIELDS = {
    "id", "title", "name", "original_title", "original_name", "overview", "poster_path",
    "genre_ids", "genres", "original_language", "origin_country", "first_air_date", "release_date",
    "vote_average", "vote_count", "popularity", "adult", "runtime",
}
EXCLUDED = {10763, 10764, 10766, 10767}
LABELS = {"anime": "动画关联", "spinoff": "衍生影视", "universe": "同宇宙", "premiere": "新片定档"}
DEFAULTS = {
    "anime": True,
    "spinoff": True,
    "universe": True,
    "premiere": True,
    "future_days": 120,
    "movie_past_days": 120,
    "tv_past_days": 90,
    "per_library": 40,
    "show_undated": False,
}

# 7-library differentiated quality gates for RECENT (already released/aired) premieres only.
# Future upcoming titles are NEVER filtered by vote_count or vote_average.
RECENT_GATES = {
    "外语影片": {"min_votes": 40, "min_vote": 5.8, "min_runtime": 65},
    "外语剧集": {"min_votes": 15, "min_vote": 6.2, "min_runtime": 0},
    "华语电影": {"min_votes": 8, "min_vote": 5.5, "min_runtime": 70},
    "华语剧集": {"min_votes": 2, "min_vote": 0.0, "min_runtime": 0, "require_cjk_overview": True},
    "日韩剧集": {"min_votes": 5, "min_vote": 6.0, "min_runtime": 0},
    "动画电影": {"min_votes": 15, "min_vote": 6.0, "min_runtime": 45},
    "动画剧集": {"min_votes": 5, "min_vote": 6.5, "min_runtime": 0},
}

_MAIN_LANGS = {"zh", "cn", "yue", "cmn", "en", "ja", "ko"}
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_UNTITLED_RE = re.compile(r"^\s*untitled(?:\b|\s)", re.I)
_BROADCAST_SLOT_RE = re.compile(
    r"(?:周末连续剧|週末連續劇|水木连续剧|水木連續劇|月火连续剧|月火連續劇|金土连续剧|金土連續劇|"
    r"日日连续剧|日日連續劇|日曜剧场|日曜劇場|木曜剧场|木曜劇場|火曜剧场|火曜劇場|土曜剧场|土曜劇場|"
    r"月九|晨间剧|晨間劇|朝ドラ|大河剧|大河劇|连续电视小说|連續電視小說|电视小说|電視小說|"
    r"programming block|time slot|television block|"
    r"saturday[- ]sunday drama|monday[- ]tuesday drama|wednesday[- ]thursday drama|friday[- ]saturday drama|"
    r"\b(?:tvn|jtbc|sbs|kbs|mbc|ocn|ena|tbs|fuji tv|nhk)\b.*drama)",
    re.I,
)


def has_cjk(text: str) -> bool:
    return bool(_CJK_RE.search(str(text or "")))


def is_untitled_placeholder(title: str) -> bool:
    return bool(_UNTITLED_RE.match(str(title or "")))


def is_broadcast_slot_label(label: str) -> bool:
    return bool(label and _BROADCAST_SLOT_RE.search(str(label)))


def extract_digital_release_date(info: dict) -> str:
    """Return earliest TMDB digital (type=4) or physical (type=5) release date (YYYY-MM-DD), or ''."""
    if not isinstance(info, dict):
        return ""
    rd = info.get("release_dates") or {}
    countries = rd.get("results") if isinstance(rd, dict) else None
    if not isinstance(countries, list):
        return ""
    found = []
    for entry in countries:
        if not isinstance(entry, dict):
            continue
        for item in entry.get("release_dates") or []:
            if not isinstance(item, dict):
                continue
            try:
                rtype = int(item.get("type") or 0)
            except (TypeError, ValueError):
                continue
            if rtype not in (4, 5):
                continue
            raw_day = str(item.get("release_date") or "")[:10]
            if valid_day(raw_day):
                found.append(raw_day)
    return min(found) if found else ""


def retry_delay(headers, now, attempt=0):
    """Never shorten server cooldowns. Long waits resume on the next scan."""
    from email.utils import parsedate_to_datetime
    raw = str(headers.get("Retry-After", "")).strip()
    try:
        seconds = int(raw) if raw.isdecimal() else parsedate_to_datetime(raw).timestamp() - now
    except (ValueError, TypeError, OverflowError):
        seconds = 60
    try:
        reset = int(headers.get("X-RateLimit-Reset") or 0) - now
    except (TypeError, ValueError):
        reset = 0
    return max(7 * 2**attempt, seconds + 1, reset + 1)


def settings(values):
    opts = dict(DEFAULTS)
    for key, default in DEFAULTS.items():
        raw = values.get(key, default)
        if isinstance(default, bool):
            opts[key] = raw is True or str(raw).lower() in ("true", "1")
        else:
            try:
                if key == "future_days":
                    lo, hi = 1, 365
                elif key in ("movie_past_days", "tv_past_days"):
                    lo, hi = 14, 365
                else:
                    lo, hi = 1, 100
                opts[key] = max(lo, min(hi, int(raw)))
            except (ValueError, TypeError, OverflowError):
                pass
    return opts


def genres(data):
    return {int(g["id"] if isinstance(g, dict) else g)
            for g in (data.get("genre_ids") or data.get("genres") or [])}


def classify(kind, data):
    if 16 in genres(data):
        return "动画电影" if kind == "movie" else "动画剧集"
    countries = set(data.get("origin_country") or [])
    countries.update(c.get("iso_3166_1") for c in data.get("production_countries") or [])
    lang = data.get("original_language")
    chinese = lang in {"zh", "cn", "yue", "cmn"} or bool(countries & {"CN", "TW", "HK", "MO"})
    if kind == "movie":
        return "华语电影" if chinese else "外语影片"
    if chinese:
        return "华语剧集"
    if lang in {"ja", "ko"} or countries & {"JP", "KR"}:
        return "日韩剧集"
    return "外语剧集"


def card(kind, data, today):
    tv = kind == "tv"
    tid = int(data.get("id") or 0)
    title = str(data.get("name" if tv else "title") or "").strip()
    if not tid or not title or data.get("adult") or genres(data) & EXCLUDED:
        return None
    day = data.get("first_air_date" if tv else "release_date")
    day = day if valid_day(day) else ""
    if is_untitled_placeholder(title) or is_untitled_placeholder(data.get("original_name" if tv else "original_title") or ""):
        day = ""
    return {
        "item_key": f"tv:{tid}:s1" if tv else f"movie:{tid}", "media_type": kind,
        "tmdb_id": tid, "season_number": 1 if tv else 0, "title": title,
        "original_title": data.get("original_name" if tv else "original_title") or "",
        "original_language": str(data.get("original_language") or "").strip().lower(),
        "release_date": day, "year": day[:4], "poster_path": str(data.get("poster_path") or "").strip(),
        "bucket": ("upcoming" if day > today.isoformat() else "released") if day else "tbd",
        "vote_average": round(float(data.get("vote_average") or 0), 1), "vote_count": int(data.get("vote_count") or 0),
        "popularity": float(data.get("popularity") or 0), "overview": (data.get("overview") or "")[:600],
        "source_library": classify(kind, data),
        "digital_date": str(data.get("digital_date") or ""),
    }


def _passes_recent_gate(it: dict, runtime=None) -> bool:
    lib = it.get("source_library") or ""
    gate = RECENT_GATES.get(lib) or {"min_votes": 5, "min_vote": 5.5}
    vc = int(it.get("vote_count") or 0)
    va = float(it.get("vote_average") or 0.0)
    if runtime and 0 < int(runtime) < gate.get("min_runtime", 0):
        return False
    if vc < int(gate.get("min_votes") or 0):
        return False
    min_va = float(gate.get("min_vote") or 0.0)
    if min_va > 0 and va < min_va:
        return False
    if gate.get("require_cjk_overview"):
        if not has_cjk(it.get("title") or "") and not has_cjk(it.get("overview") or ""):
            return False
    return True


def release_day(it, today):
    """Do not move a calendar entry until the digital edition has actually arrived."""
    d = it.get("digital_date")
    day = it["release_date"]
    if it["media_type"] == "movie" and valid_day(d) and day < d <= today:
        return d
    return day


def _fresh_gate(it, age):
    # Low sample sizes need time. Established films still use RECENT_GATES.
    gate = RECENT_GATES[it["source_library"]]
    if age >= 30:
        return False
    movie = it["media_type"] == "movie"
    votes, score = ((8, 5.0) if movie else (3, 5.5)) if age < 14 else (
        (15, 5.5) if movie else (6, 6.0))
    return (it["vote_count"] >= min(votes, gate["min_votes"])
            and it["vote_average"] >= min(score, gate["min_vote"]))


def premieres(
    pool, excluded, today, days, cap, recent_cap=None, *,
    movie_past_days=120, tv_past_days=90, watching=(),
):
    """One title per (kind, TMDB ID). Pending votes never consume rated seats."""
    day = today.isoformat()
    future_end = (today + timedelta(days=days)).isoformat()
    rec_limit = max(45, cap * 2) if recent_cap is None else max(0, int(recent_cap))
    raw, festival = {}, set()
    for kind, data, *tags in pool:
        key = kind, int(data.get("id") or 0)
        if not key[1] or key in excluded:
            continue
        if tags and tags[0] in ("recent_pop", "recent_votes"):
            festival.add(key)
        prev = raw.get(key)
        if prev is None or float(data.get("popularity") or 0) > float(prev.get("popularity") or 0):
            raw[key] = data

    candidates = []
    for key, data in raw.items():
        kind, _ = key
        it = card(kind, data, today)
        if not it or not it["poster_path"] or not it["release_date"]:
            continue
        lib = it["source_library"]
        pop = it["popularity"]
        vc = it["vote_count"]
        rank = pop
        if it["release_date"] > day:
            if it["release_date"] > future_end:
                continue
            lang = it["original_language"]
            if not has_cjk(it["title"]) and lang and lang not in _MAIN_LANGS and pop < 5.0:
                continue
            lane = "upcoming"
        else:
            age = (today - date.fromisoformat(release_day(it, day))).days
            window = movie_past_days if kind == "movie" else tv_past_days
            if kind == "movie" and key in festival:
                window = 365
            gate = RECENT_GATES[lib]
            if 0 < int(data.get("runtime") or 0) < gate["min_runtime"]:
                continue
            if vc == 0:
                if age >= 90:
                    continue
                lane = "unrated"
            elif age <= window and _passes_recent_gate(it):
                lane = "rated"
                rank += min(vc, 400) * 0.08 + (it["vote_average"] * 1.5 if vc >= 10 else 0)
            elif _fresh_gate(it, age) or (key in watching and age < 90):
                lane = "observing"
            else:
                continue
        it.pop("original_language", None)
        it.update(rel_type="premiere", relation_label="新片定档", source_titles="TMDB 新片定档")
        candidates.append((rank, lane, key, it))

    accepted, counts = [], {}
    for _, lane, key, it in sorted(candidates, key=lambda x: -x[0]):
        group = it["source_library"], lane
        limit = cap if lane == "upcoming" else rec_limit
        if counts.get(group, 0) >= limit and not (lane != "upcoming" and key in watching):
            continue
        counts[group] = counts.get(group, 0) + 1
        accepted.append(it)
    return accepted


WIKI_SPINOFF = """SELECT DISTINCT ?id ?group ?movie ?tv WHERE {
 hint:Query hint:optimizer "None" .
 VALUES ?id { %s }
 ?s wdt:%s ?id .
 ?s (wdt:P4969|^wdt:P144) ?t .
 FILTER(?s != ?t)
 OPTIONAL { ?t wdt:P4947 ?movie }
 OPTIONAL { ?t wdt:P4983 ?tv }
 FILTER(BOUND(?movie) || BOUND(?tv))
}"""

WIKI_UNIVERSE = """SELECT DISTINCT ?id ?group ?glabelZh ?glabelEn ?movie ?tv WHERE {
 hint:Query hint:optimizer "None" .
 VALUES ?id { %s }
 ?s wdt:%s ?id .
 ?s wdt:P179 ?group . ?t wdt:P179 ?group .
 FILTER(?s != ?t)
 FILTER NOT EXISTS { ?group wdt:P31/wdt:P279* wd:Q2155186 }
 FILTER NOT EXISTS { ?group wdt:P31/wdt:P279* wd:Q1191252 }
 OPTIONAL { ?t wdt:P4947 ?movie }
 OPTIONAL { ?t wdt:P4983 ?tv }
 FILTER(BOUND(?movie) || BOUND(?tv))
 OPTIONAL { ?group rdfs:label ?glabelZh . FILTER(LANG(?glabelZh) = "zh") }
 OPTIONAL { ?group rdfs:label ?glabelEn . FILTER(LANG(?glabelEn) = "en") }
}"""


def wiki_batches(pending, universe):
    if len(universe) < 50:
        return
    for i in range(0, len(pending), 70):
        batch = list(pending[i:i + 70])
        if len(batch) < 50:
            batch.extend([n for n in universe if n not in batch][:50 - len(batch)])
        yield batch


def wiki_query(kind, ids, relation):
    if not 50 <= len(set(ids)) <= 80:
        raise ValueError("Wikidata expects a batch of library IDs")
    vals = " ".join(f'"{int(n)}"' for n in ids)
    prop = "P4947" if kind == "movie" else "P4983"
    tmpl = WIKI_UNIVERSE if relation == "universe" else WIKI_SPINOFF
    return tmpl % (vals, prop)


def parse_wiki(payload, ids):
    result = {n: [] for n in ids}
    seen = {n: set() for n in ids}
    for row in payload["results"]["bindings"]:
        source = row["id"]["value"]
        if not source.isdigit() or int(source) not in result:
            continue
        src_id = int(source)
        group = row.get("group", {}).get("value", "").split("/")[-1]
        group_clean = group if re.fullmatch(r"Q\d+", group) else ""
        glabel_zh = str((row.get("glabelZh") or {}).get("value") or "").strip()
        glabel_en = str((row.get("glabelEn") or {}).get("value") or "").strip()
        gname = glabel_zh or glabel_en
        if is_broadcast_slot_label(glabel_zh) or is_broadcast_slot_label(glabel_en):
            continue
        for kind in ("movie", "tv"):
            target = row.get(kind, {}).get("value", "")
            if target.isdigit() and int(target) > 0:
                tid = int(target)
                dedup_key = (kind, tid, group_clean)
                if dedup_key in seen[src_id]:
                    continue
                seen[src_id].add(dedup_key)
                edge = {"kind": kind, "id": tid, "group": group_clean}
                if gname:
                    edge["group_name"] = gname
                result[src_id].append(edge)
    return result


def norm(value):
    return "".join(c for c in unicodedata.normalize("NFKC", value or "").casefold() if c.isalnum()).removeprefix("劇場版")


def anime_query(seeds):
    fields, arguments, variables = [], [], {}
    for i, seed in enumerate(seeds):
        arguments.append(f"$q{i}:String!")
        variables[f"q{i}"] = seed.get("original_title") or seed["title"]
        fields.append(f"a{i}:Page(page:1,perPage:4){{media(search:$q{i},type:ANIME,isAdult:false)" + """
        { id title { native romaji english } format startDate { year }
          relations { edges { relationType node { id format isAdult type title { native romaji english }
                       startDate { year } } } } } }""")
    return {"query": "query(" + ",".join(arguments) + "){" + " ".join(fields) + "}", "variables": variables}


def anime_edges(seed, candidates):
    names = {norm(seed.get(k)) for k in ("title", "original_title")} - {""}
    year = str(seed.get("year") or "")[:4]
    matches = [n for n in candidates if year.isdigit() and str(n["startDate"]["year"]) == year
               and ((n.get("format") == "MOVIE") == (seed["kind"] == "movie"))
               and names.intersection(norm(v) for v in n["title"].values())]
    if len(matches) != 1:
        return []
    subject = matches[0]
    out = []
    for edge in subject["relations"]["edges"]:
        n = edge.get("node") or {}
        if n.get("type") != "ANIME" or n.get("isAdult") or edge.get("relationType") not in {
            "SEQUEL", "SIDE_STORY", "SPIN_OFF", "PARENT", "ALTERNATIVE", "ADAPTATION", "PREQUEL"
        }:
            continue
        titles = n.get("title") or {}
        if titles.get("native") or titles.get("english"):
            out.append({"ani": n["id"], "name": titles.get("native") or titles.get("english"),
                        "year": (n.get("startDate") or {}).get("year"), "format": n.get("format"),
                        "group": "ani:" + str(subject["id"])})
    return out


def anime_match(edge, kind, hits):
    good = set()
    for hit in hits:
        when = hit.get("release_date" if kind == "movie" else "first_air_date") or ""
        if edge["year"] and when and when[:4] != str(edge["year"]):
            continue
        if 16 not in genres(hit) or hit.get("adult"):
            continue
        if norm(edge["name"]) in {norm(hit.get(x)) for x in ("title", "name", "original_name", "original_title")}:
            good.add(int(hit["id"]))
    return next(iter(good)) if len(good) == 1 else None


def identity(it):
    return it["media_type"], int(it["tmdb_id"])


class Extensions:
    """Each phase has its own commits, request budget and stale-on-error policy."""
    def __init__(self, store, tmdb, options, log, progress, stopped, today):
        self.store, self.tmdb, self.opts = store, tmdb, settings(options)
        self.log, self.progress, self.stopped, self.today = log, progress, stopped, today
        self.now = time.time()
        self.failed = set()
        self.detail_budget = 120
        self.match_budget = 36
        self.digital_budget = 20
        self._cov_cached = 0
        self._cov_total = 0

    def warn(self, source, exc):
        if source not in self.failed:
            code = getattr(getattr(exc, "response", None), "status_code", None)
            reason = f"HTTP {code}" if isinstance(code, int) else type(exc).__name__
            self.log(f"{source} 暂不可用（{reason}），沿用缓存，下轮继续", level="WARN")
        self.failed.add(source)

    def request(self, method, url, **params):
        from app.runtime.settings import get_runtime_setting
        headers = {"User-Agent": "MoviePilot-SequelCalendar/1.6 (https://github.com/distress1023/MoviePilot-Plugins)"}
        proxies = get_runtime_setting("PROXY") or None
        cooldown = "cooldown:" + ("anime" if method == "POST" else "wikidata")
        if float(self.store.get_meta(cooldown, "0")) > time.time():
            raise TimeoutError("quota cooldown")
        for attempt in range(2):
            res = requests.request(method, url, proxies=proxies, headers=headers, timeout=(5, 16), **params)
            if res.status_code == 429:
                wait_s = retry_delay(res.headers, time.time(), attempt)
                self.store.set_meta(cooldown, str(time.time() + wait_s))
                if attempt == 0 and wait_s <= 90:
                    end = time.monotonic() + wait_s
                    while (left := end - time.monotonic()) > 0:
                        if self.stopped():
                            raise InterruptedError()
                        time.sleep(min(0.4, left))
                    continue
            res.raise_for_status()
            data = res.json()
            if data.get("errors"):
                raise ValueError("incomplete result")
            return data
        raise RuntimeError("rate limited")

    def graph(self, source, kind, seeds, all_ids, cache):
        prefix = f"universe_v2:{kind}:" if source == "universe" else f"{source}:{kind}:"
        key = lambda tid: prefix + str(tid)
        checked = lambda tid: cache.get(key(tid), (0, []))[0]
        pending = sorted((n for n in seeds if self.now - checked(n) >= 30 * DAY), key=checked)
        anime = source == "anime"
        name = "AniList" if anime else "Wikidata"
        if pending and name not in self.failed:
            cursor_key = "cursor:" + prefix
            cursor = int(self.store.get_meta(cursor_key, "0"))
            if cursor in pending:
                offset = pending.index(cursor)
                pending = pending[offset:] + pending[:offset]
            batches = ([pending[i:i+3] for i in range(0, min(len(pending), 24), 3)] if anime
                       else wiki_batches(pending[:420], all_ids))
            try:
                for ids in batches:
                    if self.stopped():
                        return
                    if anime:
                        delay = getattr(self, "next_anime", 0) - time.monotonic()
                        while delay > 0:
                            if self.stopped():
                                return
                            time.sleep(min(delay, 0.4))
                            delay = self.next_anime - time.monotonic()
                        payload = self.request("POST", "https://graphql.anilist.co",
                                               json=anime_query([seeds[n] for n in ids]))
                        self.next_anime = time.monotonic() + 6.5
                        rows = {n: anime_edges(seeds[n], payload["data"][f"a{i}"]["media"])
                                for i, n in enumerate(ids)}
                    else:
                        query = wiki_query(kind, ids, source)
                        payload = self.request("GET", "https://query.wikidata.org/sparql",
                                               params={"query": query, "format": "json"})
                        rows = parse_wiki(payload, ids)
                    updates = {key(n): v for n, v in rows.items() if n in seeds and n in pending}
                    self.store.cache_put("relation_cache", updates)
                    cache.update({k: (self.now, v) for k, v in updates.items()})
                    pending = [n for n in pending if key(n) not in updates]
                    self.progress(LABELS[source], len(seeds) - len(pending), len(seeds))
            except Exception as exc:
                if pending:
                    self.store.set_meta(cursor_key, str(pending[(3 if anime else 70) % len(pending)]))
                self.warn(name, exc)
            suffix = "，余项分批续查" if pending else ""
            self.log(f"{LABELS[source]} {kind} 关系缓存 {len(seeds)-len(pending)}/{len(seeds)}{suffix}")

        self._cov_total += len(seeds)
        self._cov_cached += max(0, len(seeds) - len(pending))

        for n, seed in seeds.items():
            for edge in cache.get(key(n), (0, []))[1]:
                if source == "universe" and is_broadcast_slot_label(edge.get("group_name") or ""):
                    continue
                yield source, seed, edge

    def resolve(self, edge, cache):
        if "ani" not in edge:
            return edge["kind"], edge["id"]
        key = f"match:{edge['ani']}"
        stamp, old = cache.get(key, (0, None))
        if self.now - stamp >= (30 if old else 7) * DAY and self.match_budget and "TMDB 动画匹配" not in self.failed:
            self.match_budget -= 1
            try:
                fmt = edge["format"]
                kinds = ("movie",) if fmt == "MOVIE" else (("tv",) if fmt in ("TV", "TV_SHORT") else ("movie", "tv"))
                matches = []
                for kind in kinds:
                    search = self.tmdb.search_movies if kind == "movie" else self.tmdb.search_tvs
                    hits = search(edge["name"], str(edge["year"] or ""))
                    if hits is None:
                        raise ConnectionError()
                    tid = anime_match(edge, kind, hits)
                    if tid:
                        matches.append((kind, tid))
                result = matches[0] if len(matches) == 1 else None
                self.store.cache_put("enrichment_cache", {key: result})
                cache[key] = self.now, result
                old = result
            except Exception as exc:
                self.warn("TMDB 动画匹配", exc)
        return tuple(old) if old else None

    def hydrate(self, targets, cache):
        def stamp(pair):
            return cache.get("%s:%s" % pair, (0, None))[0]

        groups = [[p for p in targets if targets[p][0] == src] for src in ("anime", "spinoff", "universe")]
        order = [p for group in zip_longest(*groups) for p in group if p]
        pending = []
        for pair in order:
            ts, prior = cache.get("%s:%s" % pair, (0, None))
            if prior and self.now - ts >= DAY and (not prior["release_date"] or not prior["poster_path"]):
                pending.append(pair)
        priority = set(sorted(pending, key=stamp)[:self.detail_budget // 3])
        misses = 0
        for pair in sorted(order, key=lambda p: (p not in priority, stamp(p))):
            if self.stopped():
                return
            kind, tid = pair
            key = f"{kind}:{tid}"
            source, seed, edge = targets[pair]
            ts, it = cache.get(key, (0, None))
            ttl = 30 if it and it["poster_path"] and it["release_date"] and it["release_date"] < self.today.isoformat() else 1
            retry_key = f"retry:{key}"
            retry_at = cache.get(retry_key, (0, None))[0]
            due = date.fromtimestamp(ts) < self.today if ttl == 1 else self.now - ts >= ttl * DAY
            if due and self.now - retry_at >= DAY and self.detail_budget and "TMDB 关联详情" not in self.failed:
                self.detail_budget -= 1
                try:
                    data = self.tmdb.get_info(MediaType.TV if kind == "tv" else MediaType.MOVIE, tid)
                    if not data or int(data.get("id") or 0) != tid:
                        misses += 1
                        self.store.cache_put("enrichment_cache", {retry_key: True})
                        if misses >= 3:
                            raise ConnectionError()
                        self.log(f"TMDB 暂无关联详情 {key}，跳过并保留旧缓存", level="WARN")
                        if not it:
                            continue
                        data = None
                    else:
                        misses = 0
                    if data:
                        result = card(kind, data, self.today)
                        if result and kind == "movie":
                            result["digital_date"] = extract_digital_release_date(data)
                        self.store.cache_put("enrichment_cache", {key: result})
                        cache[key] = (self.now, result)
                        it = result
                except Exception as exc:
                    self.warn("TMDB 关联详情", exc)
            if not it:
                continue
            it = dict(it)
            if is_untitled_placeholder(it.get("title") or ""):
                it["release_date"] = ""
                it["bucket"] = "tbd"
            elif it["release_date"]:
                it["bucket"] = "upcoming" if it["release_date"] > self.today.isoformat() else "released"
            orig_lang = str(it.pop("original_language", "") or "").lower()
            title_str = str(it.get("title") or "")
            non_main_lang = (bool(orig_lang) and orig_lang not in _MAIN_LANGS) or (
                not orig_lang and bool(re.search(r"[\u00c0-\u024f]", title_str))
            )
            if (
                source == "spinoff"
                and it["bucket"] == "released"
                and int(it.get("vote_count") or 0) == 0
                and not has_cjk(title_str)
                and non_main_lang
            ):
                continue

            it["vote_average"] = round(float(it.get("vote_average") or 0), 1)
            group = edge.get("group")
            group_name = str(edge.get("group_name") or "").strip()
            family = ("wd:" + group if source == "universe" and group else
                      group or seed["family"])
            fam_label = group_name if (source == "universe" and group_name) else seed["title"]
            label = "同宇宙" if source == "universe" else ("衍生剧" if kind == "tv" else "衍生电影")
            if source == "anime":
                label = {"MOVIE": "动画剧场版", "OVA": "OVA", "SPECIAL": "动画番外"}.get(edge["format"], "关联动画")
            src_txt = f"源自《{seed['title']}》"
            if source == "universe" and group_name and group_name != seed["title"]:
                src_txt = f"源自《{seed['title']}》· {group_name}"
            it.update(rel_type=source, family_key=family, family_name=fam_label,
                      relation_label=label, source_titles=src_txt)
            yield it

    def related(self, movies, shows, owned, excluded, live):
        relations = self.store.cache_rows("relation_cache")
        cache = self.store.cache_rows("enrichment_cache")
        movie_map = self.store.get_movie_cache_map()
        targets = {}
        self._cov_cached = 0
        self._cov_total = 0

        for source in ("spinoff", "anime", "universe"):
            if not self.opts[source]:
                continue
            pairs = [("tv", shows), ("movie", movies)]
            if source == "anime" and self.today.toordinal() % 2:
                pairs.reverse()
            for kind, items in pairs:
                seeds = {}
                for it in items:
                    if it["library"].startswith("动画") != (source == "anime"):
                        continue
                    tid = int(it["tmdb_id"])
                    cid = movie_map.get(tid, {}).get("collection_id") if kind == "movie" else None
                    family = f"collection:{cid}" if cid else f"{kind}:{tid}"
                    seeds[tid] = dict(it, kind=kind, family=family)
                all_ids = sorted(n for k, n in owned if k == kind)
                edges = self.graph(source, kind, seeds, all_ids, relations)
                if source == "anime":
                    edges = sorted(edges, key=lambda e: cache.get(f"match:{e[2]['ani']}", (0,))[0])
                for src, seed, edge in edges:
                    if self.stopped():
                        return []
                    pair = self.resolve(edge, cache)
                    if pair and pair not in excluded:
                        targets.setdefault(pair, (src, seed, edge))
        excluded.update(targets)
        rows = list(self.hydrate(targets, cache))
        if self.stopped():
            return []
        new, _ = self.store.sync_sequel_items(rows, live, origin="related", preserve_flags=True,
                                               prune_missing=not self.failed)

        cov_pct = int(round(self._cov_cached * 100 / self._cov_total)) if self._cov_total > 0 else 100
        # Excluded genres/remakes are resolved too. Count only missing responses.
        pending_details = sum(f"{kind}:{tid}" not in cache for kind, tid in targets)
        coverage = {
            "cached": self._cov_cached,
            "total": self._cov_total,
            "percent": min(100, cov_pct),
            "candidates": len(targets),
            "hydrated": len(rows),
            "pending_details": pending_details,
            "complete": (self._cov_cached >= self._cov_total) and (pending_details == 0),
        }
        self.store.set_meta_json("graph_coverage", coverage)
        self.log(
            f"衍生图谱落盘 {len(rows)} 条，候选 {len(targets)} 条（图谱索引 {self._cov_cached}/{self._cov_total} · {coverage['percent']}%）"
        )
        return new

    def _enrich_digital_dates(self, rows, enrich_cache):
        """Probe TMDB digital/physical release dates (type 4/5) for top recent foreign movies (7d cached, capped)."""
        candidates = [
            r for r in rows
            if r["media_type"] == "movie" and r["bucket"] == "released" and r.get("source_library") == "外语影片"
        ]
        probed = 0
        for row in candidates:
            if self.stopped():
                break
            dkey = f"digital:movie:{row['tmdb_id']}"
            ts, cached_val = enrich_cache.get(dkey, (0, None))
            if cached_val:
                row["digital_date"] = str(cached_val)
            if (cached_val is not None and (self.now - ts) < 7 * DAY
                    or self.digital_budget <= 0 or "TMDB 数字版" in self.failed):
                continue
            self.digital_budget -= 1
            try:
                self._pace_discover()
                info = self.tmdb.get_info(MediaType.MOVIE, int(row["tmdb_id"]))
                if not info:
                    raise ConnectionError()
                ddate = extract_digital_release_date(info)
                self.store.cache_put("enrichment_cache", {dkey: ddate})
                enrich_cache[dkey] = (self.now, ddate)
                row["digital_date"] = ddate
                if ddate:
                    probed += 1
            except Exception as exc:
                self.warn("TMDB 数字版", exc)
        return probed

    def _pace_discover(self):
        wait = getattr(self, "_next_request", 0) - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        self._next_request = time.monotonic() + 0.3

    def _refresh_watch(self, pool, excluded, cache):
        """Carry an announced title over its launch even when it falls off Discover."""
        day = self.today.isoformat()
        floor = (self.today - timedelta(days=89)).isoformat()
        with self.store.reader() as conn:
            old = [dict(r) for r in conn.execute(
                "SELECT * FROM sequel_items WHERE origin='premiere' AND is_ignored=0 "
                "AND release_date <= ? AND (release_date >= ? OR digital_date >= ?)",
                (day, floor, floor))]
        watching = {identity(r): r for r in old if identity(r) not in excluded
                    and release_day(r, day) >= floor
                    and (r["bucket"] == "upcoming" or not _passes_recent_gate(r))}
        found = {(kind, int(d["id"])) for kind, d, _ in pool if d.get("id")}
        # Daily Discover covers the bulk. Rotate titles missing from its pages,
        # favouring today's premieres, without bursting into one request per card.
        def key(pair):
            return f"watch:{pair[0]}:{pair[1]}"
        pending = sorted(watching.keys() - found, key=lambda pair: (
            watching[pair]["release_date"] != day, cache.get(key(pair), (0,))[0]))
        budget = 24
        fallback = []
        for pair in pending:
            if self.stopped():
                break
            kind, tid = pair
            stamp, hit = cache.get(key(pair), (0, None))
            if date.fromtimestamp(stamp) != self.today:
                hit = None
                if budget and not ({"TMDB Discover", "TMDB 新片复查"} & self.failed):
                    budget -= 1
                    try:
                        self._pace_discover()
                        data = self.tmdb.get_info(MediaType.MOVIE if kind == "movie" else MediaType.TV, tid)
                        if not isinstance(data, dict) or data.get("id") != tid:
                            raise ConnectionError()
                        hit = {k: v for k, v in data.items() if k in DISCOVER_FIELDS}
                        if kind == "movie":
                            hit["digital_date"] = extract_digital_release_date(data)
                        self.store.cache_put("premiere_cache", {key(pair): hit})
                    except Exception as exc:
                        self.warn("TMDB 新片复查", exc)
            if hit:
                pool.append((kind, hit, "watch"))
            else:
                fallback.append(dict(watching[pair], bucket="released"))
        return watching.keys(), fallback

    def discover(self, excluded, live):
        cache = self.store.cache_rows("premiere_cache")
        enrich_cache = self.store.cache_rows("enrichment_cache")
        pool = []
        days = self.opts["future_days"]
        m_past = self.opts["movie_past_days"]
        tv_past = self.opts["tv_past_days"]
        tomorrow = self.today + timedelta(days=1)
        future_end = self.today + timedelta(days=days)
        movie_recent_start = self.today - timedelta(days=m_past)
        movie_primary_floor = self.today - timedelta(days=365)
        tv_recent_start = self.today - timedelta(days=tv_past)

        for kind in ("movie", "tv"):
            api = self.tmdb.discover_movies if kind == "movie" else self.tmdb.discover_tvs
            queries = [{}, {"with_genres": "16"}, {"with_original_language": "zh"}]
            if kind == "tv":
                queries += [{"with_original_language": lang} for lang in ("ja", "ko")]

            if kind == "movie":
                windows = [
                    ("upcoming", "popularity.desc", 5, {
                        "primary_release_date.gte": tomorrow.isoformat(),
                        "primary_release_date.lte": future_end.isoformat(),
                    }),
                    # Use release_date + with_release_type=3|4 (theatrical/digital) + primary>=1y ago to catch festival films without old rereleases
                    ("recent_pop", "popularity.desc", 2, {
                        "release_date.gte": movie_recent_start.isoformat(),
                        "release_date.lte": self.today.isoformat(),
                        "with_release_type": "3|4",
                        "primary_release_date.gte": movie_primary_floor.isoformat(),
                        "vote_count.gte": 8,
                    }),
                    ("recent_votes", "vote_count.desc", 1, {
                        "release_date.gte": movie_recent_start.isoformat(),
                        "release_date.lte": self.today.isoformat(),
                        "with_release_type": "3|4",
                        "primary_release_date.gte": movie_primary_floor.isoformat(),
                        "vote_count.gte": 15,
                    }),
                ]
            else:
                windows = [
                    ("upcoming", "popularity.desc", 5, {
                        "first_air_date.gte": tomorrow.isoformat(),
                        "first_air_date.lte": future_end.isoformat(),
                    }),
                    ("recent_pop", "popularity.desc", 2, {
                        "first_air_date.gte": tv_recent_start.isoformat(),
                        "first_air_date.lte": self.today.isoformat(),
                        "vote_count.gte": 2,
                    }),
                    ("recent_votes", "vote_count.desc", 1, {
                        "first_air_date.gte": tv_recent_start.isoformat(),
                        "first_air_date.lte": self.today.isoformat(),
                        "vote_count.gte": 5,
                    }),
                ]

            # Discover popularity and vote rankings miss brand new releases. Fetch
            # first dates separately, including a dedicated zero-vote search.
            field = "primary_release_date" if kind == "movie" else "first_air_date"
            for tag, span in (("launch", 30), ("unrated", 90)):
                params = {f"{field}.gte": (self.today - timedelta(days=span - 1)).isoformat(),
                          f"{field}.lte": self.today.isoformat()}
                if tag == "unrated":
                    params["vote_count.lte"] = 0
                windows.append((tag, "popularity.desc", 2, params))
            for wname, sort_by, pages, win_params in windows:
                for query in queries:
                    target = classify(kind, {"genre_ids": [16] if "with_genres" in query else [],
                                             "original_language": query.get("with_original_language")})
                    for page in range(1, pages + 1):
                        if self.stopped():
                            return
                        span_tag = days if wname == "upcoming" else (m_past if kind == "movie" else tv_past)
                        span_tag = {"launch": 30, "unrated": 90}.get(wname, span_tag)
                        key = f"v4:{wname}:{kind}:{span_tag}:{query}:{page}"
                        stamp, hits = cache.get(key, (0, []))
                        if not stamp:
                            hits = cache.get(key.replace("v4:", "v3:", 1), (0, []))[1]
                        if date.fromtimestamp(stamp) != self.today and "TMDB Discover" not in self.failed:
                            try:
                                req_params = {
                                    **query,
                                    **win_params,
                                    "page": page,
                                    "sort_by": sort_by,
                                    "include_adult": "false",
                                    "without_genres": "10763,10764,10766,10767",
                                }
                                if kind == "movie" and wname != "upcoming":
                                    req_params["primary_release_date.lte"] = self.today.isoformat()
                                    req_params["with_runtime.gte"] = (45 if query.get("with_genres") == "16"
                                                                      else 70 if query.get("with_original_language") == "zh" else 65)
                                self._pace_discover()
                                result = api(req_params)
                                if result is None or (not result and page == 1 and not query and wname == "upcoming"):
                                    raise ConnectionError()
                                hits = [{k: v for k, v in row.items() if k in DISCOVER_FIELDS} for row in result]
                                self.store.cache_put("premiere_cache", {key: hits})
                                cache[key] = (self.now, hits)
                            except Exception as exc:
                                self.warn("TMDB Discover", exc)
                        # Only fresh recent queries attest to delayed festival releases.
                        fresh = date.fromtimestamp(cache.get(key, (0,))[0]) == self.today
                        pool.extend((kind, row, wname if fresh else "") for row in hits)
                        if len(hits) < 20:
                            break
                        if wname == "upcoming":
                            # Count eligible, unique records after exclusion, not raw page length.
                            selected = premieres(pool, excluded, self.today, days, self.opts["per_library"])
                            if sum(it["bucket"] == "upcoming" and it["source_library"] == target
                                   for it in selected) >= self.opts["per_library"]:
                                break

        watching, fallback = self._refresh_watch(pool, excluded, cache)
        for kind, data, _ in pool:
            if kind == "movie" and not data.get("digital_date"):
                digital = enrich_cache.get(f"digital:movie:{data.get('id')}", (0, ""))[1]
                if valid_day(digital):
                    data["digital_date"] = digital
        rows = premieres(
            pool,
            excluded,
            self.today,
            days,
            self.opts["per_library"],
            movie_past_days=m_past,
            tv_past_days=tv_past,
            watching=watching,
        )
        rows.extend(fallback)
        if self.stopped():
            return
        dig_hits = self._enrich_digital_dates(rows, enrich_cache)
        if self.stopped():
            return
        self.store.sync_sequel_items(rows, live, origin="premiere", preserve_flags=True,
                                     prune_missing="TMDB Discover" not in self.failed)
        up_cnt = sum(1 for r in rows if r["bucket"] == "upcoming")
        rec_cnt = len(rows) - up_cnt
        zeros = sum(it["bucket"] == "released" and not it["vote_count"] for it in rows)
        self.log(
            f"新片定档落盘 {len(rows)} 条（未来定档 {up_cnt} + 已上线 {rec_cnt}，其中暂无评分 {zeros}，数字版已探测 {dig_hits} 部；"
            f"电影回看 {m_past} 天 / 剧集回看 {tv_past} 天 / 未来 {days} 天）"
        )

    def run(self, movies, shows, owned, live, owned_keys=None):
        self.store.remove_owned_extras(owned, owned_keys=owned_keys)
        excluded = set(owned)
        alerts = []
        for stage in ("衍生图谱", "新片定档"):
            if self.stopped():
                break
            try:
                if stage == "新片定档" and not self.opts["premiere"]:
                    continue
                self.log(f"开始{stage}阶段")
                self.progress(stage, 0, 1)
                if stage == "衍生图谱":
                    excluded = set(owned) | {identity(it) for it in self.store.snapshot()["items"] if it["origin"] == "sequel"}
                    alerts = self.related(movies, shows, owned, excluded, live)
                else:
                    excluded.update(identity(it) for it in self.store.snapshot()["items"] if it["origin"] != "premiere")
                    self.discover(excluded, live)
            except Exception as exc:
                self.warn(stage, exc)
        return alerts
