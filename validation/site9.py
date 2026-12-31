"""Build the standalone product page using release measurements."""

import json
from pathlib import Path

from batchrift.gate import load

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "evidence/v9"
LABELS = {
    "payments": "Subscriptions",
    "energy": "Energy platform",
    "industrial": "Industrial operations",
    "territories": "Territories",
}


def render():
    majors = {}
    for major in (16, 17, 18):
        d = load(BASE / f"scale/pg{major}.json")
        models = []
        for key, label in LABELS.items():
            report = load(BASE / f"matrix/{key}-{major}.json")
            matches = sum(c["equal"] for c in report["comparisons"])
            models.append([label, matches, report["verdict"]])
        recovery_run = load(BASE / f"soak/server{major}.json")
        majors[major] = dict(
            restarts=recovery_run["server_restarts"],
            slowest=recovery_run["slowest_restart_ms"],
            version=f"{d['server'] // 10000}.{d['server'] % 10000}",
            stages=d["stages"],
            models=models,
        )
    recovery = []
    for key, name in [("duckdb", "DuckDB"), ("postgres", "PostgreSQL")]:
        d = load(BASE / f"soak/{key}.json")
        recovery.append(dict(name=name, recovered=d["recovered"], elapsed_ms=d["elapsed_ms"]))
    fixes = []
    for key, detail in [
        ("payments", "The nine-day delay passed. An eleven-day delay still lost a payment."),
        ("energy", "The 51-hour delay passed. A 53-hour delay still lost a record."),
    ]:
        a, b = (load(BASE / f"repairs/{key}{suffix}.json") for suffix in ("", "-beyond"))
        edit = a["edit"]

        def value(k):
            return edit[k].split("interval ")[1].strip("'")

        fixes.append(
            dict(
                name=LABELS[key],
                change=value("before") + " → " + value("after"),
                detail=detail,
                good=a["decision"],
                bad=b["decision"],
            )
        )
    reviews = []
    for key, name in [("pull_request", "Pull request"), ("merge_group", "Merge group")]:
        d = load(BASE / f"queue/{key}.json")
        reviews.append(
            dict(
                name=name,
                decision=d["decision"],
                base=d["baseline_ms"] / 1000,
                head=d["elapsed_ms"] / 1000,
            )
        )
    payload = json.dumps(
        dict(majors=majors, recovery=recovery, fixes=fixes, reviews=reviews), separators=(",", ":")
    ).replace("<", "\\u003c")
    return (
        Path(__file__).with_suffix(".html").read_text(encoding="utf8").replace("@@DATA@@", payload)
    )


if __name__ == "__main__":
    (ROOT / "docs/site-0.9.0.html").write_text(render(), encoding="utf8")
