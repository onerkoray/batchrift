# BatchRift operations guide

Start from the [installation instructions](../README.md) and [paired runtime requirements](matrix.md). Use a dedicated environment for trusted project code. All examples use fresh output paths. The optional PostgreSQL runtime requires a local non-root POSIX account, loopback access and PostgreSQL server executables. A database URL is unnecessary.

## Derive a lookback from observed inputs

The payment example uses a seven-day lower bound. The second step contains a payment created twelve days before the first. An eight-day probe leaves it outside the window. The following example requires the payment project revision listed in the [verification report](validation-0.6.0.md).

```sh
project=checkouts/payments/subscription_analytics
casefile=validation/fixtures/payments-12.json
batchrift suggest evidence/v6/late.json --project "$project" --case "$casefile" \
  --derive-from raw.payments.created_at --out window.json
batchrift matrix "$casefile" --project "$project" --proposal window.json \
  --reuse-prefixes --out result.json
batchrift gate result.json --policy examples/policy/evaluate.json
```

Choose a source column that corresponds to the SQL watermark. Each atomic step contributes its earliest timestamp. The reference for that step is the latest timestamp from all earlier steps. The largest positive gap is rounded up to the SQL unit. A day represents 24 hours. Timestamps with time zones require explicit offsets. The algorithm excludes within-step disorder and requires a non-null date or timestamp column in append mode. Missing values, a changed case digest, unsupported units and non-widening results stop proposal generation.

The proposal carries the selected field, a short SQL excerpt, the case and project hashes and the original and candidate SQL hashes. Replay recomputes the edit from the case. A greater-than filter can still reject an arrival at the exact lower bound. Validate inclusivity, upstream transformations, calendar boundaries, future delays, duplicate handling and processing cost before changing a live model. The measured option uses the case's own planner settings. The older one-unit probe and cursor and ranking rules remain available.

## Inspect SQL portability

```sh
batchrift compat ratios --project examples/division --out findings.json
batchrift compat ratios --project examples/division --promote-division --out promoted.json
batchrift matrix examples/division/case.json --port-plan promoted.json --profile-run --out tested.json
batchrift gate tested.json --policy examples/policy/variant.json
```

Read the findings before opting into a generated variant. Each entry identifies a relative resource path, line, rule, proposed action and review guidance. An empty finding list does not establish portability. The JSON binds the proposed file hashes to the staged project. The adapter reconstructs and compares the plan before writing to its private PostgreSQL copy. DuckDB runs the original. A modified plan, changed project or empty edit set cannot run as a generated variant. The variant cannot be combined with a separate PostgreSQL checkout or another proposal.

| Rule | Candidate behavior | Review point |
|---|---|---|
| interval | Quote a simple unquoted integer interval | Check time zones and calendar units |
| try_cast | Validate a plain field with pg_input_is_valid before casting to date or explicit decimal | Tested on PostgreSQL 16, 17 and 18. Reject behavior can depend on the input type |
| round_scale | Round a numeric expression with an integer scale and return double precision | Review rounding, precision and the intended result type |
| contract_double | Rewrite plain double column types for selected models | Review the published contract |
| division | Optionally promote the numerator of a simple CASE ratio or decimal cast to double precision | Floating-point promotion can lose precision |
| qualify, unsupported_cast, dynamic_ref | Review manually | Resolve templating and unsupported syntax in a separate checkout |

Analysis follows literal one-argument local ref calls in the configured model roots. It masks common Jinja tags, comments, quoted values and dollar strings. It does not expand arbitrary macros, versions, adapter dispatch or runtime branches. It does not infer source column types. Matching is deliberately narrow. Review complex YAML, templating and schema contracts by hand. Use a reviewed second checkout with --postgres-project for unsupported dialect changes.

## Profile execution and share prefixes

```sh
batchrift matrix examples/division/even.json --profile-run --out first.json
batchrift matrix examples/division/even.json --profile-run --out second.json
batchrift gate second.json --policy examples/policy/performance.json --baseline first.json
```

The elapsed clock starts before reading the case and ends after worker teardown and comparison. It excludes history and final report writes. Results include actual calls, the independent budget, snapshots, cache hits and skipped calls by engine. Timing is opt-in with --profile-run and included automatically with --reuse-prefixes. Independent execution is the default.

With reuse enabled, the scheduler groups plans by first cut and places heavier bundles first on the least loaded worker. A branch exists when a complete ordered prefix has two or more different next endpoints. Only branch states are retained. The next matching task copies the longest available prefix for its own repeat. References never reuse incremental state. The DuckDB worker copies a closed database file. PostgreSQL creates a database from a private template. Each engine runs independently with at most four workers in total. Each cache expires with its worker.

Use reuse only with deterministic, self-contained state. Database names, time-dependent values, external files, sequences outside the database, remote services and nontransactional effects can invalidate reuse. First compare a representative case with the independent run. Cloning has storage and runtime costs. More saved dbt calls need not translate into a shorter run.

## Apply a merge policy

```sh
batchrift gate evidence/v6/matrix/control.json --policy examples/policy/strict.json \
  --out gate.json --comment summary.md
```

The CLI evaluates one completed matrix report. It checks checkpoint coverage, engine results, row counts, parity and execution accounting. It rejects inconsistent reports, unknown policy keys and missing required timing evidence. This validation does not authenticate the report or determine which project should be allowed to merge. Generate inputs inside a trusted CI job and protect policy changes.

| Option | Default | Meaning |
|---|---|---|
| require_pair | true | Require both engines |
| allow_candidate | false | Permit a stable SQL proposal in a review job |
| allow_variant | false | Permit a stable alternative PostgreSQL project |
| min_plans | 2 | Minimum tested schedules, from 2 through 32 |
| max_elapsed_ms | null | Optional positive time limit in milliseconds |
| max_regression_percent | null | Optional maximum percentage above a stable baseline |

Any sensitivity, refresh mismatch or cross-engine difference blocks the gate. Exit 0 means pass, 1 means block, and 2 indicates an incomplete or invalid evaluation. A baseline requires a regression threshold and vice versa. Compare identical case, schedule, model, worker, engine version, cache and proposal or variant settings. Project revisions may change for original SQL. Review machine load and repeat noisy timings before adopting thresholds. See [GitHub integration](github.md) for the sample workflow.

## Inspect several projects locally

```sh
batchrift history team.sqlite --project-label Payments --run-label Probe --add evidence/v6/matrix/late-probe.json
batchrift history team.sqlite --project-label Payments --run-label Measured --add evidence/v6/matrix/late-measured.json
batchrift history team.sqlite --project-label Industrial --add evidence/v6/matrix/industrial-promoted.json
batchrift history team.sqlite --portfolio --out projects.html
```

Labels apply to the rows imported in one command. Omit them to group by a project digest prefix. Use neutral labels suitable for sharing. Reimporting creates another record. The project filter, verdict selector and search narrow the table and summary counts. Select a run to compare measured durations from the same model, case digest and project label, including other verdicts. Changes to revision, hardware, parallelism and cache settings can affect these comparisons. A missing time is displayed as a dash. Static exports require a new file to reflect later imports. The original history view remains available without --portfolio.
