"""Summarize the paired GPU width experiment and plot the measured medians."""
from argparse import ArgumentParser
from collections import defaultdict
import csv
from pathlib import Path
import re
from statistics import median

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "results/bitset-comparison/field-width"
parser = ArgumentParser(description=__doc__)
parser.add_argument("--width", type=int, choices=(5, 8), default=8)
width_under_test = parser.parse_args().width
if width_under_test == 5:
    OUT = OUT/"five-bit"
groups = defaultdict(list)
with (OUT/"runs.csv").open() as file:
    for row in csv.DictReader(file):
        groups[row["case"], int(row["width"])].append(row)

summary = []
for (name, width), rows in groups.items():
    completed = [r for r in rows if r["status"] == "ok"]
    def med(key, divisor=1):
        return median(float(r[key]) for r in completed)/divisor if completed else ""
    attempted = []
    for row in rows:
        path = OUT/f"{name}-w{width}-{row['repeat']}.err"
        match = re.search(r"device_bytes=(\d+)", path.read_text())
        if match:
            attempted.append(int(match.group(1))/2**20)
    summary.append(dict(case=name, width=width, completed=len(completed), attempts=len(rows),
                        statuses=" | ".join(sorted({r["status"] for r in rows})),
                        detail=" | ".join(sorted({r["detail"] for r in rows if r["detail"]})),
                        wall_sec=med("wall_sec"), apply_ms=med("apply_ms"), nodes=med("nodes"),
                        host_mib=med("host_rss_kib",1024), vram_mib=med("allocated_bytes",2**20),
                        reserved_mib=median(attempted) if attempted else "",
                        edges_mib=med("edges",2**20/(40 if width==8 else 8)),
                        scratch_mib=med("scratch_edges",2**20/(40 if width==8 else 8))))
with (OUT/"summary.csv").open("w", newline="") as file:
    writer = csv.DictWriter(file, summary[0].keys())
    writer.writeheader()
    writer.writerows(summary)

labels = list(dict.fromkeys(row["case"] for row in summary))
by_key = {(row["case"],row["width"]):row for row in summary}
titles = [name.split("-")[1] if name.startswith("queens") else
          name.split("-")[1] + " " + name.split("-")[2].upper() for name in labels]
titles = ["NQ "+label if name.startswith("queens") else label for name,label in zip(labels,titles,strict=True)]
fig, axes = plt.subplots(4,1,figsize=(11,11),sharex=True)
fig.subplots_adjust(top=.88,bottom=.10,hspace=.42,left=.095,right=.97)
fig.suptitle(f"4-bit and {width_under_test}-bit GPU NDD fields",x=.095,ha="left",fontsize=19,fontweight="semibold")
for ax, metric, title in zip(axes, ("wall_sec","apply_ms","reserved_mib","edges_mib"),
    ("Cold-process wall time (s)", "Apply time (ms)", "Allocated device buffers (MiB)",
     "Occupied edge records on completion (MiB)"), strict=True):
    ax.set_title(title,loc="left",fontsize=12)
    ax.set_yscale("log")
    ax.spines[["top","right"]].set_visible(False)
    ax.grid(axis="y",alpha=.2)
    for width,offset,color in ((4,-.18,"#20629a"),(width_under_test,.18,"#b75e30")):
        xs,ys=[],[]
        for i,name in enumerate(labels):
            row=by_key.get((name,width))
            if row and row[metric]:
                xs.append(i+offset)
                ys.append(row[metric])
        ax.bar(xs,ys,width=.32,label=f"{width} bits",color=color,zorder=3)
    ax.set_xticks(range(len(labels)),titles,rotation=20,ha="right")
axes[0].legend(frameon=False,ncol=2,loc="lower left",bbox_to_anchor=(0,1.15))
fig.text(.095,.038,"Three cold processes per width. Missing timings indicate capacity limits or failed validation.",fontsize=9)
fig.savefig(OUT/"comparison.png",dpi=180)

