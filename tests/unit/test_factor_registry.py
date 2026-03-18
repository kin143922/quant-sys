import sys
import unittest
from datetime import date
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
SRC = PROJECT_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from quant_sys.data.providers import DemoMarketDataProvider
from quant_sys.factors.registry import default_registry


class FactorRegistryTest(unittest.TestCase):
    def test_builtin_factor_computation_returns_rows(self) -> None:
        provider = DemoMarketDataProvider()
        bars, _ = provider.sync(date(2023, 1, 1), date(2023, 3, 31))
        factor = default_registry().get("momentum_20d")
        result = factor.compute(bars)
        self.assertFalse(result.empty)
        self.assertEqual(set(result.columns), {"trade_date", "instrument", "value"})


if __name__ == "__main__":
    unittest.main()
