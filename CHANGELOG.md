# Changelog

All notable changes to LedgerLens. One entry per daily increment.

## 2027-01-02 · Day 13

- One history per merchant: the detectors now group names on their letters alone, so `SNCF CONNECT`, PayPal's
  `SNCFCONNECT` and two stores of one chain count together. Names shown and categories do not change.
- Checked on the 2014 purchasing-card file (`evals/merchant_key_eval.py`): of the 617 pairs of spellings this
  joins for the 1,013 cardholders kept out of every choice, the card network files **95.0 %** under one
  activity, against 7.4 % for two names drawn at random. Joining on the first word: 41.8 %.
- The gain on real purchases is small: 54.2 % have enough history to be checked, up from 52.9 %. Catch rates,
  refunded alerts and announced dates barely move (62.6 %, 7.6 % and 78.6 %). On the synthetic years, where
  PayPal glues names, 153 of 200 monthly payments are found instead of 144.
- `ledgerlens recurring` also lists two payments billed on the same day by one merchant (two loans, two phone
  lines). Only one of them was listed when their names were the same. Each payment goes by its most frequent
  spelling.
- On the bundled sample: 7 recurring payments instead of 5, and one of the two SNCF Connect spikes is now found.
- Limits: names cut off by the bank (`TOTALENERGI`) keep their own history. Two merchants that differ only by a
  number become one. 335 tests.

## 2027-01-01 · Day 12

- New command, `ledgerlens recurring statement.csv`: payments that come back every month or every quarter, the
  next expected date, what they add up to per month, and those that stopped coming. Three charges in a row are
  enough when the amount never changes, four when it does. A subscription is also found among other purchases
  at the same merchant. Standing orders count, so a rent does too.
- Checked on what was really charged next, in the 2014 purchasing-card file: at the end of each month the
  detector announces a date for each payment. On the 1,013 cardholders kept out of every choice, **78.5 %** of
  973 predictions came within 4 days (7 for a quarter), 70.5 % counting only the first prediction of each of
  the 288 payments. The same predictions half a period off: 3.5 %. "Charged three months in a row, so again
  next month": 46.2 %, and 25.6 % by luck.
- Weekly and two-weekly rhythms were tried and left out: 21 and 24 payments on the half used to choose.
- On 20 synthetic years: 144 of 200 monthly payments found, 1 listed that is not one. The generator moves
  a bill by up to 6 days, the detector allows 4.
- Limits: how many recurring payments are missed on real data is unknown. One date off by more than 4 days
  restarts the count. Quarterly rests on 4 payments. No yearly payments. Transfers are not in the public file,
  so nothing is measured on them. 316 tests.

## 2026-12-31 · Day 11

- `ledgerlens anomalies` also lists charges that repeat: same account, merchant and exact amount, on the same
  day or the next. An amount that repeats like this on several occasions is taken for a habit (two bus
  tickets) and left alone. The alert says so when the same amount has already come back.
- Checked on real money back: in the 2014 purchasing-card file, on the 1,013 cardholders kept out of every
  choice, **7.6 %** of the 818 alerts were refunded in full within 60 days, against 1.1 % of the purchases
  charged once and 1.7 % when the same amount comes back more than a week later. The 307 repeats left
  alone as habits: 1.9 %.
- `evals/duplicate_eval.py` does the comparison. A refund is evidence, not a label: 92 % of the alerts have
  none, and nothing says how many of those were errors.
- On 20 synthetic years: 124 of 126 labelled duplicates found, 125 alerts. The generator copies the line as
  it is, so this only checks the code.
- Limits: a merchant that double-bills the same amount on two occasions looks like a habit and is missed. A
  repeat two days later is not reported. Transfers are not checked. 286 tests.

## 2026-12-30 · Day 10

- New command, `ledgerlens anomalies statement.csv`: purchases at least 2.5 times the *usual high* of the
  same merchant, meaning the highest of your other purchases there once one in ten is set aside. Each alert
  says why: "5.2 times 23.82, the high end of your 50 other purchases there (typical: 12.82)".
- The plan was a robust z-score (median and MAD). Measured on real card purchases, it does much worse, so it
  is not what ships. On 1,013 cardholders kept out of every choice, at about the same number of alerts
  (1.5 to 1.6 % of the checked purchases), an amount multiplied by 10 is caught **62.7 %** of the time against
  24.9 % for MAD and 53.4 % for a plain z-score. By 3: 24.5 %, 15.8 % and 22.7 %.
