"""GitHub Actions job summaries and annotations with no fixture or SQL text."""

import os
from pathlib import Path

from .analysis import GUIDANCE
from .case import require


def destination(args):
    value = os.getenv("GITHUB_STEP_SUMMARY")
    require(value, "Set GITHUB_STEP_SUMMARY before using --github.")
    path = Path(value)
    require(
        not path.is_symlink() and (not path.exists() or path.is_file()), "Invalid summary file."
    )
    for other in (args.out, args.shrink, args.case):
        require(not other or path.resolve() != other.resolve(), "Use a distinct job summary file.")
    require(
        not args.debug and not args.json, "Use --out for JSON alongside --github. Disable debug."
    )
    return path


def publish(path, report):
    verdict = report["verdict"]
    title = f"BatchRift | {verdict}"
    lines = [f"## {title}", ""]
    if verdict != "inconclusive":
        s = report["summary"]
        runs = s["dbt_runs"] + report.get("reduction", {}).get("dbt_runs", 0)
        lines.extend(
            [
                "| Schedules | Different from refresh | Changed pairs | dbt invocations |",
                "|---:|---:|---:|---:|",
                f"| {s['tested_plans']} / {s['possible_plans']} | {s['plans_differing_from_refresh']} | {s['changed_pairs']} / {s['neighbor_pairs']} | {runs} |",
                "",
            ]
        )
        if report.get("dag"):
            dag = report["dag"]
            lines.extend(
                [
                    f"Graph coverage includes {len(dag['nodes'])} models. {dag['different_comparisons']} comparisons differ. Target verdict is {report['target_verdict']}.",
                    "",
                ]
            )
        diag = report["diagnosis"]
        w = diag.get("witness", {})
        if "after_step" in w:
            lines.append(
                f"First differing neighbor through step {w['through']}, split after step {w['after_step']}."
            )
        if diag.get("pattern") in GUIDANCE:
            lines.extend(
                [
                    "",
                    f"**{diag['status'].capitalize()}** `{diag['pattern']}`",
                    "",
                    GUIDANCE[diag["pattern"]],
                ]
            )
        if not report["planning"]["all_partitions"]:
            lines.extend(["", "Only the selected schedules were checked."])
    else:
        lines.append("The check could not complete. Inspect the case and environment privately.")
    with path.open("a", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n\n")
    print(f"::{'notice' if verdict == 'stable' else 'error'} title=BatchRift::{title}")
