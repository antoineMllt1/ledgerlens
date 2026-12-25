"""Entry point of ingestion: one path in, canonical transactions out, whatever the file format."""

from __future__ import annotations

from pathlib import Path

from ledgerlens.ingest.csv import ADAPTERS, read_csv
from ledgerlens.ingest.ofx import read_ofx
from ledgerlens.ingest.qif import read_qif
from ledgerlens.schema import Transaction

FORMATS = (*ADAPTERS, "ofx", "qif")


def _read_text(path: Path) -> str:
    """UTF-8 if the bytes are valid UTF-8, Windows-1252 otherwise. The charset an OFX header declares
    is not used: exports that say USASCII and contain UTF-8 or 1252 accents are common."""
    data = path.read_bytes()
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def sniff_format(text: str) -> str | None:
    """`ofx`, `qif`, or None for anything else (then the CSV header decides)."""
    head = text.lstrip()[:2000]
    if head.upper().startswith("OFXHEADER") or "<OFX>" in head.upper():
        return "ofx"
    if head.lower().startswith(("!type:", "!account", "!option:", "!clear:")):
        return "qif"
    return None


def read_export(path: str | Path, fmt: str | None = None, date_order: str | None = None) -> list[Transaction]:
    """Read a bank export of any supported format. `date_order` only concerns QIF."""
    path = Path(path)
    if fmt in ADAPTERS:
        return read_csv(path, fmt=fmt)
    if fmt not in (None, "ofx", "qif"):
        raise ValueError(f"unknown format {fmt!r}, available: {sorted(FORMATS)}")
    text = _read_text(path)
    fmt = fmt or sniff_format(text)
    if fmt == "ofx":
        return list(read_ofx(text))
    if fmt == "qif":
        return list(read_qif(text, date_order=date_order))
    return read_csv(path)
