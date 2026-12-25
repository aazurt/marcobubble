#!/usr/bin/env python3
"""
Macro Pulse + World Bubble v3.0 Data Engine
- Fetches FRED & Yahoo Finance data
- Computes liquidity/macro scores, asset bubble scores, regional summaries, and plain-language explanations
- Writes docs/dashboard_data.enc (AES-256-GCM encrypted when APP_ACCESS_KEY is set)
"""

from __future__ import annotations

import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import yfinance as yf
from fredapi import Fred

from crypto_utils import write_payload_envelope

ROOT_DIR = Path(__file__).resolve().parent.parent
ENC_OUTPUT_PATH = ROOT_DIR / "docs" / "dashboard_data.enc"
LEGACY_JSON_PATH = ROOT_DIR / "docs" / "dashboard_data.json"
BEIJING_TZ = timezone(timedelta(hours=8))

ASSETS = [
    {
        "symbol": "SPY",
        "name": "标普500",
        "category": "美股",
        "region": "美国",
        "map_name": "United States of America",
        "has_pe": True,
        "what_is": "美国市值最大的 500 家核心上市公司，代表美股整体大盘。",
    },
    {
        "symbol": "QQQ",
        "name": "纳指100",
        "category": "美股",
        "region": "美国",
        "map_name": "United States of America",
        "has_pe": True,
        "what_is": "美国前 100 家大型科技与成长股（苹果、微软、英伟达等），对利率最敏感。",
    },
    {
        "symbol": "ASHR",
        "name": "沪深300",
        "category": "A股",
        "region": "中国大陆",
        "map_name": "China",
        "has_pe": True,
        "what_is": "A 股最具代表性的 300 家蓝筹龙头公司，反映中国内地核心权益资产。",
    },
    {
        "symbol": "3033.HK",
        "name": "恒生科技",
        "category": "港股",
        "region": "中国香港",
        "map_name": "Hong Kong",
        "has_pe": True,
        "what_is": "港股上市的中国互联网与科技龙头（腾讯、阿里、美团等），弹性极大。",
    },
    {
        "symbol": "EWJ",
        "name": "日经/日本",
        "category": "日股",
        "region": "日本",
        "map_name": "Japan",
        "has_pe": True,
        "what_is": "日本主要大型企业股票组合，受日元汇率与日本央行政策影响显著。",
    },
    {
        "symbol": "GLD",
        "name": "现货黄金",
        "category": "商品",
        "region": "全球",
        "map_name": None,
        "has_pe": False,
        "what_is": "全球避险与抗通胀核心资产，通常在美元走弱或实际利率下行时受益。",
    },
    {
        "symbol": "BTC-USD",
        "name": "比特币",
        "category": "加密",
        "region": "全球",
        "map_name": None,
        "has_pe": False,
        "what_is": "全球流动性最敏感的高波动数字资产，常被视为「全球放水温度计」。",
    },
    {
        "symbol": "CL=F",
        "name": "WTI原油期货",
        "category": "能源期货",
        "region": "全球",
        "map_name": None,
        "has_pe": False,
        "what_is": "美国西德州轻质原油主力期货，全球通胀与地缘冲突最直接的温度计。",
    },
    {
        "symbol": "BZ=F",
        "name": "布伦特原油期货",
        "category": "能源期货",
        "region": "全球",
        "map_name": None,
        "has_pe": False,
        "what_is": "国际原油定价基准，直接反映波斯湾、红海航运与中东能源供应冲击。",
    },
    {
        "symbol": "NG=F",
        "name": "美国天然气期货",
        "category": "能源期货",
        "region": "全球",
        "map_name": None,
        "has_pe": False,
        "what_is": "全球能源危机与极端波动放大器，对地缘断供和极端天气极度敏感。",
    },
    {
        "symbol": "HG=F",
        "name": "COMEX铜期货",
        "category": "工业期货",
        "region": "全球",
        "map_name": None,
        "has_pe": False,
        "what_is": "俗称「铜博士」，反映全球制造业景气度与实体经济真实需求。",
    },
    {
        "symbol": "SI=F",
        "name": "COMEX白银期货",
        "category": "贵金属期货",
        "region": "全球",
        "map_name": None,
        "has_pe": False,
        "what_is": "兼具避险与工业属性的高弹性贵金属期货，波动幅度远大于黄金。",
    },
    {
        "symbol": "ZN=F",
        "name": "10年美债期货",
        "category": "利率期货",
        "region": "全球",
        "map_name": None,
        "has_pe": False,
        "what_is": "全球无风险利率定价锚；债价下跌代表利率飙升，上涨代表避险资金涌入。",
    },
]


