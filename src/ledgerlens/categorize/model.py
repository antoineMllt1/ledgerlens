"""ML categoriser.

A linear model on character n-grams of the descriptor plus a few numeric features
(log amount, debit/credit, day of month). Character n-grams are the right unit for bank
strings: they survive truncation (`CARREFOUR MARKE`), glued tokens (`UBEREATS`) and the
random cities and dates around the merchant name.

The model is evaluated on a held-out split with the same code path as training, and the
report is saved next to the model so every version carries its own scorecard.
"""

from __future__ import annotations

import json
import math
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path

import joblib
import numpy as np
from scipy.sparse import csr_matrix, hstack
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, classification_report, f1_score
from sklearn.model_selection import train_test_split

from ledgerlens.normalize.merchant import normalize_merchant
from ledgerlens.schema import Category, Transaction

MODEL_VERSION = "0.1.0"


@dataclass
class EvalReport:
    model_version: str
    n_train: int
    n_test: int
    accuracy: float
    macro_f1: float
    per_class: dict[str, dict[str, float]]

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2)


def _text(tx: Transaction) -> str:
    merchant = tx.merchant or normalize_merchant(tx.raw_description)
    return f"{tx.raw_description} || {merchant}"


def _numeric(txs: list[Transaction]) -> csr_matrix:
    rows = []
    for tx in txs:
        amount = float(abs(tx.amount))
        rows.append(
            [
                math.log1p(amount),
                1.0 if tx.amount < 0 else 0.0,
                1.0 if amount == round(amount) else 0.0,  # round amounts: transfers, rent
                tx.booked_at.day / 31.0,
            ]
        )
    return csr_matrix(np.array(rows, dtype=float))


class CategoryModel:
    def __init__(self) -> None:
        self.vectorizer = TfidfVectorizer(
            analyzer="char_wb", ngram_range=(2, 5), min_df=2, sublinear_tf=True, lowercase=True
        )
        self.classifier = LogisticRegression(max_iter=2000, C=4.0, class_weight="balanced")
        self.classes_: list[str] = []

    def _features(self, txs: list[Transaction], fit: bool = False) -> csr_matrix:
        texts = [_text(t) for t in txs]
        x_text = self.vectorizer.fit_transform(texts) if fit else self.vectorizer.transform(texts)
        return hstack([x_text, _numeric(txs)]).tocsr()

    def fit(self, txs: list[Transaction], labels: list[Category]) -> CategoryModel:
        x = self._features(txs, fit=True)
        self.classifier.fit(x, [c.value for c in labels])
        self.classes_ = list(self.classifier.classes_)
        return self

    def predict_proba(self, txs: list[Transaction]) -> np.ndarray:
        return self.classifier.predict_proba(self._features(txs))

    def predict(self, txs: list[Transaction]) -> list[tuple[Category, float]]:
        proba = self.predict_proba(txs)
        out = []
        for row in proba:
            i = int(row.argmax())
            out.append((Category(self.classes_[i]), float(row[i])))
        return out

    def save(self, path: str | Path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump({"version": MODEL_VERSION, "model": self}, path)
        return path

    @classmethod
    def load(cls, path: str | Path) -> CategoryModel:
        payload = joblib.load(path)
        return payload["model"]


def train_and_evaluate(
    txs: list[Transaction], labels: list[Category], test_size: float = 0.25, seed: int = 0
) -> tuple[CategoryModel, EvalReport]:
    """Hold out a stratified split, fit on the rest, report, then refit on everything."""
    y = [c.value for c in labels]
    idx = np.arange(len(txs))
    # Stratify when every class has at least two examples; otherwise a plain split.
    stratify = y if min(Counter(y).values()) >= 2 else None
    train_idx, test_idx = train_test_split(idx, test_size=test_size, random_state=seed, stratify=stratify)
    train_txs = [txs[i] for i in train_idx]
    test_txs = [txs[i] for i in test_idx]
    train_y = [labels[i] for i in train_idx]
    test_y = [labels[i].value for i in test_idx]

    model = CategoryModel().fit(train_txs, train_y)
    pred = [c.value for c, _ in model.predict(test_txs)]
    report = classification_report(test_y, pred, output_dict=True, zero_division=0)
    per_class = {
        k: {m: round(float(v[m]), 4) for m in ("precision", "recall", "f1-score", "support")}
        for k, v in report.items()
        if isinstance(v, dict) and k not in ("macro avg", "weighted avg")
    }
    eval_report = EvalReport(
        model_version=MODEL_VERSION,
        n_train=len(train_txs),
        n_test=len(test_txs),
        accuracy=round(float(accuracy_score(test_y, pred)), 4),
        macro_f1=round(float(f1_score(test_y, pred, average="macro", zero_division=0)), 4),
        per_class=per_class,
    )
    final = CategoryModel().fit(txs, labels)
    return final, eval_report
