#!/usr/bin/env python3
"""Build reproducible Life and safe Petri net reachability fixtures."""
import argparse
import itertools
import json
import random
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

from run_bdd_trace import NODE, TERMINAL, dump, load_manifest, sha256, write_trace


class Fixture:
    def __init__(self, path, name, family, order):
        self.path = path
        self.path.mkdir(parents=True)
        self.order = order
        self.manifest = dict(schema_version=1, instance=name, family=family, group="development", seed=231,
                             logical_variables=len(order), variable_order=order, state_pairs=[],
                             inputs={}, operations=[])

    def operation(self, op, out=None, args=None, **attributes):
        if out is not None:
            attributes["out"] = out
        if args is not None:
            attributes["args"] = args
        self.manifest["operations"].append(dict(op=op, **attributes))
        return out

    def graph(self, name, order, assignments, source):
        nodes = [(TERMINAL, 0, 0), (TERMINAL, 1, 1)]
        unique = {}

        def visit(level, suffixes):
            if not suffixes:
                return 0
            if level == len(order):
                return 1
            low, high = [], []
            for suffix in suffixes:
                (high if suffix & 1 else low).append(suffix >> 1)
            a, b = visit(level + 1, low), visit(level + 1, high)
            if a == b:
                return a
            key = (order[level], a, b)
            if key not in unique:
                unique[key] = len(nodes)
                nodes.append(key)
            return unique[key]

        root = visit(0, sorted(assignments))
        path = self.path / f"{name}.bdd"
        with path.open("wb") as stream:
            # In a reduced graph rooted at the result, all allocated nodes are reachable.
            for node in nodes[:root + 1]:
                stream.write(NODE.pack(*node))
        self.manifest["inputs"][name] = dict(path=path.name, sha256=sha256(path), source=source)
        return self.operation("import", name, input=name)

    def save(self):
        dump(self.path / "manifest.json", self.manifest)


def nqueens(args):
    n = args.size
    if not 4 <= n <= 14:
        raise ValueError("N-Queens trace supports board sizes 4 through 14")
    width = (n - 1).bit_length()
    fields = [list(range(row * width, (row + 1) * width)) for row in range(n)]
    fixture = Fixture(args.output, f"nqueens-robdd-{n}", "nqueens", list(range(n * width)))
    rows = [fixture.graph(f"row-{row}", fields[row], range(n), "legal columns") for row in range(n)]
    pairs = {
        (a, b): fixture.graph(f"pair-{a}-{b}", fields[a] + fields[b],
                              [x | (y << width) for x, y in itertools.product(range(n), repeat=2)
                               if x != y and abs(x - y) != b - a],
                              "nonattacking row pair")
        for b in range(n) for a in range(b)
    }
    root = rows[0]
    for b in range(1, n):
        for operand in [rows[b], *(pairs[a, b] for a in range(b))]:
            result = fixture.operation("and", f"prefix-{operand}", [root, operand])
            fixture.operation("release", args=[root])
            fixture.operation("release", args=[operand])
            root = result
    counts = (2, 10, 4, 40, 92, 352, 724, 2680, 14200, 73712, 365596)
    fixture.operation("observe", args=[root], count=counts[n - 4])
    fixture.save()


