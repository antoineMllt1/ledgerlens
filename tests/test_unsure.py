"""The default model says "unsure" instead of guessing. Trained here on invented rows, without the network."""

import csv
import gzip
import hashlib
import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import joblib
import pytest

from ledgerlens.categorize import public_data as data
from ledgerlens.categorize.model import CategoryModel, EvalReport, pick_threshold, train_on_public_data
from ledgerlens.cli import main
from ledgerlens.pipeline import categorize
from ledgerlens.schema import Category, Transaction

NAMES = (
    "ALDER",
    "BIRCH",
    "CEDAR",
    "DELTA",
    "ELM",
    "FIR",
    "GROVE",
    "HAZEL",
    "IVY",
    "JADE",
    "KOALA",
    "LUNA",
    "MAPLE",
    "NOVA",
    "OAK",
    "PINE",
)


def past_rows() -> list[data.Row]:
    kinds = (("DINER GRILL", "eating places restaurants"), ("DENTAL CLINIC", "dentists orthodontists"))
    rows = [
        data.Row(f"{n} {what} {i}", net, f"{n} {what}") for i, n in enumerate(NAMES) for what, net in kinds
    ]
    return [*rows, data.Row("COSTCO WHSE", "wholesale clubs", "COSTCO")]


def tx(description: str, amount: str = "-12.40") -> Transaction:
    return Transaction(
        id=description, booked_at=date(2026, 12, 1), amount=Decimal(amount), raw_description=description
    )


@pytest.fixture(scope="module")
def trained() -> tuple[CategoryModel, EvalReport]:
    return train_on_public_data(past_rows(), n_folds=4)


def test_threshold_is_the_lowest_that_keeps_the_target_precision() -> None:
    confidence = [0.5, 0.9, 0.7, 0.8, 0.6]
    correct = [False, True, False, True, True]  # precision going down: 1, 1, 2/3, 3/4, 3/5
    assert pick_threshold(confidence, correct, target=0.75) == 0.6
    assert pick_threshold(confidence, correct, target=0.9) == 0.8
    assert pick_threshold(confidence, correct, target=0.5) == 0.5


def test_threshold_never_splits_a_tie() -> None:
    # Cutting between the two 0.8 would claim 100 %, but both are answered at 0.8.
    assert pick_threshold([0.9, 0.8, 0.8], [True, True, False], target=0.9) == 0.9


def test_threshold_out_of_reach_is_an_error() -> None:
    with pytest.raises(ValueError, match="no threshold"):
        pick_threshold([0.9, 0.8], [False, True], target=0.9)


def test_public_training_reports_what_it_was_scored_on(trained: tuple[CategoryModel, EvalReport]) -> None:
    model, report = trained
    assert report.n_train == report.n_test == 2 * len(NAMES)  # the Costco row maps to no category
    assert "held-out merchants" in report.evaluated_on
    assert report.precision_when_answered is not None and report.precision_when_answered >= 0.9
    assert 0 < report.coverage <= 1
    assert model.threshold > 0


def test_amounts_do_not_move_a_model_trained_without_them(trained: tuple[CategoryModel, EvalReport]) -> None:
    model, _ = trained
    small, large = model.predict([tx("ZEBRA DINER GRILL", "-1"), tx("ZEBRA DINER GRILL", "-9000")])
    assert small == large


def test_below_the_threshold_the_guess_is_a_suggestion(trained: tuple[CategoryModel, EvalReport]) -> None:
    model, _ = trained
    guess, confidence = model.predict([tx("ZEBRA DINER GRILL")])[0]

    [line] = categorize([tx("ZEBRA DINER GRILL")], model, min_confidence=confidence + 0.001)
    assert (line.category, line.category_source) == (None, "unsure")
    assert (line.category_suggestion, line.category_confidence) == (guess, confidence)

    [line] = categorize([tx("ZEBRA DINER GRILL")], model, min_confidence=confidence)
    assert (line.category, line.category_source, line.category_suggestion) == (guess, "model", None)


