from pathlib import Path

import pytest

from ledgerlens.categorize.model import CategoryModel, train_and_evaluate
from ledgerlens.categorize.rules import categorize_by_rule
from ledgerlens.ingest.csv import read_csv
from ledgerlens.pipeline import categorize, normalize
from ledgerlens.schema import Category
from ledgerlens.synth.generate import generate, write_csv


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("VIR SEPA SALAIRE ACME SAS", Category.INCOME),
        ("VIR PERMANENT LIVRET A EPARGNE", Category.TRANSFERS),
        ("COMMISSION INTERVENTION", Category.FEES),
        ("PRLV SEPA FONCIA LOYER REF 123", Category.HOUSING),
        ("PRELEVEMENT EDF ECH 05/02/2026", Category.UTILITIES),
        ("CB UBER EATS 12/03 PARIS", Category.RESTAURANTS),
        ("CB UBER 12/03 PARIS", Category.TRANSPORT),
        ("CB TOTALENERGIES 12/03 LYON", Category.FUEL),
        ("CB SAS LUMIVERT 12/03 PARIS", None),
    ],
)
def test_rules(raw: str, expected: Category | None) -> None:
    assert categorize_by_rule(raw) == expected


@pytest.fixture(scope="module")
def labelled(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, list[Category]]:
    rows = generate(months=12, seed=7)
    p = write_csv(rows, tmp_path_factory.mktemp("data") / "synthetic.csv")
    return p, [r.true_category for r in rows]


def test_synthetic_generator_is_deterministic() -> None:
    a = [r.as_record() for r in generate(months=3, seed=1)]
    b = [r.as_record() for r in generate(months=3, seed=1)]
    assert a == b
    assert any(r.anomaly for r in generate(months=3, seed=1))


def test_model_trains_and_beats_threshold(labelled: tuple[Path, list[Category]], tmp_path: Path) -> None:
    path, labels = labelled
    txs = normalize(read_csv(path, fmt="generic"))
    model, report = train_and_evaluate(txs, labels, seed=1)
    # Synthetic data is easy by construction; this guards against regressions, not real-world quality.
    assert report.accuracy > 0.9
    assert report.macro_f1 > 0.85
    assert set(report.per_class) <= {c.value for c in Category}

    saved = model.save(tmp_path / "m.joblib")
    reloaded = CategoryModel.load(saved)
    assert [c for c, _ in reloaded.predict(txs[:5])] == [c for c, _ in model.predict(txs[:5])]


def test_pipeline_records_label_source(labelled: tuple[Path, list[Category]]) -> None:
    path, labels = labelled
    txs = normalize(read_csv(path, fmt="generic"))
    model, _ = train_and_evaluate(txs, labels, seed=1)
    categorize(txs, model)
    sources = {tx.category_source for tx in txs}
    assert sources <= {"rule", "model"}
    assert all(tx.category is not None for tx in txs)
    for tx in txs:
        if tx.category_source == "rule":
            assert tx.category_confidence == 1.0
        else:
            assert 0.0 <= (tx.category_confidence or 0) <= 1.0


def test_min_confidence_leaves_low_confidence_unlabelled(labelled: tuple[Path, list[Category]]) -> None:
    path, labels = labelled
    txs = normalize(read_csv(path, fmt="generic"))
    model, _ = train_and_evaluate(txs, labels, seed=1)
    categorize(txs, model, min_confidence=1.01)  # impossible threshold: model labels nothing
    assert all(tx.category_source != "model" for tx in txs)
