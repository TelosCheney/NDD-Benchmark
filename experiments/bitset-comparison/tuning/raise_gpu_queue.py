"""Try a larger per-field queue within the measured GPU memory budget."""
from argparse import ArgumentParser
import csv
import json
from pathlib import Path

from sample import FIELDS, M, ROOT, run

CAPACITY = {
    ("queens", 16): (104*M, 27, 32*M, 80*M, 27, 26, 352*M, 112*M),
    ("life", 5): (64*M, 27, 16*M, 48*M, 27, 25, 256*M, 80*M),
    ("life", 6): (96*M, 27, 32*M, 80*M, 27, 26, 352*M, 112*M),
}
EDGE_CAPACITY = {
    ("queens", 16): (104*M, 27, 32*M, 96*M, 27, 26, 352*M, 192*M),
    ("life", 5): (64*M, 27, 24*M, 96*M, 27, 26, 384*M, 192*M),
    ("life", 6): (96*M, 27, 32*M, 96*M, 27, 26, 352*M, 192*M),
}


def read(path):
    with path.open() as file:
        return list(csv.DictReader(file))


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--bin", type=Path, default=ROOT / ".build/bitset-comparison/tuned")
    parser.add_argument("--out", type=Path, default=ROOT / "results/bitset-comparison")
    parser.add_argument("--edges", action="store_true")
    args = parser.parse_args()
    base = read(args.out / "runs.csv")
    prefix = "gpu-edge-recheck" if args.edges else "gpu-queue-recheck"
    trials = read(args.out / ("gpu-queue-recheck.csv" if args.edges else "gpu-tuning.csv"))
    reference = args.out / "independent-life/summary.json"
    life_counts = {row["size"]: str(row["count"]) for row in json.loads(reference.read_text())
                   if row["status"] == "ok"} if reference.exists() else {}
    path = args.out / f"{prefix}.csv"
    history = read(path) if path.exists() else []
    with path.open("a", newline="") as file:
        writer = csv.DictWriter(file, (*FIELDS, "profile", "gc_ms", "recovered_nodes"))
        if not history:
            writer.writeheader()

        def measure(phase, task, size, strategy, caps, profile, repeat, expected):
            name = str(size) if task == "queens" else f"{size}x{size}"
            for cached in history:
                if (cached["phase"], cached["benchmark"], cached["instance"], cached["profile"],
                    int(cached["repeat"])) == (phase, task, name, profile, repeat):
                    return cached
            row = run(args, phase, task, size, strategy, caps, profile, repeat, expected)
            writer.writerow(row)
            file.flush()
            return row

        reason = "edges/pending" if args.edges else "queue"
        for (task, size), caps in (EDGE_CAPACITY if args.edges else CAPACITY).items():
            name = str(size) if task == "queens" else f"{size}x{size}"
            old = [row for row in trials if row["instance"] == name and row["benchmark"] == task]
            if not old or any(row["status"] == "ok" for row in old):
                continue
            if not any(row["status"] == "arena_capacity" and reason in row["detail"] for row in old):
                continue
            source = next(row for row in base if row["instance"] == name and row["benchmark"] == task)
            expected = source["expected"] or life_counts.get(name, "")
            for profile in ("chunked", "gc"):
                trial = measure(prefix + "-pilot", task, size, source["strategy"], caps,
                                profile, 1, expected)
                if trial["status"] == "ok":
                    for repeat in (1, 2, 3):
                        measure(prefix, task, size, source["strategy"], caps,
                                profile, repeat, expected)
                    break


if __name__ == "__main__":
    main()
