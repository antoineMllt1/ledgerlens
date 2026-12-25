"""Amount, date and header parsing shared by the ingest adapters."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from datetime import date, datetime
from decimal import Decimal, InvalidOperation


def parse_amount(value: str) -> Decimal:
    """Accept '1 234,56', '1,234.56', '-12.30', '€ 40', '(12.00)' and similar bank spellings."""
    s = value.strip().replace("\u202f", "").replace("\xa0", "").replace(" ", "")
    s = s.replace("€", "").replace("EUR", "")
    negative = s.startswith("(") and s.endswith(")")
    s = s.strip("()")
    if "," in s and "." in s:
        # Whichever separator comes last is the decimal one: 1.234,56 and 1,234.56 both occur.
        thousands = "." if s.rfind(",") > s.rfind(".") else ","
        s = s.replace(thousands, "")
    s = s.replace(",", ".")
    try:
        amount = Decimal(s)
    except InvalidOperation as exc:
        raise ValueError(f"cannot parse amount {value!r}") from exc
    if not amount.is_finite():  # Decimal reads "NaN" and "Infinity" without complaint
        raise ValueError(f"cannot parse amount {value!r}")
    return -amount if negative else amount


def parse_date(value: str) -> date:
    v = value.strip()
    for fmt in ("%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(v[: len(fmt) + 2] if " " in fmt else v, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"cannot parse date {value!r}")


def unique_columns(header: Iterable[str]) -> list[str]:
    """Strip column names and number the repeats: `Solde, Solde` → `Solde, Solde (2)`.

    `csv.DictReader` keeps only the last of two columns that share a name, without a word. On the
    current BoursoBank export that would silently replace every amount with the account balance.
    """
    seen: Counter[str] = Counter()
    out = []
    for name in (c.strip() for c in header):
        seen[name] += 1
        out.append(name if seen[name] == 1 else f"{name} ({seen[name]})")
    return out
