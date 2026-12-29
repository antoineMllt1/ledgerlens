# Rule false positives on French names

215 first names · 400 surnames · Faker 40.83.0, `fr_FR`

A name carries no category, so every match is wrong. `full names` is the share of all
first name × surname pairs where at least one of the two matches.

| matcher | first names | surnames | full names |
|---|---:|---:|---:|
| substring | 4 | 18 | 6.3% |
| word | 1 | 3 | 1.2% |

Still matched: Paul, Leclerc, Paul, Picard.

## In a card line and in a transfer

Share of full names that trigger a rule in `CB <name>`, and in at least one of the wordings of a
transfer listed below.

| names | first names | surnames | card line | transfer | still matched in a transfer |
|---|---:|---:|---:|---:|---|
| fr_FR | 215 | 400 | 1.21% | 0.00% | none |
| de_DE | 2002 | 404 | 0.15% | 0.00% | none |
| en_GB | 364 | 500 | 0.47% | 0.00% | none |
| en_US | 690 | 1000 | 0.34% | 0.00% | none |
| es_ES | 934 | 1085 | 0.00% | 0.00% | none |
| it_IT | 458 | 1164 | 0.09% | 0.09% | Pizzamano |
| nl_NL | 499 | 1073 | 0.20% | 0.00% | none |
| pt_PT | 201 | 96 | 0.00% | 0.00% | none |

## One answer whatever the wording

Share of French full names that trigger a rule in each wording of a transfer.

| wording | full names |
|---|---:|
| `VIR SEPA <name>` | 0.00% |
| `VIR INST <name>` | 0.00% |
| `VIR PERMANENT <name>` | 0.00% |
| `Sent money to <name>` | 0.00% |
| `TRANSFER To <name>` | 0.00% |
| `TRANSFER Payment from <name>` | 0.00% |