def life(args):
    rows, cols = args.rows, args.cols
    if min(rows, cols) < 1 or max(rows, cols) > 4:
        raise ValueError("Life fixture supports board dimensions 1 through 4")
    pre, post = {}, {}
    for row, col in itertools.product(range(rows + 2), range(cols + 2)):
        pre[row, col] = len(pre) + len(post)
        if 1 <= row <= rows and 1 <= col <= cols:
            post[row, col] = len(pre) + len(post)
    order = list(range(len(pre) + len(post)))
    fixture = Fixture(args.output, f"life-{rows}x{cols}", "life-garden-of-eden", order)
    fixture.manifest["provenance"] = "Conway B3/S23 with one pre-state border and streamed row projection"
    reached = fixture.operation("constant", "start", value=True)
    table = {}
    for row, col in post:
        neighbors = [(row + dy, col + dx) for dy, dx in itertools.product((-1, 0, 1), repeat=2) if dy or dx]
        relevant = sorted([pre[xy] for xy in neighbors] + [pre[row, col], post[row, col]])
        shift = {v: i for i, v in enumerate(relevant)}
        valid = []
        for value in range(1 << len(relevant)):
            def bit(variable):
                return value >> shift[variable] & 1
            alive = bit(pre[row, col])
            total = sum(bit(pre[xy]) for xy in neighbors)
            if bit(post[row, col]) == (total == 3 or (alive and total == 2)):
                valid.append(value)
        table[row, col] = fixture.graph(f"cell-{row}-{col}", relevant, valid, "local Conway truth table")
    for row in range(1, rows + 1):
        for col in range(1, cols + 1):
            merged = fixture.operation("and", f"merged-{row}-{col}", [reached, table[row, col]])
            fixture.operation("release", args=[reached])
            fixture.operation("release", args=[table[row, col]])
            reached = merged
        selected = [v for (r, _), v in pre.items() if r == row - 1 or (row == rows and r >= row)]
        projected = fixture.operation("exists", f"projected-{row}", [reached], variables=selected)
        fixture.operation("release", args=[reached])
        reached = projected
    result = fixture.operation("not", "garden-of-eden", [reached])
    expected = {}
    if len(pre) <= 16:
        # Enumerate complete pre-state boards, independently of the local BDD encoding.
        outputs = set()
        for state in range(1 << len(pre)):
            digits = dict(zip(pre, (state >> i & 1 for i in range(len(pre)))))
            out = 0
            for index, (row, col) in enumerate(post):
                count = sum(digits[row + dy, col + dx] for dy, dx in itertools.product((-1, 0, 1), repeat=2)
                            if dy or dx)
                out |= (count == 3 or (count == 2 and digits[row, col])) << index
            outputs.add(out)
        expected["count"] = (1 << len(post)) - len(outputs)
    if rows == cols == 4:
        expected["count"] = 0
    fixture.operation("observe", args=[result], count_variables=list(post.values()), **expected)
    fixture.save()


def read_safe_net(path):
    root = ET.parse(path).getroot()
    for element in root.iter():
        element.tag = element.tag.rsplit("}", 1)[-1]
    nets, pages = root.findall("net"), root.findall("./net/page")
    if (len(nets) != 1 or len(pages) != 1 or not nets[0].get("type", "").endswith("/ptnet")
            or pages[0].find("page") is not None):
        raise ValueError("unsupported PNML: expected a single ordinary P/T net and page")
    page = pages[0]
    if any(node.tag not in {"name", "place", "transition", "arc"}
           and (node.tag, node.get("tool")) != ("toolspecific", "nupn") for node in page):
        raise ValueError("unsupported PNML page element")
    places = {}
    initial = 0
    for place in page.findall("place"):
        if any(node.tag not in {"name", "initialMarking", "graphics"} for node in place):
            raise ValueError("unsupported PNML place annotation")
        name = place.attrib["id"]
        marking = int(place.findtext("initialMarking/text", "0"))
        if name in places or marking not in {0, 1}:
            raise ValueError("duplicate place or non-Boolean initial marking")
        index = len(places)
        places[name] = index
        initial |= marking << index
    transitions = {}
    for transition in page.findall("transition"):
        name = transition.attrib["id"]
        if name in places or name in transitions or any(node.tag not in {"name", "graphics"} for node in transition):
            raise ValueError("duplicate or unsupported PNML transition")
        transitions[name] = [0, 0]
    for arc in page.findall("arc"):
        if any(node.tag not in {"name", "inscription", "graphics"} for node in arc):
            raise ValueError("unsupported PNML arc annotation")
        if int(arc.findtext("inscription/text", "1")) != 1:
            raise ValueError("unsupported PNML arc weight")
        a, b = arc.attrib["source"], arc.attrib["target"]
        if a in places and b in transitions:
            entry, direction, bit = transitions[b], 0, 1 << places[a]
        elif b in places and a in transitions:
            entry, direction, bit = transitions[a], 1, 1 << places[b]
        else:
            raise ValueError("invalid P/T arc endpoints")
        if entry[direction] & bit:
            raise ValueError("parallel arcs imply a non-unit weight")
        entry[direction] |= bit
    if not places or not transitions or len(places) > 128:
        raise ValueError("PNML place or transition count exceeds the trace contract")
    return places, initial, list(transitions.values())


