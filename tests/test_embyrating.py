"""Unit tests for MoviePilot v3 EmbyRating v1.1.0 (Emby API dual-rating store)."""
from __future__ import annotations

import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "plugins.v3"))

_ORIG_PLUGIN_BASE_INIT = None
_ORIG_CHAIN_BASE_INIT = None


def setUpModule():
    global _ORIG_PLUGIN_BASE_INIT, _ORIG_CHAIN_BASE_INIT
    try:
        from app.application.chain.context import get_chain_runtime_context
        from app.chain.base import ChainBase
        from app.plugins import _PluginBase

        try:
            get_chain_runtime_context()
        except RuntimeError:
            _ORIG_PLUGIN_BASE_INIT = _PluginBase.__init__
            _ORIG_CHAIN_BASE_INIT = ChainBase.__init__
            _PluginBase.__init__ = lambda self, *a, **kw: None
            ChainBase.__init__ = lambda self, *a, **kw: None
    except Exception:
        pass


def tearDownModule():
    if _ORIG_PLUGIN_BASE_INIT is not None:
        from app.plugins import _PluginBase

        _PluginBase.__init__ = _ORIG_PLUGIN_BASE_INIT
    if _ORIG_CHAIN_BASE_INIT is not None:
        from app.chain.base import ChainBase

        ChainBase.__init__ = _ORIG_CHAIN_BASE_INIT


class _FakeEmbyBackend:
    """In-memory Emby server double simulating Items, full DTO update, and read-back."""

    def __init__(self):
        self.name = "EMBY"
        self.libs = [
            {"id": "lib-mv", "name": "华语电影", "collection_type": "movies"},
            {"id": "lib-tv", "name": "华语剧集", "collection_type": "tvshows"},
            {"id": "lib-av", "name": "岛国动作片", "collection_type": "movies"},
        ]
        self.items = {
            "101": {
                "Id": "101",
                "Name": "肖申克的救赎",
                "OriginalTitle": "The Shawshank Redemption",
                "Type": "Movie",
                "ProductionYear": 1994,
                "CommunityRating": 8.7,
                "ProviderIds": {"Tmdb": "278", "Imdb": "tt0111161"},
                "Overview": "原简介不得丢失",
                "People": [{"Name": "Tim Robbins", "Role": "Andy"}],
                "_lib": "华语电影",
            },
            "102": {
                "Id": "102",
                "Name": "冷门独立短片",
                "OriginalTitle": "Obscure Indie",
                "Type": "Movie",
                "ProductionYear": 2021,
                "CommunityRating": 7.2,
                "ProviderIds": {"Tmdb": "999001"},
                "Overview": "保留原始分",
                "_lib": "华语电影",
            },
        }
        self.updated_calls = []

    def list_libraries(self):
        return list(self.libs)

    def iter_library_items(self, library_id: str, library_name: str, page_size: int = 200):
        for item in self.items.values():
            if item.get("_lib") == library_name:
                yield dict(item)

    def update_community_rating(self, item_id: str, rating: float, dto=None):
        item = self.items[item_id]
        item["CommunityRating"] = round(float(rating), 1)
        self.updated_calls.append((item_id, item["CommunityRating"]))
        return True, ""


