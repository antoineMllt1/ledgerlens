"""Score the duplicate-charge detector on real refunds, then on the synthetic labels.

    python evals/duplicate_eval.py                    # same 32 MB download as anomaly_eval.py
    python evals/duplicate_eval.py --synthetic-only   # offline, what CI runs

Real data: the purchasing-card lines of `anomaly_eval.py`, split between the same two halves of cardholders.
Nobody labelled the duplicates there, but the file holds the credits. A repeat is called *refunded* when the
same person gets exactly that amount back from the same merchant within 60 days. That is evidence of an
unwanted charge, not proof (a cancelled hotel night looks the same), and an error nobody noticed or that was
settled another way does not count. So the refunded share is neither a precision nor a bound on one: it is
read against the same share for ordinary purchases.

The rule and its one-day gap were chosen on the first half. Writes `evals/results/duplicate_eval.{json,md}`.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
from collections import defaultdict
from collections.abc import Iterable, Sequence
from datetime import date, datetime
from decimal import Decimal
from itertools import pairwise
from pathlib import Path

from anomaly_eval import DATA, RESULTS, SYNTHETIC_SEEDS, fetch, half

from ledgerlens.anomaly.duplicates import MAX_GAP_DAYS, REFUND_DAYS, find_duplicate_charges, runs
from ledgerlens.normalize.merchant import merchant_key, normalize_merchant
from ledgerlens.schema import Transaction
from ledgerlens.synth.generate import generate

OURS = "**alerts: repeats that are not a habit**"
Charges = Sequence[Transaction]


def _day(text: str) -> date:
    return datetime.strptime(text.split()[0], "%m/%d/%Y").date()


def load_lines(path: Path, which: int, date_column: str = "TransactionDate") -> list[Transaction]:
    """One half of the cardholders, credits included. Each cardholder is an account."""
    if date_column not in ("TransactionDate", "PostedDate"):
        raise ValueError(date_column)
    with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as db:
        rows = db.execute(
            f"SELECT rowid, FullName, Vendor, Amount, {date_column} FROM pcards "
            "WHERE Amount != 0 ORDER BY rowid"
        ).fetchall()
    return [
        Transaction(
            id=str(rowid),
            account=name,
            booked_at=_day(day),
            amount=-Decimal(f"{amount:.2f}"),
            currency="USD",
            raw_description=vendor,
            merchant=normalize_merchant(vendor),
            is_transfer=False,
        )
        for rowid, name, vendor, amount, day in rows
        if half(name) == which
    ]


def _groups(txs: Iterable[Transaction]) -> dict[tuple, list[Transaction]]:
    groups: dict[tuple, list[Transaction]] = defaultdict(list)
    for tx in txs:
        groups[(tx.account, merchant_key(tx.merchant), abs(tx.amount))].append(tx)
    return groups


def refunded_ids(txs: Charges) -> set[str]:
    """Purchases paid back in full. Each credit pays back one purchase, the latest one before it, so that
    one refund is never counted for two lines."""
    credits = _groups(tx for tx in txs if tx.amount > 0)
    charges = _groups(tx for tx in txs if tx.amount < 0)
    refunded: set[str] = set()
    for key, group in credits.items():
        for credit in sorted(group, key=lambda t: t.booked_at):
            candidates = [
                tx
                for tx in charges.get(key, ())
                if tx.id not in refunded and 0 <= (credit.booked_at - tx.booked_at).days <= REFUND_DAYS
            ]
            if candidates:
                refunded.add(max(candidates, key=lambda t: t.booked_at).id)
    return refunded


def share_caught(txs: Charges) -> float:
    """Share of the purchases that would raise an alert if they were charged a second time the same day."""
    caught = total = 0
    for group in _groups(tx for tx in txs if tx.amount < 0).values():
        split = runs(group, MAX_GAP_DAYS)
        n_repeats = sum(len(run) > 1 for run in split)
        for run in split:
            total += len(run)
            if n_repeats - (len(run) > 1) == 0:  # no other repeat, so this one is not a habit
                caught += len(run)
    return round(caught / total, 4)


def score(txs: Charges) -> dict:
    refunded = refunded_ids(txs)
    charges = _groups(tx for tx in txs if tx.amount < 0).values()
    split = [run for group in charges for run in runs(group, MAX_GAP_DAYS)]
    repeats = [run for run in split if len(run) > 1]
    ours = [a.transactions for a in find_duplicate_charges(txs)]
    flagged = {tx.id for run in ours for tx in run}
    ordered = [sorted(group, key=lambda t: t.booked_at) for group in charges]
    far_apart = [
        pair
        for group in ordered
        for pair in pairwise(group)
        if (pair[1].booked_at - pair[0].booked_at).days > 7
    ]
    kinds: dict[str, list] = {
        "charged once": [run for run in split if len(run) == 1],
        "same amount again, more than a week later": far_apart,
        "same amount again, the same day or the next": repeats,
        "of which habits, left alone": [run for run in repeats if run[0].id not in flagged],
        OURS: ours,
    }
    table = {}
    for name, cases in kinds.items():
        n_refunded = sum(any(tx.id in refunded for tx in case) for case in cases)
        table[name] = {
            "cases": len(cases),
            "refunded": n_refunded,
            "share": round(n_refunded / len(cases), 4) if cases else None,
        }
    people = len({tx.account for tx in txs if tx.amount < 0})
    return {
        "cardholders": people,
        "purchases": sum(tx.amount < 0 for tx in txs),
        "alerts_per_cardholder_per_year": round(len(ours) / people, 2),
        "caught_if_charged_twice": share_caught(txs),
        "kinds": table,
    }


def synthetic_eval(seeds: Sequence[int]) -> dict:
    """Labelled duplicates over whole generated years. The generator copies the line as it is, same day and
    same descriptor, which is the easy case."""
    labelled = found = alerts = lines = 0
    for seed in seeds:
        rows = generate(months=12, seed=seed)
        txs = [
            Transaction(id=str(i), booked_at=r.booked_at, amount=r.amount, raw_description=r.raw_description)
            for i, r in enumerate(rows)
        ]
        repeats = [{int(tx.id) for tx in a.transactions} for a in find_duplicate_charges(txs)]
        truth = {i for i, r in enumerate(rows) if r.anomaly == "duplicate"}
        labelled += len(truth)
        found += len(truth & set().union(*repeats))
        alerts += len(repeats)
        lines += len(rows)
    return {
        "years": len(seeds),
        "lines": lines,
        "duplicates": labelled,
        "found": found,
        "alerts": alerts,
    }


def to_markdown(report: dict) -> str:
    choice, test, posted = report["choice"], report["test"], report["test_by_posting_date"]
    synth = report["synthetic"]
    lines = [
        "# Duplicate charges",
        "",
        "Generated by `evals/duplicate_eval.py`. Do not edit by hand.",
        "",
        "## Real card purchases, 2014",
        "",
        f"{test['cardholders']:,} cardholders not used for any choice, {test['purchases']:,} purchases. "
        f"Refunded: the exact amount came back from the same merchant within {REFUND_DAYS} days. There is no "
        "label for a duplicate, so this is evidence, not a precision.",
        "",
        "| same person, same merchant | cases | refunded | share | share on the half used to choose |",
        "|---|---:|---:|---:|---:|",
    ]
    for name, k in test["kinds"].items():
        lines.append(
            f"| {name} | {k['cases']:,} | {k['refunded']} | {k['share']:.1%} "
            f"| {choice['kinds'][name]['share']:.1%} |"
        )
    by_post = posted["kinds"][OURS]
    lines += [
        "",
        f"{test['alerts_per_cardholder_per_year']} alerts per cardholder over the year. If a purchase were "
        f"charged a second time the same day, {test['caught_if_charged_twice']:.1%} would raise an alert.",
        "",
        "With the posting date, the one many bank exports carry, instead of the purchase date: "
        f"{by_post['cases']} alerts, {by_post['refunded']} refunded ({by_post['share']:.1%}).",
        "",
        "## Synthetic labels",
        "",
        f"{synth['years']} generated years, {synth['lines']:,} lines, {synth['duplicates']} labelled "
        f"duplicates: {synth['found']} found, {synth['alerts']} alerts. The generator copies the line as it "
        "is, so this is a check of the code, not a measure of quality.",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--data", default=str(DATA))
    p.add_argument("--synthetic-only", action="store_true", help="no download, nothing written")
    p.add_argument("--out-dir", default=str(RESULTS))
    a = p.parse_args(argv)

    synthetic = synthetic_eval(SYNTHETIC_SEEDS)
    print("synthetic:", json.dumps(synthetic))
    if a.synthetic_only:
        return
    path = fetch(Path(a.data))
    report = {
        "choice": score(load_lines(path, 0)),
        "test": score(load_lines(path, 1)),
        "test_by_posting_date": score(load_lines(path, 1, "PostedDate")),
        "synthetic": synthetic,
    }
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "duplicate_eval.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    (out / "duplicate_eval.md").write_text(to_markdown(report), encoding="utf-8")
    print(to_markdown(report))


if __name__ == "__main__":
    main()
