"""Regression tests for SequelCalendar v1.7.2 owned + subscribed display rules."""
from __future__ import annotations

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
from sequelcalendar.scanner import SequelScanner  # noqa: E402
from sequelcalendar.store import SequelStore  # noqa: E402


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
        "release_date": extra.pop("release_date", "2026-09-16"),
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
    def __init__(self, tv_infos=None, movie_infos=None):
        self.tv_infos = dict(tv_infos or {})
        self.movie_infos = dict(movie_infos or {})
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
        return []


class FakeEmbyReader:
    def __init__(self, movies=None, shows=None, matched=None):
        self.movies = list(movies or [])
        self.shows = list(shows or [])
        self.matched = matched

    def _get_json(self, path, params=None):
        return {"Items": []}

    def load_libraries_snapshot(self, libraries):
        return (
            [dict(x) for x in self.movies],
            [dict(x, owned_seasons=list(x.get("owned_seasons") or [])) for x in self.shows],
            list(self.matched if self.matched is not None else libraries),
        )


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
    plugin._sync_flags = lambda: ({}, 0)
    return plugin


class TestOwnedDisplayRules(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = SequelStore(Path(tmp.name) / "sc.db")
        self.active = {
            "tv:95480:s6": 601,
            "movie:1457866": 602,
            "tv:888:s1": 603,
            "movie:700": 604,
            "movie:702": 605,
            "tv:555:s1": 606,
        }
        self.owned = {"tv:95480:s6", "movie:1457866", "tv:888:s1", "movie:700", "movie:702"}
        self.items = [
            make_item("tv:95480:s6", title="流人", bucket="released", source_library="外语剧集"),
            make_item("tv:95480:s7", title="流人", bucket="upcoming", source_library="外语剧集",
                      release_date="2027-10-01"),
            make_item("movie:1457866", title="克里夫·布斯", bucket="released", source_library="外语影片"),
            make_item("tv:888:s1", title="衍生剧", bucket="released", source_library="外语剧集",
                      origin="related", family_key="tv:95480"),
            make_item("movie:700", title="新片已入库", bucket="released", source_library="外语影片",
                      origin="premiere", family_key=""),
            make_item("movie:702", title="新片待映已入库", bucket="upcoming", source_library="外语影片",
                      origin="premiere", family_key="", release_date="2027-02-02"),
            make_item("movie:701", title="新片待映未入库", bucket="upcoming", source_library="外语影片",
                      origin="premiere", family_key="", release_date="2027-03-03"),
            make_item("tv:555:s1", title="未入库已订阅", bucket="released", source_library="外语剧集",
                      origin="related", family_key="tv:555"),
            make_item("tv:556:s1", title="未入库未订阅", bucket="released", source_library="外语剧集"),
        ]
        self.store.sync_sequel_items(self.items, self.active)
        self.stats = {}
        self.store.sync_sequel_items(
            [], {}, prune_missing=False, owned_keys=self.owned, stats=self.stats,
        )

    def snapshot_items(self):
        return {x["item_key"]: x for x in self.store.snapshot()["items"]}

    def test_snapshot_exposes_per_item_ownership_and_only_owned_removed_is_cleanup(self):
        items = self.snapshot_items()
        for key in self.owned:
            self.assertEqual(items[key]["is_owned"], 1, key)
            self.assertTrue(items[key]["owned"], key)
        for key in ("tv:95480:s7", "movie:701", "tv:555:s1", "tv:556:s1"):
            self.assertEqual(items[key]["is_owned"], 0, key)
            self.assertFalse(items[key]["owned"], key)
        self.assertEqual(self.stats["owned_changed"], 5)
        self.assertEqual(self.stats["owned_removed"], 0)
        # Owned subscribed rows remain in DB for the subscribed tab and detail pages.
        self.assertIsNotNone(self.store.get_item("tv:95480:s6"))
        self.assertIsNotNone(self.store.get_item("tv:888:s1"))
        self.assertIsNotNone(self.store.get_item("movie:700"))

    def test_queries_and_facets_put_owned_subscribed_only_in_subscribed(self):
        # Pending released / upcoming views exclude every owned row.
        released, n_rel = self.store.query_items(tab="released", page_size=0)
        upcoming, n_up = self.store.query_items(tab="upcoming", page_size=0)
        subscribed, n_sub = self.store.query_items(tab="subscribed", page_size=0)
        calendar, n_cal = self.store.query_items(tab="calendar", page_size=0)
        self.assertEqual({x["item_key"] for x in released}, {"tv:555:s1", "tv:556:s1"})
        self.assertEqual({x["item_key"] for x in upcoming}, {"movie:701", "tv:95480:s7"})
        self.assertEqual({x["item_key"] for x in subscribed}, set(self.active))
        self.assertEqual({x["item_key"] for x in calendar},
                         {"movie:701", "tv:555:s1", "tv:556:s1", "tv:95480:s7"})
        self.assertEqual((n_rel, n_up, n_sub, n_cal), (2, 2, 6, 4))
        for key in self.owned:
            self.assertNotIn(key, {x["item_key"] for x in released})
            self.assertNotIn(key, {x["item_key"] for x in upcoming})
            self.assertNotIn(key, {x["item_key"] for x in calendar})

        # Facet counts for the released tab: tv filter and 外语剧集 library filter.
        fac = self.store.get_faceted_counts(tab="released", media_type="tv", library="all", search="")
        self.assertEqual(fac["tab_counts"]["released"], 2)       # tv:555:s1 + tv:556:s1
        self.assertEqual(fac["tab_counts"]["subscribed"], 3)     # owned s6, tv:888:s1 + unowned subscribed tv:555:s1
        self.assertEqual(fac["tab_counts"]["total"], 3)          # owned tv rows excluded from total
        self.assertEqual(fac["tab_counts"]["upcoming"], 1)       # s7
        self.assertEqual(fac["type_counts"], {"all": 2, "movie": 0, "tv": 2})
        self.assertEqual(fac["library_counts"], {"外语剧集": 2})
        # The same counts for the subscribed tab include owned tv rows.
        sub_tv = self.store.get_faceted_counts(tab="subscribed", media_type="tv", library="all", search="")
        self.assertEqual(sub_tv["tab_counts"]["subscribed"], 3)
        self.assertEqual(sub_tv["type_counts"], {"all": 6, "movie": 3, "tv": 3})
        self.assertEqual(sub_tv["library_counts"], {"外语剧集": 3})
        # Facet counts must match query_items counts for every tab.
        for tab in ("calendar", "upcoming", "released", "tbd", "subscribed", "ignored"):
            for mt in ("all", "movie", "tv"):
                for lib in ("all", "外语影片", "外语剧集"):
                    facets = self.store.get_faceted_counts(tab=tab, media_type=mt, library=lib)
                    rows, total = self.store.query_items(tab=tab, media_type=mt, library=lib, page_size=0)
                    self.assertEqual(total, len(rows))
                    if tab in facets["tab_counts"]:
                        self.assertEqual(facets["tab_counts"][tab], total, (tab, mt, lib))
                    self.assertEqual(facets["type_counts"][mt], total, (tab, mt, lib))
                    if lib == "all":
                        self.assertEqual(sum(facets["library_counts"].values()), total, (tab, mt, lib))
                    else:
                        self.assertEqual(facets["library_counts"].get(lib, 0), total, (tab, mt, lib))
        status = self.store.get_counts()
        self.assertEqual(status["released"], 2)
        self.assertEqual(status["upcoming"], 2)
        self.assertEqual(status["subscribed"], 6)
        self.assertEqual(status["total"], 4)
        self.assertEqual((status["movie"], status["tv"]), (1, 3))

    def test_search_and_type_library_filters_are_consistent_for_owned_rows(self):
        rows, total = self.store.query_items(tab="subscribed", search="流人", page_size=0)
        self.assertEqual({x["item_key"] for x in rows}, {"tv:95480:s6"})
        self.assertEqual(total, 1)
        rows, total = self.store.query_items(tab="released", search="流人", page_size=0)
        self.assertEqual(rows, [])
        self.assertEqual(total, 0)
        rows, total = self.store.query_items(tab="released", search="未入库未订阅", page_size=0)
        self.assertEqual({x["item_key"] for x in rows}, {"tv:556:s1"})
        self.assertEqual(total, 1)
        fac = self.store.get_faceted_counts(tab="subscribed", search="流人")
        self.assertEqual(fac["tab_counts"]["subscribed"], 1)
        self.assertEqual(fac["library_counts"], {"外语剧集": 1})
        # Pagination operates after ownership filtering.
        page1, total = self.store.query_items(tab="subscribed", page=1, page_size=4)
        page2, _ = self.store.query_items(tab="subscribed", page=2, page_size=4)
        self.assertEqual(total, 6)
        self.assertEqual(len(page1), 4)
        self.assertEqual(len(page2), 2)
        self.assertEqual({x["item_key"] for x in page1 + page2}, set(self.active))

    def test_owned_status_revision_idempotency_and_subscription_end(self):
        rev = self.store.snapshot()["revision"]
        stats2 = {}
        self.store.sync_sequel_items([], {}, prune_missing=False, owned_keys=self.owned, stats=stats2)
        self.assertEqual(stats2["owned_changed"], 0)
        self.assertEqual(self.store.snapshot()["revision"], rev)
        # Ending a subscription for an owned row must not make it fall back into pending.
        changed = self.store.refresh_subscribe_flags({"movie:1457866": 602})
        self.assertGreaterEqual(changed, 4)
        rev2 = self.store.snapshot()["revision"]
        self.assertNotEqual(rev, rev2)
        s6 = self.store.get_item("tv:95480:s6")
        self.assertEqual((s6["is_owned"], s6["is_subscribed"]), (1, 0))
        self.assertNotIn("tv:95480:s6", {x["item_key"] for x in self.store.query_items(tab="released", page_size=0)[0]})
        self.assertNotIn("tv:95480:s6", {x["item_key"] for x in self.store.query_items(tab="subscribed", page_size=0)[0]})
        status = self.store.get_counts()
        self.assertEqual(status["subscribed"], 1)  # movie:1457866 only
        # A new complete snapshot without the item clears ownership and restores candidate display.
        stats3 = {}
        self.store.sync_sequel_items([], {}, prune_missing=False, owned_keys=set(), stats=stats3)
        self.assertEqual(stats3["owned_changed"], 5)
        s6 = self.store.get_item("tv:95480:s6")
        self.assertEqual((s6["is_owned"], s6["is_subscribed"]), (0, 0))
        self.assertIn("tv:95480:s6", {x["item_key"] for x in self.store.query_items(tab="released", page_size=0)[0]})
        self.assertNotEqual(self.store.snapshot()["revision"], rev2)

    def test_ignored_owned_rows_stay_in_ignored_and_real_subscription(self):
        self.store.set_ignored("tv:95480:s6", True)
        # Ignore/mute controls discovery and ignore management, never hides a real MP subscription.
        self.assertIn("tv:95480:s6", {x["item_key"] for x in self.store.query_items(tab="subscribed", page_size=0)[0]})
        self.assertNotIn("tv:95480:s6", {x["item_key"] for x in self.store.query_items(tab="released", page_size=0)[0]})
        rows, total = self.store.query_items(tab="ignored", page_size=0)
        self.assertEqual({x["item_key"] for x in rows}, {"tv:95480:s6"})
        self.assertEqual(total, 1)
        fac = self.store.get_faceted_counts(tab="ignored")
        self.assertEqual(fac["tab_counts"]["ignored"], 1)
        self.assertEqual(fac["tab_counts"]["subscribed"], 6)
        self.assertEqual(fac["tab_counts"]["total"], 4)
        self.store.set_ignored("tv:95480:s6", False)
        self.assertIn("tv:95480:s6", {x["item_key"] for x in self.store.query_items(tab="subscribed", page_size=0)[0]})
        self.assertNotIn("tv:95480:s6", {x["item_key"] for x in self.store.query_items(tab="released", page_size=0)[0]})

    def test_aborted_scan_and_emby_failure_keep_last_trusted_ownership(self):
        self.assertEqual(self.store.get_item("tv:95480:s6")["is_owned"], 1)
        scanner = SequelScanner(store=self.store, tmdb_api=FakeTmdbApi(), max_workers=1)
        aborted = scanner.scan([], [], {}, owned_keys=set(), preserve_flags=True,
                               should_stop=lambda: True)
        self.assertTrue(aborted["aborted"])
        self.assertEqual(self.store.get_item("tv:95480:s6")["is_owned"], 1)
        plugin = make_plugin(self.store)
        with patch("sequelcalendar.EmbyLibraryReader.from_moviepilot", return_value=None):
            failed = plugin._scan_body(self.store, False, False)
        self.assertIn("error", failed)
        self.assertEqual(self.store.get_item("tv:95480:s6")["is_owned"], 1)
        # Subscription lookup failure keeps the previous trusted subscribed flag.
        reader = FakeEmbyReader(
            shows=[{"tmdb_id": 95480, "title": "流人", "library": "外语剧集",
                    "owned_seasons": [1, 2, 3, 4, 5, 6, 7]}],
            matched=list(DEFAULT_TRACKED_LIBRARIES),
        )
        plugin._sync_flags = lambda: (None, 0)
        with patch("sequelcalendar.EmbyLibraryReader.from_moviepilot", return_value=reader), \
                patch("sequelcalendar.scanner.SequelScanner._get_tmdb", return_value=FakeTmdbApi()):
            summary = plugin._scan_body(self.store, False, False)
        self.assertNotIn("error", summary)
        s6 = self.store.get_item("tv:95480:s6")
        self.assertEqual((s6["is_owned"], s6["is_subscribed"]), (1, 1))
        # Default empty all_movies/all_shows in this fixture confirms only tv:95480 seasons are owned,
        # so previously owned movie rows flip to not owned while the subscribed S06 stays flagged.
        self.assertEqual(self.store.get_item("movie:1457866")["is_owned"], 0)
        self.assertEqual(self.store.get_item("movie:1457866")["is_subscribed"], 1)

    def test_scanner_sets_owned_status_with_misses_and_clears_pending_reminders(self):
        with tempfile.TemporaryDirectory() as td:
            store = SequelStore(Path(td) / "scanner.db")
            store.sync_sequel_items([
                make_item("tv:95480:s6", title="流人", bucket="released", source_library="外语剧集"),
                make_item("movie:1457866", title="克里夫·布斯", bucket="released", source_library="外语影片"),
            ], {"tv:95480:s6": 701, "movie:1457866": 702})
            with store._lock:
                conn = store._connect()
                conn.executemany("INSERT OR IGNORE INTO pending_dates(item_key) VALUES(?)",
                                 [("tv:95480:s6",), ("movie:1457866",)])
                conn.commit()
                conn.close()
            api = FakeTmdbApi(tv_infos={95480: {
                "id": 95480, "name": "流人", "original_name": "Slow Horses", "status": "Returning Series",
                "poster_path": "/slow.jpg", "vote_average": 8.0,
                "seasons": [
                    {"season_number": n, "name": f"第 {n} 季", "air_date": day, "episode_count": 6,
                     "poster_path": f"/s{n}.jpg", "overview": ""}
                    for n, day in [(1, "2022-04-01"), (5, "2025-09-01"), (6, "2026-09-16"), (7, "2027-10-01")]
                ],
            }}, movie_infos={
                1457866: {"id": 1457866, "title": "克里夫·布斯", "release_date": "2026-11-24",
                          "belongs_to_collection": None},
            })
            api.fail_ids = {1001, 1002, 1003, 1004, 777}
            movies = [{"tmdb_id": 1457866, "title": "克里夫·布斯", "library": "外语影片"}]
            movies += [{"tmdb_id": n, "title": f"缺失{n}", "library": "外语影片"} for n in (1001, 1002, 1003, 1004)]
            series = [{"tmdb_id": 95480, "title": "流人", "library": "外语剧集", "owned_seasons": [1, 5, 6]},
                      {"tmdb_id": 777, "title": "缺失剧", "library": "外语剧集", "owned_seasons": [1]}]
            owned = {(kind, int(i["tmdb_id"])) for kind, items in (("movie", movies), ("tv", series)) for i in items}
            owned_keys = {"movie:1457866", "tv:95480:s1", "tv:95480:s5", "tv:95480:s6", "tv:777:s1"}
            scanner = SequelScanner(store=store, tmdb_api=api, max_workers=1)
            rev = store.snapshot()["revision"]
            summary = scanner.scan(
                movies, series, {}, owned=owned, owned_keys=owned_keys,
                preserve_flags=True, force_refresh_tmdb=True,
            )
            self.assertEqual(summary["tmdb_misses"], 5)
            self.assertEqual(summary["owned_removed"], 0)
            self.assertEqual(summary["owned_status_changed"], 2)
            s6 = store.get_item("tv:95480:s6")
            self.assertEqual((s6["is_owned"], s6["is_subscribed"]), (1, 1))
            self.assertEqual(store.get_item("movie:1457866")["is_owned"], 1)
            self.assertEqual(store.get_item("tv:95480:s7")["is_owned"], 0)
            self.assertGreater(int(store.snapshot()["revision"]), int(rev))
            pending = {x["item_key"] for x in store.pending_dates()}
            self.assertNotIn("tv:95480:s6", pending)
            self.assertNotIn("movie:1457866", pending)
            self.assertEqual(
                {x["item_key"] for x in store.query_items(tab="subscribed", page_size=0)[0]},
                {"movie:1457866", "tv:95480:s6"},
            )
            self.assertNotIn("tv:95480:s6", {x["item_key"] for x in store.query_items(tab="released", page_size=0)[0]})


if __name__ == "__main__":
    unittest.main()
