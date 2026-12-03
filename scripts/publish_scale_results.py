#!/usr/bin/env python3
"""Plot the common scale matrix and publish one Markdown figure gallery."""
import argparse
from collections import Counter, defaultdict
import csv
import json
import math
import os
from pathlib import Path
from statistics import median

from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.ticker import EngFormatter, FuncFormatter, LogLocator, NullLocator, ScalarFormatter

from plot_results import NAMES, plt
from run_benchmarks import COLUMNS, MAIN_TARGETS, NDD_TARGETS, ROOT, WORKLOADS

AXES = {
    "nqueens": ("Board size (N)", "棋盘边长", False),
    "tic-tac-toe": ("Unfixed cells", "4×4×4 棋盘，固定部分 O，全棋盘有 21 个 X", False),
    "game-of-life": ("Grid dimensions", "棋盘尺寸，无对称性约束", False),
    "hamiltonian-cycle": ("Grid dimensions", "棋盘尺寸，按访问步编码", False),
    "knights-tour": ("Grid dimensions", "棋盘尺寸，按步二进制编码位置", False),
    "cnf": ("Variables", "变量数，自由变量生成异或递推约束", True),
    "picotrav": ("Adder width (bits)", "加法器位宽，比较两种进位电路", True),
    "qbf": ("Variable pairs", "变量对数，每对含一个全称变量和一个存在变量", False),
    "apply": ("Variables", "交叉分组的精确基数约束，横轴为变量数", False),
    "relprod": ("State width (bits)", "状态位宽，转移关系为模加一", False),
    "mcnet": ("Independent switches", "独立开关数", False),
}
TITLES = {"nqueens": "N-Queens", **NAMES}
CHARTS = (
    ("time_sec", "Runtime", "运行时间", False),
    ("time_sec", "Runtime", "运行时间（对数）", True),
    ("max_rss_kb", "Peak RSS", "峰值 RSS", False),
    ("max_rss_kb", "Peak RSS", "峰值 RSS（对数）", True),
    ("nodes_created", "Nodes created", "累计创建节点", False),
    ("nodes_alive", "Nodes alive", "结束时驻留节点", False),
)
NODE_METRICS = {"nodes_created": "Cumulative nodes created", "nodes_alive": "Manager-resident nodes at end"}
NODE_FIELDS = ("nodes_created", "nodes_alive", "ndd_nodes_created", "ndd_nodes_alive",
               "bdd_nodes_created", "bdd_nodes_alive")
NDD_COLORS = {"NDD": "#005b91", "NDD-Parallel": "#a33661", "NDD-Origin": "#9a5808"}
NDD_COMPOSITION_NAMES = {"NDD": "NDD", "NDD-Parallel": "Parallel", "NDD-Origin": "Origin", "NDD-GPU": "GPU"}
REFERENCE_COLOR = "#626d7a"
MARKERS = dict(zip(MAIN_TARGETS, ("o", "D", "s", "^", "v", ">", "<", "P", "h", "+", "x", "*", "p")))
REFERENCE_DASHES = ((4, 2), (1, 2), (5, 2, 1, 2), (2, 2))
BDD_FILL, OUTER_FILL = "#536679", "#dfe8ef"
GRID_TASKS = {"game-of-life", "hamiltonian-cycle", "knights-tour"}


def style(backend):
    focus = backend in NDD_COLORS
    dashes = REFERENCE_DASHES[MAIN_TARGETS.index(backend) % len(REFERENCE_DASHES)]
    return dict(marker=MARKERS[backend], color=NDD_COLORS.get(backend, REFERENCE_COLOR),
                label=backend, linewidth=2 if focus else 1.1, markersize=5.5 if focus else 4.7,
                markeredgewidth=1.25 if focus else 0.9, markerfacecolor="none",
                linestyle="-" if focus else (0, dashes), alpha=0.86 if focus else 0.53,
                zorder=4 if focus else 3)


def instance_label(task, size, name):
    if task == "tic-tac-toe" and "-X" in name:
        cells, crosses = name.split("-X")
        return f"{cells} / {crosses} X"
    return name.replace("x", "×") if task in GRID_TASKS else str(size)


def positive(row, key):
    try:
        value = float(row[key])
    except (KeyError, ValueError):
        return False
    return value > 0 and math.isfinite(value)


