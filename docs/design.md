# Execution and report semantics

## Isolation and reference

The CLI validates inputs, resolves CSV content once and starts a separate worker interpreter. The worker stages trusted resources without existing profiles or build artifacts. The worker uses the [dbt programmatic interface](https://docs.getdbt.com/reference/programmatic-invocations) serially. Every schedule, repeat and full refresh receives a distinct database file with the same logical catalog name. Data persists only between checkpoints of the same schedule. The project directory is shared within a worker. Files written by project code outside the database are not reset.

1. Materialize the raw tables for the current input prefix. Verify that their schema and contents survive a temporary Parquet round trip.
2. Invoke the actual dbt-duckdb adapter. A reference always uses --full-refresh. Each schedule begins with a missing target and then reuses its materialized target.
3. Require an incremental model without a full_refresh override. Verify that the adapter reported success, target identity remained consistent and raw tables still have the expected schema and row multiplicities.
4. Remove explicitly ignored columns, check optional keys and take a private output snapshot. Compare its schema, count and both directions of EXCEPT ALL against the live table. Unsupported conversions fail the check.
5. Repeat each calculation in an independent database. A discrepancy between repeats is inconclusive. Two matching executions cannot establish determinism under all conditions.
6. Compare against the corresponding full refresh and against neighboring schedules at common endpoints after the extra cut. Reference results are reused per endpoint.

These checks validate behavior for a particular local fixture. They do not establish correctness of the business logic, validate the original warehouse environment or guarantee that a project uses every supplied table. A stale record outside a documented lookback can be expected behavior.

The optional [prefix reuse mode](performance.md) forks a closed copy at a shared ordered history. It never shares database state between repeats. Reduction always uses independent replay.

## Machine-readable reports

Successful evaluations use format batchrift.check/4. With --dag the overall verdict covers all observed models. See the [graph guide](graph.md) for target_verdict, earliest observed differences and per-model metrics. The [SQL comparison and diagnosis](analysis.md) summarize the compiled target and the first differing neighbor. The planning field records the strategy, signals, seed, coverage and estimated search cost. The packages array identifies staged resources. Optional reduction records probe counts and confirmation results. See [Planning](planning.md) for the distinction between search cost and reduction cost. The model and resolved target include the selected graph, alias and configured strategy. The versions field lists runtime packages. The project digest covers staged resource paths and bytes. The case digest covers the expanded JSON payload with planning defaults and input order. Runtime settings such as prefix reuse, reduction and the absolute project path are excluded. A different encoding or column order can change the digest.

| Report area | Interpretation |
|---|---|
| summary.tested_plans and possible_plans | Observed schedules and all possible partitions of the supplied atomic steps |
| summary.plans_differing_from_refresh | Schedules with one or more differing checkpoints |
| summary.final_differences_from_unsplit | Schedules whose last result differs from the one-batch run |
| summary.changed_pairs | Neighboring pairs with a difference at any compared checkpoint |
| trials[].checkpoints[].vs_refresh | Left is the clean reference, right is the observed schedule |
| edges[].comparisons[].diff | Left is the schedule without the extra cut, right is the schedule with it |
| left_only and right_only | Multiset differences including duplicate counts |
| missing_keys, extra_keys, changed_keys | Left keys missing on the right, new keys on the right and shared keys with changed values |
| changed_columns | Number of shared keys differing per changed non-key column, using NULL-safe comparisons |

Schema checks use ordered names and logical types. A schema mismatch is a difference and suppresses row-level metrics for that comparison. Exact equality uses DuckDB semantics. No numeric tolerance, sorting assumption or implicit null substitution is applied. A changed row normally contributes to both directional differences. Raw key values are not included.

Partial plans can leave isolated schedules with no neighboring comparisons. The final unsplit comparison still applies. A sensitive verdict takes precedence over a refresh mismatch. A transient discrepancy can disappear before the final result. Check the earliest differing shared endpoint before drawing a conclusion.

Invalid setup and unstable results use a short inconclusive verdict with a reason. The CLI may stop before creating any file. Consumers should use a fresh output path, check the process exit code and reject an unexpected or incomplete report.
