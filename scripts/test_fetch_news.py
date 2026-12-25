#!/usr/bin/env python3
"""Offline tests for the news engine: python -m unittest discover -s scripts"""

import unittest
from unittest import mock

import fetch_news as fn

FOMC_TEXT = (
    "The Committee decided to raise the target range for the federal funds rate by "
    "1/4 percentage point to 4 to 4-1/4 percent, approved by a 12-0 vote. The Desk plans "
    "to conduct approximately $12.4 billion in reinvestment purchases and an additional "
    "approximately $10 billion in reserve management purchases. Inflation ran at 3.7% and "
    "TD Cowen cut its target to $104K, a three-decade high."
)


class NoiseFilterTest(unittest.TestCase):
    def test_routine_reference_rates_and_roundups_are_noise(self):
        self.assertTrue(
            fn.is_noise_entry(
                "PBOC is expected to set the USD/CNY reference rate at 6.6842 – Reuters estimate"
            )
        )
        self.assertTrue(
            fn.is_noise_entry(
                "PBOC sets USD/ CNY reference rate for today at 6.7057 (vs. estimate at 6.6842)"
            )
        )
        self.assertTrue(fn.is_noise_entry("Market outlook for the week of 14th-18th December"))
        self.assertTrue(fn.is_noise_entry("Here’s what happened in crypto today"))
        self.assertTrue(
            fn.is_noise_entry(
                "Federal Reserve Board and Federal Open Market Committee release economic projections"
            )
        )

    def test_real_macro_news_is_not_noise(self):
        self.assertFalse(
            fn.is_noise_entry("NY Fed plans $12.4 billion in reinvestment purchases")
        )

    def test_trading_reanalysis_titles_are_noise_but_event_news_is_not(self):
        for title in [
            "Gold comes under renewed pressure as Trump considers Iran action. What's next?",
            "Bitcoin's recovery stalls as hawkish Fed limits the upside",
            "Crude oil rebounds after Trump challenges de-escalation hopes",
        ]:
            self.assertTrue(fn.is_noise_entry(title), title)
        self.assertFalse(
            fn.is_noise_entry(
                "UKMTO says tanker struck by projectile and set alight off Oman"
            )
        )

    def test_chart_trading_bodies_are_noise_even_with_newsy_titles(self):
        body = (
            "Zcash slipped after the Fed decision. On the daily chart, price is near "
            "the 680 support zone. Sellers have a defined risk above the trendline, "
            "while buyers target the 980 resistance next on the 4 hour chart."
        )
        self.assertTrue(
            fn.is_noise_entry(
                "Zcash needs more than quantum-resistant progress to reverse the downtrend",
                body,
            )
        )
        event_body = "A tanker was struck near Oman and oil rose 1% as supply risks increased."
        self.assertFalse(fn.is_noise_entry("Tanker struck off Oman", event_body))

    def test_specific_asset_tags_beat_generic_macro_keywords(self):
        self.assertEqual(fn.classify_tag("Japan firms trim inflation view to 2.5%"), "日股")
        self.assertEqual(fn.classify_tag("Bitcoin falls as hawkish Fed weighs"), "加密")
        self.assertEqual(
            fn.classify_tag("NAB sees RBA rate cuts as Australian shares and consumer stocks react"),
            "宏观",
        )
        self.assertEqual(fn.classify_tag("S&P 500 rises as Wall Street rally continues"), "美股")


def make_candidate(key, title, body="Body with 1 number", feed="feed", tag="宏观"):
    return {
        "key": key,
        "feed": feed,
        "title": title,
        "body": body,
        "summary": body[:120],
        "source": "Test Source",
        "published_at": "12-14 12:00",
        "tag": tag,
        "is_breaking": False,
    }


class SelectionHelperTest(unittest.TestCase):
    def test_fresh_nyfed_rmp_is_pinned_without_exceeding_limit(self):
        nyfed = make_candidate(
            "nyfed",
            "NY Fed Restarts RMP: $12.4 billion in reinvestment purchases",
            feed="nyfed_rmp",
        )
        picks = [make_candidate(f"p{i}", f"Pick number {i}") for i in range(8)]
        result = fn.ensure_primary_picks([nyfed] + picks, picks, limit=8)
        self.assertEqual(len(result), 8)
        self.assertEqual(result[0]["key"], "nyfed")
        self.assertEqual(len({pick["key"] for pick in result}), 8)

    def test_backup_candidates_skip_selected_no_number_and_duplicates(self):
        selected = make_candidate(
            "selected",
            "Gold falls below 3500 as dollar rises sharply",
        )
        duplicate = make_candidate(
            "duplicate",
            "Gold falls below 3500 as dollar rises sharply again",
        )
        no_number = make_candidate("no-number", "Central bankers strike cautious tone", body="No digits here")
        backup_one = make_candidate("backup-one", "Bitcoin ETFs draw 571 million in weekly inflows")
        backup_two = make_candidate("backup-two", "Nikkei jumps 2 percent on chip rebound")
        backups = fn.choose_backup_candidates(
            [selected, duplicate, no_number, backup_one, backup_two],
            [selected],
            needed=1,
        )
        self.assertEqual([item["key"] for item in backups], ["backup-one", "backup-two"])

    def test_backup_candidates_can_exclude_prior_attempts(self):
        first = make_candidate("first", "Bitcoin ETFs draw 571 million in weekly inflows")
        second = make_candidate("second", "Nikkei jumps 2 percent on chip rebound")
        backups = fn.choose_backup_candidates(
            [first, second],
            [],
            needed=1,
            excluded_keys={"first"},
        )
        self.assertEqual([item["key"] for item in backups], ["second"])

    def test_select_stage_returns_ranked_alternates_beyond_the_main_eight(self):
        candidates = [
            make_candidate(f"c{i}", f"Market moving headline number {i}")
            for i in range(1, 15)
        ]
        llm_response = {
            "picks": [
                {"id": i, "tag": "宏观", "is_breaking": False}
                for i in range(1, 13)
            ]
        }
        with mock.patch.object(fn, "call_llm_json", return_value=llm_response):
            picks = fn.select_picks(candidates, "test-key")
        self.assertEqual(len(picks), 12)
        self.assertEqual(picks[0]["key"], "c1")
        self.assertEqual(picks[-1]["key"], "c12")

    def test_select_prompt_includes_previously_covered_stories(self):
        candidates = [make_candidate(f"c{i}", f"Headline {i}") for i in range(1, 6)]
        llm_response = {"picks": [{"id": 1, "tag": "宏观", "is_breaking": False}]}
        with mock.patch.object(fn, "call_llm_json", return_value=llm_response) as m:
            fn.select_picks(
                candidates,
                "test-key",
                covered=["美联储再加息0.25个百分点", "油价涨约1%至85美元"],
            )
        user_prompt = m.call_args[0][2]
        self.assertIn("美联储再加息0.25个百分点", user_prompt)
        self.assertIn("油价涨约1%至85美元", user_prompt)

    def test_select_prompt_without_coverage_omits_covered_block(self):
        candidates = [make_candidate(f"c{i}", f"Headline {i}") for i in range(1, 6)]
        llm_response = {"picks": [{"id": 1, "tag": "宏观", "is_breaking": False}]}
        with mock.patch.object(fn, "call_llm_json", return_value=llm_response) as m:
            fn.select_picks(candidates, "test-key")
        user_prompt = m.call_args[0][2]
        self.assertNotIn("上期简报", user_prompt)

    def test_pinned_primary_pick_displaces_into_curated_backup_pool(self):
        nyfed = make_candidate(
            "nyfed",
            "NY Fed Restarts RMP: $12.4 billion in reinvestment purchases",
            feed="nyfed_rmp",
        )
        selected = [make_candidate(f"p{i}", f"Pick number {i}") for i in range(10)]
        primary, backup_pool = fn.split_primary_and_backup_picks(
            selected,
            [nyfed] + selected,
            limit=8,
        )
        self.assertEqual(len(primary), 8)
        self.assertEqual(primary[0]["key"], "nyfed")
        self.assertEqual(backup_pool[0]["key"], "p7")
        self.assertIn("p8", [item["key"] for item in backup_pool])
        self.assertIn("p9", [item["key"] for item in backup_pool])

    def test_crude_oil_is_not_classified_as_gold(self):
        self.assertNotEqual(
            fn.classify_tag("Crude oil rebounds after military action near Hormuz"),
            "黄金",
        )

    def test_priority_bodies_are_prefetched_before_selection(self):
        priority = make_candidate("priority", "Federal Reserve issues FOMC statement", body="")
        priority["priority"] = True
        ordinary = make_candidate("ordinary", "Stocks rise 2 percent")
        with mock.patch.object(fn, "ensure_article_body") as fetch_body:
            fn.prefetch_priority_bodies([priority, ordinary])
        fetch_body.assert_called_once_with(priority)

    def test_unfetchable_wrapper_links_cannot_support_analysis(self):
        google = make_candidate("google", "Bitcoin falls below 47,000", body="")
        google["url"] = "https://news.google.com/rss/articles/example"
        cnbc = make_candidate("cnbc", "India inflation rises to 6.17%", body="")
        cnbc["url"] = "https://www.cnbc.com/2026/12/14/india-inflation.html"
        self.assertFalse(fn.can_support_analysis(google))
        self.assertTrue(fn.can_support_analysis(cnbc))


