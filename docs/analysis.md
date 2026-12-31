# Explaining a changed result

Start with the observed output. A SQL change alone cannot show that data was lost. Two compiled statements can look different and still produce identical business results.

## Read a finding

In evidence/payments-8.json, compare plans [2] and [1, 2] at the end of step 2. The first plan processes both inputs together. The second builds a target after the first step. It then applies an eight-day-old payment to that target. The second plan has one fewer key. The result is also missing in the final checks.

1. Read diagnosis.witness for the differing schedules, common endpoint and optional input signals. For neighbors, without is on the left and with is on the right.
2. Read diagnosis.counts for row and key differences. Inspect the corresponding edge for columns. A changed value can contribute one row in each direction.
3. Read sql_diff for the change from a full refresh to incremental execution. In this example the incremental query adds a lower bound and subtracts an interval from a maximum.
4. Check the prediction against evidence/payments-7.json. The SQL pattern remains, but the seven-day payment is included. The result agrees with the inclusive boundary of this project's reload window.

BatchRift chooses the earliest differing **common endpoint** among one-cut neighbors, then the earliest extra cut and the fewest shared cuts. When no neighbor differs, it uses the first available refresh discrepancy by endpoint. Reduction can select another witness because it favors fewer shared cuts first.

| Status or pattern | Meaning | Useful follow-up |
|---|---|---|
| no_difference | All observed results agreed | Check coverage before adding new inputs |
| schema_change | An observed ordered schema changed | Inspect names, casts and projection order |
| bounded_lookback | Fewer rows on the right and new maximum-minus-interval and lower-bound expressions | Try an arrival just inside the window and one just outside it |
| strict_max_filter | Fewer rows and an added strict greater-than comparison against a maximum | Send two distinct records at the same timestamp |
| qualify_row_number | Added QUALIFY logic contains row_number | Check whether the target needs every delta or only the latest state |
| unclassified | Evidence does not support a built-in pattern | Inspect the upstream graph and write strategy |

Only schema changes are classified as direct observations. SQL-based diagnoses have status hypothesis. The rules run in table order after the stable check. They inspect the target query only. Co-occurring expressions might belong to different query scopes. They cannot establish causality, infer business intent, resolve lineage through every macro, or diagnose arbitrary warehouse behavior.

## Compare two files

Use compiled DuckDB queries without Jinja. This command parses one SELECT per file through DuckDB's json_serialize_sql. It does not execute either query or connect to a project.

```sh
batchrift sql-diff examples/sql/full.sql examples/sql/incremental.sql
```

A successful comparison returns 0 and a batchrift.sql/1 object. Inspect changed even when the command succeeds. Invalid, unsupported, unreadable or multiple statements return 2. The input limit is two million characters per statement.

The parser drops query_location and fingerprints the remaining syntax tree. The report includes before and after SHA-256 values, selected changed clauses and signed feature count deltas. A positive count means more occurrences in the second query. The changed clause list compares groups of expressions across scopes. It is a partial summary. An empty list can accompany a changed tree. Syntax fingerprints are version-specific. Literal values affect digests and can sometimes be guessed.

## Captured queries

During a model check, the worker records compiled target SELECT shapes for clean refreshes, first builds and later increments. It excludes reduction probes. Only one shape per phase permits a comparison. A different initial branch suppresses pattern attribution. Multiple shapes return variable. A missing phase returns incomplete. Unsupported parsing returns unavailable. None of these statuses suppress actual data failures. Raw SQL, parser diagnostics and literal values are absent from the analysis report. Model, key and column names remain visible elsewhere in the result.
