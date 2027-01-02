<p align="center">
  <img src="docs/banner.svg" alt="LedgerLens: every bank line, understood and audited" width="100%">
</p>

<p align="center">
  <a href="https://github.com/antoineMllt1/ledgerlens/actions/workflows/ci.yml"><img src="https://github.com/antoineMllt1/ledgerlens/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/Python-3.11%20%7C%203.12%20%7C%203.13-3776ab?logo=python&logoColor=white" alt="Python 3.11 to 3.13">
  <img src="https://img.shields.io/badge/tests-335-2ea44f" alt="335 tests">
  <img src="https://img.shields.io/badge/status-alpha-f59e0b" alt="Alpha">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue" alt="MIT license"></a>
</p>

# LedgerLens

Open-source transaction intelligence. LedgerLens takes a bank export and turns every line into
something you can act on: a clean merchant name, a category with a confidence and a *source*
(rule or model), an alert with its reason when an amount is far above your usual or charged twice, and soon a
plain-language explanation from an agent that only ever cites the ledger.

It is built in public, one increment a day. The plan is in [`ROADMAP.md`](ROADMAP.md), the history
in [`CHANGELOG.md`](CHANGELOG.md).

## What it does today

```
$ ledgerlens run data/samples/synthetic.csv --head 6
692 transactions · labelled by rule: 680, by model: 3, unsure: 9, unlabelled: 0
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
  Deterministic regexes, fully tested. The detectors then group on its letters only, so `SNCF CONNECT` and
  PayPal's `SNCFCONNECT` share one history.
- **Categorise** in two stages. Unambiguous keywords (salary, rent, EDF, Spotify…) are rules.
  Everything else goes to a linear model on character n-grams of the descriptor, trained on real card
  purchases. When it is not confident enough the line is marked `unsure`, with its best guess kept
  apart as a suggestion. The model saves its held-out scorecard next to its weights.
- **Flag unusual amounts**: purchases far above what you usually pay the same merchant, each with its
  reason in one sentence. Purchases with too little history are counted apart, not passed as normal.
- **Flag repeated charges**: the same amount at the same merchant on the same day or the next, unless that is
  a habit there. The alert says when the money has already come back.
- **Summarise** spend per category, as text or JSON.
- **List recurring payments**: what comes back every month or quarter, when the next one is due, what it adds
  up to per month, and what stopped coming.
- **Generate** realistic labelled synthetic statements, including injected anomalies, so the
  project can be developed and tested without anyone's real bank data.

## Try it

```bash
git clone https://github.com/antoineMllt1/ledgerlens.git
cd ledgerlens
pip install -e ".[dev]"

ledgerlens train                                             # → models/category.joblib + scorecard, ~1 min
ledgerlens run   data/samples/synthetic.csv -o categorised.csv
ledgerlens anomalies data/samples/synthetic.csv              # unusual amounts, repeated charges
ledgerlens recurring data/samples/synthetic.csv              # monthly and quarterly payments, next dates
ledgerlens summary categorised.csv
pytest
```

`ledgerlens train` downloads 1.2 MB of public card transactions. To train on your own labels instead, give
it a CSV: `ledgerlens train labelled.csv`. `ledgerlens synth` writes a labelled sample in that format.

Point `ledgerlens run` at your own bank export to see the normaliser and rules on real
descriptors. Your data never leaves your machine: the only network call in LedgerLens is that download,
and it sends nothing.

## How it fits together

```
bank export ──▶ ingest/      canonical Transaction (schema.py)
                  │
                  ▼
              normalize/     merchant key from the raw descriptor
                  │
                  ▼
              categorize/    rules first, then the char-n-gram model, or "unsure"
                  │           every label carries confidence + source
                  ▼
            categorised CSV / summary        (agent/, api/ : see ROADMAP)

              anomaly/       from the normalised lines: amounts far above a merchant's usual, repeated charges
              recurring/     from the same lines: monthly and quarterly payments, next expected date
