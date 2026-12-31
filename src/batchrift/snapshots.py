"""Reuse completed, local prefixes only within the same worker and repeat."""

from collections import defaultdict
from pathlib import Path
from shutil import copyfile

from .case import quote, require


def branches(tasks):
    children = defaultdict(set)
    for t in tasks:
        if not t["refresh"]:
            ends = t["ends"]
            for i in range(1, len(ends)):
                children[tuple(ends[:i])].add(ends[i])
    return {p for p, v in children.items() if len(v) > 1}


def distribute(tasks, count, reuse):
    """Schedule heavy groups first, keeping shared initial steps local."""
    bundles = defaultdict(list)
    for t in tasks:
        key = t["ends"][0] if reuse and t.get("cuts") else t["id"]
        bundles[key].append(t)

    def cost(group):
        if not reuse:
            return sum(len(t["ends"]) for t in group)
        return len({tuple(t["ends"][: i + 1]) for t in group for i in range(len(t["ends"]))})

    bins = [[] for _ in range(count)]
    loads = [0] * count
    for group in sorted(bundles.values(), key=cost, reverse=True):
        j = loads.index(min(loads))
        bins[j].extend(group)
        loads[j] += cost(group)
    return [b for b in bins if b]


class Snapshots:
    def __init__(self, job):
        self.enabled = job["cfg"].get("cache", False)
        self.pg = job["connection"] if job["engine"] == "postgres" else None
        self.branches = branches(job["tasks"]) if self.enabled else set()
        self.saved = {}
        self.hits = 0
        self.skipped = 0

    def clone(self, target, source=None):
        if self.pg:
            import psycopg2

            db = psycopg2.connect(**dict(self.pg, dbname="postgres"))
            try:
                db.autocommit = True
                with db.cursor() as cur:
                    clause = " template " + quote(source) if source else ""
                    cur.execute("create database " + quote(target) + clause)
            finally:
                db.close()
        elif source:
            path = Path(source + ".duckdb")
            require(not Path(str(path) + ".wal").exists(), "Database log still active.")
            copyfile(path, target + ".duckdb")

    def begin(self, task, repeat, database):
        if not self.enabled:
            return []
        cuts = task.get("cuts", [])
        for k in range(len(cuts), 0, -1):
            key = repeat, tuple(cuts[:k])
            if key in self.saved:
                name, points = self.saved[key]
                self.clone(database, name)
                self.hits += 1
                self.skipped += k
                return list(points)
        self.clone(database)
        return []

    def save(self, task, repeat, database, points):
        if task["refresh"] or not self.branches:
            return
        prefix = tuple(task["ends"][: len(points)])
        key = repeat, prefix
        if prefix in self.branches and key not in self.saved:
            name = f"snapshot{len(self.saved)}"
            self.clone(name, database)
            self.saved[key] = (name, list(points))
