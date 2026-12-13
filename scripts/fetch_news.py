#!/usr/bin/env python3
"""
Breaking Financial News Fetcher for MacroBubble v3.0
Pulls Chinese financial & macro RSS feeds, classifies and deduplicates headlines,
and writes docs/news_data.enc (encrypted when APP_ACCESS_KEY is set).
"""

from __future__ import annotations

import email.utils
import os
import re
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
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

RSS_FEEDS = [
    (
        "macro",
        "https://news.google.com/rss/search?q=%E7%BE%8E%E8%81%94%E5%82%A8+OR+%E9%BB%84%E9%87%91+OR+%E6%AF%94%E7%89%B9%E5%B8%81&hl=zh-CN&gl=CN&ceid=CN:zh-Hans",
    ),
    (
        "equities",
        "https://news.google.com/rss/search?q=%E7%BE%8E%E8%82%A1+OR+%E6%81%92%E7%94%9F%E7%A7%91%E6%8A%80+OR+%E6%B2%AA%E6%B7%B1300+OR+%E6%97%A5%E7%BB%8F&hl=zh-CN&gl=CN&ceid=CN:zh-Hans",
    ),
    (
        "business",
        "https://news.google.com/rss/headlines/section/topic/BUSINESS?hl=zh-CN&gl=CN&ceid=CN:zh-Hans",
    ),
]

BREAKING_KEYWORDS = [
    "突发",
    "急跌",
    "暴跌",
    "暴涨",
    "飙升",
    "闪崩",
    "重挫",
    "大跌",
    "大涨",
    "美联储",
    "加息",
    "降息",
    "CPI",
    "非农",
    "央行",
    "关税",
    "制裁",
    "战争",
    "熔断",
    "历史新高",
    "新高",
]

TAG_RULES = [
    ("宏观", ["美联储", "央行", "加息", "降息", "利率", "美债", "美元", "通胀", "CPI", "非农", "GDP", "鲍威尔", "流动性", "关税"]),
    ("美股", ["美股", "标普", "纳指", "道指", "英伟达", "苹果", "微软", "特斯拉", "华尔街"]),
    ("A股/港股", ["A股", "沪深", "上证", "创业板", "港股", "恒生", "恒指", "中概", "中国经济"]),
    ("日股", ["日经", "日本央行", "日元", "日股"]),
    ("黄金", ["黄金", "金价", "贵金属", "白银", "原油"]),
    ("加密", ["比特币", "BTC", "以太坊", "加密", "币圈", "加密货币"]),
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; Google-Agent; +https://developers.google.com/crawling/docs/crawlers-fetchers/google-agent)"
}


def classify_tag(title: str) -> str:
    for tag, keywords in TAG_RULES:
        if any(kw.lower() in title.lower() for kw in keywords):
            return tag
    return "财经"


def is_breaking_title(title: str) -> bool:
    return any(kw.lower() in title.lower() for kw in BREAKING_KEYWORDS)


def parse_pub_date(raw: str | None) -> tuple[float, str]:
    if not raw:
        now = datetime.now(BEIJING_TZ)
        return now.timestamp(), now.strftime("%m-%d %H:%M")
    try:
        dt = email.utils.parsedate_to_datetime(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        dt_bj = dt.astimezone(BEIJING_TZ)
        return dt_bj.timestamp(), dt_bj.strftime("%m-%d %H:%M")
    except Exception:
        now = datetime.now(BEIJING_TZ)
        return now.timestamp(), now.strftime("%m-%d %H:%M")


def split_title_and_source(raw_title: str, raw_source: str | None) -> tuple[str, str]:
    clean = re.sub(r"\s+", " ", raw_title or "").strip()
    source = (raw_source or "").strip()
    if " - " in clean:
        parts = clean.rsplit(" - ", 1)
        if len(parts[1]) <= 24:
            clean = parts[0].strip()
            if not source:
                source = parts[1].strip()
    return clean, source or "财经快讯"


def fetch_rss_items(url: str) -> list[dict[str, Any]]:
    if requests is not None:
        resp = requests.get(url, headers=HEADERS, timeout=15)
        resp.raise_for_status()
        xml_bytes = resp.content
    else:
        req = urllib.request.Request(url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=15) as resp:
            xml_bytes = resp.read()

    root = ET.fromstring(xml_bytes)
    items: list[dict[str, Any]] = []
    for item in root.findall(".//item")[:25]:
        raw_title = item.findtext("title") or ""
        link = (item.findtext("link") or "").strip()
        pub_date = item.findtext("pubDate")
        source_el = item.find("source")
        raw_source = source_el.text if source_el is not None else None

        title, source = split_title_and_source(raw_title, raw_source)
        if not title or len(title) < 6:
            continue

        ts, display_time = parse_pub_date(pub_date)
        items.append(
            {
                "title": title,
                "source": source,
                "url": link,
                "published_at": display_time,
                "ts": ts,
                "tag": classify_tag(title),
                "is_breaking": is_breaking_title(title),
            }
        )
    return items


def build_news_payload(limit: int = 30) -> dict[str, Any]:
    all_items: list[dict[str, Any]] = []
    seen_titles: set[str] = set()

    for feed_name, url in RSS_FEEDS:
        try:
            fetched = fetch_rss_items(url)
            print(f"Fetched {len(fetched)} news items from {feed_name}")
            for entry in fetched:
                norm_key = re.sub(r"[\W_]+", "", entry["title"])[:24]
                if norm_key in seen_titles:
                    continue
                seen_titles.add(norm_key)
                all_items.append(entry)
        except Exception as exc:
            print(f"Warning: failed to fetch RSS feed {feed_name}: {exc}")

    all_items.sort(key=lambda x: (x["ts"] + (3600 if x["is_breaking"] else 0)), reverse=True)
    trimmed = all_items[:limit]
    for entry in trimmed:
        entry.pop("ts", None)

    updated_at = datetime.now(BEIJING_TZ).strftime("%Y-%m-%d %H:%M:%S")
    return {
        "updated_at": updated_at,
        "count": len(trimmed),
        "items": trimmed,
    }


def main() -> None:
    access_key = os.environ.get("APP_ACCESS_KEY", "").strip()
    payload = build_news_payload(limit=30)
    encrypted = write_payload_envelope(NEWS_OUTPUT_PATH, payload, access_key)
    mode = "encrypted (AES-256-GCM)" if encrypted else "plain envelope"
    print(f"Successfully wrote {NEWS_OUTPUT_PATH} [{mode}] ({payload['count']} items)")


if __name__ == "__main__":
    main()
