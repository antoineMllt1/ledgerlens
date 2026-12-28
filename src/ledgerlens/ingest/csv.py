"""CSV ingestion.

Adapters defined here:

- `read_generic`: a CSV that already uses the canonical column names (`booked_at`, `amount`,
  `raw_description`, optional `currency`, `account`, `counterparty`, `balance_after`). This is
  the format LedgerLens writes itself and the one the synthetic generator produces.
- `read_revolut`: the "Statement" CSV export of a Revolut personal account.

N26, BoursoBank and Wise live in `banks.py`. All of them return canonical `Transaction` objects.
Add a bank by writing one function that maps its columns, registering it in `ADAPTERS` and
teaching `detect_format` its header.
"""

from __future__ import annotations

import csv
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path

from ledgerlens.ingest.banks import (
    BOURSO_LAYOUTS,
    N26_LAYOUTS,
    WISE_COLUMNS,
    read_boursobank,
    read_n26,
    read_wise,
)
from ledgerlens.ingest.parsing import parse_amount, parse_date, unique_columns
from ledgerlens.schema import Transaction

Adapter = Callable[[Iterable[dict[str, str]]], Iterator[Transaction]]


def read_generic(rows: Iterable[dict[str, str]]) -> Iterator[Transaction]:
    for row in rows:
        account = (row.get("account") or "default").strip()
        booked_at = parse_date(row["booked_at"])
        amount = parse_amount(row["amount"])
        raw = row["raw_description"].strip()
        balance = row.get("balance_after")
        yield Transaction(
            id=Transaction.make_id(account, booked_at, amount, raw),
            account=account,
            booked_at=booked_at,
            amount=amount,
            currency=(row.get("currency") or "EUR").strip(),
            raw_description=raw,
            counterparty=(row.get("counterparty") or None),
            balance_after=parse_amount(balance) if balance else None,
        )


def read_revolut(rows: Iterable[dict[str, str]]) -> Iterator[Transaction]:
    """Revolut statement export: Type, Product, Started Date, Completed Date, Description,
    Amount, Fee, Currency, State, Balance. Pending and reverted lines are skipped; the fee is
    folded into the amount so the ledger balances."""
    for row in rows:
        if row.get("State", "COMPLETED").upper() != "COMPLETED":
            continue
        account = (row.get("Product") or "revolut").strip().lower()
        booked_at = parse_date(row.get("Completed Date") or row["Started Date"])
        amount = parse_amount(row["Amount"]) - parse_amount(row.get("Fee") or "0")
        raw = row["Description"].strip()
        kind = (row.get("Type") or "").strip()
        if kind and kind.upper() not in raw.upper():
            raw = f"{kind.upper()} {raw}"
        balance = row.get("Balance")
        yield Transaction(
            id=Transaction.make_id(account, booked_at, amount, raw),
            account=account,
            booked_at=booked_at,
            amount=amount,
            currency=(row.get("Currency") or "EUR").strip(),
            raw_description=raw,
            balance_after=parse_amount(balance) if balance else None,
            is_transfer=kind.upper() == "TRANSFER" if kind else None,
        )


ADAPTERS: dict[str, Adapter] = {
    "generic": read_generic,
    "revolut": read_revolut,
    "n26": read_n26,
    "boursobank": read_boursobank,
    "wise": read_wise,
}


def detect_format(header: list[str]) -> str:
    names = set(unique_columns(header))
    cols = {c.lower() for c in names}
    if {"started date", "completed date", "description", "amount"} <= cols:
        return "revolut"
    if {"booked_at", "amount", "raw_description"} <= cols:
        return "generic"
    if any(set(layout) <= names for layout in N26_LAYOUTS):
        return "n26"
    if any(set(layout) <= names for layout in BOURSO_LAYOUTS):
        return "boursobank"
    if names >= WISE_COLUMNS:
        return "wise"
    raise ValueError(f"unknown CSV format, columns: {sorted(cols)}")


def _delimiter(header_line: str) -> str:
    """The separator that cuts the header into the most columns. Unlike `csv.Sniffer`, this never
    looks at the data rows, where decimal commas compete with the real separator."""
    return max(",;\t", key=lambda d: len(next(csv.reader([header_line], delimiter=d), [])))


def read_csv(path: str | Path, fmt: str | None = None) -> list[Transaction]:
    """Read a bank export. The format is detected from the header unless given."""
    path = Path(path)
    with path.open(newline="", encoding="utf-8-sig") as f:
        delimiter = _delimiter(f.readline())
        f.seek(0)
        rows = csv.reader(f, delimiter=delimiter)
        header = unique_columns(next(rows, []))
        fmt = fmt or detect_format(header)
        if fmt not in ADAPTERS:
            raise ValueError(f"unknown format {fmt!r}, available: {sorted(ADAPTERS)}")
        return list(ADAPTERS[fmt](csv.DictReader(f, fieldnames=header, delimiter=delimiter, restval="")))
