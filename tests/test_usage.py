import json
import unittest

from scripts.usage_report import summarize


class UsageTests(unittest.TestCase):
    row = dict(task="A", strategy="L2", gpt_in=10, gpt_out=5, flash_in=20,
               flash_out=10, retries=1, accepted=False)

    def test_failed_attempts_count_and_strategies_are_separate(self):
        report = summarize(map(json.dumps, [
            self.row, dict(self.row, task="B", accepted=True),
            dict(self.row, strategy="baseline"),
        ]))
        self.assertEqual(report["L2"]["total_per_accepted"], 90)
        self.assertEqual(report["L2"]["gpt_per_accepted"], 30)
        self.assertEqual(report["L2"]["retries"], 2)
        self.assertIsNone(report["baseline"]["total_per_accepted"])

    def test_unknown_is_not_free(self):
        for value in (True, None, -1, "unknown"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                summarize([json.dumps(dict(self.row, gpt_in=value))])
