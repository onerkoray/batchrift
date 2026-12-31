"""Reproduce the packaged measurements using the pinned Python environment."""
import json
from batchrift import BASE, experiment, MODES


if __name__ == "__main__":
    events = json.loads((BASE/"examples/transfers.json").read_text())
    observed = experiment(events, list(MODES))
    recorded = json.loads((BASE/"evidence/report.json").read_text())
    if observed != recorded:
        raise SystemExit("Report mismatch. Check versions and model results.")
    print("Reproduced all four variants, eight schedules and 80 model checkpoints.")
