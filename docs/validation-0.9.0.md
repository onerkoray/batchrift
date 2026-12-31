# BatchRift 0.9.0 verification report

**30 December 2026 · Linux x86-64 · Python 3.12.16**

A payment and an hourly record disappeared when arrivals were split into batches. DuckDB and PostgreSQL agreed on the incomplete results. Comparing each incremental result with its own clean rebuild exposed both failures. Wider lookback intervals handled two later test periods. Delays beyond the new intervals still caused data loss, and both SQL exports were blocked on those inputs.

## Release scope

| Check | Result |
|---|---|
| Automated suites | 255 installed-package tests and 6 lab tests passed, including 44 new cases |
| Four external projects | 12 source matrices and 12 installed-wheel matrices with identical results apart from timing |
| PostgreSQL capacity | 100 million generated rows verified after append and again after full refresh on each of three majors |
| Recovery | Five separate local runs of at least 600 seconds each, including three with immediate server shutdown |
| SQL proposals | Two proposals passed their later cases and export replays. Two out-of-window controls blocked |
| Local workflow | Equivalent pull request passed. The merge group with missing rows was blocked |
| Site | 16 interactive ledger states per viewport, three server versions and six guide topics |

The primary measurements used dbt Core 1.10.22, dbt-duckdb 1.10.1, DuckDB 1.4.4, dbt-postgres 1.10.0 and psycopg2-binary 2.9.13. Results describe one Linux host. These tests do not establish production readiness, hosted workflow status, a 24-hour endurance result or multi-host availability.

## External project replay

The cells below show elapsed seconds for the source run followed by the installed wheel. Each pair used a separate execution. The checkpoint count is per matrix. Multiple jobs shared resources, so these measurements cannot rank engines or establish release performance.

| Project | PG 16.16 | PG 17.12 | PG 18.7 | Paired checks | Batch verdict |
|---|---:|---:|---:|---:|---|
| Subscriptions | 65.401 / 86.415 | 69.001 / 89.734 | 59.437 / 86.437 | 11 | Sensitive |
| Industrial operations | 39.958 / 59.502 | 44.587 / 53.019 | 60.496 / 58.715 | 5 | Stable |
| Territories | 51.771 / 70.692 | 32.182 / 70.653 | 48.721 / 73.188 | 5 | Stable |
| Energy platform | 52.294 / 47.768 | 37.833 / 50.894 | 39.887 / 48.932 | 5 | Sensitive |

Each execution series matched 78 of 78 paired checks, for 156 matches across two series. The 24 matrices split evenly between stable and boundary-sensitive outcomes. Every non-timing result field matched the 0.8.0 mixed-input baseline after accounting for the release version. The external harness uses CSV and typed Parquet feeds and checks complete row bags, including duplicate counts. The report counts checkpoints once per matrix. Repeats and prefix reuse are reflected separately in the dbt invocation count.

Subscriptions used the original SQL on both engines with synthetic arrivals. The energy case used a reduced synthetic late-hour sequence. Industrial operations used project snapshots. Territories used demonstration data and dbt_utils 1.3.0. The last three used the original DuckDB project with reviewed PostgreSQL transformations. The checks cover selected models and local fixtures. They provide no estimate of how often a production warehouse would encounter these failures.

