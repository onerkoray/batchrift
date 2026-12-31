"""Prepare reviewed PostgreSQL-only variants in a fresh destination, never in place."""

import argparse
import re
import shutil
from pathlib import Path


def prepare(kind, source, dest):
    if dest.exists() or dest.resolve().is_relative_to(source.resolve()):
        raise ValueError("Use a fresh directory outside the input tree.")
    shutil.copytree(
        source,
        dest,
        ignore=shutil.ignore_patterns(
            ".git", "profiles.yml", "target", "logs", "*.duckdb", ".env", ".user.yml"
        ),
    )
    changes = 0
    for path in sorted((dest / "models").rglob("*")):
        if path.suffix not in {".sql", ".yml"}:
            continue
        raw = path.read_bytes()
        s = raw.decode("utf8")
        if kind == "territories" and path.name == "dim_territories.sql":
            s = s.replace("INTERVAL 1 DAY", "INTERVAL '1 day'")
        if kind == "energy":
            if path.name == "fct_energy_hourly.sql":
                s = s.replace("interval 48 hours", "interval '48 hours'")
                s, n = re.subn(
                    r"(?m)^( +)round\((.*), 4\)$", r"\1round((\2)::numeric, 4)::double precision", s
                )
                if n != 1:
                    raise ValueError("Unexpected round expression.")
            if path.suffix == ".yml" and "fct_energy_hourly" in s:
                s = re.sub(r"(?m)(data_type: double)$", r"\1 precision", s)
        if kind == "industrial" and path.name in {"stg_energy.sql", "stg_production.sql"}:

            def replacement(m):
                field, typ = m.groups()
                return f"case when pg_input_is_valid({field}::text, '{typ}') then cast({field} as {typ}) end"

            s = re.sub(r"try_cast\((\w+) as (date|decimal\(\d+, \d+\))\)", replacement, s)
        if raw != s.encode():
            path.write_bytes(s.encode())
            changes += 1
    if changes != {"energy": 2, "industrial": 2, "territories": 1}[kind]:
        raise ValueError("Unexpected model revision.")
    print(f"Prepared {kind} variant with {changes} modified resources.")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("kind", choices=["energy", "territories", "industrial"])
    p.add_argument("source", type=Path)
    p.add_argument("dest", type=Path)
    args = p.parse_args()
    prepare(args.kind, args.source, args.dest)
