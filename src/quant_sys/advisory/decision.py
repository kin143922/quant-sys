from __future__ import annotations

from typing import Iterable, Sequence

import pandas as pd

from quant_sys.core.domain import (
    BacktestSettings,
    PositionAdvice,
    PositionMonitorResult,
    RecommendationItem,
    RecommendationResult,
    UserPosition,
)


class AdviceDecisionLayer:
    def __init__(self, settings: BacktestSettings) -> None:
        self.settings = settings

    def build_recommendations(
        self,
        score_frame: pd.DataFrame,
        as_of: pd.Timestamp,
        strategy_id: str,
        limit: int = 5,
        exclude_instruments: Iterable[str] | None = None,
    ) -> RecommendationResult:
        ranked = _prepare_ranked_frame(score_frame, exclude_instruments)
        items = _build_recommendation_items(ranked.head(max(limit, 0)))
        summary = {
            "buy": sum(1 for item in items if item.action == "BUY"),
            "watch": sum(1 for item in items if item.action == "WATCH"),
        }
        return RecommendationResult(
            as_of=pd.Timestamp(as_of).date().isoformat(),
            strategy_id=strategy_id,
            items=items,
            summary=summary,
        )

    def monitor_positions(
        self,
        score_frame: pd.DataFrame,
        positions: Sequence[UserPosition],
        as_of: pd.Timestamp,
        strategy_id: str,
        buy_limit: int = 5,
    ) -> PositionMonitorResult:
        ranked = _prepare_ranked_frame(score_frame)
        lookup = ranked.set_index("instrument", drop=False)
        advices: list[PositionAdvice] = []

        for position in positions:
            if position.instrument not in lookup.index:
                advices.append(
                    PositionAdvice(
                        instrument=position.instrument,
                        shares=position.shares,
                        average_cost=position.average_cost,
                        latest_close=None,
                        score=None,
                        rank=None,
                        action="SELL",
                        reason="Latest recommendation snapshot does not include this instrument.",
                        unrealized_return=None,
                    )
                )
                continue

            row = lookup.loc[position.instrument]
            if isinstance(row, pd.DataFrame):
                row = row.iloc[0]
            latest_close = _coerce_float(row.get("close"))
            score = _coerce_float(row.get("score"))
            rank = int(row["rank"])
            action, reason = self._position_action(rank=rank, score=score)
            advices.append(
                PositionAdvice(
                    instrument=position.instrument,
                    shares=position.shares,
                    average_cost=position.average_cost,
                    latest_close=latest_close,
                    score=score,
                    rank=rank,
                    action=action,
                    reason=reason,
                    unrealized_return=_unrealized_return(position.average_cost, latest_close),
                )
            )

        summary = {
            "hold": sum(1 for item in advices if item.action == "HOLD"),
            "watch": sum(1 for item in advices if item.action == "WATCH"),
            "sell": sum(1 for item in advices if item.action == "SELL"),
        }
        buy_watchlist = self.build_recommendations(
            score_frame=ranked,
            as_of=as_of,
            strategy_id=strategy_id,
            limit=buy_limit,
            exclude_instruments=[position.instrument for position in positions],
        ).items
        return PositionMonitorResult(
            as_of=pd.Timestamp(as_of).date().isoformat(),
            strategy_id=strategy_id,
            positions=advices,
            buy_watchlist=buy_watchlist,
            summary=summary,
        )

    def _position_action(self, rank: int, score: float) -> tuple[str, str]:
        hold_cutoff = self.settings.top_n
        watch_cutoff = max(self.settings.top_n * 2, self.settings.top_n + 5)
        if score <= 0:
            return "SELL", "Latest multifactor score is non-positive."
        if rank <= hold_cutoff:
            return "HOLD", "Still inside the active weekly buy pool."
        if rank <= watch_cutoff:
            return "WATCH", "Ranking slipped outside the active buy pool but has not broken down."
        return "SELL", "Ranking dropped too far outside the weekly buy pool."


def _prepare_ranked_frame(
    score_frame: pd.DataFrame,
    exclude_instruments: Iterable[str] | None = None,
) -> pd.DataFrame:
    ranked = score_frame.copy()
    if exclude_instruments:
        excluded = set(exclude_instruments)
        ranked = ranked[~ranked["instrument"].isin(excluded)]
    ranked = ranked.sort_values(["score", "instrument"], ascending=[False, True]).reset_index(drop=True)
    ranked["rank"] = ranked.index + 1
    return ranked


def _build_recommendation_items(score_frame: pd.DataFrame) -> list[RecommendationItem]:
    items: list[RecommendationItem] = []
    for row in score_frame.itertuples():
        score = float(row.score)
        action = "BUY" if score > 0 else "WATCH"
        reason = (
            "Top multifactor score inside the weekly candidate pool."
            if action == "BUY"
            else "Rank is high, but the latest score is not yet positive."
        )
        items.append(
            RecommendationItem(
                instrument=row.instrument,
                rank=int(row.rank),
                score=round(score, 6),
                latest_close=round(_coerce_float(getattr(row, "close", None)) or 0.0, 4),
                action=action,
                reason=reason,
                industry_code=getattr(row, "industry_code", None),
            )
        )
    return items


def _coerce_float(value: object) -> float | None:
    if value is None or pd.isna(value):
        return None
    return float(value)


def _unrealized_return(average_cost: float | None, latest_close: float | None) -> float | None:
    if average_cost is None or latest_close is None or average_cost <= 0:
        return None
    return round(float(latest_close / average_cost - 1), 6)