| Project | GitHub repository ID | Revision | dbt directory |
|---|---|---|---|
| Subscription analytics | [1440061664](https://api.github.com/repositories/1440061664) | 90753ad81fddc761a60c032d3435737ff43c4b48 | subscription_analytics |
| Industrial operations | [1461324646](https://api.github.com/repositories/1461324646) | 48f026c9951b31d604a8ba26fc87a97d7bd59690 | industrial_operations |
| Energy platform | [1468185128](https://api.github.com/repositories/1468185128) | 9fb3059f0df7feddca96129c31a69939c25c3562 | transform |
| Territory dimension | [1050436380](https://api.github.com/repositories/1050436380) | 20252440fff69ee8c1062411920794c82302349a | dbt_duckdb |

The repository identifiers and revisions describe the local source snapshots. To repeat the checks, obtain the reviewed trees at the stated revisions with their original line endings and install the locked dbt_utils version in the territory project's dbt_packages directory. Third-party trees, PostgreSQL binaries and raw project data are excluded from the release.

## Independent SQL checks

| Model | Original interval | Training delay and proposed interval | Later holdout | Beyond the proposal |
|---|---:|---:|---:|---:|
| fct_payments | 7 days | 10 days | 9 days, pass | 11 days, block |
| fct_energy_hourly | 48 hours | 52 hours | 51 hours, pass | 53 hours, block |

These DuckDB tests ran selected external model code with synthetic arrivals. A candidate was derived from the training case and held constant for each pair of replays. The later test periods were shifted by 45 and 90 days. The generator also varied payment IDs and amounts or energy values. The selected timestamps were disjoint. The original model failed on every holdout, so each later period exercised the defect. All before-and-after full-refresh references remained equal.

Each positive proposal was exported and then applied through a separate matrix command to its bound training case. The result reproduced the staged candidate except for timing. Both longer-delay controls reported candidate_failed_1 and created no proposal. No original SQL file was edited. These are controlled examples from the same generator. Further business review is required to choose a production lookback and evaluate recomputation cost.

## PostgreSQL capacity

The initial column covers 50 million rows. Append brought the table to 100 million. The table was then dropped and rebuilt to 100 million. All durations are seconds. The verification column sums all three complete row checks. Total includes orchestration overhead.

| PostgreSQL | Initial | Append | Full refresh | Verification | Total | Invalid positions |
|---|---:|---:|---:|---:|---:|---:|
| 16.16 | 86.415 | 100.034 | 95.600 | 208.533 | 491.080 | 0 |
| 17.12 | 53.331 | 80.935 | 165.407 | 203.896 | 505.703 | 0 |
| 18.7 | 35.706 | 130.584 | 120.999 | 242.647 | 530.252 | 0 |

For every stage an independent query ordered the rows and compared each ID to its ordinal and each amount to the expected modular expression. It also checked total cardinality and ID sum. Each 100-million-row table summed to 5,000,000,050,000,000. The nine checks inspected 750 million row positions across repeated states. The largest single table held 100 million rows.

The generated model and transient servers used fsync off for the capacity experiment. The test confirms the split and full dbt paths on a controlled PostgreSQL workload. It does not measure crash durability or a 100-million-row paired comparison of an external project.

## Recovery journals

| Engine | Injection | Seconds | Cycles | Recovered cycles | Verified rows at end | Worst gap (s) | Slowest restart (s) |
|---|---|---:|---:|---:|---:|---:|---:|
| DuckDB 1.4.4 | Writer only | 600.600 | 249 | 49 | 254,976 | 4.109 | N/A |
| PG 18.7 | Writer only | 600.974 | 267 | 53 | 273,408 | 3.955 | N/A |
| PG 16.16 | Writer + server | 601.889 | 254 | 50 | 260,096 | 5.203 | 1.316 |
| PG 17.12 | Writer + server | 600.418 | 251 | 50 | 257,024 | 5.214 | 1.101 |
| PG 18.7 | Writer + server | 602.256 | 250 | 50 | 256,000 | 5.781 | 2.589 |

The two client-only tests verified 102 abrupt writer exits. The three server tests verified 150 additional writer exits, each followed by an immediate shutdown of the local PostgreSQL instance during another open transaction. All PostgreSQL recovery tests had fsync enabled. Each writer committed 1,024 rows before the interrupted transaction. Reconnection and complete data checks found no missing commits, surviving negative markers or invalid amounts.

The restart clock runs from the shutdown request to the next authenticated connection. The gap between complete observations also includes the planned two-second delay and row verification. All gaps stayed within the 60-second allowance. Restart times describe this local test only. There was no hardware power loss, network partition, replication or failover between machines.

The verifier rejected both ten-minute client runs against a minimum of 86,400 seconds. It also rejected the client-only PostgreSQL run when server recovery was required. The separate two-engine long-run wrapper passed a seven-second packaging preflight. A 24-hour run remains outstanding. Independent runs cannot be added together to meet that target.

## Revision checks

| Local event | Base (s) | Head (s) | Outcome | Decision |
|---|---:|---:|---|---|
| pull_request | 37.187 | 20.916 | stable | pass |
| merge_group | 27.511 | 35.259 | sensitive | block |

The workflow shell step executed on two clean temporary Git revisions per event, using the base fixture on DuckDB and PostgreSQL 16. The pull request added an SQL comment. The merge group deliberately filtered out a row in the incremental branch. The paired engines still agreed. The merge group blocked on result sensitivity. A controlled timing test accepted 1,300 ms against a 1,000 ms baseline at 30% and blocked 1,301 ms. No hosted event, branch rule, repository write or deployment was exercised.

## Invocation accounting

| Group | Matrices | dbt invocations |
|---|---:|---:|
| External projects from source | 12 | 300 |
| External projects from installed wheel | 12 | 300 |
| Training and holdout pairs, positive and negative | 16 | 160 |
| Export replay | 2 | 20 |
| Base and candidate revision checks | 4 | 80 |
| Generated PostgreSQL stages | Separate | 9 |
| **Total** | **46** | **869** |

Counts cover the retained 0.9.0 experiments only. The automated suites, setup checks, duplicate development runs, previous release data, workflow smoke tests and recovery harness are excluded. The planner separately checked 3,906 combinations of seed, length and budget. The action and policy simulations ran locally. Offline Chromium checks covered widths of 320, 390, 970 and 1,440 pixels and compared every schedule against the archived dbt ledger results for both model variants.

## Inspect or reproduce

Use an extracted ZIP in a clean Python 3.12 environment. The archive contains the source, installable wheel, source distribution, site, tests, reports and a SHA256SUMS manifest. File hashes detect changed content. They do not authenticate the publisher.

```sh
python validation/verify_release.py
python -m pip install -r requirements-postgres.txt dist/batchrift-0.9.0-py3-none-any.whl
python -m pip check
python -m unittest discover -s tests -v
(cd lab && python -m unittest discover -s tests -v)
python validation/check_release9.py
```

For live checks, use an unprivileged POSIX account with the matching PostgreSQL server binaries on PATH. Set PAYMENTS_ROOT to the local checkout root. Select the appropriate major for each run.

```sh
python validation/external_v8.py payments "$PAYMENTS_ROOT" 18 payments.json
python validation/repair9.py payments "$PAYMENTS_ROOT" trial.json --replay-dir proposals
python validation/repair9.py payments "$PAYMENTS_ROOT" control.json --beyond
python validation/pg_scale9.py 18 capacity.json
python validation/long_run9.py preflight --smoke
```

Use industrial, energy or territories and the corresponding checkout for the other external matrices. The shared external_v8 harness preserves the mixed-input format from the previous release. Use energy for the second repair experiment. Run validation/review9.py with PostgreSQL 16 tools, Git and Bash. The optional browser harness requires Playwright and Chromium.

See docs/operations-0.9.md and docs/github.md inside the repository for the recovery commands, interpretation of exit codes and rollout limits. The evidence/v9 directory contains measurements, recovery journals and test logs. Open site/index.html for the offline demo.
