"""Stage only local dbt resources. Project code must be trusted."""

import re
import shutil
from hashlib import sha256
from pathlib import Path

import yaml
from packaging.specifiers import SpecifierSet

from .case import identifier, require

RESOURCE_PATHS = {
    "model-paths": "models",
    "macro-paths": "macros",
    "seed-paths": "seeds",
    "snapshot-paths": "snapshots",
    "test-paths": "tests",
    "analysis-paths": "analyses",
}


def resources(source, dest):
    config = source / "dbt_project.yml"
    require(not config.is_symlink(), "Symlinked configuration is unsupported.")
    doc = yaml.safe_load(config.read_text(encoding="utf-8"))
    require(isinstance(doc, dict), "Invalid dbt project.")
    package = identifier(doc.get("name"))
    require(
        not (doc.get("on-run-start") or doc.get("on-run-end")), "Project run hooks are unsupported."
    )
    require(
        doc.get("target-path", "target") == "target" and doc.get("log-path", "logs") == "logs",
        "Use standard dbt target and log paths.",
    )
    paths = {config}
    for key, default in RESOURCE_PATHS.items():
        roots = doc.get(key, [default])
        require(isinstance(roots, list), "Invalid dbt resource paths.")
        for folder in roots:
            require(
                isinstance(folder, str)
                and folder
                and not Path(folder).is_absolute()
                and ".." not in Path(folder).parts
                and Path(folder) != Path("."),
                "Use relative dbt resource directories.",
            )
            root = source / folder
            require(
                root.resolve() == root and root.resolve().is_relative_to(source),
                "Symlinked resource paths are unsupported.",
            )
            for f in root.rglob("*"):
                require(not f.is_symlink(), "Symlinked dbt resources are unsupported.")
                if not f.is_file() or any(p.startswith(".") for p in f.relative_to(source).parts):
                    continue
                require(f.suffix.lower() != ".py", "Python dbt models are unsupported.")
                if f.suffix.lower() in {
                    ".sql",
                    ".yml",
                    ".yaml",
                    ".csv",
                    ".md",
                } and f.name.lower() not in {"profiles.yml", "profiles.yaml"}:
                    paths.add(f)
    digest = sha256()
    for file in sorted(paths):
        relative = file.relative_to(source)
        target = dest / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(file, target)
        digest.update(relative.as_posix().encode() + b"\0" + sha256(target.read_bytes()).digest())
    return package, digest.hexdigest()


def safe_dir(parent, name):
    require(
        isinstance(name, str)
        and name
        and not Path(name).is_absolute()
        and ".." not in Path(name).parts
        and Path(name) != Path("."),
        "Use a relative directory inside the project.",
    )
    folder = parent / name
    require(
        folder.resolve() == folder and folder.is_relative_to(parent),
        "Untrusted or symlinked package directory.",
    )
    return folder


def read_yaml(path):
    require(path.is_file() and not path.is_symlink(), "Missing or linked package metadata.")
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    require(isinstance(data, dict), "Invalid package metadata.")
    return data


