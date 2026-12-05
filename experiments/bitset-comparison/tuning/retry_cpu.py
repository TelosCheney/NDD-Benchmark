"""Check whether a larger shared host-memory budget resolves capacity failures."""
from argparse import ArgumentParser
from collections import defaultdict
import csv
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE.parent))
from run import FIELDS, RESULT, GPU, SERIAL, classify, cold

parser = ArgumentParser(description=__doc__)
parser.add_argument("--out", type=Path, default=ROOT / "results/bitset-comparison")
args = parser.parse_args()
reference = args.out / "independent-life/summary.json"
life_counts = {row["size"]: str(row["count"]) for row in json.loads(reference.read_text())
               if row["status"] == "ok"} if reference.exists() else {}
rows = defaultdict(list)
with (args.out / "runs.csv").open() as file:
    for row in csv.DictReader(file):
        if row["phase"] == "formal" and row["benchmark"] != "apply" and row["engine"] != GPU:
            rows[row["benchmark"], row["instance"], row["engine"]].append(row)

limits = args.out / "cpu-capacity.csv"
history = set()
if limits.exists():
    with limits.open() as file:
        history = {(r["benchmark"], r["instance"], r["engine"], r["phase"], r["repeat"])
                   for r in csv.DictReader(file)}
with limits.open("a", newline="") as file:
    writer = csv.DictWriter(file, (*FIELDS, "profile"))
    if not history:
        writer.writeheader()
    for (task, instance, engine), samples in rows.items():
        if not all(row["status"] == "host_memory_limit" for row in samples):
            continue
        base = samples[0]
        command = json.loads(base["command"])
        if engine == SERIAL:
            command[1] = "-Xmx18g"
            command[-2] = "105000000"
        else:
            command[3] = "18432"
        folder = args.out / "logs" / "cpu-capacity" / task / instance
        folder.mkdir(parents=True, exist_ok=True)
        for repeat in range(4):
            phase = "cpu-capacity-pilot" if repeat == 0 else "cpu-capacity"
            identity = task, instance, engine, phase, str(repeat or 1)
            if identity in history:
                continue
            stem = folder / f"{engine}-{phase}-{repeat or 1}"
            out, err = stem.with_suffix(".out"), stem.with_suffix(".err")
            code, wall, rss, expired = cold(command, out, err, 1000)
            status, detail = classify(code, expired, err.read_text())
            row = {field: base[field] for field in ("benchmark", "instance", "strategy", "workers", "expected",
                                                    "input_sha256")}
            if task == "life" and not row["expected"]:
                row["expected"] = life_counts.get(instance, "")
            row.update(phase=phase, engine=engine, repeat=repeat or 1, timeout_sec=1000, status=status,
                       detail=detail, wall_sec=f"{wall:.6f}", host_peak_kib=rss, command=json.dumps(command),
                       stdout=str(out.relative_to(args.out)), stderr=str(err.relative_to(args.out)),
                       profile="host-18GiB")
            data = next((line.split()[1:] for line in out.read_text().splitlines() if line.startswith("RESULT ")), [])
            if data:
                row.update(count=data[0], **dict(zip(RESULT, data[1:])))
                if row["expected"] and row["count"] != row["expected"]:
                    row.update(status="invalid_result", detail=f"expected {row['expected']}, got {row['count']}")
            elif status == "ok":
                row.update(status="error", detail="missing result")
            writer.writerow(row)
            file.flush()
            print(phase, task, instance, engine, repeat or 1, row["status"], row["wall_sec"], row["detail"], flush=True)
            if repeat == 0 and row["status"] != "ok":
                break
