"""Exercise the workflow's exact comment script against an in-memory API double."""

import json
import os
from pathlib import Path
from unittest.mock import patch

import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/policy.yml"
SHA = "a" * 40


def check(mode):
    script = yaml.safe_load(WORKFLOW.read_text())["jobs"]["comment"]["steps"][0]["run"]
    body = script.split("<<'PY'\n")[1].rsplit("\nPY", 1)[0]
    writes = []
    marker = "<!-- batchrift-policy-v1 -->\n"

    def gh(args, **kwargs):
        if args[:2] != ["gh", "api"]:
            raise AssertionError("Unexpected command")
        if "--method" in args:
            writes.append(args)
            return "{}"
        if "--paginate" not in args:
            return json.dumps({"head": {"sha": "b" * 40 if mode == "stale" else SHA}})
        first = [dict(user={"login": "reviewer"}, body=marker, id=3)]
        extra = (
            [dict(user={"login": "github-actions[bot]"}, body=marker, id=45)]
            if mode == "update"
            else []
        )
        return json.dumps([first, extra])

    env = dict(
        NUMBER="1",
        HEAD_SHA=SHA,
        GITHUB_REPOSITORY="example/project",
        DECISION="pass",
        RESULT="stable",
        PLANS="2",
        CALLS="20",
        OUTCOME="success",
    )
    if mode == "block":
        env.update(DECISION="block", RESULT="different", OUTCOME="failure")
    if mode == "invalid":
        env["CALLS"] = "7\nextra"
    with patch.dict(os.environ, env, clear=True), patch("subprocess.check_output", gh):
        try:
            exec(compile(body, "workflow", "exec"), {})
        except SystemExit as exc:
            if mode != "stale" or exc.code != 0:
                raise
    if mode == "stale":
        if writes:
            raise AssertionError("Outdated comment")
    else:
        if len(writes) != 1 or writes[0][3] != ("PATCH" if mode == "update" else "POST"):
            raise AssertionError("Unexpected method")
        if mode == "update" and not writes[0][4].endswith("/comments/45"):
            raise AssertionError("Unexpected comment")
        expected = {"invalid": "INCONCLUSIVE", "block": "BLOCK"}.get(mode, "PASS")
        if expected not in writes[0][-1] or "extra" in writes[0][-1]:
            raise AssertionError("Wrong content")
    print("PASS simulated PR comment | " + mode)


if __name__ == "__main__":
    for mode in ("create", "update", "block", "stale", "invalid"):
        check(mode)
