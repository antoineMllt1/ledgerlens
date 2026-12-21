from pathlib import Path

from ledgerlens.cli import main


def test_cli_end_to_end(tmp_path: Path, capsys) -> None:
    data = tmp_path / "synthetic.csv"
    model = tmp_path / "models" / "category.joblib"
    out = tmp_path / "categorised.csv"

    main(["synth", "-o", str(data), "--months", "8", "--seed", "3"])
    main(["train", str(data), "-o", str(model), "--seed", "1"])
    assert model.exists() and model.with_suffix(".report.json").exists()

    main(["run", str(data), "--model", str(model), "-o", str(out)])
    assert out.exists()
    main(["summary", str(out), "--json"])
    text = capsys.readouterr().out
    assert "groceries" in text and "income" in text
