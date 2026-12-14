#!/usr/bin/env python3
"""
Breaking Financial News Intelligence Engine for MacroBubble v3.1
Pulls high-signal English primary macro/central-bank/market sources
(Federal Reserve, NY Fed Treasury/RMP operations, WSJ, MarketWatch, FT,
Google News EN), filters administrative/enforcement noise, runs GitHub Models
(openai/gpt-4o-mini) AI curation & macro impact analysis, and writes
docs/news_data.enc (AES-256-GCM when APP_ACCESS_KEY is set).
"""

from __future__ import annotations

import email.utils
import json
import os
import re
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from html import unescape
from pathlib import Path
from typing import Any

try:
    import requests
except ImportError:
    requests = None

from crypto_utils import write_payload_envelope

ROOT_DIR = Path(__file__).resolve().parent.parent
NEWS_OUTPUT_PATH = ROOT_DIR / "docs" / "news_data.enc"
BEIJING_TZ = timezone(timedelta(hours=8))

DEFAULT_LLM_BASE_URL = "https://api.groq.com/openai/v1/chat/completions"
DEFAULT_LLM_MODEL = "openai/gpt-oss-120b"
GROQ_FALLBACK_MODELS = [
    "openai/gpt-oss-120b",
    "qwen/qwen3.8-27b",
    "openai/gpt-oss-20b",
]
MAX_AI_CANDIDATES = 25
# Keep total user payload well below 3000 tokens (including system prompt) to avoid HTTP 413
MAX_USER_INPUT_CHARS = 5_000

NYFED_RMP_URL = (
    "https://www.newyorkfed.org/markets/domestic-market-operations/"
    "monetary-policy-implementation/treasury-securities/"
    "treasury-securities-operational-details"
)

# High-signal English primary sources (central banks + tier-1 markets/macro/crypto)
RSS_FEEDS: list[tuple[str, str, str, int]] = [
    (
        "fed_press",
        "Federal Reserve",
        "https://www.federalreserve.gov/feeds/press_all.xml",
        10,
    ),
    (
        "wsj_markets",
        "WSJ Markets",
        "https://feeds.a.dj.com/rss/RSSMarketsMain.xml",
        10,
    ),
    (
        "marketwatch",
        "MarketWatch",
        "https://feeds.content.dowjones.io/public/rss/mw_topstories",
        10,
    ),
    (
        "ft_markets",
        "Financial Times",
        "https://www.ft.com/markets?format=rss",
        10,
    ),
    (
        "gnews_macro_fed_gold_btc",
        "Google News Macro",
        (
            "https://news.google.com/rss/search?"
            "q=(%22Federal+Reserve%22+OR+FOMC+OR+%22Treasury+yields%22+OR+"
            "%22reserve+management+purchases%22+OR+gold+OR+bitcoin)+when:2d"
            "&hl=en-US&gl=US&ceid=US:en"
        ),
        12,
    ),
    (
        "gnews_global_equities",
        "Google News Equities",
        (
            "https://news.google.com/rss/search?"
            "q=(%22S%26P+500%22+OR+Nasdaq+OR+%22Hang+Seng%22+OR+"
            "%22China+stocks%22+OR+Nikkei+OR+%22Bank+of+Japan%22)+when:2d"
            "&hl=en-US&gl=US&ceid=US:en"
        ),
        10,
    ),
    (
        "gnews_business_en",
        "Google News Business",
        "https://news.google.com/rss/headlines/section/topic/BUSINESS?hl=en-US&gl=US&ceid=US:en",
        8,
    ),
]

ALLOWED_IMPACTS = {"偏利好", "偏利空", "中性"}
ALLOWED_TAGS = {"宏观", "美股", "A股港股", "日股", "黄金", "加密"}

