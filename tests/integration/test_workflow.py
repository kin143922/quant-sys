import sys
import tempfile
import unittest
from datetime import date
from json import dumps
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
SRC = PROJECT_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from quant_sys import workflows


class WorkflowIntegrationTest(unittest.TestCase):
    def test_demo_research_workflow_runs_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            sync_result = workflows.sync_data(
                start=date(2023, 1, 1),
                end=date(2023, 6, 30),
                provider_name="demo",
                root=root,
            )
            self.assertGreater(sync_result["bars"], 0)
            self.assertTrue(Path(sync_result["bars_path"]).suffix == ".parquet")
            self.assertTrue(Path(sync_result["warehouse_path"]).exists())

            mine_result = workflows.mine_factors(root=root)
            self.assertTrue(mine_result["factors"])

            retire_result = workflows.retire_factors(root=root)
            self.assertIn("status_path", retire_result)

            backtest_result = workflows.run_backtest(
                strategy_id="multifactor_hs300",
                start=date(2023, 1, 1),
                end=date(2023, 6, 30),
                root=root,
            )
            self.assertIn("run_id", backtest_result)
            self.assertIn("metrics", backtest_result)

            report_result = workflows.generate_report("backtest", "latest", root=root)
            self.assertTrue(Path(report_result["report_path"]).exists())

    def test_factor_validation_outputs_single_and_multifactor_results(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            workflows.sync_data(
                start=date(2023, 1, 1),
                end=date(2023, 6, 30),
                provider_name="demo",
                root=root,
            )

            result = workflows.validate_factor_strategies(
                factors="momentum_20d,value_pb",
                start=date(2023, 1, 1),
                end=date(2023, 6, 30),
                root=root,
            )

            self.assertEqual(len(result["single_factor_runs"]), 2)
            self.assertIsNotNone(result["combined_run"])
            self.assertTrue(Path(result["report_path"]).exists())

    def test_recommend_and_monitor_workflows_generate_reports(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            workflows.sync_data(
                start=date(2023, 1, 1),
                end=date(2023, 6, 30),
                provider_name="demo",
                root=root,
            )

            recommend_result = workflows.recommend_top(limit=3, root=root)
            self.assertEqual(len(recommend_result["items"]), 3)
            self.assertTrue(Path(recommend_result["report_path"]).exists())

            positions_file = root / "positions.json"
            positions_file.write_text(
                dumps(
                    [
                        {"instrument": recommend_result["items"][0]["instrument"], "shares": 100, "average_cost": 10.0},
                        {"instrument": "SH600000", "shares": 100, "average_cost": 9.8},
                    ]
                ),
                encoding="utf-8",
            )
            monitor_result = workflows.monitor_positions(positions_file=positions_file, root=root, buy_limit=2)
            self.assertTrue(monitor_result["positions"])
            self.assertEqual(len(monitor_result["buy_watchlist"]), 2)
            self.assertTrue(Path(monitor_result["report_path"]).exists())


if __name__ == "__main__":
    unittest.main()
