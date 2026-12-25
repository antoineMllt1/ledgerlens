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
   merchant catalogue. This split cannot expose that leak; `public_benchmark.py` will.

Four classes (income, transfers, housing, fees) come from a single synthetic merchant each, so in
the fold that holds that merchant out nothing can learn them. They are listed in the report rather
than averaged away.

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

Names count once each, not by how common they are, so this is not the error rate on a real statement.

## `ofx_crosscheck.py`

Compares the OFX reader with ofxtools, line by line (account, day, amount), on the public samples of
ofxparse, ofxtools and beangulp. The clone commands are in the script; the samples are not copied here
and the output is printed, not committed. These are mostly US and Australian files: none comes from a
French bank.

## Planned

- `public_benchmark.py`: adapt an open transaction dataset and report the same metrics.
- `anomaly_eval.py`: precision/recall of each detector on the synthetic anomaly labels.
