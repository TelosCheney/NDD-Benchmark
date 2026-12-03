"""Regroup a fixed Boolean function and measure its reachable NDD and field-label graphs."""
import argparse
import csv
from functools import cache
from pathlib import Path


def solutions(n):
    """Pack rows in order, most significant first, with zero-based column values."""
    board = (1 << n) - 1
    width = (n - 1).bit_length()

    def visit(columns, left, right, prefix):
        if columns == board:
            yield prefix
            return
        free = board & ~(columns | left | right)
        while free:
            bit = free & -free
            free ^= bit
            yield from visit(columns | bit, (left | bit) << 1, (right | bit) >> 1,
                             (prefix << width) | (bit.bit_length() - 1))
    return list(visit(0, 0, 0, 0))


def measure(models, bits, width, edge_labels=None):
    fields, remainder = divmod(bits, width)
    if remainder:
        raise ValueError('study requires equal-sized fields')
    domain = 1 << width
    full = (1 << domain) - 1
    frontier = dict.fromkeys(models, 1)
    # Store the level and suffix cardinality for each outer node, terminals included.
    levels = [fields, fields]
    counts = [0, 1]
    labels = set()
    graph = [(), ()]
    edge_count = 0
    for field in reversed(range(fields)):
        groups = {}
        for prefix, child in frontier.items():
            edges = groups.setdefault(prefix >> width, {})
            edges[child] = edges.get(child, 0) | (1 << (prefix % domain))
        frontier = {}
        unique = {}
        for prefix, edges in groups.items():
            if len(edges) == 1:
                child, mask = next(iter(edges.items()))
                if mask == full:
                    frontier[prefix] = child
                    continue
            signature = tuple(sorted(edges.items()))
            if signature not in unique:
                unique[signature] = len(graph)
                graph.append(signature)
                levels.append(field)
                counts.append(sum((mask.bit_count() * counts[child]) << (width * (levels[child]-field-1))
                                  for child, mask in signature))
                labels.update(edges.values())
                if edge_labels is not None:
                    edge_labels.extend(edges.values())
                edge_count += len(edges)
            frontier[prefix] = unique[signature]
    root = frontier[0]
    cardinality = counts[root] << (width * levels[root])
    if cardinality != len(models):
        raise ValueError('incorrect root cardinality')
    for model in models:
        node = root
        while node > 1:
            value = (model >> (width * (fields - 1 - levels[node]))) % domain
            node = next((child for child, mask in graph[node] if (mask >> value) & 1), 0)
        if node != 1:
            raise ValueError('missing queen solution')

    nodes, _ = shared_bdd(width, labels)
    return dict(width=width, fields=fields, solutions=cardinality, outer_nodes=len(graph)-2,
                edges=edge_count, distinct_labels=len(labels), shared_bdd_nodes=(len(nodes)-2),
                inline_bitset_bytes=edge_count*((domain+7)//8),
                pooled_bitset_bytes=4*edge_count+len(labels)*((domain+7)//8),
                shared_bdd_bytes=4*edge_count+12*(len(nodes)-2))


def shared_bdd(width, labels):
    # All fields use the same ordered local variables. Cofactors with equal
    # low/high successors reduce to the same root across levels and masks.
    table = {}
    @cache
    def bdd(depth, mask):
        if not depth:
            return mask
        half = 1 << (depth-1)
        lo = bdd(depth-1, mask & ((1 << half)-1))
        hi = bdd(depth-1, mask >> half)
        if lo == hi:
            return lo
        return table.setdefault((depth-1, lo, hi), len(table)+2)

    roots = [bdd(width, label) for label in labels]
    if len(set(roots)) != len(labels):
        raise ValueError('distinct masks collapsed to the same label')
    bdd.cache_clear()
    return [(0, 0, 0), (0, 0, 0)] + [(var+1, lo, hi) for var, lo, hi in table], roots


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    out = parser.parse_args().output
    models = solutions(12)
    if len(models) != 14200:
        raise ValueError('incorrect independent solution enumeration')
    rows = [measure(models, 48, width) for width in (1, 2, 3, 4, 6, 8, 12, 16)]
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open('w', newline='') as stream:
        writer = csv.DictWriter(stream, rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


if __name__ == '__main__':
    main()
