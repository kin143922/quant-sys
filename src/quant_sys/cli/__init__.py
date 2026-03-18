from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from quant_sys import workflows


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not hasattr(args, "handler"):
        parser.print_help()
        return 1
    payload = args.handler(args)
    if payload is not None:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="quant-sys", description="CSI 300 quant research CLI")
    subparsers = parser.add_subparsers(dest="command")

    data_parser = subparsers.add_parser("data", help="Data operations")
    data_sub = data_parser.add_subparsers(dest="data_command")
    data_sync = data_sub.add_parser("sync", help="Sync data")
    data_sync.add_argument("--provider", default=None)
    data_sync.add_argument("--start", required=True, type=_parse_date)
    data_sync.add_argument("--end", required=True, type=_parse_date)
    data_sync.set_defaults(handler=lambda args: workflows.sync_data(args.start, args.end, args.provider))

    universe_parser = subparsers.add_parser("universe", help="Universe operations")
    universe_sub = universe_parser.add_subparsers(dest="universe_command")
    universe_rebuild = universe_sub.add_parser("rebuild", help="Inspect or rebuild the universe")
    universe_rebuild.add_argument("--index", default="hs300")
    universe_rebuild.set_defaults(handler=lambda args: workflows.rebuild_universe(args.index))

    factor_parser = subparsers.add_parser("factor", help="Factor operations")
    factor_sub = factor_parser.add_subparsers(dest="factor_command")
    factor_compute = factor_sub.add_parser("compute", help="Compute a factor")
    factor_compute.add_argument("--factor", required=True)
    factor_compute.add_argument("--start", type=_parse_date, default=None)
    factor_compute.add_argument("--end", type=_parse_date, default=None)
    factor_compute.set_defaults(handler=lambda args: workflows.compute_factor(args.factor, args.start, args.end))

    factor_evaluate = factor_sub.add_parser("evaluate", help="Evaluate a factor")
    factor_evaluate.add_argument("--factor", required=True)
    factor_evaluate.set_defaults(handler=lambda args: workflows.evaluate_factor(args.factor))

    factor_mine = factor_sub.add_parser("mine", help="Compute and evaluate the core factor preset")
    factor_mine.add_argument("--preset", default="core")
    factor_mine.set_defaults(handler=lambda args: workflows.mine_factors(args.preset))

    factor_retire = factor_sub.add_parser("retire", help="Retire weak factors")
    factor_retire.add_argument("--window", default="26w")
    factor_retire.set_defaults(handler=lambda args: workflows.retire_factors(args.window))

    backtest_parser = subparsers.add_parser("backtest", help="Backtesting operations")
    backtest_sub = backtest_parser.add_subparsers(dest="backtest_command")
    backtest_run = backtest_sub.add_parser("run", help="Run the multifactor backtest")
    backtest_run.add_argument("--strategy", default=None)
    backtest_run.add_argument("--from", dest="start", type=_parse_date, default=None)
    backtest_run.add_argument("--to", dest="end", type=_parse_date, default=None)
    backtest_run.set_defaults(handler=lambda args: workflows.run_backtest(args.strategy, args.start, args.end))

    backtest_validate = backtest_sub.add_parser(
        "validate",
        help="Run weekly single-factor and multifactor validation backtests",
    )
    backtest_validate.add_argument(
        "--factors",
        default=None,
        help="Comma-separated factors. Supports optional weights like momentum_20d=0.4,value_pb=-0.2",
    )
    backtest_validate.add_argument("--from", dest="start", type=_parse_date, default=None)
    backtest_validate.add_argument("--to", dest="end", type=_parse_date, default=None)
    backtest_validate.set_defaults(
        handler=lambda args: workflows.validate_factor_strategies(args.factors, args.start, args.end)
    )

    report_parser = subparsers.add_parser("report", help="Report operations")
    report_sub = report_parser.add_subparsers(dest="report_command")
    report_generate = report_sub.add_parser("generate", help="Generate a report from saved artifacts")
    report_generate.add_argument("--type", required=True)
    report_generate.add_argument("--run-id", default="latest")
    report_generate.set_defaults(handler=lambda args: workflows.generate_report(args.type, args.run_id))

    recommend_parser = subparsers.add_parser("recommend", help="Recommendation operations")
    recommend_sub = recommend_parser.add_subparsers(dest="recommend_command")
    recommend_top = recommend_sub.add_parser("top", help="Generate top buy recommendations")
    recommend_top.add_argument("--limit", type=int, default=5)
    recommend_top.add_argument("--as-of", dest="as_of", type=_parse_date, default=None)
    recommend_top.add_argument("--factors", default=None)
    recommend_top.set_defaults(
        handler=lambda args: workflows.recommend_top(limit=args.limit, as_of=args.as_of, factors=args.factors)
    )

    monitor_parser = subparsers.add_parser("monitor", help="Position monitoring operations")
    monitor_sub = monitor_parser.add_subparsers(dest="monitor_command")
    monitor_positions = monitor_sub.add_parser("positions", help="Monitor held positions")
    monitor_positions.add_argument("--positions", default=None)
    monitor_positions.add_argument("--positions-file", type=Path, default=None)
    monitor_positions.add_argument("--as-of", dest="as_of", type=_parse_date, default=None)
    monitor_positions.add_argument("--factors", default=None)
    monitor_positions.add_argument("--buy-limit", type=int, default=5)
    monitor_positions.set_defaults(
        handler=lambda args: workflows.monitor_positions(
            positions_raw=args.positions,
            positions_file=args.positions_file,
            as_of=args.as_of,
            factors=args.factors,
            buy_limit=args.buy_limit,
        )
    )

    schedule_parser = subparsers.add_parser("schedule", help="Run a named job")
    schedule_sub = schedule_parser.add_subparsers(dest="schedule_command")
    schedule_run = schedule_sub.add_parser("run", help="Run a named schedule job")
    schedule_run.add_argument("--job", required=True)
    schedule_run.set_defaults(handler=lambda args: workflows.run_schedule_job(args.job))

    return parser


def _parse_date(raw: str) -> date:
    return date.fromisoformat(raw)
