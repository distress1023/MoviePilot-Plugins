"""Regression tests for SequelCalendar v1.8.0 subscription-centered view and progress."""
from __future__ import annotations

import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parent.parent
PLUGINS_ROOT = REPO_ROOT / "plugins.v3"
if str(PLUGINS_ROOT) not in sys.path:
    sys.path.insert(0, str(PLUGINS_ROOT))

from sequelcalendar import SequelCalendar  # noqa: E402
from sequelcalendar.emby_reader import DEFAULT_TRACKED_LIBRARIES, EmbyLibraryReader  # noqa: E402
from sequelcalendar.feeds import settings  # noqa: E402
from sequelcalendar.store import SequelStore  # noqa: E402
from sequelcalendar.subscriptions import (  # noqa: E402
    UNMATCHED_LIBRARY,
    format_progress_detail,
    format_progress_text,
    movie_progress,
    normalize_subscription,
    normalize_subscriptions,
    tv_progress,
    unverified_progress,
)


def make_sub(sub_id, name, type_, media_id, season=None, **extra):
    return SimpleNamespace(
        id=sub_id, name=name, year=str(extra.get("year", "2026")), type=type_, season=season,
        poster=extra.get("poster", f"https://image.example.invalid/poster/{sub_id}.jpg"),
        backdrop=extra.get("backdrop", ""), vote=extra.get("vote", 7.0),
        description=extra.get("description", f"{name} 简介"),
        media_source=extra.get("media_source", "themoviedb"), media_id=str(media_id),
        total_episode=extra.get("total_episode", 0), start_episode=extra.get("start_episode", 0),
        lack_episode=extra.get("lack_episode"), state=extra.get("state", "R"),
        last_update=extra.get("last_update", "2026-12-29 05:00:00"), username="tester",
    )


def make_item(key, **extra):
    is_tv = key.startswith("tv:")
    parts = key.split(":")
    tid = int(parts[1])
    season = int(parts[2][1:]) if is_tv else 0
    base = {
        "item_key": key, "media_type": "tv" if is_tv else "movie", "tmdb_id": tid,
        "season_number": season, "title": extra.pop("title", f"Title {key}"),
        "season_name": f"第 {season} 季" if is_tv else "", "original_title": "",
        "release_date": extra.pop("release_date", "2026-12-01"), "year": "2026",
        "status": "已上映", "poster_path": "/p.jpg", "vote_average": 7.0, "overview": "日历简介",
        "episode_count": 0, "collection_name": "", "source_library": "外语剧集" if is_tv else "外语影片",
        "source_titles": "", "bucket": extra.pop("bucket", "released"), "origin": extra.pop("origin", "sequel"),
        "rel_type": "", "relation_label": "",
        "family_key": extra.pop("family_key", f"tv:{tid}" if is_tv else f"collection:{tid}"),
        "family_name": "Family", "vote_count": 100, "popularity": 1.0, "digital_date": "",
    }
    base.update(extra)
    return base


def ep(n, season=1, series="s1", **extra):
    item = {
        "Type": "Episode", "IndexNumber": n, "ParentIndexNumber": season,
        "SeriesId": series, "SeasonId": f"{series}:season:{season}",
        "MediaSources": [{"Id": f"{series}-{season}-{n}"}],
    }
    item.update(extra)
    return item


def sixteen_subs():
    movies = [
        (61, "沙丘3", 1170608), (37, "勇敢者游戏3", 1260649), (39, "挖掘者", 1248832),
        (66, "魔法秘境", 1538497), (441, "塞尔达传说", 1177369),
        (25, "如何干一票大的", 1437511), (177, "JOJO的奇妙冒险", 387470),
        (450, "疯癫老人日记", 1444454), (459, "神探之痕迹", 1439171), (509, "野兽座驾", 1185344),
    ]
    subs = [make_sub(i, n, "电影", tid, lack_episode=None) for i, n, tid in movies]
    tv = [
        (525, "七王国的骑士", 224372, 2, 6, 6), (399, "沃特崛起", 259878, 1, 8, 8),
        (293, "哈利·波特", 224377, 1, 8, 6), (474, "谜探路德维希", 243360, 2, 6, 3),
        (506, "秘蜜", 287296, 1, 6, 6), (523, "心诉", 279405, 1, 30, 6),
    ]
    subs += [make_sub(i, n, "电视剧", tid, season=season, total_episode=total, lack_episode=lack)
             for i, n, tid, season, total, lack in tv]
    return subs


