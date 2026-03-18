import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[2]
SRC = PROJECT_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from quant_sys.backtest.engine import BacktestEngine
from quant_sys.config import AppConfig
from quant_sys.core.domain import FactorSpec
from quant_sys.data.storage import DataCatalog
from quant_sys.portfolio.constructor import PortfolioConstructor
from quant_sys.universe.provider import Hs300UniverseProvider


class BacktestEngineTest(unittest.TestCase):
    def test_weekly_backtest_executes_on_next_trade_day(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            config = AppConfig.with_defaults(root)
            catalog = DataCatalog(config.paths)

            dates = pd.to_datetime(["2023-01-06", "2023-01-09", "2023-01-13", "2023-01-16"])
            bars = pd.DataFrame(
                [
                    {
                        "trade_date": trade_date,
                        "instrument": instrument,
                        "open": open_price,
                        "high": open_price * 1.01,
                        "low": open_price * 0.99,
                        "close": close_price,
                        "volume": 1000,
                        "amount": 1000 * close_price,
                        "industry_code": "TEST",
                        "index_member_hs300": 1,
                        "turnover_rate": 0.1,
                    }
                    for trade_date, values in {
                        dates[0]: {"SH600000": (10.0, 10.2), "SZ000001": (8.0, 8.1)},
                        dates[1]: {"SH600000": (10.5, 10.6), "SZ000001": (8.1, 8.0)},
                        dates[2]: {"SH600000": (10.4, 10.3), "SZ000001": (8.4, 8.5)},
                        dates[3]: {"SH600000": (10.2, 10.1), "SZ000001": (8.9, 9.0)},
                    }.items()
                    for instrument, (open_price, close_price) in values.items()
                ]
            )
            universe = pd.DataFrame(
                [
                    {"trade_date": trade_date, "index_code": "hs300", "instrument": instrument, "is_member": 1}
                    for trade_date in dates
                    for instrument in ["SH600000", "SZ000001"]
                ]
            )
            factor_values = pd.DataFrame(
                [
                    {"trade_date": dates[0], "instrument": "SH600000", "value": 2.0},
                    {"trade_date": dates[0], "instrument": "SZ000001", "value": 1.0},
                    {"trade_date": dates[2], "instrument": "SH600000", "value": 1.0},
                    {"trade_date": dates[2], "instrument": "SZ000001", "value": 2.0},
                ]
            )

            catalog.save_bars(bars)
            catalog.save_universe(universe)
            catalog.save_factor("momentum_20d", factor_values)

            settings = replace(config.backtest_settings(), top_n=1)
            specs = [FactorSpec(name="momentum_20d", weight=1.0)]
            engine = BacktestEngine(
                catalog=catalog,
                universe_provider=Hs300UniverseProvider(catalog),
                portfolio_constructor=PortfolioConstructor(settings, specs),
                settings=settings,
                factor_specs=specs,
            )

            result = engine.run("single_factor_momentum")
            buy_trades = [item for item in result.trade_log if item["side"] == "BUY"]

            self.assertEqual(buy_trades[0]["decision_date"], "2023-01-06")
            self.assertEqual(buy_trades[0]["trade_date"], "2023-01-09")
            self.assertEqual(buy_trades[1]["decision_date"], "2023-01-13")
            self.assertEqual(buy_trades[1]["trade_date"], "2023-01-16")


if __name__ == "__main__":
    unittest.main()
