# BatchRift 0.9 operator guide

Use a reviewed local project and disposable compute. All examples assume an extracted release, an active Python 3.12 virtual environment and fresh output paths. PostgreSQL commands require an unprivileged POSIX account and matching PostgreSQL server binaries. The checker creates its own temporary database. Never supply production credentials.

## Install and verify

```sh
python validation/verify_release.py
python -m pip install -r requirements-postgres.txt dist/batchrift-0.9.0-py3-none-any.whl
python -m pip check
batchrift --version
python validation/check_release9.py
```

Use requirements.txt for DuckDB-only work. The first check reads the ZIP manifest and compares the Python distributions. The last check recomputes decisions, journal summaries, call counts and the site from bundled records. Neither command contacts a database server. See [the verification report](validation-0.9.0.md) for the measurements and pinned external projects.

## Check a bounded SQL edit

```sh
batchrift repair train.json --project project \
  --derive-from raw.payments.created_at \
  --holdout later.json later-again.json \
  --out trial.json --proposal-out edit.json
batchrift matrix train.json --engine duckdb --project project \
  --proposal edit.json --stream --explain --out replay.json
```

1. Prepare one failing training case and one to eight separate [inline cases](cases.md) with the same model, relation definitions, keys, ignored fields and variables. Choose the append-only event column corresponding to the model watermark. Use unambiguous ISO DATE, TIMESTAMP or TIMESTAMPTZ strings. The same instant expressed with a different offset counts as an overlap.
2. The DuckDB replay must identify a bounded lookback in the failing training model. A single supported interval is widened to the largest cross-step lag, rounded up to the SQL time unit. The measured lag must be larger than the old interval. The tool freezes this one edit before the holdout replays.
3. Each case runs twice per schedule and reference on both the original and staged SQL. The edited model must be stable. All reference row bags must remain identical under the case comparison rules. At least one holdout must expose a failure in the original model. A holdout may use a different schedule set.
4. Inspect the report. The training pair is index 0. A reason such as `candidate_failed_1` refers to the first holdout. The proposal file appears only on success. It is bound to the original SQL, training case and staged project digest. Use the training case for the separate export replay. Applying a proposal to the repository is a manual review decision.

The record in `pairs[].candidate.project_sha256` identifies the base project for a paired comparison. The top-level `candidate_project_sha256` identifies the edited tree. The candidate field identifies the edited SQL. Treat expressions in these reports as potentially sensitive.

Timestamp separation excludes shared instants on one selected column. It cannot establish independent provenance, guarantee other fields are disjoint or predict future lateness. Select a genuine unseen period before tuning the change. Check inclusive boundaries, time zones, join keys, longer delays and query cost. The repair command does not tune ranking filters, redesign a model or rewrite files in place.

## Interrupt and recover

Run a short paired preflight or plan a full day on a continuously available host.

```sh
python validation/long_run9.py preflight --smoke
python validation/long_run9.py day-run
```

The default is 86,400 seconds. Two jobs run concurrently in separate stores. Use `--seconds 600` for a shorter rehearsal. The default cadence waits 30 seconds between verified transactions and injects every tenth cycle. Every cycle adds 1,024 rows. The wrapper runs both verifiers, checks the summaries and writes a local evidence.zip with the two journals and five JSON files. A nonzero exit or missing final bundle requires investigation. The seven-second preflight is always marked as a smoke test.

For a single engine or a different cadence, use the CLI directly.

```sh
batchrift soak --engine postgres --restart-server --seconds 600 \
  --interval 2 --interrupt-every 5 --max-gap 60 \
  --journal pg.txt --out pg.json
batchrift verify-soak pg.json --journal pg.txt --min-seconds 600 --require-server-restart
batchrift soak --engine duckdb --seconds 600 --interval 2 \
  --interrupt-every 5 --max-gap 60 --journal duck.txt --out duck.json
batchrift verify-soak duck.json --journal duck.txt --min-seconds 600
```

Each writer commits unique, contiguous IDs and deterministic amounts. At an injection a subprocess commits, inserts a negative ID in another open transaction and exits abruptly. The supervisor expects exit 77. With `--restart-server`, a second PostgreSQL client holds an uncommitted marker while the supervisor requests immediate shutdown of the private postmaster with SIGQUIT, starts the same data directory and waits for a fresh authenticated connection. PostgreSQL runs with fsync enabled in both recovery modes. The reported restart duration ends at that connection. Full row verification follows and contributes to the observation gap.

After each operation the supervisor reopens the store, checks count, minimum, maximum and the sum of primary keys and verifies every amount. The primary key enforces uniqueness. A surviving marker, missing commit or bad amount stops the run. The verifier recomputes the ordered logical journal digest and checks cycle numbers, event types, elapsed intervals, recovery counts, gap limit, summary and requested duration. A complete run needs at least one injection. Missing the requested duration, a gap violation or a client-only run under a server requirement blocks acceptance. Empty or malformed files are inconclusive.

Allow time for the final cycle. The interval is a delay after an observation. Each new observation scans all committed rows, so cumulative work grows faster than row count. The duration limit is seven days. A host suspension, supervisor crash or incomplete journal requires a fresh uninterrupted run. Never concatenate journals. Hashes only check consistency of local evidence.

## Load 100 million rows on PostgreSQL

```sh
initdb --version
python validation/pg_scale9.py 18 small.json --rows 10000
python validation/pg_scale9.py 18 capacity.json
```

Select 16, 17 or 18 to match the server binaries on PATH. For a full run, budget at least 12 GiB of free temporary space as a starting point and monitor disk, WAL and memory. Point TMPDIR at a suitable volume. Run one major at a time. The generated model in examples/pg_scale first creates half the rows. The second call increments from the current maximum. The last call drops the result and issues a clean full refresh.

The verifier checks the compiled incremental branch, dbt completion record and each ordered output position. IDs must be exactly 1 through N and amounts must equal the expected position modulo 101 minus 50. It reads the entire table after every stage. Stored table size excludes temporary sorts, WAL and cluster files. This disposable capacity workload disables fsync and has no durability claim. It is separate from the paired adapter matrices.

## Review changes and explore results

See [GitHub checks](github.md) for revision binding and merge policy. Open [the offline site](../site/index.html) to explore eight schedules, compare version-specific build times, examine holdout failures and try the command guide. It runs local JavaScript against a small ledger example. It neither executes dbt in the browser nor fetches data.

```sh
python validation/site9.py
python validation/check_site9.py
```

The optional browser check needs Playwright with Chromium. Set BATCHRIFT_CHROMIUM to a local executable if necessary. The site generator reads the release evidence and HTML template. Change both through code review.

## Exit handling

The new CLI commands return 0 for a completed pass, 1 for a completed policy block and 2 for an invalid or inconclusive invocation. Store reports outside both Git checkouts. Preserve the original journal when investigating interrupted or blocked runs.
