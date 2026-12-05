"""Build the trace clients against the prepared CPU library archives."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import shlex
import subprocess

ROOT = Path(__file__).resolve().parents[2]


def build(engine, prepared, output, include_overlay=None):
    source = ROOT / "suite/native/bdd_trace.cpp"
    tree = prepared / f"native-benchmarks-{engine}"
    target = engine + "_bdd_trace"
    entry = next(row for row in json.loads((tree / "compile_commands.json").read_text())
                 if row["file"].endswith("/bdd_trace.cpp"))
    original = shlex.split(entry["command"])
    flags = [item.replace("/work", str(ROOT), 1) for item in original[1:original.index("-o")]]
    ninja = (tree / "build.ninja").read_text()
    link = re.search(rf"^build src/{target}:.*?^  LINK_LIBRARIES = ([^\n]+)", ninja, re.M | re.S)
    if not link:
        raise ValueError(f"Missing link inputs for {target}")
    binary = output / tree.name / "src" / target
    binary.parent.mkdir(parents=True, exist_ok=True)
    includes = ["-I" + str(include_overlay)] if include_overlay else []
    command = [original[0], *includes, *flags, str(source), *shlex.split(link[1]), "-o", str(binary)]
    subprocess.run(command, cwd=tree, check=True)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--prepared", type=Path, default=ROOT / ".build")
    parser.add_argument("--out", type=Path, default=ROOT / ".build/bdd-comparison/cpu")
    args = parser.parse_args()
    with ThreadPoolExecutor() as pool:
        list(pool.map(lambda engine: build(engine, args.prepared, args.out), ("cudd", "sylvan")))
