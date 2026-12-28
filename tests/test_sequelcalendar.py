"""Unit tests for SequelCalendar (续集日历) MoviePilot v3 plugin."""
from __future__ import annotations

import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

REPO_ROOT = Path(__file__).resolve().parent.parent
PLUGINS_ROOT = REPO_ROOT / "plugins.v3"
if str(PLUGINS_ROOT) not in sys.path:
    sys.path.insert(0, str(PLUGINS_ROOT))

from sequelcalendar import SequelCalendar  # noqa: E402
from sequelcalendar.emby_reader import DEFAULT_TRACKED_LIBRARIES  # noqa: E402
from sequelcalendar.scanner import SequelScanner, build_active_subscribe_map  # noqa: E402
from sequelcalendar.store import SequelStore  # noqa: E402


class FakeTmdbApi:
    def __init__(self):
        self.movie_infos = {
            693134: {
                "id": 693134,
                "title": "沙丘2",
                "release_date": "2024-02-27",
                "belongs_to_collection": {"id": 726871, "name": "沙丘（系列）"},
            },
            100001: {
                "id": 100001,
                "title": "独立电影",
                "release_date": "2018-05-01",
                "belongs_to_collection": None,
            },
        }
        self.collections = {
            726871: [
                {
                    "id": 438631,
                    "title": "沙丘",
                    "release_date": "2021-09-15",
                    "poster_path": "/p1.jpg",
                    "vote_average": 7.8,
                    "overview": "第一部（较早的前传，不应推）",
                },
                {
                    "id": 693134,
                    "title": "沙丘2",
                    "release_date": "2024-02-27",
                    "poster_path": "/p2.jpg",
                    "vote_average": 8.2,
                    "overview": "库内已有",
                },
                {
                    "id": 1170608,
                    "title": "沙丘3",
                    "release_date": "2027-12-15",
                    "poster_path": "/p3.jpg",
                    "vote_average": 7.1,
                    "overview": "未来续集",
                },
                {
                    "id": 1170609,
                    "title": "沙丘4",
                    "release_date": "",
                    "poster_path": "",
                    "vote_average": 0.0,
                    "overview": "立项未定档",
                },
            ]
        }
        self.tv_infos = {
            94997: {
                "id": 94997,
                "name": "龙之家族",
                "original_name": "House of the Dragon",
                "status": "Returning Series",
                "poster_path": "/hotd.jpg",
                "vote_average": 8.4,
                "seasons": [
                    {"season_number": 0, "name": "特别篇", "air_date": "2022-08-21", "episode_count": 10},
                    {"season_number": 1, "name": "第 1 季", "air_date": "2022-08-21", "episode_count": 10},
                    {"season_number": 2, "name": "第 2 季", "air_date": "2024-06-16", "episode_count": 8, "poster_path": "/s2.jpg"},
                    {"season_number": 3, "name": "第 3 季", "air_date": "2027-06-21", "episode_count": 8, "poster_path": "/s3.jpg"},
                ],
            },
            88888: {
                "id": 88888,
                "name": "已完结老剧",
                "original_name": "Ended Show",
                "status": "Ended",
                "poster_path": "/end.jpg",
                "vote_average": 7.5,
                "seasons": [
                    {"season_number": 1, "name": "第 1 季", "air_date": "2020-01-01", "episode_count": 12},
                    {"season_number": 2, "name": "空壳季", "air_date": "", "episode_count": 0},
                ],
            },
        }

    def get_info(self, mtype, tmdbid):
        mval = str(getattr(mtype, "value", mtype) or "")
        if "电视" in mval or mval.lower() in ("tv", "mediatype.tv"):
            return self.tv_infos.get(int(tmdbid))
        return self.movie_infos.get(int(tmdbid))

    def get_collection(self, cid):
        return self.collections.get(int(cid), [])


