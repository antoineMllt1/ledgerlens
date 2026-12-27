"""Public training data: real card transactions of the State of Delaware.

Source: "State Employee Credit Card Transactions" (public domain,
https://data.delaware.gov/d/nurt-5rqw): the descriptor as printed by the card network and the category
the network has on file for the merchant. The portal export is 277 MB, so this uses the extract
published by Surya Parida with his EmbeddingGemma experiment, pinned by commit and checksum: 154,361
distinct descriptors from before 2025-09-04, and 20,000 transactions drawn at random after that date.
The first file trains the default model, the second is only ever used to score it
(`evals/public_benchmark.py`).

Network categories are mapped to LedgerLens categories by `MAPPING`, written before any score was
looked at. A network category that fits two LedgerLens categories, or none, is left out rather than
forced.

`fetch` is the only network call in LedgerLens. It downloads this data and sends nothing.
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import io
import urllib.request
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path

from ledgerlens.normalize.merchant import normalize_merchant
from ledgerlens.schema import Category, Transaction

DEFAULT_DATA_DIR = Path("data/raw/delaware")
PAST = "reference.csv.gz"
LATER = "queries.csv.gz"
SOURCE = (
    "https://raw.githubusercontent.com/Surya-sourav/EmbeddingGemma-2ReliabilityOnTransaction_Categorization/"
    "76ca6303dacf60653b7a92b39ab0257758550656/results_and_data/data/"
)
SHA256 = {
    "reference.csv.gz": "ec1801bb640579698e3d7ace18fe911186135d3956c37b21baa0b41b5bdea93c",
    "queries.csv.gz": "84071d4ee7ad0e235c44ad92ede00ba8e96e26ae4a705b728c59575eaa37c5f1",
}

# Left out on purpose, because one network category covers two of ours: "travel" (Amtrak, Expedia and
# the metro), "discount stores", "wholesale clubs" and "variety stores" (groceries and everything else),
# "cable satellite..." (Verizon and Netflix), software and digital goods (shopping or subscriptions).
MAPPING: dict[Category, tuple[str, ...]] = {
    Category.GROCERIES: (
        "grocery stores supermarkets",
        "misc food store convenience mrkt splty vendng macs",
        "candy nut confectionery stores",
        "dairy products stores",
        "freezer locker meat provisioners",
    ),
    Category.RESTAURANTS: (
        "eating places restaurants",
        "fast food restaurants",
        "bar lounge disco nightclub tavern alcoholic drinks",
        "caterers",
        "bakeries",  # like Paul in the rules
    ),
    Category.TRANSPORT: (
        "automobile parking lots and garages",
        "bridge and road fees tolls",
        "transportation services not elsewhere classified",
    ),
    Category.FUEL: ("service stations with or without ancillary service", "fuel dispenser automated"),
    Category.UTILITIES: ("utlts elctrc gas heating oil sanitary water",),
    Category.TELECOM: (
        "telecom incl prepaid recurring phone svcs",
        "telecommunication equipment incl telephone sales",
    ),
    Category.HEALTH: (
        "drug stores pharmacies",
        "doctors not elsewhere classified",
        "dentists orthodontists",
        "health practitioners medical srvcs not elsewhere",
        "hospitals",
        "medical and dental laboratories",
        "opticians optical goods eyeglasses",
        "optometrists ophthalmologists",
        "chiropractors",
        "chiropodists podiatrists",
    ),
    Category.TRAVEL: ("airline", "lodging", "car rental"),
    Category.SHOPPING: (
        "book stores",  # where the network files Amazon Marketplace
        "stationery office supplies printing writing pap",
        "office school supply and stationery stores",
        "miscellaneous and specialty retail stores",
        "miscellaneous general merchandise",
        "department stores",
        "electronic sales",
        "home supply warehouse stores",
        "hardware stores",
        "glass paint wallpaper stores",
        "lawn and garden supply stores",
        "household appliance stores",
        "equip furniture home furnshngs strs excpt appl",
        "miscellaneous house furnishing specialty shops",
        "family clothing stores",
        "mens and womens clothing stores",
        "mens and boys clothing and accessories stores",
        "womens ready to wear stores",
        "womens accessory and specialty stores",
        "childrens and infants wear stores",
        "accessory and apparel stores miscellaneous",
        "sports apparel riding apparel stores",
        "shoe stores",
        "sporting goods stores",
        "game toy and hobby shops",
        "artist supply stores craft shops",
        "gift card novelty and souvenir shops",
        "music stores instruments pianos sheet music",
        "camera and photographic supply stores",
        "cosmetic stores",
        "florists",
        "pet shops pet foods and supplies",
    ),
}
TO_CATEGORY = {network: ours for ours, names in MAPPING.items() for network in names}


@dataclass(frozen=True)
class Row:
    descriptor: str
    network_category: str
    merchant: str
    """Merchant name derived by the extract's author, used only to tell seen from unseen."""

    @property
    def truth(self) -> Category | None:
        return TO_CATEGORY.get(self.network_category)


def fetch(name: str, folder: Path) -> list[Row]:
    """Read one file of the extract, downloading it once. A changed file is an error, not a new score."""
    path = folder / name
    if not path.exists():
        folder.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(SOURCE + name, timeout=60) as response:
            path.write_bytes(response.read())
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != SHA256[name]:
        raise ValueError(f"{path} does not match the pinned checksum: delete it and run again")
    text = io.StringIO(gzip.decompress(data).decode("utf-8"), newline="")
    return [Row(r["descriptor"], r["category"], r["merchant"]) for r in csv.DictReader(text)]


def one_per_merchant(rows: Sequence[Row]) -> list[Row]:
    """Keep one descriptor per (merchant, category): Amazon alone has tens of thousands of order codes."""
    kept: dict[tuple[str, Category | None], Row] = {}
    for row in rows:
        kept.setdefault((row.merchant, row.truth), row)
    return list(kept.values())


def to_transactions(rows: Sequence[Row], amount: Decimal = Decimal("-30")) -> list[Transaction]:
    """The extract has no amount and no day for past rows, so both are constant: text is all there is."""
    day = date(2026, 1, 15)
    return [
        Transaction(
            id=str(i),
            booked_at=day,
            amount=amount,
            currency="USD",
            raw_description=r.descriptor,
            merchant=normalize_merchant(r.descriptor),
        )
        for i, r in enumerate(rows)
    ]
