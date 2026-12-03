#!/usr/bin/env python3
"""Run the GPU feasibility matrix with one independent process at a time."""
import argparse
import csv
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
from time import monotonic, time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.run_benchmarks import configure_tictactoe
from suite.scale import scale_cases

VARIANTS = ("java", "published", "bdd", "bitset1", "bitset6", "batch-cpu", "batch-cuda")
FIELDS = """workload instance variant repeat iteration workers field_width order_width memory_mib gc_interval
threshold algorithm reduction wall_sec process_wall_sec init_sec build_sec apply_sec count_sec cleanup_sec max_rss_kib result expected status
exit_code started_epoch ended_epoch stdout stderr command nodes_created manager_peak_nodes manager_peak_bytes
calls fallback layers_cpu layers_cuda candidates_cpu candidates_cuda pack_ns expand_ns child_ns reduce_ns
max_layer_candidates eligible_child_ns eligible_reduce_ns
total_ns host_bytes device_bytes h2d_ns kernel_ns d2h_ns sync_ns verified_parents verified_samples
driver nvrtc sm free_bytes total_bytes
init_ns native_pairs native_cache_hits native_candidates native_nonempty native_candidate_worker_ns
native_peak_nodes native_peak_edges native_merge_worker_ns""".split()


def cases(workload, requested):
    scales = [54, 56, 58, 60, 62, 64] if workload == "tic-tac-toe" else None
    return [case for case in scale_cases(workload, ROOT / "data", scales)
            if not requested or case.id in requested]


def command(args, case, variant):
    out = args.build
    queens = case.benchmark == "nqueens"
    memory = 8192 if queens else 4096
    workers = 1 if variant in ("java", "bitset1") else 6
    baseline = variant in ("java", "published")
    width = case.field_width if queens else 8
    if not baseline:
        width = (int(case.id) - 1).bit_length() if queens else args.ttt_field_width
    labels = "BITSET" if variant.startswith(("bitset", "batch")) else "BDD"
    mode = variant[6:] if variant.startswith("batch-") else "native"
    engine = out / ("engine" if mode != "native" or args.native_profile or args.warm > 1 else "engine-native")
    wide = not queens and not baseline and width == 8
    if wide:
        engine = out / "engine-wide"
    elif args.node_peak:
        engine = out / "engine-peak"
    env = {**os.environ, "LC_ALL": "C", "NDD_GPU_MODE": mode,
           "NDD_GPU_THRESHOLD": str(args.threshold), "NDD_GPU_REDUCE": args.reduction, "NDD_BENCH_WORKERS": str(workers),
           "NDD_BENCH_FIELD_WIDTH": str(width), "NDD_BENCH_PARALLEL_LABELS": labels}
    for key in ("NDD_GPU_TRACE", "NDD_GPU_PROFILE", "NDD_GPU_VERIFY", "NDD_TTT_TRACE"):
        env.pop(key, None)
    if args.native_profile and labels == "BITSET" and mode == "native":
        env["NDD_GPU_PROFILE"] = "1"
    if args.verify and mode != "native":
        env["NDD_GPU_VERIFY"] = "1"
    row = dict(workers=workers, field_width=width, order_width="" if queens else 8,
               memory_mib=memory, gc_interval="", threshold=args.threshold if mode == "cuda" else "",
               algorithm=mode, reduction=args.reduction if mode != "native" else "")
    if queens:
        if variant == "java":
            deps = sorted((out / "java/deps").glob("*.jar"))
            cmd = [args.java, f"-Xmx{memory}m", "-Xss16m", "-XX:ActiveProcessorCount=1",
                   "-cp", os.pathsep.join(map(str, [out / "java/NDD-main", *deps])),
                   "application.nqueen.NDDSolution", case.id]
        elif variant == "published":
            cmd = [engine / "ndd_parallel_queens", case.id, workers, memory]
            row["gc_interval"] = 128
        elif args.warm > 1:
            cmd = [engine / "ndd-gpu/ndd_queens_reuse", case.id, labels, workers, memory, args.warm]
            row["gc_interval"] = 128
        else:
            cmd = [engine / "pndd/pndd_nqueens", case.id, labels, workers, 1, 0, memory]
            row["gc_interval"] = 128
    else:
        target = "NDD-main" if variant == "java" else "NDD-Parallel-wide" if wide else "NDD-Parallel"
        cp = [out / "java" / target]
        if variant == "java":
            cp.extend(sorted((out / "java/deps").glob("*.jar")))
        env.update(NDD_BENCH_BACKEND="SoABackend" if variant == "java" else "ParallelNddBackend",
                   NDD_BENCH_CLASSPATH=os.pathsep.join(map(str, cp)),
                   NDD_BENCH_JAVA_LIB=str(engine / "pndd"),
                   NDD_BENCH_PARALLEL_GC_INTERVAL="1024", NDD_BENCH_PARALLEL_ITE="scalar")
        if variant != "java":
            row["gc_interval"] = 1024
        case = configure_tictactoe(case, "localized", width, order_width=8)
        cmd = [out / "ttt/src/java_tic-tac-toe", "-M", memory, "-P", workers, *case.args]
        if args.warm > 1:
            cmd.extend(("-r", args.warm))
        if args.trace:
            env["NDD_TTT_TRACE"] = "1"
    return list(map(str, cmd)), env, row


