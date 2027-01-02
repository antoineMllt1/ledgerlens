# Roadmap

LedgerLens is built in daily increments. Each increment is one commit (or a few), green CI,
a line in `CHANGELOG.md`, and an entry in the project journal. The list below is the plan;
the order can change when a measurement says it should. Checked items are done.

## Phase 1 · A trustworthy pipeline (weeks 1–2)

- [x] Canonical `Transaction` schema, stable ids
- [x] CSV ingestion: generic format and Revolut statement export
- [x] Deterministic merchant normalisation with tests
- [x] Rule categoriser + char-n-gram linear model, held-out scorecard saved with the model
- [x] Labelled synthetic generator (descriptor templates, recurring charges, injected anomalies)
- [x] **Honest evaluation**: merchant-disjoint split (train on some merchants, test on unseen ones), rules-only vs model vs hybrid, confusion matrix in `evals/`
- [x] Ingest adapters: N26, BoursoBank (Boursorama), Wise CSV exports
- [x] Ingest adapters: generic OFX/QIF
- [ ] Ingest adapter: Qonto (blocked on a real header row and sign convention, the public docs give neither)
- [x] Deduplication of identical lines across overlapping exports
- [x] Rules match whole words, false positives measured on French names
- [x] Rules on person-to-person transfers: Paul, Picard and Leclerc are names and shops
- [x] One answer for money sent to a person: "unsure" for `VIR SEPA PAUL`, "transfers" for Revolut's `To Paul`
- [ ] Transfers to your own account at another bank: needs the holder's name, which LedgerLens never asks for
- [x] Public real-data benchmark: adapt an open transaction dataset and publish scores
- [x] Default model trained on real data, and an "unsure" answer instead of a confident wrong one
- [ ] Lines with no category of ours: the default model still answers half of them
- [ ] Real French descriptors: none in the benchmark yet
- [ ] Parquet/DuckDB storage with incremental loads

## Phase 2 · Anomaly and fraud signals (weeks 3–4)

- [x] Per-merchant amount profile with explanations (ratio to the usual high: the planned MAD z-score was measured and caught far less)
- [x] One history per shop: `SNCFCONNECT` (PayPal, Stripe), `SNCF CONNECT` and store numbers, checked against the card network's categories
- [ ] Names cut off by the bank (`TOTALENERGI`, `CARREFOURMA`) still have their own history
- [ ] Merchants with too little history: 46 % of real purchases cannot be checked against their own past
- [x] Duplicate-charge detector, checked against real refunds
- [ ] Subscription-creep detector
- [ ] Isolation Forest over engineered features, evaluated on the synthetic anomaly labels
- [x] Recurring-payment detection (period, tolerance, next expected date), checked against what was charged next
- [ ] Yearly payments: one year of public data cannot check them, so they are not detected
- [ ] Gradient boosting fraud model on a public card-fraud dataset, calibrated probabilities, PR curves
- [ ] Alert ranking with a cost model (what is worth a human's minute)

## Phase 3 · The audited agent (weeks 5–6)

- [ ] LLM categorisation for the long tail, with structured output and confidence
- [ ] "Explain this line" agent: tools over the ledger, citations to the transactions used
- [ ] Eval harness for the agent: golden questions, exact-match and judge-based scoring, cost per answer
- [ ] Model comparison table (local open models first, hosted models when they earn it)
- [ ] Guardrails: never invent a transaction, refuse when the ledger does not contain the answer

## Phase 4 · Product surface (weeks 7–8)

- [ ] FastAPI service: upload, categorise, alerts, explain
- [ ] Dashboard: spend by category, anomalies, recurring charges, review queue
- [ ] Human-in-the-loop corrections fed back into training
- [ ] Docker image, one-command deploy (Railway), documentation site

## Principles

1. Every model ships with its scorecard. No number in the README that a script cannot reproduce.
2. Rules and models are both first-class; the pipeline records which one labelled each line.
3. Synthetic data is for development. Claims about quality come from real or public data only.
4. Free and local first. Paid APIs are opt-in and measured against the free baseline.
