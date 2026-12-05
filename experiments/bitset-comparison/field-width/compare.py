"""Compare paired GPU field widths with a shared arena budget per workload."""
from argparse import ArgumentParser
import csv
from hashlib import sha256
from pathlib import Path
import subprocess
import sys

from repack import repack

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE.parent))
from run import cold, classify

WORK = ROOT / ".build/bitset-comparison/field-width"
BASE = ROOT / "results/bitset-comparison"
OUT = BASE / "field-width"
OUT.mkdir(exist_ok=True)
M = 1 << 20
CASES = {"queens-14-incremental": 365596, "queens-15-incremental": 2279184}
with (BASE/"runs.csv").open() as f:
    for row in csv.DictReader(f):
        if row["phase"] == "formal" and row["benchmark"] == "apply":
            CASES["apply-"+row["instance"]] = int(row["expected"])
with (BASE/"apply-extension.csv").open() as f:
    for row in csv.DictReader(f):
        if row["phase"] == "apply-extension":
            CASES["apply-"+row["instance"]] = int(row["expected"])

def capacity(name, width):
    if name.startswith("queens-14"):
        n, cache, q, pending, unique, batch, edge, scratch = (24*M, 26, 4*M, 16*M, 26, 23, 84*M, 24*M)
    elif name.startswith("queens-15"):
        n, cache, q, pending, unique, batch, edge, scratch = (56*M, 27, 8*M, 32*M, 27, 24, 192*M, 48*M)
    else:
        scale = int(name.split("-")[1])
        growth = 0 if scale <= 80 else 1 if scale <= 144 else 2
        n, cache, q, pending, unique, batch, edge, scratch = (M<<growth, 21+growth, M//4,
            M<<growth, 21+growth, 19, (16*M)<<growth, (16*M)<<growth)
    edge_bytes = 40 if width == 8 else 8
    return n, cache, q, pending, unique, batch, edge*8//edge_bytes, scratch*8//edge_bytes

def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--width", type=int, choices=(5, 8), default=8)
    args = parser.parse_args()
    alternate_width = args.width
    build = WORK/"five" if alternate_width == 5 else WORK
    output = OUT/"five-bit" if alternate_width == 5 else OUT
    output.mkdir(exist_ok=True)
    columns = ("case", "width", "repeat", "status", "count", "expected", "wall_sec", "host_rss_kib",
               "apply_ms", "allocated_bytes", "nodes", "edges", "scratch_edges", "peak_queue", "peak_pending",
               "detail", "input_sha256", "command")
    with (output/"runs.csv").open("w", newline="") as file:
        writer = csv.DictWriter(file, columns)
        writer.writeheader()
        for name, expected in CASES.items():
            paths = {4: BASE/"inputs"/(name+".txt"), alternate_width: build/f"{name}-{alternate_width}.txt"}
            if alternate_width == 5:
                subprocess.run([build/"repack", paths[4], paths[5]], check=True)
            else:
                repack(paths[4], paths[8])
            hashes = {w: sha256(path.read_bytes()).hexdigest() for w, path in paths.items()}
            apply = name.startswith("apply-")
            scale = int(name.split("-")[1]) if apply else 63
            for repeat in (1, 2, 3):
                for width in ((4, alternate_width) if repeat % 2 else (alternate_width, 4)):
                    stem = output/f"{name}-w{width}-{repeat}"
                    stdout, stderr = stem.with_suffix(".out"), stem.with_suffix(".err")
                    cubin = (build if width == 5 else WORK)/f"domain{1<<width}.cubin"
                    command = list(map(str, ["env", f"BITSET_FIELD_WIDTH={width}", build/"gpu_run",
                        cubin, paths[width], scale, *capacity(name, width), 1, 0, 0]))
                    code, wall, rss, expired = cold(command, stdout, stderr, 120 if apply else 1000)
                    status, detail = classify(code, expired, stderr.read_text())
                    result = next((line.split()[1:] for line in stdout.read_text().splitlines()
                                   if line.startswith("RESULT ")), [])
                    row = dict(case=name,width=width,repeat=repeat,status=status,expected=expected,
                               wall_sec=wall,host_rss_kib=rss,detail=detail,input_sha256=hashes[width],
                               command=repr(command))
                    if result:
                        row.update(count=result[0],apply_ms=result[3],allocated_bytes=result[10],
                                   nodes=result[6],edges=result[11],scratch_edges=result[12],
                                   peak_queue=result[13],peak_pending=result[14])
                        if int(result[0]) != expected:
                            row.update(status="invalid_result",detail="unexpected model count")
                    elif status=="ok":
                        row.update(status="error",detail="missing result")
                    writer.writerow(row)
                    file.flush()
                    print(name,width,repeat,row["status"],f"{wall:.3f}s",row["detail"],flush=True)

if __name__ == "__main__":
    main()
