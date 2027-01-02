"""Score the unusual-amount detector on real card purchases, then on the synthetic labels.

    python evals/anomaly_eval.py                    # downloads 32 MB once
    python evals/anomaly_eval.py --synthetic-only   # offline, what CI runs

Real data: the 2014 purchasing-card lines of Oklahoma State University, public records of the State of
Oklahoma, in the copy published on GitHub by CrawlerMarv for an audit case study, where cardholder names
are replaced by codes. Pinned by commit and checksum, kept in `data/raw/` (ignored by git), never
committed. It was not compared with the state's own file.

Nobody labelled these lines, so two things are measured, and neither is a precision:

- the share of real purchases that raise an alert: the reading load, whatever the alerts are worth;
- the share of purchases that would raise one if their amount were multiplied by 3, 5 or 10.

Every other method gets the threshold that raises as many alerts as ours on one half of the cardholders,
and all are scored on the other half. The method and its 2.5 ratio were chosen on the first half too.
Writes `evals/results/anomaly_eval.{json,md}`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import sqlite3
import urllib.request
from collections import defaultdict
from collections.abc import Callable, Sequence
from pathlib import Path

import numpy as np

from ledgerlens.anomaly.amounts import MIN_HISTORY, MIN_RATIO, find_amount_alerts, usual_highs
from ledgerlens.normalize.merchant import merchant_key, normalize_merchant
from ledgerlens.schema import Transaction
from ledgerlens.synth.generate import generate

RESULTS = Path(__file__).parent / "results"
DATA = Path("data/raw/osu/pcards.db")
SOURCE = (
    "https://raw.githubusercontent.com/CrawlerMarv/osu-pcard-audit-tool/"
    "08881330e36bf341fbe3e50f5d331f51f83785ee/data/pcards.db"
)
SHA256 = "7dabb5ff3d6d057e0602844c33c4bd3b7efd845fc4a5a78f68e4c6af190fd7d6"

MULTIPLIERS = (3, 5, 10)
OURS = "ratio to the usual high (ours)"
SPREAD_FLOOR = math.log(1.1)  # without one, a subscription that never changes has a spread of zero
SYNTHETIC_SEEDS = range(100, 120)

Groups = list[np.ndarray]  # one array of amounts per (cardholder, merchant)


def usual_high_ratio(amount: float, others: np.ndarray) -> float:
    """The library's own function, so that what is scored is what runs."""
    return amount / float(usual_highs([amount, *others])[0])


def robust_z(amount: float, others: np.ndarray) -> float:
    """Median and MAD of the other log amounts: the textbook choice, and the original plan."""
    logs = np.log(others)
    centre = np.median(logs)
    return (math.log(amount) - centre) / max(1.4826 * np.median(np.abs(logs - centre)), SPREAD_FLOOR)


def plain_z(amount: float, others: np.ndarray) -> float:
    """Mean and standard deviation of the other log amounts."""
    logs = np.log(others)
    return (math.log(amount) - logs.mean()) / max(logs.std(ddof=1), SPREAD_FLOOR)


Method = Callable[[float, np.ndarray], float]
METHODS: dict[str, Method] = {
    OURS: usual_high_ratio,
    "z-score on log amounts": plain_z,
    "robust z-score on log amounts (MAD)": robust_z,
    "ratio to the median": lambda amount, others: amount / np.median(others),
    "amount alone, merchant ignored": lambda amount, others: amount,
}


def fetch(path: Path) -> Path:
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(SOURCE, timeout=120) as response:
            path.write_bytes(response.read())
    if hashlib.sha256(path.read_bytes()).hexdigest() != SHA256:
        raise ValueError(f"{path} does not match the pinned checksum: delete it and run again")
    return path


def half(cardholder: str) -> int:
    """0: where choices are made. 1: where they are scored."""
    return int(hashlib.sha256(cardholder.encode()).hexdigest(), 16) % 2


def load_groups(path: Path, which: int) -> tuple[Groups, int, int]:
    """Purchases of one half, grouped the way the detector groups them, with counts of lines and people."""
    with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as db:
        rows = db.execute("SELECT FullName, Vendor, Amount FROM pcards WHERE Amount > 0 ORDER BY rowid")
        kept = [r for r in rows if half(r[0]) == which]
    groups: dict[tuple[str, str], list[float]] = defaultdict(list)
    for name, vendor, amount in kept:
        groups[(name, merchant_key(normalize_merchant(vendor)))].append(round(amount, 2))
    enough = [np.array(g) for g in groups.values() if len(g) > MIN_HISTORY]
    return enough, len(kept), len({r[0] for r in kept})


def scores(groups: Groups, method: Method, times: float = 1, earlier_spike: bool = False) -> np.ndarray:
    """Score of every line if its own amount were multiplied by `times`, optionally with another purchase
    at the same merchant already ten times too high."""
    rng = random.Random(0)
    out = []
    for x in groups:
        for i, amount in enumerate(x):
            others = np.delete(x, i)
            if earlier_spike:
                others[rng.randrange(len(others))] *= 10
            out.append(method(amount * times, others))
    return np.array(out)


