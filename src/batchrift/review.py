"""Bind a pull request or merge group to two local checkouts and paired runs."""

import re
import subprocess
from argparse import Namespace

from .case import require
from .gate import decide, load, markdown
from .matrix import evaluate


def revisions(event, payload):
    if event == "pull_request":
        pr = payload["pull_request"]
        base, head = pr["base"]["sha"], pr["head"]["sha"]
    else:
        require(
            event == "merge_group" and payload["action"] == "checks_requested",
            "Unsupported merge event.",
        )
        group = payload["merge_group"]
        base, head = group["base_sha"], group["head_sha"]
    require(
        all(re.fullmatch("[0-9a-f]{40}", v) for v in (base, head)) and base != head,
        "Invalid revision pair.",
    )
    return base, head


def checkout(project, expected):
    def git(*cmd):
        return subprocess.check_output(
            ["git", "-C", str(project), *cmd], stderr=subprocess.DEVNULL, timeout=30
        )

    require(
        git("rev-parse", "HEAD").decode().strip() == expected, "Checkout does not match the event."
    )
    require(
        not git("status", "--porcelain", "--untracked-files=all", "--ignored", "--", "."),
        "Use clean project checkouts.",
    )


def assess(event, base, head, prior, current, percent):
    require(type(percent) is int and 0 <= percent <= 10000, "Invalid timing margin.")
    decision = decide(current, {"max_regression_percent": percent}, prior)
    decision.update(
        format="batchrift.review/1",
        event=event,
        base=base,
        head=head,
        base_project_sha256=prior["project_sha256"],
    )
    return decision


def run(args):
    base, head = revisions(args.event, load(args.payload))
    require(
        not args.summary
        or (
            not args.summary.exists()
            and (not args.out or args.summary.resolve() != args.out.resolve())
        ),
        "Choose an unused summary path.",
    )
    require(
        not args.case.is_absolute() and ".." not in args.case.parts,
        "Choose a case in the base project.",
    )
    old, new = args.base_project.resolve(), args.project.resolve()
    case = old / args.case
    require(case.resolve() == case and case.is_file(), "Expected a local base case.")
    for folder, sha in ((old, base), (new, head)):
        checkout(folder, sha)
    reports = []
    for project in (old, new):
        settings = Namespace(
            case=case,
            project=project,
            engine="both",
            jobs=2,
            timeout=args.timeout,
            pg_major=args.pg_major,
            stream=True,
            chunk_rows=8192,
            profile_run=True,
            reuse_prefixes=False,
            explain=False,
            budget=None,
            seed=None,
            postgres_project=None,
            port_plan=None,
            proposal=None,
            debug=False,
        )
        reports.append(evaluate(settings))
    for folder, sha in ((old, base), (new, head)):
        checkout(folder, sha)
    result = assess(args.event, base, head, *reports, args.percent)
    if args.summary:
        with args.summary.open("x", encoding="utf8") as out:
            out.write(markdown(result))
            out.write(
                f"\n{args.event} · {base[:12]} → {head[:12]}\n\nBase {result['baseline_ms']} ms · allowed increase {args.percent}%\n"
            )
    return dict(**result, matrices=reports)
