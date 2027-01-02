"""Score the recurring-payment detector on what was really charged next, then on the synthetic labels.

    python evals/recurring_eval.py                    # same 32 MB download as anomaly_eval.py
    python evals/recurring_eval.py --synthetic-only   # offline, what CI runs

Real data: the purchasing-card lines of `anomaly_eval.py`, split between the same two halves of cardholders.
Nobody labelled the recurring payments there, but time does it: the detector sees the lines up to the end of a
month, announces a date for each payment, and the lines that follow say whether the charge came. *On time*
means the same merchant charged the same person within the tolerance of the period, and the same amount when
every charge so far had the same one.

Two things keep the figure honest. A busy merchant would be "on time" for any date, so the same predictions
are scored again half a period later: that is what luck gives. And a payment that lasts all year is predicted
many times, so the first prediction of each payment is also scored alone.

A miss is not always an error of the detector: subscriptions get cancelled and cards change hands.
The periods, the tolerance and the numbers of charges were chosen on the first half.
Writes `evals/results/recurring_eval.{json,md}`.
"""

from __future__ import annotations

import argparse
import json
from calendar import monthrange
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from functools import partial
from pathlib import Path

from anomaly_eval import DATA, RESULTS, SYNTHETIC_SEEDS, fetch
from duplicate_eval import load_lines

from ledgerlens.normalize.merchant import merchant_key
from ledgerlens.recurring.detect import PERIODS, Period, RecurringPayment, find_recurring
from ledgerlens.schema import Category, Transaction
from ledgerlens.synth.generate import RECURRING, generate

CUTOFFS = tuple(date(2014, m, monthrange(2014, m)[1]) for m in range(3, 12))
LAST_JUDGED = date(2014, 12, 24)
"""The file stops at what was posted by December 31, so the purchases of the last days are missing."""
MONTHLY, QUARTERLY = PERIODS


@dataclass(frozen=True)
class DayPeriod(Period):
    """Periods counted in days. Only tried here, the library has none."""

    days: int = 0

    def after(self, day: date) -> date:
        return day + timedelta(self.days)


WEEKLY = DayPeriod("weekly", tolerance=1, months=0, days=7)
TWO_WEEKS = DayPeriod("every two weeks", tolerance=2, months=0, days=14)

Lines = Sequence[Transaction]
Finder = Callable[[Lines, date], list[RecurringPayment]]


def three_months_in_a_row(txs: Lines, as_of: date) -> list[RecurringPayment]:
    """The simple way: a merchant charged in each of the last three months will charge again a month after the
    last time. `as_of` must be the end of a month."""
    groups: dict[tuple[str, str], list[Transaction]] = defaultdict(list)
    this_month = as_of.year * 12 + as_of.month
    for tx in txs:
        if tx.is_debit and tx.booked_at <= as_of:
            groups[(tx.account, merchant_key(tx.merchant))].append(tx)
    found = []
    for group in groups.values():
        recent = [
            tx for tx in group if this_month - (tx.booked_at.year * 12 + tx.booked_at.month) in (0, 1, 2)
        ]
        if len({tx.booked_at.month for tx in recent}) == 3:
            recent.sort(key=lambda t: t.booked_at)
            found.append(RecurringPayment(recent[-1].merchant, MONTHLY, tuple(recent), as_of))
    return found


def score(txs: Lines, find: Finder, same_amount: bool | None = None) -> dict:
    """Predictions at the end of each month, against the lines that follow.

    `same_amount` keeps only the payments with one amount (True) or several (False).
    """
    charges: dict[tuple[str, str], list[Transaction]] = defaultdict(list)
    for tx in txs:
        if tx.is_debit:
            charges[(tx.account, merchant_key(tx.merchant))].append(tx)
    n = on_time = by_luck = first = 0
    seen: set[tuple] = set()
    for cutoff in CUTOFFS:
        for r in find(txs, cutoff):
            tolerance = timedelta(r.period.tolerance)
            if not r.is_active or r.next_expected + tolerance > LAST_JUDGED:
                continue
            if same_amount is not None and r.same_amount is not same_amount:
                continue
            merchant = (r.last.account, merchant_key(r.merchant))
            later = [
                tx.booked_at
                for tx in charges[merchant]
                if tx.booked_at > cutoff and (not r.same_amount or tx.amount == r.last.amount)
            ]
            due = r.next_expected
            wrong_date = due + (r.period.after(due) - due) / 2
            hit = any(abs(day - due) <= tolerance for day in later)
            n += 1
            on_time += hit
            by_luck += any(abs(day - wrong_date) <= tolerance for day in later)
            payment = (*merchant, r.period.name, r.last.amount if r.same_amount else None)
            if payment not in seen:
                seen.add(payment)
                first += hit
    return {
        "predictions": n,
        "payments": len(seen),
        "on_time": round(on_time / n, 4) if n else None,
        "on_time_first_prediction": round(first / len(seen), 4) if seen else None,
        "on_time_by_luck": round(by_luck / n, 4) if n else None,
    }


