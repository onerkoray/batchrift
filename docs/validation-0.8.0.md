# BatchRift 0.8.0 verification report

**30 December 2026 · Local Linux x86-64 · Python 3.12.16**

BatchRift found the first missing row at step two in both the subscription and energy cases. A controlled DuckDB replay changed one time window in each disposable project. Both cases then matched their full-refresh references. The unmodified DuckDB projects and the PostgreSQL comparison variants had already agreed on every paired checkpoint, including those that lost data.

## Results and scope

- **217 tests passed** from the installed distribution and the separate lab directory. The main suite contained 211 tests, including 38 new ones. The lab contained six.
- **Four external dbt projects** were executed on DuckDB 1.4.4 with PostgreSQL 16.16, 17.12 and 18.7. All 12 mixed-file matrices reproduced the archived comparison outcomes. Six were stable and six were sensitive to batch boundaries.
- **100 million file rows** were materialized in a separate DuckDB scale test. A second DuckDB experiment exercised 120 abrupt writer exits and recoveries. These are single-host, generated workloads.
- **506 dbt calls** are accounted for in the release evidence below. The interactive report includes the 12 project matrices, three additional timing runs and three ledger controls. Separate experiments are reported independently.

| Evidence group | Executed matrices | dbt calls |
|---|---:|---:|
| Four projects across three major versions | 12 | 300 |
| Additional territory timings | 3 | 60 |
| Controlled ledger revisions | 3 | 30 |
| Selective CI executions | 3 | 42 |
| Two window experiments, before and after | 4 | 64 |
| DuckDB scale run | 1 | 10 |
| **Total** | **26** | **506** |

Preliminary development runs, repeated measurements replaced after fixes, workflow smoke checks, unit tests and the recovery harness are outside this count. The runtime used dbt Core 1.10.22, dbt-duckdb 1.10.1, dbt-postgres 1.10.0 and psycopg2-binary 2.9.13.

## External results

Times in seconds are individual observations. Each project ran against the listed PostgreSQL build and DuckDB. The final two columns describe each paired execution. Other work ran concurrently, so the durations cannot establish relative database speed.

| Project | PG 16.16 | PG 17.12 | PG 18.7 | Paired checks | Verdict |
|---|---:|---:|---:|---:|---|
| Subscriptions | 101.435 | 66.107 | 90.149 | 11 | Sensitive |
| Industrial operations | 56.672 | 38.979 | 74.916 | 5 | Stable |
| Territories | 90.840 | 82.899 | 41.467 | 5 | Stable |
| Energy platform | 43.407 | 47.673 | 56.658 | 5 | Sensitive |

**78 of 78 paired checks matched.** The comparison used complete target row bags and column families. Each schedule and reference had two independent repeats. The mixed-input converter re-encoded the original small fixtures into CSV and typed Parquet. The case digest therefore changed. The evidence checker compares the original schedules, per-engine findings, target counts, directional differences, package records, project digests and exact runtime versions with the 0.7.0 matrices.

Subscriptions used original SQL on both adapters with synthetic arrivals. Energy used a reduced synthetic late-hour case. Industrial operations used the project's snapshots. Territories used project demonstration data and dbt_utils 1.3.0. The last three used the previously reviewed PostgreSQL plans in evidence/v6/scans. The DuckDB leg used the original project. These tests cover selected dbt models and their inputs. No production warehouse or complete external project suite was exercised.

A separate value check imported 11,000 rows per format and engine on each of the three major-version pairings. The test compared each ordered row against the expected value. All twelve checks preserved nulls, empty strings, whitespace, embedded commas, quotes, line breaks, Unicode and leading zeros in text. These were direct adapter checks outside the dbt call count.

## Root-cause experiments

The diagnostic code compares compiled DuckDB query trees. It normalizes generated database qualifiers while preserving string literals. Without normalization, disposable database names had made equivalent statements appear different. The affected matrices were rerun after the correction.

For each failing model, a new pair of DuckDB runs kept file digests, schedules, builds, worker count and the compiled full-refresh query constant. Only the interval in the incremental branch was edited. The following counts describe failing refresh comparisons in a single engine.

| Model | Original window | Trial window | Before | After |
|---|---:|---:|---:|---:|
| fct_payments | 7 days | 8 days | 3 | 0 |
| fct_energy_hourly | 48 hours | 49 hours | 1 | 0 |

The observed differences support the bounded-lookback hypothesis for these exact arrivals. The trials reused the inputs that motivated the change. They do not establish a generally safe production window or a fix for arbitrarily late data. No upstream files were modified.

## Selective CI and history

The four selective runs used real project manifests from the same pinned checkouts. A changed staging path selected its local incremental descendants. Coverage was checked before execution.

| Project | Affected incremental models | Executed cases | Decision |
|---|---:|---:|---|
| Subscriptions | 1 | 1 | Block, late payment |
| Industrial operations | 1 | 1 | Pass |
| Energy platform | 1 | 1 | Block, late hour |
| Territories | 2 | 0 | Block, missing fact_sale case |

