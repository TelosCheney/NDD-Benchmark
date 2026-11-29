#!/usr/bin/env python3
"""Aggregate successful repeats and render per-workload benchmark figures."""
import argparse
from collections import defaultdict
import csv
from pathlib import Path
from statistics import median, quantiles

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

METRICS = {
    "time_sec": "Compute time (s)",
    "wall_sec": "End-to-end time (s)",
    "max_rss_kb": "Peak RSS (KiB)",
    "result_nodes": "Nodes reachable from the result root",
    "nodes_created": "Cumulative nodes created",
    "nodes_alive": "Manager-resident nodes",
    "ndd_nodes_created": "Cumulative NDD outer nodes",
    "bdd_nodes_created": "Cumulative BDD or NDD label nodes",
}


def summarize(rows):
    groups = defaultdict(list)
    for row in rows:
        if row["status"] == "ok":
            groups[row["benchmark"], row["instance"], row["implementation"]].append(row)
    for (benchmark, instance, backend), group in groups.items():
        for metric in METRICS:
            values = [float(row[metric]) for row in group if row.get(metric)]
            if not values:
                continue
            med = median(values)
            q1, q3 = (med, med)
            if len(values) >= 2:
                q1, _, q3 = quantiles(values, n=4, method="inclusive")
            yield dict(benchmark=benchmark, instance=instance, implementation=backend,
                       metric=metric, median=med, q1=q1, q3=q3, samples=len(values))


def draw(rows, output, log_scale):
    by_metric = defaultdict(list)
    for row in rows:
        by_metric[row["benchmark"], row["metric"]].append(row)
    for (benchmark, metric), series in by_metric.items():
        cases = list(dict.fromkeys(row["instance"] for row in series))
        labels = list(dict.fromkeys(row["implementation"] for row in series))
        if log_scale and not any(row["median"] > 0 for row in series):
            continue
        fig, ax = plt.subplots(figsize=(max(8, min(30, len(cases) * 0.75)), 5))
        for n, backend in enumerate(labels):
            values = {row["instance"]: row for row in series if row["implementation"] == backend}
            medians = [values[c]["median"] if c in values else float("nan") for c in cases]
            errs = [[0 if c not in values else values[c]["median"] - values[c]["q1"] for c in cases],
                    [0 if c not in values else values[c]["q3"] - values[c]["median"] for c in cases]]
            ax.errorbar(range(len(cases)), medians, yerr=errs, marker=("o", "s", "^", "D", "v")[n % 5],
                        capsize=2, label=backend)
        ax.set_ylabel(METRICS[metric])
        ax.set_xticks(range(len(cases)), cases, rotation=40, ha="right", fontsize=8)
        if log_scale:
            ax.set_yscale("log", nonpositive="mask")
        ax.set_title(benchmark)
        ax.grid(axis="y", alpha=.3)
        ax.legend(fontsize=8, ncols=max(1, min(4, len(labels) // 3)))
        fig.tight_layout()
        dest = output / benchmark
        dest.mkdir(parents=True, exist_ok=True)
        fig.savefig(dest / f"{metric}{'_log' if log_scale else ''}.png", dpi=160)
        plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    with args.input.open(newline="") as file:
        rows = list(summarize(csv.DictReader(file)))
    args.output.mkdir(parents=True, exist_ok=True)
    with (args.output / "summary.csv").open("w", newline="") as file:
        writer = csv.DictWriter(file, ("benchmark", "instance", "implementation", "metric",
                                     "median", "q1", "q3", "samples"))
        writer.writeheader()
        writer.writerows(rows)
    draw(rows, args.output, False)
    draw([row for row in rows if row["metric"] in {"wall_sec", "time_sec", "max_rss_kb"}],
         args.output, True)


if __name__ == "__main__":
    main()
