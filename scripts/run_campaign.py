#!/usr/bin/env python3
"""Run benchmark workloads sequentially and checkpoint each finished task."""
from collections import Counter
import csv
import json
from pathlib import Path
import subprocess
import sys

from run_benchmarks import MAIN_TARGETS, COLUMNS, ROOT, WORKLOADS
from publish_paper_results import QUEENS_CSV, seed_nqueens


def checkpoint(output, state_path, progress):
    with (output / "metrics.tmp").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, COLUMNS)
        writer.writeheader()
        for done in progress:
            csv_path = output / done / "metrics.csv"
            if not csv_path.is_file():
                continue
            with csv_path.open(newline="") as source:
                for row in csv.DictReader(source):
                    for key in ("stdout", "stderr"):
                        if row[key]:
                            row[key] = f"{done}/{row[key]}"
                    writer.writerow(row)
    (output / "metrics.tmp").replace(output / "metrics.csv")
    temp = state_path.with_suffix(".tmp")
    temp.write_text(json.dumps(progress, indent=2) + "\n")
    temp.replace(state_path)


def main():
    if len(sys.argv) not in {3, 4}:
        raise SystemExit("Usage: run_campaign.py OUTPUT_DIR DATA_DIR [CONFIG_JSON]")
    output, data = (Path(arg).resolve() for arg in sys.argv[1:3])
    config = json.loads(Path(sys.argv[3]).read_text()) if len(sys.argv) == 4 else {}
    profile = config.get("profile", "paper")
    if profile not in {"paper", "scale"}:
        raise SystemExit(f"Unsupported campaign profile: {profile}")
    tasks = config.get("tasks", list(WORKLOADS))
    if not tasks or len(set(tasks)) != len(tasks) or any(task not in WORKLOADS for task in tasks):
        raise SystemExit("Campaign tasks must be a nonempty list of distinct benchmark names")
    limits = config.get("workloads", {})
    output.mkdir(parents=True, exist_ok=True)
    state_path = output / "progress.json"
    progress = json.loads(state_path.read_text()) if state_path.exists() else {}
    runner = ROOT / "scripts/run_benchmarks.py"
    plotter = ROOT / "scripts/plot_results.py"
    for task in tasks:
        if task in progress:
            continue
        task_dir = output / task
        if task_dir.exists():
            i = 1
            while (output / f"{task}-interrupted-{i}").exists():
                i += 1
            task_dir.rename(output / f"{task}-interrupted-{i}")
        task_dir.mkdir()
        print(f"[campaign] Starting {task}", flush=True)
        if task == "nqueens" and profile == "paper" and QUEENS_CSV.is_file():
            progress[task] = seed_nqueens(task_dir)
            checkpoint(output, state_path, progress)
            print(f"[campaign] Imported {task}: {progress[task]}", flush=True)
            continue
        options = limits.get(task, {})
        command = [
            sys.executable, runner, "--profile", "scale" if task == "nqueens" else profile,
            "--benchmark", task,
            "--targets", *MAIN_TARGETS, "--timeout", "500", "--workers", "1",
            "--repeats", str(config.get("repeats", 1 if profile == "scale" else 5)), "--jobs", "5",
            "--skip-after-timeout", "--data-dir", data, "--output", task_dir,
        ]
        if options.get("instances"):
            command += ["--instance", *options["instances"]]
        if options.get("budget_sec"):
            command += ["--budget-sec", str(options["budget_sec"])]
        if config.get("case_budget_sec"):
            command += ["--case-budget-sec", str(config["case_budget_sec"])]
        if options.get("memory_mib"):
            command += ["--memory-mib", str(options["memory_mib"])]
        if config.get("no_build"):
            command += ["--no-build"]
        with (task_dir / "runner.log").open("w") as log:
            run = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT)
        metrics = task_dir / "metrics.csv"
        rows = list(csv.DictReader(metrics.open(newline=""))) if metrics.is_file() else []
        plot_exit = None
        if rows and profile == "paper":
            plot_exit = subprocess.run(
                [sys.executable, plotter, "--input", metrics, "--output", task_dir / "figures", "--flat"]
            ).returncode
        progress[task] = {"exit_code": run.returncode, "plot_exit_code": plot_exit,
                          "statuses": dict(Counter(row["status"] for row in rows))}
        checkpoint(output, state_path, progress)
        print(f"[campaign] Completed {task}: {progress[task]}", flush=True)
    return int(any(progress[task]["exit_code"] or progress[task]["plot_exit_code"] for task in tasks))


if __name__ == "__main__":
    raise SystemExit(main())
