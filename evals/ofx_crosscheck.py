"""Compare our tolerant OFX reader with ofxtools, a strict one that follows the spec.

    pip install -e ".[evals]"
    git clone --depth 1 https://github.com/jseutter/ofxparse /tmp/ofxparse
    git clone --depth 1 https://github.com/csingley/ofxtools /tmp/ofxtools
    git clone --depth 1 https://github.com/beancount/beangulp /tmp/beangulp
    python evals/ofx_crosscheck.py /tmp/ofxparse /tmp/ofxtools /tmp/beangulp

Reads every .ofx/.qfx below the given directories. When both readers accept a file, account, day and
amount must be identical line by line. The samples belong to those projects, so they are not copied
here and the output is printed, not committed.
"""

from __future__ import annotations

import argparse
import logging
import warnings
from collections import Counter
from pathlib import Path

from ofxtools.Parser import OFXTree

from ledgerlens.ingest.reader import read_export

Line = tuple[str, str, str]


def ours(path: Path) -> list[Line]:
    return [(t.account, str(t.booked_at), f"{t.amount:.4f}") for t in read_export(path, fmt="ofx")]


def reference(path: Path) -> list[Line]:
    tree = OFXTree()
    tree.parse(str(path))
    lines = []
    statements = tree.convert().statements
    if not statements:
        raise ValueError("no statement")
    for statement in statements:
        # Compared with None: an ofxtools aggregate is a list, and an empty one is falsy.
        account = getattr(statement, "bankacctfrom", None)
        if account is None:
            account = getattr(statement, "ccacctfrom", None)
        if account is None:
            raise ValueError("not a bank or card statement")
        for t in statement.banktranlist or []:
            lines.append((account.acctid, str(t.dtposted.date()), f"{t.trnamt:.4f}"))
    return lines


def attempt(reader, path: Path) -> tuple[list[Line] | None, str]:
    try:
        return reader(path), ""
    except Exception as exc:  # noqa: BLE001  the point is to report whatever each reader does
        return None, f"{type(exc).__name__}: {str(exc).splitlines()[0][:70] if str(exc) else ''}"


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("directories", nargs="+", type=Path)
    a = p.parse_args()
    logging.disable(logging.CRITICAL)
    warnings.simplefilter("ignore")  # ofxtools announces every private tag it skips

    outcomes: Counter[str] = Counter()
    n_lines = 0
    files = sorted(f for d in a.directories for f in d.rglob("*") if f.suffix.lower() in (".ofx", ".qfx"))
    # Keyed by content: beangulp ships one of its samples twice.
    for path in {f.read_bytes(): f for f in files}.values():
        (mine, my_error), (ref, ref_error) = attempt(ours, path), attempt(reference, path)
        if mine is None and ref is None:
            outcome = "both refuse"
        elif mine is None:
            outcome = "only ofxtools reads"
        elif ref is None:
            outcome = "only ledgerlens reads"
        else:
            outcome = "agree" if mine == ref else "DISAGREE"
            n_lines += len(ref) if mine == ref else 0
        outcomes[outcome] += 1
        counts = f"{len(mine) if mine is not None else '-'}/{len(ref) if ref is not None else '-'}"
        print(f"{outcome:<22} {counts:>9}  {path.name:<34} {my_error}{' | ' if ref_error else ''}{ref_error}")
    print(" · ".join(f"{k}: {v}" for k, v in outcomes.most_common()), f"· {n_lines} identical lines")


if __name__ == "__main__":
    main()
