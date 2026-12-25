"""OFX / QFX statements (1.x SGML and 2.x XML), bank and credit card.

OFX is the format most banks still offer next to CSV, and the only one of the two with a spec. The
files in the wild follow it loosely: 1.x leaves are never closed, some banks close them anyway, some
write empty tags or CDATA in SGML, and the declared charset is often wrong. A strict parser refuses
those files, so this one reads the few tags a ledger needs and ignores the rest. It is checked
against ofxtools on public samples by `evals/ofx_crosscheck.py`.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from datetime import date

from ledgerlens.ingest.parsing import parse_amount, parse_date
from ledgerlens.normalize.merchant import normalize_merchant
from ledgerlens.schema import Transaction

_TOKEN = re.compile(r"<(/?)([A-Z0-9_.]+)(?:\s[^<>]*)?>(?:\s*<!\[CDATA\[(.*?)\]\]>|([^<]*))", re.I | re.S)
_ENTITY = re.compile(r"&(amp|lt|gt|nbsp|quot|apos|#\d+);")
_ENTITIES = {"amp": "&", "lt": "<", "gt": ">", "nbsp": " ", "quot": '"', "apos": "'"}

# The only tags treated as containers. An unknown tag with no value is an empty leaf, not a new level:
# in SGML nothing tells the two apart, and guessing wrong would hide every field that follows.
_CONTAINERS = {
    "STMTRS", "CCSTMTRS", "BANKACCTFROM", "CCACCTFROM", "STMTTRN",
    "PAYEE", "CURRENCY", "ORIGCURRENCY", "BANKACCTTO", "CCACCTTO",
}  # fmt: skip


def _unescape(value: str) -> str:
    # Not html.unescape: it also decodes entities without a semicolon, so "DUPONT&LTD" loses its name.
    def one(m: re.Match[str]) -> str:
        code = m[1]
        return chr(int(code[1:])) if code.startswith("#") else _ENTITIES[code]

    return " ".join(_ENTITY.sub(one, value).split())


def _date(value: str) -> date:
    """`20261231235959.000[-5:EST]`: the day the bank printed, never shifted to another timezone."""
    if not re.match(r"\d{8}", value):
        raise ValueError(f"cannot parse OFX date {value!r}")
    return parse_date(f"{value[:4]}-{value[4:6]}-{value[6:8]}")


def _descriptor(fields: dict[str, str]) -> str:
    """Join NAME and MEMO. NAME is capped at 32 characters, so MEMO often repeats it in full; and
    some banks put the payment method in NAME ("PAIEMENT PAR CARTE") and the merchant in MEMO."""
    name = fields.get("NAME") or fields.get("PAYEE.NAME", "")
    memo = fields.get("MEMO", "")
    if not name or not memo:
        return name or memo or f"{fields.get('TRNTYPE', '')} {fields.get('CHECKNUM', '')}".strip()
    if name in memo:
        return memo
    if memo in name:
        return name
    if normalize_merchant(name) == "Unknown":
        return f"{name} {memo}"
    # The merchant normaliser cuts at REF, so the memo stays visible to the rules only.
    return f"{name} REF {memo}"


def _transaction(fields: dict[str, str], account: str, currency: str) -> Transaction:
    where = f"OFX transaction {fields.get('FITID') or '(no FITID)'}"
    for tag in ("DTPOSTED", "TRNAMT"):
        if not fields.get(tag):
            raise ValueError(f"{where}: no {tag}")
    booked_at, amount = _date(fields["DTPOSTED"]), parse_amount(fields["TRNAMT"])
    raw = _descriptor(fields)
    return Transaction(
        id=Transaction.make_id(account, booked_at, amount, raw),
        account=account,
        booked_at=booked_at,
        amount=amount,
        # CURRENCY: the amount is in that currency. ORIGCURRENCY: it was already converted, so the
        # statement currency holds and the original one is ignored.
        currency=fields.get("CURRENCY.CURSYM") or currency,
        raw_description=raw,
        counterparty=fields.get("NAME") or fields.get("PAYEE.NAME") or None,
    )


def read_ofx(text: str) -> Iterator[Transaction]:
    """Every booked transaction of every bank or card statement in the file.

    FITID is not used as the id: banks promise it is unique, not that it survives from one download
    to the next, and a line must keep its id across formats for overlapping exports to merge.
    """
    account, currency = "ofx", "EUR"
    path: list[str] = []
    fields: dict[str, str] = {}
    n_statements = 0
    for closing, tag, cdata, plain in _TOKEN.findall(text):
        tag = tag.upper()
        if tag == "INVSTMTRS":
            raise ValueError("OFX investment statements are not supported")
        if closing:
            if tag not in path:
                continue
            while path.pop() != tag:
                pass
            if tag == "STMTTRN":
                yield _transaction(fields, account, currency)
            continue
        value = _unescape(cdata or plain)
        if tag in _CONTAINERS and not value:
            path.append(tag)
            if tag in ("STMTRS", "CCSTMTRS"):
                account, currency = "ofx", "EUR"
                n_statements += 1
            elif tag == "STMTTRN":
                fields = {}
        elif not value or not path:
            continue
        elif "STMTTRN" in path:
            inside = path[path.index("STMTTRN") + 1 :]
            fields.setdefault(".".join([*inside, tag]), value)
        elif tag == "ACCTID" and path[-1] in ("BANKACCTFROM", "CCACCTFROM"):
            account = value
        elif tag == "CURDEF":
            currency = value
    if not n_statements:
        raise ValueError("no bank or card statement in this OFX file")
    if "STMTTRN" in path:
        raise ValueError("truncated OFX file: the last transaction is not closed")
