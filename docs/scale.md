# Larger fixtures and memory measurement

The Linux workload harness generates two CSV batches locally. It runs the installed CLI in a child process with --dag and independent schedules. It verifies the returned verdict, invocation count, key differences and final row counts. No runtime SQL is downloaded. The payment case requires the reviewed repository revision listed in [validation](validation-0.4.0.md).

```sh
python validation/scale.py payments --rows 100000 --checkout checkouts/payments
python validation/scale.py ledger --rows 1000000
```

- **Payments** supplies a single subscription and unique payment IDs. The first event of the second batch is eight days older than the first batch. The original target has a seven-day lookback. One missing key is the expected counterexample.
- **Ledger** generates ordered transfers with a cycle of positive and negative deltas. It uses the fixed local model. Both schedules must agree on both output balances. The million events are input rows. The model produces two output rows.

Each run compares one full batch with two equal or near-equal batches. The two runs of each schedule and the clean references add up to ten dbt invocations. Wall time starts after input generation and covers the checking process. The default worker timeout in this harness is 1,800 seconds. Start small on a new host. The CLI still expands input rows, sends a JSON payload to a worker and retains private snapshots. Large cases require sufficient RAM and temporary disk. Avoid parallel jobs when comparing machines or timings.

## Loader

Blocks of 128 or more rows containing only strings and nulls use a temporary quoted CSV with explicit text columns. A checked, random null marker keeps empty strings distinct from nulls. DuckDB converts these columns to the declared table types during insertion. The temporary file is removed after loading, including on normal conversion errors. Other blocks retain parameterized insertion. This is a bulk insertion path. Parsing and case fingerprinting still operate on the full fixture.

## Reading the result

The harness samples process status files through Linux procfs with a 50 ms sleep between scans. It follows parent process IDs to sum RSS for the CLI process and its visible descendants. The observed peak excludes the fixture generator. Shared memory pages may be counted in more than one process and short-lived allocations may be missed. The reported number is not a container memory limit. The harness does not measure thermal behavior or prove steady-state throughput. Elapsed times depend on local load and storage.

The output JSON includes event count, model count, elapsed seconds, number of samples, peak tree RSS in MiB, directional result metrics and case and project fingerprints. The recorded runs are in evidence/scale. They are separate from the 16 interactive comparison cases.

## Ten million generated events

Run `python validation/volume.py` on Linux with BatchRift installed. The fixture in examples/volume declares two contiguous ranges of five million IDs each. The events table is physically built by DuckDB using generate_series. The incremental target retains the count, maximum sequence, sum of sequence IDs and sum of a repeating eleven-element movement cycle. It checks these aggregates against closed forms and raises an error on a failed invariant. Both the one-batch and two-batch cases are tested twice, together with repeated full refreshes at both endpoints.

The final prefix contains ten million events and a single output row. This workload measures dbt orchestration, table creation, incremental aggregation, internal validation and comparison of the final summary. It excludes parsing ten million external CSV records and materializing ten million Python row objects. The measured record is in evidence/v5/volume.json. Compare elapsed times only on equivalent hosts and workloads.
