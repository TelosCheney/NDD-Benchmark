#!/usr/bin/env python3
"""Tune on N=10, then measure the fixed-layout single- and multiblock AND on N=12."""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
from statistics import median
from time import monotonic

ROOT = Path(__file__).resolve().parents[4]
BUILD = ROOT / ".build/ndd-gpu/multiblock"
NATIVE = ROOT / ".build/ndd-gpu/engine-native"
sys.path.insert(0, str(ROOT))
from suite.scale import TICTACTOE_FIXED_O

EXPECTED = {8:92,10:724,12:14200,13:73712,54:529,62:56321,64:136288}
GPU_KEYS = """n domain blocks cutoff threads iteration solutions error completed fail_step fail_field
nodes cached_pairs peak_queue peak_pending setup_ms execution_wall_ms submit_ms build_ms apply_ms count_ms
cleanup_ms verification_ms device_bytes free_device_bytes driver node_bytes pending_bytes candidate_bytes
unique_capacity cache_capacity h2d_bytes d2h_bytes""".split()
FIELDS = list(dict.fromkeys("""config n round iteration status returncode process_wall_ms session_wall_ms rss_kib
solutions setup_ms build_ms apply_ms count_ms cleanup_ms nodes allocated_edges peak_scratch_edges command stdout stderr""".split() + GPU_KEYS))


def gpu(n, blocks, cutoff, *options):
    return [BUILD / "bench", BUILD / f"domain{8 if n == 8 else 16}.cubin", n, blocks, cutoff, *options]


def cpu(n, mode):
    if mode == "published":
        return [NATIVE / "ndd_parallel_queens", n, 6, 8192]
    return [NATIVE / "pndd/pndd_nqueens", n, mode, 6, 1, 0, 8192]


def cube_configs(n, blocks, cutoff, *options):
    pins = TICTACTOE_FIXED_O[:64-n]
    gpu_args = [BUILD/"bench", BUILD/"domain256.cubin", f"ttt{n}", blocks, cutoff,
                "--pins", ",".join(map(str,pins)), *options]
    if options:
        return [("gpu-cube",gpu_args)]
    ttt = ROOT/".build/ndd-gpu/ttt/src/java_tic-tac-toe"
    cpu_args = [ttt, "-M", 4096, "-P", 6, "-n", 21, "-l", "localized", "-g", 8]
    for pin in pins:
        cpu_args += ["-p", pin]
    return [("cube-bdd",cpu_args),("cube-bitset",cpu_args),("gpu-cube",gpu_args)]


def cube_env(name):
    java = ROOT/".build/ndd-gpu/java"
    is_bdd = name == "cube-bdd"
    lib = NATIVE if is_bdd else ROOT/".build/ndd-gpu/engine-wide"
    return {"NDD_BENCH_BACKEND":"ParallelNddBackend",
            "NDD_BENCH_CLASSPATH":str(java/("NDD-Parallel" if is_bdd else "NDD-Parallel-wide")),
            "NDD_BENCH_JAVA_LIB":str(lib/"pndd"),"NDD_BENCH_FIELD_WIDTH":"8",
            "NDD_BENCH_PARALLEL_LABELS":"BDD" if is_bdd else "BITSET",
            "NDD_BENCH_WORKERS":"6","NDD_BENCH_PARALLEL_GC_INTERVAL":"1024",
            "NDD_BENCH_PARALLEL_ITE":"scalar","NDD_BENCH_WORKLOAD":"tic-tac-toe"}


