"""Read a bounded, typed sequence of atomic input changes."""

import csv
import hashlib
import json
import math
import re
from pathlib import Path


class Invalid(ValueError):
    """Only fixed, non-sensitive messages are safe to display."""


def require(condition, message):
    if not condition:
        raise Invalid(message)


def unique(items):
    obj = dict(items)
    require(len(items) == len(obj), "Duplicate JSON key.")
    return obj


def identifier(s):
    require(
        isinstance(s, str) and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", s),
        "Expected a simple SQL identifier.",
    )
    return s


def quote(name):
    return '"' + name.replace('"', '""') + '"'


def table(name):
    return ".".join(quote(x) for x in name.split("."))


def datatype(s):
    require(isinstance(s, str), "Invalid column type.")
    s = s.upper()
    if s in {
        "BOOLEAN",
        "TINYINT",
        "SMALLINT",
        "INTEGER",
        "BIGINT",
        "HUGEINT",
        "FLOAT",
        "DOUBLE",
        "VARCHAR",
        "DATE",
        "TIMESTAMP",
        "TIMESTAMPTZ",
        "TIMESTAMP_NS",
        "UUID",
    }:
        return s
    match = re.fullmatch(r"DECIMAL\(([1-9]\d?),\s*(\d{1,2})\)", s)
    if match:
        precision, scale = map(int, match.groups())
        if scale <= precision <= 38:
            return f"DECIMAL({precision},{scale})"
    raise Invalid("Unsupported column type.")


def read_rows(raw, columns, root):
    if isinstance(raw, str):
        path = (root / raw).resolve()
        require(
            path.is_relative_to(root) and path.suffix.lower() == ".csv" and path.is_file(),
            "CSV inputs must be files under the case directory.",
        )
        with path.open(encoding="utf-8-sig", newline="") as f:
            reader = csv.reader(f, strict=True)
            require(
                next(reader, None) == list(columns), "CSV header differs from the declared columns."
            )
            raw = [[None if cell == r"\N" else cell for cell in row] for row in reader]
    require(isinstance(raw, list), "Each input must be a row array or CSV path.")
    for row in raw:
        require(isinstance(row, list) and len(row) == len(columns), "Input row width mismatch.")
        for v in row:
            require(
                v is None
                or isinstance(v, (str, int, bool))
                or (isinstance(v, float) and math.isfinite(v)),
                "Use finite JSON scalars.",
            )
    return raw


def schedules(n, chosen=None):
    if chosen is None:
        require(n <= 5, "More than five steps require explicit plans.")
        return [[i for i in range(1, n) if mask & (1 << (i - 1))] for mask in range(1 << (n - 1))]
    require(isinstance(chosen, list) and 2 <= len(chosen) <= 32, "Provide 2 to 32 plans.")
    for cuts in chosen:
        require(
            isinstance(cuts, list)
            and all(type(x) is int and 0 < x < n for x in cuts)
            and sorted(set(cuts)) == cuts,
            "Cuts must be increasing interior step numbers.",
        )
    require(
        [] in chosen and len({tuple(x) for x in chosen}) == len(chosen),
        "Include the unsplit plan once and avoid duplicate plans.",
    )
    return sorted(chosen, key=lambda cuts: (len(cuts), cuts))


def load_case(
    path,
    project=None,
    budget=None,
    seed=None,
    *,
    require_project=True,
    feed_dir=None,
    allow_files=False,
):
    from .planner import plan

    path = Path(path).resolve()
    cfg = json.loads(
        path.read_text(encoding="utf-8"),
        object_pairs_hook=unique,
        parse_constant=lambda _: require(False, "Invalid numeric constant."),
    )
    require(
        isinstance(cfg, dict)
        and set(cfg)
        <= {
            "model",
            "project",
            "relations",
            "steps",
            "plans",
            "key",
            "ignore",
            "vars",
            "budget",
            "seed",
            "watch",
            "package_pins",
        },
        "Unknown case field or invalid root.",
    )
    identifier(cfg.get("model"))
    require(isinstance(cfg.get("project", "."), str), "Invalid project directory.")
    source = (
        Path(project).resolve() if project else (path.parent / cfg.get("project", ".")).resolve()
    )
    if require_project:
        require((source / "dbt_project.yml").is_file(), "Missing dbt_project.yml.")
    cfg.pop("project", None)
    for attr in ["key", "ignore"]:
        items = cfg.setdefault(attr, [])
        require(
            isinstance(items, list) and len({identifier(i).lower() for i in items}) == len(items),
            "Column lists require unique identifiers.",
        )
    require(
        not {x.lower() for x in cfg["key"]}.intersection(x.lower() for x in cfg["ignore"]),
        "A key column cannot be ignored.",
    )
    require(isinstance(cfg.setdefault("vars", {}), dict), "vars must be an object.")
    rels = cfg.get("relations")
    require(
        isinstance(rels, dict)
        and 1 <= len(rels) <= 32
        and len(set(k.lower() for k in rels)) == len(rels),
        "Declare 1 to 32 distinct relations.",
    )
    for name, spec in rels.items():
        parts = name.split(".")
        require(
            len(parts) == 2 and all(identifier(p) for p in parts), "Use schema.table for inputs."
        )
        require(
            isinstance(spec, dict)
            and set(spec) <= {"mode", "columns"}
            and spec.setdefault("mode", "append") in ("append", "replace"),
            "Invalid relation settings.",
        )
        cols = spec.get("columns")
        require(
            isinstance(cols, dict)
            and cols
            and len({identifier(c).lower() for c in cols}) == len(cols),
            "Invalid column declaration.",
        )
        spec["columns"] = {c: datatype(t) for c, t in cols.items()}
    steps = cfg.get("steps")
    require(isinstance(steps, list) and 2 <= len(steps) <= 64, "Provide 2 to 64 ordered steps.")
    feeds = []
    seen = set()
    for step in steps:
        require(
            isinstance(step, dict) and set(step) <= set(rels), "Step references unknown relation."
        )
        for name, raw in step.items():
            if isinstance(raw, dict):
                from .feeds import prepare

                require(
                    allow_files and not cfg.get("watch"),
                    "File objects require matrix --stream without watched columns.",
                )
                descriptor, local = prepare(raw, path.parent, rels[name]["columns"], feed_dir)
                step[name] = descriptor
                feeds.append((descriptor, local))
            else:
                step[name] = read_rows(raw, rels[name]["columns"], path.parent)
            seen.add(name)
    require(seen == set(rels), "Each relation must appear in a step.")
    require("plans" not in cfg or isinstance(cfg["plans"], list), "plans must be an array.")
    if "package_pins" in cfg:
        pins = cfg["package_pins"]
        require(
            isinstance(pins, dict)
            and pins
            and all(
                identifier(k) and isinstance(v, str) and re.fullmatch("[0-9a-f]{64}", v)
                for k, v in pins.items()
            ),
            "Invalid package_pins.",
        )
    plan(cfg, budget, seed)
    cfg["digest"] = hashlib.sha256(
        json.dumps(cfg, allow_nan=False, separators=(",", ":")).encode()
    ).hexdigest()
    if feed_dir:
        for descriptor, local in feeds:
            descriptor["path"] = local
    return cfg, source