# Filter out bank personnel, individual enforcement actions, and routine admin notices
NOISE_KEYWORDS = [
    "enforcement action",
    "enforcement actions",
    "former employee",
    "former institution-affiliated",
    "order of prohibition",
    "cease and desist",
    "civil money penalty",
    "written agreement with",
    "termination of enforcement",
    "consent order",
    "small value exercise",
    "community reinvestment act",
    "approval of application",
    "announces approval of",
    "appointments of",
    "appoints new",
    "board announces retirement",
    "advisory council",
]

BREAKING_KEYWORDS = [
    "federal reserve",
    "fomc",
    "powell",
    "rate cut",
    "rate hike",
    "reserve management",
    "rmp",
    "reinvestment",
    "quantitative",
    "cpi",
    "pce",
    "payrolls",
    "nonfarm",
    "tariff",
    "sanction",
    "recession",
    "treasury yield",
    "yield surge",
    "plunge",
    "slump",
    "crash",
    "rally",
    "record high",
    "all-time high",
    "emergency",
    "bank of japan",
    "boj",
    "pboc",
    "stimulus",
]

TAG_RULES: list[tuple[str, list[str]]] = [
    (
        "宏观",
        [
            "federal reserve",
            "fed ",
            "fomc",
            "powell",
            "treasury",
            "rmp",
            "reserve management",
            "liquidity",
            "inflation",
            "cpi",
            "pce",
            "payroll",
            "gdp",
            "tariff",
            "dollar",
            "central bank",
            "yield",
            "interest rate",
        ],
    ),
    (
        "加密",
        ["bitcoin", "btc", "crypto", "ethereum", "eth", "stablecoin", "coinbase", "etf"],
    ),
    (
        "黄金",
        ["gold", "bullion", "silver", "precious metal", "crude oil", "oil price"],
    ),
    (
        "日股",
        ["nikkei", "topix", "bank of japan", "boj", "yen", "japan"],
    ),
    (
        "A股港股",
        ["china", "chinese", "hong kong", "hang seng", "csi 300", "pboc", "alibaba", "tencent"],
    ),
    (
        "美股",
        ["s&p 500", "nasdaq", "dow jones", "wall street", "nvidia", "apple", "microsoft", "tesla", "stocks"],
    ),
]

ASSET_RULES: list[tuple[str, list[str]]] = [
    ("美元流动性", ["fed", "fomc", "rmp", "reserve management", "treasury", "liquidity", "repo", "balance sheet"]),
    ("美债", ["treasury", "bond", "yield", "10-year", "2-year"]),
    ("美股", ["s&p 500", "nasdaq", "dow", "wall street", "stocks", "equities", "nvidia"]),
    ("中概/港股", ["china", "hang seng", "hong kong", "pboc", "alibaba", "tencent"]),
    ("日股/日元", ["nikkei", "boj", "bank of japan", "yen", "japan"]),
    ("黄金", ["gold", "bullion", "precious metal"]),
    ("比特币", ["bitcoin", "btc", "crypto", "ethereum"]),
    ("美元", ["dollar", "dxy", "greenback", "fx"]),
]

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (compatible; Google-Agent; "
        "+https://developers.google.com/crawling/docs/crawlers-fetchers/google-agent)"
    ),
    "Accept": "application/rss+xml, application/xml, text/xml, text/html;q=0.9, */*;q=0.8",
}

AI_SYSTEM_PROMPT = """你是宏观对冲基金首席策略师。你会收到最多 25 条英文一手财经/央行标题（含 id、title、source、published_at）。
任务：
1. 剔除水文、个股八卦、监管个案处罚和重复报道，只精选对全球流动性、美联储、美债、美股、中概/港股、日股、黄金、比特币真正有影响的 Top 8~12 条核心情报（如含纽约联储 RMP/国债购债计划或 FOMC 公告必须优先入选）。
2. 严格返回 JSON 对象 `{"items":[...]}`，每条必须包含字段：
- `id`: 整数，对应输入条目的 id
- `title_zh`: 精炼中文标题（<=36字）
- `summary_zh`: 1~2句白话拆解发生了什么
- `ai_verdict`: AI 核心判断（点明是实质政策转向还是技术性维稳/情绪噪音，以及对仓位或走势的含义，50~100字）
- `impact`: 只能是 `"偏利好"` | `"偏利空"` | `"中性"`
- `affected_assets`: 2~4个受影响标的数组，如 `["美元流动性","黄金","比特币"]`
- `is_breaking`: 布尔值
- `tag`: 只能是 `"宏观"` | `"美股"` | `"A股港股"` | `"日股"` | `"黄金"` | `"加密"`
- `source`: 保留输入中的英文来源
- `published_at`: 保留输入中的北京时间
只输出合法 JSON。"""


