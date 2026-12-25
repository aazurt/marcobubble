import sys
import types
import unittest
import unittest.mock
import pandas as pd

for _mod in ("yfinance", "fredapi"):
    try:
        __import__(_mod)
    except ImportError:
        m = types.ModuleType(_mod)
        if _mod == "fredapi":
            m.Fred = object
        sys.modules[_mod] = m

import fetch_data


class TestMacroPulseV4(unittest.TestCase):
    def test_filter_month_end_spikes_removes_month_end_window(self):
        # 2026-10-30 is Friday (last business day of Oct), 2026-10-29 is -1 bday, 2026-11-02 is +1 bday
        dates = pd.to_datetime([
            "2026-10-27",
            "2026-10-28",
            "2026-10-29",
            "2026-10-30",
            "2026-11-02",
            "2026-11-03",
        ])
        s = pd.Series([2.0, 3.0, 25.0, 32.0, 18.0, 4.0], index=dates)
        filtered = fetch_data.filter_month_end_spikes(s)
        # Mid-month points stay, month-end ±1 business day window is filtered out
        self.assertIn(pd.Timestamp("2026-10-27"), filtered.index)
        self.assertIn(pd.Timestamp("2026-10-28"), filtered.index)
        self.assertIn(pd.Timestamp("2026-11-03"), filtered.index)
        self.assertNotIn(pd.Timestamp("2026-10-30"), filtered.index)
        self.assertLessEqual(float(filtered.max()), 5.0)

    def test_calc_macro_pulse_v4_orthogonal_weights_and_no_fuse(self):
        res = fetch_data.calc_macro_pulse_v4(
            pillar_scores={
                "net_liquidity": 80.0,   # 25% -> 20.0
                "repo_plumbing": 60.0,   # 10% -> 6.0
                "g3_carry": 50.0,        # 10% -> 5.0
                "nfci_core": 70.0,       # 20% -> 14.0
                "dfii10": 60.0,          # 15% -> 9.0
                "broad_usd": 40.0,       # 10% -> 4.0
                "yield_curve": 50.0,     # 10% -> 5.0
            },
            fuse_inputs={
                "hy_oas_bps": 320.0,
                "hy_oas_20d_change_bps": 15.0,
                "ofr_fsi_credit": -0.4,
                "vix_ratio": 0.88,
                "vix_ratio_gt1_days": 0,
                "sofr_iorb_bps": 3.0,
                "srf_billion": 0.0,
                "usdjpy_5d_pct": -0.8,
                "vix": 15.0,
            },
            sahm_value=0.20,
        )
        self.assertAlmostEqual(res["base_score"], 63.0, places=1)
        self.assertEqual(res["fuse_penalty"], 0.0)
        self.assertAlmostEqual(res["score"], 63.0, places=1)
        self.assertEqual(res["active_fuses"], [])
        self.assertEqual(res["status"], "中性")
        self.assertFalse(res["sahm_tag"]["triggered"])

    def test_calc_macro_pulse_v4_sahm_does_not_change_main_score(self):
        base_kwargs = dict(
            pillar_scores={
                "net_liquidity": 70.0,
                "repo_plumbing": 70.0,
                "g3_carry": 70.0,
                "nfci_core": 70.0,
                "dfii10": 70.0,
                "broad_usd": 70.0,
                "yield_curve": 70.0,
            },
            fuse_inputs={
                "hy_oas_bps": 300.0,
                "hy_oas_20d_change_bps": 0.0,
                "ofr_fsi_credit": -0.5,
                "vix_ratio": 0.85,
                "vix_ratio_gt1_days": 0,
                "sofr_iorb_bps": 2.0,
                "srf_billion": 0.0,
                "usdjpy_5d_pct": 0.5,
                "vix": 14.0,
            },
        )
        r_low = fetch_data.calc_macro_pulse_v4(**base_kwargs, sahm_value=0.10)
        r_high = fetch_data.calc_macro_pulse_v4(**base_kwargs, sahm_value=0.57)
        self.assertEqual(r_low["score"], r_high["score"])
        self.assertTrue(r_high["sahm_tag"]["triggered"])

    def test_calc_macro_pulse_v4_single_fuse_and_cap_35(self):
        # Single repo freeze fuse
        r_repo = fetch_data.calc_macro_pulse_v4(
            pillar_scores={k: 60.0 for k in (
                "net_liquidity", "repo_plumbing", "g3_carry",
                "nfci_core", "dfii10", "broad_usd", "yield_curve"
            )},
            fuse_inputs={
                "hy_oas_bps": 300.0,
                "hy_oas_20d_change_bps": 10.0,
                "ofr_fsi_credit": 0.0,
                "vix_ratio": 0.90,
                "vix_ratio_gt1_days": 0,
                "sofr_iorb_bps": 32.0,
                "srf_billion": 50.0,
                "usdjpy_5d_pct": 0.0,
                "vix": 16.0,
            },
            sahm_value=0.20,
        )
        self.assertEqual(len(r_repo["active_fuses"]), 1)
        self.assertEqual(r_repo["active_fuses"][0]["id"], "repo_freeze")
        self.assertEqual(r_repo["fuse_penalty"], -10.0)
        self.assertAlmostEqual(r_repo["score"], 50.0, places=1)

        # All 4 fuses triggered simultaneously -> capped at -35, and floor at 0
        r_all = fetch_data.calc_macro_pulse_v4(
            pillar_scores={k: 30.0 for k in (
                "net_liquidity", "repo_plumbing", "g3_carry",
                "nfci_core", "dfii10", "broad_usd", "yield_curve"
            )},
            fuse_inputs={
                "hy_oas_bps": 580.0,
                "hy_oas_20d_change_bps": 130.0,
                "ofr_fsi_credit": 2.2,
                "vix_ratio": 1.22,
                "vix_ratio_gt1_days": 3,
                "sofr_iorb_bps": 35.0,
                "srf_billion": 60.0,
                "usdjpy_5d_pct": -5.2,
                "vix": 34.0,
            },
            sahm_value=0.60,
        )
        self.assertEqual(len(r_all["active_fuses"]), 4)
        self.assertEqual(r_all["fuse_penalty"], -35.0)
        self.assertEqual(r_all["score"], 0.0)
        self.assertEqual(r_all["status"], "紧缩")

    def test_vol_inversion_filters_single_day_flash_crash(self):
        r_1day = fetch_data.calc_macro_pulse_v4(
            pillar_scores={k: 60.0 for k in (
                "net_liquidity", "repo_plumbing", "g3_carry",
                "nfci_core", "dfii10", "broad_usd", "yield_curve"
            )},
            fuse_inputs={
                "hy_oas_bps": 300.0,
                "hy_oas_20d_change_bps": 0.0,
                "ofr_fsi_credit": 0.0,
                "vix_ratio": 1.05,
                "vix_ratio_gt1_days": 1,
                "sofr_iorb_bps": 2.0,
                "srf_billion": 0.0,
                "usdjpy_5d_pct": 0.0,
                "vix": 22.0,
            },
            sahm_value=0.10,
        )
        self.assertEqual(r_1day["active_fuses"], [])



