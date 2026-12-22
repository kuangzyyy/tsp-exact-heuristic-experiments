"""Isolated, resumable experiments with explicit reuse by run ID."""
import argparse

from common import EXACT, FORMAL, INSTANCES, TUNING, load_config
from runner import Campaign, log_environment, settings
from tune_parameters import EVALUATIONS, tune

BUDGETS = (1000, 5000, 20000, 100000, 500000)
REPEATS = 30
TIME_REPEATS = 10
PHASES = ("scale", "eval_budget", "time_budget", "bounds")


def experiments(campaign, selected, config):
    p0, ratio = config["p0"], config["cooling_ratio"]

    def heuristic(name, algorithm, rep, budget=EVALUATIONS, mode="eval", regime="eval"):
        chosen_ratio = ratio
        if algorithm == "greedy":
            chosen_ratio = 0.01
        return settings(name, algorithm, rep, budget, mode, p0=p0 if algorithm == "sa" else 0.8,
                        ratio=chosen_ratio, regime=regime)

    def paired(names, budgets, repeats, mode, regime):
        for name in names:
            for budget in budgets:
                for rep in range(repeats):
                    order = ("greedy", "sa") if rep % 2 == 0 else ("sa", "greedy")
                    for algorithm in order:
                        yield heuristic(name, algorithm, rep, budget, mode=mode, regime=regime)

    def exact(name, budget, regime):
        for rep in range(3):
            config = settings(name, "hk", rep, budget, "time", regime=regime)
            yield config
            if campaign.solve(config)["status"] == "memory_limit_predicted":
                break

    def scale():
        for name in EXACT:
            yield from exact(name, 60000, "scale")
        yield from paired(EXACT, (EVALUATIONS,), REPEATS, "eval", "eval")

    def fixed_time():
        budgets = config["time_budgets_ms"]
        yield from paired(("gr17",), budgets, TIME_REPEATS, "time", "fixed_time")
        for budget in budgets:
            yield from exact("gr17", budget, "fixed_time")

    def bounds():
        for name in INSTANCES:
            for rep in range(5):
                for algorithm in (("mst", "one_tree") if rep % 2 == 0 else ("one_tree", "mst")):
                    yield settings(name, algorithm, rep, regime="bounds")
            yield heuristic(name, "sa", 0, regime="bounds_tuning" if name in TUNING else "eval")

    plans = {
        "scale": scale, "eval_budget": lambda: paired(FORMAL, BUDGETS, REPEATS, "eval", "eval"),
        "time_budget": fixed_time, "bounds": bounds,
    }
    for phase in selected:
        campaign.phase(phase, plans[phase]())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("all", "tune", *PHASES))
    args = parser.parse_args()
    campaign = Campaign()
    log_environment(campaign.core, campaign.binary)
    if args.phase == "tune":
        tune(campaign)
        return
    experiments(campaign, PHASES if args.phase == "all" else (args.phase,), load_config())


if __name__ == "__main__":
    main()
