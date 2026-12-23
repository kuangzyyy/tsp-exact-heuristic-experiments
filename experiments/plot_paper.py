"""用实验统计表绘制论文中的六幅图，输出矢量 PDF。"""

import json
from fractions import Fraction
from math import ceil

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib import font_manager
from matplotlib.ticker import NullLocator

from common import INSTANCES, LIMIT, MIB, RESULTS


ALGORITHMS = {
    "hk": ("Held–Karp", "#244966", "o"),
    "greedy": ("贪心 2-opt", "#a75226", "s"),
    "sa": ("SA", "#14776f", "D"),
}


def configure_fonts():
    available = set(font_manager.get_font_names())
    for font in ("Microsoft YaHei", "Noto Sans CJK SC", "Noto Sans SC", "PingFang SC", "SimHei"):
        if font in available:
            plt.rcParams["font.family"] = [font, "DejaVu Sans"]
            break
    else:
        raise RuntimeError("请先安装可显示中文的字体，例如 Noto Sans CJK SC。")
    plt.rcParams.update({
        "font.size": 10.5,
        "axes.titlesize": 11,
        "axes.labelcolor": "#27343d",
        "axes.edgecolor": "#83939e",
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.axisbelow": True,
        "grid.color": "#dbe2e7",
        "xtick.color": "#27343d",
        "ytick.color": "#27343d",
        "legend.frameon": False,
        "pdf.fonttype": 42,
    })


def read_table(name):
    return pd.read_csv(RESULTS / "tables" / f"{name}.csv")


def save(fig, name):
    directory = RESULTS / "figures"
    directory.mkdir(parents=True, exist_ok=True)
    fig.savefig(directory / f"{name}.pdf", bbox_inches="tight", pad_inches=0.05)
    plt.close(fig)


def scale_resources():
    scale = read_table("scale")
    cities = sorted(scale["city_count"].unique())
    positions = range(len(cities))
    fig, (time_ax, memory_ax) = plt.subplots(1, 2, figsize=(7.4, 2.75), layout="constrained")
    panels = (
        (time_ax, "median_ms", "求解用时（ms）"),
        (memory_ax, "median_peak_mib", "峰值内存（MiB）"),
    )
    for ax, metric, title in panels:
        ax.set_title(title, loc="left")
        ax.set(yscale="log", xlabel="城市数（按测试组排列）")
        ax.set_xticks(positions, cities)
        ax.yaxis.set_minor_locator(NullLocator())
        ax.grid(axis="y")
        for algorithm, (label, color, marker) in ALGORITHMS.items():
            values = scale[scale["algorithm"] == algorithm].set_index("city_count")[metric]
            ax.plot(positions, values.reindex(cities), color=color, marker=marker, label=label,
                    markersize=4.5, linewidth=1.5, markerfacecolor="white")
    memory_ax.axhline(LIMIT / MIB, color="#697783", linestyle="--", linewidth=1)
    memory_ax.set_ylim(top=2200)
    memory_ax.annotate("1 GiB 上限", (0.98, LIMIT / MIB), xycoords=("axes fraction", "data"),
                       xytext=(0, 4), textcoords="offset points", ha="right", va="bottom", fontsize=9)
    time_ax.legend(loc="upper left", fontsize=9, labelspacing=0.3, borderaxespad=0.2)

    # Missing measurements stay absent. Verify the reason against the run records.
    with (RESULTS / "raw/scale.jsonl").open(encoding="utf-8") as source:
        runs = (json.loads(line) for line in source)
        blocked = sorted({INSTANCES[row["instance_id"]][0] for row in runs
                          if row["algorithm"] == "hk" and row["status"] == "memory_limit_predicted"})
    if blocked:
        fig.supxlabel(f"Held–Karp 在 {'、'.join(map(str, blocked))} 个城市时因内存预检超限停止",
                     fontsize=9.5, color="#435563")
    save(fig, "paper_scale_resources")


