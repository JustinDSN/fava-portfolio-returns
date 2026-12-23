import datetime
import unittest

from fava_portfolio_returns.core.intervals import intervals_heatmap
from fava_portfolio_returns.metrics.pnl import TotalPNL
from fava_portfolio_returns.test.test import BEANGROW_CONFIG_CORP
from fava_portfolio_returns.test.test import load_portfolio_file
from fava_portfolio_returns.test.test import load_portfolio_str


class TestTotalPNL(unittest.TestCase):
    def test_heatmap_linear_growth_stock(self):
        p = load_portfolio_file("linear_growth_stock")
        intervals = intervals_heatmap(datetime.date(2020, 1, 1), datetime.date(2020, 12, 31))
        returns = TotalPNL().intervals(p, intervals)
        assert returns == [
            ("2020", 35.0),
            ("2020-01", 0.0),
            ("2020-02", 5.0),
            ("2020-03", 5.0),
            ("2020-04", 5.0),
            ("2020-05", 10.0),
            ("2020-06", 10.0),
            ("2020-07", 0.0),
            ("2020-08", 0.0),
            ("2020-09", 0.0),
            ("2020-10", 0.0),
            ("2020-11", 0.0),
            ("2020-12", 0.0),
        ]
        assert len(p.pricer.required_prices) == 12

    def test_heatmap_example_stock(self):
        p = load_portfolio_file("example_stock")
        intervals = intervals_heatmap(datetime.date(2020, 1, 1), datetime.date(2020, 12, 31))
        returns = TotalPNL().intervals(p, intervals)
        assert returns == [
            ("2020", 220.0),
            ("2020-01", 0.0),
            ("2020-02", -10.0),
            ("2020-03", 90.0),
            ("2020-04", 0.0),
            ("2020-05", -110.0),
            ("2020-06", -10.0),
            ("2020-07", 270.0),
            ("2020-08", -10.0),
            ("2020-09", 0.0),
            ("2020-10", 0.0),
            ("2020-11", 0.0),
            ("2020-12", 0.0),
        ]

    def test_foreign_currency(self):
        p = load_portfolio_str(
            """
plugin "beancount.plugins.auto_accounts"

2020-01-01 commodity CORP
2020-01-01 price EUR 1 USD
2020-01-01 price CORP 10 EUR

2020-01-01 * "Buy"
  Assets:CORP    10 CORP {10 EUR}
  Assets:Cash  -100 EUR

2020-07-01 price EUR 2 USD

2020-07-01 * "Sell"
  Assets:CORP   -10 CORP {10 EUR} @ 11 EUR
  Assets:Cash   110 EUR
  Income:PnL

2020-12-31 price EUR 3 USD
""",
            BEANGROW_CONFIG_CORP,
        )
        # bought for 100 USD, sold for 220 USD
        start_date, end_date = datetime.date(2020, 1, 1), datetime.date(2020, 12, 31)
        assert TotalPNL().single(p, start_date, end_date) == 120
        assert TotalPNL().series(p, start_date, end_date)[-1][1] == 120
