import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
SRC = PROJECT_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from quant_sys.config import AppConfig
from quant_sys.data.providers import DemoMarketDataProvider
from quant_sys.data.storage import DataCatalog


class StorageCatalogTest(unittest.TestCase):
    def test_catalog_persists_parquet_and_registers_datasets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            config = AppConfig.with_defaults(root)
            catalog = DataCatalog(config.paths)
            bars, universe = DemoMarketDataProvider().sync(date(2023, 1, 1), date(2023, 1, 31))

            bars_path = catalog.save_bars(bars)
            universe_path = catalog.save_universe(universe)

            self.assertTrue(bars_path.exists())
            self.assertEqual(bars_path.suffix, ".parquet")
            self.assertTrue(universe_path.exists())
            self.assertTrue(config.paths.warehouse_path.exists())

            loaded = catalog.load_bars(start=date(2023, 1, 10), end=date(2023, 1, 20))
            self.assertFalse(loaded.empty)
            self.assertTrue((loaded["trade_date"] >= "2023-01-10").all())
            self.assertTrue((loaded["trade_date"] <= "2023-01-20").all())

            registry = catalog.list_registered_datasets()
            self.assertIn("market_bars", registry["dataset_name"].tolist())
            self.assertIn("universe_hs300", registry["dataset_name"].tolist())


if __name__ == "__main__":
    unittest.main()
