"""Tests for transactions which involve more than one asset."""

import datetime
import unittest

from beancount.core import amount
from beancount.core.number import D

from fava_portfolio_returns.core.shared_transactions import split_shared_transactions
from fava_portfolio_returns.metrics.irr import IRR
from fava_portfolio_returns.metrics.pnl import TotalPNL
from fava_portfolio_returns.test.test import BEANGROW_CONFIG_CORP
from fava_portfolio_returns.test.test import BEANGROW_CONFIG_CORPAB
from fava_portfolio_returns.test.test import approx1
from fava_portfolio_returns.test.test import approx2
from fava_portfolio_returns.test.test import approx3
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


class TestSharedTransactions(unittest.TestCase):
    """CORPA and CORPB are investments, and members of the group CORP"""

    def pnl(self, ledger: str, config=BEANGROW_CONFIG_CORPAB):
        """returns the profit of CORPA, CORPB and their group"""
        result = []
        for investment in ("a_Assets:CORPA", "a_Assets:CORPB", "g_CORP"):
            p = load_portfolio_str(LEDGER_HEADER + ledger, config, investment_filter=[investment])
            pnl = TotalPNL().single(p, START, END)
            # the charts and the headline must agree
            assert TotalPNL().series(p, START, END)[-1][1] == approx2(pnl)
            result.append(pnl)
        return result

    def test_sold_in_one_order(self):
        ledger = (
            BUY_BOTH
            + """
2020-07-01 * "Sell both, 6 USD fee"
  Assets:CORPA     -10 CORPA {10 USD} @ 20 USD
  Assets:CORPB     -10 CORPB {10 USD} @ 10 USD
  Expenses:Fees      6 USD
  Assets:Cash      294 USD
  Income:Gains
"""
        )
        # CORPA was two thirds of the sale and pays two thirds of the fee
        assert self.pnl(ledger) == [approx2(96), approx2(-2), approx2(94)]
        p = load_portfolio_str(LEDGER_HEADER + ledger, BEANGROW_CONFIG_CORPAB, investment_filter=["a_Assets:CORPA"])
        # 100 USD invested for 181 days = 196 USD
        assert IRR().single(p, START, END) == approx3(1.96 ** (365 / 181) - 1)

    def test_trades(self):
        for name, (_, value_a, value_b) in TRADES.items():
            with self.subTest(name):
                assert traded(name, BEANGROW_CONFIG_CORPAB, "a_Assets:CORPA") == value_a
                assert traded(name, BEANGROW_CONFIG_CORPAB, "a_Assets:CORPB") == value_b
                assert traded(name, BEANGROW_CONFIG_CORPAB, "g_CORP") == value_a + value_b

    def test_identical_transactions_on_the_same_day(self):
        sale = """
2020-07-01 * "Sell half of both"
  Assets:CORPA    -5 CORPA {10 USD} @ 15 USD
  Assets:CORPB    -5 CORPB {10 USD} @ 15 USD
  Assets:Cash    150 USD
  Income:Gains
"""
        assert self.pnl(BUY_BOTH + sale + sale) == [approx2(50), approx2(50), approx2(100)]

    def test_exchange(self):
        ledger = """
2020-01-02 * "Buy"
  Assets:CORPA    10 CORPA {10 USD}
  Assets:Cash   -100 USD

2020-07-01 * "Exchange"
  Assets:CORPA   -10 CORPA {10 USD} @ 15 USD
  Assets:CORPB     6 CORPB {25 USD}
  Income:Gains   -50 USD

2020-12-31 price CORPB 30 USD
"""
        assert self.pnl(ledger) == [approx2(50), approx2(30), approx2(80)]

    def test_dividends_in_one_deposit(self):
        ledger = (
            BUY_BOTH
            + """
2020-07-01 * "Dividends, 10% tax withheld"
  Income:CORPA:Dividend   -60 USD
  Income:CORPB:Dividend   -40 USD
  Expenses:Tax             10 USD
  Assets:Cash              90 USD

2020-12-31 price CORPA 10 USD
2020-12-31 price CORPB 10 USD
"""
        )
        assert self.pnl(ledger) == [approx2(54), approx2(36), approx2(90)]
        p = load_portfolio_str(LEDGER_HEADER + ledger, BEANGROW_CONFIG_CORPAB, investment_filter=["g_CORP"])
        assert sum(flow.amount.number or 0 for flow in p.cash_flows() if flow.is_dividend) == 90

    def test_dividend_reinvested_in_other_investment(self):
        ledger = (
            BUY_BOTH
            + """
2020-07-01 * "Dividend of CORPA buys CORPB"
  Income:CORPA:Dividend   -20 USD
  Assets:CORPB              2 CORPB {10 USD}

2020-12-31 price CORPA 10 USD
2020-12-31 price CORPB 10 USD
"""
        )
        assert self.pnl(ledger) == [approx2(20), approx2(0), approx2(20)]

    def test_investment_is_cash_account_of_other_investment(self):
        # CORPB is the second investment
        config = "Assets:CORPA".join(BEANGROW_CONFIG_CORPAB.rsplit("Assets:Cash", 1))
        ledger = """
2020-01-02 * "Buy units of a money market fund"
  Assets:CORPA   100 CORPA @ 1 USD
  Assets:Cash   -100 USD

2020-07-01 * "Pay with them"
  Assets:CORPB     5 CORPB {10 USD}
  Assets:CORPA   -50 CORPA @ 1 USD

2020-12-31 price CORPA 1 USD
2020-12-31 price CORPB 12 USD
"""
        assert self.pnl(ledger, config) == [approx2(0), approx2(10), approx2(10)]

    def test_same_dividend_account(self):
        config = BEANGROW_CONFIG_CORPAB.replace("Income:CORPA:Dividend", "Income:Dividend").replace(
            "Income:CORPB:Dividend", "Income:Dividend"
        )
        ledger = """
2020-01-02 * "Buy"
  Assets:CORPA    10 CORPA {10 USD}
  Assets:CORPB    30 CORPB {10 USD}
  Assets:Cash   -400 USD

2020-07-01 * "Dividend of CORPB, reinvested"
  Income:Dividend   -10 USD
  Assets:CORPB        1 CORPB {10 USD}

2020-07-02 * "Dividend of both, reinvested"
  Income:Dividend   -30 USD
  Assets:CORPA        1 CORPA {10 USD}
  Assets:CORPB        2 CORPB {10 USD}

2020-07-03 * "Dividend of both, in proportion to 110 USD and 330 USD"
  Income:Dividend   -44 USD
  Assets:Cash        44 USD

2020-12-31 price CORPA 10 USD
2020-12-31 price CORPB 10 USD
"""
        assert self.pnl(ledger, config) == [approx2(10 + 11), approx2(10 + 20 + 33), approx2(84)]

    def test_foreign_currencies(self):
        """each investment gets the cash in its own currency, a fee in a third currency is split by value"""
        ledger = """
2020-01-01 price EUR 2 USD
2020-01-01 price CHF 1 USD

2020-01-02 * "Buy"
  Assets:CORPA      10 CORPA {10 USD}
  Assets:CORPB      10 CORPB {15 EUR}
  Expenses:Fees      8 CHF
  Assets:Cash     -100 USD
  Assets:Cash     -150 EUR
  Assets:Cash       -8 CHF
"""
        assert self.pnl(ledger) == [approx2(-2), approx2(-6), approx2(-8)]

    def test_moved_to_other_account_in_two_lots(self):
        """a price does not turn the move into a sale, also if the transaction is only looked at from one account"""
        ledger = (
            BUY_BOTH
            + """
2020-07-01 * "Move to another broker"
  Assets:CORPA     -10 CORPA {10 USD, 2020-01-02} @ 15 USD
  Assets:NewBank     4 CORPA {10 USD, 2020-01-02} @ 15 USD
  Assets:NewBank     6 CORPA {10 USD, 2020-01-02} @ 15 USD
"""
        )
        assert self.pnl(ledger)[0] == approx2(0)

    def test_cannot_tell_if_sold(self):
        """units are received, and most of the gain is missing"""
        ledger = (
            BUY_BOTH
            + """
2020-07-01 * "Exchange"
  Assets:CORPA    -10 CORPA {10 USD} @ 15 USD
  Assets:CORPB     13 CORPB {10 USD, 2020-07-01}
  Assets:Cash     -20 USD
  Income:Gains    -10 USD
"""
        )
        with self.assertLogs(level="WARNING") as logs:
            self.pnl(ledger)
        assert "2020-07-01 'Exchange': cannot tell if CORPA was sold for its price" in logs.output[0]

    def test_fee_in_other_currency_than_investment(self):
        ledger = """
2020-01-01 price EUR 2 USD

2020-01-02 * "Buy"
  Assets:CORPA      10 CORPA {10 USD}
  Assets:CORPB      10 CORPB {10 EUR}
  Expenses:Fees      9 USD
  Assets:Cash     -109 USD
  Assets:Cash     -100 EUR
"""
        assert self.pnl(ledger) == [approx2(-3), approx2(-6), approx2(-9)]

    def test_cost_currency(self):
        ledger = """
2020-01-02 * "Buy"
  Assets:CORPA      10 CORPA {10 USD}
  Assets:CORPB      10 CORPB {10 EUR}
  Assets:Cash     -100 USD
  Assets:Cash     -100 EUR
"""
        for investment, currency in ("a_Assets:CORPA", "USD"), ("a_Assets:CORPB", "EUR"):
            p = load_portfolio_str(
                LEDGER_HEADER + ledger, BEANGROW_CONFIG_CORPAB, target_currency=None, investment_filter=[investment]
            )
            assert p.target_currency == currency

    def test_same_dividend_account_without_price(self):
        config = BEANGROW_CONFIG_CORPAB.replace(":CORPA:Div", ":Div").replace(":CORPB:Div", ":Div")
        ledger = """
2020-01-02 * "Buy"
  Assets:CORPA    10 CORPA {10 USD}
  Assets:CORPB    30 CORPB {10 USD}
  Assets:Cash   -400 USD

2020-06-30 price CORPB 10 USD

2020-07-01 * "Dividend of both"
  Income:Dividend   -40 USD
  Assets:Cash        40 USD
"""
        header = LEDGER_HEADER.replace('plugin "beancount.plugins.implicit_prices"\n', "")
        for investment, dividend in ("a_Assets:CORPA", 10), ("a_Assets:CORPB", 30):
            p = load_portfolio_str(header + ledger, config, investment_filter=[investment])
            assert [flow.amount.number for flow in p.cash_flows() if flow.is_dividend] == [dividend]

    def test_match_accounts(self):
        """a transaction which only posts to a match account belongs to the investments with this account"""
        fee = """
2020-07-01 * "Advisory fee"
  Expenses:Advisory   30 USD
  Assets:Cash        -30 USD

2020-12-31 price CORPA 10 USD
2020-12-31 price CORPB 10 USD
"""
        cash_a = 'asset_account: "Assets:CORPA"'
        config = BEANGROW_CONFIG_CORPAB.replace(cash_a, cash_a + ' match_accounts: "Expenses:Advisory"')
        assert self.pnl(BUY_BOTH + fee, config) == [approx2(-30), approx2(0), approx2(-30)]
        # both investments use the account
        cash_b = 'asset_account: "Assets:CORPB"'
        config = config.replace(cash_b, cash_b + ' match_accounts: "Expenses:Advisory"')
        assert self.pnl(BUY_BOTH + fee, config) == [approx2(-15), approx2(-15), approx2(-30)]

    def test_wash_sale(self):
        """the loss of an earlier sale is added to the cost of CORPA, in the transaction which sells CORPB"""
        ledger = (
            BUY_BOTH
            + """
2020-07-01 * "Sell CORPB"
  Assets:CORPA    -10 CORPA {10 USD}
  Assets:CORPA     10 CORPA {12 USD}
  Assets:CORPB    -10 CORPB {10 USD} @ 15 USD
  Assets:Cash     150 USD
  Income:Gains

2020-12-31 price CORPA 10 USD
"""
        )
        assert self.pnl(ledger) == [approx2(0), approx2(50), approx2(50)]

    def test_moved_to_other_account(self):
        """units move at cost, the receiving account gets the gain"""
        config = BEANGROW_CONFIG_CORPAB.replace('currency: "CORPB"', 'currency: "CORPA"')
        ledger = """
2020-01-02 * "Buy"
  Assets:CORPA    10 CORPA {10 USD}
  Assets:Cash   -100 USD

2020-07-01 price CORPA 15 USD

2020-07-01 * "Move to another broker"
  Assets:CORPA   -10 CORPA {10 USD}
  Assets:CORPB    10 CORPA {10 USD}

2020-12-31 price CORPA 18 USD
"""
        assert self.pnl(ledger, config) == [approx2(0), approx2(80), approx2(80)]
        # with a price, or with a stock split
        ledger = ledger.replace("-10 CORPA {10 USD}", "-10 CORPA {10 USD} @ 15 USD")
        assert self.pnl(ledger, config) == [approx2(0), approx2(80), approx2(80)]
        ledger = ledger.replace("10 CORPA {10 USD}\n\n2020-12", "20 CORPA {5 USD}\n\n2020-12")
        assert self.pnl(ledger, config) == [approx2(0), approx2(260), approx2(260)]

    SEND = """
2020-01-02 * "Buy"
  Assets:Old:CORPA    10 CORPA {30 USD}
  Assets:Old:CORPB    10 CORPB {10 USD}
  Assets:Cash       -400 USD

2020-07-01 * "Send"
  Assets:Old:CORPA   -10 CORPA {30 USD}
  Assets:Old:CORPB   -10 CORPB {10 USD}
  Assets:Transfer    400 USD
"""
    RECEIVE = """
2020-07-03 * "Receive, with a new cost"
  Assets:CORPA        10 CORPA {8 USD}
  Assets:CORPB        10 CORPB {8 USD}
  Assets:Transfer   -400 USD
  Equity:Restatement
"""
    PRICES = """
2020-12-31 price CORPA 33 USD
2020-12-31 price CORPB 12 USD
"""
    TRANSFER_CONFIG = BEANGROW_CONFIG_CORPAB.replace("Assets:Cash", "Assets:Transfer")

    def test_received_from_other_account(self):
        """the receiving broker restates the cost, only the sender's transaction tells what each fund was worth"""
        ledger = self.SEND + self.RECEIVE + self.PRICES
        assert self.pnl(ledger, self.TRANSFER_CONFIG) == [approx2(30), approx2(20), approx2(50)]
        # the units and the amount are rounded
        rounded = ledger.replace("10 CORPA {8", "9.999 CORPA {8").replace("-400 USD\n  Equity", "-400.01 USD\n  Equity")
        assert self.pnl(rounded, self.TRANSFER_CONFIG) == [approx1(30), approx1(20), approx1(50)]

    def test_restatement_account(self):
        """the restatement can be booked to an income account, or to an account which is configured as cash"""
        ledger = self.SEND + self.RECEIVE.replace("Equity", "Income") + self.PRICES
        assert self.pnl(ledger, self.TRANSFER_CONFIG) == [approx2(30), approx2(20), approx2(50)]
        cash = 'cash_accounts: "Assets:Transfer"'
        config = self.TRANSFER_CONFIG.replace(cash, cash + ' cash_accounts: "Income:Restatement"')
        # the restated 240 USD are money received, in proportion to the cost of the sender
        assert self.pnl(ledger, config) == [approx2(30 + 180), approx2(20 + 60), approx2(290)]

    def test_received_with_two_postings(self):
        receive = self.RECEIVE.replace("-400 USD", "-300 USD\n  Assets:Transfer   -100 USD")
        ledger = self.SEND + receive + self.PRICES
        assert self.pnl(ledger, self.TRANSFER_CONFIG) == [approx2(30), approx2(20), approx2(50)]

    def test_buy_with_other_account(self):
        """a purchase which is partly paid from an account which is not configured is not a transfer"""
        ledger = BUY_BOTH.replace("-200 USD", "-150 USD\n  Assets:Savings   -50 USD")
        with self.assertNoLogs("fava_portfolio_returns", "WARNING"):
            assert self.pnl(ledger) == [approx2(25), approx2(25), approx2(50)]

    def test_received_from_two_accounts(self):
        """two transfers on one day look the same, only their sum is known"""
        send_2 = self.SEND.replace("Old", "Older").replace("{30", "{0").replace("{10", "{30").replace("{0", "{10")
        ledger = self.SEND + send_2 + self.RECEIVE + self.RECEIVE + self.PRICES
        # the units of each fund cost 400 USD
        assert self.pnl(ledger, self.TRANSFER_CONFIG) == [approx2(660 - 400), approx2(240 - 400), approx2(100)]

    def test_received_from_unknown_account(self):
        """without the sender, all that is known is the total"""
        for send in "", self.SEND.replace("2020-07-01", "2020-05-01"):
            with self.assertLogs("fava_portfolio_returns.core.shared_transactions", "WARNING") as logs:
                assert self.pnl(send + self.RECEIVE + self.PRICES, self.TRANSFER_CONFIG)[2] == approx2(50)
            assert "2020-07-03 'Receive, with a new cost'" in logs.output[0]

    def test_buy_after_sale_of_same_units(self):
        """the purchase is not a transfer from the sale, although the units and the amount are the same"""
        ledger = (
            BUY_BOTH.replace("{10 USD}", "{5 USD}").replace("-200", "-100")
            + """
2020-07-01 * "Sell"
  Assets:CORPA    -10 CORPA {5 USD}
  Assets:CORPB    -10 CORPB {5 USD}
  Assets:Cash     200 USD
  Income:Gains

2020-07-15 * "Buy again"
  Assets:CORPA     10 CORPA {12 USD}
  Assets:CORPB     10 CORPB {8 USD}
  Assets:Cash    -200 USD

2020-12-31 price CORPA 12 USD
2020-12-31 price CORPB 8 USD
"""
        )
        assert self.pnl(ledger) == [approx2(50), approx2(50), approx2(100)]

    def test_split_by_plugin(self):
        """plugins often copy a transaction and only replace its postings, both copies have the same metadata"""
        p = load_portfolio_str(LEDGER_HEADER + BUY_BOTH, BEANGROW_CONFIG_CORPAB, investment_filter=["g_CORP"])
        (txn,) = p.account_data_list[0].transactions
        half = [
            posting._replace(units=amount.div(posting.units, D("2")) if posting.units else None)
            for posting in txn.postings
        ]
        copies = [txn._replace(postings=half), txn._replace(postings=half)]
        account_data_map = {ad.account: ad._replace(transactions=copies) for ad in p.account_data_list}
        result = split_shared_transactions(account_data_map, [], p.portfolio.beangrow_cfg, p.pricer.price_map)
        assert [[flow.amount.number for flow in ad.cash_flows] for ad in result.values()] == [[-50, -50], [-50, -50]]
