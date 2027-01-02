"""The same amount charged again by the same merchant, on the same day or the next.

A repeat is not always an error: two bus tickets cost the same. So an amount that repeats like this on more
than one occasion at a merchant is taken for a habit and left alone. A monthly subscription is still
covered: its price comes back all year, but never two days in a row.

`evals/duplicate_eval.py` checks the choice against refunds: real repeats that raise an alert here are paid
back in full several times more often than ordinary purchases.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from ledgerlens.anomaly.amounts import NO_MERCHANT, is_purchase
from ledgerlens.normalize.merchant import merchant_key, normalize_merchant
from ledgerlens.schema import Transaction

MAX_GAP_DAYS = 1
REFUND_DAYS = 60
"""How long after the last charge a credit of the same amount is still read as its refund."""


@dataclass(frozen=True)
class DuplicateAlert:
    transactions: tuple[Transaction, ...]
    """Every charge of the repeat, the first one included."""
    n_elsewhere: int
    """Other times this exact amount was paid there, always once at a time."""
    refunded_at: date | None

    @property
    def extra(self) -> Decimal:
        """What was paid beyond the first charge."""
        return sum((abs(tx.amount) for tx in self.transactions[1:]), Decimal(0))

    def explain(self) -> str:
        n = len(self.transactions)
        first, last = self.transactions[0].booked_at, self.transactions[-1].booked_at
        when = "the same day" if first == last else f"between {first} and {last}"
        text = f"charged {'twice' if n == 2 else f'{n} times'} {when}"
        if self.n_elsewhere:
            times = "once" if self.n_elsewhere == 1 else f"{self.n_elsewhere} times"
            text += f"; you paid this amount there {times} otherwise, never twice in a row"
        if self.refunded_at:
            text += f"; the same amount came back on {self.refunded_at}"
        return text


def find_duplicate_charges(
    txs: Sequence[Transaction], max_gap_days: int = MAX_GAP_DAYS
) -> list[DuplicateAlert]:
    """Repeated charges that are not a habit, oldest first.

    Accounts are kept apart: the same price paid with two cards is two people, or two purchases.
    """
    if max_gap_days < 0:
        raise ValueError("max_gap_days cannot be negative")
    charges: dict[tuple[str, str, str, Decimal], list[Transaction]] = defaultdict(list)
    credits: dict[tuple[str, str, str, Decimal], list[date]] = defaultdict(list)
    for tx in txs:
        merchant = tx.merchant or normalize_merchant(tx.raw_description)
        if merchant == NO_MERCHANT:
            continue
        key = (tx.account, merchant_key(merchant), tx.currency, abs(tx.amount))
        if is_purchase(tx):
            charges[key].append(tx)
        elif tx.amount > 0:
            credits[key].append(tx.booked_at)

    alerts = []
    for key, group in charges.items():
        repeats = [run for run in runs(group, max_gap_days) if len(run) > 1]
        if len(repeats) != 1:  # none, or a habit
            continue
        (run,) = repeats
        last = run[-1].booked_at
        refunds = [d for d in credits.get(key, ()) if run[0].booked_at <= d <= last + timedelta(REFUND_DAYS)]
        alerts.append(DuplicateAlert(tuple(run), len(group) - len(run), min(refunds, default=None)))
    alerts.sort(key=lambda a: (a.transactions[0].booked_at, -a.extra, a.transactions[0].id))
    return alerts


def runs(group: Sequence[Transaction], max_gap_days: int) -> list[list[Transaction]]:
    """Charges split wherever more than `max_gap_days` separates one from the next."""
    out: list[list[Transaction]] = []
    for tx in sorted(group, key=lambda t: t.booked_at):
        if out and (tx.booked_at - out[-1][-1].booked_at).days <= max_gap_days:
            out[-1].append(tx)
        else:
            out.append([tx])
    return out
