#!/usr/bin/env python3
"""Run a serial, restartable single-pass FMCAD Apply coverage sweep."""

import argparse
import csv
import json
import subprocess
import sys
import time
from pathlib import Path

from run_bdd_trace import CPU, BENCHMARK, dump, sha256


def configuration(args, manifests):
    runner = Path(__file__).with_name("run_bdd_trace.py")
    binaries = [args.gpu_build / file for file in ("bench", "robdd.cubin")]
    binaries.extend(BENCHMARK / ".build" / f"native-benchmarks-{backend}" / "src" / f"{backend}_bdd_trace"
                    for backend in CPU)
    return {
        "runner_sha256": sha256(runner), "campaign_sha256": sha256(Path(__file__)),
        "binaries": {str(path): sha256(path) for path in binaries},
        "inputs": {path.name: sha256(path) for path in manifests},
        "backends": [*CPU, "robdd-complemented"], "timeout_s": args.timeout,
        "repeats": 1, "schedule": "grid", "compact_support": True, "large_arena": True,
        "sylvan_workers": 6, "memory_mib": 2048,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifests", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--gpu-build", required=True, type=Path)
    parser.add_argument("--timeout", required=True, type=float)
    args = parser.parse_args()
    args.gpu_build = args.gpu_build.resolve()
    args.output = args.output.resolve()
    manifests = sorted(args.manifests.resolve().glob("fmcad-1m-*.json"))
    if len(manifests) != 424 or args.timeout <= 0:
        parser.error("the sweep requires all 424 manifests and a positive timeout")
    args.output.mkdir(parents=True, exist_ok=True)
    config_path = args.output / "sweep.json"
    config = configuration(args, manifests)
    if config_path.exists():
        if json.loads(config_path.read_text()) != config:
            parser.error("the frozen sweep configuration has changed")
    else:
        dump(config_path, config)
    runner = Path(__file__).with_name("run_bdd_trace.py")
    control = args.output / "pause"
    errors = 0
    for index, manifest in enumerate(manifests, 1):
        destination = args.output / manifest.stem
        if (destination / "summary.csv").exists():
            continue
        while control.exists():
            time.sleep(1)
        command = [sys.executable, str(runner), str(manifest), *config["backends"],
                   "--gpu-build", str(args.gpu_build), "--timeout", str(args.timeout),
                   "--compact-support", "--large-arena", "--output", str(destination)]
        completed = subprocess.run(command)
        if not (destination / "summary.csv").exists():
            errors += 1
            print(index, manifest.stem, "runner_error", completed.returncode, flush=True)
            continue
        with (destination / "summary.csv").open() as stream:
            coverage = sum(int(row["verified"]) for row in csv.DictReader(stream))
        print(index, manifest.stem, coverage, flush=True)
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