class TestSequelCalendarV130(unittest.TestCase):
    def test_movie_and_tv_sequel_discovery_filters_prequels_and_records_logs(self):
        with tempfile.TemporaryDirectory() as td:
            store = SequelStore(Path(td) / "sc.db")
            scanner = SequelScanner(store=store, tmdb_api=FakeTmdbApi(), max_workers=2)
            movies = [
                {"tmdb_id": 693134, "title": "沙丘2", "year": "2024", "premiere_date": "2024-02-27", "library": "外语影片"},
                {"tmdb_id": 100001, "title": "独立电影", "year": "2018", "premiere_date": "2018-05-01", "library": "华语电影"},
            ]
            series = [
                {"tmdb_id": 94997, "title": "龙之家族", "year": "2022", "library": "外语剧集", "owned_seasons": [1]},
                {"tmdb_id": 88888, "title": "已完结老剧", "year": "2020", "library": "日韩剧集", "owned_seasons": [1]},
            ]
            subs = [SimpleNamespace(id=55, media_source="themoviedb", media_id="94997", type="电视剧", season=2)]
            sub_map = build_active_subscribe_map(subs)

            summary = scanner.scan(movies, series, active_subscribe_map=sub_map)
            self.assertEqual(summary["movies_scanned"], 2)
            self.assertEqual(summary["series_scanned"], 2)
            self.assertEqual(summary["sequels_total"], 4)
            self.assertIsNone(store.get_item("movie:438631"))
            self.assertIsNone(store.get_item("tv:94997:s0"))
            self.assertIsNone(store.get_item("tv:88888:s2"))

            logs = store.list_logs(50)
            self.assertGreaterEqual(len(logs), 4)
            self.assertIn("全部扫描完成", "\n".join(x["message"] for x in logs))

    def test_faceted_counts_show_all_sort_and_manual_subscribe(self):
        with tempfile.TemporaryDirectory() as td:
            plugin = SequelCalendar.__new__(SequelCalendar)
            plugin._enabled = True
            plugin._cron = "30 4 * * *"
            plugin._libraries = list(DEFAULT_TRACKED_LIBRARIES)
            plugin._only_newer_movies = True
            plugin._only_newer_seasons = True
            plugin._ignore_specials = True
            plugin._notify_new = True
            plugin._min_vote = 0.0
            plugin._max_workers = 4
            plugin._emby_server = ""
            plugin._store = None
            plugin._sub_lock = threading.Lock()
            plugin._progress = {"running": False}
            plugin._last_sub_sync_ts = 1e12  # Skip live SubscribeOper in unit test
            plugin.get_data_path = lambda: Path(td)
            plugin._ensure_store()

            scanner = SequelScanner(store=plugin._store, tmdb_api=FakeTmdbApi(), max_workers=1)
            movies = [{"tmdb_id": 693134, "title": "沙丘2", "year": "2024", "premiere_date": "2024-02-27", "library": "外语影片"}]
            series = [{"tmdb_id": 94997, "title": "龙之家族", "year": "2022", "library": "外语剧集", "owned_seasons": [1]}]
            scanner.scan(movies, series, active_subscribe_map={})

            # 1. Faceted counts: under tab="tbd", ONLY 沙丘4 (外语影片) exists -> 外语影片 must be 1, 外语剧集 must be 0!
            res_tbd = plugin.get_items_api(tab="tbd", media_type="all", library="外语影片", search="", sort="smart", page=1, page_size=50)
            self.assertTrue(res_tbd["success"])
            d_tbd = res_tbd["data"]
            self.assertEqual(d_tbd["total"], 1)
            self.assertEqual(d_tbd["library_counts"].get("外语影片"), 1)
            self.assertEqual(d_tbd["library_counts"].get("外语剧集", 0), 0)
            # And top tabs scoped to library="外语影片" should show total=2 (沙丘3 upcoming + 沙丘4 tbd), upcoming=1, tbd=1, released=0
            self.assertEqual(d_tbd["tab_counts"]["total"], 2)
            self.assertEqual(d_tbd["tab_counts"]["upcoming"], 1)
            self.assertEqual(d_tbd["tab_counts"]["tbd"], 1)
            self.assertEqual(d_tbd["tab_counts"]["released"], 0)

            # 2. page_size=0 (show all) & sort=vote_desc
            res_all = plugin.get_items_api(tab="calendar", media_type="all", library="all", search="", sort="vote_desc", page=1, page_size=0)
            self.assertEqual(res_all["data"]["total"], 4)
            self.assertEqual(len(res_all["data"]["items"]), 4)
            self.assertEqual(res_all["data"]["items"][0]["vote_average"], 8.4)

            # 3. Manual click subscribe ONLY triggers SubscribeChain.add on explicit subscribe_api call
            fake_sub_chain = MagicMock()
            fake_sub_chain.add.return_value = (901, "")
            with patch("sequelcalendar.SubscribeChain", return_value=fake_sub_chain), \
                 patch.object(plugin, "_live_subscribe_map", return_value={}):
                res = plugin.subscribe_api({"key": "tv:94997:s3"})
            self.assertTrue(res["success"])
            self.assertEqual(res["subscribe_id"], 901)
            fake_sub_chain.add.assert_called_once()

            # 4. Ignore & restore
            self.assertTrue(plugin.ignore_api({"key": "movie:1170609", "ignored": True})["success"])
            self.assertEqual(plugin._store.get_item("movie:1170609")["is_ignored"], 1)
            self.assertTrue(plugin.ignore_api({"key": "movie:1170609", "ignored": False})["success"])
            self.assertEqual(plugin._store.get_item("movie:1170609")["is_ignored"], 0)

            # 5. Seed initial log if empty when last_summary exists
            plugin._store.clear_logs()
            plugin._store.set_meta_json("last_summary", {"finished_at": "2026-12-27 04:30:00", "movies_scanned": 1, "series_scanned": 1, "sequels_total": 4, "elapsed_sec": 1.2})
            logs_res = plugin.get_logs_api(limit=50)
            self.assertEqual(len(logs_res["data"]["logs"]), 1)
            self.assertIn("历史同步记录", logs_res["data"]["logs"][0]["message"])

    def test_package_manifest_and_vue_bundle_exist(self):
        pkg = json.loads((REPO_ROOT / "package.v3.json").read_text(encoding="utf-8"))
        self.assertIn("SequelCalendar", pkg)
        self.assertEqual(pkg["SequelCalendar"]["name"], "续集日历")
        self.assertEqual(pkg["SequelCalendar"]["version"], SequelCalendar.plugin_version)
        self.assertTrue((PLUGINS_ROOT / "sequelcalendar" / "dist" / "assets" / "remoteEntry.js").is_file())


