# File ingestion, diagnosis and selective checks

BatchRift 0.8.0 adds three commands and an optional analysis mode for the matrix adapter. Existing JSON arrays, plain CSV path strings and previous reports remain supported. Install the wheel and dependencies described in [the validation report](validation-0.8.0.md). Run the examples in a trusted checkout and use a new path for each output.

## 1. Bind a local file to each step

```json
{
  "model": "received",
  "relations": {"raw.events": {"columns": {"id": "BIGINT"}}},
  "steps": [
    {"raw.events": {"file": "start.csv"}},
    {"raw.events": {"file": "finish.parquet"}}
  ]
}
```

The bundled example uses two small CSVs. The scale harness generates the mixed case above. To run the bundled example with DuckDB, use the following command.

```sh
batchrift matrix examples/ingest/case.json --engine duckdb --stream --profile-run --explain --out observed.json
```

To exercise both adapters, add PostgreSQL dependencies and local executables as described in [the streaming guide](streaming.md). Replace --engine duckdb with --engine both --pg-major 18.

| Setting | Behavior |
|---|---|
| File descriptor | Exactly one file key. Relative .csv or .parquet path below the case directory. Absolute paths, traversal, links, globs and URLs are rejected. |
| CSV | UTF-8, exact header including order, comma delimiter and double-quoted fields. The reserved token `\N` represents null. An empty text value remains empty. Text is cast by the destination table. |
| Parquet | The column order, names and DuckDB logical types must match the declaration. Use portable scalar types for both adapters. |
| Append and replace | Applied per atomic step. A replacement clears the relation even when a file contains no data rows. |
| Planning | Explicit schedules and ordinary budgeting work. A watch list requires inline rows or the original CSV string form. |
| Other commands | Use the file object with matrix --stream or ci. The original check, plan, validate and shrink paths retain their original input format. |

The loader copies and hashes one file at a time with a 1 MiB Python buffer. It validates file structure and counts rows on that copy. The case digest includes format, SHA-256 and row count. Moving an identical file under the case root preserves the digest. Changing encoding or physical file bytes can change it. Paths are excluded from the report. Supply complete immutable files and avoid editing data during a run.

DuckDB performs set-based inserts from the staged copy. PostgreSQL receives a temporary quoted CSV produced by DuckDB and consumed via COPY FROM STDIN. This keeps bulk rows out of Python lists. Conversion can still use native buffers and storage. The existing source mutation checks, independent repeats and exact target comparisons remain enabled. Count checks detect missing rows during ingestion. SQL types, time zones and null conventions still need review.

The extra inputs list describes file occurrences in case order. The checkpoints array records target counts per engine, task and step. It excludes independent repeat copies. The CLI never packages private temporary snapshots in its reports.

## 2. Inspect the first failure

```sh
batchrift diagnose evidence/v8/matrix/payments-18.json --out cause.json
```

A completed stable matrix returns exit 0. A reproduced difference returns exit 1 and writes a diagnosis. Invalid or incomplete input returns exit 2. The diagnosis command can also inspect older completed matrices that lack SQL evidence.

The earliest failing checkpoint can contain several witnesses. Each names its scope, task and step, with cuts preceding that step. For a single engine, the left side is the clean prefix refresh and the right side is the incremental result. For paired checks, left is DuckDB and right is PostgreSQL. A row only on the left contributes to missing_rows. A row only on the right contributes to extra_rows. Differences in both directions are grouped under changed_rows without assuming key-level updates. Schema drift is recorded independently.

Use matrix --explain to compare the compiled DuckDB target across refresh, first build and incremental execution. BatchRift removes the per-run catalog name from structural references before comparing query trees. It preserves literals. SQL text stays in the private execution directory. A single consistent shape per phase allows a hypothesis about a bounded lookback, strict maximum filter or ranked-row selection. Unavailable or variable structures suppress this inference. The explanation does not determine the matrix verdict. PostgreSQL-only runs retain row evidence.

To test a hypothesis, change one factor in a separate project copy. Hold the inputs, plans, engine and clean reference constant. The release probes in validation/probe8.py demonstrate this process on two reviewed models. Check the result on unseen data before accepting a change.

