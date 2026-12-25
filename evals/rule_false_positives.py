"""How often does a person's name trigger a category rule?

    pip install -e ".[evals]"
    python evals/rule_false_positives.py

A bank transfer to Florent Hubert says nothing about its category, so any rule that fires on a bare
name is a false positive, and it is reported with confidence 1.0. The names are every distinct French
first name and surname shipped with Faker: a list this project did not write, so it cannot have been
picked to flatter the rules. Each name counts once, whatever its real frequency.

Two matchers are compared on the same keywords: `substring` (how rules worked until Day 5) and
`word` (what `categorize_by_rule` does now). Writes `evals/results/rule_false_positives.{json,md}`.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable, Iterable
from pathlib import Path

import faker
from faker.providers.person.fr_FR import Provider

from ledgerlens.categorize.rules import RULES, categorize_by_rule
from ledgerlens.normalize.merchant import strip_accents

RESULTS = Path(__file__).parent / "results"


def matches_substring(name: str) -> bool:
    haystack = strip_accents(name).upper()
    return any(k.rstrip("*") in haystack for _, keywords in RULES for k in keywords)


def matches_word(name: str) -> bool:
    return categorize_by_rule(name) is not None


def flagged(names: Iterable[str], matcher: Callable[[str], bool]) -> list[str]:
    return [n for n in names if matcher(n)]


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out-dir", default=str(RESULTS))
    a = p.parse_args(argv)

    first, last = sorted(set(Provider.first_names)), sorted(set(Provider.last_names))
    report: dict = {
        "faker": faker.VERSION,
        "first_names": len(first),
        "last_names": len(last),
        "matchers": {},
    }
    lines = [
        "# Rule false positives on French names",
        "",
        f"{len(first)} first names · {len(last)} surnames · Faker {faker.VERSION}, `fr_FR`",
        "",
        "A name carries no category, so every match is wrong. `full names` is the share of all",
        "first name × surname pairs where at least one of the two matches.",
        "",
        "| matcher | first names | surnames | full names |",
        "|---|---:|---:|---:|",
    ]
    for label, matcher in (("substring", matches_substring), ("word", matches_word)):
        bad_first, bad_last = flagged(first, matcher), flagged(last, matcher)
        pairs = 1 - (1 - len(bad_first) / len(first)) * (1 - len(bad_last) / len(last))
        report["matchers"][label] = {
            "full_name_rate": round(pairs, 4),
            "first_names": bad_first,
            "last_names": bad_last,
        }
        row = f"| {label} | {len(bad_first)} | {len(bad_last)} | {pairs:.1%} |"
        lines.append(row)
        print(row)
    still = report["matchers"]["word"]
    lines += ["", "Still matched: " + ", ".join(still["first_names"] + still["last_names"]) + "."]
    print(lines[-1])

    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "rule_false_positives.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (out / "rule_false_positives.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
