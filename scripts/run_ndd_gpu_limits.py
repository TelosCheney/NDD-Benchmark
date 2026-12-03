#!/usr/bin/env python3
"""Measure and plot the GPU-only N-Queens and Game of Life scaling campaign."""
import argparse
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import signal
import subprocess
from threading import Event, Timer
from time import monotonic

import publish_scale_results as gallery


ROOT = Path(__file__).resolve().parents[1]
TASKS = ("nqueens", "game-of-life")
COLUMNS = (
    "benchmark instance scale profile status time_sec max_rss_kb device_bytes planned_bytes "
    "free_bytes total_bytes solutions node_capacity cache_capacity queue_capacity pending_capacity "
    "peak_queue peak_pending completed_prefixes total_prefixes fail_step fail_field detail "
    "command stdout stderr"
).split()
CAPACITY_ERRORS = {
    1: "node capacity", 2: "unique table", 3: "operation cache", 4: "field queue",
    5: "pending arena", 6: "batch table", 7: "count overflow", 8: "invalid handle", 11: "queue chunk arena",
}


def fields_from_log(prefix, log):
    result = {}
    for line in log.splitlines():
        if line.startswith(prefix + " "):
            result.update(re.findall(r"(\w+)=(\d+)", line))
    return result


def host_oom_kills():
    try:
        events = dict(line.split() for line in Path("/sys/fs/cgroup/memory.events").read_text().splitlines())
    except FileNotFoundError:
        return 0
    return int(events.get("oom_kill", 0))


def cold_process(command, stdout, stderr, seconds):
    expired = Event()
    start = monotonic()
    with stdout.open("w") as log_out, stderr.open("w") as log_err:
        process = subprocess.Popen(command, cwd=ROOT, stdout=log_out, stderr=log_err,
                                   start_new_session=True)

        def stop():
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                return
            expired.set()

        watchdog = None
        if seconds:
            watchdog = Timer(max(0, seconds - (monotonic() - start)), stop)
            watchdog.start()
        try:
            _, status, resource = os.wait4(process.pid, 0)
            wall = monotonic() - start
        except BaseException:
            stop()
            _, status, _ = os.wait4(process.pid, 0)
            raise
        finally:
            if watchdog is not None:
                watchdog.cancel()
                watchdog.join()
            process.returncode = os.waitstatus_to_exitcode(status)
    return process.returncode, wall, resource.ru_maxrss, expired.is_set()


def measure(task, size, name, options, build, out, seconds):
    life = task == "game-of-life"
    instance = f"{size}x4" if life else str(size)
    domain = 2 if life else 8 if size == 8 else 16 if size <= 16 else 32
    paths = out / "logs" / task / instance
    paths.mkdir(parents=True, exist_ok=True)
    stdout, stderr = (paths / f"{name}.{suffix}" for suffix in ("out", "err"))
    workload = f"life{size}" if life else str(size)
    image = "life2.cubin" if "--compact-life-nodes" in options else f"domain{domain}.cubin"
    command = [
        str(build / "bench"), str(build / image), workload, "32", "128" if life else "0",
        "--all-grid", "--no-op-events", "--limit-diagnostics", *map(str, options),
    ]
    oom_kills = host_oom_kills()
    returncode, wall, rss, expired = cold_process(command, stdout, stderr, seconds)
    log = stderr.read_text()
    inputs = tuple(line.split(",") for line in stdout.read_text().splitlines() if line[:1].isdigit())
    row = dict(benchmark=task, instance=instance, scale=size, profile=name, time_sec=f"{wall:.6f}",
               max_rss_kb=rss, command=json.dumps(command), stdout=str(stdout.relative_to(out)),
               stderr=str(stderr.relative_to(out)))
    row.update(fields_from_log("NDD_ARENA", log))
    row.update(fields_from_log("NDD_RESERVED", log))
    row.update({key: value for key, value in fields_from_log("NDD_PROGRESS", log).items()
                if key in {"completed_prefixes", "total_prefixes"}})
    if inputs:
        last = inputs[-1]
        row.update(device_bytes=last[23], peak_queue=max(int(record[13]) for record in inputs),
                   peak_pending=max(int(record[14]) for record in inputs))
    if returncode == 0 and inputs and rss:
        total = fields_from_log("NDD_TOTAL", log)
        row.update(status="ok", solutions=total.get("solutions", last[6]))
    elif expired and returncode == -signal.SIGKILL:
        row.update(status="timeout", detail=f"{seconds} s cold-process limit")
    elif returncode == -signal.SIGKILL and host_oom_kills() > oom_kills:
        row.update(status="host_memory_limit", detail="Linux cgroup OOM kill")
    elif inputs and int(last[7]):
        error = int(last[7])
        row.update(status="arena_capacity" if error <= 6 or error == 11 else "invalid_result",
                   detail=CAPACITY_ERRORS.get(error, f"device error {error}"),
                   fail_step=last[9], fail_field=last[10])
    else:
        detail = next((line for line in reversed(log.splitlines()) if not line.startswith("NDD_")), "")
        status = "vram_limit" if "device arena exceeds free VRAM" in detail else "error"
        if detail.lower() == "out of memory":
            status = "cuda_out_of_memory"
        row.update(status=status, detail=detail or f"process exited with status {returncode}")
    return row


