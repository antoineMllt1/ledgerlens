"""Bank adapters, on fixtures with the real column layout and invented lines."""

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from ledgerlens.categorize.rules import categorize_by_rule
from ledgerlens.ingest.banks import N26_LAYOUTS
from ledgerlens.ingest.csv import detect_format, read_csv
from ledgerlens.ingest.parsing import unique_columns
from ledgerlens.normalize.merchant import normalize_merchant
from ledgerlens.pipeline import load
from ledgerlens.schema import Category

FIXTURES = Path(__file__).parent / "fixtures"


def test_n26_keeps_the_eur_amount_and_the_reference() -> None:
    txs = read_csv(FIXTURES / "n26.csv")
    assert [t.amount for t in txs] == [Decimal("-23.41"), Decimal("-5.98"), Decimal("2150.00")]
    assert {t.currency for t in txs} == {"EUR"}
    assert txs[0].booked_at == date(2026, 11, 2)
    salary = txs[2]
    assert salary.raw_description == "ACME SAS REF Salaire novembre"
    assert normalize_merchant(salary.raw_description) == "ACME SAS"
    assert categorize_by_rule(salary.raw_description) is Category.INCOME


@pytest.mark.parametrize("layout", N26_LAYOUTS, ids=lambda lay: lay.payee)
def test_n26_every_header_language(tmp_path: Path, layout) -> None:
    p = tmp_path / "n26.csv"
    header = ",".join(f'"{c}"' for c in layout)
    p.write_text(f'{header}\n"2026-01-05","Lidl","-","","-12.30","GBP"\n', encoding="utf-8")
    (tx,) = read_csv(p)
    # No EUR amount on this line: the foreign one is the only truth available.
    assert (tx.raw_description, tx.amount, tx.currency) == ("Lidl", Decimal("-12.30"), "GBP")


def test_boursobank_new_layout_reads_the_amount_not_the_balance() -> None:
    txs = read_csv(FIXTURES / "boursobank_new.csv")
    assert [t.amount for t in txs] == [Decimal("-8.00"), Decimal("-4.95")]
    assert all(t.balance_after is None for t in txs)
    assert [normalize_merchant(t.raw_description) for t in txs] == ["Monoprix", "Boulangerie Martin"]


def test_boursobank_old_layout() -> None:
    txs = read_csv(FIXTURES / "boursobank_old.csv")
    assert [t.amount for t in txs] == [Decimal("-4.95"), Decimal("-1100.00")]
    assert txs[0].balance_after == Decimal("1258.29")
    # The running balance confirms the sign and size of the amounts.
    assert txs[1].balance_after + txs[0].amount == txs[0].balance_after


def test_boursobank_same_line_merges_across_the_layout_change() -> None:
    merged = load([FIXTURES / "boursobank_old.csv", FIXTURES / "boursobank_new.csv"])
    assert merged.n_dropped == 1
    assert len(merged.transactions) == 3


def test_boursobank_single_solde_column_is_refused() -> None:
    header = ["Date Opération", "Libellé", "Libellé Suggéré", "Solde", "Numéro Compte"]
    with pytest.raises(ValueError, match="unknown CSV format"):
        detect_format(header)


def test_wise_amounts_add_up_to_the_running_balance() -> None:
    """Fees are their own lines. If `Total fees` were folded in as well, this chain would break."""
    txs = read_csv(FIXTURES / "wise.csv")  # newest first, like the real export
    for newer, older in zip(txs, txs[1:], strict=False):
        assert older.balance_after + newer.amount == newer.balance_after
    assert sum(t.amount for t in txs) == txs[0].balance_after


def test_wise_dates_merchants_and_fee_rule() -> None:
    card, fee, sent, received = read_csv(FIXTURES / "wise.csv")
    assert received.booked_at == date(2026, 11, 1)  # day first: not 11 January
    assert {t.account for t in (card, fee, sent, received)} == {"wise-gbp"}
    assert normalize_merchant(card.raw_description) == "Example Software"
    assert normalize_merchant(sent.raw_description) == "John Doe Consulting"
    assert normalize_merchant(received.raw_description) == "ACME Corporation"
    assert received.raw_description.count("SALARY") == 1
    assert normalize_merchant(fee.raw_description) == "Wise"
    assert categorize_by_rule(fee.raw_description) is Category.FEES


def test_unique_columns_numbers_repeats() -> None:
    assert unique_columns(["Solde", " Solde ", "x"]) == ["Solde", "Solde (2)", "x"]
    assert unique_columns(["Solde", "Solde (2)"]) == ["Solde", "Solde (2)"]
