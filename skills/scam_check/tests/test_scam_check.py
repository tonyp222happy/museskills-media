"""Automated tests for scam_check (10 synthetic scam cases + 2 legit cases + edge cases)."""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL_DIR / "scripts"))

import scam_check  # noqa: E402

SAMPLES_PATH = SKILL_DIR / "references" / "samples" / "scam-cases.json"


class TestScamCheck(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.cases = json.loads(SAMPLES_PATH.read_text(encoding="utf-8"))

    def test_dataset_shape_10_scam_and_2_legit(self) -> None:
        scams = [c for c in self.cases if c["expected_is_scam"]]
        legits = [c for c in self.cases if not c["expected_is_scam"]]
        self.assertEqual(len(scams), 10)
        self.assertEqual(len(legits), 2)

    def test_all_10_scam_cases_flagged_high_risk(self) -> None:
        for case in self.cases:
            if not case["expected_is_scam"]:
                continue
            with self.subTest(case=case["id"]):
                res = scam_check.check_message(case["text"], sender=case["sender"])
                self.assertEqual(res["verdict"], "high_risk_scam")
                self.assertGreater(len(res["red_flags"]), 0)

    def test_both_legit_registered_messages_not_false_positived(self) -> None:
        for case in self.cases:
            if case["expected_is_scam"]:
                continue
            with self.subTest(case=case["id"]):
                res = scam_check.check_message(case["text"], sender=case["sender"])
                self.assertEqual(res["verdict"], "no_obvious_scam_signals")
                self.assertTrue(res["has_registered_hash_sender"])
                self.assertIn("建議", res["verdict_label"])

    def test_never_guarantees_safety_on_unknown_short_message(self) -> None:
        res = scam_check.check_message("聽日兩點見面？", sender="")
        self.assertEqual(res["verdict"], "no_obvious_scam_signals")
        self.assertIn("仍建議官方核實", res["verdict_label"])
        self.assertTrue(any("18222" in step for step in res["next_steps"]))

    def test_empty_message_raises_value_error(self) -> None:
        with self.assertRaises(ValueError):
            scam_check.check_message("   ", sender="#HSBC")

    def test_cli_json_and_text_modes(self) -> None:
        script = SKILL_DIR / "scripts" / "scam_check.py"
        proc_json = subprocess.run(
            [sys.executable, str(script), "--file", str(SAMPLES_PATH)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc_json.returncode, 0, proc_json.stderr)
        parsed = json.loads(proc_json.stdout)
        self.assertEqual(len(parsed), 12)

        proc_text = subprocess.run(
            [
                sys.executable,
                str(script),
                "--sender",
                "HSBC_Alert",
                "--text",
                "戶口異常請即點擊 https://hsbc-fake.example/login",
                "--format",
                "text",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc_text.returncode, 0, proc_text.stderr)
        self.assertIn("高風險", proc_text.stdout)
        self.assertIn("18222", proc_text.stdout)


if __name__ == "__main__":
    unittest.main()
