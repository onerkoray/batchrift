"""Portable definitions for external model checks. No project code is redistributed."""

import json
import shutil
from pathlib import Path

PROJECTS = {
    "territories": (1050436380, "20252440fff69ee8c1062411920794c82302349a", "dbt_duckdb"),
    "industrial": (1461324646, "48f026c9951b31d604a8ba26fc87a97d7bd59690", "industrial_operations"),
    "payments": (1440061664, "90753ad81fddc761a60c032d3435737ff43c4b48", "subscription_analytics"),
    "energy": (1468185128, "9fb3059f0df7feddca96129c31a69939c25c3562", "transform"),
}


def spec(columns, mode="append"):
    return {"columns": dict(item.split(":") for item in columns.split()), "mode": mode}


def industrial(project, folder):
    relations = {
        "main_raw.raw_equipment": spec(
            "equipment_id:VARCHAR plant_id:VARCHAR equipment_type:VARCHAR commissioning_year:INTEGER",
            "replace",
        ),
        "main_raw.raw_production": spec(
            "production_id:VARCHAR production_date:DATE equipment_id:VARCHAR tons_produced:INTEGER operating_hours:INTEGER",
            "replace",
        ),
        "main_raw.raw_energy": spec(
            "energy_id:VARCHAR energy_date:DATE equipment_id:VARCHAR energy_kwh:INTEGER", "replace"
        ),
    }
    steps = []
    for num in (1, 2):
        step = {}
        for name in relations:
            filename = name.split(".")[1] + ".csv"
            local = f"{num}-{filename}"
            shutil.copyfile(project / "data_snapshots" / f"batch_{num}" / filename, folder / local)
            step[name] = local
        steps.append(step)
    return {
        "model": "fct_energy_efficiency",
        "key": ["energy_efficiency_key"],
        "relations": relations,
        "steps": steps,
    }


def payments(lag):
    rels = {
        "raw.payments": spec(
            "payment_id:INTEGER subscription_id:INTEGER customer_id:INTEGER payment_date:DATE amount_eur:DECIMAL(10,2) currency:VARCHAR status:VARCHAR created_at:TIMESTAMP"
        ),
        "raw.subscriptions": spec(
            "subscription_id:INTEGER customer_id:INTEGER plan_id:INTEGER status:VARCHAR started_at:DATE canceled_at:DATE updated_at:TIMESTAMP"
        ),
    }
    steps = []
    for i, day in enumerate((20, 20 - lag, 21), 1):
        date = f"2026-01-{day:02}"
        steps.append({"raw.payments": [[i, 77, 51, date, "32.99", "EUR", "succeeded", date]]})
    steps[0]["raw.subscriptions"] = [[77, 51, 2, "active", "2025-12-01", None, "2025-12-01"]]
    return {"model": "fct_payments", "key": ["payment_id"], "relations": rels, "steps": steps}


def energy(lag):
    from datetime import datetime, timedelta

    rels = {
        "raw.smard_series": spec(
            "series_id:VARCHAR ts_utc:TIMESTAMP value:DOUBLE _loaded_at:TIMESTAMP"
        ),
        "raw.weather_hourly": spec(
            "location:VARCHAR ts_utc:TIMESTAMP temperature_2m:DOUBLE wind_speed_100m:DOUBLE shortwave_radiation:DOUBLE _loaded_at:TIMESTAMP"
        ),
    }
    steps = []
    for i, offset in enumerate((0, -lag, 1)):
        base = datetime(2026, 2, 10, 12)
        hour = str(base + timedelta(hours=offset))
        loaded = str(base + timedelta(hours=6 + i))
        steps.append(
            {
                "raw.smard_series": [
                    [metric, hour, value, loaded]
                    for metric, value in [
                        ("day_ahead_price", 41),
                        ("solar_generation", 19),
                        ("grid_load", 101),
                        ("wind_onshore_generation", 12),
                        ("wind_offshore_generation", 11),
                    ]
                ],
                "raw.weather_hourly": [
                    [site, hour, 8, 13, 210, loaded] for site in ["hamburg", "munich", "frankfurt"]
                ],
            }
        )
    return {
        "model": "fct_energy_hourly",
        "key": ["hour_utc"],
        "ignore": ["updated_at"],
        "relations": rels,
        "steps": steps,
    }


def territories(project):
    import csv

    inputs = {}
    partial = {}
    for i in (1, 2, 3):
        name = f"territories_2025080{i}"
        with (project / "seeds" / (name + ".csv")).open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.reader(f))[1:]
        inputs["landing." + name] = spec(
            "sales_territory_key:INTEGER region:VARCHAR country:VARCHAR continent:VARCHAR"
        )
        partial["landing." + name] = rows
    feed = "landing.territories_20250801"
    tail = partial[feed][5:]
    partial[feed] = partial[feed][:5]
    return {
        "model": "dim_territories",
        "key": ["sales_territory_key", "effective_date"],
        "relations": inputs,
        "steps": [partial, {feed: tail}],
    }


def smart_payments():
    # The late payment follows the high watermark. Other rows are context.
    from copy import deepcopy

    case = payments(8)
    first, late, last = case["steps"]
    case["relations"]["raw.subscriptions"]["mode"] = "replace"

    def regular(day):
        event = deepcopy(last)
        row = event["raw.payments"][0]
        row[0] = 100 + day
        row[3] = row[7] = f"2026-01-{day}"
        return event

    prefix = [regular(i) for i in (17, 18, 19)]
    prefix[0]["raw.subscriptions"] = deepcopy(first["raw.subscriptions"])
    first["raw.payments"].insert(0, regular(20)["raw.payments"][0])
    case["steps"] = prefix + [first, late, last, regular(22), regular(23)]
    case.update(watch=["raw.payments.created_at"], budget=2, seed=17)
    return case


def long_payments(watched):
    from datetime import date, timedelta

    case = payments(8)
    initial = case["steps"][0]["raw.subscriptions"]
    case["steps"] = []
    for step in range(1, 65):
        stamp = str(date(2026, 1, 1) + timedelta(days=(29 if step == 38 else step) - 1))
        case["steps"].append(
            {"raw.payments": [[step, 77, 51, stamp, "19.50", "EUR", "succeeded", stamp]]}
        )
    case["steps"][0]["raw.subscriptions"] = initial
    case.update(budget=2, seed=31)
    if watched:
        case["watch"] = ["raw.payments.created_at"]
    return case


def make(name, project, folder):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    if name in ("payments-64", "payments-neutral"):
        case = long_payments(name == "payments-64")
    elif name == "payments-smart":
        case = smart_payments()
    elif name == "energy-smart":
        case = energy(49)
        case.update(watch=["raw.smard_series.ts_utc"], budget=2)
    elif name == "territories":
        case = territories(Path(project))
    elif name == "industrial":
        case = industrial(Path(project), folder)
    else:
        kind, lag = name.split("-")
        case = {"energy": energy, "payments": payments}[kind](int(lag))
    path = folder / (name + ".json")
    path.write_text(json.dumps(case, indent=2), encoding="utf-8")
    return path


if __name__ == "__main__":
    import sys

    print(make(*sys.argv[1:]))
