import sys
import unittest
from pathlib import Path

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[2]
SRC = PROJECT_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from quant_sys.advisory import AdviceDecisionLayer
from quant_sys.core.domain import BacktestSettings, UserPosition


class AdviceDecisionLayerTest(unittest.TestCase):
    def setUp(self) -> None:
        self.settings = BacktestSettings(
            initial_cash=5000.0,
            rebalance_frequency="W-FRI",
            top_n=3,
            lot_size=100,
            commission_rate=0.0003,
            stamp_tax_rate=0.001,
            slippage_bps=5.0,
            holding_period_days=5,
        )
        self.layer = AdviceDecisionLayer(self.settings)
        self.score_frame = pd.DataFrame(
            [
                {"instrument": "SH600000", "industry_code": "BANK", "close": 10.0, "score": 1.2},
                {"instrument": "SZ000333", "industry_code": "CONSUMER", "close": 52.0, "score": 0.8},
                {"instrument": "SZ000651", "industry_code": "CONSUMER", "close": 33.0, "score": 0.3},
                {"instrument": "SH601398", "industry_code": "BANK", "close": 6.0, "score": 0.05},
                {"instrument": "SH600519", "industry_code": "CONSUMER", "close": 1800.0, "score": -0.2},
            ]
        )
        self.as_of = pd.Timestamp("2023-06-30")

    def test_build_recommendations_returns_ranked_buy_candidates(self) -> None:
        result = self.layer.build_recommendations(
            score_frame=self.score_frame,
            as_of=self.as_of,
            strategy_id="recommend_top",
            limit=3,
        )

        self.assertEqual(result.summary["buy"], 3)
        self.assertEqual([item.instrument for item in result.items], ["SH600000", "SZ000333", "SZ000651"])
        self.assertEqual(result.items[0].action, "BUY")

    def test_monitor_positions_returns_hold_watch_sell_and_watchlist(self) -> None:
        result = self.layer.monitor_positions(
            score_frame=self.score_frame,
            positions=[
                UserPosition(instrument="SH600000", shares=100, average_cost=9.5),
                UserPosition(instrument="SH601398", shares=200, average_cost=6.2),
                UserPosition(instrument="SH600519", shares=100, average_cost=1700.0),
            ],
            as_of=self.as_of,
            strategy_id="monitor_positions",
            buy_limit=2,
        )

        actions = {item.instrument: item.action for item in result.positions}
        self.assertEqual(actions["SH600000"], "HOLD")
        self.assertEqual(actions["SH601398"], "WATCH")
        self.assertEqual(actions["SH600519"], "SELL")
        self.assertEqual([item.instrument for item in result.buy_watchlist], ["SZ000333", "SZ000651"])


if __name__ == "__main__":
    unittest.main()
