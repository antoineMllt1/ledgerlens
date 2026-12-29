import pytest

from ledgerlens.normalize.merchant import normalize_merchant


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