def successful(row):
    return row["status"] == "ok" and all(positive(row, key) for key in ("time_sec", "max_rss_kb"))


def sample_value(samples, metric):
    values = [float(row[metric]) for row in samples if successful(row)]
    return median(values) if values else float("nan")


def node_counts(samples, metric, backend):
    complete, partial = [], []
    for row in samples:
        if row["status"] != "ok":
            continue
        bdd = row.get(f"bdd_{metric}")
        if backend in NDD_TARGETS:
            outer = row.get(f"ndd_{metric}")
            if bdd not in (None, "") and outer not in (None, ""):
                complete.append((int(bdd), int(outer)))
            elif bdd not in (None, "") or outer not in (None, ""):
                partial.append((int(bdd or 0), int(outer or 0)))
        else:
            legacy_result_size = (metric == "nodes_alive" and row["benchmark"] == "nqueens"
                                  and backend in {"JavaBDD", "JSylvan"})
            count = None if legacy_result_size else row.get(metric)
            if count in (None, ""):
                count = bdd
            if count not in (None, ""):
                complete.append((int(count), 0))
    values = complete or partial
    if values:
        return (*map(median, zip(*values)), not complete)
    return None


def wide_range(values):
    return bool(values) and min(values) > 0 and max(values) / min(values) >= 100


def draw_node_trends(ax, composition, locations, points, metric, geometric_x, use_log):
    for backend in MAIN_TARGETS:
        values = [node_counts(group[backend], metric, backend) for _, _, group in points]
        totals = [sum(counts[:2]) if counts is not None and not counts[2] else math.nan for counts in values]
        ax.plot(locations, totals, **style(backend))
        for x, counts in zip(locations, values):
            if counts is not None and counts[2]:
                ax.plot(x, sum(counts[:2]), marker="x", color=style(backend)["color"], alpha=0.72, zorder=5)
    if use_log:
        ax.set_yscale("log")
        ax.yaxis.set_major_locator(LogLocator(base=10, subs=(1, 3), numticks=17))
        ax.yaxis.set_minor_locator(NullLocator())
    else:
        ax.set_ylim(bottom=0)
    ax.yaxis.set_major_formatter(EngFormatter(sep=""))
    ax.set_ylabel("Nodes" + (" (log scale)" if use_log else ""))

    position = [math.log2(x) for x in locations] if geometric_x else locations
    half = 0.32 * min((right - left for left, right in zip(position, position[1:])), default=1)
    padding = max(1.14 * half, 0.055 * (position[-1] - position[0]))
    low, high = position[0] - padding, position[-1] + padding
    if geometric_x:
        low, high = 2 ** low, 2 ** high
    ax.set_xlim(low, high)
    for y, backend in enumerate(NDD_COLORS):
        for x, center, (_, _, group) in zip(locations, position, points):
            counts = node_counts(group[backend], metric, backend)
            if counts is None:
                continue
            bdd, outer, partial = counts
            if partial:
                composition.plot(x, y, marker="x", color=NDD_COLORS[backend], markersize=5)
            elif bdd + outer:
                left, right = center - half, center + half
                split = left + (right - left) * bdd / (bdd + outer)
                if geometric_x:
                    left, split, right = 2 ** left, 2 ** split, 2 ** right
                composition.barh(y, right - left, height=0.65, left=left, color=OUTER_FILL)
                composition.barh(y, split - left, height=0.65, left=left, color=BDD_FILL)
    composition.set_ylim(len(NDD_COLORS) - 0.5, -0.5)
    composition.set_yticks(range(len(NDD_COLORS)), [NDD_COMPOSITION_NAMES[name] for name in NDD_COLORS], fontsize=8)
    for label, color in zip(composition.get_yticklabels(), NDD_COLORS.values()):
        label.set_color(color)
    composition.tick_params(axis="y", length=0, pad=6)
    for spine in ("top", "left", "right"):
        composition.spines[spine].set_visible(False)
    composition.spines["bottom"].set_color("#b3bcc5")
    ax.tick_params(axis="x", bottom=False, labelbottom=False)


