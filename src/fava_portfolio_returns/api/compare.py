import datetime
import logging
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal

from fava_portfolio_returns.core.intervals import ONE_DAY
from fava_portfolio_returns.core.portfolio import FilteredPortfolio
from fava_portfolio_returns.core.utils import convert_cash_flows_to_currency
from fava_portfolio_returns.core.utils import filter_cash_flows_by_date
from fava_portfolio_returns.core.utils import get_prices
from fava_portfolio_returns.metrics.base import OptionalSeries
from fava_portfolio_returns.metrics.base import Series
from fava_portfolio_returns.metrics.registry import get_metric

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class NamedSeries:
    name: str
    data: OptionalSeries
    cashFlows: Series  # pylint: disable=invalid-name


def get_series_cash_flows(p: FilteredPortfolio, start_date: datetime.date, end_date: datetime.date):
    """Get filtered cash flows (excluding dividends)"""
    cash_flows = p.cash_flows()
    cash_flows = filter_cash_flows_by_date(cash_flows, start_date, end_date)
    cash_flows = convert_cash_flows_to_currency(p.pricer, p.target_currency, cash_flows)

    # Aggregate by date, excluding dividends
    daily_flows: dict[datetime.date, Decimal] = defaultdict(Decimal)
    for flow in cash_flows:
        if not flow.is_dividend and flow.amount.number is not None:  # Exclude dividends and handle None values
            daily_flows[flow.date] += flow.amount.number

    return sorted(daily_flows.items(), key=lambda x: x[0])


def compare_chart(
    p: FilteredPortfolio, start_date: datetime.date, end_date: datetime.date, metric_name: str, compare_with: list[str]
) -> list[NamedSeries]:
    """returns the relative performance of all series, every series starts with 0%"""
    metric = get_metric(metric_name)
    # start with the value of the day before, to include the returns of the first day
    first_date = start_date - ONE_DAY
    returns = metric.series(p, first_date, end_date)
    cash_flows = get_series_cash_flows(p, start_date, end_date)
    returns_series: list[NamedSeries] = [NamedSeries(name="portfolio", data=returns, cashFlows=cash_flows)]

    for group in p.portfolio.investments_config.groups:
        if group.id in compare_with:
            fp = p.portfolio.filter([group.id], p.target_currency)
            returns_series.append(
                NamedSeries(
                    name=f"(GRP) {group.name}",
                    data=metric.series(fp, first_date, end_date),
                    cashFlows=get_series_cash_flows(fp, start_date, end_date),
                )
            )

    for account in p.portfolio.investments_config.accounts:
        if account.id in compare_with:
            fp = p.portfolio.filter([account.id], p.target_currency)
            returns_series.append(
                NamedSeries(
                    name=f"(ACC) {account.assetAccount}",
                    data=metric.series(fp, first_date, end_date),
                    cashFlows=get_series_cash_flows(fp, start_date, end_date),
                )
            )

    price_series: list[NamedSeries] = []
    for currency in p.portfolio.investments_config.currencies:
        if currency.id in compare_with:
            prices = get_prices(p.pricer, currency.currency, p.target_currency)
            prices_filtered: OptionalSeries = [(date, float(value)) for date, value in prices if date <= end_date]
            price_series.append(
                NamedSeries(name=f"{currency.name} ({currency.currency})", data=prices_filtered, cashFlows=[])
            )

    # The first date for which all series have a value. This will be used as the base when rebasing the chart.
    all_series = returns_series + price_series
    if not all(serie.data for serie in all_series):
        raise ValueError("No overlapping start date found for the selected series.")
    common_date = max(first_date, *(serie.data[0][0] for serie in all_series))

    # cut off data before common date and rebase chart (align all series to start with 0% returns)
    series: list[NamedSeries] = []
    for serie in returns_series:
        truncated_series = truncate_series(serie.data, common_date)
        first_value = truncated_series[0][1]
        rebased_series = metric.rebase(first_value, truncated_series)
        truncated_cash_flows = truncate_cash_flows(serie.cashFlows, common_date)
        series.append(NamedSeries(name=serie.name, data=rebased_series, cashFlows=truncated_cash_flows))
    for serie in price_series:
        truncated_series = truncate_series(serie.data, common_date)
        first_price = truncated_series[0][1]
        rebased_series = [
            # there is no return if the first price is zero
            (date, value / first_price - 1.0 if value is not None and first_price else None)
            for date, value in truncated_series
        ]
        series.append(NamedSeries(name=serie.name, data=rebased_series, cashFlows=[]))
    return series


def truncate_cash_flows(cash_flows: Series, start_date: datetime.date):
    """Truncate cash flow data, keep only after start_date"""
    result = []
    for flow_date, amount in cash_flows:
        if flow_date >= start_date:
            result.append((flow_date, amount))
    return result


def truncate_series(series: OptionalSeries, start_date: datetime.date) -> OptionalSeries:
    """Truncate series, start with the latest value on or before start_date"""
    first_value = [value for date, value in series if date <= start_date][-1]
    return [(start_date, first_value), *((date, value) for date, value in series if date > start_date)]
