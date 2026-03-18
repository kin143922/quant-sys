from __future__ import annotations

import json
from dataclasses import asdict
from datetime import date
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

import pandas as pd

from quant_sys.advisory import AdviceDecisionLayer
from quant_sys.adapters.akshare.provider import AkshareMarketDataProvider
from quant_sys.adapters.baostock.provider import BaoStockMarketDataProvider
from quant_sys.analytics.evaluator import FactorEvaluator
from quant_sys.backtest.engine import BacktestEngine
from quant_sys.config import AppConfig, resolve_root
from quant_sys.core.domain import BacktestResult, FactorEvaluationResult, FactorSpec, UserPosition
from quant_sys.core.errors import DataNotFoundError
from quant_sys.data.providers import DemoMarketDataProvider, MarketDataProvider
from quant_sys.data.storage import DataCatalog
from quant_sys.factors.registry import default_registry
from quant_sys.portfolio.constructor import PortfolioConstructor
from quant_sys.reporting.markdown import MarkdownReportWriter
from quant_sys.scheduling.jobs import build_jobs
from quant_sys.universe.provider import Hs300UniverseProvider


def sync_data(
    start: date,
    end: date,
    provider_name: Optional[str] = None,
    root: Optional[Path] = None,
) -> Dict[str, Any]:
    config = _load_app_config(root)
    catalog = DataCatalog(config.paths)
    selected_provider = provider_name or config.default_provider
    provider = _build_provider(selected_provider, config.provider_settings(selected_provider))
    bars, universe = provider.sync(start=start, end=end)
    catalog.save_bars(bars)
    catalog.save_universe(universe)
    return {
        "provider": provider.name,
        "bars": int(len(bars)),
        "universe_rows": int(len(universe)),
        "date_range": [str(start), str(end)],
        "bars_path": str(config.paths.bars_path),
        "universe_path": str(config.paths.universe_path),
        "warehouse_path": str(config.paths.warehouse_path),
    }


def rebuild_universe(index_code: str, root: Optional[Path] = None) -> Dict[str, Any]:
    config = _load_app_config(root)
    catalog = DataCatalog(config.paths)
    universe = catalog.load_universe(index_code=index_code)
    if universe.empty:
        raise DataNotFoundError(f"No universe data available for {index_code}")
    return {
        "index_code": index_code,
        "rows": int(len(universe)),
        "members": sorted(universe["instrument"].unique().tolist()),
    }


def compute_factor(
    factor_name: str,
    start: Optional[date] = None,
    end: Optional[date] = None,
    root: Optional[Path] = None,
) -> Dict[str, Any]:
    config = _load_app_config(root)
    catalog = DataCatalog(config.paths)
    registry = default_registry()
    factor_values = _materialize_factor(
        catalog=catalog,
        registry=registry,
        factor_name=factor_name,
        start=start,
        end=end,
        persist=True,
    )
    return {
        "factor": factor_name,
        "rows": int(len(factor_values)),
        "path": str(catalog.factor_path(factor_name)),
    }


def evaluate_factor(
    factor_name: str,
    root: Optional[Path] = None,
) -> Dict[str, Any]:
    config = _load_app_config(root)
    catalog = DataCatalog(config.paths)
    registry = default_registry()
    factor_values = _materialize_factor(
        catalog=catalog,
        registry=registry,
        factor_name=factor_name,
        persist=True,
    )
    bars = catalog.load_bars()
    evaluator = FactorEvaluator(config.backtest_settings())
    result = evaluator.evaluate(factor_name=factor_name, factor_values=factor_values, bars=bars)
    catalog.save_factor_evaluation(result)
    return asdict(result)


def mine_factors(preset: str = "core", root: Optional[Path] = None) -> Dict[str, Any]:
    config = _load_app_config(root)
    catalog = DataCatalog(config.paths)
    bars = catalog.load_bars()
    registry = default_registry()
    evaluator = FactorEvaluator(config.backtest_settings())
    factor_specs = [spec for spec in config.factor_specs() if spec.enabled]
    results: List[FactorEvaluationResult] = []
    for spec in factor_specs:
        factor_values = _materialize_factor(
            catalog=catalog,
            registry=registry,
            factor_name=spec.name,
            end=None,
            persist=True,
        )
        evaluation = evaluator.evaluate(factor_name=spec.name, factor_values=factor_values, bars=bars)
        catalog.save_factor_evaluation(evaluation)
        results.append(evaluation)
    summary = pd.DataFrame([asdict(item) for item in results]).sort_values(
        by="mean_rank_ic",
        ascending=False,
    )
    summary_path = config.paths.factor_eval_dir / f"mined_{preset}.csv"
    summary.to_csv(summary_path, index=False)
    return {
        "preset": preset,
        "factors": summary[["factor_name", "mean_rank_ic", "coverage"]].to_dict(orient="records"),
        "summary_path": str(summary_path),
    }


