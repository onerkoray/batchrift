"""Exercise all supported trace lengths and budgets with mixed planning signals."""

from batchrift.planner import choose


def check(steps, seed):
    labels = ("late", "tie", "retry", "replacement")
    signals = {
        cut: {label for i, label in enumerate(labels, 2) if (cut + seed) % i == 0}
        for cut in range(1, steps)
    }
    full = choose(steps, signals, 32, seed)
    seen = set()
    for cuts in full:
        schedule = tuple(cuts)
        if schedule in seen or sorted(set(cuts)) != cuts or any(not 0 < x < steps for x in cuts):
            raise ValueError("Duplicate schedule or invalid cuts")
        if not seen and cuts:
            raise ValueError("Missing unsplit baseline")
        if seen and not any(schedule[:i] + schedule[i + 1 :] in seen for i in range(len(cuts))):
            raise ValueError("Disconnected schedule")
        seen.add(schedule)
    for limit in range(2, 33):
        schedules = choose(steps, signals, limit, seed)
        if len(schedules) != min(2 ** (steps - 1), limit) or schedules != full[:limit]:
            raise ValueError(f"Unstable selection at {steps} steps and budget {limit}")


if __name__ == "__main__":
    for seed in (0, 2**32 - 1):
        for steps in range(2, 65):
            check(steps, seed)
        print(f"PASS seed {seed} | 63 lengths x 31 budgets | 1953 configurations")
    print("PASS 3906 configurations | bounds, uniqueness, adjacency and budget prefix stability")
