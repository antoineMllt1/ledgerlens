"""Synthetic transaction generator.

Real bank data cannot be published, so LedgerLens ships with a generator that produces
realistic European card and SEPA descriptors with ground-truth labels. The output is used
for the bundled sample, the test-suite and the first training run. Every run with the same
seed produces the same file.

Realism comes from three things: a merchant catalogue with category labels and typical
amounts, descriptor templates copied from real bank export conventions (card prefixes,
dates stuck in the string, PayPal and Stripe wrappers, SEPA references), and a small share of
injected anomalies (duplicate charges, out-of-pattern amounts, unknown merchants) that are
labelled so the anomaly detector can be evaluated.
"""

from __future__ import annotations

import csv
import random
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from ledgerlens.schema import Category

# (display name, category, typical amount range, monthly frequency weight)
MERCHANTS: list[tuple[str, Category, tuple[float, float], float]] = [
    ("Carrefour Market", Category.GROCERIES, (8, 95), 6),
    ("Monoprix", Category.GROCERIES, (6, 70), 4),
    ("Lidl", Category.GROCERIES, (10, 60), 3),
    ("Franprix", Category.GROCERIES, (4, 35), 4),
    ("Picard", Category.GROCERIES, (12, 60), 1),
    ("McDonald's", Category.RESTAURANTS, (7, 24), 2),
    ("Big Mamma", Category.RESTAURANTS, (25, 90), 0.5),
    ("Deliveroo", Category.RESTAURANTS, (14, 45), 2),
    ("Uber Eats", Category.RESTAURANTS, (12, 40), 2),
    ("Paul", Category.RESTAURANTS, (3, 15), 3),
    ("RATP", Category.TRANSPORT, (2.15, 86.4), 5),
    ("SNCF Connect", Category.TRANSPORT, (15, 140), 0.8),
    ("Uber", Category.TRANSPORT, (8, 45), 1.5),
    ("Lime", Category.TRANSPORT, (2, 9), 1),
    ("TotalEnergies", Category.FUEL, (35, 95), 1.2),
    ("Shell", Category.FUEL, (30, 90), 0.6),
    ("Foncia Loyer", Category.HOUSING, (850, 1450), 1),
    ("EDF", Category.UTILITIES, (45, 140), 1),
    ("Veolia Eau", Category.UTILITIES, (20, 60), 0.3),
    ("Free Mobile", Category.TELECOM, (2, 20), 1),
    ("Orange", Category.TELECOM, (29, 55), 1),
    ("Spotify", Category.SUBSCRIPTIONS, (10.99, 10.99), 1),
    ("Netflix", Category.SUBSCRIPTIONS, (13.49, 13.49), 1),
    ("Anthropic", Category.SUBSCRIPTIONS, (20, 20), 1),
    ("Basic-Fit", Category.SUBSCRIPTIONS, (29.99, 29.99), 1),
    ("Amazon", Category.SHOPPING, (9, 180), 3),
    ("Zara", Category.SHOPPING, (20, 120), 0.8),
    ("Fnac", Category.SHOPPING, (15, 400), 0.6),
    ("Decathlon", Category.SHOPPING, (10, 150), 0.5),
    ("Pharmacie du Centre", Category.HEALTH, (5, 60), 1),
    ("Doctolib", Category.HEALTH, (25, 80), 0.4),
    ("Air France", Category.TRAVEL, (90, 450), 0.2),
    ("Airbnb", Category.TRAVEL, (120, 600), 0.2),
    ("Booking.com", Category.TRAVEL, (80, 350), 0.2),
]

DESCRIPTOR_TEMPLATES = [
    "CB {MERCHANT} {DD}/{MM} {CITY}",
    "CARTE X{LAST4} {DD}/{MM} {MERCHANT} {CITY}",
    "PAIEMENT CB {DDMM} {MERCHANT}",
    "FACTURE CARTE DU {DDMMYY} {MERCHANT} {CITY} CARTE {LAST4}",
    "{MERCHANT_UPPER} {CITY} FR",
    "PAYPAL *{MERCHANT_COMPACT}",
    "SUMUP  *{MERCHANT_UPPER}",
    "STRIPE *{MERCHANT_COMPACT} PARIS",
    "{MERCHANT_UPPER}*{REF}",
]
SEPA_TEMPLATES = [
    "PRLV SEPA {MERCHANT_UPPER} REF {REF}",
    "PRELEVEMENT {MERCHANT_UPPER} ECH {DD}/{MM}/{YYYY} ID {REF}",
]
CITIES = ["PARIS", "BOULOGNE B", "ISSY LES MLX", "LYON", "NANTES", "LILLE", "PARIS 15", "MARSEILLE"]
RECURRING = {Category.HOUSING, Category.UTILITIES, Category.TELECOM, Category.SUBSCRIPTIONS}
UNKNOWN_MERCHANTS = ["SAS LUMIVERT", "EURL KB SERVICES", "WEBSHOP 4471", "TRANSACT INTL", "QR PAY 88123"]

CSV_COLUMNS = [
    "booked_at",
    "amount",
    "currency",
    "raw_description",
    "account",
    "true_merchant",
    "true_category",
    "anomaly",
]