def stage(source, dest, pins=None):
    """Copy a reviewed project and its offline dependencies, without running dbt deps."""
    name, project_hash = resources(source, dest)
    doc = read_yaml(source / "dbt_project.yml")
    manifests = [source / f for f in ("packages.yml", "dependencies.yml") if (source / f).exists()]
    if not manifests:
        require(not pins, "Package pins supplied without a manifest.")
        return name, project_hash, []
    require(len(manifests) == 1, "Use only one package manifest.")
    manifest = manifests[0]
    data = read_yaml(manifest)
    deps = data.get("packages")
    require(
        isinstance(deps, list) and deps and set(data) == {"packages"},
        "Expected a package list without cross-project dependencies.",
    )
    lock = source / "package-lock.yml"
    locked = read_yaml(lock).get("packages") if lock.exists() else []
    require(isinstance(locked, list), "Invalid dependency lock.")
    install = doc.get("packages-install-path", "dbt_packages")
    tree = safe_dir(source, install)
    target = safe_dir(dest, install)
    inventory = {}
    dependencies = {}
    declarations = set()
    digest = sha256(bytes.fromhex(project_hash))
    for f in [manifest] + ([lock] if lock.exists() else []):
        shutil.copyfile(f, dest / f.name)
        digest.update(f.name.encode() + sha256(f.read_bytes()).digest())

    def add(kind, folder, version=None, expected=None):
        require(
            folder.is_dir(),
            "Missing installed package. Prepare reviewed dependencies before checking.",
        )
        cfg = read_yaml(folder / "dbt_project.yml")
        pkg = identifier(cfg.get("name"))
        require(
            pkg != name and pkg not in inventory and (not expected or expected == pkg),
            "Duplicate or mismatched dependency name.",
        )
        nested = [folder / f for f in ("packages.yml", "dependencies.yml") if (folder / f).exists()]
        require(len(nested) <= 1, "Competing nested manifests.")
        dependencies[pkg] = []
        if nested:
            declarations = read_yaml(nested[0])
            require(
                set(declarations) == {"packages"} and isinstance(declarations["packages"], list),
                "Invalid nested manifest.",
            )
            for item in declarations["packages"]:
                require(
                    isinstance(item, dict)
                    and isinstance(item.get("package"), str)
                    and set(item) <= {"package", "version", "install_prerelease"},
                    "Only registry references are supported inside packages.",
                )
                dependencies[pkg].append((item["package"], item.get("version")))
            digest.update(sha256(nested[0].read_bytes()).digest())
        _, fingerprint = resources(folder, target / pkg)
        inventory[pkg] = {
            "name": pkg,
            "kind": kind,
            "locked_version": version,
            "sha256": fingerprint,
        }
        digest.update(pkg.encode() + b"\0" + bytes.fromhex(fingerprint))

    local = []
    registry = {}
    for d in deps:
        require(isinstance(d, dict), "Invalid package declaration.")
        if set(d) == {"local"}:
            folder = safe_dir(source, d["local"])
            local.append(folder)
            declarations.add(("local", d["local"]))
        else:
            require(
                set(d) <= {"package", "version", "install_prerelease"}
                and isinstance(d.get("package"), str),
                "Use registry or local package declarations.",
            )
            registry[d["package"]] = d.get("version")
            declarations.add(("package", d["package"]))
    require(len(declarations) == len(deps), "Duplicate package declaration.")
    for folder in local:
        add("local", folder)
    resolved = {}
    for entry in locked:
        require(isinstance(entry, dict), "Invalid lock entry.")
        if "local" in entry:
            require(("local", entry["local"]) in declarations, "Unresolved local dependency.")
            continue
        ref = entry.get("package")
        require(
            isinstance(ref, str) and ref not in resolved,
            "Unsupported or duplicate locked dependency.",
        )
        pkg = identifier(entry.get("name", ref.split("/")[-1]))
        version = entry.get("version")

        require(
            isinstance(version, str)
            and re.fullmatch(r"\d+\.\d+\.\d+(?:[-+][A-Za-z0-9.-]+)?", version),
            "Registry dependencies require exact locked versions.",
        )
        resolved[ref] = (pkg, version)
        add("registry", safe_dir(tree, pkg), version, pkg)
    # Walk only the dependencies reachable from the root manifest.
    pending = list(registry.items())
    for record in inventory.values():
        if record["kind"] == "local":
            pending.extend(dependencies[record["name"]])
    visited = set()
    while pending:
        ref, requested = pending.pop()
        require(ref in resolved, "Registry packages require a matching package-lock.yml.")
        pkg, version = resolved[ref]
        if requested is not None:
            terms = requested if isinstance(requested, list) else [requested]
            require(
                terms and all(isinstance(t, str) and t.strip() for t in terms),
                "Invalid package constraint.",
            )

            def spec(t):
                t = t.strip()
                if t[0].isdigit():
                    return "==" + t
                return "=" + t if t.startswith("=") and not t.startswith("==") else t

            require(
                version in SpecifierSet(",".join(spec(t) for t in terms)),
                "Manifest and locked version disagree.",
            )
        if ref not in visited:
            visited.add(ref)
            pending.extend(dependencies[pkg])
    require(visited == set(resolved), "Unused dependency in lock file.")
    if pins is not None:
        require(
            pins == {k: v["sha256"] for k, v in inventory.items()},
            "Package content pins do not match the staged dependencies.",
        )
    return name, digest.hexdigest(), [inventory[k] for k in sorted(inventory)]
