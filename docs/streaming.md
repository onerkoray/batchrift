# Operating BatchRift 0.7.0

Use the commands below from the extracted repository. Install the package with the dependencies in [the verification report](validation-0.7.0.md). Supply reviewed local projects, a dedicated working directory and new output filenames. For a per-model investigation start with the [matrix guide](matrix.md).

## Select the PostgreSQL runtime

```sh
initdb --version
batchrift matrix examples/stream/small.json --pg-major 17 --stream --profile-run --out run.json
```

The first initdb on PATH selects the server beside its resolved path. The optional major check inspects that server before starting any workers and verifies the connected server version in each PostgreSQL worker. Choose 16, 17 or 18. A requested major with DuckDB alone, an unavailable server or a different running version gives exit 2. Omitting the flag retains local discovery.

Use an unprivileged POSIX account. PostgreSQL starts a private cluster with disposable credentials over loopback. Ordinary matrix commands never download a server. For repeatable Linux x86-64 tests the optional validation helper downloads a version-pinned embedded PostgreSQL package, verifies its SHA-256 digest, extracts it into a new directory and prints its binary directory. Use --archive with a local copy to avoid downloading. Inspect and trust executables before using them. The ZIP excludes server binaries and third-party checkouts.

```sh
runtime="$(python validation/pg_runtime.py 17 local-pg17)"
export PATH="$runtime:$PATH"
python validation/stream_volume.py control.json --pg-major 17 --small
```

## Choose how rows are compared

The default reads all observed rows into Python. Use --stream to keep sorted snapshots on disk for input mutation checks, repeated executions, refresh comparisons and paired results. Files live within a private run directory that is removed at normal completion or exception exit. Unexpected termination can leave sensitive data on disk.

- Signed integer columns use numeric ordering, nulls first, and a database COPY into a tab-delimited snapshot. Empty fields are null. Database grouping rejects null or duplicate keys. DuckDB uses a single thread and a 512 MB memory setting during export.
- Mixed columns use the same portable scalar conversions as eager comparison. A PostgreSQL server cursor or DuckDB fetchmany reads up to --chunk-rows at once. The default is 8,192 and the accepted range is 1 to 65,536. The setting does not control the integer COPY path. A temporary SQLite index orders canonical row bytes independently of database collation and enforces uniqueness over all batches.
- The comparator checks the schema and row counts and reads matching streams in 1 MiB blocks. If row contents differ, a sorted merge counts unmatched rows in each direction. Each duplicate occurrence counts separately. A schema difference has no directional row counts.
- The stream field in a matrix report includes chunk_rows, encodings and observed_rows. This last value sums retained target rows over all engines and checkpoints. It excludes source rows and the independent repeat used for validation.

Input case JSON, plans, wide individual values, native database sorts, dbt processes and concurrent workers still consume memory. Streaming trades disk space and sorting work for lower client allocations. It does not bound total process memory. Keep the temporary directory on fast private storage and allow additional capacity for snapshots, database files, sort spill and the operating system.

## Exercise ten million rows

The bundled model expands two inclusive ranges to signed integer pairs using generate_series. An unsplit run receives the full range. A split run receives five million rows followed by another five million. Two prefix refreshes provide the references. Each task is repeated independently. The large run needs substantially more storage than the small control. Allow at least 8 GiB free per concurrent test as a starting point and monitor free space.

```sh
mkdir -m 700 local-scratch
TMPDIR="$PWD/local-scratch" python validation/stream_volume.py scale.json --pg-major 17
```

The Linux harness checks five paired row counts, equality, the stable verdict and 20 dbt calls. The result wraps a matrix report under matrix. Extract that field before using gate or history. Wall time includes process launch and monitoring. Sampled /proc RSS covers the process tree and can miss brief peaks or count shared pages repeatedly.

## Learn a timing limit

Use a separate SQLite file for each machine class and workload environment. Keep run order chronological when importing. Use --profile-run on matrix commands for timing records. Import successful baseline reports before assessing a candidate.

```sh
batchrift history trend.sqlite --add evidence/v7/matrix/territories-17.json evidence/v7/timings/territories-17-2.json evidence/v7/timings/territories-17-3.json
batchrift trend evidence/v7/timings/territories-17-4.json --history trend.sqlite --out decision.json
```

Only stable reports with matching workload fingerprints qualify. These cover the model, case digest, task list, adapter and engine builds, worker count, reuse mode, streaming batch size and candidate or PostgreSQL variant digest. The project digest must also match by default. To compare reviewed revisions, import history with --project-label and pass the same label to trend. This relaxes the project digest match while retaining the other checks. Do not share labels across unrelated projects. CPU, operating system, contention and warehouse load are outside the fingerprint.

The latest 15 compatible distinct reports are used by default. At least three are required. Exact duplicate records and the current report are excluded by content digest. Independent runs with identical reports and identical times can count once. Older history without fingerprints is ignored. The limit in milliseconds is the ceiling of the median plus the largest of 20% of the median, three median absolute deviations and 250 ms. Configure --window, --minimum, --percent and --floor-ms. Equality passes. An excess returns exit 1. Incompatible input or insufficient history returns exit 2.

Run the correctness gate separately. A passing trend only describes duration. Inspect unusual observations before importing new baselines.

## Find downstream cases

```sh
batchrift impact target/manifest.json --changed models/staging/stg_payments.sql --cases-dir validation/fixtures --require-coverage --out affected.json
batchrift impact target/manifest.json --base previous/manifest.json --out delta.json
```

Use complete trusted dbt manifests from the same project. Pass project-relative changed paths, a baseline manifest or both. The selector follows node and macro dependencies from both versions, including removed parents. It also maps schema patches. Baseline comparison looks for resource additions and removals, dependency changes and selected SQL, checksum, configuration, column and relation metadata changes. Pass changed paths for project configuration, package locks and external inputs that are absent from the manifest. Unknown paths and global configuration select all current local models.

The output lists affected project models, incremental targets and downstream test counts. An iterative traversal records the largest shortest distance to a selected model. It reports a selection only. It does not execute SQL or downstream tests. Dynamic SQL and dependencies absent from dbt metadata can escape selection. Use a full run when the dependency graph is uncertain.

Use one reviewed directory of case JSON files per project. The selector validates case structure without requiring the referenced project checkout. It matches by model name, with no claim about data coverage. Ambiguous versioned names require review. With --require-coverage, a missing incremental case returns exit 1. Invalid inputs return exit 2. Run selected cases through matrix with the correct project override and archive the results separately.
