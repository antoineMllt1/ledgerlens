"""Merchant-disjoint evaluation.

The stratified split in `model.py` tests the model on merchants it has already seen, which
is why its scorecard is near-perfect and near-meaningless. This module answers the question
that matters: *when a merchant the system has never seen shows up, what happens?*

Rows are grouped by their ground-truth merchant and the merchants (not the rows) are dealt
into folds. For each fold the model is trained on the other merchants only, then three
strategies are scored on the held-out merchants: rules alone, the model alone, and the
production hybrid (rule if one fires, model otherwise). "Unlabelled" counts as wrong for
accuracy, so a strategy cannot look good by abstaining.
"""

from __future__ import annotations

import json
import random
import statistics
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field

from sklearn.metrics import f1_score

from ledgerlens.categorize.model import CategoryModel
from ledgerlens.categorize.rules import categorize_by_rule
from ledgerlens.schema import Category, Transaction

UNLABELLED = "unlabelled"
STRATEGIES = ("rules", "model", "hybrid")


@dataclass
class StrategyScores:
    """Scores of one strategy, pooled over every fold."""

    n: int
    coverage: float
    """Share of rows that received a label at all."""
    accuracy: float
    """Correct / all rows. An unlabelled row is wrong."""
    accuracy_on_covered: float
    """Correct / labelled rows. Tells whether abstaining is the main failure mode."""
    macro_f1: float
    fold_accuracy: list[float]
    accuracy_std: float
    confusion: dict[str, dict[str, int]]
    """confusion[true][predicted], predicted may be "unlabelled"."""


@dataclass
class DisjointReport:
    n_rows: int
    n_merchants: int
    n_folds: int
    seed: int
    folds: list[list[str]]
    """Held-out merchants of each fold."""
    single_merchant_classes: list[str]
    """Classes backed by a single merchant: unlearnable by construction under this split."""
    strategies: dict[str, StrategyScores] = field(default_factory=dict)

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2)

    def to_markdown(self) -> str:
        lines = [
            "# Merchant-disjoint evaluation",
            "",
            f"{self.n_rows} rows · {self.n_merchants} merchants · {self.n_folds} folds · seed {self.seed}",
            "",
            "Each fold holds out whole merchants; the model never sees a held-out merchant's rows.",
            "`accuracy` counts an unlabelled row as wrong.",
            "",
            "| strategy | coverage | accuracy | acc. on covered | macro F1 | acc. per fold (std) |",
            "|---|---:|---:|---:|---:|---:|",
        ]
        for name in STRATEGIES:
            s = self.strategies[name]
            lines.append(
                f"| {name} | {s.coverage:.3f} | {s.accuracy:.3f} | {s.accuracy_on_covered:.3f} "
                f"| {s.macro_f1:.3f} | {s.accuracy_std:.3f} |"
            )
        if self.single_merchant_classes:
            lines += [
                "",
                "Classes with a single merchant in the data (held out entirely in one fold, so no "
                f"strategy can learn them there): {', '.join(self.single_merchant_classes)}.",
            ]
        for name in STRATEGIES:
            lines += ["", f"## Confusion matrix · {name}", ""]
            lines += _confusion_table(self.strategies[name].confusion)
        return "\n".join(lines) + "\n"


def _confusion_table(confusion: dict[str, dict[str, int]]) -> list[str]:
    trues = sorted(confusion)
    preds = sorted({p for row in confusion.values() for p in row} - {UNLABELLED})
    if any(UNLABELLED in row for row in confusion.values()):
        preds.append(UNLABELLED)
    out = ["| true \\ predicted | " + " | ".join(preds) + " |", "|---|" + "---:|" * len(preds)]
    for t in trues:
        out.append(f"| {t} | " + " | ".join(str(confusion[t].get(p, 0)) for p in preds) + " |")
    return out


