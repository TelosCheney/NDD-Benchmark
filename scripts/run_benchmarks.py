#!/usr/bin/env python3
"""Build, run, verify and record the benchmark matrix."""
import argparse
import csv
import fcntl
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
from suite.build import (ROOT, BUILD, WORKLOADS, NATIVE_TARGETS, JAVA_TARGETS,
                         binary_name, build_java, build_native)
from suite.instances import cases, for_target

MAIN_TARGETS = [*JAVA_TARGETS, *(t for t in NATIVE_TARGETS if not t.endswith("-ZDD"))]
ALL_TARGETS = [*MAIN_TARGETS, *(t for t in NATIVE_TARGETS if t.endswith("-ZDD"))]
COLUMNS = (
    "benchmark", "instance", "implementation", "repeat", "workers", "status", "detail",
    "time_sec", "wall_sec", "init_sec", "rebuild_sec", "count_sec", "quantify_sec", "max_rss_kb", "manager_memory_mib",
    "process_group_limit_mib", "input_sha256", "field_width", "result", "result_precision",
    "result_nodes", "nodes_created", "nodes_alive", "ndd_nodes_created", "ndd_nodes_alive",
    "bdd_nodes_created", "bdd_nodes_alive", "block_input_operations", "block_output_operations",
    "stdout", "stderr",
)


def document(text):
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
    out = dict(time_sec=b["total time (ms)"] / 1000,
               init_sec=data["bdd package"]["init time (ms)"] / 1000)
    count = b.get("satcount", {})
    result = count.get("result")
    if "time (ms)" in count:
        out["count_sec"] = count["time (ms)"] / 1000
    quantify = b.get("prenex time (ms)", b.get("reachable", {}).get("time[exists] (ms)"))
    if quantify is not None:
        out["quantify_sec"] = quantify / 1000
    out["result_nodes"] = b.get("final size (nodes)", op.get("final size (nodes)", op.get("size (nodes)")))
    if name in {"apply", "relprod"}:
        result = op.get("satcount")
        if "time (ms)" in op:
            out["time_sec"] = op["time (ms)"] / 1000
            out["rebuild_sec"] = max(0, b["total time (ms)"] / 1000 - out["time_sec"])
    if name == "picotrav":
        result = b.get("equal", {}).get("result")
    elif name == "qbf":
        result = b.get("satisfiable")
    elif name == "mcnet":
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


