"""Summarize the reported experiments and compute paired confidence intervals."""
import json
import os

# Keep analysis libraries single-threaded as well.
for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[name] = "1"

import numpy as np
import pandas as pd

from common import BASE_SEED, INSTANCES, RESULTS, load_config

TABLES = RESULTS / "tables"
BOOTSTRAPS = 10_000
RAW = RESULTS / "raw"


def raw(phase):
    with (RAW / f"{phase}.jsonl").open(encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def label(r):
    return f'SA {r["ratio"]:g}' if r["algorithm"] == "sa" else r["algorithm"]


def to_frame(records):
    fields = ("instance_id", "algorithm", "repeat", "search_budget", "budget_type", "city_count",
              "best_length", "initial_length", "runtime_ms", "peak_memory_mb", "predicted_memory_bytes",
              "theoretical_transitions", "theoretical_states", "dp_payload_bytes", "completed_states",
              "proof_ms", "budget_overrun_ms", "temperature_ms", "evaluated_candidates",
              "lower_bound", "optimal_length", "worse_acceptance_rate", "status", "run_id")
    return pd.DataFrame([{**{k: r.get(k) for k in fields}, "treatment": label(r),
                          "gap": ((r["best_length"] - r["optimal_length"]) * 100 / r["optimal_length"]
                                  if r["status"] == "ok" and r["best_length"] is not None else np.nan)}
                         for r in records])


def save(name, frame):
    TABLES.mkdir(parents=True, exist_ok=True)
    frame.to_csv(TABLES / f"{name}.csv", index=False, encoding="utf-8-sig", float_format="%.9g")


def summarize(df, keys):
    rows = []
    for group_id, group in df.groupby(keys, sort=False):
        # Timings for completed solutions or bounds only. Other statuses remain in raw/status tables.
        ways = group[group.status == "ok"]
        gap, ms = ways.gap.dropna(), ways.runtime_ms.dropna()
        rows.append(dict(zip(keys, group_id if isinstance(group_id, tuple) else (group_id,)),
                         city_count=group.city_count.iloc[0], runs=len(group), ok=len(ways),
                         solutions=len(gap), optimum_count=int((gap == 0).sum()),
                         optimum_rate=float((gap == 0).sum() / len(group)),
                         min_gap=gap.min(), mean_gap=gap.mean(), sd_gap=gap.std(),
                         q1_gap=gap.quantile(.25), median_gap=gap.median(),
                         q3_gap=gap.quantile(.75), max_gap=gap.max(),
                         mean_ms=ms.mean(), median_ms=ms.median(), max_ms=ms.max(),
                         median_peak_mib=ways.peak_memory_mb.dropna().median(),
                         mean_evaluated=ways.evaluated_candidates.dropna().mean(),
                         mean_temperature_ms=ways.temperature_ms.dropna().mean(),
                         median_budget_overrun_ms=group.budget_overrun_ms.dropna().median(),
                         max_budget_overrun_ms=group.budget_overrun_ms.dropna().max(),
                         proof_count=int(group.proof_ms.notna().sum())))
    return pd.DataFrame(rows)


def ci(distribution):
    return np.quantile(distribution, [.025, .975]).tolist()


def paired_bootstrap(arrays, rng):
    values = []
    for a in arrays:
        resampled = a[rng.integers(len(a), size=(BOOTSTRAPS, len(a)))].mean(axis=1)
        values.append(resampled)
    return [ci(samples) for samples in values]


def hierarchical(arrays, rng):
    count = len(arrays)
    selections = rng.integers(count, size=(BOOTSTRAPS, count))
    sampled = np.zeros(BOOTSTRAPS)
    for slot in range(count):
        for i, values in enumerate(arrays):
            positions = selections[:, slot] == i
            within = rng.integers(len(values), size=(int(positions.sum()), len(values)))
            sampled[positions] += values[within].mean(axis=1) / count
    return ci(sampled)


def compare(df, identifiers, earlier, later):
    left = df[df.treatment == earlier]
    right = df[df.treatment == later]
    data = left.merge(right, on=[*identifiers, "repeat"], validate="one_to_one",
                      suffixes=("_earlier", "_later"))
    data.insert(0, "contrast", f"{later} minus {earlier}")
    data["gap_difference_pp"] = data.gap_later - data.gap_earlier
    data["runtime_difference_ms"] = data.runtime_ms_later - data.runtime_ms_earlier
    return data[["contrast", *identifiers, "repeat", "run_id_earlier", "run_id_later",
                 "gap_difference_pp", "runtime_difference_ms"]]


def paired_summary(differences, conditions):
    grouped = ["contrast", *conditions]
    rows = []
    for key, rules in differences.groupby(grouped, sort=False):
        # Reused comparisons get the same intervals regardless of other budgets in the table.
        rng = np.random.default_rng(BASE_SEED)
        arrays, instance_names = [], []
        for instance, group in rules.groupby("instance_id", sort=False):
            values = group.sort_values("repeat").gap_difference_pp.dropna().to_numpy()
            if len(values):
                instance_names.append(instance)
                arrays.append(values)
        if not arrays:
            continue
        key = key if isinstance(key, tuple) else (key,)
        for name, array, interval in zip(instance_names, arrays, paired_bootstrap(arrays, rng)):
            rows.append(dict(zip(grouped, key), instance_id=name, pairs=len(array),
                             instances=1, mean_difference_pp=array.mean(),
                             ci_low_pp=interval[0], ci_high_pp=interval[1],
                             later_better_rate=(array < 0).mean(),
                             tie_rate=(array == 0).mean()))
        low, high = hierarchical(arrays, rng)
        rows.append(dict(zip(grouped, key), instance_id="INSTANCE_EQUAL_WEIGHT", pairs=sum(map(len, arrays)),
                         instances=len(arrays), mean_difference_pp=np.mean([a.mean() for a in arrays]),
                         ci_low_pp=low, ci_high_pp=high,
                         later_better_rate=np.mean([(a < 0).mean() for a in arrays]),
                         tie_rate=np.mean([(a == 0).mean() for a in arrays])))
    return pd.DataFrame(rows)


def bounds_table(records):
    rows = []
    for instance, (_, opt, _) in INSTANCES.items():
        subset = [r for r in records if r["instance_id"] == instance]
        sa, = [r for r in subset if r["algorithm"] == "sa"]
        for algorithm in ("mst", "one_tree"):
            comparisons = [r for r in subset if r["algorithm"] == algorithm]
            lower = comparisons[0]["lower_bound"]
            rows.append(dict(instance_id=instance, city_count=sa["city_count"], bound_type=algorithm,
                             lower=lower, official=opt, upper=sa["best_length"], sa_run_id=sa["run_id"],
                             true_gap=(sa["best_length"] - opt) * 100 / opt,
                             certified_gap=(sa["best_length"] - lower) * 100 / lower if lower > 0 else np.nan,
                             lower_gap=(opt - lower) * 100 / opt,
                             bound_cost_median_ms=np.median([r["runtime_ms"] for r in comparisons])))
    return pd.DataFrame(rows)


def main():
    keys = ["instance_id", "algorithm", "treatment", "search_budget"]
    save("scale", summarize(to_frame(raw("scale")), keys))
    evaluation = to_frame(raw("eval_budget"))
    budget_summary = summarize(evaluation, keys)
    save("eval_budget", budget_summary)
    means = budget_summary.groupby(["search_budget", "algorithm"], as_index=False)["mean_gap"].mean()
    save("eval_budget_equal_weight", means)
    frozen = load_config()
    sa = f'SA {frozen["cooling_ratio"]:g}'
    deltas = compare(evaluation, ["instance_id", "search_budget"], "greedy", sa)
    save("eval_budget_pairs", deltas)
    save("eval_budget_bootstrap", paired_summary(deltas, ["search_budget"]))
    save("time_budget", summarize(to_frame(raw("time_budget")), keys))
    save("bounds", bounds_table(raw("bounds")))


if __name__ == "__main__":
    main()
