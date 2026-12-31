"""Audit the two-engine endurance evidence without unpacking a ZIP to disk."""

import json
import stat
from zipfile import ZipFile

from .case import require, unique
from .soak import summary

ENGINES = ("duckdb", "postgres")
FILES = {"summary.json"} | {
    engine + suffix for engine in ENGINES for suffix in (".txt", ".json", "-verified.json")
}
DAY = 86400


def decode(line):
    return json.loads(line.decode("utf8"), object_pairs_hook=unique)


def canonical(obj):
    return json.dumps(obj, allow_nan=False, sort_keys=True, separators=(",", ":"))


def verify(bundle, minimum=DAY):
    require(type(minimum) is int and 1 <= minimum <= 604800, "Invalid duration threshold.")
    reports = []
    with ZipFile(bundle) as archive:
        entries = archive.infolist()
        require(
            len(entries) == len(FILES) and {e.filename for e in entries} == FILES,
            "Expected exactly seven evidence entries.",
        )
        for item in entries:
            require(
                not stat.S_ISLNK(item.external_attr >> 16)
                and not item.flag_bits & 1
                and 0
                < item.file_size
                <= (128 * 1024 * 1024 if item.filename.endswith(".txt") else 65536),
                "Unsupported evidence member.",
            )
        index = decode(archive.read("summary.json"))
        seconds = index["requested_seconds"]
        require(
            type(seconds) is int
            and type(index["smoke"]) is bool
            and (seconds == 7 if index["smoke"] else 600 <= seconds <= 604800),
            "Invalid run mode.",
        )
        for engine in ENGINES:
            with archive.open(engine + ".txt") as journal:

                def rows():
                    while line := journal.readline(4097):
                        require(len(line) <= 4096 and line.endswith(b"\n"), "Invalid journal line.")
                        yield decode(line)

                seq = rows()
                header = next(seq)
                require(
                    header["engine"] == engine and header["seconds"] == seconds,
                    "Wrong journal or duration.",
                )
                result = summary(header, seq)
            for suffix in (".json", "-verified.json"):
                require(
                    canonical(decode(archive.read(engine + suffix))) == canonical(result),
                    "Report and journal differ.",
                )
            require(
                engine != "postgres" or result.get("server_restarts", 0) > 0,
                "Expected actual server restarts.",
            )
            reports.append(result)
    passed = all(d["decision"] == "pass" for d in reports)
    expected = dict(
        format="batchrift.endurance/1",
        requested_seconds=seconds,
        smoke=index["smoke"],
        decision="pass" if passed else "block",
        jobs=reports,
    )
    require(canonical(index) == canonical(expected), "Invalid endurance summary.")
    reasons = []
    if not passed:
        reasons.append("incomplete_or_gap")
    if index["smoke"]:
        reasons.append("smoke_run")
    if seconds < minimum or any(r["elapsed_ms"] < minimum * 1000 for r in reports):
        reasons.append("duration_shortfall")
    return dict(
        format="batchrift.qualification/1",
        minimum_seconds=minimum,
        requested_seconds=seconds,
        jobs=reports,
        reasons=reasons,
        decision="block" if reasons else "pass",
    )


def run(args):
    return verify(args.archive, args.min_seconds)
