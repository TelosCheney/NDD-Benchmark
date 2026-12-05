"""Express the matched NDD experiment's workloads in the common BDD trace format."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "experiments/bitset-comparison")]
from build_bdd_trace import Fixture
from inputs import queens
from run_bdd_trace import sha256
from suite.scale import BinaryDiagram, scale_cases


def import_graph(fixture, name, path, source):
    fixture.manifest["inputs"][name] = dict(path=str(path.resolve()), sha256=sha256(path), source=source)
    return fixture.operation("import", name, input=name)


def queen_trace(n, out):
    ndd, expected = queens(n, "incremental")
    fixture = Fixture(out, f"queens-{n}", "queens", list(range(4 * n)))
    binary = BinaryDiagram()
    translated = [0, 1]
    for field, edges in ndd.nodes[2:]:
        targets = [0] * 16
        for child, mask in edges:
            for value in range(16):
                if mask & (1 << value):
                    targets[value] = translated[child]
        # Integer column codes use the same MSB-first order as the NDD input masks.
        for level in range(4*field+3, 4*field-1, -1):
            targets = [binary.node(level, targets[i], targets[i+1]) for i in range(0, len(targets), 2)]
        translated.append(targets[0])

    roots = {}
    for slot, operand in enumerate(ndd.inputs[2:], 2):
        name = f"row-star-{slot-2}"
        path = out / f"{name}.bdd"
        binary.write(path, translated[operand])
        roots[slot] = import_graph(fixture, name, path, "Four-bit NDD incremental Row-Star lowered to Boolean levels")

    for index, (operator, left, right) in enumerate(ndd.commands):
        if operator != 0:
            raise ValueError("Unexpected Row-Star operator")
        root = fixture.operation("and", f"prefix-{index+1}", [roots[left], roots[right]])
        roots[len(ndd.inputs)+index] = root
        fixture.operation("release", args=[roots.pop(left)])
        fixture.operation("release", args=[roots.pop(right)])
    fixture.operation("observe", args=[root], count=expected)
    fixture.save()


def apply_trace(n, op, out, data):
    case = next(case for case in scale_cases("apply", data, (n,)) if case.series.lower() == op)
    fixture = Fixture(out, f"apply-{n}-{op}", "apply", list(range(n)))
    roots = [import_graph(fixture, name, path, "Same crossing-cardinality input as NDD Apply")
             for name, path in zip(("left", "right"), case.inputs, strict=True)]
    root = fixture.operation(op, "result", roots)
    fixture.operation("observe", args=[root], count=int(case.expected))
    fixture.save()
