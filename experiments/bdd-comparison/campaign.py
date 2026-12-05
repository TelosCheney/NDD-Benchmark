"""Cold-process CUDD, Sylvan and WarpDD ROBDD comparison on fixed-order traces."""
from argparse import ArgumentParser
from collections import Counter
import csv
import json
from pathlib import Path
import re
from statistics import median
import subprocess
import sys

from workloads import ROOT, apply_trace, queen_trace
from run import cold
from run_bdd_trace import count_models, load_manifest, quote_path, read_graph, sha256, write_trace

ENGINES = ("CUDD", "Sylvan", "WarpDD")
APPLY_SIZES = (80, 144, 224, 256)
FIELDS = ("phase", "benchmark", "instance", "engine", "workers", "repeat", "status", "detail",
          "timeout_sec", "wall_sec", "apply_ms", "import_ms", "setup_ms", "host_peak_kib", "device_bytes",
          "count", "expected", "result_nodes", "trace_sha256", "command", "stdout", "stderr")


def classify(code, expired, err):
    if expired:
        return "timeout", "cold-process watchdog"
    capacity = re.search(r"ROBDD device failure (\d+) at level (\d+)", err)
    if capacity:
        labels = {"1": "nodes", "2": "unique table", "3": "operation cache", "4": "per-level queue"}
        kind, level = capacity.groups()
        return "arena_capacity", f"{labels[kind]} at level {level}" if kind in labels else capacity[0]
    if code and re.search(r"out of memory|memory budget|full table|table full|table is full|allocation failed", err, re.I):
        return "memory_limit", err.splitlines()[-1]
    return ("error", err.splitlines()[-1] if err else f"exit={code}") if code else ("ok", "")