def finder(**kw: object) -> Finder:
    return lambda txs, as_of: find_recurring(txs, as_of, **kw)


OURS = "**what ships: monthly and quarterly**"
SHIPPED = {
    OURS: partial(score, find=finder()),
    "monthly, same amount": partial(score, find=finder(periods=(MONTHLY,)), same_amount=True),
    "monthly, amount varies": partial(score, find=finder(periods=(MONTHLY,)), same_amount=False),
    "quarterly": partial(score, find=finder(periods=(QUARTERLY,))),
}
NOT_SHIPPED = {
    "merchant charged three months in a row": partial(score, find=three_months_in_a_row),
    "monthly, amount varies, 3 charges are enough": partial(
        score, find=finder(periods=(MONTHLY,), min_varying=3), same_amount=False
    ),
    "every two weeks": partial(score, find=finder(periods=(TWO_WEEKS,))),
    "weekly": partial(score, find=finder(periods=(WEEKLY,))),
}


def score_all(txs: Lines) -> dict:
    return {name: run(txs) for name, run in {**SHIPPED, **NOT_SHIPPED}.items()}


def synthetic_eval(seeds: Sequence[int]) -> dict:
    """Merchants the generator charges once a month, and whether they are listed at the end of the year."""
    expected = found = others = 0
    for seed in seeds:
        rows = generate(months=12, seed=seed)
        txs = [
            Transaction(id=str(i), booked_at=r.booked_at, amount=r.amount, raw_description=r.raw_description)
            for i, r in enumerate(rows)
        ]
        listed = {rows[int(r.last.id)].true_merchant for r in find_recurring(txs) if r.is_active}
        monthly = {r.true_merchant for r in rows if r.true_category in RECURRING | {Category.TRANSFERS}}
        expected += len(monthly)
        found += len(monthly & listed)
        others += len(listed - monthly)
    return {"years": len(seeds), "recurring": expected, "found": found, "listed_but_not_recurring": others}


def _table(choice: dict, test: dict, names: Sequence[str]) -> list[str]:
    lines = [
        "| payments | predictions | on time | first prediction only | half a period off "
        "| on time, half used to choose |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for name in names:
        t, c = test[name], choice[name]
        shares = [t["on_time"], t["on_time_first_prediction"], t["on_time_by_luck"], c["on_time"]]
        cells = " | ".join("-" if s is None else f"{s:.1%}" for s in shares)
        lines.append(f"| {name} ({t['payments']:,}) | {t['predictions']:,} | {cells} |")
    return lines


def to_markdown(report: dict) -> str:
    choice, test, synth = report["choice"], report["test"], report["synthetic"]
    lines = [
        "# Recurring payments",
        "",
        "Generated by `evals/recurring_eval.py`. Do not edit by hand.",
        "",
        "## Real card purchases, 2014",
        "",
        f"{report['cardholders']:,} cardholders not used for any choice. At the end of each month from March "
        "to November, the detector sees the lines so far and announces the next date of each payment. "
        f"On time: the charge came within {MONTHLY.tolerance} days of it "
        f"({QUARTERLY.tolerance} for a quarterly one), with the same amount if it had never changed.",
        "",
        "Half a period off: the same predictions moved to a date where nothing is due, which is what luck "
        "gives. In brackets, the number of distinct payments.",
        "",
        *_table(choice, test, list(SHIPPED)),
        "",
        "A miss can be a cancelled subscription or a card that changed hands: the file does not say.",
        "",
        "## Tried and left out",
        "",
        *_table(choice, test, list(NOT_SHIPPED)),
        "",
        "## Synthetic labels",
        "",
        f"{synth['years']} generated years, {synth['recurring']} payments made once a month: "
        f"{synth['found']} listed at the end of the year. Listed without being recurring: "
        f"{synth['listed_but_not_recurring']}. The "
        "generator draws the day of a bill between the 3rd and the 9th, so two bills in a row can be up to 6 "
        "days off a month. The detector allows 4.",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--data", default=str(DATA))
    p.add_argument("--synthetic-only", action="store_true", help="no download, nothing written")
    p.add_argument("--choice-only", action="store_true", help="first half only, nothing written")
    p.add_argument("--out-dir", default=str(RESULTS))
    a = p.parse_args(argv)

    synthetic = synthetic_eval(SYNTHETIC_SEEDS)
    print("synthetic:", json.dumps(synthetic))
    if a.synthetic_only:
        return
    path = fetch(Path(a.data))
    choice = score_all(load_lines(path, 0))
    if a.choice_only:
        print(json.dumps(choice, indent=2))
        return
    lines = load_lines(path, 1)
    report = {
        "cardholders": len({tx.account for tx in lines if tx.is_debit}),
        "choice": choice,
        "test": score_all(lines),
        "synthetic": synthetic,
    }
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "recurring_eval.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    (out / "recurring_eval.md").write_text(to_markdown(report), encoding="utf-8")
    print(to_markdown(report))


if __name__ == "__main__":
    main()
