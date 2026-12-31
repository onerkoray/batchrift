"""Verify manifest selection against dbt's child map and a deep synthetic graph."""

import argparse
import json
import time
from pathlib import Path

from batchrift.impact import determine, read, select_cases

ROOT = Path(__file__).resolve().parents[1]
SOURCES = {
    "payments": "models/staging/stg_payments.sql",
    "industrial": "models/staging/stg_energy.sql",
    "energy": "models/staging/stg_smard__series.sql",
    "territories": "models/staging/stg_territories.sql",
    "danish": "models/bronze/bronze_ddd_aktoer.sql",
}


def verify(kind, doc):
    changed = SOURCES[kind]
    result = determine(doc, [changed])
    nodes = doc["nodes"]
    roots = [uid for uid, v in nodes.items() if v["original_file_path"] == changed]
    seen = set()
    while roots:
        uid = roots.pop()
        if uid in seen:
            continue
        seen.add(uid)
        roots.extend(doc["child_map"].get(uid, []))
    expected = sorted(
        nodes[k]["name"]
        for k in seen
        if k in nodes
        and nodes[k]["resource_type"] == "model"
        and nodes[k]["package_name"] == result["project"]
    )
    if not seen or expected != result["selected_models"] or result["fallback_all"]:
        raise ValueError("Manifest selection differs from the dbt child map.")
    if kind == "payments":
        select_cases(result, ROOT / "validation/fixtures")
        if result["selected_cases"] != ["payments-12.json"]:
            raise ValueError("Expected the payment case.")
    return result


def stress(n=20000):
    nodes = {}
    for i in range(n):
        name = f"node_{i}"
        uid = "model.large." + name
        deps = [] if i == 0 else [f"model.large.node_{i - 1}"]
        nodes[uid] = dict(
            unique_id=uid,
            package_name="large",
            resource_type="model",
            name=name,
            config={"materialized": "incremental" if i % 10 == 0 else "view"},
            original_file_path=f"models/{name}.sql",
            depends_on={"nodes": deps},
        )
    doc = {"metadata": {"project_name": "large"}, "nodes": nodes}
    start = time.monotonic()
    r = determine(doc, ["models/node_5000.sql"])
    elapsed = round(time.monotonic() - start, 4)
    if (
        len(r["selected_models"]) != n - 5000
        or r["max_depth"] != n - 5001
        or len(r["incremental_models"]) != 1500
    ):
        raise ValueError("Unexpected depth or breadth.")
    return dict(
        kind="synthetic_chain",
        models=n,
        selected=len(r["selected_models"]),
        incremental=len(r["incremental_models"]),
        depth=r["max_depth"],
        seconds=elapsed,
    )


def save(path, data):
    with path.open("x", encoding="utf8") as f:
        json.dump(data, f, indent=2)
        f.write("\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifests", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(exist_ok=True)
    for key in SOURCES:
        doc = read(args.manifests / (key + ".json"))
        result = verify(key, doc)
        save(args.output / (key + ".json"), result)
        print(
            f"PASS {key} | {len(result['selected_models'])}/{result['total_models']} models | {len(result['incremental_models'])} incremental | dbt child map"
        )
        if key == "danish":
            macro = determine(doc, ["macros/generate_model_silver_incr_extraction.sql"])
            if macro["fallback_all"] or not macro["incremental_models"]:
                raise ValueError("Missing macro coverage.")
            save(args.output / "macro.json", macro)
            print(
                f"PASS macro change | {len(macro['selected_models'])} models | {len(macro['incremental_models'])} incremental"
            )
    result = stress()
    print("PASS", result)
    save(args.output / "stress.json", result)


if __name__ == "__main__":
    main()
