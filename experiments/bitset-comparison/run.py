"""Run the matched four-bit NDD campaign and retain every cold-process sample."""
from argparse import ArgumentParser
from collections import defaultdict
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
import signal
from statistics import median
import subprocess
import sys
from threading import Timer
from time import monotonic

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from inputs import apply_pair, life, projection_fixture, queens

SERIAL, PARALLEL, GPU = "NDD", "NDD-Parallel", "NDD-GPU"
ENGINES = (SERIAL, PARALLEL, GPU)
STRATEGIES = ("sequential", "balanced", "incremental")
FIELDS = ("phase", "benchmark", "instance", "strategy", "engine", "workers", "repeat", "status",
          "timeout_sec", "wall_sec", "host_peak_kib", "count", "expected", "detail", "input_sha256",
          "setup_ms", "build_ms", "apply_ms", "exist_ms", "count_ms", "nodes", "sampled_nodes",
          "tasks", "collections", "device_bytes", "edges", "scratch_edges", "peak_queue", "peak_pending",
          "command", "stdout", "stderr")
RESULT = FIELDS[FIELDS.index("setup_ms"):FIELDS.index("command")]


def cold(command, out, err, timeout):
    start = monotonic()
    expired = []

    def kill(process):
        try:
            os.killpg(process.pid, signal.SIGKILL)
            expired.append(True)
        except ProcessLookupError:
            pass

    rss_file = out.with_suffix(".rss")
    with out.open("w") as stdout, err.open("w") as stderr:
        # A small time(1) process forks the actual client. Direct wait4 on a
        # child forked by this runner can inherit the input generator's RSS.
        measured = ["/usr/bin/time", "-f", "%M", "-o", rss_file, "--", *command]
        process = subprocess.Popen(measured, cwd=ROOT, stdout=stdout, stderr=stderr, start_new_session=True)
        watchdog = Timer(max(0, timeout - (monotonic() - start)), kill, (process,))
        watchdog.start()
        try:
            _, status, _ = os.wait4(process.pid, 0)
            wall = monotonic() - start
            process.returncode = os.waitstatus_to_exitcode(status)
        except BaseException:
            kill(process)
            os.waitpid(process.pid, 0)
            raise
        finally:
            watchdog.cancel()
            watchdog.join()
    rss = ""
    if rss_file.exists():
        rss = next((int(line) for line in reversed(rss_file.read_text().splitlines()) if line.isdecimal()), "")
    return process.returncode, wall, rss, bool(expired)


def gpu_config(task, size):
    if task == "apply":
        growth = 0 if size <= 80 else 2 if size <= 144 else 4
        return (1 << (16 + growth), 18 + growth, 1 << (14 + growth), 1 << (17 + growth),
                18 + growth, 16 + growth)
    if task == "life":
        return {
            4: (1 << 22, 24, 1 << 17, 1 << 20, 24, 19),
            5: (1 << 25, 26, 1 << 19, 1 << 23, 26, 21),
            6: (1 << 26, 27, 1 << 19, 1 << 24, 27, 21),
        }[size]
    if size <= 10:
        return (1 << 19, 21, 1 << 15, 1 << 18, 21, 17)
    if size <= 12:
        return (1 << 22, 24, 1 << 17, 1 << 21, 24, 19)
    if size <= 14:
        return (1 << 24, 26, 1 << 19, 1 << 23, 26, 21)
    return (1 << 26, 27, 1 << 20, 1 << 24, 27, 22)