@dataclass
class SynthRow:
    booked_at: date
    amount: Decimal
    raw_description: str
    true_merchant: str
    true_category: Category
    anomaly: str  # "" or a label such as "duplicate", "amount_spike", "unknown_merchant"
    account: str = "main"
    currency: str = "EUR"

    def as_record(self) -> dict[str, str]:
        return {
            "booked_at": self.booked_at.isoformat(),
            "amount": f"{self.amount:.2f}",
            "currency": self.currency,
            "raw_description": self.raw_description,
            "account": self.account,
            "true_merchant": self.true_merchant,
            "true_category": self.true_category.value,
            "anomaly": self.anomaly,
        }


def _descriptor(rng: random.Random, merchant: str, cat: Category, day: date) -> str:
    template = rng.choice(SEPA_TEMPLATES if cat in RECURRING and rng.random() < 0.7 else DESCRIPTOR_TEMPLATES)
    compact = "".join(ch for ch in merchant if ch.isalnum())[:11].upper()
    return template.format(
        MERCHANT=merchant.upper() if rng.random() < 0.8 else merchant,
        MERCHANT_UPPER=merchant.upper(),
        MERCHANT_COMPACT=compact,
        CITY=rng.choice(CITIES),
        DD=f"{day.day:02d}",
        MM=f"{day.month:02d}",
        YYYY=day.year,
        DDMM=f"{day.day:02d}{day.month:02d}",
        DDMMYY=f"{day.day:02d}{day.month:02d}{day.year % 100:02d}",
        LAST4=rng.randint(1000, 9999),
        REF=rng.randint(10_000_000, 99_999_999),
    )


def _amount(rng: random.Random, lo: float, hi: float) -> Decimal:
    if lo == hi:
        return Decimal(f"{lo:.2f}")
    # log-uniform so small tickets dominate, as in real ledgers
    import math

    value = math.exp(rng.uniform(math.log(lo), math.log(hi)))
    return Decimal(f"{value:.2f}")


def generate(
    months: int = 6, seed: int = 42, start: date | None = None, anomaly_rate: float = 0.03
) -> list[SynthRow]:
    """Return a chronologically sorted list of synthetic rows with labels."""
    rng = random.Random(seed)
    start = start or date(2026, 1, 1)
    rows: list[SynthRow] = []

    for m in range(months):
        month_start = (start.replace(day=1) + timedelta(days=32 * m)).replace(day=1)
        next_month = (month_start + timedelta(days=32)).replace(day=1)
        days_in_month = (next_month - month_start).days

        # Salary and a transfer to savings each month
        pay_day = month_start + timedelta(days=min(27, days_in_month - 1))
        rows.append(
            SynthRow(
                pay_day, Decimal("2850.00"), "VIR SEPA SALAIRE ACME SAS", "ACME SAS", Category.INCOME, ""
            )
        )
        rows.append(
            SynthRow(
                pay_day + timedelta(days=1),
                Decimal("-400.00"),
                "VIR PERMANENT LIVRET A EPARGNE",
                "Livret A",
                Category.TRANSFERS,
                "",
            )
        )
        if rng.random() < 0.5:
            rows.append(
                SynthRow(
                    month_start + timedelta(days=rng.randint(0, days_in_month - 1)),
                    Decimal("-2.90"),
                    "COMMISSION INTERVENTION",
                    "Bank fees",
                    Category.FEES,
                    "",
                )
            )

        for merchant, cat, (lo, hi), weight in MERCHANTS:
            n = 1 if cat in RECURRING else max(0, round(rng.gauss(weight, weight * 0.4)))
            for _ in range(n):
                day = month_start + timedelta(days=rng.randint(0, days_in_month - 1))
                if cat in RECURRING:
                    day = month_start + timedelta(days=min(rng.randint(2, 8), days_in_month - 1))
                rows.append(
                    SynthRow(
                        day, -_amount(rng, lo, hi), _descriptor(rng, merchant, cat, day), merchant, cat, ""
                    )
                )

    # Inject labelled anomalies
    n_anom = max(3, int(len(rows) * anomaly_rate))
    for _ in range(n_anom):
        kind = rng.choice(["duplicate", "amount_spike", "unknown_merchant"])
        base = rng.choice([r for r in rows if r.amount < 0 and not r.anomaly])
        if kind == "duplicate":
            rows.append(
                SynthRow(
                    base.booked_at,
                    base.amount,
                    base.raw_description,
                    base.true_merchant,
                    base.true_category,
                    "duplicate",
                )
            )
        elif kind == "amount_spike":
            spike = (base.amount * Decimal(rng.randint(6, 15))).quantize(Decimal("0.01"))
            rows.append(
                SynthRow(
                    base.booked_at + timedelta(days=rng.randint(0, 3)),
                    spike,
                    _descriptor(rng, base.true_merchant, base.true_category, base.booked_at),
                    base.true_merchant,
                    base.true_category,
                    "amount_spike",
                )
            )
        else:
            name = rng.choice(UNKNOWN_MERCHANTS)
            day = base.booked_at + timedelta(days=rng.randint(0, 5))
            rows.append(
                SynthRow(
                    day,
                    -_amount(rng, 40, 900),
                    f"CB {name} {day.day:02d}/{day.month:02d} {rng.choice(CITIES)}",
                    name,
                    Category.OTHER,
                    "unknown_merchant",
                )
            )

    rows.sort(key=lambda r: (r.booked_at, r.raw_description))
    return rows


def write_csv(rows: list[SynthRow], path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        for r in rows:
            writer.writerow(r.as_record())
    return path
