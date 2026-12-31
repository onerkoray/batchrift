"""Independently recompute release decisions and regenerate the offline site."""

from copy import deepcopy

from external_v8 import check as external
from site9 import BASE, LABELS, ROOT, render

from batchrift import repair, review, soak
from batchrift.case import require
from batchrift.gate import checked, load

VERSIONS = {16: 160016, 17: 170012, 18: 180007}


def check(value):
    require(value, "Inconsistent 0.9 release evidence.")


def untimed(report):
    copy = deepcopy(report)
    check(copy["performance"].pop("elapsed_ms") > 0)
    return copy


def projects():
    matches = calls = 0
    for folder in ["matrix", "installed"]:
        check(len(list((BASE / folder).glob("*.json"))) == 12)
        for major in VERSIONS:
            for kind in LABELS:
                file = f"{kind}-{major}.json"
                d = load(BASE / folder / file)
                reference = load(ROOT / "evidence/v8/matrix" / file)
                external(d, kind, major)
                check(
                    d["version"] == "0.9.0"
                    and untimed(d) == (untimed(reference) | {"version": "0.9.0"})
                )
                check(d["verdict"] == ("sensitive" if kind in ("payments", "energy") else "stable"))
                check(all(c["equal"] for c in d["comparisons"]))
                matches += len(d["comparisons"])
                calls += d["dbt_runs"]
    check((matches, calls) == (156, 600))
    print("PASS 24 external matrices | source and wheel | 156 matching checkpoints | 600 calls")
    return calls


def fixes():
    calls = 0
    for kind, window in [("payments", "10 days"), ("energy", "52 hours")]:
        positive, negative = (load(BASE / f"repairs/{kind}{s}.json") for s in ("", "-beyond"))
        proposal = load(BASE / f"exports/{kind}-proposal.json")
        replay = load(BASE / f"exports/{kind}.json")
        checked(replay)
        check(proposal["format"] == "batchrift.suggestion/2" and window in proposal["after"])
        check(untimed(replay) == untimed(positive["pairs"][0]["candidate"]))
        calls += replay["dbt_runs"]
        for i, d in enumerate([positive, negative]):
            check(d["format"] == "batchrift.repair/1" and d["decision"] == ["pass", "block"][i])
            check(
                d["rule"] == proposal["rule"] == "bounded_lookback"
                and proposal["derive_from"] == d["field"]
            )
            check(
                d["candidate_project_sha256"]
                == positive["candidate_project_sha256"]
                != proposal["project_sha256"]
            )
            check(d["edit"] == {k: proposal[k] for k in ("line", "before", "after")})
            check(
                d["model"] == proposal["model"]
                and d["training_sha256"]
                == proposal["case_sha256"]
                == d["pairs"][0]["original"]["case_sha256"]
            )
            check(
                len(d["pairs"]) == 2
                and repair.assess(d["pairs"]) == d["reasons"] == [[], ["candidate_failed_1"]][i]
            )
            for pair in d["pairs"]:
                check(pair["original"]["project_sha256"] == proposal["project_sha256"])
                check(pair["original"]["verdict"] == "sensitive" and pair["same_references"])
                check(
                    d["candidate_sql_sha256"]
                    == pair["candidate"]["candidate"]
                    == proposal["candidate_sql_sha256"]
                )
                for k in ("original", "candidate"):
                    check(pair[k]["version"] == "0.9.0")
                    calls += pair[k]["dbt_runs"]
        check(
            positive["pairs"][1]["original"]["case_sha256"]
            != negative["pairs"][1]["original"]["case_sha256"]
        )
    check(calls == 180)
    print("PASS 4 candidate experiments | 2 accepted exports replayed | 2 blocked | 180 calls")
    return calls


def queue():
    total = 0
    for name, decision in [("pull_request", "pass"), ("merge_group", "block")]:
        d = load(BASE / f"queue/{name}.json")
        matrices = d.pop("matrices")
        check(
            d == review.assess(name, d["base"], d["head"], *matrices, 30)
            and d["decision"] == decision
        )
        check(d["reasons"] == ([] if decision == "pass" else ["result_sensitive"]))
        check(all(m["version"] == "0.9.0" for m in matrices))
        total += sum(m["dbt_runs"] for m in matrices)
    check(total == 80)
    print("PASS local pull request and merge group | 4 matrices | 80 calls")
    return total


def capacity():
    for major, server in VERSIONS.items():
        d = load(BASE / f"scale/pg{major}.json")
        check(
            d["format"] == "batchrift.pgscale/1"
            and d["server"] == server
            and d["fsync"] == "off"
            and d["dbt"] == "1.10.22"
        )
        check(d["rows"] == 100_000_000 and d["elapsed_s"] > 0)
        for stage, label, n in zip(
            d["stages"],
            ("initial", "append", "refresh"),
            (50_000_000, 100_000_000, 100_000_000),
            strict=True,
        ):
            check(stage["stage"] == label and stage["rows"] == n and stage["invalid"] == 0)
            check(
                stage["sum_id"] == n * (n + 1) // 2
                and all(stage[k] > 0 for k in ("table_bytes", "build_s", "verify_s"))
            )
        check(sum(s["build_s"] + s["verify_s"] for s in d["stages"]) <= d["elapsed_s"] + 0.005)
    print("PASS PostgreSQL 16, 17 and 18 | 50M initial, 100M append and 100M refresh | 9 calls")
    return 9


def recovery():
    total = 0
    for name, version in {
        "duckdb": "1.4.4",
        "postgres": "180007",
        **{f"server{m}": str(v) for m, v in VERSIONS.items()},
    }.items():
        result = soak.audit(BASE / f"soak/{name}.txt")
        check(result == load(BASE / f"soak/{name}.json") and result["decision"] == "pass")
        check(
            result["engine"] == ("duckdb" if name == "duckdb" else "postgres")
            and result["database"] == version
        )
        check(
            result["requested_seconds"] == 600
            and result["elapsed_ms"] >= 600000
            and result["limit_ms"] == 60000
        )
        if name.startswith("server"):
            check(
                result["server_restarts"] == result["recovered"]
                and result["slowest_restart_ms"] > 0
            )
            total += result["server_restarts"]
        else:
            check("server_restarts" not in result)
    for name in ("duckdb", "postgres"):
        result = load(BASE / f"soak/{name}.json")
        check(
            load(BASE / f"soak/{name}-day-block.json")
            == dict(decision="block", reason="duration_shortfall", elapsed_ms=result["elapsed_ms"])
        )
    check(
        load(BASE / "soak/client-block.json")
        == dict(decision="block", reason="server_restart_required")
    )
    preflight = load(BASE / "preflight.json")
    check(
        preflight["decision"] == "pass"
        and preflight["requested_seconds"] == 7
        and preflight["smoke"] is True
    )
    for engine, job in zip(("duckdb", "postgres"), preflight["jobs"], strict=True):
        check(
            job
            == soak.audit(BASE / f"preflight/{engine}.txt")
            == load(BASE / f"preflight/{engine}.json")
            and job["decision"] == "pass"
        )
    print(f"PASS 5 separate ten-minute journals | {total} immediate server restarts")


if __name__ == "__main__":
    check(projects() + fixes() + queue() + capacity() == 869)
    recovery()
    check((ROOT / "docs/site-0.9.0.html").read_text(encoding="utf8") == render())
    print("PASS regenerated product page | 46 matrices and 9 scale stages | 869 dbt calls")
