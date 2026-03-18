from __future__ import annotations

from datetime import datetime
from typing import Dict, List, Sequence

import pandas as pd

from quant_sys.backtest.costs import buy_cost, sell_cost
from quant_sys.core.domain import BacktestResult, BacktestSettings, FactorSpec
from quant_sys.data.storage import DataCatalog
from quant_sys.portfolio.constructor import PortfolioConstructor
from quant_sys.universe.provider import Hs300UniverseProvider


class BacktestEngine:
    def __init__(
        self,
        catalog: DataCatalog,
        universe_provider: Hs300UniverseProvider,
        portfolio_constructor: PortfolioConstructor,
        settings: BacktestSettings,
        factor_specs: Sequence[FactorSpec],
    ) -> None:
        self.catalog = catalog
        self.universe_provider = universe_provider
        self.portfolio_constructor = portfolio_constructor
        self.settings = settings
        self.factor_specs = [spec for spec in factor_specs if spec.enabled]

    def run(
        self,
        strategy_id: str,
        start: pd.Timestamp | None = None,
        end: pd.Timestamp | None = None,
    ) -> BacktestResult:
        bars = self.catalog.load_bars(start=start, end=end)
        bars = bars.sort_values(["trade_date", "instrument"]).reset_index(drop=True)
        factor_frames = {
            spec.name: self.catalog.load_factor(spec.name)
            for spec in self.factor_specs
        }
        trade_calendar = _trade_calendar(bars["trade_date"])
        decision_dates = _rebalance_dates(bars["trade_date"], self.settings.rebalance_frequency)
        cash = self.settings.initial_cash
        positions: Dict[str, int] = {}
        equity_curve: List[Dict[str, float]] = []
        holdings_history: List[Dict[str, object]] = []
        trade_log: List[Dict[str, object]] = []

        for decision_date in decision_dates:
            execution_date = _shift_trade_date(trade_calendar, pd.Timestamp(decision_date), self.settings.execution_delay_bars)
            if execution_date is None:
                continue
            execution_snapshot = bars[bars["trade_date"] == pd.Timestamp(execution_date)].set_index("instrument")
            if execution_snapshot.empty:
                continue

            for instrument, shares in list(positions.items()):
                if instrument not in execution_snapshot.index:
                    continue
                execution_price = _price_from_snapshot(
                    execution_snapshot.loc[instrument],
                    self.settings.execution_price_field,
                )
                if execution_price <= 0:
                    continue
                gross = shares * execution_price
                cash += gross - sell_cost(
                    gross=gross,
                    commission_rate=self.settings.commission_rate,
                    stamp_tax_rate=self.settings.stamp_tax_rate,
                    slippage_bps=self.settings.slippage_bps,
                )
                trade_log.append(
                    {
                        "decision_date": pd.Timestamp(decision_date).date().isoformat(),
                        "trade_date": pd.Timestamp(execution_date).date().isoformat(),
                        "instrument": instrument,
                        "side": "SELL",
                        "shares": int(shares),
                        "price": round(execution_price, 4),
                    }
                )
            positions = {}

            universe = self.universe_provider.get_members(pd.Timestamp(decision_date))
            score_frame = self.portfolio_constructor.build_scores(
                trade_date=pd.Timestamp(decision_date),
                bars=bars,
                factor_frames=factor_frames,
                universe=universe,
            )
            score_frame = _attach_execution_prices(
                score_frame=score_frame,
                execution_snapshot=execution_snapshot.reset_index(),
                settings=self.settings,
            )
            targets, cash = self.portfolio_constructor.build_targets(score_frame=score_frame, available_cash=cash)

            current_holdings = []
            for row in targets.itertuples():
                positions[row.instrument] = int(row.shares)
                trade_log.append(
                    {
                        "decision_date": pd.Timestamp(decision_date).date().isoformat(),
                        "trade_date": pd.Timestamp(execution_date).date().isoformat(),
                        "instrument": row.instrument,
                        "side": "BUY",
                        "shares": int(row.shares),
                        "price": round(float(row.price), 4),
                    }
                )
                current_holdings.append(
                    {
                        "instrument": row.instrument,
                        "shares": int(row.shares),
                        "price": round(float(row.price), 4),
                        "weight": round(float(row.weight), 6),
                    }
                )

            marked_value = 0.0
            for instrument, shares in positions.items():
                if instrument not in execution_snapshot.index:
                    continue
                marked_price = _price_from_snapshot(
                    execution_snapshot.loc[instrument],
                    self.settings.mark_price_field,
                )
                if marked_price <= 0:
                    continue
                marked_value += shares * marked_price
            equity = cash + marked_value
            equity_curve.append(
                {
                    "decision_date": pd.Timestamp(decision_date).date().isoformat(),
                    "trade_date": pd.Timestamp(execution_date).date().isoformat(),
                    "equity": round(equity, 4),
                    "cash": round(cash, 4),
                }
            )
            holdings_history.append(
                {
                    "decision_date": pd.Timestamp(decision_date).date().isoformat(),
                    "trade_date": pd.Timestamp(execution_date).date().isoformat(),
                    "holdings": current_holdings,
                }
            )

        metrics = _compute_metrics(equity_curve, self.settings.initial_cash)
        run_id = datetime.utcnow().strftime("%Y%m%d%H%M%S%f")
        return BacktestResult(
            run_id=run_id,
            strategy_id=strategy_id,
            metrics=metrics,
            equity_curve=equity_curve,
            holdings_history=holdings_history,
            trade_log=trade_log,
            metadata={
                "factor_specs": [
                    {"name": spec.name, "weight": spec.weight}
                    for spec in self.factor_specs
                ],
                "execution_model": {
                    "rebalance_frequency": self.settings.rebalance_frequency,
                    "signal_timing": f"rebalance_{self.settings.signal_price_field}",
                    "execution_delay_bars": self.settings.execution_delay_bars,
                    "execution_price_field": self.settings.execution_price_field,
                    "mark_price_field": self.settings.mark_price_field,
                },
            },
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


def _attach_execution_prices(
    score_frame: pd.DataFrame,
    execution_snapshot: pd.DataFrame,
    settings: BacktestSettings,
) -> pd.DataFrame:
    if score_frame.empty:
        return score_frame
    snapshot = execution_snapshot.copy()
    columns = {"instrument", settings.execution_price_field, settings.mark_price_field}
    for optional in ["is_suspended", "limit_up"]:
        if optional in snapshot.columns:
            columns.add(optional)
    snapshot = snapshot[[column for column in snapshot.columns if column in columns]]
    rename_map = {settings.execution_price_field: "trade_price"}
    if settings.mark_price_field != settings.execution_price_field:
        rename_map[settings.mark_price_field] = "mark_price"
    snapshot = snapshot.rename(columns=rename_map)
    if "mark_price" not in snapshot.columns:
        snapshot["mark_price"] = snapshot["trade_price"]
    merged = score_frame.merge(snapshot, on="instrument", how="inner")
    merged = merged[merged["trade_price"].notna()]
    merged = merged[merged["trade_price"] > 0]
    if "is_suspended" in merged.columns:
        merged = merged[merged["is_suspended"].fillna(0) == 0]
    if "limit_up" in merged.columns:
        merged = merged[(merged["limit_up"].isna()) | (merged["trade_price"] < merged["limit_up"])]
    return merged.sort_values("score", ascending=False).reset_index(drop=True)


def _price_from_snapshot(snapshot_row: pd.Series | pd.DataFrame, field: str) -> float:
    value = snapshot_row[field]
    if isinstance(value, pd.Series):
        value = value.iloc[0]
    if pd.isna(value):
        return 0.0
    return float(value)


def _compute_metrics(equity_curve: List[Dict[str, float]], initial_cash: float) -> Dict[str, float]:
    if not equity_curve:
        return {
            "total_return": 0.0,
            "annualized_return": 0.0,
            "max_drawdown": 0.0,
            "sharpe": 0.0,
            "observations": 0.0,
        }
    series = pd.Series(
        data=[point["equity"] for point in equity_curve],
        index=pd.to_datetime([point["trade_date"] for point in equity_curve]),
        dtype=float,
    )
    returns = series.pct_change().dropna()
    total_return = series.iloc[-1] / initial_cash - 1
    periods = max(len(series) - 1, 1)
    annualized_return = (1 + total_return) ** (52 / periods) - 1 if periods > 0 else 0.0
    rolling_max = series.cummax()
    drawdown = (series / rolling_max - 1).min()
    sharpe = 0.0
    if not returns.empty and returns.std(ddof=0) > 0:
        sharpe = returns.mean() / returns.std(ddof=0) * (52 ** 0.5)
    return {
        "total_return": round(float(total_return), 6),
        "annualized_return": round(float(annualized_return), 6),
        "max_drawdown": round(float(drawdown), 6),
        "sharpe": round(float(sharpe), 6),
        "observations": float(len(series)),
    }