def qualify(rows):
    points = defaultdict(lambda: defaultdict(list))
    for row in rows:
        points[row["series"], int(row["scale"]), row["instance"]][row["implementation"]].append(row)
    plotted, incomplete = defaultdict(list), []
    targets = set(MAIN_TARGETS)
    for (series, scale, name), backends in sorted(points.items()):
        if set(backends) != targets:
            missing = ", ".join(sorted(targets - set(backends)))
            extra = ", ".join(sorted(set(backends) - targets))
            raise ValueError(f"{rows[0]['benchmark']}/{name}: unexpected roster (missing {missing!r}, extra {extra!r})")
        if not any(successful(row) for row in backends["NDD"]):
            raise ValueError(f"{rows[0]['benchmark']}/{name}: missing successful NDD reference")
        issues = []
        for backend, samples in backends.items():
            for row in samples:
                if not successful(row):
                    issue = row["status"] if row["status"] != "ok" else "invalid measurement"
                    issues.append(f"{backend} ({issue})")
        if issues:
            incomplete.append((name, issues))
        plotted[series].append((scale, name, backends))
    if any(len(items) < 2 for items in plotted.values()):
        raise ValueError(f"{rows[0]['benchmark']}: need at least two points in every series")
    return plotted, incomplete


def draw(task, series, column, title, log, path, *, memoized_origin=False, rss_overlay=None,
         limit_points=(), limit_label=""):
    xlabel, _, geometric_x = AXES[task]
    is_rss = column == "max_rss_kb"
    is_nodes = column in NODE_METRICS
    independent_y = task == "apply" and not log
    panels = len(series)
    fig = plt.figure(figsize=(10 if panels == 1 else 12, 5.6 if is_nodes else 4.65))
    grid = fig.add_gridspec(2 if is_nodes else 1, panels,
                           height_ratios=(3.5, 1) if is_nodes else (1,), hspace=0.065)
    heading = NODE_METRICS[column] if is_nodes else title + (" (log scale)" if log else "")
    fig.suptitle(f"{TITLES[task]} · {heading}", fontsize=16, color="#182536", y=0.967)
    groups = [group for points in series.values() for _, _, group in points]
    counts = []
    handles = {True: [], False: []}
    for backend in MAIN_TARGETS:
        if is_nodes:
            available = [node_counts(group[backend], column, backend) for group in groups]
            available = [value for value in available if value is not None]
            counts.extend(available)
        else:
            available = any(not math.isnan(sample_value(group[backend], column)) for group in groups)
        if available:
            handle = Line2D([0], [0], **style(backend))
            if memoized_origin and backend == "NDD-Origin":
                handle.set_label("NDD-Origin (memoized)")
            handles[backend in NDD_COLORS].append(handle)
    if is_rss and rss_overlay is not None:
        backend, metric, appearance = rss_overlay
        if any(not math.isnan(sample_value(group[backend], metric)) for group in groups):
            handles[False].append(Line2D([0], [0], **appearance))
    limit_style = dict(marker="x", color="#8b483b", linestyle="none", markersize=6)
    if limit_points:
        handles[False].append(Line2D([0], [0], label=limit_label, **limit_style))
    for focus, y, cols, font in ((True, 0.913, 3, 9.3), (False, 0.858, 5, 8.3)):
        if handles[focus]:
            fig.legend(handles=handles[focus], ncols=cols, loc="upper center", bbox_to_anchor=(0.5, y),
                       frameon=False, fontsize=font, handlelength=2.45, columnspacing=1.7)
    use_node_log = False
    if is_nodes:
        totals = [bdd + outer for bdd, outer, _ in counts]
        use_node_log = wide_range(totals)
        composition_key = [Patch(facecolor=BDD_FILL, label="Label BDD share"),
                           Patch(facecolor=OUTER_FILL, label="Outer NDD share")]
        if any(partial for _, _, partial in counts):
            composition_key.append(Line2D([0], [0], linestyle="none", marker="x",
                                          color=REFERENCE_COLOR, label="Partial count"))
        fig.legend(handles=composition_key, ncols=len(composition_key), frameon=False, fontsize=8.3,
                   loc="lower center", bbox_to_anchor=(0.5, 0.032), handlelength=1.45)
    fig.subplots_adjust(left=0.105 if panels == 1 else 0.092, right=0.979,
                        bottom=0.16 if is_nodes else 0.145, top=0.716 if panels > 1 else 0.755,
                        wspace=0.27 if independent_y or is_nodes else 0.12)
    left_axis = None
    for index, (operation, points) in enumerate(series.items()):
        ax = fig.add_subplot(grid[0, index], sharey=None if independent_y else left_axis)
        if left_axis is None:
            left_axis = ax
        elif not independent_y:
            ax.tick_params(axis="y", labelleft=False)
        locations = [size for size, _, _ in points]
        labels = [instance_label(task, size, point) for size, point, _ in points]
        if geometric_x:
            ax.set_xscale("log", base=2)
            ax.xaxis.set_minor_locator(NullLocator())
        if is_nodes:
            composition = fig.add_subplot(grid[1, index], sharex=ax)
            panel_log = use_node_log
            if independent_y:
                panel_log = wide_range([sum(count[:2]) for _, _, group in points for backend in MAIN_TARGETS
                                        if (count := node_counts(group[backend], column, backend)) is not None])
            draw_node_trends(ax, composition, locations, points, column, geometric_x, panel_log)
            if index and not independent_y:
                ax.set_ylabel("")
            label_axis = composition
        else:
            for backend in MAIN_TARGETS:
                values = [sample_value(group[backend], column) / (1024 if is_rss else 1)
                          for _, _, group in points]
                ax.plot(locations, values, **style(backend))
            if is_rss and rss_overlay is not None:
                backend, metric, appearance = rss_overlay
                ax.plot(locations, [sample_value(group[backend], metric) / 1024 for _, _, group in points],
                        **appearance)
            if limit_points:
                x, y = zip(*limit_points)
                ax.plot(x, y, **limit_style)
            unit = "s"
            if log:
                ax.set_yscale("log")
                if is_rss:
                    ax.yaxis.set_major_locator(LogLocator(base=10, subs=(1, 3), numticks=10))
                    ax.yaxis.set_major_formatter(ScalarFormatter())
                    ax.yaxis.set_minor_locator(NullLocator())
            else:
                ax.set_ylim(bottom=0)
                if not is_rss:
                    visible = (points,) if independent_y else series.values()
                    maximum = max(float(row[column]) for panel in visible for _, _, group in panel
                                  for repetitions in group.values() for row in repetitions if successful(row))
                    factor = 1
                    if limit_points:
                        maximum = max(maximum, *(value for _, value in limit_points))
                    if maximum < 0.001:
                        factor, unit = 1_000_000, "µs"
                    elif maximum < 1:
                        factor, unit = 1_000, "ms"
                    ax.yaxis.set_major_formatter(FuncFormatter(lambda value, _, scale=factor: f"{value * scale:g}"))
            if index == 0 or independent_y:
                metric = "Wall time" if column == "wall_sec" else "Runtime"
                rss_label = "Memory (MiB)" if rss_overlay is not None else "Peak RSS (MiB)"
                ax.set_ylabel(rss_label if is_rss else f"{metric} ({unit})")
            label_axis = ax
        label_axis.set_xticks(locations, labels)
        label_axis.set_xlabel(xlabel, labelpad=7)
        ax.grid(axis="y", color="#e0e5eb", linewidth=0.8)
        ax.set_axisbelow(True)
        ax.margins(x=0.055, y=0.08)
        ax.tick_params(axis="both", labelsize=9, colors="#435363", length=3)
        if is_nodes:
            ax.tick_params(axis="x", bottom=False, labelbottom=False)
            composition.tick_params(axis="x", labelsize=9, colors="#435363", length=3)
        if operation:
            ax.set_title(operation, fontsize=11, color="#26374a")
        for spine in ("top", "right"):
            ax.spines[spine].set_visible(False)
        ax.spines["bottom"].set_color("#b3bcc5")
        ax.spines["left"].set_color("#b3bcc5")
    fig.savefig(path, dpi=150, facecolor="white")
    plt.close(fig)


