# BatchRift 0.7.0 verification report

**29 December 2026 · Linux x86-64 · Python 3.12.16**

All 78 comparisons between DuckDB and PostgreSQL agreed across the four external project cases. Two cases still dropped late data when the same ordered inputs were split differently. Only a comparison against the full refresh exposed those shared defects.

## Scope and accounting

- **179 tests passed.** The installed wheel passed all 173 main tests, including 32 new cases. The separate lab suite passed six. Repeat runs are excluded.
- **18 recorded matrices and 420 dbt calls.** The project grid accounts for 300 calls, the three scale runs for 60 and three additional timing runs for 60. The held-out timing check uses an existing record. Independent controls, CI checks and wheel replays are outside these totals.
- **Five real projects.** Four provided executable dbt targets. All five supplied locally parsed dependency graphs. The 106-model project was used for graph selection only.
- **Three local PostgreSQL releases.** The paired runtime used DuckDB 1.4.4, dbt Core 1.10.22, dbt-duckdb 1.10.1, dbt-postgres 1.10.0 and psycopg2-binary 2.9.13. Requesting major 18 against a major 16 installation returned inconclusive with exit 2.

## External matrix

Each cell below is one elapsed duration in seconds. The checks and calls columns are per PostgreSQL build. The verdict was the same on each engine across all three builds. Each task ran twice. Mixed-type snapshots used a fetch batch of three rows. Every project result matched its archived 0.6.0 eager comparison after excluding version, timing and stream metadata. Adapter and database versions were checked separately.

| Target | PG 16.16 | PG 17.12 | PG 18.7 | Checks | Calls | Batch verdict |
|---|---:|---:|---:|---:|---:|---|
| fct_payments | 150.259 | 123.814 | 67.434 | 11 | 40 | Sensitive |
| fct_energy_efficiency | 108.558 | 109.498 | 115.061 | 5 | 20 | Stable |
| dim_territories | 114.896 | 53.998 | 125.985 | 5 | 20 | Stable |
| fct_energy_hourly | 47.092 | 143.585 | 127.784 | 5 | 20 | Sensitive |

**Subscriptions.** Original SQL ran on both engines. A synthetic eight-day late arrival exceeded the lookback. Three checkpoints on each engine diverged from refresh. Four schedules used shared prefixes with four workers.

**Industrial operations.** The model consumed the project's own snapshots. The PostgreSQL copy used validated casts and explicit floating-point division. All five checks agreed with the unmodified DuckDB model. The installed wheel reproduced this result separately on PostgreSQL 18.

**Territories.** Project demonstration CSVs and dbt_utils 1.3.0 supplied inputs and macros. The PostgreSQL interval was quoted. Five checkpoints agreed.

**Energy platform.** A reduced synthetic case lost a late hour. Each engine differed from its own refresh once. The PostgreSQL copy used a quoted interval, numeric rounding and double precision contract changes.

The three PostgreSQL variants are described by reviewed plans in evidence/v6/scans. Original projects remain unchanged. These are individual model tests on disposable local databases. They do not cover complete project suites, production infrastructure or every possible schedule. A stable result is limited to the chosen data, SQL and schedules.

## Ten million rows on each engine

Two five-million-row ranges generated a materialized table of signed integer pairs. Each build ran an unsplit schedule, a split schedule, two prefix refreshes and independent repeats. The five paired counts were 5M, 10M, 10M, 5M and 10M. The comparator read sorted row files for exact equality. All 15 paired checks matched and both engines were stable. The resulting **120 million paired row observations** include repeated rows. The input ranges are generated controls, separate from the external cases.

| PostgreSQL | Final rows per engine | Paired observations | Wall seconds | Peak tree RSS, MiB | Samples |
|---|---:|---:|---:|---:|---:|
| 16.16 | 10,000,000 | 40,000,000 | 269.896 | 1,135.24 | 1,577 |
| 17.12 | 10,000,000 | 40,000,000 | 502.438 | 1,145.81 | 2,793 |
| 18.7 | 10,000,000 | 40,000,000 | 523.589 | 1,179.36 | 2,782 |

The harness sampled Linux process-tree RSS including the engines and dbt. Shared pages can be counted more than once. Short peaks can be missed. Other jobs overlapped and the load differed between runs. These observations cannot rank database versions.

A separate DuckDB experiment read 100,000 keyed rows containing text. Peak Python allocations measured with tracemalloc were **36.264 MiB eager** and **0.369 MiB streamed** with 1,024-row batches. Both processes read the same row count. Native buffers, filesystem cache, database memory and runtime outside the read are excluded. This experiment does not establish a process-wide savings percentage. Streaming needs scratch disk.

## Timing policy

The first territory run on PostgreSQL 17 and two additional runs measured 53,998, 115,449 and 135,766 ms. The median was 115,449 ms and the median absolute deviation was 20,317 ms. Three deviations exceeded the 20% margin and 250 ms floor, producing a limit of 176,400 ms.

| Input | Duration in ms | CLI decision | Exit |
|---|---:|---|---:|
| Fourth run, held out | 90,241 | Pass | 0 |
| Simulated duration, one millisecond over | 176,401 | Block | 1 |

