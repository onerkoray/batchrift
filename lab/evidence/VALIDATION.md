# Lab validation

The synthetic fixture ran on Linux x86-64 with Python 3.12.16 and the frozen Python dependencies. The recorded report contains 20 dbt invocations covering four model variants and 80 model checkpoints. A second execution with verify.py reproduced all recorded fields.

| Check | Observed result |
| --- | --- |
| Standard library unit tests | Six passed |
| All models | Exit 1, expected differences |
| Sequence control | Exit 0, all eight schedules matched |
| Invalid input | Exit 2, no verdict |
| Dependency consistency | pip check passed |
| Offline HTML | Chromium, 1280 and 375 pixel viewports, four rules and all eight schedules per rule |

The CLI only runs the packaged model template. No external model, production data, remote workflow, warehouse adapter other than DuckDB or physical Windows host was tested. All defects are constructed examples. Reports contain the supplied data.
