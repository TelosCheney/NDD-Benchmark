"""Run resident Boolean overlap probes using observed or reproducibly sampled label pairs."""
import argparse
from array import array
import csv
import gzip
from pathlib import Path
from random import Random
import struct
import subprocess

from experiment import BUILD
from field_study import measure, shared_bdd, solutions


def trace_pairs(path, width, limit=None):
    content = gzip.decompress(path.read_bytes()) if path.suffix == '.gz' else path.read_bytes()
    edges, parents, _, candidates = struct.unpack_from('<4Q', content)
    layout = '<QQI4xQQ' if width == 8 else '<QQI4x'
    start = 32 + struct.calcsize(layout)*edges
    masks = []
    for lo, hi, target, *upper in struct.iter_unpack(layout, content[32:start]):
        words = [lo, hi, *upper]
        masks.append(sum(word << (64*i) for i, word in enumerate(words)))
    pairs = []
    ranks = iter(sorted(Random(20261202).sample(range(candidates), min(limit, candidates)))) if limit else None
    target = next(ranks, None) if ranks else None
    processed = 0
    for a, b, na, nb, _ in struct.iter_unpack('<5I', content[start:]):
        stop = processed + na*nb
        if ranks is None:
            pairs.extend((x,y) for x in masks[a:a+na] for y in masks[b:b+nb])
        while target is not None and target < stop:
            x, y = divmod(target-processed, nb)
            pairs.append((masks[a+x], masks[b+y]))
            target = next(ranks, None)
        processed = stop
    if parents*20 != len(content)-start or processed != candidates or target is not None:
        raise ValueError('trace dimensions differ')
    return pairs


def corpus(pairs, width, materialize=False):
    labels = sorted({mask for pair in pairs for mask in pair})
    ids = {mask: i for i, mask in enumerate(labels)}
    words = max(1, (1 << width)//32)
    masks = b''.join(mask.to_bytes(words*4, 'little') for mask in labels)
    nodes, roots = shared_bdd(width, labels)
    offsets = [0]
    values = array('H')
    for mask in labels:
        if mask.bit_length() > (1 << width):
            raise ValueError('label exceeds domain')
        while mask:
            bit = mask & -mask
            values.append(bit.bit_length()-1)
            mask ^= bit
        offsets.append(len(values))
    queries = array('I', (ids[m] for pair in pairs for m in pair))
    expected = bytes(bool(a&b) for a,b in pairs)
    dims = struct.pack('<5I', len(pairs), words, len(labels), len(nodes), len(values))
    parts = [dims, masks, array('I',roots).tobytes(), array('I',offsets).tobytes(), values.tobytes(),
             array('I',(v for node in nodes for v in node)).tobytes(), queries.tobytes(), expected]
    if materialize:
        parts.extend((a&b).to_bytes(words*4, 'little') for a,b in pairs)
    return b''.join(parts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('--trace', type=Path, help='optional four-bit native NDD edge batch')
    parser.add_argument('--wide-trace', type=Path, help='optional eight-bit native NDD edge batch')
    parser.add_argument('--device-trace', action='append', type=Path, help='eight-bit resident GPU field layer')
    args = parser.parse_args()
    models = solutions(12)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('w', newline='') as out:
        writer = csv.writer(out)
        writer.writerow(['source','width','mode','round','pairs','nonempty','labels','bdd_nodes','kernel_ms'])
        if args.device_trace:
            probe = [BUILD/'label_probe', Path(__file__).with_name('label_probe.cpp')]
            for path in args.device_trace:
                pairs = trace_pairs(path, 8, limit=131072)
                for product in (False, True):
                    command = [*probe, '8'] if product else probe
                    output = subprocess.check_output(command, input=corpus(pairs, 8, materialize=product), timeout=180)
                    for row in csv.reader(output.decode().splitlines()):
                        writer.writerow([path.stem,8,*row])
            return
        cases = [(w,'final-sampled') for w in (4,8,12,16)]
        traces = {4: args.trace, 8: args.wide_trace}
        cases = [(w, 'apply-trace') for w, path in traces.items() if path] + cases
        for width, name in cases:
            if name == 'apply-trace':
                pairs = trace_pairs(traces[width],width)
            else:
                edges = []
                measure(models, 48, width, edges)
                random = Random(20261202)
                pairs = [(random.choice(edges),random.choice(edges)) for _ in range(131072)]
            raw = corpus(pairs,width)
            output = subprocess.check_output([BUILD/'label_probe', Path(__file__).with_name('label_probe.cpp')],
                                             input=raw, timeout=120)
            for row in csv.reader(output.decode().splitlines()):
                writer.writerow([name,width,*row])
            out.flush()


if __name__ == '__main__':
    main()