class TokenBudgetTest(unittest.TestCase):
    def test_usage_accumulates_same_beijing_date_and_resets_next_day(self):
        prior = {"date": "2026-12-15", "tokens": 1000}
        self.assertEqual(fn.merge_token_usage(prior, 500, "2026-12-15"), 1500)
        self.assertEqual(fn.merge_token_usage(prior, 500, "2026-12-16"), 500)
        self.assertEqual(fn.merge_token_usage(None, 300, "2026-12-15"), 300)

    def test_over_cap_limits_fresh_explains_but_keeps_best_ranked(self):
        picks = [make_candidate(f"k{i}", f"H{i}") for i in range(8)]
        capped = fn.apply_token_budget(picks, usage_today=200_000, cap=150_000)
        self.assertEqual(len(capped), fn.OVER_CAP_MAX_FRESH_EXPLAINS)
        self.assertEqual(capped[0]["key"], "k0")

    def test_under_cap_does_not_truncate(self):
        picks = [make_candidate(f"k{i}", f"H{i}") for i in range(8)]
        capped = fn.apply_token_budget(picks, usage_today=10_000, cap=150_000)
        self.assertEqual(len(capped), 8)

    def test_backup_loop_is_disabled_over_cap(self):
        self.assertFalse(fn.backup_loop_enabled(200_000, 150_000))
        self.assertTrue(fn.backup_loop_enabled(10_000, 150_000))


