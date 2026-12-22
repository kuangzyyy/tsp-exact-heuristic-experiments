"""Repeat the three solvers under a common deadline and count delivery outcomes."""
import argparse
import csv
import json
from collections import Counter, defaultdict

from common import EXACT, INSTANCES, RESULTS, load_config
from runner import Campaign, matrix_of, settings, validate_route

ALGORITHMS = ("hk", "greedy", "sa")
REPEATS = 10
SEARCH_MS = 95
DEADLINE_MS = 100
REGIME = "reliability_100ms"
OUTCOMES = ("proved", "matched", "other_route", "missed")


def configurations(frozen):
    for index, instance in enumerate(EXACT):
        for repeat in range(REPEATS):
            offset = (index + repeat) % len(ALGORITHMS)
            for algorithm in ALGORITHMS[offset:] + ALGORITHMS[:offset]:
                yield settings(instance, algorithm, repeat, SEARCH_MS, "time",
                               p0=frozen["p0"], ratio=frozen["cooling_ratio"], regime=REGIME)


def outcome(row):
    status = row["status"]
    if status in {"timeout", "memory_limit_predicted", "memory_limit_actual"}:
        return "missed"
    if status != "ok":
        raise ValueError(f"Unexpected reliability result {row['run_id']}: {status}")
    validate_route(row["best_route"], row["best_length"], matrix_of(row["instance_id"]))
    if row["runtime_ms"] > DEADLINE_MS:
        return "missed"
    if row["proof_completed"]:
        if row["algorithm"] != "hk" or row["best_length"] != row["optimal_length"]:
            raise ValueError(f"Invalid optimality result: {row['run_id']}")
        return "proved"
    if row["best_length"] == row["optimal_length"]:
        return "matched"
    return "other_route"


def summarize(records):
    # Group by the earlier scale benchmark, independently of the reliability repetitions.
    scale_table = RESULTS / "tables/scale.csv"
    with scale_table.open(encoding="utf-8-sig", newline="") as source:
        within_budget = {row["instance_id"] for row in csv.DictReader(source)
                         if row["algorithm"] == "hk" and row["runs"] == row["proof_count"]
                         and row["max_ms"] and float(row["max_ms"]) <= SEARCH_MS}
    groups = defaultdict(Counter)
    for row in records:
        result = outcome(row)
        for instance in (row["instance_id"], "ALL"):
            counts = groups[instance, row["algorithm"]]
            counts["runs"] += 1
            counts[result] += 1
            if result == "missed":
                counts["miss_" + row["status"]] += 1

    return [
        dict(instance_id=instance, city_count=INSTANCES[instance][0] if instance != "ALL" else "",
             scale_group=("all" if instance == "ALL" else
                          "within_budget" if instance in within_budget else "remaining"),
             algorithm=algorithm, deadline_ms=DEADLINE_MS, search_ms=SEARCH_MS,
             runs=counts["runs"], **{key: counts[key] for key in OUTCOMES},
             timeout=counts["miss_timeout"], over_deadline=counts["miss_ok"],
             memory_limit=counts["miss_memory_limit_predicted"] + counts["miss_memory_limit_actual"])
        for (instance, algorithm), counts in groups.items()
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--collect", action="store_true", help="Run the solvers before building the summary.")
    args = parser.parse_args()
    frozen = load_config()
    configs = list(configurations(frozen))
    if args.collect:
        campaign = Campaign()
        records = campaign.phase("reliability", configs)
    else:
        with (RESULTS / "raw/reliability.jsonl").open(encoding="utf-8") as source:
            records = [json.loads(line) for line in source]

    if len(records) != len(configs) or any(
        any(row[key] != value for key, value in config.items())
        for row, config in zip(records, configs, strict=True)
    ):
        raise ValueError("The reliability records do not match the planned runs.")
    rows = summarize(records)
    destination = RESULTS / "tables/reliability.csv"
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
