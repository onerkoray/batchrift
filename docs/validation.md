# BatchRift 1.0.0 verification report

**30 December 2026 · Linux x86-64 · Python 3.12.16 · Local build**

Updated 31 December 2026 with the full-day audit and live deployment checks.

Ten separate upstream dbt repositories were exercised. Seven selected models were sensitive to at least one tested batch boundary. Each of six additional projects passed with three records in time order. In five of those six, moving the oldest record into the second batch changed the incremental result. This describes the supplied test cases. It is not an estimate of failure rates in deployed warehouses.

## Release status

| Goal | Local evidence | Remaining external qualification |
|---|---|---|
| Full-day recovery | [24-hour lab verification](../evidence/v10/day/BatchRift-1.0.0-24h-Verification.md) passed on both engines | Single host only |
| GitHub PR and merge group | Real local Git revisions and dbt runs, workflow lint, pass and block decisions | Hosted events, required check configuration and queue enforcement |
| Ten external projects | 24 project matrices, 564 dbt calls, ten distinct repository IDs | Selected models and local data only |
| Python distribution | Local Ed25519 signature, CycloneDX inventory, offline rebuild and Twine checks | Trusted Publishing, hosted provenance and registry upload |
| Product site | [Vercel site](https://batchrift.korayoner.dev/) and [directory entry](https://oss.korayoner.dev/#batchrift) verified over HTTPS | Six viewport widths checked on the live site |

The initial local suite passed 283 tests including 28 new cases, with 6 additional lab tests. The planner exercised 3,906 configurations. Archived release checks are separate. Runtime versions were dbt Core 1.10.22, dbt-duckdb 1.10.1, DuckDB 1.4.4, dbt-postgres 1.10.0 and psycopg2-binary 2.9.13. No production credentials or remote warehouse were used.

## Four paired projects

The following elapsed times are single observations in seconds from overlapping local jobs. They include execution, setup and comparison. They do not support an engine ranking.

| Project | PG 16.16 | PG 17.12 | PG 18.7 | Checks per pairing | Batch verdict |
|---|---:|---:|---:|---:|---|
| Subscriptions | 89.708 | 91.338 | 90.497 | 11 | sensitive |
| Industrial operations | 52.172 | 52.766 | 52.780 | 5 | stable |
| Territories | 46.633 | 46.131 | 46.200 | 5 | stable |
| Energy platform | 41.434 | 42.948 | 42.719 | 5 | sensitive |

All 78 cross-engine checkpoints matched. Payment and energy inputs exposed the same missing late rows on both engines when compared to their own clean rebuilds. Subscriptions used original SQL on both engines. The remaining three used the original DuckDB project and a reviewed PostgreSQL variant. Industrial operations used upstream snapshots and Territories used demonstration data with dbt_utils 1.3.0. The other cases used synthetic events. CSV and typed Parquet were used in these matrices. A repeat of each pairing reproduced all non-timing fields.

## Six further DuckDB projects

Each case runs all four partitions of three events, clean full refreshes at each required checkpoint and independent repeats. The late order was January 15, 9 and 16. The chronological control swapped the first two events without changing the record contents. IDs are synthetic. No upstream model was rewritten.

| Project | Target | Late order | Chronological | First difference | Late / ordered seconds |
|---|---|---|---|---:|---:|
| Order events | fct_orders | sensitive | stable | 2 | 35.287 / 84.009 |
| NYC service requests | stg_311__request_versions | sensitive | stable | 2 | 38.339 / 29.803 |
| Order snapshots | fct_orders | stable | stable | None | 35.457 / 28.156 |
| Event activity | fct_events_incremental | sensitive | stable | 2 | 31.695 / 70.143 |
| E-commerce | fct_orders | sensitive | stable | 2 | 43.557 / 70.531 |
| Lakehouse | fct_orders | sensitive | stable | 2 | 85.615 / 68.092 |

All five sensitive late-order cases first diverged at step two, with one record missing at each of three failing comparisons. The order snapshot model stayed stable in both runs. Each source was supplied as an isolated local relation. Seed-backed cases use the seed relation names with typed synthetic rows. Only the order events model excludes its volatile loaded_at field. The tests exercised selected incremental targets and their selected dependencies rather than every model in the upstream repositories.

### Issues discovered during integration

- The commerce model returns DuckDB HUGEINT from an integer sum. The first probe stopped on this unsupported output type. The adapter now preserves signed and unsigned 128-bit families in the portable row encoder. Tests check the unsigned maximum and neighboring values above 64 bits.
- The lakehouse project enforces text identifiers. The first synthetic fixture used integers. The corrected fixture supplies strings and preserves the model contract.
- A sensitive result can be an expected detection. The chronological controls help attribute the result to input order. A limited lookback may be intentional under an upstream arrival guarantee.

## Pinned upstream trees

| Project | GitHub repository ID | Revision | dbt directory |
|---|---|---|---|
| Subscription analytics | [1440061664](https://api.github.com/repositories/1440061664) | 90753ad81fddc761a60c032d3435737ff43c4b48 | subscription_analytics |
| Industrial operations | [1461324646](https://api.github.com/repositories/1461324646) | 48f026c9951b31d604a8ba26fc87a97d7bd59690 | industrial_operations |
| Energy platform | [1468185128](https://api.github.com/repositories/1468185128) | 9fb3059f0df7feddca96129c31a69939c25c3562 | transform |
| Territory dimension | [1050436380](https://api.github.com/repositories/1050436380) | 20252440fff69ee8c1062411920794c82302349a | dbt_duckdb |
| Order events | [1443781423](https://api.github.com/repositories/1443781423) | 7967ad37e5bb10e6f05313f11275ab2b63034441 | . |
| NYC service requests | [1400326705](https://api.github.com/repositories/1400326705) | 9fd05638da0fb4fcc30d3d5cd2e8234a8c4ab604 | dbt |
| Order snapshots | [1513017461](https://api.github.com/repositories/1513017461) | acff3671351a2ad5ddc79e8442cdf3941dd0abc4 | . |
| Event activity | [1412767845](https://api.github.com/repositories/1412767845) | 58bc91f0b8e888b6c51547a5c78ec42949f54bda | . |
| E-commerce | [1502216351](https://api.github.com/repositories/1502216351) | 1af809eadf2498fa04ef40080f1337195d3f9767 | . |
| Lakehouse | [1480084080](https://api.github.com/repositories/1480084080) | aec3d9dd4938c794906b5abf305193bf949128c6 | . |

Repository identifiers provide lookup without embedding account names. The paired harness uses validation/cases.py. The additional cases, target paths and SQL digests are in validation/projects. Use reviewed trees with original line endings. Retrieve the locked dbt_utils dependency for Territories separately. Upstream checkout contents are excluded from this archive.

## Endurance and acceptance

| Ten-minute job | Elapsed seconds | Cycles | Recovered interruptions | Rows at end | Worst gap, seconds |
|---|---:|---:|---:|---:|---:|
| DuckDB | 604.539 | 21 | 2 | 21504 | 30.524 |
| PostgreSQL 18.7 | 605.246 | 21 | 2 | 21504 | 31.310 |

The two jobs ran concurrently. Each cycle committed 1,024 rows. Every tenth transaction triggered an abrupt writer exit during a subsequent uncommitted insert. PostgreSQL also underwent immediate shutdown and automatic restart during another open transaction with fsync on. All observations checked the complete committed row set. The verifier accepted the ZIP at an explicit 600-second threshold and blocked the same archive at the default 86,400 seconds.

The first attempt on 30 December has only a partial checkpoint. It contributes no time to the result. A new Docker Desktop run from 30 to 31 December 2026 passed the full-day check. DuckDB ran for 86,406.282 seconds and PostgreSQL ran for 86,406.679 seconds. The [audited package](../evidence/v10/day/) contains the two original journals and independent replay. This evidence covers the recorded wheel and driver. It does not attest to the hosting environment or a subsequent CI build.

## Local workflow checks

| Event fixture | Base seconds | Head seconds | Result | Policy |
|---|---:|---:|---|---|
| pull_request | 31.577 | 28.440 | stable | pass |
| merge_group | 24.934 | 32.127 | sensitive | block |

The workflow shell step measured clean, separate local Git revisions with the same case on DuckDB and PostgreSQL 16. An equivalent change passed the 30% allowance. A deliberately missing row blocked the merge group for sensitivity. Event payloads were simulated. The action, comment and policy checks ran locally. Five workflow files passed actionlint. No GitHub-hosted run, branch rule or deployment has been verified.

## Retained invocation counts

| Evidence group | Matrices | dbt calls |
|---|---:|---:|
| Four projects, three PostgreSQL majors and DuckDB | 12 | 300 |
| Six additional projects, late and ordered | 12 | 264 |
| Two Git events, base and candidate | 4 | 80 |
| **Total** | **28** | **644** |

The count covers the retained final measurements. It excludes exploratory probes, replaced measurements, the installed test suites, extra policy controls, prior releases and the transaction-only endurance harness. The 100-million-row experiment and earlier SQL repair studies in the site are explicitly labeled 0.9.0 history.

## Distribution and site

The CycloneDX 1.6 inventory covers the application and 56 pinned Python dependencies, with 103 dependency edges. It was checked against the CycloneDX JSON schema. The release manifest binds both Python artifacts and this inventory to a one-time local Ed25519 signature. A separate signature trust anchor is needed to authenticate a publisher. GitHub provenance and PyPI publication are still pending.

The standalone page and the locally staged deployment passed Chromium checks at widths of 320, 390, 970 and 1,440 pixels. The browser exercises all 16 ledger states, three database versions, the two arrival orders and eight guide sections. The host-specific build also generated canonical metadata, favicon, CNAME, sitemap, robots file and a separate portfolio fragment. The published Vercel site in `public/` uses the directory design system, local fonts and a separate interactive demo. The live page passed layout checks at 320, 360, 390, 768, 1,024 and 1,440 pixels. The initial Windows CI run exposed an implicit newline conversion in the CSV fixture. The test now writes explicit LF bytes and a second regression checks CRLF inside a quoted field. Runtime code is unchanged.

## Verify the archive

From the extracted ZIP with Python 3.12 and OpenSSL 3 available, first compare the download digest against the trusted delivery record.

```sh
python validation/verify_release.py
python validation/sign10.py dist --trust-sha256 "$TRUSTED_PEM_SHA256"
python -m pip install -r requirements-postgres.txt dist/batchrift-1.0.0-py3-none-any.whl
python -m pip check
python -m unittest discover -s tests -v
(cd lab && python -m unittest discover -s tests -v)
python validation/check_release10.py
```

See docs/release-1.0.md in the ZIP for live replay instructions, the long-run command, publication requirements and site configuration. Measurements and individual test logs are under evidence/v10.
