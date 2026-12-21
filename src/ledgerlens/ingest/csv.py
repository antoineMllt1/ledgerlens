"""CSV ingestion.

Two adapters for now:

- `read_generic`: a CSV that already uses the canonical column names (`booked_at`, `amount`,
  `raw_description`, optional `currency`, `account`, `counterparty`, `balance_after`). This is
  the format LedgerLens writes itself and the one the synthetic generator produces.
- `read_revolut`: the "Statement" CSV export of a Revolut personal account.

Both return canonical `Transaction` objects. Add a bank by writing one function that maps
its columns and registering it in `ADAPTERS`.
"""

from __future__ import annotations

import csv
from collections.abc import Callable, Iterable, Iterator
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from ledgerlens.schema import Transaction

Adapter = Callable[[Iterable[dict[str, str]]], Iterator[Transaction]]


def _parse_amount(value: str) -> Decimal:
    """Accept '1 234,56', '-12.30', '€ 40', '(12.00)' and similar bank spellings."""
    s = value.strip().replace("\u202f", "").replace("\xa0", "").replace(" ", "")
    s = s.replace("€", "").replace("EUR", "")
    negative = s.startswith("(") and s.endswith(")")
    s = s.strip("()")
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".")  # 1.234,56 → 1234.56
    elif "," in s:
        s = s.replace(",", ".")
    try:
        amount = Decimal(s)
    except InvalidOperation as exc:
        raise ValueError(f"cannot parse amount {value!r}") from exc
    return -amount if negative else amount


def _parse_date(value: str) -> date:
    v = value.strip()
    for fmt in ("%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(v[: len(fmt) + 2] if " " in fmt else v, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"cannot parse date {value!r}")


def read_generic(rows: Iterable[dict[str, str]]) -> Iterator[Transaction]:
    for row in rows:
        account = (row.get("account") or "default").strip()
        booked_at = _parse_date(row["booked_at"])
        amount = _parse_amount(row["amount"])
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
            balance_after=_parse_amount(balance) if balance else None,
        )


def read_revolut(rows: Iterable[dict[str, str]]) -> Iterator[Transaction]:
    """Revolut statement export: Type, Product, Started Date, Completed Date, Description,
    Amount, Fee, Currency, State, Balance. Pending and reverted lines are skipped; the fee is
    folded into the amount so the ledger balances."""
    for row in rows:
        if row.get("State", "COMPLETED").upper() != "COMPLETED":
            continue
        account = (row.get("Product") or "revolut").strip().lower()
        booked_at = _parse_date(row.get("Completed Date") or row["Started Date"])
        amount = _parse_amount(row["Amount"]) - _parse_amount(row.get("Fee") or "0")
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
            balance_after=_parse_amount(balance) if balance else None,
        )


ADAPTERS: dict[str, Adapter] = {"generic": read_generic, "revolut": read_revolut}


def detect_format(header: list[str]) -> str:
    cols = {c.strip().lower() for c in header}
    if {"started date", "completed date", "description", "amount"} <= cols:
        return "revolut"
    if {"booked_at", "amount", "raw_description"} <= cols:
        return "generic"
    raise ValueError(f"unknown CSV format, columns: {sorted(cols)}")


def read_csv(path: str | Path, fmt: str | None = None) -> list[Transaction]:
    """Read a bank export. The format is detected from the header unless given."""
    path = Path(path)
    with path.open(newline="", encoding="utf-8-sig") as f:
        sample = f.read(4096)
        f.seek(0)
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t") if sample else csv.excel
        reader = csv.DictReader(f, dialect=dialect)
        fmt = fmt or detect_format(reader.fieldnames or [])
        if fmt not in ADAPTERS:
            raise ValueError(f"unknown format {fmt!r}, available: {sorted(ADAPTERS)}")
        return list(ADAPTERS[fmt](reader))
