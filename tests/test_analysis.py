import unittest

from stockterminal.analysis import (BUY, HOLD, SELL, TRIM, HoldingMetrics, order,
                                    recommend)


def metrics(**kw):
    base = dict(ticker="TEST", price=100.0, cost_basis=90.0, weight_pct=10.0,
                rsi=55.0, sma50=95.0, sma200=90.0, ret_3m=5.0, wk52_pos=0.6)
    base.update(kw)
    return HoldingMetrics(**base)


class TestRecommend(unittest.TestCase):
    def test_big_loser_in_downtrend_is_sell(self):
        m = metrics(price=60.0, cost_basis=100.0, sma50=70.0, sma200=80.0,
                    ret_3m=-20.0, rsi=40.0, wk52_pos=0.05)
        rec = recommend(m)
        self.assertEqual(rec.action, SELL)
        self.assertTrue(any("cut losses" in r for r in rec.reasons))

    def test_concentrated_position_is_trim_not_sell(self):
        m = metrics(weight_pct=40.0, price=150.0, cost_basis=50.0)
        rec = recommend(m)
        self.assertEqual(rec.action, TRIM)
        self.assertTrue(any("concentrated" in r for r in rec.reasons))

    def test_healthy_uptrend_is_buy(self):
        m = metrics(price=110.0, sma50=100.0, sma200=90.0, ret_3m=15.0,
                    rsi=60.0, pe=15.0, analyst_upside_pct=30.0)
        self.assertEqual(recommend(m).action, BUY)

    def test_neutral_is_hold(self):
        m = metrics(price=100.0, sma50=101.0, sma200=99.0, ret_3m=2.0, rsi=50.0)
        self.assertEqual(recommend(m).action, HOLD)

    def test_big_winner_large_weight_is_trim(self):
        m = metrics(price=200.0, cost_basis=100.0, weight_pct=20.0,
                    sma50=180.0, sma200=150.0, rsi=65.0)
        rec = recommend(m)
        self.assertEqual(rec.action, TRIM)
        self.assertTrue(any("take some profit" in r for r in rec.reasons))

    def test_missing_data_does_not_crash(self):
        m = HoldingMetrics(ticker="X", price=50.0, cost_basis=40.0, weight_pct=float("nan"))
        rec = recommend(m)
        self.assertIn(rec.action, (BUY, HOLD, TRIM, SELL))

    def test_every_recommendation_has_reasons(self):
        for m in [metrics(), metrics(rsi=80.0), metrics(price=50.0, sma200=80.0)]:
            self.assertTrue(recommend(m).reasons)

    def test_order_puts_sell_first(self):
        recs = [recommend(metrics()),  # hold-ish
                recommend(metrics(price=60.0, cost_basis=100.0, sma50=70.0,
                                  sma200=80.0, ret_3m=-20.0, wk52_pos=0.05))]
        self.assertEqual(order(recs)[0].action, SELL)


if __name__ == "__main__":
    unittest.main()