class PipelineWiringTest(unittest.TestCase):
    """Smoke-test build_news_payload end to end with mocked feeds and LLM."""

    def _payload_wiring(self, previous):
        candidates = [
            make_candidate(f"k{i}", f"Fed raises rates by {25 + i}bp to 4.{i}%", body=
                "The Federal Reserve raised rates by 25bp to 4.25% amid 3.7% inflation. " * 12)
            for i in range(6)
        ]
        explained_json = {
            "items": [
                {
                    "id": 1,
                    "title_zh": "美联储加息25基点",
                    "what": "美联储宣布加息25个基点至4.25%，通胀3.7%。",
                    "facts": [
                        {"label": "加息幅度", "value": "25基点"},
                        {"label": "利率", "value": "4.25%"},
                    ],
                    "logic": ["通胀3.7%仍高", "加息25基点至4.25%", "借钱变贵股价受压"],
                    "takeaway": "美股短期容易跌",
                    "affected_assets": ["美股"],
                    "impact": "偏利空",
                }
            ]
        }

        def fake_llm(api_key, system_prompt, user_prompt, max_tokens, label):
            if "主编" in system_prompt:
                return {"picks": [{"id": 1, "tag": "宏观", "is_breaking": True}]}
            return explained_json

        with (
            mock.patch.dict("os.environ", {"LLM_API_KEY": "test-key"}),
            mock.patch.object(fn, "collect_raw_items", return_value=[]),
            mock.patch.object(fn, "select_candidates", return_value=candidates),
            mock.patch.object(fn, "prefetch_priority_bodies", return_value=None),
            mock.patch.object(fn, "explain_picks") as explain_mock,
            mock.patch.object(fn, "call_llm_json", side_effect=fake_llm),
        ):
            explain_mock.side_effect = lambda picks, key: {
                p["key"]: {
                    "title_zh": "美联储加息25基点",
                    "what": "美联储宣布加息25个基点至4.25%，通胀3.7%。",
                    "facts": [
                        {"label": "加息幅度", "value": "25基点"},
                        {"label": "利率", "value": "4.25%"},
                    ],
                    "logic": ["通胀3.7%仍高", "加息25基点至4.25%", "借钱变贵股价受压"],
                    "takeaway": "美股短期容易跌",
                    "affected_assets": ["美股"],
                    "impact": "偏利空",
                }
                for p in picks
            }
            return fn.build_news_payload(previous)

    def test_pipeline_produces_payload_with_usage_accounting(self):
        fn.LLM_TOKEN_USAGE["prompt"] = 0
        fn.LLM_TOKEN_USAGE["completion"] = 0
        payload = self._payload_wiring(previous=None)
        self.assertIsNotNone(payload)
        self.assertIn("llm_usage", payload)
        self.assertEqual(payload["llm_usage"]["tokens"], 0)  # mocked calls bypass usage capture
        self.assertGreaterEqual(payload["count"], 1)

    def test_pipeline_passes_previous_titles_to_selection(self):
        previous = {
            "engine": fn.ENGINE_VERSION,
            "ai_enabled": True,
            "llm_usage": {"date": "2026-12-15", "tokens": 100},
            "items": [
                {"key": "old1", "title_zh": "旧闻标题一号", "facts": [{"label": "x", "value": "1"}]},
            ],
        }
        captured = {}

        original = fn.call_llm_json
        try:
            fn.LLM_TOKEN_USAGE["prompt"] = 0
            fn.LLM_TOKEN_USAGE["completion"] = 0
            with (
                mock.patch.dict("os.environ", {"LLM_API_KEY": "test-key"}),
                mock.patch.object(fn, "collect_raw_items", return_value=[]),
                mock.patch.object(fn, "select_candidates", return_value=[
                    make_candidate("k1", "Fed raises rates 25bp", body="x 1 " * 200)
                ]),
                mock.patch.object(fn, "prefetch_priority_bodies", return_value=None),
                mock.patch.object(fn, "explain_picks", return_value={}),
                mock.patch.object(fn, "call_llm_json") as llm_mock,
            ):
                llm_mock.return_value = {"picks": [{"id": 1, "tag": "宏观", "is_breaking": False}]}
                fn.build_news_payload(previous)
            user_prompt = llm_mock.call_args_list[0][0][2]
            self.assertIn("旧闻标题一号", user_prompt)
        finally:
            fn.call_llm_json = original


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

    def test_wrong_unit_conversions_are_rejected(self):
        for value in ["12.4亿美元", "10亿美元"]:
            self.assert_rejected(value)

    def test_scaled_numbers_in_generated_prose_must_match_source(self):
        self.assertTrue(fn.scaled_unit_claims_grounded("计划买入124亿美元国债", self.source))
        self.assertFalse(fn.scaled_unit_claims_grounded("计划买入12.4亿美元国债", self.source))
        self.assertFalse(fn.scaled_unit_claims_grounded("合计买入224亿美元国债", self.source))

    def test_exact_mantissa_unit_errors_are_mechanically_corrected(self):
        corrected = fn.correct_unit_conversions(
            "再投资12.4亿美元，储备管理10亿美元",
            FOMC_TEXT,
        )
        self.assertIn("124亿美元", corrected)
        self.assertIn("100亿美元", corrected)
        self.assertEqual(
            fn.correct_unit_conversions("合计22.4亿美元", FOMC_TEXT),
            "合计22.4亿美元",
        )

    def test_calendar_parts_are_not_treated_as_data(self):
        self.assert_grounded("12月9日起加息到4.25%")

    def test_yen_values_are_not_treated_as_calendar_days(self):
        source = fn.source_number_set(
            "Firms built plans around a dollar averaging about 155 yen, while the market traded around 160 yen."
        )
        self.assertTrue(fn.is_fact_grounded("155日元/美元", source))
        self.assertTrue(fn.is_fact_grounded("约155-160日元", source))

    def test_chinese_cardinal_numbers_in_facts_are_grounded(self):
        source = fn.source_number_set("NAB now sees four rate cuts in 2027.")
        self.assertTrue(fn.is_fact_grounded("四次", source))

    def test_ungrounded_years_are_stripped_not_published(self):
        source = fn.source_number_set("China phone shipments hit a 2026 low in November with 20.9 million units.")
        self.assertTrue(fn.is_fact_grounded("2090万部", source))
        self.assertEqual(
            fn.strip_ungrounded_year_claims("2023年11月出货下降", source).strip(),
            "11月出货下降",
        )
        self.assertEqual(
            fn.strip_ungrounded_year_claims("2026年11月出货下降", source),
            "2026年11月出货下降",
        )
        self.assertEqual(
            fn.strip_ungrounded_year_claims("出货量2090万部", source),
            "出货量2090万部",
        )
        self.assertEqual(
            fn.strip_ungrounded_year_claims("日本企业2024财年把通胀预期定在2.5%", source),
            "日本企业把通胀预期定在2.5%",
        )
        fiscal_source = fn.source_number_set("Companies made plans for fiscal 2026 around 155 yen.")
        self.assertEqual(
            fn.strip_ungrounded_year_claims("日本企业2026财年把汇率定在155日元", fiscal_source),
            "日本企业2026财年把汇率定在155日元",
        )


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

    def test_rejects_items_without_article_text(self):
        raw = {**self.RAW, "title": "Bitcoin falls below 47,000", "body": ""}
        self.assertIsNone(
            fn.normalize_explained_item(
                {
                    "id": 1,
                    "title_zh": "比特币跌破47,000美元",
                    "what": "比特币跌破47,000美元。",
                    "facts": [{"label": "价格", "value": "47,000美元"}],
                    "logic": ["市场情绪转弱", "投资者抛售", "价格跌破47,000美元"],
                    "takeaway": "比特币短期承压",
                    "affected_assets": ["比特币"],
                    "impact": "偏利空",
                },
                raw,
            )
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

    def test_japan_news_prioritizes_japanese_equities(self):
        raw = {
            **self.RAW,
            "title": "Japan firms trim inflation view to 2.5% as manufacturers' mood hits a high",
            "body": ("Japan firms trimmed inflation expectations to 2.5% while large manufacturers reported stronger confidence. "
            "The survey said sentiment improved across exporters and factory managers, with companies reporting better earnings expectations "
            "and the central bank watching the results closely before its next policy decision."),
            "tag": "日股",
        }
        item = fn.normalize_explained_item(
            {
                "id": 1,
                "title_zh": "日本企业通胀预期2.5%",
                "what": "日本企业通胀预期降至2.5%。",
                "facts": [{"label": "通胀预期", "value": "2.5%"}],
                "logic": ["成本压力缓和", "企业信心改善", "日股受益"],
                "takeaway": "日股有望走高",
                "affected_assets": ["A股", "美股"],
                "impact": "偏利好",
            },
            raw,
        )
        self.assertEqual(item["affected_assets"][0], "日股")
        self.assertNotIn("A股", item["affected_assets"])
        self.assertNotIn("美股", item["affected_assets"])

    def test_australian_rate_news_prioritizes_australian_assets(self):
        raw = {
            **self.RAW,
            "title": "NAB now sees four RBA rate cuts in 2027, taking the cash rate to 3.85%",
            "body": (
                "National Australia Bank expects four 25 basis point cuts over the course of 2027, "
                "taking the cash rate to 3.85% by year end. An earlier and deeper easing cycle would "
                "weigh on the Australian dollar as the Federal Reserve keeps rates higher. For Australian "
                "shares, lower expected borrowing costs support property and consumer stocks."
            ),
            "tag": "宏观",
        }
        item = fn.normalize_explained_item(
            {
                "id": 1,
                "title_zh": "NAB预期2027年降息四次至3.85%",
                "what": "NAB预计2027年降息四次，年底现金利率降至3.85%。",
                "facts": [
                    {"label": "降息次数", "value": "4次"},
                    {"label": "目标利率", "value": "3.85%"},
                ],
                "logic": ["经济放缓", "央行降息四次", "澳元走弱但澳股受益"],
                "takeaway": "贷款更便宜，澳元可能走弱，澳股或受益",
                "affected_assets": ["美股", "美元", "黄金"],
                "impact": "偏利好",
            },
            raw,
        )
        self.assertIsNotNone(item)
        self.assertEqual(item["affected_assets"][0], "澳元")
        self.assertIn("澳股", item["affected_assets"])
        self.assertNotIn("美股", item["affected_assets"])
        self.assertNotIn("黄金", item["affected_assets"])
        self.assertEqual(item["impact"], "偏利空")

    def test_takeaway_direction_corrects_obvious_impact_contradictions(self):
        self.assertEqual(
            fn.infer_impact_from_takeaway("美元相对澳元更有吸引力，持有美元更划算", "美元"),
            "偏利好",
        )
        self.assertEqual(
            fn.infer_impact_from_takeaway("澳元可能走弱，持有美元或黄金更有利", "美元"),
            "偏利好",
        )
        self.assertEqual(fn.infer_impact_from_takeaway("美股短期承压", "美股"), "偏利空")
        self.assertIsNone(fn.infer_impact_from_takeaway("市场表现基本持平", "美股"))

    def test_rejects_wrong_or_derived_unit_totals_in_generated_prose(self):
        base_entry = {
            "id": 1,
            "what": "纽约联储计划进行124亿美元再投资购买和100亿美元储备管理购买。",
            "facts": [
                {"label": "再投资购买", "value": "124亿美元"},
                {"label": "储备管理购买", "value": "100亿美元"},
            ],
            "logic": ["联储买入国债", "银行准备金增加", "美股获得支撑"],
            "takeaway": "美股有小幅支撑",
            "affected_assets": ["美股"],
            "impact": "偏利好",
        }
        for bad_title in ["纽约联储计划买入22.4亿美元国债", "纽约联储计划买入224亿美元国债"]:
            self.assertIsNone(
                fn.normalize_explained_item({**base_entry, "title_zh": bad_title}, self.RAW),
                bad_title,
            )

    def test_rejects_central_bank_direction_reversals(self):
        item = {
            "id": 1,
            "title_zh": "美联储降息到4.25%",
            "what": "美联储降息0.25个百分点。",
            "facts": [{"label": "降息幅度", "value": "0.25个百分点"}],
            "logic": ["借钱变便宜", "支出增加", "股价上涨"],
            "takeaway": "美股短期上涨",
            "affected_assets": ["美股"],
            "impact": "偏利好",
        }
        self.assertIsNone(fn.normalize_explained_item(item, self.RAW))

    def test_rejects_oil_inflation_and_producer_direction_reversals(self):
        raw = {
            **self.RAW,
            "title": "Tanker struck off Oman as Brent gains about 1% to $85",
            "body": (
                "A tanker leaving the Strait of Hormuz was struck by a projectile. Brent crude rose "
                "about 1% to $85 a barrel as traders added a risk premium. A firmer oil price also "
                "feeds the inflation worries keeping central banks hawkish this week. If owners avoid "
                "the strait, physical supply tightens quickly and that would support tanker freight rates."
            ),
            "tag": "宏观",
        }
        bad_entry = {
            "id": 1,
            "title_zh": "油轮遇袭，布伦特油价涨约1%至85美元",
            "what": "油轮遇袭后，布伦特原油涨约1%至85美元/桶。",
            "facts": [
                {"label": "油价", "value": "85美元/桶"},
                {"label": "涨幅", "value": "约1%"},
            ],
            "logic": ["供应风险上升", "油价上涨约1%", "油价上涨压制通胀预期"],
            "takeaway": "原油价格上行，油气股受压",
            "affected_assets": ["原油"],
            "impact": "偏利好",
        }
        self.assertIsNone(fn.normalize_explained_item(bad_entry, raw))

    def test_accepts_correct_oil_inflation_direction(self):
        raw = {
            **self.RAW,
            "title": "Tanker struck off Oman as Brent gains about 1% to $85",
            "body": (
                "A tanker leaving the Strait of Hormuz was struck by a projectile. Brent crude rose "
                "about 1% to $85 a barrel as traders added a risk premium. A firmer oil price also "
                "feeds the inflation worries keeping central banks hawkish this week. If owners avoid "
                "the strait, physical supply tightens quickly and that would support tanker freight rates."
            ),
            "tag": "宏观",
        }
        item = fn.normalize_explained_item(
            {
                "id": 1,
                "title_zh": "油轮遇袭，布伦特油价涨约1%至85美元",
                "what": "油轮遇袭后，布伦特原油涨约1%至85美元/桶。",
                "facts": [
                    {"label": "油价", "value": "85美元/桶"},
                    {"label": "涨幅", "value": "约1%"},
                ],
                "logic": ["供应风险上升", "油价上涨约1%", "通胀担忧随之升温"],
                "takeaway": "原油短期偏强，油气股可能受益",
                "affected_assets": ["原油"],
                "impact": "偏利好",
            },
            raw,
        )
        self.assertIsNotNone(item)

    def test_rejects_currency_direction_contradicted_by_source(self):
        raw = {
            **self.RAW,
            "title": "Japan firms trim inflation view to 2.5% as exporters expect 22% profit growth",
            "body": (
                "Japanese companies expect inflation of 2.5% and big manufacturers expect earnings "
                "to jump around 22% this year. A tick lower in firms' inflation view gives the Bank "
                "of Japan room for patience, which could keep the yen soft. The exporter profit gap "
                "is supportive for Japanese stocks after last week's technology-led selloff, while "
                "longer-dated government bond yields will take their cue from the central bank's guidance."
            ),
            "tag": "日股",
        }
        self.assertIsNone(
            fn.normalize_explained_item(
                {
                    "id": 1,
                    "title_zh": "日本企业利润预期涨22%",
                    "what": "日本企业通胀预期为2.5%，大型制造商利润预期增长22%。",
                    "facts": [
                        {"label": "通胀预期", "value": "2.5%"},
                        {"label": "利润预增", "value": "22%"},
                    ],
                    "logic": ["利润预期上升22%", "出口企业盈利改善", "日股获得支撑"],
                    "takeaway": "日股有望受益，日元可能走强",
                    "affected_assets": ["日股", "日元"],
                    "impact": "偏利好",
                },
                raw,
            )
        )

    def test_normalizes_live_japan_year_and_primary_asset_slips(self):
        raw = {
            **self.RAW,
            "title": "Japan firms trim inflation view to 2.5% as exporters expect 22% profit growth",
            "body": (
                "Japanese companies expect inflation of 2.5% and big manufacturers expect earnings "
                "to jump around 22% this year. A tick lower in firms' inflation view gives the Bank "
                "of Japan room for patience, which could keep the yen soft. Firms built their plans "
                "for this fiscal year around a dollar averaging about 155 yen, while the market has "
                "been trading around 160. That gap flatters exporters' profits and is supportive "
                "for Japanese stocks after last week's technology-led selloff."
            ),
            "tag": "日股",
        }
        item = fn.normalize_explained_item(
            {
                "id": 1,
                "title_zh": "日本企业通胀预期2.5%，制造业利润涨22%",
                "what": "日本企业2024财年把通胀预期定在2.5%，大制造商预计利润今年将跳涨约22%。",
                "facts": [
                    {"label": "通胀预期", "value": "2.5%"},
                    {"label": "利润预期涨幅", "value": "22%"},
                    {"label": "企业汇率预期", "value": "155日元/美元"},
                ],
                "logic": ["利润预期大涨22%", "出口企业盈利改善", "日股获得支撑"],
                "takeaway": "日股可能受益走强，日元面临贬值压力",
                "affected_assets": ["日元", "日股"],
                "impact": "偏利好",
            },
            raw,
        )
        self.assertIsNotNone(item)
        self.assertNotIn("2024", item["what"])
        self.assertIn({"label": "企业汇率预期", "value": "155日元/美元"}, item["facts"])
        self.assertEqual(item["affected_assets"][0], "日股")
        self.assertEqual(item["impact"], "偏利好")

    def test_rejects_takeaway_assets_outside_story_region(self):
        raw = {
            **self.RAW,
            "title": "India retail inflation rises to 6.17% after 50 basis point rate rise",
            "body": (
                "India's retail inflation rose to 6.17% in November from 6.09% in October, days "
                "after the Reserve Bank of India raised benchmark interest rates by 50 basis points "
                "to curb inflation. Rural inflation hit 6.74% in November, compared with 5.46% in "
                "cities. The inflation was mainly driven by food prices, with food inflation rising "
                "9.04% from 8.94% a month ago, while deficient rainfall poses a key threat to winter crops."
            ),
            "tag": "宏观",
        }
        self.assertIsNone(
            fn.normalize_explained_item(
                {
                    "id": 1,
                    "title_zh": "印度零售通胀升至6.17%",
                    "what": "11月印度零售通胀升至6.17%，央行此前已上调基准利率50个基点。",
                    "facts": [
                        {"label": "零售通胀", "value": "6.17%"},
                        {"label": "加息幅度", "value": "50个基点"},
                    ],
                    "logic": ["通胀仍在上升", "央行加息50基点", "借钱变贵抑制需求"],
                    "takeaway": "A股和港股受通胀压力影响，短期可能承压",
                    "affected_assets": ["印度股市", "印度卢比"],
                    "impact": "偏利空",
                },
                raw,
            )
        )

    def test_china_news_drops_unsupported_us_dollar_asset(self):
        raw = {
            **self.RAW,
            "title": "China phone shipments plunge 30.7% to 20.9 million units",
            "body": (
                "Handset shipments destined for mainland China's domestic market plunged 30.7 per cent "
                "year-on-year in November, the steepest monthly decline this year despite the annual "
                "Singles' Day shopping festival, as consumption woes and a memory crunch deepened. "
                "Shipments in the world's largest smartphone market dropped to 20.9 million units "
                "according to the China Academy of Information and Communications Technology."
            ),
            "tag": "A股港股",
        }
        item = fn.normalize_explained_item(
            {
                "id": 1,
                "title_zh": "中国手机出货骤降30.7%至2090万部",
                "what": "中国手机出货量同比下降30.7%，跌至2090万部。",
                "facts": [
                    {"label": "出货降幅", "value": "30.7%"},
                    {"label": "出货量", "value": "2090万部"},
                ],
                "logic": ["消费疲软", "需求下降", "手机制造股受压"],
                "takeaway": "A股中手机制造板块可能走弱",
                "affected_assets": ["A股", "港股", "美元"],
                "impact": "偏利空",
            },
            raw,
        )
        self.assertIsNotNone(item)
        self.assertEqual(item["affected_assets"][0], "A股")
        self.assertNotIn("美元", item["affected_assets"])

    def test_drops_facts_whose_label_contradicts_the_unit(self):
        raw = {
            **self.RAW,
            "title": "BP sells North Sea business for up to $3.6 billion",
            "body": (
                "BP agreed to sell its UK North Sea business to Serica Energy for up to $3.6 billion. "
                "The transaction includes a base price of $2.45 billion and as much as $1.15 billion "
                "in additional payments. The assets produce about 80,000 barrels of oil equivalent "
                "per day, ending BP's six-decade presence in the basin while production continues."
            ),
            "tag": "宏观",
        }
        item = fn.normalize_explained_item(
            {
                "id": 1,
                "title_zh": "BP以最高36亿美元出售北海油田",
                "what": "BP出售英国北海油气资产，最高价36亿美元。",
                "facts": [
                    {"label": "最高成交价", "value": "36亿美元"},
                    {"label": "基础价", "value": "24.5亿美元"},
                    {"label": "产量占比", "value": "8万桶/日"},
                ],
                "logic": ["BP转让北海资产", "交易价最高36亿美元", "资产转手不改变产量"],
                "takeaway": "原油供应不变，油价短期中性",
                "affected_assets": ["原油"],
                "impact": "中性",
            },
            raw,
        )
        self.assertIsNotNone(item)
        self.assertNotIn(
            {"label": "产量占比", "value": "8万桶/日"},
            item["facts"],
        )
        self.assertGreaterEqual(len(item["facts"]), 2)

    def test_assets_are_aligned_with_the_first_takeaway_asset(self):
        self.assertEqual(
            fn.align_assets_with_takeaway(
                ["日元", "日股"],
                "日股可能受益走强，日元面临贬值压力",
            ),
            ["日股", "日元"],
        )
        self.assertEqual(
            fn.align_assets_with_takeaway(
                ["日股", "日元"],
                "日元面临贬值压力，日股可能受益",
            ),
            ["日元", "日股"],
        )
        self.assertEqual(
            fn.infer_impact_from_takeaway("日元面临贬值压力", "日元"),
            "偏利空",
        )

    def test_removes_empty_takeaway_clauses(self):
        self.assertEqual(
            fn.strip_empty_takeaway_clauses("原油价格上涨，对油气股有利，油价继续关注"),
            "原油价格上涨，对油气股有利",
        )
        self.assertEqual(
            fn.strip_empty_takeaway_clauses("手机制造股可能受压，建议谨慎持有相关A股"),
            "手机制造股可能受压",
        )
        self.assertEqual(fn.strip_empty_takeaway_clauses("后市值得关注"), "")
        self.assertEqual(
            fn.strip_empty_takeaway_clauses("利率升至4.25%，美股短期下跌，后市继续关注"),
            "利率升至4.25%，美股短期下跌",
        )
        self.assertEqual(
            fn.strip_empty_takeaway_clauses("标普500目标8,700点，美股可能走强，后市继续关注"),
            "标普500目标8,700点，美股可能走强",
        )

    def test_strips_hallucinated_years_instead_of_publishing_them(self):
        item = fn.normalize_explained_item(
            {
                "id": 1,
                "title_zh": "美联储加息到4.25%",
                "what": "2023年12月美联储加息0.25个百分点。",
                "facts": [{"label": "加息幅度", "value": "0.25个百分点"}],
                "logic": ["借钱变贵", "支出减少", "股价承压"],
                "takeaway": "美股短期容易跌",
                "affected_assets": ["美股"],
                "impact": "偏利空",
            },
            self.RAW,
        )
        self.assertIsNotNone(item)
        self.assertNotIn("2023", item["what"])
        self.assertIn("12月", item["what"])

    def test_nyfed_rmp_analysis_is_deterministic(self):
        raw = {
            **self.RAW,
            "feed": "nyfed_rmp",
            "title": "NY Fed Restarts RMP (12/14/2026 - 1/14/2027): The Desk plans to conduct approximately $12.4 billion in reinvestment purchases and an additional approximately $10 billion in reserve management purchases",
            "body": (
                "New York Fed open market desk operating plan for 12/14/2026 - 1/14/2027: "
                "The Desk plans to conduct approximately $12.4 billion in reinvestment purchases "
                "and an additional approximately $10 billion in reserve management purchases over the noted monthly period. "
                "Reserve management purchases (RMP) are outright Treasury purchases that add reserves (cash) to the banking system."
            ),
            "source": "Federal Reserve Bank of New York",
        }
        item = fn.build_nyfed_rmp_analysis(raw)
        self.assertIsNotNone(item)
        self.assertIn("124亿+100亿美元", item["title_zh"])
        self.assertEqual(item["facts"][0], {"label": "再投资购买", "value": "124亿美元"})
        self.assertEqual(item["facts"][1], {"label": "储备管理购买", "value": "100亿美元"})
        self.assertEqual(item["affected_assets"][0], "美债")
        self.assertEqual(item["impact"], "偏利好")

    def test_nyfed_rmp_parser_ignores_previous_period_amounts(self):
        raw = {
            **self.RAW,
            "feed": "nyfed_rmp",
            "title": "NY Fed Monthly Treasury/RMP Plan",
            "body": (
                "New York Fed open market desk operating plan for 1/15/2027 - 2/12/2027: "
                "The Desk plans to conduct approximately $13.0 billion in reinvestment purchases "
                "and no reserve management purchases over the noted monthly period. "
                "Previous period (12/14/2026 - 1/14/2027): The Desk plans to conduct approximately "
                "$12.4 billion in reinvestment purchases and an additional approximately $10 billion "
                "in reserve management purchases over the noted monthly period. Reserve management "
                "purchases (RMP) are outright Treasury purchases that add reserves (cash) to the banking system."
            ),
            "source": "Federal Reserve Bank of New York",
        }
        item = fn.build_nyfed_rmp_analysis(raw)
        self.assertIsNotNone(item)
        self.assertEqual(len(item["facts"]), 1)
        self.assertEqual(item["facts"][0]["value"], "130亿美元")
        self.assertNotIn("100亿美元", item["what"])

    def test_explain_picks_uses_deterministic_nyfed_analysis_without_llm(self):
        raw = {
            **self.RAW,
            "feed": "nyfed_rmp",
            "title": "NY Fed Restarts RMP (12/14/2026 - 1/14/2027): The Desk plans to conduct approximately $12.4 billion in reinvestment purchases and an additional approximately $10 billion in reserve management purchases",
            "body": (
                "New York Fed open market desk operating plan for 12/14/2026 - 1/14/2027: "
                "The Desk plans to conduct approximately $12.4 billion in reinvestment purchases "
                "and an additional approximately $10 billion in reserve management purchases over the noted monthly period. "
                "Reserve management purchases (RMP) are outright Treasury purchases that add reserves (cash) to the banking system."
            ),
            "source": "Federal Reserve Bank of New York",
        }
        with mock.patch.object(fn, "call_llm_json") as llm:
            explained = fn.explain_picks([raw], "test-key")
        llm.assert_not_called()
        self.assertIn(raw["key"], explained)
        self.assertEqual(explained[raw["key"]]["facts"][1]["value"], "100亿美元")

    def test_corrects_exact_unit_errors_instead_of_dropping_priority_news(self):
        item = fn.normalize_explained_item(
            {
                "id": 1,
                "title_zh": "纽约联储12月投12.4亿美元再投资",
                "what": "纽约联储计划进行12.4亿美元再投资购买和10亿美元储备管理购买。",
                "facts": [
                    {"label": "再投资购买", "value": "12.4亿美元"},
                    {"label": "储备管理购买", "value": "10亿美元"},
                ],
                "logic": ["联储买入国债", "银行准备金增加", "美股获得支撑"],
                "takeaway": "美股有小幅支撑",
                "affected_assets": ["美股"],
                "impact": "偏利好",
            },
            self.RAW,
        )
        self.assertIsNotNone(item)
        self.assertIn("124亿美元", item["title_zh"])
        self.assertEqual(item["facts"][0]["value"], "124亿美元")
        self.assertEqual(item["facts"][1]["value"], "100亿美元")

    def test_oil_news_prioritizes_crude_oil_and_drops_unrelated_assets(self):
        raw = {
            **self.RAW,
            "title": "Crude oil rebounds after military action near Hormuz",
            "body": ("Brent crude oil rose about 1% to $85 a barrel after a tanker was struck near the Strait of Hormuz. "
            "The maritime security report said the vessel caught fire, and traders said shipping risk in the strait could tighten supply "
            "if owners avoided the route or insurers raised war-risk premiums in the coming days."),
            "tag": "宏观",
        }
        item = fn.normalize_explained_item(
            {
                "id": 1,
                "title_zh": "油轮遇袭，布伦特油价涨约1%至85美元",
                "what": "油轮在霍尔木兹海峡附近遇袭，布伦特原油涨约1%至85美元/桶。",
                "facts": [
                    {"label": "油价", "value": "85美元/桶"},
                    {"label": "涨幅", "value": "约1%"},
                ],
                "logic": ["油轮遇袭", "供应风险上升", "油价涨至85美元"],
                "takeaway": "油价上涨，原油短期更有吸引力",
                "affected_assets": ["黄金", "美股", "比特币"],
                "impact": "中性",
            },
            raw,
        )
        self.assertEqual(item["affected_assets"][0], "原油")
        self.assertNotIn("黄金", item["affected_assets"])
        self.assertNotIn("比特币", item["affected_assets"])
        self.assertEqual(item["impact"], "偏利好")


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



class TestHeadlineWire(unittest.TestCase):
    def _wire_item(self, key, ts, title=None, feed="reuters"):
        item = make_candidate(key, title or f"Headline story {key}", feed=feed)
        item["ts"] = ts
        item["url"] = f"https://example.com/{key}"
        return item

    def test_wire_excludes_briefing_items_and_sorts_by_time_desc(self):
        old = self._wire_item("old1", 1000)
        new = self._wire_item("new1", 3000)
        mid = self._wire_item("mid1", 2000)
        in_briefing = self._wire_item("picked1", 4000)
        raw_items = [old, in_briefing, mid, new]
        final_items = [{"key": "picked1"}]
        previous = {"headlines": [
            {"key": k, "title_zh": f"标题{k}"} for k in ("old1", "new1", "mid1")
        ]}
        rows = fn.build_headline_wire(raw_items, final_items, previous=previous, api_key=None)
        keys = [r["key"] for r in rows]
        self.assertNotIn("picked1", keys)
        self.assertEqual(keys, ["new1", "mid1", "old1"])

    def test_wire_caps_at_max_headlines(self):
        raw_items = [self._wire_item(f"k{i}", 1000 + i) for i in range(40)]
        previous = {"headlines": [
            {"key": f"k{i}", "title_zh": f"标题{i}"} for i in range(40)
        ]}
        rows = fn.build_headline_wire(raw_items, [], previous=previous, api_key=None)
        self.assertEqual(len(rows), fn.TIER2_MAX_HEADLINES)

    def test_wire_uses_cached_translations_without_llm(self):
        item = self._wire_item("cached1", 2000, title="Cached story")
        previous = {"headlines": [{"key": "cached1", "title_zh": "已缓存的中文标题"}]}
        with mock.patch.object(fn, "call_llm_json") as llm:
            rows = fn.build_headline_wire([item], [], previous=previous, api_key="k")
        self.assertEqual(llm.call_count, 0)
        self.assertEqual(rows[0]["title_zh"], "已缓存的中文标题")

    def test_wire_translates_new_headlines_in_batch(self):
        item = self._wire_item("fresh1", 2000, title="Fresh breaking story")

        def fake_call(api_key, system_prompt, user_prompt, max_tokens, label):
            return {"items": [{"id": 1, "t": "新鲜的中文标题"}]}

        with mock.patch.object(fn, "call_llm_json", side_effect=fake_call) as llm:
            rows = fn.build_headline_wire([item], [], previous=None, api_key="k")
        self.assertEqual(llm.call_count, 1)
        self.assertEqual(rows[0]["title_zh"], "新鲜的中文标题")
        self.assertEqual(rows[0]["ts"], 2000)

    def test_wire_over_cap_serves_cache_only(self):
        cached_item = self._wire_item("c1", 2000, title="Cached story")
        fresh_item = self._wire_item("f1", 3000, title="Fresh story")
        previous = {"headlines": [{"key": "c1", "title_zh": "缓存标题"}]}
        with mock.patch.object(fn, "call_llm_json") as llm:
            rows = fn.build_headline_wire(
                [cached_item, fresh_item], [], previous=previous, api_key="k", allow_fresh=False
            )
        self.assertEqual(llm.call_count, 0)
        keys = [r["key"] for r in rows]
        self.assertEqual(keys, ["c1"])  # untranslated fresh items drop out over cap

    def test_wire_dedupes_near_identical_titles(self):
        a = self._wire_item("a1", 2000, title="Fed hikes rates by 25bp to 4 percent")
        b = self._wire_item("b1", 1999, title="Fed hikes rates by 25bp to 4 percent")
        with mock.patch.object(fn, "call_llm_json", return_value={"items": [{"id": 1, "t": "x"}]}):
            rows = fn.build_headline_wire([a, b], [], previous=None, api_key="k")
        self.assertEqual(len(rows), 1)


class TestParsePubDateHonesty(unittest.TestCase):
    def test_unparseable_date_is_flagged_estimated(self):
        ts, display, estimated = fn.parse_pub_date("not a real date at all")
        self.assertTrue(estimated)

    def test_parseable_date_is_not_estimated(self):
        ts, display, estimated = fn.parse_pub_date("Mon, 15 Dec 2025 08:00:00 +0000")
        self.assertFalse(estimated)
        self.assertTrue(display.endswith("16:00"))  # 08:00 UTC -> 16:00 Beijing



class TestPipelineHeadlineWire(unittest.TestCase):
    def test_pipeline_writes_headlines_into_payload(self):
        pick = make_candidate("p1", "Pick story with 5 percent move", body="x 1 " * 200)
        pick["ts"] = 1000
        pick["url"] = "https://example.com/p1"
        wire_only = make_candidate("w1", "Extra wire story about oil rising 2 percent", body="y 2 " * 200)
        wire_only["ts"] = 2000
        wire_only["url"] = "https://example.com/w1"
        analysis = {
            "key": "p1", "title": "测试标题", "title_zh": "测试标题",
            "what": "w", "facts": [], "logic": [], "takeaway": "t",
            "summary_zh": "w", "ai_verdict": "", "impact": "中性",
            "affected_assets": ["美股"], "is_breaking": False, "tag": "宏观",
            "source": "Test", "published_at": "12-15 10:00", "ts": 1000,
            "url": "https://example.com/p1", "has_source_text": True,
        }

        def fake_call(api_key, system_prompt, user_prompt, max_tokens, label):
            if label == "headline":
                return {"items": [{"id": 1, "t": "油价上涨2%快讯"}]}
            raise AssertionError(f"unexpected llm call: {label}")

        with (
            mock.patch.dict("os.environ", {"LLM_API_KEY": "test-key"}),
            mock.patch.object(fn, "collect_raw_items", return_value=[pick, wire_only]),
            mock.patch.object(fn, "select_candidates", side_effect=lambda x, **kw: x),
            mock.patch.object(fn, "prefetch_priority_bodies", return_value=None),
            mock.patch.object(fn, "select_picks", return_value=[pick]),
            mock.patch.object(fn, "explain_picks", return_value={"p1": analysis}),
            mock.patch.object(fn, "call_llm_json", side_effect=fake_call),
        ):
            payload = fn.build_news_payload(previous=None)
        self.assertIsNotNone(payload)
        self.assertIn("headlines", payload)
        keys = [row["key"] for row in payload["headlines"]]
        self.assertIn("w1", keys)
        self.assertNotIn("p1", keys)  # briefing items never duplicate into the wire
        row = next(r for r in payload["headlines"] if r["key"] == "w1")
        self.assertEqual(row["title_zh"], "油价上涨2%快讯")

    def test_wire_skips_fresh_translation_over_cap(self):
        wire_only = make_candidate("w1", "Extra wire story about oil rising 2 percent", body="y 2 " * 200)
        wire_only["ts"] = 2000
        wire_only["url"] = "https://example.com/w1"
        today = fn.datetime.now(fn.BEIJING_TZ).strftime("%Y-%m-%d")
        previous = {
            "engine": fn.ENGINE_VERSION,
            "ai_enabled": True,
            "llm_usage": {"date": today, "tokens": fn.LLM_DAILY_TOKEN_SOFT_CAP + 1},
            "items": [{"key": "p1", "title_zh": "旧", "facts": [{"label": "x", "value": "1"}]}],
        }

        with (
            mock.patch.dict("os.environ", {"LLM_API_KEY": "test-key"}),
            mock.patch.object(fn, "collect_raw_items", return_value=[wire_only]),
            mock.patch.object(fn, "select_candidates", side_effect=lambda x, **kw: x),
            mock.patch.object(fn, "prefetch_priority_bodies", return_value=None),
            mock.patch.object(fn, "select_picks", return_value=[]),
            mock.patch.object(fn, "explain_picks", return_value={}),
            mock.patch.object(fn, "call_llm_json") as llm_mock,
        ):
            payload = fn.build_news_payload(previous)
        if payload is not None:
            # over cap: no headline translation call may happen
            for call in llm_mock.call_args_list:
                self.assertNotEqual(call[0][4], "headline")



class TestHeadlineMigration(unittest.TestCase):
    def test_unchanged_candidates_still_rebuild_when_headlines_missing(self):
        today = fn.datetime.now(fn.BEIJING_TZ).strftime("%Y-%m-%d")
        cand = make_candidate("k1", "Fed raises rates 25bp", body="x 1 " * 200)
        cand["ts"] = 1000
        cand["url"] = "https://example.com/k1"
        previous = {
            "engine": fn.ENGINE_VERSION,
            "ai_enabled": True,
            "llm_usage": {"date": today, "tokens": 10},
            "items": [{"key": "k1", "title_zh": "旧", "facts": [{"label": "x", "value": "1"}]}],
            # NOTE: no headlines field -> legacy payload must rebuild once
        }

        with (
            mock.patch.dict("os.environ", {"LLM_API_KEY": "test-key"}),
            mock.patch.object(fn, "collect_raw_items", return_value=[cand]),
            mock.patch.object(fn, "select_candidates", side_effect=lambda x, **kw: x),
            mock.patch.object(fn, "prefetch_priority_bodies", return_value=None),
            mock.patch.object(fn, "candidates_signature", return_value="sig-same"),
            mock.patch.object(fn, "select_picks", return_value=[]),
            mock.patch.object(fn, "explain_picks", return_value={}),
        ):
            previous["candidates_sig"] = "sig-same"
            payload = fn.build_news_payload(previous)
        self.assertIsNotNone(payload, "legacy payload without headlines must rebuild")

    def test_unchanged_candidates_exit_early_once_headlines_present(self):
        today = fn.datetime.now(fn.BEIJING_TZ).strftime("%Y-%m-%d")
        cand = make_candidate("k1", "Fed raises rates 25bp", body="x 1 " * 200)
        cand["ts"] = 1000
        cand["url"] = "https://example.com/k1"
        previous = {
            "engine": fn.ENGINE_VERSION,
            "ai_enabled": True,
            "llm_usage": {"date": today, "tokens": 10},
            "items": [{"key": "k1", "title_zh": "旧", "facts": [{"label": "x", "value": "1"}]}],
            "headlines": [],
            "candidates_sig": "sig-same",
        }
        with (
            mock.patch.dict("os.environ", {"LLM_API_KEY": "test-key"}),
            mock.patch.object(fn, "collect_raw_items", return_value=[cand]),
            mock.patch.object(fn, "select_candidates", side_effect=lambda x, **kw: x),
            mock.patch.object(fn, "prefetch_priority_bodies", return_value=None),
            mock.patch.object(fn, "candidates_signature", return_value="sig-same"),
        ):
            payload = fn.build_news_payload(previous)
        self.assertIsNone(payload, "with headlines present, unchanged candidates exit early")



class TestGroqStageRoutingV4(unittest.TestCase):
    def test_stage1_prefers_gpt_oss_20b_and_stage2_prefers_120b(self):
        s1_models = fn.select_groq_stage_models("select", "openai/gpt-oss-120b", True)
        self.assertEqual(s1_models[0], "openai/gpt-oss-20b")
        h_models = fn.select_groq_stage_models("headlines", "openai/gpt-oss-120b", True)
        self.assertEqual(h_models[0], "openai/gpt-oss-20b")
        s2_models = fn.select_groq_stage_models("explain", "openai/gpt-oss-120b", True)
        self.assertEqual(s2_models[0], "openai/gpt-oss-120b")

    def test_v4_official_and_maritime_feeds_registered(self):
        feed_names = {f[0] for f in fn.RSS_FEEDS}
        for required in ("bis_fsi_publs", "bis_cbspeeches", "nyfed_lse", "stlouisfed_blog", "maritime_exec", "splash247", "oaktree_memo", "jpm_making_sense", "vanguard_perspectives"):
            self.assertIn(required, feed_names)



class TestReportDigestsArchiveV402(unittest.TestCase):
    def test_update_report_digests_persists_report_items_and_prunes_expired(self):
        now_ts = 1_766_670_000
        old_ts = now_ts - 12 * 86400
        recent_ts = now_ts - 3 * 86400
        prev = [
            {
                "key": "old1",
                "title": "FOMC old decision",
                "takeaway": "太旧应被清理",
                "facts": [{"label": "利率", "value": "5.0%"}],
                "ts": old_ts,
            },
            {
                "key": "keep1",
                "title": "BOJ holds policy rate steady",
                "title_zh": "日本央行维持利率不变",
                "takeaway": "日央行按兵不动缓解套息平仓担忧。",
                "facts": [{"label": "政策利率", "value": "0.50%"}],
                "ts": recent_ts,
            },
        ]
        ai_items = [
            {
                "key": "new_pce",
                "title": "US Core PCE cools to 2.6%",
                "title_zh": "美国核心PCE回落至2.6%",
                "takeaway": "通胀缓和打开降息空间。",
                "what": "核心PCE符合预期。",
                "facts": [{"label": "核心PCE", "value": "2.6%"}],
                "source": "Reuters",
                "url": "https://example.com/pce",
                "ts": now_ts - 3600,
            },
            {
                "key": "non_report",
                "title": "Random celebrity launches drink",
                "title_zh": "某明星推出新饮料",
                "takeaway": "与宏观无关",
                "facts": [],
                "ts": now_ts - 1800,
            },
        ]
        archived = fn.update_report_digests(prev, ai_items, now_ts=now_ts, retention_days=10)
        keys = [d["key"] for d in archived]
        self.assertIn("new_pce", keys)
        self.assertIn("keep1", keys)
        self.assertNotIn("old1", keys)
        self.assertNotIn("non_report", keys)

if __name__ == "__main__":
    unittest.main()
