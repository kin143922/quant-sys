from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, Optional

import duckdb
import pandas as pd

from quant_sys.config import ProjectPaths
from quant_sys.core.domain import BacktestResult, FactorEvaluationResult
from quant_sys.core.errors import DataNotFoundError
from quant_sys.data.normalization import ensure_bar_schema, ensure_factor_schema, ensure_universe_schema


class DataCatalog:
    def __init__(self, paths: ProjectPaths) -> None:
        self.paths = paths
        self.paths.ensure()

    def save_bars(self, frame: pd.DataFrame) -> Path:
        normalized = ensure_bar_schema(frame)
        self._write_dataset(normalized, self.paths.bars_path, "market_bars")
        return self.paths.bars_path

    def load_bars(
        self,
        start: Optional[Any] = None,
        end: Optional[Any] = None,
        instruments: Optional[list[str]] = None,
    ) -> pd.DataFrame:
        if not self.paths.bars_path.exists():
            raise DataNotFoundError(f"Market bars not found: {self.paths.bars_path}")
        clauses = []
        params = []
        if start is not None:
            clauses.append("trade_date >= ?")
            params.append(pd.Timestamp(start).to_pydatetime())
        if end is not None:
            clauses.append("trade_date <= ?")
            params.append(pd.Timestamp(end).to_pydatetime())
        if instruments:
            placeholders = ",".join(["?"] * len(instruments))
            clauses.append(f"instrument IN ({placeholders})")
            params.extend(instruments)
        return self._query_parquet(self.paths.bars_path, clauses, params, order_by="trade_date, instrument")

    def save_universe(self, frame: pd.DataFrame) -> Path:
        normalized = ensure_universe_schema(frame)
        self._write_dataset(normalized, self.paths.universe_path, "universe_hs300")
        return self.paths.universe_path

    def load_universe(self, index_code: str = "hs300") -> pd.DataFrame:
        if not self.paths.universe_path.exists():
            raise DataNotFoundError(f"Universe file not found: {self.paths.universe_path}")
        clauses = ["index_code = ?"]
        params = [index_code]
        return self._query_parquet(self.paths.universe_path, clauses, params, order_by="trade_date, instrument")

    def factor_path(self, factor_name: str) -> Path:
        return self.paths.factor_dir / f"{factor_name}.parquet"

    def factor_evaluation_path(self, factor_name: str) -> Path:
        return self.paths.factor_eval_dir / f"{factor_name}.json"

    def backtest_result_path(self, run_id: str) -> Path:
        return self.paths.backtest_dir / f"{run_id}.json"

    def backtest_markdown_path(self, run_id: str) -> Path:
        return self.paths.backtest_dir / f"{run_id}.md"

    def latest_backtest_pointer_path(self) -> Path:
        return self.paths.backtest_dir / "latest.json"

    def save_factor(self, factor_name: str, frame: pd.DataFrame) -> Path:
        normalized = ensure_factor_schema(frame)
        path = self.factor_path(factor_name)
        self._write_dataset(normalized, path, f"factor_{factor_name}")
        return path

    def load_factor(self, factor_name: str) -> pd.DataFrame:
        path = self.factor_path(factor_name)
        if not path.exists():
            raise DataNotFoundError(f"Factor file not found: {path}")
        return self._query_parquet(path, order_by="trade_date, instrument")

    def save_factor_evaluation(self, result: FactorEvaluationResult) -> Path:
        path = self.factor_evaluation_path(result.factor_name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(result), indent=2), encoding="utf-8")
        return path

    def load_factor_evaluation(self, factor_name: str) -> Dict[str, Any]:
        path = self.factor_evaluation_path(factor_name)
        if not path.exists():
            raise DataNotFoundError(f"Factor evaluation not found: {path}")
        return json.loads(path.read_text(encoding="utf-8"))

    def save_backtest_result(self, result: BacktestResult) -> Path:
        path = self.backtest_result_path(result.run_id)
        payload = asdict(result)
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        latest = {"run_id": result.run_id}
        self.latest_backtest_pointer_path().write_text(json.dumps(latest, indent=2), encoding="utf-8")
        return path

    def load_backtest_result(self, run_id: str) -> BacktestResult:
        resolved_run_id = run_id
        if run_id == "latest":
            pointer = self.latest_backtest_pointer_path()
            if not pointer.exists():
                raise DataNotFoundError("No latest backtest run recorded.")
            resolved_run_id = json.loads(pointer.read_text(encoding="utf-8"))["run_id"]
        path = self.backtest_result_path(resolved_run_id)
        if not path.exists():
            raise DataNotFoundError(f"Backtest result not found: {path}")
        payload = json.loads(path.read_text(encoding="utf-8"))
        return BacktestResult(**payload)

    def list_registered_datasets(self) -> pd.DataFrame:
        self._ensure_database()
        with self._connect(persistent=True) as connection:
            return connection.execute(
                "SELECT dataset_name, path, row_count, updated_at FROM dataset_registry ORDER BY dataset_name"
            ).fetch_df()

    def _ensure_database(self) -> None:
        with self._connect(persistent=True) as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS dataset_registry (
                    dataset_name VARCHAR,
                    path VARCHAR,
                    row_count BIGINT,
                    updated_at TIMESTAMP
                )
                """
            )

    def _connect(self, persistent: bool = False) -> duckdb.DuckDBPyConnection:
        if persistent:
            return duckdb.connect(str(self.paths.warehouse_path))
        return duckdb.connect()

    def _query_parquet(
        self,
        path: Path,
        clauses: Optional[list[str]] = None,
        params: Optional[list[Any]] = None,
        order_by: Optional[str] = None,
    ) -> pd.DataFrame:
        sql = f"SELECT * FROM read_parquet('{_escape_sql_path(path)}')"
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        if order_by:
            sql += f" ORDER BY {order_by}"
        with self._connect(persistent=False) as connection:
            frame = connection.execute(sql, params or []).fetch_df()
        if "trade_date" in frame.columns:
            frame["trade_date"] = pd.to_datetime(frame["trade_date"])
        return frame

    def _write_dataset(self, frame: pd.DataFrame, path: Path, dataset_name: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        frame.to_parquet(path, index=False, compression="zstd")
        self._ensure_database()
        with self._connect(persistent=True) as connection:
            connection.execute("DELETE FROM dataset_registry WHERE dataset_name = ?", [dataset_name])
            connection.execute(
                "INSERT INTO dataset_registry VALUES (?, ?, ?, current_timestamp)",
                [dataset_name, str(path), int(len(frame))],
            )


def _escape_sql_path(path: Path) -> str:
    return str(path).replace("'", "''")