def calc_percentile(series: pd.Series, reverse: bool = False, years: int = 5) -> float:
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
    s = series.dropna().tail(points)
    return [round(float(v), decimals) for v in s.tolist()]


def calc_wilder_weekly_rsi(daily_close: pd.Series, period: int = 14) -> float:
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
    rsi = rsi.where(avg_loss != 0.0, np.where(avg_gain > 0.0, 100.0, 50.0))
    latest = rsi.dropna()
    if latest.empty:
        return 50.0
    return round(float(np.clip(latest.iloc[-1], 0.0, 100.0)), 1)



def calc_asset_backtest(close: pd.Series, dev_series: pd.Series) -> dict[str, Any]:
    """Backtest historical >=75 (hot) and <=25 (cheap) weekly signals over the last 5 years."""
    weekly_close = close.resample("W-FRI").last().dropna()
    weekly_dev = dev_series.resample("W-FRI").last().dropna()
    df = pd.concat({"close": weekly_close, "dev": weekly_dev}, axis=1).dropna()
    if len(df) < 80:
        return {"window_years": 5, "hot": {"count": 0}, "cheap": {"count": 0}}

    delta = df["close"].diff()
    gain = delta.clip(lower=0.0)
    loss = -delta.clip(upper=0.0)
    avg_gain = gain.ewm(alpha=1.0 / 14.0, min_periods=14, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1.0 / 14.0, min_periods=14, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    rsi = 100.0 - (100.0 / (1.0 + rs))
    rsi = rsi.where(avg_loss != 0.0, np.where(avg_gain > 0.0, 100.0, 50.0))

    # Rolling 5Y (260w, min 52w) percentile of MA200 deviation with zero look-ahead
    dev_vals = df["dev"].to_numpy(dtype=float)
    dev_pct = np.full(len(dev_vals), np.nan, dtype=float)
    for i in range(len(dev_vals)):
        start_i = max(0, i - 259)
        if i - start_i + 1 < 52:
            continue
        win = dev_vals[start_i : i + 1]
        dev_pct[i] = float((win <= dev_vals[i]).mean() * 100.0)

    df["score"] = pd.Series(dev_pct, index=df.index) * 0.55 + rsi * 0.45
    df["fwd_1m"] = (df["close"].shift(-4) / df["close"] - 1.0) * 100.0
    df["fwd_3m"] = (df["close"].shift(-13) / df["close"] - 1.0) * 100.0

    cutoff = df.index.max() - pd.DateOffset(years=5)
    recent = df[(df.index >= cutoff) & df["score"].notna() & df["fwd_3m"].notna()]

    def summarize(cond_series: pd.Series, want_down: bool) -> dict[str, Any]:
        hits = []
        last_idx = -999
        dates = recent.index.tolist()
        for idx, (dt, is_hit) in enumerate(zip(dates, cond_series.tolist())):
            if is_hit and (idx - last_idx) >= 12:
                row = recent.iloc[idx]
                hits.append({
                    "date": dt.strftime("%Y-%m"),
                    "r1m": float(row["fwd_1m"]) if pd.notna(row["fwd_1m"]) else 0.0,
                    "r3m": float(row["fwd_3m"]),
                })
                last_idx = idx
        if not hits:
            return {"count": 0}
        avg_1m = round(sum(h["r1m"] for h in hits) / len(hits), 1)
        avg_3m = round(sum(h["r3m"] for h in hits) / len(hits), 1)
        if want_down:
            rate = round(sum(1 for h in hits if h["r3m"] < 0) / len(hits) * 100)
            rate_key = "down_rate_3m"
        else:
            rate = round(sum(1 for h in hits if h["r3m"] > 0) / len(hits) * 100)
            rate_key = "up_rate_3m"
        return {
            "count": len(hits),
            "avg_1m": avg_1m,
            "avg_3m": avg_3m,
            rate_key: rate,
            "last_date": hits[-1]["date"],
            "last_3m": round(hits[-1]["r3m"], 1),
        }

    return {
        "window_years": 5,
        "hot": summarize(recent["score"] >= 75.0, want_down=True),
        "cheap": summarize(recent["score"] <= 25.0, want_down=False),
    }


def fetch_fred_series(fred: Fred, series_id: str, start_date: str) -> pd.Series:
    s = fred.get_series(series_id, observation_start=start_date)
    s = pd.Series(s, dtype="float64")
    s.index = pd.to_datetime(s.index)
    return s.sort_index()


def fetch_yf_close(symbol: str, start_date: str) -> pd.Series:
    ticker = yf.Ticker(symbol)
    hist = ticker.history(start=start_date, auto_adjust=True)
    if hist is None or hist.empty or "Close" not in hist.columns:
        raise ValueError(f"No price history returned by yfinance for {symbol}")
    close = hist["Close"].dropna().astype("float64")
    if close.index.tz is not None:
        close.index = close.index.tz_localize(None)
    return close.sort_index()


def build_asset_plain_verdict(
    name: str,
    status: str,
    dev: float,
    rsi: float,
    erp: float | None,
) -> str:
    dev_desc = (
        f"高于200日均线 {dev:.1f}%"
        if dev >= 0
        else f"低于200日均线 {abs(dev):.1f}%"
    )
    if rsi >= 68:
        rsi_desc = "周线动能偏热"
    elif rsi <= 38:
        rsi_desc = "周线明显超卖"
    else:
        rsi_desc = "周线节奏平稳"

    erp_desc = ""
    if erp is not None:
        if erp <= 0:
            erp_desc = "，股债性价比偏低（估值偏贵）"
        elif erp >= 2.5:
            erp_desc = "，股债性价比具备吸引力"

    if status == "过热":
        tail = "短期拥挤度高，注意止盈或控仓防回调。"
    elif status == "低估":
        tail = "已进入左侧低估区，适合分批观察或定投。"
    else:
        tail = "温度处于正常区间，按原计划持有即可。"

    return f"{name}当前{dev_desc}，{rsi_desc}{erp_desc}；{tail}"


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

    # 2. NFCI (25%)
    nfci_clean = nfci.dropna()
    nfci_score = calc_percentile(nfci_clean, reverse=True, years=5)
    nfci_latest = round(float(nfci_clean.iloc[-1]), 3)

    # 3. DFII10 (20%)
    dfii10_clean = dfii10.dropna()
    dfii10_score = calc_percentile(dfii10_clean, reverse=True, years=5)
    dfii10_latest = round(float(dfii10_clean.iloc[-1]), 2)

    # 4. DXY (20%)
    dxy_clean = dxy.dropna()
    dxy_score = calc_percentile(dxy_clean, reverse=True, years=5)
    dxy_latest = round(float(dxy_clean.iloc[-1]), 2)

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
                "plain_desc": "衡量市场上实际流转的美元现金（美联储总资产减去财政部存款与逆回购）近 3 个月的增减速度。",
                "how_to_read": "数值为正且分位越高，说明「水龙头在放水」，对股市、黄金和比特币更友好。",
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
                "plain_desc": "反映美国银行借钱、企业发债和金融市场的松紧程度，0 以下通常代表整体宽松。",
                "how_to_read": "数值越低（越负），说明融资越顺畅、系统性金融风险越低，得分越高。",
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
                "plain_desc": "扣除通胀预期后的 10 年期美国国债真实回报率，是全球科技股与黄金的「估值地心引力」。",
                "how_to_read": "实际利率越高，无风险收益越香，对高估值科技股和黄金压制越大；越低越利好风险资产。",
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
                "plain_desc": "衡量美元相对欧元、日元、英镑等一篮子主要货币的强弱程度。",
                "how_to_read": "美元越强，全球资金越容易回流美国、压制港股/A股/黄金；美元走弱时非美资产更容易上涨。",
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
                "region": asset["region"],
                "map_name": asset["map_name"],
                "price": price,
                "ma200_dev": dev_latest,
                "dev_pct": dev_pct,
                "weekly_rsi": weekly_rsi,
                "pe": pe,
                "erp": erp,
                "erp_bubble_score": erp_bubble_score,
                "bubble_score": bubble_score,
                "status": status,
                "what_is": asset["what_is"],
                "plain_verdict": build_asset_plain_verdict(
                    asset["name"], status, dev_latest, weekly_rsi, erp
                ),
                "sparkline": to_sparkline(close, points=30, decimals=2),
                "backtest": calc_asset_backtest(close, dev_series),
            }
        )

    results.sort(key=lambda x: x["bubble_score"], reverse=True)
    return results


