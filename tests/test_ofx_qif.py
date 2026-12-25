"""OFX and QIF readers. Fixtures are invented lines in the shapes seen in public samples."""

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from ledgerlens.categorize.rules import categorize_by_rule
from ledgerlens.cli import main
from ledgerlens.ingest.ofx import read_ofx
from ledgerlens.ingest.parsing import parse_amount
from ledgerlens.ingest.qif import read_qif
from ledgerlens.ingest.reader import read_export
from ledgerlens.normalize.merchant import normalize_merchant
from ledgerlens.pipeline import load
from ledgerlens.schema import Category

FIXTURES = Path(__file__).parent / "fixtures"


def _ofx(body: str) -> str:
    return f"<OFX><STMTRS><CURDEF>EUR<BANKACCTFROM><ACCTID>1</BANKACCTFROM>{body}</STMTRS></OFX>"


def _qif(*dates: str) -> str:
    return "!Type:Bank\n" + "".join(f"D{d}\nT-1.00\nPX\n^\n" for d in dates)


def test_ofx_sgml_with_unclosed_and_empty_tags() -> None:
    card, debit, transfer, check = read_export(FIXTURES / "bank_sgml.ofx")
    assert [t.amount for t in (card, debit, transfer, check)] == [
        Decimal("-23.41"),
        Decimal("-19.99"),
        Decimal("-250.00"),
        Decimal("-80.00"),
    ]
    # The merchant sits in MEMO when NAME only says how it was paid.
    assert normalize_merchant(card.raw_description) == "Carrefour Market"
    assert debit.raw_description == "PRLV SEPA FREE MOBILE"
    assert check.raw_description == "CHECK 0000123"


def test_ofx_transfer_keeps_its_own_account_day_and_ampersand() -> None:
    transfer = read_export(FIXTURES / "bank_sgml.ofx")[2]
    assert transfer.account == "00000000001"  # not the ACCTID of BANKACCTTO
    assert transfer.booked_at == date(2026, 11, 6)  # 23:59 EST is the 7th in UTC
    assert normalize_merchant(transfer.raw_description) == "Dupont&ltd"  # "&LT" is not "<"
    assert categorize_by_rule(transfer.raw_description) is Category.HOUSING  # from the memo


def test_ofx_xml_card_statement_and_currencies() -> None:
    hm, cafe, pub = read_export(FIXTURES / "card_xml.ofx")
    assert categorize_by_rule(hm.raw_description) is Category.SHOPPING
    assert (cafe.raw_description, cafe.currency) == ("Café Bleu", "EUR")  # already converted
    assert (pub.raw_description, pub.currency) == ("PUB <THE CROWN> LONDON", "GBP")
    assert {t.account for t in (hm, cafe, pub)} == {"card-1"}


def test_ofx_windows_1252_accents(tmp_path: Path) -> None:
    p = tmp_path / "a.ofx"
    line = "<STMTTRN><DTPOSTED>20260105<TRNAMT>-4.95<NAME>PÂTISSERIE ÉLODIE</STMTTRN>"
    p.write_bytes(("OFXHEADER:100\nENCODING:USASCII\n" + _ofx(line)).encode("cp1252"))
    assert read_export(p)[0].raw_description == "PÂTISSERIE ÉLODIE"


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (_ofx("<STMTTRN><DTPOSTED>20260105<FITID>7<NAME>X</STMTTRN>"), "7: no TRNAMT"),
        (_ofx("<STMTTRN><DTPOSTED>05/01/2026<TRNAMT>-1</STMTTRN>"), "cannot parse OFX date"),
        ("<OFX><STMTRS><STMTTRN><DTPOSTED>20260105<TRNAMT>-1<NAME>X", "truncated"),
        ("<OFX><SIGNONMSGSRSV1><SONRS></SONRS></SIGNONMSGSRSV1></OFX>", "no bank or card statement"),
        ("<OFX><INVSTMTRS></INVSTMTRS></OFX>", "investment"),
    ],
)
def test_ofx_refuses_what_it_cannot_read(text: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        list(read_ofx(text))


def test_ofx_quiet_month_is_an_empty_statement() -> None:
    assert list(read_ofx(_ofx("<BANKTRANLIST></BANKTRANLIST>"))) == []


def test_qif_splits_opening_balance_and_account() -> None:
    rent, shop, salary = read_export(FIXTURES / "quicken.qif")  # the opening balance is not a line
    assert [t.amount for t in (rent, shop, salary)] == [Decimal("-1100"), Decimal("-60"), Decimal("2150")]
    assert {t.account for t in (rent, shop, salary)} == {"Joint"}
    assert rent.booked_at == date(2026, 11, 3)  # settled by the 14 and the 28 further down
    assert normalize_merchant(rent.raw_description) == "Foncia"
    assert categorize_by_rule(salary.raw_description) is Category.INCOME


@pytest.mark.parametrize(
    ("dates", "expected"),
    [
        (["03/04/26", "25/04/26"], date(2026, 4, 3)),
        (["03/04/26", "04/25/26"], date(2026, 3, 4)),
        (["3/ 4'26", "4/25'26"], date(2026, 3, 4)),
        (["2026-04-03"], date(2026, 4, 3)),
        (["04/04/98"], date(1998, 4, 4)),
    ],
)
def test_qif_date_order_comes_from_the_whole_file(dates: list[str], expected: date) -> None:
    assert next(read_qif(_qif(*dates))).booked_at == expected


def test_qif_ambiguous_dates_are_refused_unless_told() -> None:
    text = _qif("03/04/26", "05/04/26")
    with pytest.raises(ValueError, match="--date-order"):
        list(read_qif(text))
    assert next(read_qif(text, "dmy")).booked_at == date(2026, 4, 3)
    assert next(read_qif(text, "mdy")).booked_at == date(2026, 3, 4)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (_qif("25/04/26", "04/25/26"), "mix"),
        (_qif("25/04/26").replace("Bank", "Invst"), "not supported"),
        (_qif("25/04/26").removesuffix("^\n"), "truncated"),
        ("D25/04/26\nT-1\n^\n", "before any"),
    ],
)
def test_qif_refuses_what_it_cannot_read(text: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        list(read_qif(text))


def test_mixed_formats_merge_and_cli_explains_a_refusal(tmp_path: Path, capsys) -> None:
    ofx = FIXTURES / "bank_sgml.ofx"
    merged = load([ofx, FIXTURES / "quicken.qif", ofx])
    assert (len(merged.transactions), merged.n_dropped) == (7, 4)

    p = tmp_path / "ambiguous.qif"
    p.write_text(_qif("03/04/26"), encoding="utf-8")
    with pytest.raises(SystemExit, match="ambiguous QIF dates"):
        main(["run", str(p), "--model", str(tmp_path / "none")])
    main(["run", str(p), "--date-order", "dmy", "--model", str(tmp_path / "none")])
    assert "2026-04-03" in capsys.readouterr().out


@pytest.mark.parametrize("value", ["NaN", "Infinity", "-inf"])
def test_non_finite_amounts_are_refused(value: str) -> None:
    with pytest.raises(ValueError, match="cannot parse amount"):
        parse_amount(value)
