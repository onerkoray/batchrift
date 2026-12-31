# BatchRift 0.5.0 verification report

**29 December 2026 · Local Linux x86-64 · Python 3.12.16**

The same late payment disappeared on DuckDB and PostgreSQL when the input was split. Both engines agreed at all five checkpoints, including the incorrect one. Comparing with a clean refresh exposed the missing row. A proposed eight-day lookback recovered it on both engines. This observation applies to the supplied two-step case. The appropriate production window depends on the actual arrival contract.

## What was executed

The release includes ten completed matrix reports covering 230 dbt invocations, including repeats. Eight reports compare two engines and two exercise DuckDB alone. The paired reports cover 40 comparisons, of which 32 agreed. Five differed in a column type and three differed in row values. These counts include deliberate controls and repeated schedules. They do not measure a general success rate.

| Workload | SQL used on PostgreSQL | DuckDB and PostgreSQL results | Equal paired checks |
|---|---|---|---:|
| Payments, 1 worker | Original | Both sensitive, one missing payment | 5/5 |
| Payments, 2 workers | Original | Both sensitive, one missing payment | 5/5 |
| Payments, 4 workers | Original | Both sensitive, one missing payment | 5/5 |
| Payments, proposed window | Same candidate on both | Both stable | 5/5 |
| Energy, reduced case | Reviewed variant | Both sensitive, one missing hour | 5/5 |
| Industrial operations | Reviewed variant | Both stable locally, schema differs | 0/5 |
| Territories with dbt_utils | Reviewed variant | Both stable | 5/5 |
| Integer division control | Original bundled example | Both stable locally, different values | 2/5 |
| Energy, 49-hour case | DuckDB only | Candidate stable across four schedules | — |
| Transfer ledger | DuckDB only | Candidate stable across eight schedules | — |

Each two-engine record includes two clean reference prefixes, one unsplit result and two checkpoints from a split run. Each task executes twice against distinct databases. The three payment runs were identical after removing the worker count. The tests establish reproducibility under these settings. Worker speedup was not measured.

### External SQL and data provenance

Four external dbt projects were exercised with their original DuckDB code. Only the payment project ran unchanged on PostgreSQL. The other three original attempts were inconclusive on PostgreSQL. Their first observed errors are recorded in evidence/v5/native.json, separately from completed comparisons. The original SQL stayed on the DuckDB side. The PostgreSQL copies were created outside the checkouts by validation/ports.py. Each comparison records both staged project fingerprints.

