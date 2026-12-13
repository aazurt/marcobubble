#!/usr/bin/env python3
"""
Macro Pulse + World Bubble v2.0 Data Engine
Fetches FRED & Yahoo Finance data, computes liquidity/macro scores and asset bubble scores,
and writes docs/dashboard_data.json for the MacroBubble Android app.
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import yfinance as yf
from fredapi import Fred

ROOT_DIR = Path(__file__).resolve().parent.parent
OUTPUT_PATH = ROOT_DIR / "docs" / "dashboard_data.json"
BEIJING_TZ = timezone(timedelta(hours=8))

ASSETS = [
    {"symbol": "SPY", "name": "标普500", "category": "美股", "has_pe": True},
    {"symbol": "QQQ", "name": "纳指100", "category": "美股", "has_pe": True},
    {"symbol": "ASHR", "name": "沪深300", "category": "A股", "has_pe": True},
    {"symbol": "3033.HK", "name": "恒生科技", "category": "港股", "has_pe": True},
    {"symbol": "EWJ", "name": "日经/日本", "category": "日股", "has_pe": True},
    {"symbol": "GLD", "name": "现货黄金", "category": "商品", "has_pe": False},
    {"symbol": "BTC-USD", "name": "比特币", "category": "加密", "has_pe": False},
]


def calc_percentile(series: pd.Series, reverse: bool = False, years: int = 5) -> float:
    """Compute historical percentile of the latest value over the trailing `years` window."""
    s = series.dropna()
    if s.empty:
        return 50.0
    cutoff = s.index.max() - pd.DateOffset(years=years)
    window = s[s.index >= cutoff]
    if window.empty:
        window = s
    latest = float(window.iloc[-1])
    pct = float((window <= latest).mean() * 100.0)
    if reverse:
        pct = 100.0 - pct
    return round(float(np.clip(pct, 0.0, 100.0)), 1)


def to_sparkline(series: pd.Series, points: int = 30, decimals: int = 2) -> list[float]:
    """Extract the last `points` valid values as a JSON-safe float list."""
    s = series.dropna().tail(points)
    return [round(float(v), decimals) for v in s.tolist()]


def calc_wilder_weekly_rsi(daily_close: pd.Series, period: int = 14) -> float:
    """Resample daily close to W-FRI and compute 14-week Wilder RSI via ewm(alpha=1/14)."""
    weekly = daily_close.resample("W-FRI").last().dropna()
    if len(weekly) < period + 2:
        return 50.0
    delta = weekly.diff()
    gain = delta.clip(lower=0.0)
    loss = -delta.clip(upper=0.0)
    avg_gain = gain.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    rsi = 100.0 - (100.0 / (1.0 + rs))
    # When avg_loss == 0 and avg_gain > 0, RSI is 100; when both 0, 50.
    rsi = rsi.where(avg_loss != 0.0, np.where(avg_gain > 0.0, 100.0, 50.0))
    latest = rsi.dropna()
    if latest.empty:
        return 50.0
    return round(float(np.clip(latest.iloc[-1], 0.0, 100.0)), 1)


def fetch_fred_series(fred: Fred, series_id: str, start_date: str) -> pd.Series:
    s = fred.get_series(series_id, observation_start=start_date)
    s = pd.Series(s, dtype="float64")
    s.index = pd.to_datetime(s.index)
    s = s.sort_index()
    return s


def fetch_yf_close(symbol: str, start_date: str) -> pd.Series:
    ticker = yf.Ticker(symbol)
    hist = ticker.history(start=start_date, auto_adjust=True)
    if hist is None or hist.empty or "Close" not in hist.columns:
        raise ValueError(f"No price history returned by yfinance for {symbol}")
    close = hist["Close"].dropna().astype("float64")
    if close.index.tz is not None:
        close.index = close.index.tz_localize(None)
    return close.sort_index()


def build_macro_pulse(fred: Fred, start_date: str) -> tuple[dict[str, Any], float]:
    print("Fetching FRED series (WALCL, WTREGEN, RRPONTSYD, NFCI, DFII10, DGS10)...")
    walcl = fetch_fred_series(fred, "WALCL", start_date)
    wtregen = fetch_fred_series(fred, "WTREGEN", start_date)
    rrp = fetch_fred_series(fred, "RRPONTSYD", start_date)
    nfci = fetch_fred_series(fred, "NFCI", start_date)
    dfii10 = fetch_fred_series(fred, "DFII10", start_date)
    dgs10 = fetch_fred_series(fred, "DGS10", start_date)

    print("Fetching US Dollar Index (DX-Y.NYB)...")
    dxy = fetch_yf_close("DX-Y.NYB", start_date)

    # 1. Net Liquidity 13-week momentum (35%)
    # WALCL & WTREGEN are in millions of USD; RRPONTSYD is in billions of USD (*1000 -> millions)
    liq_df = pd.concat(
        {"walcl": walcl, "tga": wtregen, "rrp_m": rrp * 1000.0},
        axis=1,
    ).sort_index()
    liq_weekly = liq_df.ffill().resample("W-FRI").last().ffill().dropna()
    net_liq = liq_weekly["walcl"] - liq_weekly["tga"] - liq_weekly["rrp_m"]
    net_liq_mom = (net_liq.pct_change(13) * 100.0).dropna()
    liq_score = calc_percentile(net_liq_mom, reverse=False, years=5)
    liq_latest_trillion = round(float(net_liq.iloc[-1]) / 1_000_000.0, 2)
    liq_mom_latest = round(float(net_liq_mom.iloc[-1]), 2)

    # 2. Chicago Fed NFCI (25%, reverse percentile)
    nfci_clean = nfci.dropna()
    nfci_score = calc_percentile(nfci_clean, reverse=True, years=5)
    nfci_latest = round(float(nfci_clean.iloc[-1]), 3)

    # 3. 10Y Real Yield DFII10 (20%, reverse percentile)
    dfii10_clean = dfii10.dropna()
    dfii10_score = calc_percentile(dfii10_clean, reverse=True, years=5)
    dfii10_latest = round(float(dfii10_clean.iloc[-1]), 2)

    # 4. US Dollar Index DX-Y.NYB (20%, reverse percentile)
    dxy_clean = dxy.dropna()
    dxy_score = calc_percentile(dxy_clean, reverse=True, years=5)
    dxy_latest = round(float(dxy_clean.iloc[-1]), 2)

    # DGS10 for ERP
    dgs10_clean = dgs10.dropna()
    dgs10_latest = round(float(dgs10_clean.iloc[-1]), 2)

    total_score = round(
        liq_score * 0.35
        + nfci_score * 0.25
        + dfii10_score * 0.20
        + dxy_score * 0.20,
        1,
    )

    if total_score >= 65:
        status = "宽松"
    elif total_score >= 35:
        status = "中性"
    else:
        status = "紧缩"

    macro_pulse = {
        "score": total_score,
        "status": status,
        "dgs10": dgs10_latest,
        "indicators": [
            {
                "id": "net_liquidity",
                "name": "美元净流动性 (13周冲量)",
                "weight": 0.35,
                "value": liq_mom_latest,
                "unit": "%",
                "subtitle": f"净流动性 ${liq_latest_trillion}T",
                "score": liq_score,
                "sparkline": to_sparkline(net_liq_mom, points=30, decimals=2),
            },
            {
                "id": "nfci",
                "name": "芝加哥联储金融状况 (NFCI)",
                "weight": 0.25,
                "value": nfci_latest,
                "unit": "",
                "subtitle": "越低越宽松 (5年反向分位)",
                "score": nfci_score,
                "sparkline": to_sparkline(nfci_clean, points=30, decimals=3),
            },
            {
                "id": "dfii10",
                "name": "10Y 美债实际利率 (DFII10)",
                "weight": 0.20,
                "value": dfii10_latest,
                "unit": "%",
                "subtitle": "越低越友好 (5年反向分位)",
                "score": dfii10_score,
                "sparkline": to_sparkline(dfii10_clean, points=30, decimals=2),
            },
            {
                "id": "dxy",
                "name": "美元指数 (DXY)",
                "weight": 0.20,
                "value": dxy_latest,
                "unit": "",
                "subtitle": "越弱越利好非美/黄金",
                "score": dxy_score,
                "sparkline": to_sparkline(dxy_clean, points=30, decimals=2),
            },
        ],
    }

    return macro_pulse, dgs10_latest


def build_world_bubble(start_date: str, dgs10_latest: float) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []

    for asset in ASSETS:
        symbol = asset["symbol"]
        print(f"Fetching asset {symbol} ({asset['name']})...")
        ticker = yf.Ticker(symbol)
        close = fetch_yf_close(symbol, start_date)

        price = round(float(close.iloc[-1]), 2)
        ma200 = close.rolling(window=200).mean()
        dev_series = (((close - ma200) / ma200) * 100.0).dropna()
        dev_latest = round(float(dev_series.iloc[-1]), 2)
        dev_pct = calc_percentile(dev_series, reverse=False, years=5)

        weekly_rsi = calc_wilder_weekly_rsi(close, period=14)

        pe: float | None = None
        erp: float | None = None
        erp_bubble_score: float | None = None

        if asset["has_pe"]:
            try:
                info = ticker.info or {}
                raw_pe = info.get("trailingPE")
                if raw_pe is not None and isinstance(raw_pe, (int, float)) and raw_pe > 0:
                    pe = round(float(raw_pe), 2)
                    erp = round((100.0 / pe) - dgs10_latest, 2)
                    # ERP mapping: <=0% -> 100, >=5% -> 0
                    erp_bubble_score = round(
                        float(np.clip((5.0 - erp) / 5.0 * 100.0, 0.0, 100.0)),
                        1,
                    )
            except Exception as exc:
                print(f"Warning: failed to read trailingPE for {symbol}: {exc}")

        if pe is not None and erp_bubble_score is not None:
            bubble_score = round(
                dev_pct * 0.45 + weekly_rsi * 0.35 + erp_bubble_score * 0.20,
                1,
            )
        else:
            bubble_score = round(dev_pct * 0.55 + weekly_rsi * 0.45, 1)

        if bubble_score >= 75:
            status = "过热"
        elif bubble_score <= 25:
            status = "低估"
        else:
            status = "正常"

        results.append(
            {
                "symbol": symbol,
                "name": asset["name"],
                "category": asset["category"],
                "price": price,
                "ma200_dev": dev_latest,
                "dev_pct": dev_pct,
                "weekly_rsi": weekly_rsi,
                "pe": pe,
                "erp": erp,
                "erp_bubble_score": erp_bubble_score,
                "bubble_score": bubble_score,
                "status": status,
                "sparkline": to_sparkline(close, points=30, decimals=2),
            }
        )

    results.sort(key=lambda x: x["bubble_score"], reverse=True)
    return results


def main() -> None:
    api_key = os.environ.get("FRED_API_KEY", "").strip()
    if not api_key:
        print("Error: FRED_API_KEY environment variable is not set.", file=sys.stderr)
        sys.exit(1)

    fred = Fred(api_key=api_key)
    # Fetch 6.5 years so 5-year percentile windows remain full after 200D MA / 13W diff warmup
    start_date = (datetime.now(timezone.utc) - timedelta(days=int(365.25 * 6.5))).strftime("%Y-%m-%d")

    macro_pulse, dgs10_latest = build_macro_pulse(fred, start_date)
    world_bubble = build_world_bubble(start_date, dgs10_latest)

    updated_at = datetime.now(BEIJING_TZ).strftime("%Y-%m-%d %H:%M:%S")
    payload = {
        "updated_at": updated_at,
        "version": "2.0",
        "macro_pulse": macro_pulse,
        "world_bubble": world_bubble,
    }

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"Successfully wrote {OUTPUT_PATH} (updated_at={updated_at})")


if __name__ == "__main__":
    main()
