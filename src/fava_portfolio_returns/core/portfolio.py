import datetime
import itertools
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any
from typing import Optional
from typing import TypeAlias

from beancount.core import getters
from beancount.core import prices
from beancount.core.amount import Amount
from beancount.core.data import Commodity
from beancount.core.data import Directive
from beancount.core.data import Transaction
from beancount.core.data import entry_sortkey
from beancount.core.inventory import Inventory
from beancount.core.number import ONE
from beancount.core.number import ZERO
from beancount.core.position import Cost
from fava.beans.types import BeancountOptions
from fava.helpers import FavaAPIError

from fava_portfolio_returns._vendor.beangrow.config import read_config
from fava_portfolio_returns._vendor.beangrow.config import read_config_from_string
from fava_portfolio_returns._vendor.beangrow.investments import Account
from fava_portfolio_returns._vendor.beangrow.investments import AccountData
from fava_portfolio_returns._vendor.beangrow.investments import CashFlow
from fava_portfolio_returns._vendor.beangrow.investments import Cat
from fava_portfolio_returns._vendor.beangrow.investments import Currency
from fava_portfolio_returns._vendor.beangrow.investments import extract
from fava_portfolio_returns.core.pricer import Pricer
from fava_portfolio_returns.core.shared_transactions import split_shared_transactions
from fava_portfolio_returns.core.utils import cost_value_of_inv
from fava_portfolio_returns.core.utils import inv_to_currency

InvestmentId: TypeAlias = str


@dataclass(frozen=True)
class InvestmentAccount:
    id: InvestmentId
    currencies: list[Currency]
    assetAccount: str


@dataclass(frozen=True)
class InvestmentGroup:
    id: InvestmentId
    name: str
    investments: list[str]
    currency: Optional[Currency]


@dataclass(frozen=True)
class LedgerCurrency:
    id: InvestmentId
    currency: Currency
    name: str
    isInvestment: bool


@dataclass(frozen=True)
class InvestmentsConfig:
    accounts: list[InvestmentAccount]
    groups: list[InvestmentGroup]
    currencies: list[LedgerCurrency]


class Portfolio:
    """Like a ledger, but for a portfolio of investments."""

    pricer: Pricer
    beangrow_cfg: Any
    account_data_map: dict[Account, AccountData]  # list of investments defined in beangrow config
    investments_config: InvestmentsConfig

    def __init__(
        self,
        entries: list[Directive],
        options_map: BeancountOptions,
        beangrow_config: Path | str,
        beangrow_debug_dir: Optional[Path] = None,
    ):
        dcontext = options_map["dcontext"]
        accounts = getters.get_accounts(entries)
        price_map = prices.build_price_map(entries)
        self.pricer = Pricer(price_map)

        if isinstance(beangrow_config, Path):
            try:
                self.beangrow_cfg = read_config(beangrow_config.as_posix(), [], list(accounts))
            except Exception as ex:
                raise FavaAPIError(
                    f"Cannot read beangrow configuration file {beangrow_config.as_posix()}: {ex}"
                ) from ex
        else:
            self.beangrow_cfg = read_config_from_string(beangrow_config, [], list(accounts))

        beangrow_debug_dir_str = str(beangrow_debug_dir) if beangrow_debug_dir else ""
        account_data_map = extract(
            entries, dcontext, self.beangrow_cfg, entries[-1].date, False, beangrow_debug_dir_str
        )
        self.account_data_map = split_shared_transactions(account_data_map, entries, self.beangrow_cfg, price_map)

        commodities = [e for e in entries if isinstance(e, Commodity)]
        self.investments_config = build_investments_config(self.beangrow_cfg, self.account_data_map, commodities)

    def filter(self, investment_filter: list[InvestmentId], target_currency: Optional[Currency]):
        account_data_list = filter_investments(self.investments_config, self.account_data_map, investment_filter)
        if not target_currency:
            target_currency = get_target_currency(account_data_list)
        return FilteredPortfolio(self, account_data_list, target_currency)

    def get_missing_prices(self) -> tuple[list[dict], list[str]]:
        commodity_sources: dict[str, Optional[str]] = {}
        for account in self.account_data_map.values():
            commodity = account.commodity
            if commodity.currency not in commodity_sources:
                commodity_sources[commodity.currency] = commodity.meta.get("price")

        # required_prices: [((source_currency, required_date), {(cost_currency, actual_date, rate), ...}), ...]
        # actual_date/rate is None when no price is available.
        # sort by date and currency
        required_prices = sorted(self.pricer.required_prices.items(), key=lambda x: (x[0][1], x[0][0]))

        today = datetime.date.today()
        missing_prices: list[dict] = []
        commands: list[str] = []
        for date, group in itertools.groupby(required_prices, key=lambda x: x[0][1]):
            sources = []
            for (currency, required_date), found_dates in group:
                if len(found_dates) != 1:
                    raise ValueError(f"Found multiple prices for {currency} on {required_date}: {found_dates}")

                if required_date > today:
                    continue

                _cost_currency, actual_date, _rate = list(found_dates)[0]
                if actual_date is None:
                    days_late = None
                else:
                    days_late = (required_date - actual_date).days
                    if days_late < 5:
                        continue

                missing_prices.append(
                    {
                        "currency": currency,
                        "requiredDate": required_date,
                        "actualDate": actual_date,
                        "daysLate": days_late,
                    }
                )
                source = commodity_sources.get(currency)
                if source:
                    sources.append(f"'{source}'")
            if sources:
                commands.append(f"bean-price -d '{date}' -e {' '.join(sources)}")
        return missing_prices, commands


