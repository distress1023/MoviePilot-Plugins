"""Unit tests for JavOrganizer core modules."""
from __future__ import annotations
import unittest.mock
from unittest.mock import MagicMock, Mock, patch
from types import SimpleNamespace

import sys
import tempfile
import threading
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins.v3"))

from javorganizer.models import ActorInfo, JavMetadata  # noqa: E402
from javorganizer.nfo import build_nfo_xml  # noqa: E402
from javorganizer.parser import parse_file  # noqa: E402
from javorganizer.router import build_target_paths, resolve_target_dir  # noqa: E402
from javorganizer.translator import DEFAULT_GEMINI_MODEL, Translator  # noqa: E402


class TestParser(unittest.TestCase):
    def test_standard_uc(self):
        p = parse_file("/pt/START-663/START-663-UC.mp4")
        self.assertIsNotNone(p)
        self.assertEqual(p.number, "START-663")
        self.assertEqual(p.output_stem, "START-663-UC")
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
        self.assertEqual(p.output_stem, "ABF-399-UC")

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

    def test_bracketed_number_parsing(self):
        p = parse_file("/pt/小姐姐/【DPMI-080】パンスト妄想脚-LTX_wm.mp4")
        self.assertIsNotNone(p)
        self.assertEqual(p.number, "DPMI-080")
        self.assertTrue(p.is_ltx)
        self.assertTrue(p.is_cracked)
        self.assertEqual(p.output_stem, "DPMI-080-LTX")


class TestRouter(unittest.TestCase):
    def test_cracked_chinese_priority(self):
        # Cracked + Chinese sub -> must go to 岛国AV/无码破解 (chinese has lowest priority)
        p = parse_file("/pt/小姐姐/START-663-UC.mp4")
        self.assertEqual(resolve_target_dir(p), "/媒体库/小姐姐/岛国AV/无码破解")
        folder, file_abs, rel = build_target_paths(p, library_root="/媒体库/小姐姐/")
        self.assertEqual(folder, "/媒体库/小姐姐/岛国AV/无码破解/START-663")
        self.assertEqual(file_abs, "/媒体库/小姐姐/岛国AV/无码破解/START-663/START-663-UC.mp4")
        self.assertEqual(rel, "岛国AV/无码破解/START-663/START-663-UC.mp4")

    def test_leak_routing(self):
        p = parse_file("/pt/小姐姐/STARS-133-流出-C.mp4")
        self.assertEqual(resolve_target_dir(p), "/媒体库/小姐姐/岛国AV/无码流出")

    def test_native_uncensored_routing(self):
        p = parse_file("/云下载/1pondo 010123_001-C.mp4")
        self.assertEqual(resolve_target_dir(p), "/媒体库/小姐姐/岛国AV/无码")

    def test_censored_chinese_routing(self):
        p = parse_file("/pt/小姐姐/SSIS-001-C.mp4")
        self.assertEqual(resolve_target_dir(p), "/媒体库/小姐姐/岛国AV/有码中字")
        folder, file_abs, rel = build_target_paths(p, library_root="/媒体库/小姐姐/")
        self.assertEqual(rel, "岛国AV/有码中字/SSIS-001/SSIS-001-C.mp4")

    def test_plain_default_routing(self):
        p = parse_file("/pt/VAGU-296/VAGU-296_restored_wm.mp4")
        self.assertEqual(resolve_target_dir(p), "/媒体库/小姐姐/岛国AV/有码")

    def test_domestic_brand_routing(self):
        p1 = parse_file("/pt/小姐姐/MD0165-6.mp4")
        self.assertIsNotNone(p1)
        self.assertEqual(p1.category, "domestic")
        self.assertEqual(p1.brand, "麻豆传媒")
        self.assertEqual(resolve_target_dir(p1), "/媒体库/小姐姐/国产传媒/麻豆传媒")

        p2 = parse_file("/云下载/TMW001.mp4")
        self.assertIsNotNone(p2)
        self.assertEqual(p2.brand, "天美传媒")
        self.assertEqual(resolve_target_dir(p2), "/媒体库/小姐姐/国产传媒/天美传媒")

        p3 = parse_file("/pt/小姐姐/91CM-001.mp4")
        self.assertIsNotNone(p3)
        self.assertEqual(p3.brand, "91制片厂")
        self.assertEqual(resolve_target_dir(p3), "/媒体库/小姐姐/国产传媒/91制片厂")




class TestParserV1210(unittest.TestCase):
    def test_remux_wm_date_cid_and_3dsvr_edge_cases(self):
        cases = {
            "ADN-187-LTX-remux.mp4": ("ADN-187", "-LTX"),
            "IPX-951_rgtmc_ltx_restored_remux.mp4": ("IPX-951", "-LTX"),
            "CWM-208水印 LTX.mp4": ("CWM-208", "-LTX"),
            "CWM-254-LTX.mp4": ("CWM-254", "-LTX"),
            "2017-01-21SNIS-824玩弄女优(蓝光Remux·Ltx破解).mp4": ("SNIS-824", "-LTX"),
            "hhd800.com@1start00477hhb_restored.mp4": ("START-477", ""),
            "www.98T.la@41bndv00388-1_prob4_[LTX]restored_wm_joined.mp4": ("BNDV-388", "-LTX"),
            "www.98T.la@4PFES-133_restored_wm.mp4": ("PFES-133", ""),
            "www.98T.la@zigousnis-951_restored_wm.mp4": ("SNIS-951", ""),
            "www.98T.la@1fns00258hhb_restored (2).mp4": ("FNS-258", ""),
            "3DSVR-1912-B_4k_LTX.mp4": ("3DSVR-1912", "-LTX-4K-CD2"),
            "300MIUM-888.mp4": ("300MIUM-888", ""),
        }
        for fname, (exp_num, exp_suf) in cases.items():
            parsed = parse_file(fname)
            self.assertIsNotNone(parsed, msg=f"Failed to parse {fname}")
            self.assertEqual(parsed.number, exp_num, msg=fname)
            self.assertEqual(parsed.canonical_suffix, exp_suf, msg=fname)

        self.assertIsNone(parse_file("Inception.2010.1080p.REMUX.mkv"))


def _make_srt(cues: int, max_sec: int, prefix: str = "中文字幕台词测试文本") -> str:
    blocks = []
    step = max(1, max_sec // max(cues, 1))
    for i in range(1, cues + 1):
        t1 = (i - 1) * step
        t2 = t1 + 2
        h1, m1, s1 = t1 // 3600, (t1 % 3600) // 60, t1 % 60
        h2, m2, s2 = t2 // 3600, (t2 % 3600) // 60, t2 % 60
        blocks.append(f"{i}\n{h1:02d}:{m1:02d}:{s1:02d},000 --> {h2:02d}:{m2:02d}:{s2:02d},000\n{prefix} 第{i}句\n")
    return "\n".join(blocks)


class TestSubtitlesV1210(unittest.TestCase):
    def test_number_boundary_and_duration_scoring(self):
        from javorganizer.subtitles import SubtitleFinder, _extract_sub_metrics, _number_matches_text, _score_candidate

        self.assertTrue(_number_matches_text("IPX-811", "www.98T.la@IPX-811_LTX.srt"))
        self.assertFalse(_number_matches_text("IPX-81", "IPX-811_LTX.srt"))

        parsed = parse_file("IPX-811-LTX.mp4")
        # CD1 half-disc sub (32 min on 120 min movie) -> rejected
        short_metrics = _extract_sub_metrics(_make_srt(30, 1900), ".srt")
        self.assertIsNone(_score_candidate(parsed, short_metrics, "IPX-811-CD1.srt", expected_duration_sec=7200))

        # Full-length sub (~115 min on 120 min movie) -> accepted with high score
        full_metrics = _extract_sub_metrics(_make_srt(60, 6900), ".srt")
        sc = _score_candidate(parsed, full_metrics, "IPX-811-LTX.srt", expected_duration_sec=7200, source_bonus=15.0)
        self.assertIsNotNone(sc)
        self.assertGreater(sc, 80.0)

        # Skip online lookup when already hardcoded -C / -UC
        finder = SubtitleFinder(enable_thunder=True, enable_subtitlecat=True, skip_online_if_subbed=True)
        parsed_c = parse_file("IPX-811-LTX-C.mp4")
        with tempfile.TemporaryDirectory() as td, unittest.mock.patch("javorganizer.subtitles.requests.get") as mget:
            res = finder.find_and_prepare(parsed_c, Path(td), "IPX-811-LTX-C")
            self.assertIsNone(res)
            mget.assert_not_called()

    def test_subtitlecat_prefers_native_chinese_and_ignores_thumbs_down(self):
        from javorganizer.subtitles import SubtitleFinder

        search_html = """
        <table class="sub-table"><tbody>
          <tr><td><a href="/subtitle/1.html">IPX-811-tai (translated from Thai)</a></td><td>👎 Size 2 KB Downloads 50 languages</td></tr>
          <tr><td><a href="/subtitle/2.html">IPX-811-thai (translated from Thai)</a></td><td>👍 Size 30 KB Downloads 20 languages</td></tr>
          <tr><td><a href="/subtitle/3.html">[IPX-811] 原生中字 (translated from Chinese)</a></td><td>👍 Size 28 KB Downloads 15 languages</td></tr>
        </tbody></table>
        """
        detail_thai = '<a class="green-link" href="/subs/thai-zh-CN.srt">Download</a>'
        detail_zh = '<a class="green-link" href="/subs/native-zh-CN.srt">Download</a>'
        sub_thai = _make_srt(50, 7000, prefix="泰语转译字幕测试内容")
        sub_zh = _make_srt(50, 7000, prefix="原生中文字幕内容很好")

        class FakeResp:
            def __init__(self, text, content=None, status=200):
                self.text = text
                self.content = content if content is not None else text.encode("utf-8")
                self.status_code = status

        def fake_get(url, **kwargs):
            if "search=" in url:
                return FakeResp(search_html)
            if "/subtitle/3.html" in url:
                return FakeResp(detail_zh)
            if "/subtitle/2.html" in url:
                return FakeResp(detail_thai)
            if "native-zh-CN.srt" in url:
                return FakeResp(sub_zh)
            if "thai-zh-CN.srt" in url:
                return FakeResp(sub_thai)
            return FakeResp("", status=404)

        finder = SubtitleFinder(enable_thunder=False, enable_subtitlecat=True, skip_online_if_subbed=True)
        parsed = parse_file("IPX-811-LTX.mp4")
        with tempfile.TemporaryDirectory() as td, unittest.mock.patch("javorganizer.subtitles.requests.get", side_effect=fake_get):
            res = finder.find_and_prepare(parsed, Path(td), "IPX-811-LTX", expected_duration_sec=7100)
            self.assertIsNotNone(res)
            self.assertEqual(res.source, "subtitlecat")
            self.assertIn("原生中文字幕内容很好", Path(res.local_path).read_text(encoding="utf-8"))

    def test_opensubtitles_subdl_and_ffsubsync_mocked(self):
        import io
        import zipfile
        from javorganizer.subtitles import SubtitleFinder, sync_subtitle_with_ffsubsync

        sub_txt = _make_srt(50, 6800, prefix="高精度中文字幕对白")
        zbuf = io.BytesIO()
        with zipfile.ZipFile(zbuf, "w") as zf:
            zf.writestr("IPX-811-LTX.chs.srt", sub_txt.encode("utf-8"))
        zip_bytes = zbuf.getvalue()

        class FakeJsonResp:
            def __init__(self, payload=None, content=b"", status=200):
                self._payload = payload
                self.content = content
                self.status_code = status

            def json(self):
                return self._payload

        def fake_get(url, **kwargs):
            if "api.subdl.com" in url:
                return FakeJsonResp({"subtitles": [{"release_name": "IPX-811.LTX", "url": "/subtitle/ipx811.zip"}]})
            if "dl.subdl.com" in url:
                return FakeJsonResp(content=zip_bytes)
            return FakeJsonResp(status=404)

        finder = SubtitleFinder(
            enable_thunder=False,
            enable_subtitlecat=False,
            enable_subdl=True,
            subdl_api_key="test_key",
        )
        parsed = parse_file("IPX-811-LTX.mp4")
        with tempfile.TemporaryDirectory() as td, unittest.mock.patch("javorganizer.subtitles.requests.get", side_effect=fake_get):
            res = finder.find_and_prepare(parsed, Path(td), "IPX-811-LTX", expected_duration_sec=7000)
            self.assertIsNotNone(res)
            self.assertEqual(res.source, "subdl")
            self.assertIn("高精度中文字幕对白", Path(res.local_path).read_text(encoding="utf-8"))

        # Graceful fallback when neither ffsubsync nor ffmpeg is installed
        with tempfile.TemporaryDirectory() as td, unittest.mock.patch("javorganizer.subtitles.shutil.which", return_value=None), \
             unittest.mock.patch("importlib.util.find_spec", return_value=None):
            vp = Path(td) / "v.mp4"
            sp = Path(td) / "v.chs.srt"
            vp.write_bytes(b"video")
            sp.write_text(sub_txt, encoding="utf-8")
            self.assertFalse(sync_subtitle_with_ffsubsync(vp, sp))


class TestBuiltinAudioSubSyncV1211(unittest.TestCase):
    def test_shift_srt_and_ass_timestamps(self):
        from javorganizer.subtitles import _shift_subtitle_text

        srt = "1\n00:00:05,000 --> 00:00:08,500\n你好\n\n2\n00:01:00,250 --> 00:01:03,000\n世界\n"
        shifted_pos = _shift_subtitle_text(srt, ".srt", 12.5)
        self.assertIn("00:00:17,500 --> 00:00:21,000", shifted_pos)
        self.assertIn("00:01:12,750 --> 00:01:15,500", shifted_pos)

        shifted_neg = _shift_subtitle_text(srt, ".srt", -10.0)
        self.assertIn("00:00:00,000 --> 00:00:03,500", shifted_neg)
        self.assertIn("00:00:50,250 --> 00:00:53,000", shifted_neg)

        ass = "[Events]\nDialogue: 0,0:00:10.50,0:00:13.00,Default,,0,0,0,,测试对话\n"
        shifted_ass = _shift_subtitle_text(ass, ".ass", 5.25)
        self.assertIn("Dialogue: 0,0:00:15.75,0:00:18.25,Default", shifted_ass)

    def test_synthetic_envelope_offset_recovery(self):
        from javorganizer.subtitles import _estimate_offset_sec

        # Simulate 240s audio at 10 Hz with non-uniform speech bursts starting at true_times + 14.3s
        hz = 10
        audio_env = [0.2] * (240 * hz)
        base_starts = [10, 22, 31, 47, 56, 71, 88, 95, 114, 129, 143, 161]
        cues = []
        for s in base_starts:
            cues.append((float(s), float(s + 3)))
            a_st = int(round((s + 14.3) * hz))
            a_ed = int(round((s + 17.3) * hz))
            for idx in range(a_st, min(a_ed, len(audio_env))):
                audio_env[idx] = 6.5

        est_pos = _estimate_offset_sec(audio_env, cues, frame_hz=hz, max_offset_sec=60)
        self.assertIsNotNone(est_pos)
        self.assertAlmostEqual(est_pos[0], 14.3, delta=0.25)

        # Negative shift (-9.7s): audio happens 9.7s earlier than SRT cues
        audio_env_neg = [0.2] * (240 * hz)
        for s in base_starts:
            cues_t = s + 15.0  # keep > 9.7s
            a_st = int(round((cues_t - 9.7) * hz))
            a_ed = int(round((cues_t - 6.7) * hz))
            for idx in range(max(0, a_st), min(a_ed, len(audio_env_neg))):
                audio_env_neg[idx] = 6.5
        cues_shifted = [(float(s + 15.0), float(s + 18.0)) for s in base_starts]
        est_neg = _estimate_offset_sec(audio_env_neg, cues_shifted, frame_hz=hz, max_offset_sec=60)
        self.assertIsNotNone(est_neg)
        self.assertAlmostEqual(est_neg[0], -9.7, delta=0.25)

        # Already aligned (0s shift) -> returns None
        audio_aligned = [0.2] * (240 * hz)
        for s, e in cues:
            for idx in range(int(s * hz), int(e * hz)):
                audio_aligned[idx] = 6.5
        self.assertIsNone(_estimate_offset_sec(audio_aligned, cues, frame_hz=hz, max_offset_sec=60))

    def test_real_ffmpeg_audio_sync_e2e(self):
        import shutil
        import subprocess
        import unittest.mock
        from javorganizer.subtitles import _extract_cue_intervals, sync_subtitle_with_ffsubsync

        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            self.skipTest("ffmpeg not installed on host")

        # True speech-band (1000 Hz) bursts at asymmetric times inside a 95s audio track
        audio_times = [20.5, 29.0, 36.5, 48.0, 54.5, 62.0, 71.5, 79.0, 84.5, 90.0]
        # Subtitle cues are deliberately 12.5s earlier than audio -> expect +12.5s shift
        sub_shift = 12.5
        srt_lines = []
        for idx, at in enumerate(audio_times, 1):
            st = at - sub_shift
            ed = st + 2.5
            srt_lines.append(f"{idx}\n00:{int(st)//60:02d}:{st%60:06.3f}".replace(".", ",") + " --> " + f"00:{int(ed)//60:02d}:{ed%60:06.3f}".replace(".", ",") + f"\n真实音频校轴台词 {idx}\n")

        expr_terms = [f"between(t\\,{t}\\,{t+2.5})" for t in audio_times]
        eval_expr = f"0.8*sin(2*PI*1000*t)*({'+'.join(expr_terms)})"

        with tempfile.TemporaryDirectory() as td:
            wav_path = Path(td) / "test_speech.wav"
            srt_path = Path(td) / "test.chs.srt"
            srt_path.write_text("\n".join(srt_lines), encoding="utf-8")

            cmd = [ffmpeg, "-y", "-v", "error", "-f", "lavfi", "-i", f"aevalsrc={eval_expr}:s=8000:d=95", str(wav_path)]
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)

            # Force built-in path by pretending external ffsubsync/ffs is absent
            real_which = shutil.which
            with unittest.mock.patch("javorganizer.subtitles.shutil.which", side_effect=lambda b: None if b in ("ffsubsync", "ffs") else real_which(b)), \
                 unittest.mock.patch("importlib.util.find_spec", return_value=None):
                ok = sync_subtitle_with_ffsubsync(wav_path, srt_path, timeout=60)
                self.assertTrue(ok)

            synced_cues = _extract_cue_intervals(srt_path.read_text(encoding="utf-8"), ".srt")
            self.assertEqual(len(synced_cues), len(audio_times))
            recovered_delta = synced_cues[0][0] - (audio_times[0] - sub_shift)
            self.assertAlmostEqual(recovered_delta, sub_shift, delta=0.4)




