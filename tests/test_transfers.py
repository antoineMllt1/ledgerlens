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
