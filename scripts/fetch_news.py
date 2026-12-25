#!/usr/bin/env python3
"""
Breaking Financial News Intelligence Engine for marcobubble v3.2
Pulls English primary macro/central-bank/market sources together with their
article text (RSS full text or best-effort page fetch), then runs a two-stage
OpenAI-compatible LLM pipeline (Groq by default):
  1. select  - pick the handful of stories that actually move markets
  2. explain - for each pick, pull the hard numbers out of the source text and
               write a plain-language "what happened -> why -> so what" breakdown
Numbers reported by the model are verified against the source text before they
are published, and finished analyses are reused across runs via the previous
docs/news_data.enc (AES-256-GCM when APP_ACCESS_KEY is set).
"""

from __future__ import annotations

import email.utils
import hashlib
import json
import os
import re
import time
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from html import unescape
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

try:
    import requests
except ImportError:
    requests = None

from crypto_utils import read_payload_envelope, write_payload_envelope

ROOT_DIR = Path(__file__).resolve().parent.parent
NEWS_OUTPUT_PATH = ROOT_DIR / "docs" / "news_data.enc"
BEIJING_TZ = timezone(timedelta(hours=8))

ENGINE_VERSION = "v4.10-regional-consistency"
DEFAULT_LLM_BASE_URL = "https://api.groq.com/openai/v1/chat/completions"
DEFAULT_LLM_MODEL = "openai/gpt-oss-120b"
GROQ_FALLBACK_MODELS = [
    "openai/gpt-oss-120b",
    "qwen/qwen3.8-27b",
    "openai/gpt-oss-20b",
]

# Groq free tier allows 8K tokens/minute per model (prompt + max_completion_tokens),
# so every request below is sized to stay under that with headroom.
MAX_AI_CANDIDATES = 30
MAX_PICKS = 8
TIER2_MAX_HEADLINES = 30
HEADLINE_MAX_TOKENS = 1_400
SELECT_BACKUP_PICKS = 4
SELECT_TOTAL_PICKS = MAX_PICKS + SELECT_BACKUP_PICKS
SELECT_INPUT_CHARS = 9_500
SELECT_MAX_TOKENS = 1_500
EXPLAIN_BATCH_SIZE = 4
EXPLAIN_TEXT_CHARS = 1_100
EXPLAIN_MAX_TOKENS = 3_500
MAX_RATE_LIMIT_WAIT_SECONDS = 75

# Daily token budget (Groq free tier is 200K tokens/day per model; fallback models
# add headroom, but we budget conservatively against one). When today's cumulative
# usage passes the cap, fresh analyses per run are truncated and the backup loop
# is disabled so tomorrow's quota is never spent today.
# Groq free tier is 200K tokens/day per model and the chain has three models
# (~600K total). The cap is a runaway-loop guard, not a hard ceiling: calibration
# against the metered llm_usage in the payload is expected.
LLM_DAILY_TOKEN_SOFT_CAP = int(os.environ.get("LLM_DAILY_TOKEN_CAP", "400000"))
OVER_CAP_MAX_FRESH_EXPLAINS = 2

# Accumulates actual billed tokens across LLM calls within one process run.
LLM_TOKEN_USAGE = {"prompt": 0, "completion": 0}

MAX_BODY_CHARS = 6_000
MIN_BODY_CHARS = 300

NYFED_RMP_URL = (
    "https://www.newyorkfed.org/markets/domestic-market-operations/"
    "monetary-policy-implementation/treasury-securities/"
    "treasury-securities-operational-details"
)
NYFED_MAX_AGE_HOURS = 120

# (feed name, default source, url, max items, max age in hours, candidate cap)
RSS_FEEDS: list[tuple[str, str, str, int, int, int]] = [
    # --- Tier 0: Major Central Banks (primary official full text, zero paywall) ---
    (
        "fed_press",
        "Federal Reserve",
        "https://www.federalreserve.gov/feeds/press_all.xml",
        10,
        120,
        4,
    ),
    (
        "ecb_press",
        "ECB",
        "https://www.ecb.europa.eu/rss/press.html",
        8,
        96,
        3,
    ),
    (
        "boj_en",
        "Bank of Japan",
        "https://www.boj.or.jp/en/rss/whatsnew.xml",
        8,
        96,
        3,
    ),
    (
        "boe_news",
        "Bank of England",
        "https://www.bankofengland.co.uk/rss/news",
        6,
        96,
        2,
    ),
    (
        "bis_fsi_publs",
        "BIS",
        "https://www.bis.org/doclist/bis_fsi_publs.rss",
        6,
        168,
        2,
    ),
    (
        "bis_cbspeeches",
        "BIS",
        "https://www.bis.org/doclist/cbspeeches.rss",
        8,
        120,
        2,
    ),
    (
        "nyfed_lse",
        "NY Fed",
        "https://libertystreeteconomics.newyorkfed.org/feed/",
        6,
        168,
        2,
    ),
    (
        "stlouisfed_blog",
        "St. Louis Fed",
        "https://fredblog.stlouisfed.org/feed/",
        6,
        168,
        2,
    ),
    (
        "maritime_exec",
        "Maritime Executive",
        "https://maritime-executive.com/articles.rss",
        10,
        48,
        3,
    ),
    (
        "splash247",
        "Splash 24/7",
        "https://splash247.com/feed/",
        8,
        48,
        2,
    ),
    (
        "oaktree_memo",
        "Oaktree Memo",
        "https://rss.art19.com/the-memo-by-howard-marks",
        4,
        336,
        1,
    ),
    (
        "jpm_making_sense",
        "J.P. Morgan",
        "https://feed.podbean.com/marketmatters/feed.xml",
        5,
        168,
        2,
    ),
    (
        "vanguard_perspectives",
        "Vanguard",
        "https://rss.vanguard.com/video/perspective.xml",
        5,
        168,
        1,
    ),
    # --- Tier 1: Global Authoritative Financial Media (WSJ / Bloomberg / FT / Reuters) ---
    (
        "wsj_markets",
        "WSJ",
        "https://feeds.content.dowjones.io/public/rss/RSSMarketsMain",
        10,
        36,
        4,
    ),
    (
        "wsj_economy",
        "WSJ",
        "https://feeds.content.dowjones.io/public/rss/socialeconomyfeed",
        8,
        48,
        3,
    ),
    (
        "bloomberg_markets",
        "Bloomberg",
        "https://feeds.bloomberg.com/markets/news.rss",
        10,
        36,
        4,
    ),
    (
        "bloomberg_econ",
        "Bloomberg",
        "https://feeds.bloomberg.com/economics/news.rss",
        8,
        48,
        3,
    ),
    (
        "ft_markets",
        "Financial Times",
        "https://www.ft.com/markets?format=rss",
        10,
        36,
        3,
    ),
    (
        "reuters_gnews",
        "Reuters",
        (
            "https://news.google.com/rss/search?"
            "q=site:reuters.com+(markets+OR+Fed+OR+inflation+OR+economy+OR+China+OR+Japan)+when:2d"
            "&hl=en-US&gl=US&ceid=US:en"
        ),
        10,
        36,
        4,
    ),
    # --- Tier 1.5: Open Full-Text Market & Macro Wires (high fact-grounding rate) ---
    (
        "cnbc_economy",
        "CNBC",
        "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=20910258",
        12,
        48,
        4,
    ),
    (
        "cnbc_finance",
        "CNBC",
        "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=10000664",
        12,
        48,
        3,
    ),
    (
        "investinglive",
        "investingLive",
        "https://investinglive.com/feed/",
        20,
        36,
        6,
    ),
    (
        "fxstreet",
        "FXStreet",
        "https://www.fxstreet.com/rss/news",
        12,
        24,
        3,
    ),
    (
        "mw_bulletins",
        "MarketWatch",
        "https://feeds.content.dowjones.io/public/rss/mw_bulletins",
        8,
        36,
        2,
    ),
    # --- Regional & Cross-Asset Specialists (China / Energy / Crypto) ---
    (
        "scmp_china_economy",
        "SCMP",
        "https://www.scmp.com/rss/318421/feed",
        10,
        36,
        3,
    ),
    (
        "oilprice",
        "OilPrice",
        "https://oilprice.com/rss/main",
        8,
        48,
        2,
    ),
    (
        "cointelegraph",
        "Cointelegraph",
        "https://cointelegraph.com/rss",
        10,
        24,
        2,
    ),
    (
        "gnews_macro_fed_gold_btc",
        "Google News Macro",
        (
            "https://news.google.com/rss/search?"
            "q=(%22Federal+Reserve%22+OR+FOMC+OR+%22Treasury+yields%22+OR+"
            "%22reserve+management+purchases%22+OR+%22gold+price%22+OR+bitcoin)+when:2d"
            "&hl=en-US&gl=US&ceid=US:en"
        ),
        10,
        36,
        2,
    ),
    # --- Geopolitical Shocks, Maritime/Energy Disruption & Wall Street Desk Calls ---
    (
        "wsj_world",
        "WSJ World",
        "https://feeds.content.dowjones.io/public/rss/RSSWorldNews",
        10,
        36,
        3,
    ),
    (
        "aljazeera",
        "Al Jazeera",
        "https://www.aljazeera.com/xml/rss/all.xml",
        10,
        24,
        3,
    ),
    (
        "gcaptain",
        "gCaptain",
        "https://gcaptain.com/feed/",
        8,
        48,
        2,
    ),
    (
        "gnews_geopolitics_energy",
        "Geopolitics Wire",
        (
            "https://news.google.com/rss/search?"
            "q=(%22Strait+of+Hormuz%22+OR+%22Persian+Gulf%22+OR+%22Red+Sea%22+OR+tanker+OR+"
            "pipeline+OR+refinery+OR+%22Black+Sea%22+OR+Crimea+OR+%22drone+strike%22+OR+%22missile+strike%22)+"
            "AND+(attack+OR+strike+OR+explosion+OR+oil+OR+shipping)+when:2d"
            "&hl=en-US&gl=US&ceid=US:en"
        ),
        10,
        36,
        4,
    ),
    (
        "gnews_wallstreet_banks",
        "Wall Street Desk",
        (
            "https://news.google.com/rss/search?"
            "q=(%22JPMorgan%22+OR+%22Goldman+Sachs%22+OR+%22Morgan+Stanley%22+OR+"
            "%22Bank+of+America%22+OR+%22Citigroup%22+OR+%22BlackRock%22)+"
            "AND+(Fed+OR+oil+OR+recession+OR+yields+OR+equities+OR+target+OR+forecast)+when:2d"
            "&hl=en-US&gl=US&ceid=US:en"
        ),
        10,
        36,
        4,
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
        36,
        2,
    ),
]

# Pages that only return a paywall / JS shell: fetching them wastes a request
NO_ARTICLE_FETCH_HOSTS = (
    "news.google.com",
    "ft.com",
    "wsj.com",
    "marketwatch.com",
    "bloomberg.com",
)

