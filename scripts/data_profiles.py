"""Dual-track data source profiles for MarcoBubble (personal vs. commercial-compliant)."""

from __future__ import annotations

import os

VALID_MODES = {"personal", "commercial"}

# FRED series that require explicit third-party commercial pre-approval (ICE BofA, CBOE, S&P DJI)
COMMERCIAL_FRED_BLOCKLIST: set[str] = {
    "BAMLH0A0HYM2",
    "VIXCLS",
    "SP500",
}

# Map personal Yahoo futures / HK tickers to 100% US-listed ETF proxies (Tiingo Startup compatible)
COMMERCIAL_SYMBOL_MAP: dict[str, str] = {
    "3033.HK": "KWEB",
    "CL=F": "USO",
    "BZ=F": "BNO",
    "NG=F": "UNG",
    "HG=F": "CPER",
    "SI=F": "SLV",
    "ZN=F": "IEF",
    "DX-Y.NYB": "UUP",
}


def get_data_mode(override: str | None = None) -> str:
    raw = (override if override is not None else os.environ.get("MARCOBUBBLE_DATA_MODE", "personal")).strip().lower()
    return raw if raw in VALID_MODES else "personal"


def is_fred_allowed(series_id: str, mode: str | None = None) -> bool:
    active = get_data_mode(mode)
    if active == "commercial" and series_id.upper() in COMMERCIAL_FRED_BLOCKLIST:
        return False
    return True


def resolve_symbol(symbol: str, mode: str | None = None) -> str:
    active = get_data_mode(mode)
    if active == "commercial":
        return COMMERCIAL_SYMBOL_MAP.get(symbol, symbol)
    return symbol
