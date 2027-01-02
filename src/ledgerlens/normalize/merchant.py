"""Merchant normalisation.

Bank descriptors are noisy: `CB CARREFOUR MARKET 12/03 PARIS`, `PAYPAL *SPOTIFY`,
`FACTURE CARTE DU 120326 MONOPRIX BOULOGNE B CARTE 4412`. The goal of this module is a stable,
human-readable merchant name, which is what the categoriser reads and the UI shows. The detectors group on
`merchant_key`, which also ignores how that name is spaced, punctuated and numbered.

The approach is deterministic and explainable on purpose: a short list of regexes that strip
payment-rail prefixes, dates, card numbers, references and cities, then a title-cased result.
A learned normaliser can come later; it will be evaluated against this one.
"""

from __future__ import annotations

import re
import unicodedata

RAIL_PREFIXES = re.compile(
    r"^(?:"
    r"CB|CARTE(?:\s+X?\d{4})?|PAIEMENT\s+CB(?:\s+\d{4})?|PAIEMENT\s+PAR\s+CARTE(?:\s+X?\d{4})?|FACTURE\s+CARTE\s+DU\s+\d{6}|"
    r"PRLV\s+SEPA|PRELEVEMENT(?:\s+SEPA)?|VIR(?:EMENT)?(?:\s+SEPA|\s+PERMANENT|\s+INST)?|"
    r"CARD[\s_]+PAYMENT|TRANSFER(?:\s+(?:PAYMENT\s+)?(?:TO|FROM))?|TOPUP|EXCHANGE|ATM"
    r")\b\s*",
    re.IGNORECASE,
)
WRAPPERS = re.compile(
    r"^(?:PAYPAL|SUMUP|STRIPE|SQ|IZ|ZETTLE|AMZN\s*MKTP|GOOGLE|APPLE\.COM/BILL)\s*\*\s*", re.IGNORECASE
)
DATES = re.compile(r"\b(?:\d{2}[/.-]\d{2}(?:[/.-]\d{2,4})?|\d{6}|\d{8})\b")
# Wise writes sentences, not descriptors. The words around the merchant are fixed.
WISE_SENTENCE = re.compile(
    r"^(?:Card transaction of (?:[\d.,]+ )?[A-Z]{3} issued by|Sent money to|Received money from)\s+"
    r"(?P<who>.+?)(?:\s+with reference\b.*)?$",
    re.IGNORECASE,
)
WISE_FEE = re.compile(r"^Wise Charges for:.*$", re.IGNORECASE)
CARD_TAIL = re.compile(r"\bCB\*\d{4}\b|\bCARTE\s+X?\d{4}\b|\bX{2,}\d{4}\b", re.IGNORECASE)
REFERENCES = re.compile(r"\b(?:REF|ID|ECH|RUM|MANDAT)\b.*$", re.IGNORECASE)
LONG_NUMBERS = re.compile(r"\b\d{5,}\b")
TRAILING_COUNTRY = re.compile(r"\s+(?:FR|FRA|GB|DE|ES|IT|NL|IE|LU|US)\s*$", re.IGNORECASE)
CITIES = re.compile(
    r"\s+(?:PARIS(?:\s*\d{1,2})?|BOULOGNE\s*B(?:ILLANCOURT)?|ISSY\s+LES\s+MLX|LYON|NANTES|LILLE|MARSEILLE|"
    r"TOULOUSE|BORDEAUX|NICE|RENNES|LONDON|DUBLIN|AMSTERDAM)\b.*$",
    re.IGNORECASE,
)
MULTI_SPACE = re.compile(r"\s+")
KEEP_UPPER = {"EDF", "RATP", "SNCF", "ACME", "SAS", "EURL", "KFC", "BNP", "HSBC", "ING", "TGV", "RER"}


def strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def _title(word: str) -> str:
    if word.upper() in KEEP_UPPER:
        return word.upper()
    if "-" in word:
        return "-".join(_title(p) for p in word.split("-"))
    if "'" in word:
        head, _, tail = word.partition("'")
        return f"{head.capitalize()}'{tail.lower() if len(tail) <= 1 else tail.capitalize()}"
    return word.capitalize()


def normalize_merchant(raw_description: str) -> str:
    """Return a stable merchant key for a raw bank descriptor.

    >>> normalize_merchant("CB CARREFOUR MARKET 12/03 PARIS")
    'Carrefour Market'
    >>> normalize_merchant("PAYPAL *SPOTIFY")
    'Spotify'
    >>> normalize_merchant("PRLV SEPA FREE MOBILE REF 12345678")
    'Free Mobile'
    """
    s = strip_accents(raw_description).strip()
    s = WISE_FEE.sub("Wise", s)
    s = WISE_SENTENCE.sub(r"\g<who>", s)
    s = RAIL_PREFIXES.sub("", s)
    s = WRAPPERS.sub("", s)
    s = CARD_TAIL.sub(" ", s)
    s = REFERENCES.sub("", s)
    s = DATES.sub(" ", s)
    s = LONG_NUMBERS.sub(" ", s)
    s = CITIES.sub("", s)
    s = TRAILING_COUNTRY.sub("", s)
    s = re.sub(r"[*_#|]", " ", s)
    s = MULTI_SPACE.sub(" ", s).strip(" -.,")
    if not s:
        return "Unknown"
    return " ".join(_title(w) for w in s.split(" "))


MIN_KEY_LETTERS = 3


def merchant_key(merchant: str) -> str:
    """What two spellings of one shop have in common: the letters of its normalised name.

    Spaces and punctuation go because PayPal and Stripe glue the words, digits because they are a store or an
    order number far more often than a part of the name. This is for grouping only, never for display. With
    fewer than three letters left (`3M`, `Q8`) the digits stay: they are most of the name.

    >>> merchant_key("SNCF Connect") == merchant_key("Sncfconnect")
    True
    >>> merchant_key("Wal-Mart 0137") == merchant_key("Wal-Mart 4241")
    True
    """
    folded = merchant.casefold()
    letters = "".join(c for c in folded if c.isalpha())
    if len(letters) >= MIN_KEY_LETTERS:
        return letters
    return "".join(c for c in folded if c.isalnum()) or folded
