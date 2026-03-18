import sys
import unittest
from pathlib import Path

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[2]
SRC = PROJECT_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from quant_sys.core.domain import BacktestSettings, FactorSpec
from quant_sys.portfolio.constructor import PortfolioConstructor


class PortfolioConstructorTest(unittest.TestCase):
    def test_targets_respect_lot_size_and_cash_limit(self) -> None:
        settings = BacktestSettings(
            initial_cash=5000.0,
            rebalance_frequency="W-FRI",
            top_n=3,
            lot_size=100,
            commission_rate=0.0003,
            stamp_tax_rate=0.001,
            slippage_bps=5.0,
            holding_period_days=5,
        )
        specs = [FactorSpec(name="momentum_20d", weight=1.0)]
        constructor = PortfolioConstructor(settings, specs)
        frame = pd.DataFrame(
            [
                {"instrument": "A", "close": 10.0, "score": 1.5, "industry_code": "TECH"},
                {"instrument": "B", "close": 20.0, "score": 1.0, "industry_code": "BANK"},
                {"instrument": "C", "close": 60.0, "score": 0.8, "industry_code": "ENERGY"},
            ]
        )
        targets, cash_remaining = constructor.build_targets(frame, available_cash=5000.0)
        self.assertFalse(targets.empty)
        self.assertTrue((targets["shares"] % 100 == 0).all())
        invested = float(targets["market_value"].sum())
        self.assertLessEqual(invested, 5000.0)
        self.assertGreaterEqual(cash_remaining, 0.0)


if __name__ == "__main__":
    unittest.main()
