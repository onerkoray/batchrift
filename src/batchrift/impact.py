"""Calculate project-local impact from one or two dbt manifests without running SQL."""

import json
from collections import defaultdict, deque
from pathlib import PurePosixPath

from .case import identifier, load_case, require, unique

GLOBAL = {
    "dbt_project.yml",
    "packages.yml",
    "dependencies.yml",
    "package-lock.yml",
    "profiles.yml",
    "selectors.yml",
    "vars.yml",
}


def relative(value):
    require(
        isinstance(value, str) and value and "\n" not in value and ":" not in value,
        "Use project-relative paths.",
    )
    p = PurePosixPath(value.replace("\\", "/"))
    require(not p.is_absolute() and p.parts and ".." not in p.parts, "Unsafe resource path.")
    return p.as_posix()


def read(path):
    return json.loads(path.read_text(encoding="utf8"), object_pairs_hook=unique)


def resources(manifest):
    output = {}
    for section in (
        "nodes",
        "sources",
        "macros",
        "exposures",
        "metrics",
        "semantic_models",
        "saved_queries",
        "unit_tests",
    ):
        for uid, node in manifest.get(section, {}).items():
            require(
                uid == node["unique_id"] and uid not in output, "Invalid or duplicate resource ID."
            )
            output[uid] = node
    return output


def parents(node):
    deps = node.get("depends_on", {})
    return set(deps.get("nodes", [])) | set(deps.get("macros", []))


def walk(roots, children):
    distance = dict.fromkeys(roots, 0)
    todo = deque(roots)
    while todo:
        current = todo.popleft()
        for child in children.get(current, ()):
            if child not in distance:
                distance[child] = distance[current] + 1
                todo.append(child)
    return distance


def determine(manifest, changes, base=None):
    project = identifier(manifest["metadata"]["project_name"])
    current = resources(manifest)
    require(changes or base is not None, "Provide changed paths or a baseline manifest.")
    versions = [current]
    roots = set()
    if base is not None:
        require(base["metadata"]["project_name"] == project, "Different dbt projects.")
        previous = resources(base)
        versions.append(previous)
        roots.update(current.keys() ^ previous.keys())
        fields = (
            "raw_code",
            "macro_sql",
            "checksum",
            "config",
            "columns",
            "original_file_path",
            "relation_name",
            "description",
            "arguments",
            "source_name",
            "identifier",
            "database",
            "schema",
            "alias",
            "version",
        )
        for uid in current.keys() & previous.keys():
            a, b = current[uid], previous[uid]
            if parents(a) != parents(b) or any(a.get(k) != b.get(k) for k in fields):
                roots.add(uid)
    paths = defaultdict(set)
    children = defaultdict(set)
    for nodes in versions:
        for uid, node in nodes.items():
            for parent in parents(node):
                children[parent].add(uid)
            if node["package_name"] != project:
                continue
            for path in (node.get("original_file_path"), node.get("patch_path")):
                if path:
                    paths[relative(path.split("://", 1)[-1])].add(uid)
    fallback = False
    for value in changes:
        path = relative(value)
        if path in GLOBAL or path not in paths:
            fallback = True
        roots.update(paths.get(path, ()))
    targets = {
        k: v
        for k, v in current.items()
        if v["resource_type"] == "model" and v["package_name"] == project
    }
    require(targets, "No current project models.")
    if fallback:
        roots.update(targets)
    affected = walk(roots, children)
    selected = sorted(targets.keys() & affected.keys())
    names = [identifier(targets[k]["name"]) for k in selected]
    incremental = sorted(
        identifier(targets[k]["name"])
        for k in selected
        if targets[k]["config"].get("materialized") == "incremental"
    )
    require(len(set(names)) == len(names), "Versioned model selection requires review.")
    return dict(
        format="batchrift.impact/1",
        project=project,
        total_models=len(targets),
        direct_resources=len(roots),
        changed_paths=len(set(changes)),
        fallback_all=fallback,
        selected_models=sorted(names),
        incremental_models=incremental,
        downstream_tests=sum(
            v["resource_type"] in {"test", "unit_test"}
            and v["package_name"] == project
            and k in affected
            for k, v in current.items()
        ),
        removed_resources=len(roots - current.keys()),
        max_depth=max((affected[k] for k in selected), default=0),
    )


def select_cases(result, folder):
    require(folder.is_dir() and not folder.is_symlink(), "Use a directory of reviewed case files.")
    wanted = set(result["incremental_models"])
    covered = set()
    selected = []
    registry = {}
    for p in sorted(folder.rglob("*.json")):
        require(
            not p.is_symlink() and p.resolve().is_relative_to(folder.resolve()),
            "Invalid case resource.",
        )
        case, _ = load_case(p, require_project=False, allow_files=True)
        require(
            isinstance(case, dict) and "relations" in case and "steps" in case,
            "Expected only dbt case JSON files.",
        )
        name = identifier(case["model"])
        if name in wanted:
            selected.append(relative(p.relative_to(folder).as_posix()))
            registry[selected[-1]] = (name, case["digest"])
            covered.add(name)
    result.update(selected_cases=selected, uncovered=sorted(wanted - covered))
    return registry


def run(args):
    result = determine(read(args.manifest), args.changed, read(args.base) if args.base else None)
    require(not args.require_coverage or args.cases_dir, "Coverage requires a case directory.")
    if args.cases_dir:
        select_cases(result, args.cases_dir)
        if args.require_coverage:
            result["decision"] = "block" if result["uncovered"] else "pass"
    return result
