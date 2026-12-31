# BatchRift

Find the batch boundary that changes the output of an incremental dbt model.

BatchRift runs the same ordered records in different groups, then compares the
persisted rows with a clean full refresh. A warehouse transfer example keeps the
correct total of 200 units but assigns 25 units to the wrong bin. Comparing
individual rows reveals the failure that a sum would miss.

[Interactive demo](https://batchrift.korayoner.dev/) ·
[Source](https://github.com/onerkoray/batchrift) ·
[Case format](https://github.com/onerkoray/batchrift/blob/v1.0.0/docs/cases.md) ·
[Validation](https://github.com/onerkoray/batchrift/blob/v1.0.0/docs/validation.md)

## Install

Use an isolated environment with Python 3.11, 3.12 or 3.13.

```sh
python -m pip install batchrift==1.0.0
batchrift --version
batchrift --help
```

DuckDB is included. For the PostgreSQL adapter, install
`python -m pip install "batchrift[postgres]==1.0.0"`.
Paired runs also require PostgreSQL server tools.

## Try a local case

Download and unpack the
[1.0.0 examples and source](https://github.com/onerkoray/batchrift/archive/refs/tags/v1.0.0.zip).
From the extracted directory, run the following commands.

```sh
batchrift matrix examples/ingest/case.json --engine duckdb --stream --explain --out run.json
batchrift diagnose run.json
```

Review the first differing step and the rows unique to each run. Results apply
to the schedules and inputs tested. Run only trusted projects and macros in an
isolated workspace with disposable data.

[Recovery evidence](https://github.com/onerkoray/batchrift/blob/v1.0.0/evidence/v10/day/BatchRift-1.0.0-24h-Verification.md) ·
[Security policy](https://github.com/onerkoray/batchrift/security/policy) ·
[Apache-2.0 license](https://github.com/onerkoray/batchrift/blob/v1.0.0/LICENSE)