def build_regions(world_bubble: list[dict[str, Any]]) -> list[dict[str, Any]]:
    region_meta = [
        ("美国", "United States of America", [-98.5, 39.8]),
        ("中国大陆", "China", [104.2, 35.8]),
        ("中国香港", "Hong Kong", [114.17, 22.32]),
        ("日本", "Japan", [138.25, 36.2]),
    ]
    regions: list[dict[str, Any]] = []
    for region_name, map_name, coords in region_meta:
        members = [a for a in world_bubble if a["region"] == region_name]
        if not members:
            continue
        avg_score = round(sum(m["bubble_score"] for m in members) / len(members), 1)
        if avg_score >= 75:
            status = "过热"
            conclusion = f"{region_name}市场温度偏高，短期情绪拥挤，建议控制仓位、避免追涨。"
        elif avg_score <= 25:
            status = "低估"
            conclusion = f"{region_name}市场已进入左侧低估区，估值与技术面偏冷，可关注分批布局。"
        else:
            status = "正常"
            conclusion = f"{region_name}市场冷热适中，未见明显泡沫或极端超卖，保持均衡配置即可。"

        regions.append(
            {
                "region": region_name,
                "map_name": map_name,
                "coords": coords,
                "score": avg_score,
                "status": status,
                "conclusion": conclusion,
                "assets": [
                    {
                        "symbol": m["symbol"],
                        "name": m["name"],
                        "price": m["price"],
                        "bubble_score": m["bubble_score"],
                        "status": m["status"],
                        "ma200_dev": m["ma200_dev"],
                    }
                    for m in members
                ],
            }
        )
    return regions


