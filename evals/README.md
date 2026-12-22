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
| rules | 0.970 | 0.964 | 0.906 |
| model | 1.000 | 0.223 | 0.092 |
| hybrid | 1.000 | 0.968 | 0.939 |

Read it as two findings, not one:

1. The char-n-gram model does not generalise to merchants it has not seen: 22 % accuracy on 15
   classes. It memorises merchant strings. Amount and SEPA-template features carry a little signal
   (utilities, subscriptions), nothing more.
2. The rules look excellent only because the synthetic generator and the rule list share the same
   merchant catalogue. This split cannot expose that leak; `public_benchmark.py` will.

Four classes (income, transfers, housing, fees) come from a single synthetic merchant each, so in
the fold that holds that merchant out nothing can learn them. They are listed in the report rather
than averaged away.

## Planned

- `public_benchmark.py`: adapt an open transaction dataset and report the same metrics.
- `anomaly_eval.py`: precision/recall of each detector on the synthetic anomaly labels.
