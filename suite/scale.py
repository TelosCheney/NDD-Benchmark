"""Deterministic input families for the scale experiments."""
from dataclasses import replace
from functools import cache
from math import comb
from struct import pack
from xml.etree.ElementTree import Element, SubElement, indent, tostring

from .build import put
from .instances import Case, dimensions, files


CNF_SEEDS = 15
TICTACTOE_FIXED_O = (23, 25, 7, 22, 45, 33, 19, 59, 46, 9, 40, 18, 42, 31, 16, 21, 36, 41, 29, 11)


def cnf(path, n):
    # The initial bits determine the rest. Each later bit is the XOR of two earlier bits.
    clauses = []
    for i in range(CNF_SEEDS + 1, n + 1):
        a, b, c = i - CNF_SEEDS, i - 2, i
        clauses += [(a, b, -c), (a, -b, c), (-a, b, c), (-a, -b, -c)]
    put(path, f"p cnf {n} {len(clauses)}\n" +
        "".join(" ".join(map(str, clause)) + " 0\n" for clause in clauses))


def adder(path, n, majority, carry_first=False):
    names = " ".join(f"a{i} b{i}" for i in range(n))
    inputs = f"cin {names}" if carry_first else f"{names} cin"
    outputs = " ".join(f"s{i}" for i in range(n))
    lines = [f".model adder_{int(majority)}", f".inputs {inputs}",
             f".outputs {outputs} c{n}"]
    carry = "cin"
    for i in range(n):
        a, b, p, c = f"a{i}", f"b{i}", f"p{i}", f"c{i+1}"
        lines += [f".names {a} {b} {p}", "01 1", "10 1",
                  f".names {p} {carry} s{i}", "01 1", "10 1"]
        if majority:
            lines += [f".names {a} {b} {carry} {c}", "11- 1", "1-1 1", "-11 1"]
        else:
            lines += [f".names {a} {b} g{i}", "11 1", f".names {p} {carry} h{i}", "11 1",
                      f".names g{i} h{i} {c}", "1- 1", "-1 1"]
        carry = c
    put(path, "\n".join([*lines, ".end", ""]))


def carry_first_adder(case, data):
    folder = data / "scale-v2" / "picotrav" / "carry-first"
    folder.mkdir(parents=True, exist_ok=True)
    left, right = (folder / f"{case.id}-{name}.blif" for name in ("gates", "majority"))
    adder(left, case.scale, False, carry_first=True)
    adder(right, case.scale, True, carry_first=True)
    return replace(case, args=("-m", "order", "-o", "input", "-f", str(left), "-f", str(right)),
                   inputs=(left, right))


def qcir(path, n):
    # All responses exist. Each existential variable must match two universal inputs.
    x = ", ".join(f"x{i}" for i in range(n))
    y = ", ".join(f"y{i}" for i in range(n))
    gates = []
    for i in range(n):
        j = (i + 1) % n
        gates += [f"s{i} = xor(x{i}, x{j})", f"t{i} = xor(y{i}, s{i})"]
    terms = ", ".join(f"-t{i}" for i in range(n))
    put(path, "\n".join(["#QCIR-G14", f"forall({x})", f"exists({y})", "output(root)",
                         *gates, f"root = and({terms})", ""]))


class BinaryDiagram:
    """Write bottom-up Boolean DD records used by the benchmark importer."""

    def __init__(self):
        self.nodes = [None, None]
        self.unique = {}

    def node(self, variable, low, high):
        if low == high:
            return low
        key = variable, low, high
        if key not in self.unique:
            self.unique[key] = len(self.nodes)
            self.nodes.append(key)
        return self.unique[key]

    def write(self, path, root):
        serialized = [pack("<HII", 65535, value, value) for value in (0, 1)]

        @cache
        def emit(index):
            if index <= 1:
                return index
            variable, low, high = self.nodes[index]
            low, high = emit(low), emit(high)
            serialized.append(pack("<HII", variable, low, high))
            return len(serialized) - 1

        emit(root)
        put(path, b"".join(serialized))


def exact_count(path, levels, count):
    graph = BinaryDiagram()

    @cache
    def build(position, remaining):
        if remaining < 0 or remaining > len(levels) - position:
            return 0
        if position == len(levels):
            return 1
        return graph.node(levels[position], build(position + 1, remaining),
                          build(position + 1, remaining - 1))

    graph.write(path, build(0, count))


