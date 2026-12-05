#!/usr/bin/env python3
"""Summarize one frozen FMCAD sweep, including censored and failed attempts."""

import argparse
from collections import Counter, defaultdict
import csv
import json
import math
from pathlib import Path
import re
import statistics

from run_bdd_trace import dump
from summarize_bdd_campaign import CPU, VERIFIED


GPU = "robdd-complemented"


def csv_rows(path):
    with path.open(newline="") as stream:
        return list(csv.DictReader(stream))


def outcome(case, row):
    if row["correctness"] in VERIFIED:
        return "verified"
    if row["status"] == "ok":
        error = case / Path(row["stderr"]).parent / "verification-error"
        if error.exists() and "oracle failed (timeout)" in error.read_text():
            return "oracle_timeout"
        return row["correctness"]
    error = (case / row["stderr"]).read_text(errors="replace").lower()
    failure = re.search(r"robdd device failure (\d+) at level (\d+)", error)
    if failure:
        return {1: "node_capacity", 2: "unique_capacity", 3: "cache_capacity",
                4: "queue_capacity", 5: "invalid_import", 6: "unresolved"}.get(
                    int(failure[1]), "device_error")
    return row["status"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sweep", type=Path)
    args = parser.parse_args()
    frozen = json.loads((args.sweep / "sweep.json").read_text())
    records = []
    for name in frozen["inputs"]:
        case = args.sweep / Path(name).stem
        if not (case / "operations.csv").exists():
            parser.error(f"incomplete sweep: {case}")
        provenance = json.loads((case / "manifest.json").read_text())["specification"]["provenance"]
        nodes = {row["backend"]: row["nodes"] for row in
                 map(json.loads, (case / "checks.jsonl").read_text().splitlines())}
        attempts = csv_rows(case / "attempts.verified.csv")
        if sorted(row["backend"] for row in attempts) != sorted(frozen["backends"]):
            parser.error(f"unexpected backend coverage: {case}")
        for row in attempts:
            backend = row["backend"]
            logfile = case / row["stdout"]
            if backend == GPU:
                logfile = logfile.with_name("device_operations.csv")
            phases = {entry["op_id"]: int(entry["wall_ns"]) for entry in csv_rows(logfile)
                      if entry.get("op_id") and (entry.get("wall_ns") or "").isdigit()} if logfile.exists() else {}
            imported = phases["0"] + phases["1"] if {"0", "1"} <= phases.keys() else None
            records.append(dict(instance=case.name, component=provenance["component"],
                                backend=backend, outcome=outcome(case, row),
                                cold_ns=int(row["wall_ns"]), import_ns=imported,
                                and_ns=phases.get("2"), export_ns=phases.get("3"),
                                output_nodes=nodes.get(backend)))
    with (args.sweep / "phases.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, records[0].keys())
        writer.writeheader()
        writer.writerows(records)
    by_case = defaultdict(dict)
    for row in records:
        if row["outcome"] == "verified":
            by_case[row["instance"]][row["backend"]] = row
    comparisons = []
    for case, entries in sorted(by_case.items()):
        if GPU not in entries or not CPU <= entries.keys():
            continue
        comparison = dict(instance=case, component=entries[GPU]["component"],
                          output_nodes=entries[GPU]["output_nodes"])
        for key in ("and_ns", "cold_ns"):
            fastest = min(CPU, key=lambda backend: (entries[backend][key], backend))
            base = key.removesuffix("_ns")
            comparison.update({f"{base}_cpu": fastest, f"{base}_cpu_ns": entries[fastest][key],
                               f"{base}_gpu_ns": entries[GPU][key],
                               f"{base}_cpu_over_gpu": entries[fastest][key] / entries[GPU][key]})
        comparisons.append(comparison)
    with (args.sweep / "comparison.csv").open("w", newline="") as stream:
        fields = ["instance", "component", "output_nodes", *(f"{phase}_{key}" for phase in ("and", "cold")
                   for key in ("cpu", "cpu_ns", "gpu_ns", "cpu_over_gpu"))]
        writer = csv.DictWriter(stream, fields)
        writer.writeheader()
        writer.writerows(comparisons)
    summary = dict(cases=len(frozen["inputs"]), all_four_verified=len(comparisons),
                   outcomes={backend: dict(Counter(r["outcome"] for r in records if r["backend"] == backend))
                             for backend in frozen["backends"]})
    for phase in ("and", "cold"):
        key = f"{phase}_cpu_over_gpu"
        summary[f"{phase}_gpu_wins"] = [r["instance"] for r in comparisons if r[key] > 1]
        summary[f"{phase}_cpu_over_gpu_geomean"] = (
            math.exp(statistics.mean(math.log(r[key]) for r in comparisons)) if comparisons else None)
    dump(args.sweep / "result.json", summary)


if __name__ == "__main__":
    main()
