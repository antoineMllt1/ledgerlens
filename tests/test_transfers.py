"""On a bank transfer, a shop name is more likely a person or an employer than a purchase."""

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from ledgerlens.categorize.model import CategoryModel
from ledgerlens.categorize.rules import (
    _PRIORITY_OVERRIDES,
    ACTIVITIES,
    RULES,
    SHOP_CATEGORIES,
    categorize_by_rule,
    is_transfer,
)
from ledgerlens.ingest.banks import N26_LAYOUTS
from ledgerlens.ingest.csv import read_csv
from ledgerlens.normalize.merchant import normalize_merchant
from ledgerlens.pipeline import categorize
from ledgerlens.schema import Category, Transaction


@pytest.mark.parametrize(
    "raw",
    [
        "VIR SEPA PAUL DURAND",
        "VIREMENT DE MME PICARD",
        "Vir inst Leclerc Marie",
        "000001 VIR EUROPEEN EMIS PAUL DURAND",
        "Sent money to PAUL DURAND",
        "Received money from PAUL DURAND with reference 2026-10",
        "TRANSFER From Paul Durand",
        "VIR SEPA CARREFOUR FRANCE",  # an employer, a refund: nothing says groceries
        "VIR SEPA SOLDE TOTAL",
    ],
)
def test_a_shop_name_says_nothing_on_a_transfer(raw: str) -> None:
    assert is_transfer(raw)
    assert categorize_by_rule(raw, normalize_merchant(raw)) is None


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("VIR SEPA PAUL DURAND REF LOYER MARS", Category.HOUSING),
        ("VIR PERMANENT LOYER M DURAND", Category.HOUSING),  # was transfers, for the standing order
        ("VIR PERMANENT LIVRET A EPARGNE", Category.TRANSFERS),
        ("VIR SEPA CARREFOUR FRANCE REF SALAIRE NOVEMBRE", Category.INCOME),
        ("VIR SEPA EDF", Category.UTILITIES),
        ("VIR SEPA HOTEL DU LAC", Category.TRAVEL),
        ("VIR INST LEA REF PIZZA SAMEDI", Category.RESTAURANTS),
    ],
)
def test_a_purpose_or_a_biller_still_counts_on_a_transfer(raw: str, expected: Category) -> None:
    assert categorize_by_rule(raw, normalize_merchant(raw)) is expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("CB PAUL 12/03 PARIS", Category.RESTAURANTS),
        ("CB PICARD 1203 LYON", Category.GROCERIES),
        ("PRLV SEPA NETFLIX REF 123", Category.SUBSCRIPTIONS),  # a direct debit is not a transfer
        ("VIRGIN HOTEL LYON", Category.TRAVEL),
    ],
)
def test_other_lines_are_untouched(raw: str, expected: Category) -> None:
    assert not is_transfer(raw)
    assert categorize_by_rule(raw, normalize_merchant(raw)) is expected


def test_the_bank_has_the_last_word() -> None:
    assert categorize_by_rule("PAUL", transfer=True) is None
    assert categorize_by_rule("VIR PAUL", transfer=False) is Category.RESTAURANTS


def test_every_activity_is_a_real_shop_keyword() -> None:
    # A renamed keyword would silently stop matching on transfers.
    shop_keywords = {k for c, ks in _PRIORITY_OVERRIDES + RULES if c in SHOP_CATEGORIES for k in ks}
    assert shop_keywords >= ACTIVITIES


@pytest.mark.parametrize(
    ("kind", "expected"),
    [
        ("Credit Transfer", True),
        ("Debit Transfer", True),
        ("Outgoing Transfer in a foreign currency", True),
        ("Income", True),
        ("MoneyBeam", True),
        ("Presentment", False),
        ("Direct Debit", False),
        ("Something new", None),
        ("", None),
    ],
)
@pytest.mark.parametrize("layout", N26_LAYOUTS, ids=lambda lay: lay.payee)
def test_n26_reads_the_type_column(tmp_path: Path, layout, kind: str, expected: bool | None) -> None:
    p = tmp_path / "n26.csv"
    header = ",".join(f'"{c}"' for c in layout)
    p.write_text(f'{header}\n2026-01-05,Paul Durand,,-12.30,,,"{kind}"\n', encoding="utf-8")
    (tx,) = read_csv(p)
    assert tx.is_transfer is expected
    categorize([tx])
    # N26 never writes "VIR" in the descriptor: without the column, Paul is a bakery.
    assert tx.category is (None if expected else Category.RESTAURANTS)