def explorer_task(task, plotted, charts, memoized_origin):
    metrics = dict((column, NODE_METRICS.get(column, title)) for column, title, _, _ in charts)
    series = {}
    for operation, points in plotted.items():
        series[operation] = []
        for size, name, group in points:
            values = {}
            for backend, samples in group.items():
                status = sorted({row["status"] for row in samples if row["status"] != "ok"})
                entry = {}
                if not any(successful(row) for row in samples):
                    entry["status"] = ", ".join(status) or "Invalid measurement"
                for column in metrics:
                    if column in NODE_METRICS:
                        value = node_counts(samples, column, backend)
                    else:
                        value = sample_value(samples, column)
                        value = (value / (1024 if column == "max_rss_kb" else 1)
                                 if math.isfinite(value) else None)
                    if value is not None:
                        entry[column] = value
                values[backend] = entry
            series[operation].append(dict(size=size, label=instance_label(task, size, name),
                                          values=values))
    return dict(name=TITLES[task], axis=AXES[task][0], geometric=AXES[task][2],
                metrics=metrics, series=series, memoizedOrigin=memoized_origin)


def write_explorer(output, tasks, extra_backends=None):
    backends = {}
    for backend in MAIN_TARGETS:
        appearance = style(backend)
        backends[backend] = dict(color=appearance["color"], marker=appearance["marker"],
                                 alpha=appearance["alpha"], focus=backend in NDD_COLORS,
                                 dash=[] if backend in NDD_COLORS else appearance["linestyle"][1])
    backends.update(extra_backends or {})
    payload = dict(tasks=tasks, backends=backends, bddFill=BDD_FILL, outerFill=OUTER_FILL)
    encoded = json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    template = Path(__file__).with_name("benchmark_explorer.html").read_text(encoding="utf-8")
    (output / "explorer.html").write_text(template.replace("__BENCHMARK_DATA__", encoded.replace("<", "\\u003c")),
                                         encoding="utf-8")