def parse_cpu(name, out, err):
    if name.startswith("cube"):
        data = json.JSONDecoder().raw_decode(out[out.index("{"):])[0]
        result = data["benchmark"]
        return dict(solutions=result["satcount"]["result"],setup_ms=data["bdd package"]["init time (ms)"],
                    build_ms=result["initial"]["time (ms)"],apply_ms=result["apply"]["time (ms)"],
                    count_ms=result["satcount"]["time (ms)"])
    if name == "published":
        metrics = next(line for line in out.splitlines() if line.startswith("NQUEENS_METRICS "))
        phases = next(line for line in err.splitlines() if line.startswith("PNDD_QUEENS_PHASES "))
        data = dict(word.split("=") for word in metrics.split()[1:] + phases.split()[1:])
        return dict(solutions=data["solutions"], nodes=data["ndd_nodes_created"],
                    setup_ms=1e3*float(data["init_sec"]), count_ms=1e3*float(data["count_s"]),
                    build_ms=1e3*float(data["build_s"]), apply_ms=1e3*float(data["reduce_s"]))
    data = json.loads(out)
    return dict(solutions=data["solutions"], nodes=data["nodes_created"],
                **{column: 1e3*data[key] for column, key in [
                    ("setup_ms","init_s"), ("build_ms","build_s"), ("apply_ms","reduce_s"),
                    ("count_ms","count_s"), ("cleanup_ms","cleanup_s")]})


def run(command, name, n, repeat, log, timeout, *, environment=None, parse=None, expected=None, validate=None):
    argv = list(map(str, command))
    log.mkdir(parents=True, exist_ok=True)
    stem = f"{name}-{repeat}"
    stdout, stderr, usage = [log / f"{stem}.{ext}" for ext in ("out", "err", "rss")]
    start = monotonic()
    env = {**os.environ,"LC_ALL":"C"}
    if name.startswith("cube"):
        env.update(cube_env(name))
        env.pop("NDD_TTT_TRACE", None)
    if environment:
        env.update(environment)
    with stdout.open("w") as out, stderr.open("w") as err:
        proc = subprocess.Popen(["/usr/bin/time", "-f", "%M", "-o", usage, *argv], cwd=ROOT,
                                stdout=out, stderr=err, env=env, start_new_session=True)
        expired = threading.Event()

        def abort():
            try:
                os.killpg(proc.pid, signal.SIGKILL)
                expired.set()
            except ProcessLookupError:
                pass

        watchdog = threading.Timer(timeout, abort)
        watchdog.start()
        try:
            proc.wait()
            elapsed = (monotonic()-start)*1000
        finally:
            watchdog.cancel()
            watchdog.join()
    err = stderr.read_text()
    base = dict(config=name, n=n, round=repeat, returncode=proc.returncode,
                process_wall_ms=elapsed, command=json.dumps(argv), stderr=str(stderr.relative_to(ROOT)),
                stdout=str(stdout.relative_to(ROOT)))
    if usage.is_file():
        rss = usage.read_text().strip().splitlines()
        if rss and rss[-1].isdecimal():
            base["rss_kib"] = int(rss[-1])
    if expired.is_set():
        yield {**base, "status": "timeout"}
        return
    rows = []
    try:
        out = stdout.read_text()
        if parse is not None:
            rows = parse(out, err)
        elif name.startswith("gpu"):
            columns = GPU_KEYS + (["allocated_edges","peak_scratch_edges"] if n>=54 else [])
            rows = [dict(zip(columns,row,strict=True)) for row in csv.reader(out.splitlines())]
        else:
            rows = [parse_cpu(name, out, err)]
    except (ValueError, KeyError, StopIteration):
        if not proc.returncode:
            raise RuntimeError(f"unexpected output for {name}, see {stdout}") from None
    if not rows:
        detail = next((line.strip() for line in err.splitlines() if line.strip()), "")
        message = err.lower()
        status = "capacity" if "capacity exhausted" in message else "error"
        if any(marker in message for marker in ("vram", "out of memory", "outofmemoryerror", "native memory budget")):
            status = "memory"
        yield {**base, "status": status, "detail": detail}
    for row in rows:
        error = int(row.get("error", 0))
        status = "count_overflow" if error == 7 else "capacity" if error else "error" if proc.returncode else "ok"
        answer = EXPECTED[n] if expected is None else expected
        if status == "ok" and not (validate(row, answer) if validate else int(row["solutions"]) == answer):
            status = "wrong_count"
        if "execution_wall_ms" in row:
            row["session_wall_ms"] = sum(float(row[k]) for k in ("setup_ms","execution_wall_ms","cleanup_ms"))
        yield {**base, **row, "status": status}


