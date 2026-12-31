"""Evaluate completed matrix reports against an explicit, local release policy."""

import json
from pathlib import Path

from .case import require, unique
from .history import record
from .matrix import tasks_for
from .snapshots import branches

DEFAULTS = dict(
    require_pair=True,
    allow_variant=False,
    allow_candidate=False,
    min_plans=2,
    max_elapsed_ms=None,
    max_regression_percent=None,
)


def load(path):
    return json.loads(Path(path).read_text(encoding="utf8"), object_pairs_hook=unique)


def policy(values):
    require(type(values) is dict and set(values) <= set(DEFAULTS), "Unknown policy option.")
    rules = DEFAULTS | values
    for k in ("require_pair", "allow_variant", "allow_candidate"):
        require(type(rules[k]) is bool, "Use true or false for policy switches.")
    n = rules["min_plans"]
    require(type(n) is int and 2 <= n <= 32, "Set min_plans between 2 and 32.")
    for k in ("max_elapsed_ms", "max_regression_percent"):
        v = rules[k]
        require(
            v is None or (type(v) is int and v >= int(k == "max_elapsed_ms")),
            "Invalid performance threshold.",
        )
    return rules


def checked(data):
    require(
        data["format"] == "batchrift.matrix/1" and data["repeats"] == 2,
        "A completed matrix report is required.",
    )
    item = record(data)
    tasks = data["tasks"]
    plans = [t["cuts"] for t in tasks if t["refresh"] is False]
    n = tasks[-1]["ends"][-1]
    require(
        type(n) is int
        and 2 <= n <= 64
        and 2 <= len(plans) <= 32
        and plans[0] == []
        and len(set(map(tuple, plans))) == len(plans),
        "Invalid schedule coverage.",
    )
    require(
        all(p == sorted(set(p)) and all(type(i) is int and 0 < i < n for i in p) for p in plans),
        "Invalid split.",
    )
    require(
        tasks == tasks_for(dict(steps=range(n), plans=plans)),
        "Missing or inconsistent checkpoints.",
    )
    slots = [(t["id"], end) for t in tasks for end in t["ends"]]
    engines = data["engines"]
    require(
        set(data["versions"]) == set(engines) and 1 <= item["workers"] <= 4,
        "Invalid adapter inventory.",
    )
    for version in data["versions"].values():
        require(
            all(isinstance(version[k], str) and version[k] for k in ("adapter", "database")),
            "Missing versions.",
        )
    for result in engines.values():
        miss = result["refresh_mismatches"]
        drift = result["schedule_differences"]
        require(
            type(miss) is list
            and type(drift) is list
            and result["verdict"] == ("sensitive" if drift else "mismatch" if miss else "stable"),
            "Inconsistent adapter verdict.",
        )
    checks = data["comparisons"]
    require(
        [(c["task"], c["through"]) for c in checks] == (slots if len(engines) == 2 else []),
        "Missing paired checks.",
    )
    for c in checks:
        require(
            type(c["equal"]) is bool and type(c["schema_equal"]) is bool, "Invalid equality flags."
        )
        if c["schema_equal"]:
            for k in ("left", "right"):
                require(
                    type(c[k + "_only"]) is int and 0 <= c[k + "_only"] <= c[k + "_rows"],
                    "Invalid difference count.",
                )
            require(
                c["left_rows"] - c["left_only"] == c["right_rows"] - c["right_only"]
                and c["equal"] == (c["left_only"] == c["right_only"] == 0),
                "Inconsistent difference counts.",
            )
        else:
            require(
                not c["equal"] and c["left_only"] is None and c["right_only"] is None,
                "Invalid schema difference.",
            )
    if "stream" in data:
        stream = data["stream"]
        require(
            type(stream["chunk_rows"]) is int
            and 1 <= stream["chunk_rows"] <= 65536
            and stream["encodings"] in (["integer"], ["portable"], ["integer", "portable"])
            and type(stream["observed_rows"]) is int
            and stream["observed_rows"] >= 0,
            "Invalid streaming metadata.",
        )
        if checks:
            require(
                stream["observed_rows"] == sum(c["left_rows"] + c["right_rows"] for c in checks),
                "Inconsistent observed row total.",
            )
    if "inputs" in data or "checkpoints" in data:
        import re

        require(
            "stream" in data and data["inputs"] and isinstance(data["inputs"], list),
            "File inputs require streaming.",
        )
        for feed in data["inputs"]:
            require(
                set(feed) == {"format", "rows", "sha256"}
                and feed["format"] in ("csv", "parquet")
                and type(feed["rows"]) is int
                and feed["rows"] >= 0
                and re.fullmatch("[a-f0-9]{64}", feed["sha256"]),
                "Invalid file metadata.",
            )
        points = data["checkpoints"]
        require(
            [(p["engine"], p["task"], p["through"]) for p in points]
            == [(engine, task, k) for engine in engines for task, k in slots]
            and all(type(p["rows"]) is int and p["rows"] >= 0 for p in points)
            and sum(p["rows"] for p in points) == data["stream"]["observed_rows"],
            "Inconsistent file checkpoints.",
        )
        if checks:
            require(
                [p["rows"] for p in points]
                == [c[key] for key in ("left_rows", "right_rows") for c in checks],
                "Wrong paired file counts.",
            )
    statuses = {e["verdict"] for e in engines.values()}
    expected = (
        "different"
        if item["parity"] == "different"
        else "sensitive"
        if "sensitive" in statuses
        else "mismatch"
        if "mismatch" in statuses
        else "stable"
    )
    require(item["verdict"] == expected, "Inconsistent overall verdict.")
    require(not ("candidate" in data and "postgres_project_sha256" in data), "Ambiguous variant.")
    for k in ("candidate", "postgres_project_sha256"):
        require(k not in data or bool(data[k]), "Invalid variant digest.")
    budget = len(slots) * 2
    if "performance" in data:
        perf = data["performance"]
        require(
            perf["independent_runs"] == budget * len(engines)
            and set(perf["engines"]) == set(engines),
            "Invalid execution budget.",
        )
        shared = branches(tasks) if perf["reuse"] else set()
        prefixes = set()
        hits = skipped = 0
        for cuts in plans:
            matches = [
                tuple(cuts[:i]) for i in range(1, len(cuts) + 1) if tuple(cuts[:i]) in shared
            ]
            reuse = max((len(p) for p in matches if p in prefixes), default=0)
            skipped += 2 * reuse
            hits += 2 * int(reuse > 0)
            prefixes.update(matches)
        for counts in perf["engines"].values():
            require(
                all(
                    type(counts[k]) is int and counts[k] >= 0
                    for k in ("calls", "skipped", "hits", "snapshots")
                )
                and counts["calls"] + counts["skipped"] == budget
                and counts["calls"] > 0
                and counts["hits"] == hits
                and counts["snapshots"] == len(shared) * 2
                and counts["skipped"] == skipped,
                "Invalid cache counts.",
            )
        require(
            sum(c["calls"] for c in perf["engines"].values()) == item["calls"],
            "Invalid call count.",
        )
    else:
        require(item["calls"] == budget * len(engines), "Incomplete execution count.")
    return item