def retire_factors(window: str = "26w", root: Optional[Path] = None) -> Dict[str, Any]:
    config = _load_app_config(root)
    catalog = DataCatalog(config.paths)
    thresholds = config.factor_thresholds()
    evaluations = []
    for spec in config.factor_specs():
        try:
            evaluations.append(catalog.load_factor_evaluation(spec.name))
        except DataNotFoundError:
            continue
    active_records = []
    retired_records = []
    for item in evaluations:
        enabled = item["mean_rank_ic"] >= thresholds["min_rank_ic"] and item["coverage"] >= thresholds["min_coverage"]
        record = {
            "factor_name": item["factor_name"],
            "status": "active" if enabled else "retired",
            "window": window,
            "mean_rank_ic": item["mean_rank_ic"],
            "coverage": item["coverage"],
        }
        if enabled:
            active_records.append(record)
        else:
            retired_records.append(record)
    status_path = config.paths.factor_eval_dir / "factor_status.csv"
    pd.DataFrame(active_records + retired_records).to_csv(status_path, index=False)
    return {
        "active": active_records,
        "retired": retired_records,
        "status_path": str(status_path),
    }


def run_backtest(
    strategy_id: Optional[str] = None,
    start: Optional[date] = None,
    end: Optional[date] = None,
    root: Optional[Path] = None,
    factor_specs: Optional[List[FactorSpec]] = None,
) -> Dict[str, Any]:
    config = _load_app_config(root)
    catalog = DataCatalog(config.paths)
    resolved_specs = factor_specs or [spec for spec in config.factor_specs() if spec.enabled]
    _ensure_factor_set(
        catalog=catalog,
        registry=default_registry(),
        factor_specs=resolved_specs,
        start=start,
        end=end,
    )
    universe_provider = Hs300UniverseProvider(catalog)
    constructor = PortfolioConstructor(config.backtest_settings(), resolved_specs)
    engine = BacktestEngine(
        catalog=catalog,
        universe_provider=universe_provider,
        portfolio_constructor=constructor,
        settings=config.backtest_settings(),
        factor_specs=resolved_specs,
    )
    result = engine.run(
        strategy_id=strategy_id or config.backtest_settings().default_strategy,
        start=start,
        end=end,
    )
    report_writer = MarkdownReportWriter(catalog)
    report_path = report_writer.write_backtest_report(result)
    result.report_path = str(report_path)
    catalog.save_backtest_result(result)
    return {
        "run_id": result.run_id,
        "strategy_id": result.strategy_id,
        "metrics": result.metrics,
        "report_path": str(report_path),
        "factor_specs": [asdict(item) for item in resolved_specs],
        "execution_model": result.metadata.get("execution_model", {}),
    }


def validate_factor_strategies(
    factors: Optional[str] = None,
    start: Optional[date] = None,
    end: Optional[date] = None,
    root: Optional[Path] = None,
) -> Dict[str, Any]:
    config = _load_app_config(root)
    catalog = DataCatalog(config.paths)
    registry = default_registry()
    bars = catalog.load_bars(end=end)
    evaluator = FactorEvaluator(config.backtest_settings())
    selected_specs = _parse_factor_specs(factors, config)
    single_factor_runs: List[Dict[str, Any]] = []

    for spec in selected_specs:
        factor_values = _materialize_factor(
            catalog=catalog,
            registry=registry,
            factor_name=spec.name,
            start=start,
            end=end,
            persist=True,
        )
        evaluation = evaluator.evaluate(spec.name, factor_values, bars)
        catalog.save_factor_evaluation(evaluation)
        single_result = run_backtest(
            strategy_id=f"single_factor_{spec.name}",
            start=start,
            end=end,
            root=root,
            factor_specs=[FactorSpec(name=spec.name, weight=spec.weight, enabled=True)],
        )
        single_factor_runs.append(
            {
                "factor_name": spec.name,
                "weight": spec.weight,
                "evaluation": asdict(evaluation),
                "backtest": single_result,
            }
        )

    combined_run = None
    if len(selected_specs) > 1:
        combined_run = run_backtest(
            strategy_id="validated_multifactor",
            start=start,
            end=end,
            root=root,
            factor_specs=selected_specs,
        )

    report_writer = MarkdownReportWriter(catalog)
    payload = {
        "start": str(start) if start else None,
        "end": str(end) if end else None,
        "single_factor_runs": single_factor_runs,
        "combined_run": combined_run,
        "factor_specs": [asdict(item) for item in selected_specs],
        "execution_model": {
            "rebalance_frequency": config.backtest_settings().rebalance_frequency,
            "signal_timing": f"rebalance_{config.backtest_settings().signal_price_field}",
            "execution_delay_bars": config.backtest_settings().execution_delay_bars,
            "execution_price_field": config.backtest_settings().execution_price_field,
        },
    }
    report_path = report_writer.write_validation_report(payload)
    return {
        "start": payload["start"],
        "end": payload["end"],
        "single_factor_runs": single_factor_runs,
        "combined_run": combined_run,
        "report_path": str(report_path),
        "execution_model": payload["execution_model"],
    }


