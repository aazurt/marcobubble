#!/usr/bin/env python3
"""Offline tests for the news engine: python -m unittest discover -s scripts"""

import unittest

import fetch_news as fn

FOMC_TEXT = (
    "The Committee decided to raise the target range for the federal funds rate by "
    "1/4 percentage point to 4 to 4-1/4 percent, approved by a 12-0 vote. The Desk plans "
    "to conduct approximately $12.4 billion in reinvestment purchases and an additional "
    "approximately $10 billion in reserve management purchases. Inflation ran at 3.7% and "
    "TD Cowen cut its target to $104K, a three-decade high."
)


class FactGroundingTest(unittest.TestCase):
    def setUp(self):
        self.source = fn.source_number_set(FOMC_TEXT)

    def assert_grounded(self, value):
        self.assertTrue(fn.is_fact_grounded(value, self.source), value)

    def assert_rejected(self, value):
        self.assertFalse(fn.is_fact_grounded(value, self.source), value)

    def test_numbers_copied_from_source_pass(self):
        for value in ["3.7%", "12比0", "4%~4.25%", "0.25个百分点", "10.4万美元"]:
            self.assert_grounded(value)

    def test_unit_conversions_pass(self):
        for value in ["100亿美元", "124亿美元", "25个基点", "$10 billion", "3个十年"]:
            self.assert_grounded(value)

    def test_invented_numbers_are_rejected(self):
        for value in ["4.5%", "400亿美元", "50个基点", "创历史新高", "13比0"]:
            self.assert_rejected(value)

    def test_calendar_parts_are_not_treated_as_data(self):
        self.assert_grounded("12月9日起加息到4.25%")


class NormalizeExplainedItemTest(unittest.TestCase):
    RAW = {
        "key": "abc123",
        "title": "Federal Reserve issues FOMC statement",
        "body": FOMC_TEXT,
        "source": "Federal Reserve",
        "published_at": "12-10 03:00",
        "ts": 1796842800.0,
        "url": "https://www.federalreserve.gov/x.htm",
        "tag": "宏观",
        "is_breaking": True,
    }

    def test_keeps_verified_facts_and_drops_invented_ones(self):
        item = fn.normalize_explained_item(
            {
                "id": 1,
                "title_zh": "美联储加息到4.25%",
                "what": "美联储加息0.25个百分点。",
                "facts": [
                    {"label": "加息后利率", "value": "4%~4.25%"},
                    {"label": "失业率", "value": "5.1%"},
                ],
                "logic": "借钱变贵 → 公司少投资 → 股价容易跌",
                "takeaway": "美股短期容易跌",
                "affected_assets": ["美股", "加密货币", "火星币"],
                "impact": "利空",
            },
            self.RAW,
        )
        self.assertEqual(item["facts"], [{"label": "加息后利率", "value": "4%~4.25%"}])
        self.assertEqual(item["logic"], ["借钱变贵", "公司少投资", "股价容易跌"])
        self.assertEqual(item["impact"], "偏利空")
        self.assertEqual(item["affected_assets"], ["美股", "比特币"])
        self.assertTrue(item["has_source_text"])
        self.assertIn("结论：美股短期容易跌", item["ai_verdict"])

    def test_rejects_items_without_a_conclusion(self):
        self.assertIsNone(
            fn.normalize_explained_item({"id": 1, "title_zh": "标题", "takeaway": ""}, self.RAW)
        )

    def test_rejects_items_without_verified_facts(self):
        base_entry = {
            "id": 1,
            "title_zh": "美联储突然强硬",
            "what": "美联储表态要抑制通胀。",
            "logic": ["通胀压力上升", "政策可能收紧", "股市资金流出"],
            "takeaway": "美股短期容易跌",
            "affected_assets": ["美股"],
            "impact": "偏利空",
        }
        self.assertIsNone(fn.normalize_explained_item({**base_entry, "facts": []}, self.RAW))
        self.assertIsNone(
            fn.normalize_explained_item(
                {**base_entry, "facts": [{"label": "失业率", "value": "5.1%"}]},
                self.RAW,
            )
        )

    def test_rejects_items_without_reasoning_chain(self):
        self.assertIsNone(
            fn.normalize_explained_item(
                {
                    "id": 1,
                    "title_zh": "美联储加息到4.25%",
                    "what": "美联储加息0.25个百分点。",
                    "facts": [{"label": "加息后利率", "value": "4%~4.25%"}],
                    "logic": [],
                    "takeaway": "美股短期容易跌",
                    "affected_assets": ["美股"],
                    "impact": "偏利空",
                },
                self.RAW,
            )
        )

    def test_calendar_only_values_are_not_hard_data(self):
        source = fn.source_number_set(FOMC_TEXT)
        self.assertFalse(fn.is_fact_grounded("12月9日", source))
        self.assertTrue(fn.is_fact_grounded("12月9日起加息到4.25%", source))


class CondenseBodyTest(unittest.TestCase):
    def test_keeps_lead_and_number_sentences_within_budget(self):
        filler = " ".join(f"Filler sentence number-free {'x' * 40}." for _ in range(30))
        text = f"Lead sentence here. Second lead. {filler} CPI rose 3.7% in November."
        condensed = fn.condense_body(text, budget=300)
        self.assertLessEqual(len(condensed), 300)
        self.assertTrue(condensed.startswith("Lead sentence here."))
        self.assertIn("3.7%", condensed)


class RateLimitWaitTest(unittest.TestCase):
    def test_daily_quota_means_fall_back_instead_of_waiting(self):
        body = "Rate limit reached ... on tokens per day (TPD): Limit 200000. Please try again in 6m50.8s."
        self.assertIsNone(fn._rate_limit_wait_seconds({}, body))

    def test_per_minute_limit_waits_for_the_advertised_time(self):
        body = "Rate limit reached ... on tokens per minute (TPM). Please try again in 12.5s."
        self.assertAlmostEqual(fn._rate_limit_wait_seconds({}, body), 13.5)
        self.assertAlmostEqual(fn._rate_limit_wait_seconds({"retry-after": "7"}, body), 8.0)


if __name__ == "__main__":
    unittest.main()
