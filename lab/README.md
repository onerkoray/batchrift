# BatchRift historical lab

**Find the split that changes your results.**

The stock ledger says 55 units in A and 145 in B. Run the same transfers in two batches and a faulty model shows 80 and 120. Both totals are 200. Even testing the whole input and every event separately misses this error.

This is an experimental, local dbt Core + DuckDB lab. It exercises a bundled model with synthetic transfers. For external projects use the current CLI in the parent repository.

## See the failure

Open [the recorded experiment](demo.html) in a browser. Select **Latest change only**. Compare batch sizes **4**, **1 + 3** and **1 + 1 + 1 + 1**. Every result shown is from [the recorded run](evidence/report.json). The HTML is self-contained and does not execute SQL. Its labels and checks are specific to the bundled example.

## Reproduce the run

Use Python 3.12. The measured environment was Linux x86-64. PowerShell users can use `.venv\Scripts\python.exe` in place of `.venv/bin/python`.

```sh
python -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python verify.py
```

The six fast tests use only the Python standard library. The verification command runs dbt again and compares the complete report to the recorded JSON, including adapter versions. It exits successfully only if the result is reproduced. CLI examples follow.

```sh
.venv/bin/python batchrift.py --mode sequence
.venv/bin/python batchrift.py --mode latest --out latest.json
.venv/bin/python batchrift.py --events examples/transfers.json --out run.json
```

The first command should exit 0. The other two intentionally report differences and exit 1 on this fixture. An incomplete experiment, invalid input or existing output file returns 2. Use a fresh output path. Run from a clean environment without external dbt profile or target overrides.

## Method

Start each schedule with empty output tables and a fresh input relation in a temporary DuckDB file. The file is shared across schedules and the relations are reset. For each batch, append rows to the source and invoke dbt once for the selected models. Each model writes its own table with the DuckDB adapter's delete+insert strategy. Compare bin balances to direct addition of every input delta seen by that point. Independently compare final balances across schedules that differ by just one cut. A difference establishes sensitivity to that cut in those two schedules. Without a domain reference, agreement cannot establish correctness.

Each event moves units between two bins. Both begin at 100. Positive delta_a adds to A and removes from B. This arithmetic test models balances and allows negative results. The clock can tie or go backwards. The sequence must start at 1 and increase by 1. Supply one to five objects exactly like the example. The five-event cap bounds enumeration at 16 schedules. Each new event doubles the number of schedules.

| Model | Behavior | Failing schedules | Changed pairs |
| --- | --- | ---: | ---: |
| latest | On incremental steps, keep just the newest unseen transfer | 4/8 | 8/12 |
| strict | Include clock times strictly after the last observed maximum | 4/8 | 4/12 |
| inclusive | Also include the last clock value again | 7/8 | 12/12 |
| sequence | Apply each new sequence number once | 0/8 | 0/12 |

The first three variants are intentionally defective. The control assumes an immutable append-only stream with a unique, monotonic arrival sequence. The lab never reorders events. It does not simulate concurrent runs, a warehouse, dbt microbatch internals, mutable source rows or a general full-refresh reference. The first dbt build sees no target. Subsequent builds see the persisted result. The demo only shows final stock, while the report retains all checkpoints.

## Reading the report

`cuts: [1, 3]` means process one event, then two, then one. Each step includes the last event number, balances and agreement with the independent sum. Each changed edge names one added boundary and the two sets of cuts. The denominator for four events is 12 unordered adjacent pairs. The counts measure these examples alone.

## Contributing and safety

Use synthetic fixtures and trusted code. Model templates and dbt macros execute locally. A temporary directory is not a sandbox. Reports include all input values. Do not use personal data, warehouse credentials or production profiles. Keep sensitive issues out of public reports.

Propose regressions with the ordered input, two schedules that differ by one cut, expected balances and a reason the result should be invariant. Keep the control passing. No package has been published.

## License

Apache-2.0 for the lab code. The offline demo embeds Inter and JetBrains Mono under their SIL Open Font Licenses, included in the HTML source.
