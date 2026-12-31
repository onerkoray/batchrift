"""Create an offline history of compatible, distinct profile observations."""

import json
from collections import defaultdict
from pathlib import Path

from .case import require
from .trend import threshold


def compare(rows):
    previous = {}
    unique = defaultdict(set)
    times = defaultdict(list)
    events = []
    skipped = duplicates = 0
    for row in rows:
        if not row.get("workload"):
            skipped += 1
            continue
        scope = (
            ("label", row["project_label"])
            if row.get("project_label")
            else ("project", row["project"])
        )
        key = (scope, row["workload"])
        if row["measurement"] in unique[key]:
            duplicates += 1
            continue
        unique[key].add(row["measurement"])
        prev = previous.get(key)
        good = row["verdict"] == "stable"
        state = "first"
        if prev:
            was = prev["verdict"] == "stable"
            state = (
                ("stable" if was else "recovered")
                if good
                else ("regression" if was else "persistent")
            )
        series = times[key]
        duration = row["elapsed_ms"]
        require(type(duration) is int and duration > 0, "Invalid run duration.")
        budget = None
        if good:
            if len(series) >= 3:
                stats = threshold(series, 20, 250)
                budget = dict(
                    **stats,
                    samples=len(series),
                    decision="block" if duration > stats["limit_ms"] else "pass",
                )
            series.append(duration)
            del series[:-15]
        events.append(
            dict(
                id=row["id"],
                project=row.get("project_label", row["project"][:12]),
                label=row.get("run_label", ""),
                model=row["model"],
                revision=row["project"][:12],
                verdict=row["verdict"],
                status=state,
                elapsed_ms=duration,
                previous_id=prev["id"] if prev else None,
                previous_ms=prev["elapsed_ms"] if prev else None,
                budget=budget,
                plans=row["plans"],
                calls=row["calls"],
                checks=len(row["checks"]),
                matches=sum(c["equal"] for c in row["checks"]),
                engine=row.get("runtime", " / ".join(row["engines"])),
                cause=row.get("cause"),
                files=row.get("files", []),
            )
        )
        previous[key] = row
    return dict(
        format="batchrift.regressions/1", skipped=skipped, duplicates=duplicates, events=events
    )


def render(summary, release=None):
    page = Path(__file__).with_name("regressions.html").read_text(encoding="utf-8")
    payload = (
        json.dumps(
            dict(summary=summary, release=release),
            ensure_ascii=True,
            separators=(",", ":"),
            allow_nan=False,
        )
        .replace("<", r"\u003c")
        .replace(">", r"\u003e")
        .replace("&", r"\u0026")
    )
    return page.replace("<!--DATA-->", payload)


def run(args):
    from .history import database

    require(args.history.is_file(), "Missing history file.")
    summary = compare(database(args.history))
    if args.html:
        require(
            not args.out or args.html.resolve() != args.out.resolve(),
            "Choose separate HTML and JSON paths.",
        )
        with args.html.open("x", encoding="utf-8") as f:
            f.write(render(summary))
    return summary
