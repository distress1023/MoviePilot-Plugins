"""Unit tests for JavOrganizer core modules."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from dataclasses import dataclass, replace
from pathlib import Path, PurePosixPath
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins.v3"))

from javorganizer.models import ActorInfo, JavMetadata  # noqa: E402
from javorganizer.nfo import build_nfo_xml  # noqa: E402
from javorganizer.parser import parse_file  # noqa: E402
from javorganizer.router import build_target_paths, resolve_target_dir  # noqa: E402
from javorganizer.translator import DEFAULT_GEMINI_MODEL, Translator  # noqa: E402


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


class TestParser(unittest.TestCase):
    def test_standard_uc(self):
        p = parse_file("/pt/START-663/START-663-UC.mp4")
        self.assertIsNotNone(p)
        self.assertEqual(p.number, "START-663")
        self.assertEqual(p.output_stem, "START-663-破解-C")
        self.assertTrue(p.has_chinese_sub)
        self.assertTrue(p.is_cracked)
        self.assertFalse(p.is_uncensored)
        self.assertFalse(p.is_leak)
        self.assertIn("中字", p.watermark_badges)
        self.assertIn("破解", p.watermark_badges)

    def test_abf_uc(self):
        p = parse_file("/pt/ABF-399/ABF-399-UC.mp4")
        self.assertIsNotNone(p)
        self.assertEqual(p.number, "ABF-399")
        self.assertEqual(p.output_stem, "ABF-399-破解-C")

    def test_restored_wm_cleanup(self):
        p = parse_file("/pt/VAGU-296/VAGU-296_restored_wm.mp4")
        self.assertIsNotNone(p)
        self.assertEqual(p.number, "VAGU-296")
        self.assertEqual(p.output_stem, "VAGU-296")

    def test_fc2(self):
        p = parse_file("/pt/小姐姐/fc2ppv-1234567-C.mp4")
        self.assertIsNotNone(p)
        self.assertEqual(p.number, "FC2-PPV-1234567")
        self.assertEqual(p.category, "fc2")
        self.assertEqual(p.output_stem, "FC2-PPV-1234567-C")

    def test_uncensored_pondo(self):
        p = parse_file("/云下载/1pondo 010123_001-C.mp4")
        self.assertIsNotNone(p)
        self.assertEqual(p.number, "010123_001")
        self.assertEqual(p.category, "uncensored")
        self.assertTrue(p.is_uncensored)

    def test_non_jav_ignored(self):
        self.assertIsNone(parse_file("/pt/电影/Inception.2010.1080p.BluRay.x264.mkv"))
        self.assertIsNone(parse_file("/pt/电视/沧元图.S01E142.720p.WEB-DL.H265.mp4"))
        self.assertIsNone(parse_file("/云下载/remux/Avatar.2009.2160p.REMUX.mkv"))


EXPLICIT_RULES = (
    "domestic => /MP下载/岛国动作片/国产传媒/{brand}\n"
    "leak => /MP下载/岛国动作片/无码流出\n"
    "cracked => /MP下载/岛国动作片/无码破解\n"
    "uncensored => /MP下载/岛国动作片/无码\n"
    "chinese => /MP下载/岛国动作片/有码中字"
)


class TestRouter(unittest.TestCase):
    def test_default_commented_jav_routing_and_actor_date_tree(self):
        from javorganizer.models import ActorInfo

        p = parse_file("/pt/小姐姐/JUX-526-UC.mp4")
        self.assertEqual(resolve_target_dir(p), "/MP下载/岛国动作片")

        m1 = JavMetadata(
            number="JUX-526",
            release_date="2015-02-25",
            actors=[ActorInfo(name="白木優子")],
        )
        folder, file_abs, rel = build_target_paths(p, meta=m1, library_root="/MP下载/岛国动作片/")
        self.assertEqual(folder, "/MP下载/岛国动作片/白木优子/2015-02-25.JUX-526-破解-C")
        self.assertEqual(file_abs, "/MP下载/岛国动作片/白木优子/2015-02-25.JUX-526-破解-C/JUX-526-破解-C.mp4")
        self.assertEqual(rel, "白木优子/2015-02-25.JUX-526-破解-C/JUX-526-破解-C.mp4")

    def test_multi_actress_and_unknown_and_missing_date(self):
        from javorganizer.models import ActorInfo

        p_multi = parse_file("/云下载/CAWD-386-C.mp4")
        m_multi = JavMetadata(
            number="CAWD-386",
            release_date="2022-07-05",
            actors=[ActorInfo(name="伊藤舞雪"), ActorInfo(name="山岸逢花")],
        )
        folder, file_abs, _ = build_target_paths(p_multi, meta=m_multi)
        self.assertEqual(folder, "/MP下载/岛国动作片/多人合集/伊藤舞雪,山岸逢花/2022-07-05.CAWD-386-C")
        self.assertEqual(file_abs, "/MP下载/岛国动作片/多人合集/伊藤舞雪,山岸逢花/2022-07-05.CAWD-386-C/CAWD-386-C.mp4")

        p_unknown = parse_file("/云下载/JUX-526.mp4")
        m_unknown = JavMetadata(number="JUX-526", release_date="2015-02-25", actors=[])
        folder_u, file_u, _ = build_target_paths(p_unknown, meta=m_unknown)
        self.assertEqual(folder_u, "/MP下载/岛国动作片/未知女优/2015-02-25.JUX-526")
        self.assertEqual(file_u, "/MP下载/岛国动作片/未知女优/2015-02-25.JUX-526/JUX-526.mp4")

        m_nodate = JavMetadata(number="JUX-526", release_date="", actors=[ActorInfo(name="白木優子")])
        folder_nd, file_nd, _ = build_target_paths(p_unknown, meta=m_nodate)
        self.assertEqual(folder_nd, "/MP下载/岛国动作片/白木优子/JUX-526")
        self.assertEqual(file_nd, "/MP下载/岛国动作片/白木优子/JUX-526/JUX-526.mp4")

        many_actors = [ActorInfo(name=f"女优名字很长测试{i:02d}") for i in range(25)]
        m_many = JavMetadata(number="OFJE-555", release_date="2024-03-12", actors=many_actors)
        folder_many, _, _ = build_target_paths(p_unknown, meta=m_many)
        second_seg = folder_many.split("/")[4]
        self.assertTrue(folder_many.startswith("/MP下载/岛国动作片/多人合集/"))
        self.assertTrue(second_seg.endswith("等演员"))
        self.assertLessEqual(len(second_seg.encode("utf-8")), 230)

    def test_explicit_uncommented_routing_rules_still_work(self):
        p_cracked = parse_file("/pt/小姐姐/START-663-UC.mp4")
        self.assertEqual(resolve_target_dir(p_cracked, raw_rules=EXPLICIT_RULES), "/MP下载/岛国动作片/无码破解")

        p_leak = parse_file("/pt/小姐姐/STARS-133-流出-C.mp4")
        self.assertEqual(resolve_target_dir(p_leak, raw_rules=EXPLICIT_RULES), "/MP下载/岛国动作片/无码流出")

        p_unc = parse_file("/云下载/1pondo 010123_001-C.mp4")
        self.assertEqual(resolve_target_dir(p_unc, raw_rules=EXPLICIT_RULES), "/MP下载/岛国动作片/无码")

        p_cn = parse_file("/pt/小姐姐/SSIS-001-C.mp4")
        self.assertEqual(resolve_target_dir(p_cn, raw_rules=EXPLICIT_RULES), "/MP下载/岛国动作片/有码中字")

        p_plain = parse_file("/pt/VAGU-296/VAGU-296_restored_wm.mp4")
        self.assertEqual(resolve_target_dir(p_plain, raw_rules=EXPLICIT_RULES), "/MP下载/岛国动作片")

    def test_domestic_brand_routing(self):
        p1 = parse_file("/pt/小姐姐/MD0165-6.mp4")
        self.assertIsNotNone(p1)
        self.assertEqual(p1.category, "domestic")
        self.assertEqual(p1.brand, "麻豆传媒")
        self.assertEqual(resolve_target_dir(p1), "/MP下载/岛国动作片/国产传媒/麻豆传媒")
        m_dom = JavMetadata(number="MD0165-6", release_date="2024-05-01", category="domestic")
        folder_dom, file_dom, _ = build_target_paths(p1, meta=m_dom)
        self.assertEqual(folder_dom, "/MP下载/岛国动作片/国产传媒/麻豆传媒/2024-05-01.MD-0165-6")
        self.assertEqual(file_dom, "/MP下载/岛国动作片/国产传媒/麻豆传媒/2024-05-01.MD-0165-6/MD-0165-6.mp4")

        p2 = parse_file("/云下载/TMW001.mp4")
        self.assertIsNotNone(p2)
        self.assertEqual(p2.brand, "天美传媒")
        self.assertEqual(resolve_target_dir(p2), "/MP下载/岛国动作片/国产传媒/天美传媒")

        p3 = parse_file("/pt/小姐姐/91CM-001.mp4")
        self.assertIsNotNone(p3)
        self.assertEqual(p3.brand, "91制片厂")
        self.assertEqual(resolve_target_dir(p3), "/MP下载/岛国动作片/国产传媒/91制片厂")



    def test_chinese_actress_name_normalization_and_cache(self):
        import tempfile
        from pathlib import Path
        from javorganizer.models import ActorInfo
        from javorganizer.translator import Translator

        # 1. Known JP -> ZH actress mapping in path builder
        p_abf = parse_file("/云下载/ABF-403-LTX.mp4")
        m_abf = JavMetadata(
            number="ABF-403",
            release_date="2026-11-26",
            actors=[ActorInfo(name="涼森れむ", thumb="https://example.com/remu.jpg")],
        )
        folder_abf, file_abf, _ = build_target_paths(p_abf, meta=m_abf)
        self.assertEqual(folder_abf, "/MP下载/岛国动作片/凉森玲梦/2026-11-26.ABF-403-LTX")
        self.assertEqual(file_abf, "/MP下载/岛国动作片/凉森玲梦/2026-11-26.ABF-403-LTX/ABF-403-LTX.mp4")

        # 2. Multi-actress JP -> ZH names
        p_multi = parse_file("/云下载/SSNI-901.mp4")
        m_multi = JavMetadata(
            number="SSNI-901",
            release_date="2020-10-19",
            actors=[ActorInfo(name="楓カレン"), ActorInfo(name="坂道みる")],
        )
        folder_m, _, _ = build_target_paths(p_multi, meta=m_multi)
        self.assertEqual(folder_m, "/MP下载/岛国动作片/多人合集/枫可怜,坂道美琉/2020-10-19.SSNI-901")

        # 3. Translator.translate_metadata preserves actor.thumb and writes cache
        with tempfile.TemporaryDirectory() as td:
            cache_file = Path(td) / "actor_name_cache.json"
            tr = Translator(provider="off", actor_cache_path=cache_file)
            m_tr = tr.translate_metadata(m_abf)
            self.assertEqual(m_tr.actors[0].name, "凉森玲梦")
            self.assertEqual(m_tr.actors[0].thumb, "https://example.com/remu.jpg")

            # Simulated AI resolution cache persistence
            tr_ai = Translator(provider="gemini", api_key="dummy", actor_cache_path=cache_file)
            tr_ai._translate_gemini = lambda prompt: '{"桜もこ": "樱萌子"}'
            out = tr_ai.translate_actor_names(["桜もこ"])
            self.assertEqual(out.get("桜もこ"), "樱萌子")
            self.assertTrue(cache_file.is_file())
            tr_reloaded = Translator(provider="off", actor_cache_path=cache_file)
            self.assertEqual(tr_reloaded.translate_actor_names(["桜もこ"]).get("桜もこ"), "樱萌子")



    def test_cloud115_move_reprocess_dedup(self):
        import tempfile
        from pathlib import Path
        from javorganizer.cloud115 import Cloud115Watcher

        with tempfile.TemporaryDirectory() as td:
            watcher = Cloud115Watcher(Path(td) / "cloud115.db")
            fkey = "115网盘Plus:3574558003279431460"
            watcher.mark_processed(
                fkey,
                "/云下载/ABF-403-LTX.mp4",
                "/岛国动作片/涼森れむ/2026-11-26.ABF-403/ABF-403-LTX.mp4",
                "done",
            )
            # In move mode, moving an already-organized file back into /云下载 should re-process
            self.assertFalse(watcher.should_skip_processed(fkey, "/云下载/ABF-403-LTX.mp4", mode="move"))
            # In copy mode, it must still skip to avoid duplicates
            self.assertTrue(watcher.should_skip_processed(fkey, "/云下载/ABF-403-LTX.mp4", mode="copy"))
            # Same destination path is skipped
            self.assertTrue(
                watcher.should_skip_processed(
                    fkey,
                    "/岛国动作片/涼森れむ/2026-11-26.ABF-403/ABF-403-LTX.mp4",
                    mode="move",
                )
            )
            # skipped_no_meta stays skipped even in move mode
            fkey2 = "115网盘Plus:999"
            watcher.mark_processed(fkey2, "/云下载/unknown.mp4", "", "skipped_no_meta")
            self.assertTrue(watcher.should_skip_processed(fkey2, "/云下载/unknown.mp4", mode="move"))

    def test_cloud115_nested_scan_depth(self):
        import tempfile
        from pathlib import Path
        from types import SimpleNamespace
        from javorganizer.cloud115 import Cloud115Watcher

        def mk(path: str, ftype: str, fid: str, size: int = 500 * 1024 * 1024):
            name = path.rstrip("/").rsplit("/", 1)[-1]
            return SimpleNamespace(storage="115网盘Plus", type=ftype, path=path, name=name, fileid=fid, size=size)

        tree = {
            "/云下载/": [
                mk("/云下载/IPX-540-LTX.mp4", "file", "10"),
                mk("/云下载/sub1/", "dir", "20"),
                mk("/云下载/凉森玲梦/", "dir", "30"),
                mk("/云下载/remux/", "dir", "40"),
            ],
            "/云下载/sub1/": [
                mk("/云下载/sub1/SSIS-001.mp4", "file", "21"),
            ],
            "/云下载/凉森玲梦/": [
                mk("/云下载/凉森玲梦/ABF-403-LTX/", "dir", "31"),
            ],
            "/云下载/凉森玲梦/ABF-403-LTX/": [
                mk("/云下载/凉森玲梦/ABF-403-LTX/ABF-403-LTX.mp4", "file", "32"),
                mk("/云下载/凉森玲梦/ABF-403-LTX/ABF-403-LTX.chs.srt", "file", "33"),
            ],
            "/云下载/remux/": [
                mk("/云下载/remux/ABP-123.mp4", "file", "41"),
            ],
        }

        class FakeChain:
            def get_item(self, fi):
                p = fi.path if fi.path in tree else fi.path.rstrip("/") + "/"
                if p in tree:
                    return mk(p, "dir", "root")
                return None

            def list_files(self, fi, recursion=False):
                p = fi.path if fi.path in tree else fi.path.rstrip("/") + "/"
                return tree.get(p, [])

        with tempfile.TemporaryDirectory() as td:
            watcher = Cloud115Watcher(Path(td) / "cloud115.db")
            cands = watcher.scan_watch_dirs(
                storagechain=FakeChain(),
                watch_dirs=["/云下载"],
                exclude_dirs=["remux"],
                storage_name="115网盘Plus",
                mode="move",
            )
            found = [(c[0].path, len(c[1]), c[2].path if c[2] else None) for c in cands]
            self.assertEqual(
                found,
                [
                    ("/云下载/IPX-540-LTX.mp4", 0, None),
                    ("/云下载/sub1/SSIS-001.mp4", 0, "/云下载/sub1/"),
                    ("/云下载/凉森玲梦/ABF-403-LTX/ABF-403-LTX.mp4", 1, "/云下载/凉森玲梦/ABF-403-LTX/"),
                ],
            )

    def test_cloud115_skips_small_ad_videos(self):
        import tempfile
        from pathlib import Path
        from types import SimpleNamespace
        from javorganizer.cloud115 import Cloud115Watcher

        def mk(path: str, ftype: str, fid: str, size=None):
            name = path.rstrip("/").rsplit("/", 1)[-1]
            return SimpleNamespace(storage="115网盘Plus", type=ftype, path=path, name=name, fileid=fid, size=size)

        tree = {
            "/最近接收/": [
                mk("/最近接收/CAWB-068/", "dir", "1"),
            ],
            "/最近接收/CAWB-068/": [
                mk("/最近接收/CAWB-068/CAWB-068-LTX-C.mp4", "file", "10", 4568953695),
                mk("/最近接收/CAWB-068/CAWB-068-LTX-C(1).mp4", "file", "11", 13890047),
                mk("/最近接收/CAWB-068/CAWB-068-LTX-C(2).mp4", "file", "12", 15089802),
                mk("/最近接收/CAWB-068/CAWB-068-ad0.mp4", "file", "13", 0),
                mk("/最近接收/CAWB-068/CAWB-068-unknown-size.mp4", "file", "14", None),
            ],
        }

        class FakeChain:
            def get_item(self, fi):
                p = fi.path if fi.path in tree else fi.path.rstrip("/") + "/"
                return mk(p, "dir", "root") if p in tree else None

            def list_files(self, fi, recursion=False):
                p = fi.path if fi.path in tree else fi.path.rstrip("/") + "/"
                return tree.get(p, [])

        with tempfile.TemporaryDirectory() as td:
            watcher = Cloud115Watcher(Path(td) / "cloud115.db")
            cands = watcher.scan_watch_dirs(
                storagechain=FakeChain(),
                watch_dirs=["/最近接收"],
                exclude_dirs=[],
                storage_name="115网盘Plus",
                mode="move",
                min_video_size_mb=100,
            )
            paths = [c[0].path for c in cands]
            self.assertEqual(
                paths,
                [
                    "/最近接收/CAWB-068/CAWB-068-LTX-C.mp4",
                    "/最近接收/CAWB-068/CAWB-068-unknown-size.mp4",
                ],
            )

            # min_video_size_mb=0 disables filtering
            all_cands = watcher.scan_watch_dirs(
                storagechain=FakeChain(),
                watch_dirs=["/最近接收"],
                exclude_dirs=[],
                storage_name="115网盘Plus",
                mode="move",
                min_video_size_mb=0,
            )
            self.assertEqual(len(all_cands), 5)


class TestNfoAndTranslator(unittest.TestCase):
    def test_nfo_xml_valid(self):
        p = parse_file("/pt/START-663/START-663-UC.mp4")
        m = JavMetadata(
            number="START-663",
            title="原タイトル",
            original_title="原タイトル",
            title_zh="测试中文标题",
            plot_zh="测试中文简介",
            release_date="2025-01-15",
            year="2025",
            runtime=120,
            studio="SOD Create",
            rating=8.6,
            votes=42,
            actors=[ActorInfo(name="小凑四叶", thumb="https://example.com/a.jpg")],
            genres=["剧情", "单女优"],
        )
        xml_str = build_nfo_xml(m, p, "START-663-破解-C")
        root = ET.fromstring(xml_str)
        self.assertEqual(root.tag, "movie")
        self.assertEqual(root.findtext("num"), "START-663")
        self.assertIn("测试中文标题", root.findtext("title"))
        self.assertEqual(root.findtext("poster"), "START-663-破解-C-poster.jpg")

    def test_deprecated_gemini_model_guard(self):
        t = Translator(provider="gemini", model="gemini-2.5-flash")
        self.assertEqual(t.model, DEFAULT_GEMINI_MODEL)
        t_autofill = Translator(provider="gemini", model="demo_user")
        self.assertEqual(t_autofill.model, DEFAULT_GEMINI_MODEL)

    def test_all_watermark_styles_render(self):
        from javorganizer.artwork import WATERMARK_STYLES, apply_watermarks, render_style_preview_b64
        from PIL import Image

        img = Image.new("RGB", (300, 450), (40, 40, 60))
        for s in WATERMARK_STYLES:
            for pos in ("top_left", "top_right", "bottom_left", "bottom_right"):
                out = apply_watermarks(img, ["中字", "破解"], style=s["id"], position=pos)
                self.assertEqual(out.size, (300, 450))
            b64 = render_style_preview_b64(style=s["id"], position="top_left")
            self.assertTrue(b64.startswith("data:image/jpeg;base64,"))
            self.assertGreater(len(b64), 1000)

    def test_all_watermark_fonts_and_custom_fallback(self):
        from javorganizer.artwork import (
            ASSETS_DIR,
            WATERMARK_FONTS,
            render_style_preview_bytes,
            resolve_font_path,
        )

        rendered = {}
        for f in WATERMARK_FONTS:
            if f["id"] == "custom":
                continue
            raw = render_style_preview_bytes(style="pill_row", position="top_left", font_id=f["id"])
            self.assertTrue(raw.startswith(b"\xff\xd8"))
            self.assertGreater(len(raw), 1000)
            rendered[f["id"]] = raw

        # Distinct bundled fonts must produce different rendered images
        self.assertNotEqual(rendered["pmzd"], rendered["chaohei"])
        self.assertNotEqual(rendered["pmzd"], rendered["yasong"])

        # Valid custom font path
        valid_font = str(ASSETS_DIR / "font.ttf")
        resolved, is_fb = resolve_font_path(font_id="custom", custom_font=valid_font)
        self.assertEqual(resolved, valid_font)
        self.assertFalse(is_fb)
        custom_raw = render_style_preview_bytes(style="pill_row", position="top_left", font_id="custom", custom_font=valid_font)
        self.assertTrue(custom_raw.startswith(b"\xff\xd8"))

        # Missing & disallowed custom font paths must fall back gracefully
        for bad_path in ("/nonexistent/font.ttf", "/etc/passwd", "../evil.ttf", ""):
            r_bad, fb_bad = resolve_font_path(font_id="custom", custom_font=bad_path)
            self.assertIsNone(r_bad)
            self.assertTrue(fb_bad)
            fb_raw = render_style_preview_bytes(style="pill_row", position="top_left", font_id="custom", custom_font=bad_path)
            self.assertTrue(fb_raw.startswith(b"\xff\xd8"))
            self.assertGreater(len(fb_raw), 1000)

    def test_ltx_parsing_routing_and_badge(self):
        from javorganizer.artwork import WATERMARK_STYLES, apply_watermarks
        from PIL import Image

        p1 = parse_file("/pt/小姐姐/MIDA-887-LTX.mp4")
        self.assertIsNotNone(p1)
        self.assertTrue(p1.is_ltx)
        self.assertTrue(p1.is_cracked)
        self.assertFalse(p1.is_uncensored)
        self.assertEqual(p1.output_stem, "MIDA-887-LTX")
        self.assertEqual(p1.watermark_badges, ["LTX"])
        self.assertEqual(resolve_target_dir(p1), "/MP下载/岛国动作片")
        self.assertEqual(resolve_target_dir(p1, raw_rules=EXPLICIT_RULES), "/MP下载/岛国动作片/无码破解")

        p2 = parse_file("/pt/小姐姐/[LTX] IPX-540-C.mp4")
        self.assertIsNotNone(p2)
        self.assertTrue(p2.is_ltx)
        self.assertTrue(p2.has_chinese_sub)
        self.assertEqual(p2.output_stem, "IPX-540-LTX-C")
        self.assertEqual(p2.watermark_badges, ["中字", "LTX"])
        self.assertEqual(resolve_target_dir(p2), "/MP下载/岛国动作片")
        self.assertEqual(resolve_target_dir(p2, raw_rules=EXPLICIT_RULES), "/MP下载/岛国动作片/无码破解")

        img = Image.new("RGB", (300, 450), (30, 35, 50))
        for s in WATERMARK_STYLES:
            out = apply_watermarks(img, ["中字", "LTX"], style=s["id"], position="top_left")
            self.assertEqual(out.size, (300, 450))

    def test_mteam_helpers_and_store(self):
        from datetime import datetime
        from javorganizer.mteam import MTeamStore, detect_mteam_features, is_torrent_free

        now = datetime(2026, 12, 1, 18, 0, 0)
        # Direct FREE
        self.assertTrue(is_torrent_free({"status": {"discount": "FREE"}}, now=now))
        # Site-wide promotionRule FREE even when status.discount is PERCENT_50
        self.assertTrue(
            is_torrent_free(
                {
                    "status": {
                        "discount": "PERCENT_50",
                        "promotionRule": {
                            "discount": "FREE",
                            "startTime": "2026-12-01 00:00:00",
                            "endTime": "2026-12-03 23:59:59",
                        },
                    }
                },
                now=now,
            )
        )
        # Expired promo -> not free
        self.assertFalse(
            is_torrent_free(
                {
                    "status": {
                        "discount": "NORMAL",
                        "promotionRule": {
                            "discount": "FREE",
                            "startTime": "2026-11-01 00:00:00",
                            "endTime": "2026-11-02 00:00:00",
                        },
                    }
                },
                now=now,
            )
        )

        feat = detect_mteam_features(
            {
                "name": "IPX-540 尻辱オフィス",
                "smallDescr": "98堂中字 LTX模型破解",
                "labelsNew": ["中字", "AI破解"],
            }
        )
        self.assertTrue(feat["is_ltx"])
        self.assertTrue(feat["is_cracked"])
        self.assertTrue(feat["has_chinese_sub"])

        with tempfile.TemporaryDirectory() as td:
            store = MTeamStore(Path(td) / "mteam.db")
            store.record_pushed(
                torrent_id="1303619",
                number="IPX-540",
                name="IPX-540",
                small_descr="LTX模型破解",
                labels=["中字", "AI破解"],
                size_bytes=7037982580,
                is_ltx=True,
                is_cracked=True,
                has_chinese_sub=True,
            )
            self.assertTrue(store.is_already_pushed("1303619", "IPX-540"))
            self.assertFalse(store.is_already_pushed("999999", "SSIS-001"))
            hint = store.get_feature_hint_by_number("IPX-540")
            self.assertIsNotNone(hint)
            self.assertEqual(hint["is_ltx"], 1)
            self.assertEqual(hint["has_chinese_sub"], 1)

            import time
            store.enqueue_cleanup("IPX-540", "/pt/小姐姐/IPX-540.mp4", delay_minutes=1)
            self.assertEqual(len(store.list_due_cleanups()), 0)
            due = store.list_due_cleanups(now_ts=time.time() + 120)
            self.assertEqual(len(due), 1)
            self.assertEqual(due[0]["number"], "IPX-540")
            store.mark_cleanup(due[0]["id"], "deleted")
            self.assertEqual(len(store.list_due_cleanups(now_ts=time.time() + 120)), 0)

    def test_plot_translate_off_gfriends_and_fanza_graphql(self):
        import json
        from javorganizer.scrapers.dmm import _parse_fanza_graphql_content
        from javorganizer.scrapers.gfriends import GfriendsResolver
        from javorganizer.scrapers.base import HttpClient

        # 1. plot_translate_mode="off" preserves original plot
        t_off = Translator(provider="off", plot_translate_mode="off")
        m = JavMetadata(number="START-663", title="タイトル", plot="日本語のあらすじ", plot_zh="旧译")
        m = t_off.translate_metadata(m)
        self.assertEqual(m.plot_zh, "")
        self.assertEqual(m.display_plot, "日本語のあらすじ")

        # 2. Gfriends Simplified/Traditional match
        with tempfile.TemporaryDirectory() as td:
            cache_file = Path(td) / "gfriends_tree.json"
            cache_file.write_text(
                json.dumps({"Content": {"y-Minnano": {"神木麗.jpg": "神木麗.jpg?t=1"}}}, ensure_ascii=False),
                encoding="utf-8",
            )
            gf = GfriendsResolver(Path(td), HttpClient(use_mp_proxy=False))
            self.assertIn("神木麗.jpg", gf.lookup("神木麗"))
            self.assertIn("神木麗.jpg", gf.lookup("神木丽"))

        # 3. FANZA GraphQL parser
        gql_meta = _parse_fanza_graphql_content(
            {
                "id": "1start00663",
                "title": "逆NTR全裸シルエットゲーム",
                "description": "影絵フェチの皆様お待ちかね！",
                "packageImage": {"largeUrl": "https://awsimgsrc.dmm.co.jp/pics_dig/digital/video/1start00663/1start00663pl.jpg"},
                "maker": {"name": "SODクリエイト"},
                "actresses": [{"name": "神木麗"}],
            },
            "START-663",
            "1start00663",
        )
        self.assertIsNotNone(gql_meta)
        self.assertEqual(gql_meta.plot, "影絵フェチの皆様お待ちかね！")
        self.assertEqual(gql_meta.studio, "SODクリエイト")
        self.assertEqual(gql_meta.actors[0].name, "神木麗")

    def test_crack_model_badge_toggle(self):
        from javorganizer.artwork import render_style_preview_bytes

        p_ltx = parse_file("/pt/小姐姐/MIDA-887-LTX-C.mp4")
        self.assertIsNotNone(p_ltx)
        self.assertEqual(p_ltx.crack_model, "LTX")
        self.assertEqual(p_ltx.get_watermark_badges(True), ["中字", "LTX"])
        self.assertEqual(p_ltx.get_watermark_badges(False), ["中字", "破解"])

        p_teco = parse_file("/pt/小姐姐/SSIS-123-TECO.mp4")
        self.assertIsNotNone(p_teco)
        self.assertEqual(p_teco.crack_model, "TECO")
        self.assertEqual(p_teco.get_watermark_badges(True), ["TECO"])
        self.assertEqual(p_teco.get_watermark_badges(False), ["破解"])

        p_ai = parse_file("/pt/小姐姐/ABC-123-AI破解.mp4")
        self.assertIsNotNone(p_ai)
        self.assertEqual(p_ai.crack_model, "AI")
        self.assertEqual(p_ai.get_watermark_badges(True), ["AI"])
        self.assertEqual(p_ai.get_watermark_badges(False), ["破解"])

        b_on = render_style_preview_bytes(style="pill_row", use_crack_model=True)
        b_off = render_style_preview_bytes(style="pill_row", use_crack_model=False)
        self.assertNotEqual(b_on, b_off)

    def test_engine_skips_low_res_ps_cover(self):
        from javorganizer.scrapers.engine import ScraperEngine

        with tempfile.TemporaryDirectory() as td:
            from types import SimpleNamespace
            eng = ScraperEngine(Path(td), use_mp_proxy=False)
            eng.client.get = lambda url, **kw: SimpleNamespace(status_code=200, url=url, content=b"x" * 30000)
            eng.client.get_soup = lambda *a, **kw: None
            results = {
                "r18dev": JavMetadata(
                    number="HMN-751",
                    title="Test",
                    cover_url="https://pics.dmm.co.jp/mono/movie/adult/hmn751/hmn751ps.jpg",
                    source="r18dev",
                ),
                "dmm": JavMetadata(
                    number="HMN-751",
                    title="Test",
                    cover_url="https://pics.dmm.co.jp/digital/video/hmn00751/hmn00751pl.jpg",
                    source="dmm",
                ),
            }
            merged = eng._aggregate("HMN-751", "censored", results)
            self.assertEqual(
                merged.cover_url,
                "https://pics.dmm.co.jp/digital/video/hmn00751/hmn00751pl.jpg",
            )

    def test_xcity_plot_fallback_and_order(self):
        from bs4 import BeautifulSoup
        from javorganizer.scrapers import dmm as dmm_mod
        from javorganizer.scrapers.engine import ScraperEngine

        list_html = """
        <html><body>
          <a href="/avod/detail/?id=999">wrong</a>
          <a href="/avod/detail/?id=181435">match</a>
        </body></html>
        """
        wrong_html = '<html><body><span id="hinban">OTHER001</span><div id="avodDetails"><p class="lead">无关影片的简介内容长度超过二十个字符。</p></div></body></html>'
        right_html = '<html><body><span id="hinban">ABW339</span><div id="avodDetails"><p class="lead">プレステージ専属女優『涼森れむ』が禁断の三角関係に溺れる完全日文剧情简介。</p></div></body></html>'

        class FakeClient:
            use_mp_proxy = False
            proxy = None

            def get_soup(self, url):
                if "avod/list" in url:
                    return BeautifulSoup(list_html, "html.parser")
                if "id=999" in url:
                    return BeautifulSoup(wrong_html, "html.parser")
                if "id=181435" in url:
                    return BeautifulSoup(right_html, "html.parser")
                return None

        plot = dmm_mod.fetch_xcity_plot(FakeClient(), "ABW-339")
        self.assertIn("禁断の三角関係", plot)

        call_order = []
        orig_xcity = dmm_mod.fetch_xcity_plot
        orig_j321 = dmm_mod.fetch_jav321_plot
        try:
            dmm_mod.fetch_xcity_plot = lambda client, num: (call_order.append("xcity"), "XCity完整日文简介" * 3)[1]
            dmm_mod.fetch_jav321_plot = lambda client, num: (call_order.append("jav321"), "Jav321简介")[1]
            with tempfile.TemporaryDirectory() as td:
                from types import SimpleNamespace
                eng = ScraperEngine(Path(td), use_mp_proxy=False)
                eng.client.get = lambda url, **kw: SimpleNamespace(status_code=200, url=url, content=b"x" * 30000)
                merged = eng._aggregate(
                    "ABW-339",
                    "censored",
                    {
                        "javbus": JavMetadata(
                            number="ABW-339",
                            title="Test ABW-339",
                            cover_url="https://pics.dmm.co.jp/digital/video/118abw00339/118abw00339pl.jpg",
                            source="javbus",
                        )
                    },
                )
                self.assertEqual(call_order, ["xcity"])
                self.assertIn("XCity完整日文简介", merged.plot)
        finally:
            dmm_mod.fetch_xcity_plot = orig_xcity
            dmm_mod.fetch_jav321_plot = orig_j321

    def test_javdb_female_actor_filter(self):
        from bs4 import BeautifulSoup
        from javorganizer.scrapers.javdb import _parse_javdb_actors

        # 1. With a.actor-female present -> ignores actor-male and untyped links
        html_typed = """
        <span class="value">
          <a class="actor-female" href="/actors/1">涼森れむ♀</a>
          <a class="actor-male" href="/actors/2">小田切♂</a>
          <a href="/actors/3">清水健♂</a>
        </span>
        """
        v1 = BeautifulSoup(html_typed, "html.parser").select_one("span.value")
        a1 = _parse_javdb_actors(v1)
        self.assertEqual([a.name for a in a1], ["涼森れむ"])

        # 2. Fallback when no a.actor-female -> skips actor-male and sibling male glyph
        html_fallback = """
        <span class="value">
          <a href="/actors/1">楓カレン</a><strong class="symbol female">♀</strong>
          <a href="/actors/2">森山</a><strong class="symbol male">♂</strong>
          <a class="actor-male" href="/actors/3">森林原人</a>
        </span>
        """
        v2 = BeautifulSoup(html_fallback, "html.parser").select_one("span.value")
        a2 = _parse_javdb_actors(v2)
        self.assertEqual([a.name for a in a2], ["楓カレン"])

    def test_gfriends_space_and_bracket_alias_lookup(self):
        import json
        from javorganizer.scrapers.base import HttpClient
        from javorganizer.scrapers.gfriends import GfriendsResolver

        with tempfile.TemporaryDirectory() as td:
            cache_file = Path(td) / "gfriends_tree.json"
            cache_file.write_text(
                json.dumps(
                    {
                        "Content": {
                            "y-Prestige": {
                                "涼森れむ.jpg": "涼森れむ.jpg?t=1",
                                "三上悠亜.jpg": "三上悠亜.jpg?t=2",
                            }
                        }
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            gf = GfriendsResolver(Path(td), HttpClient(use_mp_proxy=False))
            self.assertIn("涼森れむ.jpg", gf.lookup("涼森 れむ"))
            self.assertIn("涼森れむ.jpg", gf.lookup("涼森玲夢（涼森 れむ / すずもりれむ）"))
            self.assertIn("三上悠亜.jpg", gf.lookup("鬼頭桃菜 (三上悠亚)"))

    def test_engine_actor_merge_filters_javdb_males_and_merges_aliases(self):
        import json
        from javorganizer.scrapers.engine import ScraperEngine

        with tempfile.TemporaryDirectory() as td:
            cache_file = Path(td) / "gfriends_tree.json"
            cache_file.write_text(
                json.dumps(
                    {
                        "Content": {
                            "y-Prestige": {
                                "涼森れむ.jpg": "涼森れむ.jpg?t=1",
                                "美ノ嶋めぐり.jpg": "美ノ嶋めぐり.jpg?t=2",
                            }
                        }
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            from types import SimpleNamespace
            eng = ScraperEngine(Path(td), use_mp_proxy=False)
            eng.client.get = lambda url, **kw: SimpleNamespace(status_code=200, url=url, content=b"x" * 30000)
            eng.client.get_soup = lambda *a, **kw: None
            results = {
                "dmm": JavMetadata(
                    number="ABW-339",
                    title="Test",
                    plot="已有完整日文简介" * 3,
                    cover_url="https://pics.dmm.co.jp/digital/video/118abw00339/118abw00339pl.jpg",
                    actors=[ActorInfo(name="涼森れむ")],
                    source="dmm",
                ),
                "javdb": JavMetadata(
                    number="ABW-339",
                    title="Test",
                    actors=[
                        ActorInfo(name="涼森 玲夢 (涼森れむ)"),  # bracket alias -> collapses cleanly
                        ActorInfo(name="しみけん"),               # male not in Gfriends -> filtered out
                        ActorInfo(name="美ノ嶋めぐり"),           # actress in Gfriends -> kept
                    ],
                    source="javdb",
                ),
            }
            merged = eng._aggregate("ABW-339", "censored", results)
            names = [a.name for a in merged.actors]
            self.assertEqual(names, ["涼森れむ", "美ノ嶋めぐり"])
            self.assertIn("涼森れむ.jpg", merged.actors[0].thumb)
            self.assertIn("美ノ嶋めぐり.jpg", merged.actors[1].thumb)

    def test_parser_chinese_brackets_and_amateur_prefix(self):
        p1 = parse_file("/最近接收/【DPMI-080】测试.mp4")
        self.assertIsNotNone(p1)
        self.assertEqual(p1.number, "DPMI-080")

        p2 = parse_file("/最近接收/（ABF-403）-LTX.mp4")
        self.assertIsNotNone(p2)
        self.assertEqual(p2.number, "ABF-403")
        self.assertTrue(p2.is_ltx)
        self.assertEqual(p2.output_stem, "ABF-403-LTX")

        p3 = parse_file("/最近接收/390JAC-095.mp4")
        self.assertIsNotNone(p3)
        self.assertEqual(p3.number, "390JAC-095")
        self.assertEqual(p3.category, "amateur")

    def test_dmm_placeholder_image_rejection_and_engine_fallback(self):
        import hashlib
        from types import SimpleNamespace
        from javorganizer.scrapers import dmm as dmm_mod
        from javorganizer.scrapers.engine import ScraperEngine

        real_bytes = b"x" * 30000
        placeholder_md5_bytes = b"bad_placeholder"
        orig_md5 = dmm_mod.hashlib.md5

        self.assertTrue(dmm_mod.is_placeholder_image_response(None))
        self.assertTrue(
            dmm_mod.is_placeholder_image_response(
                SimpleNamespace(status_code=200, url="https://pics.dmm.co.jp/mono/movie/now_printing.jpg", content=real_bytes)
            )
        )
        self.assertTrue(
            dmm_mod.is_placeholder_image_response(
                SimpleNamespace(status_code=200, url="https://pics.dmm.co.jp/mono/movie/noimage.jpg", content=real_bytes)
            )
        )
        self.assertTrue(
            dmm_mod.is_placeholder_image_response(
                SimpleNamespace(status_code=200, url="https://pics.dmm.co.jp/digital/video/abc00123/abc00123pl.jpg", content=b"tiny")
            )
        )
        self.assertFalse(
            dmm_mod.is_placeholder_image_response(
                SimpleNamespace(status_code=200, url="https://pics.dmm.co.jp/digital/video/abc00123/abc00123pl.jpg", content=real_bytes)
            )
        )

        # Engine skips DMM placeholder cover and picks avbase/javbus HD cover
        with tempfile.TemporaryDirectory() as td:
            eng = ScraperEngine(Path(td), use_mp_proxy=False)
            eng.client.get = lambda url: SimpleNamespace(
                status_code=200,
                url="https://pics.dmm.co.jp/mono/now_printing.jpg",
                content=real_bytes,
            )
            results = {
                "dmm": JavMetadata(
                    number="ABC-123",
                    title="Test",
                    plot="已有剧情" * 5,
                    cover_url="https://pics.dmm.co.jp/digital/video/abc00123/abc00123pl.jpg",
                    source="dmm",
                ),
                "avbase": JavMetadata(
                    number="ABC-123",
                    title="Test",
                    cover_url="https://image.mgstage.com/images/prestige/abc/123/pb_e_abc-123.jpg",
                    source="avbase",
                ),
            }
            merged = eng._aggregate("ABC-123", "censored", results)
            self.assertEqual(merged.cover_url, "https://image.mgstage.com/images/prestige/abc/123/pb_e_abc-123.jpg")

    def test_avbase_next_data_and_search_fallback(self):
        import json
        from bs4 import BeautifulSoup
        from javorganizer.scrapers import avbase as avbase_mod

        next_data = {
            "props": {
                "pageProps": {
                    "work": {
                        "title": "ABF-399 テスト作品",
                        "min_date": "2026-09-01T00:00:00.000Z",
                        "casts": [{"actor": {"name": "涼森れむ"}}],
                        "genres": [{"name": "単体作品"}],
                        "products": [
                            {
                                "source": "fanza",
                                "image_url": "https://pics.dmm.co.jp/digital/video/abf399/abf399pl.jpg",
                                "maker": {"name": "プレステージ"},
                                "iteminfo": {"director": "監督太郎", "volume": "120分"},
                            },
                            {
                                "source": "mgstage",
                                "image_url": "https://image.mgstage.com/images/prestige/abf/399/pb_e_abf-399.jpg",
                                "date": "2026/09/01",
                                "iteminfo": {"description": "MGStage 完整日文剧情描述，长度足够通过验证。"},
                                "sample_image_urls": [{"l": "https://image.mgstage.com/cap1.jpg"}],
                            },
                        ],
                    }
                }
            }
        }
        detail_html = f'<html><head><script id="__NEXT_DATA__" type="application/json">{json.dumps(next_data, ensure_ascii=False)}</script></head><body><h1>ABF-399 テスト作品</h1></body></html>'
        search_html = '<html><body><a href="/works/prestige:ABF-399">ABF-399</a></body></html>'

        class FakeClient:
            def get_soup(self, url):
                if url == "https://www.avbase.net/works/ABF-399":
                    return BeautifulSoup("<html><body><h1>404 Not Found</h1></body></html>", "html.parser")
                if "/works?q=ABF-399" in url:
                    return BeautifulSoup(search_html, "html.parser")
                if url == "https://www.avbase.net/works/prestige:ABF-399":
                    return BeautifulSoup(detail_html, "html.parser")
                return None

        meta = avbase_mod.scrape(FakeClient(), "ABF-399")
        self.assertIsNotNone(meta)
        self.assertEqual(meta.cover_url, "https://image.mgstage.com/images/prestige/abf/399/pb_e_abf-399.jpg")
        self.assertIn("MGStage 完整日文剧情描述", meta.plot)
        self.assertEqual(meta.director, "監督太郎")
        self.assertEqual(meta.runtime, 120)
        self.assertEqual(meta.studio, "プレステージ")
        self.assertEqual(meta.release_date, "2026-09-01")
        self.assertEqual([a.name for a in meta.actors], ["涼森れむ"])

    def test_gemini_safety_config_and_structured_translate_fallback(self):
        cfg = Translator._build_gemini_config()
        if cfg is not None:
            self.assertEqual(len(cfg.safety_settings), 4)
            for s in cfg.safety_settings:
                self.assertIn(str(s.threshold).upper().split(".")[-1], ("OFF", "BLOCK_NONE"))

        tr = Translator(provider="gemini", api_key="dummy", plot_translate_mode="follow_ai")
        tr._translate_gemini = lambda prompt: ""
        tr._translate_google = lambda text: "谷歌兜底译文:" + text
        t_zh, p_zh, used_ai = tr.translate_title_and_plot("日本語タイトル", "日本語あらすじ", fallback_google_on_block=True)
        self.assertFalse(used_ai)
        self.assertIn("谷歌兜底译文", t_zh)
        self.assertIn("谷歌兜底译文", p_zh)

    def test_v130_ui_form_and_page_render(self):
        from javorganizer import JavOrganizer

        with tempfile.TemporaryDirectory() as td:
            plugin = object.__new__(JavOrganizer)
            plugin._config = {}
            plugin._data_dir = Path(td)
            plugin._history_db = Path(td) / "history.db"
            plugin._batch_retranslate_status = {"running": False}
            plugin._init_history_db()

            self.assertEqual(plugin.plugin_version, "1.4.3")
            self.assertEqual(
                plugin.plugin_icon,
                "https://raw.githubusercontent.com/distress1023/MoviePilot-Plugins/main/icons/javorganizer.png",
            )
            plugin._fetch_u115_dir_options = lambda: ["/MP下载/岛国动作片", "/最近接收"]
            plugin._fetch_qb_downloader_options = lambda: [{"title": "qB (默认)", "value": "qb"}]
            form, defaults = plugin.get_form()
            self.assertTrue(isinstance(form, list) and len(form) >= 1)
            form_json = repr(form)
            self.assertIn("cloud115_tab", form_json)
            self.assertIn("min_video_size_mb", form_json)
            self.assertIn("ed2k_tab", form_json)
            self.assertIn("qb_ed2k_enabled", form_json)
            self.assertIn("ed2k_run_once", form_json)
            self.assertIn("cloud115_clean_junk", form_json)
            self.assertIn("height: 580px", form_json)
            self.assertIn("插件与功能开关", form_json)
            self.assertIn("目录与代理设置", form_json)
            self.assertIn("'inset': True", form_json)
            self.assertIn("'transition': False", form_json)
            self.assertEqual(defaults.get("min_video_size_mb"), 100)
            self.assertEqual(defaults.get("qb_ed2k_enabled"), False)
            self.assertEqual(defaults.get("ed2k_run_once"), False)
            self.assertEqual(defaults.get("cloud115_clean_junk"), True)
            self.assertEqual(defaults.get("target_115_root"), "/MP下载/岛国动作片")
            self.assertIn("manual_rescrape_dir", defaults)
            self.assertIn("batch_retranslate_since", defaults)

            page = plugin.get_page()
            self.assertEqual(len(page), 3)
            page_json = repr(page)
            self.assertIn("ED2K 月度报表", page_json)
            self.assertIn("累计成功整理", page_json)
            self.assertIn("批量 AI 重译", page_json)

    def test_v143_all_switch_tiles_uniform_2col_equal_height(self):
        from javorganizer import JavOrganizer

        with tempfile.TemporaryDirectory() as td:
            plugin = object.__new__(JavOrganizer)
            plugin._config = {}
            plugin._data_dir = Path(td)
            plugin._history_db = Path(td) / "history.db"
            plugin._batch_retranslate_status = {"running": False}
            plugin._init_history_db()
            plugin._fetch_u115_dir_options = lambda: ["/MP下载/岛国动作片", "/最近接收"]
            plugin._fetch_qb_downloader_options = lambda: [{"title": "qB (默认)", "value": "qb"}]
            form_items, _ = plugin.get_form()

        def walk(node, parent_col=None, current_row=None):
            if isinstance(node, list):
                for child in node:
                    yield from walk(child, parent_col, current_row)
                return
            if not isinstance(node, dict):
                return
            comp = node.get("component")
            next_row = node if comp == "VRow" else current_row
            next_col = node if comp == "VCol" else parent_col
            if comp in ("VSwitch", "VTextField", "VSelect", "VCombobox", "VTextarea"):
                yield comp, node, next_col, next_row
            for key in ("content",):
                if key in node:
                    yield from walk(node[key], next_col, next_row)

        def find_tile_div(col_node):
            for child in col_node.get("content", []):
                if isinstance(child, dict) and child.get("component") == "div":
                    return child
            return None

        items = list(walk(form_items))
        switches = [x for x in items if x[0] == "VSwitch"]
        inputs = [x for x in items if x[0] != "VSwitch"]
        self.assertGreaterEqual(len(switches), 15)
        for _, switch_node, col_node, row_node in switches:
            self.assertIsNotNone(col_node, f"VSwitch missing enclosing VCol: {switch_node}")
            self.assertIsNotNone(row_node, f"VSwitch missing enclosing VRow: {switch_node}")
            col_props = col_node.get("props", {})
            row_props = row_node.get("props", {})
            self.assertEqual(col_props.get("md"), 6, f"Switch VCol must be md=6: {col_props}")
            self.assertIn("d-flex", col_props.get("class", ""), f"Switch VCol must include d-flex: {col_props}")
            self.assertEqual(row_props.get("align"), "stretch", f"Switch VRow must stretch: {row_props}")
            tile_div = find_tile_div(col_node)
            self.assertIsNotNone(tile_div, "Switch VCol must wrap a tile div")
            style = tile_div.get("props", {}).get("style", "")
            self.assertIn("height: 100%", style, f"Switch tile must have height: 100%: {style}")
            self.assertIn("width: 100%", style, f"Switch tile must have width: 100%: {style}")
        for comp, node, col_node, _ in inputs:
            col_props = (col_node or {}).get("props", {})
            self.assertNotIn(col_props.get("md"), (3, 4), f"Narrow md=3/4 input found: {comp} {node.get('props', {}).get('model')}")

    def test_unified_suffix_folder_and_post_sub_upgrade(self):
        p_abf = parse_file("/云下载/ABF-403-LTX.mp4")
        m_abf = JavMetadata(number="ABF-403", release_date="2026-11-26", actors=[ActorInfo(name="涼森れむ")])
        f1, file1, _ = build_target_paths(p_abf, meta=m_abf)
        self.assertEqual(f1, "/MP下载/岛国动作片/凉森玲梦/2026-11-26.ABF-403-LTX")
        self.assertEqual(file1, "/MP下载/岛国动作片/凉森玲梦/2026-11-26.ABF-403-LTX/ABF-403-LTX.mp4")
        self.assertEqual(p_abf.get_watermark_badges(True), ["LTX"])
        self.assertEqual(p_abf.get_watermark_badges(False), ["破解"])

        # Simulate auto-downloaded Chinese subtitle
        p_abf.has_chinese_sub = True
        f2, file2, _ = build_target_paths(p_abf, meta=m_abf)
        self.assertEqual(f2, "/MP下载/岛国动作片/凉森玲梦/2026-11-26.ABF-403-LTX-C")
        self.assertEqual(file2, "/MP下载/岛国动作片/凉森玲梦/2026-11-26.ABF-403-LTX-C/ABF-403-LTX-C.mp4")

        # 4K + cracked + C
        p_4k = parse_file("/云下载/SNOS-127-UC-4K.mp4")
        m_4k = JavMetadata(number="SNOS-127", release_date="2026-03-05", actors=[ActorInfo(name="涼森れむ")])
        f4k, file4k, _ = build_target_paths(p_4k, meta=m_4k)
        self.assertEqual(f4k, "/MP下载/岛国动作片/凉森玲梦/2026-03-05.SNOS-127-破解-C-4K")
        self.assertEqual(file4k, "/MP下载/岛国动作片/凉森玲梦/2026-03-05.SNOS-127-破解-C-4K/SNOS-127-破解-C-4K.mp4")

        # Multi-part CD1 stays only on filename
        p_cd = parse_file("/云下载/ABF-403-LTX-CD1.mp4")
        fcd, filecd, _ = build_target_paths(p_cd, meta=m_abf)
        self.assertEqual(fcd, "/MP下载/岛国动作片/凉森玲梦/2026-11-26.ABF-403-LTX")
        self.assertEqual(filecd, "/MP下载/岛国动作片/凉森玲梦/2026-11-26.ABF-403-LTX/ABF-403-LTX-CD1.mp4")

        # Plain release without suffix
        p_plain = parse_file("/云下载/PPR-004.mp4")
        m_plain = JavMetadata(number="PPR-004", release_date="2026-03-06", actors=[ActorInfo(name="涼森れむ")])
        fp, filep, _ = build_target_paths(p_plain, meta=m_plain)
        self.assertEqual(fp, "/MP下载/岛国动作片/凉森玲梦/2026-03-06.PPR-004")
        self.assertEqual(filep, "/MP下载/岛国动作片/凉森玲梦/2026-03-06.PPR-004/PPR-004.mp4")


@dataclass(frozen=True)
class StorageItem:
    storage: str
    path: str
    name: str
    fileid: str
    type: str = "file"
    size: int | None = None

    def model_copy(self, *, update):
        return replace(self, **update)


class TestReleaseRegressions(unittest.TestCase):
    def setUp(self):
        from javorganizer import JavOrganizer

        self.plugin = JavOrganizer()
        self.plugin._enabled = True

    def test_qb_cleanup_checks_file_list_and_saved_setting(self):
        plugin = self.plugin
        queue_row = {"id": 1, "number": "ABC-100", "source_path": "/downloads/bundle/ABC-100.mp4"}
        torrent = SimpleNamespace(progress=1, save_path="/downloads", content_path="/downloads/bundle", hash="test-hash")
        torrent_file = SimpleNamespace(name="bundle/ABC-100.mp4")
        plugin._mteam_store = Mock()
        plugin._mteam_store.list_due_cleanups.return_value = [queue_row]
        plugin._watch_local_dirs = lambda: ["/downloads"]
        qb = Mock()
        qb.get_torrents.return_value = ([torrent], None)
        plugin._get_qb_instance = lambda: qb

        self.assertEqual(plugin.run_qb_cleanup()["reason"], "auto_delete_disabled")
        plugin._mteam_store.list_due_cleanups.assert_not_called()
        plugin._config["qb_auto_delete_enabled"] = True

        for files, status in (
            ([torrent_file, SimpleNamespace(name="bundle/second.mp4")], "blocked_multi_file"),
            ([SimpleNamespace(name="bundle/second.mp4")], "blocked_file_mismatch"),
            (None, None),
        ):
            with self.subTest(files=files):
                qb.get_files.return_value = files
                plugin._mteam_store.mark_cleanup.reset_mock()
                self.assertEqual(plugin.run_qb_cleanup()["deleted"], 0)
                qb.delete_torrents.assert_not_called()
                if status:
                    plugin._mteam_store.mark_cleanup.assert_called_once_with(queue_row["id"], status)
                else:
                    plugin._mteam_store.mark_cleanup.assert_not_called()

        qb.get_files.return_value = [torrent_file]
        self.assertEqual(plugin.run_qb_cleanup()["deleted"], 1)
        qb.delete_torrents.assert_called_once_with(delete_file=True, ids=[torrent.hash])

    def test_115_replacement_upload_failure_preserves_old_file(self):
        folder = StorageItem("u115", "/collection", "collection", "1", "dir")
        old = StorageItem("u115", "/collection/item.nfo", "item.nfo", "2")
        sc = Mock()
        sc.list_files.return_value = [old]
        sc.upload_file.return_value = None

        with self.assertRaisesRegex(OSError, "115 上传失败"):
            self.plugin._replace_115_metadata(sc, folder, [Path(old.name)])
        self.assertTrue(sc.upload_file.call_args.args[2].endswith(".upload"))
        sc.rename_file.assert_not_called()
        sc.delete_file.assert_not_called()

    def test_115_replacement_rolls_back_a_failed_promotion(self):
        folder = StorageItem("115网盘Plus", "/collection", "collection", "1", "dir")
        old = StorageItem(folder.storage, "/collection/item.nfo", "item.nfo", "2")
        sc = Mock()
        sc.list_files.return_value = [old]
        sc.upload_file.side_effect = lambda parent, local, name: StorageItem(
            parent.storage, f"{parent.path}/{name}", name, "3"
        )
        sc.rename_file.side_effect = [True, False, True]

        with self.assertRaisesRegex(OSError, "115 新文件更名失败"):
            self.plugin._replace_115_metadata(sc, folder, [Path(old.name)])
        backup_name = sc.rename_file.call_args_list[0].args[1]
        restored, final_name = sc.rename_file.call_args.args
        self.assertEqual((restored.fileid, restored.name, final_name), (old.fileid, backup_name, old.name))
        sc.delete_file.assert_not_called()

    def test_115_replacement_verifies_new_file_before_deleting_backup(self):
        folder = StorageItem("u115", "/collection", "collection", "1", "dir")
        old = StorageItem("u115", "/collection/item.nfo", "item.nfo", "2")
        sc = Mock()
        sc.list_files.return_value = [old]
        sc.rename_file.return_value = True
        sc.upload_file.side_effect = lambda parent, local, name: StorageItem(
            parent.storage, f"{parent.path}/{name}", name, "3"
        )
        sc.get_item.return_value = old

        with self.assertRaisesRegex(OSError, "无法确认 115 新文件已生效"):
            self.plugin._replace_115_metadata(sc, folder, [Path(old.name)])
        sc.delete_file.assert_not_called()

        sc.get_item.return_value = replace(old, fileid="3")
        self.plugin._replace_115_metadata(sc, folder, [Path(old.name)])
        (backup,) = sc.delete_file.call_args.args
        self.assertEqual(backup.fileid, old.fileid)
        self.assertTrue(backup.path.endswith(".backup"))

    def test_batch_115_failure_does_not_checkpoint_or_skip_other_items(self):
        plugin = self.plugin
        sc = Mock()
        sc.get_item.side_effect = lambda query: StorageItem(
            query.storage, query.path.rstrip("/"), PurePosixPath(query.path).name, "1", "dir"
        )
        sc.list_files.return_value = []
        sc.upload_file.side_effect = lambda folder, local, name: (
            StorageItem(folder.storage, f"{folder.path}/{name}", name, "2")
            if folder.path == "/collection/good" else None
        )
        plugin._storage_name = Mock(return_value="115网盘Plus")
        plugin._sync_emby_item_metadata = Mock()
        plugin._scraper = Mock()
        plugin._scraper.get_cached.side_effect = lambda number: JavMetadata(number=number, title="title", plot="plot", source="fixture")
        plugin._translator = SimpleNamespace(
            provider="gemini", api_key="fixture", plot_translate_mode="follow_ai",
            translate_title_and_plot=lambda *args, **kwargs: ("新标题", "新简介", True),
        )

        with tempfile.TemporaryDirectory() as tmp:
            plugin._data_dir = Path(tmp)
            plugin._history_db = plugin._data_dir / "history.db"
            plugin._init_history_db()
            plugin._add_history("fixture", "ABC-100", "title", "/source/good.mp4", "/collection/good/ABC-100.mp4", [], "", "成功")
            plugin._add_history("fixture", "ABC-101", "title", "/source/bad.mp4", "/collection/bad/ABC-101.mp4", [], "", "成功")
            with patch("javorganizer.StorageChain", return_value=sc), patch("javorganizer.time.sleep"):
                result = plugin.run_batch_retranslate(since="2000-01-01")
            checkpoint = json.loads((plugin._data_dir / "retranslate_done.json").read_text(encoding="utf-8"))

        self.assertFalse(result["success"])
        self.assertEqual((result["done"], result["failed"]), (1, 1))
        self.assertEqual(checkpoint["done"], ["ABC-100"])
        emby_item, _ = plugin._sync_emby_item_metadata.call_args.args
        self.assertEqual(emby_item.storage, "115网盘Plus")
        self.assertEqual(emby_item.path, "/collection/good/ABC-100.mp4")

    def test_ai_credentials_use_the_selected_provider(self):
        client = Mock()
        client.chat.completions.create.return_value = SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content='{"title": "译文"}'))]
        )
        factory = Mock(return_value=client)
        with patch.dict(sys.modules, {"openai": SimpleNamespace(OpenAI=factory)}):
            for provider, url, expected in (
                ("openai", "", None),
                ("openai", "https://custom.example/v1", "https://custom.example/v1"),
                ("openai_official", "https://custom.example/v1", "https://api.openai.com/v1"),
                ("deepseek", "", "https://api.deepseek.com"),
            ):
                with self.subTest(provider=provider, url=url):
                    factory.reset_mock()
                    translator = Translator(provider=provider, api_key="fixture", model="fixture", base_url=url, use_mp_proxy=False)
                    result = translator.translate_title_and_plot("title")
                    if expected is None:
                        factory.assert_not_called()
                        self.assertEqual(translator.last_ai_error, "missing_base_url")
                        self.assertEqual(result, ("", "", False))
                    else:
                        factory.assert_called_once_with(api_key="fixture", base_url=expected, http_client=None)
                        self.assertEqual(result, ("译文", "", True))


class TestV132Regressions(unittest.TestCase):
    def test_bluray_and_numbered_parts_keep_distinct_target_files(self):
        self.assertEqual(parse_file("STARBD-409.BDRip.LTX.mp4").output_stem, "STARBD-409-LTX")
        self.assertEqual(parse_file("IPX-540.BluRay.mp4").number, "IPX-540")
        self.assertEqual(parse_file("FC2-PPV-1234567.BDRip.mp4").number, "FC2-PPV-1234567")
        self.assertIsNone(parse_file("Ordinary.Movie-2024.BluRay.1080p.mkv"))
        self.assertIsNone(parse_file("ABC-100.S01E01.BluRay.mkv"))

        first = parse_file("ABC-100_1_8K.mp4")
        second = parse_file("ABC-100_2_8K.mp4")
        self.assertEqual((first.output_stem, second.output_stem), ("ABC-100-8K-CD1", "ABC-100-8K-CD2"))
        self.assertEqual(first.folder_stem, second.folder_stem)
        self.assertEqual(parse_file("/ABC-100-CD1/ABC-100_2_2160p.mp4").part_suffix, "-CD2")
        self.assertEqual(parse_file("ABC-100CD3.mp4").part_suffix, "-CD3")
        self.assertEqual(parse_file("ABC-100_2024.mp4").part_suffix, "")

    def test_115_cleanup_requires_a_confirmed_empty_non_root_directory(self):
        from javorganizer import JavOrganizer

        sc = Mock()
        operator = Mock()
        folder = StorageItem("115网盘Plus", "/watch/source", "source", "one", "dir")
        child = StorageItem(folder.storage, f"{folder.path}/keep.txt", "keep.txt", "two")
        for invalid in (None, False):
            with self.subTest(invalid=invalid):
                sc.list_files.return_value = invalid
                with self.assertRaisesRegex(OSError, "无法确认 115 目录为空"):
                    JavOrganizer._delete_empty_115_folder(sc, operator, folder)
        operator.delete.assert_not_called()

        sc.list_files.return_value = [child]
        self.assertEqual(JavOrganizer._delete_empty_115_folder(sc, operator, folder), [child])
        operator.delete.assert_not_called()
        sc.list_files.return_value = []
        with self.assertRaises(OSError):
            JavOrganizer._delete_empty_115_folder(sc, operator, replace(folder, path="/./"))
        operator.delete.assert_not_called()
        self.assertEqual(JavOrganizer._delete_empty_115_folder(sc, operator, folder), [])
        operator.delete.assert_called_once_with(folder)

    def test_manual_move_reports_unknown_remainder_without_deleting(self):
        from javorganizer import JavOrganizer

        plugin = JavOrganizer()
        sc = Mock()
        operator = Mock()
        folder = StorageItem("u115", "/source", "source", "one", "dir")
        video = StorageItem(folder.storage, "/source/ABC-100.mp4", "ABC-100.mp4", "video")
        dest = StorageItem(folder.storage, "/destination", "destination", "two", "dir")
        sc.get_item.return_value = folder
        sc.list_files.side_effect = [[video], None]
        operator.move.return_value = True
        with patch("javorganizer.StorageChain", return_value=sc), \
             patch("javorganizer.Cloud115Watcher.get_u115_oper", return_value=operator), \
             patch("javorganizer.Cloud115Watcher.ensure_u115_folder", return_value=dest):
            result = plugin.api_move_115(folder.path, dest.path)
        self.assertEqual((result["success"], result["moved"], result["remaining"]), (False, [video.name], None))
        operator.delete.assert_not_called()

    def test_cloud_watch_keeps_source_when_followup_listing_fails(self):
        from javorganizer import JavOrganizer

        plugin = JavOrganizer()
        plugin._enabled = True
        plugin._watcher = Mock()
        folder = StorageItem("u115", "/watch/source", "source", "one", "dir")
        video = StorageItem(folder.storage, f"{folder.path}/ABC-100.mp4", "ABC-100.mp4", "video")
        dest = StorageItem(folder.storage, "/library/destination", "destination", "two", "dir")
        plugin._watcher.scan_watch_dirs.return_value = [(video, [], folder)]
        plugin._watcher.pending_moves.return_value = []
        plugin._scrape_and_translate = Mock(return_value=JavMetadata(number="ABC-100", title="Example", source="fixture"))
        plugin._post_process_item = Mock(return_value=f"{dest.path}/{video.name}")
        sc = Mock()
        sc.list_files.side_effect = lambda directory, **kwargs: [] if directory == dest else None
        sc.get_item.side_effect = lambda query: replace(video, path=query.path, name=PurePosixPath(query.path).name)
        operator = Mock()
        operator.move.return_value = True
        with patch("javorganizer.StorageChain", return_value=sc), \
             patch("javorganizer.Cloud115Watcher.get_u115_oper", return_value=operator), \
             patch("javorganizer.Cloud115Watcher.ensure_u115_folder", return_value=dest):
            result = plugin.run_cloud115_watch()
        self.assertEqual(result["processed"], 1)
        operator.delete.assert_not_called()

    def test_ai_refusal_uses_existing_fallback_and_clears_cached_refusal(self):
        from javorganizer import JavOrganizer
        from javorganizer.translator import is_ai_refusal

        self.assertFalse(is_ai_refusal("A report on safety policy"))
        self.assertTrue(is_ai_refusal("抱歉，我无法翻译这段内容。"))
        client = Mock()
        client.chat.completions.create.side_effect = [
            SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="I cannot translate this."))]),
            SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content='{"title":"译名","plot":"抱歉，我无法提供译文。"}'))]),
            SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="", refusal="policy"))]),
        ]
        translator = Translator(provider="openai_official", api_key="fixture", model="fixture", use_mp_proxy=False)
        with patch.dict(sys.modules, {"openai": SimpleNamespace(OpenAI=Mock(return_value=client))}), \
             patch.object(translator, "_translate_google", return_value="备用译文"):
            self.assertEqual(translator.translate_text("Sample"), "备用译文")
            self.assertEqual(translator.last_ai_error, "safety_refusal")
            self.assertEqual(translator.translate_title_and_plot("Sample", "Summary", True), ("译名", "备用译文", True))

        plugin = JavOrganizer()
        cached = JavMetadata(number="ABC-100", title="Sample", title_zh="抱歉，我无法提供译文。")
        plugin._scraper = Mock()
        plugin._scraper.scrape.return_value = cached
        plugin._translator = Translator(provider="off", use_mp_proxy=False)
        self.assertEqual(plugin._scrape_and_translate(parse_file("ABC-100.mp4")).display_title, "Sample")
        plugin._scraper.save_cache.assert_called_once_with(cached)

    def test_amateur_lookup_preserves_number_with_catalog_fallbacks(self):
        from bs4 import BeautifulSoup
        from javorganizer.scrapers import avbase, mgstage

        work = {"props": {"pageProps": {"work": {"title": "259LUXU-593 Sample Title"}}}}
        html = {
            "https://www.avbase.net/works?q=LUXU-593": '<a href="/works/mgstage:259LUXU-593">Sample</a>',
            "https://www.avbase.net/works/mgstage:259LUXU-593": f'<script id="__NEXT_DATA__">{json.dumps(work)}</script>',
            "https://www.mgstage.com/product/product_detail/259LUXU-593/": '<h1 class="tag">Sample Title</h1>',
        }
        client = Mock()
        client.get_soup.side_effect = lambda url, **kwargs: BeautifulSoup(html[url], "html.parser") if url in html else None
        for scraper in (avbase, mgstage):
            with self.subTest(scraper=scraper.__name__):
                result = scraper.scrape(client, "LUXU-0593")
                self.assertIsNotNone(result)
                self.assertEqual((result.number, result.title), ("LUXU-0593", "Sample Title"))

    def test_wide_portrait_is_center_cropped_before_watermark_rendering(self):
        from PIL import Image
        from javorganizer.artwork import generate_artwork_files

        cover = Image.new("RGB", (900, 506), "black")
        poster = Image.new("RGB", (631, 758), "white")
        with tempfile.TemporaryDirectory() as tmp, \
             patch("javorganizer.artwork.download_image", side_effect=[cover, poster]), \
             patch("javorganizer.artwork.apply_watermarks", side_effect=lambda img, *args, **kwargs: img) as watermark:
            paths = generate_artwork_files(Path(tmp), "ABC-100", "cover", "poster", ["LTX"], watermark_thumb=False)
            with Image.open(paths["poster"]) as rendered:
                self.assertEqual(rendered.size, (505, 758))
            self.assertEqual(watermark.call_args.args[0].size, (505, 758))


class TestV133Regressions(unittest.TestCase):
    def test_cloud_subtitles_keep_part_language_and_ambiguous_tracks(self):
        from javorganizer import JavOrganizer
        from javorganizer.cloud115 import match_cloud_subtitles, split_cloud_subtitle

        names = ["ABC-100-CD1.mp4", "ABC-100-CD2.mp4", "ABC-100-CD1.en.srt", "ABC-100-CD2.zh_CN.forced.srt",
                 "ABC-100.srt", "ABC-101.chs.srt"]
        items = [StorageItem("u115", f"/watch/{name}", name, str(index)) for index, name in enumerate(names)]
        matched = match_cloud_subtitles(items)
        self.assertEqual(matched, {items[0].path: [items[2]], items[1].path: [items[3]]})
        self.assertEqual(split_cloud_subtitle(items[2].name), ("ABC-100-CD1", ".en.srt", False))
        self.assertEqual(split_cloud_subtitle(items[3].name), ("ABC-100-CD2", ".zh-cn.forced.srt", True))

        plugin = JavOrganizer()
        sc = Mock()
        cloud = Mock()
        target = StorageItem("u115", "/library/ABC-100-CD1.mp4", "ABC-100-CD1.mp4", "video")
        folder = StorageItem("u115", "/library", "library", "folder", "dir")
        sc.list_files.return_value = []
        sc.get_item.side_effect = lambda query: replace(items[2], path=query.path, name=PurePosixPath(query.path).name)
        self.assertEqual(len(plugin._transfer_cloud_subtitles(sc, cloud, [items[2]], target, folder, "move")), 1)
        cloud.move.assert_called_once_with(items[2], Path(folder.path), "ABC-100-CD1.en.srt")
        cloud.reset_mock()
        occupied = replace(items[2], path=f"/library/{items[2].name}", fileid="other")
        sc.list_files.return_value = [occupied]
        self.assertEqual(plugin._transfer_cloud_subtitles(sc, cloud, [items[2]], target, folder, "move"), [])
        cloud.move.assert_not_called()

    def test_no_metadata_is_retried_without_unlocking_successful_copies(self):
        from javorganizer.cloud115 import Cloud115Watcher, NO_METADATA_RETRY_SECONDS

        with tempfile.TemporaryDirectory() as tmp, patch("javorganizer.cloud115.time.time") as clock:
            watcher = Cloud115Watcher(Path(tmp) / "watch.db")
            clock.return_value = 1000
            watcher.mark_processed("u115:miss", "/watch/miss.mp4", "", "skipped_no_meta")
            watcher.mark_processed("u115:done", "/watch/done.mp4", "/library/done.mp4", "done")
            self.assertTrue(watcher.should_skip_processed("u115:miss", "/watch/miss.mp4"))
            self.assertFalse(watcher.should_skip_processed("u115:miss", "/watch/miss.mp4", retry_no_meta=True))
            self.assertTrue(watcher.should_skip_processed("u115:done", "/watch/done.mp4", "copy", retry_no_meta=True))
            clock.return_value += NO_METADATA_RETRY_SECONDS
            self.assertFalse(watcher.should_skip_processed("u115:miss", "/watch/miss.mp4"))

    def test_manual_115_scan_bypasses_event_cache(self):
        from javorganizer import JavOrganizer

        plugin = JavOrganizer()
        plugin._enabled = True
        plugin._config = {"cloud115_cookie": "fixture"}
        plugin._watcher = Mock()
        plugin._watcher.poll_life_events.return_value = []
        plugin._watcher.has_life_baseline.return_value = True
        plugin._watcher.pending_moves.return_value = []
        plugin._watcher.scan_watch_dirs.return_value = []
        with patch("javorganizer.time.time", return_value=100), \
             patch("javorganizer.Cloud115Watcher.get_u115_oper", return_value=Mock()):
            self.assertEqual(plugin.run_cloud115_watch()["reason"], "no_life_events")
            plugin._watcher.poll_life_events.reset_mock()
            self.assertTrue(plugin.api_scan_115(retry_no_meta=True)["success"])
        plugin._watcher.poll_life_events.assert_not_called()
        self.assertTrue(plugin._watcher.scan_watch_dirs.call_args.kwargs["retry_no_meta"])

    def test_partial_move_persists_then_confirms_the_same_115_id(self):
        from javorganizer import JavOrganizer
        from javorganizer.cloud115 import Cloud115Watcher

        plugin = JavOrganizer()
        plugin._enabled = True
        plugin._config = {"cloud115_watch_dirs": "/watch", "cloud115_clean_empty": False}
        plugin._scrape_and_translate = Mock(return_value=JavMetadata(number="ABC-100", title="Example", source="fixture"))
        plugin._post_process_item = Mock(side_effect=lambda **kw: kw["target_item"].path)
        parent = StorageItem("u115", "/watch", "watch", "root", "dir")
        source = StorageItem("u115", "/watch/ABC-100_2.mp4", "ABC-100_2.mp4", "source-id")
        files = {parent.path: parent, source.path: source}
        sc = Mock()
        sc.get_item.side_effect = lambda query: files.get(str(PurePosixPath(query.path)))
        sc.list_files.side_effect = lambda folder, **kw: [obj for obj in files.values() if str(PurePosixPath(obj.path).parent) == folder.path]
        cloud = Mock()

        def ensure_folder(sc, path, **kwargs):
            return files.setdefault(path, StorageItem("u115", path, PurePosixPath(path).name, "target-folder", "dir"))

        def partial_move(video, folder, _):
            folder = PurePosixPath(folder.as_posix())
            moved_path = str(folder / video.name)
            files[moved_path] = replace(files.pop(video.path), path=moved_path)
            return False

        def rename(video, name):
            renamed_path = str(PurePosixPath(video.path).parent / name)
            files[renamed_path] = replace(files.pop(video.path), path=renamed_path, name=name)
            return True

        cloud.move.side_effect = partial_move
        cloud.rename.side_effect = rename
        with tempfile.TemporaryDirectory() as tmp, \
             patch("javorganizer.StorageChain", return_value=sc), \
             patch("javorganizer.Cloud115Watcher.get_u115_oper", return_value=cloud), \
             patch("javorganizer.Cloud115Watcher.ensure_u115_folder", side_effect=ensure_folder):
            db_path = Path(tmp) / "watch.db"
            plugin._watcher = Cloud115Watcher(db_path)
            first = plugin.run_cloud115_watch()
            self.assertEqual(first["processed"], 0)
            self.assertEqual(len(first["pending_moves"]), 1)
            desired = first["pending_moves"][0]["target"]
            files[desired] = replace(source, path=desired, name=PurePosixPath(desired).name, fileid="other-id")
            plugin._watcher = Cloud115Watcher(db_path)
            self.assertEqual(len(plugin.run_cloud115_watch()["pending_moves"]), 1)
            cloud.rename.assert_not_called()
            files.pop(desired)
            result = plugin.run_cloud115_watch()
            self.assertEqual((result["processed"], result["pending_moves"]), (1, []))
            self.assertEqual(plugin._watcher.get_processed_record("u115:source-id")[2], "done")
        self.assertEqual(files[desired].fileid, source.fileid)
        self.assertFalse(plugin._post_process_item.call_args.kwargs["allow_cloud_relocation"])
        cloud.move.assert_called_once()
        cloud.rename.assert_called_once()

    def test_mteam_limit_persists_cursor_and_blocks_requests_until_due(self):
        from javorganizer import JavOrganizer
        from javorganizer.mteam import MTeamRateLimited, MTeamStore

        plugin = JavOrganizer()
        plugin._enabled = True
        plugin._config = {"mteam_max_pages": 3, "mteam_min_free_gb": 0}
        plugin._get_qb_instance = Mock(return_value=SimpleNamespace(get_torrents=lambda: ([], None)))
        plugin._get_mteam_site_config = Mock(return_value=("fixture", "site.example", False))
        plugin._done_numbers_from_history = Mock(return_value=set())
        with tempfile.TemporaryDirectory() as tmp, \
             patch("javorganizer.MTeamClient.search_adult", side_effect=[([{}], 3), MTeamRateLimited("60"), ([{}], 2)]) as search, \
             patch("javorganizer.shutil.disk_usage", return_value=SimpleNamespace(free=1 << 40)), \
             patch("javorganizer.time.sleep"), patch("javorganizer.time.time") as clock:
            db_path = Path(tmp) / "mteam.db"
            plugin._mteam_store = MTeamStore(db_path)
            clock.return_value = 1000
            limited = plugin.run_mteam_batch()
            self.assertEqual((limited["next_page"], limited["rate_limited"], limited["retry_at"]), (2, True, 1060))
            plugin._mteam_store = MTeamStore(db_path)
            self.assertTrue(plugin.run_mteam_batch(dry_run=True)["skipped"])
            self.assertEqual(search.call_count, 2)
            clock.return_value = 1061
            resumed = plugin.run_mteam_batch()
        self.assertEqual([call.kwargs["page_number"] for call in search.call_args_list], [1, 2, 2])
        self.assertEqual(resumed["next_page"], 1)

    def test_mteam_rate_limit_stops_search_host_fallback(self):
        from javorganizer.mteam import MTeamClient, MTeamRateLimited

        response = SimpleNamespace(status_code=200, headers={"Retry-After": "90"}, json=lambda: {"code": 4})
        with patch("javorganizer.mteam.requests.post", return_value=response) as post:
            with self.assertRaises(MTeamRateLimited) as caught:
                MTeamClient.search_adult("fixture", domain="mirror.example")
        self.assertEqual(caught.exception.retry_seconds, 90)
        post.assert_called_once()

    def test_jav321_cover_accepts_matching_official_image_only(self):
        from bs4 import BeautifulSoup
        from javorganizer.scrapers.dmm import fetch_jav321_cover

        correct = "https://pics.dmm.co.jp/digital/video/abc00100/abc00100pl.jpg"
        html = f'''<div class="panel panel-info">
        <img class="img-responsive" src="https://other.example/abc00100pl.jpg">
        <img class="img-responsive" src="https://pics.dmm.co.jp/abc00101pl.jpg">
        <img class="img-responsive" src="{correct}"></div>'''
        client = Mock()
        client.get_soup.return_value = BeautifulSoup(html, "html.parser")
        client.get.return_value = SimpleNamespace(status_code=200, content=b"x" * 26000, url=correct)
        self.assertEqual(fetch_jav321_cover(client, "ABC-100"), correct)
        client.get.assert_called_once_with(correct, allow_redirects=False)

    def test_naming_preview_uses_transfer_routing_without_scraping(self):
        from javorganizer import JavOrganizer

        plugin = JavOrganizer()
        plugin._scraper = Mock()
        rules = "chinese => /custom/chinese"
        result = plugin.api_preview_naming("ABC-100-C-CD2.mp4", routing_rules=rules, preserve_suffix=False)
        parsed = parse_file("ABC-100-C-CD2.mp4")
        folder, video, _ = build_target_paths(parsed, raw_rules=rules, preserve_suffix=False)
        self.assertEqual(result["video"], video)
        self.assertEqual(result["nfo"], f"{folder}/ABC-100-CD2.nfo")
        self.assertFalse(plugin.api_preview_naming("ordinary.srt")["success"])
        plugin._scraper.scrape.assert_not_called()


class TestV140Ed2kAndFixes(unittest.TestCase):
    def test_ed2k_md4_hash_and_pure_fallback(self):
        from javorganizer.ed2k import PART_SIZE, _PureMD4, ed2k_link

        self.assertEqual(_PureMD4(b"").hexdigest(), "31d6cfe0d16ae931b73c59d7e0c089c0")
        self.assertEqual(_PureMD4(b"abc").hexdigest(), "a448017aaf21d8525fc10ae87aa6729d")
        self.assertEqual(
            _PureMD4(b"abcdefghijklmnopqrstuvwxyz").hexdigest(),
            "d79e1c308aa5bbcdeea8ed63df412da9",
        )

        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / "ABC-123.mp4"
            payload = b"hello-ed2k-video"
            f.write_bytes(payload)
            dig, link = ed2k_link(f, "ABC-123.mp4", len(payload))
            self.assertEqual(dig, _PureMD4(payload).hexdigest().upper())
            self.assertEqual(link, f"ed2k://|file|ABC-123.mp4|{len(payload)}|{dig}|/")

            big = Path(td) / "BOUNDARY.mp4"
            chunk = b"A" * PART_SIZE
            big.write_bytes(chunk)
            dig_b, link_b = ed2k_link(big, "BOUNDARY.mp4", PART_SIZE)
            expected_comb = _PureMD4(_PureMD4(chunk).digest() + _PureMD4(b"").digest()).hexdigest().upper()
            self.assertEqual(dig_b, expected_comb)
            self.assertTrue(link_b.endswith(f"|{PART_SIZE}|{expected_comb}|/"))

    def test_ed2k_library_collect_can_clean_and_xlsx_export(self):
        import zipfile
        from javorganizer.ed2k import Ed2kLibrary

        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "watch"
            root.mkdir()
            vid = root / "SONE-222-C.mp4"
            content = b"video-data-" * 1024
            vid.write_bytes(content)

            lib = Ed2kLibrary(Path(td) / "ed2k.db", min_video_size_mb=0)
            lib.enqueue("2026-12", "SONE-222", source=str(vid.resolve()), downloader="qb1", torrent_hash="h1")

            class _Torrent:
                hash = "h1"
                progress = 1.0
                amount_left = 0
                save_path = str(root)
                content_path = str(vid)
                name = vid.name

            class _Entry:
                def __init__(self, name, size):
                    self.name = name
                    self.size = size
                    self.progress = 1.0

            class _FakeQB:
                @staticmethod
                def get_completed_torrents():
                    return [_Torrent()]

                @staticmethod
                def get_files(thash):
                    return [_Entry(vid.name, len(content))]

            qb = _FakeQB()
            self.assertFalse(lib.can_clean("qb1", qb, _Torrent(), vid.resolve(), (root.resolve(),)))

            added, errors = lib.collect_organized([("qb1", qb)], (root.resolve(),), force=True)
            self.assertEqual(errors, [])
            self.assertEqual(added, 1)
            self.assertTrue(lib.can_clean("qb1", qb, _Torrent(), vid.resolve(), (root.resolve(),)))
            self.assertEqual(lib.report_months(), ["2026-12"])

            xlsx_bytes = lib.export_xlsx("2026-12")
            self.assertTrue(xlsx_bytes.startswith(b"PK\x03\x04"))
            saved_xlsx = Path(td) / "ed2k" / "javorganizer-ed2k-2026-12.xlsx"
            self.assertTrue(saved_xlsx.is_file())
            with zipfile.ZipFile(saved_xlsx, "r") as zf:
                sheet_xml = zf.read("xl/worksheets/sheet1.xml").decode("utf-8")
            self.assertIn("番号", sheet_xml)
            self.assertIn("ED2K", sheet_xml)
            self.assertIn("SONE-222", sheet_xml)
            self.assertIn("ed2k://|file|SONE-222-C.mp4|", sheet_xml)

    def test_ed2k_page_card_and_hmac_download_signature(self):
        import time
        from urllib.parse import parse_qs, urlparse
        from javorganizer import JavOrganizer

        with tempfile.TemporaryDirectory() as td:
            plugin = JavOrganizer()
            plugin._config = {"qb_ed2k_enabled": True}
            plugin._data_dir = Path(td)
            plugin._history_db = Path(td) / "history.db"
            plugin._init_history_db()

            import re as _re
            card = plugin._ed2k_page_card()
            m_href = _re.search(r"/api/v1/plugin/[^'\"]+/ed2k_page_download\.xlsx\?[^'\"]+", repr(card))
            self.assertIsNotNone(m_href)
            qs = parse_qs(urlparse(m_href.group(0)).query)
            month = qs["month"][0]
            expires = int(qs["expires"][0])
            sig = qs["signature"][0]

            resp_ok = plugin.api_ed2k_page_download(month=month, expires=expires, signature=sig)
            self.assertEqual(resp_ok.status_code, 200)
            self.assertTrue(resp_ok.body.startswith(b"PK\x03\x04"))
            self.assertEqual(plugin.api_ed2k_page_download(month=month, expires=expires, signature="0" * 64).status_code, 403)
            self.assertEqual(plugin.api_ed2k_page_download(month=month, expires=int(time.time()) - 10, signature=sig).status_code, 403)

    def test_qb_cleanup_waits_for_ed2k_when_enabled(self):
        from javorganizer import JavOrganizer
        from javorganizer.ed2k import Ed2kLibrary

        with tempfile.TemporaryDirectory() as td:
            watch = Path(td) / "downloads"
            bundle = watch / "bundle"
            bundle.mkdir(parents=True)
            vid = bundle / "ABC-100.mp4"
            payload = b"test-video-bytes"
            vid.write_bytes(payload)

            plugin = JavOrganizer()
            plugin._enabled = True
            plugin._config = {"qb_auto_delete_enabled": True}
            plugin._watch_local_dirs = lambda: [str(watch)]
            plugin._mteam_store = Mock()
            plugin._mteam_store.list_due_cleanups.return_value = [{"id": 1, "number": "ABC-100", "source_path": str(vid.resolve())}]
            torrent = SimpleNamespace(progress=1, save_path=str(watch), content_path=str(bundle), hash="h123")
            entry = SimpleNamespace(name="bundle/ABC-100.mp4", size=len(payload), progress=1.0)
            qb = Mock()
            qb.get_torrents.return_value = ([torrent], None)
            qb.get_completed_torrents.return_value = [torrent]
            qb.get_files.return_value = [entry]
            plugin._get_qb_instance = lambda: qb

            lib = Ed2kLibrary(Path(td) / "ed2k.db", min_video_size_mb=0)
            plugin._ed2k = lib

            # Before ED2K collected, delete_torrents must NOT be called
            self.assertEqual(plugin.run_qb_cleanup()["deleted"], 0)
            qb.delete_torrents.assert_not_called()

            # Collect ED2K then cleanup proceeds
            lib.enqueue("2026-12", "ABC-100", source=str(vid.resolve()), downloader="qb", torrent_hash="h123")
            added, errs = lib.collect_organized([("qb", qb)], (watch.resolve(),), force=True)
            self.assertEqual((added, errs), (1, []))
            self.assertEqual(plugin.run_qb_cleanup()["deleted"], 1)
            qb.delete_torrents.assert_called_once_with(delete_file=True, ids=["h123"])

    def test_engine_dmm_amateur_thumb_and_cleanable_subfolder_protects_small_videos(self):
        from javorganizer.cloud115 import is_cleanable_watch_subfolder, is_disposable_cloud_entry, is_junk_ad_file
        from javorganizer.scrapers.engine import _is_low_res_thumb

        self.assertTrue(_is_low_res_thumb("https://pics.dmm.co.jp/digital/amateur/scute/scute1234jp.jpg"))
        self.assertTrue(_is_low_res_thumb("https://pics.dmm.co.jp/digital/video/abc00123/abc00123js.jpg"))
        self.assertTrue(is_junk_ad_file("1024最新地址.mht", 1024))
        self.assertTrue(is_junk_ad_file("宣传推广2048.mp4", 10 * 1024 * 1024))
        self.assertFalse(is_junk_ad_file("poster.jpg", 20000))
        self.assertFalse(is_junk_ad_file("ABC-123.chs.srt", 4096))

        small_real_video = [SimpleNamespace(name="ABC-123-trailer.mp4", type="file", size=40 * 1024 * 1024)]
        self.assertFalse(is_cleanable_watch_subfolder("ABC-123", small_real_video, clean_junk=True))
        leftover_jav = [
            SimpleNamespace(name="@eaDir", type="dir", size=0),
            SimpleNamespace(name="ABC-123.srt", type="file", size=1024),
            SimpleNamespace(name="扫码回家.txt", type="file", size=500),
        ]
        self.assertTrue(is_disposable_cloud_entry(leftover_jav[0]))
        self.assertTrue(is_cleanable_watch_subfolder("ABC-123", leftover_jav, clean_junk=True))
        self.assertFalse(is_cleanable_watch_subfolder("115bot", [], clean_junk=True))


if __name__ == "__main__":
    unittest.main()
