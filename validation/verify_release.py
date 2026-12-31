"""Check an extracted BatchRift release against its local file manifest."""

import hashlib
import re
import tarfile
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]


def check(ok):
    if not ok:
        raise SystemExit("Release verification failed. Obtain a fresh archive.")


def main():
    manifest = ROOT / "SHA256SUMS"
    check(manifest.is_file() and not manifest.is_symlink())
    entries = {}
    for line in manifest.read_text(encoding="utf-8").splitlines():
        value, sep, name = line.partition("  ")
        path = PurePosixPath(name)
        check(sep and re.fullmatch("[a-f0-9]{64}", value) and name not in entries)
        check(
            path.parts
            and not path.is_absolute()
            and str(path) == name
            and ".." not in path.parts
            and ":" not in name
            and "\\" not in name
        )
        local = ROOT.joinpath(*path.parts)
        check(local.resolve() == local and local.is_file())
        with local.open("rb") as handle:
            check(hashlib.file_digest(handle, "sha256").hexdigest() == value)
        entries[name] = value
    sources = {n for n in entries if n.startswith("src/batchrift/") and n.endswith(".py")}
    check("src/batchrift/worker.py" in sources)
    wheel = "dist/batchrift-1.0.0-py3-none-any.whl"
    archive = "dist/batchrift-1.0.0.tar.gz"
    check(wheel in entries and archive in entries)
    with zipfile.ZipFile(ROOT / wheel) as z:
        check(z.testzip() is None and len(z.namelist()) == len(set(z.namelist())))
        check({"src/" + n for n in z.namelist() if n.endswith(".py")} == sources)
        check(
            hashlib.sha256(z.read("batchrift/report.html")).hexdigest()
            == entries["src/batchrift/report.html"]
        )
        check(
            hashlib.sha256(z.read("batchrift/history.html")).hexdigest()
            == entries["src/batchrift/history.html"]
        )
        check(
            hashlib.sha256(z.read("batchrift/portfolio.html")).hexdigest()
            == entries["src/batchrift/portfolio.html"]
        )
        check(
            hashlib.sha256(z.read("batchrift/regressions.html")).hexdigest()
            == entries["src/batchrift/regressions.html"]
        )
        for name in sources:
            check(hashlib.sha256(z.read(name[4:])).hexdigest() == entries[name])
    with tarfile.open(ROOT / archive) as t:
        for name, expected in entries.items():
            if name.startswith(
                (
                    "src/",
                    "validation/",
                    "docs/",
                    "evidence/",
                    "tests/",
                    "examples/",
                    "site/",
                    ".github/workflows/",
                )
            ) or name in {"action.yml", "README.md", "pyproject.toml"}:
                file = t.extractfile("batchrift-1.0.0/" + name)
                check(file and hashlib.sha256(file.read()).hexdigest() == expected)
    from sign10 import verify

    fingerprint = verify(ROOT / "dist")
    print(
        "PASS local Ed25519 signature | compare public key with an independent fingerprint",
        fingerprint,
    )
    print(
        f"PASS {len(entries)} listed files and {len(sources)} Python modules across both distributions"
    )


if __name__ == "__main__":
    main()
