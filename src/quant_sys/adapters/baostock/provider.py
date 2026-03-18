from __future__ import annotations

import importlib
import time
import warnings
from datetime import date
from typing import Any, Dict, Optional, Tuple

import pandas as pd

from quant_sys.core.errors import DependencyNotAvailableError
from quant_sys.data.normalization import (
    ensure_bar_schema,
    ensure_universe_schema,
    merge_membership_into_bars,
    normalize_instrument_code,
    select_first_matching_column,
    to_akshare_symbol,
    to_baostock_symbol,
)
from quant_sys.data.providers import MarketDataProvider


BAOSTOCK_HISTORY_FIELDS = ",".join(
    [
        "date",
        "code",
        "open",
        "high",
        "low",
        "close",
        "preclose",
        "volume",
        "amount",
        "turn",
        "tradestatus",
        "pctChg",
        "peTTM",
        "pbMRQ",
        "psTTM",
        "pcfNcfTTM",
        "isST",
    ]
)


class BaoStockMarketDataProvider(MarketDataProvider):
    name = "baostock"

    def __init__(self, settings: Optional[Dict[str, Any]] = None) -> None:
        super().__init__(settings=settings)
        self.adjustflag = str(self.settings.get("adjustflag", "2"))
        self.use_akshare_financials = bool(self.settings.get("use_akshare_financials", False))
        self.throttle_seconds = float(self.settings.get("throttle_seconds", 0.0))

    def sync(self, start: date, end: date) -> Tuple[pd.DataFrame, pd.DataFrame]:
        bs = self._load_baostock()
        with _BaoStockSession(bs):
            trade_dates = self._fetch_trade_dates(bs, start, end)
            universe = self._fetch_universe(bs, trade_dates)
            if universe.empty:
                raise RuntimeError("BaoStock returned an empty CSI 300 universe for the requested period.")

            instruments = sorted(universe["instrument"].unique().tolist())
            bar_frames = []
            for instrument in instruments:
                history = self._fetch_history(bs, instrument=instrument, start=start, end=end)
                if history.empty:
                    continue
                bar_frames.append(history)
                self._throttle()

        if not bar_frames:
            raise RuntimeError("BaoStock returned no market bars for the requested period.")

        bars = ensure_bar_schema(pd.concat(bar_frames, ignore_index=True))
        if self.use_akshare_financials:
            bars = self._attach_akshare_financials(bars)
        bars = merge_membership_into_bars(bars, universe)
        return bars, universe

    def _load_baostock(self):
        if importlib.util.find_spec("baostock") is None:
            raise DependencyNotAvailableError(
                "baostock is not installed. Install the optional 'cn_data' extras to use this provider."
            )
        return importlib.import_module("baostock")

    def _load_akshare(self):
        if importlib.util.find_spec("akshare") is None:
            return None
        return importlib.import_module("akshare")

    def _fetch_trade_dates(self, bs, start: date, end: date) -> list[pd.Timestamp]:
        result = bs.query_trade_dates(start_date=start.isoformat(), end_date=end.isoformat())
        frame = _resultset_to_frame(result)
        if frame.empty:
            return []
        frame = frame[frame["is_trading_day"] == "1"]
        frame["calendar_date"] = pd.to_datetime(frame["calendar_date"])
        return frame["calendar_date"].tolist()

    def _fetch_universe(self, bs, trade_dates: list[pd.Timestamp]) -> pd.DataFrame:
        rows = []
        for trade_date in trade_dates:
            result = bs.query_hs300_stocks(date=pd.Timestamp(trade_date).date().isoformat())
            frame = _resultset_to_frame(result)
            if frame.empty:
                self._throttle()
                continue
            code_column = "code" if "code" in frame.columns else select_first_matching_column(frame.columns, ["code"])
            date_column = "date" if "date" in frame.columns else select_first_matching_column(frame.columns, ["date"])
            if code_column is None:
                self._throttle()
                continue
            if date_column is None:
                frame["trade_date"] = pd.Timestamp(trade_date)
            else:
                frame["trade_date"] = pd.to_datetime(frame[date_column])
            for code in frame[code_column].dropna().tolist():
                rows.append(
                    {
                        "trade_date": pd.Timestamp(trade_date),
                        "index_code": "hs300",
                        "instrument": normalize_instrument_code(code),
                        "is_member": 1,
                    }
                )
            self._throttle()
        return ensure_universe_schema(pd.DataFrame(rows))

    def _fetch_history(self, bs, *, instrument: str, start: date, end: date) -> pd.DataFrame:
        result = bs.query_history_k_data_plus(
            to_baostock_symbol(instrument),
            BAOSTOCK_HISTORY_FIELDS,
            start_date=start.isoformat(),
            end_date=end.isoformat(),
            frequency="d",
            adjustflag=self.adjustflag,
        )
        frame = _resultset_to_frame(result)
        if frame.empty:
            return pd.DataFrame()

        frame["trade_date"] = pd.to_datetime(frame["date"])
        frame["instrument"] = frame["code"].map(normalize_instrument_code)
        rename_map = {
            "turn": "turnover_rate",
            "peTTM": "fund_pe_ttm",
            "pbMRQ": "fund_pb",
        }
        frame = frame.rename(columns=rename_map)
        for column in [
            "open",
            "high",
            "low",
            "close",
            "preclose",
            "volume",
            "amount",
            "turnover_rate",
            "fund_pe_ttm",
            "fund_pb",
        ]:
            frame[column] = pd.to_numeric(frame[column], errors="coerce")
        frame["adj_factor"] = 1.0
        frame["is_suspended"] = frame["tradestatus"].fillna("0").astype(str).ne("1").astype(int)
        frame["limit_up"] = frame["preclose"] * 1.10
        frame["limit_down"] = frame["preclose"] * 0.90
        frame["industry_code"] = pd.NA
        frame["index_member_hs300"] = 0
        frame["fund_roe_ttm"] = pd.NA
        frame["sentiment_heat"] = pd.NA
        return ensure_bar_schema(frame)

    def _attach_akshare_financials(self, bars: pd.DataFrame) -> pd.DataFrame:
        ak = self._load_akshare()
        if ak is None:
            return bars
        enriched_frames = []
        for instrument, group in bars.groupby("instrument", sort=False):
            symbol = to_akshare_symbol(instrument)
            try:
                financials = ak.stock_financial_analysis_indicator(
                    symbol=symbol,
                    start_year=str(pd.Timestamp(group["trade_date"].min()).year),
                )
            except Exception as exc:
                warnings.warn(f"AKShare financial enrichment failed for {instrument}: {exc}", RuntimeWarning)
                enriched_frames.append(group)
                self._throttle()
                continue
            if financials.empty:
                enriched_frames.append(group)
                self._throttle()
                continue

            date_column = "日期" if "日期" in financials.columns else select_first_matching_column(financials.columns, ["日期"])
            roe_column = select_first_matching_column(financials.columns, ["净资产收益率"], exclude_keywords=["扣除"])
            if roe_column is None:
                roe_column = select_first_matching_column(financials.columns, ["ROE"])
            if date_column is None or roe_column is None:
                enriched_frames.append(group)
                self._throttle()
                continue

            roe_frame = financials[[date_column, roe_column]].rename(
                columns={date_column: "trade_date", roe_column: "fund_roe_ttm_new"}
            )
            roe_frame["trade_date"] = pd.to_datetime(roe_frame["trade_date"], errors="coerce")
            roe_frame["fund_roe_ttm_new"] = pd.to_numeric(roe_frame["fund_roe_ttm_new"], errors="coerce")
            roe_frame = roe_frame.dropna(subset=["trade_date"]).sort_values("trade_date").drop_duplicates(
                subset=["trade_date"],
                keep="last",
            )
            if roe_frame.empty:
                enriched_frames.append(group)
                self._throttle()
                continue
            merged = pd.merge_asof(
                group.sort_values("trade_date"),
                roe_frame,
                on="trade_date",
                direction="backward",
            )
            merged["fund_roe_ttm"] = merged["fund_roe_ttm_new"].combine_first(merged["fund_roe_ttm"])
            merged = merged.drop(columns=["fund_roe_ttm_new"])
            enriched_frames.append(merged)
            self._throttle()
        return ensure_bar_schema(pd.concat(enriched_frames, ignore_index=True))

    def _throttle(self) -> None:
        if self.throttle_seconds > 0:
            time.sleep(self.throttle_seconds)


class _BaoStockSession:
    def __init__(self, module) -> None:
        self.module = module

    def __enter__(self):
        result = self.module.login()
        if getattr(result, "error_code", "") != "0":
            raise RuntimeError(f"BaoStock login failed: {result.error_code} {result.error_msg}")
        return self.module

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        try:
            self.module.logout()
        except Exception:
            return None
        return None


def _resultset_to_frame(result) -> pd.DataFrame:
    error_code = getattr(result, "error_code", "")
    if error_code not in {"", "0"}:
        raise RuntimeError(f"BaoStock query failed: {error_code} {getattr(result, 'error_msg', '')}")
    rows = []
    while getattr(result, "error_code", "") == "0" and result.next():
        rows.append(result.get_row_data())
    return pd.DataFrame(rows, columns=getattr(result, "fields", []))
