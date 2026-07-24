import unittest

import numpy as np
import pandas as pd

from stockterminal import indicators


def series(values):
    return pd.Series(values, dtype=float)


class TestIndicators(unittest.TestCase):
    def test_sma(self):
        s = series(range(1, 11))
        self.assertAlmostEqual(indicators.sma(s, 5).iloc[-1], 8.0)
        self.assertTrue(np.isnan(indicators.sma(s, 5).iloc[2]))

    def test_rsi_bounds_and_direction(self):
        rising = series(np.linspace(100, 200, 60))
        falling = series(np.linspace(200, 100, 60))
        rsi_up = indicators.rsi(rising).iloc[-1]
        rsi_down = indicators.rsi(falling).iloc[-1]
        self.assertGreater(rsi_up, 70)
        self.assertLess(rsi_down, 30)
        self.assertTrue(0 <= rsi_down <= rsi_up <= 100)

    def test_pct_return(self):
        s = series([100] * 10 + [110])
        self.assertAlmostEqual(indicators.pct_return(s, 5), 10.0)
        self.assertTrue(np.isnan(indicators.pct_return(series([100]), 5)))

    def test_max_drawdown(self):
        s = series([100, 120, 60, 80])
        self.assertAlmostEqual(indicators.max_drawdown(s), -50.0)

    def test_week52_position(self):
        s = series(np.concatenate([np.linspace(100, 200, 100), [150]]))
        self.assertAlmostEqual(indicators.week52_position(s), 0.5, places=2)
        self.assertAlmostEqual(indicators.week52_position(series([100, 200])), 1.0)

    def test_snapshot_keys(self):
        rng = np.random.default_rng(42)
        s = series(100 + np.cumsum(rng.normal(0.1, 1, 300)))
        snap = indicators.snapshot(s)
        for key in ("price", "rsi", "sma50", "sma200", "ret_3m", "wk52_pos", "above_sma200"):
            self.assertIn(key, snap)
        self.assertEqual(snap["price"], s.iloc[-1])

    def test_snapshot_empty(self):
        self.assertEqual(indicators.snapshot(pd.Series([], dtype=float)), {})


if __name__ == "__main__":
    unittest.main()
