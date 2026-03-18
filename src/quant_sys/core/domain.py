from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional


@dataclass(frozen=True)
class FactorSpec:
    name: str
    weight: float
    enabled: bool = True


@dataclass(frozen=True)
class BacktestSettings:
    initial_cash: float
    rebalance_frequency: str
    top_n: int
    lot_size: int
    commission_rate: float
    stamp_tax_rate: float
    slippage_bps: float
    holding_period_days: int
    default_strategy: str = "multifactor_hs300"
    execution_delay_bars: int = 1
    signal_price_field: str = "close"
    execution_price_field: str = "open"
    mark_price_field: str = "close"


@dataclass
class BacktestResult:
    run_id: str
    strategy_id: str
    metrics: Dict[str, float]
    equity_curve: List[Dict[str, float]]
    holdings_history: List[Dict[str, object]]
    trade_log: List[Dict[str, object]]
    report_path: Optional[str] = None
    metadata: Dict[str, object] = field(default_factory=dict)


@dataclass
class FactorEvaluationResult:
    factor_name: str
    mean_rank_ic: float
    coverage: float
    quantile_spread: float
    sample_count: int
    rebalance_dates: int
    notes: str = ""


@dataclass(frozen=True)
class UserPosition:
    instrument: str
    shares: int
    average_cost: Optional[float] = None


@dataclass(frozen=True)
class RecommendationItem:
    instrument: str
    rank: int
    score: float
    latest_close: float
    action: str
    reason: str
    industry_code: Optional[str] = None


@dataclass
class RecommendationResult:
    as_of: str
    strategy_id: str
    items: List[RecommendationItem]
    summary: Dict[str, int]
    report_path: Optional[str] = None


@dataclass(frozen=True)
class PositionAdvice:
    instrument: str
    shares: int
    average_cost: Optional[float]
    latest_close: Optional[float]
    score: Optional[float]
    rank: Optional[int]
    action: str
    reason: str
    unrealized_return: Optional[float] = None


@dataclass
class PositionMonitorResult:
    as_of: str
    strategy_id: str
    positions: List[PositionAdvice]
    buy_watchlist: List[RecommendationItem]
    summary: Dict[str, int]
    report_path: Optional[str] = None
