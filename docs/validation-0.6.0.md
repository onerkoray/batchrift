# BatchRift 0.6.0 verification report

**29 December 2026 · Local Linux x86-64 · Python 3.12.16**

A twelve-day late payment still disappeared after the original seven-day window was increased by one day. The new input-based proposal selected twelve days. On the same four schedules, both DuckDB and PostgreSQL then matched their clean references at every tested checkpoint. The suggested value covers these observed timestamps. It cannot establish an acceptable production lateness guarantee.

## Results at a glance

- **147 tests passed** across 114 existing main tests, 27 new tests and 6 lab tests. New tests ran separately from the existing suite. The 27 were also rerun from the installed wheel and counted once.
- **Four external dbt projects and one bundled control project** were exercised. The twelve timed matrix reports include 324 dbt calls after reuse, compared with 336 independently scheduled calls. The original DuckDB diagnosis used another 20 calls. Installed-wheel replays and CI checks are outside these totals.
- **76 of 84 paired comparisons matched.** Five schema differences came from industrial operations and three value differences came from deliberate integer division. The set contains repeat cases and deliberate counterexamples. This fraction cannot estimate general correctness.
- **Six stable, four sensitive and two different results** are represented in the dashboard. Stable variants still require review. An equal paired result can hide a shared incremental defect.
- **Nine policy checks** reproduced the expected pass or block decisions. The actual read-only workflow step ran locally. Five comment scenarios ran with a simulated API. No comment was posted.

## Measurements

The runtime used dbt Core 1.10.22, dbt-duckdb 1.10.1, DuckDB 1.4.4, dbt-postgres 1.10.0, psycopg2-binary 2.9.13 and a disposable PostgreSQL 16.2 server. All rows below are paired matrix executions. Each schedule and reference ran twice. Timings include project staging, cluster setup, actual dbt work, comparison and cleanup. They are individual observations from a shared test environment. Other checks overlapped some runs.

| Evidence stem | Schedules | Workers | dbt calls | Saved | Seconds | Result |
|---|---:|---:|---:|---:|---:|---|
| payment-independent | 4 | 4 | 44 | 0 | 38.855 | Sensitive |
| payment-cache | 4 | 4 | 40 | 4 | 36.734 | Sensitive |
| late-probe | 4 | 2 | 40 | 4 | 75.717 | Sensitive |
| late-measured | 4 | 2 | 40 | 4 | 87.731 | Stable |
| industrial | 2 | 2 | 20 | 0 | 38.530 | Different |
| industrial-promoted | 2 | 2 | 20 | 0 | 38.259 | Stable |
| energy | 2 | 2 | 20 | 0 | 41.678 | Sensitive |
| territories | 2 | 2 | 20 | 0 | 46.272 | Stable |
| division | 2 | 2 | 20 | 0 | 27.631 | Different |
| division-promoted | 2 | 2 | 20 | 0 | 41.768 | Stable |
| control | 2 | 2 | 20 | 0 | 32.425 | Stable |
| repeat | 2 | 2 | 20 | 0 | 25.439 | Stable |

For the eight-day payment case the independent and cached reports matched exactly after removing timing, cache counts and call totals. Prefix reuse saved 4 of 44 invocations, or 9.1%. The 2.121-second observed difference is insufficient to predict a speedup on another machine. The other two cached runs used the twelve-day case and different proposed SQL. Their execution times cannot isolate the cost of caching.

## External projects

The project revisions below identify the local checkouts used to stage model code. Repository owners and developer paths are omitted from artifacts. Obtain trusted checkouts separately, preserving original bytes and line endings.