def test_the_threshold_of_the_model_applies_by_default() -> None:
    model, _ = train_on_public_data(past_rows(), n_folds=4)
    model.threshold = 1.1
    [line, ruled] = categorize([tx("ZEBRA DINER GRILL"), tx("LIDL 1187")], model)
    assert (line.category, line.category_source) == (None, "unsure")
    assert (ruled.category, ruled.category_source) == (Category.GROCERIES, "rule")


@pytest.mark.parametrize(
    ("description", "amount"),
    [
        ("VIR SEPA DUPONT DINER GRILL", "-50"),
        ("CHÈQUE 0001234", "-50"),
        ("RETRAIT DAB PARIS 11", "-50"),
        ("ZEBRA DINER GRILL", "50"),  # money coming in is not a purchase
    ],
)
def test_a_purchase_model_has_no_opinion_on_the_rest(
    trained: tuple[CategoryModel, EvalReport], description: str, amount: str
) -> None:
    [line] = categorize([tx(description, amount)], trained[0], min_confidence=0.0)
    assert (line.category, line.category_source) == (None, "unsure")
    assert line.category_suggestion is None and line.category_confidence is None


def test_scope_looks_at_whole_words(trained: tuple[CategoryModel, EvalReport]) -> None:
    model, _ = trained
    assert model.in_scope(tx("VIRGIN STORE LYON"))
    assert CategoryModel().in_scope(tx("VIR SEPA DUPONT", "50"))  # a model trained on a full statement


def test_a_model_saved_before_thresholds_still_answers(tmp_path: Path) -> None:
    labels = [Category.SHOPPING, Category.SHOPPING, Category.HEALTH, Category.HEALTH]
    old = CategoryModel().fit([tx("AA SHOP"), tx("AA SHOP"), tx("BB GYM"), tx("BB GYM")], labels)
    for name in ("use_amounts", "purchases_only"):
        del old.__dict__[name]
    joblib.dump({"version": "0.1.0", "model": old}, tmp_path / "old.joblib")
    [line] = categorize([tx("AA SHOP")], CategoryModel.load(tmp_path / "old.joblib"))
    assert (line.category, line.category_source) == (Category.SHOPPING, "model")


def test_train_without_a_file_uses_the_public_data(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    text = "descriptor,category,merchant\n" + "".join(
        f"{r.descriptor},{r.network_category},{r.merchant}\n" for r in past_rows()
    )
    content = gzip.compress(text.encode())
    (tmp_path / data.PAST).write_bytes(content)
    monkeypatch.setitem(data.SHA256, data.PAST, hashlib.sha256(content).hexdigest())
    model, out = tmp_path / "m.joblib", tmp_path / "out.csv"

    main(["train", "--data-dir", str(tmp_path), "-o", str(model)])
    assert json.loads(model.with_suffix(".report.json").read_text())["threshold"] > 0
    assert "Unsure below" in capsys.readouterr().out

    statement = tmp_path / "statement.csv"
    statement.write_text("booked_at,raw_description,amount\n2026-12-01,ZEBRA DINER GRILL,-12.40\n")
    main(["run", str(statement), "--model", str(model), "--min-confidence", "1.1", "-o", str(out)])
    assert "unsure: 1" in capsys.readouterr().out
    with out.open(newline="") as f:
        [row] = csv.DictReader(f)
    assert (row["category"], row["category_source"]) == ("", "unsure")
    assert row["category_suggestion"] == "restaurants"


def test_train_offline_says_so(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def offline(*args: object, **kwargs: object) -> None:
        raise OSError("no route to host")

    monkeypatch.setattr(data.urllib.request, "urlopen", offline)
    with pytest.raises(SystemExit, match="public training data unavailable: no route to host"):
        main(["train", "--data-dir", str(tmp_path), "-o", str(tmp_path / "m.joblib")])
