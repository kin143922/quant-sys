from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

from quant_sys.core.domain import BacktestSettings, FactorSpec
from quant_sys.core.errors import ConfigurationError


DEFAULT_CONFIG: Dict[str, Dict[str, Any]] = {
    "app": {
        "project_name": "quant-sys",
        "environment": "local",
        "default_provider": "demo",
        "storage": {
            "active_format": "parquet",
            "query_engine": "duckdb",
            "parquet_compression": "zstd",
        },
        "paths": {
            "data_dir": "data",
            "reports_dir": "reports",
            "logs_dir": "logs",
        },
    },
    "data_sources": {
        "providers": {
            "demo": {
                "enabled": True,
                "kind": "synthetic",
                "index_code": "hs300",
            },
            "akshare": {
                "enabled": True,
                "kind": "remote",
                "index_symbol": "000300",
                "period": "daily",
                "adjust": "qfq",
                "timeout": 15,
                "use_valuation": True,
                "use_financials": True,
                "throttle_seconds": 0.15,
                "universe_strategy": "latest_snapshot",
            },
            "baostock": {
                "enabled": True,
                "kind": "remote",
                "index_code": "hs300",
                "adjustflag": "2",
                "use_akshare_financials": False,
                "throttle_seconds": 0.05,
            },
        }
    },
    "backtest": {
        "default_strategy": "multifactor_hs300",
        "initial_cash": 5000.0,
        "rebalance_frequency": "W-FRI",
        "top_n": 15,
        "lot_size": 100,
        "commission_rate": 0.0003,
        "stamp_tax_rate": 0.001,
        "slippage_bps": 5,
        "holding_period_days": 5,
        "execution_delay_bars": 1,
        "signal_price_field": "close",
        "execution_price_field": "open",
        "mark_price_field": "close",
    },
    "factors": {
        "preset": "core",
        "selection_thresholds": {
            "min_rank_ic": 0.01,
            "min_coverage": 0.8,
            "max_correlation": 0.9,
        },
        "core_factors": [
            {"name": "momentum_20d", "weight": 0.30, "enabled": True},
            {"name": "reversal_5d", "weight": 0.15, "enabled": True},
            {"name": "volatility_20d", "weight": -0.10, "enabled": True},
            {"name": "turnover_20d", "weight": 0.10, "enabled": True},
            {"name": "value_pb", "weight": -0.15, "enabled": True},
            {"name": "quality_roe", "weight": 0.20, "enabled": True},
        ],
    },
    "schedules": {
        "jobs": {
            "daily_sync": {"description": "Refresh market data."},
            "weekly_research": {"description": "Refresh factors and backtests."},
            "monthly_factor_review": {"description": "Review factor health."},
        }
    },
}


@dataclass(frozen=True)
class StorageSettings:
    active_format: str
    query_engine: str
    parquet_compression: str


@dataclass(frozen=True)
class ProjectPaths:
    root: Path
    data_dir: Path
    reports_dir: Path
    logs_dir: Path
    config_dir: Path

    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw"

    @property
    def silver_dir(self) -> Path:
        return self.data_dir / "silver"

    @property
    def warehouse_path(self) -> Path:
        return self.data_dir / "warehouse.duckdb"

    @property
    def bars_path(self) -> Path:
        return self.silver_dir / "market_bars.parquet"

    @property
    def universe_path(self) -> Path:
        return self.silver_dir / "universe_hs300.parquet"

    @property
    def factor_dir(self) -> Path:
        return self.silver_dir / "factors"

    @property
    def factor_eval_dir(self) -> Path:
        return self.reports_dir / "factors"

    @property
    def backtest_dir(self) -> Path:
        return self.reports_dir / "backtests"

    @property
    def advisory_dir(self) -> Path:
        return self.reports_dir / "advisory"

    @property
    def schedule_dir(self) -> Path:
        return self.reports_dir / "schedules"

    def raw_provider_dir(self, provider_name: str) -> Path:
        return self.raw_dir / provider_name

    def ensure(self) -> None:
        for path in [
            self.data_dir,
            self.raw_dir,
            self.silver_dir,
            self.factor_dir,
            self.reports_dir,
            self.factor_eval_dir,
            self.backtest_dir,
            self.advisory_dir,
            self.schedule_dir,
            self.logs_dir,
        ]:
            path.mkdir(parents=True, exist_ok=True)


