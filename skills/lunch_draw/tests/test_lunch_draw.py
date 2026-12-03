"""Offline unit tests for lunch_draw (no network calls; HTTP mocked)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

SKILL_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL_DIR / "scripts"))

import lunch_draw  # noqa: E402


class TestLunchDraw(unittest.TestCase):
    def test_address_variants_include_hk_suffix(self) -> None:
        variants = lunch_draw._address_variants("中環德輔道中 100 號")
        self.assertIn("中環德輔道中 100 號, 香港", variants)
        self.assertIn("中環德輔道中, 香港", variants)

    def test_geocode_sanity_rejects_wrong_street_queens_road(self) -> None:
        self.assertFalse(
            lunch_draw._geocode_matches(
                "中環德輔道中 100 號",
                "100 Queen's Road Central, Central, Hong Kong",
            )
        )
        self.assertTrue(
            lunch_draw._geocode_matches(
                "中環德輔道中 100 號",
                "100, 德輔道中 Des Voeux Road Central, 中環, 香港",
            )
        )

    def test_geocode_rejects_non_hk_place_and_short_address(self) -> None:
        with self.assertRaises(lunch_draw.LunchDrawError):
            lunch_draw.geocode_address("a")

        with mock.patch.object(
            lunch_draw,
            "_fetch_json",
            return_value=[{"lat": "1.35", "lon": "103.8", "display_name": "Whampoa, Singapore"}],
        ), mock.patch.object(lunch_draw.time, "sleep"):
            with self.assertRaises(lunch_draw.LunchDrawError):
                lunch_draw.geocode_address("黃埔花園")

    def test_search_nearby_and_draw_respects_radius_and_exclude(self) -> None:
        fake_wfs = {
            "features": [
                {
                    "geometry": {"coordinates": [114.1901, 22.3041]},
                    "properties": {"NSEARCH03_TC": "茶記A", "NSEARCH03_EN": "Cafe A", "NAME_TC": "普通食肆"},
                },
                {
                    "geometry": {"coordinates": [114.1902, 22.3042]},
                    "properties": {"NSEARCH03_TC": "茶記B", "NSEARCH03_EN": "Cafe B", "NAME_TC": "普通食肆"},
                },
                {
                    "geometry": {"coordinates": [114.1903, 22.3043]},
                    "properties": {"NSEARCH03_TC": "過期店", "NSEARCH05_TC": "2000-01-01"},
                },
            ]
        }
        with mock.patch.object(lunch_draw, "_fetch_json", return_value=fake_wfs):
            candidates = lunch_draw.search_nearby({"latitude": 22.304, "longitude": 114.190})
        names = [c["name"] for c in candidates]
        self.assertEqual(len(names), 2)
        self.assertNotIn("過期店", names)

        picked = lunch_draw.draw(candidates, limit=5, exclude_names=["茶記A / Cafe A"])
        self.assertEqual(len(picked), 1)
        self.assertEqual(picked[0]["name"], "茶記B / Cafe B")
        self.assertIn("foodpanda.hk", picked[0]["foodpanda_url"])


if __name__ == "__main__":
    unittest.main()
