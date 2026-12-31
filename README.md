# <img src="brand/logo.svg" width="36" height="36" alt=""> BatchRift

[Try the interactive demo](https://batchrift.korayoner.dev/) · [Verified 24-hour run](evidence/v10/day/BatchRift-1.0.0-24h-Verification.md) · [Open source directory](https://oss.korayoner.dev/#batchrift)

**Find the split that changes your results.** BatchRift 1.0.0 runs a local incremental dbt model against alternative groupings of the same ordered input. It compares persisted rows with clean full refreshes and identifies pairs of runs that differ by one boundary.

| Four transfers in order | Bin A | Bin B | Total |
|---|---:|---:|---:|
| One batch | 55 | 145 | 200 |
| One transfer, then three | 80 | 120 | 200 |
| Four single transfers | 55 | 145 | 200 |

In the [example model](examples/ledger/models/balances.sql), an incremental step keeps only the last new transfer. Each transfer is a delta. Discarding earlier movements shifts stock between bins even when the total is correct. Four of eight schedules diverge. Removing the last-row filter restores agreement on all eight.

[Case format](docs/cases.md) · [How checks work](docs/design.md) · [External validation](docs/validation.md) · [Offline example](lab/demo.html) · [Change log](CHANGELOG.md)

## Release 1.0.0

- Replay ten external dbt projects with revision-bound project checks and ordered-arrival controls.
- Keep 128-bit DuckDB aggregates exact in the portable adapter.
- Audit both recovery journals from one evidence ZIP with `batchrift qualify`. The default requires 24 hours.
- Check pull requests and merge groups against a trusted baseline. Archive the policy verdict with its job summary.
- Build verifiable Python distributions, a CycloneDX inventory and a standalone documentation site.

[Verification report](docs/validation.md) · [Release guide](docs/release-1.0.md) · [Interactive site](site/index.html)

From the repository root, use an isolated Python 3.12 environment.

```sh
python -m pip install -r requirements.txt .
batchrift matrix examples/ingest/case.json --engine duckdb --stream --explain --out run.json
batchrift diagnose run.json
```

Use `requirements-postgres.txt` for paired runs. See the release guide for the validation scope.

### Verified recovery run

DuckDB 1.4.4 and PostgreSQL 18.7 each exceeded 86,400 seconds on one Docker Desktop host. Across 5,713 cycles the lab checked 570 writer interruptions and 285 PostgreSQL restarts. The longest observation gap was 37.175 seconds against a 120-second limit. This measures transaction recovery with planned interruptions. It does not measure host failover.

```sh
batchrift qualify evidence/v10/day/evidence.zip --min-seconds 86400
python evidence/v10/day/audit.py
```

[Security policy](SECURITY.md) · [Contact](mailto:iletisim@korayoner.dev)

## Improvements in 0.9.0

- **Test PostgreSQL at scale.** Exercise the incremental and full-refresh paths of a real dbt model and verify every generated ID and amount with an independent SQL check.
- **Supervise recovery.** Interrupt writers on private DuckDB and PostgreSQL databases, reconnect automatically and audit the timed journal.
- **Challenge a proposed fix.** Generate a bounded-lookback SQL edit, freeze it and replay it against separate time periods. A changed reference or a failed holdout blocks export.
- **Gate pull requests and merge groups.** Bind paired measurements to clean Git revisions, evaluate the same base case and enforce a duration policy.
- **Try the interactive lab.** Explore every split of a four-event case, compare the outcomes and open the offline command guide.

[Earlier site and demo](docs/site-0.9.0.html) · [Operator guide](docs/operations-0.9.md) · [Release verification](docs/validation-0.9.0.md)

## Improvements in 0.8.0

- **Read CSV and Parquet feeds.** Load ordered file inputs in the matrix adapter without collecting all input rows in Python. Digest a private copy of each file.
- **Diagnose differences.** Locate the first failing step and compare compiled DuckDB branches. Review observed row differences separately from inferred SQL causes.
- **Run selective CI.** Select affected models from a dbt manifest and Git changes, check coverage, then execute matching cases.
- **Check scale and recovery.** Generate a hundred-million-row input and exercise a separate local DuckDB writer interruption loop.
- **Review regressions.** Compare compatible runs and timing limits with an interactive, offline report.

[Explore the results](docs/regressions.html) · [Operator guide](docs/operations-0.8.md) · [Earlier verification](docs/validation-0.8.0.md)

Run the small file example after installation. The last two commands use the archived ledger control and require no PostgreSQL server.

```sh
batchrift matrix examples/ingest/case.json --engine duckdb --stream --profile-run --explain --out run.json
batchrift history review.sqlite --project-label Ledger --add evidence/v8/ledger/run-1.json evidence/v8/ledger/run-2.json evidence/v8/ledger/run-3.json
batchrift regressions review.sqlite --html timeline.html --out timeline.json
```

## Improvements in 0.7.0

- **Pin the database major.** Request PostgreSQL 16, 17 or 18 and check the running server against the requested version.
- **Compare larger results.** Stream exact sorted rows to temporary storage. Preserve duplicate counts and validate keys across batches.
- **Replay ten million rows.** Build the same two ranges on both engines and verify the full result at five checkpoints.
- **Check performance history.** Compare a held-out duration to the median and variability of recent compatible runs.
- **Select affected cases.** Follow changed models, source definitions and macros through a dbt manifest. Find incremental targets with missing test cases.

[Explore 0.7.0](docs/release.html) · [Streaming, trends and impact](docs/streaming.md) · [Previous verification](docs/validation-0.7.0.md)

Try the recorded timing check offline with a fresh database. Use a new path for each output.

```sh
batchrift history timing.sqlite --add evidence/v7/matrix/territories-17.json evidence/v7/timings/territories-17-2.json evidence/v7/timings/territories-17-3.json
batchrift trend evidence/v7/timings/territories-17-4.json --history timing.sqlite
```

The paired example requires a local PostgreSQL installation matching the requested major. For all supported majors, run as an unprivileged POSIX user.

```sh
batchrift matrix examples/stream/small.json --pg-major 17 --stream --profile-run --out small.json
```

## Improvements in 0.6.0

- **Measure late arrivals.** Generate a lookback proposal from an explicit timestamp column and replay it on the same inputs.
- **Review portability.** Scan the target and its local references. Try a generated SQL variant in the temporary PostgreSQL project while DuckDB runs the original.
- **Share work.** Group schedules by common prefixes and clone selected intermediate databases within each independent repeat on both adapters.
- **Apply merge rules.** Check paired execution, approved variants, coverage and timing budgets. Generate a PR summary with a separate optional comment job.
- **Compare projects.** Explore measured wall times, calls saved and adapter results across projects in a local HTML snapshot.

[Open the performance dashboard](docs/portfolio.html) · [Operations guide](docs/operations.md) · [0.6.0 verification](docs/validation-0.6.0.md)

Try the review and policy commands with bundled inputs after installation. These commands work without a running PostgreSQL server.

```sh
batchrift compat ratios --project examples/division --promote-division --out port.json
batchrift gate evidence/v6/matrix/control.json --policy examples/policy/strict.json --comment decision.md
batchrift history runs.sqlite --add evidence/v6/matrix/late-probe.json evidence/v6/matrix/late-measured.json --project-label Payments --portfolio --out review.html
```

## Matrix checks introduced in 0.5.0

- **Compare engines.** Replay the same case in DuckDB and a disposable local PostgreSQL cluster. See differences in column types, row counts and row content independently of batch sensitivity.
- **Run scenarios concurrently.** Choose a ceiling of one to four independent workers. Consecutive steps in one scenario stay ordered.
- **Test a SQL change.** Generate a narrow candidate from a failing check. Replay it in a private project copy and keep the original checkout intact.
- **Measure a larger workload.** Reproduce a ten-million-event DuckDB workload with an independently checked aggregate and sampled process memory.
- **Keep local history.** Append compact results to SQLite and compare runs in a standalone offline dashboard.

[Matrix and history guide](docs/matrix.md) · [Open the history snapshot](docs/history.html) · [Test results](docs/validation.md)

The commands below need only the standard installation. The first exits 1 because the bundled model drops transfers. The candidate should pass. Use fresh output paths.

```sh
batchrift matrix examples/ledger/broken.json --engine duckdb --jobs 2 --history runs.sqlite
batchrift suggest evidence/ledger-broken.json --project examples/ledger --out proposal.json
batchrift matrix examples/ledger/broken.json --engine duckdb --jobs 2 --proposal proposal.json --history runs.sqlite
batchrift history runs.sqlite --out history.html
```

For both engines, install the PostgreSQL extra with `python -m pip install ".[postgres]"` and put PostgreSQL 16, 17 or 18 server binaries on PATH. Use a non-root POSIX account. See the [two-engine example](docs/matrix.md) for a deliberate cross-engine difference.

## Graph checks introduced in 0.4.0

- **Trace the model graph.** Add `--dag` to check all selected SQL tables, views and incremental models at common checkpoints.
- **Locate the first observed difference.** Compare the earliest divergent ancestors with the final model. The graph can fail even when the final output agrees.
- **Keep a regression test.** Generate a portable Python test that requires the same case and a stable result after your fix.
- **Exercise larger cases.** Load text batches in bulk and run the Linux scale harness with measured process memory and verified output counts.
- **Inspect results offline.** Open [the graph explorer](docs/explorer.html) or build one from your own reports.

[Graph and regression guide](docs/graph.md) · [Scale tests](docs/scale.md) · [Verification report](docs/validation.md)

### See a hidden difference

Run this example after installation. The first command intentionally exits 1. Both input records have timestamp 7. The incremental filter drops the second event while the final maximum timestamp remains 7. The graph identifies the missing event in accepted. Use fresh output paths.

```sh
batchrift check examples/branch/masked.json --dag --out hidden.json
batchrift report hidden.json --out hidden.html
batchrift generate hidden.json --out test_hidden.py
```

## SQL analysis and automation

- **Compare compiled SQL.** See which query clauses and filters change when dbt switches to incremental execution. Compare two compiled queries offline with `batchrift sql-diff before.sql after.sql`.
- **Explain a failure.** Inspect the earliest differing neighbor, directional counts and a suggested check. SQL patterns are hypotheses. They never change a verdict.
- **Reduce repeated work.** Add `--reuse-prefixes` to copy identical DuckDB histories within each repeat. Leave this off for projects with external state.
- **Check pull requests.** Use `--github` or the bundled composite action for a workflow summary, annotation and nonzero exit on differences or incomplete checks.

[SQL analysis](docs/analysis.md) · [Prefix reuse](docs/performance.md) · [GitHub Actions](docs/github.md)

## Planning, reduction and packages

- **Plan first.** With a two-plan budget and 64 ordered payments, the midpoint check passed. Watching creation time selected the boundary after step 37 and exposed one missing payment. Both checks used ten dbt invocations each. This synthetic example ran against an external project's original SQL.
- **Reduce a failure.** Keep the exact rows that differ in each direction and the same agreement with a clean reference. Export a smaller JSON case for an independent replay. Atomic inputs are preserved unless row removal is explicitly enabled.
- **Use reviewed dbt packages.** Stage project-local dependencies and installed registry packages from a lock file. Inspect their content digests and optionally pin the entire dependency set. Checks never invoke dbt deps.

## Install from the release

Use a clean Python 3.12 environment. From the extracted repository root, run the following commands in a POSIX shell.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip install .
.venv/bin/batchrift --version
.venv/bin/batchrift validate examples/ledger/broken.json
.venv/bin/batchrift check examples/ledger/broken.json --out broken-report.json
.venv/bin/batchrift check examples/ledger/fixed.json --out fixed-report.json
```

On Windows in PowerShell, use the following commands.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install .
.\.venv\Scripts\batchrift.exe check examples/ledger/broken.json
.\.venv\Scripts\batchrift.exe check examples/ledger/fixed.json
```

Use a fresh output path on each run. The first check deliberately exits 1. The fixed check should exit 0. To install the prebuilt package instead of building from source, replace the dot in the installation command with the path to the included wheel. Package installation may require internet access. There is no public registry release.

## Choose and reduce a split

With the installed CLI on PATH, try the packaged example. The plan command stages the project and prints JSON without executing dbt. The two checks below intentionally return 1. The first writes a case containing synthetic rows. The last runs that case independently.

```sh
batchrift plan examples/ledger/broken.json --budget 2
batchrift check examples/ledger/broken.json --budget 2 --shrink reduced.json --max-probes 4
batchrift check reduced.json --project examples/ledger
```

Use **--shrink** only with data you can export. It writes input values and variables, including expanded CSV rows. A verified output can be the original size when no safe reduction is found. Job logs and ordinary check reports omit the raw fixture. For the new selection, reduction and package contracts, see [Planning and reduction](docs/planning.md) and [Dependencies](docs/packages.md).

## Check a model

```sh
batchrift validate cases/orders.json --project analytics
batchrift check cases/orders.json --project analytics --out report.json --timeout 600
```

The installed CLI must be on PATH for these examples. A case describes one target model and the typed contents of its source tables at each step. Supply CSV files or inline rows. The CLI stages local dbt resources in a private temporary directory, generates its own DuckDB profile, includes model ancestors and runs one dbt invocation at a time. Existing profile files are excluded.

Use only reviewed, trusted projects and disposable inputs. dbt macros, hooks and SQL execute with local process privileges. Read [Security](SECURITY.md) before loading a project.

| Exit | Verdict | Meaning |
|---|---|---|
| 0 | stable | All observed checkpoints matched refreshes and tested schedules agreed. |
| 1 | sensitive | A common checkpoint differs across neighboring schedules or a final state differs from the unsplit plan. |
| 1 | mismatch | A checkpoint differs from its refresh without an observed schedule difference. |
| 2 | inconclusive | Invalid input, unsupported behavior, repeatability failure, timeout or execution error. |

Use `--json` for machine-readable stdout. Check both the exit status and the verdict. The separate `validate` command only checks the input structure and staging rules. A stable result does not prove business correctness or coverage of inputs outside the case.

## Scope

- One named, unversioned SQL incremental target per case and optional observation of its selected model graph, with local model dependencies, project macros, source references, aliases, custom schemas and JSON variables.
- Local dbt Core 1.10.22, dbt-duckdb 1.10.1 and DuckDB 1.4.4. Tested strategies include append, delete+insert and merge.
- Exact schema and multiset comparison under DuckDB semantics. Optional composite keys add missing, extra and changed key counts and per-column change counts.
- Two independent executions of every schedule and reference. Temporary data is removed on ordinary exit. Reports omit row values by default.
- Local regression cases bounded by available memory and disk. No remote warehouses, orchestration, automatic dependency downloads, Python models, dbt microbatch strategy, production credential handling or automatic bug repair.

The [lab](lab/README.md) preserves the original four-rule experiment. Its static viewer displays the original fixture only. The new CLI accepts independent projects. The package metadata declares Python 3.11 through 3.13. Local execution was verified on Python 3.12 and Linux.

## Development

```sh
python -m pip install -r requirements.txt
python -m pip install -e .
python -m unittest discover -s tests -v
python validation/check_evidence.py
python validation/check_release6.py
python validation/check_planner.py
python validation/replay.py ledger-broken
python validation/replay.py ledger-fixed
```

Each replay normalizes the release version and checks the remaining JSON report and expected exit code against the recorded baseline. See [Contributing](CONTRIBUTING.md) for release checks.

## License

Apache-2.0. The browser lab embeds two font families under their included SIL Open Font Licenses. External dbt projects are referenced by revision and are not redistributed.
