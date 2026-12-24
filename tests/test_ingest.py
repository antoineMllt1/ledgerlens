from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from ledgerlens.ingest.csv import detect_format, read_csv
from ledgerlens.ingest.parsing import parse_amount, parse_date


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("-12.30", Decimal("-12.30")),
        ("1 234,56", Decimal("1234.56")),
        ("1.234,56", Decimal("1234.56")),
        ("1,234.56", Decimal("1234.56")),
        ("-1,234,567.89", Decimal("-1234567.89")),
        ("€ 40", Decimal("40")),
        ("(12.00)", Decimal("-12.00")),
        ("2 850,00 EUR", Decimal("2850.00")),
    ],
)
def test_parse_amount(raw: str, expected: Decimal) -> None:
    assert parse_amount(raw) == expected


def test_parse_amount_rejects_garbage() -> None:
    with pytest.raises(ValueError):
        parse_amount("twelve")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("2026-03-12", date(2026, 3, 12)),
        ("2026-03-12 14:22:01", date(2026, 3, 12)),
        ("12/03/2026", date(2026, 3, 12)),
        ("12.03.2026", date(2026, 3, 12)),
    ],
)
def test_parse_date(raw: str, expected: date) -> None:
    assert parse_date(raw) == expected


def test_generic_csv(tmp_path: Path) -> None:
    p = tmp_path / "s.csv"
    p.write_text(
        "booked_at;amount;currency;raw_description\n"
        "2026-01-05;-12,30;EUR;CB CARREFOUR MARKET 05/01 PARIS\n"
        "2026-01-28;2850,00;EUR;VIR SEPA SALAIRE ACME SAS\n",
        encoding="utf-8",
    )
    txs = read_csv(p)
    assert len(txs) == 2
    assert txs[0].amount == Decimal("-12.30") and txs[0].is_debit
    assert txs[1].amount == Decimal("2850.00") and not txs[1].is_debit
    assert txs[0].id != txs[1].id
    assert len(txs[0].id) == 16


def test_revolut_csv_skips_pending_and_folds_fee(tmp_path: Path) -> None:
    p = tmp_path / "revolut.csv"
    p.write_text(
        "Type,Product,Started Date,Completed Date,Description,Amount,Fee,Currency,State,Balance\n"
        "CARD_PAYMENT,Current,2026-02-03 09:12:44,2026-02-04 01:00:00,"
        "Tesco Stores,-14.20,0.00,GBP,COMPLETED,812.11\n"
        "CARD_PAYMENT,Current,2026-02-05 10:00:00,,Pret A Manger,-4.50,0.00,GBP,PENDING,\n"
        "EXCHANGE,Current,2026-02-06 10:00:00,2026-02-06 10:00:00,"
        "Exchanged to EUR,-100.00,0.50,GBP,COMPLETED,707.61\n",
        encoding="utf-8",
    )
    assert detect_format(p.read_text().splitlines()[0].split(",")) == "revolut"
    txs = read_csv(p)
    assert [t.raw_description for t in txs] == ["CARD_PAYMENT Tesco Stores", "Exchanged to EUR"]
    assert txs[0].booked_at == date(2026, 2, 4)
    assert txs[0].currency == "GBP"
    assert txs[1].amount == Decimal("-100.50")
    assert txs[1].balance_after == Decimal("707.61")


def test_unknown_format_raises(tmp_path: Path) -> None:
    p = tmp_path / "x.csv"
    p.write_text("a,b,c\n1,2,3\n", encoding="utf-8")
    with pytest.raises(ValueError, match="unknown CSV format"):
        read_csv(p)


def test_ids_are_stable_across_reads(tmp_path: Path) -> None:
    p = tmp_path / "s.csv"
    p.write_text(
        "booked_at,amount,raw_description\n2026-01-05,-12.30,CB LIDL 05/01 PARIS\n", encoding="utf-8"
    )
    assert read_csv(p)[0].id == read_csv(p)[0].id
