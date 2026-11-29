"""Instance manifests and selection rules shared by native and managed backends."""
from dataclasses import dataclass, replace
import json
from pathlib import Path

from .build import ROOT, UPSTREAM

FIXTURES = UPSTREAM / "benchmarks"


@dataclass(frozen=True)
class Case:
    benchmark: str
    id: str
    args: tuple[str, ...]
    inputs: tuple[Path, ...] = ()
    expected: str | None = None
    field_width: int = 1


def dimensions(benchmark, dims, options=(), suffix="", golden=None):
    for r, c in dims:
        yield Case(benchmark, f"{r}x{c}{suffix}", ("-n", str(r), "-n", str(c), *options),
                   expected=(golden or {}).get((r, c)))


def files(benchmark, label, paths, options=(), flags=None, expected=None, width=1):
    paths = tuple(map(Path, paths))
    flags = flags or ("-f",) * len(paths)
    args = (*options, *(value for flag, path in zip(flags, paths) for value in (flag, str(path))))
    return Case(benchmark, label, args, paths, expected, width)


def cases(benchmark, profile, data):
    smoke = profile == "smoke"
    if benchmark == "nqueens":
        counts = {4: 2, 8: 92, 9: 352, 10: 724, 11: 2680, 12: 14200, 13: 73712, 14: 365596, 15: 2279184}
        for n in ([4, 8] if smoke else range(8, 16)):
            yield Case(benchmark, str(n), ("-n", str(n)), expected=str(counts[n]), field_width=n)
    elif benchmark == "tic-tac-toe":
        counts = {20: 304, 21: 136288, 22: 9734400, 23: 296106640, 24: 5000129244}
        for n in ([1] if smoke else range(18, 25)):
            yield Case(benchmark, str(n), ("-n", str(n)), expected=str(counts.get(n, 0)), field_width=16)
    elif benchmark == "game-of-life":
        grids = [(1, 1), (2, 2)] if smoke else [(3, 3), (4, 3), (4, 4), (5, 4), (5, 5), (6, 5), (6, 6)]
        for sym in ("none", "rotate-180"):
            yield from dimensions(benchmark, grids, ("-s", sym), f"-{sym}", dict.fromkeys(grids, "0"))
    elif benchmark == "hamiltonian-cycle":
        grids = [(2, 2), (3, 2), (3, 3), (4, 4)] if smoke else [
            (2, 2), (3, 2), (4, 3), (4, 4), (5, 4), (5, 5), (6, 5), (6, 6), (8, 8)]
        expected = {(2, 2): "1", (3, 2): "1", (3, 3): "0", (4, 4): "6", (5, 5): "0",
                    (6, 6): "1072", (8, 8): "4638576"}
        encodings = ("binary", "time") if smoke else ("binary",)
        for encoding in encodings:
            selected = [grid for grid in grids if not (smoke and encoding == "binary" and grid == (4, 4))]
            yield from dimensions(benchmark, selected, ("-e", encoding), f"-{encoding}", expected)
    elif benchmark == "knights-tour":
        grids = [(4, 3), (4, 4)] if smoke else [(4, 3), (4, 4), (5, 4), (5, 5), (6, 5), (6, 6)]
        expected = {(4, 3): "16", (4, 4): "0", (5, 4): "164", (5, 5): "1728",
                    (6, 5): "37568", (6, 6): "6637920"}
        for case in dimensions(benchmark, grids, golden=expected):
            rows, cols = map(int, case.id.split("x"))
            cells = rows * cols
            yield replace(case, field_width=max(1, (cells - 1).bit_length()))
    elif benchmark == "cnf":
        yield files(benchmark, "sample", [FIXTURES / "cnf/sample.cnf"], ("-c",), expected="4", width=8)
        if not smoke:
            cnfs = sorted((data / "cnf").rglob("*.cnf"), key=lambda f: (f.stat().st_size, f.as_posix()))
            for path in cnfs[:10]:
                yield files(benchmark, str(path.relative_to(data / "cnf")), [path], width=8)
    elif benchmark == "picotrav":
        picotrav = FIXTURES / "picotrav"
        opts = ("-m", "order", "-o", "df_level")
        yield files(benchmark, "equivalent-not", [picotrav / f"not_{x}.blif" for x in "ab"],
                    opts, expected="true", width=8)
        yield files(benchmark, "different-not", [picotrav / "not_a.blif", ROOT / "suite/fixtures/identity.blif"],
                    opts, expected="false", width=8)
        if not smoke:
            manifest = data / "picotrav/pairs.json"
            if manifest.exists():
                for name, original, optimized in json.loads(manifest.read_text()):
                    yield files(benchmark, name, [manifest.parent / original, manifest.parent / optimized],
                                opts, expected="true", width=8)
    elif benchmark == "qbf":
        for label, expected in [("example_a", "true"), ("example_b", "false")]:
            yield files(benchmark, label, [FIXTURES / "qbf" / (label + ".qcir")], ("-o", "df"),
                        expected=expected)
        if not smoke:
            corpus = data / "qbf"
            qcir = sorted(corpus.rglob("*.qcir"))
            for path in qcir:
                yield files(benchmark, str(path.relative_to(corpus)), [path], ("-o", "df"))
    elif benchmark == "apply":
        for op, expected in [("and", "1"), ("or", "3")]:
            yield files(benchmark, f"x0-{op}-x1", [FIXTURES / f"apply/x{i}.bdd" for i in (0, 1)],
                        ("-o", op), expected=expected, width=8)
        if not smoke:
            yield from manifest_cases(data, benchmark, 8)
    elif benchmark == "relprod":
        for model, known in [("self-loop", ("3", "5")), ("split", ("2", "4"))]:
            for op, count in zip(("next", "prev"), known):
                folder = FIXTURES / "relprod" / model
                yield files(benchmark, f"{model}-{op}", [folder / "relation.bdd", folder / "states_all.bdd"],
                            ("-o", op), ("-r", "-s"), expected=count)
        if not smoke:
            yield from manifest_cases(data, benchmark, 1)
    elif benchmark == "mcnet":
        for label, known in [("split.pnml", "3/1"), ("split.bnet", "8/0"), ("self-loop.pnml", "4/2")]:
            yield files(benchmark, label, [FIXTURES / "mcnet" / label],
                        ("-a", "reachable", "-a", "deadlock", "-s", "asynchronous"), expected=known)
        if not smoke:
            corpus = data / "mcnet"
            for path in sorted(p for p in corpus.rglob("*") if p.suffix in {".pnml", ".bnet"}):
                yield files(benchmark, str(path.relative_to(corpus)), [path],
                            ("-a", "reachable", "-a", "deadlock", "-s", "asynchronous", "-o", "sloan"))


def manifest_cases(data, benchmark, width):
    manifest = data / benchmark / "pairs.json"
    if not manifest.exists():
        return
    for label, left, right in json.loads(manifest.read_text()):
        for op in (("and", "or") if benchmark == "apply" else ("next", "prev")):
            flags = ("-f", "-f") if benchmark == "apply" else ("-r", "-s")
            yield files(benchmark, f"{label}-{op}", [manifest.parent / left, manifest.parent / right],
                        ("-o", op), flags, width=width)


def for_target(case, target, profile):
    if not target.endswith("-ZDD"):
        return case
    if case.benchmark in {"apply", "relprod", "qbf", "mcnet"}:
        # The shipped Apply cases are serialised BDDs.
        return None
    if case.benchmark == "hamiltonian-cycle":
        if profile == "smoke":
            return case if case.id.endswith("-time") else None
        return replace(case, id=case.id.replace("-binary", "-time"),
                       args=tuple("time" if arg == "binary" else arg for arg in case.args))
    return case