def build_plain_summary(
    macro_pulse: dict[str, Any],
    world_bubble: list[dict[str, Any]],
) -> dict[str, str]:
    m_score = macro_pulse["score"]
    m_status = macro_pulse["status"]
    indicators = macro_pulse["indicators"]

    weakest = min(indicators, key=lambda x: x["score"])
    strongest = max(indicators, key=lambda x: x["score"])

    overheated = [a["name"] for a in world_bubble if a["status"] == "过热"]
    undervalued = [a["name"] for a in world_bubble if a["status"] == "低估"]

    if m_score >= 65:
        macro_tone = "全球流动性环境宽松"
        stance = "整体顺风，可偏向积极配置，但仍需回避已过热的单一品种。"
    elif m_score >= 35:
        macro_tone = "宏观流动性中性" + ("偏紧" if m_score < 45 else "偏稳")
        stance = "大环境不松不紧，建议均衡配置、不追高，重点关注低估资产的分批机会。"
    else:
        macro_tone = "宏观流动性偏紧"
        stance = "资金面逆风，优先控制总仓位与杠杆，耐心等待右侧或深度低估机会。"

    if overheated and undervalued:
        asset_part = f"{'、'.join(overheated)}过热，{'、'.join(undervalued)}进入低估区"
    elif overheated:
        asset_part = f"{'、'.join(overheated)}已进入过热区，其余资产温度正常"
    elif undervalued:
        asset_part = f"主要股市温度正常，{'、'.join(undervalued)}进入低估区"
    else:
        asset_part = "全球主要股市与大类资产均处于正常温度区间"

    headline = f"{macro_tone}（{m_score}分）；{asset_part}。"
    macro_plain = (
        f"当前宏观得分 {m_score}（{m_status}）：主要压制来自「{weakest['name']}」（得分 {weakest['score']}），"
        f"主要支撑来自「{strongest['name']}」（得分 {strongest['score']}）。"
    )
    return {
        "headline": headline,
        "macro_plain": macro_plain,
        "action_hint": stance,
    }