report = ([
    "# GPU NDD 四位与五位 Field 对照", "",
    "在同一块 RTX 4070 上配对运行。两组共享布尔变量顺序、约束和算子序列，每档三个冷进程。"
    "五位组依次把布尔位按五位重新分组，字段边界可以跨越皇后行编码。末尾补齐位从结果计数域排除。", "",
    "两组均使用 8 字节边记录，并共享相同的节点、队列、边区与临时工作区容量。"
    "显存列给出设备缓冲区分配量。N-Queens 端到端限时 1000 秒，Apply 限时 120 秒。", "",
    "[图表](comparison.png) · [统计数据](summary.csv) · [配对逐次记录](runs.csv)", "",
] if width_under_test == 5 else [
    "# GPU NDD 四位与八位 Field 对照", "",
    "在同一块 RTX 4070 上配对运行。保留布尔变量顺序、原始约束和算子序列。"
    "八位组把相邻两个四位 Field 合并。N-Queens 每个四位 Field 存一行的列号，"
    "八位版本每个 Field 存相邻两行，N=15 末尾空余四位从计数域中排除。", "",
    "两组采用相同的队列、节点容量和近似相同的边区与临时工作区字节预算。"
    "当前四位与八位实现的边记录分别占 8 和 40 字节。显存列给出设备缓冲区分配量，"
    "每组跑三个独立进程，完成样本取中位数。N-Queens 单次限时 1000 秒，Apply 限时 120 秒。", "",
    "[图表](comparison.png) · [统计数据](summary.csv) · [配对逐次记录](runs.csv) · "
    "[八位扩容记录](expanded-eight-bit.csv)", "",
]) + [
    "| 实例 | Field 位宽 | 完成次数 | 墙钟 s | Apply ms | 显存分配 MiB | 状态 |",
    "| --- | ---: | ---: | ---: | ---: | ---: | --- |",
]
for row in summary:
    time = f"{row['wall_sec']:.3f}" if row["wall_sec"] else "—"
    apply = f"{row['apply_ms']:.3f}" if row["apply_ms"] else "—"
    vram = f"{row['reserved_mib']:.1f}" if row["reserved_mib"] else "—"
    report.append(f"| {row['case']} | {row['width']} | {row['completed']}/{row['attempts']} | "
                  f"{time} | {apply} | {vram} | {row['detail'] or row['statuses']} |")
if width_under_test == 5:
    (OUT/"README.md").write_text("\n".join(report)+"\n")
    raise SystemExit

with (OUT/"expanded-eight-bit.csv").open() as file:
    expanded = defaultdict(list)
    for row in csv.DictReader(file):
        expanded[row["case"]].append(row)
report += ["", "## 八位扩容复测", "",
           "| 实例 | 完成次数 | 墙钟 s | Apply ms | 显存分配 MiB | 状态 |",
           "| --- | ---: | ---: | ---: | ---: | --- |"]
for name, rows in expanded.items():
    completed = [row for row in rows if row["status"] == "ok"]
    metrics = [f"{median(float(r[key]) for r in completed)/scale:.3f}" if completed else "—"
               for key, scale in (("wall_sec",1), ("apply_ms",1), ("allocated_bytes",2**20))]
    statuses = ", ".join(sorted({row['detail'] or row['status'] for row in rows}))
    report.append("| " + " | ".join([name, f"{len(completed)}/{len(rows)}", *metrics, statuses]) + " |")
rebalanced = []
for path in sorted(OUT.glob("queens-15-wide-rebalanced-*.out")):
    rows = path.read_text().splitlines()
    if rows and rows[0].startswith("RESULT 2279184 "):
        values = rows[0].split()[1:]
        rebalanced.append((float(path.with_suffix(".time").read_text().split()[0]),
                           float(values[3]), int(values[10])/2**20))
if rebalanced:
    medians = [median(values) for values in zip(*rebalanced, strict=True)]
    report.append(f"| queens-15-incremental，重新分配边区并内联计数 | {len(rebalanced)}/3 | "
                  f"{medians[0]:.3f} | {medians[1]:.3f} | {medians[2]:.1f} | 2,279,184 解 |")
report += ["", "N=16 额外复测保留四位编码和完整棋盘。"
           "增量式每步检查 GC 的配置达到第 12 步后触及队列上限，结束墙钟为 238.78 秒。"
           "平衡合取也触及分块队列容量。 [增量式日志](n16/run.err) · [平衡合取日志](n16/balanced.err)", ""]
(OUT/"README.md").write_text("\n".join(report))
