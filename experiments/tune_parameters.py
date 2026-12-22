"""Tune exclusively on the three preregistered pilot instances."""
import csv
import itertools
from collections import defaultdict
from statistics import mean, stdev, median, quantiles

from common import CONFIG, RESULTS, TUNING, digest, write_json
from runner import SAMPLES, settings

RATIOS = (0.001, 0.01, 0.1)
PROBABILITIES = (0.5, 0.8, 0.95)
EVALUATIONS = 100_000
PILOT_REPEATS = 10


def gap(record):
    return (record["best_length"] / record["optimal_length"] - 1) * 100


def parameter_configs():
    combinations = list(itertools.product(PROBABILITIES, RATIOS))
    for instance in TUNING:
        for repeat in range(PILOT_REPEATS):
            start = repeat % len(combinations)
            for p0, ratio in combinations[start:] + combinations[:start]:
                yield settings(instance, "sa", repeat, EVALUATIONS, p0=p0, ratio=ratio, regime="pilot")


def save_csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def tune(campaign):
    records = campaign.phase("pilot_parameters", parameter_configs())
    cells = defaultdict(list)
    for row in records:
        if row["status"] != "ok":
            raise RuntimeError("Pilot run failure retained in pilot_parameters.jsonl")
        cells[row["p0"], row["ratio"], row["instance_id"]].append(row)
    instances, evaluated = [], []
    for p0, ratio in itertools.product(PROBABILITIES, RATIOS):
        block = []
        for name in TUNING:
            rows = cells[p0, ratio, name]
            gaps = [gap(r) for r in rows]
            stats = dict(p0=p0, ratio=ratio, instance_id=name, n=len(rows),
                         mean_gap=mean(gaps), sd_gap=stdev(gaps), median_gap=median(gaps),
                         min_gap=min(gaps), max_gap=max(gaps), mean_ms=mean(r["runtime_ms"] for r in rows))
            block.append(stats)
        instances.extend(block)
        evaluated.append(dict(p0=p0, ratio=ratio, mean_gap=mean(r["mean_gap"] for r in block),
                              mean_within_instance_sd=mean(r["sd_gap"] for r in block),
                              mean_ms=mean(r["mean_ms"] for r in block)))
    minimum = min(cell["mean_gap"] for cell in evaluated)
    eligible = [c for c in evaluated if c["mean_gap"] <= minimum + 0.01]
    best = min(eligible, key=lambda r: (r["mean_within_instance_sd"], r["mean_ms"], r["p0"], r["ratio"]))
    for cell in evaluated:
        cell["within_0_01pp"] = cell in eligible
        cell["selected"] = cell is best
    save_csv(RESULTS / "tables" / "pilot_parameters.csv", evaluated)
    save_csv(RESULTS / "tables" / "pilot_by_instance.csv", instances)

    def calibration(budget):
        return (settings(name, algo, repeat, budget, "time", p0=best["p0"], ratio=best["ratio"],
                         regime="pilot_time")
                for name in TUNING for repeat in range(3) for algo in
                (("greedy", "sa") if repeat % 2 == 0 else ("sa", "greedy")))

    timed = campaign.phase("pilot_time_10ms", calibration(10))
    if any(r["status"] != "ok" for r in timed):
        raise RuntimeError("Time calibration failed")
    init_median = median(r["temperature_ms"] for r in timed if r["algorithm"] == "sa")
    overrun_p95 = quantiles([r["budget_overrun_ms"] for r in timed], n=100, method="inclusive")[94]
    smallest = 10 if init_median <= 2 and overrun_p95 <= 1 else 20
    if smallest == 20:
        campaign.phase("pilot_time_20ms", calibration(20))
    result = dict(p0=best["p0"], cooling_ratio=best["ratio"], temperature_samples=SAMPLES,
                  eval_budget=EVALUATIONS, time_budgets_ms=[smallest, 100, 1000],
                  pilot_10ms_temperature_median_ms=init_median, pilot_10ms_overrun_p95_ms=overrun_p95,
                  pilot_parameter_sha256=digest(RESULTS / "raw" / "pilot_parameters.jsonl"),
                  pilot_time_sha256=digest(RESULTS / "raw" / "pilot_time_10ms.jsonl"),
                  solver_sha256=campaign.binary, tuning_instances=TUNING)
    write_json(CONFIG / "frozen.json", result)
    return result


if __name__ == "__main__":
    from runner import Campaign
    print(tune(Campaign()))
