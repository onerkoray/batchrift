"""Derive a bounded lookback from one failing case, then freeze it before replay."""

import datetime as dt
import json
from argparse import Namespace
from pathlib import Path
from tempfile import TemporaryDirectory

from .case import load_case, require
from .gate import checked
from .matrix import execute
from .project import stage
from .stream import identical
from .suggest import candidate, observed_window


def timestamps(cfg, field):
    observed_window(cfg, field, "days")
    name, col = field.rsplit(".", 1)
    columns = cfg["relations"][name]["columns"]
    index = list(columns).index(col)
    values = set()
    for step in cfg["steps"]:
        for row in step.get(name, []):
            moment = dt.datetime.fromisoformat(row[index])
            if columns[col] == "DATE":
                require(row[index] == moment.date().isoformat(), "Use ISO dates for DATE fields.")
                moment = moment.date()
            values.add(moment)
    require(values, "The timestamp field has no observations.")
    return values


def split(cases, field):
    require(2 <= len(cases) <= 9, "Use one to eight holdouts.")
    train = cases[0]
    seen = set()
    for cfg in cases:
        require(
            all(cfg[k] == train[k] for k in ("model", "relations", "key", "ignore", "vars")),
            "Holdout contract differs.",
        )
        stamps = timestamps(cfg, field)
        require(seen.isdisjoint(stamps), "Timestamps overlap across cases.")
        seen.update(stamps)


def assess(pairs):
    require(2 <= len(pairs) <= 9, "Incomplete repair replay.")
    reasons = []
    seen = set()
    for index, pair in enumerate(pairs):
        a, b = pair["original"], pair["candidate"]
        checked(a)
        checked(b)
        require(
            type(pair["same_references"]) is bool
            and a["case_sha256"] not in seen
            and "candidate" not in a
            and b.get("candidate")
            and set(a["engines"]) == set(b["engines"]) == {"duckdb"}
            and (
                index > 0
                or (
                    a["verdict"] != "stable"
                    and a["diagnosis"].get("hypothesis") == "bounded_lookback"
                )
            )
            and a["model"] == pairs[0]["original"]["model"]
            and all(
                a[k] == b[k]
                for k in ("model", "case_sha256", "project_sha256", "tasks", "versions", "workers")
            )
            and b["candidate"] == pairs[0]["candidate"]["candidate"]
            and b["project_sha256"] == pairs[0]["candidate"]["project_sha256"],
            "Inconsistent candidate replay.",
        )
        seen.add(a["case_sha256"])
        if not pair["same_references"]:
            reasons.append(f"reference_changed_{index}")
        if b["verdict"] != "stable":
            reasons.append(f"candidate_failed_{index}")
    if not any(p["original"]["verdict"] != "stable" for p in pairs[1:]):
        reasons.append("no_failing_holdout")
    return reasons


def run(args):
    require(1 <= len(args.holdout) <= 8, "Use one to eight holdouts.")
    dest = args.proposal_out
    require(
        not dest or (not dest.exists() and (not args.out or args.out.resolve() != dest.resolve())),
        "Choose a new proposal path.",
    )
    paths = [args.case, *args.holdout]
    cases = [load_case(path, args.project)[0] for path in paths]
    split(cases, args.derive_from)
    pairs = []
    with TemporaryDirectory() as directory:
        root = Path(directory)
        folder = root / "project"
        _, digest, _ = stage(args.project.resolve(), folder)
        for i, (path, cfg) in enumerate(zip(paths, cases, strict=True)):
            with TemporaryDirectory(dir=root) as scratch:
                settings = Namespace(
                    case=path,
                    project=args.project,
                    engine="duckdb",
                    jobs=2,
                    timeout=args.timeout,
                    stream=True,
                    explain=True,
                    profile_run=True,
                    reuse_prefixes=False,
                    chunk_rows=8192,
                    budget=None,
                    seed=None,
                    debug=args.debug,
                    pg_major=None,
                    port_plan=None,
                    proposal=None,
                    postgres_project=None,
                )
                left, right = [], []
                original = execute(settings, scratch, references=left)
                require(
                    original["case_sha256"] == cfg["digest"]
                    and original["project_sha256"] == digest,
                    "Training or holdout source changed.",
                )
                if i == 0:
                    require(
                        original["diagnosis"].get("hypothesis") == "bounded_lookback",
                        "A measured lookback hypothesis is required.",
                    )
                    proposal, target, sql = candidate(
                        folder,
                        cfg["model"],
                        cfg["digest"],
                        digest,
                        "bounded_lookback",
                        cfg=cfg,
                        field=args.derive_from,
                    )
                    target.write_bytes(sql.encode())
                settings.project = folder
                trial = execute(settings, scratch, references=right)
                if i == 0:
                    variant = trial["project_sha256"]
                require(
                    variant == trial["project_sha256"] and variant != digest,
                    "Candidate project changed.",
                )
                trial.update(project_sha256=digest, candidate=proposal["candidate_sql_sha256"])
                require(
                    left and len(left) == sum(t["refresh"] for t in original["tasks"]),
                    "Missing references.",
                )
                same = all(identical(a, b) for a, b in zip(left, right, strict=True))
                pairs.append(dict(original=original, candidate=trial, same_references=same))
    reasons = assess(pairs)
    if dest and not reasons:
        with dest.open("x", encoding="utf8") as f:
            json.dump(proposal, f, indent=2)
            f.write("\n")
    return dict(
        format="batchrift.repair/1",
        model=proposal["model"],
        training_sha256=cases[0]["digest"],
        candidate_sql_sha256=proposal["candidate_sql_sha256"],
        candidate_project_sha256=variant,
        rule=proposal["rule"],
        field=args.derive_from,
        edit=dict(line=proposal["line"], before=proposal["before"], after=proposal["after"]),
        pairs=pairs,
        reasons=reasons,
        decision="block" if reasons else "pass",
    )
