"""Extended scale families and CPU configuration for the NDD benchmark."""
from dataclasses import replace
from functools import lru_cache
from pathlib import Path

from suite.build import DATA, binary_name
from suite.scale import scale_cases

SIZES = {
    'hamiltonian-cycle': ((9, 4), (10, 4), (11, 4), (12, 4), (13, 4)),
    'knights-tour': ((8, 3), (9, 3), (10, 3)),
    'cnf': (640, 960, 1280, 1600),
    'picotrav': (1536, 2560, 3072, 4096),
    'qbf': (1536, 2048, 3072, 4096, 5120, 6144),
    'apply': (60, 64, 68, 72, 80, 112, 144, 192, 224),
    'relprod': (50, 56, 60, 62, 80, 104, 128),
    'mcnet': (40, 52, 56, 60, 72, 80),
}
GRID_COUNTS = {
    'hamiltonian-cycle': (596, 1517, 3846, 9770, 24794),
    'knights-tour': (792, 1120, 6096),
}
WIDTHS = {'cnf': 4, 'knights-tour': 10}
MEMORY = {'knights-tour': 12288, 'cnf': 8192, 'hamiltonian-cycle': 4096, 'picotrav': 8192,
          'qbf': 4096, 'mcnet': 4096}
PARALLEL_INTERVALS = {'apply': 1024, 'hamiltonian-cycle': 4096, 'picotrav': 4096, 'mcnet': 4096}


def case_ids():
    for task, sizes in SIZES.items():
        if task in GRID_COUNTS:
            yield task, {f'{h}x{w}': str(count) for (h, w), count in zip(sizes, GRID_COUNTS[task], strict=True)}
            continue
        suffixes = {'apply': ('-and', '-or'), 'relprod': ('-next', '-prev')}.get(task, ('',))
        yield task, {f'{n}{suffix}': None for n in sizes for suffix in suffixes}


@lru_cache
def extended_case(task, instance):
    scale = (tuple(map(int, instance.split('x'))) if task in GRID_COUNTS else int(instance.split('-')[0]))
    case = next(c for c in scale_cases(task, DATA, (scale,)) if c.id == instance)
    expected = (dict(case_ids())[task][instance] if task in GRID_COUNTS else case.expected)
    return replace(case, expected=expected, field_width=WIDTHS.get(task, case.field_width))


def extended_cpu(task, case, target, prepared, command, env):
    command[0] = Path(prepared) / 'native-benchmarks-java/src' / binary_name(task, target)
    command[2] = MEMORY.get(task, 2048)
    if target == 'NDD' and task == 'hamiltonian-cycle' and case.scale >= 52:
        command[2] = 8192
    if target == 'NDD' and task == 'qbf' and case.scale > 4096:
        command[2] = 12288
    if task == 'apply' and case.scale > 72:
        command[2] = 4096
        cache_log2 = 24 if target == 'NDD-Parallel' and case.scale >= 224 else 22 if case.scale >= 192 else 21
        env['NDD_BENCH_SERIAL_CACHE_ENTRIES' if target == 'NDD' else
            'NDD_BENCH_PARALLEL_CACHE_ENTRIES'] = str(2**cache_log2)
    env.update(NDD_BENCH_FIELD_WIDTH=str(case.field_width),
               NDD_BENCH_PARALLEL_GC_INTERVAL=str(PARALLEL_INTERVALS.get(task, 128)))
    # Avoid cache thrashing as the large constraint sets revisit subproblems.
    if task in {'hamiltonian-cycle', 'knights-tour', 'cnf', 'mcnet'}:
        env['NDD_BENCH_SERIAL_CACHE_ENTRIES' if target == 'NDD' else
            'NDD_BENCH_PARALLEL_CACHE_ENTRIES'] = str(2**21)
    if target == 'NDD' and task == 'knights-tour':
        env['NDD_BENCH_SERIAL_NODES'] = '15000000'
