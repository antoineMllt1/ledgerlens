# Evals

Every quality claim in LedgerLens must be reproducible from a script in this folder.

Planned (see ROADMAP):

- `merchant_disjoint.py`: train on a subset of merchants, test on unseen ones; rules-only vs
  model vs hybrid; confusion matrix.
- `public_benchmark.py`: adapt an open transaction dataset and report the same metrics.
- `anomaly_eval.py`: precision/recall of each detector on the synthetic anomaly labels.