- `evals/anomaly_eval.py` does the comparison on 116,031 public purchasing-card lines (Oklahoma State
  University, 2014, coded cardholder names, 32 MB download). They have no fraud labels: the script gives an
  alert rate and a catch rate on multiplied amounts, not a precision.
- On 20 synthetic years: 99 of 135 labelled spikes found, no false alert. The generator keeps normal amounts
  inside a fixed range, so that second figure will not hold on a real statement.
- Limits: 47 % of the real purchases have fewer than 5 others at the same merchant and are counted as not
  checked. A second spike is often missed in a short history. Transfers are not checked. On the bundled
  sample, both SNCF Connect spikes are missed: one falls just under 2.5 times, the other is written
  `SNCFCONNECT` and has too little history under that name. 262 tests.

## 2026-12-29 · Day 9

- Money sent to a person gets the same answer whichever bank writes it: no category from the rules, "unsure"
  from the default model. `VIR PERMANENT PAUL DURAND` and Revolut's `To Paul Durand` were `transfers` with
  confidence 1.0, `VIR SEPA PAUL DURAND` was not. `transfers` now only means money that stays yours: savings,
  a Revolut pocket, a currency exchange.
- `evals/rule_false_positives.py` checks six wordings of a transfer instead of one. French full names that
  trigger a rule: 100 % before in `VIR PERMANENT` and `TRANSFER To`, 1.21 % in `TRANSFER Payment from`, **0**
  now in all six.
- Two wrong answers found on the way. Revolut's `Exchanged to USD` went to the model, which called it
  shopping with a confidence of 0.77. And the bank Caisse d'Epargne counted as savings, so a loan instalment
  or a cash withdrawal there was a transfer.
- Revolut merchants lose their prefix: `To Paul Durand` and `Payment from Paul Durand` are now both
  `Paul Durand`, and `CARD_PAYMENT Tesco Stores` is `Tesco Stores`.
- The public benchmark and the synthetic evaluation give exactly the same figures as before: neither holds
  these lines.
- Limits: a transfer to your own account at another bank is unlabelled unless the line says so, since
  LedgerLens does not know your name. A standing order with no purpose is no longer labelled either. The
  Revolut wordings come from other open-source projects, not from an export of ours. 242 tests.

## 2026-12-28 · Day 8

- On a bank transfer, shop names no longer trigger a rule: `VIR SEPA PAUL DURAND` was a restaurant with
  confidence 1.0, and a transfer from Carrefour was groceries even when Carrefour is the employer. Purposes
  (`LOYER`, `SALAIRE`, `RESTAURANT`) and billers (`EDF`, `FONCIA`) still match.
- N26 and Revolut say in a column that a line is a transfer, and N26 says it nowhere else. It is now read
  into `Transaction.is_transfer`; for the other formats the descriptor decides. The default model also
  declines the lines flagged this way, where it used to guess a shop from a person's name.
- `evals/rule_false_positives.py` now puts the names in a card line and in a transfer. French full names
  that trigger a rule: 1.21 % in a card line, **0** in a transfer. On seven other languages or countries,
  not looked at before the change, one surname is left in a transfer (Pizzamano).
- A rent paid by standing order (`VIR PERMANENT LOYER`) is housing, no longer transfers.
- The public benchmark and the synthetic evaluation give exactly the same figures as before: neither
  holds a transfer to a person, so neither measures this change.
- Limits: a refund by transfer from a shop is now unlabelled. Card lines are unchanged, so
  `CB PAUL DURAND PLOMBERIE` is still a restaurant. `VIR SEPA JACQUES MEDECIN` is still health. The OFX type
  is not used. 211 tests.

## 2026-12-27 · Day 7

- `ledgerlens train` without a file now builds the default model from real card purchases (23,435 public
  rows, 1.2 MB download, about a minute) instead of the synthetic sample. The data and its mapping moved
  from the benchmark script to `categorize/public_data.py`. Training on your own CSV still works.