class TestCrossRatiosV4(unittest.TestCase):
    def test_stock_bond_airbag_failed_when_corr_gt_030_for_4_weeks(self):
        idx = pd.bdate_range("2025-01-02", periods=220)
        # Construct positively correlated SPY & ZN=F returns across the last 160 days
        rng = pd.Series(range(220), index=idx, dtype="float64")
        import numpy as np
        shocks = np.sin(np.linspace(0, 40, 220)) * 0.015
        spy = pd.Series(100.0 * np.cumprod(1.0 + shocks), index=idx)
        zn = pd.Series(110.0 * np.cumprod(1.0 + shocks * 0.8), index=idx)
        ratios = fetch_data.calc_cross_ratios({"SPY": spy, "ZN=F": zn})
        self.assertEqual(ratios["stock_bond_corr"]["regime"], "airbag_failed")
        self.assertGreater(ratios["stock_bond_corr"]["corr_126d"], 0.30)

    def test_brent_wti_geopolitical_shock_and_gold_oil_dual_condition(self):
        idx = pd.bdate_range("2024-01-02", periods=400)
        import numpy as np
        wti = pd.Series(np.linspace(80.0, 80.0, 400), index=idx)
        # Drop WTI > 20% over the last 63 days
        wti.iloc[-63:] = np.linspace(80.0, 58.0, 63)
        brent = wti.copy() + 3.0
        brent.iloc[-1] = wti.iloc[-1] + 9.0  # $9 spread -> geo shock
        gld = pd.Series(np.linspace(220.0, 360.0, 400), index=idx)
        hg = pd.Series(np.linspace(4.0, 4.8, 400), index=idx)
        si = pd.Series(np.linspace(28.0, 30.0, 400), index=idx)
        ratios = fetch_data.calc_cross_ratios({
            "CL=F": wti, "BZ=F": brent, "GLD": gld, "HG=F": hg, "SI=F": si
        })
        self.assertTrue(ratios["brent_wti"]["geo_shock"])
        self.assertAlmostEqual(ratios["brent_wti"]["spread"], 9.0, places=1)
        self.assertTrue(ratios["gold_oil"]["deflation_shock"])
        self.assertIn("tanh_z", ratios["copper_gold"])
        self.assertIn("ratio", ratios["gold_silver"])



