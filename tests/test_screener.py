import unittest

import numpy as np
import pandas as pd

from stockterminal import screener


def synthetic_metrics():
    return pd.DataFrame({
        "sector": ["Technology", "Technology", "Energy", "Healthcare"],
        "price": [100.0, 50.0, 80.0, 200.0],
        "rsi": [70.0, 30.0, 50.0, 80.0],
        "ret_1m": [5.0, -3.0, 1.0, 8.0],
        "ret_3m": [20.0, -15.0, 4.0, 25.0],
        "ret_1y": [50.0, -30.0, 10.0, 60.0],
        "wk52_pos": [0.9, 0.1, 0.5, 0.98],
        "above_sma200": [True, False, True, True],
    }, index=["AAA", "BBB", "CCC", "DDD"])


class TestScreener(unittest.TestCase):
    def test_sector_filter(self):
        df = screener.apply_price_filters(synthetic_metrics(),
                                          screener.ScreenCriteria(sector="tech"))
        self.assertEqual(set(df.index), {"AAA", "BBB"})

    def test_rsi_and_trend_filters(self):
        c = screener.ScreenCriteria(max_rsi=75.0, above_sma200=True)
        df = screener.apply_price_filters(synthetic_metrics(), c)
        self.assertEqual(set(df.index), {"AAA", "CCC"})

    def test_below_sma200(self):
        c = screener.ScreenCriteria(below_sma200=True)
        df = screener.apply_price_filters(synthetic_metrics(), c)
        self.assertEqual(set(df.index), {"BBB"})

    def test_fundamental_filters(self):
        df = synthetic_metrics()
        df["pe"] = [15.0, np.nan, 60.0, 12.0]
        df["cap_b"] = [500.0, 5.0, 50.0, 100.0]
        df["div_yield"] = [0.5, None, 3.5, 2.8]
        c = screener.ScreenCriteria(max_pe=18.0, min_cap_b=10.0)
        out = screener.apply_fundamental_filters(df, c)
        self.assertEqual(set(out.index), {"AAA", "DDD"})

    def test_presets_construct(self):
        for name in screener.PRESETS:
            c = screener.ScreenCriteria.from_preset(name, limit=5)
            self.assertEqual(c.limit, 5)
        with self.assertRaises(KeyError):
            screener.ScreenCriteria.from_preset("nope")

    def test_build_metrics_from_closes(self):
        rng = np.random.default_rng(7)
        idx = pd.date_range("2025-01-01", periods=260, freq="B")
        closes = pd.DataFrame({
            "AAA": 100 + np.cumsum(rng.normal(0.2, 1, 260)),
            "BBB": 100 + np.cumsum(rng.normal(-0.2, 1, 260)),
        }, index=idx)
        df = screener.build_metrics(closes, {"AAA": "Technology", "BBB": "Energy"})
        self.assertEqual(set(df.index), {"AAA", "BBB"})
        self.assertIn("rsi", df.columns)
        self.assertEqual(df.loc["AAA", "sector"], "Technology")


if __name__ == "__main__":
    unittest.main()