def test_revolut_reads_the_type_column(tmp_path: Path) -> None:
    p = tmp_path / "revolut.csv"
    p.write_text(
        "Type,Product,Started Date,Completed Date,Description,Amount,Fee,Currency,State,Balance\n"
        "TRANSFER,Current,2026-02-04,2026-02-04,Payment from Paul Durand,20,0,EUR,COMPLETED,\n"
        "CARD_PAYMENT,Current,2026-02-04,2026-02-04,Paul,-4.50,0,EUR,COMPLETED,\n",
        encoding="utf-8",
    )
    txs = categorize(read_csv(p))
    assert [(t.is_transfer, t.category) for t in txs] == [(True, None), (False, Category.RESTAURANTS)]


@pytest.mark.parametrize(("flag", "in_scope"), [(True, False), (False, True), (None, True)])
def test_a_purchase_model_stays_out_of_transfers_the_bank_flags(flag: bool | None, in_scope: bool) -> None:
    tx = Transaction(
        id="x",
        booked_at=date(2026, 12, 1),
        amount=Decimal("-50"),
        raw_description="PAUL DURAND",
        is_transfer=flag,
    )
    assert CategoryModel(purchases_only=True).in_scope(tx) is in_scope


# The same payment to the same person, as French banks, Wise and Revolut write it.
TO_A_PERSON = [
    "VIR SEPA PAUL DURAND",
    "VIR INST PAUL DURAND",
    "VIR PERMANENT PAUL DURAND",
    "VIREMENT PERMANENT PAUL DURAND",
    "Sent money to Paul Durand",
    "TRANSFER To Paul Durand",
    "Transfer to PAUL DURAND",
    "TRANSFER From Paul Durand",
    "TRANSFER Payment from Paul Durand",
]


@pytest.mark.parametrize("raw", TO_A_PERSON)
def test_money_to_a_person_gets_one_answer_and_one_name(raw: str) -> None:
    merchant = normalize_merchant(raw)
    assert merchant == "Paul Durand"
    assert is_transfer(raw)
    assert categorize_by_rule(raw, merchant) is None


@pytest.mark.parametrize("raw", TO_A_PERSON)
def test_the_default_model_is_unsure_about_a_person(raw: str) -> None:
    tx = Transaction(id="x", booked_at=date(2026, 12, 1), amount=Decimal("-50"), raw_description=raw)

    class Eager(CategoryModel):
        def predict(self, txs: list[Transaction]) -> list[tuple[Category, float]]:
            return [(Category.SHOPPING, 0.99) for _ in txs]

    categorize([tx], Eager(purchases_only=True))
    assert (tx.category, tx.category_source, tx.category_suggestion) == (None, "unsure", None)


@pytest.mark.parametrize(
    "raw",
    [
        "TRANSFER To EUR Savings",
        "TRANSFER To pocket EUR Electricity from EUR",
        "Exchanged to USD",
        "VIR SEPA PAUL DURAND LIVRET A",
        "VIR SEPA CAISSE D'EPARGNE LIVRET A",
        "VIR VIREMENT INTERNE",
    ],
)
def test_money_that_stays_yours_is_a_transfer(raw: str) -> None:
    assert categorize_by_rule(raw, normalize_merchant(raw)) is Category.TRANSFERS


@pytest.mark.parametrize(
    "raw",
    [
        "PRLV SEPA CAISSE D EPARGNE ECHEANCE PRET",
        "RETRAIT DAB CAISSE D'EPARGNE LYON",
        "RETRAIT DAB CAISSE D\u2019ÉPARGNE",
        "FRAIS CAISSE DEPARGNE",
        "VIR SEPA PAUL DURAND CAISSE EPARGNE",
    ],
)
def test_the_name_of_a_bank_is_not_savings(raw: str) -> None:
    assert categorize_by_rule(raw, normalize_merchant(raw)) is None


def test_revolut_moves_end_to_end(tmp_path: Path) -> None:
    p = tmp_path / "revolut.csv"
    p.write_text(
        "Type,Product,Started Date,Completed Date,Description,Amount,Fee,Currency,State,Balance\n"
        "Transfer,Current,2026-02-04,2026-02-04,To Paul Durand,-20,0,EUR,COMPLETED,\n"
        "Transfer,Current,2026-02-04,2026-02-04,To pocket EUR Electricity from EUR,-35,0,EUR,COMPLETED,\n"
        "Exchange,Current,2026-02-04,2026-02-04,Exchanged to USD,-10,0,EUR,COMPLETED,\n",
        encoding="utf-8",
    )
    txs = categorize(read_csv(p))
    assert [t.category for t in txs] == [None, Category.TRANSFERS, Category.TRANSFERS]