def explicit_search(initial, transitions, max_states):
    seen = frontier = {initial}
    rounds = [frontier]
    deadlocks = set()
    while frontier:
        following = set()
        for state in frontier:
            enabled = False
            for pre, post in transitions:
                if state & pre != pre:
                    continue
                remaining = state & ~pre
                if remaining & post:
                    raise ValueError("reachable transition violates 1-safety")
                following.add(remaining | post)
                enabled = True
            if not enabled:
                deadlocks.add(state)
        frontier = following - seen
        if len(seen) + len(frontier) > max_states:
            raise ValueError("explicit-state limit exceeded")
        rounds.append(frontier)
        seen = seen | frontier
    return rounds, seen, deadlocks


def pnml(args):
    places, initial, transitions = read_safe_net(args.input)
    rounds, reached_states, deadlocks = explicit_search(initial, transitions, args.max_states)
    current, following = list(range(0, 2 * len(places), 2)), list(range(1, 2 * len(places), 2))
    fixture = Fixture(args.output, args.instance or args.input.stem, "pnml-reachability", list(range(2 * len(places))))
    fixture.manifest.update(
        state_pairs=list(zip(current, following)),
        provenance={"source": args.source or str(args.input), "source_sha256": sha256(args.input),
                    "places_in_order": list(places), "transitions": len(transitions),
                    "frontier_sizes": list(map(len, rounds)), "reachable": len(reached_states),
                    "deadlocks": len(deadlocks)})
    # Each local relation consumes or produces a token, or preserves an untouched place.
    rel = fixture.operation("constant", "empty-relation", value=False)
    for index, (pre, post) in enumerate(transitions):
        acc = fixture.operation("constant", f"transition-{index}-start", value=True)
        for p, (a, b) in enumerate(zip(current, following)):
            before, after = (pre >> p) & 1, (post >> p) & 1
            # Post-only places must be empty before a safe firing.
            name = f"place-{p}-{before}{after}"
            if name not in fixture.manifest["inputs"]:
                models = {(0, 0): [0, 3], (1, 0): [1], (0, 1): [2], (1, 1): [3]}[before, after]
                fixture.graph(name, [a, b], models, "one-place transition truth table")
            term = fixture.operation("and", f"transition-{index}-place-{p}", [acc, name])
            fixture.operation("release", args=[acc])
            acc = term
        combined = fixture.operation("or", f"relation-{index}", [rel, acc])
        fixture.operation("release", args=[rel])
        fixture.operation("release", args=[acc])
        rel = combined

    frontier = reached = fixture.graph("initial", current, [initial], "PNML initialMarking")
    for step, expected in enumerate(rounds[1:], 1):
        image = fixture.operation("and_abstract", f"image-{step}", [frontier, rel], variables=current)
        renamed = fixture.operation("rename", f"renamed-{step}", [image], mapping=list(zip(following, current)))
        new = fixture.operation("diff", f"frontier-{step}", [renamed, reached])
        union = fixture.operation("or", f"reached-{step}", [reached, new])
        for handle in [image, renamed, *dict.fromkeys([frontier, reached])]:
            fixture.operation("release", args=[handle])
        oracle = fixture.graph(f"bfs-round-{step}", current, expected, "explicit Petri net BFS")
        fixture.operation("equivalent", args=[new, oracle], expected=True)
        fixture.operation("observe", args=[new], count_variables=current, count=len(expected), round=step)
        fixture.operation("release", args=[oracle])
        frontier, reached = new, union
    result = fixture.graph("bfs-reached", current, reached_states, "explicit Petri net BFS")
    fixture.operation("equivalent", args=[reached, result], expected=True)
    fixture.operation("observe", args=[reached], count_variables=current, count=len(reached_states))
    enabled = fixture.operation("exists", "enabled", [rel], variables=following)
    dead = fixture.operation("diff", "deadlocks", [reached, enabled])
    oracle = fixture.graph("bfs-deadlocks", current, deadlocks, "explicit Petri net BFS")
    fixture.operation("equivalent", args=[dead, oracle], expected=True)
    fixture.operation("observe", args=[dead], count_variables=current, count=len(deadlocks))
    fixture.save()


