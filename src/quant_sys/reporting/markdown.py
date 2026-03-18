from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any, Dict

from quant_sys.core.domain import BacktestResult, PositionMonitorResult, RecommendationResult
from quant_sys.data.storage import DataCatalog


class MarkdownReportWriter:
    def __init__(self, catalog: DataCatalog) -> None:
        self.catalog = catalog

    def write_backtest_report(self, result: BacktestResult) -> Path:
        factor_specs = result.metadata.get("factor_specs", [])
        execution_model = result.metadata.get("execution_model", {})
        lines = [
            f"# Backtest Report: {result.strategy_id}",
            "",
            f"- Run ID: `{result.run_id}`",
            f"- Total Return: `{result.metrics.get('total_return', 0.0):.4f}`",
            f"- Annualized Return: `{result.metrics.get('annualized_return', 0.0):.4f}`",
            f"- Max Drawdown: `{result.metrics.get('max_drawdown', 0.0):.4f}`",
            f"- Sharpe: `{result.metrics.get('sharpe', 0.0):.4f}`",
            "",
            "## Strategy Setup",
            "",
        ]
        if factor_specs:
            lines.extend(
                [
                    "| Factor | Weight |",
                    "| --- | ---: |",
                ]
            )
            for item in factor_specs:
                lines.append(f"| {item['name']} | {item['weight']:.4f} |")
            lines.append("")
        if execution_model:
            lines.extend(
                [
                    f"- Rebalance Frequency: `{execution_model.get('rebalance_frequency', '')}`",
                    f"- Signal Timing: `{execution_model.get('signal_timing', '')}`",
                    f"- Execution Delay Bars: `{execution_model.get('execution_delay_bars', '')}`",
                    f"- Execution Price Field: `{execution_model.get('execution_price_field', '')}`",
                    f"- Mark Price Field: `{execution_model.get('mark_price_field', '')}`",
                    "",
                ]
            )
        lines.extend(
            [
                "## Equity Curve",
                "",
                "| Trade Date | Equity | Cash |",
                "| --- | ---: | ---: |",
            ]
        )
        for point in result.equity_curve:
            lines.append(f"| {point['trade_date']} | {point['equity']:.2f} | {point['cash']:.2f} |")
        lines.extend(["", "## Holdings", ""])
        for snapshot in result.holdings_history:
            lines.append(f"### {snapshot['trade_date']} (signal from {snapshot.get('decision_date', snapshot['trade_date'])})")
            holdings = snapshot["holdings"]
            if not holdings:
                lines.append("- No positions")
                continue
            for holding in holdings:
                lines.append(
                    f"- `{holding['instrument']}` shares={holding['shares']} "
                    f"price={holding['price']:.2f} weight={holding['weight']:.4f}"
                )
        lines.extend(["", "## Trade Log", "", "| Decision Date | Trade Date | Side | Instrument | Shares | Price |", "| --- | --- | --- | --- | ---: | ---: |"])
        for trade in result.trade_log:
            lines.append(
                f"| {trade.get('decision_date', trade['trade_date'])} | {trade['trade_date']} | "
                f"{trade['side']} | {trade['instrument']} | {trade['shares']} | {trade['price']:.2f} |"
            )
        path = self.catalog.backtest_markdown_path(result.run_id)
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path

    def write_validation_report(self, payload: Dict[str, Any]) -> Path:
        validation_id = datetime.utcnow().strftime("%Y%m%d%H%M%S%f")
        lines = [
            "# Weekly Factor Validation",
            "",
            f"- Validation ID: `{validation_id}`",
            f"- Start: `{payload.get('start')}`",
            f"- End: `{payload.get('end')}`",
            "",
            "## Execution Model",
            "",
            f"- Rebalance Frequency: `{payload['execution_model'].get('rebalance_frequency', '')}`",
            f"- Signal Timing: `{payload['execution_model'].get('signal_timing', '')}`",
            f"- Execution Delay Bars: `{payload['execution_model'].get('execution_delay_bars', '')}`",
            f"- Execution Price Field: `{payload['execution_model'].get('execution_price_field', '')}`",
            "",
            "## Single-Factor Results",
            "",
            "| Factor | Weight | RankIC | Coverage | Total Return | Annualized | Max DD | Sharpe |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
        for item in payload.get("single_factor_runs", []):
            evaluation = item["evaluation"]
            backtest = item["backtest"]
            metrics = backtest["metrics"]
            lines.append(
                f"| {item['factor_name']} | {item['weight']:.4f} | {evaluation['mean_rank_ic']:.4f} | "
                f"{evaluation['coverage']:.4f} | {metrics['total_return']:.4f} | "
                f"{metrics['annualized_return']:.4f} | {metrics['max_drawdown']:.4f} | {metrics['sharpe']:.4f} |"
            )
        combined_run = payload.get("combined_run")
        if combined_run:
            lines.extend(
                [
                    "",
                    "## Multifactor Result",
                    "",
                    "| Strategy | Total Return | Annualized | Max DD | Sharpe |",
                    "| --- | ---: | ---: | ---: | ---: |",
                ]
            )
            metrics = combined_run["metrics"]
            lines.append(
                f"| {combined_run['strategy_id']} | {metrics['total_return']:.4f} | "
                f"{metrics['annualized_return']:.4f} | {metrics['max_drawdown']:.4f} | {metrics['sharpe']:.4f} |"
            )
        path = self.catalog.paths.backtest_dir / f"validation_{validation_id}.md"
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path

    def write_recommendation_report(self, result: RecommendationResult) -> Path:
        report_id = datetime.utcnow().strftime("%Y%m%d%H%M%S%f")
        lines = [
            "# Recommendation Snapshot",
            "",
            f"- As Of: `{result.as_of}`",
            f"- Strategy: `{result.strategy_id}`",
            f"- Buy Candidates: `{result.summary.get('buy', 0)}`",
            f"- Watch Candidates: `{result.summary.get('watch', 0)}`",
            "",
            "| Rank | Instrument | Industry | Score | Latest Close | Action | Reason |",
            "| ---: | --- | --- | ---: | ---: | --- | --- |",
        ]
        for item in result.items:
            lines.append(
                f"| {item.rank} | {item.instrument} | {item.industry_code or '-'} | {item.score:.4f} | "
                f"{item.latest_close:.2f} | {item.action} | {item.reason} |"
            )
        path = self.catalog.paths.advisory_dir / f"recommend_{report_id}.md"
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path

    def write_monitor_report(self, result: PositionMonitorResult) -> Path:
        report_id = datetime.utcnow().strftime("%Y%m%d%H%M%S%f")
        lines = [
            "# Position Monitor",
            "",
            f"- As Of: `{result.as_of}`",
            f"- Strategy: `{result.strategy_id}`",
            f"- Hold: `{result.summary.get('hold', 0)}`",
            f"- Watch: `{result.summary.get('watch', 0)}`",
            f"- Sell: `{result.summary.get('sell', 0)}`",
            "",
            "## Held Positions",
            "",
            "| Instrument | Shares | Avg Cost | Latest Close | PnL | Rank | Score | Action | Reason |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |",
        ]
        for item in result.positions:
            average_cost = "-" if item.average_cost is None else f"{item.average_cost:.2f}"
            latest_close = "-" if item.latest_close is None else f"{item.latest_close:.2f}"
            pnl = "-" if item.unrealized_return is None else f"{item.unrealized_return:.2%}"
            rank = "-" if item.rank is None else str(item.rank)
            score = "-" if item.score is None else f"{item.score:.4f}"
            lines.append(
                f"| {item.instrument} | {item.shares} | {average_cost} | {latest_close} | {pnl} | "
                f"{rank} | {score} | {item.action} | {item.reason} |"
            )
        lines.extend(
            [
                "",
                "## Buy Watchlist",
                "",
                "| Rank | Instrument | Score | Latest Close | Action | Reason |",
                "| ---: | --- | ---: | ---: | --- | --- |",
            ]
        )
        for item in result.buy_watchlist:
            lines.append(
                f"| {item.rank} | {item.instrument} | {item.score:.4f} | {item.latest_close:.2f} | "
                f"{item.action} | {item.reason} |"
            )
        path = self.catalog.paths.advisory_dir / f"monitor_{report_id}.md"
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path
