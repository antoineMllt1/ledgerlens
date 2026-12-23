# Changelog

All notable changes to LedgerLens. One entry per daily increment.

## 2026-12-23 · Day 3

- Overlapping exports merge (`ingest/dedupe.py`): `ledgerlens run a.csv b.csv` now takes several
  files and drops the lines they share. The merge is a multiset union keyed by the stable id: for
  each key, as many copies survive as the single export that holds the most. Overlap between files
  collapses; identical lines inside one file (two coffees, or the generator's injected duplicate
  charges) are kept for the Phase 2 detectors. `--no-dedupe` concatenates instead.
- `pipeline.load(paths)` returns the kept lines, the dropped ones and the number of sources, so the
  CLI can report `2 exports merged · N overlapping lines dropped` on stderr.
- Known limit, now written down: `Transaction.id` is a hash of (account, date, amount, descriptor),
  so identical lines in one export share an id. Fine for this merge, wrong for anything that treats
  the id as a primary key; a per-day sequence suffix is on the list before storage lands.
- 58 tests.

## 2026-12-22 · Day 2

- Merchant-disjoint evaluation (`categorize/evaluate.py`, `evals/merchant_disjoint.py`): merchants,
  not rows, are dealt into folds; rules alone, model alone and the hybrid are scored on merchants
  absent from training. Unlabelled counts as wrong. Confusion matrices and per-fold accuracy in
  `evals/results/`.
- Result on the bundled sample (5 folds): model alone **0.223** accuracy on unseen merchants, rules
  0.964, hybrid 0.968. The model has learned merchant names, not categories. The rules' score is
  inflated because the synthetic catalogue and the rule list share the same merchants; only a real
  dataset will fix that.
- Classes backed by a single merchant (income, transfers, housing, fees) are reported as unlearnable
  under this split instead of being silently scored.
- CI runs the eval script on the bundled sample. 51 tests.

## 2026-12-21 · Day 1

- Canonical `Transaction` schema with stable ids and a 15-class `Category` enum.
- CSV ingestion: generic format and Revolut statement export, header-based format detection,
  tolerant amount and date parsing.
- Deterministic merchant normalisation (rail prefixes, wrappers, dates, card tails, references,
  cities) with 15 parametrised tests.
- Two-stage categorisation: keyword rules, then a char-n-gram logistic regression with amount
  features. Training writes a held-out scorecard (`*.report.json`) next to the model.
- Labelled synthetic statement generator with injected duplicates, amount spikes and unknown
  merchants; bundled 12-month sample.
- CLI: `synth`, `train`, `run`, `summary`. 44 tests, ruff, CI on Python 3.11–3.13.
