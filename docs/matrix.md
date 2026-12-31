# Comparing incremental dbt results across engines

A run asks two separate questions. Does changing a batch boundary change a model's persisted output? Do DuckDB and PostgreSQL return the same columns and rows for that schedule? Two engines can lose the same late event. They can also agree with their own full refreshes while producing incompatible column types.

## Prepare the runtime

Use Python 3.12 and a trusted, disposable checkout. For paired checks put matching PostgreSQL 16, 17 or 18 server binaries on PATH, with postgres beside the resolved initdb executable. The driver and dbt adapter come from the Python extra. Supply the server binaries separately. Use a non-root POSIX account and permit loopback TCP. No database URL, existing cluster or production profile is needed.

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-postgres.txt
python -m pip install ".[postgres]"
python -m pip check
initdb --version
batchrift matrix examples/division/case.json --jobs 2 --history runs.sqlite --out division.json
batchrift history runs.sqlite --out runs.html
```

The matrix command deliberately exits 1. For the integer division in this example the second step evaluates 5 divided by 2 before casting to a decimal. DuckDB produces 2.50 and PostgreSQL produces 2.00. Both engines are stable across schedules. Three of the five paired comparisons differ. Inspect the two refresh tasks first, then inspect the one-step and two-step schedules. The JSON contains counts, with row values kept private.

`--engine duckdb` works with the base installation. Use `--engine postgres` for PostgreSQL alone. Both modes report parity as `not_requested`. The default is `both`. A missing engine fails the paired run. BatchRift never silently drops an engine.

## Execution contract

1. Read the same [case](cases.md) and resolve explicit or planned schedules. Use the same budget and seed for subsequent candidate tests.
2. Stage dbt resources and installed dependencies. Each worker receives a private copy, a generated profile and a separate interpreter. Each PostgreSQL worker creates a fresh cluster. A worker uses separate databases for the two executions of each task.
3. For every end step in a plan, build a fresh full-refresh reference through that step. An incremental plan starts with a new database. Apply each group of changes in order, then run dbt on the target and its selected ancestors. Check that inputs remain intact and the target is a local incremental table. Repeated outputs must match.
4. Compare each incremental checkpoint with its reference. Compare final outputs with the unsplit plan and check intermediate common ends after a single changed cut for neighboring plans. For two engines, also compare corresponding tasks at every end step.
5. Emit a `batchrift.matrix/1` document after complete execution. An optional history entry contains a compact summary. No report is returned as successful after an adapter failure.

The `--jobs` ceiling is 1 to 4, default 2. With one job the two engines run successively. With two or three jobs in paired mode there is one worker per engine. Four jobs allow two groups of tasks per engine. Work is balanced using the estimated number of invocations. With --reuse-prefixes, schedules with the same first cut stay together. See [the operations guide](operations.md) for restrictions. Steps within a schedule stay serial. Each dbt invocation uses one thread. `--timeout` is a positive number of seconds per worker subprocess, default 900. Startup, staging, cluster setup and cleanup are separate. Concurrency increases disk and memory needs. The 1, 2 and 4 worker checks establish reproducibility on the payment case. They provide no speedup guarantee.

### Comparison rules

The schema includes column order, names and supported logical types. Text and varchar share a family, as do numeric and decimal. Widths of integers and floating-point types remain significant. Numeric precision and scale declarations, column nullability, indexes, constraints and collation metadata are outside this comparison. Decimal strings use exact values without insignificant trailing zeros. Floating-point values use exact finite representations with signed zeros collapsed. Aware timestamps use UTC. Naive timestamps remain naive. The portable types include boolean, smallint, integer, bigint, float, double, decimal, varchar, date, timestamp, timestamptz and UUID. Unsupported types and nonfinite values stop the run.

Compare unordered rows with duplicate counts preserved. Key fields, if provided, must be unique and non-null. Ignored fields are excluded from the observed output. A schema mismatch lists differing positions and names or types. Directional row differences then remain null. In a paired comparison the left side is DuckDB. Within a refresh comparison it is the reference. An unmatched value update can contribute one row in each direction.

The matrix observes only the target. For DuckDB graph tracing, reduction, diagnosis, prefix reuse and generated guards use `check`. Portable checks materialize small result sets and input snapshots in memory and write private observations temporarily. Use the separate volume harness for large internally generated tables. Do not assume a successful plan covers untested input partitions or equivalent business meaning.

| Exit | Meaning |
|---|---|
| 0 | Stable on the tested schedules and equal where paired, or an auxiliary command completed |
| 1 | Different across engines, sensitive to grouping, or a refresh mismatch |
| 2 | Invalid input, adapter failure, unsupported comparison, repeatability failure or another incomplete operation |

Cross-engine differences take precedence in the top-level verdict. Each engine retains its own verdict. Keep the full report when investigating. The SQLite summary omits detailed diffs.

## Evaluate a proposed change

Start from a failing `batchrift.check/4` report with a diagnosis on the target. Recreate the ledger proposal and run it without editing the checkout.

```sh
batchrift suggest evidence/ledger-broken.json --project examples/ledger --out ledger-proposal.json
batchrift matrix examples/ledger/broken.json --engine duckdb --jobs 2 --proposal ledger-proposal.json --out ledger-candidate.json
batchrift history ledger.sqlite --add evidence/ledger-broken.json ledger-candidate.json --out ledger.html
```

The three supported hypotheses are narrow text transformations. A bounded lookback increases the single matched window by one unit. A matching QUALIFY clause can be removed for additive movements. For a strict maximum filter supply a distinct `--cursor` visible on both sides that increases strictly with ingestion. Review duplicate handling, input guarantees, data retention and recomputation cost. The matcher skips starts inside recognized SQL comments, quoted strings and Jinja token ranges. It does not interpret arbitrary templates. Unsupported or ambiguous inputs fail closed.

The suggestion includes a short SQL fragment, rationale and digests of the input, staged resources, original SQL and candidate SQL. A replay regenerates the proposal locally and rejects any differences. The edit is applied to the private copy only. Review several representative cases before implementing a change upstream. A passing probe is evidence about the tested case.

## Review SQL dialect differences

Run the original project first. For a reviewed PostgreSQL variant use a second physical checkout and `--postgres-project` on a paired run. The original project stays on DuckDB. Each project receives the same inputs and must contain the case model. The report records both staged digests and inventories. This option cannot be combined with a proposal. A passing comparison of variants is specific to both copies. BatchRift does not translate arbitrary dialects.

## Keep and compare history

```sh
batchrift history archive.sqlite --add evidence/payments-reduced.json evidence/v5/matrix/payment-original.json
batchrift history archive.sqlite --add evidence/v5/matrix/payment-candidate.json --out comparison.html
batchrift history archive.sqlite --out next-snapshot.html
```

Use a dedicated local .sqlite, .sqlite3 or .db file. Imports append one entry per report in a transaction. The timestamp describes import in UTC. Repeated imports create additional entries. To store an entry at run time use `matrix --history`. The database and a requested report file are separate writes. Preserve original JSON files for auditing and backups. Do not import untrusted databases or reports.

Open the exported HTML locally. Filter by verdict, model or case prefix. Select a run and compare other reports with the same case digest and model. Review the project hash and worker and schedule counts. A graph verdict can include upstream findings while the engine table shows target-specific results. Import order does not establish execution order. Re-export to a fresh file to see new entries. The HTML works with no server or network connection.
