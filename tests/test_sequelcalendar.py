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
             "source_library": "外语影片", "bucket": "released"}
            for n in (1, 2)
        ]
        self.store.sync_sequel_items(self.items, {})

    def test_snapshot_contains_ignored_and_does_not_ship_synopses(self):
        self.store.set_ignored("movie:2", True)
        data = self.plugin.get_snapshot_api()["data"]
        self.assertEqual(len(data["items"]), 2)
        self.assertEqual(sum(x["is_ignored"] for x in data["items"]), 1)
        self.assertNotIn("overview", data["items"][0])
        self.assertNotIn("poster_url", data["items"][0])
        self.assertEqual(self.plugin.get_detail_api("movie:1")["data"]["overview"], "单独读取简介")
        self.assertFalse(self.plugin.get_detail_api("missing")["success"])
        self.assertEqual(data["version"], "1.3.0")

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


if __name__ == "__main__":
    unittest.main()