class Campaign:
    def __init__(self, args):
        self.args = args
        self.out = args.out.resolve()
        self.out.mkdir(parents=True, exist_ok=True)
        inputs = self.out / "inputs"
        inputs.mkdir(exist_ok=True)
        self.cases = {}
        self.rows = {}
        self.raw = self.out / "runs.csv"
        if self.raw.exists():
            with self.raw.open() as file:
                self.rows = {self.key(row): row for row in csv.DictReader(file)}
        else:
            with self.raw.open("w", newline="") as file:
                csv.DictWriter(file, FIELDS).writeheader()
        self.cpu = {e: args.cpu_root / f"native-benchmarks-{e.lower()}/src/{e.lower()}_bdd_trace" for e in ENGINES[:2]}
        binaries = [*self.cpu.values(), args.gpu / "bench", args.gpu / "robdd.cubin"]
        def git(path):
            return subprocess.check_output(["git", "-C", path, "rev-parse", "HEAD"], text=True).strip()
        meta = dict(git=git(ROOT), libraries={lib: git(ROOT / "libraries" / lib)
                                             for lib in ("cudd", "sylvan", "warpdd-bdd")},
                    binaries={str(path): sha256(path) for path in binaries},
                    sources={str(path.relative_to(ROOT)): sha256(path) for path in
                             (Path(__file__), Path(__file__).with_name("workloads.py"),
                              ROOT / "experiments/bitset-comparison/inputs.py", ROOT / "scripts/run_bdd_trace.py",
                              ROOT / "scripts/build_bdd_trace.py")},
                    gpu=subprocess.check_output(["nvidia-smi", "--query-gpu=name,driver_version,memory.total",
                                                 "--format=csv,noheader"], text=True).strip(),
                    cpu=next(line.partition(":")[2].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
                             if line.startswith("model name")),
                    memory_mib=args.memory_mib, repeats=args.repeats, timeout={"queens": 1000, "apply": 120},
                    complemented_edges=True, dynamic_reordering=False, apply_sizes=list(APPLY_SIZES))
        path = self.out / "run.json"
        if path.exists() and json.loads(path.read_text()) != meta:
            raise RuntimeError("The binaries or measurement configuration changed. Use a separate output directory.")
        path.write_text(json.dumps(meta, indent=2) + "\n")

    @staticmethod
    def key(row):
        return tuple(str(row[k]) for k in FIELDS[:6])

    def case(self, task, size, op=""):
        instance = str(size) if task == "queens" else f"{size}-{op}"
        if instance not in self.cases:
            folder = self.out / "inputs" / f"{task}-{instance}"
            manifest = folder / "manifest.json"
            if not manifest.exists():
                if task == "queens":
                    queen_trace(size, folder)
                else:
                    apply_trace(size, op, folder, self.out / "inputs")
            spec, _, operations, checks, _ = load_manifest(manifest)
            if len(checks) != 1 or checks[0][0] != len(operations)-1:
                raise ValueError("Expected a single final observation")
            order = spec["variable_order"]
            timed, observed = (folder / name for name in ("timed.trace", "observed.trace"))
            write_trace(timed, order, operations[:-1])
            write_trace(observed, order, operations)
            self.cases[instance] = (timed, observed, checks[0][0], order, checks[0][1]["count"])
        return instance, self.cases[instance]

    def command(self, task, size, engine, workers, trace, folder):
        if engine == "WarpDD":
            queue = (32768 if size <= 11 else 131072) if task == "queens" else (32768 if size <= 144 else 131072)
            return [self.args.gpu / "bench", "robdd-trace", self.args.gpu / "robdd.cubin", trace, folder,
                    "complemented", "grid", "--large-arena", "--queue-capacity", queue, "--narrow-cutoff", 128,
                    "--parallel-import", "--dense-export", *(["--gc-retry"] if task == "queens" else [])]
        return [self.cpu[engine], trace, folder, self.args.memory_mib, workers, "--hashed-export"]

    def measure(self, phase, task, size, engine, workers, repeat, op="", observed=False):
        instance, (timed, checked, final, order, expected) = self.case(task, size, op)
        trace = checked if observed else timed
        timeout = 1000 if task == "queens" else 120
        row = dict(phase=phase, benchmark=task, instance=instance, engine=engine, workers=workers, repeat=repeat,
                   timeout_sec=timeout, expected=expected, trace_sha256=sha256(trace))
        key = self.key(row)
        if key in self.rows:
            saved = self.rows[key]
            if saved["trace_sha256"] != row["trace_sha256"]:
                raise RuntimeError("Trace changed across a resumed run")
            return saved
        folder = self.out / "logs" / phase / task / instance / f"{engine}-{workers}-{repeat}"
        folder.mkdir(parents=True, exist_ok=True)
        out, err = folder / "stdout", folder / "stderr"
        command = list(map(str, self.command(task, size, engine, workers, trace, folder)))
        code, elapsed, rss, expired = cold(command, out, err, timeout)
        status, detail = classify(code, expired, err.read_text())
        row.update(status=status, detail=detail, wall_sec=f"{elapsed:.6f}", host_peak_kib=rss,
                   command=json.dumps(command), stdout=str(out.relative_to(self.out)),
                   stderr=str(err.relative_to(self.out)))
        if status == "ok":
            gpu = engine == "WarpDD"
            operations = folder / "device_operations.csv" if gpu else out
            with operations.open() as stream:
                ops = list(csv.DictReader(stream))
            if sum(r["operation"] in ("and", "or") for r in ops) != (size-1 if task == "queens" else 1):
                row.update(status="invalid_result", detail="operation log is incomplete")
            for key, names in (("apply_ms", ("and", "or")), ("import_ms", ("import",))):
                row[key] = sum(int(r["wall_ns"]) for r in ops if r["operation"] in names) / 1e6
            if gpu:
                with out.open() as stream:
                    metrics = {r["metric"]: r["value"] for r in csv.DictReader(stream)}
                row.update(device_bytes=metrics["peak_bytes"], setup_ms=metrics["initialization_ms"])
            if observed:
                try:
                    graph, root = read_graph(folder / f"{final}.bdd", order)
                    count = count_models(graph, root, order, order)
                    row.update(count=count, result_nodes=len(graph)-2)
                    if count != expected:
                        row.update(status="invalid_result", detail="exact count mismatch")
                    if engine != "CUDD" and row["status"] == "ok":
                        self.verify_equivalence(folder, phase, task, instance, final, order, timeout)
                except (KeyError, OSError, ValueError) as error:
                    row.update(status="unverified", detail=str(error))
        with self.raw.open("a", newline="") as stream:
            csv.DictWriter(stream, FIELDS).writerow(row)
        self.rows[self.key(row)] = row
        print(phase, task, instance, engine, workers, repeat, row["status"], row["wall_sec"],
              row.get("count", ""), row["detail"], flush=True)
        return row

    def verify_equivalence(self, folder, phase, task, instance, final, order, timeout):
        reference = self.out / "logs" / phase / task / instance / "CUDD-1-1" / f"{final}.bdd"
        if not reference.is_file():
            raise ValueError("CUDD reference graph unavailable")
        result = folder / f"{final}.bdd"
        if sha256(result) == sha256(reference):
            return
        oracle = folder / "oracle"
        oracle.mkdir(exist_ok=True)
        trace = oracle / "xor.trace"
        write_trace(trace, order, [("import", quote_path(reference)), ("import", quote_path(result)),
                                   ("equivalent", 0, 1)])
        code, _, _, _ = cold([self.cpu["CUDD"], trace, oracle, str(self.args.memory_mib), "1", "--hashed-export"],
                              oracle / "stdout", oracle / "stderr", timeout)
        if code or read_graph(oracle / "2.bdd", order)[1] != 0:
            raise ValueError("CUDD XOR validation failed")

    def select(self):
        choices = {}
        for task, cases in (("queens", ((12, ""), (13, ""))),
                            ("apply", ((144, "and"), (144, "or"), (224, "and"), (224, "or")))):
            samples = {1: [], 6: []}
            for size, op in cases:
                pairs = {1: [], 6: []}
                for repeat in (1, 2, 3):
                    for worker in ((1, 6) if repeat % 2 else (6, 1)):
                        pairs[worker].append(self.measure("worker-pilot", task, size, "Sylvan", worker, repeat, op))
                metric = "wall_sec" if task == "queens" else "apply_ms"
                medians = {}
                for worker, rows in pairs.items():
                    data = [float(row[metric]) for row in rows if row["status"] == "ok"]
                    medians[worker] = median(data) if len(data) == 3 else float("inf")
                reference = min(medians.values())
                for worker in samples:
                    samples[worker].append(medians[worker] / reference if reference and reference < float("inf") else 1)
            scores = {worker: sum(t)/len(t) for worker, t in samples.items()}
            choices[task] = min(scores, key=scores.get)
        return choices


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "results/bdd-comparison")
    parser.add_argument("--cpu-root", type=Path, default=ROOT / ".build/bdd-comparison/cpu")
    parser.add_argument("--gpu", type=Path, default=ROOT / ".build/bdd-comparison/warpdd")
    parser.add_argument("--memory-mib", type=int, default=8192)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    campaign = Campaign(args)
    if args.smoke:
        cases = (("queens", 8, ""), ("apply", 80, "and"), ("apply", 80, "or"))
        workers = {"queens": 6, "apply": 6}
    else:
        choices = campaign.out / "selection.json"
        workers = json.loads(choices.read_text()) if choices.exists() else campaign.select()
        choices.write_text(json.dumps(workers, indent=2) + "\n")
        cases = [("queens", n, "") for n in range(8, 15)]
        cases += [("apply", n, op) for n in APPLY_SIZES for op in ("and", "or")]
    result = Counter()
    for task, size, op in cases:
        configs = list(zip(ENGINES, (1, workers[task], 0), strict=True))
        labels = {engine: campaign.measure("validation", task, size, engine, worker, 1, op, True)
                  for engine, worker in configs}
        for repeat in range(1, args.repeats + 1):
            offset = (repeat-1) % 3
            for engine, worker in configs[offset:] + configs[:offset]:
                row = campaign.measure("formal", task, size, engine, worker, repeat, op)
                verdict = row["status"] if row["status"] != "ok" else labels[engine]["status"]
                result[verdict] += 1
    print("COMPLETE", dict(result), flush=True)


if __name__ == "__main__":
    main()
