# Writing a case

A case is a UTF-8 JSON object. Choose atomic steps based on the ingestion contract. Never put half of a transaction on either side of a boundary unless the upstream system permits that split.

## Example

This case assumes a local project with an incremental model named orders, an upstream raw.orders source, and an order_id in the output. The packaged ledger is a runnable starting point.

```json
{
  "project": "../analytics",
  "model": "orders",
  "key": ["order_id"],
  "ignore": ["processed_at"],
  "vars": {"lookback_days": 7},
  "relations": {
    "raw.orders": {
      "mode": "append",
      "columns": {
        "order_id": "INTEGER",
        "amount": "DECIMAL(12,2)",
        "seen_at": "TIMESTAMP"
      }
    }
  },
  "steps": [
    {"raw.orders": [[1, "10.50", "2026-01-10 09:00:00"]]},
    {"raw.orders": [[2, "20.00", "2026-01-10 09:00:00"]]},
    {"raw.orders": [[3, "33.00", "2026-01-11 11:00:00"]]}
  ]
}
```

## Contract

| Field | Behavior |
|---|---|
| project | Optional path relative to the case. Defaults to the case directory. The CLI --project flag overrides it using the current working directory. |
| model | Required simple dbt node name in the root package. The physical output alias is resolved through dbt. |
| relations | One to 32 physical schema.table names. Use the resolved names seen in the local DuckDB catalog. |
| columns | Nonempty ordered mapping of unique identifiers to DuckDB types. Field order determines array positions. Preserve it when editing JSON. |
| mode | append adds rows. replace clears that relation before loading its new rows. Each relation has its own mode. |
| steps | Two to 64 ordered objects. A step may change multiple relations. Omitted tables retain their state. Every declared table must occur at least once. |
| plans | Optional explicit arrays of cuts. Omit for automatic selection. |
| budget | Maximum number of smart schedules including the baseline, from 2 to 32. |
| seed | Unsigned 32-bit value for reproducible tie breaking. |
| watch | Up to 16 schema.table.column names. See [Planning](planning.md). |
| package_pins | Optional complete map from dependency name to reviewed resource digest. See [Packages](packages.md). |
| key | Optional list of non-null, jointly unique observed columns. A duplicate or NULL key makes the check inconclusive. Omit to compare row multiplicities without a key. |
| ignore | Optional list of volatile columns to exclude in every comparison. Each must exist and cannot be a key. Review exclusions carefully. |
| vars | Optional object passed unchanged as JSON to dbt on every run. Never place secrets here. |

Use simple identifiers beginning with an ASCII letter or underscore, followed by letters, digits or underscores. Types include BOOLEAN, TINYINT, SMALLINT, INTEGER, BIGINT, HUGEINT, FLOAT, DOUBLE, VARCHAR, DATE, TIMESTAMP, TIMESTAMPTZ, TIMESTAMP_NS, UUID and DECIMAL(p,s) with precision up to 38. DuckDB performs conversions at load time. Use strings for exact decimal and timestamp values. Snapshot types must survive the Parquet round trip. Unsupported round trips are inconclusive.

A relation in a step accepts an array of rows or a CSV path below the case directory. CSV files need headers identical to the declared names and order. A literal backslash followed by uppercase N represents SQL NULL in CSV. Use JSON null inline. An empty string is distinct from NULL. An empty array clears a replace-mode table and adds no rows to an append-mode table. An empty object is a no-input step. A cut before it can test a retry.

## Schedules

Numbers in a plan are **one-based positions after which dbt runs**. The last run is implicit. For four steps, [] gives a single batch of four and [1,3] gives batches of one, two and one. Steps inside a batch are applied sequentially before dbt sees the result. Two consecutive replacements therefore expose only the last snapshot when grouped together.

By default, two through five steps generate every contiguous partition. Six through 64 steps use a deterministic budget of eight schedules. To specify your own schedules within this limit, use a field such as `"plans": [[], [1], [3], [1,3]]`. Include the unsplit plan once. Supply two to 32 distinct plans with strictly increasing internal cuts. Input order is fixed. If the SQL needs ordering, provide a sequence column and explicit sorting. SQL row order is never inferred from file order.

A refresh and a repeated refresh run from empty databases at each distinct observed endpoint. An incremental schedule also runs twice. With prefix reuse off, the total search invocation count is twice the sum of the distinct endpoint count and the number of checkpoints across all plans. Three exhaustive steps require 22 dbt invocations. Four require 48. See [performance](performance.md) for the optional reuse formula. Keep fixtures small and choose the timeout accordingly.

## Project requirements

BatchRift copies declared SQL, YAML, Markdown and CSV resources into temporary storage. Project selection is equivalent to dbt run --select +model. Preinstalled registry packages and in-project local packages are supported under the [offline package rules](packages.md). Python models, project start/end hooks, nonstandard log or target paths and symlinked resources are unsupported. Local macros are executable. Model-level hooks may run. No external project profiles are loaded. The profile name is overridden to batchrift, the target to local, the database to lab and the default schema to main. Projects depending on a different target name, external attachments, secrets, remote extensions or the system clock may require a dedicated local project.

Provide inputs for upstream sources, seed relations or snapshot relations as physical local tables. dbt run builds selected SQL models. It does not invoke dbt seed, snapshot, test or deps. To feed an existing seed referenced with ref(), keep the original seed definition in the checkout and declare the resolved local relation in the case. See the industrial example in validation/cases.py.

## Diagnostics

Use validate first. It checks JSON, fixture shapes, paths and project staging. It does not compile dbt, validate table bindings or test SQL conversions. A successful check also requires a successful target node, a persistent output table, unchanged inputs and repeated matching output. Use --debug only in a private terminal. The --timeout value applies to the worker, in seconds, and defaults to 600. Existing report paths are refused. After any failed invocation discard stale artifacts.

## File descriptors in matrix mode

For large inputs, use a file object such as `{"file":"part.parquet"}` or `{"file":"part.csv"}` in a step. See [the file input guide](operations-0.8.md) for schema requirements, mode restrictions and resource usage. Bare CSV strings retain the original eager behavior.
