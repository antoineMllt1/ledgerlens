"""Adapters for the CSV exports of N26, BoursoBank (Boursorama) and Wise.

A layout is only listed here if its header was checked against a parser or a sample that other
people run on real exports; the source is next to each one. A header that matches none of them
is refused by `detect_format`, never guessed.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from typing import NamedTuple

from ledgerlens.ingest.parsing import parse_amount, parse_date
from ledgerlens.schema import Transaction


def _with_reference(name: str, reference: str) -> str:
    """Join payee and payment reference. The `REF` marker is what the merchant normaliser cuts at,
    so the reference stays visible to the rules ("salaire", "loyer") but not in the merchant."""
    name, reference = name.strip(), reference.strip()
    if not name or not reference.strip("-") or reference in name:
        return name or reference
    return f"{name} REF {reference}"


class N26Layout(NamedTuple):
    date: str
    payee: str
    reference: str
    amount: str
    foreign_amount: str
    foreign_currency: str
    kind: str


# Source: the header tables of the beancount-n26 importer, v1.6.0 (current English layout first,
# then the previous one in English, German and French).
N26_LAYOUTS = (
    N26Layout(
        "Booking Date",
        "Partner Name",
        "Payment Reference",
        "Amount (EUR)",
        "Original Amount",
        "Original Currency",
        "Type",
    ),
    N26Layout(
        "Date",
        "Payee",
        "Payment reference",
        "Amount (EUR)",
        "Amount (Foreign Currency)",
        "Type Foreign Currency",
        "Transaction type",
    ),
    N26Layout(
        "Datum",
        "Empfänger",
        "Verwendungszweck",
        "Betrag (EUR)",
        "Betrag (Fremdwährung)",
        "Fremdwährung",
        "Transaktionstyp",
    ),
    N26Layout(
        "Date",
        "Bénéficiaire",
        "Référence de paiement",
        "Montant (EUR)",
        "Montant (Devise étrangère)",
        "Sélectionnez la devise étrangère",
        "Type de transaction",
    ),
)

# Values seen in the statements beancount-n26 and 3v1n0/ofxstatement-n26 are tested on. The column is in
# English even under French and German headers there; ofxstatement-n26 also lists the Italian ones. A
# value found in neither set leaves the question to the descriptor.
_N26_TRANSFERS = ("CREDIT TRANSFER", "DEBIT TRANSFER", "OUTGOING TRANSFER", "INCOME", "MONEYBEAM")
_N26_TRANSFERS += ("ENTRATA", "TRASFERIMENTO IN USCITA")
_N26_OTHERS = ("PRESENTMENT", "MASTERCARD PAYMENT", "DIRECT DEBIT", "PAGAMENTO MASTERCARD")


def _n26_is_transfer(kind: str) -> bool | None:
    # By prefix: "Outgoing Transfer in a foreign currency" exists.
    kind = kind.strip().upper()
    if kind.startswith(_N26_TRANSFERS):
        return True
    return False if kind.startswith(_N26_OTHERS) else None


def read_n26(rows: Iterable[dict[str, str]]) -> Iterator[Transaction]:
    """N26 account statement. The EUR amount is what moved on the account; the foreign amount is
    only used when the EUR one is empty."""
    for row in rows:
        layout = next(lay for lay in N26_LAYOUTS if set(lay) <= row.keys())
        account = (row.get("Account Name") or "n26").strip().lower()
        booked_at = parse_date(row[layout.date])
        if row[layout.amount].strip():
            amount, currency = parse_amount(row[layout.amount]), "EUR"
        else:
            amount, currency = parse_amount(row[layout.foreign_amount]), row[layout.foreign_currency]
        raw = _with_reference(row[layout.payee], row[layout.reference])
        yield Transaction(
            id=Transaction.make_id(account, booked_at, amount, raw),
            account=account,
            booked_at=booked_at,
            amount=amount,
            currency=currency.strip(),
            raw_description=raw,
            counterparty=row[layout.payee].strip() or None,
            is_transfer=_n26_is_transfer(row[layout.kind]),
        )


class BoursoLayout(NamedTuple):
    date: str
    label: str
    counterparty: str
    amount: str
    account: str
    balance: str


# Source: both headers, with sample rows, in ThibaultLanternier/bank-data-parser issue #5. BoursoBank
# renamed its columns in autumn 2026 and now calls two of them "Solde": the first holds the amount of
# the line, the second the balance of the account.
BOURSO_OLD = BoursoLayout("dateOp", "label", "supplierFound", "amount", "accountNum", "accountbalance")
BOURSO_NEW = BoursoLayout(
    "Date Opération", "Libellé", "Libellé Suggéré", "Solde", "Numéro Compte", "Solde (2)"
)
BOURSO_LAYOUTS = (BOURSO_NEW, BOURSO_OLD)

# The old export prefixes the bank's own guess of the shop: "Boulangerie Rt | CARTE 27/03/26 …".
_BOURSO_GUESS = re.compile(r"^[^|]*\|\s*(?=(?:CARTE|VIR|PRLV|AVOIR|RETRAIT)\b)")


def read_boursobank(rows: Iterable[dict[str, str]]) -> Iterator[Transaction]:
    """BoursoBank operations export, before and after the autumn 2026 change.

    The guessed shop name is cut from the old label, so that a line exported under both layouts
    gets the same id and the two files merge.
    """
    for row in rows:
        layout = next(lay for lay in BOURSO_LAYOUTS if set(lay) <= row.keys())
        account = row[layout.account].strip() or "boursobank"
        booked_at = parse_date(row[layout.date])
        amount = parse_amount(row[layout.amount])
        raw = _BOURSO_GUESS.sub("", row[layout.label].strip())
        # In the new sample the balance is the same on every line: it is the balance on export day,
        # not the one after the line, so it is not recorded as such.
        balance = row[layout.balance] if layout is BOURSO_OLD else ""
        yield Transaction(
            id=Transaction.make_id(account, booked_at, amount, raw),
            account=account,
            booked_at=booked_at,
            amount=amount,
            raw_description=raw,
            counterparty=row[layout.counterparty].strip() or None,
            balance_after=parse_amount(balance) if balance.strip() else None,
        )


# Source: the test statements of Wigny/ofxstatement-wise (2025 layout); the 2023 header, quoted on
# the KMyMoney list, has the same columns minus the last few.
WISE_COLUMNS = frozenset(
    {
        "TransferWise ID",
        "Date",
        "Amount",
        "Currency",
        "Description",
        "Payment Reference",
        "Running Balance",
        "Payer Name",
        "Payee Name",
        "Merchant",
    }
)


def read_wise(rows: Iterable[dict[str, str]]) -> Iterator[Transaction]:
    """Wise balance statement, one currency balance per file.

    `Total fees` is deliberately ignored. `Amount` is already what moved on the balance, and recent
    exports book the fee as its own `FEE-…` line: folding it in would count it twice.
    """
    for row in rows:
        currency = row["Currency"].strip().upper()
        account = f"wise-{currency.lower()}"
        booked_at = parse_date(row["Date"])
        amount = parse_amount(row["Amount"])
        raw = _with_reference(row["Description"], row["Payment Reference"])
        party = row["Merchant"] or row["Payee Name"] or row["Payer Name"]
        balance = row["Running Balance"]
        yield Transaction(
            id=Transaction.make_id(account, booked_at, amount, raw),
            account=account,
            booked_at=booked_at,
            amount=amount,
            currency=currency,
            raw_description=raw,
            counterparty=party.strip() or None,
            balance_after=parse_amount(balance) if balance.strip() else None,
        )
