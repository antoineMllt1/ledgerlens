"""Command line interface.

ledgerlens synth  -o data/samples/synthetic.csv --months 6 --seed 42
ledgerlens train  data/samples/synthetic.csv -o models/category.joblib
ledgerlens run    statement.csv [more.ofx ...] [--model models/category.joblib] [-o categorised.csv]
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

from ledgerlens.categorize.model import CategoryModel, train_and_evaluate
from ledgerlens.ingest.csv import read_csv
from ledgerlens.ingest.qif import DATE_ORDERS
from ledgerlens.ingest.reader import FORMATS
from ledgerlens.pipeline import DEFAULT_MODEL_PATH, categorize, load, normalize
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
    src = Path(a.labelled_csv)
    txs = normalize(read_csv(src, fmt="generic"))
    labels = _labels_from_csv(src)
    if len(labels) != len(txs):
        sys.exit("labelled CSV must have one true_category per row")
    model, report = train_and_evaluate(txs, labels, seed=a.seed)
    out = model.save(a.out)
    report_path = out.with_suffix(".report.json")
    report_path.write_text(report.to_json(), encoding="utf-8")
    print(f"Model saved to {out} (report: {report_path})")
    print(
        f"Held-out accuracy {report.accuracy:.3f} · macro F1 {report.macro_f1:.3f}"
        f" · {report.n_test} test rows"
    )
    worst = sorted(report.per_class.items(), key=lambda kv: kv[1]["f1-score"])[:3]
    print("Weakest classes: " + ", ".join(f"{k} (F1 {v['f1-score']:.2f})" for k, v in worst))


def cmd_run(a: argparse.Namespace) -> None:
    try:
        loaded = load(a.statements, fmt=a.format, dedupe=not a.no_dedupe, date_order=a.date_order)
    except ValueError as exc:  # a file the readers refuse: the message says why, a traceback would not
        sys.exit(f"ledgerlens: {exc}")
    if loaded.n_sources > 1:
        print(
            f"{loaded.n_sources} exports merged · {loaded.n_dropped} overlapping lines dropped",
            file=sys.stderr,
        )
    txs = normalize(loaded.transactions)
    model = CategoryModel.load(a.model) if Path(a.model).exists() else None
    if model is None:
        print(f"No model at {a.model}: rules only. Train one with `ledgerlens train`.", file=sys.stderr)
    categorize(txs, model, min_confidence=a.min_confidence)
    sources = Counter(tx.category_source or "none" for tx in txs)
    print(
        f"{len(txs)} transactions · labelled by rule: {sources['rule']}, by model: {sources['model']}, "
        f"unlabelled: {sources['none']}"
    )
    if a.out:
        _write_transactions(txs, a.out)
        print(f"Wrote {a.out}")
    else:
        for tx in txs[: a.head]:
            conf = f"{tx.category_confidence:.2f}" if tx.category_confidence is not None else "   -"
            print(f"{tx.booked_at}  {tx.amount:>9}  {str(tx.category or '-'):<14} {conf}  {tx.merchant}")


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

    tp = s.add_parser("train", help="train the category model on a labelled CSV")
    tp.add_argument("labelled_csv")
    tp.add_argument("-o", "--out", default=str(DEFAULT_MODEL_PATH))
    tp.add_argument("--seed", type=int, default=0)
    tp.set_defaults(f=cmd_train)

    rp = s.add_parser("run", help="ingest, normalise and categorise a bank export")
    rp.add_argument("statements", nargs="+", metavar="statement", help="one or more exports")
    rp.add_argument("--format", default=None, help=f"{' | '.join(FORMATS)} (auto-detected by default)")
    rp.add_argument("--date-order", choices=DATE_ORDERS, help="QIF only, when its dates fit both orders")
    rp.add_argument(
        "--no-dedupe", action="store_true", help="concatenate several exports without merging overlap"
    )
    rp.add_argument("--model", default=str(DEFAULT_MODEL_PATH))
    rp.add_argument("--min-confidence", type=float, default=0.0)
    rp.add_argument("--head", type=int, default=20)
    rp.add_argument("-o", "--out", default=None)
    rp.set_defaults(f=cmd_run)

    mp = s.add_parser("summary", help="totals per category of a categorised CSV")
    mp.add_argument("categorised_csv")
    mp.add_argument("--json", action="store_true")
    mp.set_defaults(f=cmd_summary)

    a = p.parse_args(argv)
    a.f(a)


if __name__ == "__main__":
    main()
