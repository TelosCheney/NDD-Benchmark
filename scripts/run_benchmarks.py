#!/usr/bin/env python3
"""Build, run, verify and record the benchmark matrix."""
import argparse
import csv
import fcntl
from dataclasses import replace
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from suite.build import (ROOT, BUILD, DATA, LIBRARIES, WORKLOADS, NATIVE_TARGETS, JAVA_TARGETS,
                         binary_name, build_java, build_native)
from suite.instances import cases

MAIN_TARGETS = [*JAVA_TARGETS, *NATIVE_TARGETS]
SYLVAN_TARGETS = {"Sylvan", "JSylvan"}
NDD_TARGETS = {"NDD", "NDD-Origin", "NDD-Parallel"}
SCALE_SYLVAN_WORKERS = 6
SCALE_PARALLEL_GC_INTERVALS = {
    "tic-tac-toe": 1024, "apply": 1024, "hamiltonian-cycle": 4096, "picotrav": 4096, "mcnet": 4096,
}
DEFAULT_MEMORY = {"smoke": 256, "scale": 2048, "paper": 12288}
SCALE_MEMORY = {"nqueens": 4096, "cnf": 4096}
SCALE_NDD_HEAP_MIB = {"nqueens": 8192, "tic-tac-toe": 4096, "knights-tour": 12288, "cnf": 8192}
COLUMNS = (
    "benchmark", "instance", "implementation", "repeat", "workers", "status", "detail",
    "time_sec", "wall_sec", "init_sec", "rebuild_sec", "count_sec", "quantify_sec", "max_rss_kb", "manager_memory_mib",
    "process_group_limit_mib", "input_sha256", "field_width", "result", "result_precision",
    "result_nodes", "nodes_created", "nodes_alive", "ndd_nodes_created", "ndd_nodes_alive",
    "bdd_nodes_created", "bdd_nodes_alive", "block_input_operations", "block_output_operations",
    "stdout", "stderr", "scale", "series",
)


def document(text):
    # JavaBDD writes table resize notices inside the benchmark's JSON.
    text = re.sub(r"(?m)^Resizing node table from \d+ to \d+[^\S\n]*\n", "", text)
    decoder = json.JSONDecoder(parse_float=Decimal)
    for line in re.finditer(r"^\s*\{", text, re.MULTILINE):
        try:
            decoded, _ = decoder.raw_decode(text[line.start():].lstrip())
        except ValueError:
            continue
        if isinstance(decoded, dict) and "benchmark" in decoded:
            return decoded
    return None


def fmt(value):
    return str(value).lower() if value is not None else None


def normalized(data, name, stderr):
    b = data["benchmark"]
    ops = b.get("apply") or b.get("apply+exists") or {}
    op = b.get("relprod") or ops
    out = dict(time_sec=float(b["total time (ms)"]) / 1000,
               init_sec=float(data["bdd package"]["init time (ms)"]) / 1000)
    count = b.get("satcount", {})
    result = count.get("result")
    if "time (ms)" in count:
        out["count_sec"] = float(count["time (ms)"]) / 1000
    quantify = b.get("prenex time (ms)", b.get("reachable", {}).get("time[exists] (ms)"))
    if quantify is not None:
        out["quantify_sec"] = float(quantify) / 1000
    out["result_nodes"] = b.get("final size (nodes)", op.get("final size (nodes)", op.get("size (nodes)")))
    if name in {"apply", "relprod"}:
        result = op.get("satcount")
        if "time (ms)" in op:
            out["time_sec"] = float(op["time (ms)"]) / 1000
            out["rebuild_sec"] = max(0, float(b["total time (ms)"]) / 1000 - out["time_sec"])
    if name == "picotrav":
        result = b.get("equal", {}).get("result")
    elif name == "qbf":
        result = b.get("satisfiable")
    elif name == "mcnet":
        # Building the symbolic transition system is part of the DD workload.
        out["rebuild_sec"] = float(b["net"]["time (ms)"]) / 1000
        out["time_sec"] += out["rebuild_sec"]
        counts = [value["satcount (states)"] for key, value in b.items() if
                  isinstance(value, dict) and "satcount (states)" in value and
                  ("reach" in key.lower() or "deadlock" in key.lower())]
        result = "/".join(map(str, counts)) if counts else None
    out["result"] = fmt(result)
    if result is not None:
        inexact = "NDD_INEXACT_COUNT" in stderr or (
            isinstance(result, (int, Decimal)) and result >= 2**53)
        out["result_precision"] = "potentially_inexact" if inexact else "exact"
    counters = re.search(r"^NDD_COUNTERS (-?\d+) (-?\d+) (-?\d+) (-?\d+)$", stderr, re.M)
    if counters:
        values = [int(value) for value in counters.groups()]
        for field, value in zip(("ndd_nodes_created", "bdd_nodes_created", "ndd_nodes_alive", "bdd_nodes_alive"),
                                values):
            if value >= 0:
                out[field] = value
        for metric, group in (("nodes_created", values[:2]), ("nodes_alive", values[2:])):
            if min(group) >= 0:
                out[metric] = sum(group)
    for prefix, metric in (("DD_MANAGER_NODES", "nodes_alive"), ("DD_CREATED_NODES", "nodes_created")):
        value = re.search(rf"^{prefix} (\d+)$", stderr, re.M)
        if value:
            out[metric] = int(value.group(1))
    resources = data.get("resource usage", {})
    for metric in ("block_input_operations", "block_output_operations"):
        out[metric] = resources.get(metric.replace("_", " "))
    return out


