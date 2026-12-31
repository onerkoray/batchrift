"""Compare materialized model outputs on matching histories."""

from graphlib import CycleError, TopologicalSorter

from .case import Invalid, quote, require
from .compare import compare, snapshot


def first(nodes, changed):
    """Find changed models with no changed transitive predecessor."""
    ancestors = {}
    try:
        order = TopologicalSorter({k: v["parents"] for k, v in nodes.items()}).static_order()
        for k in order:
            require(k in nodes, "Missing parent model.")
            parents = set(nodes[k]["parents"])
            ancestors[k] = parents.union(*(ancestors[p] for p in parents))
    except CycleError as exc:
        raise Invalid("Cyclic model graph.") from exc
    return sorted(k for k in changed if not ancestors[k].intersection(changed))


class Graph:
    def __init__(self, target):
        self.target = target
        self.nodes = {}
        self.outputs = {}
        self.records = []

    def capture(self, con, results, final, states):
        nodes = {}
        outputs = {self.target: final}
        for result in results:
            node = result.node
            uid = node.unique_id
            require(
                uid.startswith("model.")
                and str(result.status) == "success"
                and node.database == "lab"
                and node.config.materialized in ("view", "table", "incremental"),
                "DAG mode requires successful local SQL models with observable relations.",
            )
            deps = sorted(set(node.depends_on.nodes))
            nodes[uid] = {
                "name": node.name,
                "materialized": node.config.materialized,
                "schema": node.schema,
                "alias": node.alias,
                "parents": [p for p in deps if p.startswith("model.")],
                "external": [p for p in deps if not p.startswith("model.")],
            }
            if uid != self.target:
                outputs[uid] = snapshot(
                    con,
                    f"{quote(node.schema)}.{quote(node.alias)}",
                    f"state_{next(states)}.parquet",
                )
        if not self.nodes:
            first(nodes, set())
            self.nodes = dict(sorted(nodes.items()))
        require(nodes == self.nodes, "Model dependencies or relations changed between runs.")
        self.outputs[final.path] = outputs

    def evaluate(self, con, a, b, final_diff, kind, through, **history):
        left, right = self.outputs[a.path], self.outputs[b.path]
        result = {
            k: final_diff if k == self.target else compare(con, left[k], right[k])
            for k in self.nodes
        }
        changed = {k for k, d in result.items() if not d["equal"]}
        if kind == "repeat":
            require(not changed, "Non-repeatable model in the selected DAG.")
            return
        self.records.append(
            {
                "kind": kind,
                "through": through,
                **history,
                "first": first(self.nodes, changed),
                "models": result,
            }
        )

    def report(self):
        failures = [x for x in self.records if x["first"]]
        ordered = sorted(
            failures, key=lambda x: (x["through"], x["kind"] != "neighbor", x.get("after_step", 0))
        )
        earliest = None
        if ordered:
            earliest = {k: v for k, v in ordered[0].items() if k != "models"}
        return {
            "target": self.target,
            "nodes": self.nodes,
            "comparisons": self.records,
            "first_difference": earliest,
            "different_comparisons": len(failures),
            "verdict": "sensitive"
            if any(x["kind"] in ("neighbor", "unsplit") for x in failures)
            else "mismatch"
            if failures
            else "stable",
        }