def read_kv(line):
    return dict(value.split("=", 1) for value in line.split())


def parse_output(workload, out, err):
    row = {}
    for prefix in ("NDD_BATCH", "NDD_GPU_DEVICE", "NDD_NATIVE", "NDD_PEAK"):
        match = re.search(rf"^{prefix} (.+)$", err, re.M)
        if match:
            row.update({key: value for key, value in read_kv(match[1]).items() if key in FIELDS})
    if workload == "nqueens":
        metric = re.search(r"^NQUEENS_METRICS (.+)$", out, re.M)
        if metric:
            data = read_kv(metric[1])
            row.update(result=data["solutions"], init_sec=data.get("init_sec", ""),
                       count_sec=data.get("count_sec", ""), nodes_created=data.get("ndd_nodes_created", ""))
            phases = re.search(r"^PNDD_QUEENS_PHASES (.+)$", err, re.M)
            if phases:
                data = read_kv(phases[1])
                row.update(build_sec=data["build_s"], apply_sec=data["reduce_s"])
        elif out.lstrip().startswith("{"):
            data = json.loads(out)
            row.update(result=data["solutions"], init_sec=data["init_s"], build_sec=data["build_s"],
                       apply_sec=data["reduce_s"], count_sec=data["count_s"], cleanup_sec=data["cleanup_s"],
                       nodes_created=data["nodes_created"], manager_peak_bytes=data["peak_native_bytes"])
    else:
        start = out.find("{")
        if start >= 0:
            document, _ = json.JSONDecoder().raw_decode(out[start:])
            data = document["benchmark"]
            row.update(result=data["satcount"]["result"], build_sec=data["initial"]["time (ms)"] / 1000,
                       apply_sec=data["apply"]["time (ms)"] / 1000,
                       count_sec=data["satcount"]["time (ms)"] / 1000)
            row["init_sec"] = document["bdd package"]["init time (ms)"] / 1000
            counters = re.search(r"^NDD_COUNTERS (\d+) ", err, re.M)
            if counters:
                row["nodes_created"] = counters[1]
    return row


