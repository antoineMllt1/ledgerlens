"""How often does a person's name trigger a category rule?

    pip install -e ".[evals]"
    python evals/rule_false_positives.py

A bank transfer to Florent Hubert says nothing about its category, so any rule that fires on a bare
name is a false positive, and it is reported with confidence 1.0. The names are every distinct French
first name and surname shipped with Faker: a list this project did not write, so it cannot have been
picked to flatter the rules. Each name counts once, whatever its real frequency.

Two matchers are compared on the same keywords: `substring` (how rules worked until Day 5) and
`word` (whole words, since Day 5).

The second table puts the names where they are met: in a card line (`CB PAUL DURAND`) and in a transfer
(`VIR SEPA PAUL DURAND`), where the keywords of shops are ignored since Day 8. That policy was decided
knowing the French names above, so the names of the other `LOCALES` are the real check: nobody looked at
them first. Writes `evals/results/rule_false_positives.{json,md}`.
"""

from __future__ import annotations

import argparse
import importlib
import json
from collections.abc import Callable, Iterable
from pathlib import Path

import faker

from ledgerlens.categorize.rules import RULES, categorize_by_rule
from ledgerlens.normalize.merchant import strip_accents

RESULTS = Path(__file__).parent / "results"
LOCALES = ("fr_FR", "de_DE", "en_GB", "en_US", "es_ES", "it_IT", "nl_NL", "pt_PT")
LINES = {"card": "CB {}", "transfer": "VIR SEPA {}"}


def matches_substring(name: str) -> bool:
    haystack = strip_accents(name).upper()
    return any(k.rstrip("*") in haystack for _, keywords in RULES for k in keywords)


def matches_word(name: str) -> bool:
    return categorize_by_rule(name) is not None


def flagged(names: Iterable[str], matcher: Callable[[str], bool]) -> list[str]:
    return [n for n in names if matcher(n)]


def names(locale: str) -> tuple[list[str], list[str]]:
    """Every distinct first name and surname of a Faker locale."""
    provider = importlib.import_module(f"faker.providers.person.{locale}").Provider
    return sorted(set(provider.first_names)), sorted(set(provider.last_names))


def full_name_rate(first: list[str], last: list[str], bad_first: list[str], bad_last: list[str]) -> float:
    """Share of all first name × surname pairs where at least one of the two matches."""
    return 1 - (1 - len(bad_first) / len(first)) * (1 - len(bad_last) / len(last))


def in_lines(locale: str) -> dict:
    """The rate of one locale in each kind of line, with the names behind it."""
    first, last = names(locale)
    out: dict = {"first_names": len(first), "last_names": len(last)}
    for kind, line in LINES.items():
        bad_first, bad_last = ([n for n in group if matches_word(line.format(n))] for group in (first, last))
        out[kind] = {
            "full_name_rate": round(full_name_rate(first, last, bad_first, bad_last), 4),
            "names": sorted({*bad_first, *bad_last}),
        }
    return out


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out-dir", default=str(RESULTS))
    a = p.parse_args(argv)

    first, last = names("fr_FR")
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
        pairs = full_name_rate(first, last, bad_first, bad_last)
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

    report["lines"] = {locale: in_lines(locale) for locale in LOCALES}
    lines += [
        "",
        "## In a card line and in a transfer",
        "",
        "Share of full names that trigger a rule in `CB <name>` and in `VIR SEPA <name>`.",
        "",
        "| names | first names | surnames | card line | transfer | still matched in a transfer |",
        "|---|---:|---:|---:|---:|---|",
    ]
    for locale, r in report["lines"].items():
        lines.append(
            f"| {locale} | {r['first_names']} | {r['last_names']} | {r['card']['full_name_rate']:.2%} "
            f"| {r['transfer']['full_name_rate']:.2%} | {', '.join(r['transfer']['names']) or 'none'} |"
        )
        print(lines[-1], "  card:", ", ".join(r["card"]["names"]))

    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "rule_false_positives.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (out / "rule_false_positives.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
