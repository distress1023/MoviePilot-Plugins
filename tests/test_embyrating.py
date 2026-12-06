"""Unit tests for MoviePilot v3 EmbyRating plugin."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace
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


class TestEmbyRatingV3(unittest.TestCase):
    def _make_plugin(self, data_dir: Path):
        import embyrating

        plugin = embyrating.EmbyRating()
        store = {}
        saved_cfgs = []
        messages = []

        plugin.get_data_path = lambda: data_dir
        plugin.get_data = lambda key=None, plugin_id=None: store.get(key)
        plugin.save_data = lambda key, val, plugin_id=None: store.__setitem__(key, val)
        plugin.update_config = lambda cfg, plugin_id=None: saved_cfgs.append(dict(cfg))
        plugin.post_message = lambda **kw: messages.append(kw)
        plugin._test_store = store
        plugin._test_saved_cfgs = saved_cfgs
        plugin._test_messages = messages
        return plugin

    def test_fresh_init_state_version_render_and_service(self):
        import embyrating

        raw = embyrating.EmbyRating()
        self.assertIs(raw.get_state(), False)
        self.assertEqual(raw.plugin_version, "1.0.0")
        self.assertEqual(raw.get_render_mode(), ("vue", "dist/assets"))

        with tempfile.TemporaryDirectory() as td:
            p = self._make_plugin(Path(td))
            p.init_plugin(None)
            self.assertIs(p.get_state(), False)
            form, defaults = p.get_form()
            self.assertIsNone(form)
            self.assertEqual(defaults["rating_source"], "tmdb")

            p.init_plugin({"enabled": True, "cron": "*/15 2 * * 1-5", "rating_source": "douban"})
            self.assertIs(p.get_state(), True)
            svcs = p.get_service()
            self.assertEqual(len(svcs), 1)
            self.assertEqual(svcs[0]["id"], "EmbyRatingUpdate")

            p.init_plugin({"enabled": True, "cron": "bad cron expr"})
            self.assertEqual(p.get_service(), [])

    def test_media_dir_parsing_servers_and_alias_prefix_safety(self):
        with tempfile.TemporaryDirectory() as td:
            p = self._make_plugin(Path(td))
            p.init_plugin(
                {
                    "enabled": True,
                    "media_dirs": "/media/tv#EmbyA#剧集库\n/media/tv2#EmbyB#番剧库\n/media/plain",
                }
            )
            self.assertEqual(p._get_media_servers_from_config(), {"EmbyA", "EmbyB"})
            dirs_resp = p.get_monitor_dirs_api()
            self.assertTrue(dirs_resp["success"])
            self.assertEqual(len(dirs_resp["data"]), 3)
            self.assertEqual(dirs_resp["data"][0]["alias"], "剧集库")
            self.assertEqual(dirs_resp["data"][1]["server"], "EmbyB")
            self.assertEqual(dirs_resp["data"][2]["server"], "未指定")

            self.assertEqual(p._get_directory_alias("/media/tv2/ShowA/tvshow.nfo"), "番剧库")
            self.assertEqual(p._get_server_for_path("/media/tv2/ShowA/tvshow.nfo"), "EmbyB")
            self.assertEqual(p._get_directory_alias("/media/tv/ShowB/tvshow.nfo"), "剧集库")

    def test_tv_show_detection_and_root_without_tvshow_nfo(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ep1 = root / "TV" / "ShowOne" / "S01" / "ep01.mkv"
            ep2 = root / "TV" / "ShowTwo" / "Season 1" / "ep01.mkv"
            ep1.parent.mkdir(parents=True)
            ep2.parent.mkdir(parents=True)
            ep1.write_bytes(b"")
            ep2.write_bytes(b"")

            p = self._make_plugin(root)
            p.init_plugin({})
            self.assertTrue(p._is_tv_show_directory(ep1.parent.parent))
            self.assertTrue(p._is_tv_show_structure(ep1))
            self.assertEqual(p._get_tv_show_root(ep1), ep1.parent.parent)
            self.assertEqual(p._get_tv_show_root(ep2), ep2.parent.parent)

    def test_backup_update_and_restore_tmdb_including_none(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            p = self._make_plugin(d)
            p.init_plugin({"rating_source": "douban"})

            # 1. With existing rating
            nfo_num = d / "movie_num.nfo"
            nfo_num.write_text("<movie><title>Test Movie</title><rating>7.8</rating></movie>", encoding="utf-8")
            p.backup_tmdb_rating(nfo_num, "Test Movie")
            self.assertTrue(p._update_nfo_rating_direct(nfo_num, 8.9, "douban"))
            restored = p.restore_tmdb_rating(nfo_num, "Test Movie")
            self.assertEqual(restored, 7.8)
            root_num = ET.parse(nfo_num).getroot()
            self.assertEqual(root_num.findtext("rating"), "7.8")
            self.assertEqual(root_num.find("EmbyRating").findtext("rating_source"), "tmdb")

            # 2. Without original rating ("none" backup must persist removal of <rating> on restore)
            nfo_none = d / "movie_none.nfo"
            nfo_none.write_text("<movie><title>No Rating</title></movie>", encoding="utf-8")
            p.backup_tmdb_rating(nfo_none, "No Rating")
            self.assertTrue(p._update_nfo_rating_direct(nfo_none, 8.1, "douban"))
            self.assertEqual(ET.parse(nfo_none).getroot().findtext("rating"), "8.1")
            restored_none = p.restore_tmdb_rating(nfo_none, "No Rating")
            self.assertEqual(restored_none, 0.0)
            reloaded = ET.parse(nfo_none).getroot()
            self.assertIsNone(reloaded.find("rating"))
            self.assertEqual(reloaded.find("EmbyRating").findtext("rating_source"), "tmdb")

            # 3. Malformed XML returns None, never False
            bad_nfo = d / "broken.nfo"
            bad_nfo.write_text("<movie><broken", encoding="utf-8")
            self.assertIsNone(p.restore_tmdb_rating(bad_nfo, "Broken"))

    def test_batch_history_saved_without_notify_and_type_counts(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            movie_dir = root / "movies"
            tv_dir = root / "tv" / "DemoShow" / "Season 1"
            movie_dir.mkdir(parents=True)
            tv_dir.mkdir(parents=True)

            m_vid = movie_dir / "FilmA.mp4"
            m_nfo = movie_dir / "FilmA.nfo"
            m_vid.write_bytes(b"")
            m_nfo.write_text("<movie><title>FilmA</title><year>2024</year><rating>7.1</rating></movie>", encoding="utf-8")

            t_vid = tv_dir / "S01E01.mkv"
            t_nfo = tv_dir.parent / "tvshow.nfo"
            t_vid.write_bytes(b"")
            t_nfo.write_text("<tvshow><title>DemoShow</title><year>2024</year><rating>6.5</rating></tvshow>", encoding="utf-8")

            p = self._make_plugin(root / "data")
            p.init_plugin(
                {
                    "enabled": True,
                    "notify": False,
                    "rating_source": "douban",
                    "refresh_library": False,
                    "media_dirs": f"{movie_dir}#Emby#电影库\n{root / 'tv'}#Emby#剧集库",
                }
            )
            p.get_douban_rating = lambda title, year=None, media_type=None: 8.5
            p.update_all_ratings()

            hist = p.get_history_api(limit=20, offset=0)
            self.assertTrue(hist["success"])
            self.assertEqual(hist["pagination"]["total"], 2)
            types = {r["title"]: r["media_type"] for r in hist["data"]}
            self.assertEqual(types, {"FilmA": "MOVIE", "DemoShow": "TV"})
            aliases = {r["title"]: r["directory_alias"] for r in hist["data"]}
            self.assertEqual(aliases, {"FilmA": "电影库", "DemoShow": "剧集库"})
            self.assertEqual(len(p._test_messages), 0)

            # Now test notification text formatting counts MOVIE & TV properly
            p._notify = True
            p._persist_and_notify_batch(
                {
                    "success": [
                        {"title": "M1", "rating": 8.0, "source": "douban", "media_type": "电影"},
                        {"title": "T1", "rating": 8.5, "source": "douban", "media_type": "电视剧"},
                    ],
                    "failed": [],
                    "skipped": [],
                }
            )
            self.assertEqual(len(p._test_messages), 1)
            msg_text = p._test_messages[0]["text"]
            self.assertIn("电影 1 部", msg_text)
            self.assertIn("电视剧 1 部", msg_text)

    def test_douban_helper_cookiecloud_none_ck_regex_and_year_match(self):
        from embyrating.DoubanHelper import DoubanHelper

        with patch("embyrating.DoubanHelper.CookieCloudHelper") as mock_cc:
            mock_cc.return_value.download.return_value = (None, "network error")
            dh_empty = DoubanHelper(user_cookie=None)
            self.assertEqual(dh_empty.cookies, {})
            self.assertEqual(dh_empty.ck, "")

        search_html = """
        <div class="title">
          <a href="https://www.douban.com/link2/?url=https%3A//movie.douban.com/subject/111111/">
            <span>同</span><span>名剧</span>
          </a>
          <span class="subject-cast">2020 / 中国</span>
          <span class="rating_nums">6.1</span>
        </div>
        <div class="title">
          <a href="https://www.douban.com/link2/?url=https%3A//movie.douban.com/subject/222222/">
            <span>同</span><span>名剧</span>
          </a>
          <span class="subject-cast">2023 / 中国</span>
          <span class="rating_nums">8.6</span>
        </div>
        """

        seen_urls = []

        def fake_get(url, headers=None, cookies=None, timeout=None):
            seen_urls.append(url)
            resp = Mock()
            if url == "https://www.douban.com/":
                resp.status_code = 200
                resp.cookies = {}
                resp.headers = {"Set-Cookie": "bid=xyz123; Path=/; ck=ckval88; Domain=.douban.com"}
            else:
                resp.status_code = 200
                resp.text = search_html
            return resp

        with patch("embyrating.DoubanHelper.requests.get", side_effect=fake_get):
            dh = DoubanHelper(user_cookie="dbcl2=123:abc")
            self.assertEqual(dh.ck, "ckval88")
            title, sid, score = dh.get_subject_id("同名剧 第二季", year=2023)
            self.assertEqual(sid, "222222")
            self.assertEqual(score, "8.6")
            self.assertTrue(any("%E5%90%8C%E5%90%8D%E5%89%A7" in u for u in seen_urls))

    def test_v3_scraping_chain_and_media_server_helper(self):
        import embyrating

        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            p = self._make_plugin(d)
            p.init_plugin({"enabled": True, "refresh_library": True})

            fake_sc = Mock()
            fake_sc.scrape_metadata.return_value = (True, "ok")
            fake_mc = Mock()
            fake_mc.recognize_media.return_value = object()

            with patch.object(embyrating, "ScrapingChain", return_value=fake_sc), patch.object(
                embyrating, "MediaChain", return_value=fake_mc
            ):
                ok = p._scrape_directory(d)
                self.assertTrue(ok)
                fake_sc.scrape_metadata.assert_called_once()

            fake_emby_inst = Mock()
            fake_emby_inst.is_inactive.return_value = False
            fake_emby_inst.refresh_root_library.return_value = True
            fake_msh = Mock()
            fake_msh.get_services.return_value = {"Emby": SimpleNamespace(instance=fake_emby_inst)}

            with patch.object(embyrating, "MediaServerHelper", return_value=fake_msh):
                p._refresh_media_servers({"Emby"})
                fake_emby_inst.refresh_root_library.assert_called_once()

    def test_package_v3_json_and_remote_entry(self):
        pkg_path = REPO_ROOT / "package.v3.json"
        data = json.loads(pkg_path.read_text(encoding="utf-8"))
        self.assertIn("EmbyRating", data)
        self.assertIn("JavOrganizer", data)
        self.assertIn("Ed2kFileNotify", data)
        self.assertEqual(data["EmbyRating"]["version"], "1.0.0")
        self.assertEqual(data["JavOrganizer"]["version"], "1.4.3")

        remote_entry = REPO_ROOT / "plugins.v3" / "embyrating" / "dist" / "assets" / "remoteEntry.js"
        self.assertTrue(remote_entry.is_file())
        content = remote_entry.read_text(encoding="utf-8")
        self.assertIn("./Page", content)
        self.assertIn("./Config", content)


if __name__ == "__main__":
    unittest.main()
