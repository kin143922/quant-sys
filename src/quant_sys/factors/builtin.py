from __future__ import annotations

import pandas as pd

from quant_sys.factors.base import Factor


def _ordered(bars: pd.DataFrame) -> pd.DataFrame:
    frame = bars.copy()
    frame["trade_date"] = pd.to_datetime(frame["trade_date"])
    return frame.sort_values(["instrument", "trade_date"]).reset_index(drop=True)


class Momentum20dFactor(Factor):
    def __init__(self) -> None:
        super().__init__(
            name="momentum_20d",
            description="20-day price momentum",
            dependencies=["close"],
        )

    def compute(self, bars: pd.DataFrame) -> pd.DataFrame:
        frame = _ordered(bars)
        frame["value"] = frame.groupby("instrument")["close"].pct_change(20)
        return frame[["trade_date", "instrument", "value"]].dropna().reset_index(drop=True)


class Reversal5dFactor(Factor):
    def __init__(self) -> None:
        super().__init__(
            name="reversal_5d",
            description="5-day reversal factor",
            dependencies=["close"],
        )

    def compute(self, bars: pd.DataFrame) -> pd.DataFrame:
        frame = _ordered(bars)
        frame["value"] = -frame.groupby("instrument")["close"].pct_change(5)
        return frame[["trade_date", "instrument", "value"]].dropna().reset_index(drop=True)


class Volatility20dFactor(Factor):
    def __init__(self) -> None:
        super().__init__(
            name="volatility_20d",
            description="20-day rolling volatility",
            dependencies=["close"],
        )

    def compute(self, bars: pd.DataFrame) -> pd.DataFrame:
        frame = _ordered(bars)
        returns = frame.groupby("instrument")["close"].pct_change()
        frame["value"] = returns.groupby(frame["instrument"]).rolling(20).std().reset_index(level=0, drop=True)
        return frame[["trade_date", "instrument", "value"]].dropna().reset_index(drop=True)


class Turnover20dFactor(Factor):
    def __init__(self) -> None:
        super().__init__(
            name="turnover_20d",
            description="20-day rolling turnover rate mean",
            dependencies=["turnover_rate"],
        )

    def compute(self, bars: pd.DataFrame) -> pd.DataFrame:
        frame = _ordered(bars)
        frame["value"] = (
            frame.groupby("instrument")["turnover_rate"]
            .rolling(20)
            .mean()
            .reset_index(level=0, drop=True)
        )
        return frame[["trade_date", "instrument", "value"]].dropna().reset_index(drop=True)


class ValuePbFactor(Factor):
    def __init__(self) -> None:
        super().__init__(
            name="value_pb",
            description="Raw PB factor, lower is cheaper",
            dependencies=["fund_pb"],
        )

    def compute(self, bars: pd.DataFrame) -> pd.DataFrame:
        frame = _ordered(bars)
        frame["value"] = frame["fund_pb"]
        return frame[["trade_date", "instrument", "value"]].dropna().reset_index(drop=True)


class QualityRoeFactor(Factor):
    def __init__(self) -> None:
        super().__init__(
            name="quality_roe",
            description="ROE quality factor",
            dependencies=["fund_roe_ttm"],
        )

    def compute(self, bars: pd.DataFrame) -> pd.DataFrame:
        frame = _ordered(bars)
        frame["value"] = frame["fund_roe_ttm"]
        return frame[["trade_date", "instrument", "value"]].dropna().reset_index(drop=True)
