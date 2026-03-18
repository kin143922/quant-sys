from __future__ import annotations

from typing import List

import pandas as pd

from quant_sys.core.domain import BacktestSettings, FactorEvaluationResult


class FactorEvaluator:
    def __init__(self, settings: BacktestSettings) -> None:
        self.settings = settings

    def evaluate(
        self,
        factor_name: str,
        factor_values: pd.DataFrame,
        bars: pd.DataFrame,
    ) -> FactorEvaluationResult:
        factor_values = factor_values.copy()
        bars = bars.copy()
        factor_values["trade_date"] = pd.to_datetime(factor_values["trade_date"])
        bars["trade_date"] = pd.to_datetime(bars["trade_date"])
        bars = bars.sort_values(["instrument", "trade_date"])
        calendar = _trade_calendar(bars["trade_date"])
        rebal_dates = _rebalance_dates(factor_values["trade_date"], self.settings.rebalance_frequency)

        rank_ics: List[float] = []
        coverages: List[float] = []
        spreads: List[float] = []
        sample_count = 0
        for index, decision_date in enumerate(rebal_dates[:-1]):
            entry_date = _shift_trade_date(calendar, decision_date, self.settings.execution_delay_bars)
            exit_signal_date = rebal_dates[index + 1]
            exit_date = _shift_trade_date(calendar, exit_signal_date, self.settings.execution_delay_bars)
            if entry_date is None or exit_date is None:
                continue

            cross_section = factor_values[factor_values["trade_date"] == decision_date].copy()
            if cross_section.empty:
                continue

            entry_prices = bars[bars["trade_date"] == entry_date][["instrument", self.settings.execution_price_field]].rename(
                columns={self.settings.execution_price_field: "entry_price"}
            )
            exit_prices = bars[bars["trade_date"] == exit_date][["instrument", self.settings.execution_price_field]].rename(
                columns={self.settings.execution_price_field: "exit_price"}
            )
            current = cross_section.merge(entry_prices, on="instrument", how="left").merge(
                exit_prices,
                on="instrument",
                how="left",
            )
            current["future_return"] = current["exit_price"] / current["entry_price"] - 1
            current = current.dropna(subset=["value", "future_return", "entry_price", "exit_price"]).copy()
            current = current[(current["entry_price"] > 0) & (current["exit_price"] > 0)]
            if len(current) < 3:
                continue
            sample_count += len(current)
            coverages.append(len(current) / max(len(cross_section), 1))
            rank_ic = current["value"].rank(method="average").corr(current["future_return"].rank(method="average"))
            rank_ics.append(0.0 if pd.isna(rank_ic) else float(rank_ic))
            current = current.sort_values("value")
            bucket_size = max(1, len(current) // 5)
            bottom = current.head(bucket_size)["future_return"].mean()
            top = current.tail(bucket_size)["future_return"].mean()
            spreads.append(float(top - bottom))

        mean_rank_ic = float(sum(rank_ics) / len(rank_ics)) if rank_ics else 0.0
        coverage = float(sum(coverages) / len(coverages)) if coverages else 0.0
        quantile_spread = float(sum(spreads) / len(spreads)) if spreads else 0.0
        return FactorEvaluationResult(
            factor_name=factor_name,
            mean_rank_ic=round(mean_rank_ic, 6),
            coverage=round(coverage, 6),
            quantile_spread=round(quantile_spread, 6),
            sample_count=sample_count,
            rebalance_dates=len(rebal_dates),
            notes=(
                "Weekly cross-sectional evaluation. "
                "Signals are sampled on the rebalance date and validated using next-trading-day "
                f"{self.settings.execution_price_field} to next rebalance {self.settings.execution_price_field} returns."
            ),
        )


def _rebalance_dates(trade_dates: pd.Series, frequency: str) -> list[pd.Timestamp]:
    dates = pd.Series(pd.to_datetime(trade_dates).dropna().sort_values().unique())
    if dates.empty:
        return []
    grouped = dates.groupby(dates.dt.to_period(frequency))
    return [pd.Timestamp(value) for value in grouped.max().tolist()]


def _trade_calendar(trade_dates: pd.Series) -> list[pd.Timestamp]:
    return [pd.Timestamp(item) for item in pd.Series(pd.to_datetime(trade_dates).dropna().sort_values().unique()).tolist()]


def _shift_trade_date(calendar: list[pd.Timestamp], current_date: pd.Timestamp, offset: int) -> pd.Timestamp | None:
    if offset < 0:
        raise ValueError("offset must be non-negative")
    lookup = {value: index for index, value in enumerate(calendar)}
    position = lookup.get(pd.Timestamp(current_date))
    if position is None:
        return None
    shifted = position + offset
    if shifted >= len(calendar):
        return None
    return pd.Timestamp(calendar[shifted])
