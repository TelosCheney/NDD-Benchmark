"""Measure packed four-bit queue and collection profiles on the frozen input traces."""
from argparse import ArgumentParser
from collections import defaultdict
import csv
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE.parent))
from run import GPU, FIELDS, RESULT, classify, cold, sha256

M = 1 << 20
# Node, cache exponent, queue, pending, unique exponent, batch exponent,
# packed edge slots, packed scratch slots.
PILOT = {
    ("queens", 13): (8*M, 24, 2*M, 8*M, 24, 22, 32*M, 12*M),
    ("life", 4): (4*M, 23, M, 4*M, 23, 21, 16*M, 8*M),
}
EXPANDED = {
    ("queens", 14): (24*M, 26, 4*M, 16*M, 26, 23, 84*M, 24*M),
    ("queens", 15): (56*M, 27, 8*M, 32*M, 27, 24, 192*M, 48*M),
    ("queens", 16): (104*M, 27, 12*M, 48*M, 27, 24, 352*M, 80*M),
    ("life", 5): (40*M, 26, 4*M, 16*M, 26, 23, 224*M, 48*M),
    ("life", 6): (96*M, 27, 12*M, 48*M, 27, 24, 352*M, 80*M),
}


def run(args, phase, task, size, strategy, capacity, profile, repeat, expected):
    name = str(size) if task == "queens" else f"{size}x{size}"
    source = args.out / "inputs" / f"{task}-{size}-{strategy}.txt"
    folder = args.out / "logs" / phase / task / name
    folder.mkdir(parents=True, exist_ok=True)
    out, err = (folder / f"{profile}-{repeat}.{suffix}" for suffix in ("out", "err"))
    chunks = int(profile != "flat")
    interval = (3 if task == "queens" else 12) if profile == "gc" else 0
    divisor = 16 if phase == "gpu-queue" and task == "queens" else 8 if phase == "gpu-queue" else 4
    trigger = (capacity[0] // divisor) if interval else 0
    binary = args.bin / GPU_BINARY
    cubin = args.bin / "packed16.cubin"
    command = list(map(str, [binary, cubin, source, 63, *capacity, chunks, interval, trigger]))
    if phase == "gpu-order":
        command += [str(folder / f"{strategy}.steps.csv"), str(folder / f"{strategy}.layers.csv")]
    code, wall, rss, expired = cold(command, out, err, 1000)
    status, detail = classify(code, expired, err.read_text())
    output = next((line.split()[1:] for line in out.read_text().splitlines() if line.startswith("RESULT ")), [])
    row = dict(phase=phase, benchmark=task, instance=name, strategy=strategy, engine=GPU,
               workers=0, repeat=repeat, status=status, detail=detail, timeout_sec=1000, wall_sec=f"{wall:.6f}",
               host_peak_kib=rss, expected=expected, input_sha256=sha256(source.read_bytes()).hexdigest(),
               command=repr(command), stdout=str(out.relative_to(args.out)), stderr=str(err.relative_to(args.out)),
               profile=profile)
    if output:
        row.update(count=output[0], **dict(zip(RESULT, output[1:])))
        if len(output) >= len(RESULT) + 3:
            row.update(gc_ms=output[-2], recovered_nodes=output[-1])
        if expected and str(row["count"]) != str(expected):
            row.update(status="invalid_result", detail=f"expected {expected}, got {row['count']}")
    elif status == "ok":
        row.update(status="error", detail="missing result")
    print(phase, task, name, strategy, profile, repeat, row["status"], row["wall_sec"],
          row.get("count", ""), row["detail"], flush=True)
    return row


GPU_BINARY = "gpu_run"


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--bin", type=Path, default=ROOT / ".build/bitset-comparison/tuned")
    parser.add_argument("--out", type=Path, default=ROOT / "results/bitset-comparison")
    parser.add_argument("--only", choices=("queue", "boundary", "order"))
    args = parser.parse_args()
    with (args.out / "runs.csv").open() as file:
        base = list(csv.DictReader(file))
    manifest = args.out / "gpu-tuning.json"
    provenance = dict(
        binaries={name: sha256((args.bin / name).read_bytes()).hexdigest()
                  for name in (GPU_BINARY, "packed16.cubin")},
        sources={p.name: sha256(p.read_bytes()).hexdigest()
                 for p in sorted(HERE.iterdir()) if p.suffix in (".py", ".cuh")},
        queue_pilots={f"{task}-{size}": profile for (task, size), profile in PILOT.items()},
        expanded={f"{task}-{size}": profile for (task, size), profile in EXPANDED.items()},
    )
    if manifest.exists() and json.loads(manifest.read_text()) != json.loads(json.dumps(provenance)):
        raise RuntimeError("Tuned binaries or the tuning protocol changed.")
    manifest.write_text(json.dumps(provenance, indent=2) + "\n")
    existing = defaultdict(list)
    path = args.out / "gpu-tuning.csv"
    if path.exists():
        with path.open() as file:
            for row in csv.DictReader(file):
                existing[(row["phase"], row["benchmark"], row["instance"], row["strategy"], row["profile"])].append(row)
    write_header = not path.exists()
    with path.open("a", newline="") as file:
        writer = csv.DictWriter(file, (*FIELDS, "profile", "gc_ms", "recovered_nodes"))
        if write_header:
            writer.writeheader()

        def measure(phase, task, size, strategy, capacity, profile, repeat, expected):
            key = (phase, task, str(size) if task == "queens" else f"{size}x{size}", strategy, profile)
            for cached in existing[key]:
                if int(cached["repeat"]) == repeat:
                    return cached
            row = run(args, phase, task, size, strategy, capacity, profile, repeat, expected)
            existing[key].append(row)
            writer.writerow(row)
            file.flush()
            return row

        if args.only in (None, "queue"):
            for task, size, strategy, expected in (("queens", 13, "incremental", 73712),
                                                  ("life", 4, "standard", "0")):
                for repeat in (1, 2, 3):
                    profiles = ("flat", "chunked", "gc")
                    if repeat == 2:
                        profiles = profiles[::-1]
                    for profile in profiles:
                        measure("gpu-queue", task, size, strategy, PILOT[task, size], profile, repeat, expected)
        if args.only in (None, "order"):
            for strategy in ("sequential", "balanced", "incremental"):
                measure("gpu-order", "queens", 13, strategy, PILOT["queens", 13], "chunked", 1, 73712)
        if args.only in (None, "boundary"):
            for task, size in EXPANDED:
                name = str(size) if task == "queens" else f"{size}x{size}"
                old = [row for row in base if row["phase"] == "formal" and
                       row["benchmark"] == task and row["instance"] == name]
                if not old or any(row["engine"] == GPU and row["status"] == "ok" for row in old):
                    continue
                expected = next((row["expected"] or row["count"] for row in old if row["status"] == "ok"), "")
                strategy = old[0]["strategy"]
                capacity = EXPANDED[task, size]
                selected = None
                for profile in ("chunked", "gc"):
                    trial = measure("gpu-capacity-pilot", task, size, strategy, capacity, profile, 1, expected)
                    if trial["status"] == "ok":
                        selected = profile
                        break
                if selected is None:
                    continue
                for repeat in (1, 2, 3):
                    measure("gpu-boundary", task, size, strategy, capacity, selected, repeat, expected)


if __name__ == "__main__":
    main()