def make_plugin(store):
    plugin = SequelCalendar.__new__(SequelCalendar)
    plugin._store = store
    plugin._extras = settings({"anime": False, "spinoff": False, "universe": False, "premiere": False})
    plugin._libraries = list(DEFAULT_TRACKED_LIBRARIES)
    plugin._emby_server = ""
    plugin._only_newer_movies = True
    plugin._only_newer_seasons = True
    plugin._ignore_specials = True
    plugin._notify_new = False
    plugin._min_vote = 0.0
    plugin._max_workers = 1
    plugin._sub_lock = threading.Lock()
    plugin._last_sub_sync_ts = 1e12
    plugin._stop_event = threading.Event()
    plugin._progress = {"running": False}
    plugin._enabled = True
    plugin._version = "x"
    plugin._notification_channel_ids = []
    plugin._sehuatang_accounts = []
    plugin._proxies = {}
    plugin._crons = {}
    plugin._source_modes = {}
    plugin._sites = []
    plugin._uids = {}
    plugin._evening = False
    plugin._daily_summary = False
    plugin._keep_days = 30
    plugin._checkin_enabled = False
    plugin._fetched_subscribe_records = None
    plugin._last_subscription_stats = None
    plugin.get_data_path = lambda: str(store.db_path.parent)
    return plugin


class FakeReader:
    def __init__(self, lookup, episodes):
        self.lookup = lookup
        self.episodes = episodes
        self.lookup_calls = []
        self.episode_calls = []

    def lookup_tmdb_items(self, targets, library_names=None):
        self.lookup_calls.append(list(targets))
        if isinstance(self.lookup, Exception):
            raise self.lookup
        return self.lookup

    def fetch_series_season_episodes(self, series_id, season):
        self.episode_calls.append((str(series_id), int(season)))
        value = self.episodes.get((str(series_id), int(season)))
        if isinstance(value, Exception):
            raise value
        return value


