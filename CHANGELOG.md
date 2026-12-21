# Changelog

All notable changes to LedgerLens. One entry per daily increment.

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
