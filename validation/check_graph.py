"""Independently reconstruct graph frontiers from the release evidence."""

import json
from pathlib import Path

from dashboard import CASES, build

from batchrift.export import generate, read

ROOT = Path(__file__).resolve().parents[1]


def verify(value):
    if not value:
        raise SystemExit("Inconsistent graph evidence")


def main():
    comparisons = outputs = failures = 0
    for stem in CASES:
        report = read(ROOT / "evidence" / (stem + ".json"))
        dag = report["dag"]
        ancestors = {k: set(v["parents"]) for k, v in dag["nodes"].items()}
        for _ in ancestors:
            ancestors = {
                k: parents.union(*(ancestors[x] for x in parents))
                for k, parents in ancestors.items()
            }
        verify(all(k not in parents for k, parents in ancestors.items()))
        hits = []
        for row in dag["comparisons"]:
            comparisons += 1
            verify(set(row["models"]) == set(ancestors))
            outputs += len(row["models"])
            changed = {k for k, d in row["models"].items() if not d["equal"]}
            verify(row["first"] == sorted(k for k in changed if ancestors[k].isdisjoint(changed)))
            if changed:
                hits.append(row)
        failures += len(hits)
        verify(len(hits) == dag["different_comparisons"])
        if hits:
            first = min(
                hits, key=lambda x: (x["through"], x["kind"] != "neighbor", x.get("after_step", 0))
            )
            verify(dag["first_difference"] == {k: v for k, v in first.items() if k != "models"})
        else:
            verify(dag["first_difference"] is None)
        if stem.startswith("branch/"):
            verify(dag["first_difference"]["first"] == ["model.branch.accepted"])
            verify(
                report["target_verdict"] == ("stable" if stem.endswith("masked") else "sensitive")
            )
        print(f"PASS {stem} | {len(ancestors)} models | {len(hits)} differing comparisons")
    verify((comparisons, outputs, failures) == (180, 540, 45))
    for name in ["masked", "branch", "payments"]:
        stem = "branch/" + name if name != "payments" else "payments-reduced"
        verify(
            generate(read(ROOT / "evidence" / (stem + ".json")))
            == (ROOT / f"validation/generated/guard_{name}.py").read_text()
        )
    verify(build() == (ROOT / "docs/explorer.html").read_text(encoding="utf-8"))
    for name, n in (("payments", 100000), ("ledger", 1000000)):
        data = json.loads((ROOT / f"evidence/scale/{name}.json").read_text())
        verify(
            data["events"] == n
            and data["dbt_calls"] == 10
            and data["samples"] > 0
            and data["peak_tree_rss_mib"] > 0
        )
        verify(data["delta"]["missing_keys"] == int(name == "payments"))
    print(
        "PASS 180 comparisons, 540 model outputs, 45 differing comparisons, 3 generated tests, explorer and 2 workload records"
    )


if __name__ == "__main__":
    main()
