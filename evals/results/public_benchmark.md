# Public benchmark: real card transactions

20,000 transactions drawn after 2025-09-04 · 11,381 with a mapped category · 1,245 of them from a merchant absent from the past data. Real training: 23,435 rows, one per past merchant and category.

`accuracy` counts an unlabelled row as wrong; ± is the 95 % margin.

## All transactions (n = 11,381)

| strategy | coverage | accuracy | precision when labelled | macro F1 |
|---|---:|---:|---:|---:|
| best constant answer | 1.000 | 0.459 ± 0.009 | 0.459 | 0.070 |
| rules | 0.246 | 0.241 ± 0.008 | 0.980 | 0.134 |
| model, synthetic training | 1.000 | 0.228 ± 0.008 | 0.228 | 0.133 |
| hybrid, synthetic training | 1.000 | 0.255 ± 0.008 | 0.255 | 0.166 |
| model, real training | 1.000 | 0.798 ± 0.007 | 0.798 | 0.773 |
| hybrid, real training, always answers | 1.000 | 0.856 ± 0.006 | 0.856 | 0.805 |
| default: hybrid, real training, may say unsure | 0.781 | 0.725 ± 0.008 | 0.928 | 0.794 |

## Merchants never seen before (n = 1,245)

| strategy | coverage | accuracy | precision when labelled | macro F1 |
|---|---:|---:|---:|---:|
| best constant answer | 1.000 | 0.494 ± 0.028 | 0.494 | 0.073 |
| rules | 0.063 | 0.056 ± 0.013 | 0.897 | 0.043 |
| model, synthetic training | 1.000 | 0.042 ± 0.011 | 0.042 | 0.032 |
| hybrid, synthetic training | 1.000 | 0.094 ± 0.016 | 0.094 | 0.067 |
| model, real training | 1.000 | 0.745 ± 0.024 | 0.745 | 0.666 |
| hybrid, real training, always answers | 1.000 | 0.744 ± 0.024 | 0.744 | 0.659 |
| default: hybrid, real training, may say unsure | 0.736 | 0.653 ± 0.026 | 0.888 | 0.659 |

## What saying unsure buys, on the lines no rule labels

The default threshold is 0.530, the lowest that is right 90 % of the time in cross-validation on past merchants (74.8% of the lines answered there). Cells: share answered / precision of the answers.

| | threshold | mapped category (n = 8,576) | mapped, merchant never seen (n = 1,167) | no clear category (n = 8,132) |
|---|---:|---:|---:|---:|
| always answer | 0.000 | 1.000 / 0.815 | 1.000 / 0.734 | 1.000 / n/a |
| default threshold | 0.530 | 0.710 / 0.904 | 0.718 / 0.887 | 0.486 / n/a |
| stricter | 0.800 | 0.469 / 0.925 | 0.480 / 0.950 | 0.158 / n/a |

## Recall per class, model with real training, always answering, all transactions

| category | rows | recall |
|---|---:|---:|
| shopping | 5225 | 0.724 |
| restaurants | 2118 | 0.853 |
| travel | 1556 | 0.877 |
| groceries | 851 | 0.737 |
| telecom | 495 | 0.988 |
| utilities | 425 | 0.991 |
| transport | 335 | 0.931 |
| fuel | 218 | 0.656 |
| health | 158 | 0.829 |

## Where a rule and the card network disagree

Rules label 3,292 of the 20,000 transactions. Ten largest disagreements:

| rule says | network says | mapped to | rows |
|---|---|---|---:|
| transport | travel | not mapped | 371 |
| subscriptions | computer software stores | not mapped | 42 |
| restaurants | durable goods not elsewhere classified | not mapped | 23 |
| restaurants | grocery stores supermarkets | groceries | 20 |
| travel | travel | not mapped | 14 |
| travel | eating places restaurants | restaurants | 13 |
| telecom | fast food restaurants | restaurants | 9 |
| subscriptions | cable satellite other pay television radio svcs | not mapped | 9 |
| shopping | direct marketing continuity subscription merchants | not mapped | 8 |
| restaurants | industrial supplies not elsewhere classified | not mapped | 8 |

Accuracy of the synthetic model when the constant amount is -5: 0.218, -30: 0.228, -150: 0.217.
