"""Score the categoriser on real card transactions, from merchants nobody here wrote.

    python evals/public_benchmark.py

The data and the category mapping are described in `ledgerlens.categorize.public_data`. The default model
is trained here exactly as `ledgerlens train` does it, on descriptors from before 2025-09-04, and scored
on the 20,000 transactions drawn after that date. The threshold below which it says "unsure" is chosen on
the past data only, so its precision here is a test, not a fit. The files are downloaded to `data/raw/`
(ignored by git) and never committed. Writes `evals/results/public_benchmark.{json,md}`.

What this does not measure: French descriptors, amounts (the extract has none), and the categories a
purchase card never shows (income, transfers, housing, fees, subscriptions).
"""

from __future__ import annotations

import argparse
import csv
import json
import math
from collections import Counter
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path

from sklearn.metrics import f1_score

from ledgerlens.categorize.evaluate import UNLABELLED
from ledgerlens.categorize.model import CategoryModel, train_on_public_data
from ledgerlens.categorize.public_data import LATER, PAST, Row, fetch, to_transactions
from ledgerlens.categorize.rules import categorize_by_rule
from ledgerlens.ingest.csv import read_csv
from ledgerlens.pipeline import categorize, normalize
from ledgerlens.schema import Category, Transaction

ROOT = Path(__file__).parents[1]
RESULTS = Path(__file__).parent / "results"


def score(pred: Sequence[str], truth: Sequence[str]) -> dict[str, float | int]:
    """Accuracy counts an unlabelled row as wrong. `margin` is the 95 % normal half-width."""
    n = len(truth)
    if n == 0:
        raise ValueError("nothing to score")
    covered = sum(p != UNLABELLED for p in pred)
    correct = sum(p == t for p, t in zip(pred, truth, strict=True))
    accuracy = correct / n
    return {
        "n": n,
        "coverage": round(covered / n, 4),
        "accuracy": round(accuracy, 4),
        "margin": round(1.96 * math.sqrt(accuracy * (1 - accuracy) / n), 4),
        "precision_on_labelled": round(correct / covered, 4) if covered else 0.0,
        "macro_f1": round(
            float(f1_score(truth, pred, labels=sorted(set(truth)), average="macro", zero_division=0)), 4
        ),
    }


def best_constant(truth: Sequence[str]) -> dict[str, float | int]:
    label = Counter(truth).most_common(1)[0][0]
    return score([label] * len(truth), truth)


def rule_labels(txs: Sequence[Transaction]) -> list[str]:
    return [c.value if (c := categorize_by_rule(t.raw_description, t.merchant)) else UNLABELLED for t in txs]


def hybrid(rules: Sequence[str], model: Sequence[str]) -> list[str]:
    return [m if r == UNLABELLED else r for r, m in zip(rules, model, strict=True)]


def shipped_labels(
    rows: Sequence[Row], model: CategoryModel, min_confidence: float | None = None
) -> list[str]:
    """What `ledgerlens run` would write for these rows, "unsure" lines included as unlabelled."""
    txs = categorize(to_transactions(rows), model, min_confidence=min_confidence)
    return [t.category.value if t.category else UNLABELLED for t in txs]


