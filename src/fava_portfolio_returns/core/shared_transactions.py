"""Split the cash flows of a transaction between the investments it belongs to.

Beangrow looks at each investment on its own. If one transaction belongs to several
investments (two funds sold in one order, a contribution which buys two funds, an exchange
of one fund for another), each of them gets the full amount of the cash postings.

The cash flows of such a transaction are split here, so that they add up to the cash which
was really paid or received:

1. An investment gets what its own postings are worth: the sale price of the units it sold
   (see get_values), the cost of the units it bought, its dividends and its match accounts.
   Units which move from one account to another do so at the booked cost, in one transaction or in two.
2. The difference to the cash postings (fees, taxes, rounding) belongs to all of them. It is
   split in proportion to the amounts of step 1.

If several investments use the same dividend or match account, the amount belongs to those
which have units in the transaction, in proportion to the amounts. If none has, it is split
in proportion to the value of their holdings.

Transactions which belong to a single investment are not changed.

Known limits, the group is right in all of them:

* A sale is split at cost if the gain is not booked to an income account or is exactly as large as the
  fees, or if the transaction also receives other units and more than half of the gain is missing
  (fees). The last case logs a warning.
* Units which are sent at cost look like a sale if they have a price, and the transaction has other income.
* A gain without a sale price is split like a fee.
* A fee paid by selling units of one investment is split between all of them.
* If a transaction sells one investment, and also adds the loss of a wash sale to the cost of another one,
  the adjustment is only recognized if the replaced lots have no price, and the new lots have the same
  number of units in the same account. Otherwise it is split between both.
* A short position which is covered on the day it was opened looks like a purchase.
* A dividend which arrives after all units were sold is split in equal parts.
* The gain up to a move belongs to the receiving account, so the return of an account over the period
  of the move is not meaningful.
"""

from collections import Counter
from collections import defaultdict
from collections.abc import Collection
from collections.abc import Sequence
from decimal import Decimal
from typing import Any

from beancount.core import convert
from beancount.core.amount import Amount
from beancount.core.data import Directive
from beancount.core.data import Posting
from beancount.core.data import Transaction
from beancount.core.number import ZERO
from beancount.core.position import Position
from beancount.core.prices import PriceMap

from fava_portfolio_returns._vendor.beangrow.investments import Account
from fava_portfolio_returns._vendor.beangrow.investments import AccountData
from fava_portfolio_returns._vendor.beangrow.investments import CashFlow
from fava_portfolio_returns._vendor.beangrow.investments import Cat
from fava_portfolio_returns._vendor.beangrow.investments import compute_balance_at
from fava_portfolio_returns._vendor.beangrow.investments import get_values
from fava_portfolio_returns._vendor.beangrow.investments import produce_cash_flows_general

# {currency: number}, positive if the investor receives money
Amounts = dict[str, Decimal]


def split_shared_transactions(
    account_data_map: dict[Account, AccountData], entries: Sequence[Directive], beangrow_cfg: Any, price_map: PriceMap
) -> dict[Account, AccountData]:
    """returns the investments with their share of the cash flows of each transaction"""
    splitter = TransactionSplitter(account_data_map, entries, beangrow_cfg, price_map)
    result = {}
    for account, account_data in account_data_map.items():
        flows = [flow for txn in account_data.transactions for flow in splitter.cash_flows(txn, account)]
        currencies = Counter(flow.amount.currency for flow in flows).most_common(1)
        cost_currency = currencies[0][0] if currencies else account_data.cost_currency
        result[account] = account_data._replace(cash_flows=flows, cost_currency=cost_currency)
    return result