ALLOWED_IMPACTS = {"偏利好", "偏利空", "中性"}
ALLOWED_TAGS = {"宏观", "美股", "A股港股", "日股", "黄金", "加密"}
ALLOWED_ASSETS = [
    "美股", "A股", "港股", "日股", "澳股", "欧股", "印度股市",
    "黄金", "比特币", "美元", "日元", "澳元", "欧元", "英镑", "印度卢比",
    "美债", "原油",
]
ASSET_ALIASES = {
    "加密": "比特币",
    "加密货币": "比特币",
    "btc": "比特币",
    "bitcoin": "比特币",
    "中概": "港股",
    "中概股": "港股",
    "中概/港股": "港股",
    "a股港股": "A股",
    "a股/港股": "A股",
    "日股/日元": "日股",
    "日本股市": "日股",
    "日经": "日股",
    "澳币": "澳元",
    "aud": "澳元",
    "澳大利亚元": "澳元",
    "jpy": "日元",
    "yen": "日元",
    "rupee": "印度卢比",
    "inr": "印度卢比",
    "澳洲股市": "澳股",
    "澳大利亚股市": "澳股",
    "印度股票": "印度股市",
    "卢比": "印度卢比",
    "美元流动性": "美元",
    "美元指数": "美元",
    "美国国债": "美债",
    "国债": "美债",
    "oil": "原油",
    "crude oil": "原油",
    "brent": "原油",
    "wti": "原油",
    "石油": "原油",
    "油价": "原油",
    "纳指": "美股",
    "标普500": "美股",
}
TAG_PRIMARY_ASSET = {
    "美股": "美股",
    "日股": "日股",
    "黄金": "黄金",
    "加密": "比特币",
}
ASSET_TEXT_ALIASES = {
    "美股": ("美股", "股市", "股票", "纳指", "标普"),
    "A股": ("a股", "内地股市"),
    "港股": ("港股", "香港股市", "恒生"),
    "日股": ("日股", "日本股市", "日经"),
    "澳股": ("澳股", "澳洲股市", "澳大利亚股市"),
    "欧股": ("欧股", "欧洲股市"),
    "印度股市": ("印度股市", "印度股票"),
    "黄金": ("黄金", "金价"),
    "比特币": ("比特币", "加密", "btc"),
    "美元": ("美元", "美金"),
    "日元": ("日元",),
    "澳元": ("澳元", "澳币"),
    "欧元": ("欧元",),
    "英镑": ("英镑",),
    "印度卢比": ("印度卢比", "卢比"),
    "美债": ("美债", "美国国债", "国债", "债券"),
    "原油": ("原油", "油价", "石油"),
}
POSITIVE_IMPACT_PHRASES = ("更有吸引力", "更有利", "更划算", "走强", "受益", "上涨", "走高", "上扬", "支撑", "机会赚钱", "利好")
NEGATIVE_IMPACT_PHRASES = ("下跌", "走低", "走弱", "受压", "承压", "压力", "贬值", "受挫", "亏损", "利空", "流出")
_CLAUSE_SPLIT_RE = re.compile(r"(?<!\d),(?!\d)|[，;；。!！?？\n]")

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
    "college fed challenge",
    "dollar thresholds",
    "option expiries",
    "prop firm",
    "what are the main events",
    "market news wrap",
    "market news:",
    "market outlook for the week",
    "what happened in crypto today",
    "pboc is expected to set",
    "usd/cny reference rate",
    "technical analysis",
    "(nasdaq:",
    "(nyse:",
    "index futures",
    "release economic projections",
]
NOISE_URL_PARTS = ["/education/", "/orders/", "/technical-analysis/", "/sponsored"]

# Trading-desk reanalysis is not useful to the app's non-finance readers: it
# revolves around entries, support/resistance and price targets rather than events.
TRADING_ANALYSIS_TITLE_KEYWORDS = [
    "what's next",
    "what’s next",
    "recovery stalls",
    "comes under pressure",
    "rebounds after",
    "price prediction",
    "price target",
    "support and resistance",
    "reverse the downtrend",
]
TRADING_ANALYSIS_BODY_MARKERS = [
    "on the daily chart",
    "daily chart",
    "4 hour chart",
    "1 hour chart",
    "support zone",
    "resistance next",
    "defined risk",
    "trendline",
    "average daily range",
    "position for a rally",
    "pile in for a drop",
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
    "strait of hormuz",
    "persian gulf",
    "red sea",
    "black sea",
    "crimea",
    "tanker",
    "pipeline",
    "refinery",
    "blockade",
    "missile",
    "drone strike",
    "explosion",
    "opec",
    "brent",
    "wti",
    "jpmorgan",
    "goldman sachs",
    "morgan stanley",
    "bank of america",
    "blackrock",
]

# Central-bank releases that should outrank ordinary headlines of the same age
PRIORITY_KEYWORDS = [
    "fomc",
    "federal funds",
    "monetary policy",
    "economic projections",
    "balance sheet",
    "reserve management",
    "discount rate",
]

TAG_RULES: list[tuple[str, list[str]]] = [
    (
        "加密",
        ["bitcoin", "btc", "crypto", "ethereum", "eth", "stablecoin", "coinbase", "etf"],
    ),
    (
        "黄金",
        ["gold", "bullion", "silver", "precious metal"],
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
        ["s&p 500", "nasdaq", "dow jones", "wall street", "nvidia", "apple", "microsoft", "tesla", "u.s. stocks", "us stocks", "american stocks"],
    ),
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
]

ASSET_RULES: list[tuple[str, list[str]]] = [
    ("澳元", ["australian dollar", "aussie", "aud/usd", "澳元", "澳币"]),
    ("澳股", ["australian shares", "australian stocks", "asx 200", "澳股", "澳洲股市", "澳大利亚股市"]),
    ("日元", ["yen", "usd/jpy", "jpy", "日元"]),
    ("日股", ["nikkei", "topix", "japanese stocks", "japanese shares", "japan stocks", "日股", "日本股市", "日经"]),
    ("印度卢比", ["rupee", "印度卢比", "卢比"]),
    ("印度股市", ["sensex", "nifty", "indian stocks", "indian shares", "印度股市", "印度股票"]),
    ("欧元", ["euro", "eur/usd", "ecb", "european central bank", "欧元"]),
    ("欧股", ["european stocks", "european shares", "stoxx", "欧股", "欧洲股市"]),
    ("英镑", ["sterling", "pound", "gbp/usd", "bank of england", "英镑"]),
    ("美元", ["fed", "fomc", "rmp", "reserve management", "liquidity", "repo", "balance sheet", "dollar", "dxy", "greenback", "美元", "美金"]),
    ("美债", ["treasury", "bond", "yield", "10-year", "2-year", "美债", "美国国债"]),
    ("原油", ["crude oil", "oil price", "brent", "wti", "opec", "oil", "原油", "油价", "石油"]),
    ("美股", ["s&p 500", "nasdaq", "dow jones", "wall street", "u.s. stocks", "us stocks", "american stocks", "nvidia", "美股", "纳指", "标普"]),
    ("港股", ["hang seng", "hong kong stocks", "hong kong shares", "港股", "香港股市", "恒生"]),
    ("A股", ["china stocks", "chinese stocks", "china shares", "chinese shares", "csi 300", "a股", "内地股市"]),
    ("黄金", ["gold", "bullion", "precious metal", "黄金", "金价"]),
    ("比特币", ["bitcoin", "btc", "crypto", "ethereum", "比特币", "加密"]),
]
REGIONAL_ASSET_GROUPS = {
    "A股": {"A股", "港股"},
    "港股": {"A股", "港股"},
    "澳元": {"澳元", "澳股"},
    "澳股": {"澳元", "澳股"},
    "日元": {"日元", "日股"},
    "日股": {"日元", "日股"},
    "印度卢比": {"印度卢比", "印度股市"},
    "印度股市": {"印度卢比", "印度股市"},
    "欧元": {"欧元", "欧股"},
    "欧股": {"欧元", "欧股"},
    "英镑": {"英镑"},
}
REGIONAL_DEFAULTS: list[tuple[str, list[str]]] = [
    (r"\bhong kong\b|\bhang seng\b", ["港股", "A股"]),
    (r"\bchina\b|\bchinese\b|\bmainland china\b|\bpboc\b", ["A股", "港股"]),
    (r"\baustralia\b|\baustralian\b|\brba\b|reserve bank of australia", ["澳元", "澳股"]),
    (r"\bjapan\b|\bjapanese\b|\bboj\b|bank of japan", ["日股", "日元"]),
    (r"\bindia\b|\bindian\b|\brbi\b|reserve bank of india", ["印度股市", "印度卢比"]),
    (r"\beurozone\b|\becb\b|european central bank", ["欧元", "欧股"]),
    (r"\bbritain\b|\buk\b|bank of england|\bboe\b", ["英镑"]),
]

