import json
import tempfile
import unittest
from pathlib import Path

from stockterminal.portfolio import Portfolio


class TestPortfolio(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "portfolio.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_add_merges_at_average_cost(self):
        pf = Portfolio(path=self.path)
        pf.add("aapl", 10, 100.0)
        pf.add("AAPL", 10, 200.0)
        h = pf.get("AAPL")
        self.assertEqual(h.shares, 20)
        self.assertAlmostEqual(h.cost_basis, 150.0)

    def test_remove_partial_and_full(self):
        pf = Portfolio(path=self.path)
        pf.add("MSFT", 10, 300.0)
        pf.remove("MSFT", 4)
        self.assertEqual(pf.get("MSFT").shares, 6)
        pf.remove("MSFT")
        self.assertIsNone(pf.get("MSFT"))
        with self.assertRaises(KeyError):
            pf.remove("MSFT")

    def test_save_and_load_roundtrip(self):
        pf = Portfolio(cash=1000.0, path=self.path)
        pf.add("NVDA", 5, 120.0)
        pf.save()
        loaded = Portfolio.load(self.path)
        self.assertEqual(loaded.cash, 1000.0)
        self.assertEqual(loaded.get("NVDA").shares, 5)
        data = json.loads(self.path.read_text())
        self.assertIn("holdings", data)

    def test_valuation_with_partial_quotes(self):
        pf = Portfolio(cash=100.0, path=self.path)
        pf.add("A", 10, 10.0)
        pf.add("B", 5, 20.0)
        quotes = {"A": {"price": 15.0, "prev_close": 14.0, "day_change_pct": 7.1}}
        v = pf.valuation(quotes)
        self.assertFalse(v["complete"])
        self.assertIsNone(v["total_gain_pct"])
        row_a = next(r for r in v["rows"] if r["ticker"] == "A")
        self.assertAlmostEqual(row_a["gain_pct"], 50.0)
        self.assertAlmostEqual(v["total_value"], 100.0 + 150.0)

    def test_valuation_complete(self):
        pf = Portfolio(path=self.path)
        pf.add("A", 10, 10.0)
        quotes = {"A": {"price": 20.0, "prev_close": 19.0}}
        v = pf.valuation(quotes)
        self.assertTrue(v["complete"])
        self.assertAlmostEqual(v["total_gain_pct"], 100.0)
        self.assertAlmostEqual(v["rows"][0]["weight_pct"], 100.0)

    def test_invalid_inputs(self):
        pf = Portfolio(path=self.path)
        with self.assertRaises(ValueError):
            pf.add("A", 0, 10.0)
        pf.add("A", 5, 10.0)
        with self.assertRaises(ValueError):
            pf.remove("A", -1)


if __name__ == "__main__":
    unittest.main()