class TestSubscriptionModel(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        self.store = SequelStore(Path(self.tmp) / "sc.db")
        self.subs = sixteen_subs()

    def seed_existing_seven(self):
        keys = ["movie:1170608", "movie:1260649", "movie:1248832", "movie:1538497",
                "movie:1177369", "tv:224372:s2", "tv:259878:s1"]
        self.store.sync_sequel_items([
            make_item(k, title=f"Title {k}", bucket="released" if not k.startswith("tv:") else "upcoming",
                      release_date="2026-12-01" if not k.startswith("tv:") else "2027-02-21")
            for k in keys
        ], {})

    def test_normalize_and_fallback_identity(self):
        good = normalize_subscription(make_sub(1, "电影", "电影", 123))
        self.assertEqual((good["item_key"], good["exact"], good["media_type"], good["tmdb_id"]),
                         ("movie:123", 1, "movie", 123))
        tv = normalize_subscription(make_sub(2, "剧", "电视剧", 456, season=2))
        self.assertEqual((tv["item_key"], tv["exact"], tv["season_number"]), ("tv:456:s2", 1, 2))
        missing_season = normalize_subscription(make_sub(3, "剧", "电视剧", 456))
        self.assertEqual((missing_season["item_key"], missing_season["exact"]), ("mp:3", 0))
        non_tmdb = normalize_subscription(make_sub(4, "剧", "电视剧", 456, season=1, media_source="douban"))
        self.assertEqual((non_tmdb["item_key"], non_tmdb["exact"], non_tmdb["tmdb_id"]), ("mp:4", 0, 0))
        unknown_type = normalize_subscription(make_sub(5, "未知", "", 456))
        self.assertEqual((unknown_type["item_key"], unknown_type["exact"]), ("mp:5", 0))
        self.assertEqual(len(normalize_subscriptions([make_sub(1, "a", "电影", 1), make_sub(1, "dup", "电影", 1)])), 1)

    def test_sixteen_targets_and_nine_subscription_only_cards(self):
        self.seed_existing_seven()
        stats = self.store.sync_subscriptions(self.subs)
        self.assertEqual(stats["total"], 16)
        self.assertEqual(stats["added"], 16)
        self.assertEqual(stats["flags_changed"], 7)
        expected = {normalize_subscription(s)["item_key"] for s in self.subs}
        rows, total = self.store.query_items(tab="subscribed", page_size=0)
        self.assertEqual(total, 16)
        self.assertEqual({r["item_key"] for r in rows}, expected)
        self.assertEqual(len({r["item_key"] for r in rows}), 16)
        self.assertEqual(sum(1 for r in rows if r["subscription_only"]), 9)
        self.assertEqual(sum(1 for r in rows if r["media_type"] == "movie"), 10)
        self.assertEqual(sum(1 for r in rows if r["media_type"] == "tv"), 6)
        fac = self.store.get_faceted_counts(tab="subscribed")
        self.assertEqual(fac["tab_counts"]["subscribed"], 16)
        self.assertEqual(fac["type_counts"], {"all": 16, "movie": 10, "tv": 6})
        self.assertEqual(sum(fac["library_counts"].values()), 16)
        self.assertEqual(fac["library_counts"][UNMATCHED_LIBRARY], 9)
        # Subscription-only cards never leak into discovery views; the 7 existing unowned
        # calendar candidates may still follow normal discovery rules while subscribed.
        existing_keys = {"movie:1170608", "movie:1260649", "movie:1248832", "movie:1538497",
                         "movie:1177369", "tv:224372:s2", "tv:259878:s1"}
        for tab in ("calendar", "upcoming", "released", "tbd"):
            found, n = self.store.query_items(tab=tab, page_size=0)
            keys = {r["item_key"] for r in found}
            self.assertTrue(keys.issubset(existing_keys), tab)
            self.assertFalse(any(r["subscription_only"] for r in found), tab)
            tabf = self.store.get_faceted_counts(tab=tab)
            self.assertEqual(tabf["tab_counts"]["total"], 7, tab)
        counts = self.store.get_counts()
        self.assertEqual(counts["subscribed"], 16)
        self.assertEqual(counts["total"], 7)
        self.assertEqual((counts["movie"], counts["tv"]), (5, 2))
        # Filtering by library keeps unmapped items visible under the sentinel and in 全部.
        unmapped, n = self.store.query_items(tab="subscribed", library=UNMATCHED_LIBRARY, page_size=0)
        self.assertEqual(n, 9)
        self.assertTrue(all(r["source_library"] == "" for r in unmapped))
        only_tv, n_tv = self.store.query_items(tab="subscribed", media_type="tv", page_size=0)
        self.assertEqual(n_tv, 6)
        self.assertEqual({r["item_key"] for r in only_tv}, {k for k in expected if k.startswith("tv:")})
        # Multiple MP records for the same target merge into one card and keep every ID.
        dup = self.subs + [make_sub(900, "沙丘3 重复", "电影", 1170608)]
        self.store.sync_subscriptions(dup)
        rows, total = self.store.query_items(tab="subscribed", page_size=0)
        self.assertEqual(total, 16)
        movie = next(r for r in rows if r["item_key"] == "movie:1170608")
        self.assertEqual(sorted(movie["subscription_ids"]), [61, 900])
        self.store.sync_subscriptions(dup[:-1])
        self.assertEqual(self.store.query_items(tab="subscribed", page_size=0)[1], 16)
        # Requires removal of the last valid record to drop the card.
        no_dune = [s for s in self.subs if s.id != 61]
        self.store.sync_subscriptions(no_dune)
        self.assertEqual(self.store.query_items(tab="subscribed", page_size=0)[1], 15)
        raw = self.store.get_item("movie:1170608")
        self.assertEqual(raw["is_subscribed"], 0)
        self.assertIn("movie:1170608", {r["item_key"] for r in self.store.query_items(tab="released", page_size=0)[0]})

    def test_progress_examples_and_detail_for_subscription_only(self):
        self.seed_existing_seven()
        self.store.sync_subscriptions(self.subs)
        self.store.upsert_tv_batch([
            {"tmdb_id": 224377, "name": "哈利·波特", "seasons": [{"season_number": 1, "episode_count": 8}]},
            {"tmdb_id": 243360, "name": "谜探路德维希", "seasons": [{"season_number": 2, "episode_count": 6}]},
            {"tmdb_id": 279405, "name": "心诉", "seasons": [{"season_number": 1, "episode_count": 30}]},
        ])
        progress = {
            "tv:224377:s1": tv_progress([ep(1), ep(2)], 1, [normalize_subscription(self.subs[12])], 8),
            "tv:243360:s2": tv_progress([ep(1, 2), ep(2, 2), ep(3, 2)], 2, [normalize_subscription(self.subs[13])], 6),
            "tv:279405:s1": tv_progress([ep(n) for n in range(1, 25)], 1, [normalize_subscription(self.subs[15])], 30),
        }
        self.assertEqual(progress["tv:224377:s1"]["text"], "已入库 2/8 集")
        self.assertEqual(progress["tv:224377:s1"]["detail"], "已入库 2/8 集 · 还缺 6 集（第 3-8 集）")
        self.assertEqual(progress["tv:243360:s2"]["text"], "已入库 3/6 集")
        self.assertEqual(progress["tv:243360:s2"]["detail"], "已入库 3/6 集 · 还缺 3 集（第 4-6 集）")
        self.assertEqual(progress["tv:279405:s1"]["text"], "已入库 24/30 集")
        self.assertEqual(progress["tv:279405:s1"]["detail"], "已入库 24/30 集 · 还缺 6 集（第 25-30 集）")
        changed = self.store.upsert_subscription_progress(progress)
        self.assertEqual(changed, 3)
        self.assertEqual(self.store.upsert_subscription_progress(progress), 0)
        snap = self.store.snapshot()
        items = {x["item_key"]: x for x in snap["subscriptions"]}
        for key, expected in progress.items():
            self.assertEqual(items[key]["progress"]["text"], expected["text"])
            self.assertTrue(items[key]["is_owned"])
            self.assertEqual(items[key]["subscription_only"], 1)
        # Sample cards exit pending discovery views automatically.
        for tab in ("calendar", "upcoming", "released", "tbd"):
            rows, _ = self.store.query_items(tab=tab, page_size=0)
            keys = {r["item_key"] for r in rows}
            for key in progress:
                self.assertNotIn(key, keys)
        # Plugin snapshot/API carries the same subscription list and opens details for cards without calendar rows.
        plugin = make_plugin(self.store)
        api_snap = plugin.get_snapshot_api()["data"]
        self.assertEqual(len(api_snap["subscriptions"]), 16)
        self.assertEqual(len(api_snap["items"]), 16)
        detail = plugin.get_detail_api("tv:224377:s1")
        self.assertTrue(detail["success"])
        self.assertEqual(detail["data"]["progress"]["text"], "已入库 2/8 集")
        self.assertEqual(detail["data"]["overview"], "哈利·波特 简介")
        self.assertTrue(detail["data"]["is_subscribed"])
        # Unmatched fallback card: recognizable by MP subscription id, marked unmatched, opens detail/cinema.
        fallback = make_sub(777, "来源未知剧", "电视剧", "abc", season=1, media_source="douban", poster="")
        self.store.sync_subscriptions(self.subs + [fallback])
        rows, _ = self.store.query_items(tab="subscribed", page_size=0)
        card = next(r for r in rows if r["item_key"] == "mp:777")
        self.assertEqual(card["match_status"], "unmatched")
        self.assertTrue(card["progress"]["text"].startswith("待匹配 · "))
        self.assertIn("进度待核实", card["progress"]["text"])
        self.assertEqual(plugin.get_detail_api("mp:777")["data"]["match_status"], "unmatched")
        cinema = plugin.get_cinema_api("mp:777")
        self.assertTrue(cinema["success"])
        self.assertEqual(cinema["data"], {})
        # Ignore/restore works even for subscription-only cards and never hides the subscription.
        self.assertTrue(self.store.set_ignored("mp:777", True))
        self.assertIn("mp:777", {r["item_key"] for r in self.store.query_items(tab="subscribed", page_size=0)[0]})
        self.assertIn("mp:777", {r["item_key"] for r in self.store.query_items(tab="ignored", page_size=0)[0]})
        self.assertTrue(self.store.set_ignored("mp:777", False))
        self.assertEqual(self.store.query_items(tab="ignored", page_size=0)[1], 0)

    def test_subscription_sync_lifecycle_flags_cache_and_errors(self):
        self.seed_existing_seven()
        stats = self.store.sync_subscriptions(self.subs)
        rev = self.store.snapshot()["revision"]
        self.assertTrue(stats["changed"])
        # Same list is idempotent.
        stats2 = self.store.sync_subscriptions(self.subs)
        self.assertFalse(stats2["changed"])
        self.assertEqual(self.store.snapshot()["revision"], rev)
        # Successful empty list clears subscription view and flags.
        stats3 = self.store.sync_subscriptions([])
        self.assertEqual(stats3["removed"], 16)
        self.assertEqual(self.store.query_items(tab="subscribed", page_size=0)[1], 0)
        self.assertEqual(self.store.get_faceted_counts(tab="subscribed")["tab_counts"]["subscribed"], 0)
        self.assertEqual(self.store.query_items(tab="released", page_size=0)[1], 5)  # raw movies still candidates
        self.assertFalse(self.store.query_items(tab="released", page_size=0)[0][0]["is_subscribed"])
        # Re-subscribe after cleanup works without a library scan.
        stats4 = self.store.sync_subscriptions(self.subs)
        self.assertEqual(stats4["added"], 16)
        self.assertEqual(self.store.query_items(tab="subscribed", page_size=0)[1], 16)
        # Failure keeps the last trusted list and marks error state.
        old_rev = self.store.snapshot()["revision"]
        self.assertTrue(self.store.mark_subscription_sync_error("读取失败"))
        self.assertEqual(self.store.query_items(tab="subscribed", page_size=0)[1], 16)
        snap = self.store.snapshot()
        self.assertEqual(snap["subscription_sync"]["error"], "读取失败")
        self.assertNotEqual(snap["revision"], old_rev)
        # Ending one duplicate subscription keeps card; ending owned subscription hides from all discovery views.
        self.store.sync_sequel_items([
            make_item("tv:224377:s1", title="哈利·波特", bucket="released", source_library="外语剧集"),
        ], {})
        self.store.sync_subscriptions(self.subs)  # mark the newly inserted raw row subscribed while owned
        self.store.sync_sequel_items([], {}, prune_missing=False, owned_keys={"tv:224377:s1"})
        self.assertEqual(self.store.get_item("tv:224377:s1")["is_owned"], 1)
        remaining = [s for s in self.subs if not (s.id == 293)]
        stats5 = self.store.sync_subscriptions(remaining)
        self.assertTrue(stats5["changed"])
        # Owned row still exists, is now unsubscribed/owned and hidden everywhere except ignore management.
        row = self.store.get_item("tv:224377:s1")
        self.assertEqual((row["is_owned"], row["is_subscribed"]), (1, 0))
        for tab in ("subscribed", "released", "calendar", "upcoming"):
            self.assertNotIn("tv:224377:s1", {r["item_key"] for r in self.store.query_items(tab=tab, page_size=0)[0]})
        # Re-adding the subscription restores it to subscribed only.
        self.store.sync_subscriptions(self.subs)
        row = self.store.get_item("tv:224377:s1")
        self.assertEqual((row["is_owned"], row["is_subscribed"]), (1, 1))
        self.assertIn("tv:224377:s1", {r["item_key"] for r in self.store.query_items(tab="subscribed", page_size=0)[0]})
        self.assertNotIn("tv:224377:s1", {r["item_key"] for r in self.store.query_items(tab="released", page_size=0)[0]})

    def test_snapshot_independent_of_discovery_options_and_filters(self):
        self.seed_existing_seven()
        self.store.sync_subscriptions(self.subs)
        plugin = make_plugin(self.store)
        plugin._extras = settings({"future_days": 90, "tv_past_days": 14, "movie_past_days": 14,
                                   "anime": False, "spinoff": False, "universe": False, "premiere": False,
                                   "show_undated": False})
        snap = plugin.get_snapshot_api()["data"]
        self.assertEqual(len(snap["subscriptions"]), 16)
        self.assertEqual({x["item_key"] for x in snap["subscriptions"]},
                         {normalize_subscription(s)["item_key"] for s in self.subs})
        items = {x["item_key"]: x for x in snap["items"]}
        for key in {normalize_subscription(s)["item_key"] for s in self.subs}:
            self.assertIn(key, items)
            self.assertTrue(items[key]["is_subscribed"])
        # Discovery items can be filtered off, but subscription cards remain in subscriptions.
        snap["subscriptions"] = [x for x in snap["subscriptions"] if x["is_subscribed"]]
        self.assertEqual(len(snap["subscriptions"]), 16)


class TestProgressRules(unittest.TestCase):
    def test_tv_progress_partial_complete_unknown_and_filters(self):
        rec = normalize_subscription(make_sub(10, "剧", "电视剧", 100, season=1, total_episode=8))
        p = tv_progress([ep(1), ep(2)], 1, [rec], 8)
        self.assertEqual((p["text"], p["complete"], p["owned_count"], p["missing_count"]), ("已入库 2/8 集", False, 2, 6))
        self.assertEqual(p["missing_episodes"], [3, 4, 5, 6, 7, 8])
        self.assertIn("还缺 6 集", p["detail"])
        full = tv_progress([ep(n) for n in range(1, 9)], 1, [rec], 8)
        self.assertEqual((full["text"], full["complete"], full["missing_count"]), ("已收齐 8/8 集", True, 0))
        unknown = tv_progress([ep(1), ep(2)], 1, [rec], 0)
        # MP total 8 is usable when it is a whole-season subscription and TMDB total is absent.
        self.assertEqual(unknown["text"], "已入库 2/8 集")
        no_total = tv_progress([ep(1), ep(2)], 1, [normalize_subscription(make_sub(11, "剧", "电视剧", 100, season=1, total_episode=0))], 0)
        self.assertEqual(no_total["text"], "已入库 2 集 · 总集数待定")
        # Mid-run or segmented subscription total is not treated as the full season.
        mid = tv_progress([ep(1), ep(2)], 1, [normalize_subscription(
            make_sub(12, "剧", "电视剧", 100, season=1, total_episode=6, start_episode=5))], 0)
        self.assertFalse(mid["total_known"])
        self.assertEqual(mid["text"], "已入库 2 集 · 总集数待定")
        # TMDB total wins and cross-checks a conflicting MP total without claiming complete.
        conflict = tv_progress([ep(n) for n in range(1, 9)], 1, [normalize_subscription(
            make_sub(13, "剧", "电视剧", 100, season=1, total_episode=6))], 8)
        self.assertTrue(conflict["conflict"])
        self.assertFalse(conflict["complete"])
        self.assertNotIn("已收齐", conflict["text"])
        # Out-of-range episode and unreliable multi-episode range never claim complete.
        over = tv_progress([ep(n) for n in range(1, 9)] + [ep(9)], 1, [rec], 8)
        self.assertTrue(over["out_of_range"])
        self.assertFalse(over["complete"])
        self.assertNotIn("已收齐", over["text"])
        bad_range = tv_progress([ep(1, IndexNumberEnd=0), ep(2), ep(3), ep(4), ep(5), ep(6), ep(7), ep(8)], 1, [rec], 8)
        self.assertTrue(bad_range["unreliable_range"])
        self.assertFalse(bad_range["complete"])

    def test_episode_dedup_multiepisode_and_exclusions(self):
        rec = normalize_subscription(make_sub(20, "剧", "电视剧", 200, season=1, total_episode=8))
        items = [
            ep(1, series="dirA"), ep(1, series="dirB"),                 # cross-directory duplicate
            ep(2, series="dirA", MediaSources=[{"Id": "v1"}, {"Id": "v2"}]),  # multi-version
            ep(3, IndexNumberEnd=4),                                     # multi-episode merged file
            ep(5, IsVirtualItem=True),                                   # virtual
            ep(6, LocationType="Virtual"),                               # virtual
            ep(7, MediaSources=[]),                                      # no valid media source
            ep(8, MediaSources=[{"Id": ""}]),                            # invalid media source
            ep(0, series="special"),                                     # special mixed into season
            ep(99, season=0, series="special-zero"),                     # season 0 special
            ep(5, series="valid5"),
            {"Type": "Episode", "IndexNumber": 6, "ParentIndexNumber": 1, "SeriesId": "x", "MediaSources": [{"Id": "ok6"}]},
            ep(7, MediaSources=[{"Id": "ok7"}]),
        ]
        p = tv_progress(items, 1, [rec], 8)
        self.assertFalse(p["complete"])
        self.assertEqual(p["missing_episodes"], [8])  # 1,2,3,4,5,6,7 all correctly counted once
        self.assertEqual(p["text"], "已入库 7/8 集")
        # Add episode 8; still must not treat virtual/special/out-of-season entries as regular.
        items.append(ep(8, season=1))
        full = tv_progress(items, 1, [rec], 8)
        self.assertTrue(full["complete"])
        self.assertEqual(full["text"], "已收齐 8/8 集")
        # Multi-episode merged file expands both ends, missing middle episode is reported.
        mid = tv_progress([ep(1, IndexNumberEnd=2), ep(4), ep(5), ep(6), ep(7), ep(8)], 1, [rec], 8)
        self.assertEqual(mid["owned_count"], 7)
        self.assertEqual(mid["missing_episodes"], [3])
        self.assertIn("还缺 1 集（第 3 集）", mid["detail"])

    def test_movie_progress_and_unverified(self):
        self.assertEqual(movie_progress(True)["text"], "已入库")
        self.assertEqual(movie_progress(False)["text"], "未入库")
        self.assertEqual(unverified_progress("tv")["text"], "进度待核实")
        self.assertIn("待匹配", format_progress_text(unverified_progress("movie"), "unmatched"))
        self.assertIn("待匹配", format_progress_detail(unverified_progress("tv"), "unmatched"))


class TestReaderAndPluginProgress(unittest.TestCase):
    def test_emby_episode_reader_and_lookup_filtering(self):
        reader = EmbyLibraryReader("EMBY", "http://example.invalid", "dummy")
        reader._user_id = "u1"
        calls = []

        def fake_get(path, params=None):
            calls.append((path, dict(params or {})))
            if path == "Library/VirtualFolders":
                return [{"Name": "外语剧集", "Locations": ["/media/tv"]},
                        {"Name": "综艺", "Locations": ["/media/other"]}]
            if path == "Users/u1/Items" and "AnyProviderIdEquals" in (params or {}):
                return {"Items": [
                    {"Id": "ok1", "Name": "剧", "Type": "Series", "ProviderIds": {"Tmdb": "100"}, "Path": "/media/tv/show"},
                    {"Id": "bad", "Name": "剧", "Type": "Series", "ProviderIds": {"Tmdb": "100"}, "Path": "/media/other/show"},
                    {"Id": "wrong", "Name": "别", "Type": "Series", "ProviderIds": {"Tmdb": "999"}, "Path": "/media/tv/x"},
                ]}
            if path == "Shows/ok1/Episodes":
                return {"Items": [ep(1), ep(2)]}
            if path == "Shows/fallback/Episodes":
                return None
            if path == "Shows/fallback/Seasons":
                return {"Items": [{"Id": "season-1", "IndexNumber": 1}]}
            if path == "Users/u1/Items" and (params or {}).get("ParentId") == "season-1":
                return {"Items": [ep(1), ep(2, series="fallback")]}
            if path == "Shows/broken/Episodes":
                return None
            if path == "Shows/broken/Seasons":
                return None
            return None

        reader._get_json = fake_get
        targets = [("tv", 100), ("movie", 100)]
        lookup = reader.lookup_tmdb_items(targets, ["外语剧集"])
        self.assertIsNotNone(lookup)
        self.assertEqual([x["Id"] for x in lookup[("tv", 100)]], ["ok1"])
        # Movie lookup shares same payload in this stub; type mismatch filters it out.
        self.assertEqual(lookup[("movie", 100)], [])
        eps = reader.fetch_series_season_episodes("ok1", 1)
        self.assertEqual(len(eps), 2)
        self.assertIn("IndexNumberEnd", calls[-1][1]["Fields"])
        fallback = reader.fetch_series_season_episodes("fallback", 1)
        self.assertEqual(len(fallback), 2)
        self.assertIsNone(reader.fetch_series_season_episodes("broken", 1))

        def failing(path, params=None):
            return None
        reader._get_json = failing
        self.assertIsNone(reader.lookup_tmdb_items(targets, ["外语剧集"]))

    def test_targeted_progress_refresh_preserves_old_on_failure_and_lookup(self):
        with tempfile.TemporaryDirectory() as td:
            store = SequelStore(Path(td) / "sc.db")
            plugin = make_plugin(store)
            subs = [
                make_sub(1, "哈利·波特", "电视剧", 224377, season=1, total_episode=8, lack_episode=6),
                make_sub(2, "沙丘3", "电影", 1170608),
                make_sub(3, "谜探剧", "电视剧", 243360, season=2, total_episode=6, lack_episode=3),
            ]
            store.upsert_tv_batch([
                {"tmdb_id": 224377, "name": "哈利·波特", "seasons": [{"season_number": 1, "episode_count": 8}]},
                {"tmdb_id": 243360, "name": "谜探剧", "seasons": [{"season_number": 2, "episode_count": 6}]},
            ])
            store.sync_subscriptions(subs)
            reader = FakeReader(
                lookup={("tv", 224377): [{"Id": "s1"}], ("movie", 1170608): [],
                        ("tv", 243360): [{"Id": "s2"}]},
                episodes={("s1", 1): [ep(1), ep(2)], ("s2", 2): [ep(1, 2, "s2"), ep(2, 2, "s2"), ep(3, 2, "s2")]},
            )
            stats = plugin._refresh_subscription_progress_locked(
                store.subscription_groups()["tv:224377:s1"]["records"] + store.subscription_groups()["movie:1170608"]["records"] + store.subscription_groups()["tv:243360:s2"]["records"],
                reader=reader,
            )
            self.assertEqual(stats["updated"], 3)
            snap = store.snapshot()
            cards = {x["item_key"]: x for x in snap["subscriptions"]}
            self.assertEqual(cards["tv:224377:s1"]["progress"]["text"], "已入库 2/8 集")
            self.assertEqual(cards["movie:1170608"]["progress"]["text"], "未入库")
            self.assertEqual(cards["tv:243360:s2"]["progress"]["text"], "已入库 3/6 集")
            rev = snap["revision"]
            # Failure lookup preserves every previous progress record and revision.
            bad = FakeReader(lookup=RuntimeError("offline"), episodes={})
            stats_bad = plugin._refresh_subscription_progress_locked(
                store.subscription_groups()["tv:224377:s1"]["records"], reader=bad,
            )
            self.assertTrue(stats_bad.get("failed"))
            self.assertEqual(store.snapshot()["revision"], rev)
            self.assertEqual(store.get_item("tv:224377:s1")["progress"]["text"], "已入库 2/8 集")
            # Episode read failure preserves that target's old progress.
            broken = FakeReader(lookup={("tv", 224377): [{"Id": "s1"}]}, episodes={("s1", 1): RuntimeError("truncated")})
            stats_broken = plugin._refresh_subscription_progress_locked(
                store.subscription_groups()["tv:224377:s1"]["records"], reader=broken,
            )
            self.assertEqual(stats_broken["updated"], 0)
            self.assertEqual(store.get_item("tv:224377:s1")["progress"]["text"], "已入库 2/8 集")
            # A later complete read updates to complete status and bumps revision.
            full = FakeReader(lookup={("tv", 224377): [{"Id": "s1"}]},
                              episodes={("s1", 1): [ep(n, 1) for n in range(1, 9)]})
            stats_full = plugin._refresh_subscription_progress_locked(
                store.subscription_groups()["tv:224377:s1"]["records"], reader=full,
            )
            self.assertEqual(stats_full["updated"], 1)
            self.assertEqual(store.get_item("tv:224377:s1")["progress"]["text"], "已收齐 8/8 集")
            # Snapshot mode (full Emby scan) refreshes progress without lookup requests.
            plan_reader = FakeReader(lookup={}, episodes={("s1", 1): [ep(1), ep(2)]})
            snapshot = ([], [{"tmdb_id": 224377, "emby_id": "s1", "owned_seasons": [1]}], list(DEFAULT_TRACKED_LIBRARIES))
            stats_snap = plugin._refresh_subscription_progress_locked(
                store.subscription_groups()["tv:224377:s1"]["records"], reader=plan_reader, snapshot=snapshot,
            )
            self.assertEqual(stats_snap["updated"], 1)
            self.assertEqual(store.get_item("tv:224377:s1")["progress"]["text"], "已入库 2/8 集")
            self.assertEqual(plan_reader.lookup_calls, [])

    def test_subscription_sync_api_and_auto_sync(self):
        with tempfile.TemporaryDirectory() as td:
            store = SequelStore(Path(td) / "sc.db")
            plugin = make_plugin(store)
            plugin._last_sub_sync_ts = 0
            raw = sixteen_subs()
            with patch("sequelcalendar.SubscribeOper") as op, \
                    patch("sequelcalendar.EmbyLibraryReader.from_moviepilot", return_value=None), \
                    patch("sequelcalendar.SubscribeChain") as chain:
                op.return_value.list.return_value = raw
                res = plugin.sync_subscribes_api()
                self.assertTrue(res["success"])
                self.assertEqual(res["subscriptions_count"], 16)
                chain.assert_not_called()
                self.assertEqual(store.query_items(tab="subscribed", page_size=0)[1], 16)
                snap = plugin.get_snapshot_api()["data"]
                self.assertEqual(len(snap["subscriptions"]), 16)
                self.assertEqual(snap["subscription_sync"]["error"], "")
                items_api = plugin.get_items_api(tab="subscribed", media_type="all", library="all",
                                                 search="", sort="smart", page=1, page_size=0)
                self.assertTrue(items_api["success"])
                self.assertEqual(items_api["data"]["total"], 16)
                self.assertEqual(items_api["data"]["type_counts"], {"all": 16, "movie": 10, "tv": 6})
                status_api = plugin.get_status_api()["data"]
                self.assertEqual(status_api["counts"]["subscribed"], 16)
                # Failed list read keeps last trusted cache and reports sync error.
                op.return_value.list.side_effect = RuntimeError("db down")
                res_bad = plugin.sync_subscribes_api()
                self.assertFalse(res_bad["success"])
                self.assertEqual(store.query_items(tab="subscribed", page_size=0)[1], 16)
                snap2 = plugin.get_snapshot_api()["data"]
                self.assertTrue(snap2["subscription_sync"]["error"])
                # Incomplete list (missing subscription id) also preserves the last trusted cache.
                op.return_value.list.side_effect = None
                op.return_value.list.return_value = [SimpleNamespace(name="坏记录")]
                res_incomplete = plugin.sync_subscribes_api()
                self.assertFalse(res_incomplete["success"])
                self.assertEqual(store.query_items(tab="subscribed", page_size=0)[1], 16)
                # Successful empty list clears the subscription view.
                op.return_value.list.side_effect = None
                op.return_value.list.return_value = []
                res_empty = plugin.sync_subscribes_api()
                self.assertTrue(res_empty["success"])
                self.assertEqual(res_empty["subscriptions_count"], 0)
                self.assertEqual(store.query_items(tab="subscribed", page_size=0)[1], 0)
                self.assertEqual(store.get_counts()["subscribed"], 0)
                # Auto throttle still respects the subscription lock and single background sync.
                plugin._last_sub_sync_ts = 0
                op.return_value.list.return_value = raw
                entered = threading.Event()
                release = threading.Event()

                def slow_list():
                    entered.set()
                    release.wait(2)
                    return raw

                op.return_value.list.side_effect = slow_list
                plugin.get_snapshot_api()
                self.assertTrue(entered.wait(2))
                plugin.get_snapshot_api()
                release.set()
                with plugin._sub_lock:
                    pass
                self.assertEqual(store.query_items(tab="subscribed", page_size=0)[1], 16)


if __name__ == "__main__":
    unittest.main()