def evaluation_results():
    gaps = read_table("eval_budget").pivot(
        index=["search_budget", "city_count"], columns="algorithm", values="mean_gap"
    )
    averages = gaps.groupby(level="search_budget").mean()
    fig, ax = plt.subplots(figsize=(7.1, 2.45), layout="constrained")
    positions = range(len(averages))
    for algorithm in ("greedy", "sa"):
        label, color, marker = ALGORITHMS[algorithm]
        ax.plot(positions, averages[algorithm], label=label, color=color, marker=marker,
                linewidth=1.8, markersize=5.5, markerfacecolor="white")
    ax.set_xticks(positions, [f"{budget:,}" for budget in averages.index])
    ax.set(xlabel="评估次数", ylabel="平均偏差（%）", ylim=(0, None))
    ax.grid(axis="y")
    ax.legend(loc="upper right")
    save(fig, "paper_eval_mean")

    at_100k = gaps.loc[100_000].sort_index()
    difference = at_100k["sa"] - at_100k["greedy"]
    fig, ax = plt.subplots(figsize=(7.1, 2.4), layout="constrained")
    colors = [ALGORITHMS["sa" if value < 0 else "greedy"][1] for value in difference]
    ax.bar(range(len(difference)), difference, color=colors, width=0.6)
    ax.axhline(0, color="#526573", linewidth=0.9)
    ax.set_xticks(range(len(difference)), difference.index)
    ax.set(xlabel="城市数", ylabel="SA 减贪心（百分点）")
    ax.grid(axis="y")
    ax.text(0.01, 0.92, "正值：贪心偏差较小", transform=ax.transAxes, color=ALGORITHMS["greedy"][1])
    ax.text(0.99, 0.07, "负值：SA 偏差较小", transform=ax.transAxes, ha="right", color=ALGORITHMS["sa"][1])
    save(fig, "paper_eval_by_city")


def timed_case():
    times = read_table("time_budget").query("city_count == 17").set_index(["algorithm", "search_budget"])
    budgets = sorted(times.index.unique("search_budget"))
    fig, ax = plt.subplots(figsize=(7.1, 1.92), layout="constrained")
    colors = plt.get_cmap("Blues")
    for y, algorithm in enumerate(ALGORITHMS):
        result = "proof_count" if algorithm == "hk" else "optimum_count"
        for x, budget in enumerate(budgets):
            record = times.loc[(algorithm, budget)]
            successes, runs = int(record[result]), int(record["runs"])
            proportion = successes / runs
            ax.bar(x, 0.79, bottom=y - 0.395, width=0.94, color=colors(0.10 + 0.75 * proportion))
            ax.text(x, y, f"{successes}/{runs}", ha="center", va="center", fontsize=12,
                    color="white" if proportion >= 0.65 else "#193346")
    ax.set_yticks(range(3), ["Held–Karp · 证明最优", "贪心 2-opt · 达到官方最优值", "SA · 达到官方最优值"])
    ax.set_xticks(range(len(budgets)), budgets)
    ax.set(xlim=(-0.5, len(budgets) - 0.5), ylim=(2.5, -0.5), xlabel="搜索预算（ms）")
    ax.spines[["left", "bottom"]].set_visible(False)
    ax.tick_params(length=0)
    save(fig, "paper_timed_17")


