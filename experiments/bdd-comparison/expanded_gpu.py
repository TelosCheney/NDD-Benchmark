"""Expose capacities of the standalone WarpDD CLI and remeasure failed cells."""
from argparse import ArgumentParser
from pathlib import Path
import shutil
import subprocess
import os
import csv

from campaign import Campaign, APPLY_SIZES, ENGINES, ROOT
import json


def build(prepared, dest, cuda, nvrtc, library, wide_ids, device_include, edge_bits=26):
    source = ROOT / "libraries/warpdd-bdd/ndd-gpu/robdd"
    patched = dest / "source"
    patched.mkdir(parents=True, exist_ok=True)
    for name in ("bench.cpp", "trace.h", "session.h", "layout.h", "self_check.h", "bdd_trace.h", "libbdd_parser.h", "apply.cu"):
        shutil.copyfile(source / name, patched / name)
    trace = patched / "trace.h"
    text = trace.read_text()
    old = 'option=="--queue-capacity") && i+1<argc'
    new = ('option=="--queue-capacity" || option=="--node-capacity" || '
           'option=="--unique-capacity" || option=="--cache-capacity") && i+1<argc')
    assignment = "            else queue_capacity=Id(value);"
    assert text.count(old) == text.count(assignment) == 1
    text = text.replace(old, new).replace(assignment, '''
            else if (option=="--node-capacity") limits.nodes=Id(value);
            else if (option=="--unique-capacity") limits.unique=Id(value);
            else if (option=="--cache-capacity") limits.cache=Id(value);
            else queue_capacity=Id(value);'''.lstrip("\n"))
    if edge_bits == 28:
        text = text.replace('        record(op,1,applied);', '        record(op,1,applied);\n'
                            '        if (std::getenv("WARPDD_TRACE_PROGRESS")) timings.flush();')
    trace.write_text(text)
    if wide_ids:
        layout = patched / "layout.h"
        contents = layout.read_text().replace("EdgeBits = 24", f"EdgeBits = {edge_bits}")
        if edge_bits == 27:
            # A 64-bit unique key reserves 54 bits for two edges and ten for the level tag.
            contents = contents.replace("MaxLevels = 1024", "MaxLevels = 512").replace("AbiVersion = 5", "AbiVersion = 6")
        elif edge_bits == 28:
            # The one-based level tag must still fit in the remaining eight key bits.
            contents = contents.replace("MaxLevels = 1024", "MaxLevels = 255").replace("AbiVersion = 5", "AbiVersion = 7")
        layout.write_text(contents)
    subprocess.run(["g++", "-std=c++17", "-O3", patched / "bench.cpp", "-I"+str(cuda), "-I"+str(nvrtc),
                    "-L/usr/lib/wsl/lib", "-lcuda", library, "-Wl,-rpath,"+str(library.parent), "-o", dest / "bench"],
                   check=True)
    if wide_ids:
        env = {**os.environ, "NDD_CUDA_DEVICE_INCLUDE": str(device_include)}
        subprocess.run([dest / "bench", "compile-robdd", patched, dest / "robdd.cubin"], env=env, check=True)
    else:
        shutil.copyfile(prepared / "robdd.cubin", dest / "robdd.cubin")


class Expanded(Campaign):
    def __init__(self, args):
        self.args = args
        self.out = args.out.resolve()
        self.cases = {}
        self.rows = {}
        self.raw = self.out / ("wide-ids.csv" if args.wide_ids else "expanded.csv")
        if self.raw.exists():
            with self.raw.open() as stream:
                self.rows = {self.key(row): row for row in csv.DictReader(stream)}
        else:
            from campaign import FIELDS
            with self.raw.open("w", newline="") as stream:
                csv.DictWriter(stream, FIELDS).writeheader()
        self.cpu = {"CUDD": args.cpu_root / "native-benchmarks-cudd/src/cudd_bdd_trace"}

    def command(self, task, size, engine, workers, trace, folder):
        command = super().command(task, size, engine, workers, trace, folder)
        if self.args.wide_ids:
            nodes, unique, cache, queue = 1<<25, 1<<26, 1<<26, 1<<21
        else:
            nodes, unique, cache, queue = 1<<23, 1<<24, 1<<25, 1<<20
        return command + ["--node-capacity", nodes, "--unique-capacity", unique, "--cache-capacity", cache,
                          "--queue-capacity", queue]

    def verify_equivalence(self, folder, phase, task, instance, final, order, timeout):
        super().verify_equivalence(folder, "validation", task, instance, final, order, timeout)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "results/bdd-comparison")
    parser.add_argument("--prepared", type=Path, default=ROOT / ".build/bdd-comparison/warpdd")
    parser.add_argument("--gpu", type=Path, default=ROOT / ".build/bdd-comparison/expanded")
    parser.add_argument("--cpu-root", type=Path, default=ROOT / ".build/bdd-comparison/cpu")
    parser.add_argument("--cuda", type=Path, required=True)
    parser.add_argument("--nvrtc", type=Path, required=True)
    parser.add_argument("--library", type=Path, required=True)
    parser.add_argument("--device-include", type=Path)
    parser.add_argument("--wide-ids", action="store_true")
    args = parser.parse_args()
    args.memory_mib = 8192
    if args.wide_ids and not args.device_include:
        parser.error("--wide-ids requires --device-include")
    prefix = "wide-ids" if args.wide_ids else "expanded"
    source, phase = ("expanded.csv", "expanded-validation") if args.wide_ids else ("runs.csv", "validation")
    with (args.out / source).open() as stream:
        failed = {r["instance"] for r in csv.DictReader(stream)
                  if r["phase"] == phase and r["engine"] == ENGINES[-1] and r["status"] == "arena_capacity"}
    if not failed:
        return
    build(args.prepared, args.gpu, args.cuda, args.nvrtc, args.library, args.wide_ids, args.device_include)
    from run_bdd_trace import sha256
    (args.out / (prefix + ".json")).write_text(json.dumps(
        {name: sha256(args.gpu / name) for name in ("bench", "robdd.cubin")}, indent=2) + "\n")
    campaign = Expanded(args)
    cases = [("queens", n, "", str(n)) for n in range(8, 15)]
    cases += [("apply", n, op, f"{n}-{op}") for n in APPLY_SIZES for op in ("and", "or")]
    for task, size, op, instance in cases:
        if instance not in failed:
            continue
        first = campaign.measure(prefix + "-validation", task, size, ENGINES[-1], 0, 1, op, True)
        if first["status"] == "ok":
            for repeat in (1, 2, 3):
                campaign.measure(prefix + "-formal", task, size, ENGINES[-1], 0, repeat, op)


if __name__ == "__main__":
    main()
