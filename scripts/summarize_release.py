#!/usr/bin/env python3
"""Refresh the bilingual README comparison tables from the published measurements."""
import argparse
from collections import defaultdict
import csv
from pathlib import Path
import re
from statistics import median

from publish_scale_results import TITLES, successful
from run_benchmarks import MAIN_TARGETS, ROOT, WORKLOADS

START = "<!-- RELEASE-COMPARISONS:BEGIN -->"
END = "<!-- RELEASE-COMPARISONS:END -->"


def comparisons(rows):
    cases = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    for row in rows:
        if successful(row):
            key = row["benchmark"], row["series"]
            instance = int(row["scale"]), row["instance"]
            cases[key][instance][row["implementation"]].append(row)

    for workload in WORKLOADS:
        for (task, series), points in sorted(cases.items()):
            if task != workload:
                continue
            points = {point: {backend: tuple(median(float(row[field]) for row in samples)
                                       for field in ("time_sec", "max_rss_kb"))
                               for backend, samples in backends.items()}
                      for point, backends in points.items() if "NDD" in backends}
            if not points:
                raise ValueError(f"No valid NDD measurements for {task}/{series}")
            last = max(points)
            backends = points[last]
            ndd_time, ndd_rss = backends["NDD"]
            row = dict(workload=task, series=series, instance=last[1],
                       ndd_seconds=ndd_time, ndd_rss_mib=ndd_rss / 1024,
                       time_rank=1 + sum(t < ndd_time for t, _ in backends.values()),
                       rss_rank=1 + sum(rss < ndd_rss for _, rss in backends.values()),
                       finishers=len(backends), registered=len(MAIN_TARGETS),
                       fastest=min(backends, key=lambda name: backends[name][0]),
                       lowest_rss=min(backends, key=lambda name: backends[name][1]))
            for baseline, prefix in (("JDD", "jdd"), ("NDD-Origin", "origin"), ("NDD-Parallel", "parallel")):
                shared = [p for p in points if baseline in points[p]]
                if not shared:
                    row.update({f"{prefix}_instance": "", f"{prefix}_time_ratio": "", f"{prefix}_rss_ratio": ""})
                    continue
                point = max(shared)
                ndd_time, ndd_rss = points[point]["NDD"]
                baseline_time, baseline_rss = points[point][baseline]
                if prefix == "parallel":
                    row.update(parallel_instance=point[1], parallel_time_ratio=ndd_time / baseline_time,
                               parallel_rss_ratio=ndd_rss / baseline_rss)
                else:
                    row.update({f"{prefix}_instance": point[1], f"{prefix}_time_ratio": baseline_time / ndd_time,
                                f"{prefix}_rss_ratio": baseline_rss / ndd_rss})
            yield row


def ratio(value):
    return f"{value:,.0f}" if value >= 100 else f"{value:.3g}"


def instance_label(instance):
    return re.sub(r"^(\d+)x(\d+)$", r"\1×\2", instance)


def relative(row, prefix):
    instance = row[f"{prefix}_instance"]
    if not instance:
        return "—"
    values = f"{ratio(row[f'{prefix}_time_ratio'])}× / {ratio(row[f'{prefix}_rss_ratio'])}×"
    return values if instance == row["instance"] else f"{values} @ {instance_label(instance)}"


def table(rows, chinese):
    if chinese:
        lines = [
            "每行取 NDD 成功的最大规模。用时和峰值 RSS 排名均以 1 为最佳，只比较该档成功的后端。"
            "JDD 和 NDD-Origin 两列按基线值除以 NDD 值，顺序为**时间 / 内存**，大于 1 表示 NDD 用时更少或更省内存。"
            "最后一列用 NDD 除以 NDD-Parallel，大于 1 表示并行版用时更少或更省内存。"
            "`@` 指两者都成功的最大档与该行最大档不同。`—` 表示没有可比较的成功档位。"
            "Game of Life 的 Origin 使用下文说明的量化记忆化变体。",
            "", "| 任务 | 最大档 | NDD 用时 / RSS | 用时 / RSS 排名 | 最快 / 最省内存 | JDD / NDD | NDD-Origin / NDD | NDD / NDD-Parallel |",
        ]
    else:
        lines = [
            "Each row uses the largest instance completed by NDD. Runtime and RSS ranks are among the backends "
            "that completed that instance, with rank 1 best. The JDD and NDD-Origin columns give the baseline "
            "divided by NDD as **time / memory**. Values above 1 favor NDD. The last column divides NDD by "
            "NDD-Parallel, with values above 1 favoring NDD-Parallel. An `@` marks the largest shared "
            "successful instance when it differs from the row's instance. A dash means the two engines have "
            "no successful instance in common. Game of Life uses the memoized Origin variant described below.",
            "", "| Workload | Largest instance | NDD time / RSS | Time / RSS rank | Fastest / lowest RSS | JDD / NDD | NDD-Origin / NDD | NDD / NDD-Parallel |",
        ]
    lines.append("| --- | --- | ---: | ---: | --- | ---: | ---: | ---: |")
    for row in rows:
        title = TITLES[row["workload"]] + (f" {row['series']}" if row["series"] else "")
        ranks = f"{row['time_rank']}/{row['finishers']} · {row['rss_rank']}/{row['finishers']}"
        seconds = row['ndd_seconds']
        runtime = f"{seconds * 1000:.3g} ms" if seconds < 1 else f"{seconds:.3g} s"
        lines.append(f"| {title} | {instance_label(row['instance'])} | {runtime} / {ratio(row['ndd_rss_mib'])} MiB | "
                     f"{ranks} | {row['fastest']} / {row['lowest_rss']} | {relative(row, 'jdd')} | "
                     f"{relative(row, 'origin')} | {relative(row, 'parallel')} |")
    lines.extend(["", "[可下载的比较数据](results/comparison.csv)" if chinese else "[Download the comparison data](results/comparison.csv)"])
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=ROOT / "results")
    args = parser.parse_args()
    with (args.results / "metrics.csv").open(newline="") as stream:
        rows = list(comparisons(csv.DictReader(stream)))
    if {row["workload"] for row in rows} != set(WORKLOADS):
        raise SystemExit("The result matrix is missing workloads")
    with (args.results / "comparison.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    for name, chinese in (("README.md", False), ("README.zh-CN.md", True)):
        path = ROOT / name
        content = path.read_text()
        before, _, rest = content.partition(START)
        _, separator, after = rest.partition(END)
        if not separator:
            raise ValueError(f"Missing release table markers in {path}")
        path.write_text(f"{before}{START}\n{table(rows, chinese)}\n{END}{after}")


if __name__ == "__main__":
    main()
