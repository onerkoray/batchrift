# BatchRift 1.0.0 | 24-hour recovery verification

**PASS · 31 December 2026**  
Both engines independently exceeded 86,400 seconds during one supervised recovery run. All 5,713 journal entries were consecutive and marked verified. No observation interval exceeded the 120-second limit.

| Run detail | Recorded value |
|---|---|
| Run ID | `day-20261230T114211Z-53ee87c1` |
| Start in UTC, from run ID | 30 December 2026, 11:42:11 |
| Finish in UTC, from run metadata | 31 December 2026, 11:42:23 |
| Supervisor elapsed time | 86,411.138 s on both clocks |
| Mode | Full day, two engines in parallel |
| Independent review | Offline replay of the submitted Docker Desktop lab evidence |

## Engine results

| Metric | DuckDB 1.4.4 | PostgreSQL 18.7 |
|---|---:|---:|
| Decision | PASS | PASS |
| Journal elapsed time | 86,406.282 s | 86,406.679 s |
| First to last verified observation | 86,406.231 s | 86,406.660 s |
| Completed cycles | 2,856 | 2,857 |
| Final committed rows | 2,924,544 | 2,925,568 |
| Recovered writer interruptions | 285 | 285 |
| Server restarts | Not applicable | 285 |
| Median observation gap | 30.225 s | 30.083 s |
| 95th percentile gap | 30.545 s | 31.844 s |
| Longest observation gap | 37.175 s | 35.384 s |
| Cycle ending the longest gap | 2,581 | 2,580 |

PostgreSQL restart latency reached a median of **1.052 s**, a 95th percentile of **1.625 s**, a 99th percentile of **2.825 s** and a maximum of **3.159 s** at cycle 2,840. These are local restart timings. Percentiles use the nearest rank. Gap percentiles exclude initial setup.

## What was checked

1. The submitted ZIP contained the six expected members. Its five SHA-256 manifest entries matched. Both ZIP layers passed CRC and inventory checks. The inner archive contained the expected seven files.
2. The original BatchRift 1.0.0 wheel and endurance driver were recovered from the release lab kit. Their SHA-256 values matched both the release manifest and the run metadata. The lab supervisor's package check returned PASS.
3. The original CLI command below exited with code 0. Its output was byte-for-byte identical to the submitted qualification JSON. The replay used the embedded evidence archive unchanged.
4. An independent Python verifier checked journal headers, sequence numbers, times, the 1,024-row increment, verification flags, expected writer exits and PostgreSQL restarts every tenth cycle. It recomputed the journal digests and matched both engine reports, verified copies, the paired summary and the CLI outcome.
5. All 17,259 paired clock observations advanced. The largest wall-clock interval was 6.642 s and the largest monotonic interval was 6.644 s. The maximum difference between the two elapsed clocks was 2 ms against a 5,000 ms limit. Both clocks covered each engine's elapsed time.
6. Only this submitted run contributed to the decision. No earlier rehearsal, partial run or synthetic fixture contributed elapsed time.

## Reproduce the checks

Extract the review archive into a fresh directory. Run the following from that directory. The independent check uses Python 3.11 or later with only the standard library. The CLI check requires BatchRift 1.0.0.

```sh
sha256sum -c SHA256SUMS
python audit.py
batchrift qualify evidence.zip --min-seconds 86400
```

The review includes the original input ZIP, the exact inner evidence ZIP, the original CLI replay output in `replay.json`, and independent results in `audit.json`. The review keeps the original inputs unchanged for reproducibility. No personal names, account identifiers, email addresses, host paths or credentials were found in the submitted evidence. The run ID and UTC times are retained to identify the run.

## Integrity and limits

| Object | SHA-256 |
|---|---|
| Submitted ZIP | `72445b2f6f99ef2a3158e2e9929160b2b0d2413e2af3b16e29dba3159606df03` |
| Embedded evidence ZIP | `9325d72832fa609850838908099823b4bf965c0df7b68c727322b78c0cffc328` |
| BatchRift wheel | `6abebb4dcef615582d6d55b3eddff6e244506930ee672559a8d0bc1de628b909` |
| Endurance driver | `76e77b43cd9f0fe013caa18e4a2a44a465303b95fd7db87199d2e3572fdbc789` |

The submitted outer ZIP did not include a separate trusted digest or signature. Its SHA-256 was computed on receipt. Internal checks establish consistency. They cannot independently authenticate the test host or its clocks, or detect a pause invisible to both VM clocks.

The decision covers continuous observation of a single-host transaction recovery workload with deliberate process interruptions. It does not establish uninterrupted database availability, physical power-loss recovery, independent failover, production data correctness or a 24-hour dbt workload.
