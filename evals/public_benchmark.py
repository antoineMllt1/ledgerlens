"""Score the categoriser on real card transactions, for the first time on merchants nobody here wrote.

    python evals/public_benchmark.py

Source: State of Delaware, "State Employee Credit Card Transactions" (public domain,
https://data.delaware.gov/d/nurt-5rqw): the descriptor as printed by the card network and the category
the network has on file for the merchant. The portal export is 277 MB, so this uses the extract
published by Surya Parida with his EmbeddingGemma experiment, pinned by commit and checksum: 154,361
distinct descriptors from before 2025-09-04, and 20,000 transactions drawn at random after that date.
The files are downloaded to `data/raw/` (ignored by git) and never committed.

Network categories are mapped to LedgerLens categories by `MAPPING`, written before any score was
looked at. A network category that fits two LedgerLens categories, or none, is left out of the scores
rather than forced. Writes `evals/results/public_benchmark.{json,md}`.

What this does not measure: French descriptors, amounts (the extract has none), and the categories a
purchase card never shows (income, transfers, housing, fees, subscriptions).
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import math
import urllib.request
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path

from sklearn.metrics import f1_score

from ledgerlens.categorize.evaluate import UNLABELLED
from ledgerlens.categorize.model import CategoryModel
from ledgerlens.categorize.rules import categorize_by_rule
from ledgerlens.ingest.csv import read_csv
from ledgerlens.normalize.merchant import normalize_merchant
from ledgerlens.pipeline import normalize
from ledgerlens.schema import Category, Transaction

ROOT = Path(__file__).parents[1]
RESULTS = Path(__file__).parent / "results"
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
        raise SystemExit(f"{path} does not match the pinned checksum: delete it and run again")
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


def score(pred: Sequence[str], truth: Sequence[str]) -> dict[str, float | int]:
    """Accuracy counts an unlabelled row as wrong. `margin` is the 95 % normal half-width."""
    n = len(truth)
    if n == 0:
        raise ValueError("nothing to score")
    covered = sum(p != UNLABELLED for p in pred)
    correct = sum(p == t for p, t in zip(pred, truth, strict=True))
    accuracy = correct / n
    return {
        "n": n,
        "coverage": round(covered / n, 4),
        "accuracy": round(accuracy, 4),
        "margin": round(1.96 * math.sqrt(accuracy * (1 - accuracy) / n), 4),
        "precision_on_labelled": round(correct / covered, 4) if covered else 0.0,
        "macro_f1": round(
            float(f1_score(truth, pred, labels=sorted(set(truth)), average="macro", zero_division=0)), 4
        ),
    }


def best_constant(truth: Sequence[str]) -> dict[str, float | int]:
    label = Counter(truth).most_common(1)[0][0]
    return score([label] * len(truth), truth)


def rule_labels(txs: Sequence[Transaction]) -> list[str]:
    return [c.value if (c := categorize_by_rule(t.raw_description, t.merchant)) else UNLABELLED for t in txs]


def hybrid(rules: Sequence[str], model: Sequence[str]) -> list[str]:
    return [m if r == UNLABELLED else r for r, m in zip(rules, model, strict=True)]


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--data-dir", default=str(ROOT / "data" / "raw" / "delaware"))
    p.add_argument("--out-dir", default=str(RESULTS))
    a = p.parse_args(argv)

    past = fetch("reference.csv.gz", Path(a.data_dir))
    drawn = fetch("queries.csv.gz", Path(a.data_dir))
    known = {r.merchant for r in past}
    test = [r for r in drawn if r.truth is not None]
    truth = [r.truth.value for r in test if r.truth is not None]
    txs = to_transactions(test)
    train = [r for r in one_per_merchant(past) if r.truth is not None]

    sample = ROOT / "data" / "samples" / "synthetic.csv"
    with sample.open(newline="", encoding="utf-8") as f:
        sample_labels = [Category(r["true_category"]) for r in csv.DictReader(f)]
    synthetic = CategoryModel().fit(normalize(read_csv(sample, fmt="generic")), sample_labels)
    real = CategoryModel().fit(to_transactions(train), [r.truth for r in train if r.truth is not None])

    rules = rule_labels(txs)
    from_synthetic = [c.value for c, _ in synthetic.predict(txs)]
    from_real = [c.value for c, _ in real.predict(txs)]
    strategies = {
        "rules": rules,
        "model, synthetic training": from_synthetic,
        "hybrid, synthetic training (README default)": hybrid(rules, from_synthetic),
        "model, real training": from_real,
        "hybrid, real training": hybrid(rules, from_real),
    }
    unseen = [i for i, r in enumerate(test) if r.merchant not in known]
    groups = {"all transactions": list(range(len(test))), "merchants never seen before": unseen}
    # Baseline: the constant answer that would have done best on this very group.
    scores = {
        group: {"best constant answer": best_constant([truth[i] for i in idx])}
        | {name: score([pred[i] for i in idx], [truth[i] for i in idx]) for name, pred in strategies.items()}
        for group, idx in groups.items()
    }
    # The synthetic model has learned from amounts, so the constant used here could matter. Check it.
    by_amount = {
        amount: score([c.value for c, _ in synthetic.predict(to_transactions(test, Decimal(amount)))], truth)[
            "accuracy"
        ]
        for amount in ("-5", "-30", "-150")
    }

    # Rules claim confidence 1.0, so look at every row they label, mapped category or not.
    fired = Counter(
        (label, r.network_category, r.truth.value if r.truth else "not mapped")
        for r, label in zip(drawn, rule_labels(to_transactions(drawn)), strict=True)
        if label != UNLABELLED
    )
    misfires = [
        {"rule_says": label, "network_says": network, "maps_to": ours, "rows": n}
        for (label, network, ours), n in fired.most_common()
        if label != ours
    ]
    recall = {
        c: round(sum(p == c for p, t in zip(from_real, truth, strict=True) if t == c) / truth.count(c), 4)
        for c in sorted(set(truth))
    }

    report = {
        "test_rows": len(drawn),
        "test_rows_mapped": len(test),
        "test_rows_unseen_merchant": len(unseen),
        "train_descriptors": len(past),
        "train_rows": len(train),
        "class_counts": dict(Counter(truth).most_common()),
        "scores": scores,
        "synthetic_model_accuracy_by_constant_amount": by_amount,
        "real_model_recall_by_class": recall,
        "rule_rows_fired": sum(fired.values()),
        "rule_disagreements": misfires,
    }
    lines = [
        "# Public benchmark: real card transactions",
        "",
        f"{len(drawn):,} transactions drawn after 2025-09-04 · {len(test):,} with a mapped category · "
        f"{len(unseen):,} of them from a merchant absent from the past data. Real training: {len(train):,} "
        "rows, one per past merchant and category.",
        "",
        "`accuracy` counts an unlabelled row as wrong; ± is the 95 % margin.",
    ]
    for group, table in scores.items():
        lines += ["", f"## {group[0].upper()}{group[1:]} (n = {len(groups[group]):,})", ""]
        lines += [
            "| strategy | coverage | accuracy | precision when labelled | macro F1 |",
            "|---|---:|---:|---:|---:|",
        ]
        lines += [
            f"| {name} | {s['coverage']:.3f} | {s['accuracy']:.3f} ± {s['margin']:.3f} "
            f"| {s['precision_on_labelled']:.3f} | {s['macro_f1']:.3f} |"
            for name, s in table.items()
        ]
    lines += ["", "## Recall per class, model with real training, all transactions", ""]
    lines += ["| category | rows | recall |", "|---|---:|---:|"]
    lines += [f"| {c} | {n} | {recall[c]:.3f} |" for c, n in Counter(truth).most_common()]
    lines += ["", "## Where a rule and the card network disagree", ""]
    lines += [
        f"Rules label {sum(fired.values()):,} of the {len(drawn):,} transactions. Ten largest disagreements:",
        "",
    ]
    lines += ["| rule says | network says | mapped to | rows |", "|---|---|---|---:|"]
    lines += [
        f"| {m['rule_says']} | {m['network_says']} | {m['maps_to']} | {m['rows']} |" for m in misfires[:10]
    ]
    lines += [
        "",
        "Accuracy of the synthetic model when the constant amount is "
        + ", ".join(f"{k}: {v:.3f}" for k, v in by_amount.items())
        + ".",
    ]

    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "public_benchmark.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    (out / "public_benchmark.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
