# Reusing DuckDB histories

By default every schedule starts independently. Use the opt-in flag only for deterministic, local projects with all state inside the DuckDB file.

```sh
batchrift plan examples/ledger/fixed.json
batchrift plan examples/ledger/fixed.json --reuse-prefixes
batchrift check examples/ledger/fixed.json --reuse-prefixes
```

Two schedules can end at the same input step with different target states. For example, histories [2] and [1, 2] have seen the same inputs but a different number of dbt executions. They must never share that state. Schedules [1, 2] and [1, 2, 3] can share their initial [1, 2] history.

The worker counts repeated ordered prefixes. Once the adapter releases the database, it copies eligible database files and remembers their immutable output snapshots. An active write-ahead log blocks reuse. A later schedule receives a private copy of its longest matching prefix and runs the rest of the schedule normally. Each of the two repeats maintains its own cache. Full refreshes, reduction probes and final reduction confirmations never consume these snapshots. The cache lives only inside one disposable worker.

## Cost

Let P be the number of schedules, E the number of distinct endpoints including the final step, and H the set of distinct nonempty prefixes of all cut lists. Each schedule has an additional final execution. Counts exclude optional reduction.

| Mode | Invocations |
|---|---|
| Independent | 2 × (E + P + sum of cut counts across schedules) |
| Prefix reuse | 2 × (E + P + size of H) |

The planning.independent_dbt_runs field describes the default cost. The planning.estimated_dbt_runs field describes the selected mode. The worker checks its actual count against this estimate. Read summary.dbt_runs and add reduction.dbt_runs when present.

Copying databases costs space and time. With little overlap or large databases, fewer invocations can still take longer. Do not use this mode for external files, sequences outside the database, clock-sensitive transformations or hooks with external effects. It can mask differences that arise from rerunning a shared prefix. Repeat with the default mode when investigating a finding.

For a controlled comparison, run the following commands after installing the release.

```sh
python validation/replay.py ledger-broken
python validation/replay.py ledger-broken --independent
```

The second command checks the full report after changing exactly the mode, estimated cost and actual search cost. A change in any other recorded field fails replay. See [verification results](validation.md) for comparisons on external projects.
