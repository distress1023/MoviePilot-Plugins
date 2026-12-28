"""Regression tests for SequelCalendar v1.7.1 Emby-confirmed owned cleanup."""
from __future__ import annotations

import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parent.parent
PLUGINS_ROOT = REPO_ROOT / "plugins.v3"
if str(PLUGINS_ROOT) not in sys.path:
    sys.path.insert(0, str(PLUGINS_ROOT))

from sequelcalendar import SequelCalendar  # noqa: E402
from sequelcalendar.emby_reader import DEFAULT_TRACKED_LIBRARIES  # noqa: E402
from sequelcalendar.feeds import settings  # noqa: E402
from sequelcalendar.scanner import SequelScanner, build_owned_item_keys  # noqa: E402
from sequelcalendar.store import SequelStore  # noqa: E402

NOW_DATE = "2026-09-16"


def make_item(key, **extra):
    is_tv = key.startswith("tv:")
    parts = key.split(":")
    tid = int(parts[1])
    season = int(parts[2][1:]) if is_tv else 0
    base = {
        "item_key": key,
        "media_type": "tv" if is_tv else "movie",
        "tmdb_id": tid,
        "season_number": season,
        "title": extra.pop("title", f"Title {key}"),
        "season_name": f"第 {season} 季" if is_tv else "",
        "original_title": "",
        "release_date": extra.pop("release_date", NOW_DATE),
        "year": "2026",
        "status": "已上映",
        "poster_path": "/poster.jpg",
        "vote_average": 7.0,
        "overview": "",
        "episode_count": 0,
        "collection_name": "",
        "source_library": "外语剧集" if is_tv else "外语影片",
        "source_titles": "",
        "bucket": extra.pop("bucket", "released"),
        "origin": extra.pop("origin", "sequel"),
        "rel_type": "",
        "relation_label": "",
        "family_key": extra.pop("family_key", f"tv:{tid}" if is_tv else f"collection:{tid}"),
        "family_name": "Family",
        "vote_count": 100,
        "popularity": 1.0,
        "digital_date": "",
    }
    base.update(extra)
    return base


class FakeTmdbApi:
    def __init__(self, tv_infos=None, movie_infos=None, collections=None):
        self.tv_infos = dict(tv_infos or {})
        self.movie_infos = dict(movie_infos or {})
        self.collections = dict(collections or {})
        self.fail_ids = set()

    def get_info(self, mtype, tmdbid):
        tid = int(tmdbid)
        if tid in self.fail_ids:
            return None
        mval = str(getattr(mtype, "value", mtype) or "")
        if "电视" in mval or mval.lower() in ("tv", "mediatype.tv"):
            return self.tv_infos.get(tid)
        return self.movie_infos.get(tid)

    def get_collection(self, cid):
        return self.collections.get(int(cid), [])


def series_info(tid, name, seasons):
    return {
        "id": tid,
        "name": name,
        "original_name": name,
        "status": "Returning Series",
        "poster_path": f"/{tid}.jpg",
        "vote_average": 8.0,
        "seasons": [
            {
                "season_number": n,
                "name": f"第 {n} 季",
                "air_date": day,
                "episode_count": 6,
                "poster_path": f"/{tid}-s{n}.jpg",
                "overview": "",
            }
            for n, day in seasons
        ],
    }


class FakeEmbyReader:
    def __init__(self, movies=None, shows=None, matched=None, truncate=False):
        self.movies = list(movies or [])
        self.shows = list(shows or [])
        self.matched = matched
        self.truncate = truncate
        self.plugin = None

    def _get_json(self, path, params=None):
        if self.truncate:
            return None
        return {"Items": []}

    def load_libraries_snapshot(self, libraries):
        if self.truncate:
            self._get_json("Users/u/Items", {"StartIndex": 0, "Limit": 300})
        return (
            [dict(x) for x in self.movies],
            [dict(x, owned_seasons=list(x.get("owned_seasons") or [])) for x in self.shows],
            list(self.matched if self.matched is not None else libraries),
        )


def make_plugin(td, store):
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
    plugin._sync_flags = lambda: ({}, 0)
    plugin.get_data_path = lambda: td
    return plugin


