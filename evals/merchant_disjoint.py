"""Merchant-disjoint evaluation: rules vs model vs hybrid on merchants never seen in training.

    python evals/merchant_disjoint.py data/samples/synthetic.csv

Writes `evals/results/merchant_disjoint.json` and `.md`. Every number quoted in the README
about generalisation to unseen merchants comes from this script.
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

from ledgerlens.categorize.evaluate import STRATEGIES, evaluate_merchant_disjoint
from ledgerlens.ingest.csv import read_csv
from ledgerlens.pipeline import normalize
from ledgerlens.schema import Category

RESULTS = Path(__file__).parent / "results"


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("labelled_csv", help="CSV with true_merchant and true_category columns")
    p.add_argument("--folds", type=int, default=5)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--out-dir", default=str(RESULTS))
    a = p.parse_args(argv)

    src = Path(a.labelled_csv)
    txs = normalize(read_csv(src, fmt="generic"))
    with src.open(newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    labels = [Category(r["true_category"]) for r in rows]
    merchants = [r["true_merchant"] for r in rows]
    if len(labels) != len(txs):
        raise SystemExit("labelled CSV must have one true_category per row")

    report = evaluate_merchant_disjoint(txs, labels, merchants, n_folds=a.folds, seed=a.seed)

    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "merchant_disjoint.json").write_text(report.to_json(), encoding="utf-8")
    (out / "merchant_disjoint.md").write_text(report.to_markdown(), encoding="utf-8")

    print(f"{report.n_rows} rows · {report.n_merchants} merchants · {report.n_folds} merchant-disjoint folds")
    for s in STRATEGIES:
        r = report.strategies[s]
        print(
            f"{s:<7} coverage {r.coverage:.3f} · accuracy {r.accuracy:.3f} "
            f"(on covered {r.accuracy_on_covered:.3f}) · macro F1 {r.macro_f1:.3f} · std {r.accuracy_std:.3f}"
        )
    if report.single_merchant_classes:
        print(f"single-merchant classes (unlearnable here): {', '.join(report.single_merchant_classes)}")
    print(f"Wrote {out / 'merchant_disjoint.json'} and {out / 'merchant_disjoint.md'}")


if __name__ == "__main__":
    main()