def decide(data, settings, baseline=None):
    rules = policy(settings)
    item = checked(data)
    reasons = []

    def enforce(condition, reason):
        if not condition:
            reasons.append(reason)

    enforce(item["verdict"] == "stable", "result_" + item["verdict"])
    enforce(not rules["require_pair"] or len(item["engines"]) == 2, "paired_engines_required")
    enforce(rules["allow_variant"] or "port" not in item, "variant_requires_review")
    enforce(rules["allow_candidate"] or "candidate" not in item, "candidate_requires_review")
    enforce(item["plans"] >= rules["min_plans"], "insufficient_schedules")
    elapsed = item.get("elapsed_ms")
    cap = rules["max_elapsed_ms"]
    tolerance = rules["max_regression_percent"]
    if cap is not None:
        require(elapsed, "Elapsed time is required.")
        enforce(elapsed <= cap, "time_budget_exceeded")
    require(
        (baseline is None) == (tolerance is None), "Supply a baseline with a regression threshold."
    )
    reference = None
    if baseline is not None:
        prior = checked(baseline)
        require(
            prior["verdict"] == "stable"
            and all(
                data[k] == baseline[k]
                for k in ("case_sha256", "tasks", "model", "workers", "versions")
            )
            and data.get("stream", {}).get("chunk_rows")
            == baseline.get("stream", {}).get("chunk_rows")
            and ("sql_change" in data) == ("sql_change" in baseline)
            and all(item.get(k) == prior.get(k) for k in ("reuse", "port", "candidate")),
            "Incompatible baseline.",
        )
        reference = prior.get("elapsed_ms")
        require(reference and elapsed, "Both results require elapsed time.")
        enforce(elapsed * 100 <= reference * (100 + tolerance), "elapsed_regression")
    return dict(
        format="batchrift.gate/1",
        decision="block" if reasons else "pass",
        reasons=reasons,
        model=item["model"],
        case_sha256=item["case"],
        project_sha256=item["project"],
        result=item["verdict"],
        parity=item["parity"],
        plans=item["plans"],
        calls=item["calls"],
        elapsed_ms=elapsed,
        baseline_ms=reference,
        policy=rules,
    )


def markdown(d):
    reasons = ", ".join(d["reasons"]) or "All policy requirements met"
    elapsed = str(d["elapsed_ms"]) + " ms" if d["elapsed_ms"] else "Unmeasured"
    return "\n".join(
        [
            "<!-- batchrift-policy-v1 -->",
            "## BatchRift · " + d["decision"].upper(),
            "",
            "| Target | Result | Engine parity | Schedules | dbt runs | Elapsed |",
            "|---|---|---|---:|---:|---:|",
            f"| `{d['model']}` | {d['result']} | {d['parity']} | {d['plans']} | {d['calls']} | {elapsed} |",
            "",
            reasons,
            "",
        ]
    )


def run(args):
    require(
        not args.comment or not args.out or args.comment.resolve() != args.out.resolve(),
        "Use separate output paths.",
    )
    decision = decide(
        load(args.report),
        load(args.policy) if args.policy else {},
        load(args.baseline) if args.baseline else None,
    )
    if args.comment:
        with args.comment.open("x", encoding="utf8") as stream:
            stream.write(markdown(decision))
    return decision
