"""Recompute release totals, pairing, decisions and dashboard rows offline."""

import json
from collections import Counter
from pathlib import Path

from policy_examples import EXAMPLES
from portfolio import ARCHIVE, RUNS

from batchrift.gate import checked, decide, markdown

ROOT = Path(__file__).resolve().parents[1]


def read(p):
    return json.loads(p.read_text(encoding="utf8"))


def check(value):
    if not value:
        raise SystemExit("Unexpected release record.")


def main():
    reports = {p.stem: read(p) for p in (ARCHIVE / "matrix").glob("*.json")}
    check(set(reports) == {tag for tag, _, _ in RUNS})
    page = (ROOT / "docs/portfolio.html").read_text(encoding="utf8")
    rows = json.loads(
        page.split('<script type="application/json" id="data">')[1].split("</script>")[0]
    )
    total = equal = paired = saved = 0
    verdicts = Counter()
    for i, ((tag, label, run), row) in enumerate(zip(RUNS, rows, strict=True), 1):
        r = reports[tag]
        item = checked(r)
        check(r["version"] == "0.6.0" and r["performance"]["elapsed_ms"] > 0)
        check(row.pop("recorded") and row == dict(item, id=i, project_label=label, run_label=run))
        total += item["calls"]
        saved += item["saved"]
        paired += len(item["checks"])
        equal += sum(c["equal"] for c in item["checks"])
        verdicts[item["verdict"]] += 1
        if "port" in item:
            plan = read(
                ARCHIVE
                / "scans"
                / (
                    {"industrial-promoted": "promote", "division-promoted": "division"}.get(
                        tag, tag
                    )
                    + ".json"
                )
            )
            check(
                plan["project_sha256"] == item["project"] != item["port"]
                and plan["outputs"]
                and plan["model"] == item["model"]
            )
        if "candidate" in item:
            proposal = read(ARCHIVE / ("measured.json" if tag == "late-measured" else "probe.json"))
            check(
                item["candidate"] == proposal["candidate_sql_sha256"]
                and proposal["case_sha256"]
                == item["case"]
                == read(ARCHIVE / "late.json")["case_sha256"]
            )
        print(f"PASS {tag} | {item['verdict']} | {item['calls']} dbt calls")
    check((total, saved, paired, equal) == (324, 12, 84, 76))
    check(verdicts == dict(stable=6, different=2, sensitive=4))

    def comparable(r):
        return {k: v for k, v in r.items() if k not in {"performance", "dbt_runs"}}

    check(comparable(reports["payment-cache"]) == comparable(reports["payment-independent"]))
    check(
        reports["late-probe"]["verdict"] == "sensitive"
        and reports["late-measured"]["verdict"] == "stable"
    )
    check(
        reports["industrial-promoted"]["parity"]
        == reports["division-promoted"]["parity"]
        == "equal"
    )
    check(reports["industrial"]["parity"] == reports["division"]["parity"] == "different")
    check(read(ARCHIVE / "scans/payment.json")["findings"] == [])
    for tag, rule, code in EXAMPLES:
        other = "control" if tag == "repeat" else "repeat"
        baseline = reports[other] if rule == "performance" else None
        outcome = decide(reports[tag], read(ROOT / "examples/policy" / (rule + ".json")), baseline)
        stem = ARCHIVE / "policy" / (tag + "-" + rule)
        check(
            outcome == read(stem.with_suffix(".json"))
            and int(outcome["decision"] == "block") == code
        )
        check(markdown(outcome) == stem.with_suffix(".txt").read_text(encoding="utf8"))
    print(
        "PASS 12 matrices, 324 dbt calls, 12 saved calls, 76 of 84 equal paired checks, 9 policy outcomes and portfolio"
    )


if __name__ == "__main__":
    main()
