#!/usr/bin/env python3
"""Replay a fixed-order BDD manifest and check its observable roots with CUDD."""
import argparse
import csv
import hashlib
import json
import os
import platform
import random
import statistics
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

BENCHMARK = Path(__file__).resolve().parents[1]
TERMINAL = 65535
NODE = struct.Struct("<HII")
CPU = ("cudd", "sylvan", "oxidd")
NDD_CPU = ("pndd-bdd", "pndd-bitset")
RESIDENT = ("gpu1", "gpu4", "gpu8")
ROBDD = ("robdd-plain", "robdd-complemented")
GPU = RESIDENT + ROBDD
BINARY = {"and", "or", "xor", "diff", "and_abstract", "equivalent"}
UNARY = {"not", "exists", "rename", "retain", "release", "observe"}
PRODUCERS = {"import", "constant", "literal"} | (BINARY - {"equivalent"}) | (UNARY - {"release", "observe"})


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def dump(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def quote_path(path):
    if any(ord(c) < 32 for c in str(path)):
        raise ValueError("trace paths cannot contain control characters")
    return json.dumps(str(path), ensure_ascii=False)


def write_trace(path, order, operations):
    with path.open("w", encoding="utf-8") as stream:
        print("WARPDD_TRACE_V1", len(order), *order, file=stream)
        for operation in operations:
            print(*operation, file=stream)


def separate_abstraction(operations):
    used = {spec["out"] for spec in operations if "out" in spec}
    lowered = []
    for index, spec in enumerate(operations):
        if spec["op"] != "and_abstract":
            lowered.append(spec)
            continue
        temporary = f"__and_abstract_{index}"
        while temporary in used:
            temporary += "_"
        used.add(temporary)
        lowered.extend(({"op": "and", "args": spec["args"], "out": temporary},
                        {**spec, "op": "exists", "args": [temporary]},
                        {"op": "release", "args": [temporary]}))
    return lowered


def repeat_resident_apply(operations, repeats):
    """Import once, rerun the same Apply chain, then export its last roots."""
    first = next((i for i, step in enumerate(operations) if step["op"] != "import"), len(operations))
    last = next((i for i in range(first, len(operations)) if operations[i]["op"] == "observe"), len(operations))
    imports, applies, observations = operations[:first], operations[first:last], operations[last:]
    inputs = {step["out"] for step in imports}
    if (not imports or not applies or not observations or
            any(step["op"] not in {"and", "or", "xor", "diff"} for step in applies) or
            any(step["op"] != "observe" for step in observations)):
        raise ValueError("resident cache-hit samples require imports, Apply operations and final observations")
    replay = list(imports)
    sample_ranges = []
    for sample in range(3 + repeats):
        root_map = {step["out"]: f"__resident_{sample}_{index}" for index, step in enumerate(applies)}
        if inputs.intersection(root_map.values()):
            raise ValueError("resident sample root names collide with imported roots")
        start = len(replay)
        replay.extend({**step, "out": root_map[step["out"]],
                       "args": [root_map.get(ref, ref) for ref in step["args"]]} for step in applies)
        sample_ranges.append(range(start, len(replay)))
        if sample + 1 == 3 + repeats:
            replay.extend({**step, "args": [root_map.get(step["args"][0], step["args"][0])]}
                          for step in observations)
        else:
            replay.extend({"op": "release", "args": [root]} for root in root_map.values())
    return replay, sample_ranges


def load_manifest(path, separate=False, resident_repeats=0):
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if manifest["schema_version"] != 1:
        raise ValueError("unsupported manifest version")
    if not isinstance(manifest["seed"], int) or not manifest["instance"] or not manifest["family"]:
        raise ValueError("instance, family and integer seed are required")
    order = manifest["variable_order"]
    if (manifest["logical_variables"] != len(order) or any(type(v) is not int or not 0 <= v < TERMINAL for v in order)
            or len(set(order)) != len(order)):
        raise ValueError("invalid variable order or logical domain")
    levels = {v: level for level, v in enumerate(order)}
    pairs = manifest.get("state_pairs", [])
    paired = [v for pair in pairs for v in pair]
    if any(len(pair) != 2 for pair in pairs) or len(set(paired)) != len(paired) or not set(paired) <= levels.keys():
        raise ValueError("state pairs must be disjoint pairs of declared variables")
    inputs = {}
    for name, entry in manifest["inputs"].items():
        file = (path.parent / entry["path"]).resolve()
        if sha256(file) != entry["sha256"]:
            raise ValueError(f"input SHA-256 mismatch: {name}")
        inputs[name] = file
    roots = {}
    operations = []
    checks = []
    specifications = manifest["operations"]
    if separate:
        specifications = separate_abstraction(specifications)
    sample_ranges = []
    if resident_repeats:
        specifications, sample_ranges = repeat_resident_apply(specifications, resident_repeats)
    for index, spec in enumerate(specifications):
        op = spec["op"]
        args = [op]
        if op in BINARY | UNARY:
            refs = spec["args"]
            if len(refs) != (2 if op in BINARY else 1):
                raise ValueError(f"wrong number of root operands at operation {index}")
            args.extend(roots[ref] for ref in refs)
        if op in PRODUCERS:
            name = spec["out"]
            if name in roots:
                raise ValueError(f"output overwrites live root: {name}")
            roots[name] = index
        if op == "import":
            args.append(quote_path(inputs[spec["input"]]))
        elif op == "constant":
            if type(spec["value"]) is not bool:
                raise ValueError("constant value must be Boolean")
            args.append(int(spec["value"]))
        elif op == "literal":
            if type(spec.get("positive", True)) is not bool:
                raise ValueError("literal polarity must be Boolean")
            args.extend((levels[spec["variable"]], int(spec.get("positive", True))))
        elif op in {"exists", "and_abstract"}:
            if len(set(spec["variables"])) != len(spec["variables"]):
                raise ValueError("duplicate quantified variable")
            args.extend(sorted(levels[v] for v in spec["variables"]))
        elif op == "rename":
            mapping = spec["mapping"]
            if any(len(pair) != 2 for pair in mapping) or len({p[0] for p in mapping}) != len(mapping):
                raise ValueError("invalid rename mapping")
            args.extend(levels[v] for pair in mapping for v in pair)
        elif op == "release":
            del roots[spec["args"][0]]
        elif op == "equivalent":
            if type(spec["expected"]) is not bool:
                raise ValueError("equivalence expectation must be Boolean")
            checks.append((index, spec))
        elif op == "observe":
            if "count_variables" in spec:
                keep = spec["count_variables"]
                if len(set(keep)) != len(keep) or not set(keep) <= levels.keys():
                    raise ValueError("invalid count domain")
            if "models" in spec and (len(order) > 8 or len(set(spec["models"])) != len(spec["models"])
                                      or any(type(v) is not int or not 0 <= v < 1 << len(order) for v in spec["models"])):
                raise ValueError("invalid enumerated truth fixture")
            checks.append((index, spec))
        elif op not in PRODUCERS:
            raise ValueError(f"unknown operation: {op}")
        operations.append(args)
    for index, spec in checks:
        if "matches_input" in spec and spec["matches_input"] not in inputs:
            raise ValueError(f"unknown comparison input at operation {index}")
    if not checks:
        raise ValueError("trace must have at least one observable result")
    return manifest, inputs, operations, checks, sample_ranges


def read_graph(path, order):
    levels = {v: level for level, v in enumerate(order)}
    raw = path.read_bytes()
    if len(raw) % NODE.size:
        raise ValueError(f"truncated BDD node in {path}")
    data = list(NODE.iter_unpack(raw))
    if not data or data[:2] != [(TERMINAL, i, i) for i in range(min(2, len(data)))]:
        raise ValueError(f"invalid terminals in {path}")
    nodes = [(len(order), 0, 0), (len(order), 1, 1)]
    for i, (variable, low, high) in enumerate(data[2:], 2):
        level = levels[variable]
        if low >= i or high >= i or min(nodes[low][0], nodes[high][0]) <= level:
            raise ValueError(f"invalid edge in {path}, node {i}")
        nodes.append((level, low, high))
    return nodes, len(data) - 1


def count_models(nodes, root, order, count_variables):
    keep = set(count_variables)
    ranks = [0]
    for var in order:
        ranks.append(ranks[-1] + (var in keep))
    counts = [0, 1]
    for level, low, high in nodes[2:]:
        if order[level] not in keep:
            raise ValueError("result depends on a variable outside the count domain")
        counts.append(sum(counts[child] << (ranks[nodes[child][0]] - ranks[level + 1]) for child in (low, high)))
    return counts[root] << ranks[nodes[root][0]]


def evaluate(nodes, root, assignment):
    while root > 1:
        level, low, high = nodes[root]
        root = high if assignment >> level & 1 else low
    return root == 1


def witness(nodes, root, order):
    """Find a satisfying assignment of the XOR BDD, including unreduced inputs."""
    possible = [False, True]
    for _, low, high in nodes[2:]:
        possible.append(possible[low] or possible[high])
    if not possible[root]:
        return None
    result = dict.fromkeys(order, 0)
    while root > 1:
        level, low, high = nodes[root]
        if possible[low]:
            root = low
        else:
            result[order[level]] = 1
            root = high
    return result


def capture(command, cwd=BENCHMARK):
    try:
        return subprocess.run(command, cwd=cwd, capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def git_state(path):
    return {name: capture(["git", *args], path) for name, args in {
        "head": ["rev-parse", "HEAD"], "status": ["status", "--short", "--branch"],
        "submodules": ["submodule", "status"], "diff": ["diff", "HEAD", "--binary"],
    }.items()}


def gpu_state():
    fields = "name,driver_version,memory.free,memory.total,temperature.gpu,clocks.current.sm,utilization.gpu"
    return capture(["nvidia-smi", f"--query-gpu={fields}", "--format=csv"])


def fingerprint(args, binaries):
    limits = {}
    for name in ("memory.max", "cpu.max", "cpuset.cpus.effective"):
        path = Path("/sys/fs/cgroup") / name
        if path.exists():
            limits[name] = path.read_text().strip()
    device_config = args.gpu_build / "build-versions.txt"
    source_paths = [
        BENCHMARK / "scripts/run_bdd_trace.py",
        BENCHMARK / "suite/native/bdd_trace.cpp",
        BENCHMARK / "suite/native/common/bdd_trace.h",
        BENCHMARK / "suite/native/CMakeLists.txt",
        *(args.warpdd / "ndd-gpu/resident/multiblock" / name for name in
          ("bench.cpp", "build.sh", "layout.h", "mixed.h", "schedule.cuh", "trace.h", "pndd_trace.h")),
        *sorted((args.warpdd / "ndd-gpu/robdd").glob("*")),
    ]
    compiler_commands = {}
    for backend in CPU:
        if cpu_binary(args, backend) not in binaries:
            continue
        path = cpu_binary(args, backend).parents[1] / "compile_commands.json"
        if path.is_file():
            compiler_commands[backend] = [entry["command"] for entry in json.loads(path.read_text())
                                          if Path(entry["file"]).name == "bdd_trace.cpp"]
    return {
        "benchmark": git_state(BENCHMARK), "warpdd": git_state(args.warpdd), "uname": platform.uname()._asdict(),
        "lscpu": capture(["lscpu"]), "topology": capture(["lscpu", "-e=CPU,CORE,MAXMHZ,ONLINE"]),
        "affinity": sorted(os.sched_getaffinity(0)), "limits": limits, "gpu": gpu_state(),
        "cxx": capture(["c++", "--version"]), "python": sys.version,
        "gpu_build": device_config.read_text() if device_config.exists() else None,
        "binaries": {str(p): sha256(p) for p in binaries if p.is_file()},
        "source_hashes": {str(p): sha256(p) for p in source_paths if p.is_file()},
        "cpu_compile_commands": compiler_commands,
    }


def invoke(command, folder, timeout, extra_env=None):
    start = time.perf_counter_ns()
    status = "ok"
    code = None
    stdout, stderr = b"", b""
    try:
        process = subprocess.run(command, cwd=BENCHMARK, env=extra_env, capture_output=True, timeout=timeout)
        code, stdout, stderr = process.returncode, process.stdout, process.stderr
        if code:
            status = "process_error"
            if b"unsupported" in stderr:
                status = "unsupported"
            elif b"cubin rebuilt" in stderr or b"layout disagrees" in stderr:
                status = "incompatible_cubin"
            elif b"device failure" in stderr:
                status = "device_error"
            elif b"exceeds free VRAM" in stderr:
                status = "arena_oom"
    except subprocess.TimeoutExpired as error:
        status = "timeout"
        stdout, stderr = error.stdout or b"", error.stderr or b""
    except OSError as error:
        status, stderr = "launch_error", str(error).encode()
    elapsed = time.perf_counter_ns() - start
    (folder / "stdout").write_bytes(stdout)
    (folder / "stderr").write_bytes(stderr)
    return status, code, elapsed


def cpu_binary(args, backend):
    return args.cpu_root / f"native-benchmarks-{backend}" / "src" / f"{backend}_bdd_trace"


def command_for(args, backend, trace, folder):
    env = None
    if backend in NDD_CPU:
        command = [args.gpu_build / "bench", "pndd-trace", trace, folder, backend.removeprefix("pndd-"),
                   str(args.field_width), str(args.memory), "1"]
    elif backend in ROBDD:
        image = "robdd-collide.cubin" if args.force_collisions else "robdd.cubin"
        command = [args.gpu_build / "bench", "robdd-trace", args.gpu_build / image,
                   trace, folder, backend.removeprefix("robdd-"), args.schedule]
        if args.diagnostic:
            command.append("--diagnostic")
        if args.batch_size != 1:
            command.extend(("--batch-size", str(args.batch_size)))
        if args.large_arena:
            command.append("--large-arena")
        if args.gc_interval:
            command.extend(("--gc-interval", str(args.gc_interval)))
        if args.gc_retry:
            command.append("--gc-retry")
        if args.narrow_cutoff:
            command.extend(("--narrow-cutoff", str(args.narrow_cutoff)))
        if args.robdd_queue:
            command.extend(("--queue-capacity", str(args.robdd_queue)))
        if args.parallel_import:
            command.append("--parallel-import")
        if args.dense_export:
            command.append("--dense-export")
    elif backend in RESIDENT:
        width = backend[-1]
        image = {"1": "domain2.cubin", "4": "packed16.cubin", "8": "domain256.cubin"}[width]
        command = [args.gpu_build / "bench", "bdd-trace", args.gpu_build / image,
                   trace, folder, width, args.schedule]
        if args.diagnostic:
            command.append("--diagnostic")
        if args.large_arena and backend == "gpu1":
            command.append("--large-arena")
    else:
        command = [cpu_binary(args, backend), trace, folder, str(args.memory),
                   str(args.sylvan_workers if backend == "sylvan" else 1)]
        if args.hashed_export:
            command.append("--hashed-export")
        if backend == "oxidd":
            env = os.environ.copy()
            lib = cpu_binary(args, backend).parents[1] / "oxidd"
            env["LD_LIBRARY_PATH"] = os.pathsep.join(filter(None, (str(lib), env.get("LD_LIBRARY_PATH"))))
    return [str(part) for part in command], env


def verify(args, folder, checks, order, inputs, reference=None):
    results = []
    compare_ops = []
    compare_ids = {}
    for op_id, spec in checks:
        path = folder / f"{op_id}.bdd"
        nodes, root = read_graph(path, order)
        record = {"op_id": op_id, "operation": spec["op"], "failures": []}
        if "round" in spec:
            record["image_round"] = spec["round"]
        if spec["op"] == "equivalent":
            different = witness(nodes, root, order)
            record["equivalent"] = different is None
            record["counterexample"] = different
            if record["equivalent"] != spec["expected"]:
                record["failures"].append("unexpected_equivalence")
        else:
            record["count"] = str(count_models(nodes, root, order, spec.get("count_variables", order)))
            record["nodes"] = len(nodes) - 2
            if "count" in spec and record["count"] != str(spec["count"]):
                record["failures"].append("wrong_count")
            if "models" in spec:
                actual = [i for i in range(1 << len(order)) if evaluate(nodes, root, i)]
                if actual != sorted(spec["models"]):
                    record["failures"].append("wrong_truth_table")
                    record["actual_models"] = actual
        comparisons = {}
        if reference is not None:
            comparisons["cudd_replay"] = reference / path.name
        if "matches_input" in spec:
            comparisons["original_input"] = inputs[spec["matches_input"]]
        for check, source in comparisons.items():
            left = len(compare_ops)
            compare_ops.extend([["import", quote_path(source)], ["import", quote_path(path)],
                                ["equivalent", left, left + 1], ["release", left], ["release", left + 1]])
            compare_ids.setdefault(op_id, {})[check] = left + 2
        results.append(record)
    if compare_ops:
        folder = folder / "cudd-oracle"
        folder.mkdir()
        trace = folder / "compare.trace"
        write_trace(trace, order, compare_ops)
        cmd, env = command_for(args, "cudd", trace, folder)
        status, code, wall = invoke(cmd, folder, args.timeout, env)
        dump(folder / "attempt.json", {"status": status, "exit_code": code, "wall_ns": wall, "command": cmd})
        if status != "ok":
            raise ValueError(f"CUDD XOR oracle failed ({status}): {folder}")
        for record in results:
            record["cudd_xor"] = {}
            for check, op_id in compare_ids.get(record["op_id"], {}).items():
                nodes, root = read_graph(folder / f"{op_id}.bdd", order)
                counterexample = witness(nodes, root, order)
                record["cudd_xor"][check] = {"equivalent": counterexample is None, "counterexample": counterexample}
                if counterexample is not None:
                    record["failures"].append("function_mismatch")
    return results


def run(args):
    manifest, inputs, operations, checks, sample_ranges = load_manifest(
        args.manifest, args.separate_abstraction, args.resident_repeats)
    output = args.output
    if output is None:
        directory = BENCHMARK / ".build/bdd-trace-runs"
        directory.mkdir(parents=True, exist_ok=True)
        output = Path(tempfile.mkdtemp(dir=directory))
        print(output)
    else:
        output.mkdir(parents=True)
    trace = output / "input.trace"
    order = manifest["variable_order"]
    backend_order = order
    if args.compact_support:
        if any(op[0] not in {"import", "and", "or", "xor", "diff", "not", "retain", "release", "observe"}
               for op in operations):
            raise ValueError("support compaction requires a trace with imports and Boolean Apply")
        support = set()
        for path in inputs.values():
            raw = path.read_bytes()
            if len(raw) < NODE.size or len(raw) % NODE.size:
                raise ValueError(f"invalid imported node array in {path}")
            support.update(level for level, _, _ in NODE.iter_unpack(raw[2*NODE.size:]))
        if not support.issubset(order):
            raise ValueError("support contains undeclared variables")
        backend_order = [v for v in order if v in support]
        if not backend_order:
            backend_order = order[:1]
    write_trace(trace, backend_order, operations)
    backends = args.backends or ["cudd", "sylvan"]
    if len(set(backends)) != len(backends):
        raise ValueError("each backend may be selected once")
    binaries = [cpu_binary(args, backend) for backend in (set(backends) & set(CPU)) | {"cudd"}]
    if set(backends) & set(GPU + NDD_CPU):
        binaries += [args.gpu_build / p for p in ("bench", "domain2.cubin", "packed16.cubin", "domain256.cubin",
                                                  "robdd.cubin", "robdd-collide.cubin")]
    dump(output / "environment.json", fingerprint(args, sorted(binaries)))
    dump(output / "manifest.json", {"specification": manifest, "manifest_path": str(args.manifest),
         "resolved_inputs": {name: str(path) for name, path in inputs.items()}, "trace_sha256": sha256(trace),
         "runner_sha256": sha256(Path(__file__)), "backends": backends, "schedule": args.schedule,
         "repeats": args.repeats, "timeout_s": args.timeout, "large_arena": args.large_arena,
         "gc_interval": args.gc_interval, "gc_retry": args.gc_retry, "resident_samples": args.resident_repeats,
         "narrow_cutoff": args.narrow_cutoff, "backend_variable_order": backend_order,
         "compact_support": args.compact_support,
         "robdd_queue": args.robdd_queue,
         "parallel_import": args.parallel_import, "dense_export": args.dense_export, "hashed_export": args.hashed_export,
         "diagnostic": args.diagnostic, "batch_size": args.batch_size,
         "abstraction": "and_then_exists" if args.separate_abstraction else "native_or_backend_lowering",
         "command": sys.argv})
    jobs = []
    for round_id in range(1, args.repeats + 1):
        engines = list(backends)
        random.Random(manifest["seed"] + round_id - 1).shuffle(engines)
        jobs.extend((round_id, engine) for engine in engines)
    unmeasured_oracle = "cudd" not in backends
    if unmeasured_oracle:
        jobs.append((0, "cudd"))
    attempts = []
    reference = None
    operation_rows = []
    memory_rows = []
    fields = ["instance", "family", "round", "backend", "layout", "schedule", "workers", "memory_mib",
              "mode", "status", "wall_ns", "exit_code", "correctness", "command", "stdout", "stderr"]
    with (output / "attempts.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fields)
        writer.writeheader()
        for round_id, backend in jobs:
            folder = output / f"{round_id}-{backend}"
            folder.mkdir()
            cmd, env = command_for(args, backend, trace, folder)
            gpu = backend in GPU
            if gpu:
                (folder / "gpu-before.txt").write_text(gpu_state() + "\n")
            status, code, wall = invoke(cmd, folder, args.timeout, env)
            if gpu:
                (folder / "gpu-after.txt").write_text(gpu_state() + "\n")
            row = dict(instance=manifest["instance"], family=manifest["family"], round=round_id, backend=backend,
                       layout=backend.removeprefix("robdd-") if backend in ROBDD else backend[-1] if gpu
                       else str(args.field_width) if backend in NDD_CPU else None,
                       schedule=args.schedule if gpu else None,
                       workers=None if gpu else (args.sylvan_workers if backend == "sylvan" else 1),
                       memory_mib=None if gpu else args.memory,
                       mode=("oracle" if not round_id else "diagnostic" if args.diagnostic else
                             "resident_cache_hit" if sample_ranges else "cold"),
                       status=status, wall_ns=wall, exit_code=code, correctness="pending" if status == "ok" else "",
                       command=json.dumps(cmd), stdout=str((folder / "stdout").relative_to(output)),
                       stderr=str((folder / "stderr").relative_to(output)))
            writer.writerow(row)
            stream.flush()
            attempts.append((folder, row))
            if gpu:
                with (folder / "stdout").open(newline="") as log:
                    metrics = {r["metric"]: r["value"] for r in csv.DictReader(log) if "metric" in r and "value" in r}
                memory_rows.append({"round": round_id, "backend": backend, "status": status, **{
                    key: metrics.get(key) for key in (
                        "free_bytes", "reserved_bytes", "peak_bytes", "allocated_nodes", "peak_queue",
                        "peak_pending", "node_capacity", "unique_capacity", "cache_capacity", "queue_capacity",
                        "pending_capacity")}})
            if status == "ok":
                for filename, kind in (
                    ("device_operations.csv", "trace"), ("lowered_operations.csv", "lowered"),
                    *(() if gpu else (("stdout", "trace"),)),
                ):
                    file = folder / filename
                    if not file.is_file():
                        continue
                    with file.open(newline="") as log:
                        for op in csv.DictReader(log):
                            if kind == "lowered":
                                op = {"op_id": op["step"], "operation": op["operation"], "device_ms": op["elapsed_ms"]}
                            operation_rows.append({"round": round_id, "backend": backend, "kind": kind, **op})
                if backend == "cudd" and reference is None:
                    reference = folder
    with (output / "attempts.verified.csv").open("w", newline="") as stream, \
            (output / "checks.jsonl").open("w", encoding="utf-8") as check_file:
        writer = csv.DictWriter(stream, fields)
        writer.writeheader()
        for folder, row in attempts:
            if row["status"] == "ok":
                try:
                    results = verify(args, folder, checks, order, inputs, reference if folder != reference else None)
                    for result in results:
                        print(json.dumps({"backend": row["backend"], "round": row["round"], **result}), file=check_file)
                    row["correctness"] = "failed" if any(r["failures"] for r in results) else (
                        "reference" if folder == reference else "equivalent" if reference else "unverified")
                except (KeyError, OSError, ValueError) as error:
                    row["correctness"] = "invalid_output"
                    (folder / "verification-error").write_text(str(error) + "\n")
            writer.writerow(row)
    with (output / "summary.csv").open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["backend", "attempts", "verified", "median_wall_ns"])
        for backend in backends:
            rows = [row for _, row in attempts if row["backend"] == backend and row["round"]]
            passed = [row["wall_ns"] for row in rows if row["correctness"] in {"reference", "equivalent"}]
            writer.writerow([backend, len(rows), len(passed), statistics.median(passed) if passed else None])
    for filename, fields, rows in [
        ("operations.csv", ["round", "backend", "kind", "op_id", "operation", "wall_ns", "device_ms", "created",
                            "batch_size", "snapshot_bytes", "intern_calls", "apply_calls", "quantified_or",
                            "abstract_memo_hits"], operation_rows),
        ("memory.csv", ["round", "backend", "status", "free_bytes", "reserved_bytes", "peak_bytes", "allocated_nodes",
                        "peak_queue", "peak_pending", "node_capacity", "unique_capacity", "cache_capacity", "queue_capacity",
                        "pending_capacity"], memory_rows),
    ]:
        with (output / filename).open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fields)
            writer.writeheader()
            writer.writerows(rows)
    if sample_ranges:
        verified = {(r["round"], r["backend"]) for _, r in attempts
                    if r["round"] and r["correctness"] in {"reference", "equivalent"}}
        elapsed = {(r["round"], r["backend"], int(r["op_id"])): int(r["wall_ns"])
                   for r in operation_rows if r.get("wall_ns")}
        with (output / "resident.csv").open("w", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(("round", "backend", "sample", "phase", "commands", "apply_wall_ns"))
            for round_id, backend in sorted(verified):
                for sample, commands in enumerate(sample_ranges):
                    total = sum(elapsed[round_id, backend, op] for op in commands)
                    writer.writerow((round_id, backend, sample + 1, "warmup" if sample < 3 else "measured",
                                     len(commands), total))
    return 0 if reference and all(row["correctness"] in {"reference", "equivalent"} for _, row in attempts) else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=lambda s: Path(s).resolve())
    parser.add_argument("backends", nargs="*", choices=(*CPU, *NDD_CPU, *GPU))
    parser.add_argument("--output", type=lambda s: Path(s).resolve())
    parser.add_argument("--warpdd", type=lambda s: Path(s).resolve(), default=BENCHMARK.parent / "WarpDD")
    parser.add_argument("--gpu-build", type=lambda s: Path(s).resolve(),
                        default=BENCHMARK / ".build/ndd-gpu/multiblock")
    parser.add_argument("--cpu-root", type=lambda s: Path(s).resolve(), default=BENCHMARK / ".build")
    parser.add_argument("--schedule", choices=("grid", "staged"), default="grid")
    parser.add_argument("--diagnostic", action="store_true")
    parser.add_argument("--batch-size", type=int, choices=(1, 4, 16, 64), default=1)
    parser.add_argument("--separate-abstraction", action="store_true", help="lower AndAbstract into AND and EXISTS")
    parser.add_argument("--force-collisions", action="store_true", help="use the forced-collision ROBDD cubin")
    parser.add_argument("--large-arena", action="store_true", help="allocate larger fixed arenas for gpu1 and ROBDD")
    parser.add_argument("--gc-interval", type=int, default=0, help="collect at ROBDD trace operation boundaries")
    parser.add_argument("--gc-retry", action="store_true", help="collect and retry on ROBDD node or table exhaustion")
    parser.add_argument("--narrow-cutoff", type=int, default=0,
                        help="use one block for ROBDD grid layers with at most this many pairs")
    parser.add_argument("--compact-support", action="store_true",
                        help="omit unused input levels from pure Apply backends and count over the original domain")
    parser.add_argument("--robdd-queue", type=int, default=0, help="override the per-level G1 queue capacity")
    parser.add_argument("--parallel-import", action="store_true", help="use cooperative ROBDD import by level")
    parser.add_argument("--dense-export", action="store_true", help="index exported ROBDD edges by dense ID")
    parser.add_argument("--hashed-export", action="store_true", help="use hashed indexing and buffered CPU export")
    parser.add_argument("--resident-repeats", type=int, default=0,
                        help="add cache-hit Apply samples after three warmup rounds in the same session")
    parser.add_argument("--field-width", type=int, choices=(1, 4), default=1)
    parser.add_argument("--memory", type=int, default=2048)
    parser.add_argument("--sylvan-workers", type=int, default=6)
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--timeout", type=float, default=500)
    args = parser.parse_args()
    if args.batch_size != 1 and args.schedule != "grid":
        parser.error("ROBDD batching requires grid dispatch")
    if args.diagnostic and args.schedule != "staged" and any(b in RESIDENT for b in args.backends):
        parser.error("per-layer diagnostics require --schedule staged")
    if not 0 <= args.gc_interval < 1 << 32:
        parser.error("GC interval is outside the supported range")
    if not 0 <= args.narrow_cutoff < 1 << 32 or (args.narrow_cutoff and args.schedule != "grid"):
        parser.error("narrow cutoff requires grid dispatch and an unsigned 32-bit value")
    if not 0 <= args.robdd_queue < 1 << 32:
        parser.error("ROBDD queue capacity is outside the supported range")
    if args.parallel_import and args.schedule != "grid":
        parser.error("parallel ROBDD import requires grid dispatch")
    if args.resident_repeats < 0 or (args.resident_repeats and
            (set(args.backends).intersection(RESIDENT) or args.batch_size != 1 or args.gc_interval)):
        parser.error("resident timing requires CPU or ROBDD backends, single submissions and no periodic collection")
    if args.repeats < 1 or args.timeout <= 0 or args.memory < 16 or args.sylvan_workers < 1:
        parser.error("invalid repeat, timeout or resource setting")
    try:
        return run(args)
    except (KeyError, OSError, TypeError, ValueError) as error:
        parser.exit(2, f"{error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