def read_rows(path):
    if not path.exists():
        return []
    with path.open(newline="") as file:
        return list(csv.DictReader(file))


def run(args):
    out, build = args.output.resolve(), args.build_dir.resolve()
    out.mkdir(parents=True, exist_ok=True)
    plan = json.loads(args.plan.read_text())
    artifacts = ("bench", "domain2.cubin", "life2.cubin", "domain8.cubin", "domain16.cubin", "domain32.cubin")
    machine = subprocess.check_output([
        "nvidia-smi", "--query-gpu=name,driver_version,memory.total", "--format=csv,noheader,nounits",
    ], text=True).strip()
    provenance = dict(gpu=machine, timeout_sec=args.timeout,
                      mem_total_kib=int(Path("/proc/meminfo").read_text().splitlines()[0].split()[1]),
                      cuda_build=(build / "build-versions.txt").read_text().splitlines(),
                      sha256={name: sha256((build / name).read_bytes()).hexdigest() for name in artifacts},
                      plan=plan)
    measurements = out / "metrics.csv"
    history = read_rows(measurements)
    existing = {(row["benchmark"], int(row["scale"]), row["profile"]): row for row in history}
    manifest = out / "run.json"
    if manifest.exists():
        previous = json.loads(manifest.read_text())
        for field in ("gpu", "timeout_sec", "sha256"):
            if previous[field] != provenance[field]:
                raise ValueError(f"{field} differs from the existing campaign. Select a new output directory.")
    manifest.write_text(json.dumps(provenance, indent=2) + "\n")
    with measurements.open("a", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=COLUMNS, lineterminator="\n")
        if not history:
            writer.writeheader()
        for task in args.benchmark:
            for size_text, configurations in sorted(plan[task].items(), key=lambda item: int(item[0])):
                size = int(size_text)
                if args.size and size not in args.size:
                    continue
                for name, options in configurations.items():
                    row = existing.get((task, size, name))
                    if row is None:
                        print(f"Starting {task} {size} ({name})", flush=True)
                        row = measure(task, size, name, options, build, out, args.timeout)
                        writer.writerow(row)
                        file.flush()
                    print(task, row["instance"], name, row["status"], row["time_sec"],
                          row.get("solutions") or row.get("detail"), flush=True)
                    if row["status"] in {"ok", "timeout", "host_memory_limit"}:
                        break
                if row["status"] != "ok":
                    # Keep the failed size in the dataset and stop this workload.
                    break


def draw_figures(out):
    rows = read_rows(out / "metrics.csv")
    gpu = "NDD-GPU"
    gallery.MAIN_TARGETS = (gpu,)
    gallery.NDD_COLORS[gpu] = "#237a61"
    gallery.MARKERS[gpu] = "^"
    vram = {**gallery.style(gpu), "label": "NDD-GPU VRAM reservation", "marker": "s",
            "linestyle": (0, (4, 2)), "linewidth": 1.5}
    for task in TASKS:
        selected = {}
        for row in rows:
            if row["benchmark"] == task:
                selected[row["instance"]] = row
        if not any(row["status"] == "ok" for row in selected.values()):
            continue
        points, timeouts, vram_limits = [], [], []
        for row in sorted(selected.values(), key=lambda value: int(value["scale"])):
            size = int(row["scale"])
            if row["status"] == "ok":
                row["device_kib"] = float(row["device_bytes"]) / 1024
            elif row["status"] == "timeout":
                timeouts.append((size, float(row["detail"].split()[0])))
            elif row["status"] == "vram_limit" and row["planned_bytes"]:
                vram_limits.append((size, int(row["planned_bytes"]) / 1024**2))
            points.append((size, row["instance"], {gpu: [row]}))
        figures = out / task
        figures.mkdir(exist_ok=True)
        for metric, title, _, log in gallery.CHARTS[:4]:
            memory = metric == "max_rss_kb"
            if memory:
                title = "Peak RSS and GPU VRAM"
            path = figures / (metric + ("_log" if log else "") + ".png")
            gallery.draw(task, {"": points}, metric, title, log, path,
                         rss_overlay=(gpu, "device_kib", vram) if memory else None,
                         limit_points=vram_limits if memory else timeouts,
                         limit_label="VRAM reservation rejected" if memory else "Time limit reached")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-dir", type=Path, default=ROOT / ".build/ndd-gpu/multiblock")
    parser.add_argument("--output", type=Path, default=ROOT / ".build/ndd-gpu-limits/measurements")
    parser.add_argument("--plan", type=Path, default=ROOT / "suite/ndd-gpu-limit-configs.json")
    parser.add_argument("--benchmark", nargs="+", choices=TASKS, default=TASKS)
    parser.add_argument("--size", type=int, nargs="+")
    parser.add_argument("--timeout", type=int, default=500, help="per-attempt limit in seconds (0 disables it)")
    parser.add_argument("--figures-only", action="store_true")
    args = parser.parse_args()
    if args.timeout < 0:
        parser.error("--timeout must be nonnegative")
    if not args.figures_only:
        run(args)
    draw_figures(args.output)


if __name__ == "__main__":
    main()
