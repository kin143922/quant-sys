from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Callable, Dict

from quant_sys.config import AppConfig


@dataclass
class SchedulerJob:
    name: str
    runner: Callable[[], dict]

    def run(self) -> dict:
        return self.runner()


def build_jobs(config: AppConfig) -> Dict[str, SchedulerJob]:
    from quant_sys import workflows

    today = date.today()
    start = today - timedelta(days=365)
    return {
        "daily_sync": SchedulerJob(
            name="daily_sync",
            runner=lambda: workflows.sync_data(
                start=start,
                end=today,
                provider_name=config.default_provider,
                root=config.root,
            ),
        ),
        "weekly_research": SchedulerJob(
            name="weekly_research",
            runner=lambda: {
                "sync": workflows.sync_data(
                    start=start,
                    end=today,
                    provider_name=config.default_provider,
                    root=config.root,
                ),
                "mine": workflows.mine_factors(root=config.root),
                "backtest": workflows.run_backtest(
                    strategy_id=config.backtest_settings().default_strategy,
                    start=start,
                    end=today,
                    root=config.root,
                ),
            },
        ),
        "monthly_factor_review": SchedulerJob(
            name="monthly_factor_review",
            runner=lambda: {
                "mine": workflows.mine_factors(root=config.root),
                "retire": workflows.retire_factors(window="26w", root=config.root),
            },
        ),
    }
