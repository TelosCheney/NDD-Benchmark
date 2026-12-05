#!/usr/bin/env python3
"""Build common Apply manifests from the published FMCAD 2023 pair table."""

import argparse
import csv
import hashlib
import re
from pathlib import Path

from run_bdd_trace import NODE, TERMINAL, dump, sha256


PAIR_TABLE_MD5 = "cd8f6d96f87e1560210749f2fb56ed0e"
SOURCE = "https://zenodo.org/records/7958052"


def paired_inputs(path):
    with path.open("rb") as stream:
        checksum = hashlib.file_digest(stream, "md5").hexdigest()
    if checksum != PAIR_TABLE_MD5:
        raise ValueError("pair table checksum differs from the published 1M table")
    with path.open(newline="") as stream:
        rows = list(csv.reader(stream, delimiter="\t"))
    if any(len(pair) != 2 or any(not re.fullmatch(r"[0-9]+\.binary\.bdd", name) for name in pair)
           for pair in rows):
        raise ValueError("malformed author benchmark pair")
    return rows


def connected_groups(rows):
    links = {}
    for left, right in rows:
        links.setdefault(left, set()).add(right)
        links.setdefault(right, set()).add(left)
    groups = {}
    for item in sorted(links):
        if item in groups:
            continue
        pending = [item]
        groups[item] = item
        while pending:
            for neighbor in links[pending.pop()]:
                if neighbor not in groups:
                    groups[neighbor] = item
                    pending.append(neighbor)
    return groups


def variables(path):
    data = path.read_bytes()
    if len(data) < NODE.size or len(data) % NODE.size:
        raise ValueError(f"invalid BDD node count in {path.name}")
    level, low, high = NODE.unpack_from(data)
    if low or high:
        raise ValueError(f"invalid false terminal in {path.name}")
    if level != TERMINAL:
        return level
    return 1 + max((node[0] for node in NODE.iter_unpack(data) if node[0] != TERMINAL), default=-1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("table", type=Path)
    parser.add_argument("graphs", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--rows", nargs="+", type=int, required=True, help="1-based author table rows")
    parser.add_argument("--partition", action="store_true",
                        help="partition both input sets using their resident intersection")
    args = parser.parse_args()
    try:
        rows = paired_inputs(args.table)
        groups = connected_groups(rows)
        args.output.mkdir(parents=True, exist_ok=True)
        checksum = sha256(args.table)
        inventory = []
        for row in args.rows:
            if not 1 <= row <= len(rows):
                raise ValueError(f"author table has no row {row}")
            pair = rows[row-1]
            paths = [(args.graphs / name).resolve() for name in pair]
            missing = [path.name for path in paths if not path.is_file()]
            status = {"author_row": row, "files": pair, "component": groups[pair[0]], "missing": missing}
            inventory.append(status)
            if missing:
                continue
            case = f"fmcad-1m-{row:03}"
            order = list(range(max(map(variables, paths))))
            operands = ("left", "right")
            inputs = {key: {"path": str(path), "sha256": sha256(path), "source": SOURCE}
                      for key, path in zip(operands, paths)}
            operations = [
                *({"op": "import", "input": key, "out": key} for key in operands),
                {"op": "and", "args": operands, "out": "intersection"},
            ]
            outputs = ["intersection"]
            if args.partition:
                case += "-partition"
                for key in operands:
                    out = f"{key}-only"
                    operations.append({"op": "diff", "args": [key, "intersection"], "out": out})
                    outputs.append(out)
                operations.extend({"op": "release", "args": [key]} for key in operands)
            operations.extend({"op": "observe", "args": [out]} for out in outputs)
            dump(args.output / f"{case}.json", {
                "schema_version": 1, "instance": case, "family": "FMCAD-2023-BBM",
                "group": "holdout", "seed": 231, "logical_variables": len(order),
                "variable_order": order, "state_pairs": [], "inputs": inputs,
                "provenance": {"author_table_sha256": checksum, "author_operation": "and", **status},
                "operations": operations,
            })
        dump(args.output / "inventory.json", {
            "source": SOURCE, "authors_rows": len(rows), "table_sha256": checksum, "selected": inventory,
        })
    except (OSError, ValueError) as error:
        parser.exit(2, f"{error}\n")


if __name__ == "__main__":
    main()
