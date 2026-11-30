#!/usr/bin/env python3
"""Publish one result set per project and restore the original N-Queens baseline."""
from collections import Counter
import csv
import json
import os
from pathlib import Path
import shutil
import sys

from run_benchmarks import COLUMNS, ROOT, WORKLOADS
from plot_results import NAMES, plot
from plot_nqueens_results import plot_all_metrics, read_rows

QUEENS_RESULTS = ROOT / "benchmarks/nqueens/results"
QUEENS_CSV = QUEENS_RESULTS / "nqueens_metrics.csv"
CHARTS = (
    ("time_sec", "运行时间"),
    ("time_sec_log", "运行时间（对数）"),
    ("max_rss_kb", "峰值 RSS"),
    ("max_rss_kb_log", "峰值 RSS（对数）"),
    ("nodes_created", "累计创建节点数"),
    ("nodes_alive", "驻留节点数"),
)


def write_csv(path, rows):
    temporary = path.with_suffix(".tmp")
    with temporary.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    temporary.replace(path)


def seed_nqueens(task_dir):
    task_dir.mkdir(parents=True, exist_ok=True)
    rows = [row for row in read_rows(QUEENS_CSV) if 8 <= row["size"] <= 13]
    passed = [row for row in rows if row["solutions"] > 0]
    columns = ("time_sec", "max_rss_kb", "nodes_created", "nodes_alive", "ndd_nodes_created",
               "ndd_nodes_alive", "bdd_nodes_created", "bdd_nodes_alive")
    normalized = []
    for row in rows:
        success = row["solutions"] > 0
        result = {
            "benchmark": "nqueens",
            "instance": row["size"],
            "implementation": row["implementation"],
            "repeat": 1,
            "status": "ok" if success else "timeout",
            "detail": "Historical nqueens CSV",
        }
        if success:
            result.update({key: row[key] for key in columns})
            result.update(result=int(row["solutions"]), result_precision="exact")
        normalized.append(result)
    shutil.copy2(QUEENS_CSV, task_dir / "nqueens_metrics.csv")
    write_csv(task_dir / "metrics.csv", normalized)
    figures = task_dir / "figures"
    figures.mkdir(exist_ok=True)
    plot(task_dir / "metrics.csv", figures, flat=True)
    # Use the original renderer for the board-size axis and node definitions.
    plot_all_metrics(passed, figures)
    run = {
        "source": "historical CSV",
        "path": str(QUEENS_CSV.relative_to(ROOT)),
        "variant": "nqueens original workloads",
        "instance_range": [8, 13],
        "scope": "Historical timings and counters from the original benchmark",
        "timeouts": "Failed points are excluded from the charts",
    }
    (task_dir / "run.json").write_text(json.dumps(run, indent=2) + "\n")
    return {"exit_code": 0, "plot_exit_code": 0,
            "source": run["path"], "statuses": dict(Counter(row["status"] for row in normalized))}


def archive(source, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    source.rename(destination)


def write_gallery(output):
    titles = {"nqueens": "N-Queens", **NAMES}
    tasks = [task for task in WORKLOADS if (output / task / "metrics.csv").is_file()]
    navigation = []
    for task in tasks:
        title = titles[task]
        anchor = title.lower().replace("'", "").replace(" ", "-")
        navigation.append(f"[{title}](#{anchor})")
    sections = [
        "# Benchmark 图表", "",
        "[合并 CSV](metrics.csv)", "",
        "N-Queens 使用原项目 N=8–13 的记录。其余任务使用受控批次的测量。",
        "线性时间图中的 0 秒表示低于毫秒分辨率。柱状图的浅色部分表示 NDD 外层节点。", "",
        " · ".join(navigation), "",
    ]
    for task in tasks:
        title = titles[task]
        sections.extend([f"## {title}", "", f"[{title} CSV]({task}/metrics.csv)", ""])
        for metric, label in CHARTS:
            path = Path(task) / "figures" / f"{task}_{metric}.png"
            if (output / path).is_file():
                sections.extend([f"### {label}", "", f"![{title} {label}]({path.as_posix()})", ""])
    (output / "README.md").write_text("\n".join(sections) + "\n")


def publish(output):
    state = output / "progress.json"
    progress = json.loads(state.read_text())
    diagnostics = output.with_name(output.name + "-diagnostics")
    queens = output / "nqueens"
    if QUEENS_CSV.is_file():
        if (queens / "workload-variant.json").exists():
            archive(queens, diagnostics / "nqueens-shared-frontend")
        progress["nqueens"] = seed_nqueens(queens)

    combined = []
    for task in WORKLOADS:
        directory = output / task
        metrics = directory / "metrics.csv"
        if not metrics.exists():
            continue
        figures = directory / "figures"
        if task != "nqueens":
            if (figures / task / "time_sec.png").exists():
                archive(figures, diagnostics / "old-figures" / task)
            plot(metrics, figures, flat=True)
        with metrics.open(newline="") as stream:
            for row in csv.DictReader(stream):
                for key in ("stdout", "stderr"):
                    if row[key]:
                        row[key] = f"{task}/{row[key]}"
                combined.append(row)
        csv_name = f"{task}_metrics.csv"
        if task != "nqueens":
            project_results = ROOT / "benchmarks" / task / "results"
            project_results.mkdir(exist_ok=True)
            shutil.copy2(metrics, project_results / csv_name)
            if (directory / "logs").is_dir() and not (project_results / "logs").exists():
                (project_results / "logs").symlink_to(os.path.relpath(directory / "logs", project_results),
                                                       target_is_directory=True)
            for name, _ in CHARTS:
                figure = figures / f"{task}_{name}.png"
                if figure.exists():
                    shutil.copy2(figure, project_results / figure.name)
    write_csv(output / "metrics.csv", combined)
    state.write_text(json.dumps(progress, indent=2) + "\n")
    write_gallery(output)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: publish_paper_results.py OUTPUT_DIR")
    publish(Path(sys.argv[1]).resolve())