def gallery(output, rows, optimized=False, release=False, nodes_only=False):
    tasks = [task for task in WORKLOADS if task in rows]
    node_table = output / "node-statistics.csv"
    supplemented = {}
    if node_table.is_file():
        with node_table.open(newline="") as stream:
            for row in csv.DictReader(stream):
                key = row["benchmark"], row["instance"], row["implementation"], row["repeat"]
                supplemented[key] = {field: row[field] for field in NODE_FIELDS}
    links = []
    for task in tasks:
        title = TITLES[task]
        anchor = title.lower().replace("'", "").replace(" ", "-")
        links.append(f"[{title}](#{anchor})")
    run = output / "run.json"
    metadata = json.loads(run.read_text()) if run.exists() else {}
    life_projection = metadata.get("workload_variants", {}).get("game-of-life", {}).get("projection")
    memoized_life = life_projection == "memoized" or metadata.get("args", {}).get("life_projection") == "memoized"
    worker_counts = {row["workers"] for task in tasks for row in rows[task] if row["workers"]
                     and row["implementation"] in {"Sylvan", "JSylvan", "NDD-Parallel"}}
    sizes = ["各任务按新版 NDD 的实测耗时选规模，N-Queens 固定为 N=8–13。"]
    sources = []
    if optimized:
        sizes = [
            "本页沿用优化前的实例档位，方便在同一输入上比较。N-Queens 使用原项目入口，固定 N=8–13。"
            "库优化后部分原档位已经进入毫秒级。",
            "Tic-Tac-Toe 的各后端均使用局部约束优先布局。NDD 各版本在 Tic-Tac-Toe 中用每字段 8 格，"
            "CNF 用每字段 4 变量，Knight’s Tour 用每字段两步。",
            "所有 NDD 点来自优化后实测。其他后端在输入和构造相同的情况下沿用历史测量。",
        ]
        sources = ["[逐点来源](provenance.csv) · [优化前图表](../scale/README.md)"
                   " · [A/B 诊断报告](../ndd-optimization/README.md)", ""]
    headers = [
        "# NDD Benchmark 完整折线图（优化后）" if optimized else "# NDD Benchmark 折线图", "",
        "[交互图表](explorer.html) · [合并 CSV](metrics.csv)"
        + (" · [运行配置](run.json)" if run.exists() else ""), "",
        *sources,
        "统一参测后端为 " + "、".join(MAIN_TARGETS) + "。NDD 即 NDD-SoA。",
        "CUDD、Sylvan 和 JSylvan 使用各库默认的补边实现。", "",
        "本批 Sylvan、JSylvan 和 NDD-Parallel 的 worker 数为 " + "、".join(sorted(worker_counts)) + "。", "",
        *sizes,
        "图上只绘制成功实测，其他后端的缺测留空，原因记录在任务 CSV 中。"
        "单次测量直接绘制，重复测量取中位数。",
        "运行时间使用任务内部计时。N-Queens 包含管理器初始化，Apply 和 RelProd 单列并绘制操作时间。"
        "McNet 包含符号转移系统构建、可达性和死锁分析。"
        "峰值 RSS 由 GNU time 记录，覆盖整个进程，包括预分配和导入。", "",
        "NDD 的三个版本用彩色实线，其余库用灰色虚线和不同标记。每项任务有六张基础图。"
        "节点图上方是总量趋势，下方按档位显示三版 NDD 的节点构成。深色为标签 BDD，浅色为外层 NDD。"
        "单独的叉号表示部分计数，空位表示未取得对应计数。", "",
        "网格横轴按格子数定位，标签标出棋盘尺寸。CNF 和 Picotrav 使用对数横轴。", "",
        " · ".join(links), "",
        "| 任务 | 横轴 | 图中尺度 | NDD 首档至末档 |",
        "| --- | --- | --- | --- |",
    ]
    if release:
        diagnostics = [
            f"[{label}](diagnostics/{task}/README.md)"
            for task, label in (("game-of-life", "Game of Life quantification"),
                                ("ndd-parallel", "NDD-Parallel validation"),
                                ("javabdd-c", "JavaBDD-C variable capacity"), ("dd-bdd", "DD-BDD count cache"),
                                ("hamiltonian-cycle", "Hamiltonian Cycle model counts"))
            if (output / "diagnostics" / task / "README.md").is_file()
        ]
        headers = [
            "# Benchmark figures", "",
            "[Interactive explorer](explorer.html) · [Raw measurements](metrics.csv) · [Run configuration](run.json)"
            f" · [English README]({os.path.relpath(ROOT / 'README.md', output)})"
            f" · [中文说明]({os.path.relpath(ROOT / 'README.zh-CN.md', output)})", "",
            f"{len(tasks)} workloads and {len(MAIN_TARGETS)} implementations. "
            "Sylvan, JSylvan and NDD-Parallel use " + ", ".join(sorted(worker_counts)) + " workers.", "",
            "Runtime uses the workload timer, with process wall time used for the original JavaBDD and "
            "JSylvan N-Queens entry points. Apply and RelProd also show process wall time. "
            "Peak RSS includes startup, reconstruction and result validation. "
            "A gap means the implementation reached a resource limit or that the paired point was skipped.", "",
            "The three NDD variants use colored solid lines. Other implementations use gray dashed lines and distinct markers. "
            "The interactive explorer opens offline. Use its implementation controls to narrow the comparison and select "
            "a scale to read the exact values.", "",
            "Each workload has six core figures. Apply and RelProd also plot process wall time. "
            "Node charts show total counts above per-scale NDD composition. Dark segments represent label BDD nodes "
            "and light segments represent outer NDD nodes. An isolated cross marks a partial count. "
            "Gaps can also indicate an unavailable counter.", "",
            *(["[Node statistics CSV](node-statistics.csv) records which counts came from the original run or the "
               "supplemental replay. Adiar's on-disk node writes are recorded in `nodes_written`.", ""] if supplemented else []),
            *([" · ".join(diagnostics), ""] if diagnostics else []),
            " · ".join(links), "",
            "| Workload | Axis | Instances | NDD at first and last instance |",
            "| --- | --- | --- | --- |",
        ]
    sections, explorer = [], {}
    for task in tasks:
        directory = output / task
        figures = directory / "figures"
        figures.mkdir(parents=True, exist_ok=True)
        data = rows[task]
        plotted, incomplete = qualify([
            {**row, **supplemented.get((task, row["instance"], row["implementation"], row["repeat"]), {})}
            for row in data
        ])
        spans, durations = [], []
        for operation, points in plotted.items():
            labels = (", " if release else "、").join(name.split("-", 1)[0].replace("x", "×") for _, name, _ in points)
            spans.append(f"{operation} {labels}" if operation else labels)
            low, high = (sample_value(points[i][2]["NDD"], "time_sec") for i in (0, -1))
            duration = f"{low:.3g}–{high:.3g} s"
            durations.append(f"{operation} {duration}" if operation else duration)
        axis = AXES[task][0 if release else 1]
        headers.append(f"| {TITLES[task]} | {axis} | {' / '.join(spans)} | {' / '.join(durations)} |")
        if not nodes_only:
            with (directory / "metrics.csv").open("w", newline="") as stream:
                writer = csv.DictWriter(stream, COLUMNS)
                writer.writeheader()
                for row in data:
                    relative = {key: f"../{row[key]}" for key in ("stdout", "stderr") if row[key]}
                    writer.writerow({**row, **relative})
        csv_label = "Raw measurements" if release else "逐次测量 CSV"
        sections.extend(["", f"## {TITLES[task]}", "", f"[{csv_label}]({task}/metrics.csv)", ""])
        if task == "game-of-life" and memoized_life:
            sections.extend(["The NDD engines memoize single-field existential quantification. "
                             "NDD-Origin uses the benchmark patch documented in the quantification diagnostic.", ""])
        if task == "nqueens":
            sections.extend([
                "The original JavaBDD and JSylvan entry points use the CSV's `nodes_alive` field for the final "
                "result diagram size. The node figure uses manager-resident counts from the supplemental replay when available. "
                "The historical NDD entry points sample residency after their final garbage collection.", "",
            ] if release else [
                "JavaBDD 和 JSylvan 的原入口将结果图节点数写入 CSV 的 `nodes_alive`。图中使用补测获得的管理器驻留节点数。"
                "两版 NDD 的历史入口在最后一次垃圾回收后采样驻留节点数。", "",
            ])
        if incomplete:
            sections.extend(["Missing points" if release else "以下后端在对应规模缺测。", ""])
            sections.extend(f"- {name} · {', '.join(issues)}" for name, issues in incomplete)
            sections.append("")
        if release:
            for metric, description in NODE_METRICS.items():
                unavailable, partial = [], []
                for backend in MAIN_TARGETS:
                    samples = [group[backend] for points in plotted.values() for _, _, group in points
                               if any(row["status"] == "ok" for row in group[backend])]
                    counts = [node_counts(group, metric, backend) for group in samples]
                    if samples and not any(value is not None for value in counts):
                        unavailable.append(backend)
                    if any(value is not None and value[2] for value in counts):
                        partial.append(backend)
                notes = []
                if unavailable:
                    notes.append("No counter from " + ", ".join(unavailable) + ".")
                if partial:
                    notes.append("Partial counts from " + ", ".join(partial) + ".")
                if notes:
                    sections.extend([f"**{description}.** {' '.join(notes)}", ""])
        diagnosis = "runs/origin-cnf-upper/README.md"
        if optimized and task == "cnf" and (output / diagnosis).is_file():
            sections.extend([f"[NDD-Origin 大档的 JVM 诊断]({diagnosis})", ""])
        charts = CHARTS
        if (optimized or release) and task in {"apply", "relprod"}:
            charts += (("wall_sec", "Process wall time", "进程总耗时（对数）", True),)
        memoized_origin = task == "game-of-life" and memoized_life
        explorer[task] = explorer_task(task, plotted, charts, memoized_origin)
        for column, title, caption, log in charts:
            filename = f"{task}_{column}{'_log' if log else ''}.png"
            if not nodes_only or column in NODE_METRICS:
                draw(task, plotted, column, title, log, figures / filename, memoized_origin=memoized_origin)
            label = title + (" (log scale)" if log else "") if release else caption
            sections.extend([f"![{TITLES[task]} {label}]({task}/figures/{filename})", ""])
        if output == ROOT / "results/scale":
            project = ROOT / "benchmarks" / task / "results/scale-report"
            project.parent.mkdir(exist_ok=True)
            if not project.exists() and not project.is_symlink():
                project.symlink_to(os.path.relpath(directory, project.parent), target_is_directory=True)
    write_explorer(output, explorer)
    (output / "README.md").write_text("\n".join(headers + sections), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="Directory containing the scale run's metrics.csv")
    parser.add_argument("--optimized", action="store_true", help="Publish the optimized revisions of the common scale workloads")
    parser.add_argument("--release", action="store_true", help="Publish the final measurement matrix in English")
    parser.add_argument("--nodes-only", action="store_true", help="Refresh the node figures and gallery index")
    args = parser.parse_args()
    output = args.output.resolve()
    rows = defaultdict(list)
    with (output / "metrics.csv").open(newline="") as stream:
        for row in csv.DictReader(stream):
            rows[row["benchmark"]].append(row)
    if not rows:
        parser.error("metrics.csv is empty")
    for task, data in rows.items():
        print(task, dict(Counter(row["status"] for row in data)))
    gallery(output, rows, optimized=args.optimized, release=args.release, nodes_only=args.nodes_only)


if __name__ == "__main__":
    main()