def real_eval(path: Path) -> dict:
    choice, _, _ = load_groups(path, 0)
    test, n_lines, n_people = load_groups(path, 1)
    n_checked = sum(len(x) for x in test)
    target_rate = float(np.mean(scores(choice, METHODS[OURS]) >= MIN_RATIO))

    methods = {}
    for name, method in METHODS.items():
        threshold = MIN_RATIO
        if name != OURS:
            threshold = float(np.quantile(scores(choice, method), 1 - target_rate))

        def share(
            times: float = 1, earlier: bool = False, method: Method = method, cut: float = threshold
        ) -> float:
            return round(float(np.mean(scores(test, method, times, earlier) >= cut)), 4)

        methods[name] = {
            "threshold": round(threshold, 2),
            "alert_rate": share(),
            "caught": {f"x{k}": share(k) for k in MULTIPLIERS},
            "caught_after_earlier_spike": {f"x{k}": share(k, True) for k in MULTIPLIERS},
        }
    alerts = int(np.sum(scores(test, METHODS[OURS]) >= MIN_RATIO))
    return {
        "cardholders": n_people,
        "purchases": n_lines,
        "with_enough_history": n_checked,
        "share_with_enough_history": round(n_checked / n_lines, 4),
        "alerts": alerts,
        "alerts_per_cardholder_per_year": round(alerts / n_people, 2),
        "methods": methods,
    }


def synthetic_eval(seeds: Sequence[int]) -> dict:
    """Labelled spikes over whole generated years. Amounts there never leave a fixed range per merchant,
    so the absence of false alerts says little."""
    spikes = found = alerts = lines = 0
    for seed in seeds:
        rows = generate(months=12, seed=seed)
        txs = [
            Transaction(id=str(i), booked_at=r.booked_at, amount=r.amount, raw_description=r.raw_description)
            for i, r in enumerate(rows)
        ]
        flagged = {int(a.transaction.id) for a in find_amount_alerts(txs).alerts}
        labelled = {i for i, r in enumerate(rows) if r.anomaly == "amount_spike"}
        spikes += len(labelled)
        found += len(labelled & flagged)
        alerts += len(flagged)
        lines += len(rows)
    return {
        "years": len(seeds),
        "lines": lines,
        "spikes": spikes,
        "alerts": alerts,
        "found": found,
        "recall": round(found / spikes, 3),
        "precision": round(found / alerts, 3),
    }


def to_markdown(report: dict) -> str:
    real, synth = report["real"], report["synthetic"]
    head = " | ".join(f"x{k}" for k in MULTIPLIERS)
    lines = [
        "# Unusual amounts",
        "",
        "Generated by `evals/anomaly_eval.py`. Do not edit by hand.",
        "",
        "## Real card purchases, 2014",
        "",
        f"{real['cardholders']:,} cardholders not used for any choice, {real['purchases']:,} purchases. "
        f"{real['with_enough_history']:,} ({real['share_with_enough_history']:.1%}) have at least "
        f"{MIN_HISTORY} others by the same person at the same merchant; the rest cannot be checked.",
        "",
        "Alerts: share of the checked purchases, as they are. Caught: share that would raise an alert if "
        "the amount were multiplied. Last columns: the same when another purchase there is already 10 "
        "times too high.",
        "",
        f"| method | threshold | alerts | {head} | {head} |",
        "|---|---:|---:|" + "---:|" * (2 * len(MULTIPLIERS)),
    ]
    for name, m in real["methods"].items():
        caught = [f"{v:.1%}" for v in (*m["caught"].values(), *m["caught_after_earlier_spike"].values())]
        lines.append(f"| {name} | {m['threshold']} | {m['alert_rate']:.1%} | {' | '.join(caught)} |")
    lines += [
        "",
        f"Ours raises {real['alerts']} alerts, {real['alerts_per_cardholder_per_year']} per cardholder "
        "over the year. The lines carry no label, so how many of them deserve one is unknown.",
        "",
        "## Synthetic labels",
        "",
        f"{synth['years']} generated years, {synth['lines']:,} lines, {synth['spikes']} labelled spikes "
        f"(6 to 15 times a normal amount): {synth['found']} found (recall {synth['recall']}), "
        f"{synth['alerts']} alerts (precision {synth['precision']}). The generator keeps every normal "
        "amount inside a fixed range, so this precision will not hold on a real statement.",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--data", default=str(DATA))
    p.add_argument("--synthetic-only", action="store_true", help="no download, nothing written")
    p.add_argument("--out-dir", default=str(RESULTS))
    a = p.parse_args(argv)

    synthetic = synthetic_eval(SYNTHETIC_SEEDS)
    print("synthetic:", json.dumps(synthetic))
    if a.synthetic_only:
        return
    report = {"real": real_eval(fetch(Path(a.data))), "synthetic": synthetic}
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "anomaly_eval.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    (out / "anomaly_eval.md").write_text(to_markdown(report), encoding="utf-8")
    print(to_markdown(report))


if __name__ == "__main__":
    main()
