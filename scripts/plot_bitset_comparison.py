"""Produce publication figures and a numerical summary for the four-bit campaign."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
import csv
from pathlib import Path
from statistics import median

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
import numpy as np

ENGINES = ("NDD", "NDD-Parallel", "NDD-GPU")
COLORS = ("#205a9b", "#b95425", "#18785b")
MARKERS = ("o", "s", "^")
PANELS = (("queens", None, "N-Queens"),
          ("life", None, "Game of Life"),
          ("apply", "and", "Apply AND"),
          ("apply", "or", "Apply OR"))


def summarize(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row["benchmark"], row["instance"], row["engine"]].append(row)
    result = {}
    for key, records in groups.items():
        successful = [row for row in records if row["status"] == "ok"]
        statuses = Counter(row["status"] for row in records)
        summary = {
            "benchmark": key[0], "instance": key[1], "engine": key[2],
            "workers": records[0]["workers"], "strategy": records[0]["strategy"],
            "profile": records[0].get("profile", "") or "primary",
            "attempts": len(records), "completed": len(successful),
            "statuses": "; ".join(f"{status}={count}" for status, count in sorted(statuses.items())),
            "timeout_sec": int(records[0]["timeout_sec"]),
            "count": successful[0]["expected"] or successful[0]["count"] if successful else "",
        }
        for metric in ("wall_sec", "apply_ms", "exist_ms", "host_peak_kib", "device_bytes", "edges",
                       "scratch_edges", "nodes", "peak_queue", "peak_pending"):
            values = [float(row[metric]) for row in successful if row[metric]]
            summary[metric] = median(values) if values else ""
            if metric in ("wall_sec", "apply_ms", "host_peak_kib", "device_bytes"):
                summary[f"{metric}_min"] = min(values) if values else ""
                summary[f"{metric}_max"] = max(values) if values else ""
        summary["attempt_peak_host_kib"] = max((int(row["host_peak_kib"]) for row in records if row["host_peak_kib"]), default="")
        result[key] = summary
    return result


def instances(data, task, operation):
    keys = {instance for benchmark, instance, _ in data if benchmark == task and
            (operation is None or instance.endswith("-" + operation))}
    return sorted(keys, key=lambda value: int(value.split("x")[0].split("-")[0]))


def style_axes(ax, title, labels, unit):
    ax.set_title(title, loc="left", fontsize=13, fontweight="semibold", pad=10)
    ax.set_ylabel(unit, fontsize=10)
    positions = [int(label.split("×")[0]) for label in labels]
    ax.set_xticks(positions, labels)
    ax.set_yscale("log")
    ax.grid(axis="y", which="major", alpha=.24, linewidth=.75)
    ax.spines[["top", "right"]].set_visible(False)
    ax.spines[["bottom", "left"]].set_color("#a1a8ae")
    ax.tick_params(length=4, color="#a1a8ae", labelsize=9)
    ax.margins(x=.1)


def series(ax, data, task, labels, name, metric, factor, color, marker, line="-"):
    numbers = [data.get((task, label, name), {}) for label in labels]
    x = np.asarray([int(label.split("x")[0].split("-")[0]) for label in labels])
    medians = np.asarray([float(row[metric]) * factor if row.get(metric) else np.nan for row in numbers])
    if any(np.isfinite(medians)):
        ax.plot(x, medians, marker=marker, color=color, linewidth=1.65, markersize=5, linestyle=line)
        lo = np.asarray([float(row[f"{metric}_min"]) * factor if row.get(f"{metric}_min") else np.nan
                         for row in numbers])
        hi = np.asarray([float(row[f"{metric}_max"]) * factor if row.get(f"{metric}_max") else np.nan
                         for row in numbers])
        ax.errorbar(x, medians, yerr=[medians - lo, hi - medians], linestyle="none",
                    ecolor=color, alpha=.48, linewidth=1, capsize=2.5)
        extended = [i for i, row in enumerate(numbers) if row.get("profile") not in (None, "primary")
                    and np.isfinite(medians[i])]
        if extended:
            ax.scatter(x[extended], medians[extended], facecolors="white", edgecolors=color,
                       marker=marker, linewidth=1.25, s=37, zorder=6)


def figure(data, out, memory=False):
    fig, axes = plt.subplots(2, 2, figsize=(11, 7.8))
    fig.subplots_adjust(top=.84, bottom=.10, left=.087, right=.97, hspace=.43, wspace=.28)
    fig.suptitle("Four-bit Bitset NDD comparison", fontsize=20, fontweight="semibold", x=.087, ha="left", y=.975)
    subtitle = ("Peak host RSS and allocated GPU device buffers"
                if memory else "Cold-process runtime and resident Apply latency")
    fig.text(.087, .927, subtitle, color="#4a5661", fontsize=11)
    legend = [Line2D([], [], color=color, label=name, marker=marker, linewidth=1.65)
              for name, color, marker in zip(ENGINES, COLORS, MARKERS, strict=True)]
    if memory:
        legend.append(Line2D([], [], color=COLORS[-1], label="GPU device allocation",
                             linestyle="--", marker="D", markersize=4))
    elif any("timeout=" in row["statuses"] for row in data.values()):
        legend.append(Line2D([], [], color="#5f6874", label="Watchdog reached", linestyle="none", marker="x"))
    if any(row["engine"] == "NDD-GPU" and row["profile"] != "primary" for row in data.values()):
        legend.append(Line2D([], [], color=COLORS[-1], label="Expanded GPU arena",
                             marker="^", markerfacecolor="white", linestyle="none"))
    if any(row["profile"] == "host-18GiB" for row in data.values()):
        legend.append(Line2D([], [], color="#5f6874", label="Expanded host budget",
                             marker="o", markerfacecolor="white", linestyle="none"))
    fig.legend(handles=legend, loc="upper left", bbox_to_anchor=(.08, .912), ncol=min(5, len(legend)),
               frameon=False, fontsize=9, columnspacing=1.3)
    for ax, (task, operation, title) in zip(axes.flat, PANELS, strict=True):
        labels = instances(data, task, operation)
        visible = [label.split("-")[0] if operation else label.replace("x", "×") for label in labels]
        if memory:
            metric, factor, unit = "host_peak_kib", 1 / 1024, "Peak memory (MiB)"
        elif operation:
            metric, factor, unit = "apply_ms", 1, "Apply latency (ms)"
        else:
            metric, factor, unit = "wall_sec", 1, "Cold wall time (s)"
        style_axes(ax, title, visible, unit)
        for name, color, marker in zip(ENGINES, COLORS, MARKERS, strict=True):
            series(ax, data, task, labels, name, metric, factor, color, marker)
            if not memory and not operation:
                for label in labels:
                    row = data.get((task, label, name), {})
                    if "timeout=" in row.get("statuses", "") and not row["wall_sec"]:
                        ax.scatter(int(label.split("x")[0]) + .09 * (ENGINES.index(name) - 1), row["timeout_sec"],
                                   color=color, marker="x", zorder=5)
        if memory:
            series(ax, data, task, labels, ENGINES[-1], "device_bytes", 1 / 2**20, COLORS[-1], "D", "--")
    footer = ("Medians of completed samples. Bars span the observed minimum and maximum. See the table for capacity failures."
              if memory else "Medians of validated samples. Bars span the observed minimum and maximum. Missing points are listed in the table.")
    fig.text(.087, .038, footer, fontsize=9, color="#4a5661")
    fig.savefig(out, dpi=190)
    plt.close(fig)


def apply_wall(data, out):
    fig, axes = plt.subplots(1, 2, figsize=(10, 4.25))
    fig.subplots_adjust(top=.72, bottom=.16, left=.1, right=.97, wspace=.25)
    fig.suptitle("Apply end-to-end wall time", fontsize=18, fontweight="semibold", x=.1, ha="left", y=.96)
    fig.text(.1, .865, "Independent processes including operand import, Apply, counting and teardown.",
             fontsize=10, color="#4a5661")
    legend = [Line2D([], [], color=c, label=e, marker=m)
              for e, c, m in zip(ENGINES, COLORS, MARKERS, strict=True)]
    fig.legend(handles=legend, loc="upper left", bbox_to_anchor=(.09, .85), ncol=3, frameon=False)
    for ax, op in zip(axes, ("and", "or"), strict=True):
        labels = instances(data, "apply", op)
        style_axes(ax, op.upper(), [label.split("-")[0] for label in labels], "Cold wall time (s)")
        for name, color, marker in zip(ENGINES, COLORS, MARKERS, strict=True):
            series(ax, data, "apply", labels, name, "wall_sec", 1, color, marker)
    fig.savefig(out, dpi=180)
    plt.close(fig)


def tuning_figure(rows, out):
    entries = defaultdict(list)
    for row in rows:
        if row["status"] == "ok" and row["phase"] == "gpu-queue":
            entries[(row["benchmark"], row["profile"])].append(row)
    if not entries:
        return
    fig, axes = plt.subplots(2, 2, figsize=(9.5, 7.1))
    fig.subplots_adjust(top=.82, bottom=.11, left=.105, right=.97, hspace=.44, wspace=.27)
    fig.suptitle("Four-bit WarpDD arena profiles", fontsize=19, x=.105, ha="left", y=.96)
    fig.text(.105, .905, "Same workload and arena capacities, with three independent processes per profile.",
             fontsize=10, color="#4a5661")
    profiles = ("flat", "chunked", "gc")
    labels = ("Flat", "Chunked", "Chunked + GC")
    for panel, (task, title) in zip(axes, (("queens", "N-Queens 13"), ("life", "Life 4×4")), strict=True):
        for ax, (metric, factor, unit) in zip(panel, (("wall_sec", 1, "Cold wall time (s)"),
                                                    ("device_bytes", 1 / 2**20, "Device allocation (MiB)")),
                                               strict=True):
            ax.set_title(title, loc="left", fontsize=13)
            ax.set_ylabel(unit)
            ax.set_xticks(range(3), labels)
            ax.spines[["top", "right"]].set_visible(False)
            ax.grid(axis="y", alpha=.2)
            for i, profile in enumerate(profiles):
                values = [float(row[metric]) * factor for row in entries[task, profile]]
                if values:
                    m = median(values)
                    ax.bar(i, m, color=COLORS[i], width=.58, zorder=3)
                    ax.errorbar(i, m, yerr=[[m - min(values)], [max(values) - m]], color="#303c46", capsize=4)
            ax.set_ylim(bottom=0)
    fig.savefig(out, dpi=180)
    plt.close(fig)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    with (args.directory / "runs.csv").open() as file:
        data = summarize(row for row in csv.DictReader(file) if row["phase"] == "formal")
    if not data:
        raise ValueError("No formal samples")
    tuning_path = args.directory / "gpu-tuning.csv"
    if tuning_path.exists():
        with tuning_path.open() as file:
            tuning = list(csv.DictReader(file))
        supplemental = summarize(row for row in tuning if row["phase"] == "gpu-boundary")
        for key, row in supplemental.items():
            if row["completed"] and not data[key]["completed"]:
                data[key] = row
        tuning_figure(tuning, args.directory / "gpu-optimizations.png")
    for phase in ("gpu-queue-recheck", "gpu-edge-recheck"):
        path = args.directory / (phase + ".csv")
        if path.exists():
            with path.open() as file:
                rechecked = summarize(row for row in csv.DictReader(file) if row["phase"] == phase)
            for key, row in rechecked.items():
                if row["completed"] and not data[key]["completed"]:
                    data[key] = row
    extension_path = args.directory / "apply-extension.csv"
    if extension_path.exists():
        with extension_path.open() as file:
            data.update(summarize(row for row in csv.DictReader(file) if row["phase"] == "apply-extension"))
    recheck_path = args.directory / "cpu-capacity.csv"
    if recheck_path.exists():
        with recheck_path.open() as file:
            rechecked = summarize(row for row in csv.DictReader(file) if row["phase"] == "cpu-capacity")
        for key, row in rechecked.items():
            if row["completed"] and not data[key]["completed"]:
                data[key] = row
    records = list(data.values())
    with (args.directory / "summary.csv").open("w", newline="") as file:
        writer = csv.DictWriter(file, list(records[0]))
        writer.writeheader()
        writer.writerows(records)
    figure(data, args.directory / "runtime.png")
    figure(data, args.directory / "memory.png", memory=True)
    apply_wall(data, args.directory / "apply-wall.png")


if __name__ == "__main__":
    main()
