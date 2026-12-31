"""Static DuckDB to PostgreSQL review and reproducible staged transformations."""

import hashlib
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory

import yaml

from .case import identifier, require, unique
from .project import stage

TOKEN = re.compile(
    r"""--[^\n]*|/\*|\{\{.*?\}\}|\{%.*?%\}|\{\#.*?\#\}|'(?:''|[^'])*'|"(?:""|[^"])*"|(?P<tag>\$(?:[a-zA-Z_]\w*)?\$).*?(?P=tag)""",
    re.S,
)
REF = re.compile(r"""\{\{\s*ref\(\s*['"]([A-Za-z_]\w*)['"]\s*\)\s*\}\}""")
NAME = r"[a-z_]\w*(?:\.[a-z_]\w*)?"
RATIO = rf"(?<![\w.])({NAME})[ \t]*/[ \t]*({NAME})(?![\w.])"
INTERVAL = r"\binterval[ \t]+(\d+)[ \t]+(years?|months?|weeks?|days?|hours?|minutes?|seconds?)\b"
TRY = r"\btry_cast\(\s*(" + NAME + r")\s+as\s+(date|decimal\(\d+,\s*\d+\))\s*\)"
HINTS = {
    "interval": "Quote the interval value and unit.",
    "try_cast": "Validate text with pg_input_is_valid on PostgreSQL 16 before casting. Review rejected values.",
    "round_scale": "Review rounding of floating point inputs. The candidate rounds numeric then returns double precision.",
    "contract_double": "Use double precision in the PostgreSQL contract.",
    "division": "Check integer truncation and inferred output types. Explicit promotion can lose precision.",
    "qualify": "Move the window filter into a reviewed subquery.",
    "unsupported_cast": "Review this TRY_CAST manually.",
    "dynamic_ref": "Review dynamic or package references separately.",
}


def mask(source):
    """Preserve offsets while skipping strings, comments, and common template tags."""
    chars = list(source)
    refs = []
    pos = 0
    while m := TOKEN.search(source, pos):
        start, pos = m.span()
        if m[0] == "/*":
            depth = 1
            for mark in re.finditer(r"/\*|\*/", source[pos:]):
                depth += 1 if mark[0] == "/*" else -1
                if not depth:
                    pos += mark.end()
                    break
            require(depth == 0, "Unclosed SQL comment.")
        elif m[0].startswith("{{") and re.search(r"\bref\s*\(", m[0]):
            ref = REF.fullmatch(m[0])
            refs.append((start, ref[1] if ref else None))
        for i in range(start, pos):
            if chars[i] not in "\r\n":
                chars[i] = "~"
    return "".join(chars), refs


def edits(source, promote=False):
    text, refs = mask(source)
    options = re.I | re.ASCII
    for i, name in refs:
        if name is None:
            yield i, i, "dynamic_ref", None
    for m in re.finditer(INTERVAL, text, options):
        yield *m.span(), "interval", f"interval '{m[1]} {m[2].lower()}'"
    for m in re.finditer(r"\btry_cast\s*\(", text, options):
        cast = re.compile(TRY, options).match(text, m.start())
        if not cast:
            yield *m.span(), "unsupported_cast", None
            continue
        field, typ = cast.groups()
        yield (
            *cast.span(),
            "try_cast",
            f"case when pg_input_is_valid({field}::text, '{typ}') then cast({field} as {typ}) end",
        )
    for m in re.finditer(r"\bqualify\b", text, options):
        yield *m.span(), "qualify", None
    for m in re.finditer(r"\bround\(", text, options):
        depth = 1
        comma = None
        for j in range(m.end(), len(text)):
            ch = text[j]
            if ch == "(":
                depth += 1
            if ch == ")":
                depth -= 1
            if ch == "," and depth == 1:
                comma = j
            if depth == 0:
                if comma and re.fullmatch(r"\s*\d+\s*", text[comma + 1 : j]):
                    expr = text[m.end() : comma]
                    replacement = None
                    if "~" not in expr and not re.search(
                        r"::numeric\b|\bround\s*\(", expr, options
                    ):
                        replacement = (
                            f"round(({expr})::numeric,{text[comma + 1 : j]})::double precision"
                        )
                    yield m.start(), j + 1, "round_scale", replacement
                break
    for m in re.finditer(RATIO, text, options):
        # Limit automatic promotion to a complete ratio in a CASE arm or decimal cast.
        before, after = text[: m.start()], text[m.end() :]
        simple = (
            re.search(r"\bthen\s*$", before, options)
            and re.match(r"\s+(else|end|when)\b", after, options)
        ) or (
            re.search(r"\bcast\(\s*$", before, options)
            and re.match(r"\s+as\s+decimal\b", after, options)
        )
        replacement = f"cast({m[1]} as double precision) / {m[2]}" if promote and simple else None
        yield *m.span(), "division", replacement