class TransactionSplitter:
    def __init__(
        self,
        account_data_map: dict[Account, AccountData],
        entries: Sequence[Directive],
        beangrow_cfg: Any,
        price_map: PriceMap,
    ):
        self.investments = account_data_map
        self.price_map = price_map
        # the investments which use a dividend or match account
        self.dividend_owners: dict[Account, set[Account]] = defaultdict(set)
        self.match_owners: dict[Account, set[Account]] = defaultdict(set)
        for investment in beangrow_cfg.investments.investment:
            if investment.asset_account in self.investments:
                for account in investment.dividend_accounts:
                    self.dividend_owners[account].add(investment.asset_account)
                for account in investment.match_accounts:
                    self.match_owners[account].add(investment.asset_account)

    def cash_flows(self, txn: Transaction, account: Account) -> list[CashFlow]:
        """returns the cash flows of a transaction for a single investment"""
        members = self.members(txn)
        if account not in members:
            # another investment with the same dividend or match account
            return []
        if len(members) == 1:
            return produce_cash_flows_general(txn, account)

        values = self.values(txn, members)
        trades = self.trades(txn, values)
        dividends = self.shares(txn, self.dividend_owners, trades)
        matches = self.shares(txn, self.match_owners, trades)
        trades = {member: add(trades.get(member, {}), matches.get(member, {})) for member in {**trades, **matches}}
        remainder = self.remainder(txn, members, values, trades, dividends)

        # fees and taxes reduce the dividend only if the investment did not trade
        trade, dividend = trades.get(account, {}), dividends.get(account, {})
        if account in dividends and account not in trades:
            dividend = add(dividend, remainder[account])
        else:
            trade = add(trade, remainder[account])
        return [
            CashFlow(txn.date, Amount(number, currency), is_dividend, "shared", account, txn)
            for amounts, is_dividend in ((dividend, True), (trade, False))
            for currency, number in amounts.items()
            if number
        ]

    def members(self, txn: Transaction) -> set[Account]:
        """returns the investments a transaction belongs to"""
        with_units = {posting.account for posting in txn.postings if posting.account in self.investments}
        members = set(with_units)
        for posting in txn.postings:
            owners = self.dividend_owners.get(posting.account, set()) | self.match_owners.get(posting.account, set())
            members |= (owners & with_units) or owners
        return members

    def categories(self, posting: Posting, members: set[Account]) -> set[Cat | None]:
        return {self.investments[member].catmap[posting.account] for member in members}

    def values(self, txn: Transaction, members: set[Account]) -> list[Amount]:
        """returns what each posting is worth"""
        values = get_values(txn, {p.account for p in txn.postings if self.categories(p, members) == {Cat.INCOME}})
        # Lots which are only replaced by lots with another cost are neither sold nor bought (wash sale).
        lots = [(i, p, p.units) for i, p in enumerate(txn.postings) if p.units and p.cost and p.price is None]
        units: dict[tuple[Account, str], Decimal] = defaultdict(Decimal)
        for _, posting, lot in lots:
            units[(posting.account, lot.currency)] += lot.number or ZERO
        for i, posting, lot in lots:
            if units[(posting.account, lot.currency)] == ZERO:
                values[i] = Amount(ZERO, values[i].currency)
        return values

    def trades(self, txn: Transaction, values: list[Amount]) -> dict[Account, Amounts]:
        """returns the value of the units each investment sold (positive) or bought (negative)"""
        trades: dict[Account, Amounts] = {}
        for posting, value in zip(txn.postings, values):
            if posting.account in self.investments:
                trades[posting.account] = add(trades.get(posting.account, {}), given(value))
        return trades

    def shares(
        self, txn: Transaction, all_owners: dict[Account, set[Account]], trades: dict[Account, Amounts]
    ) -> dict[Account, Amounts]:
        """returns the dividends or matched amounts of each investment"""
        shares: dict[Account, Amounts] = {}
        for posting in txn.postings:
            # an investment can be the dividend account of another one
            if posting.account not in all_owners or posting.account in self.investments:
                continue
            owners = all_owners[posting.account]
            if Cat.CASH in self.categories(posting, owners):
                continue
            amount = given(convert.get_weight(posting))
            (currency,) = amount
            if owners & trades.keys():
                sizes = {o: self.size(trades[o], currency, txn) for o in owners & trades.keys()}
            else:
                sizes = self.holdings(owners, currency, txn)
            for owner, share in proportions(sizes).items():
                shares[owner] = add(shares.get(owner, {}), {currency: amount[currency] * share})
        return shares

    def remainder(
        self,
        txn: Transaction,
        members: set[Account],
        values: list[Amount],
        trades: dict[Account, Amounts],
        dividends: dict[Account, Amounts],
    ) -> dict[Account, Amounts]:
        """returns each investment's share of the difference between the cash and the investments' own postings"""
        difference: Amounts = {}
        for posting, value in zip(txn.postings, values):
            if posting.account in self.investments or posting.account in self.dividend_owners:
                continue
            categories = self.categories(posting, members)
            # the other case is an asset which is not an investment
            if Cat.CASH in categories or (categories == {None} and posting.cost is not None):
                difference = add(difference, received(value))
        for amounts in (*trades.values(), *dividends.values()):
            difference = add(difference, amounts, -1)

        remainder: dict[Account, Amounts] = {member: {} for member in members}
        for currency, number in difference.items():
            sizes = {
                member: sum((self.size(a.get(member, {}), currency, txn) for a in (trades, dividends)), ZERO)
                for member in members
            }
            if not any(sizes.values()):
                sizes = self.holdings(members, currency, txn)
            for member, share in proportions(sizes).items():
                remainder[member][currency] = number * share
        return remainder

    def size(self, amounts: Amounts, target_currency: str, txn: Transaction) -> Decimal:
        """returns the total in the target currency, or in the original currency if there is no price"""
        via = [posting.units.currency for posting in txn.postings if posting.units]
        converted = [
            convert.convert_amount(Amount(number, currency), target_currency, self.price_map, txn.date, via).number
            for currency, number in amounts.items()
        ]
        return sum((abs(number or ZERO) for number in converted), ZERO)

    def holdings(self, accounts: Collection[Account], target_currency: str, txn: Transaction) -> dict[Account, Decimal]:
        """returns the value of the units held before the transaction, at cost if there is no price"""

        def value(position: Position) -> Amount:
            market_value = convert.get_value(position, self.price_map, txn.date)
            has_price = market_value.currency != position.units.currency
            return market_value if has_price else convert.get_cost(position)

        holdings = {}
        for account in accounts:
            balance = compute_balance_at(list(self.investments[account].transactions), txn.date).reduce(value)
            amounts = {pos.units.currency: pos.units.number for pos in balance}
            holdings[account] = self.size(amounts, target_currency, txn)
        return holdings


def add(a: Amounts, b: Amounts, factor: int = 1) -> Amounts:
    return {currency: a.get(currency, ZERO) + factor * b.get(currency, ZERO) for currency in {**a, **b}}


def received(amount: Amount) -> Amounts:
    return {amount.currency: amount.number or ZERO}


def given(amount: Amount) -> Amounts:
    return {amount.currency: -(amount.number or ZERO)}


def proportions(sizes: dict[Account, Decimal]) -> dict[Account, Decimal]:
    total = sum(sizes.values(), ZERO)
    return {account: size / total if total else Decimal(1) / len(sizes) for account, size in sizes.items()}
