# Find the first observed difference

A final table can hide upstream mistakes. In the bundled branch example, two events have the same timestamp. Once the first batch establishes the watermark, a strict greater-than filter drops the second event. The total changes, while the maximum timestamp stays at 7.

## Inspect two outputs

Run from the repository root with BatchRift installed. Use fresh file names. The first check exits 0. The next two intentionally exit 1.

```sh
batchrift check examples/branch/masked.json
batchrift check examples/branch/masked.json --dag --out hidden.json
batchrift check examples/branch/branch.json --dag --out propagated.json
batchrift report propagated.json hidden.json --out graph.html
```

Open graph.html offline. Select a case, a comparison and a model. The first case shows a changed parent and a downstream total. The second shows the same upstream loss with an unchanged target. The SQL tab describes the final model. An unclassified target can still have a clearly observable upstream difference.

## What is compared

The selection is one named incremental target plus its model ancestors. The worker reads unique IDs, relation names, materializations and dependency IDs from the selected dbt nodes. It records tables, views and incremental relations at the end of a successful dbt invocation. A view is evaluated at observation time. This is not a trace of intermediate states inside a SQL statement. Dependencies that dbt identifies as sources or seeds are listed as external. Their raw input tables are not separately executed model nodes.

The graph must remain the same throughout the check. Each model is compared against its own clean reference at each tested checkpoint and against its counterpart at common endpoints. A repeated execution must reproduce every observed output. Comparisons preserve ordered schemas, duplicate rows, nulls and exact DuckDB values. The case key and ignored columns apply only to the selected target. Other models use all columns and multiset comparisons. Volatile ancestor outputs can make the run inconclusive.

At each comparison, BatchRift selects every changed model without a changed transitive ancestor. If two independent branches differ, both can appear. A stable intermediate relation does not hide an earlier changed ancestor. The report selects the earliest differing endpoint, preferring a one-cut comparison at the same step, then the earliest added cut. This identifies observable differences within the declared model graph. Undeclared dependencies, missing upstream data and independent bugs can prevent a causal interpretation.

## Report contract

| Field | Meaning |
|---|---|
| verdict | Overall gate for the requested scope |
| target_verdict | Original target-only decision |
| summary, trials, edges, sql_diff, diagnosis | Target metrics and compiled SQL diagnosis |
| dag.nodes | Materialized models by dbt unique ID, with parents and external references |
| dag.comparisons | Per-model results for refresh, neighbor and additional final unsplit comparisons |
| dag.first_difference | Earliest differing evidence and the set of first observed models, or null |
| dag.different_comparisons | Number of graph comparisons with at least one differing output |

Refresh comparisons put the clean run on the left. Neighbors put the schedule without the added cut on the left. Additional unsplit comparisons put the one-batch schedule on the left. The graph result becomes sensitive when two schedules differ and mismatch for refresh-only differences. A stable target cannot override an observed ancestor failure. Exit 2 covers unsupported configurations, missing materialized parents, cycles and unstable repeats. Without --dag, the graph field is null and the original target decision controls the exit code.

Model selection currently follows one target per case. Use multiple reports to explore different targets. Ephemeral dependencies without an observable output, remote relations, volatile ancestor columns and undeclared SQL dependencies are outside this mode. Automatic shrinking still targets row differences of the selected output. For a hidden failure, keep the full case or select the affected incremental model separately.

## Convert a finding to a test

```sh
batchrift generate hidden.json --out test_watermark.py
BATCHRIFT_CASE=examples/branch/masked.json BATCHRIFT_PROJECT=examples/branch python test_watermark.py
```

The generated unittest is expected to fail until the divergence is repaired. It repeats the full case with the same scheduling options, without prefix reuse or shrinking. It checks the case fingerprint, schedule count, graph mode, overall verdict and exit code. Supply the original case, including its relative CSV files. An edited SQL implementation is allowed. A changed fixture, missing project, incompatible report or inconclusive execution cannot make a failing test pass. The script embeds a digest, flags and expected coverage. It contains no raw rows, SQL or local file paths. The test verifies consistency against the current project's own full refresh. It cannot catch a regression shared by both paths.

Reproduce the negative and positive controls using disposable project copies.

```sh
python validation/verify_guards.py branch
python validation/verify_guards.py masked
python validation/verify_guards.py payments --checkout checkouts/payments
```

The first two controls use monotonically increasing event IDs in place of a tied timestamp. The third changes only the copied payment window from seven to eight days. Each change repairs the supplied fixture. Neither is a general fix for arbitrary arrivals. The script leaves the source checkout unchanged.

## Offline explorer

The report command accepts one or more completed batchrift.check/4 JSON files. It creates a self-contained HTML page with no external resources. Generated dashboards are snapshots. A case selector filters models and verdicts, the graph supports horizontal scrolling, and the schedule tab lists target checks. The top finding always describes the case's first difference. The node panel shows the currently selected comparison. Without --dag the explorer can only display the target and its refresh comparisons. Treat HTML reports as data-bearing files. They contain the supplied JSON, including any extra metadata.

Rebuild the included example with `python validation/dashboard.py review.html`. Only open trusted reports. Use the JSON evidence for automation.

The optional browser smoke test requires Playwright and Chromium. Run python validation/check_browser.py with a Playwright installation. Set BATCHRIFT_CHROMIUM to a local executable when the default browser is unavailable.