def command_for(args, task, size, engine, workers, path, diagnostic):
    cache_bits = 24 if task == "apply" and size >= 192 else 22 if task in {"life", "apply"} else 21
    cache = 1 << cache_bits
    if engine == SERIAL:
        cp = f"{args.bin}:{args.prepared / 'java/NDD-main'}:{args.prepared / 'java/deps'}/*"
        return [args.java / "bin/java", "-Xmx10g", "-Xss16m", "-XX:ActiveProcessorCount=1",
                "-cp", cp, "SerialRun", path, 65_000_000, cache, *([diagnostic] if diagnostic else [])]
    if engine == PARALLEL:
        return [args.bin / "native_run", path, workers, 10240, cache, *([diagnostic] if diagnostic else [])]
    size_hint = size if task == "apply" else 10 if task == "fixture" or (task == "queens" and size <= 10) else 63
    return [args.bin / "gpu_run", args.bin / "packed16.cubin", path, size_hint,
            *gpu_config(task, size), *([diagnostic] if diagnostic else [])]


def classify(code, expired, err):
    if expired:
        return "timeout", "cold-process watchdog"
    if code == 3 and "CAPACITY " in err:
        parts = err.split("CAPACITY ")[-1].split()
        code_name = dict(zip(map(str, range(1, 7)), ("nodes", "unique", "cache", "queue", "edges/pending", "batch")))
        return "arena_capacity", f"{code_name.get(parts[0], parts[0])} at step {parts[1]}, field {parts[2]}"
    if "arena exceeds free VRAM" in err or "CUDA_ERROR_OUT_OF_MEMORY" in err:
        return "vram_limit", err.splitlines()[-1]
    if any(message in err for message in ("OutOfMemoryError", "budget or label table exhausted", "Host allocation failed")):
        return "host_memory_limit", err.splitlines()[-1]
    if code:
        return "error", err.splitlines()[-1] if err else f"exit {code}"
    return "ok", ""


class Campaign:
    def __init__(self, args):
        self.args = args
        self.out = args.out
        self.out.mkdir(parents=True, exist_ok=True)
        self.inputs = self.out / "inputs"
        self.inputs.mkdir(exist_ok=True)
        self.path = self.out / "runs.csv"
        if self.path.exists():
            with self.path.open() as file:
                self.previous = {self.key(row): row for row in csv.DictReader(file)}
        else:
            self.previous = {}
            with self.path.open("w", newline="") as file:
                csv.DictWriter(file, FIELDS).writeheader()
        self.generated = {}

    @staticmethod
    def key(row):
        return tuple(str(row[key]) for key in FIELDS[:7])

    def fixture(self, task, size, strategy):
        key = task, size, strategy
        if key not in self.generated:
            if task == "queens":
                program, expected = queens(size, strategy)
            elif task == "life":
                program, expected = life(size)
            elif task == "apply":
                program, expected = apply_pair(size, strategy, self.inputs)
            else:
                program, expected = projection_fixture()
            path = self.inputs / f"{task}-{size}-{strategy}.txt"
            program.write(path)
            self.generated[key] = path, expected, sha256(path.read_bytes()).hexdigest()
        return self.generated[key]

    def measure(self, phase, task, size, strategy, engine, workers, repeat, diagnostic=False):
        path, expected, digest = self.fixture(task, size, strategy)
        timeout = 120 if task == "apply" else 1000
        instance = f"{size}x{size}" if task == "life" else f"{size}-{strategy}" if task == "apply" else str(size)
        row = dict(phase=phase, benchmark=task, instance=instance, strategy=strategy, engine=engine,
                   workers=workers, repeat=repeat, timeout_sec=timeout, expected=expected, input_sha256=digest)
        key = self.key(row)
        if key in self.previous:
            previous = self.previous[key]
            if previous["input_sha256"] != digest:
                raise ValueError(f"Input changed for {key}")
            return previous
        folder = self.out / "logs" / phase / task / f"{instance}-{strategy}"
        folder.mkdir(parents=True, exist_ok=True)
        name = f"{engine}-{workers}-{repeat}"
        out, err = (folder / (name + suffix) for suffix in (".out", ".err"))
        command = list(map(str, command_for(self.args, task, size, engine, workers, path,
                                           folder / (name + ".steps.csv") if diagnostic else None)))
        code, wall, rss, expired = cold(command, out, err, timeout)
        status, detail = classify(code, expired, err.read_text())
        result = next((line.split()[1:] for line in out.read_text().splitlines() if line.startswith("RESULT ")), [])
        if status == "ok" and len(result) not in (10, 15):
            status, detail = "error", "missing or malformed result"
        if result:
            actual = int(result[0])
            row.update(count=actual, **dict(zip(RESULT, result[1:])))
            if expected is not None:
                valid = actual == expected or (task == "apply" and engine != GPU and
                                                abs(actual - expected) * (1 << 48) <= expected)
                if status == "ok" and not valid:
                    status, detail = "invalid_result", f"expected {expected}, got {actual}"
        row.update(status=status, detail=detail, wall_sec=f"{wall:.6f}", host_peak_kib=rss,
                   command=json.dumps(command), stdout=str(out.relative_to(self.out)), stderr=str(err.relative_to(self.out)))
        with self.path.open("a", newline="") as file:
            csv.DictWriter(file, FIELDS).writerow(row)
        self.previous[key] = row
        print(phase, task, instance, strategy, engine, workers, repeat, status, f"{wall:.3f}s",
              row.get("count", ""), detail, flush=True)
        return row

    def round(self, phase, task, size, strategy, configurations, repeats, diagnostic=False):
        rows = []
        for rep in range(1, repeats + 1):
            shift = (rep - 1) % len(configurations)
            order = configurations[shift:] + configurations[:shift]
            for engine, workers in order:
                rows.append(self.measure(phase, task, size, strategy, engine, workers, rep, diagnostic))
        return rows