class TestEmbyRatingV110(unittest.TestCase):
    def _make_plugin(self, data_dir: Path):
        import embyrating

        plugin = embyrating.EmbyRating()
        saved_cfgs = []
        messages = []
        plugin.get_data_path = lambda: data_dir
        plugin.update_config = lambda cfg, plugin_id=None: saved_cfgs.append(dict(cfg))
        plugin.post_message = lambda **kw: messages.append(kw)
        plugin._test_saved_cfgs = saved_cfgs
        plugin._test_messages = messages
        return plugin

    def test_rating_store_dual_columns_filter_and_history(self):
        from embyrating.rating_store import RatingStore

        with tempfile.TemporaryDirectory() as td:
            store = RatingStore(Path(td) / "emby_ratings.db")
            try:
                row, is_new = store.upsert_scanned_item(
                    emby_server="EMBY",
                    item_id="1",
                    library_name="华语电影",
                    title="测试电影",
                    original_title="Test Movie",
                    year=2023,
                    media_type="MOVIE",
                    tmdb_id="123",
                    imdb_id="tt0000123",
                    current_rating=7.6,
                )
                self.assertTrue(is_new)
                self.assertEqual(row["tmdb_rating"], 7.6)
                self.assertEqual(row["douban_status"], "pending")

                # Re-scan existing should preserve tmdb_rating even if Emby changed
                row2, is_new2 = store.upsert_scanned_item(
                    emby_server="EMBY",
                    item_id="1",
                    library_name="华语电影",
                    title="测试电影",
                    original_title="Test Movie",
                    year=2023,
                    media_type="MOVIE",
                    tmdb_id="123",
                    imdb_id="tt0000123",
                    current_rating=8.9,
                )
                self.assertFalse(is_new2)
                self.assertEqual(row2["tmdb_rating"], 7.6)

                store.save_douban_result("EMBY", "1", 8.9, "26647087", "ok")
                store.mark_applied("EMBY", "1", "douban", 8.9)

                rows, total = store.query_ratings(search="测试", library="华语电影", media_type="MOVIE")
                self.assertEqual(total, 1)
                self.assertEqual(rows[0]["douban_rating"], 8.9)
                self.assertEqual(rows[0]["active_source"], "douban")

                stats = store.get_stats("EMBY")
                self.assertEqual(stats["total"], 1)
                self.assertEqual(stats["tmdb_count"], 1)
                self.assertEqual(stats["douban_count"], 1)
                self.assertEqual(stats["active_douban"], 1)

                store.add_history(
                    emby_server="EMBY",
                    item_id="1",
                    library_name="华语电影",
                    title="测试电影",
                    media_type="MOVIE",
                    rating=8.9,
                    rating_source="douban",
                    status="success",
                    description="切换为豆瓣评分: 8.9",
                )
                hrows, htotal = store.query_history()
                self.assertEqual(htotal, 1)
                self.assertEqual(hrows[0]["rating"], 8.9)
                store.clear_history()
                _, htotal_after = store.query_history()
                self.assertEqual(htotal_after, 0)
            finally:
                store.close()

    def test_emby_client_update_preserves_full_dto_and_pops_userdata(self):
        from embyrating.emby_client import EmbyRatingClient

        client = EmbyRatingClient(name="EMBY", host="http://127.0.0.1:8096", api_key="k123", user="admin")
        client._user_id = "u1"

        posted_payloads = []

        def fake_get(url, params=None, timeout=None):
            resp = Mock()
            resp.status_code = 200
            if "Fields" in (params or {}):
                resp.json.return_value = {"Id": "101", "Name": "肖申克的救赎", "CommunityRating": 9.7}
            else:
                resp.json.return_value = {
                    "Id": "101",
                    "Name": "肖申克的救赎",
                    "Overview": "原简介不得丢失",
                    "ProviderIds": {"Tmdb": "278", "Imdb": "tt0111161"},
                    "People": [{"Name": "Tim Robbins", "Role": "Andy"}],
                    "UserData": {"Played": True},
                    "CommunityRating": 8.7,
                }
            return resp

        def fake_post(url, params=None, json=None, timeout=None):
            posted_payloads.append(json)
            resp = Mock()
            resp.status_code = 204
            resp.text = ""
            return resp

        client._session.get = fake_get
        client._session.post = fake_post

        ok, err = client.update_community_rating("101", 9.74)
        self.assertTrue(ok, err)
        self.assertEqual(len(posted_payloads), 1)
        sent = posted_payloads[0]
        self.assertEqual(sent["CommunityRating"], 9.7)
        self.assertEqual(sent["Name"], "肖申克的救赎")
        self.assertEqual(sent["Overview"], "原简介不得丢失")
        self.assertEqual(sent["ProviderIds"], {"Tmdb": "278", "Imdb": "tt0111161"})
        self.assertNotIn("UserData", sent)

    def test_douban_provider_imdb_then_frodo_and_stop(self):
        import embyrating.douban_provider as dp

        fake_api = Mock()
        fake_api.imdbid.return_value = {
            "id": "https://api.douban.com/movie/1292052",
            "title": "The Shawshank Redemption",
            "rating": {"average": "9.7"},
        }
        fake_api.tv_search.return_value = {
            "items": [
                {"target": {"id": "111", "title": "三体", "year": "2020", "rating": {"value": 0}}},
                {"target": {"id": "26647087", "title": "三体", "year": "2023", "rating": {"value": 8.8}}},
            ]
        }

        with patch.object(dp, "DoubanApi", return_value=fake_api):
            provider = dp.DoubanRatingProvider(request_interval_sec=0.0)
            r1, id1, src1 = provider.fetch_rating(title="肖申克的救赎", imdb_id="tt0111161", media_type="MOVIE")
            self.assertEqual((r1, id1, src1), (9.7, "1292052", "imdb"))

            r2, id2, src2 = provider.fetch_rating(title="三体", year=2023, media_type="TV")
            self.assertEqual((r2, id2, src2), (8.8, "26647087", "frodo"))

        stop_ev = threading.Event()
        stop_ev.set()
        stopped_provider = dp.DoubanRatingProvider(request_interval_sec=1.0, stop_event=stop_ev)
        r3, id3, src3 = stopped_provider.fetch_rating(title="三体", media_type="TV")
        self.assertEqual((r3, id3, src3), (None, None, "miss"))

    def test_end_to_end_dual_store_switch_and_incremental_new_item(self):
        import embyrating

        fake_emby = _FakeEmbyBackend()
        douban_calls = []

        def fake_fetch(self, *, title, original_title=None, year=None, media_type="MOVIE", imdb_id=None):
            douban_calls.append(title)
            if title == "肖申克的救赎":
                return 9.7, "1292052", "imdb"
            if title == "新片入库":
                return 8.4, "3555555", "frodo"
            return None, None, "miss"

        with tempfile.TemporaryDirectory() as td:
            p = self._make_plugin(Path(td))
            try:
                p.init_plugin(
                    {
                        "enabled": True,
                        "emby_server": "EMBY",
                        "libraries": ["华语电影"],
                        "rating_source": "douban",
                        "keep_original_on_miss": True,
                        "request_interval": 0.0,
                        "update_interval": 30,
                    }
                )
                with patch.object(embyrating.EmbyRating, "_resolve_emby_client", return_value=fake_emby), patch.object(
                    embyrating.DoubanRatingProvider, "fetch_rating", new=fake_fetch
                ):
                    # 1. 首次切到豆瓣：101 变为 9.7，102 没找到保留原 TMDB 分 7.2
                    res1 = p.sync_and_apply(target_source="douban")
                    self.assertTrue(res1["success"])
                    self.assertEqual(fake_emby.items["101"]["CommunityRating"], 9.7)
                    self.assertEqual(fake_emby.items["102"]["CommunityRating"], 7.2)

                    # 2. Emby 新增第 3 部片子并切换回 TMDB：不请求豆瓣，新片备份入双库，101 恢复 8.7
                    fake_emby.items["103"] = {
                        "Id": "103",
                        "Name": "新片入库",
                        "OriginalTitle": "New Movie",
                        "Type": "Movie",
                        "ProductionYear": 2026,
                        "CommunityRating": 7.5,
                        "ProviderIds": {"Tmdb": "888003"},
                        "_lib": "华语电影",
                    }
                    douban_calls.clear()
                    res2 = p.sync_and_apply(target_source="tmdb")
                    self.assertTrue(res2["success"])
                    self.assertEqual(douban_calls, [])
                    self.assertEqual(fake_emby.items["101"]["CommunityRating"], 8.7)
                    self.assertEqual(fake_emby.items["103"]["CommunityRating"], 7.5)

                    # 3. 再次切回豆瓣：101 复用缓存不再查豆瓣，新片 103 自动补查并写入 8.4
                    douban_calls.clear()
                    res3 = p.sync_and_apply(target_source="douban")
                    self.assertTrue(res3["success"])
                    self.assertEqual(douban_calls, ["新片入库"])
                    self.assertEqual(fake_emby.items["101"]["CommunityRating"], 9.7)
                    self.assertEqual(fake_emby.items["103"]["CommunityRating"], 8.4)
            finally:
                p.close()

    def test_metadata_service_routes_and_package_manifest(self):
        import embyrating

        with tempfile.TemporaryDirectory() as td:
            p = self._make_plugin(Path(td))
            try:
                p.init_plugin({"enabled": True, "cron": "0 3 * * *", "libraries": ["华语电影"]})
                self.assertEqual(p.plugin_version, "1.1.0")
                self.assertEqual(p.get_render_mode(), ("vue", "dist/assets"))
                self.assertEqual(len(p.get_service()), 1)
                route_paths = {r["path"] for r in p.get_api()}
                self.assertTrue({"/config", "/libraries", "/status", "/ratings", "/switch", "/sync", "/run", "/stop", "/history"}.issubset(route_paths))
            finally:
                p.close()

        pkg = json.loads((REPO_ROOT / "package.v3.json").read_text(encoding="utf-8"))
        self.assertEqual(pkg["EmbyRating"]["version"], "1.1.0")
        self.assertEqual(pkg["JavOrganizer"]["version"], "1.5.14")
        self.assertIn("v1.5.14", pkg["JavOrganizer"]["history"])
        self.assertEqual(pkg["Ed2kFileNotify"]["version"], "1.0.0")

        re_js = (REPO_ROOT / "plugins.v3" / "embyrating" / "dist" / "assets" / "remoteEntry.js").read_text(encoding="utf-8")
        self.assertIn("./Config", re_js)
        self.assertIn("./Page", re_js)


if __name__ == "__main__":
    unittest.main()
