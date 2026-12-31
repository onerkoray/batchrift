# BatchRift 0.4.0 verification report

**29 December 2026 · Local execution · Linux x86-64 · Python 3.12.16**

A target-only check passed while an upstream incremental model silently lost a tied event. Graph mode identified the first observed difference in accepted, preserved the stable target verdict and returned a failing overall gate. A second case propagated the same loss into the final sum. Three generated regression tests reproduced their respective failures and passed after fixture-specific repairs.

## Graph results

The 16 explorer cases comprise 12 external checks, two ledger controls and two branch examples. They contain 180 comparisons across matching checkpoints, with 540 per-model comparisons. In 45 comparisons at least one model differed. These counts exclude repeatability checks, separate scale tests, and executions of generated tests. Each row in the following table describes one distinct graph, even when tested on multiple inputs.

| Selected target | Observed models | First observed difference on the supplied inputs |
|---|---:|---|
| fct_energy_efficiency | 6 | None |
| dim_territories | 2 | None |
| fct_payments | 3 | Target only, on the tested out-of-window arrivals |
| fct_energy_hourly | 5 | Target only, on the tested out-of-window arrivals |
| balances | 2 | Target only, with the faulty ranking rule |
| totals | 4 | accepted, followed by an incorrect sum |
| masked | 3 | accepted, with the target still matching |

The four external projects cover 16 distinct selected models. No upstream divergence was observed in those projects. The two controlled branch cases demonstrate actual upstream detection. They share the same original events. The focus of this experiment is observability. Declared dependencies and output differences alone cannot establish a unique cause.

## Generated regression tests

| Case | Original check | Change in a disposable copy | Repaired check |
|---|---|---|---|
| Branch total | Failed | Use the ordered ID instead of the tied timestamp | Passed |
| Masked result | Failed | Same change in the ancestor | Passed |
| Reduced payment | Failed | Widen the copied target's seven-day window to eight days | Passed |

The original checkout stayed unchanged. The guards checked the same input digests in both runs and exited 1 on the original discrepancy and 0 after repair. Each proposed change applies to the supplied fixture. Review real ingestion guarantees before changing a production model. Run the three verification commands in docs/graph.md to reproduce this exercise.

## Scale and memory

| Workload | Input events | Models | Elapsed seconds | Sampled peak RSS | Samples | Final result |
|---|---:|---:|---:|---:|---:|---|
| External payment model | 100,000 | 3 | 112.944 | 473.09 MiB | 1,895 | 100,000 vs 99,999 payments |
| Bundled transfer ledger | 1,000,000 | 2 | 121.100 | 781.62 MiB | 1,969 | Two equal balances |

The measurements use synthetic CSV events. The payment workload ran the unchanged external payment SQL. The one-million-row run used the bundled fixed transfer ledger. Each used two schedules, independent repeats, graph observation and ten dbt invocations. Elapsed time includes case loading, dbt execution, SQL comparison and cleanup. Generation of the CSV files is excluded. Peak memory is the largest sampled sum of resident sizes for the CLI and visible descendants, in MiB. Shared pages can be counted multiple times, brief spikes can be missed and concurrent jobs affected timing. These single local runs are functional checks, not throughput guarantees.

## Compatibility matrix

Twelve checks ran against unchanged target SQL in four public dbt projects. Two ledger controls used the bundled example. A sensitive result means that the tested schedules differ. Deliberate late arrivals can exceed a model's stated support window. The experiment does not establish a production defect.

| Evidence file stem | Plans | Different from refresh | Changed pairs | Independent budget | Reuse calls | Verdict |
|---|---:|---:|---:|---:|---:|---|
| industrial | 2 | 0 | 0/1 | 10 | 10 | Stable |
| territories | 2 | 0 | 0/1 | 10 | 10 | Stable |
| payments-7 | 4 | 0 | 0/4 | 22 | 20 | Stable |
| payments-8 | 4 | 2 | 2/4 | 22 | 20 | Sensitive |
| energy-48 | 4 | 0 | 0/4 | 22 | 20 | Stable |
| energy-49 | 4 | 2 | 2/4 | 22 | 20 | Sensitive |
| payments-neutral | 2 | 0 | 0/1 | 10 | 10 | Stable |
| payments-64 | 2 | 1 | 1/1 | 10 | 10 | Sensitive |
| payments-smart | 2 | 1 | 1/1 | 34 | 34 | Sensitive |
| payments-reduced | 2 | 1 | 1/1 | 10 | 10 | Sensitive |
| energy-smart | 2 | 1 | 1/1 | 22 | 22 | Sensitive |
| energy-reduced | 2 | 1 | 1/1 | 10 | 10 | Sensitive |
| ledger-broken | 8 | 4 | 8/12 | 48 | 38 | Sensitive |
| ledger-fixed | 8 | 0 | 0/12 | 48 | 38 | Stable |