| Project | GitHub repository ID | Revision | dbt directory |
|---|---|---|---|
| Subscription analytics | [1440061664](https://api.github.com/repositories/1440061664) | 90753ad81fddc761a60c032d3435737ff43c4b48 | subscription_analytics |
| Industrial operations | [1461324646](https://api.github.com/repositories/1461324646) | 48f026c9951b31d604a8ba26fc87a97d7bd59690 | industrial_operations |
| Energy platform | [1468185128](https://api.github.com/repositories/1468185128) | 9fb3059f0df7feddca96129c31a69939c25c3562 | transform |
| Territory dimension | [1050436380](https://api.github.com/repositories/1050436380) | 20252440fff69ee8c1062411920794c82302349a | dbt_duckdb |

**Subscription analytics.** The original code ran on both engines. The eight-day and twelve-day arrivals are synthetic. For the twelve-day input the original DuckDB graph check identified fct_payments as the first divergent model. Two of four schedules differed from refresh. The one-unit probe had three differing checkpoints per engine. The measured window removed all three on each engine. The two candidates were tested on the same input that motivated the diagnosis. They were applied only to disposable copies.

**Industrial operations.** Original project snapshots supplied the inputs. Five TRY_CAST expressions were adjusted on PostgreSQL. Both engines agreed with their own references but the seventh column kwh_per_ton differed in type at all five paired checks. Explicitly promoting the numerator to double precision on PostgreSQL resolved all five on this data. The option is disabled by default because of possible precision loss.

**Energy platform.** The PostgreSQL copy used a quoted interval, explicit numeric rounding and ten double precision contract edits. Both engines lost a late hour in the reduced synthetic case. SQL portability alone could not repair the model's 48-hour admission policy.

**Territories.** Both copies used the locked dbt_utils 1.3.0 package and project demonstration CSV inputs. Quoting one interval on the PostgreSQL side produced equal results in all five comparisons. Install the [reviewed macro package](https://github.com/dbt-labs/dbt-utils/tree/e164c645238ca98f21b2ecc558912b94b3d75a9f) under dbt_duckdb/dbt_packages/dbt_utils and preserve the original lock file.

Three projects used generated PostgreSQL variants. The original PostgreSQL incompatibilities were established during 0.5.0 and remain archived under evidence/v5. This release exercised automatic generation and replay of the variants. Only the selected target is compared by matrix. No production warehouse, ingestion service or full external project test suite was exercised.

## Policy and interface checks

The strict policy rejected a stable candidate and accepted the original exact-division control. The candidate review policy rejected the eight-day probe and accepted the measured twelve-day result. The variant policy blocked the type difference and accepted explicit promotion. A 20% elapsed-time threshold was tested in both directions with the same two control records. Reversing those records intentionally triggered the threshold. It does not demonstrate a release regression.

Local tests exercised the composite action, a 3,906-configuration planner sweep and the sample paired policy job. The PR simulation covered creating a comment, updating an existing bot comment, a blocking result, an outdated revision and malformed output. The optional publisher is disabled until configured. Hosted GitHub jobs, remote writes, merge restrictions and Windows execution have not been tested here.

Offline Chromium checked the performance view and both older viewers at 1,360 and 390 CSS pixels. The new dashboard groups twelve timed entries into five projects. Search, project selection, result filtering, timeline selection, reset, table selection, empty results and document width were checked. Times in the portfolio are durations. Record order reflects import order.

## Reproduction

Use a fresh environment and the extracted ZIP root. For paired execution, run as a non-root POSIX user with PostgreSQL 16 executables on PATH. External servers and secrets are unnecessary. Keep the source trees trusted. The wheel does not contain PostgreSQL server binaries.

```sh
python -m pip install -r requirements-postgres.txt dist/batchrift-0.6.0-py3-none-any.whl
python -m pip check
python validation/verify_release.py
python validation/check_release6.py
python validation/check_comments.py
python -m unittest discover -s tests -v
(cd lab && python -m unittest discover -s tests -v)
python validation/check_policy_job.py
python validation/policy_examples.py local-decisions
python validation/portfolio.py local-portfolio.html
```

The following commands regenerate the recorded scenarios. Use the corresponding repository roots as checkout paths. The replay wrapper compares JSON and expected CLI status, excluding elapsed time and explicitly announced PostgreSQL build-number differences.

```sh
for name in control repeat division division-promoted
do
  python validation/replay_v6.py "$name"
done
for name in payment-independent payment-cache late-probe late-measured
do
  python validation/replay_v6.py "$name" --checkout checkouts/payments
done
python validation/replay_v6.py industrial --checkout checkouts/industrial
python validation/replay_v6.py industrial-promoted --checkout checkouts/industrial
python validation/replay_v6.py energy --checkout checkouts/energy
python validation/replay_v6.py territories --checkout checkouts/territories
```

The installed wheel reproduced industrial-promoted and payment-cache. The previous division control also reproduced its archived outcome. New artifacts are under evidence/v6. Earlier results, including the ten-million-event benchmark, are retained as historical records and excluded from current counts. See docs/operations.md for limitations. SHA256SUMS validates listed file contents and does not establish publisher identity.
