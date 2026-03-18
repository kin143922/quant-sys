from __future__ import annotations

from dataclasses import asdict
from typing import Dict, List, Sequence, Tuple

import pandas as pd

from quant_sys.core.domain import BacktestSettings, FactorSpec


class PortfolioConstructor:
    def __init__(self, settings: BacktestSettings, factor_specs: Sequence[FactorSpec]) -> None:
        self.settings = settings
        self.factor_specs = [spec for spec in factor_specs if spec.enabled]

    def build_scores(
        self,
        trade_date: pd.Timestamp,
        bars: pd.DataFrame,
        factor_frames: Dict[str, pd.DataFrame],
        universe: List[str],
    ) -> pd.DataFrame:
        snapshot = bars[bars["trade_date"] == pd.Timestamp(trade_date)].copy()
        if universe:
            snapshot = snapshot[snapshot["instrument"].isin(universe)]
        snapshot = snapshot[["instrument", "close", "industry_code", "fund_pb", "fund_roe_ttm", "sentiment_heat"]]
        merged = snapshot.copy()
        for spec in self.factor_specs:
            factor_frame = factor_frames[spec.name].copy()
            factor_frame = factor_frame[factor_frame["trade_date"] == pd.Timestamp(trade_date)][["instrument", "value"]]
            factor_frame = factor_frame.rename(columns={"value": spec.name})
            merged = merged.merge(factor_frame, on="instrument", how="left")
        if merged.empty:
            return merged
        score_columns = []
        for spec in self.factor_specs:
            column = spec.name
            if column not in merged:
                continue
            mean = merged[column].mean()
            std = merged[column].std(ddof=0)
            normalized = 0.0 if std == 0 or pd.isna(std) else (merged[column] - mean) / std
            score_column = f"{column}_z"
            merged[score_column] = normalized
            score_columns.append((score_column, spec.weight))
        merged["score"] = 0.0
        for score_column, weight in score_columns:
            merged["score"] = merged["score"] + merged[score_column].fillna(0.0) * weight
        return merged.sort_values("score", ascending=False).reset_index(drop=True)

    def build_targets(
        self,
        score_frame: pd.DataFrame,
        available_cash: float,
    ) -> Tuple[pd.DataFrame, float]:
        if score_frame.empty or available_cash <= 0:
            return pd.DataFrame(columns=["instrument", "price", "shares", "market_value", "score"]), available_cash

        candidates = score_frame.head(self.settings.top_n).copy()
        price_column = "trade_price" if "trade_price" in candidates.columns else "close"
        cash_remaining = available_cash
        target_cash = available_cash / max(len(candidates), 1)
        rows = []
        for row in candidates.itertuples():
            price = float(getattr(row, price_column))
            lot_cost = price * self.settings.lot_size
            if lot_cost <= 0:
                continue
            budget = min(target_cash, cash_remaining)
            lots = int(budget // lot_cost)
            if lots == 0 and cash_remaining >= lot_cost:
                lots = 1
            shares = lots * self.settings.lot_size
            if shares <= 0:
                continue
            gross = shares * price
            commission = gross * self.settings.commission_rate
            slippage = gross * (self.settings.slippage_bps / 10_000)
            total_cost = gross + commission + slippage
            if total_cost > cash_remaining:
                continue
            cash_remaining -= total_cost
            rows.append(
                {
                    "instrument": row.instrument,
                    "price": price,
                    "shares": shares,
                    "market_value": round(gross, 4),
                    "score": round(float(row.score), 6),
                    "industry_code": row.industry_code,
                }
            )
        targets = pd.DataFrame(rows)
        if not targets.empty:
            total_market_value = targets["market_value"].sum()
            targets["weight"] = targets["market_value"] / total_market_value
        return targets, cash_remaining
