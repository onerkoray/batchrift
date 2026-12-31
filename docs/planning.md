# Planning and reducing a failure

A step is an atomic input change. A cut after step 3 means dbt runs immediately after applying that step. The final step always triggers a run. A schedule is an ordered list of cuts. The empty schedule runs once on the entire input.

## Plan before running

```sh
batchrift plan examples/ledger/broken.json --budget 4 --seed 17
batchrift check examples/ledger/broken.json --budget 4 --seed 17 --out review.json
```

The plan command reads fixtures, checks and stages dependencies, and emits JSON. It does not execute SQL or import the project into a warehouse. Inspect schedules, signals and estimated_dbt_runs before running an expensive check. The estimate excludes optional reduction and reflects the selected [prefix reuse mode](performance.md). Use the same flags for plan and check. The plan budget limits schedules. A separate timeout bounds worker time.

| Input | Policy |
|---|---|
| Explicit plans | Respect the supplied partitions, including the required unsplit baseline. |
| Two to five steps without planner options | Enumerate every partition in original order. |
| Six to 64 steps without explicit plans | Select up to eight schedules by default. |
| budget, a nonempty watch or nonzero seed | Use deterministic smart planning on any supported case. |

Supply budget as an integer from 2 through 32. Set seed to an unsigned 32-bit integer. The CLI options override the corresponding JSON fields. Keep manual plans separate from smart planner options. At most 16 watch entries are supported. For example, add the following fields to a case using raw.payments.

```json
{
  "budget": 2,
  "seed": 31,
  "watch": ["raw.payments.created_at"]
}
```

## Selection rule

For each watched column, maintain the largest non-null value in previously observed steps. A new value below that mark gives the prior cut a late signal. A value equal to the mark gives a tie signal. Watches are evaluated against the input stream before dbt runs. A replacement step can include old history. A late signal therefore describes order in the fixture and does not prove data loss.

The cut score adds 100 for late arrivals, 80 for a tie, 60 for an empty retry and 20 for a replacement. Each category counts at most once per cut. Ties prefer the largest distance from previous single cuts and the two endpoints. The seed resolves remaining ties. The first schedule is unsplit. The planner chooses single cuts and periodically combines cuts, preferring short schedules with more already-tested parents. Every generated plan has a previously selected one-cut neighbor. It builds a bounded frontier and never needs the full partition list.

Numeric fields use decimal ordering. Use ISO dates or timestamps for temporal watches. Offset-aware timestamps are normalized to UTC. Supply consistent precision and time conventions. Planner timestamps follow Python datetime precision. String and UUID watches sort lexically. NULLs are skipped. Use the exact declared field names. Watch planning is a heuristic and does not parse model SQL.

A 64-step trace has 2^63 partitions. With two schedules only one split is tested. Stable means the selected cases agreed. Untested partitions can still fail. Use the JSON integer form carefully in consumers that convert all numbers to floating point.

## Reducing a difference

```sh
batchrift check cases/orders.json --project analytics --shrink small.json --max-probes 8 --out review.json
batchrift check small.json --project analytics --out replay.json
```

Only use trusted, exportable inputs. The opt-in file contains **raw rows, expanded CSV contents and dbt variables**. It omits the project path. Use the same project and dependencies when replaying. The public report contains counts and boundary positions. Supply fresh, distinct paths. A verified failure still exits 1.

1. Choose a differing row comparison with equal schemas. Prefer fewer shared cuts, then an earlier common endpoint and an earlier changed cut. Trim later steps.
2. Attempt to remove shared cuts and contiguous blocks of whole steps. Keep the original two steps adjacent to the changed cut. Reindex surviving cuts in order.
3. Only with --shrink-rows, also attempt contiguous row deletions inside a step's relation. This can break business-level atomicity. Nonempty blocks keep at least one row. The reducer does not invent replacement values.
4. For each watched field, preserve the prefix maximum and the following step's minimum, maximum and tie status. Keep the same ordered output schemas and the exact multiset of rows differing in each direction. Verify which side agrees with a fresh full refresh. A different missing key with the same count fails this test.
5. Run both sides and a new reference twice from clean databases. Require equal repeated outputs, the original difference and the original reference agreement. Write only a confirmed example.

The default limit is eight candidate evaluations. Acceptable limits range from 1 to 100. Initial checks and final confirmations are separate. The summary.dbt_runs field counts the original check. Add reduction.dbt_runs for total work. A search can reach its limit before exhausting all candidates. Even a completed greedy search is not proof of global minimality. Output equivalence and watched context do not establish a unique code-level cause.

Schema-only differences, nonadjacent differences with no differing neighbor and stable runs produce no_row_witness and no export. Failed execution or unstable confirmation yields an inconclusive check. A valid example with no removable steps can be the same size as the original. A separate replay of the exported case also checks all retained prefixes.