class TestBatchOfflineV130(unittest.TestCase):
    def test_extract_zip_and_dedup_queue(self):
        import zipfile
        from javorganizer.batch_offline import build_deduped_queue, extract_links_from_source

        raw_txt = "\n".join([
            "ed2k://|file|IPX-811_LTX.mp4|3000000000|AAA111|/ ",
            "ed2k://|file|www.98T.la@IPX-811_LTX_restored.mp4|5410066009|BBB222|/",
            "magnet:?xt=urn:btih:123456&dn=IPX-811",
            "magnet:?xt=urn:btih:abcdef&dn=SSNI-497-LTX",
            "ed2k://|file|STARS-001-LTX.mp4|4000000000|CCC333|/",
        ])
        with tempfile.TemporaryDirectory() as td:
            zp = Path(td) / "links.zip"
            with zipfile.ZipFile(zp, "w") as zf:
                zf.writestr("links.txt", raw_txt.encode("utf-8"))
            only_ed2k = extract_links_from_source(file_path=str(zp), ed2k_only=True)
            self.assertEqual(len(only_ed2k), 3)
            all_links = extract_links_from_source(file_path=str(zp), ed2k_only=False)
            self.assertEqual(len(all_links), 5)

            q = build_deduped_queue(all_links, owned_numbers={"STARS-001"}, dedup=True)
            nums = [x["number"] for x in q["items"]]
            self.assertEqual(sorted(nums), ["IPX-811", "SSNI-497"])
            self.assertEqual(q["skipped_owned"], 1)
            ipx_item = next(x for x in q["items"] if x["number"] == "IPX-811")
            self.assertEqual(ipx_item["size"], 5410066009)

    def test_batch_offline_worker_success_and_ck_expiry_pause_alert(self):
        import json
        from unittest.mock import patch
        from javorganizer import JavOrganizer
        from javorganizer.batch_offline import BatchOfflineManager

        alerts = []
        scans = []

        class FakeResp:
            def __init__(self, payload, status=200):
                self._p = payload
                self.status_code = status

            def json(self):
                return self._p

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            mgr = BatchOfflineManager(
                data_dir=root,
                get_config_fn=lambda: {"cloud115_cookie": "UID=12345_A1_999; CID=c; SEID=xxx", "cloud115_watch_dirs": "/云下载"},
                get_owned_numbers_fn=set,
                trigger_scan_fn=lambda: scans.append(True),
                notify_fn=lambda t, txt: alerts.append((t, txt)),
            )
            mgr.import_and_save_queue(
                links_text=(
                    "ed2k://|file|SSNI-101-LTX.mp4|3000000000|111|/\n"
                    "ed2k://|file|SSNI-102-LTX.mp4|3000000000|222|/\n"
                ),
                ed2k_only=True,
                dedup=True,
            )

            # Case 1: Normal completion
            def fake_get(url, **kw):
                if "files/getid" in url:
                    return FakeResp({"id": "999"})
                if "get_quota_package_info" in url:
                    return FakeResp({"state": True, "surplus": 500})
                if "offline&ac=space" in url:
                    return FakeResp({"state": True, "sign": "sig", "time": 123456})
                if "webapi.115.com/files?cid=" in url:
                    return FakeResp({"state": True, "count": 0})
                return FakeResp({})

            def fake_post(url, **kw):
                return FakeResp({"state": True, "result": [{"state": True}, {"state": False, "errcode": 10008, "error_msg": "任务已存在"}]})

            with patch("javorganizer.batch_offline.requests.get", side_effect=fake_get), \
                 patch("javorganizer.batch_offline.requests.post", side_effect=fake_post), \
                 patch("javorganizer.batch_offline._wait_stop", return_value=False):
                mgr.start(batch_size=10, cooldown=10, notify=True)
                from javorganizer.batch_offline import _BO_RT
                if _BO_RT.get("thread"):
                    _BO_RT["thread"].join(timeout=5)

            st = mgr.get_status()
            self.assertEqual(st["status"], "completed")
            self.assertEqual(st["submitted"], 1)
            self.assertEqual(st["already_in_115"], 1)
            self.assertTrue(len(scans) >= 1)
            self.assertTrue(any("全部完成" in t for t, _ in alerts))

            # Verify get_page() auto-hides the progress card on clean completion
            with patch("javorganizer._PluginBase.__init__", return_value=None):
                plugin = JavOrganizer()
                plugin._data_dir = root
                plugin._history_db = root / "history.db"
                plugin._init_history_db()
                plugin._batch_offline = mgr
                page = plugin.get_page()
                page_json = json.dumps(page, ensure_ascii=False)
                self.assertNotIn("115 批量离线入库进度", page_json)

            # Case 2: Cookie expired / errcode=99 pauses immediately and notifies
            alerts.clear()
            mgr.import_and_save_queue(links_text="ed2k://|file|SSNI-103-LTX.mp4|3000000000|333|/", dedup=True)

            def fake_get_expired(url, **kw):
                if "files/getid" in url:
                    return FakeResp({"id": "999"})
                if "get_quota_package_info" in url:
                    return FakeResp({"state": False, "errcode": 99, "error_msg": "请重新登录"})
                return FakeResp({})

            with patch("javorganizer.batch_offline.requests.get", side_effect=fake_get_expired):
                mgr.start(batch_size=10, cooldown=10, notify=True)
                from javorganizer.batch_offline import _BO_RT
                if _BO_RT.get("thread"):
                    _BO_RT["thread"].join(timeout=5)

            st2 = mgr.get_status()
            self.assertEqual(st2["status"], "paused")
            self.assertIn("失效", st2["paused_reason"])
            self.assertTrue(any("暂停" in t for t, _ in alerts))

            # Verify get_page() renders the paused card with dismiss action
            with patch("javorganizer._PluginBase.__init__", return_value=None):
                plugin2 = JavOrganizer()
                plugin2._data_dir = root
                plugin2._history_db = root / "history.db"
                plugin2._init_history_db()
                plugin2._batch_offline = mgr
                page2_json = json.dumps(plugin2.get_page(), ensure_ascii=False)
                self.assertIn("115 批量离线入库进度", page2_json)
                self.assertIn("已暂停", page2_json)
                self.assertIn("plugin/JavOrganizer/dismiss_progress", page2_json)




