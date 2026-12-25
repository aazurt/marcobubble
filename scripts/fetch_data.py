#!/usr/bin/env python3
"""
Macro Pulse + World Bubble v3.0 Data Engine
- Fetches FRED & Yahoo Finance data
- Computes liquidity/macro scores, asset bubble scores, regional summaries, and plain-language explanations
- Writes docs/dashboard_data.enc (AES-256-GCM encrypted when APP_ACCESS_KEY is set)
"""

from __future__ import annotations

import io
import os
import re
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import yfinance as yf
from fredapi import Fred

from crypto_utils import write_payload_envelope
from data_profiles import get_data_mode, is_fred_allowed, resolve_symbol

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


OFR_FSI_CSV_URL = "https://www.financialresearch.gov/financial-stress-index/data/fsi.csv"
MACRO_V4_WEIGHTS: dict[str, float] = {
    "net_liquidity": 0.25,
    "repo_plumbing": 0.10,
    "g3_carry": 0.10,
    "nfci_core": 0.20,
    "dfii10": 0.15,
    "broad_usd": 0.10,
    "yield_curve": 0.10,
}


def fetch_fred_optional(fred: Fred, series_id: str, start_date: str) -> pd.Series:
    if not is_fred_allowed(series_id):
        print(f"INFO: FRED series {series_id} skipped in commercial mode.")
        return pd.Series(dtype="float64")
    try:
        return fetch_fred_series(fred, series_id, start_date)
    except Exception as exc:
        print(f"WARN: FRED optional series {series_id} unavailable: {exc}")
        return pd.Series(dtype="float64")


def fetch_yf_optional(symbol: str, start_date: str) -> pd.Series:
    try:
        return fetch_yf_close(symbol, start_date)
    except Exception as exc:
        print(f"WARN: Yahoo optional symbol {symbol} unavailable: {exc}")
        return pd.Series(dtype="float64")


