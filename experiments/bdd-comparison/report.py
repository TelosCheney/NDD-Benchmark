"""Summarize validated BDD performance and produce the result figures."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
from statistics import median

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
import numpy as np

ENGINES = ("CUDD", "Sylvan", "WarpDD")
COLORS = ("#205a9b", "#ba5229", "#167658")
MARKERS = ("o", "s", "^")
PANELS = (("queens", "", "N-Queens"), ("apply", "and", "Apply AND"), ("apply", "or", "Apply OR"))
METRICS = ("wall_sec", "apply_ms", "import_ms", "host_peak_kib", "device_bytes")
FAILURE = {"timeout": "超时", "arena_capacity": "GPU 容量上限", "memory_limit": "内存上限",
           "unverified": "校验未完成", "invalid_result": "校验失败", "error": "错误"}


def read(path):
    if not path.exists():
        return []
    with path.open() as file:
        return list(csv.DictReader(file))


def signature(row):
    return row["benchmark"], row["instance"], row["engine"]


def summarize(out):
    primary = read(out / "runs.csv")
    expanded = read(out / "expanded.csv") + read(out / "wide-ids.csv") + read(out / "queens15-gpu-rechecks.csv")
    cells = defaultdict(list)
    checks = {}
    for row in [*primary, *expanded]:
        if row["phase"].endswith("validation"):
            checks[signature(row), row["phase"]] = row
        if row["phase"].endswith("formal"):
            cells[signature(row), row["phase"]].append(row)
    figures = {}
    for (key, phase), rows in cells.items():
        checked = checks.get((key, phase.replace("formal", "validation")))
        success = [r for r in rows if r["status"] == "ok" and checked and checked["status"] == "ok"]
        status = Counter(r["status"] if r["status"] != "ok" else checked["status"] if checked else "unverified"
                         for r in rows)
        profile = {"formal": "primary", "wide-ids-queue-formal": "wide-ids",
                   "wide28-gc-queue-formal": "wide28-gc"}.get(phase, phase.removesuffix("-formal"))
        item = dict(benchmark=key[0], instance=key[1], engine=key[2], workers=rows[0]["workers"],
                    profile=profile, attempts=len(rows),
                    validated=len(success), statuses=" / ".join(f"{label}={count}" for label, count in status.items()),
                    count=checked["count"] if success else "", result_nodes=checked["result_nodes"] if success else "")
        for metric in METRICS:
            data = [float(r[metric]) for r in success if r[metric]]
            item[metric] = median(data) if data else ""
            item[metric+"_min"] = min(data) if data else ""
            item[metric+"_max"] = max(data) if data else ""
        if key not in figures or figures[key]["validated"] == 0 and success:
            figures[key] = item
    return figures, primary, expanded


def labels(data, task, op):
    return sorted({instance for family, instance, _ in data if family == task
                   and (not op or instance.endswith("-"+op))}, key=number)


def number(instance):
    return int(instance.split("-")[0])


def panel(ax, data, task, operation, title, metric, divisor, unit, memory=False):
    instances = labels(data, task, operation)
    x = np.array([number(instance) for instance in instances])
    ax.set_title(title, loc="left", fontsize=13, fontweight="semibold", pad=10)
    ax.set_xticks(x)
    ax.set_xlabel("Board size" if task == "queens" else "Boolean variables", fontsize=9)
    ax.set_ylabel(unit, fontsize=9)
    ax.set_yscale("log")
    ax.tick_params(labelsize=8)
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(axis="y", alpha=.24)
    ax.margins(x=.1)

    def draw(engine, field, color, marker, line):
        series = [data.get((task, case, engine), {}) for case in instances]
        def array(name):
            return np.array([r[name]/divisor if r.get(name) else np.nan for r in series])
        m, lo, hi = (array(field+s) for s in ("", "_min", "_max"))
        if not np.isfinite(m).any():
            return
        ax.plot(x, m, color=color, marker=marker, markersize=5, linewidth=1.75, linestyle=line)
        ax.errorbar(x, m, yerr=(m-lo, hi-m), fmt="none", ecolor=color, capsize=2.5, alpha=.5)
        for profile, symbol in (("expanded", marker), ("wide-ids", "P"), ("wide27", "X"), ("wide28", "X"),
                                ("wide28-gc", "X"),
                                ("sylvan-deque", "D")):
            special = [i for i, row in enumerate(series) if row.get("profile") == profile and np.isfinite(m[i])]
            if special:
                ax.scatter(x[special], m[special], marker=symbol, s=42, facecolors="white", edgecolors=color,
                           linewidth=1.3, zorder=5)

    for name, color, marker in zip(ENGINES, COLORS, MARKERS, strict=True):
        draw(name, metric, color, marker, "-")
    if memory:
        # Both host KiB and device bytes are displayed in MiB.
        divisor = 2**20
        draw("WarpDD", "device_bytes", COLORS[-1], "D", "--")


def figure(data, target, mode):
    panels = PANELS[1:] if mode == "apply-wall" else PANELS
    fig, axes = plt.subplots(ncols=len(panels), figsize=(4.15*len(panels), 4.45), squeeze=False)
    fig.subplots_adjust(left=.085, right=.98, top=.73, bottom=.22, wspace=.36)
    title = {"runtime": "Fixed-order BDD runtime", "memory": "Peak host and device memory",
             "apply-wall": "Apply cold-process wall time"}[mode]
    fig.text(.085, .94, title, fontsize=22, fontweight="semibold")
    subtitle = {"runtime": "Compact Row-Star construction and single resident Apply",
                "memory": "Host RSS and GPU buffers allocated by WarpDD",
                "apply-wall": "Process launch, operand import, one Apply, and teardown"}[mode]
    fig.text(.085, .877, subtitle, fontsize=11, color="#516272")
    handles = [Line2D([], [], color=color, label=name, marker=marker)
               for name, color, marker in zip(ENGINES, COLORS, MARKERS, strict=True)]
    if mode == "memory":
        handles.append(Line2D([], [], color=COLORS[-1], label="Device allocation", marker="D", linestyle="--"))
    if any(row["profile"] == "expanded" for row in data.values()):
        handles.append(Line2D([], [], color=COLORS[-1], label="Expanded arena", marker="^",
                              markerfacecolor="white", linestyle="none"))
    if any(row["profile"] == "wide-ids" for row in data.values()):
        handles.append(Line2D([], [], color=COLORS[-1], label="26-bit edge IDs", marker="P",
                              markerfacecolor="white", linestyle="none"))
    for profile, label in (("wide27", "27-bit edge IDs"), ("wide28", "28-bit edge IDs"),
                           ("wide28-gc", "28-bit edge IDs + GC")):
        if any(row["profile"] == profile for row in data.values()):
            handles.append(Line2D([], [], color=COLORS[-1], label=label, marker="X",
                                  markerfacecolor="white", linestyle="none"))
    if any(row["profile"] == "sylvan-deque" for row in data.values()):
        handles.append(Line2D([], [], color=COLORS[1], label="Larger Lace deque", marker="D",
                              markerfacecolor="white", linestyle="none"))
    fig.legend(handles=handles, ncol=len(handles), loc="upper left", bbox_to_anchor=(.075,.863), frameon=False,
               fontsize=9)
    for ax, (task, op, label) in zip(axes[0], panels, strict=True):
        if mode == "memory":
            metric, divisor, unit = "host_peak_kib", 1024, "Peak memory (MiB)"
        elif task == "apply" and mode != "apply-wall":
            metric, divisor, unit = "apply_ms", 1, "Apply latency (ms)"
        else:
            metric, divisor, unit = "wall_sec", 1, "Cold wall time (s)"
        panel(ax, data, task, op, label, metric, divisor, unit, mode == "memory")
    fig.text(.085, .065, "Medians and observed ranges of verified samples. Missing configurations are listed in the report.",
             fontsize=9, color="#516272")
    fig.savefig(target, dpi=190)
    plt.close(fig)


def display(item, metric):
    if item[metric] == "":
        return "、".join(FAILURE.get(piece.split("=")[0], piece) for piece in item["statuses"].split(" / "))
    n = f"{item[metric]:.3f}"
    if item["profile"] == "expanded":
        n += " †"
    elif item["profile"] == "wide-ids":
        n += " ‡"
    elif item["profile"] in ("wide27", "wide28", "wide28-gc"):
        n += " §"
    elif item["profile"] == "sylvan-deque":
        n += " ¶"
    if item["validated"] != item["attempts"]:
        n += f"（{item['validated']}/{item['attempts']}）"
    return n


def report(out, data, main, expanded):
    meta = json.loads((out / "run.json").read_text())
    selected = json.loads((out / "selection.json").read_text())
    primary = [row for row in main if row["phase"] == "formal"]
    lines = [
        "# CUDD、Sylvan 与 WarpDD 的固定变量顺序 ROBDD 对照",
        "",
        f"主矩阵共 {len(primary)} 次冷进程。测试机为 {meta['cpu']} 和 {meta['gpu'].split(',')[0]}。",
        "",
        "[时间图](runtime.png) · [内存图](memory.png) · [Apply 冷墙钟图](apply-wall.png) · "
        "[逐档统计](summary.csv) · [原始记录](runs.csv) · [版本和配置](run.json)",
        "",
        "三个实现均启用补边，固定同一变量顺序。N-Queens 的每行列号固定为四位，MSB 在前。"
        "共享上一轮 NDD 的增量式 Row-Star 操作序列，按原约束合法域构造完整解空间。"
        "Apply 复用上一轮的确定性交叉基数输入并对相同操作数单独运行 AND 或 OR。",
        "",
        f"CUDD 使用 1 线程。Sylvan 的 1/6 worker 配对先导为每项负载选一个固定配置，"
        f"N-Queens 选 {selected['queens']}，Apply 选 {selected['apply']}。",
        "",
    ]
    if (out / "expanded.csv").exists():
        lines += ["† 使用更大的 WarpDD 容量配置。共享输入与 WarpDD 算子实现保持一致。 [复测记录](expanded.csv)", ""]
    if (out / "wide-ids.csv").exists():
        lines += ["‡ 使用本地复测构建，将 WarpDD 的补边句柄从 24 位扩大到 26 位，"
                  "同时扩大 GPU 容量。布尔算子、变量顺序和输入保持一致。 [扩展句柄复测](wide-ids.csv)", ""]
    if (out / "queens15-gpu-rechecks.csv").exists():
        lines += ["N=15 的 GPU 复测先在 26 位句柄上增大逐层队列，再按需扩大补边句柄和节点容量。"
                  "§ 标记 27 位或 28 位构建的测量，实际位宽见统计 CSV 中的 profile 列。"
                  " [N=15 GPU 复测](queens15-gpu-rechecks.csv)", ""]
        if any(row["phase"] == "wide28-gc-validation" for row in expanded):
            lines += ["28 位构建的首次校验在 163.8 秒时停止。后续配置扩大操作缓存，并每 15 条指令执行一次 GC。"
                      "正式墙钟包含 GC 时间。 [配置和过程状态](queens15-gpu-rechecks.csv)", ""]
    if (out / "queens15-sylvan-recheck.json").exists():
        lines += ["¶ 标记 Sylvan 的 N=15 复测。Lace 每 worker 的任务队列增至 4,194,304 项，"
                  "仍使用 6 worker 和 8 GiB 的 Sylvan 库预算。 [构建记录](queens15-sylvan-recheck.json)", ""]
    for task, op, title in PANELS:
        metric = "wall_sec" if task == "queens" else "apply_ms"
        lines += [f"## {title}（{'冷墙钟，秒' if task == 'queens' else '单次 Apply，毫秒'}）",
                  "", "| 规模 | CUDD | Sylvan | WarpDD |", "| --- | ---: | ---: | ---: |"]
        for instance in labels(data, task, op):
            lines.append("| " + " | ".join([str(number(instance)),
                         *(display(data[task, instance, engine], metric) for engine in ENGINES)]) + " |")
        lines.append("")
    lines += ["## Sylvan worker 先导", "",
              "| 任务与档位 | 1 worker 中位数 | 6 worker 中位数 |",
              "| --- | ---: | ---: |"]
    pilots = defaultdict(list)
    for row in main:
        if row["phase"] == "worker-pilot" and row["status"] == "ok":
            pilots[row["benchmark"], row["instance"], row["workers"]].append(row)
    for task, instance in dict.fromkeys((task, instance) for task, instance, _ in pilots):
        metric, unit = ("wall_sec", "s") if task == "queens" else ("apply_ms", "ms")
        values = [median(float(row[metric]) for row in pilots[task, instance, worker]) for worker in ("1", "6")]
        lines.append(f"| {'N-Queens' if task == 'queens' else 'Apply'} {instance} | "
                     f"{values[0]:.3f} {unit} | {values[1]:.3f} {unit} |")
    lines.append("")
    lines += [
        "## 计时与校验", "",
        "- 每个单元使用三个独立冷进程，轮换引擎顺序。N-Queens 每次限时 1000 秒，Apply 每次限时 120 秒。CPU 使用同一配置值作为库的内存预算，"
        "WarpDD 的设备缓冲区容量及 GC 参数保存在每次命令中。",
        "- N-Queens 冷墙钟覆盖初始化、约束导入、求解和清理。Apply 主图计量导入完成后的单次调用到结果根就绪，包含 WarpDD 提交和同步。"
        "Apply 冷墙钟另列。各正式样本的进程峰值 RSS 单独采集，设备分配量包含预留容量。",
        "- 每个引擎与配置用独立校验进程导出最终根。校验包括 Python 整数精确计数，以及与 CUDD 导出根比较。"
        "字节序列有差异时，使用一个新的 CUDD 进程求 XOR，要求结果为空。正式计时不含导出和校验。",
        "",
        "## 复现", "",
        "从仓库根目录运行。CPU 构建命令复用现有 CUDD 和 Sylvan 的 Release 静态库与构建清单。"
        "WarpDD 构建读取 CUDA 与 NVRTC 头文件，分离工具链可按子模块文档设置对应环境变量。", "",
        "```sh",
        "python3 experiments/bdd-comparison/build_cpu.py",
        'WARPDD_BUILD_DIR="$PWD/.build/bdd-comparison/warpdd" bash libraries/warpdd-bdd/ndd-gpu/robdd/build.sh',
        "python3 experiments/bdd-comparison/campaign.py",
        "python3 experiments/bdd-comparison/report.py results/bdd-comparison",
        "```", "",
    ]
    (out / "README.md").write_text("\n".join(lines))


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    out = parser.parse_args().out
    data, primary, expanded = summarize(out)
    rows = list(data.values())
    with (out / "summary.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    for mode in ("runtime", "memory", "apply-wall"):
        figure(data, out / (mode+".png"), mode)
    report(out, data, primary, expanded)


if __name__ == "__main__":
    main()
