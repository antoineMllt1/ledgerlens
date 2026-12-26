<p align="center">
  <img src="docs/banner.svg" alt="LedgerLens: every bank line, understood and audited" width="100%">
</p>

<p align="center">
  <a href="https://github.com/antoineMllt1/ledgerlens/actions/workflows/ci.yml"><img src="https://github.com/antoineMllt1/ledgerlens/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/Python-3.11%20%7C%203.12%20%7C%203.13-3776ab?logo=python&logoColor=white" alt="Python 3.11 to 3.13">
  <img src="https://img.shields.io/badge/tests-134-2ea44f" alt="134 tests">
  <img src="https://img.shields.io/badge/status-alpha-f59e0b" alt="Alpha">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue" alt="MIT license"></a>
</p>

# LedgerLens

Open-source transaction intelligence. LedgerLens takes a bank export and turns every line into
something you can act on: a clean merchant name, a category with a confidence and a *source*
(rule or model), and soon an anomaly score and a plain-language explanation from an agent that
only ever cites the ledger.

It is built in public, one increment a day. The plan is in [`ROADMAP.md`](ROADMAP.md), the history
in [`CHANGELOG.md`](CHANGELOG.md).

## What it does today

```
$ ledgerlens run data/samples/synthetic.csv --head 6
692 transactions · labelled by rule: 680, by model: 12, unlabelled: 0
2026-01-01     -10.09  groceries      1.00  Carrefour Market
2026-01-01     -27.83  restaurants    1.00  Deliveroo
2026-01-01     -31.66  groceries      1.00  Franprix
2026-01-02     -18.29  restaurants    1.00  Deliveroo
2026-01-02     -18.60  transport      1.00  RATP
2026-01-03    -100.44  transport      1.00  SNCF Connect
```

- **Ingest** OFX/QFX, QIF, a generic CSV or a CSV export from Revolut, N26, BoursoBank or Wise. The
  format is detected from the content, and what cannot be read with certainty is refused rather than
  guessed: an unknown CSV header, or a QIF whose dates fit both day/month and month/day. Amounts in
  `1 234,56`, `1,234.56`, `(12.00)` or `€ 40` all parse. Every line gets a stable id.
- **Merge** overlapping exports: `ledgerlens run jan-mar.csv feb-apr.csv` drops the weeks the two
  files share, and keeps identical lines that sit inside one file (those are real repeats, or
  duplicate charges for the anomaly work to catch).
- **Normalise** the merchant: `FACTURE CARTE DU 120326 MONOPRIX BOULOGNE B CARTE 4412` → `Monoprix`.
  Deterministic regexes, fully tested, so the same shop is always the same key.
- **Categorise** in two stages. Unambiguous keywords (salary, rent, EDF, Spotify…) are rules.
  Everything else goes to a linear model on character n-grams of the descriptor plus amount
  features. The model saves its held-out scorecard next to its weights.
- **Summarise** spend per category, as text or JSON.
- **Generate** realistic labelled synthetic statements, including injected anomalies, so the
  project can be developed and tested without anyone's real bank data.

## Try it

```bash
git clone https://github.com/antoineMllt1/ledgerlens.git
cd ledgerlens
pip install -e ".[dev]"

ledgerlens synth -o data/samples/synthetic.csv --months 12   # labelled sample
ledgerlens train data/samples/synthetic.csv                  # → models/category.joblib + scorecard
ledgerlens run   data/samples/synthetic.csv -o categorised.csv
ledgerlens summary categorised.csv
pytest
```

Point `ledgerlens run` at your own bank export to see the normaliser and rules on real
descriptors. Your data never leaves your machine: there is no network call anywhere in the
pipeline.

## How it fits together

```
bank export ──▶ ingest/      canonical Transaction (schema.py)
                  │
                  ▼
              normalize/     merchant key from the raw descriptor
                  │
                  ▼
              categorize/    rules first, then the char-n-gram model
                  │           every label carries confidence + source
                  ▼
            categorised CSV / summary        (anomaly/, agent/, api/ : see ROADMAP)
```

## The scorecard, and why you should not trust it yet

`ledgerlens train` on the bundled 12-month synthetic sample reports **99.4 % accuracy and 0.997
macro F1** on a stratified held-out split (173 rows). That number is close to meaningless: the
model is tested on merchants it has already seen.

So the project also ships a **merchant-disjoint evaluation**
([`evals/merchant_disjoint.py`](evals/merchant_disjoint.py)): merchants, not rows, are dealt into
5 folds, and each fold is scored on merchants that were absent from training. An unlabelled row
counts as wrong.

| strategy | coverage | accuracy on unseen merchants | macro F1 |
|---|---:|---:|---:|
| rules only | 0.983 | 0.983 | 0.918 |
| model only | 1.000 | **0.223** | 0.092 |
| hybrid (production) | 1.000 | 0.987 | 0.954 |

The model alone, on a merchant it has never seen, is right 22 % of the time. It has learned
merchant names, not what a category looks like. The rules' score is not a triumph either: the
synthetic generator and the rule list share the same merchant catalogue, so the rules cannot
miss. Full tables and confusion matrices: [`evals/results/merchant_disjoint.md`](evals/results/merchant_disjoint.md).

