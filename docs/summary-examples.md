# Local GitHub summary examples

These summaries came from local --github runs using temporary GITHUB_STEP_SUMMARY files. The first uses the payment model at its seven-day boundary. The second uses an eight-day arrival. The third is the bundled ledger with the ranking filter enabled.

## BatchRift | stable

| Schedules | Different from refresh | Changed pairs | dbt invocations |
|---:|---:|---:|---:|
| 4 / 4 | 0 | 0 / 4 | 20 |


## BatchRift | sensitive

| Schedules | Different from refresh | Changed pairs | dbt invocations |
|---:|---:|---:|---:|
| 4 / 4 | 2 | 2 / 4 | 20 |

First differing neighbor through step 2, split after step 1.

**Hypothesis** `bounded_lookback`

Check arrival delay against the reload window and test the inclusive boundary.

## BatchRift | sensitive

| Schedules | Different from refresh | Changed pairs | dbt invocations |
|---:|---:|---:|---:|
| 8 / 8 | 4 | 8 / 12 | 38 |

First differing neighbor through step 3, split after step 1.

**Hypothesis** `qualify_row_number`

Check whether every event is needed before filtering to one ranked row.

