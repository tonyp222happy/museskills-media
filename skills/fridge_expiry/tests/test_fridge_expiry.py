"""Automated tests for fridge_expiry converted from references/test-inventories-2026-11-08.md."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL_DIR / "scripts"))

import fridge_expiry  # noqa: E402

SAMPLES_DIR = SKILL_DIR / "references" / "samples"
SCRIPT = SKILL_DIR / "scripts" / "fridge_expiry.py"


class TestFridgeExpiry(unittest.TestCase):
    def test_1_normal_mixed_fridge_json(self) -> None:
        items = fridge_expiry.load_inventory(SAMPLES_DIR / "fridge-1.json")
        res = fridge_expiry.sort_items(items, date(2026, 11, 8), 7)
        self.assertEqual([e["name"] for e in res["eat_first"]], ["菜心", "牛奶", "雞蛋"])
        self.assertEqual([e["days_left"] for e in res["eat_first"]], [1, 2, 3])
        self.assertEqual(res["expired"], [])
        self.assertEqual(res["shopping_list"], [])
        self.assertEqual([e["name"] for e in res["no_expiry"]], ["牛油"])
        self.assertEqual([e["name"] for e in res["later"]], ["芝士", "雞胸肉"])

    def test_2_expired_items_csv(self) -> None:
        items = fridge_expiry.load_inventory(SAMPLES_DIR / "fridge-2.csv")
        res = fridge_expiry.sort_items(items, date(2026, 11, 8), 7)
        self.assertEqual([e["name"] for e in res["eat_first"]], ["橙汁"])
        self.assertEqual([(e["name"], e["days_overdue"]) for e in res["expired"]], [("乳酪", 3), ("豆腐", 1)])
        self.assertEqual([e["name"] for e in res["shopping_list"]], ["乳酪", "豆腐"])
        self.assertEqual(res["no_expiry"], [])
        self.assertEqual([e["name"] for e in res["later"]], ["麵包"])

    def test_3_due_today_first_json(self) -> None:
        items = fridge_expiry.load_inventory(SAMPLES_DIR / "fridge-3.json")
        res = fridge_expiry.sort_items(items, date(2026, 11, 8), 7)
        self.assertEqual([e["name"] for e in res["eat_first"]], ["三文魚", "壽司", "雞肉"])
        self.assertEqual(res["eat_first"][0]["days_left"], 0)
        self.assertEqual(res["eat_first"][1]["days_left"], 0)
        self.assertEqual([e["name"] for e in res["no_expiry"]], ["米"])
        text = fridge_expiry.render_text(res)
        self.assertIn("今日到期", text)

    def test_day_first_and_invalid_dates_never_guessed(self) -> None:
        self.assertEqual(fridge_expiry.parse_date("05/11/2026"), date(2026, 11, 5))
        self.assertEqual(fridge_expiry.parse_date("15 Nov 2026"), date(2026, 11, 15))
        self.assertIsNone(fridge_expiry.parse_date("2026-13-40"))
        self.assertIsNone(fridge_expiry.parse_date("唔記得"))

    def test_within_days_and_cli_output(self) -> None:
        proc = subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                str(SAMPLES_DIR / "fridge-1.json"),
                "--reference-date",
                "2026-11-08",
                "--within-days",
                "3",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual([e["name"] for e in data["eat_first"]], ["菜心", "牛奶", "雞蛋"])

    def test_unnamed_item_skipped_cleanly(self) -> None:
        with tempfile.NamedTemporaryFile("w", suffix=".json", encoding="utf-8", delete=False) as fh:
            json.dump([{"name": "", "expiry_date": "2026-11-09"}, {"name": "蘋果", "expiry_date": "2026-11-09"}], fh)
            tmp_path = fh.name
        try:
            proc = subprocess.run(
                [sys.executable, str(SCRIPT), tmp_path, "--reference-date", "2026-11-08"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0)
            self.assertIn("skipped", proc.stderr)
            data = json.loads(proc.stdout)
            self.assertEqual([e["name"] for e in data["eat_first"]], ["蘋果"])
        finally:
            Path(tmp_path).unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