The 14 compatibility reports cover 48 schedules, 96 schedule checkpoints and 48 neighboring pairs. They used 272 dbt invocations including 36 for reduction, against a calculated independent budget of 300. The two additional branch cases used ten calls each. The graph uses the existing model executions and adds snapshot and comparison work. Its disk and elapsed-time costs are separate from the invocation count.

Runtime pins were dbt Core 1.10.22, dbt-duckdb 1.10.1 and DuckDB 1.4.4. Reports use batchrift.check/4. The compatibility set used --dag and --reuse-prefixes. Four representative checks were repeated from the installed wheel with reuse disabled, one from each external project. The comparison checked every JSON field except the execution mode and its two cost fields, which were adjusted to the independent budget.

## Findings from compiled SQL

- Seven sensitive payment or energy checks point to incremental expressions combining a lower bound with an interval subtracted from a maximum. They cover two model graphs and include derived fixtures. They are not seven independent discoveries.
- The broken ledger adds a QUALIFY clause with row_number and changes both stock balances while preserving the total. The repaired ledger retains all deltas and matches every schedule.
- Six stable checks returned no_difference, including the two inclusive window controls. The industrial model also contains a lookback. Its tested data produced no difference.
- A separate live append test loses a tied event on a strict greater-than comparison. The test checks the strict_max_filter classification.
- These are candidate explanations for observed differences. The analyzer does not infer intent or prove the upstream source permits these arrival patterns.

## Release checks

- 98 adapter, analysis and integration tests passed against the installed wheel. The suite includes eight live dbt tests. Six historical lab tests passed separately, for a combined total of 104.
- All 14 compatibility reports match their 0.3.0 report digests after removing only the format, version, graph and new target verdict fields. This includes original SQL findings, input digests, schedules, reductions, dependency records and project digests. Both reduced fixture exports matched their recorded inputs.
- The local browser test opened the 16-case explorer with networking disabled at 1,360 and 390 CSS pixels. It exercised model selection, comparison switching, filters, tabs and document width. The interactive checks used Chromium.
- The planner sweep covers 3,906 configurations, all 63 supported trace lengths and 31 budgets at two seed extremes. It checks uniqueness, ordering, connectivity and stability as the schedule budget grows.
- The composite action's actual Bash body was exercised locally with a passing case, a sensitive case, an invalid input and a malformed option. Expected exits were 0, 1, 2 and 2. The script also checks the annotations and summary text for the applicable cases. Hosted PR checks and repository protection settings were not exercised.
- Dependency consistency, lint and formatting were checked locally. Logs are under evidence.

## Equal-budget comparison

The two 64-step cases use seed 31, one subscription and identical ordered payment rows. Payment 38 has a creation date eight days before payment 37. The neutral planner chose the midpoint after payment 32. The late payment was still inside the lookback relative to that earlier state. Watching raw.payments.created_at moved the cut to 37. The split output contained 63 payments, while the single batch and the final full refresh each contained 64. The first 37 records agreed at the intermediate checkpoint. Only two of 2^63 partitions were tested per case. This controlled example does not estimate a general detection rate.

## Failure reduction

| Target | Steps | Input rows | Accepted probes | Additional dbt invocations | Final difference |
|---|---|---|---|---:|---|
| fct_payments | 8 to 2 | 11 to 3 | 4 of 4 | 24 | One missing payment |
| fct_energy_hourly | 3 to 2 | 24 to 16 | 1 of 1 | 12 | One missing hour |

The payment search used a six-probe limit and optional row deletion. Its retained inputs include the January 20 payment, the subscription and the January 12 late arrival. The energy search used a three-probe limit with whole steps only. Each reduction preserved the exact differing rows in both directions, the watched boundary context and the same side matching the full refresh. Both candidates passed two independent confirmations and a separate check of the exported case. The search does not guarantee global minimality. The files in validation/reduced contain synthetic input values.

## External cases

### Industrial operations

The six-node selection ending at fct_energy_efficiency consumed three physical relations from the project's two original CSV snapshots. A later snapshot adds a day and corrects an earlier energy reading from 5,600 to 6,000 kWh. Input relations used replace mode and the original seed names under main_raw. The first snapshot yielded 12 output keys. The final result had 16 keys in both schedules with no row differences. This exercised the original ref graph, staging casts, rejected production handling and a seven-day incremental recomputation.

### Subscription analytics

The three-node selection ending at fct_payments used synthetic rows for one subscription and three distinct payments. The second payment arrived with a created_at timestamp seven or eight days before the first. The subscription itself was unchanged and older than the window. At seven days the model included the record. At eight days the two schedules with a cut after step one retained two final keys instead of three. Without that cut, the older row was available on the initial build.

This case intentionally models an arrival whose recorded creation time predates a previous delivery. It does not establish that the upstream system allows this arrival pattern.

