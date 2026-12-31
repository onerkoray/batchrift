"""Generate CycloneDX 1.6 for the installed, pinned runtime including the PostgreSQL extra."""

import argparse
import json
from importlib.metadata import distribution
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name
from packaging.version import Version

ROOT = Path(__file__).resolve().parents[1]


def inventory():
    pinned = {"batchrift": "1.0.0"}
    for path in ("requirements.txt", "requirements-postgres.txt"):
        for line in (ROOT / path).read_text().splitlines():
            if not line.strip() or line.startswith(("#", "-r ")):
                continue
            name, version = line.strip().split("==")
            key = canonicalize_name(name)
            if key in pinned:
                raise ValueError("Duplicate inventory entry.")
            pinned[key] = version
    return pinned


def build():
    installed = inventory()
    components = {}
    dependencies = []

    def purl(name):
        return f"pkg:pypi/{name}@{installed[name]}"

    for name, version in sorted(installed.items()):
        dist = distribution(name)
        if Version(dist.version) != Version(version):
            raise ValueError(f"Unexpected installed version for {name}")
        ref = purl(name)
        component = {
            "type": "application" if name == "batchrift" else "library",
            "name": name,
            "version": version,
            "purl": ref,
            "bom-ref": ref,
        }
        if name == "batchrift":
            component["licenses"] = [{"license": {"id": "Apache-2.0"}}]
        components[name] = component
        edges = set()
        for declaration in dist.requires or []:
            requirement = Requirement(declaration)
            extras = ("", "postgres") if name == "batchrift" else ("",)
            if requirement.marker and not any(
                requirement.marker.evaluate({"extra": value}) for value in extras
            ):
                continue
            target = canonicalize_name(requirement.name)
            if target not in installed or not requirement.specifier.contains(
                installed[target], prereleases=True
            ):
                raise ValueError(f"Missing or incompatible dependency of {name} on {target}")
            edges.add(purl(target))
        dependencies.append({"ref": ref, "dependsOn": sorted(edges)})
    return {
        "$schema": "http://cyclonedx.org/schema/bom-1.6.schema.json",
        "bomFormat": "CycloneDX",
        "specVersion": "1.6",
        "version": 1,
        "metadata": {"component": components.pop("batchrift")},
        "components": list(components.values()),
        "dependencies": dependencies,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    a = p.parse_args()
    data = build()
    with a.output.open("x", encoding="utf8") as f:
        json.dump(data, f, indent=2)
        f.write("\n")
    print(f"PASS {len(data['components'])} pinned libraries plus application")