def contracts(source, models):
    """Limit YAML edits to plain scalars in selected models' column contracts."""
    doc = yaml.compose(source, Loader=yaml.SafeLoader)

    def field(node, key):
        if isinstance(node, yaml.MappingNode):
            items = [v for k, v in node.value if k.value == key]
            require(len(items) <= 1, "Duplicate contract key.")
            return items[0] if items else None

    entries = field(doc, "models")
    if not isinstance(entries, yaml.SequenceNode):
        return
    for model in entries.value:
        name = field(model, "name")
        columns = field(model, "columns")
        if not name or name.value not in models or not isinstance(columns, yaml.SequenceNode):
            continue
        for column in columns.value:
            value = field(column, "data_type")
            if isinstance(value, yaml.ScalarNode) and value.value.lower() == "double":
                a, b = value.start_mark.index, value.end_mark.index
                require(
                    column.start_mark.index <= a < b <= column.end_mark.index
                    and source[a:b].lower() == "double",
                    "Review aliased or quoted column types manually.",
                )
                yield a, b, "contract_double", "double precision"


def analyze(folder, digest, model, promote=False):
    identifier(model)
    require(type(promote) is bool, "Invalid promotion mode.")
    config = yaml.safe_load((folder / "dbt_project.yml").read_text())
    roots = [folder / p for p in config.get("model-paths", ["models"])]
    files = sorted(
        {
            p
            for root in roots
            for p in root.rglob("*")
            if p.is_file() and p.suffix.lower() in {".sql", ".yml", ".yaml"}
        }
    )
    sources = {p: p.read_bytes().decode("utf-8") for p in files}
    sql = {p.stem: p for p in files if p.suffix.lower() == ".sql"}
    require(
        model in sql and len(sql) == sum(p.suffix.lower() == ".sql" for p in files),
        "Missing or ambiguous model file.",
    )
    pending = [model]
    selected = set()
    while pending:
        name = pending.pop()
        if name in selected:
            continue
        selected.add(name)
        pending.extend(r for _, r in mask(sources[sql[name]])[1] if r in sql)
    findings = []
    changes = {}
    for path, s in sources.items():
        if path in sql.values():
            if path.stem not in selected:
                continue
            rows = edits(s, promote)
        else:
            rows = contracts(s, selected)
        applied = []
        for start, end, rule, replacement in sorted(rows, key=lambda x: x[0]):
            if replacement is not None and applied and start < applied[-1][1]:
                replacement = None
            if replacement is not None:
                applied.append((start, end, replacement))
            findings.append(
                dict(
                    resource=path.relative_to(folder).as_posix(),
                    line=s.count("\n", 0, start) + 1,
                    rule=rule,
                    action="candidate" if replacement else "review",
                    guidance=HINTS[rule],
                )
            )
        if applied:
            for a, b, replacement in reversed(applied):
                s = s[:a] + replacement + s[b:]
            changes[path] = s.encode()
    return dict(
        format="batchrift.port/1",
        project_sha256=digest,
        model=model,
        models=sorted(selected),
        promote_division=promote,
        findings=findings,
        outputs={
            p.relative_to(folder).as_posix(): hashlib.sha256(data).hexdigest()
            for p, data in changes.items()
        },
    ), changes


def scan(args):
    with TemporaryDirectory() as tmp:
        folder = Path(tmp) / "project"
        _, digest, _ = stage(args.project.resolve(), folder)
        return analyze(folder, digest, args.model, args.promote_division)[0]


def load_plan(path):
    data = json.loads(path.read_text(encoding="utf8"), object_pairs_hook=unique)
    require(data["format"] == "batchrift.port/1", "Expected a compatibility plan.")
    return data


def apply(folder, digest, model, plan):
    expected, changes = analyze(folder, digest, model, plan["promote_division"])
    require(expected == plan and changes, "Empty, stale or modified compatibility plan.")
    for path, data in changes.items():
        path.write_bytes(data)
    with TemporaryDirectory() as tmp:
        return stage(folder, Path(tmp) / "reviewed")[1]