class TestOwnedCleanup(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        self.store = SequelStore(Path(self.tmp) / "sc.db")

    def test_missed_tmdb_removes_confirmed_owned_and_keeps_unknown(self):
        api = FakeTmdbApi(
            tv_infos={
                95480: series_info(95480, "流人", [
                    (1, "2022-04-01"), (2, "2022-12-01"), (3, "2023-12-01"),
                    (4, "2024-09-01"), (5, "2025-09-01"), (6, "2026-09-16"),
                    (7, "2027-10-01"),
                ]),
                777: series_info(777, "另一部剧", [(1, "2025-01-01"), (2, "2026-01-01")]),
            },
            movie_infos={
                693134: {"id": 693134, "title": "沙丘2", "release_date": "2024-02-27",
                         "belongs_to_collection": {"id": 1458846, "name": "系列"}},
                1457866: {"id": 1457866, "title": "克里夫·布斯的惊险再冒险", "release_date": "2026-11-24",
                          "belongs_to_collection": {"id": 1458846, "name": "系列"}},
            },
            collections={
                1458846: [
                    {"id": 693134, "title": "沙丘2", "release_date": "2024-02-27", "poster_path": "/2.jpg",
                     "vote_average": 8.0, "overview": ""},
                    {"id": 1457866, "title": "克里夫·布斯的惊险再冒险", "release_date": "2026-11-24",
                     "poster_path": "/c.jpg", "vote_average": 7.0, "overview": ""},
                ],
            },
        )
        scanner = SequelScanner(store=self.store, tmdb_api=api, max_workers=1)
        base_movies = [{"tmdb_id": 693134, "title": "沙丘2", "year": "2024",
                        "premiere_date": "2024-02-27", "library": "外语影片"}]
        base_series = [
            {"tmdb_id": 95480, "title": "流人", "year": "2022", "library": "外语剧集",
             "owned_seasons": [1, 2, 3, 4, 5]},
            {"tmdb_id": 777, "title": "另一部剧", "year": "2025", "library": "外语剧集",
             "owned_seasons": [1]},
        ]
        first = scanner.scan(base_movies, base_series, {})
        self.assertEqual(first["tmdb_misses"], 0)
        self.assertEqual(first["owned_removed"], 0)
        for key in ("tv:95480:s6", "tv:95480:s7", "tv:777:s2", "movie:1457866"):
            self.assertIsNotNone(self.store.get_item(key), key)
        with self.store._lock:
            conn = self.store._connect()
            conn.execute("INSERT OR IGNORE INTO pending_dates(item_key) VALUES('tv:95480:s6')")
            conn.execute("INSERT OR IGNORE INTO pending_dates(item_key) VALUES('tv:777:s2')")
            conn.commit()
            conn.close()
        before_rev = int(self.store.snapshot()["revision"])
        before_released = self.store.get_faceted_counts(tab="released")["tab_counts"]["released"]

        # Emby now confirms S06 and the movie; five TMDB reads fail this round.
        api.fail_ids = {777, 1001, 1002, 1003, 1004}
        movies = base_movies + [{"tmdb_id": 1457866, "title": "克里夫·布斯的惊险再冒险", "year": "2026",
                                 "premiere_date": "2026-11-24", "library": "外语影片"}]
        movies += [{"tmdb_id": n, "title": f"缺失 {n}", "year": "2026", "premiere_date": "2026-01-01",
                    "library": "外语影片"} for n in (1001, 1002, 1003, 1004)]
        series = [
            {"tmdb_id": 95480, "title": "流人", "year": "2022", "library": "外语剧集",
             "owned_seasons": [1, 2, 3, 4, 5, 6]},
            {"tmdb_id": 777, "title": "另一部剧", "year": "2025", "library": "外语剧集",
             "owned_seasons": [1]},
        ]
        owned = {(kind, int(i["tmdb_id"])) for kind, items in (("movie", movies), ("tv", series)) for i in items}
        owned_keys = build_owned_item_keys(movies, series)
        summary = scanner.scan(
            movies, series, {}, owned=owned, owned_keys=owned_keys, force_refresh_tmdb=True
        )

        self.assertIsNone(self.store.get_item("tv:95480:s6"))
        self.assertIsNone(self.store.get_item("movie:1457866"))
        self.assertIsNotNone(self.store.get_item("tv:95480:s7"))
        self.assertIsNotNone(self.store.get_item("tv:777:s2"))
        self.assertEqual(summary["tmdb_misses"], 5)
        self.assertEqual(summary["owned_removed"], 2)
        self.assertNotIn("tv:95480:s6", {x["item_key"] for x in summary["new_items"]})
        logs = "\n".join(x["message"] for x in self.store.list_logs(100))
        self.assertIn("TMDB 有 5 次读取不完整，保留上轮未命中条目", logs)
        self.assertIn("待补齐核对：Emby 确认已入库撤下 2 条，TMDB 缺失 5 条", logs)
        pending_keys = {x["item_key"] for x in self.store.pending_dates()}
        self.assertNotIn("tv:95480:s6", pending_keys)
        self.assertIn("tv:777:s2", pending_keys)
        with self.store.reader() as conn:
            self.assertFalse(conn.execute(
                "SELECT 1 FROM pending_dates WHERE item_key='tv:95480:s6'"
            ).fetchone())
        snap = self.store.snapshot()
        self.assertGreater(int(snap["revision"]), before_rev)
        self.assertNotIn("tv:95480:s6", {x["item_key"] for x in snap["items"]})
        self.assertNotIn("movie:1457866", {x["item_key"] for x in snap["items"]})
        self.assertEqual(
            self.store.get_faceted_counts(tab="released")["tab_counts"]["released"],
            before_released - 2,
        )

    def test_exact_keys_cross_library_gaps_and_same_numeric_id(self):
        keys = build_owned_item_keys(
            [{"tmdb_id": 7}, {"tmdb_id": 0}, {"tmdb_id": "bad"}, {}],
            [
                {"tmdb_id": 7, "owned_seasons": [1, 3, 0, -2]},
                {"tmdb_id": 7, "owned_seasons": [4, 3]},
                {"tmdb_id": 8, "owned_seasons": [0]},
            ],
        )
        self.assertEqual(keys, {"movie:7", "tv:7:s1", "tv:7:s3", "tv:7:s4"})

        self.store.sync_sequel_items([
            make_item("tv:7:s1"), make_item("tv:7:s2"), make_item("tv:7:s3"),
            make_item("tv:7:s5"), make_item("movie:7"), make_item("movie:8"),
        ], {})
        self.store.sync_sequel_items([make_item("movie:9", origin="related")], {}, origin="related")
        owned_keys = keys | {"movie:8", "movie:9"}
        stats = {}
        _, total = self.store.sync_sequel_items(
            [], {}, prune_missing=False, owned_keys=owned_keys, stats=stats
        )
        self.assertEqual(stats["owned_removed"], 4)
        self.assertEqual(total, 2)
        for key in ("tv:7:s1", "tv:7:s3", "movie:7", "movie:8"):
            self.assertIsNone(self.store.get_item(key), key)
        for key in ("tv:7:s2", "tv:7:s5", "movie:9"):
            self.assertIsNotNone(self.store.get_item(key), key)
        self.assertEqual(self.store.get_item("movie:9")["origin"], "related")
        rev = self.store.snapshot()["revision"]
        stats2 = {}
        self.store.sync_sequel_items(
            [], {}, prune_missing=False, owned_keys=owned_keys, stats=stats2
        )
        self.assertEqual(stats2["owned_removed"], 0)
        self.assertEqual(self.store.snapshot()["revision"], rev)
        self.assertIsNotNone(self.store.get_item("tv:7:s2"))

    def test_preserves_ignored_subscribed_muted_and_extras(self):
        items = [make_item(f"movie:{n}", family_key=f"collection:{n}") for n in range(101, 109)]
        self.store.sync_sequel_items(items, {})
        self.store.set_ignored("movie:102", True)
        self.store.set_subscribed("movie:103", 88)
        self.store.mute_family("collection:104", "Muted", True)
        self.store.set_ignored("movie:106", True)
        self.store.set_subscribed("movie:107", 89)
        self.store.mute_family("collection:108", "Muted stale", True)
        with self.store._lock:
            conn = self.store._connect()
            conn.executemany(
                "INSERT OR IGNORE INTO pending_dates(item_key) VALUES(?)",
                [(f"movie:{n}",) for n in (101, 102, 103, 104)],
            )
            conn.commit()
            conn.close()
        extras = [make_item(f"movie:{n}", origin="related", family_key=f"collection:{n}") for n in range(201, 205)]
        self.store.sync_sequel_items(extras, {}, origin="related")
        self.store.set_ignored("movie:202", True)
        self.store.set_subscribed("movie:203", 90)
        self.store.mute_family("collection:204", "Muted extra", True)
        self.store.remove_owned_extras({("movie", 201), ("movie", 202), ("movie", 203), ("movie", 204)})
        self.assertIsNone(self.store.get_item("movie:201"))
        self.assertEqual(self.store.get_item("movie:202")["is_ignored"], 1)
        self.assertEqual(self.store.get_item("movie:203")["subscribe_id"], 90)
        self.assertIsNotNone(self.store.get_item("movie:204"))

        stats = {}
        self.store.sync_sequel_items(
            [], {}, prune_missing=True,
            owned_keys={f"movie:{n}" for n in range(101, 105)}, stats=stats,
        )
        self.assertEqual(stats["owned_removed"], 1)
        self.assertIsNone(self.store.get_item("movie:101"))
        self.assertIsNone(self.store.get_item("movie:105"))
        self.assertEqual(self.store.get_item("movie:102")["is_ignored"], 1)
        self.assertEqual(self.store.get_item("movie:103")["is_subscribed"], 1)
        self.assertEqual(self.store.get_item("movie:103")["subscribe_id"], 88)
        self.assertIsNotNone(self.store.get_item("movie:104"))
        self.assertEqual(self.store.get_item("movie:106")["is_ignored"], 1)
        self.assertEqual(self.store.get_item("movie:107")["is_subscribed"], 1)
        self.assertEqual(self.store.get_item("movie:107")["subscribe_id"], 89)
        self.assertIsNotNone(self.store.get_item("movie:108"))
        muted = self.store.snapshot()["muted"]
        self.assertIn("collection:104", muted)
        self.assertIn("collection:108", muted)
        self.assertIn("collection:204", muted)
        self.assertEqual(
            [x["item_key"] for x in self.store.pending_dates()],
            [],
        )
        counts = self.store.get_faceted_counts()["tab_counts"]
        # Owned rows (103 subscribed, 104 unsubscribed) no longer contribute to total;
        # muted rows count as ignored like the frontend; unowned 107/203 stay visible.
        self.assertEqual(counts["total"], 2)
        self.assertEqual(counts["ignored"], 6)
        self.assertEqual(counts["subscribed"], 3)
        self.assertEqual(self.store.query_items(tab="calendar", page_size=0)[1], 2)
        self.assertEqual(self.store.query_items(tab="ignored", page_size=0)[1], 6)
        self.assertEqual(self.store.query_items(tab="subscribed", page_size=0)[1], 3)

    def test_aborted_scan_keeps_owned_and_zero_miss_repeat_is_idempotent(self):
        self.store.sync_sequel_items([
            make_item("tv:95480:s6", title="流人"),
            make_item("movie:1457866", title="克里夫·布斯"),
        ], {})
        api = FakeTmdbApi(
            tv_infos={95480: series_info(95480, "流人", [
                (1, "2022-04-01"), (2, "2022-12-01"), (3, "2023-12-01"),
                (4, "2024-09-01"), (5, "2025-09-01"), (6, "2026-09-16"), (7, "2027-10-01"),
            ])},
        )
        scanner = SequelScanner(store=self.store, tmdb_api=api, max_workers=1)
        owned_keys = {"tv:95480:s1", "tv:95480:s2", "tv:95480:s3", "tv:95480:s4",
                      "tv:95480:s5", "tv:95480:s6", "movie:1457866"}
        aborted = scanner.scan([], [], {}, owned_keys=owned_keys, should_stop=lambda: True)
        self.assertTrue(aborted["aborted"])
        self.assertEqual(aborted["owned_removed"], 0)
        self.assertIsNotNone(self.store.get_item("tv:95480:s6"))
        self.assertIsNotNone(self.store.get_item("movie:1457866"))
        self.assertIn(
            "扫描已中止，未按 Emby 快照撤下待补齐条目",
            "\n".join(x["message"] for x in self.store.list_logs(50)),
        )

        series = [{"tmdb_id": 95480, "title": "流人", "year": "2022", "library": "外语剧集",
                   "owned_seasons": [1, 2, 3, 4, 5, 6]}]
        owned = {(kind, int(i["tmdb_id"])) for kind, items in (("movie", []), ("tv", series)) for i in items}
        first = scanner.scan([], series, {}, owned=owned, owned_keys=owned_keys)
        self.assertEqual((first["tmdb_misses"], first["owned_removed"]), (0, 2))
        self.assertIsNone(self.store.get_item("tv:95480:s6"))
        self.assertIsNone(self.store.get_item("movie:1457866"))
        self.assertEqual({x["item_key"] for x in self.store.snapshot()["items"]}, {"tv:95480:s7"})
        rev = self.store.snapshot()["revision"]
        second = scanner.scan([], series, {}, owned=owned, owned_keys=owned_keys)
        self.assertEqual((second["tmdb_misses"], second["owned_removed"]), (0, 0))
        self.assertEqual({x["item_key"] for x in self.store.snapshot()["items"]}, {"tv:95480:s7"})
        self.assertEqual(self.store.snapshot()["revision"], rev)

    def test_scan_body_builds_keys_from_full_emby_snapshot_and_never_subscribes(self):
        self.store.sync_sequel_items([
            make_item("tv:95480:s6", title="流人"),
            make_item("movie:1457866", title="克里夫·布斯的惊险再冒险"),
        ], {})
        plugin = make_plugin(self.tmp, self.store)
        plugin._libraries = ["外语剧集"]
        reader = FakeEmbyReader(
            movies=[{"tmdb_id": 1457866, "title": "克里夫·布斯的惊险再冒险", "library": "外语影片",
                     "premiere_date": "2026-11-24"}],
            shows=[{"tmdb_id": 95480, "title": "流人", "library": "动画剧集",
                    "owned_seasons": [1, 2, 3, 4, 5, 6]}],
            matched=list(DEFAULT_TRACKED_LIBRARIES),
        )
        with patch("sequelcalendar.EmbyLibraryReader.from_moviepilot", return_value=reader), \
                patch("sequelcalendar.scanner.SequelScanner._get_tmdb", return_value=FakeTmdbApi()), \
                patch("sequelcalendar.SubscribeChain") as chain:
            summary = plugin._scan_body(self.store, False, True)
        chain.assert_not_called()
        self.assertEqual(summary["owned_removed"], 2)
        self.assertIsNone(self.store.get_item("tv:95480:s6"))
        self.assertIsNone(self.store.get_item("movie:1457866"))
        self.assertEqual(self.store.get_meta_json("last_summary")["owned_removed"], 2)
        self.assertEqual(self.store.get_faceted_counts()["tab_counts"]["total"], 0)

    def test_scan_body_emby_failures_and_incomplete_libraries_never_prune(self):
        self.store.sync_sequel_items([make_item("tv:95480:s6", title="流人")], {})
        plugin = make_plugin(self.tmp, self.store)
        with patch("sequelcalendar.EmbyLibraryReader.from_moviepilot", return_value=None):
            failed = plugin._scan_body(self.store, False, False)
        self.assertIn("error", failed)
        self.assertIsNotNone(self.store.get_item("tv:95480:s6"))

        incomplete = FakeEmbyReader(movies=[], shows=[], matched=["外语影片"])
        with patch("sequelcalendar.EmbyLibraryReader.from_moviepilot", return_value=incomplete):
            result = plugin._scan_body(self.store, False, False)
        self.assertIn("error", result)
        self.assertIsNotNone(self.store.get_item("tv:95480:s6"))

        truncated = FakeEmbyReader(truncate=True)
        with patch("sequelcalendar.EmbyLibraryReader.from_moviepilot", return_value=truncated):
            result = plugin._scan_body(self.store, False, False)
        self.assertIn("error", result)
        self.assertIsNotNone(self.store.get_item("tv:95480:s6"))

        plugin._stop_event.set()
        result = plugin._scan_body(self.store, False, False)
        self.assertTrue(result.get("aborted"))
        self.assertIsNotNone(self.store.get_item("tv:95480:s6"))

    def test_release_metadata_matches_v180(self):
        pkg = json.loads((REPO_ROOT / "package.v3.json").read_text(encoding="utf-8"))
        self.assertEqual(pkg["SequelCalendar"]["version"], "1.8.0")
        self.assertEqual(SequelCalendar.plugin_version, "1.8.0")
        self.assertIn("v1.8.0", pkg["SequelCalendar"]["history"])
        front = json.loads((PLUGINS_ROOT / "sequelcalendar" / "package.json").read_text(encoding="utf-8"))
        self.assertEqual(front["version"], "1.8.0")


if __name__ == "__main__":
    unittest.main()