def fetch_ofr_fsi_credit(timeout: int = 12) -> float | None:
    try:
        req = urllib.request.Request(
            OFR_FSI_CSV_URL,
            headers={
                "User-Agent": "Mozilla/5.0 (compatible; MacroBubble/4.0)",
                "Accept": "text/csv,*/*",
            },
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
        df = pd.read_csv(io.StringIO(raw))
        credit_col = next((c for c in df.columns if c.strip().lower() == "credit"), None)
        if not credit_col:
            return None
        vals = pd.to_numeric(df[credit_col], errors="coerce").dropna()
        if vals.empty:
            return None
        return round(float(vals.iloc[-1]), 3)
    except Exception as exc:
        print(f"WARN: OFR FSI CSV unavailable: {exc}")
        return None


MOF_JGB_CSV_URL = "https://www.mof.go.jp/english/policy/jgbs/reference/interest_rate/jgbcme.csv"
BIS_CHINA_CREDIT_URL = "https://stats.bis.org/api/v2/data/dataflow/BIS/WS_TC/2.0/Q.CN.P.A.M.770.A"


def parse_mof_jgb_csv(csv_text: str) -> pd.DataFrame:
    """Parse Japan MOF daily JGB yield CSV, skipping title lines and extracting 2Y & 10Y yields."""
    lines = [ln for ln in csv_text.splitlines() if ln.strip()]
    header_idx = next((i for i, ln in enumerate(lines) if ln.lower().startswith("date,")), None)
    if header_idx is None:
        return pd.DataFrame()
    df = pd.read_csv(io.StringIO("\n".join(lines[header_idx:])))
    df.columns = [c.strip() for c in df.columns]
    if "Date" not in df.columns:
        return pd.DataFrame()
    df["Date"] = pd.to_datetime(df["Date"], errors="coerce")
    df = df.dropna(subset=["Date"]).set_index("Date").sort_index()
    out = pd.DataFrame(index=df.index)
    for col in ("2Y", "10Y"):
        if col in df.columns:
            out[col] = pd.to_numeric(df[col], errors="coerce")
    return out.dropna(how="all")


def fetch_mof_jgb_yields(timeout: int = 12) -> pd.DataFrame:
    try:
        req = urllib.request.Request(
            MOF_JGB_CSV_URL,
            headers={"User-Agent": "Mozilla/5.0 (compatible; MacroBubble/4.0)"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            text = resp.read().decode("utf-8", errors="replace")
        return parse_mof_jgb_csv(text)
    except Exception as exc:
        print(f"WARN: Japan MOF JGB CSV unavailable: {exc}")
        return pd.DataFrame()


def fetch_bis_china_credit_gdp(fred: Fred | None = None, start_date: str = "2018-01-01", timeout: int = 12) -> pd.Series:
    """Fetch China private non-financial credit-to-GDP (%) from BIS SDMX v2 with FRED QCNPAM770A fallback."""
    try:
        req = urllib.request.Request(
            BIS_CHINA_CREDIT_URL,
            headers={
                "User-Agent": "Mozilla/5.0 (compatible; MacroBubble/4.0)",
                "Accept": "application/vnd.sdmx.data+csv;version=2.0.0",
            },
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
        df = pd.read_csv(io.StringIO(raw))
        time_col = next((c for c in df.columns if c.upper() == "TIME_PERIOD"), None)
        val_col = next((c for c in df.columns if c.upper() == "OBS_VALUE"), None)
        if time_col and val_col:
            sub = df[[time_col, val_col]].dropna().copy()
            sub["dt"] = pd.PeriodIndex(sub[time_col].astype(str), freq="Q").to_timestamp(how="end")
            sub["val"] = pd.to_numeric(sub[val_col], errors="coerce")
            sub = sub.dropna(subset=["val"]).sort_values("dt")
            if not sub.empty:
                return pd.Series(sub["val"].values, index=sub["dt"], dtype="float64")
    except Exception as exc:
        print(f"WARN: BIS SDMX China credit unavailable, trying FRED fallback: {exc}")
    if fred is not None:
        return fetch_fred_optional(fred, "QCNPAM770A", start_date)
    return pd.Series(dtype="float64")


def calc_china_credit_impulse(credit_gdp_series: pd.Series) -> dict[str, Any]:
    """Second-order quarterly change in China Credit-to-GDP (%): positive = accelerating, negative = decelerating."""
    s = credit_gdp_series.dropna().sort_index() if credit_gdp_series is not None else pd.Series(dtype="float64")
    if len(s) < 3:
        return {"impulse": 0.0, "latest_ratio": None, "direction": "neutral", "score": 50.0}
    d1 = s.diff().dropna()
    d2 = d1.diff().dropna()
    impulse = round(float(d2.iloc[-1]), 2)
    latest_ratio = round(float(s.iloc[-1]), 1)
    if impulse > 0.3:
        direction = "accelerating"
    elif impulse < -0.3:
        direction = "decelerating"
    else:
        direction = "neutral"
    score = round(float(np.clip(50.0 + impulse * 12.0, 10.0, 90.0)), 1)
    return {
        "impulse": impulse,
        "latest_ratio": latest_ratio,
        "direction": direction,
        "score": score,
    }


def filter_month_end_spikes(series: pd.Series) -> pd.Series:
    """Drop observations within +/- 1 business day of calendar month-end to remove repo window-dressing spikes."""
    if series is None or series.empty:
        return pd.Series(dtype="float64")
    s = series.dropna().copy()
    if s.empty:
        return s
    idx = pd.to_datetime(s.index)
    keep_mask = []
    for ts in idx:
        month_end = ts + pd.offsets.BMonthEnd(0)
        prev_bday_of_end = month_end - pd.offsets.BDay(1)
        prev_month_end = ts - pd.offsets.BMonthEnd(1)
        first_bday_of_month = prev_month_end + pd.offsets.BDay(1)
        is_window = (
            ts.normalize() == month_end.normalize()
            or ts.normalize() == prev_bday_of_end.normalize()
            or ts.normalize() == first_bday_of_month.normalize()
        )
        keep_mask.append(not is_window)
    return s[pd.Series(keep_mask, index=s.index)]


def calc_macro_pulse_v4(
    pillar_scores: dict[str, float],
    fuse_inputs: dict[str, Any],
    sahm_value: float | None = None,
) -> dict[str, Any]:
    """Orthogonal two-pillar base score (45% Liquidity/Plumbing + 55% Financial Conditions) + asymmetric tail fuses (cap -35)."""
    def _s(key: str) -> float:
        val = pillar_scores.get(key)
        return float(val) if val is not None and np.isfinite(val) else 50.0

    pillar_a = round(
        (_s("net_liquidity") * 25.0 + _s("repo_plumbing") * 10.0 + _s("g3_carry") * 10.0) / 45.0,
        1,
    )
    pillar_b = round(
        (_s("nfci_core") * 20.0 + _s("dfii10") * 15.0 + _s("broad_usd") * 10.0 + _s("yield_curve") * 10.0) / 55.0,
        1,
    )
    base_score = round(sum(_s(k) * w for k, w in MACRO_V4_WEIGHTS.items()), 1)

    active_fuses: list[dict[str, Any]] = []

    # Fuse 1: Credit stress (HY OAS > 500 bps or 20d widening > +100 bps or OFR FSI Credit > +1.5)
    hy_oas = fuse_inputs.get("hy_oas_bps")
    hy_chg = fuse_inputs.get("hy_oas_20d_change_bps")
    ofr_credit = fuse_inputs.get("ofr_fsi_credit")
    credit_pen = 0.0
    credit_ev: list[str] = []
    if hy_oas is not None and hy_oas > 500.0:
        credit_pen = min(credit_pen, -15.0)
        credit_ev.append(f"高收益债利差 {hy_oas:.0f} bps (>500)")
    if ofr_credit is not None and ofr_credit > 1.5:
        credit_pen = min(credit_pen, -10.0)
        credit_ev.append(f"OFR信用压力 +{ofr_credit:.2f} (>1.5)")
    if hy_chg is not None and hy_chg > 100.0:
        credit_pen = min(credit_pen, -8.0)
        credit_ev.append(f"20日利差急扩 +{hy_chg:.0f} bps")
    if credit_pen < 0:
        active_fuses.append({
            "id": "credit_stress",
            "title": "企业借钱风险警报",
            "penalty": credit_pen,
            "plain_desc": "资质较差的企业借钱突然变贵，债券市场已经嗅到违约与信用紧缩风险。",
            "evidence": credit_ev,
        })

    # Fuse 2: Volatility term-structure inversion (VIX/VIX3M > 1.15 or > 1.00 for >= 2 days)
    vix_ratio = fuse_inputs.get("vix_ratio")
    vix_gt1_days = int(fuse_inputs.get("vix_ratio_gt1_days") or 0)
    vol_pen = 0.0
    vol_ev: list[str] = []
    if vix_ratio is not None and vix_ratio > 1.15:
        vol_pen = -10.0
        vol_ev.append(f"VIX/VIX3M = {vix_ratio:.2f} (>1.15)")
    elif vix_ratio is not None and vix_ratio > 1.00 and vix_gt1_days >= 2:
        vol_pen = -5.0
        vol_ev.append(f"VIX/VIX3M = {vix_ratio:.2f}（已倒挂 {vix_gt1_days} 天）")
    if vol_pen < 0:
        active_fuses.append({
            "id": "vol_inversion",
            "title": "短期恐慌倒挂警报",
            "penalty": vol_pen,
            "plain_desc": "华尔街眼前 1 个月恐慌度超过了未来 3 个月，说明资金正在火烧眉毛抢买短期保险。",
            "evidence": vol_ev,
        })

    # Fuse 3: Dollar repo plumbing freeze (non-month-end SOFR - IORB > +20 bps or SRF > $30B)
    sofr_iorb = fuse_inputs.get("sofr_iorb_bps")
    srf_b = fuse_inputs.get("srf_billion")
    repo_pen = 0.0
    repo_ev: list[str] = []
    if (sofr_iorb is not None and sofr_iorb > 30.0) or (srf_b is not None and srf_b > 50.0):
        repo_pen = -10.0
    elif (sofr_iorb is not None and sofr_iorb > 20.0) or (srf_b is not None and srf_b > 30.0):
        repo_pen = -5.0
    if sofr_iorb is not None and sofr_iorb > 20.0:
        repo_ev.append(f"SOFR-IORB +{sofr_iorb:.1f} bps")
    if srf_b is not None and srf_b > 30.0:
        repo_ev.append(f"美联储SRF动用 ${srf_b:.1f}B")
    if repo_pen < 0:
        active_fuses.append({
            "id": "repo_freeze",
            "title": "美元现金管道卡顿",
            "penalty": repo_pen,
            "plain_desc": "银行间隔夜拆借美元利率冲破常规水位或被迫向央行紧急借钱，说明金融管道真的缺现金了。",
            "evidence": repo_ev,
        })

    # Fuse 4: JPY carry unwind (USD/JPY 5-day plunge > 4% AND VIX > 25)
    usdjpy_5d = fuse_inputs.get("usdjpy_5d_pct")
    vix_val = fuse_inputs.get("vix")
    if usdjpy_5d is not None and vix_val is not None and usdjpy_5d < -4.0 and vix_val > 25.0:
        active_fuses.append({
            "id": "jpy_carry_unwind",
            "title": "日元套息平仓踩踏",
            "penalty": -5.0,
            "plain_desc": "日元短线急涨叠加美股恐慌飙升，借便宜日元加杠杆的资金可能被迫跨市场抛售还债。",
            "evidence": [f"USD/JPY 5日 {usdjpy_5d:.1f}%", f"VIX {vix_val:.1f}"],
        })

    raw_penalty = sum(f["penalty"] for f in active_fuses)
    fuse_penalty = max(-35.0, round(raw_penalty, 1))
    final_score = max(0.0, round(base_score + fuse_penalty, 1))

    if final_score >= 65:
        status = "宽松"
    elif final_score >= 35:
        status = "中性"
    else:
        status = "紧缩"

    sahm_triggered = sahm_value is not None and float(sahm_value) >= 0.50
    sahm_tag = {
        "value": round(float(sahm_value), 2) if sahm_value is not None else None,
        "triggered": sahm_triggered,
        "label": "萨姆规则衰退辅助观察",
        "note": (
            f"当前 {float(sahm_value):.2f}%（>=0.50% 警戒线，历史上有供给扩张误报，仅作辅助参考，不计入主分）"
            if sahm_value is not None and sahm_triggered
            else (
                f"当前 {float(sahm_value):.2f}%（低于 0.50% 警戒线，仅作辅助参考，不计入主分）"
                if sahm_value is not None
                else "暂无读数（仅作辅助参考，不计入主分）"
            )
        ),
    }

    return {
        "base_score": base_score,
        "fuse_penalty": fuse_penalty,
        "score": final_score,
        "status": status,
        "active_fuses": active_fuses,
        "pillars": {
            "liquidity_plumbing": pillar_a,
            "financial_conditions": pillar_b,
        },
        "sahm_tag": sahm_tag,
    }


def build_macro_pulse(fred: Fred, start_date: str) -> tuple[dict[str, Any], float]:
    print("Fetching FRED series for Macro Pulse v4.0...")
    walcl = fetch_fred_series(fred, "WALCL", start_date)
    wtregen = fetch_fred_series(fred, "WTREGEN", start_date)
    rrp = fetch_fred_series(fred, "RRPONTSYD", start_date)
    srf = fetch_fred_optional(fred, "RPONTSYD", start_date)
    nfci_credit = fetch_fred_optional(fred, "NFCICREDIT", start_date)
    nfci_leverage = fetch_fred_optional(fred, "NFCILEVERAGE", start_date)
    nfci_fallback = fetch_fred_optional(fred, "NFCI", start_date)
    dfii10 = fetch_fred_series(fred, "DFII10", start_date)
    dgs10 = fetch_fred_series(fred, "DGS10", start_date)
    dgs2 = fetch_fred_optional(fred, "DGS2", start_date)
    jgb_df = fetch_mof_jgb_yields()
    cn_credit = fetch_bis_china_credit_gdp(fred=fred, start_date=start_date)
    cn_impulse = calc_china_credit_impulse(cn_credit)
    dtwexbgs = fetch_fred_optional(fred, "DTWEXBGS", start_date)
    sofr = fetch_fred_optional(fred, "SOFR", start_date)
    iorb = fetch_fred_optional(fred, "IORB", start_date)
    hy_oas = fetch_fred_optional(fred, "BAMLH0A0HYM2", start_date)
    t10y3m = fetch_fred_optional(fred, "T10Y3M", start_date)
    t10y2y = fetch_fred_optional(fred, "T10Y2Y", start_date)
    sahm = fetch_fred_optional(fred, "SAHMREALTIME", start_date)
    ofr_fsi_credit = fetch_ofr_fsi_credit()

    print("Fetching Yahoo volatility & FX series (^VIX, ^VIX3M, ^MOVE, USDJPY=X)...")
    vix = fetch_yf_optional("^VIX", start_date)
    vix3m = fetch_yf_optional("^VIX3M", start_date)
    move = fetch_yf_optional("^MOVE", start_date)
    usdjpy = fetch_yf_optional("USDJPY=X", start_date)

    # 1. Net Liquidity 13-week momentum (Pillar A: 25%)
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

    # 2. Dollar repo plumbing (Pillar A: 10% — filtered SOFR - IORB in bps + SRF)
    sofr_iorb_bps_series = pd.Series(dtype="float64")
    if not sofr.empty and not iorb.empty:
        repo_df = pd.concat({"sofr": sofr, "iorb": iorb}, axis=1).sort_index().ffill().dropna()
        if not repo_df.empty:
            sofr_iorb_bps_series = filter_month_end_spikes((repo_df["sofr"] - repo_df["iorb"]) * 100.0)
    if not sofr_iorb_bps_series.empty:
        repo_15d = sofr_iorb_bps_series.rolling(15, min_periods=5).mean().dropna()
        repo_score = calc_percentile(repo_15d if not repo_15d.empty else sofr_iorb_bps_series, reverse=True, years=5)
        sofr_iorb_latest = round(float(sofr_iorb_bps_series.iloc[-1]), 1)
    else:
        repo_score = 50.0
        sofr_iorb_latest = 0.0
    rrp_latest_b = round(float(rrp.dropna().iloc[-1]), 1) if not rrp.dropna().empty else 0.0
    srf_clean = filter_month_end_spikes(srf)
    srf_billion = round(float(srf_clean.iloc[-1]), 1) if not srf_clean.empty else 0.0

    # 3. G3 carry & China credit impulse (Pillar A: 10%)
    usdjpy_clean = usdjpy.dropna()
    usdjpy_5d_pct: float | None = None
    us_jp_2y_spread: float | None = None
    us_jp_10y_spread: float | None = None
    if not jgb_df.empty:
        if "2Y" in jgb_df.columns and not dgs2.dropna().empty:
            sp2 = pd.concat({"us": dgs2, "jp": jgb_df["2Y"]}, axis=1).sort_index().ffill().dropna()
            if not sp2.empty:
                us_jp_2y_spread = round(float(sp2["us"].iloc[-1] - sp2["jp"].iloc[-1]), 2)
        if "10Y" in jgb_df.columns and not dgs10.dropna().empty:
            sp10 = pd.concat({"us": dgs10, "jp": jgb_df["10Y"]}, axis=1).sort_index().ffill().dropna()
            if not sp10.empty:
                us_jp_10y_spread = round(float(sp10["us"].iloc[-1] - sp10["jp"].iloc[-1]), 2)

    if len(usdjpy_clean) >= 25:
        usdjpy_5d_pct = round(float((usdjpy_clean.iloc[-1] / usdjpy_clean.iloc[-6] - 1.0) * 100.0), 2)
        jpy_vol20 = (usdjpy_clean.pct_change().rolling(20).std() * np.sqrt(252) * 100.0).dropna()
        fx_score = calc_percentile(jpy_vol20, reverse=True, years=5) if not jpy_vol20.empty else 50.0
        usdjpy_latest = round(float(usdjpy_clean.iloc[-1]), 2)
    else:
        fx_score = 50.0
        usdjpy_latest = 0.0
    g3_score = round(fx_score * 0.65 + cn_impulse["score"] * 0.35, 1)

    # 4. NFCI Core: 0.5 * NFCICREDIT + 0.5 * NFCILEVERAGE (Pillar B: 20%)
    if not nfci_credit.empty and not nfci_leverage.empty:
        nfci_df = pd.concat({"c": nfci_credit, "l": nfci_leverage}, axis=1).sort_index().ffill().dropna()
        nfci_core_series = 0.5 * nfci_df["c"] + 0.5 * nfci_df["l"]
    else:
        nfci_core_series = nfci_fallback.dropna()
    nfci_score = calc_percentile(nfci_core_series, reverse=True, years=5) if not nfci_core_series.empty else 50.0
    nfci_latest = round(float(nfci_core_series.iloc[-1]), 3) if not nfci_core_series.empty else 0.0

    # 5. DFII10 (Pillar B: 15%)
    dfii10_clean = dfii10.dropna()
    dfii10_score = calc_percentile(dfii10_clean, reverse=True, years=5)
    dfii10_latest = round(float(dfii10_clean.iloc[-1]), 2)

    # 6. Broad Trade-Weighted USD Index DTWEXBGS (Pillar B: 10%)
    usd_series = dtwexbgs.dropna()
    if usd_series.empty:
        usd_series = fetch_yf_optional("DX-Y.NYB", start_date).dropna()
    usd_score = calc_percentile(usd_series, reverse=True, years=5) if not usd_series.empty else 50.0
    usd_latest = round(float(usd_series.iloc[-1]), 2) if not usd_series.empty else 0.0

    # 7. Yield Curve Regime T10Y3M / T10Y2Y (Pillar B: 10%)
    yc_series = t10y3m.dropna() if not t10y3m.dropna().empty else t10y2y.dropna()
    if not yc_series.empty:
        yc_latest = round(float(yc_series.iloc[-1]), 2)
        yc_score = calc_percentile(yc_series, reverse=False, years=5)
        # Penalize rapid bull-steepening right after inversion (classic recession onset warning)
        if len(yc_series) >= 65 and float(yc_series.iloc[-65]) < -0.25 and yc_latest > 0.0:
            yc_score = round(max(15.0, yc_score - 25.0), 1)
    else:
        yc_latest = 0.0
        yc_score = 50.0

    dgs10_clean = dgs10.dropna()
    dgs10_latest = round(float(dgs10_clean.iloc[-1]), 2)

    # Fuse raw inputs
    hy_clean = hy_oas.dropna()
    hy_oas_bps = round(float(hy_clean.iloc[-1]) * 100.0, 1) if not hy_clean.empty else None
    hy_oas_20d_change_bps = (
        round(float((hy_clean.iloc[-1] - hy_clean.iloc[-21]) * 100.0), 1)
        if len(hy_clean) >= 21
        else None
    )

    vix_latest = round(float(vix.dropna().iloc[-1]), 2) if not vix.dropna().empty else None
    move_latest = round(float(move.dropna().iloc[-1]), 1) if not move.dropna().empty else None
    vix_ratio: float | None = None
    vix_gt1_days = 0
    if not vix.empty and not vix3m.empty:
        vr_df = pd.concat({"vix": vix, "vix3m": vix3m}, axis=1).dropna()
        if not vr_df.empty:
            vr = vr_df["vix"] / vr_df["vix3m"]
            vix_ratio = round(float(vr.iloc[-1]), 3)
            for val in reversed(vr.tail(10).tolist()):
                if val > 1.0:
                    vix_gt1_days += 1
                else:
                    break

    sahm_clean = sahm.dropna()
    sahm_latest = round(float(sahm_clean.iloc[-1]), 2) if not sahm_clean.empty else None

    v4 = calc_macro_pulse_v4(
        pillar_scores={
            "net_liquidity": liq_score,
            "repo_plumbing": repo_score,
            "g3_carry": g3_score,
            "nfci_core": nfci_score,
            "dfii10": dfii10_score,
            "broad_usd": usd_score,
            "yield_curve": yc_score,
        },
        fuse_inputs={
            "hy_oas_bps": hy_oas_bps,
            "hy_oas_20d_change_bps": hy_oas_20d_change_bps,
            "ofr_fsi_credit": ofr_fsi_credit,
            "vix_ratio": vix_ratio,
            "vix_ratio_gt1_days": vix_gt1_days,
            "sofr_iorb_bps": sofr_iorb_latest if not sofr_iorb_bps_series.empty else None,
            "srf_billion": srf_billion,
            "usdjpy_5d_pct": usdjpy_5d_pct,
            "vix": vix_latest,
        },
        sahm_value=sahm_latest,
    )

    macro_pulse = {
        "score": v4["score"],
        "base_score": v4["base_score"],
        "fuse_penalty": v4["fuse_penalty"],
        "status": v4["status"],
        "dgs10": dgs10_latest,
        "pillars": v4["pillars"],
        "active_fuses": v4["active_fuses"],
        "sahm_tag": v4["sahm_tag"],
        "tail_telemetry": {
            "hy_oas_bps": hy_oas_bps,
            "ofr_fsi_credit": ofr_fsi_credit,
            "vix": vix_latest,
            "vix_ratio": vix_ratio,
            "move": move_latest,
            "sofr_iorb_bps": sofr_iorb_latest,
            "usdjpy_5d_pct": usdjpy_5d_pct,
            "us_jp_2y_spread": us_jp_2y_spread,
            "us_jp_10y_spread": us_jp_10y_spread,
            "china_credit_impulse": cn_impulse,
        },
        "indicators": [
            {
                "id": "net_liquidity",
                "pillar": "A",
                "name": "美元净流动性 (13周冲量)",
                "weight": 0.25,
                "value": liq_mom_latest,
                "unit": "%",
                "subtitle": f"净流动性 ${liq_latest_trillion}T（ON RRP ${rrp_latest_b}B）",
                "score": liq_score,
                "plain_desc": "衡量市场上实际流转的美元现金（美联储总资产减去财政部存款与逆回购）近 3 个月的增减速度。",
                "how_to_read": "数值为正且分位越高，说明「水龙头在放水」，对股市、黄金和比特币更友好。",
                "sparkline": to_sparkline(net_liq_mom, points=30, decimals=2),
            },
            {
                "id": "repo_plumbing",
                "pillar": "A",
                "name": "美元隔夜现金管道 (SOFR-IORB)",
                "weight": 0.10,
                "value": sofr_iorb_latest,
                "unit": " bps",
                "subtitle": "已剔除月末毛刺 · 越低越顺畅",
                "score": repo_score,
                "plain_desc": "银行间隔夜借美元的真实成本与美联储准备金利率之差，专盯金融管道是否缺现金。",
                "how_to_read": "平时在 0 附近；若非月末持续冲破 +20 bps，说明市场现金管道卡顿，会直接触发熔断扣分。",
                "sparkline": to_sparkline(sofr_iorb_bps_series, points=30, decimals=1),
            },
            {
                "id": "g3_carry",
                "pillar": "A",
                "name": "日元套息波动雷达 (USD/JPY)",
                "weight": 0.10,
                "value": usdjpy_latest,
                "unit": "",
                "subtitle": " · ".join(x for x in [f"美日10Y利差 {us_jp_10y_spread:.2f}%" if us_jp_10y_spread is not None else "", f"中国信贷脉冲 {cn_impulse['impulse']:+.1f}" if cn_impulse.get("latest_ratio") is not None else "", f"5日 {usdjpy_5d_pct:+.1f}%" if usdjpy_5d_pct is not None else ""] if x) or "汇率与非美流动性越稳越友好",
                "score": g3_score,
                "plain_desc": "监测全球借便宜日元加杠杆的资金是否平稳，防范日元急涨引发跨市场平仓踩踏。",
                "how_to_read": "汇率波动平稳说明套息盘稳定；若 5 日急跌超 4% 且 VIX 飙升，将触发套息踩踏熔断。",
                "sparkline": to_sparkline(usdjpy_clean, points=30, decimals=2),
            },
            {
                "id": "nfci_core",
                "pillar": "B",
                "name": "信用与杠杆核心条件 (NFCI 拆解)",
                "weight": 0.20,
                "value": nfci_latest,
                "unit": "",
                "subtitle": "Credit + Leverage 等权（已剔除 Risk 重复项）",
                "score": nfci_score,
                "plain_desc": "把芝加哥联储金融条件里与 VIX 重叠的波动噪声剔除后，专盯银行放贷和机构杠杆是否收紧。",
                "how_to_read": "数值越低（越负）说明信用与杠杆环境越宽松；转正持续走高需防金融条件实质收紧。",
                "sparkline": to_sparkline(nfci_core_series, points=30, decimals=3),
            },
            {
                "id": "dfii10",
                "pillar": "B",
                "name": "10Y 美债实际利率 (DFII10)",
                "weight": 0.15,
                "value": dfii10_latest,
                "unit": "%",
                "subtitle": "越低越友好 (5年反向分位)",
                "score": dfii10_score,
                "plain_desc": "扣除通胀预期后的 10 年期美国国债真实回报率，是全球科技股与黄金的「估值地心引力」。",
                "how_to_read": "实际利率越高，无风险收益越香，对高估值科技股和黄金压制越大；越低越利好风险资产。",
                "sparkline": to_sparkline(dfii10_clean, points=30, decimals=2),
            },
            {
                "id": "broad_usd",
                "pillar": "B",
                "name": "广义美元指数 (DTWEXBGS)",
                "weight": 0.10,
                "value": usd_latest,
                "unit": "",
                "subtitle": "美联储贸易加权 · 越弱越利好非美/黄金",
                "score": usd_score,
                "plain_desc": "美联储编制的广义贸易加权美元指数，覆盖发达与新兴市场货币，比传统 DXY 更贴近真实全球资金流。",
                "how_to_read": "美元越强，全球资金越容易回流美国、压制港股/A股/黄金；美元走弱时非美资产更容易上涨。",
                "sparkline": to_sparkline(usd_series, points=30, decimals=2),
            },
            {
                "id": "yield_curve",
                "pillar": "B",
                "name": "美债期限利差 (10Y-3M)",
                "weight": 0.10,
                "value": yc_latest,
                "unit": "%",
                "subtitle": "正值且平稳最健康 · 警惕深倒挂后急陡",
                "score": yc_score,
                "plain_desc": "长期美债利率减去短期利率，用来观察经济周期是否出现「发烧前兆」或倒挂解除后的衰退兑现。",
                "how_to_read": "温和正值代表经济正常扩张；深度倒挂后突然快速翻正时，历史上往往对应衰退风险落地。",
                "sparkline": to_sparkline(yc_series, points=30, decimals=2),
            },
        ],
    }

    return macro_pulse, dgs10_latest

def calc_monthly_10m_sma(close: pd.Series) -> dict[str, Any] | None:
    """Compute monthly close vs 10-month SMA with a 2% buffer (0.98 * 10M SMA) for low-frequency trend brake."""
    if close is None or close.empty:
        return None
    s = close.dropna().sort_index()
    monthly = s.resample("ME").last().dropna()
    if len(monthly) < 10:
        return None
    sma10 = float(monthly.tail(10).mean())
    m_close = float(monthly.iloc[-1])
    buffer_line = sma10 * 0.98
    return {
        "monthly_close": round(m_close, 2),
        "sma10m": round(sma10, 2),
        "buffer_line": round(buffer_line, 2),
        "below_buffer": m_close < buffer_line,
    }


def build_world_bubble(start_date: str, dgs10_latest: float, return_prices: bool = False):
    results: list[dict[str, Any]] = []
    price_map: dict[str, pd.Series] = {}

    for asset in ASSETS:
        symbol = asset["symbol"]
        fetch_sym = resolve_symbol(symbol)
        print(f"Fetching asset {symbol} -> {fetch_sym} ({asset['name']})...")
        ticker = yf.Ticker(fetch_sym)
        close = fetch_yf_close(fetch_sym, start_date)
        price_map[symbol] = close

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
                "sma10m": calc_monthly_10m_sma(close),
            }
        )

    results.sort(key=lambda x: x["bubble_score"], reverse=True)
    if return_prices:
        return results, price_map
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



NYFED_GSCPI_CSV_URL = "https://www.newyorkfed.org/medialibrary/research/interactives/gscpi/downloads/gscpi_data.csv"
CALDARA_GPR_XLS_URL = "https://www.matteoiacoviello.com/gpr_files/data_gpr_daily_recent.xls"


def calc_crack_spread_321(
    rb_series: pd.Series,
    ho_series: pd.Series,
    cl_series: pd.Series,
) -> dict[str, Any] | None:
    """Compute 3-2-1 refining crack spread ($/bbl): (2 * RB * 42 + HO * 42 - 3 * CL) / 3."""
    if rb_series is None or ho_series is None or cl_series is None:
        return None
    df = pd.concat({"rb": rb_series, "ho": ho_series, "cl": cl_series}, axis=1).dropna()
    if df.empty:
        return None
    crack = (2.0 * df["rb"] * 42.0 + df["ho"] * 42.0 - 3.0 * df["cl"]) / 3.0
    latest = round(float(crack.iloc[-1]), 2)
    return {
        "spread": latest,
        "inflation_alert": latest > 35.0,
        "demand_weak": latest < 10.0,
    }


def summarize_gscpi_and_gpr(
    gscpi_val: float | None = None,
    gpr_val: float | None = None,
    gprt_val: float | None = None,
    gpra_val: float | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if gscpi_val is not None:
        v = round(float(gscpi_val), 2)
        out["gscpi"] = {
            "value": v,
            "supply_chain_alert": v > 1.0,
            "label": "供应链再通胀警报" if v > 1.0 else "全球供应链平稳",
        }
    if gpr_val is not None:
        v = round(float(gpr_val), 1)
        dominant = "balanced"
        if gprt_val is not None and gpra_val is not None:
            if gprt_val > gpra_val * 1.08:
                dominant = "threat"
            elif gpra_val > gprt_val * 1.08:
                dominant = "action"
        out["gpr"] = {
            "value": v,
            "gprt": round(float(gprt_val), 1) if gprt_val is not None else None,
            "gpra": round(float(gpra_val), 1) if gpra_val is not None else None,
            "elevated": v > 140.0,
            "dominant": dominant,
        }
    return out


def fetch_nyfed_gscpi(timeout: int = 12) -> float | None:
    try:
        req = urllib.request.Request(
            NYFED_GSCPI_CSV_URL,
            headers={"User-Agent": "Mozilla/5.0 (compatible; MacroBubble/4.0)"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            text = resp.read().decode("utf-8", errors="replace")
        df = pd.read_csv(io.StringIO(text))
        val_col = next((c for c in df.columns if "gscpi" in c.lower()), None)
        if not val_col:
            return None
        vals = pd.to_numeric(df[val_col], errors="coerce").dropna()
        return round(float(vals.iloc[-1]), 2) if not vals.empty else None
    except Exception as exc:
        print(f"WARN: NY Fed GSCPI unavailable: {exc}")
        return None


def fetch_caldara_gpr(timeout: int = 12) -> tuple[float | None, float | None, float | None]:
    try:
        req = urllib.request.Request(
            CALDARA_GPR_XLS_URL,
            headers={"User-Agent": "Mozilla/5.0 (compatible; MacroBubble/4.0)"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
        df = pd.read_excel(io.BytesIO(raw))
        cols = {c.strip().upper(): c for c in df.columns}
        gpr_c = cols.get("GPRD") or cols.get("GPR")
        gprt_c = cols.get("GPRD_THREAT") or cols.get("GPRT")
        gpra_c = cols.get("GPRD_ACT") or cols.get("GPRA")
        if not gpr_c:
            return None, None, None
        sub = df.dropna(subset=[gpr_c])
        if sub.empty:
            return None, None, None
        row = sub.iloc[-1]
        v = float(row[gpr_c])
        vt = float(row[gprt_c]) if gprt_c and pd.notna(row[gprt_c]) else None
        va = float(row[gpra_c]) if gpra_c and pd.notna(row[gpra_c]) else None
        return round(v, 1), (round(vt, 1) if vt is not None else None), (round(va, 1) if va is not None else None)
    except Exception as exc:
        print(f"WARN: Caldara GPR unavailable: {exc}")
        return None, None, None


def calc_cross_ratios(price_map: dict[str, pd.Series]) -> dict[str, Any]:
    """Compute cross-asset regime ratios from existing price series (zero extra API calls)."""
    ratios: dict[str, Any] = {}

    # 1. Stock-Bond Rolling Correlation (SPY vs ZN=F, 63d & 126d)
    spy = price_map.get("SPY")
    zn = price_map.get("ZN=F")
    if spy is not None and zn is not None and not spy.empty and not zn.empty:
        df = pd.concat({"spy": spy, "zn": zn}, axis=1).dropna()
        ret = df.pct_change().dropna()
        if len(ret) >= 130:
            corr_63 = ret["spy"].rolling(63).corr(ret["zn"]).dropna()
            corr_126 = ret["spy"].rolling(126).corr(ret["zn"]).dropna()
            c63 = round(float(corr_63.iloc[-1]), 3) if not corr_63.empty else 0.0
            c126 = round(float(corr_126.iloc[-1]), 3) if not corr_126.empty else 0.0
            sustained = 0
            for val in reversed(corr_126.tail(40).tolist()):
                if val > 0.30:
                    sustained += 1
                else:
                    break
            if c126 > 0.30 and sustained >= 20:
                regime = "airbag_failed"
            elif c126 < -0.20:
                regime = "airbag_ok"
            elif c126 <= 0.20:
                regime = "airbag_blunt"
            else:
                regime = "watch"
            ratios["stock_bond_corr"] = {
                "corr_63d": c63,
                "corr_126d": c126,
                "sustained_days": sustained,
                "regime": regime,
            }

    # 2. Brent - WTI Spread (BZ=F - CL=F)
    brent = price_map.get("BZ=F")
    wti = price_map.get("CL=F")
    if brent is not None and wti is not None and not brent.empty and not wti.empty:
        df = pd.concat({"brent": brent, "wti": wti}, axis=1).dropna()
        if len(df) >= 25:
            spread = df["brent"] - df["wti"]
            latest_sp = round(float(spread.iloc[-1]), 2)
            chg_20d = round(float(spread.iloc[-1] - spread.iloc[-21]), 2)
            geo_shock = latest_sp > 7.0 or chg_20d > 3.0
            ratios["brent_wti"] = {
                "spread": latest_sp,
                "change_20d": chg_20d,
                "geo_shock": geo_shock,
            }

    # 3. Copper / Gold Ratio (HG=F / GLD, 5y rolling Z-score -> tanh)
    hg = price_map.get("HG=F")
    gld = price_map.get("GLD")
    if hg is not None and gld is not None and not hg.empty and not gld.empty:
        df = pd.concat({"hg": hg, "gld": gld}, axis=1).dropna()
        if len(df) >= 120:
            r = df["hg"] / df["gld"]
            win = r.tail(1260)
            std = float(win.std())
            z = float((win.iloc[-1] - win.mean()) / std) if std > 1e-12 else 0.0
            tanh_z = round(float(np.tanh(z)), 3)
            regime = "expansion" if tanh_z > 0.30 else ("cooling" if tanh_z < -0.30 else "neutral")
            ratios["copper_gold"] = {
                "z_score": round(z, 2),
                "tanh_z": tanh_z,
                "regime": regime,
            }

    # 4. Gold / Silver Ratio (approx spot-scaled GLD * 10.75 / SI=F + 20d % change)
    si = price_map.get("SI=F")
    if gld is not None and si is not None and not gld.empty and not si.empty:
        df = pd.concat({"gld": gld, "si": si}, axis=1).dropna()
        if len(df) >= 25:
            gs = (df["gld"] * 10.75) / df["si"]
            latest_gs = round(float(gs.iloc[-1]), 1)
            chg_20d_pct = round(float((gs.iloc[-1] / gs.iloc[-21] - 1.0) * 100.0), 1)
            risk_off = latest_gs > 85.0 or chg_20d_pct > 12.0
            ratios["gold_silver"] = {
                "ratio": latest_gs,
                "change_20d_pct": chg_20d_pct,
                "risk_off": risk_off,
                "speculative_hot": latest_gs < 55.0,
            }

    # 5. Gold / Oil Ratio (dual-condition: 3y Z > +2.0 AND WTI 3m drop > 15%)
    if gld is not None and wti is not None and not gld.empty and not wti.empty:
        df = pd.concat({"gld": gld, "wti": wti}, axis=1).dropna()
        if len(df) >= 120:
            go = (df["gld"] * 10.75) / df["wti"]
            win = go.tail(756)
            std = float(win.std())
            z = float((win.iloc[-1] - win.mean()) / std) if std > 1e-12 else 0.0
            wti_3m_pct = round(float((df["wti"].iloc[-1] / df["wti"].iloc[-63] - 1.0) * 100.0), 1)
            deflation_shock = z > 2.0 and wti_3m_pct < -15.0
            ratios["gold_oil"] = {
                "ratio": round(float(go.iloc[-1]), 1),
                "z_score_3y": round(z, 2),
                "wti_3m_pct": wti_3m_pct,
                "deflation_shock": deflation_shock,
            }

    return ratios


def build_cross_signals(
    macro_pulse: dict[str, Any],
    world_bubble: list[dict[str, Any]],
    cross_ratios: dict[str, Any] | None = None,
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

    ratios = cross_ratios or {}
    sb = ratios.get("stock_bond_corr") or {}
    if sb.get("regime") == "airbag_failed":
        signals.insert(0, {
            "id": "airbag_failed",
            "tone": "hot",
            "tag": "安全气囊失效",
            "title": "股票和国债同涨同跌，长债躲不了大跌",
            "summary": "126日股债相关性持续高于 +0.30，传统长债对冲失效，防御垫宜优先短债/现金+少量黄金。",
            "evidence": [
                f"126日股债相关 {sb.get('corr_126d', 0):+.2f}",
                f"已持续 {sb.get('sustained_days', 0)} 个交易日",
            ],
        })

    bw = ratios.get("brent_wti") or {}
    if bw.get("geo_shock"):
        for sig in signals:
            if sig["id"] == "energy_shock":
                sig["evidence"].append(f"布伦特-WTI价差 ${bw.get('spread', 0):.1f}/桶（海上地缘溢价）")

    return signals



def format_eia_inventory_snapshot(
    kind: str,
    latest_val: float,
    prev_val: float,
    period: str,
) -> dict[str, Any]:
    """Deterministic 0-Token Chinese summary for weekly EIA crude oil or natural gas inventory."""
    diff = latest_val - prev_val
    if kind == "crude":
        # EIA weekly crude stocks are in thousand barrels -> convert diff to 万桶 (10k barrels)
        diff_wan = round(diff / 10.0, 1)
        sign = "+" if diff_wan >= 0 else ""
        takeaway = (
            "原油库存超预期去库，供给偏紧利多油价，需留意通胀传导。"
            if diff_wan < -150
            else (
                "原油库存明显累库，需求偏弱或供给充裕，压制油价与通胀预期。"
                if diff_wan > 150
                else "原油库存变动温和，对油价短线影响中性。"
            )
        )
        return {
            "headline": f"美国 EIA 原油库存 {sign}{diff_wan:.1f} 万桶（{period}）",
            "takeaway": takeaway,
            "detail": f"最新一期美国商业原油库存较前周变化 {sign}{diff_wan:.1f} 万桶。",
            "facts": [
                {"label": "周度变动", "value": f"{sign}{diff_wan:.1f}万桶"},
                {"label": "最新库存", "value": f"{round(latest_val / 1000.0, 1)}百万桶"},
            ],
            "source": "美国能源信息署 EIA",
        }
    diff_bcf = round(diff, 1)
    sign = "+" if diff_bcf >= 0 else ""
    return {
        "headline": f"美国 EIA 天然气库存 {sign}{diff_bcf:.1f} Bcf（{period}）",
        "takeaway": "天然气库存大幅下降通常推升欧美气价，累库则缓解能源压力。",
        "detail": f"最新一期美国工作天然气库存较前周变化 {sign}{diff_bcf:.1f} Bcf。",
        "facts": [
            {"label": "周度变动", "value": f"{sign}{diff_bcf:.1f} Bcf"},
            {"label": "最新库存", "value": f"{round(latest_val, 0):.0f} Bcf"},
        ],
        "source": "美国能源信息署 EIA",
    }


def fetch_eia_inventory_snapshots(api_key: str | None = None, timeout: int = 12) -> dict[str, Any]:
    """Best-effort 0-Token EIA API v2 weekly crude & natgas inventory snapshots (no-op if key absent)."""
    key = (api_key if api_key is not None else os.environ.get("EIA_API_KEY", "")).strip()
    if not key:
        return {}
    import json as _json
    out: dict[str, Any] = {}
    endpoints = [
        (
            "eia_crude",
            "crude",
            f"https://api.eia.gov/v2/petroleum/stoc/wstk/data/?api_key={key}&frequency=weekly&data[0]=value&facets[series][]=WCESTUS1&sort[0][column]=period&sort[0][direction]=desc&length=2",
        ),
        (
            "eia_natgas",
            "natgas",
            f"https://api.eia.gov/v2/natural-gas/stor/wkly/data/?api_key={key}&frequency=weekly&data[0]=value&facets[series][]=NW2_EPG0_SWO_R48_BCF&sort[0][column]=period&sort[0][direction]=desc&length=2",
        ),
    ]
    for snap_key, kind, url in endpoints:
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": "Mozilla/5.0 (compatible; MacroBubble/4.0)"}
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = _json.loads(resp.read().decode("utf-8", errors="replace"))
            rows = (body.get("response") or {}).get("data") or []
            if len(rows) >= 2:
                v0 = float(rows[0]["value"])
                v1 = float(rows[1]["value"])
                out[snap_key] = format_eia_inventory_snapshot(kind, v0, v1, str(rows[0].get("period", "")))
        except Exception as exc:
            print(f"WARN: EIA {snap_key} skipped: {exc}")
    return out



AUTHORITATIVE_WIRE_SOURCES = (
    "reuters", "bloomberg", "wall street journal", "wsj", "financial times",
    "nikkei", "focus taiwan", "cna", "yonhap", "cnbc", "yahoo finance",
    "investing.com", "marketwatch", "scmp", "xinhua", "opec", "semiconductor",
    "trading economics", "ap news",
)

TARGETED_REPORT_SPECS: tuple[dict[str, Any], ...] = (
    {
        "key": "tw_moea",
        "label": "台湾经济部外销订单",
        "query": '"Taiwan export orders" OR "MOEA export orders"',
        "keywords": ("taiwan", "export orders"),
        "takeaway": "全球 AI 服务器与消费电子供应链最硬的订单晴雨表，超预期利好科技股与铜。",
    },
    {
        "key": "kr_exports",
        "label": "韩国月度出口数据",
        "query": '"South Korea exports" OR "Korea exports" chip',
        "keywords": ("korea", "export"),
        "takeaway": "全球芯片与外贸最早的月度风向标，韩国半导体出口走强通常领先全球科技股盈利。",
    },
    {
        "key": "sia_chips",
        "label": "SIA 全球半导体销售额",
        "query": '"global semiconductor sales" OR "Semiconductor Industry Association" sales',
        "keywords": ("semiconductor", "sales"),
        "takeaway": "验证全球 AI 算力与芯片周期是否延续扩张，直接影响纳指与亚太科技链。",
    },
    {
        "key": "cn_trade",
        "label": "中国进出口贸易数据",
        "query": '"China exports" OR "China trade surplus" customs',
        "keywords": ("china", "export"),
        "takeaway": "看外贸出口韧性与大宗商品进口量，直接影响 A股/港股出口链与铜/原油需求预期。",
    },
    {
        "key": "cn_credit",
        "label": "中国社融与新增信贷",
        "query": '"China new yuan loans" OR "China social financing" PBOC',
        "keywords": ("china", "loan"),
        "takeaway": "衡量国内实体借钱意愿与放水力度的核心指标，社融超预期通常提振 A股与港股。",
    },
    {
        "key": "cn_macro",
        "label": "中国工业与消费数据",
        "query": '"China industrial output" "retail sales"',
        "keywords": ("china", "retail"),
        "takeaway": "国家统计局月度国民经济运行报告，综合反映工厂开工、社会消费与基建地产温度。",
    },
    {
        "key": "cn_pmi",
        "label": "中国官方制造业 PMI",
        "query": '"China official manufacturing PMI" OR "China factory activity" PMI',
        "keywords": ("china", "pmi"),
        "takeaway": "国内最早出炉的月度经济体检表：站上 50 荣枯线说明工厂订单回暖，利好 A股/港股与铜。",
    },
    {
        "key": "opec_momr",
        "label": "OPEC 月度原油市场报告",
        "query": '"OPEC" "oil demand" monthly report',
        "keywords": ("opec", "oil"),
        "takeaway": "给出全球原油需求预测与产油国产量变化，直接牵动 WTI 与布伦特原油期货走势。",
    },
)


def extract_report_facts_from_title(title: str) -> list[dict[str, str]]:
    """Extract up to 2 concise verifiable numeric badges from a report wire headline (0 tokens)."""
    facts: list[dict[str, str]] = []
    seen_vals: set[str] = set()
    text = str(title or "")

    pct_match = re.search(
        r"(?i)(?:(?:rise|rises|rose|jump|jumps|jumped|up|gain|gains|grow|grows|grew|surge|surges|surged|increase|increases|increased)\s+by\s+|"
        r"(?:rise|rises|rose|jump|jumps|jumped|up|gain|gains|grow|grows|grew|surge|surges|surged|increase|increases|increased)\s+|"
        r"(?:fall|falls|fell|drop|drops|dropped|down|decline|declines|declined|slip|slips|slipped|shrink|shrinks|shrank)\s+by\s+|"
        r"(?:fall|falls|fell|drop|drops|dropped|down|decline|declines|declined|slip|slips|slipped|shrink|shrinks|shrank)\s+)?"
        r"([+-]?\d+(?:\.\d+)?%)",
        text,
    )
    if pct_match:
        full = pct_match.group(0).lower()
        val = pct_match.group(1)
        if not val.startswith(("+", "-")):
            if any(w in full for w in ("fall", "fell", "drop", "down", "decline", "slip", "shrink", "shrank")):
                val = f"-{val}"
            elif any(w in full for w in ("rise", "rose", "jump", "up", "gain", "grow", "grew", "surge", "increase")):
                val = f"+{val}"
        seen_vals.add(val)
        facts.append({"label": "变化幅度", "value": val})

    amt_match = re.search(r"(?i)\$(\d+(?:\.\d+)?)\s*(trillion|billion|million|t|b|m)\b", text)
    if amt_match:
        num = amt_match.group(1)
        unit_raw = amt_match.group(2).lower()
        unit = {"trillion": "T", "t": "T", "billion": "B", "b": "B", "million": "M", "m": "M"}[unit_raw]
        val = f"${num}{unit}"
        if val not in seen_vals:
            seen_vals.add(val)
            facts.append({"label": "规模", "value": val})

    pmi_match = re.search(r"(?i)\bpmi\b[^0-9]{0,20}(\d{2}(?:\.\d+)?)\b", text)
    if pmi_match and len(facts) < 2:
        val = pmi_match.group(1)
        if val not in seen_vals:
            seen_vals.add(val)
            facts.append({"label": "PMI 读数", "value": val})

    return facts[:2]


def build_targeted_report_snapshot(
    spec: dict[str, Any],
    entries: list[dict[str, Any]],
    max_age_days: int = 45,
    now_ts: float | None = None,
) -> dict[str, Any] | None:
    """Select the most authoritative recent wire headline for a non-FRED report and format a snapshot."""
    now = float(now_ts if now_ts is not None else time.time())
    cutoff = now - max_age_days * 86400
    keywords = tuple(k.lower() for k in spec.get("keywords", ()))

    best: tuple[tuple[int, int, float], dict[str, Any], list[dict[str, str]]] | None = None
    for entry in entries or []:
        title = str(entry.get("title") or "").strip()
        if not title:
            continue
        ts = float(entry.get("ts") or 0)
        if ts and ts < cutoff:
            continue
        hay = title.lower()
        if keywords and not all(k in hay for k in keywords):
            continue
        source = str(entry.get("source") or "").strip()
        src_l = source.lower()
        is_auth = 1 if any(a in src_l or a in hay for a in AUTHORITATIVE_WIRE_SOURCES) else 0
        facts = extract_report_facts_from_title(title)
        has_num = 1 if facts else 0
        score = (is_auth, has_num, ts)
        if best is None or score > best[0]:
            best = (score, entry, facts)

    if best is None:
        return None

    _, chosen, facts = best
    raw_title = str(chosen.get("title") or "").strip()
    source = str(chosen.get("source") or "").strip()
    if " - " in raw_title:
        head_part, tail_part = raw_title.rsplit(" - ", 1)
        if not source:
            source = tail_part.strip()
        clean_title = head_part.strip()
    else:
        clean_title = raw_title

    pub_date = str(chosen.get("date") or "").strip()
    if not pub_date and chosen.get("ts"):
        pub_date = datetime.fromtimestamp(float(chosen["ts"]), tz=BEIJING_TZ).strftime("%Y-%m-%d")

    out_facts = list(facts)
    if len(out_facts) < 2 and pub_date:
        out_facts.append({"label": "快讯日期", "value": pub_date})

    src_label = source or "权威快讯"
    detail = f"{clean_title}（{src_label}" + (f"，{pub_date}）" if pub_date else "）")
    return {
        "headline": clean_title,
        "takeaway": spec.get("takeaway", ""),
        "detail": detail,
        "facts": out_facts[:2],
        "source": src_label,
        "url": str(chosen.get("url") or ""),
    }


def fetch_targeted_report_snapshots(timeout: int = 8) -> dict[str, Any]:
    """0-Token targeted Google News RSS fallback snapshots for non-FRED APAC/China/OPEC reports."""
    snapshots: dict[str, Any] = {}
    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; Google-Agent; +https://developers.google.com/crawling/docs/crawlers-fetchers/google-agent)"
    }
    for spec in TARGETED_REPORT_SPECS:
        try:
            q = urllib.parse.quote(spec["query"])
            url = f"https://news.google.com/rss/search?q={q}&hl=en-US&gl=US&ceid=US:en"
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                xml_bytes = resp.read()
            root = ET.fromstring(xml_bytes)
            entries: list[dict[str, Any]] = []
            for item in root.findall("./channel/item")[:12]:
                title = (item.findtext("title") or "").strip()
                link = (item.findtext("link") or "").strip()
                pub_raw = (item.findtext("pubDate") or "").strip()
                src_el = item.find("source")
                source = (src_el.text or "").strip() if src_el is not None and src_el.text else ""
                ts = 0.0
                pub_date = ""
                if pub_raw:
                    try:
                        dt = parsedate_to_datetime(pub_raw)
                        ts = dt.timestamp()
                        pub_date = dt.astimezone(BEIJING_TZ).strftime("%Y-%m-%d")
                    except Exception:
                        pass
                entries.append(
                    {"title": title, "source": source, "ts": ts, "date": pub_date, "url": link}
                )
            snap = build_targeted_report_snapshot(spec, entries)
            if snap:
                snapshots[spec["key"]] = snap
        except Exception as exc:
            print(f"Warning: targeted report snapshot {spec['key']} skipped: {exc}")
    return snapshots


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

    try:
        upper = fetch_fred_series(fred, "DFEDTARU", start_2y).dropna()
        lower = fetch_fred_series(fred, "DFEDTARL", start_2y).dropna()
        if len(upper) >= 2 and len(lower) >= 2:
            u_now, l_now = round(float(upper.iloc[-1]), 2), round(float(lower.iloc[-1]), 2)
            u_prev = round(float(upper.iloc[-2]), 2)
            dt_str = upper.index[-1].strftime("%Y-%m-%d")
            snapshots["us_fomc"] = {
                "headline": f"美联储政策利率区间 {l_now:.2f}%–{u_now:.2f}%（{dt_str}）",
                "takeaway": "高利率维持时间越长越压制高估值资产，进入降息通道则利好股债与黄金。",
                "detail": f"官方最新联邦基金目标利率区间为 {l_now:.2f}%–{u_now:.2f}%（前值上限 {u_prev:.2f}%）。",
                "facts": [
                    {"label": "目标区间", "value": f"{l_now:.2f}%–{u_now:.2f}%"},
                    {"label": "前值上限", "value": f"{u_prev:.2f}%"},
                ],
                "source": "FRED / 美联储",
            }
    except Exception as exc:
        print(f"Warning: FOMC snapshot skipped: {exc}")

    for key, sid, label, src, takeaway in [
        (
            "ecb_rate",
            "ECBDFR",
            "欧央行存款便利利率",
            "FRED / 欧洲央行",
            "欧央行利率变动直接影响欧元强弱与美元指数，间接牵动全球风险偏好。",
        ),
        (
            "boj_rate",
            "IRSTCI01JPM156N",
            "日本短端政策利率参考",
            "FRED / OECD",
            "日本加息节奏决定日元汇率与全球套息交易资金是否回流，影响日股与美股。",
        ),
        (
            "cn_lpr",
            "IRSTCI01CNM156N",
            "中国短端利率参考",
            "FRED / OECD",
            "国内利率下行降低实体融资成本，通常利好 A股、港股与地产顺周期链条。",
        ),
    ]:
        try:
            s = fetch_fred_series(fred, sid, start_2y).dropna()
            if len(s) >= 2:
                now_v = round(float(s.iloc[-1]), 2)
                prev_v = round(float(s.iloc[-2]), 2)
                dt_str = s.index[-1].strftime("%Y-%m")
                snapshots[key] = {
                    "headline": f"{label} {now_v:.2f}%（{dt_str}）",
                    "takeaway": takeaway,
                    "detail": f"官方统计最新一期{label}为 {now_v:.2f}%（前值 {prev_v:.2f}%）。",
                    "facts": [
                        {"label": "最新利率", "value": f"{now_v:.2f}%"},
                        {"label": "前值", "value": f"{prev_v:.2f}%"},
                    ],
                    "source": src,
                }
        except Exception as exc:
            print(f"Warning: {sid} snapshot skipped: {exc}")

    try:
        cn_cpi = fetch_fred_series(fred, "CPALTT01CNM659N", start_2y).dropna()
        if len(cn_cpi) >= 2:
            now_v = round(float(cn_cpi.iloc[-1]), 2)
            prev_v = round(float(cn_cpi.iloc[-2]), 2)
            dt_str = cn_cpi.index[-1].strftime("%Y-%m")
            snapshots["cn_cpi"] = {
                "headline": f"中国 CPI 同比 {now_v:+.2f}%（{dt_str}）",
                "takeaway": "CPI 温和回升反映内需修复，利好国内消费与顺周期板块盈利。",
                "detail": f"官方统计最新一期中国 CPI 同比为 {now_v:+.2f}%（前值 {prev_v:+.2f}%）。",
                "facts": [
                    {"label": "最新同比", "value": f"{now_v:+.2f}%"},
                    {"label": "前值", "value": f"{prev_v:+.2f}%"},
                ],
                "source": "FRED / OECD",
            }
    except Exception as exc:
        print(f"Warning: CPALTT01CNM659N snapshot skipped: {exc}")

    try:
        indpro = fetch_fred_series(fred, "INDPRO", start_2y).dropna()
        if len(indpro) >= 14:
            mom = round(float((indpro.iloc[-1] / indpro.iloc[-2] - 1.0) * 100.0), 2)
            yoy = round(float((indpro.iloc[-1] / indpro.iloc[-13] - 1.0) * 100.0), 2)
            dt_str = indpro.index[-1].strftime("%Y-%m")
            snapshots["us_ism"] = {
                "headline": f"美国工业产出环比 {mom:+.2f}% / 同比 {yoy:+.2f}%（{dt_str}）",
                "takeaway": "工业产出维持正增长说明美国制造周期有韧性，利好美股与工业金属。",
                "detail": f"美联储最新一期美国工业产出环比 {mom:+.2f}%，同比 {yoy:+.2f}%。",
                "facts": [
                    {"label": "工业环比", "value": f"{mom:+.2f}%"},
                    {"label": "工业同比", "value": f"{yoy:+.2f}%"},
                ],
                "source": "FRED / 美联储工业产出",
            }
    except Exception as exc:
        print(f"Warning: INDPRO snapshot skipped: {exc}")

    snapshots.update(fetch_eia_inventory_snapshots())
    for k, v in fetch_targeted_report_snapshots().items():
        snapshots.setdefault(k, v)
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
    world_bubble, price_map = build_world_bubble(start_date, dgs10_latest, return_prices=True)
    cross_ratios = calc_cross_ratios(price_map)
    rb_close = fetch_yf_optional("RB=F", start_date)
    ho_close = fetch_yf_optional("HO=F", start_date)
    crack_321 = calc_crack_spread_321(rb_close, ho_close, price_map.get("CL=F"))
    if crack_321:
        cross_ratios["crack_321"] = crack_321
    gscpi_val = fetch_nyfed_gscpi()
    gpr_val, gprt_val, gpra_val = fetch_caldara_gpr()
    cross_ratios.update(summarize_gscpi_and_gpr(gscpi_val, gpr_val, gprt_val, gpra_val))
    regions = build_regions(world_bubble)
    summary = build_plain_summary(macro_pulse, world_bubble)
    cross_signals = build_cross_signals(macro_pulse, world_bubble, cross_ratios)
    report_snapshots = fetch_report_snapshots(fred)

    updated_at = datetime.now(BEIJING_TZ).strftime("%Y-%m-%d %H:%M:%S")
    payload = {
        "updated_at": updated_at,
        "version": "4.0",
        "data_mode": get_data_mode(),
        "summary": summary,
        "regions": regions,
        "macro_pulse": macro_pulse,
        "world_bubble": world_bubble,
        "cross_signals": cross_signals,
        "cross_ratios": cross_ratios,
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
