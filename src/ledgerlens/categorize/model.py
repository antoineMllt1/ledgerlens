"""ML categoriser.

A linear model on character n-grams of the descriptor plus a few numeric features
(log amount, debit/credit, day of month). Character n-grams are the right unit for bank
strings: they survive truncation (`CARREFOUR MARKE`), glued tokens (`UBEREATS`) and the
random cities and dates around the merchant name.

The model is evaluated on a held-out split with the same code path as training, and the
report is saved next to the model so every version carries its own scorecard.

The default model is trained on real card purchases (`train_on_public_data`) and carries a confidence
threshold: below it the pipeline says "unsure" instead of guessing. The threshold is not hand-picked, it
is the lowest one that reaches `TARGET_PRECISION` on merchants the model has not seen.
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

import joblib
import numpy as np
from scipy.sparse import csr_matrix, hstack
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, classification_report, f1_score
from sklearn.model_selection import GroupKFold, train_test_split

from ledgerlens.categorize.public_data import Row, one_per_merchant, to_transactions
from ledgerlens.categorize.rules import categorize_by_rule, is_transfer
from ledgerlens.normalize.merchant import normalize_merchant, strip_accents
from ledgerlens.schema import Category, Transaction

MODEL_VERSION = "0.2.0"
TARGET_PRECISION = 0.90

# With transfers, what a model that has only seen card purchases knows nothing of.
_CHEQUE_OR_CASH = re.compile(r"^\W*(?:CHQ|CHEQUE|RETRAIT|DAB|GAB|ATM)\b")


@dataclass
class EvalReport:
    model_version: str
    n_train: int
    n_test: int
    accuracy: float
    macro_f1: float
    per_class: dict[str, dict[str, float]]
    evaluated_on: str = "stratified split of the same file, merchants already seen in training"
    threshold: float = 0.0
    coverage: float = 1.0
    """Share of the test rows with a confidence at or above the threshold."""
    precision_when_answered: float | None = None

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
    # Class attributes, so that a model pickled before they existed still loads and always answers.
    threshold: float = 0.0
    use_amounts: bool = True
    purchases_only: bool = False

    def __init__(self, use_amounts: bool = True, purchases_only: bool = False) -> None:
        self.use_amounts = use_amounts
        self.purchases_only = purchases_only
        self.vectorizer = TfidfVectorizer(
            analyzer="char_wb", ngram_range=(2, 5), min_df=2, sublinear_tf=True, lowercase=True
        )
        self.classifier = LogisticRegression(max_iter=2000, C=4.0, class_weight="balanced")
        self.classes_: list[str] = []

    def _features(self, txs: list[Transaction], fit: bool = False) -> csr_matrix:
        texts = [_text(t) for t in txs]
        x_text = self.vectorizer.fit_transform(texts) if fit else self.vectorizer.transform(texts)
        return hstack([x_text, _numeric(txs)]).tocsr() if self.use_amounts else x_text.tocsr()

    def in_scope(self, tx: Transaction) -> bool:
        """False for a line unlike anything in training, where even a high confidence means nothing."""
        if not self.purchases_only:
            return True
        transfer = is_transfer(tx.raw_description) if tx.is_transfer is None else tx.is_transfer
        cheque_or_cash = _CHEQUE_OR_CASH.match(strip_accents(tx.raw_description).upper())
        return tx.is_debit and not transfer and not cheque_or_cash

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


def _per_class(truth: Sequence[str], pred: Sequence[str]) -> dict[str, dict[str, float]]:
    report = classification_report(truth, pred, output_dict=True, zero_division=0)
    return {
        k: {m: round(float(v[m]), 4) for m in ("precision", "recall", "f1-score", "support")}
        for k, v in report.items()
        if isinstance(v, dict) and k not in ("macro avg", "weighted avg")
    }


def pick_threshold(confidence: Sequence[float], correct: Sequence[bool], target: float) -> float:
    """Lowest confidence such that the answers at or above it are right at least `target` of the time."""
    conf = np.asarray(confidence, dtype=float)
    order = np.argsort(-conf, kind="stable")
    conf = conf[order]
    precision = np.cumsum(np.asarray(correct, dtype=float)[order]) / np.arange(1, len(conf) + 1)
    # Rows with equal confidence are answered together, so only the last of a tie is a valid cut.
    last_of_tie = np.append(conf[1:] != conf[:-1], True)
    valid = np.flatnonzero(last_of_tie & (precision >= target))
    if len(valid) == 0:
        raise ValueError(f"no threshold reaches a precision of {target}")
    return float(conf[valid[-1]])


def train_on_public_data(
    past: Sequence[Row], target: float = TARGET_PRECISION, n_folds: int = 5
) -> tuple[CategoryModel, EvalReport]:
    """Train the default model on real card purchases and choose when it should decline to answer.

    Cross-validation holds out whole merchants, and only the lines the rules leave to the model count:
    those are the ones it will meet. Amounts are ignored because the data has none.
    """
    rows = [r for r in one_per_merchant(past) if r.truth is not None]
    labels = [r.truth for r in rows if r.truth is not None]
    y = [c.value for c in labels]
    txs = to_transactions(rows)

    def new_model() -> CategoryModel:
        return CategoryModel(use_amounts=False, purchases_only=True)

    guesses: list[tuple[str, float]] = [("", 0.0)] * len(rows)
    for train_idx, test_idx in GroupKFold(n_folds).split(y, groups=[r.merchant for r in rows]):
        fold = new_model().fit([txs[i] for i in train_idx], [labels[i] for i in train_idx])
        for i, (cat, conf) in zip(test_idx, fold.predict([txs[i] for i in test_idx]), strict=True):
            guesses[i] = (cat.value, conf)

    left = [i for i, tx in enumerate(txs) if categorize_by_rule(tx.raw_description, tx.merchant) is None]
    truth = [y[i] for i in left]
    pred = [guesses[i][0] for i in left]
    confidence = [guesses[i][1] for i in left]
    correct = [p == t for p, t in zip(pred, truth, strict=True)]

    model = new_model().fit(txs, labels)
    model.threshold = pick_threshold(confidence, correct, target)
    answered = [ok for ok, conf in zip(correct, confidence, strict=True) if conf >= model.threshold]
    return model, EvalReport(
        model_version=MODEL_VERSION,
        n_train=len(rows),
        n_test=len(left),
        accuracy=round(sum(correct) / len(correct), 4),
        macro_f1=round(float(f1_score(truth, pred, average="macro", zero_division=0)), 4),
        per_class=_per_class(truth, pred),
        evaluated_on=f"{n_folds}-fold cross-validation on held-out merchants, lines no rule labels",
        threshold=round(model.threshold, 4),
        coverage=round(len(answered) / len(correct), 4),
        precision_when_answered=round(sum(answered) / len(answered), 4),
    )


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
    eval_report = EvalReport(
        model_version=MODEL_VERSION,
        n_train=len(train_txs),
        n_test=len(test_txs),
        accuracy=round(float(accuracy_score(test_y, pred)), 4),
        macro_f1=round(float(f1_score(test_y, pred, average="macro", zero_division=0)), 4),
        per_class=_per_class(test_y, pred),
    )
    final = CategoryModel().fit(txs, labels)
    return final, eval_report
