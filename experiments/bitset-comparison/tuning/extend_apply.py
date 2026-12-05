"""Use the faster sparse GPU arena to probe a larger common Apply instance."""
from argparse import ArgumentParser
import csv
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE.parent))
from run import ENGINES, FIELDS, GPU, PARALLEL, RESULT, classify, cold, command_for
from inputs import apply_pair

M = 1 << 20
CAPACITIES = {
    256: (4*M, 23, M//8, 4*M, 23, 18, 64*M, 64*M),
    320: (8*M, 24, M//4, 8*M, 24, 19, 160*M, 160*M),
    384: (16*M, 25, M//2, 16*M, 25, 20, 288*M, 288*M),
    448: (32*M, 26, M, 32*M, 26, 21, 448*M, 448*M),
}


def run(args, task, size, kind, engine, workers, repeat, digest, expected):
    folder = args.out / "logs" / task / "apply" / f"{size}-{kind}"
    folder.mkdir(parents=True, exist_ok=True)
    label = f"{engine}-{workers}-{repeat}"
    stdout, stderr = (folder / (label + suffix) for suffix in (".out", ".err"))
    source = args.out / f"inputs/apply-{size}-{kind}.txt"
    if engine == GPU:
        command = [args.tuned / "gpu_run", args.tuned / "packed16.cubin", source, size,
                   *CAPACITIES[size], 1, 0, 0]
    else:
        command = command_for(args, "apply", size, engine, workers, source, None)
    command = list(map(str, command))
    code, wall, rss, expired = cold(command, stdout, stderr, 120)
    status, detail = classify(code, expired, stderr.read_text())
    row = dict(phase=task, benchmark="apply", instance=f"{size}-{kind}", strategy=kind,
               engine=engine, workers=workers, repeat=repeat, status=status, detail=detail, timeout_sec=120,
               wall_sec=f"{wall:.6f}", host_peak_kib=rss, expected=expected, input_sha256=digest,
               command=json.dumps(command), stdout=str(stdout.relative_to(args.out)),
               stderr=str(stderr.relative_to(args.out)), profile="chunked" if engine == GPU else "primary")
    result = next((line.split()[1:] for line in stdout.read_text().splitlines() if line.startswith("RESULT ")), [])
    if result:
        count = int(result[0])
        row.update(count=count, **dict(zip(RESULT, result[1:])))
        valid = count == expected or (engine != GPU and abs(count - expected) * (1 << 48) <= expected)
        if status == "ok" and not valid:
            row.update(status="invalid_result", detail=f"expected {expected}, got {count}")
    elif status == "ok":
        row.update(status="error", detail="missing result")
    print(task, kind, size, engine, repeat, row["status"], row["wall_sec"], row["detail"], flush=True)
    return row


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--bin", type=Path, default=ROOT / ".build/bitset-comparison/bin")
    parser.add_argument("--tuned", type=Path, default=ROOT / ".build/bitset-comparison/tuned")
    parser.add_argument("--prepared", type=Path, default=ROOT / ".build/ndd-performance")
    parser.add_argument("--java", type=Path, default=Path.home() /
                        ".cache/ndd-bench-tools/sysroot/usr/lib/jvm/java-17-openjdk-amd64")
    parser.add_argument("--out", type=Path, default=ROOT / "results/bitset-comparison")
    args = parser.parse_args()
    selected = json.loads((args.out / "selection.json").read_text())
    workers = dict(zip(ENGINES, (1, selected["workers"]["apply"], 0), strict=True))
    output = args.out / "apply-extension.csv"
    previous = {}
    if output.exists():
        with output.open() as file:
            for row in csv.DictReader(file):
                previous[(row["phase"], row["instance"], row["engine"], int(row["repeat"]))] = row
    with output.open("a", newline="") as file:
        writer = csv.DictWriter(file, (*FIELDS, "profile"))
        if not previous:
            writer.writeheader()
        fixtures = {}

        def drive(phase, size, kind, engine, repeat):
            if (size, kind) not in fixtures:
                path = args.out / f"inputs/apply-{size}-{kind}.txt"
                program, expected = apply_pair(size, kind, args.out / "inputs")
                program.write(path)
                fixtures[size, kind] = sha256(path.read_bytes()).hexdigest(), expected
            digest, expected = fixtures[size, kind]
            key = phase, f"{size}-{kind}", engine, repeat
            if key in previous:
                row = previous[key]
                if row["input_sha256"] != digest:
                    raise ValueError(f"Extended Apply input changed: {key}")
                return row
            row = run(args, phase, size, kind, engine, workers[engine], repeat, digest, expected)
            writer.writerow(row)
            file.flush()
            return row

        largest = None
        for size in CAPACITIES:
            rows = [drive("apply-extension-pilot", size, kind, engine, 1)
                    for kind in ("and", "or") for engine in (GPU, PARALLEL, "NDD")]
            if any(row["status"] != "ok" or float(row["wall_sec"]) > 105 for row in rows):
                break
            largest = size
            if max(float(row["wall_sec"]) for row in rows) >= 60:
                break
        if largest:
            for kind in ("and", "or"):
                for repeat in (1, 2, 3):
                    offset = repeat - 1
                    for engine in ENGINES[offset:] + ENGINES[:offset]:
                        drive("apply-extension", largest, kind, engine, repeat)


if __name__ == "__main__":
    main()