def merchant_folds(merchants: list[str], n_folds: int = 5, seed: int = 0) -> list[list[int]]:
    """Deal unique merchants into `n_folds` groups and return the row indices of each group.

    Round-robin after a seeded shuffle: simple, deterministic, and every merchant lands in
    exactly one fold. Fold sizes in rows are uneven; that is the nature of real ledgers, where
    a handful of merchants carry most lines.
    """
    unique = sorted(set(merchants))
    if n_folds < 2 or n_folds > len(unique):
        raise ValueError(f"n_folds must be between 2 and the number of merchants ({len(unique)})")
    rng = random.Random(seed)
    rng.shuffle(unique)
    fold_of = {m: i % n_folds for i, m in enumerate(unique)}
    folds: list[list[int]] = [[] for _ in range(n_folds)]
    for i, m in enumerate(merchants):
        folds[fold_of[m]].append(i)
    return folds


def _predict(strategy: str, model: CategoryModel, txs: list[Transaction]) -> list[str]:
    rules = [categorize_by_rule(t.raw_description, t.merchant, t.is_transfer) for t in txs]
    if strategy == "rules":
        return [c.value if c else UNLABELLED for c in rules]
    model_pred = [c.value for c, _ in model.predict(txs)]
    if strategy == "model":
        return model_pred
    return [r.value if r else m for r, m in zip(rules, model_pred, strict=True)]


def evaluate_merchant_disjoint(
    txs: list[Transaction],
    labels: list[Category],
    merchants: list[str],
    n_folds: int = 5,
    seed: int = 0,
) -> DisjointReport:
    """Score rules, model and hybrid on merchants absent from training.

    `merchants` is the ground-truth merchant of each row (the generator's `true_merchant`),
    not the normaliser's output: grouping on the thing under test would leak its mistakes
    into the split.
    """
    if not len(txs) == len(labels) == len(merchants):
        raise ValueError("txs, labels and merchants must have the same length")
    y = [c.value for c in labels]
    folds = merchant_folds(merchants, n_folds=n_folds, seed=seed)

    merchants_per_class: dict[str, set[str]] = defaultdict(set)
    for m, c in zip(merchants, y, strict=True):
        merchants_per_class[c].add(m)
    single = sorted(c for c, ms in merchants_per_class.items() if len(ms) == 1)

    pooled_true: list[str] = []
    pooled_pred: dict[str, list[str]] = {s: [] for s in STRATEGIES}
    fold_acc: dict[str, list[float]] = {s: [] for s in STRATEGIES}
    held_out: list[list[str]] = []

    for test_idx in folds:
        test_set = set(test_idx)
        train_idx = [i for i in range(len(txs)) if i not in test_set]
        model = CategoryModel().fit([txs[i] for i in train_idx], [labels[i] for i in train_idx])
        test_txs = [txs[i] for i in test_idx]
        test_y = [y[i] for i in test_idx]
        pooled_true.extend(test_y)
        held_out.append(sorted({merchants[i] for i in test_idx}))
        for s in STRATEGIES:
            pred = _predict(s, model, test_txs)
            pooled_pred[s].extend(pred)
            fold_acc[s].append(sum(p == t for p, t in zip(pred, test_y, strict=True)) / len(test_y))

    classes = sorted(set(pooled_true))
    report = DisjointReport(
        n_rows=len(txs),
        n_merchants=len(set(merchants)),
        n_folds=n_folds,
        seed=seed,
        folds=held_out,
        single_merchant_classes=single,
    )
    for s in STRATEGIES:
        pred = pooled_pred[s]
        covered = [(p, t) for p, t in zip(pred, pooled_true, strict=True) if p != UNLABELLED]
        correct = sum(p == t for p, t in covered)
        confusion: dict[str, dict[str, int]] = defaultdict(Counter)
        for p, t in zip(pred, pooled_true, strict=True):
            confusion[t][p] += 1
        report.strategies[s] = StrategyScores(
            n=len(pred),
            coverage=round(len(covered) / len(pred), 4),
            accuracy=round(correct / len(pred), 4),
            accuracy_on_covered=round(correct / len(covered), 4) if covered else 0.0,
            macro_f1=round(
                float(f1_score(pooled_true, pred, labels=classes, average="macro", zero_division=0)), 4
            ),
            fold_accuracy=[round(a, 4) for a in fold_acc[s]],
            accuracy_std=round(statistics.pstdev(fold_acc[s]), 4),
            confusion={t: dict(sorted(c.items())) for t, c in sorted(confusion.items())},
        )
    return report