@dataclass
class AppConfig:
    root: Path
    app: Dict[str, Any]
    data_sources: Dict[str, Any]
    backtest: Dict[str, Any]
    factors: Dict[str, Any]
    schedules: Dict[str, Any]

    @classmethod
    def from_root(cls, root: Path) -> "AppConfig":
        config_dir = root / "config"
        return cls(
            root=root,
            app=_merge_dicts(DEFAULT_CONFIG["app"], _load_config(config_dir / "app.yaml", "app")),
            data_sources=_merge_dicts(
                DEFAULT_CONFIG["data_sources"],
                _load_config(config_dir / "data_sources.yaml", "data_sources"),
            ),
            backtest=_merge_dicts(DEFAULT_CONFIG["backtest"], _load_config(config_dir / "backtest.yaml", "backtest")),
            factors=_merge_dicts(DEFAULT_CONFIG["factors"], _load_config(config_dir / "factors.yaml", "factors")),
            schedules=_merge_dicts(
                DEFAULT_CONFIG["schedules"],
                _load_config(config_dir / "schedules.yaml", "schedules"),
            ),
        )

    @classmethod
    def with_defaults(cls, root: Path) -> "AppConfig":
        return cls(
            root=root,
            app=deepcopy(DEFAULT_CONFIG["app"]),
            data_sources=deepcopy(DEFAULT_CONFIG["data_sources"]),
            backtest=deepcopy(DEFAULT_CONFIG["backtest"]),
            factors=deepcopy(DEFAULT_CONFIG["factors"]),
            schedules=deepcopy(DEFAULT_CONFIG["schedules"]),
        )

    @property
    def paths(self) -> ProjectPaths:
        path_config = self.app.get("paths", {})
        paths = ProjectPaths(
            root=self.root,
            data_dir=self.root / path_config.get("data_dir", "data"),
            reports_dir=self.root / path_config.get("reports_dir", "reports"),
            logs_dir=self.root / path_config.get("logs_dir", "logs"),
            config_dir=self.root / "config",
        )
        paths.ensure()
        return paths

    @property
    def default_provider(self) -> str:
        return str(self.app.get("default_provider", "demo"))

    def storage_settings(self) -> StorageSettings:
        storage = self.app.get("storage", {})
        return StorageSettings(
            active_format=str(storage.get("active_format", "parquet")),
            query_engine=str(storage.get("query_engine", "duckdb")),
            parquet_compression=str(storage.get("parquet_compression", "zstd")),
        )

    def provider_settings(self, provider_name: str) -> Dict[str, Any]:
        providers = self.data_sources.get("providers", {})
        if provider_name not in providers:
            raise ConfigurationError(f"Unknown provider: {provider_name}")
        return deepcopy(providers[provider_name])

    def backtest_settings(self) -> BacktestSettings:
        raw = self.backtest
        return BacktestSettings(
            initial_cash=float(raw.get("initial_cash", 5000.0)),
            rebalance_frequency=str(raw.get("rebalance_frequency", "W-FRI")),
            top_n=int(raw.get("top_n", 15)),
            lot_size=int(raw.get("lot_size", 100)),
            commission_rate=float(raw.get("commission_rate", 0.0003)),
            stamp_tax_rate=float(raw.get("stamp_tax_rate", 0.001)),
            slippage_bps=float(raw.get("slippage_bps", 5.0)),
            holding_period_days=int(raw.get("holding_period_days", 5)),
            default_strategy=str(raw.get("default_strategy", "multifactor_hs300")),
            execution_delay_bars=int(raw.get("execution_delay_bars", 1)),
            signal_price_field=str(raw.get("signal_price_field", "close")),
            execution_price_field=str(raw.get("execution_price_field", "open")),
            mark_price_field=str(raw.get("mark_price_field", "close")),
        )

    def factor_specs(self) -> List[FactorSpec]:
        specs = []
        for item in self.factors.get("core_factors", []):
            specs.append(
                FactorSpec(
                    name=str(item["name"]),
                    weight=float(item.get("weight", 1.0)),
                    enabled=bool(item.get("enabled", True)),
                )
            )
        return specs

    def factor_thresholds(self) -> Dict[str, float]:
        thresholds = self.factors.get("selection_thresholds", {})
        return {
            "min_rank_ic": float(thresholds.get("min_rank_ic", 0.01)),
            "min_coverage": float(thresholds.get("min_coverage", 0.8)),
            "max_correlation": float(thresholds.get("max_correlation", 0.9)),
        }

    def schedule_names(self) -> List[str]:
        return list(self.schedules.get("jobs", {}).keys())


def _load_config(path: Path, key: str) -> Dict[str, Any]:
    if not path.exists():
        return deepcopy(DEFAULT_CONFIG[key])
    try:
        payload = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        raise ConfigurationError(f"Config file {path} is not valid YAML.") from exc
    if not isinstance(payload, dict):
        raise ConfigurationError(f"Config file {path} must contain a mapping at the top level.")
    return payload


def _merge_dicts(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    merged = deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge_dicts(merged[key], value)
        else:
            merged[key] = value
    return merged


def resolve_root(explicit_root: Optional[Path] = None) -> Path:
    return explicit_root or Path.cwd()
