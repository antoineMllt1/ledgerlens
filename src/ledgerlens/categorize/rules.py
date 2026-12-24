"""Rule-based categoriser.

Rules run before the model. They cover the cases where a keyword is unambiguous (a salary
transfer, a SEPA direct debit from an energy supplier, a known subscription) and they give
the model a strong baseline to beat. Each rule is a keyword set → category; the first match
on the normalised merchant or the raw descriptor wins.
"""

from __future__ import annotations

from ledgerlens.schema import Category

RULES: list[tuple[Category, tuple[str, ...]]] = [
    (Category.INCOME, ("SALAIRE", "SALARY", "PAYROLL", "REMUNERATION")),
    (
        Category.TRANSFERS,
        ("VIR PERMANENT", "LIVRET", "EPARGNE", "SAVINGS", "TRANSFER TO", "VIREMENT INTERNE"),
    ),
    (
        Category.FEES,
        ("COMMISSION", "FRAIS BANCAIRES", "COTISATION CARTE", "AGIOS", "BANK FEE", "WISE CHARGES FOR"),
    ),
    (Category.HOUSING, ("LOYER", "RENT", "FONCIA", "NEXITY", "SYNDIC")),
    (Category.UTILITIES, ("EDF", "ENGIE", "TOTALENERGIES ELEC", "VEOLIA", "SUEZ", "EAU DE PARIS")),
    (Category.TELECOM, ("FREE MOBILE", "FREE TELECOM", "ORANGE", "SFR", "BOUYGUES TEL", "SOSH", "RED BY")),
    (
        Category.SUBSCRIPTIONS,
        (
            "SPOTIFY",
            "NETFLIX",
            "DISNEY",
            "ANTHROPIC",
            "OPENAI",
            "BASIC-FIT",
            "BASIC FIT",
            "CANAL",
            "DEEZER",
            "ICLOUD",
        ),
    ),
    (Category.FUEL, ("TOTALENERGIES", "TOTAL ", "SHELL", "ESSO", "BP ", "STATION")),
    (
        Category.TRANSPORT,
        ("RATP", "SNCF", "NAVIGO", "UBER", "LIME", "BOLT", "TIER ", "VELIB", "TGV", "OUIGO", "BLABLACAR"),
    ),
    (
        Category.GROCERIES,
        ("CARREFOUR", "MONOPRIX", "LIDL", "FRANPRIX", "PICARD", "AUCHAN", "LECLERC", "INTERMARCHE", "CASINO"),
    ),
    (
        Category.RESTAURANTS,
        ("MCDONALD", "DELIVEROO", "UBER EATS", "BIG MAMMA", "PAUL", "BURGER", "PIZZA", "SUSHI", "RESTAURANT"),
    ),
    (Category.HEALTH, ("PHARMACIE", "DOCTOLIB", "MEDECIN", "DENTISTE", "OPTIQUE", "MUTUELLE")),
    (Category.TRAVEL, ("AIR FRANCE", "AIRBNB", "BOOKING", "RYANAIR", "EASYJET", "HOTEL", "TRANSAVIA")),
    (Category.SHOPPING, ("AMAZON", "AMZN", "ZARA", "FNAC", "DECATHLON", "IKEA", "H&M", "UNIQLO", "DARTY")),
]

# "UBER" must not swallow "UBER EATS": order the restaurant check first for that pair.
_PRIORITY_OVERRIDES: list[tuple[str, Category]] = [("UBER EATS", Category.RESTAURANTS)]


def categorize_by_rule(raw_description: str, merchant: str | None = None) -> Category | None:
    """Return the category if a rule matches, otherwise None (the model takes over)."""
    haystack = f"{raw_description} | {merchant or ''}".upper()
    for needle, cat in _PRIORITY_OVERRIDES:
        if needle in haystack:
            return cat
    for cat, needles in RULES:
        if any(n in haystack for n in needles):
            return cat
    return None
