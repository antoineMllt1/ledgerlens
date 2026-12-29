# Evals

Every quality claim in LedgerLens must be reproducible from a script in this folder.

## `merchant_disjoint.py`

```bash
python evals/merchant_disjoint.py data/samples/synthetic.csv   # → results/merchant_disjoint.{json,md}
```

Merchants are dealt into 5 folds; for each fold the model is trained on the other merchants
only and three strategies are scored on the held-out ones: rules alone, model alone, and the
production hybrid. An unlabelled row counts as wrong, so abstaining is not rewarded.

Latest result on the bundled 12-month sample (692 rows, 38 merchants), from
[`results/merchant_disjoint.md`](results/merchant_disjoint.md):

| strategy | coverage | accuracy | macro F1 |
|---|---:|---:|---:|
| rules | 0.983 | 0.983 | 0.918 |
| model | 1.000 | 0.223 | 0.092 |
| hybrid | 1.000 | 0.987 | 0.954 |

Read it as two findings, not one:

1. The char-n-gram model does not generalise to merchants it has not seen: 22 % accuracy on 15
   classes. It memorises merchant strings. Amount and SEPA-template features carry a little signal
   (utilities, subscriptions), nothing more.
2. The rules look excellent only because the synthetic generator and the rule list share the same
   merchant catalogue. This split cannot expose that leak; `public_benchmark.py` does.

Four classes (income, transfers, housing, fees) come from a single synthetic merchant each, so in
the fold that holds that merchant out nothing can learn them. They are listed in the report rather
than averaged away.

## `public_benchmark.py`

```bash
python evals/public_benchmark.py   # downloads 1.5 MB once → results/public_benchmark.{json,md}
```

Real card transactions of the State of Delaware (public domain), labelled by the card network. Results
in [`results/public_benchmark.md`](results/public_benchmark.md). How it is built:

- **Source.** The state portal export is 277 MB. The script uses the extract published by Surya Parida
  with [his EmbeddingGemma experiment](https://github.com/Surya-sourav/EmbeddingGemma-2ReliabilityOnTransaction_Categorization),
  pinned by commit and SHA-256. Nothing from it is committed here.
- **Split.** By date, as made by the extract: train on descriptors from before 2025-09-04, test on
  20,000 transactions drawn after. "Never seen" uses the merchant names that come with the extract.
- **Labels.** Network categories are mapped to ours in `MAPPING` (`ledgerlens.categorize.public_data`), written before looking at any score.
  When one fits two of our categories (Costco, Amtrak and Expedia under "travel"), it is left out:
  11,381 of the 20,000 transactions remain. Another mapping would give other figures.
- **Training rows.** One per merchant and category, otherwise Amazon order codes are most of the data.
- **Model.** The one `ledgerlens train` builds, by the same function. Its "unsure" threshold is chosen by
  5-fold cross-validation on past merchants, on the lines no rule labels, for a precision of 0.90. The
  later transactions play no part in that choice: there the precision comes out at 0.904, and 0.887 on
  merchants never seen.
- **Lines with no clear category.** The 8,619 transactions left out of the scores still say something:
  a good "unsure" would decline most of them. On those no rule labels, the model answers 49 %.

Limits: American descriptors; no amounts in the extract, so a constant is used (changing it moves the
synthetic model between 0.217 and 0.228); no income, transfers, housing, fees or subscriptions. The
model trained on real data chooses between 9 categories, the synthetic one between 15. Network labels
are not perfect either: a hotel restaurant can be filed under lodging.

It is not run in CI, which stays offline: only the scoring functions are tested there.

## `rule_false_positives.py`

```bash
pip install -e ".[evals]"
python evals/rule_false_positives.py   # → results/rule_false_positives.{json,md}
```

Runs the rules on every French first name and surname shipped with Faker. A name carries no category,
so every match is an error. Latest result, from
[`results/rule_false_positives.md`](results/rule_false_positives.md):

| matcher | first names (of 215) | surnames (of 400) | full names |
|---|---:|---:|---:|
| keywords as substrings | 4 | 18 | 6.3% |
| whole words | 1 | 3 | 1.2% |

The script then puts each name in a card line (`CB <name>`) and in six wordings of a transfer (`VIR SEPA
<name>`, `VIR PERMANENT <name>`, Revolut's `TRANSFER To <name>`…), where shop keywords are ignored: 1.21 % and
0 for the French names. The transfer rule was written knowing those names, so
seven other Faker locales serve as the check. One name of theirs still matches in a transfer: Pizzamano.

Names count once each, not by how common they are, so this is not the error rate on a real statement.

## `ofx_crosscheck.py`

Compares the OFX reader with ofxtools, line by line (account, day, amount), on the public samples of
ofxparse, ofxtools and beangulp. The clone commands are in the script; the samples are not copied here
and the output is printed, not committed. These are mostly US and Australian files: none comes from a
French bank.

## Planned

- `anomaly_eval.py`: precision/recall of each detector on the synthetic anomaly labels.
