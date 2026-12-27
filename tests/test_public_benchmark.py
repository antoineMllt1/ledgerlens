"""The benchmark needs the network; its scoring and its mapping do not."""

import gzip
import hashlib
from pathlib import Path

import public_benchmark as pb
import pytest

from ledgerlens.categorize import public_data as data
from ledgerlens.categorize.evaluate import UNLABELLED
from ledgerlens.schema import Category


def test_a_network_category_maps_to_one_category_only() -> None:
    names = [n for group in data.MAPPING.values() for n in group]
    assert len(names) == len(set(names)) == len(data.TO_CATEGORY)
    assert data.Row("COSTCO WHSE#1415", "wholesale clubs", "COSTCO WHSE").truth is None


def test_training_rows_are_deduplicated_per_merchant_and_category() -> None:
    rows = [
        data.Row("AMAZON MKTPL*A1", "book stores", "AMAZON MKTPL"),
        data.Row("AMAZON MKTPL*B2", "book stores", "AMAZON MKTPL"),
        data.Row("AMAZON MKTPL*C3", "department stores", "AMAZON MKTPL"),  # also shopping
        data.Row("HILTON", "lodging", "HILTON"),
        data.Row("HILTON BAR", "eating places restaurants", "HILTON"),
    ]
    kept = [r.descriptor for r in data.one_per_merchant(rows)]
    assert kept == ["AMAZON MKTPL*A1", "HILTON", "HILTON BAR"]


def test_score_counts_an_unlabelled_row_as_wrong() -> None:
    s = pb.score(["fuel", UNLABELLED, "health", "fuel"], ["fuel", "fuel", "fuel", "health"])
    assert (s["n"], s["coverage"], s["accuracy"]) == (4, 0.75, 0.25)
    assert s["precision_on_labelled"] == pytest.approx(1 / 3, abs=1e-4)
    with pytest.raises(ValueError, match="nothing to score"):
        pb.score([], [])


def test_best_constant_is_the_most_frequent_answer() -> None:
    assert pb.best_constant(["fuel", "health", "fuel", "travel"])["accuracy"] == 0.5


def test_hybrid_prefers_the_rule() -> None:
    assert pb.hybrid(["fuel", UNLABELLED], ["health", "travel"]) == ["fuel", "travel"]


def test_rows_become_transactions_without_inventing_an_amount_per_row() -> None:
    txs = data.to_transactions([data.Row("LIDL1187", "x", "LIDL"), data.Row("SHELL", "y", "SHELL")])
    assert len({t.amount for t in txs}) == 1
    assert pb.rule_labels(txs) == [Category.GROCERIES.value, Category.FUEL.value]


def test_fetch_refuses_a_file_that_changed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    content = gzip.compress(b"descriptor,category,merchant\nSHELL 12,fuel dispenser automated,SHELL\n")
    (tmp_path / "queries.csv.gz").write_bytes(content)
    with pytest.raises(ValueError, match="checksum"):
        data.fetch("queries.csv.gz", tmp_path)
    monkeypatch.setitem(data.SHA256, "queries.csv.gz", hashlib.sha256(content).hexdigest())
    assert data.fetch("queries.csv.gz", tmp_path)[0].truth is Category.FUEL