def batch(args):
    order = list(range(7))
    fixture = Fixture(args.output, "narrow-batch-64", "truth-fixture", order)
    fixture.manifest["provenance"] = "64 independent conjunctions over 16 shared operands and one dependent union"
    part_a, part_b = [], []
    for i in range(8):
        part_a.append(fixture.graph(f"a-{i}", order[:4], {i + 8} | ({i} if i % 2 else set()),
                                    "enumerated first three bits and shared fourth bit"))
        part_b.append(fixture.graph(f"b-{i}", order[3:], {2 * i + 1} | ({2 * i} if i % 2 else set()),
                                    "enumerated last three bits and shared fourth bit"))
    roots = []
    models = []
    for a, b in itertools.product(range(8), repeat=2):
        roots.append(fixture.operation("and", f"product-{a}-{b}", [part_a[a], part_b[b]]))
        acceptable = a | (b << 4)
        models.append({acceptable | 8} | ({acceptable} if a % 2 and b % 2 else set()))
    dependent = fixture.operation("or", "dependent", [roots[0], roots[-1]])
    for root, expected in zip(roots, models):
        fixture.operation("observe", args=[root], models=sorted(expected))
    fixture.operation("observe", args=[dependent], models=sorted(models[0] | models[-1]))
    fixture.save()


def frontier(args):
    order = list(range(18))
    destination = args.output
    selectors = [list(range(0, 12, 2)), list(range(1, 12, 2))]
    suffix = order[12:]
    rng = random.Random(231)
    functions = [{value for value in range(4096) if rng.getrandbits(1)} for _ in range(2)]
    for style in ("shared", "independent"):
        fixture = Fixture(destination / style, f"selector-{style}", "selector-frontier", order)
        fixture.manifest["provenance"] = {
            "selector_bits": 6, "suffix_bits": 6, "layout": style,
            "construction": "the same operand truth tables with shared or interleaved selector levels",
        }
        a = fixture.graph("a", selectors[0] + suffix, functions[0], "fixed-seed truth table A")
        b = fixture.graph("b", selectors[style == "independent"] + suffix, functions[1], "fixed-seed truth table B")
        for op in ("and", "or"):
            root = fixture.operation(op, op, [a, b])
            fixture.operation("observe", args=[root])
        fixture.save()


