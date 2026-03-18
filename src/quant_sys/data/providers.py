from __future__ import annotations

import math
import random
from abc import ABC, abstractmethod
from datetime import date
from typing import Any, Dict, Optional, Tuple

import pandas as pd

from quant_sys.data.normalization import ensure_bar_schema, ensure_universe_schema


class MarketDataProvider(ABC):
    name: str

    def __init__(self, settings: Optional[Dict[str, Any]] = None) -> None:
        self.settings = settings or {}

    @abstractmethod
    def sync(self, start: date, end: date) -> Tuple[pd.DataFrame, pd.DataFrame]:
        """Fetch or generate market bars and universe membership."""


class DemoMarketDataProvider(MarketDataProvider):
    name = "demo"

    def sync(self, start: date, end: date) -> Tuple[pd.DataFrame, pd.DataFrame]:
        trade_dates = pd.bdate_range(start=start, end=end)
        if trade_dates.empty:
            raise ValueError("No business dates found in the requested range.")

        rng = random.Random(42)
        industries = [
            "BANK",
            "TECH",
            "INDUSTRIAL",
            "CONSUMER",
            "HEALTHCARE",
            "ENERGY",
        ]
        instruments = [
            "SH600000",
            "SH600036",
            "SH600519",
            "SH600887",
            "SH601318",
            "SH601398",
            "SZ000001",
            "SZ000333",
            "SZ000651",
            "SZ002415",
            "SZ300750",
            "SH688111",
        ]
        bars = []
        universe = []
        for idx, instrument in enumerate(instruments):
            prev_close = 8.0 + idx * 2.2
            drift = 0.0007 + (idx % 4) * 0.0002
            industry = industries[idx % len(industries)]
            roe = 0.10 + (idx % 6) * 0.03
            pb = 0.9 + (idx % 7) * 0.4
            for offset, trade_date in enumerate(trade_dates):
                day_shock = rng.uniform(-0.018, 0.018) + drift
                close = max(3.5, prev_close * (1 + day_shock))
                open_price = max(3.5, prev_close * (1 + rng.uniform(-0.01, 0.01)))
                high = max(open_price, close) * (1 + rng.uniform(0.0, 0.015))
                low = min(open_price, close) * (1 - rng.uniform(0.0, 0.015))
                volume = int(900_000 + (idx * 30_000) + abs(day_shock) * 4_000_000 + rng.randint(0, 120_000))
                turnover_rate = round(0.6 + (idx % 5) * 0.25 + abs(day_shock) * 15, 4)
                sentiment_heat = round(0.45 + math.sin(offset / 9 + idx) * 0.12 + rng.uniform(-0.03, 0.03), 4)
                bars.append(
                    {
                        "trade_date": trade_date.date().isoformat(),
                        "instrument": instrument,
                        "open": round(open_price, 4),
                        "high": round(high, 4),
                        "low": round(low, 4),
                        "close": round(close, 4),
                        "volume": volume,
                        "amount": round(close * volume, 2),
                        "adj_factor": 1.0,
                        "is_suspended": 0,
                        "limit_up": round(prev_close * 1.10, 4),
                        "limit_down": round(prev_close * 0.90, 4),
                        "industry_code": industry,
                        "index_member_hs300": 1,
                        "fund_roe_ttm": round(roe + rng.uniform(-0.02, 0.02), 4),
                        "fund_pb": round(max(0.6, pb + rng.uniform(-0.1, 0.12)), 4),
                        "fund_pe_ttm": round(max(5.0, 10 + idx * 2.3 + rng.uniform(-2.0, 3.0)), 4),
                        "turnover_rate": turnover_rate,
                        "sentiment_heat": sentiment_heat,
                    }
                )
                universe.append(
                    {
                        "trade_date": trade_date.date().isoformat(),
                        "index_code": "hs300",
                        "instrument": instrument,
                        "is_member": 1,
                    }
                )
                prev_close = close
        bars_df = ensure_bar_schema(pd.DataFrame(bars))
        universe_df = ensure_universe_schema(pd.DataFrame(universe))
        return bars_df, universe_df
