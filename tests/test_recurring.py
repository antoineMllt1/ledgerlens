"""Recurring payments, and the evaluation behind the README figures."""

from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
import recurring_eval as ev

from ledgerlens.cli import main
from ledgerlens.recurring import PERIODS, find_recurring
from ledgerlens.schema import Transaction

SAMPLE = Path(__file__).parents[1] / "data" / "samples" / "synthetic.csv"
MONTHLY, QUARTERLY = PERIODS


def line(day: date, amount: str = "-13.49", description: str = "PRLV SEPA NETFLIX", **kw) -> Transaction:
    return Transaction(
        id=f"{description}|{amount}|{day}",
        booked_at=day,
        amount=Decimal(amount),
        raw_description=description,
        **kw,
    )


def monthly(n: int, amounts: tuple[str, ...] = ("-13.49",), **kw) -> list[Transaction]:
    """The 5th of each month, from January 2026."""
    return [line(date(2026, m, 5), amounts[(m - 1) % len(amounts)], **kw) for m in range(1, n + 1)]


@pytest.mark.parametrize(
    ("day", "after"),
    [
        (date(2026, 1, 31), date(2026, 2, 28)),
        (date(2028, 1, 31), date(2028, 2, 29)),
        (date(2026, 12, 5), date(2027, 1, 5)),
    ],
)
def test_a_month_is_a_calendar_month(day: date, after: date) -> None:
    assert MONTHLY.after(day) == after


def test_a_subscription_and_its_next_date() -> None:
    (found,) = find_recurring(monthly(3))
    assert found.is_active
    assert found.explain() == "monthly, 3 charges, same amount; next around 2026-04-05"


def test_order_of_the_lines_does_not_matter() -> None:
    assert find_recurring(monthly(5)[::-1]) == find_recurring(monthly(5))


def test_two_charges_are_not_a_rhythm() -> None:
    assert not find_recurring(monthly(2))


def test_a_varying_amount_needs_one_more_charge() -> None:
    bill = {"amounts": ("-45.10", "-61.00", "-58.20", "-49.90"), "description": "PRLV SEPA EDF"}
    assert not find_recurring(monthly(3, **bill))
    (found,) = find_recurring(monthly(4, **bill))
    assert found.explain() == "monthly, 4 charges, between 45.10 and 61.00; next around 2026-05-05"


@pytest.mark.parametrize(("shift", "kept"), [(4, True), (-4, True), (5, False), (-5, False)])
def test_the_date_may_move_by_four_days(shift: int, kept: bool) -> None:
    txs = monthly(2)
    txs.append(line(date(2026, 3, 5) + timedelta(shift)))
    assert bool(find_recurring(txs)) is kept


def test_quarterly() -> None:
    (found,) = find_recurring([line(date(2026, m, 10), "-38.00") for m in (1, 4, 7)])
    assert found.period == QUARTERLY
    assert found.next_expected == date(2026, 10, 10)
    assert found.per_month == Decimal("38.00") / 3


def test_a_price_change_stays_one_payment() -> None:
    txs = monthly(6)[:4] + [line(date(2026, m, 5), "-15.99") for m in (5, 6)]
    (found,) = find_recurring(txs)
    assert len(found.charges) == 6
    assert found.explain().startswith("monthly, 6 charges, between 13.49 and 15.99")


def test_a_subscription_among_other_purchases_at_the_merchant() -> None:
    orders = [
        line(date(2026, 1, 12), "-31.20"),
        line(date(2026, 1, 29), "-8.99"),
        line(date(2026, 3, 9), "-64.00"),
    ]
    (found,) = find_recurring(monthly(4, ("-6.99",)) + orders)
    assert found.same_amount
    assert found.last.amount == Decimal("-6.99")


def test_a_double_billing_does_not_break_the_rhythm() -> None:
    (found,) = find_recurring([*monthly(4), line(date(2026, 2, 5)), line(date(2026, 3, 6))])
    assert len(found.charges) == 4


def test_a_bill_written_in_two_ways_is_one_payment_under_its_usual_name() -> None:
    names = ("PRLV SEPA FREE MOBILE", "PAYPAL *FREEMOBILE")
    lines = [line(date(2026, m, 5), description=names[m % 3 == 0]) for m in range(1, 7)]
    (found,) = find_recurring(lines)
    assert (found.last.raw_description, found.merchant) == (names[1], "Free Mobile")
    assert len(found.charges) == 6


def test_two_loans_billed_the_same_day_are_two_payments() -> None:
    loans = [
        line(date(2026, m, 5), amount, f"PRLV SEPA PRET {number}")
        for m in range(1, 7)
        for number, amount in ((1234, "-500.00"), (5678, "-300.00"))
    ]
    assert {(r.merchant, r.last.amount) for r in find_recurring(loans)} == {
        ("Pret 1234", Decimal("-500.00")),
        ("Pret 5678", Decimal("-300.00")),
    }


