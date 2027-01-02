import pytest

from ledgerlens.normalize.merchant import merchant_key, normalize_merchant


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("CB CARREFOUR MARKET 12/03 PARIS", "Carrefour Market"),
        ("CARTE X4412 03/02 MCDONALD'S PARIS 15", "Mcdonald's"),
        ("PAIEMENT CB 1203 LIDL", "Lidl"),
        ("FACTURE CARTE DU 120326 MONOPRIX BOULOGNE B CARTE 4412", "Monoprix"),
        ("PAYPAL *SPOTIFY", "Spotify"),
        ("SUMUP  *PAUL", "Paul"),
        ("STRIPE *ANTHROPIC PARIS", "Anthropic"),
        ("PRLV SEPA FREE MOBILE REF 12345678", "Free Mobile"),
        ("PRELEVEMENT EDF ECH 05/02/2026 ID 88112233", "EDF"),
        ("VIR PERMANENT LIVRET A EPARGNE", "Livret A Epargne"),
        ("UBER EATS PARIS FR", "Uber Eats"),
        ("CARD PAYMENT Tesco Stores London GB", "Tesco Stores"),
        ("CARD_PAYMENT Tesco Stores", "Tesco Stores"),  # Revolut's type column, older exports
        ("DÉCATHLON*88123456", "Decathlon"),
        ("   ", "Unknown"),
    ],
)
def test_normalize_merchant(raw: str, expected: str) -> None:
    assert normalize_merchant(raw) == expected


def test_same_merchant_different_noise_maps_to_one_key() -> None:
    variants = [
        "CB CARREFOUR MARKET 12/03 PARIS",
        "CARTE X1234 28/04 CARREFOUR MARKET LYON",
        "FACTURE CARTE DU 010526 CARREFOUR MARKET NANTES CARTE 9999",
        "CARREFOUR MARKET ISSY LES MLX FR",
    ]
    assert len({normalize_merchant(v) for v in variants}) == 1


@pytest.mark.parametrize(
    ("one", "other"),
    [
        ("SNCF Connect", "Sncfconnect"),
        ("Mcdonald's", "Mcdonalds"),
        ("Basic-Fit", "Basicfit"),
        ("Wal-Mart 0137", "Wal-Mart 4241"),
        ("UPS 000000y059y3394", "UPS 000000y059y3444"),
    ],
)
def test_spellings_of_one_merchant_share_a_key(one: str, other: str) -> None:
    assert merchant_key(one) == merchant_key(other)


@pytest.mark.parametrize(
    ("one", "other"),
    [
        ("Uber", "Uber Eats"),
        ("3M", "M6"),  # too few letters: the digits are most of the name
        ("1001", "1664"),
        ("Carrefour Market", "Carrefourma"),  # cut off: a known limit, see evals/merchant_key_eval.py
    ],
)
def test_different_names_keep_their_own_key(one: str, other: str) -> None:
    assert merchant_key(one) != merchant_key(other)


def test_a_name_without_letters_or_digits_still_has_a_key() -> None:
    assert merchant_key("@") == "@"
