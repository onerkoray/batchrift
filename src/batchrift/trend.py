"""Select like-for-like measurements from SQLite and apply a robust elapsed-time limit."""

import hashlib
import json
import math
import statistics

from .case import require


def fingerprint(data):
    return hashlib.sha256(
        json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


def identity(data):
    context = {
        k: data.get(k)
        for k in (
            "model",
            "case_sha256",
            "workers",
            "tasks",
            "versions",
            "candidate",
            "postgres_project_sha256",
        )
    }
    if "sql_change" in data:
        context["compiled_analysis"] = True
    context["reuse"] = data["performance"]["reuse"]
    context["batch"] = data.get("stream", {}).get("chunk_rows")
    return {"workload": fingerprint(context), "measurement": fingerprint(data)}


def threshold(values, percent, floor_ms):
    center = statistics.median(values)
    mad = statistics.median(abs(t - center) for t in values)
    limit = math.ceil(center + max(center * percent / 100, 3 * mad, floor_ms))
    return dict(median_ms=center, mad_ms=mad, limit_ms=limit)


def assess(current, rows, *, window=15, minimum=3, percent=20, floor_ms=250, label=None):
    require(
        3 <= minimum <= window <= 500 and 0 <= percent <= 10000 and 0 <= floor_ms <= 86400000,
        "Invalid history thresholds.",
    )
    require(current.get("workload") and current.get("elapsed_ms"), "Use a profiled matrix report.")
    require(current["verdict"] == "stable", "Only stable results can be timed against a baseline.")
    seen = {current["measurement"]}
    values = []
    for row in reversed(rows):
        if label is not None:
            if row.get("project_label") != label:
                continue
        elif row["project"] != current["project"]:
            continue
        if (
            row.get("workload") != current["workload"]
            or row["verdict"] != "stable"
            or row["measurement"] in seen
        ):
            continue
        require(type(row["elapsed_ms"]) is int and row["elapsed_ms"] > 0, "Invalid historic time.")
        seen.add(row["measurement"])
        values.append(row["elapsed_ms"])
        if len(values) == window:
            break
    require(len(values) >= minimum, "Insufficient distinct stable history for this workload.")
    stats = threshold(values, percent, floor_ms)
    return dict(
        format="batchrift.trend/1",
        model=current["model"],
        workload=current["workload"],
        elapsed_ms=current["elapsed_ms"],
        samples=len(values),
        window=window,
        minimum=minimum,
        percent=percent,
        floor_ms=floor_ms,
        **stats,
        decision="block" if current["elapsed_ms"] > stats["limit_ms"] else "pass",
    )


def run(args):
    from .gate import checked, load
    from .history import database

    current = checked(load(args.report))
    return assess(
        current,
        database(args.history),
        window=args.window,
        minimum=args.minimum,
        percent=args.percent,
        floor_ms=args.floor_ms,
        label=args.project_label,
    )