- The model can say "unsure". Below its threshold a line gets no category, and the guess goes to a new
  `category_suggestion` column. The threshold (0.53) is the lowest that is right 90 % of the time in
  cross-validation on held-out merchants; `--min-confidence` overrides it.
- On the later transactions of the benchmark, the default labels 78 % of the lines and is right **0.928**
  of the time, 0.888 on merchants never seen (always answering: 0.856 and 0.744). The price: 0.725 of all
  lines get the right category instead of 0.856.
- Transfers, cheques, cash withdrawals and incoming money are always unsure unless a rule knows them: the
  training data holds card purchases only.
- Limits: on lines with no clear category of ours, the model still answers 49 % of the time. Nothing is
  measured on real French descriptors, and on the synthetic French sample it files a truncated
  `TOTALENERGI` under shopping. 149 tests.

## 2026-12-26 · Day 6

- First benchmark on real data (`evals/public_benchmark.py`): card transactions of the State of
  Delaware, public domain, labelled by the card network. 20,000 transactions, 11,381 with a category
  that maps to ours, 1,245 from merchants absent from the earlier data.
- The default setup fails it. Trained on the synthetic sample, the hybrid gets **0.094** on merchants
  never seen and 0.255 overall; a constant answer gets 0.494 and 0.459.
- The same hybrid trained on 23,435 real rows gets **0.743** on merchants never seen and 0.856 overall.
  The training data was the problem. The default model has not been replaced yet.
- Two rule bugs found in the past data and fixed: `BP` matched inside order codes
  (`AMAZON MKTPL*1A1BP71P3` was fuel) and `RENT` filed "Rent A Car" under housing. Precision of the
  rules on the later transactions goes from 0.954 to 0.980. A station written `BP41599`, with no
  space, is now left to the model.
- Limits: American descriptors, no amounts, 9 of 15 categories. Not run in CI, which stays offline.
  134 tests.

## 2026-12-25 · Day 5

- Rules match whole words instead of substrings. `RENT` used to file "Boulangerie Laurent" under
  housing and `ESSO` an espresso under fuel, both with confidence 1.0. On the French names shipped with
  Faker (`evals/rule_false_positives.py`), the share of full names that trigger a rule goes from 6.3 %
  to 1.2 %. Paul, Picard and Leclerc still match: they are names and shops.
- Multi-word keywords also match glued (`PAYPAL *FREEMOBILE`). On the synthetic sample, rules go from
  0.964 to 0.983 accuracy and the hybrid from 0.968 to 0.987. Read it as a fix for the generator's own
  PayPal template, not as progress on real data. The model alone stays at 0.223.
- `ledgerlens run` reads OFX/QFX (SGML and XML, bank and card) and QIF, detected from the content, and
  the formats can be mixed in one run. No new runtime dependency.
- OFX: compared with ofxtools on the public samples of three projects (`evals/ofx_crosscheck.py`), 9
  files are read by both and their 65 lines are identical; 4 more are refused by ofxtools and read here.
  Investment statements are refused.
- QIF: day/month or month/day is inferred from the whole file. When every date fits both, the file is
  refused and `--date-order` settles it. The format carries no currency: EUR is assumed.
- Limits: no OFX or QIF from a French bank has been tested, QIF has only been run on invented lines, and
  `NaN` is no longer accepted as an amount. 118 tests.

## 2026-12-24 · Day 4

- Three new CSV adapters, auto-detected from the header (`ingest/banks.py`): N26 (current layout,
  plus the previous one in English, German and French), BoursoBank before and after its autumn 2026
  layout change, and Wise balance statements.
- The new BoursoBank export has two columns named `Solde`: the amount, then the account balance.
  `csv.DictReader` keeps the last one, so a naive reader books the balance as the amount of every
  line. Repeated columns are now numbered, and a header with a single `Solde` is refused.
- Wise: `Total fees` is ignored on purpose, since recent exports book each fee as its own line. A
  test checks that amounts chain to the running balance.
- Fixed `1,234.56` being read as `1.23456`: the last separator is now the decimal one. The CSV
  delimiter comes from the header line only, no longer from `csv.Sniffer`.
- Limits: layouts come from other open-source parsers and samples, fixtures are invented lines, and
  nothing has been run on a real export of these banks yet. Qonto is not done: its public docs list
  the fields but not the raw header or the sign of debits.
- 72 tests.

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