# newyorkfed.org and CNBC reject non-browser agents with HTTP 403, so try a browser UA first
USER_AGENTS = [
    (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    (
        "Mozilla/5.0 (compatible; Google-Agent; "
        "+https://developers.google.com/crawling/docs/crawlers-fetchers/google-agent)"
    ),
]
HEADERS = {
    "User-Agent": USER_AGENTS[0],
    "Accept": "application/rss+xml, application/xml, text/xml, text/html;q=0.9, */*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

SELECT_SYSTEM_PROMPT = """你是财经新闻主编，读者是完全不懂金融的普通投资者。
你会收到最多 30 条英文财经新闻候选，每条含 id、title、src（来源）、time（北京时间）、has_text（是否拿到了正文）、hint（正文开头）。
任务：挑出对普通人的钱（美股、A股/港股、日股、黄金、比特币、美元、原油与利率）影响最大的 12 条，按重要性从高到低排序；前 8 条是主简报，后 4 条是备用替补。
规则：
1. 优先选：央行利率决议与官员表态、美联储买债/缩表、通胀/就业/GDP 等重磅数据、影响原油/航运/避险的突发地缘冲突与基础设施/油轮袭击（如波斯湾/红海/黑海/海峡封锁）、顶级投行机构（摩根大通、高盛、摩根士丹利、美银、贝莱德等）带明确数字或预测调整的市场快评、以及股指与大宗商品期货（WTI/布伦特原油、天然气、铜、黄金）剧烈波动。
2. priority=true 的央行一手原文（尤其 FOMC 决议、NY Fed RMP / reserve management purchases）默认必选，除非与另一选条完全重复；has_text=false 不代表正文不可得，正文会在解读阶段补抓。
3. 必须剔除：个人理财问答、单个公司八卦、监管个案处罚、纯观点评论、没有新信息的日程预告、例行市场展望/每日中间价/行情汇总、围绕支撑阻力位和价格目标的技术分析/交易复盘、与金融无关的内容。
4. 同一件事只留一条，优先留 has_text 为 true、has_numbers 为 true、数字更具体的那条。
5. 尽量选满 12 条：重要性稍低但数字具体、确实会影响资产价格的新闻，可以排在后 4 条作为替补。
6. 轮换规则：若提供了「上期简报已覆盖的故事」，它们已在简报中。仍然属于当今最重要且仍在发展的故事可以保留；重要性相当时优先选未覆盖的新故事；已被市场消化、没有新进展的应替换掉。目标是在前 8 条里尽量装入新信息，但不得为了求新牺牲重要性。
严格返回 JSON 对象：{"picks":[{"id":整数,"tag":"宏观"|"美股"|"A股港股"|"日股"|"黄金"|"加密","is_breaking":布尔}]}
is_breaking 只给 24 小时内的重大突发（央行决议、重磅数据公布、市场剧烈波动）。只输出合法 JSON。"""

EXPLAIN_SYSTEM_PROMPT = """你是给「完全不懂金融的普通人」讲新闻的财经编辑。读者看不懂术语，只关心四件事：发生了什么、具体数字是多少、为什么重要、对自己的钱意味着什么。

你会收到几条英文财经新闻，每条含 id、title、source、text（原文摘录，可能为空）。逐条解读，严格返回 JSON 对象 {"items":[...]}，每条包含：
- id：整数，对应输入 id
- title_zh：中文标题，≤20字，大白话，一眼看懂；原文有关键数字就写进标题
- what：一句话说清发生了什么，≤45字，必须带上原文里的具体数字、主体、时间
- facts：原文里的 2~4 个硬数据，每项 {"label":"指标名，≤10字","value":"数值+单位，≤14字"}
- logic：2~3 步因果链的字符串数组，每步 ≤28字，按「原因 → 传导 → 结果」写，把上面的数字用进去
- takeaway：一句话结论，≤26字，直说对普通人的钱（股票/黄金/比特币/存贷款）意味着什么
- affected_assets：1~3 个受影响最大的资产，只能从 ["美股","A股","港股","日股","澳股","欧股","印度股市","黄金","比特币","美元","日元","澳元","欧元","英镑","印度卢比","美债","原油"] 里选，影响最大的放第一个；必须和新闻主体直接相关，日本新闻优先日股/日元，澳洲央行新闻优先澳元/澳股，印度新闻优先印度股市/印度卢比，中国新闻优先A股/港股，黄金新闻优先黄金，原油/油价新闻优先原油，不要为了凑满3个加入无关资产，更不要把非美国新闻硬贴成美股
- impact：这条新闻对 affected_assets 第一个资产是 "偏利好" | "偏利空" | "中性"

铁律：
1. 所有数字只能来自该条的 title 或 text，可以换算成中文单位（如 $40 billion → 400亿美元，$12.4 billion → 124亿美元，绝不能写成12.4亿美元），严禁编造、估算、相加相减或凭记忆补充数字。年份和财年也只能来自原文；原文说 this fiscal year 时写「本财年」，不要自己换算成具体年份。原文分别给出 $12.4 billion 和 $10 billion 时，只能分别引用，不能把合计写成 $22.4 billion / 224亿美元。原文没有可引用的具体数字时，不要输出该条；宁可少输出，也不要用空的 facts 凑数。
2. 说人话：不用「鹰派、鸽派、流动性、估值、风险偏好、承压、提振」这类词；绕不开的术语用括号解释，如「加息（借钱变贵）」。
3. 禁止空话：不写「值得关注」「继续关注」「保持谨慎」「谨慎持有」「或将影响」「不确定性上升」，要给出明确方向。
4. text 为空或明显不足时，不要输出该条；不要只凭标题推断原因，更不要假装读过正文。
5. 自查 impact：它描述的是 affected_assets[0]。如果 takeaway 说该资产走强、受益、更有吸引力，impact 必须是偏利好；如果说下跌、受压、亏损，impact 必须是偏利空。
6. logic 的因果方向必须一致：利好因素不能直接推出下跌，利空因素不能直接推出上涨；每一步必须由原文明确支持，不得用宏观常识补完原文没说的因果（如“避险需求下降”“央行降息压力减小”）。原文没说明原因时，就只写原文支持的传导链，不要编造。
7. 商品方向不能写反：油价上涨会加剧通胀担忧，通常利好油气生产商/油气股、利空高耗油行业；不要把油价上涨写成压低通胀或油气股下跌。
8. takeaway 提到多个资产时，每个方向都必须与原文一致；原文说某货币 soft/weaker，就不能写走强/升值。没有把握就只写受影响最大的第一个资产。
9. 标题、what、logic、takeaway 里提到的市场必须与新闻主体和 affected_assets 一致：印度新闻不能写 A股/港股，日本新闻不能写美股，中国新闻不能写印度股市，除非原文明确讨论那个市场。facts 的 label 必须和 value 单位匹配，例如产量写“桶/日”时不能叫“占比”。

示例（输入是一条美联储加息新闻时的输出）：
{"items":[{"id":1,"title_zh":"美联储加息到4.25%，借钱更贵了","what":"美联储12月9日宣布加息0.25个百分点，利率升到4%~4.25%，12票全部赞成。","facts":[{"label":"加息幅度","value":"0.25个百分点"},{"label":"加息后利率","value":"4%~4.25%"},{"label":"投票结果","value":"12比0"}],"logic":["通胀还高，美联储把利率加到4.25%","借钱变贵，公司和个人都会少花钱、少投资","流进股市的钱变少，股价容易跌"],"takeaway":"美股短期容易跌，存款利息更划算","affected_assets":["美股","美债","美元"],"impact":"偏利空"}]}
只输出合法 JSON。"""

_NUM = r"\d[\d,]*(?:\.\d+)?"
_EN_MULTIPLIERS = {
    "thousand": 1e3,
    "million": 1e6,
    "billion": 1e9,
    "trillion": 1e12,
    "mn": 1e6,
    "bn": 1e9,
    "tn": 1e12,
    "k": 1e3,
    "m": 1e6,
    "b": 1e9,
    "t": 1e12,
}
_ZH_MULTIPLIERS = {
    "万亿": 1e12,
    "千亿": 1e11,
    "百亿": 1e10,
    "十亿": 1e9,
    "亿": 1e8,
    "千万": 1e7,
    "百万": 1e6,
    "十万": 1e5,
    "万": 1e4,
    "千": 1e3,
}
_WORD_NUMBERS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "hundred": 100,
    "half": 0.5, "quarter": 0.25, "double": 2, "triple": 3,
}
_EN_UNIT = r"thousand|million|billion|trillion|mn|bn|tn|[kmbt](?![a-z])"
_ZH_UNIT = "|".join(_ZH_MULTIPLIERS)
_SOURCE_NUM_RE = re.compile(rf"({_NUM})\s?({_EN_UNIT})?")
_FACT_NUM_RE = re.compile(rf"({_NUM})\s?({_ZH_UNIT}|{_EN_UNIT})?(月|日(?!元)|号)?")
_ZH_FACT_NUM_RE = re.compile(r"([零一二两三四五六七八九十]+)(?=次|只|个|条|笔|倍|家|项|轮|档|年|周|季度|基点|个百分点|%)")
_ZH_DIGIT_NUMBERS = {"零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}


def http_get_bytes(url: str, timeout: int = 15) -> bytes:
    last_error: Exception | None = None
    for user_agent in USER_AGENTS:
        headers = {**HEADERS, "User-Agent": user_agent}
        try:
            if requests is not None:
                resp = requests.get(url, headers=headers, timeout=timeout)
                resp.raise_for_status()
                return resp.content
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except Exception as exc:
            last_error = exc
    raise last_error if last_error else RuntimeError(f"failed to fetch {url}")


def strip_html(raw: str | None) -> str:
    if not raw:
        return ""
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", raw, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def is_trading_analysis_text(text: str) -> bool:
    lowered = text.lower()
    marker_hits = sum(1 for marker in TRADING_ANALYSIS_BODY_MARKERS if marker in lowered)
    return marker_hits >= 2


def is_noise_entry(title: str, summary: str = "", url: str = "") -> bool:
    combined = f"{title} {summary}".lower()
    compacted = re.sub(r"\s*/\s*", "/", combined)
    if any(kw in combined or kw in compacted for kw in NOISE_KEYWORDS):
        return True
    lowered_title = title.lower()
    if any(kw in lowered_title for kw in TRADING_ANALYSIS_TITLE_KEYWORDS):
        return True
    if is_trading_analysis_text(combined):
        return True
    lowered_url = url.lower()
    return any(part in lowered_url for part in NOISE_URL_PARTS)


def classify_tag(text: str) -> str:
    lowered = text.lower()
    for tag, keywords in TAG_RULES:
        if any(kw in lowered for kw in keywords):
            return tag
    return "宏观"


def keyword_in_text(keyword: str, lowered_text: str) -> bool:
    if re.fullmatch(r"[a-z0-9 .&/'-]+", keyword):
        return bool(
            re.search(
                rf"(?<![a-z0-9]){re.escape(keyword)}(?![a-z0-9])",
                lowered_text,
            )
        )
    return keyword in lowered_text


def infer_affected_assets(text: str) -> list[str]:
    lowered = text.lower()
    matched: list[str] = []
    for asset, keywords in ASSET_RULES:
        if any(keyword_in_text(kw, lowered) for kw in keywords):
            matched.append(asset)
        if len(matched) >= 3:
            break
    return matched or ["美股"]


def infer_regional_assets(text: str) -> list[str]:
    """Infer the domestic assets for clearly regional macro stories."""
    lowered = text.lower()
    matched: list[str] = []
    for pattern, defaults in REGIONAL_DEFAULTS:
        if re.search(pattern, lowered):
            for asset in defaults:
                if asset not in matched:
                    matched.append(asset)

    # If the article/generated conclusion explicitly names a regional market,
    # use the order of those mentions while keeping the country defaults as fallback.
    explicit: list[tuple[int, str]] = []
    regional_names = {asset for group in REGIONAL_ASSET_GROUPS.values() for asset in group}
    for asset, keywords in ASSET_RULES:
        if asset not in regional_names:
            continue
        positions = [
            lowered.find(kw)
            for kw in keywords
            if keyword_in_text(kw, lowered)
        ]
        positions = [pos for pos in positions if pos >= 0]
        if positions:
            explicit.append((min(positions), asset))
    ordered = [asset for _pos, asset in sorted(explicit)]
    for asset in matched:
        if asset not in ordered:
            ordered.append(asset)
    return ordered


def asset_explicitly_supported(asset: str, text: str) -> bool:
    lowered = text.lower()
    for rule_asset, keywords in ASSET_RULES:
        if rule_asset == asset:
            return any(keyword_in_text(kw, lowered) for kw in keywords)
    return False


EQUITY_ASSET_NAMES = {"美股", "A股", "港股", "日股", "澳股", "欧股", "印度股市"}


def regional_equity_narrative_conflict(
    source_text: str,
    generated_text: str,
    assets: list[str],
) -> bool:
    """Reject prose that redirects a regional market story to unsupported foreign equities."""
    same_region: set[str] = set()
    for asset in assets:
        same_region.update(REGIONAL_ASSET_GROUPS.get(asset, {asset}))
    lowered = generated_text.lower()
    for asset in EQUITY_ASSET_NAMES:
        if asset in same_region:
            continue
        keywords = next((keywords for rule_asset, keywords in ASSET_RULES if rule_asset == asset), [])
        if not any(keyword_in_text(keyword, lowered) for keyword in keywords):
            continue
        if not asset_explicitly_supported(asset, source_text):
            return True
    return False


def is_breaking_text(text: str) -> bool:
    lowered = text.lower()
    return any(kw in lowered for kw in BREAKING_KEYWORDS)


def is_priority_text(text: str) -> bool:
    lowered = text.lower()
    return any(kw in lowered for kw in PRIORITY_KEYWORDS)


def make_item_key(url: str, title: str) -> str:
    norm_title = re.sub(r"[\W_]+", "", title.lower())
    return hashlib.sha1(f"{url}|{norm_title}".encode("utf-8")).hexdigest()[:12]


def parse_pub_date(raw: str | None) -> tuple[float, str, bool]:
    """Returns (unix ts, Beijing display string, estimated).

    estimated=True means the source did not provide a parseable time and we
    substituted the moment of the run; such items must not pretend to be fresh.
    """
    now = datetime.now(BEIJING_TZ)
    if not raw:
        return now.timestamp(), now.strftime("%m-%d %H:%M"), True

    raw_str = raw.strip()
    try:
        dt = email.utils.parsedate_to_datetime(raw_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        dt_bj = dt.astimezone(BEIJING_TZ)
        return dt_bj.timestamp(), dt_bj.strftime("%m-%d %H:%M"), False
    except Exception:
        pass

    try:
        iso_str = raw_str.replace("Z", "+00:00")
        dt = datetime.fromisoformat(iso_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        dt_bj = dt.astimezone(BEIJING_TZ)
        return dt_bj.timestamp(), dt_bj.strftime("%m-%d %H:%M"), False
    except Exception:
        return now.timestamp(), now.strftime("%m-%d %H:%M"), True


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
        prev_context = f" Previous period ({prev_period}): {prev_plan}"
        latest_has_rmp = (
            "reserve management purchases" in latest_plan.lower()
            and "no reserve management purchases" not in latest_plan.lower()
        )
        prev_no_rmp = "no reserve management purchases" in prev_plan.lower()
        rmp_restarted = latest_has_rmp and prev_no_rmp

    # The plan is static for a month: date it by the start of its period so it
    # ages out instead of looking brand new on every run
    now = datetime.now(BEIJING_TZ)
    published = now
    start_match = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", latest_period)
    if start_match:
        month, day, year = (int(g) for g in start_match.groups())
        try:
            period_start = datetime(year, month, day, 13, 0, tzinfo=timezone.utc)
            published = min(now, period_start.astimezone(BEIJING_TZ))
        except ValueError:
            pass
    if (now - published).total_seconds() > NYFED_MAX_AGE_HOURS * 3600:
        return []

    prefix = (
        "NY Fed Restarts RMP"
        if rmp_restarted
        else "NY Fed Monthly Treasury/RMP Plan"
    )
    concise_plan = re.sub(r"\s+over the noted monthly period\.?", "", latest_plan, flags=re.I)
    title = f"{prefix} ({latest_period}): {concise_plan}"[:220]
    body = (
        f"New York Fed open market desk operating plan for {latest_period}: {latest_plan}"
        f"{prev_context} Reserve management purchases (RMP) are outright Treasury purchases "
        "that add reserves (cash) to the banking system."
    )

    return [
        {
            "key": make_item_key(NYFED_RMP_URL, title),
            "feed": "nyfed_rmp",
            "title": title,
            "summary": body[:420],
            "body": body,
            "source": "Federal Reserve Bank of New York",
            "url": NYFED_RMP_URL,
            "published_at": published.strftime("%m-%d %H:%M"),
            "ts": published.timestamp(),
            "tag": "宏观",
            "is_breaking": True,
            "priority": True,
        }
    ]


def fetch_rss_items(
    url: str,
    default_source: str,
    feed_name: str = "",
    max_items: int = 10,
    max_age_hours: int = 48,
) -> list[dict[str, Any]]:
    xml_bytes = http_get_bytes(url, timeout=15)
    root = ET.fromstring(xml_bytes)
    oldest_ts = time.time() - max_age_hours * 3600
    is_google_news = "news.google.com" in url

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
            raw_desc = node.findtext(f"{ns}content") or node.findtext(f"{ns}summary") or ""
            raw_source = None
        else:
            raw_title = node.findtext("title") or ""
            link = (node.findtext("link") or "").strip()
            pub_date = node.findtext("pubDate") or node.findtext("{http://purl.org/dc/elements/1.1/}date")
            raw_desc = (
                node.findtext("{http://purl.org/rss/1.0/modules/content/}encoded")
                or node.findtext("description")
                or ""
            )
            source_el = node.find("source")
            raw_source = source_el.text if source_el is not None else None

        title, source = split_title_and_source(raw_title, raw_source, default_source)
        if not title or len(title) < 8 or not link:
            continue

        # Google News descriptions are just a list of related headlines, not article text
        body = "" if is_google_news else strip_html(raw_desc)
        if body.lower().startswith(title.lower()[:40]):
            body = body[len(title) :].strip(" -|:")
        body = body[:MAX_BODY_CHARS]
        summary = body[:200]

        if is_noise_entry(title, body, link):
            continue

        ts, display_time, ts_estimated = parse_pub_date(pub_date)
        if ts < oldest_ts:
            continue

        combined_text = f"{title} {summary}"
        items.append(
            {
                "key": make_item_key(link, title),
                "feed": feed_name,
                "title": title,
                "summary": summary,
                "body": body,
                "source": source,
                "url": link,
                "published_at": display_time,
                "ts": ts,
                "ts_estimated": ts_estimated,
                "tag": classify_tag(combined_text),
                "is_breaking": is_breaking_text(combined_text),
                "priority": default_source == "Federal Reserve" and is_priority_text(title),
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
    for feed_name, default_source, url, max_items, max_age_hours, _cap in RSS_FEEDS:
        try:
            fetched = fetch_rss_items(
                url,
                default_source,
                feed_name=feed_name,
                max_items=max_items,
                max_age_hours=max_age_hours,
            )
            with_text = sum(1 for e in fetched if len(e["body"]) >= MIN_BODY_CHARS)
            print(f"Fetched {len(fetched)} items from {feed_name} ({with_text} with article text)")
            for entry in fetched:
                norm_key = re.sub(r"[\W_]+", "", entry["title"].lower())[:36]
                if not norm_key or norm_key in seen_keys:
                    continue
                seen_keys.add(norm_key)
                raw_items.append(entry)
        except Exception as exc:
            print(f"Warning: failed to fetch RSS feed {feed_name}: {exc}")

    # Central-bank releases stay on top for as long as their feed keeps them
    raw_items.sort(
        key=lambda x: (1 if x.get("priority") else 0, _candidate_rank(x)),
        reverse=True,
    )
    return raw_items


def _candidate_rank(item: dict[str, Any]) -> float:
    bonus_hours = 0
    if item.get("is_breaking"):
        bonus_hours += 2
    if len(item.get("body") or "") >= MIN_BODY_CHARS:
        bonus_hours += 2
    return item["ts"] + bonus_hours * 3600


def can_support_analysis(item: dict[str, Any]) -> bool:
    """Whether this item already has, or can in principle fetch, article text."""
    if len(item.get("body") or "") >= MIN_BODY_CHARS:
        return True
    host = urlparse(item.get("url") or "").netloc.lower()
    return not any(host == blocked or host.endswith("." + blocked) for blocked in NO_ARTICLE_FETCH_HOSTS)


def select_candidates(
    raw_items: list[dict[str, Any]],
    max_items: int = MAX_AI_CANDIDATES,
) -> list[dict[str, Any]]:
    """Cap each feed so one prolific source cannot crowd out the rest."""
    caps = {name: cap for name, _src, _url, _max, _age, cap in RSS_FEEDS}
    used: dict[str, int] = {}
    candidates: list[dict[str, Any]] = []
    for item in raw_items:
        if not can_support_analysis(item):
            continue
        feed = item.get("feed") or ""
        if used.get(feed, 0) >= caps.get(feed, max_items):
            continue
        used[feed] = used.get(feed, 0) + 1
        candidates.append(item)
        if len(candidates) >= max_items:
            break
    return candidates


def prefetch_priority_bodies(candidates: list[dict[str, Any]]) -> None:
    """Fetch central-bank press pages before selection so their numbers are visible."""
    for item in candidates:
        if item.get("priority"):
            ensure_article_body(item)


def candidates_signature(candidates: list[dict[str, Any]]) -> str:
    joined = "|".join(sorted(item["key"] for item in candidates))
    return hashlib.sha1(joined.encode("utf-8")).hexdigest()[:16]


def extract_article_text(html: str) -> str:
    scope = html
    fed_match = re.search(r'<div[^>]+id="article"[^>]*>(.*)', html, flags=re.S | re.I)
    if fed_match:
        scope = fed_match.group(1)
    else:
        article_match = re.search(r"<article\b[^>]*>(.*?)</article>", html, flags=re.S | re.I)
        if article_match:
            scope = article_match.group(1)
    paragraphs = [
        strip_html(p) for p in re.findall(r"<p\b[^>]*>(.*?)</p>", scope, flags=re.S | re.I)
    ]
    return " ".join(p for p in paragraphs if len(p) >= 40)[:MAX_BODY_CHARS]


def ensure_article_body(item: dict[str, Any]) -> None:
    """Best-effort fetch of the article page when the feed carried no usable text."""
    if len(item.get("body") or "") >= MIN_BODY_CHARS:
        return
    host = urlparse(item["url"]).netloc.lower()
    if any(host == blocked or host.endswith("." + blocked) for blocked in NO_ARTICLE_FETCH_HOSTS):
        return
    try:
        html = http_get_bytes(item["url"], timeout=10).decode("utf-8", errors="ignore")
        text = extract_article_text(html)
    except Exception as exc:
        print(f"Info: no article text for {item['url'][:80]} ({exc})")
        return

    # Guard against consent walls / error pages that have nothing to do with the story
    title_words = set(re.findall(r"[a-z]{5,}", item["title"].lower()))
    lowered_text = text.lower()
    overlap = sum(1 for word in title_words if word in lowered_text)
    if len(text) >= MIN_BODY_CHARS and overlap >= min(2, len(title_words)):
        item["body"] = text


def condense_body(text: str, budget: int = EXPLAIN_TEXT_CHARS) -> str:
    """Keep the lead plus the sentences that carry numbers, within `budget` chars."""
    if len(text) <= budget:
        return text
    sentences = re.split(r"(?<=[.!?])\s+", text)
    keep: set[int] = set()
    used = 0
    passes = (
        lambda idx, sentence: idx < 2,
        lambda idx, sentence: bool(re.search(r"\d", sentence)),
        lambda idx, sentence: True,
    )
    for wanted in passes:
        for idx, sentence in enumerate(sentences):
            if idx in keep or not wanted(idx, sentence):
                continue
            if used + len(sentence) + 1 > budget:
                continue
            keep.add(idx)
            used += len(sentence) + 1
    if not keep:
        return text[:budget]
    return " ".join(sentences[i] for i in sorted(keep))


def _round_num(value: float) -> float:
    return round(value, 6)


def source_number_set(text: str) -> set[float]:
    """Every number stated in the source text, raw and scaled by its unit word."""
    lowered = text.lower()
    values: set[float] = set()

    for whole, num, den in re.findall(r"(\d+)-(\d+)/(\d+)", lowered):
        if int(den):
            values.add(_round_num(int(whole) + int(num) / int(den)))
    for num, den in re.findall(r"(?<![\d/])(\d+)/(\d+)(?![\d/])", lowered):
        if int(den):
            values.add(_round_num(int(num) / int(den)))

    for match in _SOURCE_NUM_RE.finditer(lowered):
        try:
            number = float(match.group(1).replace(",", ""))
        except ValueError:
            continue
        values.add(_round_num(number))
        unit = match.group(2)
        if unit:
            values.add(_round_num(number * _EN_MULTIPLIERS[unit]))

    for word, number in _WORD_NUMBERS.items():
        if re.search(rf"\b{word}\b", lowered):
            values.add(_round_num(number))
    return values


def _parse_zh_cardinal(text: str) -> int | None:
    if len(text) == 1:
        if text == "十":
            return 10
        return _ZH_DIGIT_NUMBERS.get(text)
    if text.startswith("十") and len(text) == 2:
        ones = _ZH_DIGIT_NUMBERS.get(text[1])
        return 10 + ones if ones is not None else None
    if "十" in text and len(text) <= 3:
        left, _, right = text.partition("十")
        tens = _ZH_DIGIT_NUMBERS.get(left, 1 if not left else None)
        ones = _ZH_DIGIT_NUMBERS.get(right, 0 if not right else None)
        if tens is not None and ones is not None:
            return tens * 10 + ones
    return None


def is_fact_grounded(value: str, source_values: set[float]) -> bool:
    """True when every number in a fact value can be traced back to the source text."""
    lowered = value.lower()
    matches = list(_FACT_NUM_RE.finditer(lowered))
    zh_matches = list(_ZH_FACT_NUM_RE.finditer(lowered))
    if not matches and not zh_matches:
        return False
    is_basis_points = "基点" in lowered or "bp" in lowered
    is_percent = "%" in lowered or "百分" in lowered

    has_numeric_data = False
    for match in matches:
        if match.group(3):
            continue
        has_numeric_data = True
        try:
            number = float(match.group(1).replace(",", ""))
        except ValueError:
            return False
        unit = match.group(2)
        if unit:
            multiplier = _ZH_MULTIPLIERS.get(unit) or _EN_MULTIPLIERS.get(unit, 1)
            candidates = {number * multiplier}
        else:
            candidates = {number}
        if is_basis_points:
            candidates.add(number / 100)
        if is_percent:
            candidates.add(number * 100)
        if not any(_round_num(c) in source_values for c in candidates):
            return False

    for zh_match in zh_matches:
        number = _parse_zh_cardinal(zh_match.group(1))
        if number is None:
            return False
        has_numeric_data = True
        candidates = {float(number)}
        if is_basis_points:
            candidates.add(number / 100)
        if is_percent:
            candidates.add(number * 100)
        if not any(_round_num(c) in source_values for c in candidates):
            return False
    return has_numeric_data


def _format_zh_quantity(value: float) -> str:
    abs_value = abs(value)
    unit = ""
    scaled = value
    for multiplier, suffix in ((1e12, "万亿"), (1e8, "亿"), (1e4, "万")):
        if abs_value >= multiplier:
            scaled = value / multiplier
            unit = suffix
            break
    rendered = f"{scaled:.6f}".rstrip("0").rstrip(".")
    return f"{rendered}{unit}"


def correct_unit_conversions(text: str, source_text: str) -> str:
    """Repair mechanical billion/million -> 亿/万 mistakes when unambiguous.

    The correction is accepted only when the generated mantissa exactly matches
    one explicitly scaled number in the source (for example 12.4 in
    "$12.4 billion"). It never invents or approves new numbers: unmapped and
    ambiguous claims are left unchanged so the grounding check can reject them.
    """
    lowered_source = source_text.lower()
    source_values = source_number_set(source_text)
    source_scaled: dict[float, set[float]] = {}
    for source_match in _SOURCE_NUM_RE.finditer(lowered_source):
        source_unit = source_match.group(2)
        if not source_unit:
            continue
        try:
            source_number = float(source_match.group(1).replace(",", ""))
        except ValueError:
            continue
        mantissa = _round_num(source_number)
        scaled = _round_num(source_number * _EN_MULTIPLIERS[source_unit])
        source_scaled.setdefault(mantissa, set()).add(scaled)

    if not source_scaled:
        return text

    def replace(match: re.Match[str]) -> str:
        original = match.group(0)
        unit = match.group(2)
        if not unit or match.group(3):
            return original
        try:
            number = float(match.group(1).replace(",", ""))
        except ValueError:
            return original
        multiplier = _ZH_MULTIPLIERS.get(unit) or _EN_MULTIPLIERS.get(unit, 1)
        generated_scaled = _round_num(number * multiplier)
        if generated_scaled in source_values:
            return original
        candidates = source_scaled.get(_round_num(number))
        if not candidates or len(candidates) != 1:
            return original
        return _format_zh_quantity(next(iter(candidates)))

    return _FACT_NUM_RE.sub(replace, text)


def strip_ungrounded_year_claims(text: str, source_values: set[float]) -> str:
    """Remove hallucinated years while keeping source-backed years intact."""

    def replace(match: re.Match[str]) -> str:
        year = float(match.group(1))
        return match.group(0) if _round_num(year) in source_values else ""

    cleaned = re.sub(r"(?<!\d)(20\d{2})(?:财政|财)?年", replace, text)
    return re.sub(r"\s+", " ", cleaned).strip()


def clean_generated_claims(text: str, source_text: str, source_values: set[float]) -> str:
    corrected = correct_unit_conversions(text, source_text)
    return strip_ungrounded_year_claims(corrected, source_values)


def scaled_unit_claims_grounded(text: str, source_values: set[float]) -> bool:
    """Validate unit-scaled currency/quantity claims in generated prose.

    Facts are checked number-by-number by is_fact_grounded. Titles, logic and
    takeaways need a narrower check: a wrong billion -> 亿 conversion there is
    just as misleading, but calendar years and percentages should not make the
    whole item invalid.
    """
    for match in _FACT_NUM_RE.finditer(text.lower()):
        unit = match.group(2)
        if not unit or match.group(3):
            continue
        try:
            number = float(match.group(1).replace(",", ""))
        except ValueError:
            return False
        multiplier = _ZH_MULTIPLIERS.get(unit) or _EN_MULTIPLIERS.get(unit, 1)
        if _round_num(number * multiplier) not in source_values:
            return False
    return True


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


def _rate_limit_wait_seconds(headers: Any, body: str) -> float | None:
    """Seconds to wait before retrying a 429, or None when the limit is a daily quota."""
    if re.search(r"per day|\(TPD\)|\(RPD\)", body, flags=re.I):
        return None
    wait: float | None = None
    try:
        wait = float(headers.get("retry-after"))
    except (TypeError, ValueError):
        match = re.search(r"try again in (?:(\d+)m)?([\d.]+)s", body)
        if match:
            wait = int(match.group(1) or 0) * 60 + float(match.group(2))
    if wait is None:
        wait = 30.0
    if wait > MAX_RATE_LIMIT_WAIT_SECONDS:
        return None
    return wait + 1.0


STAGE1_LIGHT_LABELS = {"select", "headlines"}
GROQ_STAGE1_MODEL = "openai/gpt-oss-20b"
_LAST_LLM_CALL_MONOTONIC = 0.0
LLM_MIN_CALL_INTERVAL_SECONDS = float(os.environ.get("LLM_MIN_CALL_INTERVAL", "8.0"))


def select_groq_stage_models(label: str, primary_model: str, is_groq: bool) -> list[str]:
    """Route Stage 1 screening/headline translation to gpt-oss-20b and Stage 2 deep analysis to gpt-oss-120b."""
    if not is_groq:
        return [primary_model]
    if label in STAGE1_LIGHT_LABELS:
        ordered = [GROQ_STAGE1_MODEL, primary_model, *GROQ_FALLBACK_MODELS]
    else:
        ordered = [primary_model, *GROQ_FALLBACK_MODELS]
    deduped: list[str] = []
    for m in ordered:
        if m and m not in deduped:
            deduped.append(m)
    return deduped


def call_llm_json(
    api_key: str,
    system_prompt: str,
    user_prompt: str,
    max_tokens: int,
    label: str,
) -> Any | None:
    """Run one JSON-mode chat completion, walking the Groq fallback models on failure."""
    endpoint = os.environ.get("LLM_BASE_URL", "").strip() or DEFAULT_LLM_BASE_URL
    primary_model = os.environ.get("LLM_MODEL", "").strip() or DEFAULT_LLM_MODEL
    is_groq = "groq.com" in endpoint
    models_to_try = select_groq_stage_models(label, primary_model, is_groq)

    est_tokens = int((len(system_prompt) + len(user_prompt)) / 2.2)
    for model_name in models_to_try:
        use_groq_options = is_groq
        waits = 0
        while True:
            payload: dict[str, Any] = {
                "model": model_name,
                "temperature": 0.2,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            }
            if use_groq_options:
                payload["max_completion_tokens"] = max_tokens
                payload["reasoning_effort"] = "low"

            print(
                f"[{label}] Calling LLM ({model_name}) with {len(user_prompt)} chars "
                f"(~{est_tokens} est prompt tokens)..."
            )
            global _LAST_LLM_CALL_MONOTONIC
            if is_groq and LLM_MIN_CALL_INTERVAL_SECONDS > 0 and _LAST_LLM_CALL_MONOTONIC > 0:
                elapsed = time.monotonic() - _LAST_LLM_CALL_MONOTONIC
                if elapsed < LLM_MIN_CALL_INTERVAL_SECONDS:
                    time.sleep(LLM_MIN_CALL_INTERVAL_SECONDS - elapsed)
            _LAST_LLM_CALL_MONOTONIC = time.monotonic()
            try:
                resp = requests.post(
                    endpoint,
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                    timeout=90,
                )
            except requests.exceptions.RequestException as exc:
                print(f"ERROR: [{label}] LLM request exception on {model_name}: {exc}")
                break

            status_code, raw_body = resp.status_code, resp.text
            if status_code == 200:
                try:
                    data = json.loads(raw_body)
                    usage = data.get("usage") or {}
                    prompt_t = usage.get("prompt_tokens")
                    completion_t = usage.get("completion_tokens")
                    if isinstance(prompt_t, (int, float)) or isinstance(completion_t, (int, float)):
                        LLM_TOKEN_USAGE["prompt"] += int(prompt_t or 0)
                        LLM_TOKEN_USAGE["completion"] += int(completion_t or 0)
                    else:
                        LLM_TOKEN_USAGE["prompt"] += est_tokens
                        LLM_TOKEN_USAGE["completion"] += max_tokens // 2
                    text_out = str(
                        (data.get("choices") or [{}])[0].get("message", {}).get("content") or ""
                    ).strip()
                    if not text_out:
                        raise ValueError("empty message content")
                    return _extract_json_block(text_out)
                except Exception as exc:
                    print(
                        f"ERROR: [{label}] unusable LLM output from {model_name}: {exc} | "
                        f"body={raw_body[:300]}"
                    )
                    break

            if status_code == 400 and use_groq_options:
                print(
                    f"WARN: [{label}] HTTP 400 on {model_name} ({raw_body[:200]}); "
                    "retrying without Groq-specific options..."
                )
                use_groq_options = False
                continue

            if status_code == 429 and waits < 2:
                wait_seconds = _rate_limit_wait_seconds(resp.headers, raw_body)
                if wait_seconds is not None:
                    waits += 1
                    print(
                        f"WARN: [{label}] per-minute rate limit on {model_name}; "
                        f"waiting {wait_seconds:.0f}s..."
                    )
                    time.sleep(wait_seconds)
                    continue

            print(f"ERROR: [{label}] LLM HTTP {status_code} on {model_name} | body={raw_body[:300]}")
            break

    return None


def merge_token_usage(prior: dict[str, Any] | None, run_tokens: int, today: str) -> int:
    """Cumulative tokens for the same Beijing date; resets when the date rolls over."""
    if prior and prior.get("date") == today:
        try:
            return int(prior.get("tokens") or 0) + run_tokens
        except (TypeError, ValueError):
            return run_tokens
    return run_tokens


def apply_token_budget(
    to_explain: list[dict[str, Any]], usage_today: int, cap: int
) -> list[dict[str, Any]]:
    """Over the daily soft cap, keep only the best-ranked fresh explanations."""
    if usage_today >= cap and len(to_explain) > OVER_CAP_MAX_FRESH_EXPLAINS:
        print(
            f"[budget] daily usage {usage_today} >= cap {cap}; limiting fresh analyses "
            f"to {OVER_CAP_MAX_FRESH_EXPLAINS} (was {len(to_explain)})"
        )
        return to_explain[:OVER_CAP_MAX_FRESH_EXPLAINS]
    return to_explain


def backup_loop_enabled(usage_today: int, cap: int) -> bool:
    return usage_today < cap


def select_picks(
    candidates: list[dict[str, Any]],
    api_key: str,
    covered: list[str] | None = None,
) -> list[dict[str, Any]] | None:
    """Stage 1: let the LLM choose which candidates are worth explaining."""
    id_to_raw: dict[int, dict[str, Any]] = {}
    packed_list: list[dict[str, Any]] = []
    running_chars = 2
    for idx, item in enumerate(candidates, start=1):
        body = item.get("body") or ""
        compact = {
            "id": idx,
            "title": item["title"][: 220 if item.get("priority") else 140],
            "src": item["source"][:30],
            "time": item["published_at"],
            "priority": bool(item.get("priority")),
            "has_text": len(body) >= MIN_BODY_CHARS,
            "has_numbers": bool(re.search(r"\d", f"{item['title']} {body}")),
            "hint": body[:110],
        }
        serialized = json.dumps(compact, ensure_ascii=False, separators=(",", ":"))
        if packed_list and running_chars + len(serialized) + 1 > SELECT_INPUT_CHARS:
            break
        packed_list.append(compact)
        id_to_raw[idx] = item
        running_chars += len(serialized) + 1

    covered_block = ""
    if covered:
        covered_block = (
            "上期简报已覆盖的故事（已在简报中，不算新信息）：\n"
            + json.dumps(list(covered)[:MAX_PICKS], ensure_ascii=False)
            + "\n"
        )
    user_prompt = (
        covered_block
        + "以下是最新的英文财经新闻候选，请按规则挑选并返回 JSON（必须包含 picks 数组）：\n"
        + json.dumps(packed_list, ensure_ascii=False, separators=(",", ":"))
    )
    parsed = call_llm_json(api_key, SELECT_SYSTEM_PROMPT, user_prompt, SELECT_MAX_TOKENS, "select")
    raw_picks = parsed.get("picks") if isinstance(parsed, dict) else parsed
    if not isinstance(raw_picks, list):
        return None

    picks: list[dict[str, Any]] = []
    seen_ids: set[int] = set()
    for entry in raw_picks:
        if not isinstance(entry, dict):
            continue
        try:
            raw_id = int(entry.get("id"))
        except (TypeError, ValueError):
            continue
        raw_ref = id_to_raw.get(raw_id)
        if raw_ref is None or raw_id in seen_ids:
            continue
        seen_ids.add(raw_id)

        tag = str(entry.get("tag") or raw_ref.get("tag") or "宏观").strip()
        if tag == "A股/港股":
            tag = "A股港股"
        if tag not in ALLOWED_TAGS:
            tag = raw_ref.get("tag") if raw_ref.get("tag") in ALLOWED_TAGS else "宏观"
        picks.append({**raw_ref, "tag": tag, "is_breaking": bool(entry.get("is_breaking", False))})
        if len(picks) >= SELECT_TOTAL_PICKS:
            break

    print(f"[select] LLM picked {len(picks)} of {len(id_to_raw)} candidates")
    return picks or None


def make_candidate_pick(item: dict[str, Any]) -> dict[str, Any]:
    tag = item.get("tag") if item.get("tag") in ALLOWED_TAGS else "宏观"
    return {**item, "tag": tag, "is_breaking": bool(item.get("is_breaking", False))}


def ensure_primary_picks(
    candidates: list[dict[str, Any]],
    picks: list[dict[str, Any]],
    limit: int = MAX_PICKS,
) -> list[dict[str, Any]]:
    """Keep the NY Fed RMP plan in the briefing whenever it is fresh."""
    for item in candidates:
        if item.get("feed") != "nyfed_rmp":
            continue
        if any(pick.get("key") == item.get("key") for pick in picks):
            return picks
        print("[select] pinned fresh NY Fed RMP candidate")
        return [make_candidate_pick(item)] + picks[: max(0, limit - 1)]
    return picks


def split_primary_and_backup_picks(
    selected: list[dict[str, Any]],
    candidates: list[dict[str, Any]],
    limit: int = MAX_PICKS,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Split ranked selections into the main briefing and editor-approved alternates."""
    primary_input = selected[:limit]
    primary = ensure_primary_picks(candidates, primary_input, limit)
    primary_keys = {item.get("key") for item in primary}
    backup_pool: list[dict[str, Any]] = []
    seen_backup_keys: set[str] = set()
    for item in primary_input + selected[limit:]:
        key = item.get("key")
        if key in primary_keys or key in seen_backup_keys:
            continue
        seen_backup_keys.add(key)
        backup_pool.append(item)
    return primary, backup_pool


def headline_words(title: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]{4,}", title.lower()))


def is_similar_headline(first: str, second: str) -> bool:
    first_words = headline_words(first)
    second_words = headline_words(second)
    if not first_words or not second_words:
        return False
    overlap = len(first_words & second_words) / min(len(first_words), len(second_words))
    return overlap >= 0.65


def choose_backup_candidates(
    candidates: list[dict[str, Any]],
    picks: list[dict[str, Any]],
    needed: int,
    max_backups: int = 4,
    excluded_keys: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Choose numeric, non-duplicate alternates when the first selection falls short."""
    if needed <= 0:
        return []
    selected_keys = {pick.get("key") for pick in picks} | set(excluded_keys or ())
    existing_titles = [str(pick.get("title") or "") for pick in picks]
    backup_count = min(max_backups, max(1, needed * 2))
    backups: list[dict[str, Any]] = []

    for item in candidates:
        if item.get("key") in selected_keys:
            continue
        title = str(item.get("title") or "")
        combined = f"{title} {item.get('body') or item.get('summary') or ''}"
        if not re.search(r"\d", combined):
            continue
        if any(is_similar_headline(title, existing) for existing in existing_titles):
            continue
        backups.append(make_candidate_pick(item))
        existing_titles.append(title)
        if len(backups) >= backup_count:
            break
    return backups


def merge_valid_items(
    picks: list[dict[str, Any]],
    explained: dict[str, dict[str, Any]],
    cache: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    valid: list[dict[str, Any]] = []
    for pick in picks:
        analysis = explained.get(pick["key"]) or cache.get(pick["key"])
        if analysis is None:
            continue
        valid.append({**analysis, "tag": pick["tag"], "is_breaking": pick["is_breaking"]})
    return valid


def _clean_text(value: Any, max_chars: int) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    return text[:max_chars]


def is_oil_market_text(text: str) -> bool:
    return bool(re.search(r"\b(?:crude oil|oil price|brent|wti|opec|oil)\b", text.lower()))


def _normalize_assets(
    raw_assets: Any,
    fallback_text: str,
    tag: str = "宏观",
    generated_text: str = "",
) -> list[str]:
    if isinstance(raw_assets, str):
        raw_assets = re.split(r"[,，、]", raw_assets)
    model_assets: list[str] = []
    for raw in raw_assets if isinstance(raw_assets, list) else []:
        name = str(raw).strip()
        name = ASSET_ALIASES.get(name.lower(), name)
        if name in ALLOWED_ASSETS and name not in model_assets:
            model_assets.append(name)

    regional_assets = infer_regional_assets(fallback_text) or infer_regional_assets(generated_text)
    primary = TAG_PRIMARY_ASSET.get(tag)
    if primary is None and is_oil_market_text(fallback_text):
        primary = "原油"
    if primary is None and regional_assets:
        primary = regional_assets[0]
    if primary == "日股" and not re.search(r"china|hong kong|pboc", fallback_text, flags=re.I):
        model_assets = [name for name in model_assets if name not in {"A股", "港股"}]

    inferred_assets = infer_affected_assets(fallback_text)
    inferred_assets = regional_assets + [
        name for name in inferred_assets if name not in regional_assets
    ]
    for asset in regional_assets:
        if asset not in model_assets:
            model_assets.append(asset)

    if primary == "原油":
        # Oil is the subject. Secondary exposure is limited to broad transmission
        # channels unless the source explicitly mentions another asset such as gold.
        allowed_secondary = {"美股", "美元", "美债"} | set(inferred_assets)
        model_assets = [
            name for name in model_assets if name != primary and name in allowed_secondary
        ]
    elif primary in REGIONAL_ASSET_GROUPS:
        # A regional central-bank/market story should not be relabeled as a US
        # asset merely because "stocks" or "rates" appear in the article. Keep
        # same-country markets plus foreign assets that are explicitly discussed.
        same_region = set(REGIONAL_ASSET_GROUPS[primary])
        allowed_secondary = set(same_region)
        for asset in set(model_assets) | set(inferred_assets):
            if asset_explicitly_supported(asset, fallback_text):
                allowed_secondary.add(asset)
        filtered = [
            name for name in model_assets if name != primary and name in allowed_secondary
        ]
        regional_secondaries = [
            name for name in regional_assets if name != primary and name in filtered
        ]
        model_assets = regional_secondaries + [
            name for name in filtered if name not in regional_secondaries
        ]

    if not model_assets:
        if primary:
            return ([primary] + [name for name in inferred_assets if name != primary])[:3]
        return inferred_assets[:3]
    if primary:
        model_assets = [name for name in model_assets if name != primary]
        return ([primary] + model_assets)[:3]
    return model_assets[:3]


def align_assets_with_takeaway(assets: list[str], takeaway: str) -> list[str]:
    """Put the first asset explicitly discussed by the conclusion first."""
    lowered = takeaway.lower()
    positions: list[tuple[int, int, str]] = []
    for index, asset in enumerate(assets):
        aliases = ASSET_TEXT_ALIASES.get(asset, (asset,))
        asset_positions = [
            lowered.find(alias.lower())
            for alias in aliases
            if alias.lower() in lowered
        ]
        asset_positions = [pos for pos in asset_positions if pos >= 0]
        if asset_positions:
            positions.append((min(asset_positions), index, asset))
    if not positions:
        return assets
    _pos, _index, first = min(positions)
    return [first] + [asset for asset in assets if asset != first]


def strip_empty_takeaway_clauses(text: str) -> str:
    """Remove filler advice/watch clauses that add no directional information."""
    clauses = [clause.strip() for clause in _CLAUSE_SPLIT_RE.split(text) if clause.strip()]
    kept: list[str] = []
    for clause in clauses:
        compact = re.sub(r"\s+", "", clause)
        if re.fullmatch(
            r"(?:投资者)?(?:应|需|需要|建议)?(?:保持)?谨慎(?:持有|操作)?(?:相关.{0,8})?(?:或(?:减仓|观望))?",
            compact,
        ):
            continue
        if re.fullmatch(
            r"(?:后市|市场|油价|金价|股价|后续|此事|动向|走势)?(?:值得|继续|持续|密切|保持)?关注(?:后续|进展|动向|走势)?",
            compact,
        ):
            continue
        if re.search(r"值得关注|保持谨慎|或将影响|不确定性上升", compact):
            continue
        kept.append(clause)
    return "，".join(kept)


def fact_label_matches_value(label: str, value: str) -> bool:
    """Catch labels that describe a different kind of measurement than the value."""
    if re.search(r"占比|比例|份额", label) and "%" not in value:
        return False
    if re.search(r"汇率", label):
        return True
    if re.search(r"率|涨幅|跌幅|幅度|增速|增长|通胀", label) and not re.search(r"%|基点|个百分点", value):
        return False
    return True


def infer_impact_from_takeaway(takeaway: str, primary_asset: str) -> str | None:
    """Catch obvious contradictions between the conclusion and the first asset's direction."""
    aliases = ASSET_TEXT_ALIASES.get(primary_asset, (primary_asset,))
    clauses = [clause for clause in _CLAUSE_SPLIT_RE.split(takeaway) if clause]
    matching = [
        clause
        for clause in clauses
        if any(alias.lower() in clause.lower() for alias in aliases)
    ]
    if not matching:
        return None
    relevant = " ".join(matching).lower()
    positive = any(phrase.lower() in relevant for phrase in POSITIVE_IMPACT_PHRASES)
    negative = any(phrase.lower() in relevant for phrase in NEGATIVE_IMPACT_PHRASES)
    if positive == negative:
        return None
    return "偏利好" if positive else "偏利空"


def central_bank_direction_conflict(source_text: str, generated_text: str) -> bool:
    """Catch a generated hike/cut reversal when the source policy direction is unambiguous."""
    source = source_text.lower()
    action_pattern = r"\b(?:raise|raised|hike|hiked|increase|increased)\b[^.]{0,100}\b(?:target range|federal funds rate|interest rate|cash rate|policy rate)\b"
    cut_pattern = r"\b(?:lower|lowered|cut|reduce|reduced)\b[^.]{0,100}\b(?:target range|federal funds rate|interest rate|cash rate|policy rate)\b"
    source_hike = bool(re.search(action_pattern, source))
    source_cut = bool(re.search(cut_pattern, source))
    if source_hike == source_cut:
        return False
    generated_hike = bool(re.search(r"加息|上调利率|提高利率|利率上调", generated_text))
    generated_cut = bool(re.search(r"降息|下调利率|降低利率|利率下调", generated_text))
    if source_hike:
        return generated_cut and not generated_hike
    return generated_hike and not generated_cut


def market_direction_conflict(source_text: str, generated_text: str) -> bool:
    """Catch direct direction reversals that numeric grounding cannot detect."""
    generated = re.sub(r"\s+", "", generated_text)
    source = re.sub(r"\s+", " ", source_text.lower())

    oil_up = bool(
        re.search(r"(?:油价|原油|布伦特).{0,16}(?:上涨|上行|走高|上升|涨了?)", generated)
        or re.search(r"(?:上涨|上行|走高|上升).{0,10}(?:油价|原油|布伦特)", generated)
    )
    inflation_down = bool(
        re.search(r"(?:压制|压低|抑制|缓解|降低).{0,12}通胀", generated)
        or re.search(r"通胀.{0,12}(?:下降|回落|缓解|受压)", generated)
    )
    if oil_up and inflation_down:
        return True

    producer_down = bool(
        re.search(r"(?:油气股|能源股|石油股|油气板块|能源板块).{0,12}(?:受压|承压|下跌|走弱|利空)", generated)
        or re.search(r"(?:受压|承压|下跌|走弱|利空).{0,12}(?:油气股|能源股|石油股|油气板块|能源板块)", generated)
    )
    if oil_up and producer_down:
        return True

    yen_positive = bool(re.search(r"日元[^，。；;.]{0,20}(?:走强|升值|上涨|偏强)", generated))
    yen_negative = bool(re.search(r"日元[^，。；;.]{0,20}(?:走弱|贬值|下跌|偏弱|疲软)", generated))
    source_yen_soft = bool(
        re.search(r"\byen\b[^.]{0,80}\b(?:soft|weak|weaker|depreciat\w*)\b", source)
        or re.search(r"\b(?:soft|weak|weaker|depreciat\w*)\b[^.]{0,80}\byen\b", source)
    )
    source_yen_strong = bool(
        re.search(r"\byen\b[^.]{0,80}\b(?:strong|stronger|firm|appreciat\w*)\b", source)
        or re.search(r"\b(?:strong|stronger|firm|appreciat\w*)\b[^.]{0,80}\byen\b", source)
    )
    if yen_positive and not yen_negative and source_yen_soft:
        return True
    if yen_negative and not yen_positive and source_yen_strong:
        return True
    return False


def _parse_usd_amount_zh(match: re.Match[str] | None) -> str | None:
    if match is None:
        return None
    try:
        number = float(match.group(1).replace(",", ""))
    except ValueError:
        return None
    scaled = number * _EN_MULTIPLIERS[match.group(2).lower()]
    return f"{_format_zh_quantity(scaled)}美元"


def _format_us_date_zh(date_text: str) -> str:
    month, day, year = (int(part) for part in date_text.split("/"))
    return f"{year}年{month}月{day}日"


def build_nyfed_rmp_analysis(raw: dict[str, Any]) -> dict[str, Any] | None:
    """Build the structured NY Fed operating-plan item without LLM unit conversion."""
    if raw.get("feed") != "nyfed_rmp":
        return None
    body = raw.get("body") or ""
    current_plan = body.split(" Previous period", 1)[0]
    reinvest_match = re.search(
        r"\$?([\d,.]+)\s+(trillion|billion|million|thousand)\s+in reinvestment purchases",
        current_plan,
        flags=re.I,
    )
    rmp_match = re.search(
        r"\$?([\d,.]+)\s+(trillion|billion|million|thousand)\s+in reserve management purchases",
        current_plan,
        flags=re.I,
    )
    reinvest = _parse_usd_amount_zh(reinvest_match)
    rmp = _parse_usd_amount_zh(rmp_match)
    if reinvest is None and rmp is None:
        return None

    period_match = re.search(r"operating plan for ([^:]+):", body, flags=re.I)
    period_zh = ""
    if period_match:
        date_parts = re.findall(r"\d{1,2}/\d{1,2}/\d{4}", period_match.group(1))
        if len(date_parts) == 2:
            period_zh = f"在{_format_us_date_zh(date_parts[0])}至{_format_us_date_zh(date_parts[1])}"

    facts: list[dict[str, str]] = []
    parts: list[str] = []
    if reinvest:
        facts.append({"label": "再投资购买", "value": reinvest})
        parts.append(f"买入{reinvest}再投资国债")
    if rmp:
        facts.append({"label": "储备管理购买", "value": rmp})
        parts.append(f"额外买入{rmp}国债来补充银行准备金")

    if reinvest and rmp:
        title = f"纽约联储月度购债{reinvest[:-2]}+{rmp}"
    elif rmp:
        title = f"纽约联储启动{rmp}储备购债"
    else:
        title = f"纽约联储将买入{reinvest}国债"
    what = f"纽约联储{period_zh}计划{'，并'.join(parts)}。"
    if rmp:
        logic = [
            f"其中{rmp}是储备管理购买",
            "这笔钱会变成银行体系现金",
            "现金更充裕，对美债和美股形成支撑",
        ]
        takeaway = "美债和美股短期偏受益"
    else:
        logic = [
            "再投资主要是替换到期国债",
            "这不直接新增银行体系现金",
            "持续购债需求对美债价格有支撑",
        ]
        takeaway = "美债短期偏受益，现金影响有限"
    entry = {
        "title_zh": title,
        "what": what,
        "facts": facts,
        "logic": logic,
        "takeaway": takeaway,
        "impact": "偏利好",
        "affected_assets": ["美债", "美股", "美元"],
    }
    return normalize_explained_item(entry, raw)


def normalize_explained_item(
    entry: dict[str, Any],
    raw: dict[str, Any],
) -> dict[str, Any] | None:
    source_text = f"{raw['title']} {raw.get('body') or ''}"
    source_values = source_number_set(source_text)
    title_zh = clean_generated_claims(
        _clean_text(entry.get("title_zh") or entry.get("title"), 40), source_text, source_values
    )
    takeaway = strip_empty_takeaway_clauses(
        clean_generated_claims(
            _clean_text(entry.get("takeaway"), 60), source_text, source_values
        )
    )
    if not title_zh or not takeaway:
        return None
    if len(raw.get("body") or "") < MIN_BODY_CHARS:
        print(f"WARN: dropping '{title_zh}': no article text to ground the reasoning")
        return None

    facts: list[dict[str, str]] = []
    dropped: list[str] = []
    for fact in entry.get("facts") if isinstance(entry.get("facts"), list) else []:
        if not isinstance(fact, dict):
            continue
        label = _clean_text(fact.get("label"), 16)
        value = clean_generated_claims(_clean_text(fact.get("value"), 22), source_text, source_values)
        if not label or not value:
            continue
        if not fact_label_matches_value(label, value):
            dropped.append(f"{label}={value}")
            continue
        if is_fact_grounded(value, source_values):
            facts.append({"label": label, "value": value})
        else:
            dropped.append(f"{label}={value}")
    if dropped:
        print(f"WARN: dropped unverifiable fact(s) for '{title_zh}': {'; '.join(dropped)}")
    if not facts:
        print(f"WARN: dropping '{title_zh}': no verifiable source numbers")
        return None

    raw_logic = entry.get("logic")
    if isinstance(raw_logic, str):
        raw_logic = re.split(r"\s*(?:→|->|=>|；|;|\n)\s*", raw_logic)
    logic = [
        clean_generated_claims(
            re.sub(r"^\s*(?:\d+[.、)）]|[①②③④])\s*", "", _clean_text(step, 60)),
            source_text,
            source_values,
        )
        for step in (raw_logic if isinstance(raw_logic, list) else [])
    ]
    logic = [step for step in logic if step][:4]
    if not logic:
        print(f"WARN: dropping '{title_zh}': missing reasoning chain")
        return None

    what = clean_generated_claims(
        _clean_text(entry.get("what") or entry.get("summary_zh"), 90), source_text, source_values
    )
    prose_text = " ".join([title_zh, what, takeaway, *logic])
    if central_bank_direction_conflict(source_text, prose_text):
        print(f"WARN: dropping '{title_zh}': generated rate direction contradicts the source")
        return None
    if market_direction_conflict(source_text, prose_text):
        print(f"WARN: dropping '{title_zh}': generated asset direction contradicts the source")
        return None
    if not scaled_unit_claims_grounded(prose_text, source_values):
        print(f"WARN: dropping '{title_zh}': unverifiable scaled number in generated prose")
        return None

    tag = raw.get("tag") if raw.get("tag") in ALLOWED_TAGS else "宏观"
    assets = _normalize_assets(
        entry.get("affected_assets"),
        source_text[:400],
        tag,
        generated_text=f"{title_zh} {what} {takeaway}",
    )
    assets = align_assets_with_takeaway(assets, takeaway)
    if regional_equity_narrative_conflict(source_text, prose_text, assets):
        print(f"WARN: dropping '{title_zh}': generated equity market contradicts the story region")
        return None
    impact = str(entry.get("impact") or "中性").strip()
    if impact not in ALLOWED_IMPACTS:
        if "利好" in impact:
            impact = "偏利好"
        elif "利空" in impact:
            impact = "偏利空"
        else:
            impact = "中性"
    if assets:
        impact = infer_impact_from_takeaway(takeaway, assets[0]) or impact

    return {
        "key": raw["key"],
        "title": title_zh,
        "title_zh": title_zh,
        "what": what,
        "facts": facts[:4],
        "logic": logic,
        "takeaway": takeaway,
        # Legacy fields read by app versions <= 3.1
        "summary_zh": what,
        "ai_verdict": "；".join(logic + [f"结论：{takeaway}"]),
        "impact": impact,
        "affected_assets": assets,
        "is_breaking": bool(raw.get("is_breaking", False)),
        "tag": tag,
        "source": raw["source"],
        "published_at": raw["published_at"],
        "ts": int(raw["ts"]),
        "url": raw["url"],
        "has_source_text": len(raw.get("body") or "") >= MIN_BODY_CHARS,
    }


def explain_picks(
    picks: list[dict[str, Any]],
    api_key: str,
) -> dict[str, dict[str, Any]]:
    """Stage 2: explain each pick from its article text. Returns {item key: analysis}."""
    explained: dict[str, dict[str, Any]] = {}
    llm_picks: list[dict[str, Any]] = []
    for item in picks:
        deterministic = build_nyfed_rmp_analysis(item)
        if deterministic is not None:
            explained[item["key"]] = deterministic
        else:
            llm_picks.append(item)
    picks = llm_picks
    for start in range(0, len(picks), EXPLAIN_BATCH_SIZE):
        batch = picks[start : start + EXPLAIN_BATCH_SIZE]
        for item in batch:
            ensure_article_body(item)

        id_to_raw = {idx: item for idx, item in enumerate(batch, start=1)}
        packed = [
            {
                "id": idx,
                "title": item["title"][:220],
                "source": item["source"][:40],
                "text": condense_body(item.get("body") or ""),
            }
            for idx, item in id_to_raw.items()
        ]
        user_prompt = (
            "请逐条解读下面的新闻并返回 JSON（必须包含 items 数组；没有硬数字的输入 id 可省略）：\n"
            + json.dumps(packed, ensure_ascii=False, separators=(",", ":"))
        )
        parsed = call_llm_json(
            api_key, EXPLAIN_SYSTEM_PROMPT, user_prompt, EXPLAIN_MAX_TOKENS, "explain"
        )
        raw_list = parsed.get("items") if isinstance(parsed, dict) else parsed
        if not isinstance(raw_list, list):
            print(f"ERROR: [explain] batch starting at {start} returned no items")
            continue

        returned_ids: set[int] = set()
        for entry in raw_list:
            if not isinstance(entry, dict):
                continue
            try:
                entry_id = int(entry.get("id"))
            except (TypeError, ValueError):
                continue
            returned_ids.add(entry_id)
            raw_ref = id_to_raw.get(entry_id)
            if raw_ref is None:
                continue
            normalized = normalize_explained_item(entry, raw_ref)
            if normalized is not None:
                explained[raw_ref["key"]] = normalized
        omitted = [item["title"][:90] for idx, item in id_to_raw.items() if idx not in returned_ids]
        if omitted:
            print(f"WARN: [explain] LLM omitted {len(omitted)} input(s): {' | '.join(omitted)}")
    return explained


HEADLINE_SYSTEM_PROMPT = """你是财经快讯编辑，读者完全不懂金融。把输入的英文财经新闻标题逐条翻成中文大白话。
要求：
- 每条≤24字，保留关键数字、机构名和方向（涨/跌/加/减）
- 只翻译标题里有的信息，不许编造
- 只输出 JSON：{"items":[{"id":整数,"t":"中文标题"}]}"""


def translate_headlines(titles: list[str], api_key: str) -> dict[int, str]:
    """Translate a batch of English headlines to plain Chinese. Returns {1-based idx: text}."""
    if not titles:
        return {}
    packed = [
        {"id": idx, "title": title[:160]}
        for idx, title in enumerate(titles, start=1)
    ]
    user_prompt = (
        "把下面的标题翻成中文并返回 JSON：\n"
        + json.dumps(packed, ensure_ascii=False, separators=(",", ":"))
    )
    parsed = call_llm_json(api_key, HEADLINE_SYSTEM_PROMPT, user_prompt, HEADLINE_MAX_TOKENS, "headline")
    raw_list = parsed.get("items") if isinstance(parsed, dict) else parsed
    out: dict[int, str] = {}
    if isinstance(raw_list, list):
        for entry in raw_list:
            if not isinstance(entry, dict):
                continue
            try:
                idx = int(entry.get("id"))
            except (TypeError, ValueError):
                continue
            text = _clean_text(entry.get("t"), 30)
            if text:
                out[idx] = text
    return out


def build_headline_wire(
    raw_items: list[dict[str, Any]],
    final_items: list[dict[str, Any]],
    previous: dict[str, Any] | None,
    api_key: str | None,
    allow_fresh: bool = True,
) -> list[dict[str, Any]]:
    """Tier-2 wire: up to TIER2_MAX_HEADLINES extra headlines, translated to plain
    Chinese, sorted newest-first. Translations are cached by item key in the
    previous payload so steady-state cost is only the genuinely new headlines.
    Items whose translation is unavailable are dropped rather than shown in English.
    """
    briefing_keys = {item.get("key") for item in final_items}
    cached: dict[str, str] = {}
    for row in (previous or {}).get("headlines") or []:
        if isinstance(row, dict) and row.get("key") and row.get("title_zh"):
            cached[row["key"]] = row["title_zh"]

    pool: list[dict[str, Any]] = []
    seen_norm: set[str] = set()
    for item in sorted(raw_items, key=lambda x: x.get("ts") or 0, reverse=True):
        key = item.get("key")
        if not key or key in briefing_keys:
            continue
        norm = re.sub(r"[\W_]+", "", (item.get("title") or "").lower())[:36]
        if not norm or norm in seen_norm:
            continue
        seen_norm.add(norm)
        pool.append(item)
        if len(pool) >= TIER2_MAX_HEADLINES:
            break

    fresh: dict[str, str] = {}
    need = [item for item in pool if item["key"] not in cached]
    if need and api_key and allow_fresh:
        titles = [item["title"] for item in need]
        try:
            translated = translate_headlines(titles, api_key)
        except Exception as exc:
            print(f"WARN: [headline] translation failed: {exc}")
            translated = {}
        for item, idx in zip(need, range(1, len(need) + 1)):
            text = translated.get(idx)
            if text:
                fresh[item["key"]] = text

    rows: list[dict[str, Any]] = []
    for item in pool:
        title_zh = cached.get(item["key"]) or fresh.get(item["key"])
        if not title_zh:
            continue
        rows.append(
            {
                "key": item["key"],
                "title_zh": title_zh,
                "title": item["title"],
                "source": item["source"],
                "published_at": item["published_at"],
                "ts": int(item["ts"]),
                "ts_estimated": bool(item.get("ts_estimated", False)),
                "url": item["url"],
                "tag": item.get("tag") if item.get("tag") in ALLOWED_TAGS else "宏观",
            }
        )
    print(f"Headline wire: {len(rows)} rows ({len(fresh)} freshly translated, {len(pool) - len(need)} cached)")
    return rows


def build_fallback_items(raw_items: list[dict[str, Any]], limit: int = 15) -> list[dict[str, Any]]:
    fallback: list[dict[str, Any]] = []
    for entry in raw_items[:limit]:
        combined = f"{entry['title']} {entry.get('summary', '')}"
        fallback.append(
            {
                "key": entry["key"],
                "title": entry["title"],
                "title_zh": entry["title"],
                "what": entry.get("summary") or "",
                "facts": [],
                "logic": [],
                "takeaway": "",
                "summary_zh": entry.get("summary") or "未启用 AI 解读，当前展示英文一手原始快讯。",
                "ai_verdict": "",
                "impact": "中性",
                "affected_assets": infer_affected_assets(combined),
                "is_breaking": bool(entry.get("is_breaking", False)),
                "tag": entry.get("tag") if entry.get("tag") in ALLOWED_TAGS else "宏观",
                "source": entry["source"],
                "published_at": entry["published_at"],
                "ts": int(entry["ts"]),
                "url": entry["url"],
                "has_source_text": False,
            }
        )
    return fallback


REPORT_DIGEST_KEYWORDS = (
    "fomc", "federal reserve", "powell", "美联储", "利率决议",
    "ecb", "lagarde", "european central bank", "欧央行", "欧洲央行",
    "boj", "bank of japan", "ueda", "日本央行", "日央行",
    "nonfarm", "payrolls", "jobs report", "非农", "就业报告",
    "cpi", "consumer price", "pce", "personal consumption", "通胀", "核心pce",
    "retail sales", "美国零售", "零售销售",
    "ism", "manufacturing pmi", "pmi", "制造业",
    "lpr", "loan prime rate", "pboc", "社融", "新增贷款", "中国出口", "贸易顺差",
    "opec", "欧佩克", "原油报告",
    "korea exports", "韩国出口", "semiconductor sales", "半导体销售", "taiwan export orders", "外销订单",
)


def update_report_digests(
    previous_digests: list[dict[str, Any]] | None,
    ai_items: list[dict[str, Any]] | None,
    now_ts: float | None = None,
    retention_days: int = 10,
    max_items: int = 24,
) -> list[dict[str, Any]]:
    """Archive Tier-1 AI items related to major macro/industry reports for 10 days (0 extra tokens)."""
    now = float(now_ts if now_ts is not None else time.time())
    cutoff = now - retention_days * 86400
    merged: dict[str, dict[str, Any]] = {}

    for row in (previous_digests or []):
        if not isinstance(row, dict):
            continue
        ts = float(row.get("ts") or 0)
        if ts and ts < cutoff:
            continue
        k = str(row.get("key") or row.get("url") or row.get("title") or "").strip()
        if k:
            merged[k] = row

    for item in (ai_items or []):
        if not isinstance(item, dict):
            continue
        takeaway = str(item.get("takeaway") or item.get("summary_zh") or "").strip()
        facts = item.get("facts") if isinstance(item.get("facts"), list) else []
        if not takeaway and not facts:
            continue
        hay = " ".join(
            str(item.get(fld) or "") for fld in ("title", "title_zh", "what", "takeaway")
        ).lower()
        if not any(kw in hay for kw in REPORT_DIGEST_KEYWORDS):
            continue
        ts = float(item.get("ts") or now)
        if ts < cutoff:
            continue
        k = str(item.get("key") or item.get("url") or item.get("title") or "").strip()
        if not k:
            continue
        merged[k] = {
            "key": k,
            "title": item.get("title", ""),
            "title_zh": item.get("title_zh", ""),
            "takeaway": takeaway,
            "what": item.get("what", ""),
            "facts": facts[:3],
            "source": item.get("source", ""),
            "url": item.get("url", ""),
            "ts": int(ts),
        }

    ordered = sorted(merged.values(), key=lambda x: float(x.get("ts") or 0), reverse=True)
    return ordered[:max_items]



def build_news_payload(
    previous: dict[str, Any] | None = None,
    limit: int = MAX_PICKS,
) -> dict[str, Any] | None:
    """
    Build the news payload. Returns None when the previous payload should be kept
    as-is (nothing new to analyse, or the LLM failed and older analyses still exist).
    """
    raw_items = collect_raw_items()
    candidates = select_candidates(raw_items)
    prefetch_priority_bodies(candidates)
    signature = candidates_signature(candidates)
    api_key = os.environ.get("LLM_API_KEY", "").strip()

    reusable = (
        previous
        if previous
        and previous.get("engine") == ENGINE_VERSION
        and previous.get("ai_enabled")
        and previous.get("items")
        else None
    )
    force = os.environ.get("NEWS_FORCE", "").strip().lower() not in ("", "0", "false")

    today_str = datetime.now(BEIJING_TZ).strftime("%Y-%m-%d")
    prior_usage = (reusable or {}).get("llm_usage") or {}
    usage_today = (
        int(prior_usage.get("tokens") or 0)
        if isinstance(prior_usage, dict) and prior_usage.get("date") == today_str
        else 0
    )

    ai_items: list[dict[str, Any]] = []
    if not api_key or requests is None:
        print("Info: LLM_API_KEY not set; gracefully degrading to raw English primary feed.")
    elif not candidates:
        print("Warning: no fresh candidates collected from any source.")
    elif reusable and not force and reusable.get("candidates_sig") == signature and "headlines" in reusable:
        print("No new candidates since the last run; keeping the existing analyses.")
        return None
    else:
        print(f"LLM_API_KEY detected (len={len(api_key)}); running select -> explain pipeline...")
        covered_titles = [
            str(item.get("title_zh") or "").strip()
            for item in (reusable or {}).get("items", [])
            if isinstance(item, dict) and item.get("title_zh")
        ]
        selected_picks = select_picks(candidates, api_key, covered=covered_titles) or []
        picks, curated_backup_pool = split_primary_and_backup_picks(
            selected_picks,
            candidates,
            limit,
        )
        cache = {
            item["key"]: item
            for item in (reusable or {}).get("items", [])
            if isinstance(item, dict) and item.get("key")
        }
        to_explain = [p for p in picks if force or p["key"] not in cache]
        to_explain = apply_token_budget(to_explain, usage_today, LLM_DAILY_TOKEN_SOFT_CAP)
        print(
            f"{len(picks) - len(to_explain)} pick(s) reuse a cached analysis, "
            f"{len(to_explain)} need a new one"
        )
        explained = explain_picks(to_explain, api_key) if to_explain else {}
        ai_items = merge_valid_items(picks, explained, cache)

        backup_budget = 8 if backup_loop_enabled(usage_today, LLM_DAILY_TOKEN_SOFT_CAP) else 0
        if not backup_budget:
            print("[budget] daily cap reached; backup analysis loop disabled this run")
        attempted_backup_keys: set[str] = set()
        while len(ai_items) < limit and backup_budget > 0:
            missing = limit - len(ai_items)
            backup_slots = min(4, backup_budget, max(1, missing * 2))
            curated_keys = {item.get("key") for item in curated_backup_pool}
            backups: list[dict[str, Any]] = []
            for item in curated_backup_pool:
                key = item.get("key")
                if key in attempted_backup_keys or any(key == pick.get("key") for pick in picks):
                    continue
                backups.append(item)
                if len(backups) >= backup_slots:
                    break
            if len(backups) < backup_slots:
                backups.extend(
                    choose_backup_candidates(
                        candidates,
                        picks,
                        missing,
                        max_backups=backup_slots - len(backups),
                        excluded_keys=attempted_backup_keys | curated_keys,
                    )
                )
            if not backups:
                break
            attempted_backup_keys.update(item["key"] for item in backups)
            backup_budget -= len(backups)
            backup_titles = " | ".join(item["title"][:70] for item in backups)
            print(
                f"{missing} valid item(s) missing; trying {len(backups)} backup candidate(s): "
                f"{backup_titles}"
            )
            backup_explained = explain_picks(backups, api_key)
            ai_items.extend(merge_valid_items(backups, backup_explained, cache)[:missing])

    if ai_items:
        final_items = ai_items[:limit]
        ai_enabled = True
    elif reusable:
        print("WARN: AI pipeline produced nothing this run; keeping the previous analyses.")
        return None
    else:
        final_items = build_fallback_items(raw_items, limit=12)
        ai_enabled = False

    consumed_this_run = int(LLM_TOKEN_USAGE["prompt"] + LLM_TOKEN_USAGE["completion"])
    allow_fresh_headlines = (usage_today + consumed_this_run) < LLM_DAILY_TOKEN_SOFT_CAP
    if not allow_fresh_headlines:
        print("[budget] daily cap reached; headline wire serves cached translations only")
    headlines = build_headline_wire(
        raw_items, final_items, previous, api_key, allow_fresh=allow_fresh_headlines
    )

    updated_at = datetime.now(BEIJING_TZ).strftime("%Y-%m-%d %H:%M:%S")
    run_tokens = int(LLM_TOKEN_USAGE["prompt"] + LLM_TOKEN_USAGE["completion"])
    today_str = updated_at[:10]
    prior_usage = (reusable or {}).get("llm_usage")
    total_tokens = merge_token_usage(
        prior_usage if isinstance(prior_usage, dict) else None, run_tokens, today_str
    )
    if run_tokens:
        print(f"[budget] this run used ~{run_tokens} tokens; today's total ~{total_tokens}")
    prev_digests = previous.get("report_digests") if isinstance(previous, dict) else []
    report_digests = update_report_digests(
        prev_digests, final_items if ai_enabled else [], now_ts=time.time()
    )
    return {
        "engine": ENGINE_VERSION,
        "ai_enabled": ai_enabled,
        "updated_at": updated_at,
        "raw_count": len(raw_items),
        "count": len(final_items),
        "candidates_sig": signature,
        "llm_usage": {"date": today_str, "tokens": total_tokens},
        "headlines": headlines,
        "report_digests": report_digests,
        "items": final_items,
    }


def main() -> None:
    access_key = os.environ.get("APP_ACCESS_KEY", "").strip()
    previous = read_payload_envelope(NEWS_OUTPUT_PATH, access_key)
    payload = build_news_payload(previous)
    if payload is None:
        print(f"Left {NEWS_OUTPUT_PATH} unchanged")
        return

    encrypted = write_payload_envelope(NEWS_OUTPUT_PATH, payload, access_key)
    mode = "encrypted (AES-256-GCM)" if encrypted else "plain envelope"
    ai_tag = "AI-curated" if payload["ai_enabled"] else "raw-fallback"
    with_facts = sum(1 for item in payload["items"] if item.get("facts"))
    print(
        f"Successfully wrote {NEWS_OUTPUT_PATH} [{mode} | {ai_tag}] "
        f"({payload['count']} items from {payload['raw_count']} raw, "
        f"{with_facts} with verified source numbers)"
    )


if __name__ == "__main__":
    main()
