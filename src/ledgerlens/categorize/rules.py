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

On a bank transfer the counterparty is whoever owns the account, so a shop name is more likely a person
(Paul Durand) or an employer (a salary paid by Carrefour) than a purchase. There, the keywords of
`SHOP_CATEGORIES` are ignored, except the `ACTIVITIES` that say what was paid for. Purposes (`LOYER`,
`SALAIRE`) and companies that do get paid by transfer (`EDF`, `FONCIA`) match everywhere.

`transfers` is money that stays yours: savings, a Revolut pocket, a currency exchange. The rail alone
(`VIR PERMANENT`, `TRANSFER TO`) is never a reason to answer it. Money sent to a person can be a rent, a
gift or a plumber, and the line does not say which, so no rule labels it whatever the bank's wording.

`evals/rule_false_positives.py` measures what this buys on people's names, and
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
        ("LIVRET", "EPARGNE", "SAVINGS", "VIREMENT INTERNE", "TO POCKET", "EXCHANGED TO"),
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

# Checked first: "UBER" must not swallow "UBER EATS", nor "RENT" the car rental chains, nor a savings
# keyword the rent.
_PRIORITY_OVERRIDES: list[tuple[Category, tuple[str, ...]]] = [
    (Category.RESTAURANTS, ("UBER EATS*",)),
    (Category.TRAVEL, ("RENT A CAR*",)),
    (Category.HOUSING, ("LOYER*",)),
]

# Paid at a till, on a website or by direct debit, not by sending money to an account.
SHOP_CATEGORIES = frozenset(
    {
        Category.SUBSCRIPTIONS,
        Category.FUEL,
        Category.TRANSPORT,
        Category.GROCERIES,
        Category.RESTAURANTS,
        Category.TRAVEL,
        Category.SHOPPING,
    }
)
ACTIVITIES = frozenset({"PIZZA*", "SUSHI*", "RESTAURANT*", "HOTEL*", "RENT A CAR*"})

_TRANSFER = re.compile(
    r"^[\W\d]*(?:VIR|VIRT|VRT|VIREMENTS?|TRANSFER (?:PAYMENT )?(?:TO|FROM)"
    r"|SENT MONEY TO|RECEIVED MONEY FROM)\b"
)

# A bank whose name holds the word for savings: a loan instalment or a cash withdrawal there is neither.
_CAISSE_D_EPARGNE = re.compile(r"\bCAISSE (?:D\W?)?EPARGNE\b")


def is_transfer(raw_description: str) -> bool:
    """Whether the descriptor opens like a bank transfer. Direct debits (`PRLV`) are not transfers."""
    return _TRANSFER.match(strip_accents(raw_description).upper()) is not None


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


def _on_transfers(category: Category, keywords: Iterable[str]) -> list[str]:
    return [k for k in keywords if category not in SHOP_CATEGORIES or k in ACTIVITIES]


_ORDERED = _PRIORITY_OVERRIDES + RULES
_COMPILED = [(category, _pattern(keywords)) for category, keywords in _ORDERED]
_COMPILED_TRANSFER = [
    (category, _pattern(kept))
    for category, keywords in _ORDERED
    if (kept := _on_transfers(category, keywords))
]


def categorize_by_rule(
    raw_description: str, merchant: str | None = None, transfer: bool | None = None
) -> Category | None:
    """Return the category if a rule matches, otherwise None (the model takes over).

    `transfer` is what the bank says of the line; without it, the descriptor decides.
    """
    if transfer is None:
        transfer = is_transfer(raw_description)
    haystack = strip_accents(f"{raw_description} | {merchant or ''}").upper()
    haystack = _CAISSE_D_EPARGNE.sub("CAISSE", haystack)
    for category, pattern in _COMPILED_TRANSFER if transfer else _COMPILED:
        if pattern.search(haystack):
            return category
    return None
