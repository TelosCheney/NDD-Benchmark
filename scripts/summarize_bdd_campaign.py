#!/usr/bin/env python3
"""Regenerate the verified cold-process table and figure."""
import argparse
from collections import defaultdict
import csv
import json
import math
from pathlib import Path
import statistics

VERIFIED = {"reference", "equivalent"}
CPU = {"cudd", "sylvan", "oxidd"}
GPU = {"gpu1", "gpu4", "gpu8", "robdd-plain", "robdd-complemented"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("campaign", type=Path)
    parser.add_argument("--cases", nargs="+", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--plot", action="store_true")
    args = parser.parse_args()
    cells = defaultdict(list)
    for case in args.cases:
        folder = args.campaign / case
        config = json.loads((folder / "manifest.json").read_text())
        cutoff = config.get("narrow_cutoff", 0)
        with (folder / "attempts.verified.csv").open(newline="") as stream:
            for row in csv.DictReader(stream):
                if row["mode"] != "cold":
                    continue
                schedule = row["schedule"]
                if row["backend"].startswith("robdd-") and cutoff:
                    schedule += f"+narrow-{cutoff}"
                cells[row["instance"], row["family"], row["backend"], schedule].append(row)
    if not cells:
        parser.error("no cold-process attempts")
    args.output.mkdir(parents=True, exist_ok=True)
    fields = ("instance", "family", "backend", "schedule", "attempts", "verified",
              "median_ms", "min_ms", "max_ms", "fastest_cpu", "cpu_over_backend", "other_statuses")
    records = []
    for (instance, family, backend, schedule), attempts in cells.items():
        samples = [int(row["wall_ns"]) / 1e6 for row in attempts if row["correctness"] in VERIFIED]
        failed = sorted({row["correctness"] or row["status"] for row in attempts
                         if row["correctness"] not in VERIFIED})
        records.append(dict(instance=instance, family=family, backend=backend, schedule=schedule, attempts=len(attempts),
                            verified=len(samples), median_ms=statistics.median(samples) if samples else None,
                            min_ms=min(samples) if samples else None, max_ms=max(samples) if samples else None,
                            other_statuses="|".join(failed)))
    fastest = {}
    for row in records:
        if row["backend"] in CPU and row["median_ms"] is not None:
            item = (row["median_ms"], row["backend"])
            fastest[row["instance"]] = min(item, fastest.get(row["instance"], item))
    for row in records:
        baseline = fastest.get(row["instance"])
        if baseline and row["median_ms"] is not None:
            row["fastest_cpu"] = baseline[1]
            row["cpu_over_backend"] = baseline[0] / row["median_ms"]
    with (args.output / "cold.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fields)
        writer.writeheader()
        writer.writerows(records)
    with (args.output / "coverage.csv").open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(("backend", "schedule", "cases", "fully_verified_cases", "cpu_paired_cases", "geomean_cpu_over_backend"))
        for backend, schedule in sorted({(r["backend"], r["schedule"]) for r in records if r["backend"] in GPU}):
            rows = [r for r in records if (r["backend"], r["schedule"]) == (backend, schedule)]
            ratios = [r["cpu_over_backend"] for r in rows if r["verified"] == r["attempts"] and "cpu_over_backend" in r]
            writer.writerow((backend, schedule, len(rows), sum(r["verified"] == r["attempts"] for r in rows),
                             len(ratios), math.exp(statistics.mean(map(math.log, ratios))) if ratios else None))
    if args.plot:
        plot(args.output, records, cells)


def plot(output, records, cells):
    import matplotlib.pyplot as plt

    instances = list(dict.fromkeys(row["instance"] for row in records))
    backends = sorted({(row["backend"], row["schedule"]) for row in records})
    fig, ax = plt.subplots(figsize=(10, max(4, 1.2 * len(instances))))
    offsets = {backend: (i - (len(backends) - 1) / 2) * (0.76 / len(backends)) for i, backend in enumerate(backends)}
    colors = dict(zip(backends, plt.cm.tab10.colors * (1 + len(backends) // 10)))
    for backend, schedule in backends:
        subset = [r for r in records if (r["backend"], r["schedule"]) == (backend, schedule)]
        label = f"{backend} {schedule}".strip()
        color = colors[(backend, schedule)]
        ax.scatter([], [], color=color, s=30, label=label)
        for row in subset:
            position = instances.index(row["instance"]) + offsets[(backend, schedule)]
            raw = cells[row["instance"], row["family"], backend, schedule]
            points = [int(r["wall_ns"]) / 1e6 for r in raw if r["correctness"] in VERIFIED]
            if points:
                ax.plot(points, [position] * len(points), ".", color=color, alpha=0.45)
                ax.scatter(row["median_ms"], position, color=color, s=28)
    ax.set_yticks(range(len(instances)), instances)
    ax.invert_yaxis()
    ax.set_xscale("log")
    ax.set_xlabel("Cold process elapsed time (ms, log scale)")
    ax.set_title("Fixed-order BDD cold-process runs")
    ax.grid(axis="x", alpha=0.2)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.16), ncol=3, frameon=False)
    fig.tight_layout()
    fig.savefig(output / "cold.pdf", bbox_inches="tight")
    fig.savefig(output / "cold.png", dpi=180, bbox_inches="tight")


if __name__ == "__main__":
    main()