def cgroup_limit():
    try:
        limit = Path("/sys/fs/cgroup/memory.max").read_text().strip()
        return int(limit) // 2**20
    except (OSError, ValueError):
        return None


def oom_kills():
    try:
        events = dict(line.split() for line in Path("/sys/fs/cgroup/memory.events").read_text().splitlines())
        return int(events.get("oom_kill", 0))
    except OSError:
        return 0


def default_memory(profile, benchmark, target):
    memory = DEFAULT_MEMORY[profile]
    if profile == "scale":
        if target in NDD_TARGETS:
            return SCALE_NDD_HEAP_MIB.get(benchmark, memory)
        return SCALE_MEMORY.get(benchmark, memory)
    return memory


def run_case(case, target, repeat, executable, env, args, output, timeout):
    prefix = hashlib.sha256(case.id.encode()).hexdigest()[:12]
    location = output / "logs" / case.benchmark / target
    location.mkdir(parents=True, exist_ok=True)
    stdout, stderr, usage, metadata = [location / f"{prefix}-{repeat}.{extension}" for extension in
                                       ("out", "err", "rss", "json")]
    workers = (args.ndd_parallel_workers if target == "NDD-Parallel" else
               args.sylvan_workers if target in SYLVAN_TARGETS else
               args.workers if target.startswith("OxiDD-") else 1)
    memory_mib = args.memory_mib
    if memory_mib is None:
        memory_mib = default_memory(args.profile, case.benchmark, target)
    missing = [str(path) for path in case.inputs if not path.is_file()]
    if missing:
        return dict(benchmark=case.benchmark, instance=case.id, implementation=target,
                    repeat=repeat, status="error", detail=f"Missing input: {', '.join(missing)}")
    digest = []
    for path in case.inputs:
        with path.open("rb") as stream:
            digest.append(hashlib.file_digest(stream, "sha256").hexdigest())
    row = dict(benchmark=case.benchmark, instance=case.id, implementation=target, repeat=repeat,
               workers=workers, manager_memory_mib=memory_mib, process_group_limit_mib=cgroup_limit(),
               input_sha256=json.dumps(digest) if digest else None,
               field_width=case.field_width if target in NDD_TARGETS else None,
               stdout=str(stdout.relative_to(output)), stderr=str(stderr.relative_to(output)))
    original_ndd = case.benchmark == "nqueens" and target in NDD_TARGETS
    original_jsylvan = case.benchmark == "nqueens" and target == "JSylvan"
    original_javabdd = case.benchmark == "nqueens" and target == "JavaBDD"
    original_queens = original_ndd or original_jsylvan or original_javabdd
    if not original_queens and not executable.is_file():
        return dict(row, status="error", detail=f"Missing executable {executable.name}")
    cmd = [str(executable), "-M", str(memory_mib), "-P", str(workers)]
    scratch_root = BUILD / "scratch"
    scratch_root.mkdir(parents=True, exist_ok=True)
    scratch = tempfile.TemporaryDirectory(prefix="run-", dir=scratch_root)
    cmd += ["-T", scratch.name, *case.args]
    if original_ndd and target == "NDD-Parallel":
        cmd = [env["NDD_BENCH_PARALLEL_QUEENS"], case.id, str(workers), str(memory_mib)]
    elif original_ndd:
        cmd = ["java", f"-Xmx{memory_mib}m", "-Xss16m", "-XX:ActiveProcessorCount=1",
               "-cp", env["NDD_BENCH_CLASSPATH"], "application.nqueen.NDDSolution", case.id]
    if original_jsylvan:
        cmd = ["java", "-Xss16m", "-XX:ActiveProcessorCount=1", "-cp", env["NDD_BENCH_CLASSPATH"],
               "jsylvan.examples.JSylvanNQueens", "-w", str(workers), "--memory-mb", str(memory_mib), case.id]
    if original_javabdd:
        cmd = ["java", f"-Xmx{memory_mib}m", "-Xss16m", "-XX:ActiveProcessorCount=1",
               "-cp", env["NDD_BENCH_CLASSPATH"], "net.sf.javabdd.JavaBDDNQueens", "java", case.id]
    environment = {**os.environ, **env, "LC_ALL": "C", "NDD_BENCH_WORKERS": str(workers),
                   "NDD_BENCH_FIELD_WIDTH": str(case.field_width), "NDD_BENCH_WORKLOAD": case.benchmark}
    invocation = {"command": cmd, "inputs": digest, "instance": case.id}
    if target == "NDD-Parallel" and not original_ndd:
        gc_interval = getattr(args, "ndd_parallel_gc_interval", None)
        if gc_interval is None:
            gc_interval = (SCALE_PARALLEL_GC_INTERVALS.get(case.benchmark, 128)
                           if args.profile == "scale" else 128)
        environment["NDD_BENCH_PARALLEL_GC_INTERVAL"] = str(gc_interval)
        invocation["ndd_parallel_gc_interval"] = gc_interval
        # Scalar ITE allows collection between steps in the Tic-Tac-Toe builder.
        ite_mode = "scalar" if case.benchmark == "tic-tac-toe" else "native"
        environment["NDD_BENCH_PARALLEL_ITE"] = ite_mode
        invocation["ndd_parallel_ite"] = ite_mode
    if case.benchmark == "game-of-life" and getattr(args, "life_projection", "native") == "memoized":
        invocation["workload_variant"] = "memoized projection"
    metadata.write_text(json.dumps(invocation, indent=2) + "\n")
    killed_before = oom_kills()
    start = time.monotonic()
    timed_out = False
    usage.unlink(missing_ok=True)
    with stdout.open("wb") as out, stderr.open("wb") as err:
        proc = subprocess.Popen(["/usr/bin/time", "-f", "%M", "-o", usage, *cmd], cwd=ROOT,
                                env=environment, stdout=out, stderr=err, start_new_session=True)
        try:
            proc.wait(timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()
            # Ensure remaining processes are reaped even if the timer exited first.
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
    row["wall_sec"] = time.monotonic() - start
    scratch.cleanup()
    if usage.exists():
        rss = usage.read_text().strip().splitlines()
        if rss and rss[-1].isdecimal():
            row["max_rss_kb"] = int(rss[-1])
    out, err = stdout.read_text(errors="replace"), stderr.read_text(errors="replace")
    if timed_out:
        return dict(row, status="timeout" if timeout == args.timeout else "budget_timeout",
                    detail=f"Stopped after {timeout:.1f}s")
    if original_queens:
        match = re.search(r"^NQUEENS_METRICS (.+)$", out, re.M)
        if proc.returncode == 0 and match:
            fields = dict(item.split("=", 1) for item in match[1].split())
            row.update({key: fields[key] for key in ("nodes_created", "nodes_alive",
                       "ndd_nodes_created", "ndd_nodes_alive", "bdd_nodes_created", "bdd_nodes_alive")
                        if key in fields})
            manager = re.search(r"^NDD_BDD_NODES_ALIVE (\d+)$", err, re.M)
            if manager:
                row["bdd_nodes_alive"] = int(manager[1])
            for phase in ("init_sec", "count_sec"):
                if phase in fields:
                    row[phase] = float(fields[phase])
            row.update(time_sec=fields["seconds"] if original_ndd else row["wall_sec"], result=fields["solutions"],
                       result_precision="exact")
            return dict(row, status="ok") if fields["solutions"] == case.expected else dict(
                row, status="wrong_result", detail=f"Expected {case.expected}")
    payload = document(out)
    try:
        if payload:
            row.update(normalized(payload, case.benchmark, err))
            if case.benchmark == "nqueens":
                row["time_sec"] += row["init_sec"]
            if (case.expected is None and row.get("result_precision") == "exact"
                    and case.benchmark in {"apply", "relprod", "mcnet"}
                    and payload["bdd package"]["variables"] >= 53):
                row["result_precision"] = "potentially_inexact"
    except (KeyError, TypeError, AttributeError) as exc:
        return dict(row, status="error", detail=f"Invalid benchmark payload ({exc})")
    if payload and case.expected is not None and row.get("result") != case.expected:
        return dict(row, status="wrong_result", detail=f"Expected {case.expected}")
    expected_negative = case.benchmark == "picotrav" and case.expected == "false" and row.get("result") == "false"
    if (proc.returncode != 0 and not expected_negative) or payload is None:
        oom = re.search(
            r"out of memory|outofmemoryerror|bad_alloc|cannot allocate memory|native memory budget|node limit|"
            r"\bunique table full\b",
            out + err,
            re.I,
        )
        return dict(row, status="oom" if oom or oom_kills() > killed_before else "error",
                    detail=f"Exit {proc.returncode}")
    return dict(row, status="ok")


def timeout_family(case):
    """Return a size for comparable cases in a generated family."""
    if case.scale is not None and case.inputs:
        return case.series, (case.scale,)
    if case.benchmark in {"nqueens", "tic-tac-toe"}:
        return ("size", (case.scale if case.scale is not None else int(case.id),))
    if case.benchmark not in {"game-of-life", "hamiltonian-cycle", "knights-tour"}:
        return None
    match = re.fullmatch(r"(\d+)x(\d+)(?:-(.*))?", case.id)
    if match is None:
        return None
    rows, cols = map(int, match.groups()[:2])
    variant = match.group(3) or ""
    if case.benchmark == "hamiltonian-cycle":
        variant += "-odd" if rows * cols % 2 else "-even"
    return variant, (rows, cols)


def skip_reason(case, earlier):
    group = timeout_family(case)
    for prior, status in earlier:
        if prior.id == case.id:
            return f"Previous repeat of {case.id} reached {status}"
        if group is None or status not in {"timeout", "budget_timeout", "oom"}:
            continue
        prev_group = timeout_family(prior)
        if prev_group and group[0] == prev_group[0] and all(a >= b for a, b in zip(group[1], prev_group[1])):
            return f"Comparable smaller instance {prior.id} reached {status}"
    return None


def configure_tictactoe(case, layout, field_width, order_width=None):
    if case.benchmark != "tic-tac-toe":
        return case
    width = field_width or (case.field_width if layout == "original" else 8)
    options = ("-l", layout, "-g", str(order_width or width)) if layout != "original" else ()
    return replace(case, field_width=width, args=case.args + options)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--benchmark", nargs="+", choices=WORKLOADS)
    p.add_argument("--targets", nargs="+", choices=MAIN_TARGETS, default=MAIN_TARGETS)
    p.add_argument("--profile", choices=("smoke", "scale", "paper"), default="smoke")
    p.add_argument("--instance", nargs="+", help="Select exact instance IDs")
    p.add_argument("--scale-config", type=Path, help="JSON file giving the scale family sizes per workload")
    p.add_argument("--ttt-layout", choices=("original", "localized", "octants"), default="original")
    p.add_argument("--ttt-field-width", type=int, choices=range(1, 65), metavar="1–64")
    p.add_argument("--ttt-order-width", type=int, choices=range(1, 65), metavar="1–64",
                   help="Width used to sort Tic-Tac-Toe lines, independently of the adapter")
    p.add_argument("--cnf-field-width", type=int, choices=range(1, 65), metavar="1–64",
                   help="Override the number of adjacent variables in each NDD field for CNF")
    p.add_argument("--knights-field-steps", type=int, choices=(1, 2), default=1,
                   help="Number of consecutive knight positions encoded in each NDD field")
    p.add_argument("--life-projection", choices=("native", "memoized"), default="native",
                   help="Use memoized single-field quantification in NDD-Origin for Game of Life")
    p.add_argument("--picotrav-carry-first", action="store_true", help="Place the carry input first in scale BLIF files")
    p.add_argument("--workers", type=int, default=1, help="Worker count for parallel backends")
    p.add_argument("--sylvan-workers", type=int, help="Override Sylvan and JSylvan workers (scale default: 6)")
    p.add_argument("--ndd-parallel-workers", type=int, help="Override NDD-Parallel workers (scale default: 6)")
    p.add_argument("--ndd-parallel-gc-interval", type=int,
                   help="Override the NDD-Parallel collection interval; 0 uses memory pressure only")
    p.add_argument("--timeout", type=int)
    p.add_argument("--repeats", type=int)
    p.add_argument("--memory-mib", type=int)
    p.add_argument("--jobs", type=int, default=3)
    p.add_argument("--data-dir", type=Path, default=DATA)
    p.add_argument("--output", type=Path)
    p.add_argument("--no-build", action="store_true")
    p.add_argument("--budget-sec", type=float, help="Time budget for all timed cases in this run")
    p.add_argument("--case-budget-sec", type=float, help="Additional time budget per timed case")
    p.add_argument("--skip-after-timeout", action="store_true",
                   help="Skip repeats and larger comparable cases for a backend after resource limits")
    args = p.parse_args()
    smoke = args.profile == "smoke"
    if args.benchmark is None:
        args.benchmark = [name for name in WORKLOADS if args.profile != "paper" or name != "nqueens"]
    if args.profile == "paper" and "nqueens" in args.benchmark:
        p.error("Run paper N-Queens from benchmarks/nqueens, or import its baseline with run_campaign.py")
    args.timeout = args.timeout if args.timeout is not None else (60 if smoke else 500)
    args.repeats = args.repeats if args.repeats is not None else (5 if args.profile == "paper" else 1)
    if args.sylvan_workers is None:
        args.sylvan_workers = SCALE_SYLVAN_WORKERS if args.profile == "scale" else args.workers
    if args.ndd_parallel_workers is None:
        args.ndd_parallel_workers = SCALE_SYLVAN_WORKERS if args.profile == "scale" else args.workers
    if not 1 <= args.ndd_parallel_workers <= 256 or (args.ndd_parallel_gc_interval is not None
                                                      and args.ndd_parallel_gc_interval < 0):
        p.error("NDD-Parallel takes 1–256 workers and a nonnegative GC interval")
    if min(args.timeout, args.repeats, args.workers, args.sylvan_workers, args.ndd_parallel_workers, args.jobs) <= 0 or (
            args.memory_mib is not None and args.memory_mib <= 0):
        p.error("Resource settings must be positive")
    if any(v is not None and v <= 0 for v in (args.budget_sec, args.case_budget_sec)):
        p.error("Time budgets must be positive")
    results_root = Path(os.environ.get("NDD_BENCH_RESULTS_ROOT", ROOT / "results"))
    variant = (args.ttt_layout != "original" or args.ttt_field_width is not None or
               args.ttt_order_width is not None)
    if variant and "tic-tac-toe" not in args.benchmark:
        p.error("Tic-Tac-Toe options require that workload")
    if args.ttt_order_width is not None and args.ttt_layout == "original":
        p.error("--ttt-order-width requires a layout that sorts lines")
    if args.cnf_field_width is not None and "cnf" not in args.benchmark:
        p.error("The CNF field width option requires that workload")
    if args.knights_field_steps != 1 and "knights-tour" not in args.benchmark:
        p.error("The knights field steps option requires that workload")
    if args.life_projection == "memoized" and "game-of-life" not in args.benchmark:
        p.error("The memoized projection option requires Game of Life")
    if args.picotrav_carry_first and (args.profile != "scale" or "picotrav" not in args.benchmark):
        p.error("Carry-first inputs require the scale Picotrav workload")
    default_output = args.profile
    if variant:
        default_output += f"-ttt-{args.ttt_layout}-{args.ttt_field_width or 'default'}"
        if args.ttt_order_width is not None:
            default_output += f"-order{args.ttt_order_width}"
    if args.cnf_field_width is not None:
        default_output += f"-cnf-field{args.cnf_field_width}"
    if args.knights_field_steps != 1:
        default_output += f"-knights-field-steps{args.knights_field_steps}"
    if args.life_projection == "memoized":
        default_output += "-life-memoized"
    if args.picotrav_carry_first:
        default_output += "-picotrav-carry-first"
    output = (args.output or (results_root / default_output)).resolve()
    output.mkdir(parents=True, exist_ok=True)

    scale_config = {}
    if args.scale_config:
        if args.profile != "scale":
            p.error("--scale-config requires the scale profile")
        scale_config = json.loads(args.scale_config.read_text())
        from suite.scale import scale_cases

    plan = [case for workload in args.benchmark
            for case in (scale_cases(workload, args.data_dir.resolve(), scale_config[workload])
                         if workload in scale_config else cases(workload, args.profile, args.data_dir.resolve()))
            if not args.instance or case.id in args.instance]
    if variant:
        plan = [configure_tictactoe(case, args.ttt_layout, args.ttt_field_width, args.ttt_order_width)
                for case in plan]
    if args.cnf_field_width is not None:
        plan = [replace(case, field_width=args.cnf_field_width) if case.benchmark == "cnf" else case
                for case in plan]
    if args.knights_field_steps != 1:
        plan = [replace(case, field_width=case.field_width * args.knights_field_steps)
                if case.benchmark == "knights-tour" else case for case in plan]
    if args.picotrav_carry_first:
        from suite.scale import carry_first_adder
        plan = [carry_first_adder(case, args.data_dir.resolve()) if case.benchmark == "picotrav" else case
                for case in plan]
    if not plan:
        p.error("No matching instances")
    if args.profile == "paper" and not args.instance:
        needed = {"cnf", "picotrav", "qbf", "apply", "relprod", "mcnet"}
        for name in needed.intersection(args.benchmark):
            if not any(case.benchmark == name and case.inputs and
                       case.inputs[0].is_relative_to(args.data_dir.resolve()) for case in plan):
                print(f"Missing paper dataset for {name}; using local fixtures.", file=sys.stderr)
    limit = cgroup_limit()
    if not smoke and (limit is None or limit > 16384):
        print("No 16 GiB cgroup limit detected. Use scripts/container for paper runs.", file=sys.stderr)

    environments, failures, binaries = {}, {}, {}
    origin_memoized = None
    BUILD.mkdir(exist_ok=True)
    with (BUILD / "build.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        for target in dict.fromkeys(args.targets):
            try:
                if target in JAVA_TARGETS:
                    environments[target] = build_java(target, jobs=args.jobs)
                if target == "NDD-Origin" and args.life_projection == "memoized":
                    origin_memoized = build_java(target, memoized_origin=True)
                binaries[target] = build_native({c.benchmark for c in plan}, [target], args.jobs,
                                                configure=not args.no_build)
            except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
                print(f"[build] {target}: {exc}", file=sys.stderr)
                failures[target] = str(exc)

    revisions = {}
    for repo in (".", *(str(path.relative_to(ROOT)) for path in sorted(LIBRARIES.iterdir())
                                  if (path / ".git").exists())):
        sha = subprocess.run(["git", "-C", ROOT / repo, "rev-parse", "HEAD"], capture_output=True, text=True)
        revisions[repo] = sha.stdout.strip()
    cpuinfo = Path("/proc/cpuinfo").read_text()
    cpu = re.search(r"^model name\s*:\s*(.*)$", cpuinfo, re.M)
    metadata = {"args": vars(args), "kernel": os.uname().release, "revisions": revisions,
                "cpu": cpu.group(1) if cpu else None, "cpu_affinity": sorted(os.sched_getaffinity(0)),
                "process_group_limit_mib": limit}
    if "NDD-Parallel" in args.targets and args.profile == "scale" and args.ndd_parallel_gc_interval is None:
        metadata["ndd_parallel_gc_intervals"] = SCALE_PARALLEL_GC_INTERVALS
    versions = {}
    for tool, flag in (("cmake", "--version"), ("c++", "--version"), ("javac", "-version"),
                       ("rustc", "--version"), ("dotnet", "--version")):
        path = shutil.which(tool)
        if path is None and tool == "dotnet" and (BUILD / "dotnet/dotnet").exists():
            path = str(BUILD / "dotnet/dotnet")
        if path is not None:
            version = subprocess.run([path, flag], capture_output=True, text=True)
            versions[tool] = (version.stdout or version.stderr).splitlines()[:1]
    metadata["toolchain"] = versions
    if scale_config:
        metadata["scale_config"] = scale_config
    provenance = args.data_dir.resolve() / "provenance.json"
    if provenance.exists():
        metadata["data"] = json.loads(provenance.read_text())
    (output / "run.json").write_text(json.dumps(metadata, default=str, indent=2) + "\n")
    deadline = time.monotonic() + args.budget_sec if args.budget_sec is not None else float("inf")
    with (output / "metrics.csv").open("w", newline="") as file:
        writer = csv.DictWriter(file, COLUMNS)
        writer.writeheader()
        invalid = False
        reference = {}
        cutoffs = {}
        for case in plan:
            for target in dict.fromkeys(args.targets):
                for repetition in range(1, args.repeats + 1):
                    earlier = cutoffs.setdefault((case.benchmark, target), [])
                    skip = skip_reason(case, earlier) if args.skip_after_timeout else None
                    remaining = deadline - time.monotonic()
                    if remaining < 1:
                        row = dict(benchmark=case.benchmark, instance=case.id, implementation=target,
                                   repeat=repetition, status="skipped", detail="Task time budget exhausted")
                    elif skip:
                        row = dict(benchmark=case.benchmark, instance=case.id, implementation=target,
                                   repeat=repetition, status="skipped", detail=skip)
                    elif target in failures:
                        row = dict(benchmark=case.benchmark, instance=case.id, implementation=target,
                                   repeat=repetition, status="error", detail=failures[target])
                    else:
                        executable = binaries[target] / binary_name(case.benchmark, target)
                        timeout = min(args.timeout, remaining, args.case_budget_sec or args.timeout)
                        environment = environments.get(target, {})
                        if case.benchmark == "game-of-life" and target == "NDD-Origin" and origin_memoized is not None:
                            environment = origin_memoized
                        row = run_case(case, target, repetition, executable, environment, args, output, timeout)
                    if args.skip_after_timeout and row["status"] in {"timeout", "budget_timeout", "oom"}:
                        earlier.append((case, row["status"]))
                    if row["status"] == "ok" and row.get("result_precision") == "exact":
                        key = case.benchmark, case.id
                        previous = reference.setdefault(key, row["result"])
                        if previous != row["result"]:
                            row.update(status="wrong_result", detail=f"Cross-backend disagreement: {previous}")
                    row.update(scale=case.scale, series=case.series)
                    writer.writerow(row)
                    file.flush()
                    print(f"{row['status']:12} {case.benchmark:18} {case.id:30} {target:14} "
                          f"{row.get('result') or ''} {row.get('detail') or ''}", flush=True)
                    invalid |= row["status"] in {"error", "wrong_result"}
    return int(invalid)


if __name__ == "__main__":
    raise SystemExit(main())
