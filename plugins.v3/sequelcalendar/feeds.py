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
EXCLUDED = {10763, 10764, 10766, 10767}
LABELS = {"anime": "动画关联", "spinoff": "衍生影视", "universe": "同宇宙", "premiere": "新片定档"}
DEFAULTS = {"anime": True, "spinoff": True, "universe": True, "premiere": True,
            "future_days": 90, "per_library": 20, "show_undated": False}


def settings(values):
    opts = dict(DEFAULTS)
    for key, default in DEFAULTS.items():
        raw = values.get(key, default)
        if isinstance(default, bool):
            opts[key] = raw is True or str(raw).lower() in ("true", "1")
        else:
            try:
                opts[key] = max(1, min(365 if key == "future_days" else 100, int(raw)))
            except (ValueError, TypeError):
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
    return {
        "item_key": f"tv:{tid}:s1" if tv else f"movie:{tid}", "media_type": kind,
        "tmdb_id": tid, "season_number": 1 if tv else 0, "title": title,
        "original_title": data.get("original_name" if tv else "original_title") or "",
        "release_date": day, "year": day[:4], "poster_path": str(data.get("poster_path") or "").strip(),
        "bucket": ("upcoming" if day > today.isoformat() else "released") if day else "tbd",
        "vote_average": float(data.get("vote_average") or 0), "vote_count": int(data.get("vote_count") or 0),
        "popularity": float(data.get("popularity") or 0), "overview": (data.get("overview") or "")[:600],
        "source_library": classify(kind, data),
    }


def premieres(pool, excluded, today, days, cap):
    start, end = (today - timedelta(days=14)).isoformat(), (today + timedelta(days=days)).isoformat()
    accepted, counts = {}, {}
    for kind, data in sorted(pool, key=lambda entry: -float(entry[1].get("popularity") or 0)):
        it = card(kind, data, today)
        if not it or not it["poster_path"] or not start <= it["release_date"] <= end:
            continue
        key, lib = (kind, it["tmdb_id"]), it["source_library"]
        if key in excluded or key in accepted or counts.get(lib, 0) >= cap:
            continue
        it.update(rel_type="premiere", relation_label="新片定档", source_titles="TMDB 新片定档")
        accepted[key] = it
        counts[lib] = counts.get(lib, 0) + 1
    return list(accepted.values())


WIKI = """SELECT DISTINCT ?id ?group ?movie ?tv WHERE {
 hint:Query hint:optimizer "None" .
 VALUES ?id { %s }
 ?s wdt:%s ?id .
 %s
 FILTER(?s != ?t)
 OPTIONAL { ?t wdt:P4947 ?movie }
 OPTIONAL { ?t wdt:P4983 ?tv }
 FILTER(BOUND(?movie) || BOUND(?tv))
}"""


def wiki_batches(pending, universe):
    # Tail batches reuse real library IDs. Never submit per-title SPARQL queries.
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
    clause = ("?s wdt:P179 ?group . ?t wdt:P179 ?group ." if relation == "universe"
              else "?s (wdt:P4969|^wdt:P144) ?t .")
    return WIKI % (" ".join(f'"{int(n)}"' for n in ids),
                   "P4947" if kind == "movie" else "P4983", clause)