class FilteredPortfolio:
    """A portfolio, filtered by investments.

    No filtering based on date range is done. Every method must handle start_date/end_date individually,
    because the handling is different, for example:
    * list of cash flows: can be cut off based on dates
    * portfolio cost value: cost value must be a cumulative sum
    """

    portfolio: Portfolio
    account_data_list: list[AccountData]
    target_currency: Currency

    def __init__(self, portfolio: Portfolio, account_data_list: list[AccountData], target_currency: Currency):
        self.portfolio = portfolio
        self.account_data_list = account_data_list
        self.target_currency = target_currency

    @property
    def pricer(self) -> Pricer:
        return self.portfolio.pricer

    def cash_flows(self) -> list[CashFlow]:
        """returns a list of all cash flows"""
        cash_flows: list[CashFlow] = []
        for account_data in self.account_data_list:
            cash_flows.extend(account_data.cash_flows)
        cash_flows.sort(key=lambda flow: flow.date)
        return cash_flows

    def balance_at(self, date: datetime.date) -> Inventory:
        """returns the inventory at the given date"""
        balance = Inventory()
        for account_data in self.account_data_list:
            for entry in account_data.transactions:
                if entry.date > date:
                    break
                for posting in entry.postings:
                    if posting.meta and posting.meta["category"] is Cat.ASSET:
                        balance.add_position(posting)
        return balance

    def cost_at(self, date: datetime.date) -> Decimal:
        """
        returns the cost of the units held at the given date, converted at the exchange rate of the day they were bought

        If lots are replaced by other lots with the same total cost (e.g. a transfer or a stock split), nothing is bought
        or sold, and the new lots keep the exchange rate. Units without a cost count with their latest value.

        Limits: a switch between two investments at exactly the same cost looks like a transfer, and a split whose total
        cost changed by rounding looks like a sale. Only the split into realized and unrealized is affected, not the total.
        """
        # A transaction is listed in each of its accounts. The copies have different categories, but the same metadata.
        transactions: dict[tuple[datetime.date, int], tuple[Transaction, Inventory]] = {}
        for account_data in self.account_data_list:
            for entry in account_data.transactions:
                if entry.date > date:
                    break
                _, changes = transactions.setdefault((entry.date, id(entry.meta)), (entry, Inventory()))
                for posting in entry.postings:
                    if posting.meta and posting.meta["category"] is Cat.ASSET:
                        changes.add_position(posting)

        lots: dict[tuple[Currency, Cost], tuple[Decimal, Decimal]] = {}  # units and exchange rate
        without_cost = Inventory()
        for entry, changes in sorted(transactions.values(), key=lambda x: entry_sortkey(x[0])):
            bought: list[tuple[Currency, Cost, Decimal]] = []
            sold_cost: dict[Currency, Decimal] = defaultdict(Decimal)
            sold_cost_converted: dict[Currency, Decimal] = defaultdict(Decimal)
            for pos in changes:
                currency, number = pos.units.currency, pos.units.number
                if pos.cost is None:
                    without_cost.add_position(pos)
                    continue
                units, rate = lots.get((currency, pos.cost), (ZERO, ZERO))
                if units * number < 0:
                    lots[currency, pos.cost] = (units + number, rate)
                    sold_cost[pos.cost.currency] -= number * pos.cost.number
                    sold_cost_converted[pos.cost.currency] -= number * pos.cost.number * rate
                else:
                    bought.append((currency, pos.cost, number))

            bought_cost: dict[Currency, Decimal] = defaultdict(Decimal)
            for _, cost, number in bought:
                bought_cost[cost.currency] += number * cost.number
            for currency, cost, number in bought:
                sold = sold_cost[cost.currency]
                if sold and abs(sold - bought_cost[cost.currency]) <= Decimal("0.005"):
                    new_rate = sold_cost_converted[cost.currency] / sold
                else:
                    one = Amount(ONE, cost.currency)
                    new_rate = self.pricer.convert_amount(one, self.target_currency, entry.date).number or ZERO
                units, rate = lots.get((currency, cost), (ZERO, ZERO))
                lots[currency, cost] = (units + number, (units * rate + number * new_rate) / (units + number))

        cost_value = sum((units * cost.number * rate for (_, cost), (units, rate) in lots.items()), ZERO)
        return cost_value + cost_value_of_inv(self.pricer, self.target_currency, without_cost)

    def cash_at(self, date: datetime.date) -> Decimal:
        """returns the sum of all cash flows until the given date"""
        balance = Inventory()
        for account_data in self.account_data_list:
            for cash_flow in account_data.cash_flows:
                if cash_flow.date > date:
                    break
                balance.add_amount(cash_flow.amount)
        return -inv_to_currency(self.pricer, self.target_currency, balance, date)