def collect(path, configs, n, repeats, timeout):
    log = BUILD / "logs" / path.stem
    kept = []
    with path.open("w", newline="") as output:
        writer = csv.DictWriter(output, FIELDS)
        writer.writeheader()
        for repeat in range(1, repeats+1):
            for name, command in configs if repeat % 2 else reversed(configs):
                for row in run(command, name, n, repeat, log, timeout):
                    writer.writerow(row)
                    kept.append(row)
                    output.flush()
                    print(path.stem, name, repeat, row.get("iteration", ""), row["status"],
                          f"{row['process_wall_ms']:.2f} ms", flush=True)
    return kept


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--stage", choices=("all","tune","matrix","verify","warm","diagnose",
                                       "holdout","matrix13","cube","cube-verify"), default="all")
    p.add_argument("--repeats", type=int, default=5)
    p.add_argument("--timeout", type=int, default=180)
    args = p.parse_args()
    if min(args.repeats, args.timeout) < 1:
        p.error("repeats and timeout must be positive")
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    selection = out / "selection.json"
    if args.stage in ("all","tune"):
        candidates = [(blocks, cutoff) for blocks in (32,64,128,256) for cutoff in (0,128,512)]
        configs = [("gpu-one",gpu(10,1,0))]
        configs += [(f"gpu-{blocks}-{cutoff}",gpu(10,blocks,cutoff)) for blocks,cutoff in candidates]
        rows = collect(out / "tuning10.csv", configs, 10, args.repeats, args.timeout)
        timings = {f"gpu-{blocks}-{cutoff}": [float(r["execution_wall_ms"]) for r in rows
                   if r["config"]==f"gpu-{blocks}-{cutoff}" and r["status"]=="ok"] for blocks,cutoff in candidates}
        scoring = {k:median(v) for k,v in timings.items() if len(v)==args.repeats}
        if not scoring:
            raise RuntimeError("no fully successful N=10 multiblock configuration")
        winner = min(scoring, key=scoring.get)
        _, blocks, cutoff = winner.split("-")
        metadata = dict(blocks=int(blocks), cutoff=int(cutoff), threads=128, selection_n=10,
                        criterion="minimum five-run execution-wall median, excluding CUDA context setup",
                        execution_medians_ms=scoring)
        metadata["cubin_sha256"] = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in BUILD.glob("domain*.cubin")}
        metadata["device"] = subprocess.check_output(
            ["nvidia-smi","--query-gpu=name,driver_version,memory.total","--format=csv,noheader"],text=True).strip()
        metadata["compiler"] = subprocess.check_output(["c++","--version"],text=True).splitlines()[0]
        metadata["native_rev"] = subprocess.check_output(
            ["git","-C",ROOT/"libraries/ndd-parallel","rev-parse","HEAD"],text=True).strip()
        metadata["nvrtc_build"] = (BUILD / "build-versions.txt").read_text().splitlines()
        selection.write_text(json.dumps(metadata,indent=2)+"\n")
        if args.stage == "tune":
            return
    params = json.loads(selection.read_text())
    blocks, cutoff = params["blocks"], params["cutoff"]
    if args.stage in ("all","verify"):
        configs = [("gpu-multi",gpu(12,blocks,cutoff,"--verify","sample")),
                   ("gpu-one",gpu(12,1,0,"--verify","sample"))]
        rows = collect(out/"validation12.csv",configs,12,1,args.timeout)
        if len(rows) != len(configs) or any(r["status"] != "ok" for r in rows):
            raise RuntimeError("N=12 independent validation failed")
    if args.stage in ("all","matrix"):
        configs = [("published",cpu(12,"published")),("compact-bdd",cpu(12,"BDD")),
                   ("compact-bitset",cpu(12,"BITSET")),("gpu-one",gpu(12,1,0)),
                   ("gpu-multi",gpu(12,blocks,cutoff))]
        collect(out/"cold12.csv",configs,12,args.repeats,args.timeout)
    if args.stage in ("all","warm"):
        collect(out/"warm12.csv",[("gpu-multi",gpu(12,blocks,cutoff,"--repeat",6))],12,2,args.timeout)
    if args.stage in ("all","diagnose"):
        for n in (10,12):
            configs = [(f"gpu-{name}",gpu(n,b,c,"--diag",out/f"layers{n}-{name}.csv"))
                       for name,b,c in (("one",1,0),("multi",blocks,cutoff))]
            collect(out/f"diagnostic{n}.csv",configs,n,1,args.timeout)
    if args.stage in ("holdout","matrix13"):
        rows = list(csv.DictReader((out/"cold12.csv").open()))
        gpu_wall = {int(row["round"]): float(row["process_wall_ms"]) for row in rows
                    if row["config"] == "gpu-multi" and row["status"] == "ok"}
        cpu_rows = [row for row in rows if not row["config"].startswith("gpu") and row["status"] == "ok"]
        fastest = min({row["config"] for row in cpu_rows}, key=lambda name: median(
            float(row["process_wall_ms"]) for row in cpu_rows if row["config"] == name))
        paired = [float(row["process_wall_ms"])/gpu_wall[int(row["round"])]
                  for row in cpu_rows if row["config"] == fastest and int(row["round"]) in gpu_wall]
        if len(paired) != 5 or min(paired) < 1.20:
            raise RuntimeError("the five N=12 pairs did not qualify the holdout")
        if args.stage == "holdout":
            verification = collect(out/"validation13.csv",
                                   [("gpu-multi",gpu(13,blocks,cutoff,"--verify","sample"))],13,1,args.timeout)
        else:
            with (out/"validation13.csv").open() as source:
                verification = list(csv.DictReader(source))
        if not verification or any(r["status"] != "ok" for r in verification):
            raise RuntimeError("N=13 independent validation failed")
        collect(out/"cold13.csv",[("published",cpu(13,"published")),
                ("gpu-multi",gpu(13,blocks,cutoff))],13,args.repeats,args.timeout)
    if args.stage == "cube":
        validated = list(csv.DictReader((out/"validation13.csv").open()))
        if not validated or any(row["status"] != "ok" for row in validated):
            raise RuntimeError("N=13 has not completed independent validation")
        image = BUILD/"domain256.cubin"
        (out/"cube.json").write_text(json.dumps({
            "blocks":blocks,"cutoff":cutoff,"threads":128,"line_order":"localized",
            "order_width":8,"free_cells":[54,62,64],"cpu_gc_interval":1024,
            "gpu_image_sha256":hashlib.sha256(image.read_bytes()).hexdigest(),
            "cpu_env":{name:cube_env(name) for name in ("cube-bdd","cube-bitset")},
        },indent=2)+"\n")
        for n in (54,62,64):
            rows = collect(out/f"cube{n}.csv",cube_configs(n,blocks,cutoff),n,args.repeats,args.timeout)
            if any(row["status"] != "ok" for row in rows):
                raise RuntimeError(f"cube {n} failed; review recorded status")
        collect(out/"cube-diagnostic62.csv",cube_configs(62,blocks,cutoff,"--diag",out/"cube-layers62.csv"),
                62,1,args.timeout)
    if args.stage == "cube-verify":
        for n in (54,62,64):
            rows = collect(out/f"cube-validation{n}.csv",cube_configs(n,blocks,cutoff,"--verify","sample"),
                           n,1,args.timeout)
            if len(rows) != 1 or rows[0]["status"] != "ok":
                raise RuntimeError(f"cube {n} independent membership validation failed")


if __name__ == "__main__":
    main()
