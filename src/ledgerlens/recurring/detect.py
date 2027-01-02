"""Payments that come back at a regular interval, and when the next one is due.

Only the dates decide. Each charge must fall close to one period after the one before it, and the last
charges must all do so: a subscription that became regular in June counts, one that stopped being regular
does not. The amount is used for one thing, telling a subscription apart from the other purchases at the same
merchant (Amazon Prime among Amazon orders). Transfers are kept, unlike in the anomaly detectors: a rent or a
standing order is what this is for.

`evals/recurring_eval.py` checks the next dates on real purchases: the detector sees the file up to a day, and
the charges made after that day say whether it was right. Weekly and two-weekly rhythms were tried there and
left out: too few payments had one to show that it predicts anything.
"""

from __future__ import annotations

from calendar import monthrange
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from ledgerlens.anomaly.amounts import NO_MERCHANT
from ledgerlens.anomaly.duplicates import MAX_GAP_DAYS, runs
from ledgerlens.normalize.merchant import merchant_key, normalize_merchant
from ledgerlens.schema import Transaction

MIN_CHARGES = 3
"""Charges in a row on the same rhythm before it is called one, when they all have the same amount."""
MIN_CHARGES_VARYING = 4
"""The same when the amount changes: three unrelated purchases fall a month apart too easily."""


@dataclass(frozen=True)
class Period:
    name: str
    tolerance: int
    """Days a charge may fall before or after its expected date."""
    months: int

    def after(self, day: date) -> date:
        """One period later. Months are calendar months: the 31st is followed by the 30th, or the 28th."""
        index = day.year * 12 + day.month - 1 + self.months
        year, month = index // 12, index % 12 + 1
        return date(year, month, min(day.day, monthrange(year, month)[1]))

    def fits(self, earlier: date, later: date) -> bool:
        return abs((later - self.after(earlier)).days) <= self.tolerance


PERIODS = (
    Period("monthly", 4, months=1),
    Period("quarterly", 7, months=3),
)


@dataclass(frozen=True)
class RecurringPayment:
    merchant: str
    period: Period
    charges: tuple[Transaction, ...]
    """The charges on the rhythm, oldest first, at most one per date."""
    as_of: date

    @property
    def last(self) -> Transaction:
        return self.charges[-1]

    @property
    def next_expected(self) -> date:
        return self.period.after(self.last.booked_at)

    @property
    def is_active(self) -> bool:
        """False once the next charge is later than the period tolerates."""
        return self.as_of <= self.next_expected + timedelta(self.period.tolerance)

    @property
    def same_amount(self) -> bool:
        return len({tx.amount for tx in self.charges}) == 1

    @property
    def per_month(self) -> Decimal:
        """The last amount, spread over the months of the period."""
        return abs(self.last.amount) / self.period.months

    def explain(self) -> str:
        amounts = [abs(tx.amount) for tx in self.charges]
        price = "same amount" if self.same_amount else f"between {min(amounts):.2f} and {max(amounts):.2f}"
        text = f"{self.period.name}, {len(self.charges)} charges, {price}"
        if self.is_active:
            return f"{text}; next around {self.next_expected}"
        return f"{text}; expected around {self.next_expected}, not seen"


def find_recurring(
    txs: Sequence[Transaction],
    as_of: date | None = None,
    periods: Sequence[Period] = PERIODS,
    min_varying: int = MIN_CHARGES_VARYING,
) -> list[RecurringPayment]:
    """Regular payments as they stand on `as_of` (default: the last day of the statement), next due first.

    All the charges of a merchant are tried together first, so that a price change or a variable bill stays
    one payment. Each exact amount is then tried alone among the charges that are not part of it.
    """
    if not txs:
        return []
    as_of = as_of or max(tx.booked_at for tx in txs)
    groups: dict[tuple[str, str, str], list[Transaction]] = defaultdict(list)
    for tx in txs:
        merchant = tx.merchant or normalize_merchant(tx.raw_description)
        if tx.booked_at <= as_of and merchant != NO_MERCHANT and tx.is_debit:
            groups[(tx.account, merchant_key(merchant), tx.currency)].append(tx)

    found = []
    for group in groups.values():
        whole = _latest_rhythm(group, periods, min_varying)
        rest = group
        if whole:
            # Two loans at one bank are billed the same day and a rhythm keeps one charge per date, so what it
            # left aside is tried too. Not what came before it: that would list the same payment as stopped.
            kept = {id(tx) for tx in whole[1]}
            rest = [tx for tx in group if id(tx) not in kept and tx.booked_at >= whole[1][0].booked_at]
        by_amount: dict[Decimal, list[Transaction]] = defaultdict(list)
        for tx in rest:
            by_amount[tx.amount].append(tx)
        for rhythm in [whole, *(_latest_rhythm(g, periods) for g in by_amount.values())]:
            if rhythm:
                period, charges = rhythm
                found.append(RecurringPayment(_usual_name(charges), period, charges, as_of))
    found.sort(key=lambda r: (r.next_expected, r.merchant, r.last.amount))
    return found


def _usual_name(charges: Sequence[Transaction]) -> str:
    """The most frequent spelling of the merchant, the latest one on a tie."""
    names = [tx.merchant or normalize_merchant(tx.raw_description) for tx in reversed(charges)]
    return Counter(names).most_common(1)[0][0]


def _latest_rhythm(
    group: Sequence[Transaction], periods: Sequence[Period], min_varying: int = MIN_CHARGES_VARYING
) -> tuple[Period, tuple[Transaction, ...]] | None:
    """The longest regular series that ends with the last charge."""
    if len(group) < MIN_CHARGES:
        return None
    charges = [run[0] for run in runs(group, MAX_GAP_DAYS)]  # billed twice is still one due date
    best: tuple[Period, tuple[Transaction, ...]] | None = None
    for period in periods:
        start = len(charges) - 1
        while start > 0 and period.fits(charges[start - 1].booked_at, charges[start].booked_at):
            start -= 1
        series = tuple(charges[start:])
        needed = MIN_CHARGES if len({tx.amount for tx in series}) == 1 else min_varying
        if len(series) >= needed and (best is None or len(series) > len(best[1])):
            best = (period, series)
    return best
