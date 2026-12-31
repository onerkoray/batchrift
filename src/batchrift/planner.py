"""Deterministic cut selection without expanding the partition lattice."""

from datetime import datetime, timezone
from decimal import Decimal
from hashlib import sha256

from .case import require, schedules


def value(v, typ):
    if typ in {"DATE", "TIMESTAMP", "TIMESTAMPTZ", "TIMESTAMP_NS"}:
        t = datetime.fromisoformat(str(v))
        return t.astimezone(timezone.utc).replace(tzinfo=None) if t.tzinfo else t
    if typ in {"VARCHAR", "UUID"}:
        return str(v)
    return Decimal(str(v))


def signals(cfg, watch):
    steps = cfg["steps"]
    found = {i: set() for i in range(1, len(steps))}
    for i, step in enumerate(steps[1:], 1):
        if not step or all(
            (not rows or isinstance(rows, dict) and not rows["rows"])
            and cfg["relations"][k]["mode"] == "append"
            for k, rows in step.items()
        ):
            found[i].add("retry")
        if any(cfg["relations"][k]["mode"] == "replace" for k in step):
            found[i].add("replacement")
    for field in watch:
        require(
            isinstance(field, str) and field.count(".") == 2, "Use schema.table.column in watch."
        )
        rel, col = field.rsplit(".", 1)
        cols = cfg["relations"].get(rel, {}).get("columns", {})
        require(col in cols, "Unknown watched column.")
        pos = list(cols).index(col)
        peak = None
        for i, step in enumerate(steps):
            vals = [value(row[pos], cols[col]) for row in step.get(rel, []) if row[pos] is not None]
            if not vals:
                continue
            if peak is not None:
                if min(vals) < peak:
                    found[i].add("late")
                if peak in vals:
                    found[i].add("tie")
            peak = max(vals) if peak is None else max(peak, max(vals))
    return found


def choose(n, signals, budget, seed):
    weights = {"late": 100, "tie": 80, "retry": 60, "replacement": 20}
    picked = [()]
    seen = {()}
    singles = []
    frontier = set()

    def rank(cut):
        novelty = min(abs(cut - p) for p in [0, n, *singles])
        return (
            sum(weights[k] for k in signals[cut]),
            novelty,
            sha256(f"{seed}/{cut}".encode()).digest(),
        )

    while len(picked) < min(budget, 2 ** (n - 1)):
        prev = picked[-1]
        frontier.update(tuple(sorted((*prev, k))) for k in range(1, n) if k not in prev)
        frontier.difference_update(seen)
        remaining = set(range(1, n)) - set(singles)
        if remaining and (
            len(singles) < 2 or len(picked) % 3 or not any(len(p) > 1 for p in frontier)
        ):
            cut = max(remaining, key=rank)
            singles.append(cut)
            choice = (cut,)
        else:

            def priority(p):
                parents = sum(p[:i] + p[i + 1 :] in seen for i in range(len(p)))
                return (
                    -len(p),
                    parents,
                    sum(rank(k)[0] for k in p),
                    sha256(f"{seed}/{p}".encode()).digest(),
                )

            choice = max((p for p in frontier if len(p) > 1), key=priority)
        seen.add(choice)
        picked.append(choice)
    return [list(p) for p in picked]


def plan(cfg, budget=None, seed=None):
    n = len(cfg["steps"])
    budget = cfg.pop("budget", None) if budget is None else budget
    seed = cfg.pop("seed", 0) if seed is None else seed
    cfg.pop("budget", None)
    cfg.pop("seed", None)
    watch = cfg.pop("watch", [])
    require(type(seed) is int and 0 <= seed < 2**32, "Use an unsigned 32-bit seed.")
    require(isinstance(watch, list) and len(watch) <= 16, "watch must list up to 16 columns.")
    if "plans" in cfg:
        require(
            budget is None and not watch and not seed, "Explicit plans cannot use planner options."
        )
        plans = schedules(n, cfg["plans"])
        mode = "explicit"
        marks = {}
    elif budget is None and n <= 5 and not watch and not seed:
        plans = schedules(n)
        mode = "exhaustive"
        marks = {}
    else:
        budget = 8 if budget is None else budget
        require(type(budget) is int and 2 <= budget <= 32, "Plan budget must be between 2 and 32.")
        marks = signals(cfg, watch)
        plans = choose(n, marks, budget, seed)
        mode = "smart"
    ends = {n} | {i for p in plans for i in p}
    cfg["plans"] = plans
    cfg["planning"] = {
        "mode": mode,
        "seed": seed,
        "budget": budget,
        "watch": watch,
        "signals": {str(k): sorted(v) for k, v in marks.items() if v},
        "estimated_dbt_runs": 2 * (len(ends) + sum(1 + len(p) for p in plans)),
        "all_partitions": len(plans) == 2 ** (n - 1),
    }