def choose_workers(rows, metric):
    groups = defaultdict(list)
    for row in rows:
        groups[int(row["workers"])].append(row)
    def score(rows):
        success = [row for row in rows if row["status"] == "ok"]
        return -len(success), median(float(row[metric]) for row in success) if success else float("inf")
    scores = {worker: score(group) for worker, group in groups.items()}
    best = min(scores, key=scores.get)
    if all(score[0] == scores[best][0] and score[1] <= 1.05 * scores[best][1] for score in scores.values()):
        best = min(groups, key=lambda worker: (median(int(row["host_peak_kib"]) for row in groups[worker] if row["host_peak_kib"]), worker))
    return best


def select(campaign):
    trio = [(SERIAL, 1), (PARALLEL, 6), (GPU, 0)]
    smoke = []
    for task, size, strategy in (("fixture", 2, "exist"), ("queens", 8, "sequential"),
                                 ("life", 4, "standard"), ("apply", 80, "and")):
        smoke += campaign.round("validation", task, size, strategy, trio, 1)
    if any(row["status"] != "ok" for row in smoke):
        raise RuntimeError("Cross-engine validation failed. See validation logs.")

    strategy_rows = []
    for strategy in STRATEGIES:
        for size in (10, 13):
            strategy_rows += campaign.round("order-pilot", "queens", size, strategy, trio, 2)
            campaign.round("order-diagnostic", "queens", size, strategy, [(SERIAL, 1), (GPU, 0)], 1, True)
    scores = {}
    for strategy in STRATEGIES:
        ratios = []
        for engine in ENGINES:
            for size in ("10", "13"):
                values = [float(row["wall_sec"]) for row in strategy_rows if row["status"] == "ok"
                          and row["engine"] == engine and row["instance"] == size and row["strategy"] == strategy]
                baseline = [float(row["wall_sec"]) for row in strategy_rows if row["status"] == "ok"
                            and row["engine"] == engine and row["instance"] == size]
                ratios.append(median(values) / min(baseline) if values and baseline else 1000.0)
        scores[strategy] = sum(ratios) / len(ratios)
    strategy = min(scores, key=scores.get)
    workers = {}
    for task, size, cases in (("queens", 13, [strategy]), ("life", 4, ["standard"]), ("apply", 144, ["and", "or"])):
        samples = []
        for case in cases:
            samples += campaign.round("worker-pilot", task, size, case, [(PARALLEL, 1), (PARALLEL, 6)], 3)
        workers[task] = choose_workers(samples, "apply_ms" if task == "apply" else "wall_sec")

    apply_trio = [(SERIAL, 1), (PARALLEL, workers["apply"]), (GPU, 0)]
    viable = []
    for size in (80, 112, 144, 192, 224, 256, 280):
        results = []
        for case in ("and", "or"):
            results += campaign.round("scale-pilot", "apply", size, case, apply_trio, 1)
        if any(row["status"] != "ok" or float(row["wall_sec"]) > 105 for row in results):
            break
        viable.append(size)
        if len(viable) >= 3 and max(float(row["wall_sec"]) for row in results) >= 60:
            break
    sizes = viable if len(viable) <= 3 else [viable[0], viable[len(viable) // 2], viable[-1]]
    if not sizes:
        raise RuntimeError("No Apply scale passed the common pilot.")
    return dict(strategy=strategy, strategy_scores=scores, workers=workers, apply_sizes=sizes)


def provenance(args):
    def output(*command):
        return subprocess.check_output(command, text=True, cwd=ROOT).strip()
    return dict(
        git=output("git", "rev-parse", "HEAD"),
        submodules={lib: output("git", "-C", ROOT / f"libraries/{lib}", "rev-parse", "HEAD")
                    for lib in ("ndd", "ndd-parallel", "warpdd")},
        hardware=output("nvidia-smi", "--query-gpu=name,driver_version,memory.total", "--format=csv,noheader"),
        cpu=next(line.partition(":")[2].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
                 if line.startswith("model name")),
        java=subprocess.check_output([args.java / "bin/java", "-version"], text=True, stderr=subprocess.STDOUT).strip(),
        binaries={path.name: sha256(path.read_bytes()).hexdigest()
                  for path in sorted(args.bin.iterdir()) if path.is_file()},
        sources={path.name: sha256(path.read_bytes()).hexdigest()
                 for path in sorted(HERE.iterdir()) if path.is_file() and path.suffix in {".py", ".java", ".c", ".cpp", ".cu"}},
        repeats=args.repeats,
        field_width=4,
        timeout_sec={"queens": 1000, "life": 1000, "apply": 120},
    )


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--bin", type=Path, default=ROOT / ".build/bitset-comparison/bin")
    parser.add_argument("--prepared", type=Path, default=ROOT / ".build/ndd-performance")
    parser.add_argument("--java", type=Path, default=Path.home() /
                        ".cache/ndd-bench-tools/sysroot/usr/lib/jvm/java-17-openjdk-amd64")
    parser.add_argument("--out", type=Path, default=ROOT / "results/bitset-comparison")
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()
    campaign = Campaign(args)
    meta_path = args.out / "run.json"
    metadata = provenance(args)
    if meta_path.exists() and json.loads(meta_path.read_text())["environment"] != metadata:
        raise RuntimeError("Hardware, binaries or protocol changed. Select a fresh output directory.")
    choices = args.out / "selection.json"
    meta_path.write_text(json.dumps(dict(environment=metadata), indent=2) + "\n")
    selection = json.loads(choices.read_text()) if choices.exists() else select(campaign)
    choices.write_text(json.dumps(selection, indent=2) + "\n")
    print("FORMAL", json.dumps(selection), flush=True)
    cases = [("queens", n, selection["strategy"]) for n in range(8, 17)]
    cases += [("life", n, "standard") for n in (4, 5, 6)]
    cases += [("apply", n, op) for n in selection["apply_sizes"] for op in ("and", "or")]
    for task, size, strategy in cases:
        trio = [(SERIAL, 1), (PARALLEL, selection["workers"][task]), (GPU, 0)]
        campaign.round("formal", task, size, strategy, trio, args.repeats)
    print(f"COMPLETE {len(cases) * len(ENGINES) * args.repeats} formal samples", flush=True)


if __name__ == "__main__":
    main()
