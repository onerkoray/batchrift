"""Compute reuse only for identical ordered histories, within a single repeat."""

from collections import Counter
from pathlib import Path
from shutil import copyfile

from .case import require


def common(plans):
    uses = Counter(tuple(p[:i]) for p in plans for i in range(1, len(p) + 1))
    return {k: v for k, v in uses.items() if v > 1}


def configure(cfg, enabled):
    saving = 2 * sum(v - 1 for v in common(cfg["plans"]).values())
    plan = cfg["planning"]
    plan["reuse_prefixes"] = enabled
    plan["independent_dbt_runs"] = plan["estimated_dbt_runs"]
    if enabled:
        plan["estimated_dbt_runs"] -= saving


class Prefixes:
    def __init__(self, root, plans):
        self.shared = common(plans)
        self.saved = {}
        self.root = root
        self.root.mkdir()

    def restore(self, cuts, path):
        for i in range(len(cuts), 0, -1):
            key = tuple(cuts[:i])
            if key in self.saved:
                stored, points = self.saved[key]
                require(not Path(str(path) + ".wal").exists(), "Unexpected fresh database log.")
                copyfile(stored, path)
                return dict(points)
        return {}

    def save(self, key, path, points):
        if key in self.shared and key not in self.saved:
            require(
                not Path(str(path) + ".wal").exists(), "Cannot reuse a database with an active log."
            )
            stored = self.root / f"{len(self.saved)}.duckdb"
            copyfile(path, stored)
            self.saved[key] = (stored, dict(points))