def reliability():
    records = read_table("reliability").dropna(subset="city_count")
    cities = sorted(records["city_count"].astype(int).unique())
    eligible = set(records.loc[records["scale_group"] == "within_budget", "city_count"])
    split = len(eligible)
    outcomes = (
        ("proved", "按时证明最优", "#244966", "white"),
        ("matched", "按时达到官方最优值", "#14776f", "white"),
        ("other_route", "按时交付较长路线", "#a8c8ce", "#193346"),
        ("missed", "未按时交付", "#e9edf0", "#435563"),
    )
    fig, panels = plt.subplots(3, 1, figsize=(7.1, 3.25), sharex=True, layout="constrained")
    for ax, (algorithm, (label, _, _)) in zip(panels, ALGORITHMS.items(), strict=True):
        data = records[records["algorithm"] == algorithm].set_index("city_count").loc[cities]
        runs = int(data["runs"].max())
        bottom = np.zeros(len(cities))
        for metric, legend, color, text_color in outcomes:
            values = data[metric].to_numpy()
            bars = ax.bar(range(len(cities)), values, bottom=bottom, width=0.64, color=color, label=legend)
            ax.bar_label(bars, labels=[str(value) if value > 1 else "" for value in values],
                         label_type="center", fontsize=9, color=text_color)
            for bar, value in zip(bars, values, strict=True):
                if value == 1:
                    ax.annotate("1", (bar.get_x() + bar.get_width(), bar.get_y() + 0.5),
                                xytext=(2, 0), textcoords="offset points", va="center", fontsize=9)
            bottom += values
        ax.set_ylabel(label, rotation=0, ha="right", va="center", labelpad=12)
        ax.set(ylim=(0, runs), yticks=[], xlim=(-0.55, len(cities) - 0.45))
        ax.spines[["left", "bottom"]].set_visible(False)
        ax.tick_params(axis="x", length=0)
        if 0 < split < len(cities):
            ax.axvline(split - 0.5, color="#9aa7b0", linewidth=0.8, linestyle="--")

    if 0 < split < len(cities):
        panels[0].text((split - 1) / 2, 1.1, "先前能在预算内求解",
                       transform=panels[0].get_xaxis_transform(), ha="center", fontsize=10)
        panels[0].text((split + len(cities) - 1) / 2, 1.1, "其余测试数据",
                       transform=panels[0].get_xaxis_transform(), ha="center", fontsize=10)
    panels[-1].set_xticks(range(len(cities)), cities)
    panels[-1].set_xlabel("城市数")
    fig.legend(*panels[0].get_legend_handles_labels(), loc="outside lower center", ncols=4,
               columnspacing=0.9, handlelength=1.2, fontsize=9.5)
    save(fig, "paper_reliability")


def bound_case():
    bound, = read_table("bounds").query("city_count == 442 and bound_type == 'one_tree'").itertuples()
    route = int(bound.upper)
    official = int(bound.official)
    lower = int(bound.lower)
    actual = 100 * Fraction(route - official, official)
    upper_limit = 100 * Fraction(route - lower, lower)
    # Round a guaranteed upper bound upward at the precision used in the paper.
    ceiling_label = ceil(100 * upper_limit) / 100
    fig, ax = plt.subplots(figsize=(7.1, 1.75), layout="constrained")
    widths = [float(actual), float(upper_limit)]
    ax.barh([0, 1], widths, height=0.44, color=["#14776f", "#244966"])
    for row, (width, value) in enumerate(zip(widths, (float(actual), ceiling_label), strict=True)):
        ax.annotate(f"{value:.2f}%", (width, row), xytext=(-5, 0), textcoords="offset points",
                    ha="right", va="center", color="white")
    # The tolerance is the example requirement discussed in the paper.
    tolerance = 20
    ax.axvline(tolerance, color="#a75226", linestyle="--", linewidth=1.2)
    ax.text(tolerance, 1.04, f"允许误差 {tolerance}%", transform=ax.get_xaxis_transform(),
            color="#a75226", ha="center", fontsize=10)
    ax.set_yticks([0, 1], [f"实际偏差\n官方最优值 {official:,}", f"偏差上限\n1-tree 下界 {lower:,}"])
    ax.set(xlim=(0, max(tolerance, float(upper_limit)) * 1.2), ylim=(1.52, -0.52),
           xlabel=f"相对最优值的偏差（%），可行路线长度 {route:,}")
    ax.grid(axis="x")
    save(fig, "paper_bound_442")


def main():
    configure_fonts()
    scale_resources()
    evaluation_results()
    timed_case()
    reliability()
    bound_case()
    print(f"已生成论文的六幅图：{RESULTS / 'figures'}")


if __name__ == "__main__":
    main()