def generate_report(report_type: str, run_id: str, root: Optional[Path] = None) -> Dict[str, Any]:
    config = _load_app_config(root)
    catalog = DataCatalog(config.paths)
    report_writer = MarkdownReportWriter(catalog)
    if report_type != "backtest":
        raise ValueError(f"Unsupported report type: {report_type}")
    result = catalog.load_backtest_result(run_id)
    path = report_writer.write_backtest_report(result)
    return {"run_id": result.run_id, "report_path": str(path)}


def run_schedule_job(job_name: str, root: Optional[Path] = None) -> Dict[str, Any]:
    config = _load_app_config(root)
    jobs = build_jobs(config)
    if job_name not in jobs:
        raise ValueError(f"Unknown job: {job_name}")
    return jobs[job_name].run()


def recommend_top(
    limit: int = 5,
    as_of: Optional[date] = None,
    root: Optional[Path] = None,
    factors: Optional[str] = None,
) -> Dict[str, Any]:
    config = _load_app_config(root)
    score_frame, score_date, factor_specs = _build_latest_score_frame(config, as_of, factors)
    decision_layer = AdviceDecisionLayer(config.backtest_settings())
    result = decision_layer.build_recommendations(
        score_frame=score_frame,
        as_of=score_date,
        strategy_id="recommend_top",
        limit=limit,
    )
    report_path = MarkdownReportWriter(DataCatalog(config.paths)).write_recommendation_report(result)
    result.report_path = str(report_path)
    return {
        "as_of": result.as_of,
        "strategy_id": result.strategy_id,
        "summary": result.summary,
        "items": [asdict(item) for item in result.items],
        "factor_specs": [asdict(item) for item in factor_specs],
        "report_path": str(report_path),
    }


def monitor_positions(
    positions_raw: Optional[str] = None,
    positions_file: Optional[Path] = None,
    as_of: Optional[date] = None,
    root: Optional[Path] = None,
    factors: Optional[str] = None,
    buy_limit: int = 5,
) -> Dict[str, Any]:
    positions = _load_user_positions(positions_raw, positions_file)
    if not positions:
        raise ValueError("At least one position is required.")
    config = _load_app_config(root)
    score_frame, score_date, factor_specs = _build_latest_score_frame(config, as_of, factors)
    decision_layer = AdviceDecisionLayer(config.backtest_settings())
    result = decision_layer.monitor_positions(
        score_frame=score_frame,
        positions=positions,
        as_of=score_date,
        strategy_id="monitor_positions",
        buy_limit=buy_limit,
    )
    report_path = MarkdownReportWriter(DataCatalog(config.paths)).write_monitor_report(result)
    result.report_path = str(report_path)
    return {
        "as_of": result.as_of,
        "strategy_id": result.strategy_id,
        "summary": result.summary,
        "positions": [asdict(item) for item in result.positions],
        "buy_watchlist": [asdict(item) for item in result.buy_watchlist],
        "factor_specs": [asdict(item) for item in factor_specs],
        "report_path": str(report_path),
    }


def _load_app_config(root: Optional[Path]) -> AppConfig:
    repo_root = resolve_root(root)
    config = AppConfig.from_root(repo_root)
    config.paths.ensure()
    return config


def _build_provider(provider_name: str, settings: Optional[Dict[str, Any]] = None) -> MarketDataProvider:
    provider_name = provider_name.lower()
    if provider_name == "demo":
        return DemoMarketDataProvider(settings=settings)
    if provider_name == "akshare":
        return AkshareMarketDataProvider(settings=settings)
    if provider_name == "baostock":
        return BaoStockMarketDataProvider(settings=settings)
    raise ValueError(f"Unsupported provider: {provider_name}")


def _ensure_factor_set(
    catalog: DataCatalog,
    registry,
    factor_specs: List[FactorSpec],
    start: Optional[date],
    end: Optional[date],
) -> None:
    for spec in factor_specs:
        _materialize_factor(
            catalog=catalog,
            registry=registry,
            factor_name=spec.name,
            start=start,
            end=end,
            persist=True,
        )


