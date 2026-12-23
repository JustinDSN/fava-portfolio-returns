"""Tests for transactions which involve more than one asset."""

import datetime
import unittest

from fava_portfolio_returns.metrics.pnl import TotalPNL
from fava_portfolio_returns.test.test import BEANGROW_CONFIG_CORP
from fava_portfolio_returns.test.test import approx2
from fava_portfolio_returns.test.test import load_portfolio_str

START = datetime.date(2020, 1, 1)
END = datetime.date(2020, 12, 31)

LEDGER_HEADER = """
plugin "beancount.plugins.auto_accounts"
plugin "beancount.plugins.implicit_prices"

2020-01-01 commodity CORP
2020-01-01 commodity CORPA
2020-01-01 commodity CORPB
"""


# {name: (transaction, value of the units of CORPA, value of the units of CORPB)}
TRADES = {
    "buy both, commission is part of the cost": (
        """
2020-07-01 * "Buy"
  Assets:CORPA    10 CORPA {10.5 USD} @ 10 USD
  Assets:CORPB    10 CORPB {10.5 USD} @ 10 USD
  Assets:Cash   -210 USD
""",
        -105,
        -105,
    ),
    "transfer at cost, price on the outgoing units": (
        """
2020-07-01 * "Transfer"
  Assets:CORPA   -10 CORPA {10 USD} @ 15 USD
  Assets:CORPB    10 CORPB {10 USD}
""",
        100,
        -100,
    ),
    "sell both": (
        """
2020-07-01 * "Sell"
  Assets:CORPA   -10 CORPA {10 USD} @ 15 USD
  Assets:CORPB   -10 CORPB {10 USD} @ 17 USD
  Assets:Cash    320 USD
  Income:Gains
""",
        150,
        170,
    ),
    "sell both, the gain and the loss cancel": (
        """
2020-07-01 * "Sell"
  Assets:CORPA   -10 CORPA {10 USD} @ 15 USD
  Assets:CORPB   -10 CORPB {10 USD} @ 5 USD
  Assets:Cash    200 USD
""",
        150,
        50,
    ),
    "sell both, one is worthless": (
        """
2020-07-01 * "Sell"
  Assets:CORPA   -10 CORPA {10 USD} @ 15 USD
  Assets:CORPB   -10 CORPB {10 USD} @ 0 USD
  Assets:Cash    150 USD
  Income:Gains
""",
        150,
        0,
    ),
    "sell and buy, commission is part of the cost": (
        """
2020-07-01 * "Sell and buy"
  Assets:CORPA   -10 CORPA {10 USD} @ 15 USD
  Assets:CORPB    10 CORPB {10.4 USD} @ 10 USD
  Assets:Cash     46 USD
  Income:Gains
""",
        150,
        -104,
    ),
    "sell both, the fee is only part of the gain": (
        """
2020-07-01 * "Sell"
  Assets:CORPA   -10 CORPA {10 USD} @ 20 USD
  Assets:CORPB   -10 CORPB {10 USD} @ 10 USD
  Assets:Cash    294 USD
  Income:Gains
""",
        196,
        98,
    ),
    "sell a winner and a loser, the fee is more than the net gain": (
        """
2020-07-01 * "Sell"
  Assets:CORPA   -10 CORPA {10 USD} @ 15 USD
  Assets:CORPB   -10 CORPB {10 USD} @ 5 USD
  Assets:Cash    196 USD
  Income:Gains
""",
        147,
        49,
    ),
    "transfer at cost, price close to the cost": (
        """
2020-07-01 * "Transfer"
  Assets:CORPA   -10 CORPA {10 USD} @ 10.005 USD
  Assets:CORPB    10 CORPB {10 USD}
""",
        100,
        -100,
    ),
    "sell one, move the other one at cost": (
        """
2020-07-01 * "Sell and move"
  Assets:CORPA      -10 CORPA {10 USD} @ 15 USD
  Assets:CORPB      -10 CORPB {10 USD} @ 12 USD
  Assets:NewBank     10 CORPB {10 USD}
  Assets:Cash       150 USD
  Income:Gains
""",
        150,
        100,
    ),
    "exchange": (
        """
2020-07-01 * "Exchange"
  Assets:CORPA   -10 CORPA {10 USD} @ 15 USD
  Assets:CORPB    10 CORPB {15 USD}
  Income:Gains
""",
        150,
        -150,
    ),
    "cover two short positions": (
        """
2020-07-01 * "Cover"
  Assets:CORPA    10 CORPA {10 USD} @ 5 USD
  Assets:CORPB    10 CORPB {10 USD} @ 7 USD
  Assets:Cash   -120 USD
  Income:Gains
""",
        -50,
        -70,
    ),
}


def traded(name: str, config: str, investment: str) -> float:
    """returns the cash flows of an investment in a transaction of TRADES"""
    # the lots which are closed by the transaction
    number = {"buy both, commission is part of the cost": 0, "cover two short positions": -10}.get(name, 10)
    lots = f"""
2020-01-02 * "Open"
  Assets:CORPA   {number} CORPA {{10 USD}}
  Assets:Cash

2020-01-02 * "Open"
  Assets:CORPB   {number} CORPB {{10 USD}}
  Assets:Cash
"""
    p = load_portfolio_str(
        LEDGER_HEADER + (lots if number else "") + TRADES[name][0], config, investment_filter=[investment]
    )
    return sum(float(flow.amount.number or 0) for flow in p.cash_flows() if flow.date == datetime.date(2020, 7, 1))


class TestOtherAsset(unittest.TestCase):
    """CORP is an investment, the other asset in the transaction is not"""

    def test_sold_in_one_order(self):
        p = load_portfolio_str(
            LEDGER_HEADER
            + """
2020-01-02 * "Buy"
  Assets:CORP     10 CORP {10 USD}
  Assets:Other    10 OTHER {10 USD}
  Assets:Cash   -200 USD

2020-07-01 * "Sell both"
  Assets:CORP    -10 CORP {10 USD} @ 15 USD
  Assets:Other   -10 OTHER {10 USD} @ 17 USD
  Assets:Cash    320 USD
  Income:Gains
""",
            BEANGROW_CONFIG_CORP,
        )
        # bought for 100 USD, sold for 150 USD
        assert TotalPNL().single(p, START, END) == approx2(50)

    def test_trades(self):
        config = BEANGROW_CONFIG_CORP.replace("CORP", "CORPA")
        for name, (_, value_a, _) in TRADES.items():
            if "fee" in name:
                # without the other investment, the fee is not split
                continue
            with self.subTest(name):
                assert traded(name, config, "a_Assets:CORPA") == value_a


BUY_BOTH = """
2020-01-02 * "Buy"
  Assets:CORPA    10 CORPA {10 USD}
  Assets:CORPB    10 CORPB {10 USD}
  Assets:Cash   -200 USD
"""