class TestCalendarPerformance(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch("sequelcalendar.feeds.Extensions._pace_discover"))
        self.store = SequelStore(Path(tmp.name) / "sc.db")
        self.plugin = SequelCalendar.__new__(SequelCalendar)
        self.plugin._store = self.store
        self.plugin._sub_lock = threading.Lock()
        self.plugin._lib_lock = threading.Lock()
        self.plugin._library_cache = (None, 0.0, [])
        self.plugin._emby_server = ""
        self.plugin._libraries = list(DEFAULT_TRACKED_LIBRARIES)
        self.plugin._progress = {"running": False}
        self.plugin._last_sub_sync_ts = 1e12
        self.plugin._enabled = True
        self.items = [
            {"item_key": f"movie:{n}", "media_type": "movie", "tmdb_id": n,
             "title": f"电影{n}", "overview": "单独读取简介", "poster_path": "/cover.jpg",
             "source_library": "外语影片", "bucket": "released", "release_date": "2024-04-02"}
            for n in (1, 2)
        ]
        self.store.sync_sequel_items(self.items, {})

    def test_reserved_scan_stops_before_worker_and_cannot_be_started_twice(self):
        plugin = self.plugin
        plugin._lifecycle = threading.RLock()
        plugin._scan_lock = threading.Lock()
        plugin._stop_event = threading.Event()
        with patch("sequelcalendar.threading.Thread") as worker:
            self.assertTrue(plugin.start_scan_async())
            self.assertFalse(plugin.start_scan_async())
            self.assertTrue(plugin.run_scan_sync()["skipped"])
            self.assertFalse(plugin.set_config_api({"enabled": False})["success"])
            self.assertTrue(plugin.stop_scan_api()["success"])
            call = worker.call_args.kwargs
            self.assertTrue(call["target"](*call["args"])["aborted"])
            self.assertFalse(plugin._scan_lock.locked())
            self.assertFalse(plugin.stop_scan_api()["success"])
            worker.return_value.start.side_effect = RuntimeError()
            with self.assertRaises(RuntimeError):
                plugin.start_scan_async()
            self.assertFalse(plugin._scan_lock.locked())

    def test_invalid_actions_never_mutate_or_trigger_subscription(self):
        plugin = self.plugin
        with patch("sequelcalendar.SubscribeChain") as chain:
            self.assertFalse(plugin.scan_api({"force": "false"})["success"])
            self.assertFalse(plugin.family_api({"ignored": "false"})["success"])
            self.assertFalse(plugin.ignore_api({"key": "movie:2", "ignored": "false"})["success"])
            self.assertEqual(self.store.get_item("movie:2")["is_ignored"], 0)
            self.store.set_ignored("movie:2", True)
            self.assertFalse(plugin.subscribe_api({"key": "movie:2"})["success"])
            self.assertFalse(plugin.subscribe_api({"key": []})["success"])
            chain.assert_not_called()

    def test_invalid_config_and_rule_refresh(self):
        plugin = self.plugin
        plugin._scan_lock = threading.Lock()
        plugin._lifecycle = threading.RLock()
        plugin._notify_new = plugin._ignore_specials = True
        plugin._only_newer_movies = plugin._only_newer_seasons = True
        plugin._cron, plugin._min_vote, plugin._max_workers, plugin._extras = "30 4 * * *", 0, 4, {}
        with patch.object(plugin, "update_config") as write, patch.object(plugin, "start_scan_async", return_value=True) as start:
            for values in [{"max_workers": ""}, {"min_vote": float("nan")}, {"per_library": 101},
                           {"libraries": [" "]}, {"tv_past_days": 8}, {"enabled": "false"}]:
                self.assertFalse(plugin.set_config_api(values)["success"])
            write.assert_not_called()
            self.assertTrue(plugin.set_config_api({"only_newer_movies": False})["started"])
            self.assertFalse(plugin._only_newer_movies)
            start.assert_called_once()

    def test_partial_tmdb_results_and_cancellation_never_clear_calendar(self):
        scanner = SequelScanner(store=self.store, tmdb_api=FakeTmdbApi(), max_workers=1)
        scanner.scan([{"tmdb_id": 9999999, "title": "缺失", "library": "外语影片"}], [], {})
        self.assertIsNotNone(self.store.get_item("movie:1"))
        self.assertNotIn(9999999, self.store.get_movie_cache_map())
        self.assertTrue(scanner.scan([], [], {}, should_stop=lambda: True)["aborted"])
        self.assertIsNotNone(self.store.get_item("movie:2"))

    def test_recent_runtime_festival_window_and_quota_backoff(self):
        from datetime import date
        from sequelcalendar.feeds import premieres, retry_delay
        data = dict(id=11, title="Movie", release_date="2026-08-01", runtime=90,
                    poster_path="/p", vote_count=100, vote_average=8, original_language="en")
        def select(tag, runtime):
            return premieres([("movie", dict(data, runtime=runtime), tag)], set(), date(2026,12,1), 90,
                             cap=1, movie_past_days=30)
        self.assertFalse(select("", 90))
        self.assertFalse(select("recent_pop", 30))
        self.assertEqual(select("recent_pop", 90)[0]["tmdb_id"], 11)
        self.assertGreaterEqual(retry_delay({"Retry-After": "120"}, 0), 120)
        self.assertGreaterEqual(retry_delay({"Retry-After": "Thu, 01 Jan 1970 00:02:00 GMT"}, 0), 120)
        self.assertGreaterEqual(retry_delay({"X-RateLimit-Reset": "200"}, 10), 190)

    def test_cached_digital_date_survives_exhausted_budget(self):
        from datetime import date
        from sequelcalendar.feeds import Extensions
        ex = Extensions(self.store, MagicMock(), {}, MagicMock(), MagicMock(), lambda: False, date.today())
        ex.digital_budget = 0
        ex._enrich_digital_dates(self.items, {"digital:movie:2": (ex.now, "2026-03-01")})
        self.assertEqual(self.items[1]["digital_date"], "2026-03-01")
        ex.tmdb.get_info.assert_not_called()

    def test_shelves_use_emby_not_calendar_absence(self):
        from sequelcalendar.cinema import rebuild_shelves
        self.store.upsert_collection_cache(40, "系列", [
            {"id": 2, "title": "上", "release_date": "2018-05-10"},
            {"id": 1, "title": "下", "release_date": "2024-05-10"},
            {"id": 3, "title": "未列入日历的中篇", "release_date": "2020-01-01"},
            {"id": 4, "title": "Untitled Film"}, {"id": 1, "title": "下", "release_date": "2024-05-10"}])
        self.items[0]["family_key"] = "collection:40"
        self.store.sync_sequel_items(self.items, {})
        rev = self.store.snapshot()["revision"]
        rebuild_shelves(self.store, [{"tmdb_id": 2}], [])
        snap = self.store.snapshot()
        self.assertNotEqual(rev, snap["revision"])
        self.assertEqual(snap["shelves"]["collection:40"], {"held": 1, "total": 3, "last": ""})
        self.assertNotIn("members", snap["items"][0])
        detail = self.plugin.get_detail_api("movie:1")["data"]
        self.assertEqual([m["key"] for m in detail["members"]], ["movie:2", "movie:3", "movie:1"])
        self.assertFalse(detail["members"][1]["owned"])
        rebuild_shelves(self.store, [{"tmdb_id": 2}, {"tmdb_id": 3}], [])
        self.assertEqual(self.store.snapshot()["shelves"]["collection:40"]["last"], "movie:1")

    def test_shelves_merge_regular_seasons_and_separate_branches(self):
        from sequelcalendar.cinema import rebuild_shelves
        self.store.upsert_tv_cache({"tmdb_id": 7, "status": "Ended", "seasons": [
            {"season_number": n, "air_date": "2025-03-10"} for n in (0, 1, 3)] + [{"season_number": 4}]})
        self.items[0]["family_key"] = "tv:7"
        self.store.sync_sequel_items(self.items[:1], {}, origin="related")
        rebuild_shelves(self.store, [], [{"tmdb_id": 7, "owned_seasons": [0, 1]},
                                         {"tmdb_id": 7, "owned_seasons": [1, 2]}])
        self.assertEqual(self.store.snapshot()["shelves"]["tv:7"], {"held": 2, "total": 3, "last": "tv:7:s3"})
        result = self.store.family_detail({"family_key": "tv:7", "item_key": "tv:7:s3"})
        self.assertEqual([p["owned"] for p in result["members"]], [True, True, False])
        self.assertEqual([p["key"] for p in result["branches"]], ["movie:1"])
        self.assertFalse(self.plugin.get_detail_api("movie:1")["data"]["branches"])

    def test_cinema_is_on_demand_and_bound_to_known_items(self):
        from sequelcalendar.cinema import Cinema
        self.plugin._cinema = Cinema()
        api = MagicMock()
        api.movie.details.return_value = {"id": 1, "backdrop_path": "/still.jpg", "runtime": 100,
            "credits": {"crew": [{"job": "Director", "name": "A"}], "cast": [{"name": "B"}] * 2},
            "videos": {"results": [{"site": "YouTube", "type": "Trailer", "official": True, "key": "bad/link"},
                                    {"site": "YouTube", "type": "Trailer", "official": True, "key": "example_123"}]}}
        with patch("sequelcalendar.SequelScanner._get_tmdb", return_value=api), patch("sequelcalendar.SubscribeChain") as chain:
            self.assertFalse(self.plugin.get_cinema_api("movie:999")["success"])
            self.plugin.get_snapshot_api()
            self.plugin.get_detail_api("movie:1")
            api.movie.details.assert_not_called()
            for _ in range(2):
                data = self.plugin.get_cinema_api("movie:1")["data"]
                self.assertEqual((data["creators"], data["cast"], data["trailer"]), (["A"], ["B"], "example_123"))
            api.movie.details.assert_called_once_with(1, "credits,videos")
            chain.assert_not_called()

    def test_cinema_downgrade_and_single_flight(self):
        from sequelcalendar.cinema import Cinema, project_cinema
        from concurrent.futures import ThreadPoolExecutor
        cinema, api = Cinema(), MagicMock()
        item = {"media_type": "tv", "tmdb_id": 7}
        api.tv.details.side_effect = TimeoutError
        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(list(pool.map(lambda _: cinema.fetch(self.store, item, lambda: api), range(6))), [{}] * 6)
        api.tv.details.assert_called_once()
        self.assertEqual(project_cinema({"backdrop_path": "//test.jpg"}, True)["backdrop"], "")
        self.assertEqual(project_cinema({"episode_run_time": [55]}, True)["minutes"], 55)
        self.assertEqual(project_cinema({"overview": "全剧"}, True)["synopsis"], "全剧")
        self.assertEqual(self.plugin.get_detail_api("movie:1")["data"]["overview"], "单独读取简介")

    def test_snapshot_contains_ignored_and_does_not_ship_synopses(self):
        self.store.set_ignored("movie:2", True)
        data = self.plugin.get_snapshot_api()["data"]
        self.assertEqual(len(data["items"]), 2)
        self.assertEqual(sum(x["is_ignored"] for x in data["items"]), 1)
        self.assertNotIn("overview", data["items"][0])
        self.assertNotIn("poster_url", data["items"][0])
        self.assertEqual(self.plugin.get_detail_api("movie:1")["data"]["overview"], "单独读取简介")
        self.assertFalse(self.plugin.get_detail_api("missing")["success"])
        self.assertEqual(data["version"], "1.7.0")

    def test_snapshot_includes_coverage_in_the_same_read(self):
        self.store.set_meta_json("graph_coverage", {"cached": 45})
        with patch.object(self.store, "_connect", wraps=self.store._connect) as connect:
            self.assertEqual(self.plugin.get_snapshot_api()["data"]["graph_coverage"]["cached"], 45)
            self.assertEqual(connect.call_count, 1)

    def test_progress_lightweight_and_single_reader_per_request(self):
        with patch.object(self.store, "_connect", wraps=self.store._connect) as connect:
            self.plugin.get_items_api(tab="calendar", media_type="all", library="all", search="",
                                      sort="smart", page=100, page_size=50)
            self.assertEqual(connect.call_count, 1)
        with patch.object(self.store, "get_faceted_counts", wraps=self.store.get_faceted_counts) as counts:
            data = self.plugin.get_progress_api()["data"]
            self.assertNotIn("items", data)
            counts.assert_not_called()
            self.plugin.get_status_api()
            counts.assert_called_once()

    def test_revision_and_manual_status_survive_an_old_scan(self):
        before = self.store.snapshot()["revision"]
        self.store.sync_sequel_items(self.items, {})
        self.assertEqual(before, self.store.snapshot()["revision"])
        self.store.set_subscribed("movie:1", 123)
        after = self.store.snapshot()["revision"]
        self.assertNotEqual(before, after)
        self.store.sync_sequel_items(self.items, {}, preserve_flags=True)
        self.assertEqual(self.store.get_item("movie:1")["subscribe_id"], 123)
        self.assertEqual(after, self.store.snapshot()["revision"])
        self.items[0]["title"] = "更新"
        self.store.sync_sequel_items(self.items, {}, preserve_flags=True)
        self.assertNotEqual(after, self.store.snapshot()["revision"])
        self.assertEqual(self.store.get_item("movie:1")["title"], "更新")

    def test_failed_subscribe_lookup_is_not_an_empty_list(self):
        self.store.set_subscribed("movie:1", 42)
        with patch("sequelcalendar.SubscribeOper") as op, patch("sequelcalendar.SubscribeChain") as chain:
            op.return_value.list.side_effect = RuntimeError("offline")
            self.assertFalse(self.plugin.sync_subscribes_api()["success"])
            self.assertFalse(self.plugin.subscribe_api({"key": "movie:2"})["success"])
            self.assertEqual(self.store.get_item("movie:1")["subscribe_id"], 42)
            op.return_value.list.side_effect = None
            op.return_value.list.return_value = []
            self.assertTrue(self.plugin.sync_subscribes_api()["success"])
            self.assertEqual(self.store.get_item("movie:1")["is_subscribed"], 0)
            chain.assert_not_called()

    def test_no_auto_subscribe_and_single_background_sync(self):
        self.plugin._last_sub_sync_ts = 0
        entered = threading.Event()
        release = threading.Event()

        def slow_lookup():
            entered.set()
            release.wait(3)
            return {"movie:1": 801}

        with patch.object(self.plugin, "_live_subscribe_map", side_effect=slow_lookup) as lookup, \
             patch("sequelcalendar.SubscribeChain") as chain:
            try:
                self.plugin.get_snapshot_api()
                self.assertTrue(entered.wait(2))
                self.assertTrue(self.plugin.get_progress_api()["data"]["syncing"])
                self.plugin.get_snapshot_api()
                lookup.assert_called_once()
            finally:
                release.set()
                with self.plugin._sub_lock:
                    pass
            self.assertEqual(self.store.get_item("movie:1")["subscribe_id"], 801)
            chain.assert_not_called()

    def test_busy_writer_does_not_block_consistent_snapshot(self):
        with self.store.reader() as db:
            self.assertEqual(db.execute("PRAGMA journal_mode").fetchone()[0], "wal")
            rev = self.store.get_meta("revision", conn=db)
            self.store.set_ignored("movie:1", True)
            self.assertEqual(rev, self.store.get_meta("revision", conn=db))
            self.assertEqual(self.store.query_items(conn=db)[1], 2)
        self.assertEqual(self.store.query_items()[1], 1)

    def test_bulk_collection_cache_and_no_per_item_reads(self):
        self.store.upsert_collection_batch([(i, "系列", [{"id": i}]) for i in range(815)])
        with patch.object(self.store, "_connect", wraps=self.store._connect) as connect:
            series = self.store.get_collection_cache_map(range(815))
            self.assertEqual(connect.call_count, 1)
        self.assertEqual(len(series), 815)
        self.assertEqual(series[811]["parts"][0]["id"], 811)
        self.assertIsNone(self.store.get_collection_cache(916))

    def test_emby_call_is_separate_and_cached(self):
        with patch.object(self.plugin, "_current_config_dict", return_value={}), \
             patch.object(self.plugin, "_available_emby_libraries", return_value=["额外栏目"]) as fetch:
            self.plugin.get_config_api()
            fetch.assert_not_called()
            self.plugin.get_libraries_api()
            self.plugin.get_libraries_api()
            fetch.assert_called_once()
            self.assertIn("额外栏目", self.plugin.get_config_api()["data"]["available_libraries"])

    def test_manual_subscription_is_the_only_creation_path(self):
        import ast
        root = PLUGINS_ROOT / "sequelcalendar"
        paths = []
        for path in root.glob("*.py"):
            module = ast.parse(path.read_text(encoding="utf-8"))
            for fn in (f for f in ast.walk(module) if isinstance(f, ast.FunctionDef)):
                for call in (x for x in ast.walk(fn) if isinstance(x, ast.Call)):
                    if ast.unparse(call.func) in ("SubscribeChain().add", "self.subscribe_item"):
                        paths.append((fn.name, ast.unparse(call.func)))
        self.assertCountEqual(paths, [("subscribe_item", "SubscribeChain().add"),
                                      ("subscribe_api", "self.subscribe_item")])
        endpoints = self.plugin.get_api()
        self.assertEqual([e["methods"] for e in endpoints if e["path"] == "/subscribe"], [["POST"]])
        for endpoint in endpoints:
            self.assertEqual(endpoint.get("auth"), "apikey" if endpoint["path"] == "/status" else "bear")


    def test_dormant_items_and_first_confirmed_date(self):
        from sequelcalendar.feeds import settings
        for value in ("", "2028", "2028-02-31", "2028-1-1"):
            self.store.sync_sequel_items([dict(self.items[0], release_date=value)], {})
            self.assertEqual(self.plugin.get_snapshot_api()["data"]["items"], [])
        self.plugin._extras = settings({"show_undated": True})
        self.assertEqual(len(self.plugin.get_snapshot_api()["data"]["items"]), 1)
        self.plugin._extras = settings({})
        self.store.mark_notified(["movie:1"])  # legacy notifications must not swallow the date transition
        fresh = dict(self.items[0], release_date="2029-01-03", bucket="upcoming")
        new, _ = self.store.sync_sequel_items([fresh], {})
        self.assertEqual([r["item_key"] for r in new], ["movie:1"])
        self.assertEqual(self.plugin.get_snapshot_api()["data"]["items"][0]["bucket"], "upcoming")
        self.assertEqual(self.store.sync_sequel_items([fresh], {})[0], [])
        self.assertEqual(len(self.store.pending_dates()), 1)
        self.store.mark_notified(["movie:1"])
        self.assertFalse(self.store.pending_dates())
        self.store.sync_sequel_items([dict(fresh, poster_path="")], {})
        self.assertEqual(self.plugin.get_snapshot_api()["data"]["items"], [])

    def test_bulk_only_wikidata_and_relations(self):
        from sequelcalendar.feeds import wiki_batches, wiki_query, parse_wiki
        ids = list(range(1, 149))
        batches = list(wiki_batches(ids, ids))
        self.assertEqual(list(map(len, batches)), [70, 70, 50])
        self.assertEqual(set().union(*map(set, batches)), set(ids))
        with self.assertRaises(ValueError):
            wiki_query("movie", [1], "spinoff")
        for kind, prop in (("tv", "P4983"), ("movie", "P4947")):
            query = wiki_query(kind, batches[0], "spinoff")
            self.assertIn("VALUES ?id", query)
            self.assertIn(f"?s wdt:{prop}", query)
            self.assertIn("wdt:P4969|^wdt:P144", query)
            self.assertIn("wdt:P179", wiki_query(kind, batches[0], "universe"))
        result = parse_wiki({"results": {"bindings": [
            {"id": {"value": "2"}, "group": {"value": "urn/Q123"}, "tv": {"value": "511"}},
            {"id": {"value": "2"}, "movie": {"value": "300"}},
            {"id": {"value": "7"}, "movie": {"value": "501"}}]}}, [1, 2])
        self.assertEqual(result, {1: [], 2: [{"kind": "tv", "group": "Q123", "id": 511},
                                              {"kind": "movie", "group": "", "id": 300}]})

    def test_anime_cross_media_exact_unique_match(self):
        from sequelcalendar.feeds import anime_edges, anime_match, anime_query
        seed = {"kind": "tv", "year": 2019, "title": "鬼灭之刃", "original_title": "鬼滅の刃"}
        node = {"type": "ANIME", "format": "MOVIE", "title": {"native": "鬼滅の刃 無限列車編"},
                "startDate": {"year": 2020}, "id": 24}
        candidate = {"id": 9, "startDate": {"year": 2019}, "format": "TV", "title": {"native": "鬼滅の刃"},
                     "relations": {"edges": [{"relationType": "SEQUEL", "node": node},
                                              {"relationType": "OTHER", "node": node}]}}
        self.assertEqual(len(anime_query([seed] * 4)["variables"]), 4)
        self.assertFalse(anime_edges(seed, [candidate, candidate]))
        self.assertFalse(anime_edges(dict(seed, year=2018), [candidate]))
        edge, = anime_edges(seed, [candidate])
        hit = dict(id=635302, genre_ids=[16], original_title="劇場版「鬼滅の刃」無限列車編", release_date="2020-10-16")
        self.assertEqual(anime_match(edge, "movie", [hit]), 635302)
        self.assertIsNone(anime_match(edge, "movie", [hit, dict(hit, id=333)]))
        self.assertIsNone(anime_match(edge, "movie", [dict(hit, genre_ids=[])]))
        self.assertIsNone(anime_match(edge, "movie", [dict(hit, release_date="2021-10-16")]))

    def test_premiere_quality_seven_libraries_and_zero_vote_future(self):
        from datetime import date
        from sequelcalendar.feeds import premieres
        base = dict(id=1, title="电影", name="剧", popularity=10, vote_count=0, poster_path="/poster.jpg",
                    first_air_date="2027-03-01", release_date="2027-03-01", original_language="en")
        pool = [(kind, dict(base, id=i, original_language=lang, genre_ids=genres))
                for i, (kind, lang, genres) in enumerate([
                    ("movie", "en", []), ("tv", "en", []), ("tv", "ja", []), ("movie", "zh", []),
                    ("tv", "zh", []), ("movie", "en", [16]), ("tv", "ja", [16])], 1)]
        pool += [("movie", dict(base, id=8, popularity=100)), ("tv", dict(base, id=9, popularity=99))]
        pool += [("movie", dict(base, id=i, popularity=99, **bad)) for i, bad in enumerate([
            {"poster_path": ""}, {"release_date": "2027-04-02"}, {"release_date": "2026-09-17"},
            {"release_date": "2027-02-30"}, {"adult": True}, {"genre_ids": [10763]}, {"genre_ids": [10764]},
            {"genre_ids": [10766]}, {"genre_ids": [10767]}], 10)]
        rows = premieres(pool * 2, {("movie", 8), ("tv", 9)}, date(2027, 1, 1), 90, 1)
        self.assertCountEqual([r["source_library"] for r in rows], DEFAULT_TRACKED_LIBRARIES)
        self.assertEqual([r["tmdb_id"] for r in rows], list(range(1, 8)))
        self.assertEqual(premieres(pool, set(), date(2027, 1, 1), 90, 1)[0]["tmdb_id"], 8)

    def test_family_mute_restore_does_not_erase_single_ignore(self):
        linked = [dict(i, family_key="wd:Q9", family_name="宇宙") for i in self.items]
        self.store.sync_sequel_items(linked, {})
        self.plugin.ignore_api({"key": "movie:1", "ignored": True})
        self.assertTrue(self.plugin.family_api({"key": "movie:2"})["success"])
        self.assertEqual(self.store.snapshot()["muted"], {"wd:Q9": "宇宙"})
        extra = dict(linked[0], item_key="movie:3", tmdb_id=3)
        self.assertFalse(self.store.sync_sequel_items(linked + [extra], {})[0])
        self.assertTrue(self.plugin.family_api({"family_key": "wd:Q9", "ignored": False})["success"])
        self.assertFalse(self.store.snapshot()["muted"])
        self.assertEqual([self.store.get_item(f"movie:{i}")["is_ignored"] for i in (1, 2, 3)], [1, 0, 0])

    def test_only_manual_click_subscribes_season_one_for_extensions(self):
        from datetime import date
        from sequelcalendar.feeds import card
        with patch("sequelcalendar.SubscribeChain") as chain, patch.object(self.plugin, "_live_subscribe_map", return_value={}):
            chain.return_value.add.return_value = (66, "")
            for n, origin in enumerate(("related", "premiere"), 10):
                it = card("tv", dict(id=n, name="新剧", first_air_date="2027-02-28", poster_path="/p"), date(2027, 1, 1))
                self.store.sync_sequel_items([it], {}, origin=origin)
                self.assertEqual(chain.return_value.add.call_count, n-10)
                self.assertTrue(self.plugin.subscribe_api({"key": it["item_key"]})["success"])
                self.assertEqual(chain.return_value.add.call_args.kwargs["season"], 1)
                self.assertEqual(chain.return_value.add.call_args.kwargs["media_id"], str(n))

    def test_partial_failure_cache_ttl_and_seven_library_dedup(self):
        from datetime import date, timedelta
        from sequelcalendar.feeds import Extensions
        tmdb = MagicMock()
        log = MagicMock()
        def make():
            return Extensions(self.store, tmdb, {"universe": False}, log, MagicMock(), lambda: False, date.today())
        movie = dict(id=8, title="新作", release_date=(date.today() + timedelta(days=5)).isoformat(), poster_path="/x", popularity=10)
        tmdb.discover_movies.return_value = [movie, dict(movie, id=1), dict(movie, id=51), dict(movie, id=190)]
        tmdb.discover_tvs.return_value = [dict(movie, id=51, name="同号剧", first_air_date=(date.today() + timedelta(days=5)).isoformat())]
        tmdb.get_info.return_value = dict(movie, id=190)
        movies = [dict(title=f"源 {n}", tmdb_id=n, library="华语电影") for n in range(50, 105)]
        shows = [dict(title="动画", tmdb_id=7, library="动画剧集", year=2024)]
        owned = {("movie", n) for n in range(50, 105)} | {("tv", 7)}
        def response(method, url, **kwargs):
            if method == "POST":
                raise TimeoutError()
            return {"results": {"bindings": [{"id": {"value": "55"}, "movie": {"value": "190"}}]}}
        with patch.object(Extensions, "request", side_effect=response) as req:
            make().run(movies, shows, owned, {})
            self.assertIn("WARN", [x.kwargs.get("level") for x in log.call_args_list])
            self.assertEqual(self.store.get_item("movie:1")["origin"], "sequel")
            self.assertIsNone(self.store.get_item("movie:51"))
            self.assertEqual(self.store.get_item("tv:51:s1")["origin"], "premiere")
            self.assertEqual(self.store.get_item("movie:190")["origin"], "related")
            self.assertEqual(self.store.get_item("movie:8")["origin"], "premiere")
            self.assertTrue(any("vote_count.gte" not in c.args[0] for c in tmdb.discover_movies.call_args_list))
            tmdb.discover_movies.reset_mock()
            make().run(movies, shows, owned | {("movie", 8)}, {})
            self.assertIsNone(self.store.get_item("movie:8"))
            self.assertEqual(sum(c.args[0] == "GET" for c in req.call_args_list), 1)
            tmdb.discover_movies.assert_not_called()
            tmdb.get_info.assert_called_once()
            with self.store.reader() as conn:
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM relation_cache").fetchone()[0], 55)

    def test_discover_timeout_preserves_orthodox_scan_and_prior_cache(self):
        from datetime import date
        from sequelcalendar.feeds import Extensions
        tmdb, log = MagicMock(), MagicMock()
        tmdb.discover_movies.side_effect = TimeoutError()
        ext = Extensions(self.store, tmdb, {}, log, MagicMock(), lambda: False, date.today())
        self.store.sync_sequel_items([dict(self.items[0], item_key="movie:800", tmdb_id=800)], {}, origin="premiere")
        with patch("sequelcalendar.SubscribeChain") as chain:
            ext.run([], [], set(), {})
            chain.assert_not_called()
        self.assertIn("TMDB Discover", ext.failed)
        self.assertEqual(self.store.get_item("movie:800")["origin"], "premiere")
        self.assertEqual(self.store.get_item("movie:1")["origin"], "sequel")


    def test_vote_backfill_targets_only_legacy_released_titles(self):
        self.store.sync_sequel_items([
            dict(self.items[0], family_key="collection:10", vote_average=8.3),
            dict(self.items[1], family_key="collection:11", vote_average=7, vote_count=100),
        ], {})
        self.assertEqual(self.store.missing_vote_families(), {"collection:10"})

    def test_daily_premiere_cache_and_future_window(self):
        from datetime import date, timedelta
        from sequelcalendar.feeds import Extensions, settings
        self.assertEqual(settings({})["future_days"], 120)
        self.assertEqual(settings({"future_days": 555})["future_days"], 365)
        tmdb = MagicMock()
        fut = (date.today() + timedelta(days=10)).isoformat()
        item = dict(id=300, title="新作", name="新作", release_date=fut,
                    first_air_date=fut, poster_path="/p", popularity=10)
        tmdb.discover_movies.return_value = tmdb.discover_tvs.return_value = [item]
        for ignored in range(2):
            ext = Extensions(self.store, tmdb, {}, MagicMock(), MagicMock(), lambda: False, date.today())
            ext.discover(set(), {})
        self.assertEqual(tmdb.discover_movies.call_count, 15)
        self.assertEqual(tmdb.discover_tvs.call_count, 25)
        self.assertEqual(self.store.get_item("tv:300:s1")["season_number"], 1)


    def test_v141_broadcast_slot_filter_real_family_name_and_split_premiere_quota(self):
        from datetime import date
        from sequelcalendar.feeds import Extensions, card, parse_wiki, premieres, wiki_query

        # 1. Wikidata universe query filters broadcast slots (Q2155186) and fetches labels
        q = wiki_query("tv", list(range(1, 55)), "universe")
        self.assertIn("wd:Q2155186", q)
        self.assertIn("?glabelZh", q)
        parsed = parse_wiki({
            "results": {
                "bindings": [
                    {
                        "id": {"value": "10"},
                        "group": {"value": "http://www.wikidata.org/entity/Q30020017"},
                        "glabelZh": {"value": "TvN週末連續劇"},
                        "glabelEn": {"value": "tvN Saturday-Sunday Drama"},
                        "tv": {"value": "261980"},
                    },
                    {
                        "id": {"value": "10"},
                        "group": {"value": "http://www.wikidata.org/entity/Q642878"},
                        "glabelZh": {"value": "漫威电影宇宙"},
                        "glabelEn": {"value": "Marvel Cinematic Universe"},
                        "movie": {"value": "524434"},
                    },
                ]
            }
        }, [10])
        self.assertEqual(len(parsed[10]), 1)
        self.assertEqual(parsed[10][0]["id"], 524434)
        self.assertEqual(parsed[10][0]["group_name"], "漫威电影宇宙")

        # 2. Untitled placeholder turns undated & vote_average rounds to 1 decimal
        u_card = card("movie", {"id": 999, "title": "Untitled X-Men Film", "release_date": "2028-05-04", "poster_path": "/p.jpg", "vote_average": 7.782}, date(2027, 1, 1))
        self.assertEqual(u_card["release_date"], "")
        self.assertEqual(u_card["bucket"], "tbd")
        self.assertEqual(u_card["vote_average"], 7.8)

        # 3. Premieres separate upcoming vs recent quotas: high-pop recent releases cannot crowd out upcoming future hits,
        # and recent 0-vote shorts are filtered while future 0-vote releases are preserved.
        today = date(2027, 1, 10)
        pool = [
            ("movie", {"id": 1, "title": "近期热片1", "release_date": "2027-01-05", "popularity": 900, "vote_count": 50, "vote_average": 7.5, "poster_path": "/a.jpg", "original_language": "en"}),
            ("movie", {"id": 2, "title": "近期热片2", "release_date": "2027-01-06", "popularity": 800, "vote_count": 45, "vote_average": 7.1, "poster_path": "/b.jpg", "original_language": "en"}),
            ("movie", {"id": 3, "title": "近期0票电影", "release_date": "2027-01-08", "popularity": 700, "vote_count": 0, "poster_path": "/c.jpg", "original_language": "en"}),
            ("movie", {"id": 4, "title": "未来大片", "release_date": "2027-02-20", "popularity": 12, "vote_count": 0, "poster_path": "/d.jpg", "original_language": "en"}),
            ("movie", {"id": 5, "title": "Untitled Future", "release_date": "2027-02-22", "popularity": 99, "vote_count": 0, "poster_path": "/e.jpg", "original_language": "en"}),
        ]
        rows = premieres(pool, set(), today, 90, cap=1, recent_cap=1)
        ids = {r["tmdb_id"] for r in rows}
        self.assertIn(4, ids)       # future 0-vote hit preserved even when cap=1 and recent has higher pop!
        self.assertIn(1, ids)       # top voted recent hit kept
        self.assertIn(3, ids)       # unrated uses its own quota
        self.assertNotIn(5, ids)    # Untitled placeholder blocked

    def test_v142_dual_past_days_differentiated_gates_and_digital_date(self):
        from datetime import date
        from sequelcalendar.feeds import extract_digital_release_date, premieres, settings

        # 1. Dual past-day defaults & clamping
        s = settings({})
        self.assertEqual(s["movie_past_days"], 120)
        self.assertEqual(s["tv_past_days"], 90)
        self.assertEqual(settings({"movie_past_days": 5, "tv_past_days": 999})["movie_past_days"], 14)
        self.assertEqual(settings({"movie_past_days": 5, "tv_past_days": 999})["tv_past_days"], 365)

        # 2. Digital/physical release date extraction (type 4/5 only)
        info = {
            "release_dates": {
                "results": [
                    {"iso_3166_1": "US", "release_dates": [
                        {"type": 3, "release_date": "2026-09-01T00:00:00.000Z"},
                        {"type": 4, "release_date": "2026-11-15T00:00:00.000Z"},
                        {"type": 5, "release_date": "2026-12-10T00:00:00.000Z"},
                    ]}
                ]
            }
        }
        self.assertEqual(extract_digital_release_date(info), "2026-11-15")
        self.assertEqual(extract_digital_release_date({"release_dates": {"results": [{"release_dates": [{"type": 3, "release_date": "2026-09-01"}]}]}}), "")

        # 3. Differentiated 7-library gates: foreign low-vote/low-score blocked, C-drama with 2 votes passes!
        today = date(2027, 1, 10)
        pool = [
            # Foreign movie with only 20 votes (< 40 gate) -> rejected
            ("movie", {"id": 101, "title": "Low Vote Foreign", "release_date": "2026-11-01", "popularity": 50, "vote_count": 20, "vote_average": 7.0, "poster_path": "/p1.jpg", "original_language": "en"}),
            # Foreign movie with 80 votes & 4.2 score (< 5.8 gate) -> rejected
            ("movie", {"id": 102, "title": "Trash Foreign", "release_date": "2026-11-01", "popularity": 50, "vote_count": 80, "vote_average": 4.2, "poster_path": "/p2.jpg", "original_language": "en"}),
            # Foreign movie with 120 votes & 7.4 score -> accepted
            ("movie", {"id": 103, "title": "Good Foreign", "release_date": "2026-10-01", "popularity": 40, "vote_count": 120, "vote_average": 7.4, "poster_path": "/p3.jpg", "original_language": "en"}),
            # Chinese TV with 2 votes & Chinese title -> accepted (not killed by foreign gate!)
            ("tv", {"id": 201, "name": "国产口碑新剧", "first_air_date": "2026-11-20", "popularity": 30, "vote_count": 2, "vote_average": 6.5, "poster_path": "/p4.jpg", "original_language": "zh"}),
        ]
        rows = premieres(pool, set(), today, 90, cap=20, movie_past_days=120, tv_past_days=90)
        ids = {r["tmdb_id"] for r in rows}
        self.assertEqual(ids, {103, 201})


    def test_premiere_observation_graduation_and_expiry(self):
        from datetime import date, timedelta
        from sequelcalendar.feeds import premieres
        today = date(2027, 1, 2)
        def row(n, days, votes=0, **extra):
            return "movie", dict(id=n, title="新片", poster_path="/p", original_language="en",
                                 release_date=(today - timedelta(days=days)).isoformat(),
                                 popularity=200-n, vote_count=votes, **extra)
        rows = [row(1, 0), row(2, 89), row(3, 90), row(4, 0, runtime=20),
                row(5, 12, 8, vote_average=5.1), row(6, 14, 8, vote_average=5.1),
                row(7, 3, 1, vote_average=9.0), row(8, 80, 1, vote_average=7.8),
                row(9, 120, digital_date="2026-12-30"), row(10, 89, genre_ids=[10764]),
                row(11, -120), row(12, -121), row(13, 0, adult=True)]
        got = premieres(rows + rows, set(), today, 120, 40, watching={("movie", 8)})
        self.assertCountEqual([r["tmdb_id"] for r in got], [1, 2, 5, 8, 9, 11])
        self.assertEqual(premieres([row(1, 0)], {("movie", 1)}, today, 120, 40), [])

    def test_release_day_rollover_missing_discover_and_first_vote(self):
        from datetime import date
        from sequelcalendar.feeds import Extensions, premieres
        tmdb = MagicMock()
        today = date.today()
        movie = dict(id=1357, title="首映", poster_path="/p", original_language="en",
                     release_date=today.isoformat(), popularity=4, vote_count=0)
        old = premieres([("movie", movie)], set(), today, 120, 40)
        self.store.sync_sequel_items([dict(old[0], bucket="upcoming")], {}, origin="premiere")
        initial = self.store.get_item("movie:1357")["first_seen_at"]
        ext = Extensions(self.store, tmdb, {}, MagicMock(), MagicMock(), lambda: False, today)
        ext._pace_discover = lambda: None
        ext.digital_budget = 0
        other = dict(movie, id=1358)
        tmdb.discover_movies.return_value = [other]
        tmdb.discover_tvs.return_value = [dict(other, name="剧", first_air_date=today.isoformat())]
        tmdb.get_info.return_value = dict(movie, vote_count=1, vote_average=7.25)
        ext.discover(set(), {})
        current = self.store.get_item("movie:1357")
        self.assertEqual((current["bucket"], current["vote_count"], current["first_seen_at"]),
                         ("released", 1, initial))
        self.assertEqual(self.store.get_item("movie:1358")["vote_count"], 0)
        ext.discover(set(), {})
        tmdb.get_info.assert_called_once()
        for fn in (tmdb.discover_movies, tmdb.discover_tvs):
            self.assertTrue(any(c.args[0].get("vote_count.lte") == 0 and
                                "vote_count.gte" not in c.args[0] for c in fn.call_args_list))

if __name__ == "__main__":
    unittest.main()
