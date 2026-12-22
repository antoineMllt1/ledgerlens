# Merchant-disjoint evaluation

692 rows · 38 merchants · 5 folds · seed 0

Each fold holds out whole merchants; the model never sees a held-out merchant's rows.
`accuracy` counts an unlabelled row as wrong.

| strategy | coverage | accuracy | acc. on covered | macro F1 | acc. per fold (std) |
|---|---:|---:|---:|---:|---:|
| rules | 0.970 | 0.964 | 0.994 | 0.906 | 0.027 |
| model | 1.000 | 0.223 | 0.223 | 0.092 | 0.129 |
| hybrid | 1.000 | 0.968 | 0.968 | 0.939 | 0.024 |

Classes with a single merchant in the data (held out entirely in one fold, so no strategy can learn them there): fees, housing, income, transfers.

## Confusion matrix · rules

| true \ predicted | fees | fuel | groceries | health | housing | income | restaurants | shopping | subscriptions | telecom | transfers | transport | utilities | unlabelled |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| fees | 4 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| fuel | 0 | 18 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 6 |
| groceries | 0 | 0 | 223 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| health | 0 | 0 | 0 | 14 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| housing | 0 | 0 | 0 | 0 | 12 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| income | 0 | 0 | 0 | 0 | 0 | 12 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| other | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 6 |
| restaurants | 0 | 0 | 0 | 0 | 0 | 0 | 105 | 0 | 0 | 0 | 0 | 4 | 0 | 3 |
| shopping | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 65 | 0 | 0 | 0 | 0 | 0 | 0 |
| subscriptions | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 47 | 0 | 0 | 0 | 0 | 1 |
| telecom | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 19 | 0 | 0 | 0 | 5 |
| transfers | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 12 | 0 | 0 | 0 |
| transport | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 112 | 0 | 0 |
| utilities | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 24 | 0 |

## Confusion matrix · model

| true \ predicted | fees | fuel | groceries | housing | income | other | restaurants | shopping | subscriptions | telecom | transfers | transport | utilities |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| fees | 0 | 0 | 0 | 0 | 0 | 0 | 4 | 0 | 0 | 0 | 0 | 0 | 0 |
| fuel | 0 | 0 | 5 | 0 | 0 | 4 | 2 | 9 | 0 | 0 | 0 | 1 | 3 |
| groceries | 0 | 0 | 113 | 0 | 0 | 9 | 36 | 20 | 2 | 0 | 0 | 41 | 2 |
| health | 0 | 0 | 8 | 0 | 0 | 0 | 4 | 0 | 0 | 0 | 0 | 2 | 0 |
| housing | 0 | 0 | 0 | 0 | 12 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| income | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 12 | 0 | 0 |
| other | 0 | 0 | 0 | 1 | 0 | 3 | 0 | 1 | 0 | 0 | 0 | 1 | 0 |
| restaurants | 1 | 0 | 19 | 0 | 0 | 0 | 8 | 3 | 5 | 0 | 0 | 76 | 0 |
| shopping | 0 | 1 | 10 | 0 | 0 | 19 | 18 | 2 | 1 | 0 | 0 | 9 | 5 |
| subscriptions | 0 | 0 | 6 | 0 | 0 | 0 | 4 | 0 | 26 | 9 | 0 | 3 | 0 |
| telecom | 0 | 0 | 1 | 0 | 0 | 0 | 4 | 0 | 12 | 0 | 0 | 2 | 5 |
| transfers | 0 | 0 | 0 | 0 | 1 | 11 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| transport | 0 | 0 | 21 | 2 | 0 | 6 | 67 | 10 | 2 | 0 | 0 | 2 | 2 |
| utilities | 0 | 0 | 0 | 0 | 0 | 0 | 3 | 8 | 5 | 8 | 0 | 0 | 0 |

## Confusion matrix · hybrid

| true \ predicted | fees | fuel | groceries | health | housing | income | other | restaurants | shopping | subscriptions | telecom | transfers | transport | utilities |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| fees | 4 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| fuel | 0 | 18 | 0 | 0 | 0 | 0 | 1 | 2 | 2 | 0 | 0 | 0 | 0 | 1 |
| groceries | 0 | 0 | 223 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| health | 0 | 0 | 0 | 14 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| housing | 0 | 0 | 0 | 0 | 12 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| income | 0 | 0 | 0 | 0 | 0 | 12 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| other | 0 | 0 | 0 | 0 | 1 | 0 | 3 | 0 | 1 | 0 | 0 | 0 | 1 | 0 |
| restaurants | 0 | 0 | 2 | 0 | 0 | 0 | 0 | 105 | 1 | 0 | 0 | 0 | 4 | 0 |
| shopping | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 65 | 0 | 0 | 0 | 0 | 0 |
| subscriptions | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 47 | 0 | 0 | 1 | 0 |
| telecom | 0 | 0 | 1 | 0 | 0 | 0 | 0 | 3 | 0 | 1 | 19 | 0 | 0 | 0 |
| transfers | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 12 | 0 | 0 |
| transport | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 112 | 0 |
| utilities | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 24 |
