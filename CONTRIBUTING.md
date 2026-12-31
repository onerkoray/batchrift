# Contributing

Use English for code, tests and documentation. Keep fixtures synthetic. Remove personal names, emails, user handles, local paths, secrets and build caches from contributions. Keep third-party license notices intact.

A regression case should describe the expected invariant, source types, atomic step boundaries, one failing split and a passing control. Add a fast test or an adapter test. Check that a failed setup can never produce a stable verdict.

Run the unit and integration tests from the README. For lab compatibility, change into lab and run the tests from there. Install the optional build and lint tools with pip before running the following checks.

```sh
python -m pip install build ruff
ruff check src tests validation
ruff format --check src tests validation
python -m build
python -m pip check
```

Keep dependency pins synchronized between pyproject.toml and requirements.txt. Retest external cases against their reviewed, pinned revisions after adapter changes. Never fetch and execute external SQL automatically in pull request jobs.

Before a release, run python validation/check_planner.py and python validation/check_action.py with the installed wheel on a POSIX system. Run each evidence replay with --independent to exercise both modes against the recorded prefix-reuse results. The job summary smoke test runs Bash locally and does not contact GitHub.

For graph changes, run python validation/check_graph.py and the guard checks in docs/graph.md. Use reviewed local checkouts for external projects. The workload suite requires Linux and is separate from ordinary CI. Recreate the offline explorer after updating the JSON evidence.

For matrix changes run python validation/check_matrix.py and exercise validation/replay_matrix.py on reviewed projects using the PostgreSQL extra. Rebuild the offline history snapshot with validation/compose_history.py and check it with validation/check_history_browser.py. Browser checks require Playwright and a local Chromium installation. Set BATCHRIFT_CHROMIUM when using a custom executable. Keep the archived 0.4.0 graph fixtures unchanged.

For 0.6.0 changes run validation/check_release6.py, validation/check_comments.py and validation/check_policy_job.py. Use validation/replay_v6.py to compare a trusted project against its recorded matrix and validation/portfolio.py to rebuild the performance dashboard. The optional browser harness is validation/check_portfolio_browser.py.

For 0.7.0 run validation/check_release7.py and the full test suite. Use validation/external_v7.py for reviewed project checkouts and validation/stream_volume.py --small with the selected --pg-major for a fast paired control. Rebuild docs/release.html with validation/dashboard7.py and check it with validation/check_release_browser.py. Keep measured reports separate from simulated controls.

For 0.8.0 run validation/check_release8.py and the complete Python suite from an installed wheel. Use validation/check_regressions_browser.py for offline viewer changes. For ingestion changes, run the small scale and recovery controls in docs/operations-0.8.md. Use validation/check_release8.py --build to regenerate the archived viewer after reviewing evidence changes. Never include local manifests, temporary data or private worker logs.

For 0.9.0 run the installed test suite, validation/check_release9.py and validation/long_run9.py with a new directory and --smoke. Use validation/pg_scale9.py with --rows 10000 for a small capacity check. Review the regeneration steps and limits in docs/operations-0.9.md before changing release data. Run validation/check_site9.py after rebuilding the site. Keep site measurements, fixture metadata and aggregated call counts consistent.

For 1.0, run the installed suite, validation/check_release10.py and the optional validation/check_site10.py. Keep live observations separate from unit-test journal fixtures. Validate the late and chronological cases using the same reviewed project tree. Keep the domain-specific site output and directory fragment outside the source archive. See docs/release-1.0.md.
