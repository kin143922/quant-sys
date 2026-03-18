from __future__ import annotations

from typing import Iterable, Optional, Sequence

import pandas as pd


STANDARD_BAR_COLUMNS = [
    "trade_date",
    "instrument",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "amount",
    "adj_factor",
    "is_suspended",
    "limit_up",
    "limit_down",
    "industry_code",
    "index_member_hs300",
    "fund_roe_ttm",
    "fund_pb",
    "fund_pe_ttm",
    "turnover_rate",
    "sentiment_heat",
]

STANDARD_UNIVERSE_COLUMNS = [
    "trade_date",
    "index_code",
    "instrument",
    "is_member",
]

STANDARD_FACTOR_COLUMNS = [
    "trade_date",
    "instrument",
    "value",
]


def normalize_instrument_code(raw_code: str) -> str:
    raw = str(raw_code or "").strip().upper()
    if not raw:
        raise ValueError("Instrument code cannot be empty.")

    if raw.endswith((".SH", ".SZ", ".BJ")):
        digits, exchange = raw.split(".")
        return f"{exchange}{digits.zfill(6)}"

    if "." in raw:
        left, right = raw.split(".", 1)
        if left in {"SH", "SS", "SZ", "BJ"}:
            exchange = "SH" if left in {"SH", "SS"} else left
            return f"{exchange}{right.zfill(6)}"
        if right in {"SH", "SZ", "BJ"}:
            return f"{right}{left.zfill(6)}"

    digits = "".join(ch for ch in raw if ch.isdigit())
    if len(digits) != 6:
        raise ValueError(f"Unsupported instrument format: {raw_code}")
    return f"{_infer_exchange(digits)}{digits}"


def to_akshare_symbol(instrument: str) -> str:
    return normalize_instrument_code(instrument)[2:]


def to_baostock_symbol(instrument: str) -> str:
    normalized = normalize_instrument_code(instrument)
    exchange = normalized[:2].lower()
    code = normalized[2:]
    return f"{exchange}.{code}"


def ensure_bar_schema(frame: pd.DataFrame) -> pd.DataFrame:
    normalized = frame.copy()
    defaults = {
        "adj_factor": 1.0,
        "is_suspended": 0,
        "limit_up": pd.NA,
        "limit_down": pd.NA,
        "industry_code": pd.NA,
        "index_member_hs300": 0,
        "fund_roe_ttm": pd.NA,
        "fund_pb": pd.NA,
        "fund_pe_ttm": pd.NA,
        "turnover_rate": pd.NA,
        "sentiment_heat": pd.NA,
    }
    for column in STANDARD_BAR_COLUMNS:
        if column not in normalized.columns:
            normalized[column] = defaults.get(column, pd.NA)

    normalized["trade_date"] = pd.to_datetime(normalized["trade_date"])
    numeric_columns = [
        "open",
        "high",
        "low",
        "close",
        "volume",
        "amount",
        "adj_factor",
        "limit_up",
        "limit_down",
        "index_member_hs300",
        "fund_roe_ttm",
        "fund_pb",
        "fund_pe_ttm",
        "turnover_rate",
        "sentiment_heat",
    ]
    for column in numeric_columns:
        normalized[column] = pd.to_numeric(normalized[column], errors="coerce")
    normalized["is_suspended"] = pd.to_numeric(normalized["is_suspended"], errors="coerce").fillna(0).astype(int)
    normalized["instrument"] = normalized["instrument"].map(normalize_instrument_code)
    normalized = normalized.sort_values(["instrument", "trade_date"]).reset_index(drop=True)

    previous_close = normalized.groupby("instrument")["close"].shift(1)
    normalized["limit_up"] = normalized["limit_up"].fillna(previous_close * 1.10)
    normalized["limit_down"] = normalized["limit_down"].fillna(previous_close * 0.90)
    normalized["index_member_hs300"] = normalized["index_member_hs300"].fillna(0).astype(int)
    return normalized[STANDARD_BAR_COLUMNS]


def ensure_universe_schema(frame: pd.DataFrame) -> pd.DataFrame:
    normalized = frame.copy()
    for column in STANDARD_UNIVERSE_COLUMNS:
        if column not in normalized.columns:
            normalized[column] = pd.NA
    normalized["trade_date"] = pd.to_datetime(normalized["trade_date"])
    normalized["instrument"] = normalized["instrument"].map(normalize_instrument_code)
    normalized["index_code"] = normalized["index_code"].fillna("hs300")
    normalized["is_member"] = pd.to_numeric(normalized["is_member"], errors="coerce").fillna(1).astype(int)
    normalized = normalized.sort_values(["trade_date", "instrument"]).drop_duplicates(
        subset=["trade_date", "index_code", "instrument"],
        keep="last",
    )
    return normalized[STANDARD_UNIVERSE_COLUMNS].reset_index(drop=True)


def ensure_factor_schema(frame: pd.DataFrame) -> pd.DataFrame:
    normalized = frame.copy()
    normalized["trade_date"] = pd.to_datetime(normalized["trade_date"])
    normalized["instrument"] = normalized["instrument"].map(normalize_instrument_code)
    normalized["value"] = pd.to_numeric(normalized["value"], errors="coerce")
    return normalized[STANDARD_FACTOR_COLUMNS].dropna(subset=["trade_date", "instrument"]).sort_values(
        ["trade_date", "instrument"]
    )


def merge_membership_into_bars(bars: pd.DataFrame, universe: pd.DataFrame) -> pd.DataFrame:
    membership = universe[["trade_date", "instrument", "is_member"]].rename(
        columns={"is_member": "index_member_hs300"}
    )
    merged = bars.merge(membership, on=["trade_date", "instrument"], how="left", suffixes=("", "_universe"))
    if "index_member_hs300_universe" in merged.columns:
        merged["index_member_hs300"] = merged["index_member_hs300_universe"].fillna(merged["index_member_hs300"])
        merged = merged.drop(columns=["index_member_hs300_universe"])
    merged["index_member_hs300"] = merged["index_member_hs300"].fillna(0).astype(int)
    return ensure_bar_schema(merged)


def expand_universe_snapshot(
    instruments: Sequence[str],
    trade_dates: Iterable[pd.Timestamp],
    index_code: str = "hs300",
) -> pd.DataFrame:
    rows = []
    normalized_instruments = [normalize_instrument_code(item) for item in instruments]
    for trade_date in pd.to_datetime(list(trade_dates)):
        for instrument in normalized_instruments:
            rows.append(
                {
                    "trade_date": trade_date,
                    "index_code": index_code,
                    "instrument": instrument,
                    "is_member": 1,
                }
            )
    return ensure_universe_schema(pd.DataFrame(rows))


def select_first_matching_column(
    columns: Iterable[str],
    include_keywords: Sequence[str],
    exclude_keywords: Optional[Sequence[str]] = None,
) -> Optional[str]:
    exclude_keywords = tuple(item.upper() for item in (exclude_keywords or []))
    for column in columns:
        upper = str(column).upper()
        if all(keyword.upper() in upper for keyword in include_keywords) and not any(
            keyword in upper for keyword in exclude_keywords
        ):
            return str(column)
    return None


def _infer_exchange(code: str) -> str:
    if code.startswith(("5", "6", "9")):
        return "SH"
    if code.startswith(("0", "1", "2", "3")):
        return "SZ"
    if code.startswith(("4", "8")):
        return "BJ"
    if code.startswith("688"):
        return "SH"
    return "SZ"
