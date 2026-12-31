"""Bounded, order-preserving reduction of a specific neighboring failure."""

import hashlib
import json
from dataclasses import dataclass, replace

from .case import require
from .compare import minus
from .planner import value


@dataclass
class Candidate:
    steps: list
    before: tuple
    cut: int

    @property
    def after(self):
        return tuple(sorted((*self.before, self.cut)))

    def size(self):
        return {
            "steps": len(self.steps),
            "rows": sum(len(rows) for step in self.steps for rows in step.values()),
            "shared_cuts": len(self.before),
        }

    def remove(self, start, stop):
        left = list(range(start)) + list(range(stop, len(self.steps)))

        def remap(point):
            return sum(i < point for i in left)

        cut = remap(self.cut)
        if not 0 < cut < len(left):
            return None
        others = tuple(sorted({remap(x) for x in self.before} - {0, cut, len(left)}))
        return Candidate([self.steps[i] for i in left], others, cut)


def chunks(n):
    """Try large contiguous deletions first, descending to one item."""
    width = (n + 1) // 2
    while width:
        for start in range(0, n, width):
            yield start, min(n, start + width)
        width //= 2


def variants(c, rows):
    for i in range(len(c.before)):
        yield replace(c, before=c.before[:i] + c.before[i + 1 :])
    if len(c.steps) > 2:
        for start, stop in chunks(len(c.steps)):
            # Keep the original two steps immediately around the changed boundary.
            if start <= c.cut < stop or start <= c.cut - 1 < stop:
                continue
            trial = c.remove(start, stop)
            if trial:
                yield trial
    if rows:
        for i, step in enumerate(c.steps):
            for name, block in step.items():
                if len(block) < 2:
                    continue
                for a, b in chunks(len(block)):
                    edits = c.steps.copy()
                    edits[i] = {**step, name: block[:a] + block[b:]}
                    yield replace(c, steps=edits)


def watch_context(cfg, c):
    """Keep each watched high-water mark and the following step's range."""
    result = []
    for field in cfg["planning"]["watch"]:
        rel, col = field.rsplit(".", 1)
        cols = cfg["relations"][rel]["columns"]
        pos = list(cols).index(col)

        def values(steps):
            return [
                value(row[pos], cols[col])
                for step in steps
                for row in step.get(rel, [])
                if row[pos] is not None
            ]

        peak = max(values(c.steps[: c.cut]), default=None)
        after = values(c.steps[c.cut : c.cut + 1])
        result.append((peak, min(after, default=None), max(after, default=None), peak in after))
    return result


def same_delta(con, original, pair):
    """Require identical schemas and the exact two directional difference bags."""
    a, b = original
    c, d = pair
    if a.schema != c.schema or b.schema != d.schema or a.schema != b.schema:
        return False

    def delta(x, y):
        return f"(select * from {x.sql} except all select * from {y.sql})"

    for x, y in ((delta(a, b), delta(c, d)), (delta(b, a), delta(d, c))):
        if minus(con, x, y) or minus(con, y, x):
            return False
    return True


def shrink(cfg, con, edges, states, refs, execute_pair, refresh, diff):
    options = cfg["reduction"]
    limit = options["limit"]
    targets = [
        (edge, check["through"])
        for edge in edges
        for check in edge["comparisons"]
        if not check["diff"]["equal"] and check["diff"]["schema_equal"]
    ]
    if not targets:
        return {"status": "no_row_witness"}, None
    edge, end = min(
        targets, key=lambda item: (len(item[0]["without"]), item[1], item[0]["after_step"])
    )
    initial = Candidate(
        cfg["steps"][:end], tuple(k for k in edge["without"] if k < end), edge["after_step"]
    )
    original = tuple(states[tuple(edge[side])][end] for side in ("without", "with"))

    def reference_shape(ref, pair):
        return [diff(ref, s)["equal"] for s in pair]

    signature = reference_shape(refs[end], original)
    context = watch_context(cfg, initial)
    current = initial
    accepted = probes = 0
    tried = set()

    complete = False
    while probes < limit:
        for trial in variants(current, options["rows"]):
            if watch_context(cfg, trial) != context:
                continue
            token = hashlib.sha256(
                json.dumps([trial.steps, trial.before, trial.cut], separators=(",", ":")).encode()
            ).digest()
            if token in tried:
                continue
            tried.add(token)
            probes += 1
            pair = execute_pair(trial)
            if (
                same_delta(con, original, pair)
                and reference_shape(refresh(trial), pair) == signature
            ):
                current = trial
                accepted += 1
                break
            if probes == limit:
                break
        else:
            complete = True
            break
    # A candidate is exported only after two new, independent confirmations.
    previous = None
    for _ in range(2):
        pair = execute_pair(current)
        ref = refresh(current)
        require(
            same_delta(con, original, pair) and reference_shape(ref, pair) == signature,
            "Reduction did not preserve the original difference.",
        )
        outputs = [*pair, ref]
        if previous:
            require(
                all(diff(x, y)["equal"] for x, y in zip(previous, outputs)),
                "Non-repeatable reduced case.",
            )
        previous = outputs
    example = {
        k: cfg[k]
        for k in ("model", "relations", "vars", "key", "ignore", "package_pins")
        if k in cfg
    }
    example["steps"] = [dict(step) for step in current.steps]
    for name in cfg["relations"]:
        if not any(name in step for step in current.steps):
            example["steps"][0][name] = []
    example["plans"] = (
        [[]] + ([list(current.before)] if current.before else []) + [list(current.after)]
    )
    return {
        "status": "verified",
        "probes": probes,
        "accepted": accepted,
        "probe_limit": limit,
        "search_complete": complete,
        "row_deletions_enabled": options["rows"],
        "confirmations": 2,
        "original": Candidate(cfg["steps"], tuple(edge["without"]), edge["after_step"]).size(),
        "reduced": current.size(),
        "original_cut": edge["after_step"],
        "original_endpoint": end,
        "reduced_cut": current.cut,
        "matches_refresh": signature,
    }, example
