"""Localize the earliest disagreement and separate observations from SQL hypotheses."""

from .analysis import GUIDANCE, delta
from .case import require


def changes(samples):
    phases = {k: {} for k in ("refresh", "initial", "incremental")}
    for phase, shape in samples:
        if not shape:
            return dict(status="unavailable")
        phases[phase][shape["sha256"]] = shape
    if any(len(d) != 1 for d in phases.values()):
        return dict(status="variable_or_incomplete")
    a, b, c = [next(iter(d.values())) for d in phases.values()]
    return dict(status="compared", initial_matches_refresh=a == b, **delta(a, c))


def category(d):
    if not d["schema_equal"]:
        return "schema_drift"
    require(
        d["left_rows"] - d["left_only"] == d["right_rows"] - d["right_only"]
        and 0 <= d["left_only"] <= d["left_rows"]
        and 0 <= d["right_only"] <= d["right_rows"]
        and (d["left_only"] or d["right_only"]),
        "Inconsistent difference counts.",
    )
    if not d["right_only"]:
        return "missing_rows"
    if not d["left_only"]:
        return "extra_rows"
    return "changed_rows"


def diagnose(data):
    from .gate import checked

    checked(data)
    issues = []
    plans = {x["id"]: x for x in data["tasks"] if not x["refresh"]}

    def note(scope, task, k, d):
        issue = dict(
            scope=scope,
            task=task,
            through=k,
            kind=category(d),
            left_only=d["left_only"],
            right_only=d["right_only"],
        )
        if task in plans:
            issue["cuts"] = [c for c in plans[task]["cuts"] if c < k]
        issues.append(issue)

    for engine, result in data["engines"].items():
        for m in result["refresh_mismatches"]:
            require(
                m["through"] in plans[m["plan"]]["ends"] and m["diff"]["equal"] is False,
                "Invalid refresh witness.",
            )
            note(engine, m["plan"], m["through"], m["diff"])
    for c in data["comparisons"]:
        if not c["equal"]:
            note("paired", c["task"], c["through"], c)
    result = dict(
        format="batchrift.diagnosis/1",
        model=data["model"],
        verdict=data["verdict"],
        findings=len(issues),
    )
    if not issues:
        require(data["verdict"] == "stable", "Missing failure evidence.")
        return dict(result, status="no_difference")
    first = min(x["through"] for x in issues)
    witnesses = [x for x in issues if x["through"] == first]
    shape = data.get("sql_change", {})
    features = shape.get("feature_delta", {})
    hint = None
    if shape.get("initial_matches_refresh") and any(
        x["scope"] == "duckdb" and x["kind"] == "missing_rows" for x in witnesses
    ):
        for key in ("bounded_lookback", "strict_max_filter", "qualify_row_number"):
            if features.get(key, 0) > 0:
                hint = key
                break
    if (
        not hint
        and shape.get("initial_matches_refresh")
        and features.get("qualify_row_number", 0) > 0
        and any(x["scope"] == "duckdb" and x["kind"] == "changed_rows" for x in witnesses)
    ):
        hint = "qualify_row_number"
    next_check = GUIDANCE.get(hint, GUIDANCE["unclassified"])
    if not hint:
        if any(x["kind"] == "schema_drift" for x in witnesses):
            next_check = GUIDANCE["schema_change"]
        elif any(x["scope"] == "paired" for x in witnesses):
            next_check = "Compare casts, arithmetic and null handling across engines."
        elif any(x["kind"] == "extra_rows" for x in witnesses):
            next_check = "Inspect merge keys and duplicate inserts at this boundary."
        elif any(x["kind"] == "missing_rows" for x in witnesses):
            next_check = "Replay older and tied values against the incremental filter."
    return dict(
        result,
        status="observed",
        first_step=first,
        witnesses=witnesses,
        hypothesis=hint,
        next_check=next_check,
    )
