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

## `anomaly_eval.py`

```bash
python evals/anomaly_eval.py                    # downloads 32 MB once → results/anomaly_eval.{json,md}
python evals/anomaly_eval.py --synthetic-only   # offline, run in CI
```

Compares five ways to call an amount unusual at a merchant. Results in
[`results/anomaly_eval.md`](results/anomaly_eval.md). How it is built:

- **Source.** The 2014 purchasing-card lines of Oklahoma State University, public records of the State of
  Oklahoma. The script uses the copy published by CrawlerMarv with
  [an audit case study](https://github.com/CrawlerMarv/osu-pcard-audit-tool), chosen because cardholder names
  are replaced by codes there. Pinned by commit and SHA-256, not committed here, and not compared with the
  state's own file.
- **Split.** By cardholder, on a hash of the code. The method, the 2.5 ratio and the other methods' thresholds
  come from one half, the figures from the other.
- **No labels.** The alert rate is the share of real purchases flagged, good or bad alerts alike. The catch
  rate multiplies one amount at a time by 3, 5 or 10 and asks whether that line is now flagged. A fraud that
  stays inside your usual amounts is not simulated, and would not be caught.
- **Second spike.** The same with another purchase at the merchant already multiplied by 10. The two
  methods built on a median lose little, but both still catch less than ours at ×10.

The synthetic part scores the labelled spikes of 20 generated years. Its normal amounts never leave a fixed
range per merchant, so its precision of 1.0 is a property of the generator.

## `merchant_key_eval.py`

```bash
python evals/merchant_key_eval.py   # same download → results/merchant_key_eval.{json,md}
```

Checks how the detectors decide that two names are one merchant, on the file `anomaly_eval.py` uses, with the same
two halves of cardholders. Results in [`results/merchant_key_eval.md`](results/merchant_key_eval.md).

- **Same activity.** Each pair of spellings joined in somebody's purchases counts once, and is judged on the
  network's category, the one most of its lines carry. It is evidence, not a precision: on the first half, most of
  the pairs that disagree are branches of one chain filed under two categories (Office Depot, Wal-Mart), and two
  different shops of the same trade would agree.
- **Cut names** were tried (a name of 8 letters or more that starts a longer one) and left out: the pairs they add
  agree 85 % of the time instead of 95 %, for half a point of history, and the group of a line would then depend
  on which other lines are in the file.
- The three other evals group lines with the same key, so their figures moved a little when it changed.

## `duplicate_eval.py`

```bash
python evals/duplicate_eval.py                    # same download → results/duplicate_eval.{json,md}
python evals/duplicate_eval.py --synthetic-only   # offline, run in CI
```

Checks the repeated-charge alerts against the refunds in the file `anomaly_eval.py` uses, with the same two
halves of cardholders. Results in [`results/duplicate_eval.md`](results/duplicate_eval.md). How it is built:

- **Refunded.** The same person gets exactly the same amount back from the same merchant within 60 days. Each
  credit is matched to one purchase only, the latest before it.
- **Compared with what.** A repeat holds two charges, so it has two chances to be refunded. The fair reference
  is the line "same amount again, more than a week later" (1.7 %), which also has two, not "charged once".
- **What it does not say.** A cancelled hotel night is refunded without having been an error, and an error nobody
  noticed is not refunded. The share is neither a precision nor a bound on one.
- **Choices.** The one-day gap and the habit rule come from the first half. A stricter rule, which also drops
  amounts paid there on two other days, does slightly better on that half, but it would miss a
  subscription billed twice.
- **Caught if charged twice.** The share of purchases that would raise an alert with a copy on the same day. The
  others are amounts that already repeat there on another occasion.

## `recurring_eval.py`

```bash
python evals/recurring_eval.py                    # same download → results/recurring_eval.{json,md}
python evals/recurring_eval.py --synthetic-only   # offline, run in CI
```

Checks the announced dates of recurring payments against the lines that follow, with the same file and the same
two halves of cardholders. Results in [`results/recurring_eval.md`](results/recurring_eval.md). How it is built:

- **Predictions.** At the end of each month from March to November 2014, the detector only sees the lines so far.
  Those whose window goes past December 24 are not scored: the file stops at what was posted by the 31st.
- **On time.** Same person, same merchant, within the tolerance. When every charge so far had one amount, the next
  must have it too, so a price change counts as a miss.
- **Luck.** The same predictions moved by half a period. At a merchant used every three days any date is right, and
  this column shows it.
- **First prediction only.** A subscription that lasts all year is predicted up to nine times and would weigh nine
  times more than one cancelled in May.
- **A miss** can be a cancelled subscription or a card that changed hands, so this is not the share of payments
  that were wrongly called recurring.
- **Choices**, all on the first half: monthly within 4 days (2, 3 and 5 were tried), four charges when the amount
  varies, next date counted from the last charge (the median day did no better). Comparing every charge with one
  fixed due date finds more on the synthetic years, and the same trade-off on real purchases: not used.
- **Weekly and two-weekly** were dropped on that half, for lack of cases. On the other half the two-weekly ones
  come out better (61.0 % on 41 predictions, 14.6 % by luck), which was seen after the choice and changes nothing.
