import datetime
import unittest
from pathlib import Path

from beancount.core.amount import Amount
from beancount.core.number import D

from fava_portfolio_returns._vendor.beangrow.investments import CashFlow
from fava_portfolio_returns.core.intervals import intervals_yearly
from fava_portfolio_returns.metrics.irr import IRR
from fava_portfolio_returns.metrics.irr import is_irr
from fava_portfolio_returns.test.test import BEANGROW_CONFIG_CORP
from fava_portfolio_returns.test.test import approx3
from fava_portfolio_returns.test.test import load_portfolio_file
from fava_portfolio_returns.test.test import load_portfolio_str


class TestIRR(unittest.TestCase):
    def test_intervals(self):
        p = load_portfolio_file(Path("example/example.beancount"), investment_filter=["g_Gold"])
        intervals = intervals_yearly(datetime.date(2008, 1, 1), datetime.date(2023, 1, 1))
        returns = IRR().intervals(p, intervals)
        assert returns == [
            ("2008", 0.0),
            ("2009", 0.0),
            ("2010", 0.0),
            ("2011", 0.0),
            ("2012", 0.0),
            ("2013", 0.0),
            ("2014", 0.0),
            ("2015", 0.0),
            ("2016", 0.0),
            ("2017", 0.0),
            ("2018", 0.0),
            ("2019", 0.0),
            ("2020", approx3(0.132)),
            ("2021", approx3(-0.076)),
            ("2022", approx3(0.072)),
            ("2023", 0.0),
        ]

    def test_series_savings_plan(self):
        p = load_portfolio_file("savings_plan")
        returns = IRR().single(p, datetime.date(2020, 1, 1), datetime.date(2020, 5, 1))
        assert returns == approx3(5.700)

    def test_series_savings_plan_daily(self):
        p = load_portfolio_file("savings_plan_daily")
        assert IRR().single(p, datetime.date(2020, 1, 1), datetime.date(2020, 1, 2)) == approx3(2.351)
        assert IRR().single(p, datetime.date(2020, 1, 1), datetime.date(2020, 1, 3)) == approx3(5.064)
        assert IRR().single(p, datetime.date(2020, 1, 1), datetime.date(2020, 1, 4)) == approx3(7.578)

    def test_stock(self):
        p = load_portfolio_str(
            """
plugin "beancount.plugins.auto_accounts"
plugin "beancount.plugins.implicit_prices"

2020-01-01 commodity CORP
  name: "Example Stock"

2020-01-01 * "Buy 100 CORP @ 1 USD"
  Assets:Cash                           -107.50 USD
  Assets:CORP                               100 CORP {1 USD}
  Expenses:Fees                             7.5 USD

2020-12-31 price CORP 1.5 USD
            """,
            BEANGROW_CONFIG_CORP,
        )

        # IRR: 107.50 USD invested for 1 day = 100 USD
        # 107.5*(1+x)^(1/365) = 100
        assert IRR().single(p, datetime.date(2020, 1, 1), datetime.date(2020, 1, 1)) == approx3(-0.999)

        # IRR: 107.50 USD invested for 31 days = 100 USD
        # 107.5*(1+x)^(31/365) = 100
        assert IRR().single(p, datetime.date(2020, 1, 1), datetime.date(2020, 1, 31)) == approx3(-0.573)

        # IRR: 107.50 USD invested for 364 days = 100 USD
        # 107.5*(1+x)^(364/365) = 100
        assert IRR().single(p, datetime.date(2020, 1, 1), datetime.date(2020, 12, 30)) == approx3(-0.069)

        # IRR: 107.50 USD invested for 1 year = 150 USD
        # 107.5*(1+x)^(365/365) = 150
        assert IRR().single(p, datetime.date(2020, 1, 1), datetime.date(2020, 12, 31)) == approx3(0.395)

    def test_no_cash_flows(self):
        p = load_portfolio_str(
            """
plugin "beancount.plugins.auto_accounts"
plugin "beancount.plugins.implicit_prices"

2020-01-01 commodity CORP

2020-01-01 * "Transfer in"
  Assets:CORP                                10 CORP {10 USD}
  Equity:Opening-Balances

2020-06-01 price CORP 15 USD
            """,
            BEANGROW_CONFIG_CORP,
        )
        result = IRR().single(p, datetime.date(2020, 1, 1), datetime.date(2020, 6, 1))
        assert result == 0

    def test_no_solution(self):
        """money out, in and out again: no rate explains these cash flows"""
        ledger = """
plugin "beancount.plugins.auto_accounts"

2020-01-01 commodity CORP

2020-01-01 * "Buy"
  Assets:CORP   100 CORP {1 USD}
  Assets:Cash  -100 USD

2020-12-31 * "Sell"
  Assets:CORP  -100 CORP {1 USD} @ 1.5 USD
  Assets:Cash   150 USD
  Income:PnL

2021-12-31 * "Late fee"
  Income:CORP:Dividend  100 USD
  Assets:Cash          -100 USD
"""
        p = load_portfolio_str(ledger, BEANGROW_CONFIG_CORP)
        assert IRR().single(p, datetime.date(2020, 1, 1), datetime.date(2021, 12, 31)) is None
        # the first year on its own has a solution
        assert IRR().single(p, datetime.date(2020, 1, 1), datetime.date(2020, 12, 31)) == approx3(0.5)

    def test_total_loss(self):
        buy = """
plugin "beancount.plugins.auto_accounts"

2020-01-01 commodity CORP

2020-01-01 * "Buy"
  Assets:CORP    10 CORP {10 USD}
  Assets:Cash  -100 USD
"""
        dividend_and_buy = """
2020-02-01 * "Dividend"
  Income:CORP:Dividend  -5 USD
  Assets:Cash            5 USD

2020-03-01 * "Buy"
  Assets:CORP    10 CORP {10 USD}
  Assets:Cash  -100 USD
"""
        worthless = """
2020-07-01 price CORP 0 USD
"""
        sold = """
2020-07-01 * "Sell"
  Assets:CORP   -10 CORP {10 USD} @ 0 USD
  Assets:Cash     0 USD
  Income:PnL
"""
        start, end = datetime.date(2020, 1, 1), datetime.date(2020, 12, 31)
        for ledger in (
            buy + worthless,
            buy + sold,
            # written off, without a cash posting
            buy + sold.replace("  Assets:Cash     0 USD\n", ""),
            buy + sold.replace("  Assets:Cash     0 USD\n", "").replace("Income:PnL", "Expenses:Loss"),
            buy + dividend_and_buy + worthless,
            buy + dividend_and_buy + sold.replace("-10 CORP {10 USD}", "-20 CORP {}"),
        ):
            with self.subTest(ledger):
                assert IRR().single(load_portfolio_str(ledger, BEANGROW_CONFIG_CORP), start, end) == -1

    def test_partial_loss(self):
        """no rate explains the cash flows, but not everything was lost"""
        ledger = """
plugin "beancount.plugins.auto_accounts"

2020-01-01 commodity CORP

2020-01-01 * "Buy"
  Assets:CORP    20 CORP {10 USD}
  Assets:Cash  -200 USD

2020-01-01 * "Sell half"
  Assets:CORP   -10 CORP {10 USD} @ 13 USD
  Assets:Cash   130 USD
  Income:PnL

2020-07-01 price CORP 0 USD
"""
        p = load_portfolio_str(ledger, BEANGROW_CONFIG_CORP)
        assert IRR().single(p, datetime.date(2020, 1, 1), datetime.date(2020, 12, 31)) is None

    def test_is_irr(self):
        def flows(*amounts):
            return [
                CashFlow(datetime.date.fromisoformat(date), Amount(D(amount), "USD"), False, "cash", "", None)
                for date, amount in amounts
            ]

        assert is_irr(0.5, flows(("2020-01-01", -100), ("2020-12-31", 150)))
        assert not is_irr(0.4, flows(("2020-01-01", -100), ("2020-12-31", 150)))
        # both solutions, 10% and 20%
        two = flows(("2020-01-01", -100), ("2020-12-31", 230), ("2021-12-31", -132))
        assert is_irr(0.1, two)
        assert is_irr(0.2, two)
        # 30% lost within two days, and only costs
        assert is_irr(-1, flows(("2020-01-01", -100), ("2020-01-03", 70)))
        assert not is_irr(-1, flows(("2020-01-01", -100), ("2020-06-01", -50)))
        # only income, and a gain within the same day
        assert not is_irr(-1, flows(("2020-01-01", 100), ("2020-06-01", 50)))
        assert not is_irr(-1, flows(("2020-01-01", -100), ("2020-01-01", 150)))
