"""Sign a canonical distribution manifest with an externally managed Ed25519 key."""

import argparse
import hashlib
import stat
import subprocess
from pathlib import Path

ARTIFACTS = (
    "batchrift-1.0.0-py3-none-any.whl",
    "batchrift-1.0.0.tar.gz",
    "batchrift-1.0.0.cdx.json",
)


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def manifest(folder):
    for name in ARTIFACTS:
        path = folder / name
        if not path.is_file() or path.is_symlink() or not path.stat().st_size:
            raise ValueError("Missing, empty or linked distribution file.")
    return "".join(f"{digest(folder / name)}  {name}\n" for name in sorted(ARTIFACTS)).encode()


def openssl(*args):
    return subprocess.run(["openssl", *args], capture_output=True, check=True, timeout=30).stdout


def sign(folder, key):
    folder = folder.resolve()
    key = key.resolve()
    if (
        key.is_relative_to(folder)
        or not stat.S_ISREG(key.stat().st_mode)
        or key.stat().st_mode & 0o077
    ):
        raise ValueError("Keep the private key outside the release with owner-only access.")
    outputs = [folder / n for n in ("distribution.pub", "SHA256SUMS", "SHA256SUMS.sig")]
    if any(p.exists() or p.is_symlink() for p in outputs):
        raise ValueError("Signing outputs must be new.")
    pub, sums, signature = outputs
    body = manifest(folder)
    public = openssl("pkey", "-in", key, "-pubout")
    for dest, content in [(pub, public), (sums, body)]:
        with dest.open("xb") as f:
            f.write(content)
    with signature.open("xb") as f:
        f.write(openssl("pkeyutl", "-sign", "-rawin", "-inkey", key, "-in", sums))
    return verify(folder, digest(pub))


def verify(folder, expected=None):
    pub, sums, signature = (
        folder / n for n in ("distribution.pub", "SHA256SUMS", "SHA256SUMS.sig")
    )
    if any(not p.is_file() or p.is_symlink() for p in (pub, sums, signature)):
        raise ValueError("Missing or linked signature data.")
    fingerprint = digest(pub)
    if expected is not None and fingerprint != expected:
        raise ValueError("Unexpected signing key.")
    if sums.read_bytes() != manifest(folder):
        raise ValueError("Distribution manifest mismatch.")
    der = openssl("pkey", "-pubin", "-in", pub, "-outform", "DER")
    if (
        len(der) != 44
        or not der.startswith(bytes.fromhex("302a300506032b6570032100"))
        or signature.stat().st_size != 64
    ):
        raise ValueError("Expected Ed25519 key and signature.")
    openssl(
        "pkeyutl", "-verify", "-rawin", "-pubin", "-inkey", pub, "-in", sums, "-sigfile", signature
    )
    return fingerprint


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    args = p.add_mutually_exclusive_group()
    args.add_argument("--sign", type=Path)
    args.add_argument(
        "--trust-sha256", help="SHA-256 of the exact public PEM file from a trusted channel"
    )
    a = p.parse_args()
    value = sign(a.folder, a.sign) if a.sign else verify(a.folder, a.trust_sha256)
    print("PASS Ed25519 distribution signature | public PEM SHA-256", value)
    if not a.trust_sha256:
        print("No external trust anchor supplied.")
