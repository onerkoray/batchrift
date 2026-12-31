"""Exercise the workflow Bash step with two ephemeral Git trees. No remote calls."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import yaml

from batchrift.gate import load

ROOT = Path(__file__).resolve().parents[1]


def git(folder, *args):
    env = dict(
        os.environ,
        GIT_AUTHOR_DATE="2026-12-30T00:00:00Z",
        GIT_COMMITTER_DATE="2026-12-30T00:00:00Z",
    )
    return subprocess.check_output(
        [
            "git",
            "-C",
            str(folder),
            "-c",
            "user.name=fixture",
            "-c",
            "user.email=",
            "-c",
            "commit.gpgsign=false",
            *args,
        ],
        env=env,
        stderr=subprocess.DEVNULL,
        text=True,
    ).strip()


def check(root, out, event, script):
    project = Path("examples/division")
    base = root / "baseline"
    head = root / "candidate"
    shutil.copytree(ROOT / project, base / project)
    git(base, "init", "-q")
    git(base, "add", ".")
    git(base, "commit", "-qm", "Reference")
    a = git(base, "rev-parse", "HEAD")
    shutil.copytree(base, head)
    sql = head / project / "models/ratios.sql"
    if event == "merge_group":
        change = "{% if is_incremental() %}\nwhere id=1\n{% endif %}"
    else:
        change = "-- Equivalent candidate revision"
    sql.write_text(sql.read_text() + "\n" + change + "\n")
    git(head, "commit", "-qam", "Candidate")
    b = git(head, "rev-parse", "HEAD")
    payload = (
        {"pull_request": {"base": {"sha": a}, "head": {"sha": b}}}
        if event == "pull_request"
        else {"action": "checks_requested", "merge_group": {"base_sha": a, "head_sha": b}}
    )
    desc = root / "event.json"
    desc.write_text(json.dumps(payload))
    note = root / "summary.md"
    env = dict(
        os.environ,
        GITHUB_EVENT_NAME=event,
        GITHUB_EVENT_PATH=str(desc),
        RUNNER_TEMP=str(root),
        GITHUB_STEP_SUMMARY=str(note),
    )
    run = subprocess.run(
        ["bash", "-c", script], env=env, cwd=root, stdout=subprocess.DEVNULL, timeout=1200
    )
    report = load(root / "review.json")
    if (
        run.returncode != int(report["decision"] == "block")
        or report["head"] != b
        or report["base"] != a
        or report["decision"].upper() not in note.read_text()
        or (event == "merge_group" and "result_sensitive" not in report["reasons"])
        or (event == "pull_request" and report["result"] != "stable")
    ):
        raise ValueError("Unexpected review decision.")
    with (out / f"{event}.json").open("x") as f:
        json.dump(report, f, indent=2)
    print(
        f"PASS {event} | {report['result']} | {report['decision']} | two Git checkouts | local step",
        flush=True,
    )


if __name__ == "__main__":
    Path(sys.argv[1]).mkdir(parents=True, exist_ok=True)
    config = yaml.safe_load((ROOT / ".github/workflows/review.yml").read_text())
    script = config["jobs"]["revision"]["steps"][-2]["run"]
    for name in ("pull_request", "merge_group"):
        with TemporaryDirectory() as folder:
            check(Path(folder), Path(sys.argv[1]), name, script)