def http_get_bytes(url: str, timeout: int = 15) -> bytes:
    if requests is not None:
        resp = requests.get(url, headers=HEADERS, timeout=timeout)
        resp.raise_for_status()
        return resp.content
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def strip_html(raw: str | None) -> str:
    if not raw:
        return ""
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", raw, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def is_noise_entry(title: str, summary: str = "") -> bool:
    combined = f"{title} {summary}".lower()
    return any(kw in combined for kw in NOISE_KEYWORDS)


def classify_tag(text: str) -> str:
    lowered = text.lower()
    for tag, keywords in TAG_RULES:
        if any(kw in lowered for kw in keywords):
            return tag
    return "宏观"


def infer_affected_assets(text: str) -> list[str]:
    lowered = text.lower()
    matched: list[str] = []
    for asset, keywords in ASSET_RULES:
        if any(kw in lowered for kw in keywords):
            matched.append(asset)
        if len(matched) >= 3:
            break
    return matched or ["全球市场"]


def is_breaking_text(text: str) -> bool:
    lowered = text.lower()
    return any(kw in lowered for kw in BREAKING_KEYWORDS)


def parse_pub_date(raw: str | None) -> tuple[float, str]:
    now = datetime.now(BEIJING_TZ)
    if not raw:
        return now.timestamp(), now.strftime("%m-%d %H:%M")

    raw_str = raw.strip()
    try:
        dt = email.utils.parsedate_to_datetime(raw_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        dt_bj = dt.astimezone(BEIJING_TZ)
        return dt_bj.timestamp(), dt_bj.strftime("%m-%d %H:%M")
    except Exception:
        pass

    try:
        iso_str = raw_str.replace("Z", "+00:00")
        dt = datetime.fromisoformat(iso_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        dt_bj = dt.astimezone(BEIJING_TZ)
        return dt_bj.timestamp(), dt_bj.strftime("%m-%d %H:%M")
    except Exception:
        return now.timestamp(), now.strftime("%m-%d %H:%M")


def split_title_and_source(
    raw_title: str,
    raw_source: str | None,
    default_source: str,
) -> tuple[str, str]:
    clean = re.sub(r"\s+", " ", strip_html(raw_title)).strip()
    source = (raw_source or "").strip()
    if " - " in clean:
        parts = clean.rsplit(" - ", 1)
        if 2 <= len(parts[1]) <= 36:
            clean = parts[0].strip()
            if not source:
                source = parts[1].strip()
    return clean, source or default_source


def fetch_nyfed_rmp_items() -> list[dict[str, Any]]:
    """
    Scrape the NY Fed Treasury Securities Operational Details page for the latest
    monthly reinvestment & Reserve Management Purchases (RMP) operational plan.
    """
    html = http_get_bytes(NYFED_RMP_URL, timeout=15).decode("utf-8", errors="ignore")
    tables = re.findall(r"<table[^>]*>(.*?)</table>", html, flags=re.S | re.I)

    schedule_rows: list[tuple[str, str]] = []
    for table_html in tables:
        rows = re.findall(r"<tr[^>]*>(.*?)</tr>", table_html, flags=re.S | re.I)
        for row_html in rows:
            cells = re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", row_html, flags=re.S | re.I)
            if len(cells) < 2:
                continue
            period = strip_html(cells[0])
            plan = strip_html(cells[1])
            if re.search(r"\d{1,2}/\d{1,2}/\d{4}", period) and (
                "reinvestment" in plan.lower()
                or "reserve management" in plan.lower()
                or "desk plans" in plan.lower()
            ):
                schedule_rows.append((period, plan))
        if schedule_rows:
            break

    if not schedule_rows:
        return []

    latest_period, latest_plan = schedule_rows[0]
    prev_context = ""
    rmp_restarted = False
    if len(schedule_rows) >= 2:
        prev_period, prev_plan = schedule_rows[1]
        prev_context = f" Previous ({prev_period}): {prev_plan}"
        latest_has_rmp = (
            "reserve management purchases" in latest_plan.lower()
            and "no reserve management purchases" not in latest_plan.lower()
        )
        prev_no_rmp = "no reserve management purchases" in prev_plan.lower()
        rmp_restarted = latest_has_rmp and prev_no_rmp

    now = datetime.now(BEIJING_TZ)
    prefix = (
        "NY Fed Restarts RMP"
        if rmp_restarted
        else "NY Fed Monthly Treasury/RMP Plan"
    )
    # Keep exact dollar figures inside title so title-only AI input preserves liquidity amounts
    concise_plan = re.sub(r"\s+over the noted monthly period\.?", "", latest_plan, flags=re.I)
    title = f"{prefix} ({latest_period}): {concise_plan}"
    summary = f"Period {latest_period}: {latest_plan}{prev_context}"

    return [
        {
            "title": title[:220],
            "summary": summary[:420],
            "source": "Federal Reserve Bank of New York",
            "url": NYFED_RMP_URL,
            "published_at": now.strftime("%m-%d %H:%M"),
            "ts": now.timestamp(),
            "tag": "宏观",
            "is_breaking": True,
            "priority": True,
        }
    ]


def fetch_rss_items(url: str, default_source: str, max_items: int = 10) -> list[dict[str, Any]]:
    xml_bytes = http_get_bytes(url, timeout=15)
    root = ET.fromstring(xml_bytes)

    items: list[dict[str, Any]] = []
    nodes = root.findall(".//item")
    is_atom = False
    if not nodes:
        nodes = root.findall(".//{http://www.w3.org/2005/Atom}entry")
        is_atom = True

    for node in nodes[:max_items]:
        if is_atom:
            ns = "{http://www.w3.org/2005/Atom}"
            raw_title = node.findtext(f"{ns}title") or ""
            link_el = node.find(f"{ns}link")
            link = (link_el.attrib.get("href", "") if link_el is not None else "").strip()
            pub_date = node.findtext(f"{ns}updated") or node.findtext(f"{ns}published")
            raw_desc = node.findtext(f"{ns}summary") or node.findtext(f"{ns}content") or ""
            raw_source = None
        else:
            raw_title = node.findtext("title") or ""
            link = (node.findtext("link") or "").strip()
            pub_date = node.findtext("pubDate") or node.findtext("{http://purl.org/dc/elements/1.1/}date")
            raw_desc = node.findtext("description") or ""
            source_el = node.find("source")
            raw_source = source_el.text if source_el is not None else None

        title, source = split_title_and_source(raw_title, raw_source, default_source)
        if not title or len(title) < 8 or not link:
            continue

        summary = strip_html(raw_desc)
        if summary.lower().startswith(title.lower()[:40]):
            summary = summary[len(title) :].strip(" -|:")
        summary = summary[:200]

        if is_noise_entry(title, summary):
            continue

        ts, display_time = parse_pub_date(pub_date)
        combined_text = f"{title} {summary}"
        items.append(
            {
                "title": title,
                "summary": summary,
                "source": source,
                "url": link,
                "published_at": display_time,
                "ts": ts,
                "tag": classify_tag(combined_text),
                "is_breaking": is_breaking_text(combined_text),
                "priority": default_source == "Federal Reserve",
            }
        )
    return items


def collect_raw_items() -> list[dict[str, Any]]:
    raw_items: list[dict[str, Any]] = []
    seen_keys: set[str] = set()

    # 1. NY Fed Treasury / RMP operational plan (highest priority liquidity signal)
    try:
        nyfed_items = fetch_nyfed_rmp_items()
        print(f"Fetched {len(nyfed_items)} item(s) from NY Fed RMP page")
        for entry in nyfed_items:
            raw_items.append(entry)
            seen_keys.add(re.sub(r"[\W_]+", "", entry["title"].lower())[:36])
    except Exception as exc:
        print(f"Warning: failed to fetch NY Fed RMP page: {exc}")

    # 2. Primary English RSS feeds
    for feed_name, default_source, url, max_items in RSS_FEEDS:
        try:
            fetched = fetch_rss_items(url, default_source, max_items=max_items)
            print(f"Fetched {len(fetched)} items from {feed_name}")
            for entry in fetched:
                norm_key = re.sub(r"[\W_]+", "", entry["title"].lower())[:36]
                if not norm_key or norm_key in seen_keys:
                    continue
                seen_keys.add(norm_key)
                raw_items.append(entry)
        except Exception as exc:
            print(f"Warning: failed to fetch RSS feed {feed_name}: {exc}")

    raw_items.sort(
        key=lambda x: (
            1 if x.get("priority") else 0,
            x["ts"] + (3600 if x.get("is_breaking") else 0),
        ),
        reverse=True,
    )
    return raw_items


def _extract_json_block(text: str) -> Any:
    """Parse JSON while gracefully stripping ```json ... ``` markdown code fences."""
    cleaned = text.strip()
    fence_match = re.search(r"```(?:json)?\s*(.*?)\s*```", cleaned, flags=re.S | re.I)
    if fence_match:
        cleaned = fence_match.group(1).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"(\{.*\}|\[.*\])", cleaned, flags=re.S)
        if match:
            return json.loads(match.group(1))
        raise


def normalize_ai_item(
    item: dict[str, Any],
    id_to_raw: dict[int, dict[str, Any]],
) -> dict[str, Any] | None:
    title_zh = str(item.get("title_zh") or item.get("title") or "").strip()
    if not title_zh:
        return None

    # Resolve original URL & metadata via integer id (fallback to direct url if present)
    raw_ref: dict[str, Any] | None = None
    raw_id = item.get("id")
    if raw_id is not None:
        try:
            raw_ref = id_to_raw.get(int(raw_id))
        except (TypeError, ValueError):
            raw_ref = None

    url = str((raw_ref or {}).get("url") or item.get("url") or "").strip()
    if not url or not url.startswith(("http://", "https://")):
        return None

    summary_zh = str(item.get("summary_zh") or "").strip()
    ai_verdict = str(item.get("ai_verdict") or "").strip()

    impact = str(item.get("impact") or "中性").strip()
    if impact not in ALLOWED_IMPACTS:
        if "利好" in impact:
            impact = "偏利好"
        elif "利空" in impact:
            impact = "偏利空"
        else:
            impact = "中性"

    tag = str(item.get("tag") or (raw_ref or {}).get("tag") or "宏观").strip()
    if tag == "A股/港股":
        tag = "A股港股"
    if tag not in ALLOWED_TAGS:
        tag = "宏观"

    raw_assets = item.get("affected_assets")
    if isinstance(raw_assets, list):
        affected_assets = [str(a).strip() for a in raw_assets if str(a).strip()][:5]
    elif isinstance(raw_assets, str) and raw_assets.strip():
        affected_assets = [a.strip() for a in re.split(r"[,，、/]", raw_assets) if a.strip()][:5]
    else:
        affected_assets = ["全球市场"]

    source = str(item.get("source") or (raw_ref or {}).get("source") or "Global Markets").strip()
    published_at = str(item.get("published_at") or (raw_ref or {}).get("published_at") or "").strip()

    return {
        "title": title_zh,
        "title_zh": title_zh,
        "summary_zh": summary_zh,
        "ai_verdict": ai_verdict,
        "impact": impact,
        "affected_assets": affected_assets,
        "is_breaking": bool(item.get("is_breaking", False)),
        "tag": tag,
        "source": source,
        "published_at": published_at,
        "url": url,
    }


def _pack_candidates_within_budget(
    raw_items: list[dict[str, Any]],
    max_items: int = MAX_AI_CANDIDATES,
    max_chars: int = MAX_USER_INPUT_CHARS,
) -> tuple[dict[int, dict[str, Any]], str]:
    """
    Pack at most 25 raw items containing ONLY id + title + source + published_at
    so total prompt size stays comfortably under 3000 tokens (avoiding HTTP 413).
    """
    id_to_raw: dict[int, dict[str, Any]] = {}
    packed_list: list[dict[str, Any]] = []
    running_chars = 2  # []

    for idx, item in enumerate(raw_items[:max_items], start=1):
        title_cap = 220 if item.get("priority") else 140
        compact = {
            "id": idx,
            "title": item["title"][:title_cap],
            "source": item["source"][:40],
            "published_at": item["published_at"],
        }
        serialized = json.dumps(compact, ensure_ascii=False, separators=(",", ":"))
        if packed_list and running_chars + len(serialized) + 1 > max_chars:
            break
        packed_list.append(compact)
        id_to_raw[idx] = item
        running_chars += len(serialized) + 1

    return id_to_raw, json.dumps(packed_list, ensure_ascii=False, separators=(",", ":"))


def _call_llm_once(
    endpoint: str,
    api_key: str,
    model_name: str,
    user_prompt: str,
) -> tuple[int, str]:
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model_name,
        "temperature": 0.2,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": AI_SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
    }
    resp = requests.post(
        endpoint,
        headers=headers,
        json=payload,
        timeout=60,
    )
    return resp.status_code, resp.text


