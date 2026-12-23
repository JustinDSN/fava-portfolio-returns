import datetime
import itertools
import logging
import math
from collections.abc import Iterable
from typing import Generator
from typing import Optional

from beancount.core.number import ZERO

from fava_portfolio_returns.api.portfolio import portfolio_values
from fava_portfolio_returns.core.intervals import ONE_DAY
from fava_portfolio_returns.core.portfolio import FilteredPortfolio
from fava_portfolio_returns.metrics.base import MetricBase
from fava_portfolio_returns.metrics.base import OptionalSeries

logger = logging.getLogger(__name__)


class TWR(MetricBase):
    """
    Time-Weighted Rate of Return

    Time-Weighted Return (TWR) eliminates the effects of cash flows.
    TWR includes all dividends and fees, i.e. the price of stock X won't match the TWR of a portfolio with a savings plan for X.
    It is not available (None) if more than the value of the portfolio is lost on a single day. This is possible if a large
    purchase loses value on the same day, because the return of a day is relative to the value of the previous day.
    """

    def single(self, p: FilteredPortfolio, start_date: datetime.date, end_date: datetime.date) -> Optional[float]:
        # start with the value of the day before, to include the returns of the first day
        growth_factors = [factor for _date, factor in subperiod_returns(p, start_date - ONE_DAY, end_date)]
        return math.prod(growth_factors) - 1.0 if is_available(growth_factors) else None

    def series(self, p: FilteredPortfolio, start_date: datetime.date, end_date: datetime.date) -> OptionalSeries:
        twr: Optional[float] = 1.0
        twrs: dict[datetime.date, Optional[float]] = {}
        for date, growth_factor in subperiod_returns(p, start_date - ONE_DAY, end_date):
            # there is no return for the rest of the series
            twr = twr * growth_factor if twr is not None and is_available([growth_factor]) else None
            # show the value of the day before at the start date, unless there is one for this day
            twrs[max(date, start_date)] = twr - 1.0 if twr is not None else None
        return list(twrs.items())

    def rebase(self, base: Optional[float], series: OptionalSeries) -> OptionalSeries:
        # TWR compounds returns, there is no return after a total loss
        if base is None or base <= -1.0:
            return [(date, None) for date, _ in series]
        return [(date, (value + 1.0) / (base + 1.0) - 1.0 if value is not None else None) for date, value in series]


def is_available(growth_factors: Iterable[float]) -> bool:
    return all(factor >= 0 for factor in growth_factors)


# cashflow-adjusted portfolio growth factor, i.e. how does 1 USD grow over time, ignoring effects of cashflows
def subperiod_returns(
    p: FilteredPortfolio, start_date: datetime.date, end_date: datetime.date
) -> Generator[tuple[datetime.date, float], None, None]:
    values = portfolio_values(p, start_date, end_date)

    if values:
        yield (values[0].date, 1.0)

    for current, next_value in itertools.pairwise(values):
        # https://en.wikipedia.org/wiki/Time-weighted_return#Time-weighted_return_compensating_for_external_flows
        # portfolio is valued immediately after each external flow
        cashflow = next_value.cash - current.cash
        begin = current.market
        end = next_value.market - cashflow  # market value of next period excl. cashflow

        if begin == ZERO:
            continue

        returns = float(end) / float(begin)
        logger.debug(
            "Subperiod from %s to %s: begin=%.2f end=%.2f returns=%.2f%%",
            current.date,
            next_value.date,
            begin,
            end,
            returns - 1,
        )
        yield (next_value.date, returns)
