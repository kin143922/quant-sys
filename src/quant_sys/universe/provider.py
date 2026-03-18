from __future__ import annotations

from typing import List

import pandas as pd

from quant_sys.data.storage import DataCatalog


class Hs300UniverseProvider:
    def __init__(self, catalog: DataCatalog) -> None:
        self.catalog = catalog

    def get_members(self, trade_date: pd.Timestamp, index_code: str = "hs300") -> List[str]:
        frame = self.catalog.load_universe(index_code=index_code)
        current = frame[frame["trade_date"] == pd.Timestamp(trade_date)]
        if current.empty:
            available_dates = sorted(frame["trade_date"].unique().tolist())
            if not available_dates:
                return []
            fallback_candidates = [candidate for candidate in available_dates if candidate <= pd.Timestamp(trade_date)]
            if not fallback_candidates:
                fallback_date = available_dates[0]
            else:
                fallback_date = fallback_candidates[-1]
            current = frame[frame["trade_date"] == fallback_date]
        return sorted(current[current["is_member"] == 1]["instrument"].unique().tolist())