def analyze_with_llm(
    raw_items: list[dict[str, Any]],
    api_key: str,
) -> list[dict[str, Any]] | None:
    if not api_key or requests is None or not raw_items:
        return None

    id_to_raw, compact_json = _pack_candidates_within_budget(raw_items)
    if not id_to_raw:
        return None

    endpoint = os.environ.get("LLM_BASE_URL", "").strip() or DEFAULT_LLM_BASE_URL
    primary_model = os.environ.get("LLM_MODEL", "").strip() or DEFAULT_LLM_MODEL
    user_prompt = (
        "以下是最新的英文一手宏观与财经新闻列表（仅含 id、title、source、published_at），"
        "请精选 Top 8~12 条核心情报并输出结构化 JSON（必须包含 items 数组）：\n"
        + compact_json
    )

    est_tokens = int((len(AI_SYSTEM_PROMPT) + len(user_prompt)) / 3.2)
    models_to_try = [primary_model]
    if "groq.com" in endpoint:
        for fm in GROQ_FALLBACK_MODELS:
            if fm not in models_to_try:
                models_to_try.append(fm)

    for attempt_idx, model_name in enumerate(models_to_try):
        print(
            f"Calling LLM ({model_name} @ {endpoint}) with {len(id_to_raw)} items "
            f"({len(user_prompt)} chars, ~{est_tokens} est tokens)..."
        )
        try:
            status_code, raw_body = _call_llm_once(
                endpoint, api_key, model_name, user_prompt
            )
            if status_code in (400, 404, 429, 503) and attempt_idx + 1 < len(models_to_try):
                print(
                    f"WARN: LLM HTTP {status_code} on {model_name} ({raw_body[:200]}); "
                    f"retrying with fallback model {models_to_try[attempt_idx + 1]}..."
                )
                continue
            if status_code != 200:
                print(
                    f"ERROR: LLM HTTP {status_code} ({model_name}) | "
                    f"body={raw_body[:500]}"
                )
                return None

            data = json.loads(raw_body)
            choices = data.get("choices") or []
            if not choices:
                print(f"ERROR: LLM returned empty choices | body={raw_body[:500]}")
                return None

            text_out = str(choices[0].get("message", {}).get("content") or "").strip()
            if not text_out:
                print(f"ERROR: LLM returned empty message content | body={raw_body[:500]}")
                return None

            parsed = _extract_json_block(text_out)
            raw_list = parsed.get("items") if isinstance(parsed, dict) else parsed
            if not isinstance(raw_list, list):
                print(f"ERROR: LLM JSON missing items list | content={text_out[:500]}")
                return None

            normalized: list[dict[str, Any]] = []
            for entry in raw_list:
                if not isinstance(entry, dict):
                    continue
                norm = normalize_ai_item(entry, id_to_raw)
                if norm is not None:
                    normalized.append(norm)

            if normalized:
                print(
                    f"LLM ({model_name}) distilled {len(id_to_raw)} items "
                    f"-> {len(normalized)} core intel items"
                )
                return normalized[:12]

            print(f"ERROR: LLM returned 0 valid items after normalization | content={text_out[:500]}")
            return None
        except requests.exceptions.RequestException as exc:
            resp_obj = getattr(exc, "response", None)
            if resp_obj is not None:
                print(
                    f"ERROR: LLM request exception HTTP {resp_obj.status_code} | "
                    f"body={resp_obj.text[:500]}"
                )
            else:
                print(f"ERROR: LLM request exception: {exc}")
            return None
        except Exception as exc:
            print(f"ERROR: LLM processing failed: {exc}")
            return None

    return None