### On real transactions, the default model fails

[`evals/public_benchmark.py`](evals/public_benchmark.py) scores the same code on real card
transactions: the purchase cards of the State of Delaware (public domain), where the card network
gives the category of each merchant. 11,381 transactions have a category that maps to one of ours,
and 1,245 of them come from a merchant absent from the earlier data.

| strategy | all transactions | merchants never seen |
|---|---:|---:|
| best constant answer | 0.459 | 0.494 |
| rules only | 0.241 | 0.056 |
| hybrid, trained on the synthetic sample (the commands above) | 0.255 | **0.094** |
| hybrid, trained on real past transactions | 0.856 | **0.743** |

Trained on the synthetic sample, LedgerLens does worse than always giving the same answer. The same
model trained on 23,435 real rows labels 74 % of the merchants it has never seen correctly, so the
problem was the training data, not the character n-grams. The rules are right 98 % of the time when
they fire, but they were written for French statements and label only a quarter of these.

Read it with its limits: American descriptors, no amounts, 9 of the 15 categories, and a model that
is trained and tested on the same buyers. It says nothing yet about a French statement. Full tables:
[`evals/results/public_benchmark.md`](evals/results/public_benchmark.md).

One weakness of the rules can be measured without a bank export: a person's name should never trigger
one. On the French names shipped with Faker
([`evals/rule_false_positives.py`](evals/rule_false_positives.py)), matching keywords as substrings
puts **6.3 %** of full names in a category with confidence 1.0 (Laurent is housing because of `RENT`,
Hubert is transport because of `UBER`). Matching whole words brings it down to **1.2 %**. What is left
is real ambiguity: Paul, Picard and Leclerc are names and shops.

## Design choices

- **Rules and models are both first-class.** A rule is a decision someone can read; a model is a
  decision someone can measure. The pipeline records which one labelled each line, so a reviewer
  never has to guess.
- **Character n-grams, not words.** Bank strings are truncated, glued and sprinkled with dates and
  cities. `char_wb` 2–5-grams survive all of that; word tokens do not.
- **Synthetic data with ground truth.** The generator reproduces real export conventions (card
  prefixes, dates inside the string, PayPal and Stripe wrappers, SEPA references) and injects
  labelled duplicates, amount spikes and unknown merchants for the anomaly work to come.
- **Local and free first.** scikit-learn, no hosted API in the loop. When an LLM enters the
  pipeline it will be evaluated against this baseline and budgeted per answer.

## Repository

| Path | Role |
|---|---|
| [`src/ledgerlens/schema.py`](src/ledgerlens/schema.py) | `Transaction` and `Category`, the contract between every stage |
| [`src/ledgerlens/ingest/csv.py`](src/ledgerlens/ingest/csv.py) | CSV reading, format detection, generic and Revolut adapters |
| [`src/ledgerlens/ingest/banks.py`](src/ledgerlens/ingest/banks.py) | N26, BoursoBank and Wise adapters |
| [`src/ledgerlens/ingest/ofx.py`](src/ledgerlens/ingest/ofx.py), [`qif.py`](src/ledgerlens/ingest/qif.py) | OFX/QFX and QIF readers |
| [`src/ledgerlens/ingest/reader.py`](src/ledgerlens/ingest/reader.py) | Format sniffing, one entry point for every file |
| [`src/ledgerlens/ingest/parsing.py`](src/ledgerlens/ingest/parsing.py) | Amounts, dates, repeated column names |
| [`src/ledgerlens/ingest/dedupe.py`](src/ledgerlens/ingest/dedupe.py) | Multiset merge of overlapping exports |
| [`src/ledgerlens/normalize/merchant.py`](src/ledgerlens/normalize/merchant.py) | Merchant normalisation |
| [`src/ledgerlens/categorize/rules.py`](src/ledgerlens/categorize/rules.py) | Whole-word keyword rules |
| [`src/ledgerlens/categorize/model.py`](src/ledgerlens/categorize/model.py) | Char-n-gram model, training, held-out scorecard, save/load |
| [`src/ledgerlens/categorize/evaluate.py`](src/ledgerlens/categorize/evaluate.py) | Merchant-disjoint folds, rules vs model vs hybrid, confusion matrices |
| [`src/ledgerlens/pipeline.py`](src/ledgerlens/pipeline.py) | ingest → normalise → categorise |
| [`src/ledgerlens/synth/generate.py`](src/ledgerlens/synth/generate.py) | Labelled synthetic statements with anomalies |
| [`src/ledgerlens/cli.py`](src/ledgerlens/cli.py) | `synth`, `train`, `run`, `summary` |
| [`tests/`](tests) | 134 tests, no network, run in under 10 s |
| [`evals/`](evals) | Scripts behind every number above, results committed |
| [`data/samples/synthetic.csv`](data/samples/synthetic.csv) | 12 months, 692 lines, 20 labelled anomalies |

## Contributing

Issues and pull requests are welcome, in particular new bank export adapters (one function in
`ingest/banks.py` plus a fixture in `tests/`). Run `ruff check . && ruff format --check . && pytest`
before opening a PR.

## License

MIT, © 2026 Antoine Millot