def lifecycle(args):
    order = list(range(8))
    fixture = Fixture(args.output, f"lifecycle-{args.roots}", "lifecycle-fixture", order)
    rng = random.Random(231)
    root_names = []
    functions = []
    for index in range(16):
        models = sum(rng.getrandbits(1) << value for value in range(256))
        functions.append(models)
        root_names.append(fixture.graph(f"anchor-{index}", order,
                                       (value for value in range(256) if models >> value & 1),
                                       "fixed-seed truth table"))
    retained = []
    observed = []
    releases = random.Random(1729)
    for step in range(10000):
        previous = retained[-1] if retained else (root_names[0], functions[0])
        anchor = rng.randrange(len(root_names))
        op = ("xor", "and", "or")[rng.randrange(3)]
        name = fixture.operation(op, f"result-{step}", [previous[0], root_names[anchor]])
        x, y = previous[1], functions[anchor]
        models = x ^ y if op == "xor" else x & y if op == "and" else x | y
        retained.append((name, models))
        if len(retained) > args.roots:
            release, _ = retained.pop(releases.randrange(len(retained)//2))
            fixture.operation("release", args=[release])
        if (step+1) % 1000 == 0:
            sample, expected = retained[releases.randrange(len(retained))]
            fixture.operation("observe", args=[sample],
                              models=[value for value in range(256) if expected >> value & 1])
            observed.append(sample)
    for name, models in retained:
        if name in observed:
            continue
        fixture.operation("observe", args=[name],
                          models=[value for value in range(256) if models >> value & 1])
    fixture.save()


def export_relation(source, original, relation, end, work, cudd):
    work.mkdir()
    build = {**original, "operations": original["operations"][:end+1] + [{"op": "observe", "args": [relation]}]}
    build["inputs"] = {name: {**original["inputs"][name],
                              "path": str((source.parent / original["inputs"][name]["path"]).resolve())}
                       for name in {op["input"] for op in build["operations"] if op["op"] == "import"}}
    build_manifest = work / "manifest.json"
    dump(build_manifest, build)
    manifest, _, instructions, checks, _ = load_manifest(build_manifest)
    trace = work / "input.trace"
    write_trace(trace, manifest["variable_order"], instructions)
    command = [str(cudd.resolve()), str(trace), str(work), "2048", "1"]
    with (work / "stdout").open("w") as stdout, (work / "stderr").open("w") as stderr:
        completed = subprocess.run(command, timeout=500, stdout=stdout, stderr=stderr)
    dump(work / "build.json", {"command": command, "binary_sha256": sha256(cudd),
                               "exit_code": completed.returncode})
    if completed.returncode:
        raise ValueError(f"CUDD relation construction failed; see {work / 'stderr'}")
    return work / f"{checks[0][0]}.bdd"


def apply_snapshot(args):
    source = args.manifest.resolve()
    original = json.loads(source.read_text())
    provenance = original["provenance"]
    relation = f"relation-{provenance['transitions'] - 1}"
    frontier_file = source.parent / original["inputs"][f"bfs-round-{args.round}"]["path"]
    end = next(i for i, op in enumerate(original["operations"]) if op.get("out") == relation)
    fixture = Fixture(args.output, f"{original['instance']}-apply-{args.round}",
                      original["instance"], original["variable_order"])
    fixture.manifest.update(group=args.group, state_pairs=original["state_pairs"], provenance={
        "pnml": provenance["source"], "pnml_sha256": provenance["source_sha256"],
        "frontier_round": args.round, "input_manifest_sha256": sha256(source),
    })
    relation_file = export_relation(source, original, relation, end, fixture.path / "relation-build", args.cudd)
    for slot, path, origin in (
            ("relation", relation_file, "CUDD export of the PNML transition relation"),
            ("frontier", frontier_file, "explicit BFS frontier of the same PNML model")):
        result = fixture.path / f"{slot}.bdd"
        shutil.copyfile(path, result)
        fixture.manifest["inputs"][slot] = dict(path=result.name, sha256=sha256(result), source=origin)
        fixture.operation("import", slot, input=slot)
    for name in ("and", "or"):
        fixture.operation(name, name, ["relation", "frontier"])
    for name in ("and", "or"):
        fixture.operation("observe", args=[name])
    fixture.save()


def pnml_boundary(args):
    source = args.manifest.resolve()
    original = json.loads(source.read_text())
    fixture = Fixture(args.output.resolve(), f"{original['instance']}-boundary",
                      original["family"], original["variable_order"])
    fixture.manifest.update(group=original["group"], state_pairs=original["state_pairs"],
                            provenance={**original["provenance"], "input_manifest_sha256": sha256(source)})
    steps = original["operations"]
    initial = next(i for i, op in enumerate(steps) if op.get("input") == "initial")
    image = steps[initial + 1]
    if image["op"] != "and_abstract" or image["args"][0] != "initial":
        raise ValueError("expected first PNML image after the initial marking")
    relation = image["args"][1]
    end = next(i for i, op in enumerate(steps) if op.get("out") == relation)
    relation_file = export_relation(source, original, relation, end, fixture.path / "relation-build", args.cudd)
    inputs = fixture.manifest["inputs"]
    inputs[relation] = dict(path=str(relation_file), sha256=sha256(relation_file),
                            source="CUDD export of the PNML transition relation")
    fixture.operation("import", relation, input=relation)
    for key in ("initial", "bfs-reached", "bfs-deadlocks"):
        entry = original["inputs"][key]
        inputs[key] = {**entry, "path": str(source.parent / entry["path"])}
    fixture.manifest["operations"].append(steps[initial])
    exports = []
    for step in steps[initial + 1:]:
        op = step["op"]
        if op == "observe":
            if "round" not in step:
                key = "bfs-deadlocks" if step["args"] == ["deadlocks"] else "bfs-reached"
                exports.append({**step, "matches_input": key})
        elif op not in {"import", "equivalent"} and not (
                op == "release" and step["args"][0].startswith("bfs-")):
            fixture.manifest["operations"].append(step)
    if len(exports) != 2:
        raise ValueError("expected final reached states and deadlocks")
    fixture.manifest["operations"].extend(exports)
    fixture.save()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    kinds = parser.add_subparsers(required=True)
    model = kinds.add_parser("nqueens")
    model.add_argument("size", type=int)
    model.add_argument("output", type=Path)
    model.set_defaults(build=nqueens)
    model = kinds.add_parser("batch")
    model.add_argument("output", type=Path)
    model.set_defaults(build=batch)
    model = kinds.add_parser("frontier")
    model.add_argument("output", type=Path)
    model.set_defaults(build=frontier)
    model = kinds.add_parser("lifecycle")
    model.add_argument("output", type=Path)
    model.add_argument("--roots", type=int, choices=(1, 32, 10000), required=True)
    model.set_defaults(build=lifecycle)
    model = kinds.add_parser("apply-snapshot")
    model.add_argument("manifest", type=Path)
    model.add_argument("output", type=Path)
    model.add_argument("--round", type=int, required=True)
    model.add_argument("--cudd", type=Path, required=True)
    model.add_argument("--group", choices=("development", "holdout"), default="development")
    model.set_defaults(build=apply_snapshot)
    model = kinds.add_parser("pnml-boundary")
    model.add_argument("manifest", type=Path)
    model.add_argument("output", type=Path)
    model.add_argument("--cudd", type=Path, required=True)
    model.set_defaults(build=pnml_boundary)
    model = kinds.add_parser("life")
    model.add_argument("rows", type=int)
    model.add_argument("cols", type=int)
    model.add_argument("output", type=Path)
    model.set_defaults(build=life)
    model = kinds.add_parser("pnml")
    model.add_argument("input", type=Path)
    model.add_argument("output", type=Path)
    model.add_argument("--instance")
    model.add_argument("--source")
    model.add_argument("--max-states", type=int, default=10000)
    model.set_defaults(build=pnml)
    args = parser.parse_args()
    try:
        args.build(args)
    except (KeyError, OSError, ValueError, ET.ParseError, subprocess.TimeoutExpired) as error:
        parser.exit(2, f"{error}\n")


if __name__ == "__main__":
    main()
