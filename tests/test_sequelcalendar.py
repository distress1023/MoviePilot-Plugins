"""Unit tests for SequelCalendar (续集日历) MoviePilot v3 plugin."""
from __future__ import annotations

import json
import sys
import tempfile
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


class TestSequelCalendarV120(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
