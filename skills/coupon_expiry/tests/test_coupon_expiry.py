"""Automated tests for coupon_expiry (10 mixed paper/app vouchers + merchant filter)."""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
SCRIPT = SKILL_DIR / "scripts" / "coupon_expiry.py"
SAMPLE = SKILL_DIR / "references" / "samples" / "coupons-10.json"


class TestCouponExpiry(unittest.TestCase):
    def test_10_coupons_priority_order_and_no_guessing(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), str(SAMPLE), "--reference-date", "2026-11-27"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout)
        # Due today (2026-11-27) first; on 2026-11-30, $30 before $10; 02/12/2026 day-first; 2026-12-03 within 7d
        soon_titles = [c["title"] for c in data["use_soon"]]
        self.assertEqual(
            soon_titles,
            ["早餐減 $5 券", "午市減 $10 券", "滿 $200 減 $30", "買滿 $100 減 $10", "戲票減 $20", "晚市小菜減 $15"],
        )
        self.assertEqual([c["merchant"] for c in data["expired"]], ["咖啡店B"])
        self.assertEqual([c["merchant"] for c in data["no_expiry"]], ["書店D"])
        self.assertEqual([c["merchant"] for c in data["later"]], ["藥妝店C", "優品360"])

    def test_merchant_lookup_filter(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), str(SAMPLE), "--reference-date", "2026-11-27", "--merchant", "大快活"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual(len(data["use_soon"]), 2)
        self.assertTrue(all(c["merchant"] == "大快活" for c in data["use_soon"]))


if __name__ == "__main__":
    unittest.main()
