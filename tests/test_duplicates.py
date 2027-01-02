"""Repeated charges, and the evaluation behind the README figures."""

import csv
import sqlite3
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import duplicate_eval as ev
import pytest

from ledgerlens.anomaly.duplicates import find_duplicate_charges
from ledgerlens.cli import main
from ledgerlens.schema import Transaction

SAMPLE = Path(__file__).parents[1] / "data" / "samples" / "synthetic.csv"


def line(day: int, amount: str = "-47.43", description: str = "CB FRANPRIX PARIS", **kw) -> Transaction:
    return Transaction(
        id=f"{description}|{amount}|{day}",  # like the real ids, the same for two identical lines
        booked_at=date(2026, 1, 1) + timedelta(days=day),
        amount=Decimal(amount),
        raw_description=description,
        **kw,
    )


@pytest.mark.parametrize(
    ("days", "reason"),
    [
        ((4, 4), "charged twice the same day"),
        ((4, 5), "charged twice between 2026-01-05 and 2026-01-06"),
        ((4, 4, 5), "charged 3 times between 2026-01-05 and 2026-01-06"),
    ],
)
def test_a_repeat_is_one_alert_with_its_reason(days: tuple[int, ...], reason: str) -> None:
    (alert,) = find_duplicate_charges([line(d) for d in reversed(days)])
    assert alert.explain() == reason
    assert alert.extra == Decimal("47.43") * (len(days) - 1)


@pytest.mark.parametrize(
    "other",
    [
        line(6),  # two days later
        line(4, "-47.44"),
        line(4, "47.43"),  # a refund, not a second charge
        line(4, currency="USD"),
        line(4, account="joint"),
        line(4, description="CB MONOPRIX PARIS"),
    ],
)
def test_what_is_not_a_repeat(other: Transaction) -> None:
    assert not find_duplicate_charges([line(4), other])


def test_an_amount_that_often_repeats_is_a_habit() -> None:
    """Two bus tickets, there and back."""
    ticket = {"amount": "-2.15", "description": "CB RATP PARIS"}
    assert not find_duplicate_charges([line(d, **ticket) for d in (3, 3, 9, 9, 20)])


def test_a_subscription_billed_twice_is_not_a_habit() -> None:
    netflix = {"amount": "-13.49", "description": "PRLV SEPA NETFLIX REF 12345678"}
    (alert,) = find_duplicate_charges([line(d, **netflix) for d in (0, 30, 60, 60, 90)])
    assert alert.explain() == (
        "charged twice the same day; you paid this amount there 3 times otherwise, never twice in a row"
    )


def test_a_second_double_billing_hides_the_first() -> None:
    """Known limit: from two occasions on, an error that comes back looks like a habit."""
    assert len(find_duplicate_charges([line(0), line(0), line(30)])) == 1
    assert not find_duplicate_charges([line(0), line(0), line(30), line(30)])


@pytest.mark.parametrize(("refund_day", "seen"), [(3, False), (4, True), (64, True), (65, False)])
def test_a_refund_is_reported_with_the_alert(refund_day: int, seen: bool) -> None:
    (alert,) = find_duplicate_charges([line(4), line(4), line(refund_day, "47.43")])
    assert (alert.refunded_at is not None) is seen
    assert alert.explain().endswith(f"came back on {alert.refunded_at}") is seen


@pytest.mark.parametrize(
    ("description", "is_transfer"),
    [("VIR SEPA PAUL DURAND", None), ("PAUL DURAND", True), ("CB 12/03", None)],
)
def test_transfers_and_lines_with_no_merchant_are_left_out(
    description: str, is_transfer: bool | None
) -> None:
    kw = {"description": description, "is_transfer": is_transfer}
    assert not find_duplicate_charges([line(4, **kw), line(4, **kw)])


def test_the_second_charge_may_be_written_differently() -> None:
    (alert,) = find_duplicate_charges(
        [line(4, description="CB UBER EATS"), line(4, description="PAYPAL *UBEREATS")]
    )
    assert len(alert.transactions) == 2


def test_a_negative_gap_is_refused() -> None:
    with pytest.raises(ValueError, match="max_gap_days"):
        find_duplicate_charges([], max_gap_days=-1)


def test_cli_lists_the_labelled_duplicates_of_the_sample(capsys) -> None:
    main(["anomalies", str(SAMPLE)])
    out = capsys.readouterr().out.splitlines()
    start = out.index("8 possible duplicate charges")
    with SAMPLE.open(encoding="utf-8") as f:
        labelled = [(r["booked_at"], r["amount"]) for r in csv.DictReader(f) if r["anomaly"] == "duplicate"]
    assert [tuple(row.split()[:2]) for row in out[start + 1 :]] == labelled


def purchase(i: int, day: int, amount: str = "-10.00") -> Transaction:
    tx = line(day, amount, merchant="Grainger", account="Employee 1", is_transfer=False)
    return tx.model_copy(update={"id": str(i)})


def test_eval_counts_a_refund_once_and_for_the_latest_purchase() -> None:
    txs = [
        purchase(1, 0),
        purchase(2, 0),
        purchase(3, 10),
        purchase(4, 12, "10.00"),
        purchase(5, 90, "10.00"),
    ]
    assert ev.refunded_ids(txs) == {"3"}  # the credit of day 90 comes too late for any of them


def test_eval_catch_rate_is_what_the_detector_does() -> None:
    txs = [purchase(i, d) for i, d in enumerate((0, 0, 9, 20))]
    txs += [purchase(i, d, "-7.00") for i, d in enumerate((1, 1, 5, 5, 30), start=10)]
    txs += [purchase(i, d, "-3.00") for i, d in enumerate((2, 8), start=20)]
    caught = 0
    for tx in txs:
        copy = tx.model_copy(update={"id": "copy"})
        caught += any(copy in a.transactions for a in find_duplicate_charges([*txs, copy]))
    assert ev.share_caught(txs) == round(caught / len(txs), 4) == round(4 / 11, 4)


def test_eval_reads_charges_as_debits_and_keeps_the_halves_apart(tmp_path: Path) -> None:
    path = tmp_path / "pcards.db"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE pcards (FullName, Vendor, Amount, TransactionDate, PostedDate)")
        db.executemany(
            "INSERT INTO pcards VALUES (?, 'WW GRAINGER', ?, '7/26/2014 0:00:00', '7/29/2014 0:00:00')",
            [(f"Employee {i}", amount) for i in range(20) for amount in (60.88, -60.88)],
        )
    halves = [ev.load_lines(path, which, "PostedDate") for which in (0, 1)]
    assert sorted(len(h) for h in halves) != [0, 40] and sum(map(len, halves)) == 40
    assert not {tx.account for tx in halves[0]} & {tx.account for tx in halves[1]}
    first = halves[0][0]
    assert (first.amount, first.booked_at) == (Decimal("-60.88"), date(2014, 7, 29))
