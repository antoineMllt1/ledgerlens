"""Unusual amounts at a known merchant, and the evaluation behind the README figures."""

import random
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import anomaly_eval as ev
import numpy as np
import pytest

from ledgerlens.anomaly.amounts import find_amount_alerts, usual_highs
from ledgerlens.cli import main
from ledgerlens.schema import Transaction

SAMPLE = Path(__file__).parents[1] / "data" / "samples" / "synthetic.csv"


def line(amount: str, description: str = "CB FRANPRIX PARIS", day: int = 0, **kw) -> Transaction:
    return Transaction(
        id=f"{description}|{amount}|{day}",
        booked_at=date(2026, 1, 1) + timedelta(days=day),
        amount=Decimal(amount),
        raw_description=description,
        **kw,
    )


def shop(*amounts: str, **kw) -> list[Transaction]:
    return [line(a, day=i, **kw) for i, a in enumerate(amounts)]


USUAL = ("-12.00", "-15.50", "-9.90", "-22.00", "-18.00", "-14.20")


def test_a_spike_is_reported_with_its_reason() -> None:
    report = find_amount_alerts([*shop(*USUAL), line("-124.24", day=40)])
    (alert,) = report.alerts
    assert alert.transaction.amount == Decimal("-124.24")
    assert (alert.usual_high, alert.typical, alert.n_others) == (Decimal("22.00"), Decimal("14.85"), 6)
    assert alert.explain() == (
        "5.6 times 22.00, the high end of your 6 other purchases there (typical: 14.85)"
    )


def test_usual_highs_match_their_definition() -> None:
    """The fast version against the sentence it implements: drop the line, sort, skip one in ten."""
    rng = random.Random(1)
    for n in (2, 3, 6, 10, 11, 12, 21, 22, 57):
        for _ in range(20):
            amounts = [Decimal(rng.randint(1, 30)) for _ in range(n)]  # small range: plenty of ties
            expected = [sorted(amounts[:i] + amounts[i + 1 :], reverse=True)[(n - 1) // 10] for i in range(n)]
            assert usual_highs(amounts) == expected


def test_usual_highs_need_something_to_compare_with() -> None:
    with pytest.raises(ValueError, match="at least one other"):
        usual_highs([Decimal("10")])


@pytest.mark.parametrize(("others", "checked"), [(4, 0), (5, 6)])
def test_too_little_history_is_counted_not_guessed(others: int, checked: int) -> None:
    report = find_amount_alerts([*shop(*USUAL[:others]), line("-900.00", day=40)])
    assert report.n_checked == checked
    assert report.n_too_little_history == others + 1 - checked
    assert len(report.alerts) == (1 if checked else 0)


def test_an_earlier_spike_does_not_hide_the_next_one_with_enough_lines() -> None:
    txs = [*shop(*USUAL, *USUAL), line("-300.00", day=40), line("-310.00", day=50)]
    assert [a.transaction.amount for a in find_amount_alerts(txs).alerts] == [
        Decimal("-310.00"),
        Decimal("-300.00"),
    ]


def test_an_earlier_spike_hides_the_next_one_in_a_short_history() -> None:
    """Known limit: with fewer than ten other lines, none is set aside."""
    assert not find_amount_alerts([*shop(*USUAL), line("-300.00", day=40), line("-310.00", day=50)]).alerts


def test_a_fixed_price_can_rise_without_an_alert_but_not_tenfold() -> None:
    spotify = {"description": "PAYPAL *SPOTIFY"}
    months = shop(*["-10.99"] * 6, **spotify)
    assert not find_amount_alerts([*months, line("-12.99", day=40, **spotify)]).alerts
    assert len(find_amount_alerts([*months, line("-109.90", day=40, **spotify)]).alerts) == 1


@pytest.mark.parametrize(
    "odd_one_out",
    [
        line("900.00", day=40),  # a refund or income is not a purchase
        line("-900.00", day=40, currency="JPY"),  # another currency is another scale
        line("-900.00", "CB MONOPRIX PARIS", day=40),
    ],
)
def test_only_purchases_of_the_same_merchant_and_currency_are_compared(odd_one_out: Transaction) -> None:
    assert not find_amount_alerts([*shop(*USUAL), odd_one_out]).alerts


@pytest.mark.parametrize(
    ("description", "is_transfer"),
    [("VIR SEPA PAUL DURAND", None), ("PAUL DURAND", True)],
)
def test_transfers_are_not_checked(description: str, is_transfer: bool | None) -> None:
    kw = {"description": description, "is_transfer": is_transfer}
    report = find_amount_alerts([*shop(*USUAL, **kw), line("-900.00", day=40, **kw)])
    assert (report.alerts, report.n_checked, report.n_too_little_history) == ([], 0, 0)


def test_descriptors_with_no_merchant_left_are_not_a_merchant() -> None:
    kw = {"description": "CB 12/03"}
    report = find_amount_alerts([*shop(*USUAL, **kw), line("-900.00", day=40, **kw)])
    assert not report.alerts and report.n_too_little_history == 7


def test_merchant_case_does_not_split_the_history() -> None:
    txs = [*shop(*USUAL[:3], merchant="Franprix"), *shop(*USUAL[3:], merchant="FRANPRIX")]
    assert len(find_amount_alerts([*txs, line("-900.00", day=40)]).alerts) == 1


def test_a_glued_name_or_a_store_number_does_not_split_the_history() -> None:
    names = ("CB SNCF CONNECT PARIS", "PAYPAL *SNCFCONNECT", "CB SNCF-CONNECT 0137 LYON")
    lines = [line(a, names[i % 3], day=i) for i, a in enumerate((*USUAL, "-124.24"))]
    (alert,) = find_amount_alerts(lines).alerts
    assert alert.n_others == 6


def test_min_history_of_zero_is_refused() -> None:
    with pytest.raises(ValueError, match="min_history"):
        find_amount_alerts([], min_history=0)


def test_cli_lists_the_labelled_spikes_of_the_sample(capsys) -> None:
    main(["anomalies", str(SAMPLE)])
    out = capsys.readouterr().out.splitlines()
    assert out[0].endswith("5 unusual amounts")
    assert [row.split()[1] for row in out[1:5]] == ["-326.61", "-124.24", "-199.50", "-183.05"]


def test_eval_scores_a_line_against_the_others_only() -> None:
    groups = [np.array([10.0, 20.0, 10.0, 10.0, 10.0, 10.0])]
    assert ev.scores(groups, ev.usual_high_ratio).tolist() == [0.5, 2.0, 0.5, 0.5, 0.5, 0.5]
    assert ev.scores(groups, ev.usual_high_ratio, times=10).tolist() == [5.0, 20.0, 5.0, 5.0, 5.0, 5.0]


def test_eval_halves_are_stable_and_disjoint() -> None:
    names = [f"Employee {i}" for i in range(200)]
    first = {n for n in names if ev.half(n) == 0}
    assert first == {n for n in names if ev.half(n) == 0} and 70 < len(first) < 130


def test_eval_refuses_a_changed_file(tmp_path: Path) -> None:
    changed = tmp_path / "pcards.db"
    changed.write_bytes(b"not the pinned file")
    with pytest.raises(ValueError, match="checksum"):
        ev.fetch(changed)
