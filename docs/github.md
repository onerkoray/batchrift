# Checking a pull request

Use a fresh runner, Python 3.12, the pinned requirements and an installed BatchRift 1.0.0 wheel. The composite action uses the active Python interpreter with isolated imports. The project and dbt packages must already be present. Review every dependency. Keep the action in a trusted checkout. See the included workflow for the full setup and pinned action revisions.

## Job step

For the BatchRift repository, the following step runs the passing ledger control. Use your own reviewed project and case paths for an integration.

```yaml
- name: Verify the incremental output
  uses: ./
  with:
    case: examples/ledger/fixed.json
    project: examples/ledger
    dag: "true"
    reuse-prefixes: "true"
```

For an analytics repository that only installs the CLI, the equivalent direct shell form is available.

```yaml
- name: Verify the incremental output
  run: python -I -m batchrift check cases/orders.json --project analytics --dag --github --out result.json
```

The CLI appends a Markdown summary to GITHUB_STEP_SUMMARY and sends a notice or error annotation to the runner. It uses an aggregate table and a fixed vocabulary for findings. The summary excludes SQL, input rows and project paths. Ordinary check output still includes the model name. Use a distinct, writable summary file. The flag rejects debug and JSON stdout modes. Use --out to create a separate JSON report.

| Exit | Job behavior |
|---|---|
| 0 | Observed schedules agree |
| 1 | A sensitivity or reference mismatch fails the step |
| 2 | An incomplete check or invalid configuration fails the step |

The optional dag input also fails the check for ancestor-only differences. The summary table shows target-specific schedule counts. The graph summary lists observed model and comparison counts.

The workflow requests read-only repository access. It does not post comments, modify branches, approve merges, configure branch protection or publish artifacts. To enforce a repository rule, select the workflow check in the repository settings. Preserve failure exits. Do not run untrusted SQL, dependencies or pull request code with secrets, a privileged token or access to shared infrastructure. Keep pull_request_target out of this workflow.

## Local verification

```sh
python validation/check_action.py
```

This runs the composite step's actual Bash script with a temporary summary file, a path containing spaces and four inputs. It checks exits and annotations for a passing model, a sensitive model, an invalid case and a malformed option. Bash and the installed package are required. Hosted runner behavior, token permissions and repository rules require separate verification.

[GitHub Actions workflow commands](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-commands)

[View recorded job summaries](summary-examples.md)

## Matrix policy and pull request comments

The sample in .github/workflows/policy.yml runs on pull requests, merge groups and manual dispatch. It tests the bundled exact division control on two engines. Replace the case and policy with reviewed repository paths when adopting it. Protect the workflow, policy, case and tool installation. Configure the gate job as a required check in the repository rules if it should prevent merges. No repository settings are changed by this package.

The gate job has read access and writes the decision to the step summary. A separate job can create or update one marked PR comment. Set the repository variable BATCHRIFT_PR_COMMENTS to true to enable it. The comment job skips fork PRs, Dependabot and merge groups. It checks the current PR head before posting, uses fixed status values and numeric counts, and updates only a marked comment by the Actions bot. It has no checkout step. It needs pull request write permission and the gh executable. An incomplete check receives an inconclusive summary. Never supply a deployment credential to the dbt job.

Use python validation/check_comments.py for an offline API simulation. Use python validation/check_policy_job.py to run the read-only workflow step locally with both adapters installed. The scripts do not post to GitHub. The hosted service and branch protection are outside local verification.

## Pull request and merge group revision checks

The [revision workflow](../.github/workflows/review.yml) runs on pull requests and merge groups requesting checks. Bootstrap it from a trusted base that already includes BatchRift 1.0.0 or later. The example installs the checker from that base. A downstream project can provision a reviewed wheel instead. Configure the **Compare base and candidate** job as a required check only after validating it in the target repository.

```sh
batchrift review --event "$GITHUB_EVENT_NAME" --payload "$GITHUB_EVENT_PATH" \
  --base-project baseline/examples/division --project candidate/examples/division \
  --case even.json --pg-major 16 --percent 30 \
  --out review.json --summary review.md
```

The event supplies both commit IDs. The checker compares HEAD and the project working tree before and after the runs, including untracked and ignored files under the project. Use fresh checkouts. Keep generated output and credentials elsewhere. Both revisions use the case relative to the base directory. For merge groups the candidate is the synthetic group head. Pull requests use the proposed revision head.

A stable baseline is mandatory. A different adapter version, case, schedule set, worker count or measurement mode prevents comparison. Each candidate must pass correctness, parity and coverage requirements. The duration must be at most 130% of baseline in this example. Equality at the limit passes. This is one measurement per revision. Use the history and trend commands for high-variance workloads.

Use a disposable runner without secrets. The demonstration targets one small paired model. Replace the paths with reviewed project and fixture locations to protect other models. Keep workflow changes under review. The job writes its result to the step summary and has read-only repository access. It does not enable branch protection, activate a queue or publish comments.

For a local check, install the wheel and PostgreSQL 16 tools, make Git and Bash available, then run `python validation/review9.py queue-results`. This executes the workflow shell step against temporary repositories and two local event fixtures. The checked-in records reflect a local exercise. Hosted action checkout, required checks and GitHub event delivery remain separate deployment checks.