class TestEiaSnapshotsV4(unittest.TestCase):
    def test_eia_no_key_returns_empty_gracefully(self):
        self.assertEqual(fetch_data.fetch_eia_inventory_snapshots(api_key=""), {})

    def test_format_eia_crude_snapshot_zero_token(self):
        snap = fetch_data.format_eia_inventory_snapshot(
            kind="crude",
            latest_val=425000.0,
            prev_val=428500.0,
            period="2026-12-18",
        )
        self.assertIn("原油库存", snap["headline"])
        self.assertIn("-350", snap["headline"])
        self.assertEqual(snap["source"], "美国能源信息署 EIA")



class TestG3DarkValvesV4(unittest.TestCase):
    def test_parse_mof_jgb_csv_extracts_2y_and_10y(self):
        sample_csv = """Interest Rate (Current Month)
Date,1Y,2Y,3Y,5Y,10Y,20Y
2026/12/18,0.85,1.02,1.15,1.35,1.82,2.45
2026/12/21,0.88,1.05,1.18,1.38,1.85,2.48
"""
        df = fetch_data.parse_mof_jgb_csv(sample_csv)
        self.assertIn("2Y", df.columns)
        self.assertIn("10Y", df.columns)
        self.assertAlmostEqual(float(df["2Y"].iloc[-1]), 1.05, places=2)
        self.assertAlmostEqual(float(df["10Y"].iloc[-1]), 1.85, places=2)

    def test_calc_china_credit_impulse_accelerating_vs_decelerating(self):
        idx = pd.date_range("2024-03-31", periods=6, freq="QE")
        # Accelerating second-order diff: deltas = [1, 1, 1, 2, 4] -> accel = +2
        s_acc = pd.Series([200.0, 201.0, 202.0, 203.0, 205.0, 209.0], index=idx)
        res_acc = fetch_data.calc_china_credit_impulse(s_acc)
        self.assertEqual(res_acc["direction"], "accelerating")
        self.assertGreater(res_acc["impulse"], 0.0)
        self.assertGreater(res_acc["score"], 50.0)

        # Decelerating second-order diff: deltas = [4, 4, 4, 2, 0] -> accel = -2
        s_dec = pd.Series([200.0, 204.0, 208.0, 212.0, 214.0, 214.0], index=idx)
        res_dec = fetch_data.calc_china_credit_impulse(s_dec)
        self.assertEqual(res_dec["direction"], "decelerating")
        self.assertLess(res_dec["impulse"], 0.0)
        self.assertLess(res_dec["score"], 50.0)



class TestCrackGscpiGprV4(unittest.TestCase):
    def test_calc_crack_spread_321_formula_and_thresholds(self):
        idx = pd.bdate_range("2026-01-02", periods=10)
        # RB=$2.80/gal, HO=$3.00/gal, CL=$70/bbl -> (2*2.8*42 + 3.0*42 - 3*70)/3 = (235.2+126-210)/3 = 50.4
        rb = pd.Series([2.80] * 10, index=idx)
        ho = pd.Series([3.00] * 10, index=idx)
        cl = pd.Series([70.0] * 10, index=idx)
        res = fetch_data.calc_crack_spread_321(rb, ho, cl)
        self.assertAlmostEqual(res["spread"], 50.4, places=1)
        self.assertTrue(res["inflation_alert"])
        self.assertFalse(res["demand_weak"])

    def test_summarize_gscpi_and_gpr_thresholds(self):
        out = fetch_data.summarize_gscpi_and_gpr(gscpi_val=1.18, gpr_val=152.0, gprt_val=165.0, gpra_val=138.0)
        self.assertTrue(out["gscpi"]["supply_chain_alert"])
        self.assertTrue(out["gpr"]["elevated"])
        self.assertEqual(out["gpr"]["dominant"], "threat")



class TestMonthlySma10V4(unittest.TestCase):
    def test_calc_monthly_10m_sma_detects_below_2pct_buffer(self):
        idx = pd.date_range("2025-01-31", periods=14, freq="ME")
        # 13 months around 100, then last month drops to 92 -> below 0.98 * sma10m
        s = pd.Series([100.0] * 13 + [92.0], index=idx)
        res = fetch_data.calc_monthly_10m_sma(s)
        self.assertTrue(res["below_buffer"])
        self.assertLess(res["monthly_close"], res["buffer_line"])



