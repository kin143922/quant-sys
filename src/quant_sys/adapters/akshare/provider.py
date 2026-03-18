from __future__ import annotations

import importlib
import time
import warnings
from datetime import date
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

from quant_sys.core.errors import DependencyNotAvailableError
from quant_sys.data.normalization import (
    ensure_bar_schema,
    ensure_universe_schema,
    expand_universe_snapshot,
    merge_membership_into_bars,
    normalize_instrument_code,
    select_first_matching_column,
    to_akshare_symbol,
)
from quant_sys.data.providers import MarketDataProvider


class AkshareMarketDataProvider(MarketDataProvider):
    name = "akshare"

    def __init__(self, settings: Optional[Dict[str, Any]] = None) -> None:
        super().__init__(settings=settings)
        self.index_symbol = str(self.settings.get("index_symbol", "000300"))
        self.period = str(self.settings.get("period", "daily"))
        self.adjust = str(self.settings.get("adjust", "qfq"))
        self.timeout = self.settings.get("timeout")
        self.use_valuation = bool(self.settings.get("use_valuation", True))
        self.use_financials = bool(self.settings.get("use_financials", True))
        self.throttle_seconds = float(self.settings.get("throttle_seconds", 0.0))

    def sync(self, start: date, end: date) -> Tuple[pd.DataFrame, pd.DataFrame]:
        ak = self._load_akshare()
        instruments = self._load_universe_snapshot(ak)
        if not instruments:
            raise RuntimeError("AKShare returned an empty CSI 300 universe snapshot.")

        bars_frames: List[pd.DataFrame] = []
        for instrument in instruments:
            symbol = to_akshare_symbol(instrument)
            bar_frame = self._fetch_bar_frame(ak, symbol=symbol, start=start, end=end, instrument=instrument)
            if bar_frame.empty:
                continue
            if self.use_valuation:
                bar_frame = self._attach_valuation_series(ak, bar_frame, symbol, start, end)
            if self.use_financials:
                bar_frame = self._attach_financial_series(ak, bar_frame, symbol, start)
            bars_frames.append(bar_frame)
            self._throttle()

        if not bars_frames:
            raise RuntimeError("AKShare returned no market bars for the requested period.")

        bars = ensure_bar_schema(pd.concat(bars_frames, ignore_index=True))
        trade_dates = sorted(bars["trade_date"].dropna().unique().tolist())
        universe = expand_universe_snapshot(instruments, trade_dates, index_code="hs300")
        bars = merge_membership_into_bars(bars, universe)
        return bars, ensure_universe_schema(universe)

    def _load_akshare(self):
        if importlib.util.find_spec("akshare") is None:
            raise DependencyNotAvailableError(
                "akshare is not installed. Install the optional 'cn_data' extras to use this provider."
            )
        return importlib.import_module("akshare")

    def _load_universe_snapshot(self, ak) -> List[str]:
        last_error: Optional[Exception] = None
        universe_frame = pd.DataFrame()
        for loader_name in ("index_stock_cons_csindex", "index_stock_cons"):
            loader = getattr(ak, loader_name, None)
            if loader is None:
                continue
            try:
                universe_frame = loader(symbol=self.index_symbol)
                if not universe_frame.empty:
                    break
            except Exception as exc:
                last_error = exc
        if universe_frame.empty:
            if last_error is not None:
                raise RuntimeError(f"Failed to fetch CSI 300 constituents from AKShare: {last_error}") from last_error
            return []
        code_column = select_first_matching_column(universe_frame.columns, include_keywords=["代码"])
        if code_column is None:
            raise RuntimeError("AKShare universe response does not contain a stock code column.")
        instruments = [normalize_instrument_code(code) for code in universe_frame[code_column].dropna().astype(str).tolist()]
        return sorted(set(instruments))

    def _fetch_bar_frame(
        self,
        ak,
        *,
        symbol: str,
        start: date,
        end: date,
        instrument: str,
    ) -> pd.DataFrame:
        try:
            raw = ak.stock_zh_a_hist(
                symbol=symbol,
                period=self.period,
                start_date=start.strftime("%Y%m%d"),
                end_date=end.strftime("%Y%m%d"),
                adjust=self.adjust,
                timeout=self.timeout,
            )
        except Exception as exc:
            warnings.warn(f"AKShare bar fetch failed for {instrument}: {exc}", RuntimeWarning)
            return pd.DataFrame()
        if raw.empty:
            return pd.DataFrame()

        frame = raw.rename(
            columns={
                "日期": "trade_date",
                "开盘": "open",
                "最高": "high",
                "最低": "low",
                "收盘": "close",
                "成交量": "volume",
                "成交额": "amount",
                "换手率": "turnover_rate",
            }
        )
        frame["instrument"] = instrument
        frame["adj_factor"] = 1.0
        frame["is_suspended"] = 0
        frame["industry_code"] = pd.NA
        frame["index_member_hs300"] = 1
        frame["fund_roe_ttm"] = pd.NA
        frame["fund_pb"] = pd.NA
        frame["fund_pe_ttm"] = pd.NA
        frame["sentiment_heat"] = pd.NA
        return ensure_bar_schema(frame)

    def _attach_valuation_series(
        self,
        ak,
        frame: pd.DataFrame,
        symbol: str,
        start: date,
        end: date,
    ) -> pd.DataFrame:
        period = _baidu_period(start, end)
        enriched = frame.sort_values("trade_date").copy()
        for indicator, target_column in [("市净率", "fund_pb"), ("市盈率(TTM)", "fund_pe_ttm")]:
            try:
                valuation = ak.stock_zh_valuation_baidu(symbol=symbol, indicator=indicator, period=period)
            except Exception as exc:
                warnings.warn(f"AKShare valuation fetch failed for {symbol}/{indicator}: {exc}", RuntimeWarning)
                continue
            if valuation.empty:
                continue
            valuation = valuation.rename(columns={"date": "trade_date", "value": target_column})
            valuation["trade_date"] = pd.to_datetime(valuation["trade_date"])
            valuation[target_column] = pd.to_numeric(valuation[target_column], errors="coerce")
            valuation = valuation.dropna(subset=["trade_date"]).sort_values("trade_date").drop_duplicates(
                subset=["trade_date"],
                keep="last",
            )
            enriched = enriched.merge(valuation[["trade_date", target_column]], on="trade_date", how="left", suffixes=("", "_new"))
            new_column = f"{target_column}_new"
            if new_column in enriched.columns:
                enriched[target_column] = enriched[new_column].combine_first(enriched[target_column]).ffill()
                enriched = enriched.drop(columns=[new_column])
            self._throttle()
        return ensure_bar_schema(enriched)

    def _attach_financial_series(self, ak, frame: pd.DataFrame, symbol: str, start: date) -> pd.DataFrame:
        try:
            financials = ak.stock_financial_analysis_indicator(symbol=symbol, start_year=str(start.year))
        except Exception as exc:
            warnings.warn(f"AKShare financial indicator fetch failed for {symbol}: {exc}", RuntimeWarning)
            return frame
        if financials.empty:
            return frame

        date_column = "日期" if "日期" in financials.columns else select_first_matching_column(financials.columns, ["日期"])
        roe_column = select_first_matching_column(financials.columns, ["净资产收益率"], exclude_keywords=["扣除"])
        if roe_column is None:
            roe_column = select_first_matching_column(financials.columns, ["ROE"])
        if date_column is None or roe_column is None:
            return frame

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
            return frame
        enriched = pd.merge_asof(
            frame.sort_values("trade_date"),
            roe_frame,
            on="trade_date",
            direction="backward",
        )
        enriched["fund_roe_ttm"] = enriched["fund_roe_ttm_new"].combine_first(enriched["fund_roe_ttm"])
        enriched = enriched.drop(columns=["fund_roe_ttm_new"])
        return ensure_bar_schema(enriched)

    def _throttle(self) -> None:
        if self.throttle_seconds > 0:
            time.sleep(self.throttle_seconds)


def _baidu_period(start: date, end: date) -> str:
    years = max((end - start).days / 365.25, 0)
    if years <= 1:
        return "近一年"
    if years <= 3:
        return "近三年"
    if years <= 5:
        return "近五年"
    if years <= 10:
        return "近十年"
    return "全部"
