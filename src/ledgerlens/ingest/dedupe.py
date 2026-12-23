"""Deduplication of identical lines across overlapping exports.

Banks let you export "last 3 months" today and "last 3 months" again next month; the two
files share weeks of lines. Merging them by naive id would be wrong in the other direction:
two espressos at the same bar on the same day are two identical lines *inside one export*,
and the synthetic generator's "duplicate charge" anomaly is exactly that shape. Dropping them
would hide the thing Phase 2 is supposed to detect.

So the merge is a multiset union keyed by `Transaction.id`: for each key, keep as many copies
as the single export that has the most of them. Overlap between files collapses; repetition
within a file survives.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field

from ledgerlens.schema import Transaction


@dataclass
class DedupeResult:
    """What the merge kept and what it dropped, so the CLI can say so and tests can check."""

    transactions: list[Transaction]
    dropped: list[Transaction] = field(default_factory=list)
    n_sources: int = 0

    @property
    def n_dropped(self) -> int:
        return len(self.dropped)


def dedupe_exports(exports: Sequence[Sequence[Transaction]]) -> DedupeResult:
    """Merge several exports of the same account(s), dropping lines that overlap between them.

    The result is sorted by booking date; ties keep the order of first appearance, so a single
    export passes through unchanged (sort is stable and nothing is dropped).
    """
    quota: Counter[str] = Counter()
    for export in exports:
        seen = Counter(tx.id for tx in export)
        for key, n in seen.items():
            if n > quota[key]:
                quota[key] = n

    kept: list[Transaction] = []
    dropped: list[Transaction] = []
    used: Counter[str] = Counter()
    for export in exports:
        for tx in export:
            if used[tx.id] < quota[tx.id]:
                used[tx.id] += 1
                kept.append(tx)
            else:
                dropped.append(tx)
    kept.sort(key=lambda tx: tx.booked_at)
    return DedupeResult(transactions=kept, dropped=dropped, n_sources=len(exports))