def build_fallback_items(raw_items: list[dict[str, Any]], limit: int = 15) -> list[dict[str, Any]]:
    fallback: list[dict[str, Any]] = []
    for entry in raw_items[:limit]:
        combined = f"{entry['title']} {entry.get('summary', '')}"
        fallback.append(
            {
                "title": entry["title"],
                "title_zh": entry["title"],
                "summary_zh": entry.get("summary") or "未启用 AI 解读，当前展示英文一手原始快讯。",
                "ai_verdict": "",
                "impact": "中性",
                "affected_assets": infer_affected_assets(combined),
                "is_breaking": bool(entry.get("is_breaking", False)),
                "tag": entry.get("tag") if entry.get("tag") in ALLOWED_TAGS else "宏观",
                "source": entry["source"],
                "published_at": entry["published_at"],
                "url": entry["url"],
            }
        )
    return fallback


def build_news_payload(limit: int = 12) -> dict[str, Any]:
    raw_items = collect_raw_items()
    api_key = os.environ.get("LLM_API_KEY", "").strip()

    ai_items: list[dict[str, Any]] | None = None
    if api_key:
        print(f"LLM_API_KEY detected (len={len(api_key)}); invoking OpenAI-compatible LLM...")
        ai_items = analyze_with_llm(raw_items, api_key)
    else:
        print("Info: LLM_API_KEY not set; gracefully degrading to raw English primary feed.")

    if ai_items:
        final_items = ai_items[:limit]
        ai_enabled = True
    else:
        final_items = build_fallback_items(raw_items, limit=max(limit, 15))
        ai_enabled = False

    updated_at = datetime.now(BEIJING_TZ).strftime("%Y-%m-%d %H:%M:%S")
    return {
        "engine": "v3.1-groq-llm",
        "ai_enabled": ai_enabled,
        "updated_at": updated_at,
        "raw_count": len(raw_items),
        "count": len(final_items),
        "items": final_items,
    }


def main() -> None:
    access_key = os.environ.get("APP_ACCESS_KEY", "").strip()
    payload = build_news_payload(limit=12)
    encrypted = write_payload_envelope(NEWS_OUTPUT_PATH, payload, access_key)
    mode = "encrypted (AES-256-GCM)" if encrypted else "plain envelope"
    ai_tag = "AI-curated" if payload["ai_enabled"] else "raw-fallback"
    print(
        f"Successfully wrote {NEWS_OUTPUT_PATH} [{mode} | {ai_tag}] "
        f"({payload['count']} items from {payload['raw_count']} raw)"
    )


if __name__ == "__main__":
    main()
