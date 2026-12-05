"""Write the result tables and measurement notes for the matched Bitset campaign."""
from argparse import ArgumentParser
from collections import Counter
import csv
import json
from pathlib import Path
from statistics import median

ENGINES = ("NDD", "NDD-Parallel", "NDD-GPU")
FAILURE = {
    "timeout": "超时",
    "host_memory_limit": "主机内存上限",
    "vram_limit": "显存不足",
    "arena_capacity": "引擎容量上限",
    "invalid_result": "结果校验失败",
    "error": "错误",
}


def csv_rows(path):
    if not path.exists():
        return []
    with path.open() as file:
        return list(csv.DictReader(file))


def display(row, metric, scale=1):
    if not row:
        return "—"
    if row[metric]:
        text = f"{float(row[metric]) / scale:.3f}"
        if row["completed"] != row["attempts"]:
            text += f"（{row['completed']}/{row['attempts']}）"
        if row["profile"] != "primary":
            text += " †"
        return text
    return "、".join(FAILURE.get(status.split("=")[0], status)
                    for status in row["statuses"].split("; "))


def summarize(path):
    root = json.loads((path / "run.json").read_text())["environment"]
    selection = json.loads((path / "selection.json").read_text())
    rows = csv_rows(path / "runs.csv")
    attempts = [row for row in rows if row["phase"] == "formal"]
    statuses = Counter(row["status"] for row in attempts)
    summary = csv_rows(path / "summary.csv")
    metrics = {(row["benchmark"], row["instance"], row["engine"]): row for row in summary}
    failed = len(attempts) - statuses["ok"]
    extension = csv_rows(path / "apply-extension.csv")
    supplemental = csv_rows(path / "gpu-tuning.csv")
    worker_rows = [row for row in rows if row["phase"] == "worker-pilot" and row["status"] == "ok"]
    labels = (("queens", "N-Queens"), ("life", "Game of Life"), ("apply", "Apply"))
    lines = [
        "# 统一四位 Bitset 的 NDD 性能对照",
        "",
        f"主矩阵共 **{len(attempts)} 次**冷进程，{statuses['ok']} 次完成，{failed} 次记录为超时、容量限制或其他失败。",
        f"测试机为 {root['cpu']} 和 {root['hardware'].split(',')[0]}。",
        "",
        "[时间图](runtime.png) · [主机 RSS 与 GPU 显存图](memory.png) · [Apply 端到端时间](apply-wall.png) · "
        "[逐档统计](summary.csv) · [原始记录](runs.csv) · [版本与配置](run.json)",
        "",
        "## 时间中位数",
        "",
        "† 表示该点来自相同输入、相同算子序列的扩容复测。主矩阵的失败记录保留在原始 CSV 中。",
        "",
    ]
    for task, title in labels:
        if task == "apply":
            continue
        lines += [f"### {title} 冷进程墙钟（秒）", "",
                  "| 规模 | 串行 NDD | NDD-Parallel | NDD-GPU | 解数 |",
                  "| --- | ---: | ---: | ---: | ---: |"]
        instances = sorted({row["instance"] for row in summary if row["benchmark"] == task},
                           key=lambda value: int(value.split("x")[0]))
        for instance in instances:
            comparison = [metrics.get((task, instance, engine)) for engine in ENGINES]
            counts = {row["count"] for row in comparison if row and row["count"]}
            count = f"{int(next(iter(counts))):,}" if len(counts) == 1 else "—"
            if len(counts) > 1:
                count = "不一致"
            lines.append("| " + " | ".join([instance.replace("x", "×"),
                                           *(display(row, "wall_sec") for row in comparison), count]) + " |")
        lines.append("")

    lines += ["### 通用 Apply 延迟（毫秒）", "",
              "| 算子 | 布尔变量 | 串行 NDD | NDD-Parallel | NDD-GPU |",
              "| --- | ---: | ---: | ---: | ---: |"]
    for op in ("and", "or"):
        for scale in sorted({int(row["instance"].split("-")[0]) for row in summary if row["benchmark"] == "apply"
                             and row["instance"].endswith("-" + op)}):
            instance = f"{scale}-{op}"
            lines.append("| " + " | ".join([op.upper(), str(scale),
                                           *(display(metrics.get(("apply", instance, engine)), "apply_ms")
                                             for engine in ENGINES)]) + " |")
    lines += ["", "## 先导与补测", "",
              "| 工作负载 | 1 worker 中位数 | 6 worker 中位数 | 正式 worker | 6 worker 派生任务数中位数 |",
              "| --- | ---: | ---: | ---: | ---: |"]
    for task, title in labels:
        groups = [[r for r in worker_rows if r["benchmark"] == task and r["workers"] == str(worker)]
                  for worker in (1, 6)]
        unit = "ms" if task == "apply" else "s"
        metric = "apply_ms" if task == "apply" else "wall_sec"
        values = [f"{median(float(row[metric]) for row in group):.3f} {unit}" if group else "—"
                  for group in groups]
        tasks = f"{median(int(row['tasks']) for row in groups[1]):,.0f}" if groups[1] else "—"
        lines.append(f"| {title} | {values[0]} | {values[1]} | {selection['workers'][task]} | {tasks} |")
    lines += ["",
              "N-Queens 正式采用增量式 Row-Star。顺序式和平衡式都参与了 10、13 的先导。"
              "在主配置上，13 的增量式是三个引擎都完成的顺序。",
              ""]
    if supplemental:
        lines += ["GPU 队列、GC 和扩容的逐次记录保存在 [GPU 复测](gpu-tuning.csv)。"
                  "如果图上出现空心点，该点使用扩容配置，具体容量随命令一并保存。"
                  " [GPU 优化图](gpu-optimizations.png)", ""]
        lines += ["| 同一容量下的 GPU 先导 | 扁平队列 秒 / MiB | 分块队列 秒 / MiB | 分块队列加 GC 秒 / MiB |",
                  "| --- | ---: | ---: | ---: |"]
        for task, title in (("queens", "N-Queens 13"), ("life", "Life 4×4")):
            values = []
            for profile in ("flat", "chunked", "gc"):
                rows = [row for row in supplemental if row["phase"] == "gpu-queue" and row["benchmark"] == task
                        and row["profile"] == profile and row["status"] == "ok"]
                time = median(float(row["wall_sec"]) for row in rows) if rows else 0
                mib = median(int(row["device_bytes"]) for row in rows) / 2**20 if rows else 0
                values.append(f"{time:.3f} / {mib:.1f}" if rows else "—")
            lines.append("| " + " | ".join([title, *values]) + " |")
        lines.append("")
        diagnostics = path / "logs/gpu-order/queens/13"
        if diagnostics.is_dir():
            lines += ["### N=13 的 Row-Star 诊断", "",
                      "| 合取顺序 | 单层峰值去重节点对 | 中间已分配节点峰值 | 中间已分配边峰值 |",
                      "| --- | ---: | ---: | ---: |"]
            for name in ("sequential", "balanced", "incremental"):
                layers = csv_rows(diagnostics / f"{name}.layers.csv")
                stages = csv_rows(diagnostics / f"{name}.steps.csv")
                if layers and stages:
                    pairs = max(int(row["pairs"]) for row in layers)
                    nodes = max(int(row["nodes"]) for row in stages)
                    edges = max(int(row["allocated_edges"]) for row in stages)
                    lines.append(f"| {name} | {pairs:,} | {nodes:,} | {edges:,} |")
            lines.append("")
    if (path / "gpu-queue-recheck.csv").exists():
        lines += ["对仍触及每层队列的档位执行了较大队列复测。 [逐次记录](gpu-queue-recheck.csv)", ""]
    if (path / "gpu-edge-recheck.csv").exists():
        lines += ["对仍触及边或 Pending 容量的档位执行了较大工作区复测。 [逐次记录](gpu-edge-recheck.csv)", ""]
    if any(row["profile"] == "host-18GiB" for row in summary) or (path / "cpu-capacity.csv").exists():
        lines += ["CPU 容量复测把内部预算从 10 GiB 提到 18 GiB，并保留原输入与 worker 配置。"
                  " [CPU 容量复测](cpu-capacity.csv)", ""]
    if extension:
        lines += ["Apply 追加档继续使用同一交叉基数输入生成规则与 120 秒上限，"
                  "并将计数范围和 GPU arena 扩大。 [追加档逐次数据](apply-extension.csv)", ""]
    independent = path / "independent-life" / "summary.json"
    if independent.exists():
        checks = json.loads(independent.read_text())
        results = "、".join(f"{row['size'].replace('x', '×')} " +
                           (str(row["count"]) if row["status"] == "ok" else FAILURE.get(row["status"], row["status"]))
                           for row in checks)
        lines += [f"Life 的独立 CUDD 原实现检查结果为 {results}。 [独立校验记录](independent-life/summary.json)", ""]
    lines += [
        "## 测量口径", "",
        "- 三端共享四位 Field、输入根、算子依赖和最后使用位置。N-Queens 用四位列号，非法列号从行域排除。"
        "每次对完整棋盘计数。Life 用自由的一格前驱外边框，前态和后态分 Field，同一字段的最后一次使用之后投影。"
        "CPU 直接做字段投影，CUDA 将同一个逻辑字段投影下沉为四次按位投影。",
        "- 冷墙钟覆盖启动、导入或重建、计算、计数与清理。单次 Apply 的输入根在计时开始前已就绪。"
        "GPU 的 Apply 延迟覆盖提交和设备同步。每个主矩阵单元独立运行三次，N-Queens 和 Life 每次限时 1000 秒，Apply 限时 120 秒。",
        "- 主机峰值 RSS 由 GNU time 对参测进程单独采集。GPU 显存是已分配设备缓冲区的峰值，"
        "其中含预留槽位。原始记录另含节点、边、Scratch 和 Pending 的计数。",
        "- N-Queens 用已知整数校验。Apply 使用独立的组合公式，GPU 精确计数，CPU 的 binary64 大整数用相对容差校验。"
        "Life 的计数按后态布尔变量归一化。所有图上的线和误差棒分别表示成功样本中位数和实测范围。",
        "",
    ]
    (path / "README.md").write_text("\n".join(lines))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    summarize(parser.parse_args().directory)