def _materialize_factor(
    catalog: DataCatalog,
    registry,
    factor_name: str,
    start: Optional[date] = None,
    end: Optional[date] = None,
    persist: bool = True,
) -> pd.DataFrame:
    bars = catalog.load_bars(end=end)
    should_recompute = not catalog.factor_path(factor_name).exists()
    if not should_recompute:
        factor_values = catalog.load_factor(factor_name)
        latest_bar_date = bars["trade_date"].max() if not bars.empty else None
        latest_factor_date = factor_values["trade_date"].max() if not factor_values.empty else None
        should_recompute = latest_bar_date is not None and (
            latest_factor_date is None or latest_factor_date < latest_bar_date
        )
    if should_recompute:
        if not registry.has(factor_name):
            raise ValueError(f"Unknown factor: {factor_name}")
        factor = registry.get(factor_name)
        factor_values = factor.compute(bars)
        if persist:
            catalog.save_factor(factor.name, factor_values)
    if start is not None:
        factor_values = factor_values[factor_values["trade_date"] >= pd.Timestamp(start)]
    if end is not None:
        factor_values = factor_values[factor_values["trade_date"] <= pd.Timestamp(end)]
    return factor_values.reset_index(drop=True)


def _parse_factor_specs(raw: Optional[str], config: AppConfig) -> List[FactorSpec]:
    configured = {item.name: item for item in config.factor_specs()}
    if raw is None or not raw.strip():
        return [item for item in configured.values() if item.enabled]

    specs: List[FactorSpec] = []
    for token in raw.split(","):
        item = token.strip()
        if not item:
            continue
        name = item
        weight: Optional[float] = None
        if "=" in item:
            name, raw_weight = item.split("=", 1)
            weight = float(raw_weight)
        name = name.strip()
        configured_spec = configured.get(name)
        resolved_weight = weight
        if resolved_weight is None:
            resolved_weight = configured_spec.weight if configured_spec is not None else 1.0
        specs.append(FactorSpec(name=name, weight=resolved_weight, enabled=True))
    if not specs:
        raise ValueError("No valid factors were provided.")
    return specs


def _build_latest_score_frame(
    config: AppConfig,
    as_of: Optional[date],
    factors: Optional[str],
) -> tuple[pd.DataFrame, pd.Timestamp, List[FactorSpec]]:
    catalog = DataCatalog(config.paths)
    factor_specs = _parse_factor_specs(factors, config)
    _ensure_factor_set(
        catalog=catalog,
        registry=default_registry(),
        factor_specs=factor_specs,
        start=None,
        end=as_of,
    )
    bars = catalog.load_bars(end=as_of)
    if bars.empty:
        raise DataNotFoundError("No market bars available for recommendation.")
    score_date = pd.Timestamp(bars["trade_date"].max())
    factor_frames = {spec.name: catalog.load_factor(spec.name) for spec in factor_specs}
    universe = Hs300UniverseProvider(catalog).get_members(score_date)
    constructor = PortfolioConstructor(config.backtest_settings(), factor_specs)
    score_frame = constructor.build_scores(
        trade_date=score_date,
        bars=bars,
        factor_frames=factor_frames,
        universe=universe,
    )
    if score_frame.empty:
        raise DataNotFoundError(f"No score frame available on {score_date.date().isoformat()}.")
    return score_frame, score_date, factor_specs


def _load_user_positions(positions_raw: Optional[str], positions_file: Optional[Path]) -> List[UserPosition]:
    if positions_raw and positions_file:
        raise ValueError("Use either --positions or --positions-file, not both.")
    if positions_raw:
        return _parse_positions_inline(positions_raw)
    if positions_file:
        payload = json.loads(positions_file.read_text(encoding="utf-8"))
        if not isinstance(payload, list):
            raise ValueError("positions file must contain a JSON list.")
        positions = []
        for item in payload:
            if not isinstance(item, dict):
                raise ValueError("each position entry must be a JSON object.")
            positions.append(
                UserPosition(
                    instrument=str(item["instrument"]).strip().upper(),
                    shares=int(item["shares"]),
                    average_cost=None if item.get("average_cost") is None else float(item["average_cost"]),
                )
            )
        return positions
    return []


def _parse_positions_inline(raw: str) -> List[UserPosition]:
    positions: List[UserPosition] = []
    for token in raw.split(","):
        item = token.strip()
        if not item:
            continue
        parts = [part.strip() for part in item.split(":")]
        if len(parts) not in {2, 3}:
            raise ValueError(
                "Positions must use instrument:shares or instrument:shares:average_cost, separated by commas."
            )
        average_cost = None if len(parts) == 2 or not parts[2] else float(parts[2])
        positions.append(
            UserPosition(
                instrument=parts[0].upper(),
                shares=int(parts[1]),
                average_cost=average_cost,
            )
        )
    return positions
