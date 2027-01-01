"""Command line interface.

ledgerlens synth  -o data/samples/synthetic.csv --months 6 --seed 42
ledgerlens train                               # default model, public card data (1.2 MB download)
ledgerlens train  labelled.csv                 # or your own labels
ledgerlens run    statement.csv [more.ofx ...] [--model models/category.joblib] [-o categorised.csv]
ledgerlens anomalies statement.csv [more.ofx ...]   # unusual amounts, repeated charges
ledgerlens recurring statement.csv [more.ofx ...]   # regular payments and their next date
ledgerlens summary categorised.csv
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

from ledgerlens.anomaly.amounts import MIN_HISTORY, MIN_RATIO, find_amount_alerts
from ledgerlens.anomaly.duplicates import find_duplicate_charges
from ledgerlens.categorize.model import CategoryModel, train_and_evaluate, train_on_public_data
from ledgerlens.categorize.public_data import DEFAULT_DATA_DIR, PAST, fetch
from ledgerlens.ingest.csv import read_csv
from ledgerlens.ingest.qif import DATE_ORDERS
from ledgerlens.ingest.reader import FORMATS
from ledgerlens.pipeline import DEFAULT_MODEL_PATH, categorize, load, normalize
from ledgerlens.recurring.detect import find_recurring
from ledgerlens.schema import Category, Transaction
from ledgerlens.synth.generate import generate, write_csv

OUT_COLUMNS = [
    "id",
    "account",
    "booked_at",
    "amount",
    "currency",
    "raw_description",
    "merchant",
    "category",
    "category_confidence",
    "category_source",
    "category_suggestion",
]


def _write_transactions(txs: list[Transaction], path: str | Path) -> None:
    with Path(path).open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=OUT_COLUMNS)
        w.writeheader()
        for tx in txs:
            w.writerow(
                {
                    "id": tx.id,
                    "account": tx.account,
                    "booked_at": tx.booked_at.isoformat(),
                    "amount": f"{tx.amount:.2f}",
                    "currency": tx.currency,
                    "raw_description": tx.raw_description,
                    "merchant": tx.merchant or "",
                    "category": tx.category.value if tx.category else "",
                    "category_confidence": f"{tx.category_confidence:.3f}"
                    if tx.category_confidence is not None
                    else "",
                    "category_source": tx.category_source or "",
                    "category_suggestion": tx.category_suggestion.value if tx.category_suggestion else "",
                }
            )


def _labels_from_csv(path: Path) -> list[Category]:
    with path.open(newline="", encoding="utf-8-sig") as f:
        return [Category(row["true_category"]) for row in csv.DictReader(f)]


def cmd_synth(a: argparse.Namespace) -> None:
    rows = generate(months=a.months, seed=a.seed)
    out = write_csv(rows, a.out)
    anomalies = sum(1 for r in rows if r.anomaly)
    print(f"Wrote {out}: {len(rows)} transactions, {anomalies} labelled anomalies")


def cmd_train(a: argparse.Namespace) -> None:
    if a.labelled_csv is None:
        try:
            past = fetch(PAST, Path(a.data_dir))
        except (OSError, ValueError) as exc:  # offline, or a file that does not match its checksum
            sys.exit(f"ledgerlens: public training data unavailable: {exc}")
        print("Training on public card transactions, about a minute.", file=sys.stderr)
        model, report = train_on_public_data(past)
    else:
        src = Path(a.labelled_csv)
        txs = normalize(read_csv(src, fmt="generic"))
        labels = _labels_from_csv(src)
        if len(labels) != len(txs):
            sys.exit("labelled CSV must have one true_category per row")
        model, report = train_and_evaluate(txs, labels, seed=a.seed)
    out = model.save(a.out)
    report_path = out.with_suffix(".report.json")
    report_path.write_text(report.to_json() + "\n", encoding="utf-8")
    print(f"Model saved to {out} (report: {report_path})")
    print(
        f"Held-out accuracy {report.accuracy:.3f} · macro F1 {report.macro_f1:.3f}"
        f" · {report.n_test} test rows"
    )
    if report.precision_when_answered is not None:
        print(
            f"Unsure below {report.threshold:.2f}: answers {report.coverage:.1%} of these rows, "
            f"right {report.precision_when_answered:.1%} of the time"
        )
    worst = sorted(report.per_class.items(), key=lambda kv: kv[1]["f1-score"])[:3]
    print("Weakest classes: " + ", ".join(f"{k} (F1 {v['f1-score']:.2f})" for k, v in worst))


def _load_statements(a: argparse.Namespace) -> list[Transaction]:
    try:
        loaded = load(a.statements, fmt=a.format, dedupe=not a.no_dedupe, date_order=a.date_order)
    except ValueError as exc:  # a file the readers refuse: the message says why, a traceback would not
        sys.exit(f"ledgerlens: {exc}")
    if loaded.n_sources > 1:
        print(
            f"{loaded.n_sources} exports merged · {loaded.n_dropped} overlapping lines dropped",
            file=sys.stderr,
        )
    return normalize(loaded.transactions)


def cmd_run(a: argparse.Namespace) -> None:
    txs = _load_statements(a)
    model = CategoryModel.load(a.model) if Path(a.model).exists() else None
    if model is None:
        print(f"No model at {a.model}: rules only. Train one with `ledgerlens train`.", file=sys.stderr)
    categorize(txs, model, min_confidence=a.min_confidence)
    sources = Counter(tx.category_source or "none" for tx in txs)
    print(
        f"{len(txs)} transactions · labelled by rule: {sources['rule']}, by model: {sources['model']}, "
        f"unsure: {sources['unsure']}, unlabelled: {sources['none']}"
    )
    if a.out:
        _write_transactions(txs, a.out)
        print(f"Wrote {a.out}")
    else:
        for tx in txs[: a.head]:
            conf = f"{tx.category_confidence:.2f}" if tx.category_confidence is not None else "   -"
            label = f"{tx.category_suggestion}?" if tx.category_suggestion else str(tx.category or "-")
            print(f"{tx.booked_at}  {tx.amount:>9}  {label:<14} {conf}  {tx.merchant}")


def cmd_anomalies(a: argparse.Namespace) -> None:
    txs = _load_statements(a)
    report = find_amount_alerts(txs, min_ratio=a.min_ratio, min_history=a.min_history)
    print(
        f"{len(txs)} transactions · {report.n_checked} purchases checked, "
        f"{report.n_too_little_history} with too little history · {len(report.alerts)} unusual amounts"
    )
    for alert in report.alerts:
        tx = alert.transaction
        print(f"{tx.booked_at}  {tx.amount:>9}  {tx.merchant}: {alert.explain()}")

    duplicates = find_duplicate_charges(txs)
    print(f"{len(duplicates)} possible duplicate charges")
    for duplicate in duplicates:
        tx = duplicate.transactions[-1]
        print(f"{tx.booked_at}  {tx.amount:>9}  {tx.merchant}: {duplicate.explain()}")


def cmd_recurring(a: argparse.Namespace) -> None:
    txs = _load_statements(a)
    payments = find_recurring(txs)
    active = [r for r in payments if r.is_active]
    stopped = [r for r in payments if not r.is_active]
    monthly: dict[str, Decimal] = defaultdict(Decimal)
    for r in active:
        monthly[r.last.currency] += r.per_month
    total = "".join(f" · about {amount:.2f} {currency} a month" for currency, amount in monthly.items())
    print(f"{len(txs)} transactions · {len(active)} recurring payments{total}")
    for r in active:
        print(f"{r.next_expected}  {r.last.amount:>9}  {r.merchant}: {r.explain()}")
    print(f"{len(stopped)} no longer seen")
    for r in stopped:
        print(f"{r.next_expected}  {r.last.amount:>9}  {r.merchant}: {r.explain()}")


def cmd_summary(a: argparse.Namespace) -> None:
    totals: dict[str, Decimal] = defaultdict(Decimal)
    counts: Counter[str] = Counter()
    with Path(a.categorised_csv).open(newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            cat = row.get("category") or "uncategorised"
            totals[cat] += Decimal(row["amount"])
            counts[cat] += 1
    rows = sorted(totals.items(), key=lambda kv: kv[1])
    if a.json:
        print(json.dumps({k: {"total": str(v), "count": counts[k]} for k, v in rows}, indent=2))
        return
    width = max(len(k) for k, _ in rows)
    for k, v in rows:
        print(f"{k:<{width}}  {v:>10.2f}  ({counts[k]} tx)")


def _add_statement_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("statements", nargs="+", metavar="statement", help="one or more exports")
    p.add_argument("--format", default=None, help=f"{' | '.join(FORMATS)} (auto-detected by default)")
    p.add_argument("--date-order", choices=DATE_ORDERS, help="QIF only, when its dates fit both orders")
    p.add_argument(
        "--no-dedupe", action="store_true", help="concatenate several exports without merging overlap"
    )


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(
        prog="ledgerlens", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    s = p.add_subparsers(dest="cmd", required=True)

    sp = s.add_parser("synth", help="generate a labelled synthetic statement")
    sp.add_argument("-o", "--out", default="data/samples/synthetic.csv")
    sp.add_argument("--months", type=int, default=6)
    sp.add_argument("--seed", type=int, default=42)
    sp.set_defaults(f=cmd_synth)

    tp = s.add_parser("train", help="train the category model")
    tp.add_argument("labelled_csv", nargs="?", help="your own labels (default: public card transactions)")
    tp.add_argument("--data-dir", default=str(DEFAULT_DATA_DIR), help="where the public data is kept")
    tp.add_argument("-o", "--out", default=str(DEFAULT_MODEL_PATH))
    tp.add_argument("--seed", type=int, default=0)
    tp.set_defaults(f=cmd_train)

    rp = s.add_parser("run", help="ingest, normalise and categorise a bank export")
    _add_statement_args(rp)
    rp.add_argument("--model", default=str(DEFAULT_MODEL_PATH))
    rp.add_argument(
        "--min-confidence",
        type=float,
        default=None,
        help="below this the model says unsure (default: the threshold saved with it, 0 to always answer)",
    )
    rp.add_argument("--head", type=int, default=20)
    rp.add_argument("-o", "--out", default=None)
    rp.set_defaults(f=cmd_run)

    ap = s.add_parser("anomalies", help="amounts far above your usual, and charges that repeat")
    _add_statement_args(ap)
    ap.add_argument(
        "--min-ratio", type=float, default=MIN_RATIO, help="times the usual high (default: %(default)s)"
    )
    ap.add_argument(
        "--min-history",
        type=int,
        default=MIN_HISTORY,
        help="other purchases needed at the merchant (default: %(default)s)",
    )
    ap.set_defaults(f=cmd_anomalies)

    cp = s.add_parser("recurring", help="payments that come back every month or quarter, and the next date")
    _add_statement_args(cp)
    cp.set_defaults(f=cmd_recurring)

    mp = s.add_parser("summary", help="totals per category of a categorised CSV")
    mp.add_argument("categorised_csv")
    mp.add_argument("--json", action="store_true")
    mp.set_defaults(f=cmd_summary)

    a = p.parse_args(argv)
    a.f(a)


if __name__ == "__main__":
    main()