The territory registry deliberately contained only dim_territories. The tool refused to treat partial coverage as a passing run. The included sample workflow step ran locally using a freshly parsed dbt manifest. The Git change reader was tested with a temporary repository and a rename. The composite action, policy job, 3,906 planner configurations and five simulated PR-comment outcomes passed locally. Hosted GitHub Actions, remote publishing and Windows were not exercised.

Three executions of the bundled ledger held the case constant while enabling and disabling its last-row filter. The timeline recorded stable, sensitive and stable results, marking a regression and a recovery. This sequence is a controlled example. The four territory timings on PostgreSQL 18 were 41,467, 64,387, 57,809 and 36,201 ms. The first three produced a median of 57,809 ms and a median absolute deviation of 6,578 ms. The held-out run passed the calculated 77,543 ms limit. Contention makes this a demonstration of the decision rule.

## Scale and recovery

The generated fixture consisted of 50 million sequential BIGINT IDs in CSV followed by 50 million in Parquet. One DuckDB worker ran two full-refresh prefixes, an unsplit schedule and a two-step schedule, each twice. The retained target counts were 50M, 100M, 100M, 50M and 100M. These **400 million target row observations** include repeated rows. The independent repeats were verified separately. The final materialized row count was 100 million. The result was stable.

The measured matrix took 879.832 seconds with a sampled process-tree RSS peak of 1057.59 MiB over 3418 samples. Timing includes matrix launch through completion, excluding fixture generation. Sampling can double-count shared pages or miss short peaks. This narrow, ordered dataset does not estimate throughput or memory requirements for wide, unordered production tables. The 100-million-row experiment ran on DuckDB only.

In the separate recovery experiment, each writer committed a cycle marker and exited abruptly during an open transaction. The parent reopened the file, verified the committed markers, checked every ID against its physical position, verified total row count and sum, and checkpointed. **All 120 cycles passed in 368.871 seconds** excluding initial loading. The observed reopen, verification and checkpoint intervals ranged from 1,348 to 6,373 ms. This tests a local process interruption with a persistent filesystem. It does not establish power-loss tolerance, long-duration stability or PostgreSQL recovery.

## Source revisions

| Project | GitHub repository ID | Revision | dbt directory |
|---|---|---|---|
| Subscription analytics | [1440061664](https://api.github.com/repositories/1440061664) | 90753ad81fddc761a60c032d3435737ff43c4b48 | subscription_analytics |
| Industrial operations | [1461324646](https://api.github.com/repositories/1461324646) | 48f026c9951b31d604a8ba26fc87a97d7bd59690 | industrial_operations |
| Energy platform | [1468185128](https://api.github.com/repositories/1468185128) | 9fb3059f0df7feddca96129c31a69939c25c3562 | transform |
| Territory dimension | [1050436380](https://api.github.com/repositories/1050436380) | 20252440fff69ee8c1062411920794c82302349a | dbt_duckdb |

Use trusted checkouts at these revisions with original line endings. Install the locked dbt_utils 1.3.0 under the territory project's dbt_packages/dbt_utils. PostgreSQL binaries, third-party checkouts, full manifests, temporary tables and large generated inputs are excluded.

## Verification and replay

Start in the extracted ZIP root with Python 3.12. The package checker validates local file contents. Checksums alone cannot establish publisher identity.

```sh
python -m pip install -r requirements-postgres.txt dist/batchrift-0.8.0-py3-none-any.whl
python -m pip check
python validation/verify_release.py
python validation/check_release8.py
python -m unittest discover -s tests -v
(cd lab && python -m unittest discover -s tests -v)
python validation/check_planner.py
python validation/check_action.py
python validation/check_policy_job.py
```

Use a non-root POSIX environment for paired tests. The optional pinned runtime installer targets Linux x86-64. For a complete replay, place reviewed repository roots under checkouts using the four directory names below. Use separate local installations on PATH to avoid downloading test servers.

```sh
mkdir results
for major in 16 17 18
do
  runtime="$(python validation/pg_runtime.py "$major" "pg-$major")"
  export PATH="$runtime:$PATH"
  python validation/ingest_edges.py "$major"
  for kind in payments energy industrial territories
  do
    python validation/external_v8.py "$kind" "checkouts/$kind" "$major" "results/$kind-$major.json"
  done
done
python validation/probe8.py payments checkouts/payments results/payment-window.json
python validation/probe8.py energy checkouts/energy results/energy-window.json
python validation/ledger8.py results/ledger
python validation/parse_project.py checkouts/payments/subscription_analytics results/payments-manifest.json
python validation/ci8.py payments checkouts/payments results/payments-manifest.json results/selection.json
```

Repeat the territory run on major 18 three more times with distinct output names to collect a local timing series. For other selective cases use the corresponding dbt directory from the table when parsing, then pass the repository root and manifest to validation/ci8.py. The external wrappers validate expected verdicts, including intentional blocks.

See docs/operations-0.8.md for the scale and recovery commands and storage requirements. Evidence lives in evidence/v8. Offline Chromium exercised the timeline, filters, detail panel, timing limits, empty results, reset and horizontal overflow at 1,360, 390 and 320 CSS pixels. To repeat the optional browser checks, install Playwright and Chromium, then run python validation/check_regressions_browser.py.
