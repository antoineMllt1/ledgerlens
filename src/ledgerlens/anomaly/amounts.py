"""Amounts out of line with what you usually pay the same merchant.

Each purchase is compared with the *usual high* of your other purchases there: the highest amount once
one line in ten is set aside. An alert is a ratio to that figure, so its reason fits in one sentence.

A robust z-score (median and MAD) was the plan and is not what is used. The MAD is close to
zero as soon as half of the amounts are alike, so ordinary purchases there get huge scores, and the
threshold has to go up until real spikes elsewhere pass under it. `evals/anomaly_eval.py` has the comparison.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from statistics import median
from typing import TypeVar

from ledgerlens.categorize.rules import is_transfer
from ledgerlens.normalize.merchant import merchant_key, normalize_merchant
from ledgerlens.schema import Transaction

MIN_RATIO = 2.5
MIN_HISTORY = 5
"""Other purchases needed at a merchant before anything is said about an amount there."""

_SET_ASIDE = 10  # one line in ten, so that a past spike does not hide the next one
T = TypeVar("T", Decimal, float)
NO_MERCHANT = "Unknown"  # what normalize_merchant returns when nothing is left of the descriptor


@dataclass(frozen=True)
class AmountAlert:
    transaction: Transaction
    usual_high: Decimal
    typical: Decimal
    """Median of the other purchases at this merchant."""
    n_others: int

    @property
    def ratio(self) -> float:
        return float(abs(self.transaction.amount) / self.usual_high)

    def explain(self) -> str:
        return (
            f"{self.ratio:.1f} times {self.usual_high:.2f}, the high end of your {self.n_others} other "
            f"purchases there (typical: {self.typical:.2f})"
        )


@dataclass(frozen=True)
class AmountReport:
    alerts: list[AmountAlert] = field(default_factory=list)
    n_checked: int = 0
    n_too_little_history: int = 0
    """Purchases nothing can be said about. Not the same thing as purchases that look normal."""


def usual_highs(amounts: Sequence[T]) -> list[T]:
    """For each amount, the usual high of all the *others*, so that a spike never vouches for itself."""
    if len(amounts) < 2:
        raise ValueError("an amount needs at least one other to be compared with")
    order = sorted(range(len(amounts)), key=lambda i: amounts[i], reverse=True)
    skip = (len(amounts) - 1) // _SET_ASIDE
    out = [amounts[order[skip]]] * len(amounts)
    for i in order[: skip + 1]:  # taking one of these out moves the others up by one
        out[i] = amounts[order[skip + 1]]
    return out


def is_purchase(tx: Transaction) -> bool:
    """Transfers are left out: the detector has only been measured on card purchases, and what you send
    to a person or to your savings has no usual price."""
    transfer = is_transfer(tx.raw_description) if tx.is_transfer is None else tx.is_transfer
    return tx.is_debit and not transfer


def find_amount_alerts(
    txs: Sequence[Transaction], min_ratio: float = MIN_RATIO, min_history: int = MIN_HISTORY
) -> AmountReport:
    """Purchases at least `min_ratio` times the usual high of their merchant, highest ratio first."""
    if min_history < 1:
        raise ValueError("min_history must be at least 1")
    groups: dict[tuple[str, str], list[Transaction]] = defaultdict(list)
    n_purchases = 0
    for tx in txs:
        if not is_purchase(tx):
            continue
        n_purchases += 1
        merchant = tx.merchant or normalize_merchant(tx.raw_description)
        if merchant != NO_MERCHANT:
            groups[(merchant_key(merchant), tx.currency)].append(tx)

    alerts: list[AmountAlert] = []
    n_checked = 0
    for group in groups.values():
        if len(group) <= min_history:
            continue
        n_checked += len(group)
        amounts = [abs(tx.amount) for tx in group]
        for i, (tx, high) in enumerate(zip(group, usual_highs(amounts), strict=True)):
            if float(amounts[i] / high) >= min_ratio:
                others = amounts[:i] + amounts[i + 1 :]
                alerts.append(AmountAlert(tx, high, Decimal(median(others)), len(others)))
    alerts.sort(key=lambda a: (-a.ratio, a.transaction.booked_at, a.transaction.id))
    return AmountReport(alerts, n_checked, n_purchases - n_checked)
