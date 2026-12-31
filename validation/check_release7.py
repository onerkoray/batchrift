"""Validate archived observations, reproduce timing decisions and check the offline view."""

from external_v7 import BASELINES, OLD, comparable
from trend_probe import ROOT, probe

from batchrift.gate import checked, load

VERSIONS = {16: 160016, 17: 170012, 18: 180007}
LABELS = dict(
    payments="Subscriptions",
    industrial="Industrial operations",
    territories="Territories",
    energy="Energy platform",
    danish="Danish democracy",
    macro="Danish macro",
)


def check(ok):
    if not ok:
        raise ValueError("Unexpected release observation.")


def verify(r, major, chunk):
    item = checked(r)
    check(r["version"] == "0.7.0" and r["stream"]["chunk_rows"] == chunk)
    check(
        r["versions"]
        == dict(
            duckdb=dict(adapter="1.10.1", database="1.4.4"),
            postgres=dict(adapter="1.10.0", database=str(VERSIONS[major])),
        )
    )
    check(r["parity"] == "equal" and all(c["equal"] for c in r["comparisons"]))
    return item


def summary():
    check(len(list((ROOT / "matrix").glob("*.json"))) == 12)
    check(len(list((ROOT / "volume").glob("*.json"))) == 3)
    check(len(list((ROOT / "timings").glob("*.json"))) == 3)
    runs = {}
    for major, version in VERSIONS.items():
        cases = []
        for key, tag in BASELINES.items():
            data = load(ROOT / f"matrix/{key}-{major}.json")
            item = verify(data, major, 3)
            check(comparable(data) == comparable(load(OLD / f"matrix/{tag}.json")))
            check(item["verdict"] == ("sensitive" if key in ("energy", "payments") else "stable"))
            check(all(e["verdict"] == item["verdict"] for e in item["engines"].values()))
            cases.append(
                dict(
                    label=LABELS[key],
                    model=data["model"],
                    ms=item["elapsed_ms"],
                    state=item["verdict"],
                    checks=len(item["checks"]),
                    calls=item["calls"],
                    variant="port" in item,
                    miss=item["engines"]["duckdb"]["mismatches"],
                )
            )
        check(sum(c["checks"] for c in cases) == 26 and sum(c["calls"] for c in cases) == 100)
        v = load(ROOT / f"volume/pg{major}.json")
        m = v["matrix"]
        item = verify(m, major, 8192)
        check(
            v["format"] == "batchrift.volume/1"
            and v["samples"] > 0
            and v["sampled_tree_rss_mib"] > 0
            and v["wall_seconds"] > 0
        )
        check(
            item["verdict"] == "stable"
            and item["calls"] == 20
            and m["stream"]["encodings"] == ["integer"]
        )
        check(
            [c["left"] for c in item["checks"]] == [5000000, 10000000, 10000000, 5000000, 10000000]
        )
        check(v["paired_rows"] == 40000000 and v["rows_per_final_table"] == 10000000)
        runs[str(major)] = dict(
            build=f"{major}.{version % 10000}",
            cases=cases,
            wall=v["wall_seconds"],
            rss=v["sampled_tree_rss_mib"],
            samples=v["samples"],
        )
    for n in (2, 3, 4):
        timing = load(ROOT / f"timings/territories-17-{n}.json")
        verify(timing, 17, 3)
        check(comparable(timing) == comparable(load(ROOT / "matrix/territories-17.json")))
    trend = load(ROOT / "trend.json")
    check(
        trend == probe()
        and trend["measured"]["decision"] == "pass"
        and trend["simulated_one_ms_over"]["decision"] == "block"
    )
    mem = load(ROOT / "memory.json")
    check(
        mem["metric"] == "tracemalloc_peak_mib"
        and mem["rows"] == 100000
        and 0 < mem["stream"] < mem["eager"]
    )
    graph = []
    for key, (total, sel, inc) in zip(
        LABELS,
        [(12, 2, 1), (7, 2, 1), (9, 3, 2), (6, 4, 1), (106, 7, 1), (106, 24, 8)],
        strict=True,
    ):
        d = load(ROOT / f"impact/{key}.json")
        check(
            d["format"] == "batchrift.impact/1"
            and d["total_models"] == total
            and not d["fallback_all"]
        )
        check(len(set(d["selected_models"])) == sel and len(set(d["incremental_models"])) == inc)
        check(set(d["incremental_models"]) <= set(d["selected_models"]))
        if key == "payments":
            check(d["selected_cases"] == ["payments-12.json"] and d["uncovered"] == [])
        graph.append(dict(name=LABELS[key], total=total, selected=sel, inc=inc))
    stress = load(ROOT / "impact/stress.json")
    check(
        [stress[k] for k in ("models", "selected", "incremental", "depth")]
        == [20000, 15000, 1500, 14999]
    )
    return dict(runs=runs, trend=trend["measured"], memory=mem, graph=graph)


if __name__ == "__main__":
    from dashboard7 import render

    data = summary()
    check(render(data) == (ROOT.parents[1] / "docs/release.html").read_text(encoding="utf8"))
    print("PASS 12 project matrices | 300 dbt calls | 78 matched checkpoints | 3 PostgreSQL majors")
    print("PASS 3 volume matrices | 60 dbt calls | 120 million paired row observations")
    print("PASS 3 additional timing matrices | 60 dbt calls | measured pass | simulated block")
    print("PASS graph records, memory observations and offline dashboard")
