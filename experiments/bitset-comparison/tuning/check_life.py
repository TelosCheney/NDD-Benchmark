"""Try the independent legacy CUDD Life implementation on the square grids."""
from argparse import ArgumentParser
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE.parent))
from run import cold

parser = ArgumentParser(description=__doc__)
parser.add_argument("--out", type=Path, default=ROOT / "results/bitset-comparison")
parser.add_argument("--timeout", type=int, default=120)
args = parser.parse_args()
folder = args.out / "independent-life"
folder.mkdir(exist_ok=True)
binary = ROOT / ".build/native-benchmarks-cudd/src/cudd_game-of-life_bcdd"
rows = []
for size in (4, 5, 6):
    out = folder / f"{size}x{size}.json"
    err = folder / f"{size}x{size}.err"
    command = [binary, "-M", "10240", "-n", str(size), "-n", str(size), "-s", "none"]
    code, wall, rss, expired = cold(command, out, err, args.timeout)
    count = None
    if not code:
        data = json.loads(out.read_text())
        count = data["benchmark"]["satcount"]["result"]
    row = dict(size=f"{size}x{size}", status="ok" if not code else "timeout" if expired else "error",
               count=count, wall_sec=round(wall, 6), peak_rss_kib=rss,
               timeout_sec=args.timeout, command=list(map(str, command)))
    rows.append(row)
    print(row, flush=True)
    (folder / "summary.json").write_text(json.dumps(rows, indent=2) + "\n")