def crossing_count(path, n, count, crossover):
    """Constrain the count in each of two stripes of the variable order."""
    graph = BinaryDiagram()
    groups = [(i % 4) // 2 if crossover else i % 2 for i in range(n)]
    capacity = [(groups.count(0), groups.count(1))]
    for group in groups:
        left, right = capacity[-1]
        capacity.append((left - (group == 0), right - (group == 1)))

    @cache
    def build(position, left, right):
        max_left, max_right = capacity[position]
        if not 0 <= left <= max_left or not 0 <= right <= max_right:
            return 0
        if position == n:
            return 1
        group = groups[position]
        return graph.node(position, build(position + 1, left, right),
                          build(position + 1, left - (group == 0), right - (group == 1)))

    graph.write(path, build(0, count, count))


def increment(path, n):
    graph = BinaryDiagram()

    @cache
    def carry(position, propagated):
        if position == n:
            return 1
        level = 2 * position
        next0 = carry(position + 1, 0)
        next1 = carry(position + 1, propagated)
        low = graph.node(level + 1, next0 if not propagated else 0, next0 if propagated else 0)
        high = graph.node(level + 1, next1 if propagated else 0, next1 if not propagated else 0)
        return graph.node(level, low, high)

    graph.write(path, carry(0, 1))


def switches(path, n):
    root = Element("pnml", xmlns="http://www.pnml.org/version-2009/grammar/pnml")
    net = SubElement(root, "net", id="switches", type="http://www.pnml.org/version-2009/grammar/ptnet")
    page = SubElement(net, "page", id="page")
    for i in range(n):
        ready, fired, action = f"ready{i}", f"fired{i}", f"switch{i}"
        for name in (ready, fired):
            place = SubElement(page, "place", id=name)
            SubElement(SubElement(place, "name"), "text").text = name
            if name == ready:
                SubElement(SubElement(place, "initialMarking"), "text").text = "1"
        transition = SubElement(page, "transition", id=action)
        SubElement(SubElement(transition, "name"), "text").text = action
        SubElement(page, "arc", id=f"in{i}", source=ready, target=action)
        SubElement(page, "arc", id=f"out{i}", source=action, target=fired)
    indent(root)
    put(path, tostring(root, encoding="unicode") + "\n")


def grid_cases(task, grids, options, expected):
    for case, (rows, cols) in zip(dimensions(task, grids, options, golden=expected), grids):
        cells = rows * cols
        width = (cells - 1).bit_length() if task == "knights-tour" else 1
        yield replace(case, scale=cells, field_width=width)


def scale_cases(task, data, selected=None):
    if task == "nqueens":
        for n, count in enumerate((92, 352, 724, 2680, 14200, 73712), start=8):
            yield Case(task, str(n), ("-n", str(n)), expected=str(count), field_width=n, scale=n)
        return
    if task == "tic-tac-toe":
        counts = {52: "281", 54: "529", 56: "957", 58: "5293", 60: "13926", 62: "56321", 64: "136288"}
        for n in selected or (52, 54, 56, 58, 60, 62):
            pins = tuple(arg for index in TICTACTOE_FIXED_O[:64 - n] for arg in ("-p", str(index)))
            yield Case(task, str(n), ("-n", "21", *pins), expected=counts.get(n), field_width=16, scale=n)
        return
    if task == "game-of-life":
        known = [(3, 3), (4, 3), (5, 3)]
        grids = [tuple(grid) for grid in selected] if selected else known
        yield from grid_cases(task, grids, ("-s", "none"), dict.fromkeys(known, "0"))
        return
    if task == "hamiltonian-cycle":
        grids = [tuple(grid) for grid in selected] if selected else [(4, 4), (6, 3), (5, 4)]
        yield from grid_cases(task, grids, ("-e", "time"),
                              {(4, 4): "6", (6, 3): "4", (5, 4): "14"})
        return
    if task == "knights-tour":
        grids = [tuple(grid) for grid in selected] if selected else [(6, 3), (7, 3), (8, 3), (9, 3)]
        expected = {(6, 3): "0", (7, 3): "104", (8, 3): "792", (9, 3): "1120"}
        yield from grid_cases(task, grids, (), expected)
        return

    folder = data / ("scale-v3" if task == "cnf" else "scale-v2") / task
    folder.mkdir(parents=True, exist_ok=True)
    sizes = {
        "cnf": (48, 96, 192, 384, 640, 960),
        "picotrav": (48, 56, 64, 72, 80, 88),
        "qbf": (20, 22, 24, 26, 28),
        "apply": (44, 46, 48, 50, 52),
        "relprod": (20, 22, 24, 25, 26, 27),
        "mcnet": (10, 11, 12, 13, 14),
    }
    for n in selected or sizes[task]:
        name = str(n)
        if task == "cnf":
            path = folder / f"{n}.cnf"
            cnf(path, n)
            yield replace(files(task, name, [path], ("-c",), expected=str(2**CNF_SEEDS), width=8), scale=n)
        elif task == "picotrav":
            left, right = (folder / f"{n}-{v}.blif" for v in ("gates", "majority"))
            adder(left, n, False)
            adder(right, n, True)
            yield replace(files(task, name, [left, right], ("-m", "order", "-o", "input"),
                                     expected="true", width=8), scale=n)
        elif task == "qbf":
            path = folder / f"{n}.qcir"
            qcir(path, n)
            yield replace(files(task, name, [path], ("-o", "df"), expected="true"), scale=n)
        elif task == "apply":
            left, right = (folder / f"{n}-{v}.bdd" for v in ("alternating", "pairs"))
            count = n // 6
            crossing_count(left, n, count, False)
            crossing_count(right, n, count, True)
            a, b, c, d = [len(range(i, n, 4)) for i in range(4)]
            overlap = sum(comb(a, i) * comb(b, count - i) * comb(c, count - i) * comb(d, i)
                          for i in range(count + 1))
            union = comb(a + c, count) * comb(b + d, count) + comb(a + b, count) * comb(c + d, count) - overlap
            for op, expected in (("and", overlap), ("or", union)):
                yield replace(files(task, f"{n}-{op}", [left, right], ("-o", op),
                                    expected=str(expected), width=8), scale=n, series=op.upper())
        elif task == "relprod":
            relation, states = (folder / f"{n}-{v}.bdd" for v in ("increment", "states"))
            increment(relation, n)
            exact_count(states, range(0, 2 * n, 2), n // 2)
            for op in ("next", "prev"):
                yield replace(files(task, f"{n}-{op}", [relation, states], ("-o", op),
                                    ("-r", "-s"), expected=str(comb(n, n // 2))),
                              scale=n, series=op.capitalize())
        else:
            path = folder / f"{n}.pnml"
            switches(path, n)
            yield replace(files(task, name, [path], ("-a", "reachable", "-a", "deadlock",
                              "-s", "asynchronous"), expected=f"{2**n}/1"), scale=n)
