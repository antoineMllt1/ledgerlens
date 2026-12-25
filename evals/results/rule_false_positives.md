# Rule false positives on French names

215 first names · 400 surnames · Faker 40.83.0, `fr_FR`

A name carries no category, so every match is wrong. `full names` is the share of all
first name × surname pairs where at least one of the two matches.

| matcher | first names | surnames | full names |
|---|---:|---:|---:|
| substring | 4 | 18 | 6.3% |
| word | 1 | 3 | 1.2% |

Still matched: Paul, Leclerc, Paul, Picard.
