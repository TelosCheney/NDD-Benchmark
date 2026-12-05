"""Run the N=15 extension without changing the N=8–14 campaign protocol."""
from argparse import ArgumentParser
import json
from pathlib import Path

from campaign import Campaign, ROOT
from expanded_gpu import Expanded


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "results/bdd-comparison")
    parser.add_argument("--cpu-root", type=Path, default=ROOT / ".build/bdd-comparison/cpu")
    parser.add_argument("--gpu", type=Path, default=ROOT / ".build/bdd-comparison/warpdd")
    parser.add_argument("--wide-gpu", type=Path, default=ROOT / ".build/bdd-comparison/wide-ids")
    args = parser.parse_args()
    args.memory_mib = 8192
    args.repeats = 3
    cpu = Campaign(args)
    args.gpu = args.wide_gpu
    args.wide_ids = True
    gpu = Expanded(args)
    sylvan_workers = json.loads((cpu.out / "selection.json").read_text())["queens"]

    task, size = "queens", 15
    # A pilot without export establishes whether the existing GPU capacity fits.
    gpu.measure("wide-ids-pilot", task, size, "WarpDD", 0, 1)
    engines = [(cpu, "CUDD", 1, ""), (cpu, "Sylvan", sylvan_workers, ""), (gpu, "WarpDD", 0, "wide-ids-")]
    for campaign, engine, workers, prefix in engines:
        campaign.measure(prefix + "validation", task, size, engine, workers, 1, observed=True)
    for repeat in (1, 2, 3):
        staged = engines[repeat-1:] + engines[:repeat-1]
        for campaign, engine, workers, prefix in staged:
            campaign.measure(prefix + "formal", task, size, engine, workers, repeat)


if __name__ == "__main__":
    main()
