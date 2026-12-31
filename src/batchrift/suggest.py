"""Derive restricted SQL candidates. Reconstruct the change before any replay."""

import datetime as dt
import hashlib
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from sqlparse import lexer, tokens

from .case import identifier, load_case, require, unique
from .export import read
from .project import stage

WINDOW = r"\bmax\(\s*[A-Za-z_]\w*\s*\)\s*-\s*interval\s+(?P<quote>'?)(?P<size>[0-9]{1,5})\s+(?P<unit>days?|hours?|minutes?)(?P=quote)(?![\w'])"
RANK = r"^[ \t]*qualify[ \t]+row_number\(\)[ \t]+over[ \t]*\([ \t]*order by [A-Za-z_]\w* desc[ \t]*\)[ \t]*=[ \t]*1[ \t]*$"
CURSOR = r"^[ \t]*where[ \t]+(?P<left>[A-Za-z_]\w*)\s*>\s*\(select max\((?P=left)\) from \{\{ this \}\}\)[ \t]*$"


def matches(text, pattern):
    masked = []
    start = 0
    for kind, part in lexer.tokenize(text):
        if kind in tokens.Comment or kind in tokens.Literal.String:
            masked.append((start, start + len(part)))
        start += len(part)
    masked.extend(m.span() for m in re.finditer(r"\{#.*?#\}|\{\%.*?\%\}|\{\{.*?\}\}", text, re.S))
    return [
        m
        for m in re.finditer(pattern, text, re.I | re.M | re.ASCII)
        if not any(a <= m.start() < b for a, b in masked)
    ]


def observed_window(cfg, field, unit):
    """Compute a ceiling on cross-step lateness from explicit append-only inputs."""
    parts = field.split(".")
    require(len(parts) == 3 and all(identifier(k) for k in parts), "Use schema.table.column.")
    name, column = ".".join(parts[:2]), parts[-1]
    spec = cfg["relations"].get(name)
    require(
        spec
        and spec["mode"] == "append"
        and spec["columns"].get(column) in {"TIMESTAMP", "DATE", "TIMESTAMPTZ"},
        "Choose an append-only date or timestamp column.",
    )
    index = list(spec["columns"]).index(column)
    latest = None
    lag = dt.timedelta()
    for step in cfg["steps"]:
        values = []
        for row in step.get(name, []):
            require(isinstance(row[index], str), "Expected non-null ISO time values.")
            stamp = dt.datetime.fromisoformat(row[index])
            require(
                (stamp.tzinfo is not None) == (spec["columns"][column] == "TIMESTAMPTZ"),
                "Use explicit offsets only for TIMESTAMPTZ.",
            )
            values.append(stamp)
        if values:
            if latest is not None:
                lag = max(lag, latest - min(values))
            latest = max([*values, latest] if latest is not None else values)
    size = dt.timedelta(**{unit.lower().rstrip("s") + "s": 1})
    return -(-lag // size)


def change(text, rule, cursor=None, cfg=None, field=None):
    require(
        field is None or (rule == "bounded_lookback" and cfg is not None),
        "A measured window requires a bounded lookback and a case.",
    )
    require(
        rule in {"bounded_lookback", "qualify_row_number", "strict_max_filter"},
        "No supported SQL candidate.",
    )
    pattern = {"bounded_lookback": WINDOW, "qualify_row_number": RANK, "strict_max_filter": CURSOR}[
        rule
    ]
    found = matches(text, pattern)
    require(len(found) == 1, "Expected exactly one supported SQL expression.")
    m = found[0]
    a, b = m.span()
    old = m[0].strip()
    if rule == "bounded_lookback":
        require(cursor is None and 0 < int(m["size"]) < 99999, "Invalid interval or cursor.")
        quantity = int(m["size"]) + 1 if field is None else observed_window(cfg, field, m["unit"])
        require(int(m["size"]) < quantity <= 99999, "No supported wider window was observed.")
        replacement = text[a : m.start("size")] + str(quantity) + text[m.end("size") : b]
        warning = "One additional interval unit is a probe. Check late-arrival guarantees and recomputation cost."
        if field:
            warning = "Observed cross-step lag rounded up to the SQL unit. Verify cursor mapping, inclusivity, time zones and future arrival guarantees."
    elif rule == "qualify_row_number":
        require(cursor is None, "A cursor is not applicable.")
        replacement = ""
        warning = (
            "Remove ranking only if all rows are additive changes. Recheck duplicate handling."
        )
    else:
        require(
            cursor and identifier(cursor).lower() != m["left"].lower(),
            "Supply a distinct monotonic --cursor column.",
        )
        replacement = (
            m[0][: len(m[0]) - len(m[0].lstrip())]
            + f"where {cursor} > (select max({cursor}) from {{{{ this }}}})"
        )
        warning = "The replacement cursor must increase strictly with ingestion and exist in both relations."
    return text[:a] + replacement + text[b:], dict(
        line=text.count("\n", 0, a) + 1, before=old, after=replacement.strip(), review=warning
    )


def candidate(folder, model, case_digest, project_digest, rule, cursor=None, cfg=None, field=None):
    identifier(model)
    matches = list(folder.rglob(model + ".sql"))
    require(len(matches) == 1, "Expected one matching staged SQL file.")
    path = matches[0]
    raw = path.read_bytes()
    sql, details = change(raw.decode("utf-8").replace("\r\n", "\n"), rule, cursor, cfg, field)
    if b"\r\n" in raw:
        sql = sql.replace("\n", "\r\n")
    report = dict(
        format="batchrift.suggestion/1",
        model=model,
        case_sha256=case_digest,
        project_sha256=project_digest,
        rule=rule,
        cursor=cursor,
        original_sql_sha256=hashlib.sha256(raw).hexdigest(),
        candidate_sql_sha256=hashlib.sha256(sql.encode()).hexdigest(),
        **details,
    )
    if field is not None:
        report.update(format="batchrift.suggestion/2", derive_from=field)
    return report, path, sql


def suggest(args):
    d = read(args.report)
    require(
        d["target_verdict"] in ("sensitive", "mismatch")
        and d["diagnosis"]["status"] == "hypothesis",
        "Use a check with an actionable target hypothesis.",
    )
    require(bool(args.case) == bool(args.derive_from), "Supply both --case and --derive-from.")
    cfg = None
    if args.case:
        cfg, _ = load_case(args.case, args.project)
        require(cfg["digest"] == d["case_sha256"], "Case has changed.")
    with TemporaryDirectory() as tmp:
        folder = Path(tmp) / "staged"
        _, digest, _ = stage(args.project.resolve(), folder)
        require(digest == d["project_sha256"], "Project bytes have changed.")
        return candidate(
            folder,
            d["model"],
            d["case_sha256"],
            digest,
            d["diagnosis"]["pattern"],
            args.cursor,
            cfg,
            args.derive_from,
        )[0]


def apply_candidate(folder, cfg, digest, proposal):
    expected, path, sql = candidate(
        folder,
        cfg["model"],
        cfg["digest"],
        digest,
        proposal["rule"],
        proposal.get("cursor"),
        cfg,
        proposal.get("derive_from"),
    )
    require(expected == proposal, "Proposal differs from the local case or project.")
    path.write_bytes(sql.encode())


def load(path):
    data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)
    require(
        data["format"] in {"batchrift.suggestion/1", "batchrift.suggestion/2"},
        "Expected a suggestion.",
    )
    return data
