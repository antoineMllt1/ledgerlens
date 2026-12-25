"""QIF statements (bank, card and cash accounts).

QIF has no currency, no account number and no fixed date order: `03/04/26` is 3 April in a French
export and 4 March in an American one. The order is read from the whole file, where one day above 12
settles it. When every date fits both readings the file is refused: a silent month/day swap is worse
than an error, and `date_order` (`--date-order` on the command line) answers the question.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from datetime import date

from ledgerlens.ingest.parsing import parse_amount
from ledgerlens.normalize.merchant import normalize_merchant
from ledgerlens.schema import Transaction

DATE_ORDERS = ("dmy", "mdy")
_LEDGERS = {"bank", "ccard", "cash", "oth a", "oth l"}
_LISTS = {"cat", "class", "memorized", "prices", "security", "budget", "tag"}


def _date_parts(value: str) -> tuple[int, int, int]:
    # Quicken writes the years from 2000 on as 1/ 5'26.
    parts = re.findall(r"\d+", value)
    if len(parts) != 3:
        raise ValueError(f"cannot parse QIF date {value!r}")
    a, b, c = (int(p) for p in parts)
    return a, b, c


def _infer_order(values: list[str]) -> str:
    parts = [p for p in map(_date_parts, values) if p[0] <= 31]  # year first needs no order
    day_first, month_first = any(a > 12 for a, _, _ in parts), any(b > 12 for _, b, _ in parts)
    if day_first and month_first:
        raise ValueError("QIF dates mix day-first and month-first")
    if month_first:
        return "mdy"
    if day_first or all(a == b for a, b, _ in parts):
        return "dmy"
    raise ValueError(
        "ambiguous QIF dates: no day above 12, so day/month and month/day both fit. "
        "Give the order: --date-order dmy or mdy"
    )


def _to_date(value: str, order: str) -> date:
    a, b, c = _date_parts(value)
    if a > 31:
        year, month, day = a, b, c
    else:
        day, month = (a, b) if order == "dmy" else (b, a)
        # Two-digit years: Quicken predates 2000, bank exports do not.
        year = c if c >= 100 else c + (1900 if c >= 70 else 2000)
    try:
        return date(year, month, day)
    except ValueError as exc:
        raise ValueError(f"cannot parse QIF date {value!r} as {order}") from exc


def _records(text: str) -> Iterator[tuple[str, dict[str, str]]]:
    """Yield (account, fields) for each entry of a ledger section."""
    account, section = "qif", ""
    fields: dict[str, str] = {}
    for line in (raw.strip() for raw in text.splitlines()):
        if not line:
            continue
        if line.startswith("!"):
            if fields:
                raise ValueError("QIF entry without its closing ^")
            header = line[1:].lower()
            if header.startswith("type:"):
                section = header.removeprefix("type:").strip()
                if section not in _LEDGERS | _LISTS:
                    raise ValueError(f"QIF section {line!r} is not supported")
            elif header.startswith("account"):
                section = "account"
        elif line == "^":
            if section == "account":
                account = fields.get("N") or account
            elif section in _LEDGERS and fields:
                # Quicken opens a register with a pseudo-entry holding the starting balance; its
                # category is the account's own name in brackets. It is not a movement.
                if fields.get("P", "").lower() == "opening balance":
                    account = fields.get("L", "").strip("[]") or account
                else:
                    yield account, fields
            elif not section and fields:
                raise ValueError("QIF entry before any !Type: header")
            fields = {}
        else:
            # Splits (S, E, $) break the total down; T already holds it. First value wins, so an
            # address (A) or a repeated code cannot overwrite a field.
            fields.setdefault(line[0].upper(), line[1:].strip())
    if fields:
        raise ValueError("truncated QIF file: the last entry has no closing ^")


def read_qif(text: str, date_order: str | None = None) -> Iterator[Transaction]:
    """Every entry of the bank, card and cash sections. The format carries no currency: EUR is assumed."""
    if date_order is not None and date_order not in DATE_ORDERS:
        raise ValueError(f"unknown date order {date_order!r}, available: {DATE_ORDERS}")
    records = list(_records(text))
    for _, fields in records:
        if not fields.get("D") or not (fields.get("T") or fields.get("U")):
            raise ValueError(f"QIF entry without a date or an amount: {fields}")
    order = date_order or (_infer_order([f["D"] for _, f in records]) if records else "dmy")
    for account, fields in records:
        booked_at = _to_date(fields["D"], order)
        amount = parse_amount(fields.get("T") or fields["U"])
        payee, memo = fields.get("P", ""), fields.get("M", "")
        if payee and memo and memo not in payee:
            joiner = " " if normalize_merchant(payee) == "Unknown" else " REF "
            raw = memo if payee in memo else f"{payee}{joiner}{memo}"
        else:
            raw = payee or memo or f"CHEQUE {fields.get('N', '')}".strip()
        yield Transaction(
            id=Transaction.make_id(account, booked_at, amount, raw),
            account=account,
            booked_at=booked_at,
            amount=amount,
            raw_description=raw,
            counterparty=payee or None,
        )
