"""Remove builder account fields and timestamps from a freshly built source archive."""

import gzip
import sys
import tarfile
from pathlib import Path


def normalize(source, epoch):
    temporary = source.with_suffix(".normalized")
    with (
        tarfile.open(source, "r:gz") as src,
        temporary.open("xb") as raw,
        gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=epoch) as stream,
        tarfile.open(fileobj=stream, mode="w") as dest,
    ):
        for item in src:
            if not (item.isfile() or item.isdir()):
                raise ValueError("Unexpected archive entry")
            contents = src.extractfile(item) if item.isfile() else None
            item.uid = item.gid = 0
            item.uname = item.gname = ""
            item.mtime = epoch
            item.pax_headers.clear()
            dest.addfile(item, contents)
    temporary.replace(source)


if __name__ == "__main__":
    normalize(Path(sys.argv[1]), int(sys.argv[2]))
