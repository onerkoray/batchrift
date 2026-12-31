"""Opt-in, pinned Linux x86-64 PostgreSQL binaries for disposable test jobs."""

import argparse
import hashlib
import platform
import subprocess
import tarfile
import urllib.request
from pathlib import Path
from tempfile import TemporaryDirectory

PACKAGES = {
    16: ("16.16.0-beta.19", "33382bdef1076290dd1213b7b66711c9dddb7ccaba5ed78eead0a967e9dd43d1"),
    17: ("17.12.0-beta.19", "f9d4f8a45653a6cbebc1f988fcb0f07861723ce76908121bb5ad619ec7269ec9"),
    18: ("18.7.0-beta.19", "0b7fc353709292f0b24548caf18fc98af0642efdc79ccedd5393c938a1439351"),
}


def install(major, dest, archive=None):
    if platform.system() != "Linux" or platform.machine() != "x86_64" or dest.exists():
        raise SystemExit("Choose an unused directory on Linux x86-64.")
    version, expected = PACKAGES[major]
    with TemporaryDirectory() as tmp:
        if archive is None:
            url = (
                f"https://registry.npmjs.org/@embedded-postgres/linux-x64/-/linux-x64-{version}.tgz"
            )
            archive = Path(tmp) / "runtime.tgz"
            with urllib.request.urlopen(url, timeout=90) as response:
                archive.write_bytes(response.read(40000000))
        with archive.open("rb") as source:
            if hashlib.file_digest(source, "sha256").hexdigest() != expected:
                raise SystemExit("Unexpected test archive.")
            source.seek(0)
            with tarfile.open(fileobj=source, mode="r:gz") as packages:
                if any(not (entry.isfile() or entry.isdir()) for entry in packages):
                    raise SystemExit("Only regular files and directories are expected.")
                packages.extractall(dest, filter="data")
    native = dest / "package/native"
    for pattern in ("libicu*.so.60.2", "libpq.so.5.*"):
        for lib in (native / "lib").glob(pattern):
            lib.with_suffix("").symlink_to(lib.name)
    for tool in ("initdb", "postgres"):
        actual = subprocess.check_output([native / "bin" / tool, "--version"], text=True)
        if f"PostgreSQL) {major}." not in actual:
            raise SystemExit("Version mismatch.")
    print(native.resolve() / "bin")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("major", type=int, choices=sorted(PACKAGES))
    parser.add_argument("destination", type=Path)
    parser.add_argument("--archive", type=Path)
    args = parser.parse_args()
    install(args.major, args.destination, args.archive)
