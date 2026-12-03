#!/usr/bin/env python3
"""Run the resident N=8 query matrix in sequential, alternating cold processes."""
import argparse
import csv
import json
import os
from pathlib import Path
import shlex
import subprocess
from time import monotonic

ROOT = Path(__file__).resolve().parents[3]
SOURCE = Path("experiments/ndd-gpu/resident")
BUILD = Path(".build/ndd-gpu/resident")
GPU_COLUMNS = """batch requests setup_ms base_ms session_before_cleanup_ms query_wall_ms plan_gpu_ms
apply_gpu_ms mark_gpu_ms publish_gpu_ms collect_gpu_ms distinct_new cache_hits duplicates active_blocks
cached_roots arena_nodes base_reachable_nodes static_bytes publish_candidates publish_new retransfer_bytes
device_bytes cleanup_ms driver_version nvrtc_version""".split()
CPU_COLUMNS = """backend workers batch requests setup_ms base_ms session_before_cleanup_ms query_wall_ms
distinct_new cache_hits duplicates cleanup_ms""".split()
FIELDS = """scenario repeat backend workers topology publication transfer cpu_cache process_wall_ms
session_wall_ms max_rss_kib command""".split()
FIELDS += list(dict.fromkeys(GPU_COLUMNS + CPU_COLUMNS))
FIELDS = list(dict.fromkeys(FIELDS))


def configurations(scenario):
    cpu = [(kind, str(workers), cache) for cache in ((False, True) if scenario == "reuse" else (False,))
           for kind in ("BDD", "BITSET") for workers in (1, 6)]
    for kind, workers, cache in cpu:
        command = [str(BUILD / "cpu_control"), kind, workers, scenario]
        if cache:
            command.append("cache")
        yield command, CPU_COLUMNS, {"cpu_cache": "on" if cache else "off"}
    gpu = [("grid", "local", "resident"), ("grid", "parallel", "resident")]
    if scenario != "reuse":
        gpu += [("one", "local", "resident"), ("grid", "publish", "resident")]
    if scenario == "64":
        gpu.append(("grid", "local", "retransfer"))
    for topology, publication, transfer in gpu:
        command = [str(BUILD / "query_bench"), str(SOURCE), scenario, topology, publication]
        if transfer == "retransfer":
            command.append(transfer)
        yield (command, GPU_COLUMNS, {"backend": "CUDA", "topology": topology,
                                     "publication": publication, "transfer": transfer})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--scenarios", nargs="+", choices=("1", "8", "32", "64", "reuse"),
                        default=("1", "8", "32", "64", "reuse"))
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("repetitions must be positive")
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    cmd_output = subprocess.check_output
    metadata = {
        "n": 8,
        "repeats": args.repeats,
        "scenarios": args.scenarios,
        "compiler": cmd_output(["c++", "--version"], text=True).splitlines()[0],
        "commit": cmd_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "native_engine_commit": cmd_output(["git", "-C", "libraries/ndd-parallel", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "device": cmd_output(["nvidia-smi", "--query-gpu=name,driver_version,memory.total",
                              "--format=csv,noheader"], text=True).strip(),
        "note": "Queries include host packet upload, synchronous result readback and all GPU phases. "
                "Whole process includes the independent graph oracle, session_wall_ms excludes verification."
    }
    output.with_suffix(".json").write_text(json.dumps(metadata, indent=2) + "\n")
    usage = ROOT / BUILD / f"query-rss-{output.stem}.txt"
    env = os.environ.copy()
    env.pop("NDD_RESIDENT_COLLISIONS", None)
    with output.open("w", newline="") as file:
        writer = csv.DictWriter(file, FIELDS)
        writer.writeheader()
        for scenario in args.scenarios:
            configs = list(configurations(scenario))
            for repeat in range(1, args.repeats + 1):
                for command, columns, config in configs if repeat % 2 else reversed(configs):
                    start = monotonic()
                    result = subprocess.run(["/usr/bin/time", "-f", "%M", "-o", usage, *command],
                                            cwd=ROOT, env=env, text=True, capture_output=True, timeout=60)
                    wall = (monotonic() - start) * 1000
                    if result.returncode:
                        raise RuntimeError(f"{shlex.join(command)} exited {result.returncode}: {result.stderr}")
                    lines = list(csv.reader(result.stdout.splitlines()))
                    rss = int(usage.read_text().strip())
                    if len(lines) != (4 if scenario == "reuse" else 1):
                        raise RuntimeError(f"unexpected batch count from {shlex.join(command)}")
                    for values in lines:
                        row = dict(zip(columns, values, strict=True))
                        row.update(config, scenario=scenario, repeat=repeat, process_wall_ms=wall,
                                   max_rss_kib=rss, command=shlex.join(command))
                        row["session_wall_ms"] = float(row["session_before_cleanup_ms"]) + float(row["cleanup_ms"])
                        writer.writerow(row)
                    file.flush()
                print(f"{scenario} repeat {repeat}/{args.repeats} collected", flush=True)


if __name__ == "__main__":
    main()
