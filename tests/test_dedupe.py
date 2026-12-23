from datetime import date
from decimal import Decimal
from pathlib import Path

from ledgerlens.cli import main
from ledgerlens.ingest import dedupe_exports, read_csv
from ledgerlens.pipeline import load
from ledgerlens.schema import Transaction
from ledgerlens.synth.generate import generate, write_csv


def _tx(day: int, amount: str, desc: str, account: str = "main") -> Transaction:
    booked = date(2026, 3, day)
    amt = Decimal(amount)
    return Transaction(
        id=Transaction.make_id(account, booked, amt, desc),
        account=account,
        booked_at=booked,
        amount=amt,
        raw_description=desc,
    )


def test_single_export_passes_through_unchanged() -> None:
    export = [_tx(3, "-2.10", "BAR"), _tx(1, "-50", "EDF"), _tx(3, "-2.10", "BAR")]
    res = dedupe_exports([export])
    assert res.n_dropped == 0
    assert [tx.booked_at.day for tx in res.transactions] == [1, 3, 3]


def test_overlap_between_exports_is_dropped_once() -> None:
    jan_to_mar = [_tx(1, "-50", "EDF"), _tx(5, "-12.40", "MONOPRIX"), _tx(9, "-9.99", "SPOTIFY")]
    feb_to_apr = [_tx(5, "-12.40", "MONOPRIX"), _tx(9, "-9.99", "SPOTIFY"), _tx(20, "-30", "SNCF")]
    res = dedupe_exports([jan_to_mar, feb_to_apr])
    assert res.n_dropped == 2
    assert [tx.raw_description for tx in res.transactions] == ["EDF", "MONOPRIX", "SPOTIFY", "SNCF"]
    assert {tx.raw_description for tx in res.dropped} == {"MONOPRIX", "SPOTIFY"}


def test_repeated_lines_inside_one_export_survive() -> None:
    """Two identical coffees on the same day are two purchases, not one duplicate."""
    export_a = [_tx(3, "-2.10", "BAR"), _tx(3, "-2.10", "BAR")]
    export_b = [_tx(3, "-2.10", "BAR")]
    res = dedupe_exports([export_a, export_b])
    assert len(res.transactions) == 2
    assert res.n_dropped == 1
    # Order of the files must not change the answer.
    assert len(dedupe_exports([export_b, export_a]).transactions) == 2


def test_multiplicity_is_the_max_across_exports_not_the_sum() -> None:
    a = [_tx(3, "-2.10", "BAR")] * 3
    b = [_tx(3, "-2.10", "BAR")] * 2
    c = [_tx(3, "-2.10", "BAR")] * 3
    res = dedupe_exports([a, b, c])
    assert len(res.transactions) == 3
    assert res.n_dropped == 5


def test_same_line_on_different_accounts_is_not_a_duplicate() -> None:
    res = dedupe_exports(
        [[_tx(3, "-2.10", "BAR", account="main")], [_tx(3, "-2.10", "BAR", account="joint")]]
    )
    assert len(res.transactions) == 2
    assert res.n_dropped == 0


def test_synthetic_duplicate_charges_are_kept(tmp_path: Path) -> None:
    """The generator's injected duplicate-charge anomalies are identical lines in one export.
    Merging that export with itself must keep every one of them."""
    rows = generate(months=6, seed=7)
    path = write_csv(rows, tmp_path / "s.csv")
    export = read_csv(path)
    assert any(r.anomaly == "duplicate" for r in rows)
    res = dedupe_exports([export, export])
    assert len(res.transactions) == len(rows)
    assert res.n_dropped == len(rows)


def test_load_merges_overlapping_files_and_cli_reports_it(tmp_path: Path, capsys) -> None:
    rows = generate(months=6, seed=11)
    cut = len(rows) * 2 // 3
    first = write_csv(rows[:cut], tmp_path / "first.csv")
    second = write_csv(rows[cut // 2 :], tmp_path / "second.csv")
    overlap = cut - cut // 2

    merged = load([first, second])
    assert merged.n_sources == 2
    assert merged.n_dropped == overlap
    assert len(merged.transactions) == len(rows)
    assert load([first, second], dedupe=False).n_dropped == 0
    assert len(load([first, second], dedupe=False).transactions) == len(rows) + overlap

    out = tmp_path / "c.csv"
    main(["run", str(first), str(second), "--model", str(tmp_path / "none.joblib"), "-o", str(out)])
    err = capsys.readouterr().err
    assert f"2 exports merged · {overlap} overlapping lines dropped" in err
    assert sum(1 for _ in out.open(encoding="utf-8")) == len(rows) + 1