class TestTranslationDictPack(unittest.TestCase):
    @staticmethod
    def _build_fixture_payloads():
        import gzip
        import hashlib
        import json
        from javorganizer.dict_pack import sha256_key

        act_raw = gzip.compress(json.dumps({sha256_key("三上悠亜"): "三上悠亞"}).encode("utf-8"))
        cat_raw = gzip.compress(
            json.dumps({sha256_key("ハイビジョン"): "高清", sha256_key("中出し"): "中出"}).encode("utf-8")
        )
        mak_raw = gzip.compress(json.dumps({sha256_key("プレステージ"): "蚊香社（PRESTIGE）"}).encode("utf-8"))
        lab_raw = gzip.compress(json.dumps({sha256_key("ティッシュ"): "Dish"}).encode("utf-8"))
        tit_raw = gzip.compress(
            (json.dumps([sha256_key("究極のビジュアル"), "终极视觉冲击"], ensure_ascii=False) + "\n").encode("utf-8")
        )

        files = {
            "actresses.json.gz": act_raw,
            "categories.json.gz": cat_raw,
            "makers.json.gz": mak_raw,
            "labels.json.gz": lab_raw,
            "titles.jsonl.gz": tit_raw,
        }
        manifest = {
            "schema": 1,
            "language": "zh-CN",
            "model": "Sakura-Test",
            "file": "titles.jsonl.gz",
            "count": 1,
            "sha256": hashlib.sha256(tit_raw).hexdigest(),
            "actresses": {"file": "actresses.json.gz", "count": 1, "sha256": hashlib.sha256(act_raw).hexdigest()},
            "categories": {"file": "categories.json.gz", "count": 2, "sha256": hashlib.sha256(cat_raw).hexdigest()},
            "makers": {"file": "makers.json.gz", "count": 1, "sha256": hashlib.sha256(mak_raw).hexdigest()},
            "labels": {"file": "labels.json.gz", "count": 1, "sha256": hashlib.sha256(lab_raw).hexdigest()},
        }
        files["manifest.json"] = json.dumps(manifest).encode("utf-8")
        files["version.txt"] = b"titles-20261213-test\n"
        return files

    def test_sync_incremental_and_corruption_guard(self):
        import gzip
        import hashlib
        import json
        from unittest.mock import patch
        from javorganizer.dict_pack import TranslationDictPack, sha256_key

        files = self._build_fixture_payloads()
        downloaded_urls = []

        class _Resp:
            def __init__(self, code: int, content: bytes):
                self.status_code = code
                self.content = content

            def iter_content(self, chunk_size: int = 8192):
                for i in range(0, len(self.content), 16):
                    yield self.content[i : i + 16]

            def close(self):
                pass

        def fake_get(url, headers=None, proxies=None, timeout=30, stream=False):
            downloaded_urls.append(url)
            name = url.rsplit("/", 1)[-1]
            if name in files:
                return _Resp(200, files[name])
            return _Resp(404, b"")

        with tempfile.TemporaryDirectory() as td:
            cdir = Path(td)
            pack = TranslationDictPack(cache_dir=cdir, enabled=True, use_mp_proxy=False)
            self.assertFalse(hasattr(pack, "_tables"))
            with patch("javorganizer.dict_pack.requests.get", side_effect=fake_get):
                res1 = pack.sync(force=False)
                self.assertTrue(res1["ok"])
                self.assertTrue(res1["updated"])
                self.assertEqual(res1["version"], "titles-20261213-test")
                self.assertEqual(len(res1["downloaded"]), 5)
                self.assertTrue(pack.db_path.exists())
                self.assertEqual(res1["status"]["backend"], "sqlite")
                self.assertGreaterEqual(res1["status"]["db_size_mb"], 0.0)

                # Lookup converts Traditional Chinese output to Simplified Chinese
                self.assertEqual(pack.lookup_actress("三上悠亜"), "三上悠亚")
                self.assertEqual(pack.lookup_category("ハイビジョン"), "高清")
                self.assertEqual(pack.lookup_maker("プレステージ"), "蚊香社（PRESTIGE）")
                self.assertEqual(pack.lookup_label("ティッシュ"), "Dish")
                self.assertEqual(pack.lookup_title("究極のビジュアル"), "终极视觉冲击")

                # Incremental check with same version.txt skips manifest & .gz downloads
                downloaded_urls.clear()
                res2 = pack.sync(force=False)
                self.assertTrue(res2["ok"])
                self.assertFalse(res2["updated"])
                self.assertEqual(len(downloaded_urls), 1)
                self.assertTrue(downloaded_urls[0].endswith("/version.txt"))

                # Per-section incremental update: only titles.jsonl.gz changes (+55 titles)
                new_lines = [
                    json.dumps([sha256_key(f"タイトル_{i}"), f"中文标题_{i}"], ensure_ascii=False)
                    for i in range(55)
                ]
                new_tit_raw = gzip.compress(("\n".join(new_lines) + "\n").encode("utf-8"))
                inc_manifest = json.loads(files["manifest.json"].decode("utf-8"))
                inc_manifest["count"] = 55
                inc_manifest["sha256"] = hashlib.sha256(new_tit_raw).hexdigest()
                files["version.txt"] = b"titles-20261213-inc55\n"
                files["manifest.json"] = json.dumps(inc_manifest).encode("utf-8")
                files["titles.jsonl.gz"] = new_tit_raw

                downloaded_urls.clear()
                res_inc = pack.sync(force=False)
                self.assertTrue(res_inc["ok"])
                self.assertTrue(res_inc["updated"])
                self.assertEqual(res_inc["downloaded"], ["titles.jsonl.gz"])
                self.assertEqual(len(downloaded_urls), 3)
                self.assertEqual(pack.lookup_title("タイトル_42"), "中文标题_42")
                self.assertIsNone(pack.lookup_title("究極のビジュアル"))
                self.assertEqual(pack.lookup_actress("三上悠亜"), "三上悠亚")

                # SHA-256 mismatch when remote file does not match manifest hash
                bad_manifest = json.loads(files["manifest.json"].decode("utf-8"))
                bad_manifest["actresses"]["sha256"] = "0" * 64
                bad_files = dict(files)
                bad_files["version.txt"] = b"titles-20261213-bad-sha\n"
                bad_files["manifest.json"] = json.dumps(bad_manifest).encode("utf-8")
                bad_files["actresses.json.gz"] = b"tampered-bytes"
                files.clear()
                files.update(bad_files)

                res3 = pack.sync(force=False)
                self.assertFalse(res3["ok"])
                self.assertIn("SHA-256 mismatch", res3["error"])
                self.assertEqual(pack.lookup_actress("三上悠亜"), "三上悠亚")

                # Corrupted non-gzip payload even when manifest hash matches must fail validation
                bad_gz = b"corrupted-not-gzip"
                bad_manifest["actresses"]["sha256"] = hashlib.sha256(bad_gz).hexdigest()
                bad_files2 = dict(files)
                bad_files2["version.txt"] = b"titles-20261213-bad-gz\n"
                bad_files2["manifest.json"] = json.dumps(bad_manifest).encode("utf-8")
                bad_files2["actresses.json.gz"] = bad_gz
                files.clear()
                files.update(bad_files2)

                res4 = pack.sync(force=False)
                self.assertFalse(res4["ok"])
                self.assertEqual(pack.lookup_actress("三上悠亜"), "三上悠亚")

    def test_apply_to_metadata_overrides_and_translator_shortcircuit(self):
        import json
        import os
        import time
        from unittest.mock import patch
        from javorganizer.dict_pack import TranslationDictPack

        files = self._build_fixture_payloads()
        with tempfile.TemporaryDirectory() as td:
            cdir = Path(td)
            # Legacy v1.3.3 .gz files in cache_dir auto-migrate to SQLite on first use
            for fname, data in files.items():
                (cdir / fname).write_bytes(data)

            # Custom overrides: fix Dish -> empty (suppress), override an unmatched actress
            ov_path = cdir / "overrides.json"
            ov_path.write_text(
                json.dumps(
                    {
                        "actresses": {"涼森れむ": "凉森玲梦"},
                        "labels": {"ティッシュ": ""},
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            pack = TranslationDictPack(cache_dir=cdir, enabled=True, use_mp_proxy=False)
            self.assertIsNone(pack.lookup_label("ティッシュ"))
            self.assertEqual(pack.lookup_actress("涼森れむ"), "凉森玲梦")
            self.assertTrue(pack.db_path.exists())
            self.assertFalse((cdir / "actresses.json.gz").exists())
            self.assertEqual(pack.get_status()["counts"]["actresses"], 1)

            # Dynamic overrides edit takes effect immediately without restart
            time.sleep(0.02)
            ov_path.write_text(
                json.dumps(
                    {
                        "actresses": {"涼森れむ": "凉森玲梦（新）"},
                        "labels": {"ティッシュ": "纸巾厂"},
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            os.utime(ov_path, ns=(time.time_ns(), time.time_ns() + 1_000_000))
            self.assertEqual(pack.lookup_actress("涼森れむ"), "凉森玲梦（新）")
            self.assertEqual(pack.lookup_label("ティッシュ"), "纸巾厂")

            # Restore override back for metadata test
            ov_path.write_text(
                json.dumps({"actresses": {"涼森れむ": "凉森玲梦"}}, ensure_ascii=False),
                encoding="utf-8",
            )
            os.utime(ov_path, ns=(time.time_ns(), time.time_ns() + 2_000_000))

            meta = JavMetadata(
                number="ABF-001",
                title="究極のビジュアル",
                original_title="究極のビジュアル",
                studio="プレステージ",
                maker="プレステージ",
                label="プレステージ",
                actors=[ActorInfo(name="三上悠亜"), ActorInfo(name="涼森れむ")],
                genres=["ハイビジョン", "中出し", "未知分类"],
                tags=["ハイビジョン", "高清"],
            )
            tr = Translator(provider="off", dict_pack=pack, use_mp_proxy=False)
            out_meta = tr.translate_metadata(meta)
            self.assertEqual([a.name for a in out_meta.actors], ["三上悠亚", "凉森玲梦"])
            self.assertEqual(out_meta.genres, ["高清", "中出", "未知分类"])
            self.assertEqual(out_meta.tags, ["高清"])
            self.assertEqual(out_meta.studio, "蚊香社（PRESTIGE）")
            self.assertEqual(out_meta.maker, "蚊香社（PRESTIGE）")
            self.assertEqual(out_meta.label, "蚊香社（PRESTIGE）")
            self.assertEqual(out_meta.title_zh, "终极视觉冲击")

            # Short-circuit title lookup avoids Google/AI network calls
            tr_google = Translator(provider="google", dict_pack=pack, use_mp_proxy=False)
            with patch.object(tr_google, "_translate_google", side_effect=AssertionError("should not call google")):
                self.assertEqual(tr_google.translate_text("究極のビジュアル", kind="title"), "终极视觉冲击")

            # Domestic items are untouched by dict_pack
            dom = JavMetadata(number="MD-0001", category="domestic", actors=[ActorInfo(name="三上悠亜")])
            self.assertFalse(pack.apply_to_metadata(dom))
            self.assertEqual(dom.actors[0].name, "三上悠亜")


class TestV140Enhancements(unittest.TestCase):
    def test_extrafanart_download_and_skip_tiny_or_dup(self):
        from unittest.mock import patch
        from PIL import Image
        from javorganizer.artwork import generate_artwork_files

        big_cover = Image.new("RGB", (800, 538), (200, 40, 40))
        sample_ok_1 = Image.new("RGB", (600, 400), (40, 200, 40))
        sample_tiny = Image.new("RGB", (100, 80), (40, 40, 200))
        sample_ok_2 = Image.new("RGB", (640, 360), (200, 200, 40))
        sample_ok_3 = Image.new("RGB", (640, 360), (40, 200, 200))

        img_map = {
            "https://img.example/cover.jpg": big_cover,
            "https://img.example/s1.jpg": sample_ok_1,
            "https://img.example/tiny.jpg": sample_tiny,
            "https://img.example/s2.jpg": sample_ok_2,
            "https://img.example/s3.jpg": sample_ok_3,
        }

        with tempfile.TemporaryDirectory() as td, \
             patch("javorganizer.artwork.download_image", side_effect=lambda u, **kw: img_map.get(u)):
            saved = generate_artwork_files(
                out_dir=Path(td),
                stem="SSIS-001",
                cover_url="https://img.example/cover.jpg",
                watermark_enabled=False,
                sample_urls=[
                    "https://img.example/cover.jpg",
                    "https://img.example/s1.jpg",
                    "https://img.example/tiny.jpg",
                    "https://img.example/s2.jpg",
                    "https://img.example/s3.jpg",
                ],
                download_extrafanart=True,
                extrafanart_max=2,
                use_mp_proxy=False,
            )
            self.assertIn("extrafanart_1", saved)
            self.assertIn("extrafanart_2", saved)
            self.assertNotIn("extrafanart_3", saved)
            self.assertTrue((Path(td) / "extrafanart" / "fanart1.jpg").is_file())
            self.assertTrue((Path(td) / "extrafanart" / "fanart2.jpg").is_file())
            self.assertFalse((Path(td) / "extrafanart" / "fanart3.jpg").exists())

    def test_domestic_prefixes_and_anti_japanese_collision(self):
        from javorganizer.scrapers.engine import _is_japanese_collision_for_domestic

        for fn, expected_num in [
            ("RS-012 EP1.mp4", "RS-012-EP1"),
            ("HPP-001.mp4", "HPP-001"),
            ("RATW-001.mp4", "RATW-001"),
            ("MTVQ23-EP1.mp4", "MTVQ-23-EP1"),
        ]:
            p = parse_file(fn)
            self.assertIsNotNone(p, f"failed to parse {fn}")
            self.assertEqual(p.category, "domestic")
            self.assertEqual(p.number, expected_num)

        self.assertTrue(_is_japanese_collision_for_domestic(JavMetadata(number="RS-012", title="麗美", source="javmenu")))
        self.assertTrue(_is_japanese_collision_for_domestic(JavMetadata(number="RS-012", title="テスト", source="javdb")))
        self.assertTrue(
            _is_japanese_collision_for_domestic(
                JavMetadata(number="RS-012", title="中文片名", cover_url="https://pics.dmm.co.jp/a.jpg", source="javdb")
            )
        )
        self.assertFalse(
            _is_japanese_collision_for_domestic(
                JavMetadata(number="MD-0001", title="麻豆传媒特别企划", cover_url="https://madou.club/1.jpg", source="madou")
            )
        )

    def test_batch_offline_keywords_and_cloud115_cache_adapter(self):
        from unittest.mock import MagicMock
        from javorganizer.batch_offline import BatchOfflineManager
        from javorganizer.cloud115 import _StorageChainOperAdapter, _cache_get_folder, _cache_set_folder

        with tempfile.TemporaryDirectory() as td:
            mgr = BatchOfflineManager(
                data_dir=Path(td),
                get_config_fn=lambda: {"batch_offline_target_dir": "/自定义离线目录", "cloud115_watch_dirs": "/云下载"},
                get_owned_numbers_fn=set,
                trigger_scan_fn=lambda: None,
                notify_fn=lambda t, b: None,
            )
            self.assertEqual(mgr._resolve_target_dir({"batch_offline_target_dir": "/自定义离线目录"}), "/自定义离线目录")
            links = "\n".join([
                "ed2k://|file|ABF-001-LTX.mp4|2147483648|AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA|/",
                "ed2k://|file|SSIS-002.mp4|2147483648|BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB|/",
            ])
            imp = mgr.import_and_save_queue(links_text=links, dedup=False, keywords="LTX")
            self.assertEqual(imp["net_new"], 1)
            self.assertEqual(mgr.get_status()["total_items"], 1)

        sentinel = object()
        _cache_set_folder("u115", "/媒体库/小姐姐", sentinel)
        self.assertIs(_cache_get_folder("u115", "/媒体库/小姐姐"), sentinel)

        sc = MagicMock()
        sc.rename_file.return_value = True
        adapter = _StorageChainOperAdapter(sc)
        self.assertTrue(adapter.rename(sentinel, "new.mp4"))
        sc.rename_file.assert_called_once_with(sentinel, "new.mp4")

    def test_v140_ui_identity_defaults_and_page_cards(self):
        from unittest.mock import patch
        from javorganizer import JavOrganizer

        self.assertEqual(JavOrganizer.plugin_version, "1.5.15")
        plugin = JavOrganizer.__new__(JavOrganizer)
        plugin._enabled = True
        plugin._config = {"target_storage": "u115"}
        with patch.object(JavOrganizer, "_fetch_u115_dir_options", return_value=["/媒体库/小姐姐"]), \
             patch.object(JavOrganizer, "_fetch_qb_downloader_options", return_value=[]), \
             patch.object(JavOrganizer, "_fetch_storage_options", return_value=[{"title": "115网盘 (u115)", "value": "u115"}]):
            form, defaults = plugin.get_form()

        form_str = str(form)
        for forbidden in ("JavAutoOrganizer", "javautoorganizer", "marvin", "/vol3", "/vol4", "艾薇"):
            self.assertNotIn(forbidden, form_str)
        for tab in ("base_tab", "ingest_tab", "naming_tab", "scrape_ai_tab", "artwork_sub_tab", "external_tab", "mteam_tab", "offline_tab", "tools_tab"):
            self.assertIn(tab, form_str)
        for old_tab in ("qb_tab", "cloud115_tab", "dedup_tab", "tgbot_tab"):
            self.assertNotIn(old_tab, form_str)
        for ctrl in ("extrafanart_enabled", "src_jav321", "dict_pack_enabled", "manual_rescrape_fill_missing", "qb_ed2k_enabled", "ed2k_tab", "dedup_scan_dir"):
            self.assertIn(ctrl, form_str)
        for model_opt in ("gemini-3.5-flash", "gemini-2.5-pro", "gemini-2.5-flash"):
            self.assertIn(model_opt, form_str)
        from javorganizer.translator import _normalize_gemini_model
        self.assertEqual(_normalize_gemini_model("gemini-2.5-pro"), "gemini-2.5-pro")
        self.assertEqual(_normalize_gemini_model("gemini-2.5-flash"), "gemini-2.5-flash")
        self.assertEqual(_normalize_gemini_model("gemini-2.0-flash"), DEFAULT_GEMINI_MODEL)

        self.assertEqual(defaults["target_storage"], "u115")
        self.assertEqual(defaults["local_transfer_mode"], "link")
        self.assertTrue(defaults["preserve_suffix"])
        self.assertEqual(defaults["manual_rescrape_on_exists"], "skip")
        self.assertEqual(defaults["dest_on_exists"], "skip")
        self.assertTrue(defaults["cloud115_enabled"])
        self.assertFalse(defaults["cloud115_replace_existing"])
        self.assertEqual(defaults["cloud115_keep_dirs"], "")
        self.assertTrue(defaults["cloud115_clean_empty"])
        self.assertTrue(defaults["cloud115_clean_junk"])
        for field in ("cloud115_replace_existing", "cloud115_keep_dirs"):
            self.assertIn(field, form_str)
        self.assertTrue(defaults["emby_refresh_enabled"])

        with tempfile.TemporaryDirectory() as td:
            plugin._data_dir = Path(td)
            plugin._history_db = Path(td) / "history.db"
            plugin._init_history_db()
            plugin._add_history("手动整理", "ABF-399", "美臀网红", "/云下载/ABF-399.mp4", "/媒体库/小姐姐/ABF-399/ABF-399.mp4", ["中字", "LTX"], "thunder", "成功", "ok")
            page_str = str(plugin.get_page())
        self.assertIn("组件运行状态", page_str)
        self.assertNotIn("手动整理入库进度", page_str)
        self.assertNotIn("115 批量离线入库进度", page_str)
        self.assertIn("最近整理记录", page_str)

    def test_progress_cards_auto_hide_and_manual_dismiss(self):
        import json
        from javorganizer import JavOrganizer

        with tempfile.TemporaryDirectory() as td:
            dp = Path(td)
            plugin = JavOrganizer.__new__(JavOrganizer)
            plugin._enabled = True
            plugin._config = {"target_storage": "u115"}
            plugin._data_dir = dp
            plugin._history_db = dp / "history.db"
            plugin._init_history_db()

            # 1) Clean completed states should auto-hide both progress cards
            (dp / "batch_offline_queue.json").write_text(
                json.dumps({"items": [{"num": "ABF-001"}], "skipped_owned": 0, "total_bytes": 1000}),
                encoding="utf-8",
            )
            (dp / "batch_offline_state.json").write_text(
                json.dumps(
                    {
                        "total_items": 1,
                        "next_index": 1,
                        "batches_done": 1,
                        "submitted": 1,
                        "already_in_115": 0,
                        "failed_items": [],
                        "status": "completed",
                        "paused_reason": "",
                        "updated_at": "2026-12-13 10:00:00",
                    }
                ),
                encoding="utf-8",
            )
            (dp / "manual_rescrape_status.json").write_text(
                json.dumps(
                    {
                        "running": False,
                        "total": 3,
                        "done": 3,
                        "ok": 3,
                        "skipped": 0,
                        "failed": 0,
                        "stop_reason": "",
                        "updated_at": "2026-12-13 10:00:00",
                    }
                ),
                encoding="utf-8",
            )
            page_clean = str(plugin.get_page())
            self.assertNotIn("115 批量离线入库进度", page_clean)
            self.assertNotIn("手动整理入库进度", page_clean)

            # 2) Failed / interrupted states should render both cards with dismiss button
            (dp / "batch_offline_state.json").write_text(
                json.dumps(
                    {
                        "total_items": 2,
                        "next_index": 1,
                        "batches_done": 1,
                        "submitted": 1,
                        "failed_items": [{"num": "ABF-002", "error": "err"}],
                        "status": "paused",
                        "paused_reason": "风控冷却中",
                        "updated_at": "2026-12-13 10:05:00",
                    }
                ),
                encoding="utf-8",
            )
            (dp / "manual_rescrape_status.json").write_text(
                json.dumps(
                    {
                        "running": False,
                        "total": 4,
                        "done": 2,
                        "ok": 1,
                        "skipped": 0,
                        "failed": 1,
                        "stop_reason": "用户手动中止",
                        "updated_at": "2026-12-13 10:06:00",
                    }
                ),
                encoding="utf-8",
            )
            page_issue = str(plugin.get_page())
            self.assertIn("115 批量离线入库进度", page_issue)
            self.assertIn("手动整理入库进度", page_issue)
            self.assertIn("plugin/JavOrganizer/dismiss_progress", page_issue)

            # 3) Manual dismiss hides both cards until updated_at changes
            res = plugin.api_dismiss_progress(target="all")
            self.assertTrue(res.get("success"))
            page_dismissed = str(plugin.get_page())
            self.assertNotIn("115 批量离线入库进度", page_dismissed)
            self.assertNotIn("手动整理入库进度", page_dismissed)

            # 4) Newer updated_at on manual task re-shows only manual card
            (dp / "manual_rescrape_status.json").write_text(
                json.dumps(
                    {
                        "running": False,
                        "total": 5,
                        "done": 3,
                        "ok": 2,
                        "skipped": 0,
                        "failed": 1,
                        "stop_reason": "网络异常",
                        "updated_at": "2026-12-13 10:10:00",
                    }
                ),
                encoding="utf-8",
            )
            page_new = str(plugin.get_page())
            self.assertNotIn("115 批量离线入库进度", page_new)
            self.assertIn("手动整理入库进度", page_new)

            # 5) Actively running manual task always renders even without failed items
            (dp / "manual_rescrape_status.json").write_text(
                json.dumps(
                    {
                        "running": True,
                        "total": 5,
                        "done": 1,
                        "ok": 1,
                        "skipped": 0,
                        "failed": 0,
                        "current": "SSIS-001",
                        "updated_at": "2026-12-13 10:11:00",
                    }
                ),
                encoding="utf-8",
            )
            page_running = str(plugin.get_page())
            self.assertIn("手动整理入库进度", page_running)
            self.assertNotIn("plugin/JavOrganizer/dismiss_progress", page_running)

    def test_v142_batch_offline_upload_and_standalone_tab(self):
        import base64
        import zipfile
        from unittest.mock import patch
        from javorganizer import JavOrganizer

        with tempfile.TemporaryDirectory() as td:
            dp = Path(td)
            plugin = JavOrganizer.__new__(JavOrganizer)
            plugin._enabled = True
            plugin._config = {"target_storage": "u115"}
            plugin._data_dir = dp
            plugin._history_db = dp / "history.db"
            plugin._init_history_db()
            plugin._batch_offline = plugin._build_batch_offline_manager()

            with patch.object(JavOrganizer, "_fetch_u115_dir_options", return_value=["/媒体库/小姐姐"]), \
                 patch.object(JavOrganizer, "_fetch_qb_downloader_options", return_value=[]), \
                 patch.object(JavOrganizer, "_fetch_storage_options", return_value=[{"title": "115网盘 (u115)", "value": "u115"}]):
                form, defaults = plugin.get_form()

            # Verify offline_tab is a standalone top-level VTab and uses VFileInput + VCombobox
            tabs = []
            offline_window = None
            def _walk(node):
                nonlocal offline_window
                if isinstance(node, list):
                    for item in node:
                        _walk(item)
                elif isinstance(node, dict):
                    if node.get("component") == "VTab":
                        tabs.append(node.get("props", {}).get("value"))
                    if node.get("component") == "VWindowItem" and node.get("props", {}).get("value") == "offline_tab":
                        offline_window = node
                    for v in node.values():
                        _walk(v)
            _walk(form)
            self.assertEqual(len(tabs), 10)
            self.assertIn("offline_tab", tabs)
            self.assertIsNotNone(offline_window)
            ow_str = str(offline_window)
            self.assertIn("VFileInput", ow_str)
            self.assertIn("onUpdate:modelValue", ow_str)
            self.assertIn("VCombobox", ow_str)
            self.assertNotIn("VExpansionPanels", ow_str)
            self.assertNotIn("VPathField", ow_str)
            self.assertEqual(defaults.get("batch_offline_upload_b64"), "")
            self.assertEqual(defaults.get("batch_offline_upload_name"), "")

            # Save uploaded .txt file & verify path sanitization + listing
            txt_raw = b"ed2k://|file|JUR-444.mp4|1000|111|/\ned2k://|file|SSIS-924.mp4|2000|222|/\n"
            txt_b64 = "data:text/plain;base64," + base64.b64encode(txt_raw).decode("ascii")
            saved_txt = plugin._save_uploaded_batch_offline_file("../../evil_path/my links.txt", txt_b64)
            self.assertIsNotNone(saved_txt)
            self.assertEqual(saved_txt.parent, dp / "uploads")
            self.assertTrue(saved_txt.name.endswith(".txt"))
            self.assertEqual(saved_txt.read_bytes(), txt_raw)

            # Save uploaded .zip file & verify listing
            zip_buf_path = dp / "tmp_src.zip"
            with zipfile.ZipFile(zip_buf_path, "w") as zf:
                zf.writestr("pack.txt", "ed2k://|file|ABF-399.mp4|3000|333|/\n")
            zip_b64 = base64.b64encode(zip_buf_path.read_bytes()).decode("ascii")
            saved_zip = plugin._save_uploaded_batch_offline_file("pack.zip", zip_b64)
            self.assertIsNotNone(saved_zip)
            listed = plugin._list_batch_offline_files()
            self.assertIn(str(saved_txt), listed)
            self.assertIn(str(saved_zip), listed)

            # Oversized upload rejected
            with self.assertRaises(ValueError):
                plugin._save_uploaded_batch_offline_file("big.txt", base64.b64encode(b"a" * (20 * 1024 * 1024 + 1)).decode("ascii"))

            # End-to-end init_plugin upload clears b64 blob and writes batch_offline_file
            saved_cfgs = []
            plugin._tg_bot = None
            plugin._manual_rescrape_status = {"running": False}
            plugin._batch_retranslate_status = {"running": False}
            plugin.stop_service = lambda: None
            plugin.update_config = lambda c, pid=None: saved_cfgs.append(dict(c))
            plugin._send_plugin_notify = lambda *a, **kw: None
            plugin.init_plugin(
                {
                    "enabled": True,
                    "batch_offline_upload_name": "fresh_list.txt",
                    "batch_offline_upload_b64": txt_b64,
                    "_bo_upload_tip": "ready",
                    "batch_offline_action": "none",
                }
            )
            self.assertTrue(saved_cfgs)
            last_cfg = saved_cfgs[-1]
            self.assertEqual(last_cfg.get("batch_offline_upload_b64"), "")
            self.assertEqual(last_cfg.get("batch_offline_upload_name"), "")
            self.assertEqual(last_cfg.get("_bo_upload_tip"), "")
            self.assertEqual(last_cfg.get("batch_offline_file"), str(dp / "uploads" / "fresh_list.txt"))
            self.assertTrue(Path(last_cfg["batch_offline_file"]).is_file())

    def test_v143_batch_offline_download_only_mode(self):
        from unittest.mock import patch
        from javorganizer import JavOrganizer
        from javorganizer.batch_offline import BatchOfflineManager, _BO_RT

        plugin = JavOrganizer.__new__(JavOrganizer)
        plugin._enabled = True
        plugin._config = {"target_storage": "u115"}
        with patch.object(JavOrganizer, "_fetch_u115_dir_options", return_value=["/媒体库/小姐姐"]), \
             patch.object(JavOrganizer, "_fetch_qb_downloader_options", return_value=[]), \
             patch.object(JavOrganizer, "_fetch_storage_options", return_value=[{"title": "115网盘 (u115)", "value": "u115"}]):
            form, defaults = plugin.get_form()
        self.assertIn("batch_offline_download_only", str(form))
        self.assertIs(defaults.get("batch_offline_download_only"), False)

        class FakeResp:
            def __init__(self, data, status=200):
                self._data = data
                self.status_code = status

            def json(self):
                return self._data

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            scans = []
            alerts = []
            waits = []
            mgr = BatchOfflineManager(
                data_dir=root,
                get_config_fn=lambda: {
                    "cloud115_cookie": "UID=12345_A1_999; CID=c; SEID=xxx",
                    "cloud115_watch_dirs": "/云下载",
                    "batch_offline_target_dir": "/离线下载",
                    "batch_offline_download_only": True,
                },
                get_owned_numbers_fn=set,
                trigger_scan_fn=lambda: scans.append(True),
                notify_fn=lambda t, txt: alerts.append((t, txt)),
            )
            mgr.import_and_save_queue(
                links_text=(
                    "ed2k://|file|JUR-444.mp4|3000000000|111|/\n"
                    "ed2k://|file|SSIS-924.mp4|3000000000|222|/\n"
                ),
                ed2k_only=True,
                dedup=True,
            )

            def fake_get(url, **kw):
                if "files/getid" in url:
                    return FakeResp({"id": "777"})
                if "get_quota_package_info" in url:
                    return FakeResp({"state": True, "surplus": 500})
                if "offline&ac=space" in url:
                    return FakeResp({"state": True, "sign": "sig", "time": 123456})
                if "webapi.115.com/files?cid=" in url:
                    return FakeResp({"state": True, "count": 0})
                return FakeResp({})

            def fake_post(url, **kw):
                return FakeResp({"state": True, "result": [{"state": True}]})

            def fake_wait_stop(ev, sec):
                waits.append(sec)
                return False

            def fail_drain(*a, **kw):
                raise AssertionError("_wait_for_drain must not be called in download_only mode")

            with patch("javorganizer.batch_offline.requests.get", side_effect=fake_get), \
                 patch("javorganizer.batch_offline.requests.post", side_effect=fake_post), \
                 patch("javorganizer.batch_offline._wait_stop", side_effect=fake_wait_stop), \
                 patch.object(BatchOfflineManager, "_wait_for_drain", side_effect=fail_drain):
                mgr.start(batch_size=1, cooldown=10, notify=True, download_only=True)
                if _BO_RT.get("thread"):
                    _BO_RT["thread"].join(timeout=5)

            st = mgr.get_status()
            self.assertEqual(st["status"], "completed")
            self.assertEqual(st["batches_done"], 2)
            self.assertEqual(st["next_index"], 2)
            self.assertEqual(st["submitted"], 2)
            self.assertEqual(len(scans), 0)
            self.assertEqual(waits, [10])

    def test_v144_batch_offline_auto_suffix_and_batch_rename(self):
        from unittest.mock import patch
        from javorganizer import JavOrganizer
        from javorganizer.batch_offline import (
            BatchOfflineManager,
            _BO_RT,
            append_suffix_to_filename,
            normalize_suffix_tag,
            rewrite_ed2k_url_with_suffix,
        )

        # Pure helper edge cases
        self.assertEqual(normalize_suffix_tag("  ltx "), "LTX")
        self.assertEqual(normalize_suffix_tag("-ltx-c "), "LTX-C")
        self.assertEqual(append_suffix_to_filename("JUR-444.mp4", "ltx"), "JUR-444-LTX.mp4")
        self.assertEqual(append_suffix_to_filename("JUR-444-LTX.mp4", "ltx"), "JUR-444-LTX.mp4")
        self.assertEqual(append_suffix_to_filename("JUR-444-C.mp4", "LTX-C"), "JUR-444-C-LTX.mp4")

        orig_ed2k = "ed2k://|file|JUR-444.mp4|12120717966|44dde8eb8a5a9e49137ec2cb1360149b|/"
        rewritten = rewrite_ed2k_url_with_suffix(orig_ed2k, "ltx")
        self.assertEqual(rewritten, "ed2k://|file|JUR-444-LTX.mp4|12120717966|44dde8eb8a5a9e49137ec2cb1360149b|/")
        orig_mag = "magnet:?xt=urn:btih:1c09e196ef0eb2a53dea607d5a2421b18845e4ad&dn=HMN-094"
        self.assertEqual(rewrite_ed2k_url_with_suffix(orig_mag, "ltx"), orig_mag)

        # Form field & default
        plugin = JavOrganizer.__new__(JavOrganizer)
        plugin._enabled = True
        plugin._config = {"target_storage": "u115"}
        with patch.object(JavOrganizer, "_fetch_u115_dir_options", return_value=["/媒体库/小姐姐"]), \
             patch.object(JavOrganizer, "_fetch_qb_downloader_options", return_value=[]), \
             patch.object(JavOrganizer, "_fetch_storage_options", return_value=[{"title": "115网盘 (u115)", "value": "u115"}]):
            form, defaults = plugin.get_form()
        self.assertIn("batch_offline_suffix", str(form))
        self.assertEqual(defaults.get("batch_offline_suffix"), "")

        class FakeResp:
            def __init__(self, data, status=200):
                self._data = data
                self.status_code = status

            def json(self):
                return self._data

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            events = []
            submitted_urls = []
            rename_payloads = []
            mgr = BatchOfflineManager(
                data_dir=root,
                get_config_fn=lambda: {
                    "cloud115_cookie": "UID=12345_A1_999; CID=c; SEID=xxx",
                    "cloud115_watch_dirs": "/云下载",
                    "batch_offline_target_dir": "/云下载_LTX",
                    "batch_offline_suffix": "ltx",
                },
                get_owned_numbers_fn=set,
                trigger_scan_fn=lambda: events.append("scan"),
                notify_fn=lambda t, txt: None,
            )
            mgr.import_and_save_queue(
                links_text=(
                    f"{orig_ed2k}\n"
                    "ed2k://|file|SSIS-924-LTX.mp4|5803015256|CDEE81B4B6C858DE13D4173C247D2ED3|/\n"
                ),
                ed2k_only=True,
                dedup=True,
            )

            def fake_get(url, **kw):
                if "files/getid" in url:
                    return FakeResp({"id": "777"})
                if "get_quota_package_info" in url:
                    return FakeResp({"state": True, "surplus": 500})
                if "offline&ac=space" in url:
                    return FakeResp({"state": True, "sign": "sig", "time": 123456})
                if "webapi.115.com/files?cid=777" in url:
                    return FakeResp(
                        {
                            "state": True,
                            "count": 3,
                            "data": [
                                {"fid": "f1", "n": "JUR-444.mp4"},
                                {"fid": "f2", "n": "SSIS-924-LTX.mp4"},
                                {"fid": "f3", "n": "OTHER-999.mp4"},
                            ],
                        }
                    )
                return FakeResp({"state": True, "data": []})

            def fake_post(url, data=None, **kw):
                if "add_task_urls" in url:
                    submitted_urls.append(dict(data or {}))
                    events.append("submit")
                    return FakeResp({"state": True, "result": [{"state": True}, {"state": True}]})
                if "files/batch_rename" in url:
                    rename_payloads.append(dict(data or {}))
                    events.append("rename")
                    return FakeResp({"state": True})
                return FakeResp({"state": True})

            with patch("javorganizer.batch_offline.requests.get", side_effect=fake_get), \
                 patch("javorganizer.batch_offline.requests.post", side_effect=fake_post), \
                 patch("javorganizer.batch_offline._wait_stop", return_value=False):
                mgr.start(batch_size=10, cooldown=10, notify=False, suffix="ltx")
                if _BO_RT.get("thread"):
                    _BO_RT["thread"].join(timeout=5)

            self.assertTrue(submitted_urls)
            self.assertEqual(
                submitted_urls[0].get("url[0]"),
                "ed2k://|file|JUR-444-LTX.mp4|12120717966|44dde8eb8a5a9e49137ec2cb1360149b|/",
            )
            self.assertEqual(
                submitted_urls[0].get("url[1]"),
                "ed2k://|file|SSIS-924-LTX.mp4|5803015256|CDEE81B4B6C858DE13D4173C247D2ED3|/",
            )
            self.assertEqual(rename_payloads, [{"files_new_name[f1]": "JUR-444-LTX.mp4"}])
            self.assertEqual(events[:3], ["submit", "rename", "scan"])

    def test_v145_batch_offline_clean_junk_ads(self):
        from unittest.mock import patch
        from javorganizer import JavOrganizer
        from javorganizer.batch_offline import BatchOfflineManager, _BO_RT

        plugin = JavOrganizer.__new__(JavOrganizer)
        plugin._enabled = True
        plugin._config = {"target_storage": "u115"}
        with patch.object(JavOrganizer, "_fetch_u115_dir_options", return_value=["/媒体库/小姐姐"]), \
             patch.object(JavOrganizer, "_fetch_qb_downloader_options", return_value=[]), \
             patch.object(JavOrganizer, "_fetch_storage_options", return_value=[{"title": "115网盘 (u115)", "value": "u115"}]):
            form, defaults = plugin.get_form()
        self.assertIn("batch_offline_clean_junk", str(form))
        self.assertIs(defaults.get("batch_offline_clean_junk"), True)

        class FakeResp:
            def __init__(self, data, status=200):
                self._data = data
                self.status_code = status

            def json(self):
                return self._data

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            events = []
            delete_payloads = []
            rename_payloads = []
            mgr = BatchOfflineManager(
                data_dir=root,
                get_config_fn=lambda: {
                    "cloud115_cookie": "UID=12345_A1_999; CID=c; SEID=xxx",
                    "cloud115_watch_dirs": "/云下载",
                    "batch_offline_target_dir": "/离线下载",
                    "batch_offline_suffix": "LTX",
                    "batch_offline_clean_junk": True,
                },
                get_owned_numbers_fn=set,
                trigger_scan_fn=lambda: events.append("scan"),
                notify_fn=lambda t, txt: None,
            )
            mgr.import_and_save_queue(
                links_text="ed2k://|file|JUR-444.mp4|3000000000|111|/\n",
                ed2k_only=True,
                dedup=True,
            )

            def fake_get(url, **kw):
                if "files/getid" in url:
                    return FakeResp({"id": "777"})
                if "get_quota_package_info" in url:
                    return FakeResp({"state": True, "surplus": 500})
                if "offline&ac=space" in url:
                    return FakeResp({"state": True, "sign": "sig", "time": 123456})
                if "webapi.115.com/files?cid=777" in url:
                    return FakeResp(
                        {
                            "state": True,
                            "count": 1,
                            "data": [{"cid": "sub_1", "n": "JUR-444"}],
                        }
                    )
                if "webapi.115.com/files?cid=sub_1" in url:
                    return FakeResp(
                        {
                            "state": True,
                            "data": [
                                {"fid": "v_real", "n": "JUR-444.mp4", "s": 3_000_000_000},
                                {"fid": "sub_real", "n": "JUR-444.chs.srt", "s": 50_000},
                                {"fid": "j_url", "n": "最新地址.url", "s": 200},
                                {"fid": "j_html", "n": "扫码看片.html", "s": 1024},
                                {"fid": "j_promo", "n": "宣传最新地址.mp4", "s": 2_000_000},
                            ],
                        }
                    )
                return FakeResp({"state": True, "data": []})

            def fake_post(url, data=None, **kw):
                if "add_task_urls" in url:
                    events.append("submit")
                    return FakeResp({"state": True, "result": [{"state": True}]})
                if "rb/delete" in url:
                    delete_payloads.append(dict(data or {}))
                    events.append("delete_junk")
                    return FakeResp({"state": True})
                if "files/batch_rename" in url:
                    rename_payloads.append(dict(data or {}))
                    events.append("rename")
                    return FakeResp({"state": True})
                return FakeResp({"state": True})

            with patch("javorganizer.batch_offline.requests.get", side_effect=fake_get), \
                 patch("javorganizer.batch_offline.requests.post", side_effect=fake_post), \
                 patch("javorganizer.batch_offline._wait_stop", return_value=False):
                mgr.start(batch_size=10, cooldown=10, notify=False, suffix="LTX", clean_junk=True)
                if _BO_RT.get("thread"):
                    _BO_RT["thread"].join(timeout=5)

            self.assertEqual(len(delete_payloads), 1)
            del_p = delete_payloads[0]
            self.assertEqual(del_p.get("pid"), "sub_1")
            deleted_fids = {v for k, v in del_p.items() if k.startswith("fid[")}
            self.assertEqual(deleted_fids, {"j_url", "j_html", "j_promo"})
            self.assertEqual(rename_payloads, [{"files_new_name[v_real]": "JUR-444-LTX.mp4"}])
            self.assertEqual(events, ["submit", "delete_junk", "rename", "scan"])

    def test_v146_folder_cache_strict_serial_and_storage_fkey(self):
        import threading
        from unittest.mock import MagicMock, patch
        from app.schemas import FileItem
        from javorganizer import JavOrganizer
        from javorganizer.batch_offline import BatchOfflineManager
        from javorganizer.cloud115 import Cloud115Watcher, _FOLDER_ITEM_CACHE, _cache_set_folder

        # 1) ensure_u115_folder starts from deepest cached ancestor & avoids get_item("/")
        _FOLDER_ITEM_CACHE.clear()
        parent_path = "/媒体库/小姐姐/岛国AV/无码破解"
        cached_parent = FileItem(storage="u115", type="dir", path=parent_path + "/", name="无码破解", fileid="p_100")
        _cache_set_folder("u115", parent_path, cached_parent)

        queried_paths = []
        created_calls = []
        mock_sc = MagicMock()

        def fake_get_item(item):
            queried_paths.append(item.path)
            return None

        def fake_create_folder(parent, name):
            created_calls.append((parent.fileid, name))
            return FileItem(storage="u115", type="dir", path=f"{parent.path.rstrip('/')}/{name}/", name=name, fileid="c_200")

        mock_sc.get_item.side_effect = fake_get_item
        mock_sc.create_folder.side_effect = fake_create_folder

        res_dir = Cloud115Watcher.ensure_u115_folder(mock_sc, f"{parent_path}/JUR-444", storage_name="u115")
        self.assertIsNotNone(res_dir)
        self.assertEqual(res_dir.fileid, "c_200")
        self.assertNotIn("/", queried_paths)
        self.assertEqual(created_calls, [("p_100", "JUR-444")])
        self.assertTrue(all("JUR-444" in p for p in queried_paths))

        # 2) Strict serial drain: must not exit early while is_organizing_fn() is True
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            org_states = [True, True, False]
            idx = {"i": 0}

            def is_org():
                pos = min(idx["i"], len(org_states) - 1)
                idx["i"] += 1
                return org_states[pos]

            mgr = BatchOfflineManager(
                data_dir=root,
                get_config_fn=lambda: {},
                get_owned_numbers_fn=set,
                trigger_scan_fn=lambda: None,
                is_organizing_fn=is_org,
            )
            stop_ev = threading.Event()
            st = {"watch_items_now": 0}
            with patch.object(BatchOfflineManager, "_count_watch_items", return_value=0), \
                 patch("javorganizer.batch_offline._wait_stop", return_value=False):
                mgr._wait_for_drain(
                    stop_ev=stop_ev,
                    hdr={},
                    cid="777",
                    target_floor=15,
                    batch_no=1,
                    wait_timeout=600,
                    state=st,
                )
            self.assertEqual(idx["i"], 3)

            # 3) run_cloud115_watch passes storage_name and marks skipped_no_meta using {storage}: prefix
            plugin = JavOrganizer.__new__(JavOrganizer)
            plugin._data_dir = root
            plugin._history_db = root / "history.db"
            plugin._init_history_db()
            plugin._watcher = Cloud115Watcher(root / "cloud115.db")
            plugin._scan_lock = threading.Lock()
            plugin._last_115_full_scan = 0.0
            plugin._enabled = True
            plugin._config = {"cloud115_enabled": True, "target_storage": "115网盘Plus"}
            plugin._scraper = MagicMock()
            plugin._scraper.scrape.return_value = None
            plugin._translator = MagicMock()
            plugin._sub_finder = MagicMock()

            vid = FileItem(storage="115网盘Plus", type="file", path="/云下载/UNK-999.mp4", name="UNK-999.mp4", fileid="fid_plus_1")
            seen_storage_args = []

            def fake_scan(storagechain, watch_dirs, exclude_dirs, min_video_size_mb=50, storage_name="u115"):
                seen_storage_args.append(storage_name)
                return [(vid, [], None)]

            with patch("javorganizer.StorageChain", return_value=MagicMock()), \
                 patch.object(plugin, "_get_cloud_oper", return_value=MagicMock()), \
                 patch.object(plugin._watcher, "scan_watch_dirs", side_effect=fake_scan), \
                 patch.object(plugin, "_send_plugin_notify"):
                plugin.run_cloud115_watch(force=True)

            self.assertEqual(seen_storage_args, ["115网盘Plus"])
            self.assertTrue(plugin._watcher.is_processed("115网盘Plus:fid_plus_1"))
            self.assertFalse(plugin._watcher.is_processed("u115:fid_plus_1"))



    def test_v149_dict_pack_skip_titles_and_actorinfo_glossary(self):
        from unittest.mock import MagicMock, patch
        from javorganizer import JavOrganizer
        from javorganizer.models import ActorInfo, JavMetadata
        from javorganizer.translator import Translator

        fake_dp = MagicMock()
        fake_dp.enabled = True
        fake_dp.lookup_actress.side_effect = lambda name: "桥本有菜" if name == "橋本ありな" else None
        fake_dp.lookup_title.return_value = "旧7B词典缓存标题"

        def fake_apply(m):
            m.actors = [ActorInfo(name="桥本有菜")]
            m.genres = ["单体作品"]
            m.maker = "Idea Pocket"
            return True

        fake_dp.apply_to_metadata.side_effect = fake_apply

        # With dict_pack_skip_titles=True, title lookup is bypassed -> calls AI with ActorInfo glossary injected
        tr = Translator(
            provider="sakura",
            base_url="http://10.0.0.2:8080/v1",
            dict_pack=fake_dp,
            dict_pack_skip_titles=True,
            use_mp_proxy=False,
        )
        seen_prompts = []

        class FakeResp:
            def __init__(self, txt):
                self.status_code = 200
                self._txt = txt
                self.text = txt

            def json(self):
                return {"choices": [{"message": {"content": self._txt}}]}

        class FakeSession:
            def __init__(self):
                self.trust_env = True

            def post(self, url, json=None, headers=None, proxies=None, timeout=None):
                seen_prompts.append(json["messages"][1]["content"])
                return FakeResp("14B实时精译标题")

            def close(self):
                pass

        meta = JavMetadata(
            number="IPX-100",
            title="橋本ありなの新作タイトル",
            original_title="橋本ありなの新作タイトル",
            actors=[ActorInfo(name="橋本ありな")],
            genres=["単体作品"],
            maker="アイデアポケット",
        )
        with patch("javorganizer.translator.requests.Session", return_value=FakeSession()):
            out = tr.translate_metadata(meta)

        self.assertEqual(out.title_zh, "14B实时精译标题")
        self.assertEqual(out.actors[0].name, "桥本有菜")
        self.assertEqual(out.genres, ["单体作品"])
        self.assertEqual(out.maker, "Idea Pocket")
        fake_dp.lookup_title.assert_not_called()
        self.assertEqual(len(seen_prompts), 1)
        self.assertIn("橋本ありな->桥本有菜 #女优名", seen_prompts[0])

        # UI form includes dict_pack_skip_titles switch and defaults to False
        plugin = JavOrganizer.__new__(JavOrganizer)
        plugin._enabled = True
        plugin._config = {"target_storage": "u115"}
        with patch.object(JavOrganizer, "_fetch_u115_dir_options", return_value=["/媒体库/小姐姐"]), \
             patch.object(JavOrganizer, "_fetch_qb_downloader_options", return_value=[]), \
             patch.object(JavOrganizer, "_fetch_storage_options", return_value=[{"title": "115网盘 (u115)", "value": "u115"}]):
            form, defaults = plugin.get_form()
        self.assertIn("dict_pack_skip_titles", str(form))
        self.assertIs(defaults.get("dict_pack_skip_titles"), False)

    def test_v1410_scrape_and_translate_preserves_actress_glossary_and_dmm_terms(self):
        from unittest.mock import MagicMock, patch
        from javorganizer import JavOrganizer
        from javorganizer.models import ActorInfo, JavMetadata
        from javorganizer.parser import parse_file
        from javorganizer.translator import Translator

        fake_dp = MagicMock()
        fake_dp.enabled = True
        fake_dp.lookup_actress.side_effect = lambda name: "佐佐木明希" if name == "佐々木あき" else None
        fake_dp.lookup_title.return_value = ""

        def fake_apply(m):
            m.actors = [ActorInfo(name="佐佐木明希")]
            return True

        fake_dp.apply_to_metadata.side_effect = fake_apply

        tr = Translator(
            provider="sakura",
            base_url="http://10.0.0.2:8080/v1",
            dict_pack=fake_dp,
            dict_pack_skip_titles=True,
            use_mp_proxy=False,
        )

        # Verify built-in DMM masked & high-frequency terms
        gl = tr.build_sakura_glossary("集団レ○プに遭った衝撃の問題作品！ギリモザ")
        self.assertIn("レ○プ->强奸", gl)
        self.assertIn("問題作品->争议话题大作", gl)
        self.assertIn("ギリモザ->极薄马赛克", gl)

        seen_prompts = []

        class FakeResp:
            def __init__(self, txt):
                self.status_code = 200
                self._txt = txt
                self.text = txt

            def json(self):
                return {"choices": [{"message": {"content": self._txt}}]}

        class FakeSession:
            def __init__(self):
                self.trust_env = True

            def post(self, url, json=None, headers=None, proxies=None, timeout=None):
                seen_prompts.append(json["messages"][1]["content"])
                # Return lingering Japanese actress name to verify post-translation fallback
                return FakeResp("中文标题测试 佐々木あき")

            def close(self):
                pass

        meta = JavMetadata(
            number="VEMA-115",
            title="淫語家庭教師 佐々木あき",
            original_title="淫語家庭教師 佐々木あき",
            actors=[ActorInfo(name="佐々木あき")],
        )
        plugin = JavOrganizer.__new__(JavOrganizer)
        plugin._dict_pack = fake_dp
        plugin._translator = tr
        plugin._scraper = MagicMock()
        plugin._scraper.scrape.return_value = meta

        with patch("javorganizer.translator.requests.Session", return_value=FakeSession()):
            out = plugin._scrape_and_translate(parse_file("/云下载/VEMA-115.mp4"))

        self.assertEqual(len(seen_prompts), 1)
        self.assertIn("佐々木あき->佐佐木明希 #女优名", seen_prompts[0])
        self.assertEqual(out.title_zh, "中文标题测试 佐佐木明希")

    def test_v1411_override_javdb_title_glossary_and_masked_cleanup(self):
        from unittest.mock import MagicMock, patch
        from javorganizer import JavOrganizer
        from javorganizer.models import ActorInfo, JavMetadata
        from javorganizer.translator import Translator, _clean_sakura_masked_artifacts, to_simplified

        # 1) Traditional/variant Kanji map and masked artifact cleanup
        self.assertEqual(to_simplified("脅迫 讓 勢 氣 褲 姊 櫻 絕 強 滝川"), "胁迫 让 势 气 裤 姐 樱 绝 强 滝川".replace("滝", "泷"))
        self.assertEqual(
            _clean_sakura_masked_artifacts("痴●与强●以及犯●和P●A会长催●奴●"),
            "痴汉与强奸以及侵犯和PTA会长催眠奴隶",
        )

        # 2) Refined glossary: アナル->肛门, no 寝取られ->绿帽NTR
        tr = Translator(
            provider="sakura",
            base_url="http://10.0.0.2:8080/v1",
            ai_override_javdb_title=True,
            use_mp_proxy=False,
        )
        gl = tr.build_sakura_glossary("アナルと寝取られとエステティシャンと痴●とP●A")
        self.assertIn("アナル->肛门", gl)
        self.assertNotIn("后庭肛交", gl)
        self.assertNotIn("寝取られ", gl)
        self.assertIn("エステティシャン->美容师", gl)
        self.assertIn("痴●->痴汉", gl)
        self.assertIn("P●A->PTA", gl)

        # 3) ai_override_javdb_title skips pre-filled Chinese JavDB title & translates original_title instead
        seen_prompts = []

        class FakeResp:
            def __init__(self, txt):
                self.status_code = 200
                self._txt = txt
                self.text = txt

            def json(self):
                return {"choices": [{"message": {"content": self._txt}}]}

        class FakeSession:
            def __init__(self):
                self.trust_env = True

            def post(self, url, json=None, headers=None, proxies=None, timeout=None):
                seen_prompts.append(json["messages"][1]["content"])
                return FakeResp("形势逆转！叫上门女郎却来了公司坏女上司")

            def close(self):
                pass

        meta = JavMetadata(
            number="IPX-585",
            title="形勢逆転！即尺デリヘル呼んだら",
            original_title="形勢逆転！即尺デリヘル呼んだら",
            title_zh="形勢逆转！叫传播妹結果來的是女上司",
            actors=[ActorInfo(name="岬ななみ")],
        )
        plugin = JavOrganizer.__new__(JavOrganizer)
        plugin._dict_pack = None
        plugin._translator = tr
        plugin._scraper = MagicMock()
        plugin._scraper.scrape.return_value = meta

        with patch("javorganizer.translator.requests.Session", return_value=FakeSession()):
            out = plugin._scrape_and_translate(MagicMock(number="IPX-585", category="censored"))

        self.assertEqual(len(seen_prompts), 1)
        self.assertIn("形勢逆転！即尺デリヘル呼んだら", seen_prompts[0])
        self.assertEqual(out.title_zh, "形势逆转！叫上门女郎却来了公司坏女上司")
        self.assertTrue(out.title_zh_by_ai)

        # UI form includes ai_override_javdb_title switch
        plugin2 = JavOrganizer.__new__(JavOrganizer)
        plugin2._enabled = True
        plugin2._config = {"target_storage": "u115"}
        with patch.object(JavOrganizer, "_fetch_u115_dir_options", return_value=["/媒体库/小姐姐"]), \
             patch.object(JavOrganizer, "_fetch_qb_downloader_options", return_value=[]), \
             patch.object(JavOrganizer, "_fetch_storage_options", return_value=[{"title": "115网盘 (u115)", "value": "u115"}]):
            form, defaults = plugin2.get_form()
        self.assertIn("ai_override_javdb_title", str(form))
        self.assertIs(defaults.get("ai_override_javdb_title"), False)

    def test_translator_v1412_edge_case_fixes(self):
        from unittest.mock import patch
        from javorganizer.translator import (
            Translator,
            _clean_sakura_masked_artifacts,
            _collapse_repeated_phrases,
            _fix_actress_romaji_tail,
            to_simplified,
        )

        # 1) Traditional/variant Kanji & \ufffd cleanup, preserving actress Kanji (紬/咲/瑠)
        self.assertEqual(
            to_simplified("楓花怜 美乃鈴芽 恥辱 极楽 渋谷 强姦 瀨乃南 輝月 \ufffd恵美 明里紬 奥田咲 坂道美瑠"),
            "枫花怜 美乃铃芽 耻辱 极乐 涩谷 强奸 濑乃南 辉月 惠美 明里紬 奥田咲 坂道美瑠",
        )

        # 2) Masked artifact replacements
        self.assertEqual(
            _clean_sakura_masked_artifacts("泥● 昏● 夜● 凌● P○A 女○学生 奴隶● 近亲相●"),
            "泥醉 昏睡 夜袭 凌辱 PTA 女学生 奴隶 近亲相奸",
        )

        # 3) Actress romaji tail fix & repeated phrase collapse
        self.assertEqual(
            _fix_actress_romaji_tail("被调教的 纱仓mana", [("紗倉まな", "纱仓真菜", "女优名")]),
            "被调教的 纱仓真菜",
        )
        self.assertEqual(
            _collapse_repeated_phrases("深夜 纽约分店 纽约分店 纽约分店 剧情"),
            "深夜 纽约分店 剧情",
        )

        # 4) Pure English title falls back to Google Translate when provider=sakura
        tr = Translator(
            provider="sakura",
            base_url="http://10.0.0.2:8080/v1",
            use_mp_proxy=False,
        )
        with patch.object(tr, "_translate_google", return_value="禁忌的诱惑") as mock_g:
            out_t = tr.translate_text("Forbidden Temptation", kind="title")
            self.assertEqual(out_t, "禁忌的诱惑")
            mock_g.assert_called_once_with("Forbidden Temptation")

        with patch.object(tr, "_translate_google", return_value="禁忌的诱惑") as mock_g2:
            t_zh, p_zh, used = tr.translate_title_and_plot("Forbidden Temptation", "")
            self.assertEqual((t_zh, p_zh, used), ("禁忌的诱惑", "", True))
            mock_g2.assert_called_once_with("Forbidden Temptation")

        # 5) _translate_sakura retries once on lingering kana or phrase repetition
        calls = []

        class FakeResp:
            def __init__(self, txt):
                self.status_code = 200
                self._txt = txt
                self.text = txt

            def json(self):
                return {"choices": [{"message": {"content": self._txt}}]}

        class RetrySession:
            def __init__(self, responses):
                self.trust_env = True
                self._resps = list(responses)

            def post(self, url, json=None, headers=None, proxies=None, timeout=None):
                calls.append((json["temperature"], json["frequency_penalty"], json["messages"][1]["content"]))
                return FakeResp(self._resps.pop(0))

            def close(self):
                pass

        # 5a) Lingering kana retry picks cleaner second output without mutating Sakura prompt
        calls.clear()
        with patch(
            "javorganizer.translator.requests.Session",
            return_value=RetrySession(["被侵犯的サイレント女教师", "被侵犯的无声女教师"]),
        ):
            res_kana = tr._translate_sakura("犯されたサイレント女教師")
        self.assertEqual(res_kana, "被侵犯的无声女教师")
        self.assertEqual(len(calls), 2)
        self.assertEqual((calls[1][0], calls[1][1]), (0.1, 0.25))
        self.assertEqual(calls[1][2], calls[0][2])

        # 5b) Phrase repetition retry picks non-repetitive output
        calls.clear()
        with patch(
            "javorganizer.translator.requests.Session",
            return_value=RetrySession(["纽约分店 纽约分店 纽约分店 开业", "纽约分店开业"]),
        ):
            res_rep = tr._translate_sakura("ニューヨーク支店オープン")
        self.assertEqual(res_rep, "纽约分店开业")
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[1][2], calls[0][2])

        # 5c) Glossary includes Prestige
        self.assertIn("プレステージ->Prestige", tr.build_sakura_glossary("プレステージ専属"))

    def test_v1412_skipped_cooldown_and_fc2_not_found_filter(self):
        import sqlite3
        import time
        from unittest.mock import MagicMock
        from bs4 import BeautifulSoup
        from javorganizer.cloud115 import Cloud115Watcher
        from javorganizer.scrapers import fc2

        with tempfile.TemporaryDirectory() as td:
            watcher = Cloud115Watcher(Path(td) / "cloud115.db")
            watcher.mark_processed("k_recent_skip", "/最近接收/A.mp4", "", "skipped_no_meta")
            watcher.mark_processed("k_old_skip", "/最近接收/B.mp4", "", "skipped_no_meta")
            watcher.mark_processed("k_old_done", "/最近接收/C.mp4", "/媒体库/C.mp4", "done")
            old_ts = int(time.time()) - 90000
            with sqlite3.connect(watcher.db_path) as conn:
                conn.execute(
                    "UPDATE cloud115_processed SET created_at = ? WHERE file_key IN ('k_old_skip', 'k_old_done')",
                    (old_ts,),
                )
                conn.commit()
            self.assertTrue(watcher.is_processed("k_recent_skip"))
            self.assertFalse(watcher.is_processed("k_old_skip"))
            self.assertTrue(watcher.is_processed("k_old_done"))

        for msg in ("非常抱歉，找不到您要的商品。", "お探しの商品が見つかりません"):
            client = MagicMock()
            client.get_soup.side_effect = [
                None,
                BeautifulSoup(f'<div class="items_article_headerInfo"><h3>{msg}</h3></div>', "html.parser"),
            ]
            self.assertIsNone(fc2.scrape(client, "FC2-PPV-1312926"))

    def test_v1413_reverse_actress_lookup_and_jp_title_recovery(self):
        import gzip
        import json
        from unittest.mock import patch
        from javorganizer.dict_pack import TranslationDictPack, sha256_key
        from javorganizer.models import ActorInfo, JavMetadata, ParsedFile
        from javorganizer.scrapers.engine import ScraperEngine
        from javorganizer.translator import (
            Translator,
            _apply_actress_name_fallback,
            _clean_sakura_masked_artifacts,
            _fix_actress_romaji_tail,
            to_simplified,
        )

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            dp_dir = root / "dict_pack"
            dp_dir.mkdir(parents=True, exist_ok=True)
            with gzip.open(dp_dir / "actresses.json.gz", "wt", encoding="utf-8") as gf:
                json.dump(
                    {
                        sha256_key("紗倉まな"): "纱仓真菜",
                        sha256_key("涼森れむ"): "凉森玲梦",
                        sha256_key("金谷うの"): "金谷宇乃",
                        sha256_key("无关词"): "测试女优",
                    },
                    gf,
                    ensure_ascii=False,
                )
            dp = TranslationDictPack(cache_dir=dp_dir, enabled=True)
            recovered = dp.lookup_actresses_in_text(
                ["朝から晩まで挿れっぱなし 紗倉まな", "涼森れむと過ごす青春"],
                known_zh_actors=["纱仓真菜", "凉森玲梦"],
            )
            self.assertIn(("紗倉まな", "纱仓真菜", "女优名"), recovered)
            self.assertIn(("涼森れむ", "凉森玲梦", "女优名"), recovered)
            # Unmatched token not in known_zh_actors and not trailing kana should NOT trigger
            self.assertFalse(any(x[0] == "无关词" for x in dp.lookup_actresses_in_text(["无关词出现在句首的标题"], known_zh_actors=["纱仓真菜"])))

            # Translator._extract_actress_glossary recovers pairs from source_texts when actors are Chinese
            tr = Translator(provider="sakura", base_url="http://10.0.0.2:8080/v1", dict_pack=dp, use_mp_proxy=False)
            gl = tr._extract_actress_glossary(
                [ActorInfo(name="纱仓真菜")],
                source_texts=["巨根大乱交SP 紗倉まな", ""],
            )
            self.assertEqual(gl, [("紗倉まな", "纱仓真菜", "女优名")])
            self.assertEqual(_fix_actress_romaji_tail("巨根大乱交SP 纱仓mana", gl), "巨根大乱交SP 纱仓真菜")
            self.assertEqual(
                to_simplified(_clean_sakura_masked_artifacts("新爱妻ダッチワイフ なまなかだし プレステージ専属")),
                "新爱妻充气娃娃 无套中出 Prestige专属",
            )

            # ScraperEngine._aggregate prefers Japanese original_title from DMM over r18dev English
            eng = ScraperEngine(cache_dir=root / "sc_cache", enabled_sources=["r18dev", "dmm", "javbus"])
            r18_m = JavMetadata(number="ABP-135", title="120% Pussy Juice", original_title="120% Pussy Juice", source="r18dev")
            dmm_m = JavMetadata(number="ABP-135", title="天然成分由来 乙都さきの汁 120%", original_title="天然成分由来 乙都さきの汁 120%", source="dmm")
            agg = eng._aggregate("ABP-135", "censored", {"r18dev": r18_m, "dmm": dmm_m})
            self.assertEqual(agg.original_title, "天然成分由来 乙都さきの汁 120%")

            # ScraperEngine.fetch_japanese_metadata skips r18dev and returns DMM Japanese metadata
            called_srcs = []
            def fake_call_source(src, num):
                called_srcs.append(src)
                if src == "dmm":
                    return dmm_m
                return None

            with patch.object(eng, "_call_source", side_effect=fake_call_source):
                jp_meta = eng.fetch_japanese_metadata(ParsedFile(raw_name="ABP-135.mp4", number="ABP-135", category="censored"))
            self.assertIsNotNone(jp_meta)
            self.assertEqual(jp_meta.original_title, "天然成分由来 乙都さきの汁 120%")
            self.assertNotIn("r18dev", called_srcs)

            # Built-in actress fallback: simplified kanji+kana fallback + no-dict_pack glossary + meta.actors translation
            self.assertEqual(
                _apply_actress_name_fallback("擅长捉弄人的凉森小姐 凉森れむ", [("涼森れむ", "凉森玲梦", "女优名")]),
                "擅长捉弄人的凉森小姐 凉森玲梦",
            )
            tr_no_dp = Translator(provider="sakura", base_url="http://127.0.0.1:8080")
            gl_builtin = tr_no_dp._extract_actress_glossary(
                [ActorInfo(name="涼森れむ")],
                source_texts=["天然成分由来 芽森しずく汁120%"],
            )
            self.assertIn(("涼森れむ", "凉森玲梦", "女优名"), gl_builtin)
            self.assertIn(("芽森しずく", "芽森雫", "女优名"), gl_builtin)
            meta_actors = JavMetadata(
                number="TEST-001",
                actors=[ActorInfo(name="涼森れむ"), ActorInfo(name="あいだゆあ")],
            )
            tr_no_dp.apply_builtin_actress_names(meta_actors)
            self.assertEqual([a.name for a in meta_actors.actors], ["凉森玲梦", "爱田由"])

    def test_v1413_extrafanart_concurrent_download_and_batch_retranslate_pipeline(self):
        import json
        import sqlite3
        import tempfile
        import threading
        from pathlib import Path
        from unittest.mock import MagicMock, patch
        from PIL import Image
        from app.schemas import FileItem
        from javorganizer import JavOrganizer
        from javorganizer.artwork import download_extrafanart_files
        from javorganizer.models import JavMetadata

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # 1) download_extrafanart_files preserves order, excludes cover_url, filters tiny images
            def fake_dl(url, proxy=None, use_mp_proxy=True):
                if "tiny" in url:
                    return Image.new("RGB", (100, 100), color="red")
                return Image.new("RGB", (800, 450), color="blue")

            urls = [
                "https://img.example/cover.jpg",
                "https://img.example/tiny.jpg",
                "https://img.example/s1.jpg",
                "https://img.example/s2.jpg",
                "https://img.example/s3.jpg",
                "https://img.example/s4.jpg",
                "https://img.example/s5.jpg",
                "https://img.example/s6.jpg",
                "https://img.example/s7.jpg",
            ]
            with patch("javorganizer.artwork.download_image", side_effect=fake_dl):
                paths = download_extrafanart_files(
                    out_dir=root / "dl_test",
                    sample_urls=urls,
                    max_count=6,
                    cover_url="https://img.example/cover.jpg",
                    max_workers=6,
                )
            self.assertEqual([p.name for p in paths], [f"fanart{i}.jpg" for i in range(1, 7)])

            # 2) run_batch_retranslate pipeline: fills missing extrafanart and skips existing extrafanart
            data_dir = root / "data"
            data_dir.mkdir(parents=True, exist_ok=True)
            hist_db = data_dir / "history.db"
            with sqlite3.connect(hist_db) as conn:
                conn.execute(
                    "CREATE TABLE organize_history (id INTEGER PRIMARY KEY, number TEXT, dest_path TEXT, title TEXT, status TEXT, created_at TEXT)"
                )
                conn.execute(
                    "INSERT INTO organize_history VALUES (1, 'TEST-001', '/媒体库/TEST-001/TEST-001.mp4', '旧标题1', '成功', '2026-12-01 20:00:00')"
                )
                conn.execute(
                    "INSERT INTO organize_history VALUES (2, 'TEST-002', '/媒体库/TEST-002/TEST-002.mp4', '旧标题2', '成功', '2026-12-01 20:01:00')"
                )
                conn.execute(
                    "INSERT INTO organize_history VALUES (3, 'TEST-003', '/媒体库/TEST-003/TEST-003.mp4', '旧标题3', '成功', '2026-12-01 20:02:00')"
                )
                conn.commit()

            plugin = JavOrganizer.__new__(JavOrganizer)
            plugin._enabled = True
            plugin._data_dir = data_dir
            plugin._history_db = hist_db
            plugin._config = {"target_storage": "115", "mirror_local_media": False, "emby_refresh_enabled": False}
            plugin._batch_retranslate_lock = threading.Lock()
            plugin._batch_retranslate_status = {"running": False}
            plugin._dict_pack = None
            plugin._scraper = MagicMock()
            plugin._scraper.get_cached.side_effect = lambda num: JavMetadata(
                number=num,
                title=f"日文原题 {num}",
                original_title=f"日文原题 {num}",
                plot="日文剧情",
                sample_images=[] if num == "TEST-003" else ["https://img.example/s1.jpg", "https://img.example/s2.jpg"],
                source="dmm",
            )
            plugin._translator = MagicMock()
            plugin._translator.is_ai_ready.return_value = True
            plugin._translator.plot_translate_mode = "follow_ai"
            plugin._translator.translate_title_and_plot.side_effect = lambda t, p, **kw: (f"中文_{t}", f"中文_{p}", True)
            plugin._prepare_retranslate_context = lambda parsed, meta, src_title: (src_title, [])

            fake_sc = MagicMock()
            dir1 = FileItem(storage="u115", type="dir", path="/媒体库/TEST-001/", name="TEST-001", fileid="d1")
            dir2 = FileItem(storage="u115", type="dir", path="/媒体库/TEST-002/", name="TEST-002", fileid="d2")
            dir3 = FileItem(storage="u115", type="dir", path="/媒体库/TEST-003/", name="TEST-003", fileid="d3")
            ef1 = FileItem(storage="u115", type="dir", path="/媒体库/TEST-001/extrafanart/", name="extrafanart", fileid="ef1")
            fake_sc.get_item.side_effect = lambda fi: (
                dir1 if "TEST-001" in fi.path else (dir2 if "TEST-002" in fi.path else (dir3 if "TEST-003" in fi.path else None))
            )
            fake_sc.list_files.side_effect = lambda di, recursion=False: (
                [FileItem(storage="u115", type="dir", path="/媒体库/TEST-002/extrafanart/", name="extrafanart")]
                if "TEST-002" in di.path
                else []
            )
            plugin._ensure_cloud_folder = MagicMock(return_value=ef1)
            plugin._get_cloud_oper = MagicMock(return_value=MagicMock())

            with patch("javorganizer.StorageChain", return_value=fake_sc), patch(
                "javorganizer.artwork.download_image", side_effect=fake_dl
            ):
                res = plugin.run_batch_retranslate(
                    since="2026-12-01 00:00:00",
                    fill_missing_extrafanart=True,
                    extrafanart_max=6,
                    sync_emby=False,
                )

            self.assertTrue(res["success"])
            self.assertEqual(res["done"], 3)
            self.assertEqual(res["extrafanart_filled"], 1)
            self.assertEqual(res["extrafanart_images"], 2)
            self.assertEqual(res["extrafanart_skipped"], 1)
            self.assertEqual(res["extrafanart_unavailable"], 1)
            self.assertEqual(
                res["extrafanart_filled"] + res["extrafanart_skipped"] + res["extrafanart_unavailable"],
                res["done"],
            )
            ckpt = json.loads((data_dir / "retranslate_done.json").read_text(encoding="utf-8"))
            self.assertEqual(set(ckpt["done"]), {"TEST-001", "TEST-002", "TEST-003"})

    def test_dmm_sample_url_upgrade_in_download_extrafanart(self):
        from unittest.mock import patch
        from PIL import Image
        from javorganizer.artwork import _upgrade_dmm_sample_url, download_extrafanart_files

        self.assertEqual(
            _upgrade_dmm_sample_url("https://pics.dmm.co.jp/digital/video/mimk00074/mimk00074-1.jpg"),
            "https://pics.dmm.co.jp/digital/video/mimk00074/mimk00074jp-1.jpg",
        )
        self.assertEqual(
            _upgrade_dmm_sample_url("https://pics.dmm.co.jp/digital/video/mimk00074/mimk00074jp-1.jpg"),
            "https://pics.dmm.co.jp/digital/video/mimk00074/mimk00074jp-1.jpg",
        )
        self.assertEqual(
            _upgrade_dmm_sample_url("https://img.example.com/path/abc-1.jpg"),
            "https://img.example.com/path/abc-1.jpg",
        )

        # Case 1: upgraded jp-N.jpg succeeds -> saves fanart1.jpg
        calls = []

        def fake_dl_ok(url, proxy=None, use_mp_proxy=True):
            calls.append(url)
            if "jp-1.jpg" in url:
                return Image.new("RGB", (800, 532), color="red")
            return Image.new("RGB", (120, 90), color="gray")

        with tempfile.TemporaryDirectory() as td:
            with patch("javorganizer.artwork.download_image", side_effect=fake_dl_ok):
                saved = download_extrafanart_files(
                    Path(td),
                    ["https://pics.dmm.co.jp/digital/video/mimk00074/mimk00074-1.jpg"],
                    max_count=6,
                )
            self.assertEqual(len(saved), 1)
            self.assertEqual(saved[0].name, "fanart1.jpg")
            self.assertTrue(saved[0].is_file())
        self.assertEqual(calls, ["https://pics.dmm.co.jp/digital/video/mimk00074/mimk00074jp-1.jpg"])

        # Case 2: upgraded jp-N.jpg returns None -> falls back to original URL
        fallback_calls = []

        def fake_dl_fallback(url, proxy=None, use_mp_proxy=True):
            fallback_calls.append(url)
            return None

        with tempfile.TemporaryDirectory() as td:
            with patch("javorganizer.artwork.download_image", side_effect=fake_dl_fallback):
                saved2 = download_extrafanart_files(
                    Path(td),
                    ["https://pics.dmm.co.jp/digital/video/mimk00074/mimk00074-2.jpg"],
                    max_count=6,
                )
            self.assertEqual(saved2, [])
        self.assertEqual(
            fallback_calls,
            [
                "https://pics.dmm.co.jp/digital/video/mimk00074/mimk00074jp-2.jpg",
                "https://pics.dmm.co.jp/digital/video/mimk00074/mimk00074-2.jpg",
            ],
        )



    def test_v151_letter_part_abcd_unified_folder_and_solo_c(self):
        from javorganizer.models import ActorInfo, JavMetadata
        from javorganizer.parser import parse_file
        from javorganizer.router import build_target_paths

        sibs = [
            "www.98T.la@MIRD-277-A_restored_wm.mp4",
            "www.98T.la@MIRD-277-B_restored_wm.mp4",
            "www.98T.la@MIRD-277-C_restored_wm.mp4",
            "www.98T.la@MIRD-277-D_restored_wm.mp4",
        ]
        meta = JavMetadata(
            number="MIRD-277", title="t", release_date="2026-04-17",
            actors=[ActorInfo(name="八木奈奈"), ActorInfo(name="佐佐木明希")],
        )
        folders, files = set(), []
        for fn in sibs:
            p = parse_file(fn, sibling_names=sibs)
            self.assertIsNotNone(p)
            self.assertFalse(p.has_chinese_sub)
            folder, fpath, _ = build_target_paths(
                p, default_root="/MP下载/岛国动作片", raw_rules="", meta=meta,
                folder_template="{actor}/{date}.{stem}", file_template="{stem}",
                multi_actor_threshold=1, multi_actor_label="多人合集",
            )
            folders.add(folder)
            files.append(Path(fpath).name)
        self.assertEqual(folders, {"/MP下载/岛国动作片/多人合集/2026-04-17.MIRD-277"})
        self.assertEqual(files, ["MIRD-277-CD1.mp4", "MIRD-277-CD2.mp4", "MIRD-277-CD3.mp4", "MIRD-277-CD4.mp4"])

        # Solo -C without A/B siblings remains Chinese subtitle
        p_solo = parse_file("MIRD-277-C.mp4", sibling_names=["MIRD-277-C.mp4"])
        self.assertTrue(p_solo.has_chinese_sub)
        self.assertEqual(p_solo.part_suffix, "")
        self.assertEqual(p_solo.output_stem, "MIRD-277-C")

    def test_v152_cloud115_scan_circuit_breaker(self):
        from javorganizer.cloud115 import Cloud115Watcher

        with tempfile.TemporaryDirectory() as td:
            watcher = Cloud115Watcher(Path(td) / "c115.db")
            root_item = SimpleNamespace(type="dir", name="最近接收", path="/最近接收/", fileid="0")
            sub_dirs = [
                SimpleNamespace(type="dir", name=f"EBOD-{i}", path=f"/最近接收/EBOD-{i}/", fileid=str(i))
                for i in range(1, 8)
            ]
            called = []

            class FakeStorageChain:
                def get_item(self, fi):
                    return root_item

                def list_files(self, item, recursion=False):
                    if item is root_item:
                        return sub_dirs
                    called.append(item.name)
                    return None  # simulate FileNotFoundError / 115 rate-limit failure

            with patch("javorganizer.cloud115.time.sleep", return_value=None):
                res = watcher.scan_watch_dirs(
                    storagechain=FakeStorageChain(),
                    watch_dirs=["/最近接收"],
                    exclude_dirs=[],
                    storage_name="115网盘Plus",
                    max_consecutive_errors=3,
                )
            self.assertEqual(res, [])
            self.assertEqual(called, ["EBOD-1", "EBOD-2", "EBOD-3"])
            self.assertEqual(watcher.last_cleanable_dirs, [])

            # Also verify should_stop aborts before scanning any subfolder
            called.clear()
            with patch("javorganizer.cloud115.time.sleep", return_value=None):
                watcher.scan_watch_dirs(
                    storagechain=FakeStorageChain(),
                    watch_dirs=["/最近接收"],
                    exclude_dirs=[],
                    storage_name="115网盘Plus",
                    should_stop=lambda: True,
                )
            self.assertEqual(called, [])

    def test_v153_send_plugin_notify_safe(self):
        from javorganizer import JavOrganizer

        plugin = object.__new__(JavOrganizer)
        sent = []
        plugin.post_message = lambda **kw: sent.append(kw)
        plugin._send_plugin_notify("测试标题", "测试内容")
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0]["title"], "测试标题")
        self.assertEqual(sent[0]["text"], "测试内容")

    def test_v154_actor_dir_multi_actress_subfolder(self):
        from javorganizer.models import ActorInfo, JavMetadata
        from javorganizer.parser import parse_file
        from javorganizer.router import build_target_paths

        p1 = parse_file("WAAA-067-LTX-C.mp4")
        m1 = JavMetadata(number="WAAA-067", title="t", release_date="2021-06-01", actors=[ActorInfo(name="白桃花")])
        f1, fp1, _ = build_target_paths(
            p1, default_root="/MP下载/岛国动作片", raw_rules="", meta=m1,
            folder_template="{actor_dir}/{date}.{stem}", file_template="{stem}",
            multi_actor_threshold=1, multi_actor_label="多人合集",
        )
        self.assertEqual(f1, "/MP下载/岛国动作片/白桃花/2021-06-01.WAAA-067-LTX-C")

        p2 = parse_file("VRTM-358-LTX-C.mp4")
        m2 = JavMetadata(
            number="VRTM-358", title="t", release_date="2018-06-08",
            actors=[ActorInfo(name="雾岛樱"), ActorInfo(name="樱木优希音"), ActorInfo(name="黑木郁美")],
        )
        f2, fp2, _ = build_target_paths(
            p2, default_root="/MP下载/岛国动作片", raw_rules="", meta=m2,
            folder_template="{actor_dir}/{date}.{stem}", file_template="{stem}",
            multi_actor_threshold=1, multi_actor_label="多人合集",
        )
        self.assertEqual(f2, "/MP下载/岛国动作片/多人合集/雾岛樱,樱木优希音,黑木郁美/2018-06-08.VRTM-358-LTX-C")

        p3 = parse_file("MIRD-277-A.mp4")
        m3 = JavMetadata(
            number="MIRD-277", title="t", release_date="2026-04-17",
            actors=[ActorInfo(name="八木奈奈"), ActorInfo(name="佐佐木明希"), ActorInfo(name="浅野心"), ActorInfo(name="山田铃奈")],
        )
        f3, fp3, _ = build_target_paths(
            p3, default_root="/MP下载/岛国动作片", raw_rules="", meta=m3,
            folder_template="{actor_dir}/{date}.{stem}", file_template="{stem}",
            multi_actor_threshold=1, multi_actor_label="多人合集",
        )
        self.assertEqual(f3, "/MP下载/岛国动作片/多人合集/八木奈奈,佐佐木明希,浅野心等/2026-04-17.MIRD-277")
        self.assertTrue(fp3.endswith("/MIRD-277-CD1.mp4"))

    def test_v155_dirty_filename_parsing_and_subtitle_gate(self):
        from javorganizer.parser import parse_file

        cases = [
            ("wnz-237.www.98t.la@.mp4", "WNZ-237"),
            ("h_067natr00368.mp4", "NATR-368"),
            ("20120405NFDM-242.mp4", "NFDM-242"),
            ("mida-439hhb_60fps.mp4", "MIDA-439"),
            ("DVAJ-7590.11.2.mp4", "DVAJ-759"),
            ("MURIKURI-015.mp4", "MURIKURI-015"),
        ]
        for fname, exp in cases:
            p = parse_file(fname)
            self.assertIsNotNone(p, msg=fname)
            self.assertEqual(p.number, exp, msg=fname)

    def test_v156_scan_u115_manual_targets_staticmethod(self):
        from javorganizer import JavOrganizer

        root_dir = SimpleNamespace(type="dir", name="最近接收", path="/最近接收/", fileid="0")
        vid = SimpleNamespace(type="file", name="MIRD-277-CD1.mp4", path="/最近接收/MIRD-277-CD1.mp4", size=200 * 1024 * 1024)

        class FakeSC:
            def list_files(self, item, recursion=False):
                return [vid]

        res = JavOrganizer._scan_u115_manual_targets(FakeSC(), root_dir, "/最近接收", min_bytes=0)
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0][2].name, "MIRD-277-CD1.mp4")

    def test_v157_cloud115_nested_3_level_scan(self):
        from javorganizer.cloud115 import Cloud115Watcher

        with tempfile.TemporaryDirectory() as td:
            watcher = Cloud115Watcher(Path(td) / "c115.db")
            root_dir = SimpleNamespace(type="dir", name="最近接收", path="/最近接收/", fileid="0")
            lvl1 = SimpleNamespace(type="dir", name="合集", path="/最近接收/合集/", fileid="1")
            lvl2 = SimpleNamespace(type="dir", name="子分类", path="/最近接收/合集/子分类/", fileid="2")
            lvl3 = SimpleNamespace(type="dir", name="SNOS-472", path="/最近接收/合集/子分类/SNOS-472/", fileid="3")
            vid = SimpleNamespace(type="file", name="SNOS-472-LTX.mp4", path="/最近接收/合集/子分类/SNOS-472/SNOS-472-LTX.mp4", fileid="99", size=500 * 1024 * 1024)

            tree = {
                "0": [lvl1],
                "1": [lvl2],
                "2": [lvl3],
                "3": [vid],
            }

            class FakeSC:
                def get_item(self, fi):
                    return root_dir

                def list_files(self, item, recursion=False):
                    return tree.get(item.fileid, [])

            with patch("javorganizer.cloud115.time.sleep", return_value=None):
                res = watcher.scan_watch_dirs(
                    storagechain=FakeSC(),
                    watch_dirs=["/最近接收"],
                    exclude_dirs=[],
                    storage_name="115网盘Plus",
                )
            self.assertEqual(len(res), 1)
            self.assertEqual(res[0][0].name, "SNOS-472-LTX.mp4")
            self.assertEqual(res[0][2].name, "SNOS-472")

    def test_v158_cloud115_dfs_batch_limit(self):
        from javorganizer.cloud115 import Cloud115Watcher

        with tempfile.TemporaryDirectory() as td:
            watcher = Cloud115Watcher(Path(td) / "c115.db")
            root_dir = SimpleNamespace(type="dir", name="最近接收", path="/最近接收/", fileid="0")
            sub_dirs = [
                SimpleNamespace(type="dir", name=f"DIR-{i}", path=f"/最近接收/DIR-{i}/", fileid=f"d{i}")
                for i in range(1, 20)
            ]
            tree = {"0": sub_dirs}
            for i in range(1, 20):
                tree[f"d{i}"] = [
                    SimpleNamespace(
                        type="file",
                        name=f"SNOS-{100+i}-LTX.mp4",
                        path=f"/最近接收/DIR-{i}/SNOS-{100+i}-LTX.mp4",
                        fileid=f"f{i}",
                        size=500 * 1024 * 1024,
                    )
                ]
            listed = []

            class FakeSC:
                def get_item(self, fi):
                    return root_dir

                def list_files(self, item, recursion=False):
                    listed.append(item.fileid)
                    return tree.get(item.fileid, [])

            with patch("javorganizer.cloud115.time.sleep", return_value=None):
                res = watcher.scan_watch_dirs(
                    storagechain=FakeSC(),
                    watch_dirs=["/最近接收"],
                    exclude_dirs=[],
                    storage_name="115网盘Plus",
                    max_candidates=5,
                    max_dirs=100,
                )
            self.assertEqual(len(res), 5)
            self.assertTrue(watcher.last_scan_truncated)
            self.assertLessEqual(len(listed), 7)

    def test_v159_cloud115_empty_dir_skip_cache(self):
        from javorganizer.cloud115 import Cloud115Watcher

        with tempfile.TemporaryDirectory() as td:
            watcher = Cloud115Watcher(Path(td) / "c115.db")
            root_dir = SimpleNamespace(type="dir", name="最近接收", path="/最近接收/", fileid="0")
            empty_d1 = SimpleNamespace(type="dir", name="EMPTY-1", path="/最近接收/EMPTY-1/", fileid="e1")
            empty_d2 = SimpleNamespace(type="dir", name="EMPTY-2", path="/最近接收/EMPTY-2/", fileid="e2")
            real_d3 = SimpleNamespace(type="dir", name="NEW-3", path="/最近接收/NEW-3/", fileid="n3")
            vid = SimpleNamespace(
                type="file", name="SNOS-999-LTX.mp4",
                path="/最近接收/NEW-3/SNOS-999-LTX.mp4", fileid="v3", size=500 * 1024 * 1024,
            )
            tree = {"0": [empty_d1, empty_d2, real_d3], "e1": [], "e2": [], "n3": [vid]}
            listed = []

            class FakeSC:
                def get_item(self, fi):
                    return root_dir

                def list_files(self, item, recursion=False):
                    listed.append(item.fileid)
                    return tree.get(item.fileid, [])

            with patch("javorganizer.cloud115.time.sleep", return_value=None):
                res1 = watcher.scan_watch_dirs(
                    storagechain=FakeSC(), watch_dirs=["/最近接收"], exclude_dirs=[],
                    storage_name="115网盘Plus", max_dirs=3,
                )
            self.assertEqual(res1, [])
            self.assertTrue(watcher.last_scan_truncated)
            self.assertEqual(listed, ["0", "e1", "e2"])

            # Round 2 skips cached e1 & e2 and immediately discovers NEW-3!
            listed.clear()
            with patch("javorganizer.cloud115.time.sleep", return_value=None):
                res2 = watcher.scan_watch_dirs(
                    storagechain=FakeSC(), watch_dirs=["/最近接收"], exclude_dirs=[],
                    storage_name="115网盘Plus", max_dirs=3,
                )
            self.assertEqual(len(res2), 1)
            self.assertEqual(res2[0][0].name, "SNOS-999-LTX.mp4")
            self.assertEqual(listed, ["0", "n3"])

    def test_v1510_skip_cache_persists_across_watcher_restart(self):
        from javorganizer.cloud115 import Cloud115Watcher

        with tempfile.TemporaryDirectory() as td:
            dbp = Path(td) / "c115.db"
            root_dir = SimpleNamespace(type="dir", name="最近接收", path="/最近接收/", fileid="0")
            empty_d1 = SimpleNamespace(type="dir", name="EMPTY-1", path="/最近接收/EMPTY-1/", fileid="e1")
            empty_d2 = SimpleNamespace(type="dir", name="EMPTY-2", path="/最近接收/EMPTY-2/", fileid="e2")
            real_d3 = SimpleNamespace(type="dir", name="NEW-3", path="/最近接收/NEW-3/", fileid="n3")
            vid = SimpleNamespace(
                type="file", name="SNOS-999-LTX.mp4",
                path="/最近接收/NEW-3/SNOS-999-LTX.mp4", fileid="v3", size=500 * 1024 * 1024,
            )
            tree = {"0": [empty_d1, empty_d2, real_d3], "e1": [], "e2": [], "n3": [vid]}

            class FakeSC:
                def __init__(self):
                    self.listed = []

                def get_item(self, fi):
                    return root_dir

                def list_files(self, item, recursion=False):
                    self.listed.append(item.fileid)
                    return tree.get(item.fileid, [])

            w1 = Cloud115Watcher(dbp)
            sc1 = FakeSC()
            with patch("javorganizer.cloud115.time.sleep", return_value=None):
                res1 = w1.scan_watch_dirs(
                    storagechain=sc1, watch_dirs=["/最近接收"], exclude_dirs=[],
                    storage_name="115网盘Plus", max_dirs=3,
                )
            self.assertEqual(res1, [])
            self.assertEqual(w1.last_scan_stop_reason, "dirs")
            self.assertEqual(sc1.listed, ["0", "e1", "e2"])
            persisted = w1._load_persisted_skip_cache()
            self.assertIn("115网盘Plus:e1", persisted)
            self.assertIn("115网盘Plus:e2", persisted)

            # Simulated hot reload/restart: a brand-new watcher instance loads persisted cache and skips old dirs
            w2 = Cloud115Watcher(dbp)
            sc2 = FakeSC()
            with patch("javorganizer.cloud115.time.sleep", return_value=None):
                res2 = w2.scan_watch_dirs(
                    storagechain=sc2, watch_dirs=["/最近接收"], exclude_dirs=[],
                    storage_name="115网盘Plus", max_dirs=3,
                )
            self.assertEqual(len(res2), 1)
            self.assertEqual(res2[0][0].name, "SNOS-999-LTX.mp4")
            self.assertEqual(sc2.listed, ["0", "n3"])
            self.assertFalse(w2.last_scan_truncated)

    def test_v1510_skip_cache_ready_and_cooldown_state_persist(self):
        from javorganizer.cloud115 import Cloud115Watcher

        with tempfile.TemporaryDirectory() as td:
            dbp = Path(td) / "c115.db"
            w = Cloud115Watcher(dbp)
            self.assertFalse(w.is_skip_cache_ready())
            self.assertEqual(w.risk_cooldown_remaining(), 0)
            w.set_skip_cache_ready(True)
            w.extend_risk_cooldown(1800)
            self.assertGreater(w.risk_cooldown_remaining(), 1700)
            w2 = Cloud115Watcher(dbp)
            self.assertTrue(w2.is_skip_cache_ready())
            self.assertGreater(w2.risk_cooldown_remaining(), 1700)
            w2._set_state("risk_cooldown_until", "1")
            self.assertEqual(w2.risk_cooldown_remaining(), 0)
            self.assertEqual(w2._get_state("risk_cooldown_until"), "0")

    def test_v1510_cloud115_cooldown_guard_and_silent_prewarm(self):
        from javorganizer import JavOrganizer
        from javorganizer.cloud115 import Cloud115Watcher

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            plugin = JavOrganizer.__new__(JavOrganizer)
            plugin._data_dir = root
            plugin._history_db = root / "history.db"
            plugin._init_history_db()
            plugin._watcher = Cloud115Watcher(root / "cloud115.db")
            plugin._scan_lock = threading.Lock()
            plugin._last_115_full_scan = 0.0
            plugin._enabled = True
            plugin._config = {"cloud115_enabled": True, "target_storage": "115网盘Plus", "cloud115_watch_dirs": ["/最近接收"]}
            plugin._scraper = MagicMock()
            plugin._translator = MagicMock()
            plugin._sub_finder = MagicMock()
            sent = []
            scanned = []

            def fake_scan(*args, **kwargs):
                scanned.append(1)
                plugin._watcher.last_scan_truncated = False
                plugin._watcher.last_scan_stop_reason = ""
                return []

            plugin._watcher.set_skip_cache_ready(True)
            plugin._watcher.extend_risk_cooldown(1800)
            with patch("javorganizer.StorageChain", return_value=MagicMock()), \
                 patch.object(plugin, "_get_cloud_oper", return_value=MagicMock()), \
                 patch.object(plugin._watcher, "scan_watch_dirs", side_effect=fake_scan), \
                 patch.object(plugin, "_send_plugin_notify", side_effect=lambda *a, **k: sent.append(a)):
                r1 = plugin.run_cloud115_watch(force=True)
            self.assertTrue(r1.get("skipped"))
            self.assertEqual(r1.get("reason"), "risk_cooldown")
            self.assertEqual(scanned, [])
            self.assertEqual(sent, [])

            # Cooldown active but persisted cache not ready yet -> silently pre-scan only, no notify, no moves
            plugin._watcher.set_skip_cache_ready(False)
            plugin._watcher.extend_risk_cooldown(1800)
            with patch("javorganizer.StorageChain", return_value=MagicMock()), \
                 patch.object(plugin, "_get_cloud_oper", return_value=MagicMock()), \
                 patch.object(plugin._watcher, "scan_watch_dirs", side_effect=fake_scan), \
                 patch.object(plugin, "_send_plugin_notify", side_effect=lambda *a, **k: sent.append(a)):
                r2 = plugin.run_cloud115_watch(force=True)
            self.assertTrue(r2.get("skipped"))
            self.assertEqual(r2.get("reason"), "risk_cooldown_cache_build")
            self.assertEqual(len(scanned), 1)
            self.assertTrue(plugin._watcher.is_skip_cache_ready())
            self.assertEqual(sent, [])

    def test_v1510_risk_notify_persists_cooldown(self):
        from javorganizer import JavOrganizer
        from javorganizer.cloud115 import Cloud115Watcher

        with tempfile.TemporaryDirectory() as td:
            plugin = JavOrganizer.__new__(JavOrganizer)
            plugin._watcher = Cloud115Watcher(Path(td) / "c115.db")
            with patch.object(plugin, "_send_plugin_notify"):
                plugin._notify_115_risk_cooldown("115转存", 1800, "• 测试")
            self.assertGreater(plugin._watcher.risk_cooldown_remaining(), 1700)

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
            plugin = object.__new__(JavOrganizer); plugin._config = {}; plugin._ed2k = None; plugin._ed2k_download_secret = b'0' * 32; plugin._cleanup_lock = __import__('threading').Lock()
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

            plugin = object.__new__(JavOrganizer)
            plugin._enabled = True
            plugin._cleanup_lock = __import__('threading').Lock()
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
            plugin._get_qb_services = lambda allow_fallback_all=True: [("qb", qb)]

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


class TestGeminiFallbackV1512(unittest.TestCase):
    def _run_with_fake_genai(self, primary_model, side_effects):
        calls = []

        class FakeModels:
            def generate_content(self, **kwargs):
                calls.append(kwargs["model"])
                action = side_effects.pop(0)
                if isinstance(action, Exception):
                    raise action
                return action

        class FakeClient:
            def __init__(self, **kwargs):
                self.models = FakeModels()

        import types as _types
        fake_genai = _types.ModuleType("google.genai")
        fake_genai.Client = FakeClient
        fake_google = _types.ModuleType("google")
        fake_google.genai = fake_genai

        tr = Translator(provider="gemini", api_key="dummy-key", model=primary_model)
        with patch.dict(sys.modules, {"google": fake_google, "google.genai": fake_genai}),              patch.object(Translator, "_build_gemini_config", return_value=None):
            out = tr._translate_gemini("テスト")
        return out, calls, tr.last_ai_error

    def test_503_switches_hydrogen_to_35_flash(self):
        resp_ok = SimpleNamespace(text="测试译文")
        out, calls, err = self._run_with_fake_genai(
            "gemini-4-hydrogen",
            [RuntimeError("503 UNAVAILABLE: high demand"), resp_ok],
        )
        self.assertEqual(out, "测试译文")
        self.assertEqual(calls, ["gemini-4-hydrogen", "gemini-3.5-flash"])
        self.assertEqual(err, "")

    def test_429_switches_35_flash_to_hydrogen(self):
        resp_ok = SimpleNamespace(text="反向兜底译文")
        out, calls, err = self._run_with_fake_genai(
            "gemini-3.5-flash",
            [RuntimeError("429 RESOURCE_EXHAUSTED"), resp_ok],
        )
        self.assertEqual(out, "反向兜底译文")
        self.assertEqual(calls, ["gemini-3.5-flash", "gemini-4-hydrogen"])
        self.assertEqual(err, "")

    def test_401_does_not_fallback(self):
        out, calls, err = self._run_with_fake_genai(
            "gemini-4-hydrogen",
            [RuntimeError("401 UNAUTHENTICATED: API key not valid")],
        )
        self.assertEqual(out, "")
        self.assertEqual(calls, ["gemini-4-hydrogen"])
        self.assertIn("401", err)


class TestCloud115NoVideoCleanupAndSkipCacheV1513(unittest.TestCase):
    def test_no_video_folder_with_poster_nfo_txt_is_cleanable(self):
        from javorganizer.cloud115 import is_cleanable_watch_subfolder

        leftover_meta = [
            SimpleNamespace(name="poster.jpg", type="file", size=120_000),
            SimpleNamespace(name="VRKM-1077.nfo", type="file", size=2_048),
            SimpleNamespace(name="readme.txt", type="file", size=512),
            SimpleNamespace(name="VRKM-1077.torrent", type="file", size=10_000),
        ]
        self.assertTrue(is_cleanable_watch_subfolder("VRKM-1077", leftover_meta, clean_junk=True))
        self.assertFalse(is_cleanable_watch_subfolder("VRKM-1077", leftover_meta, clean_junk=False))

        # Must still protect folders containing a real subdir or any non-ad video
        with_real_subdir = leftover_meta + [SimpleNamespace(name="sub_part", type="dir", size=0)]
        self.assertFalse(is_cleanable_watch_subfolder("VRKM-1077", with_real_subdir, clean_junk=True))

        with_video = leftover_meta + [SimpleNamespace(name="VRKM-1077.mp4", type="file", size=200 * 1024 * 1024)]
        self.assertFalse(is_cleanable_watch_subfolder("VRKM-1077", with_video, clean_junk=True))

    def test_deep_exhausted_dir_cached_to_prevent_rescan_loop(self):
        from javorganizer.cloud115 import Cloud115Watcher

        with tempfile.TemporaryDirectory() as td:
            watcher = Cloud115Watcher(Path(td) / "cloud115.db")
            root = SimpleNamespace(name="最近接收", path="/最近接收", type="dir", fileid="r0")
            d1 = SimpleNamespace(name="ltx", path="/最近接收/ltx", type="dir", fileid="d1")
            d2 = SimpleNamespace(name="packA", path="/最近接收/ltx/packA", type="dir", fileid="d2")
            d3 = SimpleNamespace(name="deep3", path="/最近接收/ltx/packA/deep3", type="dir", fileid="d3")
            d4 = SimpleNamespace(name="deep4", path="/最近接收/ltx/packA/deep3/deep4", type="dir", fileid="d4")

            tree = {
                "r0": [d1],
                "d1": [d2],
                "d2": [d3],
                "d3": [d4],
            }
            calls = []

            class FakeSC:
                def get_item(self, fi):
                    return root

                def list_files(self, item, recursion=False):
                    calls.append(item.fileid)
                    return tree.get(item.fileid, [])

            sc = FakeSC()
            with patch("javorganizer.cloud115.time.sleep", return_value=None):
                c1 = watcher.scan_watch_dirs(sc, ["/最近接收"], [], storage_name="115网盘Plus", max_depth=3)
                self.assertEqual(c1, [])
                self.assertIn("d3", calls)
                # Second scan: d3 (at max_depth=3) must be skipped from cache, and d2 then has no pending children and gets cached too
                calls.clear()
                c2 = watcher.scan_watch_dirs(sc, ["/最近接收"], [], storage_name="115网盘Plus", max_depth=3)
                self.assertEqual(c2, [])
                self.assertNotIn("d3", calls)
                # Third scan: both d2 and d3 skipped; only root and d1 (depth=1) are listed
                calls.clear()
                c3 = watcher.scan_watch_dirs(sc, ["/最近接收"], [], storage_name="115网盘Plus", max_depth=3)
                self.assertEqual(c3, [])
                self.assertEqual(calls, ["r0", "d1"])


class TestUpstreamV156V157MergeV1515(unittest.TestCase):
    def test_stranded_rescue_requires_explicit_switch(self):
        from javorganizer import JavOrganizer
        plugin = JavOrganizer.__new__(JavOrganizer)
        plugin._enabled = True
        plugin._config = {
            "enabled": True,
            "local_watch_enabled": False,
            "watch_local_dirs": "/pt/jav",
            "cloud115_enabled": False,
            "qb_auto_clean_enabled": False,
            "dict_pack_enabled": False,
            "stranded_rescue_enabled": False,
        }
        ids_off = [s["id"] for s in plugin.get_service()]
        self.assertNotIn("JavOrganizerStrandedRescue", ids_off)

        plugin._config["stranded_rescue_enabled"] = True
        ids_on = [s["id"] for s in plugin.get_service()]
        self.assertIn("JavOrganizerStrandedRescue", ids_on)

    def test_form_exposes_force_redownload_sub_and_stranded_rescue(self):
        from javorganizer import JavOrganizer
        plugin = JavOrganizer.__new__(JavOrganizer)
        plugin._enabled = True
        plugin._config = {"target_storage": "u115"}
        with patch.object(JavOrganizer, "_fetch_u115_dir_options", return_value=[]), \
             patch.object(JavOrganizer, "_fetch_qb_downloader_options", return_value=[]), \
             patch.object(JavOrganizer, "_fetch_storage_options", return_value=[]):
            form, defaults = plugin.get_form()
        form_str = str(form)
        self.assertIn("manual_rescrape_force_redownload_sub", form_str)
        self.assertIn("stranded_rescue_enabled", form_str)
        self.assertFalse(defaults["manual_rescrape_force_redownload_sub"])
        self.assertFalse(defaults["stranded_rescue_enabled"])
