# Change log

## 1.0.0 · 2026-12-30

- Replay ten external dbt projects with revision-bound project checks and ordered-arrival controls.
- Keep 128-bit DuckDB aggregates exact in the portable adapter.
- Audit both recovery journals from one evidence ZIP with `batchrift qualify`. The default requires 24 hours.
- Check pull requests and merge groups against a trusted baseline. Archive the policy verdict with its job summary.
- Build verifiable Python distributions, a CycloneDX inventory and a standalone documentation site.

## 0.9.0 · 2026-12-30

- **Test PostgreSQL at scale.** Exercise the incremental and full-refresh paths of a real dbt model and verify every generated ID and amount with an independent SQL check.
- **Supervise recovery.** Interrupt writers on private DuckDB and PostgreSQL databases, reconnect automatically and audit the timed journal.
- **Challenge a proposed fix.** Generate a bounded-lookback SQL edit, freeze it and replay it against separate time periods. A changed reference or a failed holdout blocks export.
- **Gate pull requests and merge groups.** Bind paired measurements to clean Git revisions, evaluate the same base case and enforce a duration policy.
- **Try the interactive lab.** Explore every split of a four-event case, compare the outcomes and open the offline command guide.

## 0.8.0 · 2026-12-30

- **Read CSV and Parquet feeds.** Load ordered file inputs in the matrix adapter without collecting all input rows in Python. Digest a private copy of each file.
- **Diagnose differences.** Locate the first failing step and compare compiled DuckDB branches. Review observed row differences separately from inferred SQL causes.
- **Run selective CI.** Select affected models from a dbt manifest and Git changes, check coverage, then execute matching cases.
- **Check scale and recovery.** Generate a hundred-million-row input and exercise a separate local DuckDB writer interruption loop.
- **Review regressions.** Compare compatible runs and timing limits with an interactive, offline report.

## 0.7.0 · 2026-12-29

- **Pin the database major.** Request PostgreSQL 16, 17 or 18 and check the running server against the requested version.
- **Compare larger results.** Stream exact sorted rows to temporary storage. Preserve duplicate counts and validate keys across batches.
- **Replay ten million rows.** Build the same two ranges on both engines and verify the full result at five checkpoints.
- **Check performance history.** Compare a held-out duration to the median and variability of recent compatible runs.
- **Select affected cases.** Follow changed models, source definitions and macros through a dbt manifest. Find incremental targets with missing test cases.

## 0.6.0 · 2026-12-29

- Derive a proposed lookback from the maximum observed cross-step lag.
- Analyze SQL and dbt contracts and verify generated PostgreSQL variants in disposable projects.
- Balance tasks and reuse shared schedule prefixes across DuckDB and PostgreSQL within independent repeats.
- Evaluate matrix policy and baseline budgets. Add PR and merge queue workflow examples.
- Add elapsed times, cache counts and a multi-project dashboard while keeping older reports readable.

## 0.5.0 · 2026-12-29

- Add paired DuckDB and PostgreSQL checks, disposable clusters and bounded parallel workers.
- Generate restricted SQL proposals and validate staged candidates against case and project digests.
- Store compact run summaries in SQLite and export an offline comparison dashboard.
- Add a ten-million-event DuckDB workload, three reviewed PostgreSQL variants and a cross-engine division control.
- Retain the DuckDB check/4 contract and archived graph evidence.

## 0.4.0 · 2026-12-29

- Added opt-in --dag observation of the selected materialized model graph, including first divergent ancestors and a separate target verdict.
- Added the generate command for fixture-bound regression tests and the report command for self-contained HTML exploration.
- Added bulk text ingestion and a Linux workload harness with process-tree memory sampling.
- Added a branching fixture, a masked failure, generated guards and a graph gate for the local GitHub action.
- Updated the report format to batchrift.check/4. Existing input cases remain compatible. Run checks again to obtain the new graph fields. Version 3 reports remain readable as JSON but cannot be passed to the new exporters.

## 0.3.0 · 2026-12-29

- Added sql-diff for local compiled SELECT comparisons and captured target syntax fingerprints for dbt checks.
- Added the first observed witness, SQL-based hypotheses, schema findings and suggested follow-up checks.
- Added opt-in DuckDB history reuse with separate snapshots for each repeat and a preflight invocation estimate.
- Added a GitHub composite action, job summaries, annotations and a local Bash action test.
- Updated report consumers to batchrift.check/3. Existing cases, CLI exit codes and default independent replay remain supported. Read planning.independent_dbt_runs to compare search modes. SQL analysis failures leave the data verdict unchanged.

## 0.2.0 · 2026-12-29

- Added a deterministic plan command, watched high-water marks, bounded combinations and a preflight dbt invocation estimate.
- Added bounded reduction of one-cut failures with exact directional row comparisons, preserved watch context, independent confirmation and optional row deletion.
- Added offline staging for reviewed local packages and installed, locked registry packages with optional resource pins.
- Extended the report to batchrift.check/2. Existing explicit plans and small default cases retain their schedule semantics. Larger cases now default to eight schedules.
- Added an external merge model using dbt_utils, equal-budget payment comparisons, synthetic reduced cases and baseline comparisons.

## 0.1.0 · 2026-12-29

- Introduced a packaged CLI for local incremental dbt-duckdb projects.
- Added typed multi-relation JSON and CSV fixtures, atomic steps, snapshot replacement and user-specified plans.
- Added independent full refreshes, repeatability checks, exact row multiplicity and keyed comparisons.
- Added boundary pair diagnostics, a machine-readable report and CI exit codes.
- Preserved the four original lab rules and offline stock example under lab.
- Recorded five cases using three external project revisions.
