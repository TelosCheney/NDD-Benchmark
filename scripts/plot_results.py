#!/usr/bin/env python3
"""Render the same runtime, RSS and node figures used by N-Queens."""
import argparse
from collections import defaultdict
import csv
from pathlib import Path
from statistics import median, quantiles
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "benchmarks" / "nqueens" / "scripts"))
from plot_nqueens_results import get_implementation_colors, get_implementation_markers, lighten_color

METRICS = {
    "time_sec": "Runtime (s)",
    "max_rss_kb": "Peak RSS (KB)",
    "nodes_created": "Nodes created (total)",
    "nodes_alive": "Nodes alive (manager-resident)",
}
LINE_METRICS = {"time_sec", "max_rss_kb"}
COMPONENTS = ("ndd_nodes_created", "bdd_nodes_created", "ndd_nodes_alive", "bdd_nodes_alive")
ORIGINAL_BACKENDS = sorted((
    "BuDDy", "CUDD", "JDD", "JavaBDD-C", "JavaBDD", "JSylvan", "NDD-Origin", "NDD",
    "DD-BDD", "DD-CBDD",
))
EXTRA_BACKENDS = sorted((
    "Sylvan", "OxiDD-BDD", "OxiDD-BCDD", "Adiar-BDD", "LibBDD", "CAL",
    "Adiar-ZDD", "CUDD-ZDD", "OxiDD-ZDD",
))
EXTRA_MARKERS = ("P", "H", "8", "<", ">", "1", "2", "3", "4")
EXTRA_COLORS = (
    "#006d77", "#b35c00", "#286f39", "#ae123a", "#7959a3", "#54261b", "#a25887",
    "#333f57", "#725600",
)
NDD_PARALLEL_COLOR = "#642194"
NDD_PARALLEL_MARKER = "D"
NAMES = {
    "tic-tac-toe": "Tic-Tac-Toe",
    "game-of-life": "Game of Life",
    "hamiltonian-cycle": "Hamiltonian Cycle",
    "knights-tour": "Knight's Tour",
    "cnf": "CNF Compilation",
    "picotrav": "Picotrav",
    "qbf": "QBF",
    "apply": "Apply",
    "relprod": "RelProd",
    "mcnet": "McNet",
}


def summarize(rows):
    groups = defaultdict(list)
    for row in rows:
        if row["status"] == "ok":
            groups[row["benchmark"], row["instance"], row["implementation"]].append(row)
    for (benchmark, instance, backend), group in groups.items():
        for metric in (*METRICS, *COMPONENTS):
            values = [float(row[metric]) for row in group if row.get(metric)]
            if not values:
                continue
            med = median(values)
            q1, q3 = (med, med)
            if len(values) >= 2:
                q1, _, q3 = quantiles(values, n=4, method="inclusive")
            yield dict(benchmark=benchmark, instance=instance, implementation=backend,
                       metric=metric, median=med, q1=q1, q3=q3, samples=len(values))


def draw(rows, output, flat):
    by_task = defaultdict(list)
    for row in rows:
        by_task[row["benchmark"]].append(row)
    for benchmark, task in by_task.items():
        cases = list(dict.fromkeys(row["instance"] for row in task))
        if all(case.isdecimal() for case in cases):
            cases.sort(key=int)
        colors = get_implementation_colors(ORIGINAL_BACKENDS)
        colors.update(zip(EXTRA_BACKENDS, EXTRA_COLORS))
        colors["NDD-Parallel"] = NDD_PARALLEL_COLOR
        markers = get_implementation_markers(ORIGINAL_BACKENDS)
        markers.update(zip(EXTRA_BACKENDS, EXTRA_MARKERS))
        markers["NDD-Parallel"] = NDD_PARALLEL_MARKER
        values = {(r["instance"], r["implementation"], r["metric"]): r["median"] for r in task}
        dest = output if flat else output / benchmark
        dest.mkdir(parents=True, exist_ok=True)
        for metric, ylabel in METRICS.items():
            if not any(key[2] == metric for key in values):
                continue
            log_scales = (False, True) if metric in LINE_METRICS else (False,)
            for log in log_scales:
                if log and not any(value > 0 for key, value in values.items() if key[2] == metric):
                    continue
                series = sorted({key[1] for key, value in values.items()
                                 if key[2] == metric and (not log or value > 0)})
                large_legend = len(series) > 10
                fig, ax = plt.subplots(figsize=(10, 6 if large_legend else 5))
                if metric in LINE_METRICS:
                    for backend in series:
                        points = [values.get((case, backend, metric), float("nan")) for case in cases]
                        if not any(point >= 0 and (not log or point > 0) for point in points):
                            continue
                        if log:
                            points = [point if point > 0 else float("nan") for point in points]
                        marker = markers[backend]
                        style = dict(marker) if isinstance(marker, dict) else {"marker": marker}
                        if backend in EXTRA_BACKENDS:
                            style["linestyle"] = "--"
                        ax.plot(range(len(cases)), points, label=backend, color=colors[backend],
                                linewidth=1.8, markersize=7, markeredgewidth=1.4, **style)
                    if log:
                        ax.set_yscale("log")
                else:
                    width = 0.8 / len(series)
                    labeled = set()
                    for x, case in enumerate(cases):
                        bars = sorted((values[case, b, metric], b) for b in series
                                      if (case, b, metric) in values)
                        for i, (total, backend) in enumerate(bars):
                            xpos = x + (i - (len(bars) - 1) / 2) * width
                            label = backend if backend not in labeled else "_nolegend_"
                            outer = values.get((case, backend, f"ndd_{metric}"))
                            inner = values.get((case, backend, f"bdd_{metric}"))
                            color = colors[backend]
                            if outer is not None and inner is not None:
                                ax.bar(xpos, inner, width, label=label, color=color)
                                ax.bar(xpos, outer, width, bottom=inner, color=lighten_color(color, 0.45))
                            else:
                                ax.bar(xpos, total, width, label=label, color=color)
                            labeled.add(backend)
                labels = [case.split("/")[-1].removesuffix(".qcir").removesuffix(".cnf")
                          for case in cases]
                rotate = 35 if any(len(label) > 10 for label in labels) else 0
                ax.set_xticks(range(len(cases)), labels, rotation=rotate, ha="right" if rotate else "center")
                ax.set_xlabel("Instance")
                ax.set_ylabel(ylabel)
                ax.set_title(f"{NAMES.get(benchmark, benchmark)} {ylabel}")
                ax.grid(True, linestyle="--", alpha=0.4)
                if large_legend:
                    ax.legend(fontsize=8, ncols=4, loc="upper center",
                              bbox_to_anchor=(0.5, -0.3 if rotate else -0.16))
                else:
                    ax.legend(fontsize=8)
                fig.tight_layout()
                suffix = "_log" if log else ""
                fig.savefig(dest / f"{benchmark}_{metric}{suffix}.png", dpi=150)
                plt.close(fig)


def plot(input_csv, output, flat=False):
    with input_csv.open(newline="") as file:
        rows = list(summarize(csv.DictReader(file)))
    output.mkdir(parents=True, exist_ok=True)
    with (output / "summary.csv").open("w", newline="") as file:
        writer = csv.DictWriter(file, ("benchmark", "instance", "implementation", "metric",
                                     "median", "q1", "q3", "samples"))
        writer.writeheader()
        writer.writerows(rows)
    draw(rows, output, flat)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--flat", action="store_true", help="Write figures directly in the output folder")
    args = parser.parse_args()
    plot(args.input, args.output, args.flat)


if __name__ == "__main__":
    main()
