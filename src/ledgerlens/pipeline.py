"""The end-to-end pipeline: ingest → normalise → categorise.

Rules first, model second, and the source of every label is recorded on the transaction so
a reviewer can always tell a hard-coded decision from a learned one.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from ledgerlens.categorize.model import CategoryModel
from ledgerlens.categorize.rules import categorize_by_rule
from ledgerlens.ingest.dedupe import DedupeResult, dedupe_exports
from ledgerlens.ingest.reader import read_export
from ledgerlens.normalize.merchant import normalize_merchant
from ledgerlens.schema import Transaction

DEFAULT_MODEL_PATH = Path("models/category.joblib")


def normalize(txs: list[Transaction]) -> list[Transaction]:
    for tx in txs:
        tx.merchant = normalize_merchant(tx.raw_description)
    return txs


def categorize(
    txs: list[Transaction], model: CategoryModel | None = None, min_confidence: float = 0.0
) -> list[Transaction]:
    """Apply rules, then the model to what is left. Low-confidence model labels are kept but
    flagged by their confidence so the caller can route them to review."""
    pending: list[Transaction] = []
    for tx in txs:
        if tx.merchant is None:
            tx.merchant = normalize_merchant(tx.raw_description)
        rule = categorize_by_rule(tx.raw_description, tx.merchant)
        if rule is not None:
            tx.category, tx.category_confidence, tx.category_source = rule, 1.0, "rule"
        else:
            pending.append(tx)
    if pending and model is not None:
        for tx, (cat, conf) in zip(pending, model.predict(pending), strict=True):
            if conf >= min_confidence:
                tx.category, tx.category_confidence, tx.category_source = cat, conf, "model"
    return txs


def load(
    paths: Sequence[str | Path],
    fmt: str | None = None,
    dedupe: bool = True,
    date_order: str | None = None,
) -> DedupeResult:
    """Read one or more exports and merge them. With a single file nothing can be dropped, so
    the result is just that file; with `dedupe=False` the files are concatenated as-is."""
    exports = [read_export(p, fmt=fmt, date_order=date_order) for p in paths]
    if not dedupe:
        merged = [tx for export in exports for tx in export]
        return DedupeResult(transactions=merged, n_sources=len(exports))
    return dedupe_exports(exports)


def run(
    path: str | Path | Sequence[str | Path], model_path: str | Path | None = DEFAULT_MODEL_PATH
) -> list[Transaction]:
    paths = [path] if isinstance(path, (str, Path)) else list(path)
    txs = normalize(load(paths).transactions)
    model = None
    if model_path is not None and Path(model_path).exists():
        model = CategoryModel.load(model_path)
    return categorize(txs, model)
