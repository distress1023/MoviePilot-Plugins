"""Unit tests for SequelCalendar Emby multi-folder merged series season resolution."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PLUGINS_ROOT = REPO_ROOT / "plugins.v3"
if str(PLUGINS_ROOT) not in sys.path:
    sys.path.insert(0, str(PLUGINS_ROOT))

from sequelcalendar.emby_reader import EmbyLibraryReader  # noqa: E402


class TestEmbyMergedFolderSeasons(unittest.TestCase):
    def test_merged_folder_secondary_series_id_falls_back_to_shows_seasons(self):
        reader = EmbyLibraryReader("EMBY", "http://example.invalid", "dummy")
        reader._user_id = "u1"

        def fake_list_libraries():
            return [{"id": "lib1", "name": "外语剧集", "collection_type": "tvshows"}]

        def fake_fetch_paged(parent_id, include_types, fields, page_size=300):
            if include_types == "Movie,Series":
                return [
                    {
                        "Id": "555039",
                        "Name": "塔尔萨之王",
                        "Type": "Series",
                        "ProductionYear": 2022,
                        "ChildCount": 4,
                        "ProviderIds": {"Tmdb": "153312"},
                    },
                    {
                        "Id": "555077",
                        "Name": "黑帮领地",
                        "Type": "Series",
                        "ProductionYear": 2025,
                        "ChildCount": 2,
                        "ProviderIds": {"Tmdb": "247718"},
                    },
                ]
            if include_types == "Season":
                # Simulate Emby multi-folder merge: S03/S04 & S02 have hidden secondary SeriesIds
                return [
                    {"IndexNumber": 1, "SeriesId": "555039", "ChildCount": 9, "SeriesName": "塔尔萨之王"},
                    {"IndexNumber": 2, "SeriesId": "555039", "ChildCount": 10, "SeriesName": "塔尔萨之王"},
                    {"IndexNumber": 3, "SeriesId": "657241", "ChildCount": 10, "SeriesName": "塔尔萨之王"},
                    {"IndexNumber": 4, "SeriesId": "657241", "ChildCount": 10, "SeriesName": "塔尔萨之王"},
                    {"IndexNumber": 1, "SeriesId": "555077", "ChildCount": 10, "SeriesName": "黑帮领地"},
                    {"IndexNumber": 2, "SeriesId": "647737", "ChildCount": 10, "SeriesName": "黑帮领地"},
                ]
            return []

        def fake_get_json(path, params=None):
            if path == "Shows/555039/Seasons":
                return {
                    "Items": [
                        {"IndexNumber": 1, "ChildCount": 9},
                        {"IndexNumber": 2, "ChildCount": 10},
                        {"IndexNumber": 3, "ChildCount": 10},
                        {"IndexNumber": 4, "ChildCount": 10},
                    ]
                }
            if path == "Shows/555077/Seasons":
                return {
                    "Items": [
                        {"IndexNumber": 1, "ChildCount": 10},
                        {"IndexNumber": 2, "ChildCount": 10},
                    ]
                }
            return {}

        reader.list_libraries = fake_list_libraries
        reader._fetch_items_paged = fake_fetch_paged
        reader._get_json = fake_get_json

        movies, series, matched = reader.load_libraries_snapshot(["外语剧集"])
        self.assertEqual(movies, [])
        self.assertEqual(matched, ["外语剧集"])
        by_tid = {s["tmdb_id"]: s["owned_seasons"] for s in series}
        self.assertEqual(by_tid[153312], [1, 2, 3, 4])
        self.assertEqual(by_tid[247718], [1, 2])


if __name__ == "__main__":
    unittest.main()