```

## The scorecard, on real transactions

[`evals/public_benchmark.py`](evals/public_benchmark.py) scores LedgerLens on real card transactions: the
purchase cards of the State of Delaware (public domain), where the card network gives the category of
each merchant. The default model learns from the descriptors before September 2025 and is tested on
transactions drawn after. 11,381 of them have a category that maps to one of ours, and 1,245 come from a
merchant absent from the earlier data.

| strategy | labelled | right when labelled | same, merchants never seen |
|---|---:|---:|---:|
| best constant answer | 100 % | 0.459 | 0.494 |
| rules only | 25 % | 0.980 | 0.897 |
| rules + model trained on the synthetic sample | 100 % | 0.255 | 0.094 |
| rules + model trained on real purchases, always answering | 100 % | 0.856 | 0.744 |
| **default: the same, allowed to say "unsure"** | 78 % | **0.928** | **0.888** |

Below a confidence of 0.53 the model does not answer. That threshold is not hand-picked: it is the lowest
one that is right 90 % of the time in cross-validation on merchants held out of the earlier data. On the
later transactions, the lines no rule labels come out at 0.904, and at 0.887 for merchants never seen, so
slightly under the target there.

The price is coverage: 22 % of the transactions go to review, and 0.725 of them all get the right category
instead of 0.856 when the model always answers.

"Unsure" does not catch everything. 8,132 of the later transactions have no clear category of ours and
no rule for them, and there the model still answers 49 % of the time.

Read it with its limits: American descriptors, no amounts, 9 of the 15 categories, and the same buyers in
training and test. **It says nothing yet about a French statement**, and the first sign is not good: on the
bundled French-style sample the model answers 3 of the 12 lines the rules leave, and files a truncated
`TOTALENERGI` under shopping twice. Transfers, cheques, cash withdrawals and incoming money are always
"unsure" unless a rule knows them, because the training data holds card purchases only. Full tables:
[`evals/results/public_benchmark.md`](evals/results/public_benchmark.md).

### Why the synthetic sample is not evidence

Trained and tested on the bundled 12-month synthetic sample, the model reports **99.4 % accuracy and 0.997
macro F1** (173 held-out rows), on merchants it has already seen. When whole merchants are held out
([`evals/merchant_disjoint.py`](evals/merchant_disjoint.py)), the same model alone falls to **0.223**. The
rules get 0.983 there only because the generator and the rule list share the same merchants. The sample
is for development and tests. Full tables and confusion matrices:
[`evals/results/merchant_disjoint.md`](evals/results/merchant_disjoint.md).

### Names that trigger a rule

One weakness of the rules can be measured without a bank export: a person's name should never trigger
one. On the French names shipped with Faker
([`evals/rule_false_positives.py`](evals/rule_false_positives.py)), matching keywords as substrings
puts **6.3 %** of full names in a category with confidence 1.0 (Laurent is housing because of `RENT`,
Hubert is transport because of `UBER`). Matching whole words brings it down to **1.2 %**. What is left
is real ambiguity: Paul, Picard and Leclerc are names and shops.

The kind of line settles most of it. On a bank transfer, shop names are ignored and only a purpose
(`LOYER`, `SALAIRE`) or a biller (`EDF`) triggers a rule: **none** of the French names does any more. The
same check on the names of seven other Faker locales leaves one, Pizzamano. In a card line the ambiguity
remains, and `CB PAUL` is still the bakery.

The answer does not depend on the bank's wording: `VIR SEPA`, `VIR INST`, `VIR PERMANENT`, Wise's `Sent money
to` and Revolut's `To` are all checked. Money sent to a person gets no category, because the line does not
say whether it is a rent, a gift or a plumber. `transfers` is kept for money that stays yours: savings, a
Revolut pocket, a currency exchange.

## Unusual amounts, on real purchases

```
$ ledgerlens anomalies data/samples/synthetic.csv
692 transactions · 653 purchases checked, 15 with too little history · 5 unusual amounts
2026-09-15    -326.61  Monoprix: 7.1 times 46.18, the high end of your 51 other purchases there (typical: 18.78)
```

An amount is compared with the *usual high* of your other purchases at that merchant: the highest, once one in
ten is set aside. From 2.5 times that figure, it is an alert.

[`evals/anomaly_eval.py`](evals/anomaly_eval.py) tests this on the 2014 purchasing cards of Oklahoma State
University (public records, coded cardholder names). The method and the 2.5 were chosen on half of the
cardholders; the table is the other half, 1,013 people and 32,646 checked purchases. Each other method gets the
threshold that raised as many alerts as ours on the first half.

| method | purchases that raise an alert | caught if ×3 | if ×5 | if ×10 |
|---|---:|---:|---:|---:|
| **ratio to the usual high** | 1.6 % | **24.4 %** | **41.7 %** | **62.6 %** |
| z-score on log amounts | 1.6 % | 22.8 % | 35.4 % | 53.9 % |
| robust z-score (median and MAD) | 1.6 % | 15.9 % | 19.6 % | 25.1 % |
| ratio to the median | 1.8 % | 10.5 % | 20.4 % | 43.2 % |
| amount alone, merchant ignored | 1.4 % | 8.4 % | 15.8 % | 29.9 % |

The robust z-score is the usual advice and was the plan. It loses here because some
merchants have a MAD close to zero, as soon as half of the amounts are alike: ordinary purchases there get huge
scores, fill up the alerts, and the threshold has to rise for everyone.

What this does not say: **how many alerts are worth reading**. Nobody labelled these lines, so there is no
precision. It misses more than a third of the amounts multiplied by 10, and most of those multiplied by 3. 46 %
of the purchases have fewer than 5 others at the same merchant and cannot be checked at all. These are
work purchases in the United States, not a household's. Full table, including histories that already hold a
spike: [`evals/results/anomaly_eval.md`](evals/results/anomaly_eval.md).

## One history per merchant

Every detector compares a line with the others at the same merchant, so a shop written in two ways has two short
histories. Names are grouped on their letters alone: spaces, punctuation and store numbers do not count.
[`evals/merchant_key_eval.py`](evals/merchant_key_eval.py) checks the grouping on the same file: when it puts two
spellings together, does the card network file both under the same activity?

| names are one merchant when they share | purchases with enough history | pairs of spellings joined | same activity |
|---|---:|---:|---:|
| the exact name (before) | 52.9 % | 0 | |
| **their letters** | **54.2 %** | 617 | **95.0 %** |
| their letters, or the start of a longer name | 54.7 % | 952 | 91.6 % |
| their first word | 57.2 % | 5,106 | 41.8 % |

Two names drawn at random from one person's purchases share an activity 7.4 % of the time. Most of the gain comes
from store and order numbers (`WAL-MART 0137`), and **it is small**: 46 % of the purchases still cannot be checked,
and even the first word alone would leave 43 %. Names cut off by the bank (`TOTALENERGI`, `CARREFOURMA`) keep
their own history: joining them is right less often, 85 % of the pairs it adds. Full table:
[`evals/results/merchant_key_eval.md`](evals/results/merchant_key_eval.md).

## Charged twice, checked against real refunds

```
8 possible duplicate charges
2026-01-13     -28.27  Pharmacie Du Centre: charged twice the same day
```

A repeat can be two bus tickets, so an amount that repeats on several occasions at a merchant is left alone. The
same purchasing-card file has no label for duplicates, but it has the credits: did the exact amount come back
from the same merchant within 60 days? The rule was chosen on half of the cardholders, the table is the other
half ([`evals/duplicate_eval.py`](evals/duplicate_eval.py)).

| same person, same merchant | cases | refunded in full |
|---|---:|---:|
| charged once | 56,752 | 1.1 % |
| same amount again, more than a week later | 4,131 | 1.7 % |
| repeated within a day, left alone as a habit | 311 | 1.9 % |
| **repeated within a day, alert** | 820 | **7.6 %** |

So the alerts point at the right place, and that is all this shows. **It is not a precision**: 92 % of the alerts
have no refund, and nothing says how many of those were errors nobody claimed. A cancelled booking also looks
like a refund. A merchant that double-bills the same amount on two occasions passes for a habit and is
missed. Full table: [`evals/results/duplicate_eval.md`](evals/results/duplicate_eval.md).

## Recurring payments, checked against what came next

```
$ ledgerlens recurring data/samples/synthetic.csv
692 transactions · 7 recurring payments · about 618.02 EUR a month
2027-01-03      -2.49  Free Mobile: monthly, 12 charges, between 2.01 and 16.73; next around 2027-01-03
2027-01-03     -30.99  Orange: monthly, 6 charges, between 30.99 and 46.12; next around 2027-01-03
2027-01-06     -20.00  Anthropic: monthly, 12 charges, same amount; next around 2027-01-06
```

Three charges in a row, each about a month after the one before, make a recurring payment when the amount never
changes; four when it does. Nobody labelled these payments in the purchasing-card file, but time does: at the end
of each month the detector announces the next dates, and the following lines say whether the charge came
([`evals/recurring_eval.py`](evals/recurring_eval.py)). The rule was chosen on half of the cardholders, the table
is the other half.

| how the next date is announced | payments | on time | first prediction only | same, half a period off |
|---|---:|---:|---:|---:|
| charged three months in a row, so again in a month | 1,708 | 46.1 % | 36.9 % | 25.6 % |
| **LedgerLens** | 291 | **78.6 %** | **70.8 %** | **3.4 %** |

On time means within 4 days (7 for a quarterly payment), and for the same amount if it had never changed. The last
column is luck: a date where nothing is due.

What this does not say: **how many recurring payments are missed**. On the synthetic years it finds 153 of 200,
because a single date off by more than 4 days restarts the count, and the generator moves bills by up to 6. On
the bundled sample it lists 7 of the 10. Quarterly rests on 4 payments, yearly is not detected, and transfers
(a rent by standing order) are not in the public file. Full table, with what was tried and left out:
[`evals/results/recurring_eval.md`](evals/results/recurring_eval.md).

## Design choices

- **Rules and models are both first-class.** A rule is a decision someone can read; a model is a
  decision someone can measure. The pipeline records which one labelled each line, so a reviewer
  never has to guess.
- **"Unsure" is an answer.** A wrong category costs more than a missing one, because nobody goes looking
  for it. `--min-confidence` moves the threshold, and 0 brings back a label on every purchase.
- **Character n-grams, not words.** Bank strings are truncated, glued and sprinkled with dates and
  cities. `char_wb` 2–5-grams survive all of that; word tokens do not.
- **Synthetic data with ground truth.** The generator reproduces real export conventions (card
  prefixes, dates inside the string, PayPal and Stripe wrappers, SEPA references) and injects
  labelled duplicates, amount spikes and unknown merchants for the anomaly detectors.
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
| [`src/ledgerlens/normalize/merchant.py`](src/ledgerlens/normalize/merchant.py) | Merchant normalisation, and the key that groups the spellings of one merchant |
| [`src/ledgerlens/categorize/rules.py`](src/ledgerlens/categorize/rules.py) | Whole-word keyword rules, stricter on bank transfers |
| [`src/ledgerlens/categorize/model.py`](src/ledgerlens/categorize/model.py) | Char-n-gram model, training, "unsure" threshold, held-out scorecard, save/load |
| [`src/ledgerlens/categorize/public_data.py`](src/ledgerlens/categorize/public_data.py) | Public card transactions the default model is trained on, category mapping |
| [`src/ledgerlens/categorize/evaluate.py`](src/ledgerlens/categorize/evaluate.py) | Merchant-disjoint folds, rules vs model vs hybrid, confusion matrices |
| [`src/ledgerlens/pipeline.py`](src/ledgerlens/pipeline.py) | ingest → normalise → categorise |
| [`src/ledgerlens/anomaly/amounts.py`](src/ledgerlens/anomaly/amounts.py) | Amounts far above the usual high of their merchant, with the reason |
| [`src/ledgerlens/anomaly/duplicates.py`](src/ledgerlens/anomaly/duplicates.py) | Same amount charged again within a day, habits left alone |
| [`src/ledgerlens/recurring/detect.py`](src/ledgerlens/recurring/detect.py) | Monthly and quarterly payments, next expected date, what stopped |
| [`src/ledgerlens/synth/generate.py`](src/ledgerlens/synth/generate.py) | Labelled synthetic statements with anomalies |
| [`src/ledgerlens/cli.py`](src/ledgerlens/cli.py) | `synth`, `train`, `run`, `anomalies`, `recurring`, `summary` |
| [`tests/`](tests) | 335 tests, no network, run in about 10 s |
| [`evals/`](evals) | Scripts behind every number above, results committed |
| [`data/samples/synthetic.csv`](data/samples/synthetic.csv) | 12 months, 692 lines, 20 labelled anomalies |

## Contributing

Issues and pull requests are welcome, in particular new bank export adapters (one function in
`ingest/banks.py` plus a fixture in `tests/`). Run `ruff check . && ruff format --check . && pytest`
before opening a PR.

## License

MIT, © 2026 Antoine Millot