def run_case(case, target, repeat, executable, env, args, output):
    prefix = hashlib.sha256(case.id.encode()).hexdigest()[:12]
    location = output / "logs" / case.benchmark / target
    location.mkdir(parents=True, exist_ok=True)
    stdout, stderr, usage, metadata = [location / f"{prefix}-{repeat}.{extension}" for extension in
                                       ("out", "err", "rss", "json")]
    workers = args.workers if target in {"JSylvan", "Sylvan"} or target.startswith("OxiDD-") else 1
    missing = [str(path) for path in case.inputs if not path.is_file()]
    if missing:
        return dict(benchmark=case.benchmark, instance=case.id, implementation=target,
                    repeat=repeat, status="error", detail=f"Missing input: {', '.join(missing)}")
    digest = []
    for path in case.inputs:
        with path.open("rb") as stream:
            digest.append(hashlib.file_digest(stream, "sha256").hexdigest())
    row = dict(benchmark=case.benchmark, instance=case.id, implementation=target, repeat=repeat,
               workers=workers, manager_memory_mib=args.memory_mib, process_group_limit_mib=cgroup_limit(),
               input_sha256=json.dumps(digest) if digest else None,
               field_width=case.field_width if target in {"NDD", "NDD-Origin"} else None,
               stdout=str(stdout.relative_to(output)), stderr=str(stderr.relative_to(output)))
    if executable is None:
        return dict(row, status="unsupported", detail="Representation does not support this workload")
    if not executable.is_file():
        return dict(row, status="error", detail=f"Missing executable {executable.name}")
    cmd = [str(executable), "-M", str(args.memory_mib), "-P", str(workers)]
    scratch_root = BUILD / "scratch"
    scratch_root.mkdir(parents=True, exist_ok=True)
    scratch = tempfile.TemporaryDirectory(prefix="run-", dir=scratch_root)
    cmd += ["-T", scratch.name, *case.args]
    environment = {**os.environ, **env, "LC_ALL": "C", "NDD_BENCH_WORKERS": str(workers),
                   "NDD_BENCH_FIELD_WIDTH": str(case.field_width)}
    metadata.write_text(json.dumps({"command": cmd, "inputs": digest, "instance": case.id}, indent=2) + "\n")
    killed_before = oom_kills()
    start = time.monotonic()
    timed_out = False
    usage.unlink(missing_ok=True)
    with stdout.open("wb") as out, stderr.open("wb") as err:
        proc = subprocess.Popen(["/usr/bin/time", "-f", "%M", "-o", usage, *cmd], cwd=ROOT,
                                env=environment, stdout=out, stderr=err, start_new_session=True)
        try:
            proc.wait(args.timeout)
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
        return dict(row, status="timeout")
    payload = document(out)
    try:
        if payload:
            row.update(normalized(payload, case.benchmark, err))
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
        oom = re.search(r"out of memory|outofmemoryerror|bad_alloc|cannot allocate memory|node limit", out + err, re.I)
        return dict(row, status="oom" if oom or oom_kills() > killed_before else "error",
                    detail=f"Exit {proc.returncode}")
    return dict(row, status="ok")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--benchmark", nargs="+", choices=WORKLOADS, default=list(WORKLOADS))
    p.add_argument("--targets", nargs="+", choices=ALL_TARGETS, default=MAIN_TARGETS)
    p.add_argument("--profile", choices=("smoke", "paper"), default="smoke")
    p.add_argument("--instance", nargs="+", help="Select exact instance IDs")
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--timeout", type=int)
    p.add_argument("--repeats", type=int)
    p.add_argument("--memory-mib", type=int)
    p.add_argument("--jobs", type=int, default=3)
    p.add_argument("--data-dir", type=Path, default=ROOT / ".data")
    p.add_argument("--output", type=Path)
    p.add_argument("--no-build", action="store_true")
    args = p.parse_args()
    smoke = args.profile == "smoke"
    args.timeout = args.timeout if args.timeout is not None else (60 if smoke else 500)
    args.repeats = args.repeats if args.repeats is not None else (1 if smoke else 5)
    args.memory_mib = args.memory_mib if args.memory_mib is not None else (256 if smoke else 12288)
    if min(args.timeout, args.repeats, args.memory_mib, args.workers, args.jobs) <= 0:
        p.error("Resource settings must be positive")
    results_root = Path(os.environ.get("NDD_BENCH_RESULTS_ROOT", ROOT / "results"))
    output = (args.output or (results_root / args.profile)).resolve()
    output.mkdir(parents=True, exist_ok=True)

    plan = [case for workload in args.benchmark for case in cases(workload, args.profile, args.data_dir.resolve())
            if not args.instance or case.id in args.instance]
    if not plan:
        p.error("No matching instances")
    if not smoke and not args.instance:
        needed = {"cnf", "picotrav", "qbf", "apply", "relprod", "mcnet"}
        for name in needed.intersection(args.benchmark):
            if not any(case.benchmark == name and case.inputs and
                       case.inputs[0].is_relative_to(args.data_dir.resolve()) for case in plan):
                print(f"Missing paper dataset for {name}; using local fixtures.", file=sys.stderr)
    limit = cgroup_limit()
    if not smoke and (limit is None or limit > 16384):
        print("No 16 GiB cgroup limit detected. Use scripts/container for paper runs.", file=sys.stderr)

    environments, failures, binaries = {}, {}, {}
    BUILD.mkdir(exist_ok=True)
    with (BUILD / "build.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        for target in dict.fromkeys(args.targets):
            try:
                if target in JAVA_TARGETS:
                    environments[target] = build_java(target)
                binaries[target] = build_native({c.benchmark for c in plan}, [target], args.jobs,
                                                configure=not args.no_build)
            except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
                print(f"[build] {target}: {exc}", file=sys.stderr)
                failures[target] = str(exc)

    revisions = {}
    for repo in (".", "nqueensBenchmarkDDs", "bdd-benchmark"):
        sha = subprocess.run(["git", "-C", ROOT / repo, "rev-parse", "HEAD"], capture_output=True, text=True)
        revisions[repo] = sha.stdout.strip()
    cpuinfo = Path("/proc/cpuinfo").read_text()
    cpu = re.search(r"^model name\s*:\s*(.*)$", cpuinfo, re.M)
    metadata = {"args": vars(args), "kernel": os.uname().release, "revisions": revisions,
                "cpu": cpu.group(1) if cpu else None, "cpu_affinity": sorted(os.sched_getaffinity(0)),
                "process_group_limit_mib": limit}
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
    provenance = args.data_dir.resolve() / "provenance.json"
    if provenance.exists():
        metadata["data"] = json.loads(provenance.read_text())
    (output / "run.json").write_text(json.dumps(metadata, default=str, indent=2) + "\n")
    with (output / "metrics.csv").open("w", newline="") as file:
        writer = csv.DictWriter(file, COLUMNS)
        writer.writeheader()
        invalid = False
        reference = {}
        for base in plan:
            for target in dict.fromkeys(args.targets):
                case = for_target(base, target, args.profile)
                if case is None:
                    continue
                for repetition in range(1, args.repeats + 1):
                    if target in failures:
                        row = dict(benchmark=case.benchmark, instance=case.id, implementation=target,
                                   repeat=repetition, status="error", detail=failures[target])
                    else:
                        name = binary_name(case.benchmark, target)
                        executable = binaries[target] / name if name else None
                        row = run_case(case, target, repetition, executable, environments.get(target, {}),
                                       args, output)
                    if row["status"] == "ok" and row.get("result_precision") == "exact":
                        key = case.benchmark, case.id
                        previous = reference.setdefault(key, row["result"])
                        if previous != row["result"]:
                            row.update(status="wrong_result", detail=f"Cross-backend disagreement: {previous}")
                    writer.writerow(row)
                    file.flush()
                    print(f"{row['status']:12} {case.benchmark:18} {case.id:30} {target:14} "
                          f"{row.get('result') or ''} {row.get('detail') or ''}", flush=True)
                    invalid |= row["status"] in {"error", "wrong_result"}
    return int(invalid)


if __name__ == "__main__":
    raise SystemExit(main())
