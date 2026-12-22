import csv
from pathlib import Path

import pytest

from ledgerlens.categorize.evaluate import (
    STRATEGIES,
    UNLABELLED,
    DisjointReport,
    evaluate_merchant_disjoint,
    merchant_folds,
)
from ledgerlens.ingest.csv import read_csv
from ledgerlens.pipeline import normalize
from ledgerlens.schema import Category
from ledgerlens.synth.generate import generate, write_csv


def test_merchant_folds_are_disjoint_and_deterministic() -> None:
    merchants = ["a", "b", "a", "c", "d", "b", "e", "a"]
    folds = merchant_folds(merchants, n_folds=3, seed=1)
    assert sorted(i for f in folds for i in f) == list(range(len(merchants)))
    seen: set[str] = set()
    for f in folds:
        names = {merchants[i] for i in f}
        assert not names & seen, "a merchant appears in two folds"
        seen |= names
    assert folds == merchant_folds(merchants, n_folds=3, seed=1)
    assert folds != merchant_folds(merchants, n_folds=3, seed=2)


def test_merchant_folds_rejects_bad_fold_count() -> None:
    with pytest.raises(ValueError):
        merchant_folds(["a", "b"], n_folds=3)
    with pytest.raises(ValueError):
        merchant_folds(["a", "b", "c"], n_folds=1)


@pytest.fixture(scope="module")
def report(tmp_path_factory: pytest.TempPathFactory) -> DisjointReport:
    rows = generate(months=6, seed=11)
    path = write_csv(rows, tmp_path_factory.mktemp("data") / "synthetic.csv")
    txs = normalize(read_csv(path, fmt="generic"))
    with Path(path).open(newline="", encoding="utf-8") as f:
        recs = list(csv.DictReader(f))
    labels = [Category(r["true_category"]) for r in recs]
    merchants = [r["true_merchant"] for r in recs]
    return evaluate_merchant_disjoint(txs, labels, merchants, n_folds=4, seed=3)


def test_report_shape(report: DisjointReport) -> None:
    assert set(report.strategies) == set(STRATEGIES)
    assert len(report.folds) == 4
    assert sum(len(f) for f in report.folds) == report.n_merchants
    for s in report.strategies.values():
        assert s.n == report.n_rows
        assert 0.0 <= s.accuracy <= s.coverage <= 1.0
        assert s.accuracy <= s.accuracy_on_covered <= 1.0
        assert len(s.fold_accuracy) == 4
        assert sum(sum(row.values()) for row in s.confusion.values()) == report.n_rows


def test_unlabelled_only_appears_for_rules(report: DisjointReport) -> None:
    def has_unlabelled(name: str) -> bool:
        return any(UNLABELLED in row for row in report.strategies[name].confusion.values())

    assert report.strategies["rules"].coverage < 1.0 and has_unlabelled("rules")
    assert report.strategies["model"].coverage == 1.0 and not has_unlabelled("model")
    assert report.strategies["hybrid"].coverage == 1.0 and not has_unlabelled("hybrid")


def test_single_merchant_classes_are_reported(report: DisjointReport) -> None:
    # Salary, savings transfer, bank fees and rent each come from exactly one merchant.
    assert {"income", "transfers", "housing"} <= set(report.single_merchant_classes)


def test_model_alone_does_not_generalise_to_unseen_merchants(report: DisjointReport) -> None:
    # The honest finding this eval exists to record: a char-n-gram model trained on descriptors
    # learns merchant names, not category semantics. If this ever passes 0.6 the model changed
    # in a way worth understanding before celebrating.
    assert report.strategies["model"].accuracy < 0.6


def test_markdown_and_json_render(report: DisjointReport) -> None:
    md = report.to_markdown()
    assert "| rules |" in md and "Confusion matrix · hybrid" in md
    assert "true \\ predicted" in md
    assert '"strategies"' in report.to_json()
