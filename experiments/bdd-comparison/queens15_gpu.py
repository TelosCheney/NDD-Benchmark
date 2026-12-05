"""Recover N=15 GPU capacity using the same variable order and trace."""
from argparse import ArgumentParser
import csv
import json
from pathlib import Path

from campaign import FIELDS, ROOT
from expanded_gpu import Expanded, build
from run_bdd_trace import sha256


class Recovery(Expanded):
    def __init__(self, args, profile):
        # Use one ledger for both resource profiles, preserving the wide-ids baseline.
        self.args = args
        self.profile = profile
        self.out = args.out.resolve()
        self.cases = {}
        self.rows = {}
        self.raw = self.out / "queens15-gpu-rechecks.csv"
        if self.raw.exists():
            with self.raw.open() as file:
                self.rows = {self.key(row): row for row in csv.DictReader(file)}
        else:
            with self.raw.open("w", newline="") as file:
                csv.DictWriter(file, FIELDS).writeheader()
        self.cpu = {"CUDD": args.cpu_root / "native-benchmarks-cudd/src/cudd_bdd_trace"}

    def command(self, task, size, engine, workers, trace, folder):
        command = super().command(task, size, engine, workers, trace, folder)
        if self.profile == "wide27":
            command += ["--node-capacity", 1<<26, "--unique-capacity", 1<<27, "--cache-capacity", 1<<27]
        elif self.profile == "wide28":
            command += ["--node-capacity", 112<<20, "--unique-capacity", 1<<28, "--cache-capacity", 1<<27]
        elif self.profile in ("wide28-gc", "wide28-gc-queue"):
            command += ["--node-capacity", 112<<20, "--unique-capacity", 1<<27, "--cache-capacity", 1<<28,
                        "--gc-interval", 15]
            if trace.name == "observed.trace":
                command = ["env", "WARPDD_TRACE_PROGRESS=1", *command]
        queue = 13<<20 if self.profile == "wide28-gc-queue" else 1<<23
        return command + ["--queue-capacity", queue]


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "results/bdd-comparison")
    parser.add_argument("--cpu-root", type=Path, default=ROOT / ".build/bdd-comparison/cpu")
    parser.add_argument("--wide26", type=Path, default=ROOT / ".build/bdd-comparison/wide-ids")
    parser.add_argument("--wide27", type=Path, default=ROOT / ".build/bdd-comparison/wide27")
    parser.add_argument("--wide28", type=Path, default=ROOT / ".build/bdd-comparison/wide28")
    parser.add_argument("--wide28-gc", type=Path, default=ROOT / ".build/bdd-comparison/wide28-gc")
    parser.add_argument("--cuda", type=Path, required=True)
    parser.add_argument("--nvrtc", type=Path, required=True)
    parser.add_argument("--library", type=Path, required=True)
    parser.add_argument("--device-include", type=Path, required=True)
    args = parser.parse_args()
    args.wide_ids = True
    args.memory_mib = 8192
    with (args.out / "wide-ids.csv").open() as file:
        cases = [row for row in csv.DictReader(file) if row["phase"] == "wide-ids-validation"
                 and row["benchmark"] == "queens" and row["instance"] == "15"]
    if not cases or cases[-1]["status"] != "arena_capacity":
        return
    notes = args.out / "queens15-gpu-rechecks.json"
    provenance = json.loads(notes.read_text()) if notes.exists() else {}
    for profile, binary, bits in (("wide-ids-queue", args.wide26, 26), ("wide27", args.wide27, 27),
                                  ("wide28", args.wide28, 28), ("wide28-gc", args.wide28_gc, 28),
                                  ("wide28-gc-queue", args.wide28_gc, 28)):
        args.gpu = binary
        if bits > 26 and profile not in provenance and profile != "wide28-gc-queue":
            build(args.wide26, binary, args.cuda, args.nvrtc, args.library, True,
                  args.device_include, edge_bits=bits)
        actual = {name: sha256(binary / name) for name in ("bench", "robdd.cubin")}
        if provenance.get(profile, actual) != actual:
            raise ValueError(f"GPU build changed for {profile}")
        provenance[profile] = actual
        notes.write_text(json.dumps(provenance, indent=2) + "\n")
        campaign = Recovery(args, profile)
        validated = campaign.measure(profile + "-validation", "queens", 15, "WarpDD", 0, 1, observed=True)
        if validated["status"] == "ok":
            for repeat in (1, 2, 3):
                campaign.measure(profile + "-formal", "queens", 15, "WarpDD", 0, repeat)
            break
        if validated["status"] != "arena_capacity" and profile != "wide28":
            break


if __name__ == "__main__":
    main()
