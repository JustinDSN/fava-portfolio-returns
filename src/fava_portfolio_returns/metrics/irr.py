import datetime
import logging
from typing import Optional

from fava_portfolio_returns._vendor.beangrow.investments import CashFlow
from fava_portfolio_returns._vendor.beangrow.returns import compute_irr
from fava_portfolio_returns._vendor.beangrow.returns import truncate_and_merge_cash_flows
from fava_portfolio_returns.api.cash_flows import convert_cash_flows_to_currency
from fava_portfolio_returns.core.intervals import ONE_DAY
from fava_portfolio_returns.core.portfolio import FilteredPortfolio
from fava_portfolio_returns.metrics.base import MetricBase

logger = logging.getLogger(__name__)


class IRR(MetricBase):
    """
    Internal Rate of Return

    Internal Rate of Return (IRR) accounts for the timing and magnitude of cash flows.
    It is -100% if everything was lost. The result is None if no rate explains the cash flows, or only
    an extreme one (above 1e12).
    """

    def single(self, p: FilteredPortfolio, start_date: datetime.date, end_date: datetime.date) -> Optional[float]:
        # in beangrow the end date is exclusive, therefore add one day
        cash_flows = truncate_and_merge_cash_flows(p.pricer, p.account_data_list, start_date, end_date + ONE_DAY)
        cash_flows = convert_cash_flows_to_currency(p.pricer, p.target_currency, cash_flows)

        if logger.isEnabledFor(logging.DEBUG):
            parts = []
            for flow in cash_flows:
                years = (end_date - flow.date).days / 365
                parts.append(f"{-(flow.amount.number or 0):.2f}*(1+x)^{years:.2f}")
            logger.debug("Calculating IRR from %s to %s: %s = 0", start_date, end_date, " + ".join(parts))

        amounts = [flow for flow in cash_flows if flow.amount.number]
        # returns 0 if there are less than two cash flows
        irr = float(compute_irr(amounts, p.pricer, p.target_currency, end_date + ONE_DAY))
        if len(amounts) >= 2 and is_irr(irr, amounts):
            return irr
        if is_lost(p, cash_flows, start_date, end_date):
            return -1.0
        return irr if len(amounts) < 2 else None


def is_irr(irr: float, cash_flows: list[CashFlow]) -> bool:
    """checks if the rate solves the IRR equation: the solver returns a number even if it finds no solution"""
    first_date = min(flow.date for flow in cash_flows)
    flows = [((flow.date - first_date).days / 365, float(flow.amount.number or 0)) for flow in cash_flows]

    def present_value(growth: float) -> float:
        return sum(amount * growth**-years for years, amount in flows)

    if irr <= -0.9999:
        # The solution is between -100% and -99.99%. The last flow dominates close to -100%.
        last_date = max(flow.date for flow in cash_flows)
        last_amount = sum(float(flow.amount.number or 0) for flow in cash_flows if flow.date == last_date)
        return present_value(1e-4) * last_amount < 0

    # the present value changes its sign at a solution
    return present_value((1 + irr) * 0.999) * present_value((1 + irr) * 1.001) <= 0


def is_lost(
    p: FilteredPortfolio, cash_flows: list[CashFlow], start_date: datetime.date, end_date: datetime.date
) -> bool:
    """checks if nothing but dividends came back, and the units ended up worthless or were sold for nothing"""
    if p.balance_at(end_date).is_empty():
        # the sale has no cash flow if there is no cash posting
        is_worthless = any(
            posting.account == account_data.account and posting.price is not None and not posting.price.number
            for account_data in p.account_data_list
            for txn in account_data.transactions
            if start_date <= txn.date <= end_date
            for posting in txn.postings
        )
    else:
        is_worthless = not any(flow.source == "close" and flow.amount.number for flow in cash_flows)
    returned = sum(max(flow.amount.number or 0, 0) for flow in cash_flows if not flow.is_dividend)
    return is_worthless and not returned and sum(flow.amount.number or 0 for flow in cash_flows) < 0
