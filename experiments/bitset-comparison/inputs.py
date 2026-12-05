"""Shared four-bit operands and logical operation sequences for the NDD comparison."""
from functools import cache
from pathlib import Path
from struct import iter_unpack

from suite.scale import scale_cases

QUEENS = dict(zip(range(8, 17), (92, 352, 724, 2680, 14200, 73712, 365596, 2279184, 14772512)))


class Program:
    def __init__(self, fields, count_bits):
        self.fields = fields
        self.count_bits = count_bits
        self.nodes = [None, None]
        self.unique = {}
        self.inputs = [0, 1]
        self.commands = []

    def node(self, field, targets):
        if all(target == targets[0] for target in targets):
            return targets[0]
        masks = {}
        for value, target in enumerate(targets):
            if target:
                masks[target] = masks.get(target, 0) | (1 << value)
        key = field, tuple(masks.items())
        if key not in self.unique:
            self.unique[key] = len(self.nodes)
            self.nodes.append(key)
        return self.unique[key]

    def operand(self, node):
        self.inputs.append(node)
        return len(self.inputs) - 1

    def op(self, operator, left, right):
        self.commands.append((operator, left, right))
        return len(self.inputs) + len(self.commands) - 1

    def fold(self, roots, order):
        if order == "balanced":
            while len(roots) > 1:
                roots = [self.op(0, roots[i], roots[i + 1]) if i + 1 < len(roots) else roots[i]
                         for i in range(0, len(roots), 2)]
            return roots[0]
        result = roots[0]
        for root in roots[1:]:
            result = self.op(0, result, root)
        return result

    def write(self, path):
        with path.open("w") as output:
            print(self.fields, self.count_bits, len(self.nodes), len(self.inputs), len(self.commands), file=output)
            for field, edges in self.nodes[2:]:
                print(field, len(edges), *(x for edge in edges for x in edge), file=output)
            print(*self.inputs, file=output)
            for command in self.commands:
                print(*command, file=output)


def queens(n, order):
    p = Program(n, 4 * n)

    def star(pivot, others):
        targets = [0] * 16
        for column in range(n):
            root = 1
            for row in sorted(others, reverse=True):
                root = p.node(row, [root if v < n and column != v and
                                    abs(column - v) != abs(pivot - row) else 0 for v in range(16)])
            if pivot < min(others, default=n):
                targets[column] = root
            else:
                # The pivot is last in the field order. Build its relation with
                # earlier rows together, keeping the final column choices as a mask.
                raise ValueError("expected an earlier pivot")
        return p.operand(p.node(pivot, targets))

    def incoming(row):
        @cache
        def build(previous, allowed):
            if previous == row:
                return p.node(row, [(allowed >> v) & 1 for v in range(16)])
            span = row - previous
            children = [0] * 16
            for col in range(n):
                block = sum(1 << v for v in (col - span, col, col + span) if 0 <= v < n)
                remain = allowed & ~block
                if remain:
                    children[col] = build(previous + 1, remain)
            return p.node(previous, children)
        return p.operand(build(0, (1 << n) - 1))

    if order == "incremental":
        roots = [incoming(row) for row in range(n)]
    else:
        roots = [star(row, range(row + 1, n)) for row in range(n)]
    p.fold(roots, order)
    return p, QUEENS[n]


def life(n):
    # Keep predecessor and output bits in distinct fields. Project a predecessor
    # field as soon as the last cell relation mentioning any of its bits has run.
    cells = [(r, c) for r in range(n) for c in range(n)]
    location = {}
    field = 0
    for row in range(-1, n + 1):
        for phase, columns in (("pre", range(-1, n + 1)), ("post", range(n) if 0 <= row < n else ())):
            for first in range(0, len(columns), 4):
                for bit, column in enumerate(columns[first:first + 4]):
                    location[phase, row, column] = field, bit
                field += 1
    p = Program(field, n * n)
    last = {}
    operands = []
    for step, (r, c) in enumerate(cells):
        by_field = {}
        for dr in (-1, 0, 1):
            for dc in (-1, 0, 1):
                layer, bit = location["pre", r + dr, c + dc]
                by_field.setdefault(layer, []).append((bit, (dr + 1) * 3 + dc + 1))
                last[layer] = step
        layer, bit = location["post", r, c]
        by_field.setdefault(layer, []).append((bit, 9))
        layers = sorted(by_field)

        @cache
        def relation(index, assignment):
            if index == len(layers):
                alive = (assignment >> 4) & 1
                neighbors = (assignment & 511).bit_count() - alive
                return int(((assignment >> 9) & 1) == (neighbors == 3 or (alive and neighbors == 2)))
            layer = layers[index]
            return p.node(layer, [relation(index + 1, assignment | sum(
                ((value >> b) & 1) << local for b, local in by_field[layer])) for value in range(16)])

        operands.append(p.operand(relation(0, 0)))
    result = 1
    for step, operand in enumerate(operands):
        result = p.op(0, result, operand)
        for field in sorted((f for f, end in last.items() if end == step), reverse=True):
            result = p.op(3, result, field)
    p.op(2, 1, result)
    return p, 0 if n == 4 else None


def bring_binary(p, path):
    rows = list(iter_unpack("<HII", path.read_bytes()))

    @cache
    def expand(root):
        if root < 2:
            return root
        field = rows[root][0] // 4
        targets = []
        for value in range(16):
            node = root
            while node >= 2 and rows[node][0] // 4 == field:
                var, low, high = rows[node]
                node = high if (value >> (var % 4)) & 1 else low
            targets.append(expand(node))
        return p.node(field, targets)

    return p.operand(expand(len(rows) - 1))


def apply_pair(n, source, directory):
    cases = list(scale_cases("apply", directory, (n,)))
    case = next(case for case in cases if case.series.lower() == source)
    p = Program(n // 4, n)
    left, right = [bring_binary(p, path) for path in case.inputs]
    p.op(0 if source == "and" else 1, left, right)
    return p, int(case.expected)


def projection_fixture():
    p = Program(2, 8)
    left = p.operand(p.node(0, [p.node(1, [int((v ^ peer) == 7) for peer in range(16)])
                                if v < 5 else 0 for v in range(16)]))
    p.op(3, left, 0)
    return p, 5 * 16
