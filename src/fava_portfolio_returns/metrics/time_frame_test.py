import datetime
import unittest

from fava_portfolio_returns.metrics.irr import IRR
from fava_portfolio_returns.metrics.mdm import ModifiedDietzMethod
from fava_portfolio_returns.metrics.pnl import TotalPNL
from fava_portfolio_returns.metrics.twr import TWR
from fava_portfolio_returns.test.test import BEANGROW_CONFIG_CORP
from fava_portfolio_returns.test.test import approx3
from fava_portfolio_returns.test.test import load_portfolio_str


class TestTimeFrame(unittest.TestCase):
    """all metrics start with the value at the end of the previous day"""

    def test_price_changes_on_first_day(self):
        p = load_portfolio_str(
            """
plugin "beancount.plugins.auto_accounts"

2019-01-01 commodity CORP

2019-06-01 * "Buy"
  Assets:CORP    10 CORP {10 USD}
  Assets:Cash  -100 USD

2019-06-01 price CORP 10 USD
2020-01-01 price CORP 15 USD
""",
            BEANGROW_CONFIG_CORP,
        )
        start, end = datetime.date(2020, 1, 1), datetime.date(2020, 12, 30)
        assert TotalPNL().single(p, start, end) == 50
        assert IRR().single(p, start, end) == approx3(0.5)
        assert ModifiedDietzMethod().single(p, start, end) == approx3(0.5)
        assert TWR().single(p, start, end) == approx3(0.5)
        assert TWR().series(p, start, end) == [(start, approx3(0.5))]

    def test_exchange_rate_changes_on_first_day(self):
        ledger = """
plugin "beancount.plugins.auto_accounts"

2019-01-01 commodity CORP

2019-01-01 price EUR 1 USD
2019-06-01 price CORP 10 EUR
2020-01-01 price EUR 2 USD
2021-01-01 price EUR 5 USD

2019-06-01 * "Buy"
  Assets:CORP    10 CORP {10 EUR}
  Assets:Cash  -100 EUR
"""
        p = load_portfolio_str(ledger, BEANGROW_CONFIG_CORP, target_currency="USD")
        # the exchange rate of the day after the time frame does not matter
        start, end = datetime.date(2020, 1, 1), datetime.date(2020, 12, 31)
        assert TotalPNL().single(p, start, end) == 100
        assert IRR().single(p, start, end) == approx3(0.997)
        assert ModifiedDietzMethod().single(p, start, end) == approx3(1)
        assert TWR().single(p, start, end) == approx3(1)