def parse_wiki(payload, ids):
    result = {n: [] for n in ids}
    for row in payload["results"]["bindings"]:
        source = row["id"]["value"]
        if not source.isdigit() or int(source) not in result:
            continue
        group = row.get("group", {}).get("value", "").split("/")[-1]
        for kind in ("movie", "tv"):
            target = row.get(kind, {}).get("value", "")
            if target.isdigit() and int(target) > 0:
                result[int(source)].append({"kind": kind, "id": int(target),
                                            "group": group if re.fullmatch(r"Q\d+", group) else ""})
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
    # Accept a unique exact name + year; reject TMDB fuzzy matches and ambiguous remakes.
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
        self.detail_budget = 80
        self.match_budget = 32

    def warn(self, source, exc):
        if source not in self.failed:
            code = getattr(getattr(exc, "response", None), "status_code", None)
            reason = f"HTTP {code}" if isinstance(code, int) else type(exc).__name__
            self.log(f"{source} 暂不可用（{reason}），沿用缓存，下轮继续", level="WARN")
        self.failed.add(source)

    @staticmethod
    def request(method, url, **params):
        from app.runtime.settings import get_runtime_setting
        res = requests.request(method, url, proxies=get_runtime_setting("PROXY") or None,
                               headers={"User-Agent": "MoviePilot-SequelCalendar/1.4 (https://github.com/distress1023/MoviePilot-Plugins)"},
                               timeout=(5, 16), **params)
        res.raise_for_status()
        data = res.json()
        if data.get("errors"):
            raise ValueError("incomplete result")
        return data

    def graph(self, source, kind, seeds, all_ids, cache):
        prefix = f"{source}:{kind}:"
        key = lambda tid: prefix + str(tid)
        checked = lambda tid: cache.get(key(tid), (0, []))[0]
        pending = sorted((n for n in seeds if self.now - checked(n) >= 30 * DAY), key=checked)
        anime = source == "anime"
        name = "AniList" if anime else "Wikidata"
        if pending and name not in self.failed:
            # A slow SPARQL batch must not block all remaining IDs on the next scan.
            cursor_key = "cursor:" + prefix
            cursor = int(self.store.get_meta(cursor_key, "0"))
            if cursor in pending:
                offset = pending.index(cursor)
                pending = pending[offset:] + pending[:offset]
            batches = ([pending[i:i+4] for i in range(0, min(len(pending), 24), 4)] if anime
                       else wiki_batches(pending[:420], all_ids))
            try:
                for ids in batches:
                    if self.stopped():
                        return
                    if anime:
                        delay = getattr(self, "next_anime", 0) - time.monotonic()
                        # Four aliased lookups may use four quota units. Keep the
                        # combined movie/TV rate below 30 per minute and allow stop.
                        while delay > 0:
                            if self.stopped():
                                return
                            time.sleep(min(delay, 0.4))
                            delay = self.next_anime - time.monotonic()
                        payload = self.request("POST", "https://graphql.anilist.co",
                                               json=anime_query([seeds[n] for n in ids]))
                        self.next_anime = time.monotonic() + 8.2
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
                    self.store.set_meta(cursor_key, str(pending[(4 if anime else 70) % len(pending)]))
                self.warn(name, exc)
            suffix = "，余项分批续查" if pending else ""
            self.log(f"{LABELS[source]} {kind} 关系缓存 {len(seeds)-len(pending)}/{len(seeds)}{suffix}")
        for n, seed in seeds.items():
            for edge in cache.get(key(n), (0, []))[1]:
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

        # Split a cold-start budget fairly among anime, direct spin-offs and universes.
        groups = [[p for p in targets if targets[p][0] == src] for src in ("anime", "spinoff", "universe")]
        order = [p for group in zip_longest(*groups) for p in group if p]
        pending = []
        for pair in order:
            ts, prior = cache.get("%s:%s" % pair, (0, None))
            if prior and self.now - ts >= DAY and (not prior["release_date"] or not prior["poster_path"]):
                pending.append(pair)
        # Reserve a share of each scan for previously undated works.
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
                        # Deleted or merged TMDB IDs are not a reason to stop the whole queue.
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
                        self.store.cache_put("enrichment_cache", {key: result})
                        it = result
                except Exception as exc:
                    self.warn("TMDB 关联详情", exc)
            if not it:
                continue
            it = dict(it)
            if it["release_date"]:
                it["bucket"] = "upcoming" if it["release_date"] > self.today.isoformat() else "released"
            group = edge.get("group")
            family = ("wd:" + group if source == "universe" and group else
                      group or seed["family"])
            label = "同宇宙" if source == "universe" else ("衍生剧" if kind == "tv" else "衍生电影")
            if source == "anime":
                label = {"MOVIE": "动画剧场版", "OVA": "OVA", "SPECIAL": "动画番外"}.get(edge["format"], "关联动画")
            it.update(rel_type=source, family_key=family, family_name=seed["title"],
                      relation_label=label, source_titles=f"源自《{seed['title']}》")
            yield it

    def related(self, movies, shows, owned, excluded, live):
        relations = self.store.cache_rows("relation_cache")
        cache = self.store.cache_rows("enrichment_cache")
        movie_map = self.store.get_movie_cache_map()
        targets = {}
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
        # Reserve unresolved details too so Discover cannot claim a known relation.
        excluded.update(targets)
        rows = list(self.hydrate(targets, cache))
        if self.stopped():
            return []
        new, _ = self.store.sync_sequel_items(rows, live, origin="related", preserve_flags=True,
                                               prune_missing=not self.failed)
        self.log(f"衍生图谱落盘 {len(rows)} 条，候选 {len(targets)} 条，未补齐的详情下轮继续")
        return new

    def discover(self, excluded, live):
        cache = self.store.cache_rows("premiere_cache")
        pool = []
        days = self.opts["future_days"]
        start, end = self.today - timedelta(days=14), self.today + timedelta(days=days)
        for kind in ("movie", "tv"):
            api = self.tmdb.discover_movies if kind == "movie" else self.tmdb.discover_tvs
            field = "primary_release_date" if kind == "movie" else "first_air_date"
            queries = [{}, {"with_genres": "16"}, {"with_original_language": "zh"}]
            if kind == "tv":
                queries += [{"with_original_language": lang} for lang in ("ja", "ko")]
            for query in queries:
                pages = min(5, 1 + self.opts["per_library"] // 20)
                for page in range(1, pages+1):
                    if self.stopped():
                        return
                    key = f"{kind}:{days}:{query}:{page}"
                    stamp, hits = cache.get(key, (0, []))
                    if date.fromtimestamp(stamp) != self.today and "TMDB Discover" not in self.failed:
                        try:
                            result = api({**query, "page": page, "sort_by": "popularity.desc",
                                          "include_adult": "false", "without_genres": "10763,10764,10766,10767",
                                          field+".gte": start.isoformat(), field+".lte": end.isoformat()})
                            if result is None or (not result and (hits or (page == 1 and not query))):
                                raise ConnectionError()
                            hits = [{k: v for k, v in row.items() if k in {
                                "id", "title", "name", "original_title", "original_name", "overview", "poster_path",
                                "genre_ids", "original_language", "origin_country", "first_air_date", "release_date",
                                "vote_average", "vote_count", "popularity", "adult"}} for row in result]
                            self.store.cache_put("premiere_cache", {key: hits})
                        except Exception as exc:
                            self.warn("TMDB Discover", exc)
                    pool.extend((kind, row) for row in hits)
                    if len(hits) < 20:
                        break
        rows = premieres(pool, excluded, self.today, days, self.opts["per_library"])
        if self.stopped():
            return
        self.store.sync_sequel_items(rows, live, origin="premiere", preserve_flags=True,
                                     prune_missing="TMDB Discover" not in self.failed)
        self.log(f"新片定档落盘 {len(rows)} 条，七库去重，时间范围 {start} 至 {end}")

    def run(self, movies, shows, owned, live):
        self.store.remove_owned_extras(owned)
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
                    # Existing relations must still be hydrated and rechecked.
                    excluded = set(owned) | {identity(it) for it in self.store.snapshot()["items"] if it["origin"] == "sequel"}
                    alerts = self.related(movies, shows, owned, excluded, live)
                else:
                    excluded.update(identity(it) for it in self.store.snapshot()["items"] if it["origin"] != "premiere")
                    self.discover(excluded, live)
            except Exception as exc:
                self.warn(stage, exc)
        return alerts