The second row changes only the elapsed field in a temporary copy. It demonstrates enforcement. No actual slowdown was induced. These noisy samples demonstrate the calculation and are unsuitable as a production budget.

## Dependency selection

For each named model edit the selected local models were independently compared with the transitive closure of dbt's child map. The macro edit was checked separately using manifest dependency links. Test counts describe downstream resources discovered in the manifest.

| Project or edit | Models selected | Incremental | Downstream tests |
|---|---:|---:|---:|
| Subscriptions | 2 of 12 | 1 | 29 |
| Industrial operations | 2 of 7 | 1 | 12 |
| Energy platform | 4 of 6 | 1 | 15 |
| Territories | 3 of 9 | 2 | 0 |
| Danish democracy, bronze model | 7 of 106 | 1 | 36 |
| Danish democracy, extraction macro | 24 of 106 | 8 | 118 |

The coverage command matched the registered payment case and blocked the two uncovered territory targets against the same case directory. Comparing identical Danish manifests selected no models. An independent synthetic chain of 20,000 models selected 15,000 models, including 1,500 incremental targets, at a maximum distance of 14,999. This checks traversal depth only.

## Source revisions

| Project | GitHub repository ID | Revision | dbt directory |
|---|---|---|---|
| Subscription analytics | [1440061664](https://api.github.com/repositories/1440061664) | 90753ad81fddc761a60c032d3435737ff43c4b48 | subscription_analytics |
| Industrial operations | [1461324646](https://api.github.com/repositories/1461324646) | 48f026c9951b31d604a8ba26fc87a97d7bd59690 | industrial_operations |
| Energy platform | [1468185128](https://api.github.com/repositories/1468185128) | 9fb3059f0df7feddca96129c31a69939c25c3562 | transform |
| Territory dimension | [1050436380](https://api.github.com/repositories/1050436380) | 20252440fff69ee8c1062411920794c82302349a | dbt_duckdb |
| Danish democracy | [1185587104](https://api.github.com/repositories/1185587104) | 331adac42544b7c9137ddbd3ab439a1ed8e4b8cc | dbt |

Use reviewed checkouts at the recorded revisions with original line endings. Install dbt_utils 1.3.0 under the territory project's dbt_packages/dbt_utils directory and keep its lock file. Use dbt_utils 1.4.1 for the Danish parse. External repositories, raw manifests, full datasets, credentials and PostgreSQL runtimes are excluded from the release.

## Reproduction

Use a fresh Python 3.12 environment in the extracted ZIP root. The archived report checker verifies consistency and reruns the timing decisions offline. Live paired checks require a non-root POSIX account with matching PostgreSQL binaries on PATH. See docs/streaming.md for runtime preparation, coverage selection and temporary storage.

```sh
python -m pip install -r requirements-postgres.txt dist/batchrift-0.7.0-py3-none-any.whl
python -m pip check
python validation/verify_release.py
python validation/check_release7.py
python -m unittest discover -s tests -v
(cd lab && python -m unittest discover -s tests -v)
python validation/check_planner.py
python validation/check_action.py
python validation/check_policy_job.py
python validation/trend_probe.py
python validation/memory_probe.py
```

For each major, use its corresponding binaries and an unused output directory. The optional runtime helper accepts a pinned offline archive. Use a private disk-backed scratch volume with sufficient space for the scale run. The example expects local repository roots under checkouts.

```sh
mkdir -m 700 scratch results
export TMPDIR="$PWD/scratch"
for major in 16 17 18
do
  runtime="$(python validation/pg_runtime.py "$major" "local-pg-$major")"
  export PATH="$runtime:$PATH"
  for project in payments industrial territories energy
  do
    python validation/external_v7.py "$project" "checkouts/$project" "$major" "results/$project-$major.json"
  done
  python validation/stream_volume.py "results/pg$major.json" --pg-major "$major"
done
```

Generate private manifests on a local DuckDB profile. The final command verifies selections against dbt and generates an independent deep graph.

```sh
mkdir -m 700 manifests
python validation/parse_project.py checkouts/payments/subscription_analytics manifests/payments.json
python validation/parse_project.py checkouts/industrial/industrial_operations manifests/industrial.json
python validation/parse_project.py checkouts/energy/transform manifests/energy.json
python validation/parse_project.py checkouts/territories/dbt_duckdb manifests/territories.json
python validation/parse_project.py checkouts/danish/dbt manifests/danish.json --utils checkouts/dbt-utils-1.4.1
python validation/impact_checks.py manifests selections
```

## Additional verification

The planner passed 3,906 configurations. Local runs exercised the composite action, workflow gate, intentional cross-engine integer division difference and stable control. Five simulated PR comment scenarios ran without posting. Offline Chromium checked the new dashboard at widths of 1,360, 390 and 320 CSS pixels and the three older viewers at 1,360 and 390. Hosted CI and Windows execution were not tested here.

The current records and text logs are in evidence/v7. Historical records are retained separately. The checksum list verifies local file contents. It cannot establish publisher identity.