## 3. Select, preflight and execute

```sh
python validation/parse_project.py examples/ingest private-manifest.json
batchrift ci private-manifest.json --project examples/ingest --cases-dir examples/ingest --changed models/received.sql --results-dir selected --out selection.json
```

Use a complete current manifest from the same reviewed checkout and a dedicated case directory containing only case JSON files and their inputs. The project name is checked. A trusted manifest from the correct revision remains the caller's responsibility. The command accepts --base with an earlier manifest, --changed with one or more project-relative paths and --git-base with a full hexadecimal commit ID. These sources can be combined. The Git path compares the supplied commit to HEAD in the project subdirectory. It includes both sides of renames. Use explicit paths for uncommitted changes, fixtures stored elsewhere and changes to project-wide tooling.

The selector follows declared dbt model, source, patch and macro dependencies. Unknown paths inside the project select all current local models. For deleted resources include the earlier manifest. Select a full run if metadata is incomplete. Coverage is registered by target model name. Validate data sufficiency during review.

- Missing cases block the selection before dbt execution and return 1.
- An empty affected incremental set returns 0 with an explicit reason.
- Covered selections run serially using DuckDB by default. Use --engine both with a matching --pg-major for compatible projects. Generated port plans are available through matrix separately.
- The runner compares project and case digests against the preflight values. Each completed run can be stored under a fresh --results-dir. Any observed failure blocks the selection. Invalid input or execution errors return 2 and can leave earlier completed records for inspection.

The selective GitHub Actions job exercises the bundled project with read-only repository permissions. It uses the PR base when provided and a project-wide change otherwise. Adapt the two example paths to the reviewed project and registry. Never execute an untrusted project in a privileged or secret-bearing environment. A green selective run covers its selected cases only.

## 4. Track regressions

```sh
batchrift history history.sqlite --project-label Ledger --add evidence/v8/ledger/run-1.json evidence/v8/ledger/run-2.json evidence/v8/ledger/run-3.json
batchrift regressions history.sqlite --html review.html --out history.json
```

Import in chronological order. SQLite IDs express import order. A project label intentionally joins reviewed revisions. Without a label, the project digest must match. The workload fingerprint retains the model, input digest, engine and adapter builds, tasks, workers, prefix reuse, stream batch setting, compiled analysis mode and any variant digest. Different physical inputs can create a new workload even if their logical rows are equal.

Only profiled matrices with an identity are eligible. Reimported measurements are excluded within the same group. The timeline distinguishes first observation, stable, regression, persistent failure and recovery. The first failing observation alone cannot establish a regression. Stable results also receive a duration limit after three compatible prior stable observations. The maximum window is 15. The margin is the largest of 20% of the median, three median absolute deviations and 250 ms. The candidate duration never contributes to its own limit.

Regressions generates an informational JSON summary and optionally a self-contained HTML file. It returns 0 for successful generation even when the history contains failures. Use gate or trend to enforce a decision. The viewer runs offline, supports project and result filters, and shows per-run evidence and any timing limits. Project labels, model names and file digests can be sensitive.

## 5. Run the large tests

Use a private, disk-backed temporary directory. The volume test performs repeated sorts, reads and writes. Start with at least 12 GiB of free scratch space for this single-column example and monitor free space. Wider results or concurrent tests can require significantly more. Run the two tests separately to reduce interference.

```sh
mkdir -m 700 scratch
export TMPDIR="$PWD/scratch"
python validation/scale8.py quick-scale.json --rows 10000
python validation/endurance.py quick-recovery.json --rows 10000 --cycles 2
python validation/scale8.py scale.json --rows 100000000
python validation/endurance.py recovery.json --rows 100000000 --cycles 120
```

The scale harness uses Linux process-tree RSS sampling and a disposable dbt project. The recovery harness is a separate DuckDB test. Each child commits a marker, starts a new transaction, inserts two sentinel rows and exits without closing the database. The parent reopens the database, checks the entire ordered sequence, sum, count and committed markers, then checkpoints. The positional invariant is specific to this insert-only fixture. This procedure tests abrupt process exit on one host. It cannot establish behavior after a power outage, storage failure or a long-running production workload.
