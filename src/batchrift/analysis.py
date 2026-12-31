"""Parse compiled DuckDB SELECT statements locally without evaluating the SQL."""

import json
from collections import Counter
from hashlib import sha256

from .case import require


def walk(value):
    if isinstance(value, dict):
        yield value
        for part in value.values():
            yield from walk(part)
    elif isinstance(value, list):
        for part in value:
            yield from walk(part)


def digest(node):
    return sha256(json.dumps(node, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def structure(con, sql, *, catalog=None):
    require(
        isinstance(sql, str) and 0 < len(sql) <= 2_000_000, "Expected one bounded SELECT statement."
    )
    tree = json.loads(con.execute("select json_serialize_sql(?)", [sql]).fetchone()[0])
    require(
        not tree.get("error") and len(tree.get("statements", [])) == 1,
        "Expected one compiled DuckDB query.",
    )
    root = tree["statements"][0]["node"]
    nodes = list(walk(root))
    for node in nodes:
        node.pop("query_location", None)
        if catalog and node.get("catalog_name") == catalog:
            node["catalog_name"] = "<local>"
        columns = node.get("column_names", [])
        if (
            catalog
            and node.get("type") == "COLUMN_REF"
            and len(columns) == 4
            and columns[0] == catalog
        ):
            columns[0] = "<local>"
    features = Counter()
    clauses = {}
    for node in nodes:
        typ = node.get("type")
        fn = node.get("function_name", "").lower()
        if typ == "SELECT_NODE":
            for key in ("where_clause", "qualify", "having", "select_list", "group_expressions"):
                if node.get(key):
                    clauses.setdefault(key, []).append(digest(node[key]))
            if any(x.get("type") == "WINDOW_ROW_NUMBER" for x in walk(node.get("qualify"))):
                features["qualify_row_number"] += 1
        if typ == "JOIN":
            features["join"] += 1
            if node.get("condition"):
                clauses.setdefault("join_condition", []).append(digest(node["condition"]))
        if fn == "-" and len(node.get("children", [])) == 2:
            a, b = node["children"]
            if a.get("function_name") == "max" and (
                b.get("cast_type", {}).get("id") == "INTERVAL"
                or b.get("function_name")
                in {
                    "to_days",
                    "to_hours",
                    "to_months",
                    "to_minutes",
                    "to_seconds",
                    "to_years",
                    "to_weeks",
                    "to_milliseconds",
                }
            ):
                features["bounded_lookback"] += 1
        if typ == "COMPARE_GREATERTHAN" and any(
            x.get("function_name") == "max" for x in walk(node.get("right"))
        ):
            features["strict_max_filter"] += 1
        if typ in ("COMPARE_GREATERTHANOREQUALTO", "COMPARE_GREATERTHAN"):
            features["lower_bound"] += 1
    return {
        "sha256": digest(root),
        "features": dict(features),
        "clauses": {k: digest(sorted(v)) for k, v in clauses.items()},
    }


def delta(left, right):
    before, after = left["features"], right["features"]
    return {
        "changed": left["sha256"] != right["sha256"],
        "before_sha256": left["sha256"],
        "after_sha256": right["sha256"],
        "changed_clauses": sorted(
            k
            for k in left["clauses"].keys() | right["clauses"].keys()
            if left["clauses"].get(k) != right["clauses"].get(k)
        ),
        "feature_delta": {
            k: after.get(k, 0) - before.get(k, 0)
            for k in sorted(set(before) | set(after))
            if before.get(k) != after.get(k)
        },
    }


class Compiled:
    def __init__(self):
        self.cache = {}
        self.phases = {k: set() for k in ("refresh", "initial", "incremental")}
        self.failed = False

    def record(self, con, phase, sql):
        if self.failed:
            return
        try:
            key = sha256(sql.encode()).digest()
            if key not in self.cache:
                self.cache[key] = structure(con, sql)
            self.phases[phase].add(key)
        except Exception:
            # The result comparison remains authoritative for unsupported syntax.
            self.failed = True

    def report(self):
        if self.failed:
            return {"status": "unavailable"}
        shapes = {p: {self.cache[k]["sha256"] for k in keys} for p, keys in self.phases.items()}
        counts = {p: len(s) for p, s in shapes.items()}
        if any(v != 1 for v in counts.values()):
            return {
                "status": "variable" if all(counts.values()) else "incomplete",
                "variants": counts,
            }
        first, initial, inc = (self.cache[next(iter(keys))] for keys in self.phases.values())
        return {
            "status": "compared",
            "initial_matches_refresh": initial["sha256"] == first["sha256"],
            **delta(first, inc),
        }


GUIDANCE = {
    "bounded_lookback": "Check arrival delay against the reload window and test the inclusive boundary.",
    "strict_max_filter": "Replay tied and older timestamps. Check tie handling and key-based deduplication.",
    "qualify_row_number": "Check whether every event is needed before filtering to one ranked row.",
    "schema_change": "Compare projected columns, column order and casts across branches.",
    "unclassified": "Inspect upstream models and target materialization at the first divergence.",
}


def diagnose(sql, edges, trials, verdict, signals):
    if verdict == "stable":
        return {"status": "no_difference"}
    pairs = [
        (c["through"], e["after_step"], e, c["diff"])
        for e in edges
        for c in e["comparisons"]
        if not c["diff"]["equal"]
    ]
    if pairs:
        end, cut, edge, d = min(pairs, key=lambda row: (row[0], row[1], len(row[2]["without"])))
        witness = {
            "through": end,
            "after_step": cut,
            "without": edge["without"],
            "with": edge["with"],
            "signals": signals.get(str(cut), []),
            "comparison": "neighbor",
        }
    else:
        end, trial, d = min(
            (
                (c["through"], t, c["vs_refresh"])
                for t in trials
                for c in t["checkpoints"]
                if not c["vs_refresh"]["equal"]
            ),
            key=lambda row: row[0],
            default=(None, None, None),
        )
        if not d:
            return {"status": "unclassified"}
        witness = {"through": end, "cuts": trial["cuts"], "comparison": "refresh"}
    metrics = {
        k: d[k]
        for k in ("left_only", "right_only", "missing_keys", "extra_keys", "changed_keys")
        if k in d
    }
    pattern = "unclassified"
    lower = d.get("left_only", 0) > d.get("right_only", 0)
    if not d["schema_equal"]:
        pattern = "schema_change"
    elif sql.get("initial_matches_refresh") and sql.get("changed"):
        features = sql["feature_delta"]
        if lower and features.get("bounded_lookback", 0) > 0 and features.get("lower_bound", 0) > 0:
            pattern = "bounded_lookback"
        elif lower and features.get("strict_max_filter", 0) > 0:
            pattern = "strict_max_filter"
        elif features.get("qualify_row_number", 0) > 0:
            pattern = "qualify_row_number"
    return {
        "status": "unclassified"
        if pattern == "unclassified"
        else "observed"
        if pattern == "schema_change"
        else "hypothesis",
        "pattern": pattern,
        "witness": witness,
        "counts": metrics,
        "next_check": GUIDANCE[pattern],
    }