def get_target_currency(account_data_list: list[AccountData]) -> str:
    cost_currencies = set(ad.cost_currency for ad in account_data_list)
    if len(cost_currencies) != 1:
        curr = ", ".join(cost_currencies)
        accs = ", ".join([ad.account for ad in account_data_list])
        raise FavaAPIError(
            f"Found multiple cost currencies {curr} for accounts {accs}."
            " Please specify a single currency for the group in the beangrow configuration file."
        )
    return cost_currencies.pop()


def build_investments_config(
    beangrow_cfg: Any, account_data_map: dict[str, AccountData], commodities: list[Commodity]
) -> InvestmentsConfig:
    currencies_by_account: dict[str, list[Currency]] = defaultdict(list)
    for investment in beangrow_cfg.investments.investment:
        currencies_by_account[investment.asset_account].append(investment.currency)

    accounts = [
        InvestmentAccount(
            id=f"a_{asset_account}",
            currencies=currencies,
            assetAccount=asset_account,
        )
        for asset_account, currencies in currencies_by_account.items()
    ]

    groups = [
        InvestmentGroup(
            id=f"g_{group.name}", name=group.name, investments=list(group.investment), currency=group.currency
        )
        for group in beangrow_cfg.groups.group
    ]

    investment_currencies = set([account.currency for account in account_data_map.values()])
    currencies = [
        LedgerCurrency(
            id=f"c_{c.currency}",
            name=c.meta.get("name", c.currency),
            currency=c.currency,
            isInvestment=c.currency in investment_currencies,
        )
        for c in commodities
    ]

    return InvestmentsConfig(accounts=accounts, groups=groups, currencies=currencies)


def filter_investments(
    investment_groups: InvestmentsConfig,
    account_data_map: dict[str, AccountData],
    investment_filter: list[InvestmentId],
) -> list[AccountData]:
    accounts = set()
    currencies = set()

    if investment_filter:
        for account in investment_groups.accounts:
            if account.id in investment_filter:
                accounts.add(account.assetAccount)

        for group in investment_groups.groups:
            if group.id in investment_filter:
                accounts.update(group.investments)

        for currency in investment_groups.currencies:
            if currency.id in investment_filter:
                currencies.add(currency.currency)
    else:
        return list(account_data_map.values())

    return [
        account_data
        for account_data in account_data_map.values()
        if account_data.account in accounts or account_data.currency in currencies
    ]
