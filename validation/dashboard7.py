"""Generate the release dashboard from the checked aggregate fields only."""

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def render(data):
    payload = json.dumps(data, allow_nan=False, separators=(",", ":")).replace("<", r"\u003c")
    return (HERE / "release7.html").read_text(encoding="utf8").replace("@@DATA@@", payload)


if __name__ == "__main__":
    from check_release7 import summary

    out = HERE.parent / "docs/release.html"
    out.write_text(render(summary()), encoding="utf8")
    print("PASS generated offline dashboard")
