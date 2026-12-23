import datetime
import unittest

from fava_portfolio_returns.api.compare import NamedSeries
from fava_portfolio_returns.api.compare import compare_chart
from fava_portfolio_returns.metrics.twr import TWR
from fava_portfolio_returns.test.test import BEANGROW_CONFIG_CORP
from fava_portfolio_returns.test.test import approx2
from fava_portfolio_returns.test.test import load_portfolio_file
from fava_portfolio_returns.test.test import load_portfolio_str


class TestCompare(unittest.TestCase):
    def test_savings_plan_returns(self):
        p = load_portfolio_file("savings_plan")
        series = compare_chart(p, datetime.date(2020, 1, 1), datetime.date(2020, 4, 1), "returns", ["c_CORP"])
        assert len(series) == 2
        assert series[0].name == "portfolio"
        assert series[0].data == [
            (datetime.date(2020, 1, 1), 0.0),
            (datetime.date(2020, 2, 1), 0.2),
            (datetime.date(2020, 3, 1), approx2(0.33)),
            (datetime.date(2020, 4, 1), approx2(0.43)),
        ]
        assert series[1].name == "CORP (CORP)"
        assert series[1].data == [
            (datetime.date(2020, 1, 1), 0.0),
            (datetime.date(2020, 2, 1), 0.5),
            (datetime.date(2020, 3, 1), 1),
            (datetime.date(2020, 4, 1), 1.5),
        ]

    def test_savings_plan_twr(self):
        p = load_portfolio_file("savings_plan")
        series = compare_chart(p, datetime.date(2020, 1, 1), datetime.date(2020, 4, 1), "twr", ["c_CORP"])
        assert len(series) == 2
        assert series[0].name == "portfolio"
        assert series[0].data == [
            # TWR is identical to price series, because effects of cash flows are eliminated
            (datetime.date(2020, 1, 1), 0.0),
            (datetime.date(2020, 2, 1), 0.5),
            (datetime.date(2020, 3, 1), 1.0),
            (datetime.date(2020, 4, 1), 1.5),
        ]
        assert series[1].name == "CORP (CORP)"
        assert series[1].data == [
            (datetime.date(2020, 1, 1), 0.0),
            (datetime.date(2020, 2, 1), 0.5),
            (datetime.date(2020, 3, 1), 1.0),
            (datetime.date(2020, 4, 1), 1.5),
        ]

    def test_savings_plan_middle(self):
        p = load_portfolio_file("savings_plan")
        series = compare_chart(p, datetime.date(2020, 3, 1), datetime.date(2020, 4, 1), "returns", ["c_CORP"])
        assert series == [
            NamedSeries(
                name="portfolio",
                data=[
                    # starts with the value of the day before, 20%
                    (datetime.date(2020, 2, 29), 0.0),
                    (datetime.date(2020, 3, 1), approx2(0.13)),
                    (datetime.date(2020, 4, 1), approx2(0.23)),
                ],
                cashFlows=[(datetime.date(2020, 3, 1), -20.0), (datetime.date(2020, 4, 1), -25.0)],
            ),
            NamedSeries(
                name="CORP (CORP)",
                data=[
                    (datetime.date(2020, 2, 29), 0.0),
                    (datetime.date(2020, 3, 1), approx2(0.33)),
                    (datetime.date(2020, 4, 1), approx2(0.67)),
                ],
                cashFlows=[],
            ),
        ]

    def test_linear_growth_stock_returns(self):
        p = load_portfolio_file("linear_growth_stock")
        series = compare_chart(p, datetime.date(2020, 1, 1), datetime.date(2020, 6, 1), "returns", ["c_CORP"])
        assert series == [
            NamedSeries(
                name="portfolio",
                data=[
                    (datetime.date(2020, 1, 1), 0.0),
                    (datetime.date(2020, 2, 1), 0.5),
                    (datetime.date(2020, 3, 1), 1.0),
                    (datetime.date(2020, 4, 1), approx2(0.42)),  # returns dropped because of investment
                    (datetime.date(2020, 5, 1), approx2(0.71)),
                    (datetime.date(2020, 6, 1), 1.0),
                ],
                cashFlows=[(datetime.date(2020, 1, 1), -10.0), (datetime.date(2020, 4, 1), -25.0)],
            ),
            NamedSeries(
                name="CORP (CORP)",
                data=[
                    (datetime.date(2020, 1, 1), 0.0),
                    (datetime.date(2020, 2, 1), 0.5),
                    (datetime.date(2020, 3, 1), 1.0),
                    (datetime.date(2020, 4, 1), 1.5),
                    (datetime.date(2020, 5, 1), 2.0),
                    (datetime.date(2020, 6, 1), 2.5),
                ],
                cashFlows=[],
            ),
        ]

    def test_linear_growth_stock_twr(self):
        p = load_portfolio_file("linear_growth_stock")
        series = compare_chart(p, datetime.date(2020, 1, 1), datetime.date(2020, 6, 1), "twr", ["c_CORP"])
        assert series == [
            NamedSeries(
                name="portfolio",
                data=[
                    # TWR is identical to price series, because effects of cash flows are eliminated
                    (datetime.date(2020, 1, 1), 0.0),
                    (datetime.date(2020, 2, 1), 0.5),
                    (datetime.date(2020, 3, 1), 1.0),
                    (datetime.date(2020, 4, 1), 1.5),
                    (datetime.date(2020, 5, 1), 2.0),
                    (datetime.date(2020, 6, 1), 2.5),
                ],
                cashFlows=[(datetime.date(2020, 1, 1), -10.0), (datetime.date(2020, 4, 1), -25.0)],
            ),
            NamedSeries(
                name="CORP (CORP)",
                data=[
                    (datetime.date(2020, 1, 1), 0.0),
                    (datetime.date(2020, 2, 1), 0.5),
                    (datetime.date(2020, 3, 1), 1.0),
                    (datetime.date(2020, 4, 1), 1.5),
                    (datetime.date(2020, 5, 1), 2.0),
                    (datetime.date(2020, 6, 1), 2.5),
                ],
                cashFlows=[],
            ),
        ]

    def test_portfolio_common_date_doesnt_change_twr(self):
        # test to prevent wrong TWR calculation if some dates in the beginning of the series have to be omitted
        # (if the common date is later than the first date)
        p = load_portfolio_file("portfolio_vs_currency", investment_filter=["c_CORP1"])
        # common date is 2020-02-05 since CORP2 doesn't have earlier pricing or transactions
        # presence of c_CORP2 in the filter changes the starting date from 2020-02-01 to 2020-02-05
        series = compare_chart(p, datetime.date(2020, 1, 1), datetime.date(2020, 3, 15), "twr", ["c_CORP1", "c_CORP2"])
        # Note that TWR Returns of the portfolio and stock price should be identical because there were no fees or
        # any other cash flows that would create the difference
        assert series == [
            NamedSeries(
                name="portfolio",
                data=[
                    (datetime.date(2020, 2, 5), 0.0),
                    (datetime.date(2020, 2, 10), 0.25),
                    (datetime.date(2020, 3, 1), approx2(0.67)),
                ],
                cashFlows=[(datetime.date(2020, 2, 10), -150.0)],
            ),
            NamedSeries(
                name="CORP1 (CORP1)",
                data=[
                    (datetime.date(2020, 2, 5), 0.0),
                    (datetime.date(2020, 2, 10), 0.25),
                    (datetime.date(2020, 3, 1), approx2(0.67)),
                ],
                cashFlows=[],
            ),
            NamedSeries(
                name="CORP2 (CORP2)",
                data=[
                    (datetime.date(2020, 2, 5), 0.0),
                    (datetime.date(2020, 3, 10), 0.5),
                ],
                cashFlows=[],
            ),
        ]

    PRICE_CHANGES_ON_FIRST_DAY = """
plugin "beancount.plugins.auto_accounts"

2019-01-01 commodity CORP
2019-01-01 commodity INDEX

2019-06-01 * "Buy"
  Assets:CORP    10 CORP {10 USD}
  Assets:Cash  -100 USD

2019-06-01 price CORP 10 USD
2020-01-01 price CORP 12 USD
2020-07-01 price CORP 15 USD
"""

    def compare(self, ledger: str, year: int, compare_with: list[str]):
        """returns {name: data}, and checks that the end of the portfolio line is the TWR of the year"""
        p = load_portfolio_str(ledger, BEANGROW_CONFIG_CORP)
        start, end = datetime.date(year, 1, 1), datetime.date(year, 12, 31)
        series = {serie.name: serie.data for serie in compare_chart(p, start, end, "twr", compare_with)}
        assert series["portfolio"][-1][1] == approx2(TWR().single(p, start, end))
        return series

    def test_price_changes_on_first_day(self):
        expected = [
            (datetime.date(2019, 12, 31), 0.0),
            (datetime.date(2020, 1, 1), approx2(0.2)),
            (datetime.date(2020, 7, 1), approx2(0.5)),
        ]
        assert self.compare(self.PRICE_CHANGES_ON_FIRST_DAY, 2020, []) == {"portfolio": expected}
        # the last price before the time frame is from 2019-06-01
        series = self.compare(self.PRICE_CHANGES_ON_FIRST_DAY, 2020, ["c_CORP"])
        assert series == {"portfolio": expected, "CORP (CORP)": expected}

    def test_start_before_first_purchase(self):
        expected = [(datetime.date(2019, 6, 1), 0.0)]
        series = self.compare(self.PRICE_CHANGES_ON_FIRST_DAY, 2019, ["c_CORP"])
        assert series == {"portfolio": expected, "CORP (CORP)": expected}

    def test_price_starts_within_time_frame(self):
        """all lines start at the first price, because there is nothing to compare before"""
        ledger = (
            self.PRICE_CHANGES_ON_FIRST_DAY
            + """
2020-03-01 price INDEX 100 USD
2020-09-01 price INDEX 110 USD
"""
        )
        p = load_portfolio_str(ledger, BEANGROW_CONFIG_CORP)
        series = compare_chart(p, datetime.date(2020, 1, 1), datetime.date(2020, 12, 31), "twr", ["c_INDEX"])
        assert [serie.data for serie in series] == [
            [(datetime.date(2020, 3, 1), 0.0), (datetime.date(2020, 7, 1), approx2(0.25))],
            [(datetime.date(2020, 3, 1), 0.0), (datetime.date(2020, 9, 1), approx2(0.1))],
        ]