def answers(rows: Sequence[Row], pred: Sequence[str]) -> dict[str, float | int | None]:
    """Share of rows the model answers, and how often it is right when the truth is known."""
    given = [(p, r.truth) for p, r in zip(pred, rows, strict=True) if p != UNLABELLED]
    known = [p == t.value for p, t in given if t is not None]
    return {
        "n": len(rows),
        "answered": round(len(given) / len(rows), 4),
        "precision": round(sum(known) / len(known), 4) if known else None,
    }


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--data-dir", default=str(ROOT / "data" / "raw" / "delaware"))
    p.add_argument("--out-dir", default=str(RESULTS))
    a = p.parse_args(argv)

    past = fetch(PAST, Path(a.data_dir))
    drawn = fetch(LATER, Path(a.data_dir))
    known = {r.merchant for r in past}
    test = [r for r in drawn if r.truth is not None]
    truth = [r.truth.value for r in test if r.truth is not None]
    txs = to_transactions(test)

    sample = ROOT / "data" / "samples" / "synthetic.csv"
    with sample.open(newline="", encoding="utf-8") as f:
        sample_labels = [Category(r["true_category"]) for r in csv.DictReader(f)]
    synthetic = CategoryModel().fit(normalize(read_csv(sample, fmt="generic")), sample_labels)
    real, scorecard = train_on_public_data(past)

    rules = rule_labels(txs)
    from_synthetic = [c.value for c, _ in synthetic.predict(txs)]
    from_real = [c.value for c, _ in real.predict(txs)]
    strategies = {
        "rules": rules,
        "model, synthetic training": from_synthetic,
        "hybrid, synthetic training": hybrid(rules, from_synthetic),
        "model, real training": from_real,
        "hybrid, real training, always answers": hybrid(rules, from_real),
        "default: hybrid, real training, may say unsure": shipped_labels(test, real),
    }
    unseen = [i for i, r in enumerate(test) if r.merchant not in known]
    groups = {"all transactions": list(range(len(test))), "merchants never seen before": unseen}
    # Baseline: the constant answer that would have done best on this very group.
    scores = {
        group: {"best constant answer": best_constant([truth[i] for i in idx])}
        | {name: score([pred[i] for i in idx], [truth[i] for i in idx]) for name, pred in strategies.items()}
        for group, idx in groups.items()
    }
    # The threshold only matters on the lines no rule labels. The last group has no right answer in our
    # categories, or two: there the model should mostly decline.
    fired_on_drawn = rule_labels(to_transactions(drawn))
    left = [r for r, label in zip(drawn, fired_on_drawn, strict=True) if label == UNLABELLED]
    left_groups = {
        "mapped category": [r for r in left if r.truth is not None],
        "mapped, merchant never seen": [r for r in left if r.truth is not None and r.merchant not in known],
        "no clear category": [r for r in left if r.truth is None],
    }
    cuts = {"always answer": 0.0, "default threshold": real.threshold, "stricter": 0.8}
    abstention = {
        name: {"threshold": round(cut, 4)}
        | {
            g: answers(rows, shipped_labels(rows, real, min_confidence=cut))
            for g, rows in left_groups.items()
        }
        for name, cut in cuts.items()
    }
    # The synthetic model has learned from amounts, so the constant used here could matter. Check it.
    by_amount = {
        amount: score([c.value for c, _ in synthetic.predict(to_transactions(test, Decimal(amount)))], truth)[
            "accuracy"
        ]
        for amount in ("-5", "-30", "-150")
    }

    # Rules claim confidence 1.0, so look at every row they label, mapped category or not.
    fired = Counter(
        (label, r.network_category, r.truth.value if r.truth else "not mapped")
        for r, label in zip(drawn, fired_on_drawn, strict=True)
        if label != UNLABELLED
    )
    misfires = [
        {"rule_says": label, "network_says": network, "maps_to": ours, "rows": n}
        for (label, network, ours), n in fired.most_common()
        if label != ours
    ]
    recall = {
        c: round(sum(p == c for p, t in zip(from_real, truth, strict=True) if t == c) / truth.count(c), 4)
        for c in sorted(set(truth))
    }

    report = {
        "test_rows": len(drawn),
        "test_rows_mapped": len(test),
        "test_rows_unseen_merchant": len(unseen),
        "train_descriptors": len(past),
        "train_rows": scorecard.n_train,
        "threshold": scorecard.threshold,
        "threshold_cross_validation": {
            "rows": scorecard.n_test,
            "answered": scorecard.coverage,
            "precision": scorecard.precision_when_answered,
        },
        "class_counts": dict(Counter(truth).most_common()),
        "scores": scores,
        "abstention": abstention,
        "synthetic_model_accuracy_by_constant_amount": by_amount,
        "real_model_recall_by_class": recall,
        "rule_rows_fired": sum(fired.values()),
        "rule_disagreements": misfires,
    }
    lines = [
        "# Public benchmark: real card transactions",
        "",
        f"{len(drawn):,} transactions drawn after 2025-09-04 · {len(test):,} with a mapped category · "
        f"{len(unseen):,} of them from a merchant absent from the past data. "
        f"Real training: {scorecard.n_train:,} rows, one per past merchant and category.",
        "",
        "`accuracy` counts an unlabelled row as wrong; ± is the 95 % margin.",
    ]
    for group, table in scores.items():
        lines += ["", f"## {group[0].upper()}{group[1:]} (n = {len(groups[group]):,})", ""]
        lines += [
            "| strategy | coverage | accuracy | precision when labelled | macro F1 |",
            "|---|---:|---:|---:|---:|",
        ]
        lines += [
            f"| {name} | {s['coverage']:.3f} | {s['accuracy']:.3f} ± {s['margin']:.3f} "
            f"| {s['precision_on_labelled']:.3f} | {s['macro_f1']:.3f} |"
            for name, s in table.items()
        ]
    lines += ["", "## What saying unsure buys, on the lines no rule labels", ""]
    lines += [
        f"The default threshold is {scorecard.threshold:.3f}, the lowest that is right 90 % of the time in "
        f"cross-validation on past merchants ({scorecard.coverage:.1%} of the lines answered there). "
        "Cells: share answered / precision of the answers.",
        "",
        "| | threshold | " + " | ".join(f"{g} (n = {len(rows):,})" for g, rows in left_groups.items()) + " |",
        "|---|---:|" + "---:|" * len(left_groups),
    ]
    for name, row in abstention.items():
        cells = [
            f"{row[g]['answered']:.3f} / " + (f"{p:.3f}" if (p := row[g]["precision"]) is not None else "n/a")
            for g in left_groups
        ]
        lines.append(f"| {name} | {row['threshold']:.3f} | " + " | ".join(cells) + " |")
    lines += ["", "## Recall per class, model with real training, always answering, all transactions", ""]
    lines += ["| category | rows | recall |", "|---|---:|---:|"]
    lines += [f"| {c} | {n} | {recall[c]:.3f} |" for c, n in Counter(truth).most_common()]
    lines += ["", "## Where a rule and the card network disagree", ""]
    lines += [
        f"Rules label {sum(fired.values()):,} of the {len(drawn):,} transactions. Ten largest disagreements:",
        "",
    ]
    lines += ["| rule says | network says | mapped to | rows |", "|---|---|---|---:|"]
    lines += [
        f"| {m['rule_says']} | {m['network_says']} | {m['maps_to']} | {m['rows']} |" for m in misfires[:10]
    ]
    lines += [
        "",
        "Accuracy of the synthetic model when the constant amount is "
        + ", ".join(f"{k}: {v:.3f}" for k, v in by_amount.items())
        + ".",
    ]

    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "public_benchmark.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    (out / "public_benchmark.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
