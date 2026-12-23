import datetime
import unittest
from decimal import Decimal as D

from beancount.core.amount import Amount

from fava_portfolio_returns.api.investments import group_stats
from fava_portfolio_returns.test.test import approx2
from fava_portfolio_returns.test.test import load_portfolio_file
from fava_portfolio_returns.test.test import load_portfolio_str


class TestInvestments(unittest.TestCase):
    def test_group_stats(self):
        p = load_portfolio_file("linear_growth_stock")
        stats = group_stats(p, datetime.date(2020, 1, 1), datetime.date(2020, 6, 1))
        assert stats == {
            "units": [
                Amount(D(2), "CORP"),
            ],
            "costValue": D("35"),
            "marketValue": D("70"),
            "totalPnl": D("35"),
            "realizedPnl": D("0"),
            "unrealizedPnl": D("35"),
            "irr": approx2(13.46),
            "mdm": approx2(1.71),
            "twr": 2.5,
            "mdd": D("0"),
        }

    def test_group_stats_partial_timeframe(self):
        p = load_portfolio_file("linear_growth_stock")
        stats = group_stats(p, datetime.date(2020, 1, 1), datetime.date(2020, 3, 1))
        assert stats == {
            "units": [
                Amount(D(1), "CORP"),
            ],
            "costValue": D("10"),
            "marketValue": D("20"),
            "totalPnl": D("10"),
            "realizedPnl": D("0"),
            "unrealizedPnl": D("10"),
            "irr": approx2(62.27),
            "mdm": approx2(0.98),
            "twr": 1.0,
            "mdd": D("0"),
        }

    def test_group_stats_unrealized_partial_timeframe(self):
        p = load_portfolio_file("linear_growth_stock")
        stats = group_stats(p, datetime.date(2020, 3, 1), datetime.date(2020, 6, 1))
        assert stats["totalPnl"] == D("30")
        assert stats["unrealizedPnl"] == D("30")
        assert stats["realizedPnl"] == D("0")

    def test_group_stats_target_currency(self):
        # in USD
        p = load_portfolio_file("target_currency", target_currency="USD")
        stats = group_stats(p, datetime.date(2020, 1, 1), datetime.date(2020, 12, 31))
        assert stats == {
            "units": [
                Amount(D(100), "CORP"),
            ],
            "costValue": D("100"),
            "marketValue": D("200"),
            "totalPnl": D("100"),
            "realizedPnl": D("0"),
            "unrealizedPnl": D("100"),
            "irr": approx2(1.12),
            "mdm": approx2(0.99),
            "twr": 1.0,
            "mdd": D("0"),
        }

        # converted to EUR
        p = load_portfolio_file("target_currency", target_currency="EUR")
        stats = group_stats(p, datetime.date(2020, 1, 1), datetime.date(2020, 12, 31))
        assert stats == {
            "units": [
                Amount(D(100), "CORP"),
            ],
            "costValue": D("50"),  # half of USD
            "marketValue": D("100"),  # half of USD
            "totalPnl": D("50"),  # half of USD
            "realizedPnl": D("0"),
            "unrealizedPnl": D("50"),  # half of USD
            "irr": approx2(1.12),
            "mdm": approx2(0.99),
            "twr": 1.0,
            "mdd": D("0"),
        }

    def test_group_stats_realized(self):
        p = load_portfolio_file("example_stock")
        stats = group_stats(p, datetime.date(2020, 1, 1), datetime.date(2020, 7, 10))
        assert stats == {
            "units": [
                Amount(D(250), "CORP"),
            ],
            "costValue": D("550"),
            "marketValue": D("750"),
            "totalPnl": D("230"),  # market value - cash
            "realizedPnl": D("30"),  # total P/L - unrealized P/L
            "unrealizedPnl": D("200"),  # market value - cost value
            "irr": approx2(2.12),
            "mdm": approx2(0.60),
            "twr": approx2(1.82),
            "mdd": approx2(-0.34),
        }

    def assert_split(self, transactions: str, realized: float, unrealized: float, year=2020, investments=("g_both",)):
        """checks the split of the profit in USD, EUR is worth 1 USD, 2 USD from July 1st and 3 USD from December 31st"""
        ledger = """
plugin "beancount.plugins.auto_accounts"

2020-01-01 commodity CORP
2020-01-01 price CORP 10 EUR
2020-01-01 price EUR 1 USD
2020-07-01 price EUR 2 USD
2020-12-31 price EUR 3 USD

2020-01-01 * "Buy"
  Assets:One    10 CORP {10 EUR}
  Assets:Cash -100 EUR
"""
        p = load_portfolio_str(ledger + transactions, self.TWO_ACCOUNTS, investment_filter=list(investments))
        stats = group_stats(p, datetime.date(year, 1, 1), datetime.date(year, 12, 31))
        assert stats["realizedPnl"] == approx2(D(realized))
        assert stats["unrealizedPnl"] == approx2(D(unrealized))

    TWO_ACCOUNTS = """
investments {
  investment { currency: "CORP" asset_account: "Assets:One" cash_accounts: "Assets:Cash" }
  investment { currency: "CORP" asset_account: "Assets:Two" cash_accounts: "Assets:Cash" }
}
groups {
  group { name: "both" investment: "Assets:One" investment: "Assets:Two" }
}
"""

    def test_split_unsold(self):
        """bought for 100 USD, worth 300 USD"""
        self.assert_split("", realized=0, unrealized=200)

    def test_split_unsold_since_last_year(self):
        """worth 300 USD at the start and 400 USD at the end"""
        self.assert_split("2021-06-01 price EUR 4 USD", realized=0, unrealized=100, year=2021)

    def test_split_partial_sale(self):
        """sold 4 units for 80 USD which were bought for 40 USD, the others were bought for 60 USD"""
        sale = """
2020-07-01 * "Sell"
  Assets:One    -4 CORP {10 EUR} @ 10 EUR
  Assets:Cash   40 EUR
"""
        self.assert_split(sale, realized=40, unrealized=6 * 30 - 60)

    def test_split_lots(self):
        """the lot which was bought for 200 USD is sold for 300 USD"""
        lots = """
2020-07-01 * "Buy"
  Assets:One    10 CORP {10 EUR}
  Assets:Cash -100 EUR

2020-12-31 * "Sell"
  Assets:One   -10 CORP {10 EUR, 2020-07-01} @ 10 EUR
  Assets:Cash  100 EUR
"""
        self.assert_split(lots, realized=100, unrealized=200)

    def test_split_moved(self):
        """nothing is sold, no matter if the lot keeps its date"""
        for lot in "{10 EUR}", "{10 EUR, 2020-01-01}":
            move = f"""
2020-07-01 * "Move"
  Assets:One   -10 CORP {{10 EUR, 2020-01-01}}
  Assets:Two    10 CORP {lot}
"""
            self.assert_split(move, realized=0, unrealized=200)
            # a single account sends or receives the units at the exchange rate of that day
            self.assert_split(move, realized=100, unrealized=0, investments=["a_Assets:One"])
            self.assert_split(move, realized=0, unrealized=100, investments=["a_Assets:Two"])

    def test_split_stock_split(self):
        stock_split = """
2020-07-01 * "Stock split"
  Assets:One   -10 CORP {10 EUR}
  Assets:One    20 CORP {5 EUR}

2020-07-01 price CORP 5 EUR
"""
        self.assert_split(stock_split, realized=0, unrealized=200)

    def test_split_without_cost(self):
        """units without a cost have no unrealized profit, in any currency"""
        without_cost = """
2020-01-01 price CORP 10 USD
2020-12-31 price CORP 30 USD

2020-01-01 * "Buy"
  Assets:Two    10 CORP @ 10 EUR
  Assets:Cash -100 EUR
"""
        self.assert_split(without_cost, realized=200, unrealized=0, investments=["a_Assets:Two"])
