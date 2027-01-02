"""Check that lines grouped as one merchant belong together, and what the grouping buys.

    python evals/merchant_key_eval.py   # same 32 MB download as anomaly_eval.py

Real data: the purchasing-card lines of `anomaly_eval.py`, split between the same two halves of cardholders.
The detectors compare a purchase with the others at the same merchant, so a shop written in two ways has two
short histories. Each way to group the names is scored on two things:

- the share of purchases with at least 5 others by the same person at the same merchant, which is what the
  unusual-amount detector needs;
- for each pair of spellings that the grouping puts together in somebody's purchases, whether the card network
  files both under the same activity (MCC). Two different shops can share one, and one chain can have two, so
  this is evidence and not a precision. Pairs of names drawn at random from one person's purchases give the
  reference.

The grouping was chosen on the first half. Writes `evals/results/merchant_key_eval.{json,md}`.
"""

from __future__ import annotations

import argparse
import json
import random
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from itertools import combinations
from pathlib import Path

from anomaly_eval import DATA, RESULTS, fetch, half

from ledgerlens.anomaly.amounts import MIN_HISTORY
from ledgerlens.normalize.merchant import merchant_key, normalize_merchant

MIN_PREFIX = 8
OURS = "**letters only (ours)**"

Grouping = Callable[[set[str]], dict[str, str]]
"""From the names in one person's purchases to the group of each."""


def by(key: Callable[[str], str]) -> Grouping:
    return lambda names: {name: key(name) for name in names}


def spacing_only(name: str) -> str:
    return "".join(c for c in name.casefold() if c.isalnum()) or name.casefold()


def cut_names(names: set[str]) -> dict[str, str]:
    """Ours, plus a name that is the start of a longer one: what a cut-off descriptor looks like."""
    keys = sorted({merchant_key(name) for name in names})
    root: dict[str, str] = {}
    for key in keys:  # sorted, so whatever starts with a key comes right after it
        previous = next(reversed(root.values()), None)
        starts = previous is not None and len(previous) >= MIN_PREFIX and key.startswith(previous)
        root[key] = previous if starts else key
    return {name: root[merchant_key(name)] for name in names}


GROUPINGS: dict[str, Grouping] = {
    "exact name (before)": by(str.casefold),
    "spaces and punctuation ignored": by(spacing_only),
    OURS: by(merchant_key),
    f"ours, and a name of {MIN_PREFIX}+ letters that starts a longer one": cut_names,
    "first word": by(lambda name: merchant_key(name.split()[0])),
}

Lines = list[tuple[str, str, str]]  # cardholder, normalised name, activity


def load_lines(path: Path, which: int) -> Lines:
    with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as db:
        rows = db.execute(
            "SELECT FullName, Vendor, MCC FROM pcards WHERE Amount > 0 ORDER BY rowid"
        ).fetchall()
    return [
        (person, normalize_merchant(vendor), mcc) for person, vendor, mcc in rows if half(person) == which
    ]


def _share_same(pairs: Iterable[tuple[str, str]], activity: dict[str, str]) -> float | None:
    same = [activity[a] == activity[b] for a, b in pairs]
    return round(sum(same) / len(same), 4) if same else None


def score(lines: Lines, grouping: Grouping) -> dict:
    activities: dict[str, Counter[str]] = defaultdict(Counter)
    purchases: dict[str, Counter[str]] = defaultdict(Counter)
    for person, name, mcc in lines:
        activities[name.casefold()][mcc] += 1
        purchases[person][name.casefold()] += 1
    activity = {name: counts.most_common(1)[0][0] for name, counts in activities.items()}

    enough = 0
    pairs: set[tuple[str, str]] = set()
    for names in purchases.values():
        groups: dict[str, list[str]] = defaultdict(list)
        for name, group in grouping(set(names)).items():
            groups[group].append(name)
        for members in groups.values():
            n = sum(names[m] for m in members)
            enough += n if n > MIN_HISTORY else 0
            pairs.update(combinations(sorted(members), 2))
    return {
        "share_with_enough_history": round(enough / len(lines), 4),
        "pairs_of_spellings": len(pairs),
        "same_activity": _share_same(pairs, activity),
    }


def random_pairs(lines: Lines, n: int = 20_000) -> float | None:
    """How often two different names from one person's purchases share an activity by chance."""
    activities: dict[str, Counter[str]] = defaultdict(Counter)
    names: dict[str, set[str]] = defaultdict(set)
    for person, name, mcc in lines:
        activities[name.casefold()][mcc] += 1
        names[person].add(name.casefold())
    activity = {name: counts.most_common(1)[0][0] for name, counts in activities.items()}
    people = [sorted(v) for _, v in sorted(names.items()) if len(v) > 1]
    rng = random.Random(0)
    return _share_same((tuple(rng.sample(rng.choice(people), 2)) for _ in range(n)), activity)


def to_markdown(report: dict) -> str:
    choice, test = report["choice"], report["test"]
    lines = [
        "# One history per merchant",
        "",
        "Generated by `evals/merchant_key_eval.py`. Do not edit by hand.",
        "",
        f"{report['cardholders']:,} cardholders not used for any choice, {report['purchases']:,} purchases.",
        "",
        f"Enough history: at least {MIN_HISTORY} other purchases by the same person at the same merchant. "
        "Same activity: of the pairs of different spellings grouped together in somebody's purchases, the "
        "share that the card network files under one activity. Evidence, not a precision.",
        "",
        "| names are one merchant when they share | enough history | pairs of spellings | same activity "
        "| same activity, half used to choose |",
        "|---|---:|---:|---:|---:|",
    ]
    for name, t in test.items():
        c = choice[name]
        cells = ["-" if s is None else f"{s:.1%}" for s in (t["same_activity"], c["same_activity"])]
        lines.append(
            f"| {name} | {t['share_with_enough_history']:.1%} | {t['pairs_of_spellings']:,} "
            f"| {cells[0]} | {cells[1]} |"
        )
    lines += [
        "",
        f"Two names drawn at random from one person's purchases share an activity {report['by_luck']:.1%} of "
        "the time.",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--data", default=str(DATA))
    p.add_argument("--choice-only", action="store_true", help="first half only, nothing written")
    p.add_argument("--out-dir", default=str(RESULTS))
    a = p.parse_args(argv)

    path = fetch(Path(a.data))
    choice_lines = load_lines(path, 0)
    choice = {name: score(choice_lines, grouping) for name, grouping in GROUPINGS.items()}
    if a.choice_only:
        print(json.dumps(choice, indent=2))
        return
    lines = load_lines(path, 1)
    report = {
        "cardholders": len({person for person, _, _ in lines}),
        "purchases": len(lines),
        "by_luck": random_pairs(lines),
        "choice": choice,
        "test": {name: score(lines, grouping) for name, grouping in GROUPINGS.items()},
    }
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "merchant_key_eval.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    (out / "merchant_key_eval.md").write_text(to_markdown(report), encoding="utf-8")
    print(to_markdown(report))


if __name__ == "__main__":
    main()
