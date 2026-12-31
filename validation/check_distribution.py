"""Inspect both Python archives before any release credentials are available."""

import hashlib
import html
import io
import re
import sys
import tarfile
import zipfile
from pathlib import Path, PurePosixPath
from urllib.parse import unquote

# The 1.0.0 recovery run predates public packaging. Bind the runtime and
# supervisor separately so changes to publishing metadata do not hide drift.
RUNTIME = "c3f39bd3286236ab105fc595168a0c7c0c1c4f6af075b1fe3ab135fe3e44b500"
SUPERVISOR = "76e77b43cd9f0fe013caa18e4a2a44a465303b95fd7db87199d2e3572fdbc789"
EVIDENCE = "9325d72832fa609850838908099823b4bf965c0df7b68c727322b78c0cffc328"
EMAIL = re.compile(r"[\w.%+-]+@[a-z0-9.-]+\.[a-z]{2,}\b", re.I)
PRIVATE = re.compile(
    r"(?i)(?:[a-z]:[\\/][\w.-]+[\\/]|/(?:users|home|root|workspace|mnt|tmp|private/var|"
    r"var/folders)/|(?:appdata|userprofile)[\\/]|file:/{3}|sandbox:[/]|"
    r"gh[pousr]_[\w]{20,}|github[_]pat_[\w]{20,}|pypi-[\w-]{40,}|"
    r"-----BEGIN (?:OPENSSH |RSA |EC )?PRIVATE KEY-----|(?-i:AKIA[A-Z0-9]{16}))"
)


def check(ok, message):
    if not ok:
        raise ValueError(message)


def inspect(name, data):
    path = PurePosixPath(name)
    check(not path.is_absolute() and ".." not in path.parts and "\\" not in name, "Unsafe path")
    check(
        not {".git", ".ssh", ".vercel", "__pycache__"}.intersection(path.parts)
        and not path.name.startswith(".env")
        and path.suffix not in {".pyc", ".key", ".pem"},
        "Unexpected private file",
    )
    if name.endswith(".zip"):
        read_zip(io.BytesIO(data))
        return
    text = html.unescape(unquote(name + "\n" + data.decode("utf-8")))
    check(not PRIVATE.search(text), "Possible private path or credential")
    check(not set(EMAIL.findall(text)) - {"iletisim@korayoner.dev"}, "Unexpected email")


def read_zip(source):
    files = {}
    with zipfile.ZipFile(source) as archive:
        check(not archive.comment, "Unexpected ZIP comment")
        for item in archive.infolist():
            check(
                not item.comment and not item.extra and item.filename not in files,
                "Unexpected ZIP metadata or duplicate",
            )
            check((item.external_attr >> 28) != 10, "Unexpected symbolic link")
            data = archive.read(item)
            inspect(item.filename, data)
            files[item.filename] = data
    return files


def audit(directory):
    wheel = directory / "batchrift-1.0.0-py3-none-any.whl"
    source = directory / "batchrift-1.0.0.tar.gz"
    check(set(directory.iterdir()) == {wheel, source}, "Unexpected distribution set")
    files = read_zip(wheel)
    runtime = {k: v for k, v in files.items() if k.startswith("batchrift/")}
    digest = hashlib.sha256()
    for name, data in sorted(runtime.items()):
        digest.update(name.encode() + b"\0" + hashlib.sha256(data).digest())
    check(digest.hexdigest() == RUNTIME, "Runtime differs from the reviewed wheel")
    members = {}
    with tarfile.open(source, "r:gz") as archive:
        for item in archive:
            check(item.name.split("/")[0] == "batchrift-1.0.0", "Unexpected archive root")
            check(not any((item.uname, item.gname, item.uid, item.gid)), "Builder metadata")
            inspect(item.name + ".header", str(item.pax_headers).encode())
            if item.isdir():
                continue
            check(item.isfile(), "Unexpected archive entry")
            name = item.name.split("/", 1)[1]
            check(name not in members, "Duplicate source member")
            data = archive.extractfile(item).read()
            inspect(name, data)
            members[name] = data
    check(
        {k[4:]: v for k, v in members.items() if k.startswith("src/batchrift/")} == runtime,
        "Runtime differs between formats",
    )
    for name, expected in (
        ("validation/long_run9.py", SUPERVISOR),
        ("evidence/v10/day/evidence.zip", EVIDENCE),
    ):
        check(hashlib.sha256(members[name]).hexdigest() == expected, "Recovery input changed")
    print(
        f"PASS {len(files)} wheel files, {len(members)} source files, "
        f"{len(runtime)} matching runtime files and reviewed recovery inputs"
    )


if __name__ == "__main__":
    audit(Path(sys.argv[1]))
