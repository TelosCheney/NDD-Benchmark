"""Retry N=15 with a larger Lace task deque and the same Sylvan BDD engine."""
from argparse import ArgumentParser
import json
from pathlib import Path

from build_cpu import build
from campaign import Campaign, ROOT
from run_bdd_trace import sha256

DEQUE = 1 << 22


class SylvanRecovery(Campaign):
    def verify_equivalence(self, folder, phase, task, instance, final, order, timeout):
        super().verify_equivalence(folder, "validation", task, instance, final, order, timeout)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "results/bdd-comparison")
    parser.add_argument("--cpu-root", type=Path, default=ROOT / ".build/bdd-comparison/cpu")
    parser.add_argument("--gpu", type=Path, default=ROOT / ".build/bdd-comparison/warpdd")
    parser.add_argument("--prepared", type=Path, default=ROOT / ".build")
    parser.add_argument("--build", type=Path, default=ROOT / ".build/bdd-comparison/sylvan-deque")
    args = parser.parse_args()
    args.memory_mib = 8192
    args.repeats = 3
    campaign = SylvanRecovery(args)
    first = campaign.rows.get(("validation", "queens", "15", "Sylvan", "6", "1"), {})
    if "Task stack overflow" not in first.get("detail", ""):
        return

    relative = Path("backends/native/sylvan/adapter.h")
    source = (ROOT / relative).read_text()
    anchor = "lace_start(threads, 1000000);"
    if source.count(anchor) != 1:
        raise ValueError("The Sylvan adapter's Lace deque initialization changed")
    include = args.build / "include"
    header = include / relative
    header.parent.mkdir(parents=True, exist_ok=True)
    header.write_text(source.replace(anchor, f"lace_start(threads, {DEQUE});"))
    build("sylvan", args.prepared, args.build, include)
    binary = args.build / "native-benchmarks-sylvan/src/sylvan_bdd_trace"
    (campaign.out / "queens15-sylvan-recheck.json").write_text(
        json.dumps({"deque_entries_per_worker": DEQUE, "binary": str(binary),
                    "sha256": sha256(binary), "adapter_sha256": sha256(header)}, indent=2) + "\n")
    campaign.cpu["Sylvan"] = binary
    task, size, engine, workers = "queens", 15, "Sylvan", 6
    verified = campaign.measure("sylvan-deque-validation", task, size, engine, workers, 1, observed=True)
    if verified["status"] == "ok":
        for repeat in (1, 2, 3):
            campaign.measure("sylvan-deque-formal", task, size, engine, workers, repeat)


if __name__ == "__main__":
    main()