def run(args, case, variant, repeat):
    cmd, env, row = command(args, case, variant)
    location = args.output / "logs" / case.benchmark / case.id
    location.mkdir(parents=True, exist_ok=True)
    stdout, stderr, usage = (location / f"{variant}-{repeat}.{extension}"
                             for extension in ("out", "err", "rss"))
    if args.trace and variant == "batch-cpu":
        trace = location / f"{variant}-{repeat}-batches"
        trace.mkdir(exist_ok=True)
        env["NDD_GPU_TRACE"] = str(trace)
    row.update(workload=case.benchmark, instance=case.id, variant=variant, repeat=repeat,
               iteration=1, stdout=str(stdout.relative_to(args.output)),
               stderr=str(stderr.relative_to(args.output)), expected=case.expected,
               command=json.dumps(cmd), started_epoch=time())
    status = "ok"
    start = monotonic()
    with stdout.open("w") as out, stderr.open("w") as err:
        proc = subprocess.Popen(["/usr/bin/time", "-f", "%M", "-o", usage, *cmd], cwd=ROOT,
                                env=env, stdout=out, stderr=err, start_new_session=True)
        try:
            proc.wait(timeout=args.timeout)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGTERM)
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()
            status = "timeout"
    elapsed = monotonic() - start
    row.update(wall_sec=elapsed, process_wall_sec=elapsed, ended_epoch=time(), exit_code=proc.returncode)
    if usage.exists():
        rss = usage.read_text().strip().splitlines()
        if rss and rss[-1].isdigit():
            row["max_rss_kib"] = rss[-1]
    out, err = stdout.read_text(errors="replace"), stderr.read_text(errors="replace")
    try:
        row.update(parse_output(case.benchmark, out, err))
    except (ValueError, KeyError):
        pass
    if status == "ok":
        if proc.returncode:
            status = "memory" if re.search(r"out of memory|memory budget exhausted|OutOfMemoryError", err, re.I) else "error"
        elif str(row.get("result")) != case.expected:
            status = "wrong_result"
    row["status"] = status
    if args.warm > 1 and status == "ok":
        row["wall_sec"] = sum(float(row.get(key) or 0) for key in ("init_sec", "build_sec", "apply_sec", "count_sec"))
    yield row
    for item in re.finditer(r"^NDD_(?:TTT|QUEENS)_REPEAT (\d+) (\d+) ([\d.]+) ([\d.]+) ([\d.]+) ([\d.]+)$",
                            err, re.M):
        iteration, result, build, apply, count, total = item.groups()
        yield {**row, "iteration": iteration, "result": result, "init_sec": "",
               "build_sec": float(build) / 1000, "apply_sec": float(apply) / 1000,
               "count_sec": float(count) / 1000, "wall_sec": float(total) / 1000,
               "status": "ok" if result == case.expected else "wrong_result"}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--build", type=Path, default=ROOT / ".build/ndd-gpu")
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--workloads", nargs="+", choices=("nqueens", "tic-tac-toe"),
                   default=("nqueens", "tic-tac-toe"))
    p.add_argument("--instances", nargs="+")
    p.add_argument("--variants", nargs="+", choices=VARIANTS, default=VARIANTS)
    p.add_argument("--repeats", type=int, default=5)
    p.add_argument("--threshold", type=int, default=500000)
    p.add_argument("--ttt-field-width", type=int, choices=(4, 8), default=4)
    p.add_argument("--reduction", choices=("original", "merge"), default="original")
    p.add_argument("--timeout", type=int, default=500)
    p.add_argument("--trace", action="store_true")
    p.add_argument("--native-profile", action="store_true")
    p.add_argument("--node-peak", action="store_true", help="Use the peak-instrumented BDD control with wide Tic-Tac-Toe")
    p.add_argument("--verify", action="store_true", help="Check outgoing masks and sample large ANDs")
    p.add_argument("--warm", type=int, default=1)
    p.add_argument("--java", default="java")
    args = p.parse_args()
    if min(args.repeats, args.timeout, args.warm) < 1 or args.threshold < 0:
        p.error("positive repetitions and timeout, and a nonnegative threshold are required")
    if args.warm > 1 and "nqueens" in args.workloads and {"java", "published"}.intersection(args.variants):
        p.error("warm N-Queens uses the compact entry")
    if args.node_peak and (args.workloads != ["tic-tac-toe"] or args.ttt_field_width != 8):
        p.error("--node-peak requires eight-bit Tic-Tac-Toe")
    args.output = args.output.resolve()
    args.build = args.build.resolve()
    args.output.mkdir(parents=True, exist_ok=True)
    metadata = {key: str(value) if isinstance(value, Path) else value for key, value in vars(args).items()}
    metadata["git_head"] = subprocess.check_output(["git", "-C", ROOT, "rev-parse", "HEAD"], text=True).strip()
    metadata["engine_git_head"] = subprocess.check_output(
        ["git", "-C", ROOT / "libraries/ndd-parallel", "rev-parse", "HEAD"], text=True).strip()
    metadata["versions"] = {name: subprocess.getoutput(cmd).strip() for name, cmd in
                            (("kernel", "uname -a"), ("cc", "cc --version | head -1"),
                             ("cmake", "cmake --version | head -1"), ("gpu", "nvidia-smi"))}
    metadata["versions"]["java"] = subprocess.run([args.java, "-version"], capture_output=True,
                                                     text=True).stderr.strip()
    metadata["build_options"] = {}
    for name in ("engine", "engine-native", "engine-wide", "engine-peak", "ttt"):
        cache = args.build / name / "CMakeCache.txt"
        if cache.is_file():
            metadata["build_options"][name] = [line for line in cache.read_text().splitlines()
                                                if re.match(r"(?:CMAKE_(?:BUILD_TYPE|C_FLAGS|CXX_FLAGS)|PNDD_|NDD_)", line)]
    (args.output / "run.json").write_text(json.dumps(metadata, indent=2) + "\n")
    failed = False
    with (args.output / "runs.csv").open("w", newline="") as csvfile:
        writer = csv.DictWriter(csvfile, fieldnames=FIELDS)
        writer.writeheader()
        for workload in args.workloads:
            for case in cases(workload, args.instances):
                for repeat in range(1, args.repeats + 1):
                    variants = args.variants if repeat % 2 else tuple(reversed(args.variants))
                    for variant in variants:
                        for row in run(args, case, variant, repeat):
                            writer.writerow(row)
                            csvfile.flush()
                            print(workload, case.id, variant, repeat, row["iteration"], row["status"],
                                  f'{row["wall_sec"]:.6f}', row.get("result", ""), flush=True)
                            failed |= row["status"] != "ok"
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