| Project | Repository ID and revision | Input and scope |
|---|---|---|
| Subscription analytics | [1440061664](https://api.github.com/repositories/1440061664) · 90753ad81fddc761a60c032d3435737ff43c4b48 | Synthetic subscription and two payments, eight days apart in reverse arrival order |
| Energy | [1468185128](https://api.github.com/repositories/1468185128) · 9fb3059f0df7feddca96129c31a69939c25c3562 | Synthetic energy series with a late hour |
| Industrial operations | [1461324646](https://api.github.com/repositories/1461324646) · 48f026c9951b31d604a8ba26fc87a97d7bd59690 | Original demonstration snapshots, 12 then 16 output keys |
| Territories | [1050436380](https://api.github.com/repositories/1050436380) · 20252440fff69ee8c1062411920794c82302349a | Project CSV seeds, ten rows on the selected date, locked dbt_utils 1.3.0 |

- Energy required numeric rounding, a double precision contract and a quoted interval. The reduced case still lost a late hour under the original 48-hour policy. The separate 49-hour candidate used the larger three-step DuckDB fixture.
- Industrial staging used TRY_CAST. The variant validates input with pg_input_is_valid before casting. The seventh column kwh_per_ton was DOUBLE on DuckDB and DECIMAL on PostgreSQL. Matching row counts did not erase this difference. Row equality remains unassessed where schemas differ.
- Territories required a quoted one-day interval. Both copies used identical staged dbt_utils resources. All five paired checks agreed.
- The bundled division control kept matching column types. The second input divides five by two before conversion to decimal. Three comparisons each found one unmatched row on each side.

The tests execute selected dbt models and their ancestors on local inputs. Matrix comparisons observe only the target. They do not exercise upstream ingestion, project-wide test suites or production infrastructure.

### SQL proposals

Three proposals were generated from earlier failing check reports and replayed with 0.5.0. Payments widened the interval from seven to eight days. Energy widened 48 to 49 hours. The ledger removed an incremental last-row filter that discarded additive movements. All three passed their own tested cases. Only the payment proposal was replayed on both engines. The separate cursor substitution rule has unit coverage. No checkout was edited by the proposal command. A deliberately altered proposal returned exit 2 and produced no completed report.

## Ten million events

| DuckDB workload | Observed value |
|---|---:|
| Rows in the generated events table at the final prefix | 10,000,000 |
| Declared input ranges | 2 |
| Schedules | 2 |
| dbt invocations including reference runs and repeats | 10 |
| Elapsed time | 42.776 s |
| Peak sampled process-tree RSS | 801.30 MiB |
| Samples | 815 |
| Result | Stable |

DuckDB generated and materialized the rows from two ranges. The incremental table reduced them to one row. The SQL checks event count, maximum sequence, sum of IDs and cyclic movement total against closed forms. The harness includes process startup, model builds, references and comparison. It measures neither ten million CSV inserts nor a ten-million-row cross-engine diff. This is a single Linux observation. RSS sampling can miss short peaks and count shared pages more than once. See evidence/v5/volume.json and docs/scale.md.

## Release checks

- 114 main tests and 6 lab tests passed locally. The main suite includes 16 new matrix, proposal and history tests. These totals exclude separate replay, browser and evidence checks.
- A clean virtual environment used dbt Core 1.10.22, dbt-duckdb 1.10.1, DuckDB 1.4.4, dbt-postgres 1.10.0, psycopg2-binary 2.9.13 and PostgreSQL 16.2. The server binaries came from pgserver 0.1.4 for this test environment and are excluded from the release.
- Installed-wheel checks covered both engines, a single-engine PostgreSQL run and SQLite persistence. The original reduced payment check and the fixed ledger reproduced their archived graph reports with the release version updated. The external replay checks compare complete JSON reports and exit codes.
- The planner sweep covered 3,906 configurations. The local action exercised expected exits 0, 1, 2 and 2. Hosted GitHub Actions and Windows execution were not tested here.
- Offline Chromium exercised both dashboards at 1,360 and 390 CSS pixels. The history snapshot includes ten 0.5.0 matrix reports and fourteen archived 0.4.0 graph reports. Timestamps represent import time. The dashboard opens on the successful payment candidate and its matching two-worker baseline.
- New evidence lives under evidence/v5. Earlier evidence outside that directory remains available as compatibility data. See docs/validation-0.4.0.md for the earlier runs. Offline validation of those records is separate from fresh dbt execution.

## Reproduction

From the extracted release root, install the pinned adapter dependencies and included wheel. PostgreSQL checks require matching initdb and postgres executables on PATH, a non-root POSIX user and local loopback access. See docs/matrix.md for installation and command behavior.

```sh
python -m pip install -r requirements-postgres.txt dist/batchrift-0.5.0-py3-none-any.whl
python -m pip check
python validation/verify_release.py
python validation/check_matrix.py
python validation/check_graph.py
python validation/check_evidence.py
python -m unittest discover -s tests -v
(cd lab && python -m unittest discover -s tests -v)
python validation/replay_matrix.py division
python validation/replay_matrix.py ledger-candidate
python validation/volume.py
python validation/compose_history.py review.html
```

Obtain the reviewed repositories separately at the revisions above. Preserve original line endings. Use their repository roots as the checkout paths. For territories install the physical [dbt-utils 1.3.0 source](https://github.com/dbt-labs/dbt-utils/tree/e164c645238ca98f21b2ecc558912b94b3d75a9f) under dbt_duckdb/dbt_packages/dbt_utils. Keep the original lock file. The remaining dbt subdirectories are subscription_analytics, transform and industrial_operations. No external checkout or dependency is downloaded by these scripts.

```sh
for name in payment-serial payment-original payment-parallel payment-candidate
do
  python validation/replay_matrix.py "$name" --checkout checkouts/payments
done
python validation/replay_matrix.py energy-port --checkout checkouts/energy
python validation/replay_matrix.py energy-candidate --checkout checkouts/energy
python validation/replay_matrix.py industrial-port --checkout checkouts/industrial
python validation/replay_matrix.py territories-port --checkout checkouts/territories
```

A replay succeeds when the recorded result and expected exit match, including an expected difference. The wrapper announces a different PostgreSQL build and excludes just that build number from equality checks. The release checksum list detects changed listed files. It provides no publisher authentication. The package was prepared locally without publishing to a registry.
