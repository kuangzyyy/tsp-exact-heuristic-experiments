# 对称旅行商问题算法对比实验

本仓库提供 Held–Karp、贪心 2-opt、模拟退火和两种误差下界的实现，以及课程报告使用的数据预处理、实验调度、统计与绘图脚本。

## 数据

研究使用 TSPLIB 的 21 个对称旅行商实例，其中 8 个用于规模与可靠性实验，3 个用于模拟退火参数预实验，10 个用于固定评估次数的比较。实例名称和分组见 `experiments/common.py`。脚本从 [TSPLIB 官方数据目录](https://comopt.ifi.uni-heidelberg.de/software/TSPLIB95/tsp/tspindex.html) 下载实例，并用 [官方最优值列表](https://comopt.ifi.uni-heidelberg.de/software/TSPLIB95/tsp/TSP-BEST.html) 核对最优值。

## 运行

在仓库根目录使用 Python 3.13，以及支持 C++17 的编译器。Windows 可用 Visual Studio C++ Build Tools，调用下列命令创建环境和构建求解器。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\build.cmd
```

用 Python 依次运行这些步骤。统计步骤生成的 `scale.csv` 用于可靠性实验的分组。

```powershell
.\.venv\Scripts\python.exe experiments/download_data.py
.\.venv\Scripts\python.exe experiments/preprocess_data.py
.\.venv\Scripts\python.exe experiments/run_experiments.py all
.\.venv\Scripts\python.exe experiments/analyze_results.py
.\.venv\Scripts\python.exe experiments/reliability.py --collect
.\.venv\Scripts\python.exe experiments/plot_paper.py
```

`all` 依次运行规模、固定评估次数、17 城市限时案例和数学下界实验。也可将 `all` 分别替换为 `scale`、`eval_budget`、`time_budget` 或 `bounds`，单独复跑对应实验。运行记录与统计结果会分别写入 `results/raw/` 和 `results/tables/`。

上述命令使用 `configs/frozen.json` 中报告所用的参数。若要独立复做参数预实验，将环境变量 `TSP_OUTPUT_DIR` 指向新的输出目录，并运行 `.\.venv\Scripts\python.exe experiments/run_experiments.py tune`。搜索时间和内存占用会随机器而变化，评估次数、数据分组和随机种子由代码确定。

## 论文插图

`experiments/plot_paper.py` 读取 `results/tables/` 中的 `scale.csv`、`eval_budget.csv`、`time_budget.csv`、`reliability.csv` 和 `bounds.csv`。规模图还从 `results/raw/scale.jsonl` 读取内存预检结果。运行脚本后，六幅 `paper_*.pdf` 写入 `results/figures/`。在没有可用中文字体的环境中，先安装 Noto Sans CJK SC。复跑实验的用时、内存和限时成功次数可能随运行环境变化。