### Energy platform

The five-node selection ending at fct_energy_hourly included the original schema macro, model contract, energy aggregations and weather join. Each synthetic step supplied five energy series and three weather observations. Both the raw sources and the final mart used the original project schema conventions. The updated_at column uses the runtime clock and was explicitly excluded from comparison. The business columns and source_loaded_at remained observed.

A 48-hour delay matched in all four plans. At 49 hours, two plans missed the older hour after a cut at step one. The model explicitly limits recomputation to 48 hours. This result illustrates the consequence of that policy. No upstream production incident is claimed.

### Territory dimension and locked macros

The dim_territories merge model calls dbt_utils.generate_surrogate_key. The project lock specifies dbt_utils 1.3.0. The original CSV seeds supplied three landing tables. With process_date fixed at 2025-08-01, the ten rows for that date were supplied either together or in two groups of five. Both plans produced the same ten keys and the same complete rows. This test exercises an installed registry package. A separate live test exercises an in-project local macro package.

## Provenance and replay

Use each GitHub repository API link to obtain the checkout URL. Preserve the original file bytes at the recorded revision, including mixed line endings. The release contains case builders and reports. Obtain the reviewed external SQL, seed files and macro package separately. BatchRift replaces the profile and supplies local input tables. It does not run upstream ingestion, orchestration or test suites.

| Case group | Project identifier | Git revision | dbt subdirectory |
|---|---|---|---|
| Industrial | [1461324646](https://api.github.com/repositories/1461324646) | 48f026c9951b31d604a8ba26fc87a97d7bd59690 | industrial_operations |
| Payments | [1440061664](https://api.github.com/repositories/1440061664) | 90753ad81fddc761a60c032d3435737ff43c4b48 | subscription_analytics |
| Energy | [1468185128](https://api.github.com/repositories/1468185128) | 9fb3059f0df7feddca96129c31a69939c25c3562 | transform |
| Territories | [1050436380](https://api.github.com/repositories/1050436380) | 20252440fff69ee8c1062411920794c82302349a | dbt_duckdb |

For territories, place the contents of [dbt-utils 1.3.0](https://github.com/dbt-labs/dbt-utils/tree/e164c645238ca98f21b2ecc558912b94b3d75a9f) in dbt_duckdb/dbt_packages/dbt_utils as a physical directory. Retain the project lock. The recorded staged resource digest is 346cdd9e9a22cf8d571f642c743f1a3f5c9d9b5be33cc1a3d078459e985c2220. For the other projects use the recorded revisions directly.

Install the pinned requirements and release wheel. Review every external project and dependency before executing code. From the release root with trusted disposable checkouts, run these commands in a POSIX shell.

```sh
set -e
python validation/check_evidence.py
python validation/check_graph.py
python validation/replay.py industrial --checkout checkouts/industrial
python validation/replay.py territories --checkout checkouts/territories
for variant in 7 8 neutral 64 smart reduced
do
  python validation/replay.py "payments-$variant" --checkout checkouts/payments
done
for variant in 48 49 smart reduced
do
  python validation/replay.py "energy-$variant" --checkout checkouts/energy
done
python validation/replay.py ledger-broken
python validation/replay.py ledger-fixed
```

The additional checks can be run from the release root.

```sh
python validation/verify_guards.py branch
python validation/verify_guards.py masked
python validation/verify_guards.py payments --checkout checkouts/payments
python validation/scale.py payments --rows 100000 --checkout checkouts/payments
python validation/scale.py ledger --rows 1000000
python validation/dashboard.py review.html
```

Append --independent to each replay command to exercise the standard uncached path. Run python validation/check_planner.py for the planner sweep and python validation/check_action.py for the local composite action check.

The offline checker uses the Python standard library and reads recorded evidence. The replay wrapper checks external target SQL bytes, runs the CLI and compares the entire JSON report and exit status. For the smart reduction cases it also compares the exported inputs. A matched sensitive result returns 1 from BatchRift and 0 from the wrapper. A replay mismatch fails the wrapper.

## Limits

Industrial and territory inputs came from project demonstration data. Payment and energy fixtures were synthetic. These checks cover selected model graphs and controlled inputs on local DuckDB. A full refresh can share logic errors with incremental execution. No production workload, remote CI job, Windows or macOS execution, throughput benchmark or additional runtime version is claimed.

## Checking an extracted release

From the extracted ZIP root run `python validation/verify_release.py` with Python 3.11 or later. It checks SHA-256 values for the listed files, reads the wheel and compares its Python modules against the source tree. It also checks the corresponding source archive payloads for code, tests, docs, evidence and examples. This check uses only the standard library. It ignores unrelated new files and cannot establish publisher identity. For an independent check, compare the ZIP digest with a separately trusted value before extraction.
