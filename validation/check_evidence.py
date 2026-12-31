"""Recompute graph and result metrics offline, including 0.3.0 compatibility."""

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXPECTED = {
    "industrial": ("stable", 2, 0, 0),
    "territories": ("stable", 2, 0, 0),
    "payments-7": ("stable", 4, 0, 0),
    "payments-8": ("sensitive", 4, 2, 2),
    "energy-48": ("stable", 4, 0, 0),
    "energy-49": ("sensitive", 4, 2, 2),
    "ledger-broken": ("sensitive", 8, 4, 8),
    "ledger-fixed": ("stable", 8, 0, 0),
    "payments-neutral": ("stable", 2, 0, 0),
    "payments-64": ("sensitive", 2, 1, 1),
    "payments-smart": ("sensitive", 2, 1, 1),
    "payments-reduced": ("sensitive", 2, 1, 1),
    "energy-smart": ("sensitive", 2, 1, 1),
    "energy-reduced": ("sensitive", 2, 1, 1),
}


def previous(r):
    old = {k: v for k, v in r.items() if k not in {"dag", "target_verdict", "format", "version"}}
    return hashlib.sha256(
        json.dumps(old, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def inspect(name, expected, baseline):
    d = json.loads((ROOT / "evidence" / (name + ".json")).read_text(encoding="utf-8"))
    s = d["summary"]
    n = d["steps"]
    plans = {tuple(t["cuts"]) for t in d["trials"]}
    possible = {
        (p[:i] + p[i + 1 :], p) for p in plans for i in range(len(p)) if p[:i] + p[i + 1 :] in plans
    }
    ends = sorted({n} | {k for p in plans for k in p})
    checkpoints = sum(len(p) + 1 for p in plans)
    failed = changed = 0
    seen = set()
    for t in d["trials"]:
        if [x["through"] for x in t["checkpoints"]] != [*t["cuts"], n]:
            raise ValueError("Inconsistent checkpoint positions")
        failed += any(not c["vs_refresh"]["equal"] for c in t["checkpoints"])
    for e in d["edges"]:
        x, y = tuple(e["without"]), tuple(e["with"])
        k = e["after_step"]
        if tuple(sorted((*x, k))) != y or [c["through"] for c in e["comparisons"]] != [
            i for i in (*x, n) if i > k
        ]:
            raise ValueError("Not a one-cut comparison at common input positions")
        seen.add((x, y))
        changed += any(not c["diff"]["equal"] for c in e["comparisons"])
    histories = {p[:i] for p in plans for i in range(1, len(p) + 1)}
    diag = d["diagnosis"]
    tests = [
        d["planning"]["reuse_prefixes"] is True,
        d["sql_diff"]["status"] == "compared",
        d["sql_diff"]["initial_matches_refresh"],
        d["planning"]["independent_dbt_runs"] == 2 * (checkpoints + len(ends)),
        d["version"] == "0.4.0",
        d["format"] == "batchrift.check/4",
        len(plans) == len(d["trials"]) == s["tested_plans"],
        s["possible_plans"] == 2 ** (n - 1),
        d["planning"]["all_partitions"] == (len(plans) == s["possible_plans"]),
        seen == possible,
        len(seen) == len(d["edges"]) == s["neighbor_pairs"],
        s["full_refresh_prefixes"] == ends,
        s["repeat_count"] == 2,
        d["planning"]["estimated_dbt_runs"]
        == s["dbt_runs"]
        == 2 * (len(histories) + len(plans) + len(ends)),
        s["plans_differing_from_refresh"] == failed,
        s["changed_pairs"] == changed,
        (d["verdict"], len(plans), failed, changed) == expected,
        name not in baseline or previous(d) == baseline[name],
    ]
    graph = d["dag"]
    observed = graph["comparisons"]
    expected_nodes = {"industrial": 6, "territories": 2, "payments": 3, "energy": 5, "ledger": 2}
    tests.extend(
        [
            graph["verdict"] == d["verdict"] == d["target_verdict"],
            len(graph["nodes"]) == expected_nodes[name.split("-")[0]],
            set(v["name"] for v in graph["nodes"].values()) == set(d["target"]["nodes"]),
            len(observed)
            == checkpoints
            + sum(len(e["comparisons"]) for e in d["edges"])
            + sum(len(p) > 1 for p in plans),
            graph["different_comparisons"] == sum(bool(e["first"]) for e in observed),
        ]
    )
    for event in observed:
        tests.append(set(event["models"]) == set(graph["nodes"]))
        changed = [k for k, v in event["models"].items() if not v["equal"]]
        tests.append(changed == event["first"] and set(changed) <= {graph["target"]})
    if expected[0] == "stable":
        tests.append(diag == {"status": "no_difference"})
    else:
        pattern = "qualify_row_number" if name == "ledger-broken" else "bounded_lookback"
        tests.extend(
            [
                diag["status"] == "hypothesis",
                diag["pattern"] == pattern,
                d["sql_diff"]["feature_delta"][pattern] > 0,
            ]
        )
        w = diag["witness"]
        candidates = [
            (c["through"], e["after_step"], len(e["without"]), e, c["diff"])
            for e in d["edges"]
            for c in e["comparisons"]
            if not c["diff"]["equal"]
        ]
        end, cut, _, edge, diff = min(candidates, key=lambda item: item[:3])
        tests.extend(
            [
                w["through"] == end,
                w["after_step"] == cut,
                w["without"] == edge["without"],
                w["with"] == edge["with"],
                all(
                    diag["counts"][k] == diff[k]
                    for k in (
                        "left_only",
                        "right_only",
                        "missing_keys",
                        "extra_keys",
                        "changed_keys",
                    )
                ),
            ]
        )
    if name == "territories":
        tests.extend(
            [d["packages"][0]["name"] == "dbt_utils", d["packages"][0]["locked_version"] == "1.3.0"]
        )
    if name in ["payments-64", "payments-neutral"]:
        boundary = 37 if name == "payments-64" else 32
        tests.append(plans == {(), (boundary,)})
        tests.append(n == 64 and d["planning"]["seed"] == 31)
        split = next(t for t in d["trials"] if t["cuts"])
        final = split["checkpoints"][-1]["vs_refresh"]
        missing = int(name == "payments-64")
        tests.append(
            (final["left_rows"], final["right_rows"], final["missing_keys"])
            == (64, 64 - missing, missing)
        )
    if name.endswith("-smart"):
        detail = d["reduction"]
        small = json.loads(
            (ROOT / "validation/reduced" / (name.split("-")[0] + ".json")).read_text()
        )
        total = sum(len(rows) for step in small["steps"] for rows in step.values())
        original_steps, original_rows, retained_rows, probes = (
            (8, 11, 3, 4) if name == "payments-smart" else (3, 24, 16, 1)
        )
        tests.extend(
            [
                detail["original"]["steps"] == original_steps == n,
                detail["original"]["rows"] == original_rows,
                detail["accepted"] == detail["probes"] == probes,
                detail["dbt_runs"] == 4 * (probes + 2),
                total == retained_rows,
                detail["status"] == "verified",
                detail["confirmations"] == 2,
                detail["reduced"]["rows"] == total,
                detail["reduced"]["steps"] == len(small["steps"]) == 2,
                detail["matches_refresh"] == [True, False],
            ]
        )
        if name == "payments-smart":
            rows = [s["raw.payments"] for s in small["steps"]]
            tests.append(
                all(rows) and rows[0][0][-1] == "2026-01-20" and rows[1][0][-1] == "2026-01-12"
            )
    if not all(tests):
        raise ValueError(f"Inconsistent evidence for {name}")
    cost = s["dbt_runs"] + d.get("reduction", {}).get("dbt_runs", 0)
    print(f"PASS {name} | {d['verdict']} | {len(plans)} plans | {cost} dbt invocations")
    return cost, len(plans), checkpoints, len(seen)


if __name__ == "__main__":
    baseline = json.loads((ROOT / "validation/baseline.json").read_text())
    if set(baseline) != set(EXPECTED):
        raise SystemExit("Unexpected baseline set")
    results = [inspect(name, expected, baseline) for name, expected in EXPECTED.items()]
    total, plans, checkpoints, pairs = map(sum, zip(*results))
    if (total, plans, checkpoints, pairs) != (272, 48, 96, 48):
        raise SystemExit("Unexpected release coverage")
    print(f"{plans} schedules, {checkpoints} checkpoints and {pairs} neighboring pairs.")
    print(
        f"{len(EXPECTED)} reports checked, {total} dbt invocations including reduction, 14 baseline comparisons."
    )