def test_charges_before_a_skipped_month_are_not_a_second_payment_that_stopped() -> None:
    (found,) = find_recurring([line(date(2026, m, 5)) for m in (1, 2, 3, 6, 7, 8)])
    assert found.is_active and len(found.charges) == 3


@pytest.mark.parametrize(("today", "active"), [(date(2026, 5, 9), True), (date(2026, 5, 10), False)])
def test_a_payment_that_stops(today: date, active: bool) -> None:
    (found,) = find_recurring(monthly(4), as_of=today)
    assert found.is_active is active
    assert found.explain().endswith("expected around 2026-05-05, not seen") is not active


def test_what_comes_after_the_day_is_not_used() -> None:
    (found,) = find_recurring(monthly(6), as_of=date(2026, 4, 30))
    assert found.next_expected == date(2026, 5, 5)


@pytest.mark.parametrize(
    "other", [{"account": "joint"}, {"currency": "USD"}, {"description": "PRLV SEPA SPOTIFY"}]
)
def test_accounts_currencies_and_merchants_are_kept_apart(other: dict[str, str]) -> None:
    txs = monthly(3)
    assert not find_recurring([*txs[:2], line(date(2026, 3, 5), **other)])


def test_standing_orders_count_and_incoming_money_does_not() -> None:
    rent = {"amounts": ("-900.00",), "description": "VIR PERMANENT LOYER"}
    salary = {"amounts": ("2850.00",), "description": "VIR SEPA SALAIRE ACME"}
    (found,) = find_recurring(monthly(4, **rent) + monthly(4, **salary))
    assert found.last.amount == Decimal("-900.00")


def test_no_line_and_no_merchant() -> None:
    assert find_recurring([]) == []
    assert not find_recurring(monthly(4, description="CB 12/03"))


def test_cli_lists_what_is_due_then_what_stopped(tmp_path: Path, capsys) -> None:
    rows = [(tx.booked_at, tx.amount, tx.raw_description) for tx in monthly(6)]
    rows += [(date(2026, m, 2), "-30.00", "PRLV SEPA BASIC-FIT") for m in (1, 2, 3)]
    rows += [(date(2026, m, 1), "-30.00", "PRLV SEPA VEOLIA EAU") for m in (1, 4)]
    path = tmp_path / "s.csv"
    path.write_text("booked_at,amount,raw_description\n" + "".join(f"{d},{a},{t}\n" for d, a, t in rows))
    main(["recurring", str(path)])
    assert capsys.readouterr().out.splitlines() == [
        "11 transactions · 1 recurring payments · about 13.49 EUR a month",
        "2026-07-05     -13.49  Netflix: monthly, 6 charges, same amount; next around 2026-07-05",
        "1 no longer seen",
        "2026-04-02     -30.00  Basic-Fit: monthly, 3 charges, same amount; "
        "expected around 2026-04-02, not seen",
    ]


def test_cli_on_the_sample(capsys) -> None:
    main(["recurring", str(SAMPLE)])
    assert capsys.readouterr().out.startswith("692 transactions · 7 recurring payments · about 618.02 EUR")


def real(month: int, day: int, amount: str = "-25.00", merchant: str = "AT&T Data") -> Transaction:
    return line(date(2014, month, day), amount, merchant, account="Employee 1", merchant=merchant)


def test_eval_scores_each_month_and_the_first_time_apart() -> None:
    """Charged from January to July, then cancelled: right in March to June, wrong in July, silent after."""
    result = ev.score([real(m, 10) for m in range(1, 8)], ev.finder())
    assert result["predictions"] == 5
    assert result["payments"] == 1
    assert result["on_time"] == 0.8
    assert result["on_time_first_prediction"] == 1.0
    assert result["on_time_by_luck"] == 0.0


def test_eval_wants_the_same_amount_when_it_never_changed() -> None:
    txs = [real(m, 10) for m in (1, 2, 3)] + [real(4, 10, "-99.00")]
    assert ev.score(txs, ev.finder())["on_time"] == 0.0


def test_eval_sees_luck_at_a_busy_merchant() -> None:
    """Something is bought there every three days: any date would be right."""
    days = [date(2014, 1, 1) + timedelta(3 * i) for i in range(120)]
    txs = [real(d.month, d.day, f"-{10 + i}.00") for i, d in enumerate(days)]
    result = ev.score(txs, ev.three_months_in_a_row)
    assert result["on_time"] == result["on_time_by_luck"] == 1.0
    assert ev.score(txs, ev.finder())["predictions"] == 0


def test_eval_does_not_judge_what_the_file_cannot_show() -> None:
    """Predicted at the end of November for December 28: the file stops before that is settled."""
    txs = [real(m, 28) for m in range(9, 12)]
    assert ev.score(txs, ev.finder())["predictions"] == 0


def test_eval_day_periods_are_only_for_the_comparison() -> None:
    txs = [line(date(2026, 1, 5) + timedelta(7 * i)) for i in range(5)]
    assert not find_recurring(txs)
    (found,) = find_recurring(txs, periods=(ev.WEEKLY,))
    assert found.next_expected == date(2026, 2, 9)
