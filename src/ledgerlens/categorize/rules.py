"""Rule-based categoriser.

Rules run before the model. They cover the cases where a keyword is unambiguous (a salary
transfer, a SEPA direct debit from an energy supplier, a known subscription) and they give
the model a strong baseline to beat. Each rule is a keyword set → category; the first match
on the normalised merchant or the raw descriptor wins.

Keywords match whole words, because a rule label carries confidence 1.0 and nothing downstream
questions it. Matched as substrings, `RENT` files "Boulangerie Laurent" under housing and `ESSO`
files an espresso under fuel. The spelling of a keyword says how it matches:

- `RENT`: the whole word. Digits do not count as letters, so `LIDL` still matches `LIDL1187`.
- `SFR`, `BP`: order codes are full of short letter runs, and `AMAZON MKTPL*1A1BP71P3` is not a petrol
  station. Up to three letters, a digit stuck in front blocks the match (`TGV6201` still matches); for
  two letters, a digit stuck behind does too.
- `SNCF*`: any word starting with it (`SNCFCONNECT`). Only for keywords no ordinary word or name
  starts with.
- `FREE MOBILE`: a space matches a space, a hyphen or nothing, since PayPal and Stripe glue the
  words of a merchant together (`PAYPAL *FREEMOBILE`).

`evals/rule_false_positives.py` measures what this buys on French names, and
`evals/public_benchmark.py` how often the rules agree with the card network on real transactions.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from ledgerlens.normalize.merchant import strip_accents
from ledgerlens.schema import Category

RULES: list[tuple[Category, tuple[str, ...]]] = [
    (Category.INCOME, ("SALAIRE*", "SALARY", "PAYROLL", "REMUNERATION*")),
    (
        Category.TRANSFERS,
        ("VIR PERMANENT", "LIVRET", "EPARGNE", "SAVINGS", "TRANSFER TO", "VIREMENT INTERNE"),
    ),
    (
        Category.FEES,
        ("COMMISSION*", "FRAIS BANCAIRES", "COTISATION CARTE", "AGIOS", "BANK FEE*", "WISE CHARGES FOR"),
    ),
    (Category.HOUSING, ("LOYER*", "RENT", "FONCIA*", "NEXITY*", "SYNDIC")),
    (Category.UTILITIES, ("EDF", "ENGIE", "TOTALENERGIES ELEC*", "VEOLIA*", "SUEZ", "EAU DE PARIS")),
    (
        Category.TELECOM,
        ("FREE MOBILE", "FREE TELECOM", "ORANGE", "SFR", "BOUYGUES TEL*", "SOSH", "RED BY"),
    ),
    (
        Category.SUBSCRIPTIONS,
        (
            "SPOTIFY*",
            "NETFLIX*",
            "DISNEY*",
            "ANTHROPIC*",
            "OPENAI*",
            "BASIC FIT*",
            "CANAL",
            "CANAL PLUS",
            "DEEZER*",
            "ICLOUD*",
        ),
    ),
    (
        Category.FUEL,
        ("TOTALENERGIES*", "TOTAL", "TOTAL ACCESS", "SHELL", "ESSO", "ESSO EXPRESS", "BP", "STATION SERVICE"),
    ),
    (
        Category.TRANSPORT,
        (
            "RATP*",
            "SNCF*",
            "NAVIGO*",
            "UBER",
            "UBER TRIP",
            "LIME",
            "BOLT",
            "TIER",
            "VELIB*",
            "TGV",
            "OUIGO*",
            "BLABLACAR*",
        ),
    ),
    (
        Category.GROCERIES,
        (
            "CARREFOUR*",
            "MONOPRIX*",
            "LIDL",
            "FRANPRIX*",
            "PICARD",
            "AUCHAN*",
            "LECLERC",
            "E LECLERC",
            "INTERMARCHE*",
            "CASINO",
        ),
    ),
    (
        Category.RESTAURANTS,
        (
            "MC DONALD*",
            "DELIVEROO*",
            "UBER EATS*",
            "BIG MAMMA*",
            "PAUL",
            "BURGER*",
            "PIZZA*",
            "SUSHI*",
            "RESTAURANT*",
        ),
    ),
    (Category.HEALTH, ("PHARMACIE*", "DOCTOLIB*", "MEDECIN*", "DENTISTE*", "OPTIQUE*", "MUTUELLE*")),
    (
        Category.TRAVEL,
        ("AIR FRANCE*", "AIRBNB*", "BOOKING*", "RYANAIR*", "EASYJET*", "HOTEL*", "TRANSAVIA*"),
    ),
    (
        Category.SHOPPING,
        ("AMAZON*", "AMZN*", "ZARA", "FNAC", "DECATHLON*", "IKEA*", "H&M", "UNIQLO*", "DARTY"),
    ),
]

# Checked first: "UBER" must not swallow "UBER EATS", nor "RENT" the car rental chains.
_PRIORITY_OVERRIDES: list[tuple[Category, tuple[str, ...]]] = [
    (Category.RESTAURANTS, ("UBER EATS*",)),
    (Category.TRAVEL, ("RENT A CAR*",)),
]


def _pattern(keywords: Iterable[str]) -> re.Pattern[str]:
    parts = []
    for keyword in keywords:
        words = "[ -]*".join(re.escape(word) for word in keyword.rstrip("*").split())
        if len(keyword) <= 3:
            words = rf"(?<!\d){words}"
        if len(keyword) <= 2:
            words = rf"{words}(?!\d)"
        parts.append(words if keyword.endswith("*") else rf"{words}(?![A-Z])")
    return re.compile(rf"(?<![A-Z])(?:{'|'.join(parts)})")


_COMPILED = [(category, _pattern(keywords)) for category, keywords in _PRIORITY_OVERRIDES + RULES]


def categorize_by_rule(raw_description: str, merchant: str | None = None) -> Category | None:
    """Return the category if a rule matches, otherwise None (the model takes over)."""
    haystack = strip_accents(f"{raw_description} | {merchant or ''}").upper()
    for category, pattern in _COMPILED:
        if pattern.search(haystack):
            return category
    return None
