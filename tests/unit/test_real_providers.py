import sys
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[2]
SRC = PROJECT_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from quant_sys.adapters.akshare.provider import AkshareMarketDataProvider
from quant_sys.adapters.baostock.provider import BaoStockMarketDataProvider


class RealProviderTest(unittest.TestCase):
    def test_akshare_provider_standardizes_realistic_payloads(self) -> None:
        provider = AkshareMarketDataProvider({"throttle_seconds": 0, "timeout": 1})

        class FakeAkshare:
            @staticmethod
            def index_stock_cons_csindex(symbol: str):
                return pd.DataFrame({"成分券代码": ["600000", "000001"]})

            @staticmethod
            def stock_zh_a_hist(symbol: str, **kwargs):
                return pd.DataFrame(
                    {
                        "日期": ["2024-01-02", "2024-01-03"],
                        "股票代码": [symbol, symbol],
                        "开盘": [10.0, 10.2],
                        "收盘": [10.1, 10.5],
                        "最高": [10.2, 10.8],
                        "最低": [9.9, 10.0],
                        "成交量": [1000, 1200],
                        "成交额": [10100, 12600],
                        "换手率": [1.2, 1.3],
                    }
                )

            @staticmethod
            def stock_zh_valuation_baidu(symbol: str, indicator: str, period: str):
                base = 1.5 if indicator == "市净率" else 12.0
                return pd.DataFrame({"date": ["2024-01-02", "2024-01-03"], "value": [base, base + 0.1]})

            @staticmethod
            def stock_financial_analysis_indicator(symbol: str, start_year: str):
                return pd.DataFrame(
                    {
                        "日期": ["2023-09-30", "2023-12-31"],
                        "净资产收益率加权(%)": [9.8, 10.4],
                    }
                )

        with patch.object(provider, "_load_akshare", return_value=FakeAkshare()):
            bars, universe = provider.sync(date(2024, 1, 2), date(2024, 1, 3))

        self.assertFalse(bars.empty)
        self.assertFalse(universe.empty)
        self.assertIn("fund_pb", bars.columns)
        self.assertTrue(bars["fund_pb"].notna().any())
        self.assertTrue(bars["fund_roe_ttm"].notna().any())
        self.assertEqual(sorted(universe["instrument"].unique().tolist()), ["SH600000", "SZ000001"])

    def test_baostock_provider_standardizes_realistic_payloads(self) -> None:
        provider = BaoStockMarketDataProvider({"throttle_seconds": 0, "use_akshare_financials": True})

        class FakeResultSet:
            def __init__(self, fields, rows):
                self.error_code = "0"
                self.error_msg = ""
                self.fields = fields
                self._rows = rows
                self._index = -1

            def next(self):
                self._index += 1
                return self._index < len(self._rows)

            def get_row_data(self):
                return self._rows[self._index]

        class FakeLogin:
            error_code = "0"
            error_msg = "success"

        class FakeBaoStock:
            @staticmethod
            def login():
                return FakeLogin()

            @staticmethod
            def logout():
                return None

            @staticmethod
            def query_trade_dates(start_date=None, end_date=None):
                return FakeResultSet(
                    ["calendar_date", "is_trading_day"],
                    [["2024-01-02", "1"], ["2024-01-03", "1"]],
                )

            @staticmethod
            def query_hs300_stocks(date=""):
                return FakeResultSet(
                    ["date", "code", "code_name"],
                    [[date, "sh.600000", "浦发银行"], [date, "sz.000001", "平安银行"]],
                )

            @staticmethod
            def query_history_k_data_plus(code, fields, start_date=None, end_date=None, frequency="d", adjustflag="2"):
                self_fields = fields.split(",")
                rows = [
                    [
                        "2024-01-02",
                        code,
                        "10.0",
                        "10.2",
                        "9.9",
                        "10.1",
                        "10.0",
                        "1000",
                        "10100",
                        "1.2",
                        "1",
                        "1.0",
                        "11.5",
                        "1.6",
                        "2.2",
                        "3.0",
                        "0",
                    ],
                    [
                        "2024-01-03",
                        code,
                        "10.1",
                        "10.5",
                        "10.0",
                        "10.4",
                        "10.1",
                        "1200",
                        "12480",
                        "1.1",
                        "1",
                        "2.97",
                        "11.8",
                        "1.7",
                        "2.3",
                        "3.1",
                        "0",
                    ],
                ]
                return FakeResultSet(self_fields, rows)

        class FakeAkshare:
            @staticmethod
            def stock_financial_analysis_indicator(symbol: str, start_year: str):
                return pd.DataFrame(
                    {
                        "日期": ["2023-12-31"],
                        "净资产收益率加权(%)": [10.6],
                    }
                )

        with patch.object(provider, "_load_baostock", return_value=FakeBaoStock()), patch.object(
            provider,
            "_load_akshare",
            return_value=FakeAkshare(),
        ):
            bars, universe = provider.sync(date(2024, 1, 2), date(2024, 1, 3))

        self.assertFalse(bars.empty)
        self.assertFalse(universe.empty)
        self.assertTrue(bars["fund_pb"].notna().any())
        self.assertTrue(bars["fund_roe_ttm"].notna().any())
        self.assertEqual(sorted(universe["instrument"].unique().tolist()), ["SH600000", "SZ000001"])
        self.assertTrue((bars["index_member_hs300"] == 1).all())


if __name__ == "__main__":
    unittest.main()
