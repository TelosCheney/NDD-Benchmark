"""Merge adjacent fields without changing Boolean variable order or operands."""
from functools import cache

WORD = (1 << 64) - 1
ALL = (1 << 16) - 1


def repack(source, destination):
    with source.open() as src:
        fields, count_bits, size, inputs, steps = map(int, next(src).split())
        nodes = [None, None]
        for _ in range(size - 2):
            field, degree, *edges = map(int, next(src).split())
            assert len(edges) == 2 * degree
            nodes.append((field, tuple(zip(edges[::2], edges[1::2], strict=True))))
        roots = list(map(int, next(src).split()))
        commands = list(src)
        assert len(roots) == inputs and len(commands) == steps
        assert all(int(command.split()[0]) < 3 for command in commands)
    merged = [None, None]
    unique = {}

    @cache
    def lift(mask):
        return sum(1 << (16 * hi) for hi in range(16) if mask & (1 << hi))

    def expand_high(child, field, low_mask, targets):
        if child >= 2 and nodes[child][0] == field:
            edges = nodes[child][1]
        else:
            edges = [(child, ALL)]
        for target, high_mask in edges:
            resolved = translate(target)
            if resolved:
                targets[resolved] = targets.get(resolved, 0) | (lift(high_mask) * low_mask)

    @cache
    def translate(root):
        if root < 2:
            return root
        field, edges = nodes[root]
        targets = {}
        if field % 2:
            expand_high(root, field, ALL, targets)
        else:
            for child, low_mask in edges:
                expand_high(child, field + 1, low_mask, targets)
        if not targets:
            return 0
        if len(targets) == 1:
            target, mask = next(iter(targets.items()))
            if mask == (1 << 256) - 1:
                return target
        key = field // 2, tuple(sorted(targets.items(), key=lambda edge: edge[1] & -edge[1]))
        if key not in unique:
            unique[key] = len(merged)
            merged.append(key)
        return unique[key]

    roots = [translate(root) for root in roots]
    with destination.open("w") as out:
        print((fields + 1)//2, count_bits, len(merged), inputs, steps, file=out)
        for field, edges in merged[2:]:
            words = (word for child, mask in edges
                     for word in (child, *(mask >> shift & WORD for shift in (0, 64, 128, 192))))
            print(field, len(edges), *words, file=out)
        print(*roots, file=out)
        out.writelines(commands)
