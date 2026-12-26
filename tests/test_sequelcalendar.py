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
                    "vote_average": 0.0,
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


class TestSequelCalendarV100(unittest.TestCase):
    def test_movie_and_tv_sequel_discovery_filters_prequels_and_specials(self):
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
            # Existing MP subscription on S02
            subs = [SimpleNamespace(id=55, media_source="themoviedb", media_id="94997", type="电视剧", season=2)]
            sub_map = build_active_subscribe_map(subs)

            summary = scanner.scan(movies, series, active_subscribe_map=sub_map)
            self.assertEqual(summary["movies_scanned"], 2)
            self.assertEqual(summary["series_scanned"], 2)
            # Should find: 沙丘3 (upcoming), 沙丘4 (tbd), 龙之家族 S02 (released + subscribed), S03 (upcoming)
            # Must NOT include 沙丘 (prequel 2021 < 2024), 特别篇 S00, or Ended Show ghost S02
            self.assertEqual(summary["sequels_total"], 4)
            self.assertIsNone(store.get_item("movie:438631"))
            self.assertIsNone(store.get_item("tv:94997:s0"))
            self.assertIsNone(store.get_item("tv:88888:s2"))

            dune3 = store.get_item("movie:1170608")
            self.assertIsNotNone(dune3)
            self.assertEqual(dune3["bucket"], "upcoming")
            self.assertEqual(dune3["source_library"], "外语影片")
            self.assertEqual(dune3["is_subscribed"], 0)

            s2 = store.get_item("tv:94997:s2")
            self.assertEqual(s2["bucket"], "released")
            self.assertEqual(s2["is_subscribed"], 1)
            self.assertEqual(s2["subscribe_id"], 55)

            s3 = store.get_item("tv:94997:s3")
            self.assertEqual(s3["bucket"], "upcoming")
            self.assertEqual(s3["is_subscribed"], 0)

    def test_manual_click_subscribe_ignore_restore_and_page_render(self):
        with tempfile.TemporaryDirectory() as td:
            plugin = SequelCalendar.__new__(SequelCalendar)
            plugin._enabled = True
            plugin._libraries = list(DEFAULT_TRACKED_LIBRARIES)
            plugin._emby_server = ""
            plugin._store = None
            plugin._progress = {"running": False}
            plugin.get_data_path = lambda: Path(td)
            plugin._ensure_store()

            scanner = SequelScanner(store=plugin._store, tmdb_api=FakeTmdbApi(), max_workers=1)
            movies = [{"tmdb_id": 693134, "title": "沙丘2", "year": "2024", "premiere_date": "2024-02-27", "library": "外语影片"}]
            series = [{"tmdb_id": 94997, "title": "龙之家族", "year": "2022", "library": "外语剧集", "owned_seasons": [1]}]
            scanner.scan(movies, series, active_subscribe_map={})

            # Form defaults must include all 7 user-requested Emby libraries
            with patch("sequelcalendar.EmbyLibraryReader.from_moviepilot", return_value=None):
                form, defaults = plugin.get_form()
            self.assertEqual(defaults["libraries"], DEFAULT_TRACKED_LIBRARIES)
            self.assertEqual(len(defaults["libraries"]), 7)
            self.assertIn("仅在手动点击", str(form))

            # Click subscribe ONLY triggers SubscribeChain.add on user action
            fake_sub_chain = MagicMock()
            fake_sub_chain.add.return_value = (901, "")
            with patch("sequelcalendar.SubscribeChain", return_value=fake_sub_chain), \
                 patch.object(plugin, "_live_subscribe_map", return_value={}):
                res = plugin.handle_action({"action": "subscribe", "key": "tv:94997:s3"})
            self.assertTrue(res["success"])
            fake_sub_chain.add.assert_called_once()
            _, kw = fake_sub_chain.add.call_args
            self.assertEqual(kw["media_id"], "94997")
            self.assertEqual(kw["season"], 3)

            s3 = plugin._store.get_item("tv:94997:s3")
            self.assertEqual(s3["is_subscribed"], 1)
            self.assertEqual(s3["subscribe_id"], 901)

            # Ignore and restore
            res_ign = plugin.handle_action({"action": "ignore", "key": "movie:1170609"})
            self.assertTrue(res_ign["success"])
            self.assertEqual(plugin._store.get_item("movie:1170609")["is_ignored"], 1)

            res_rst = plugin.handle_action({"action": "restore", "key": "movie:1170609"})
            self.assertTrue(res_rst["success"])
            self.assertEqual(plugin._store.get_item("movie:1170609")["is_ignored"], 0)

            # Page renders cards, proxy image URLs, and click event buttons
            page = plugin.get_page()
            page_str = str(page)
            self.assertIn("续集日历", page_str)
            self.assertIn("plugin/SequelCalendar/action", page_str)
            self.assertIn("点击订阅", page_str)
            self.assertIn("已加入 MP 订阅", page_str)
            self.assertIn("/api/v1/system/img/1?imgurl=", page_str)

    def test_package_manifest_contains_sequelcalendar(self):
        pkg = json.loads((REPO_ROOT / "package.v3.json").read_text(encoding="utf-8"))
        self.assertIn("SequelCalendar", pkg)
        self.assertEqual(pkg["SequelCalendar"]["name"], "续集日历")
        self.assertEqual(pkg["SequelCalendar"]["version"], SequelCalendar.plugin_version)


if __name__ == "__main__":
    unittest.main()