class TestDataProfilesV4(unittest.TestCase):
    def test_commercial_mode_blocks_restricted_fred_and_maps_etf_proxies(self):
        import data_profiles as dp
        self.assertTrue(dp.is_fred_allowed("BAMLH0A0HYM2", mode="personal"))
        self.assertFalse(dp.is_fred_allowed("BAMLH0A0HYM2", mode="commercial"))
        self.assertTrue(dp.is_fred_allowed("DTWEXBGS", mode="commercial"))
        self.assertEqual(dp.resolve_symbol("CL=F", mode="personal"), "CL=F")
        self.assertEqual(dp.resolve_symbol("CL=F", mode="commercial"), "USO")
        self.assertEqual(dp.resolve_symbol("3033.HK", mode="commercial"), "KWEB")
        self.assertEqual(dp.resolve_symbol("ZN=F", mode="commercial"), "IEF")



class TestReportSnapshotsV402(unittest.TestCase):
    def test_fetch_report_snapshots_covers_central_banks_china_and_ism(self):
        idx_m = pd.date_range("2025-01-01", periods=16, freq="MS")
        series_map = {
            "DFEDTARU": pd.Series([4.50] * 15 + [4.25], index=idx_m),
            "DFEDTARL": pd.Series([4.25] * 15 + [4.00], index=idx_m),
            "ECBDFR": pd.Series([3.00] * 15 + [2.75], index=idx_m),
            "IRSTCI01JPM156N": pd.Series([0.25] * 15 + [0.50], index=idx_m),
            "CPALTT01CNM659N": pd.Series([0.2] * 15 + [0.4], index=idx_m),
            "IRSTCI01CNM156N": pd.Series([1.60] * 15 + [1.50], index=idx_m),
            "INDPRO": pd.Series([100.0 + i * 0.2 for i in range(16)], index=idx_m),
        }

        def fake_fetch(fred, sid, start):
            if sid in series_map:
                return series_map[sid]
            return pd.Series(dtype=float)

        with (
            unittest.mock.patch.object(fetch_data, "fetch_fred_series", side_effect=fake_fetch),
            unittest.mock.patch.object(fetch_data, "fetch_eia_inventory_snapshots", return_value={}),
            unittest.mock.patch.object(fetch_data, "fetch_targeted_report_snapshots", return_value={}),
        ):
            snaps = fetch_data.fetch_report_snapshots(object())

        for key in ("us_fomc", "ecb_rate", "boj_rate", "cn_cpi", "cn_lpr", "us_ism"):
            self.assertIn(key, snaps, f"missing official snapshot for {key}")
            self.assertTrue(snaps[key].get("takeaway"), f"{key} missing takeaway")
            self.assertTrue(snaps[key].get("facts"), f"{key} missing facts")


class TestTargetedReportSnapshotsV403(unittest.TestCase):
    def test_extract_report_facts_from_title_parses_pct_dollar_and_pmi(self):
        f1 = fetch_data.extract_report_facts_from_title(
            "Taiwan export orders rise 14.3% y/y to $58.4 billion in November - Reuters"
        )
        vals1 = [x["value"] for x in f1]
        self.assertTrue(any("14.3%" in v for v in vals1), f"missing pct in {f1}")
        self.assertTrue(any("58.4" in v for v in vals1), f"missing dollar amount in {f1}")

        f2 = fetch_data.extract_report_facts_from_title(
            "China official manufacturing PMI rises to 50.3 in November - Bloomberg"
        )
        vals2 = [x["value"] for x in f2]
        self.assertTrue(any("50.3" in v for v in vals2), f"missing PMI value in {f2}")

    def test_build_targeted_report_snapshot_picks_authoritative_recent_entry(self):
        now_ts = 1_766_670_000
        spec = {
            "key": "tw_moea",
            "label": "台湾经济部外销订单",
            "takeaway": "全球 AI 服务器与消费电子供应链最硬的订单晴雨表，超预期利好科技股与铜。",
            "keywords": ("taiwan", "export orders"),
        }
        entries = [
            {
                "title": "Taiwan export orders jump 14.3% y/y to $58.4 billion in Nov - Reuters",
                "source": "Reuters",
                "ts": now_ts - 3 * 86400,
                "date": "2026-12-21",
                "url": "https://example.com/moea",
            },
            {
                "title": "Old Taiwan export orders story from last year - Unknown Blog",
                "source": "Unknown Blog",
                "ts": now_ts - 90 * 86400,
                "date": "2026-09-20",
                "url": "https://example.com/old",
            },
        ]
        snap = fetch_data.build_targeted_report_snapshot(spec, entries, now_ts=now_ts)
        self.assertIsNotNone(snap)
        self.assertIn("14.3%", snap["headline"])
        self.assertEqual(snap["takeaway"], spec["takeaway"])
        self.assertTrue(len(snap["facts"]) >= 1)
        self.assertIn("Reuters", snap["source"])

if __name__ == "__main__":
    unittest.main()