def build_cross_signals(
    macro_pulse: dict[str, Any],
    world_bubble: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Compute cross-asset resonance / divergence alerts in plain Chinese."""
    macro_score = float(macro_pulse.get("score", 50.0))
    by_sym = {a["symbol"]: a for a in world_bubble}

    def score_of(sym: str) -> float | None:
        item = by_sym.get(sym)
        return float(item["bubble_score"]) if item and item.get("bubble_score") is not None else None

    def dev_of(sym: str) -> float | None:
        item = by_sym.get(sym)
        return float(item["ma200_dev"]) if item and item.get("ma200_dev") is not None else None

    def fmt_ev(sym: str) -> str:
        item = by_sym.get(sym)
        if not item:
            return ""
        sc = round(float(item.get("bubble_score", 0)))
        dv = float(item.get("ma200_dev", 0))
        sign = "+" if dv >= 0 else ""
        return f"{item['name']} {sc}分（较均线 {sign}{dv:.1f}%）"

    signals: list[dict[str, Any]] = []

    wti_s, brent_s, ng_s = score_of("CL=F"), score_of("BZ=F"), score_of("NG=F")
    copper_s, gold_s, bond_s = score_of("HG=F"), score_of("GLD"), score_of("ZN=F")
    spy_s, qqq_s = score_of("SPY"), score_of("QQQ")

    oil_hot = (wti_s is not None and wti_s >= 65) or (brent_s is not None and brent_s >= 65)
    bond_weak = bond_s is not None and bond_s <= 40
    if oil_hot and bond_weak:
        oil_sym = "BZ=F" if (brent_s or -1) >= (wti_s or -1) else "CL=F"
        signals.append({
            "id": "stagflation",
            "tone": "hot",
            "tag": "滞胀警报",
            "title": "油价和利率一起往上冲",
            "summary": "能源变贵、借钱也变贵，股市和普通消费承压，别轻易追高。",
            "evidence": [x for x in (fmt_ev(oil_sym), fmt_ev("ZN=F")) if x],
        })

    energy_extreme = [
        sym for sym in ("CL=F", "BZ=F", "NG=F")
        if ((score_of(sym) or 0) >= 75) or ((dev_of(sym) or 0) >= 20)
    ]
    if energy_extreme:
        signals.append({
            "id": "energy_shock",
            "tone": "hot",
            "tag": "能源异动",
            "title": "能源价格冲得太猛了",
            "summary": "原油或天然气远高于常年均价，可能推高物价并压缩降息空间。",
            "evidence": [fmt_ev(sym) for sym in energy_extreme if fmt_ev(sym)],
        })

    us_hot = [sym for sym in ("SPY", "QQQ") if (score_of(sym) or 0) >= 70]
    if macro_score < 45 and us_hot:
        signals.append({
            "id": "liquidity_divergence",
            "tone": "hot",
            "tag": "高危背离",
            "title": "钱在收紧，美股却还在高位",
            "summary": "市场上的钱没变多，但美股已经偏贵，小心随时补跌。",
            "evidence": [f"宏观流动性 {round(macro_score)}分"] + [fmt_ev(s) for s in us_hot],
        })

    safe_strong = [sym for sym in ("GLD", "ZN=F") if (score_of(sym) or 0) >= 60]
    growth_weak = (copper_s is not None and copper_s <= 40) or (
        spy_s is not None and spy_s <= 40 and qqq_s is not None and qqq_s <= 40
    )
    if safe_strong and growth_weak:
        weak_refs = [sym for sym in ("HG=F", "SPY", "QQQ") if score_of(sym) is not None and score_of(sym) <= 40]
        signals.append({
            "id": "risk_off",
            "tone": "warm",
            "tag": "避险升温",
            "title": "大资金正在躲进避险资产",
            "summary": "黄金或美债走强，而铜和股市偏弱，说明市场在担心经济降温。",
            "evidence": [fmt_ev(s) for s in safe_strong[:1] + weak_refs[:2]],
        })

    cheap_core = [
        a["symbol"] for a in world_bubble
        if a.get("category") in {"美股", "A股", "港股", "日股", "商品"} and float(a.get("bubble_score", 50)) <= 30
    ]
    if macro_score >= 60 and cheap_core:
        signals.append({
            "id": "tailwind_resonance",
            "tone": "cold",
            "tag": "顺风窗口",
            "title": "钱松又有便宜货，可以慢慢买",
            "summary": "大环境水龙头开着，又有核心资产在低位，适合分批布局。",
            "evidence": [f"宏观流动性 {round(macro_score)}分"] + [fmt_ev(s) for s in cheap_core[:2]],
        })

    if not oil_hot and macro_score >= 50 and (copper_s or 0) >= 65 and (spy_s or 0) >= 60:
        signals.append({
            "id": "reflation",
            "tone": "cool",
            "tag": "经济转暖",
            "title": "实体和股市一起转暖",
            "summary": "铜价和股市同步走强，说明全球制造业和赚钱预期都在回暖。",
            "evidence": [fmt_ev("HG=F"), fmt_ev("SPY")],
        })

    return signals



def fetch_report_snapshots(fred: Fred) -> dict[str, Any]:
    """Best-effort official FRED snapshots for US NFP, CPI, Core PCE, and Retail Sales."""
    snapshots: dict[str, Any] = {}
    start_2y = (datetime.now(timezone.utc) - timedelta(days=500)).strftime("%Y-%m-%d")

    try:
        payems = fetch_fred_series(fred, "PAYEMS", start_2y).dropna()
        if len(payems) >= 3:
            diff_k = round(float(payems.iloc[-1] - payems.iloc[-2]), 1)
            prev_k = round(float(payems.iloc[-2] - payems.iloc[-3]), 1)
            dt_str = payems.index[-1].strftime("%Y-%m")
            snapshots["us_nfp"] = {
                "headline": f"美国非农新增就业 {diff_k:+.1f} 万人（{dt_str}）",
                "takeaway": "就业偏热容易推迟降息，就业明显走弱则增加衰退担忧。",
                "detail": f"官方统计显示最新一期非农新增 {diff_k:+.1f} 万人（前值 {prev_k:+.1f} 万人）。",
                "facts": [
                    {"label": "本期新增", "value": f"{diff_k:+.1f}万人"},
                    {"label": "前值", "value": f"{prev_k:+.1f}万人"},
                ],
                "source": "FRED / 美国劳工部",
            }
    except Exception as exc:
        print(f"Warning: PAYEMS snapshot skipped: {exc}")

    for key, sid, title, unit_note in [
        ("us_cpi", "CPIAUCSL", "美国 CPI 同比", "物价同比高于 3% 通常压制降息预期，回落则利好股债。"),
        ("us_pce", "PCEPILFE", "美国核心 PCE 同比", "美联储最看重的通胀指标，向 2% 靠拢越利好宽松。"),
    ]:
        try:
            s = fetch_fred_series(fred, sid, start_2y).dropna()
            if len(s) >= 14:
                yoy = round(float((s.iloc[-1] / s.iloc[-13] - 1.0) * 100.0), 2)
                prev_yoy = round(float((s.iloc[-2] / s.iloc[-14] - 1.0) * 100.0), 2)
                dt_str = s.index[-1].strftime("%Y-%m")
                snapshots[key] = {
                    "headline": f"{title} {yoy:.2f}%（{dt_str}）",
                    "takeaway": unit_note,
                    "detail": f"最新一期 {title} 为 {yoy:.2f}%（前值 {prev_yoy:.2f}%）。",
                    "facts": [
                        {"label": "最新同比", "value": f"{yoy:.2f}%"},
                        {"label": "前值", "value": f"{prev_yoy:.2f}%"},
                    ],
                    "source": "FRED / 美国官方统计",
                }
        except Exception as exc:
            print(f"Warning: {sid} snapshot skipped: {exc}")

    try:
        rs = fetch_fred_series(fred, "RSAFS", start_2y).dropna()
        if len(rs) >= 3:
            mom = round(float((rs.iloc[-1] / rs.iloc[-2] - 1.0) * 100.0), 2)
            prev_mom = round(float((rs.iloc[-2] / rs.iloc[-3] - 1.0) * 100.0), 2)
            dt_str = rs.index[-1].strftime("%Y-%m")
            snapshots["us_retail"] = {
                "headline": f"美国零售销售环比 {mom:+.2f}%（{dt_str}）",
                "takeaway": "消费韧性强支撑美股盈利，但过热也会限制降息幅度。",
                "detail": f"最新一期美国零售销售环比变化 {mom:+.2f}%（前值 {prev_mom:+.2f}%）。",
                "facts": [
                    {"label": "本期环比", "value": f"{mom:+.2f}%"},
                    {"label": "前值", "value": f"{prev_mom:+.2f}%"},
                ],
                "source": "FRED / 美国商务部",
            }
    except Exception as exc:
        print(f"Warning: RSAFS snapshot skipped: {exc}")

    return snapshots


def main() -> None:
    api_key = os.environ.get("FRED_API_KEY", "").strip()
    if not api_key:
        print("Error: FRED_API_KEY environment variable is not set.", file=sys.stderr)
        sys.exit(1)

    access_key = os.environ.get("APP_ACCESS_KEY", "").strip()

    fred = Fred(api_key=api_key)
    start_date = (
        datetime.now(timezone.utc) - timedelta(days=int(365.25 * 6.5))
    ).strftime("%Y-%m-%d")

    macro_pulse, dgs10_latest = build_macro_pulse(fred, start_date)
    world_bubble = build_world_bubble(start_date, dgs10_latest)
    regions = build_regions(world_bubble)
    summary = build_plain_summary(macro_pulse, world_bubble)
    cross_signals = build_cross_signals(macro_pulse, world_bubble)
    report_snapshots = fetch_report_snapshots(fred)

    updated_at = datetime.now(BEIJING_TZ).strftime("%Y-%m-%d %H:%M:%S")
    payload = {
        "updated_at": updated_at,
        "version": "3.0",
        "summary": summary,
        "regions": regions,
        "macro_pulse": macro_pulse,
        "world_bubble": world_bubble,
        "cross_signals": cross_signals,
        "report_snapshots": report_snapshots,
    }

    encrypted = write_payload_envelope(ENC_OUTPUT_PATH, payload, access_key)
    # When encrypted mode is active, remove legacy plaintext JSON so data is not exposed
    if encrypted and LEGACY_JSON_PATH.exists():
        LEGACY_JSON_PATH.unlink()

    mode = "encrypted (AES-256-GCM)" if encrypted else "plain envelope"
    print(f"Successfully wrote {ENC_OUTPUT_PATH} [{mode}] (updated_at={updated_at})")


if __name__ == "__main__":
    main()
