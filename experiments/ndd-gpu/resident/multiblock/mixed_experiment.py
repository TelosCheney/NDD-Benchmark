#!/usr/bin/env python3
"""Reproduce the resident mixed-operation validation and cold-process comparisons."""
import argparse
import csv
from hashlib import sha256
import json
from math import comb
import os
from pathlib import Path
import subprocess

from experiment import BUILD, FIELDS, GPU_KEYS, NATIVE, ROOT, cube_configs, gpu, run
from scripts.run_benchmarks import document

ENGINE = BUILD.parent
NATIVE_BENCH = ROOT / '.build/native-benchmarks-java/src'
DEFAULT_JAVA = Path.home() / '.cache/ndd-bench-tools/sysroot/usr/lib/jvm/java-17-openjdk-amd64'
DATA = ROOT / 'data/local/scale-v2'
APPLY = [DATA / 'apply' / f'64-{name}.bdd' for name in ('alternating', 'pairs')]
REL = [DATA / 'relprod' / f'44-{name}.bdd' for name in ('increment', 'states')]
PER_OP = ('and_ms or_ms diff_ms exist_ms fused_ms gc_ms collections recovered_nodes peak_live '
          'gc_recovered_errors gc_readback_bytes h2d_calls d2h_calls').split()
COLUMNS = list(dict.fromkeys(['workload', *FIELDS, *PER_OP, 'expected', 'environment']))
BLOCKS = 32


def cuda(case, width, *args, binary='bench', image=None):
    command = [BUILD / binary, BUILD / (image or f'domain{1 << width}.cubin'), case, BLOCKS, 0, *args]
    columns = GPU_KEYS + (['allocated_edges', 'peak_scratch_edges'] if width == 8 else []) + PER_OP
    return command, {}, lambda out, err: [dict(zip(columns, row, strict=True)) for row in csv.reader(out.splitlines())]


def cpu(case, labels, java_home, *args):
    serial = labels == 'serial'
    workers = 1 if serial else 6
    width = 8 if case == 'apply' else 1
    java = ENGINE / 'java'
    classpath = [java / ('NDD-main' if serial else 'NDD-Parallel-wide' if labels == 'BITSET' and width == 8 else 'NDD-Parallel')]
    if serial:
        classpath += sorted((java / 'deps').glob('*.jar'))
    engine = ENGINE / 'engine-wide' if labels == 'BITSET' and width == 8 else NATIVE
    lib_paths = [str(java_home / 'lib/server'), str(java_home / 'lib')]
    if os.environ.get('LD_LIBRARY_PATH'):
        lib_paths.append(os.environ['LD_LIBRARY_PATH'])
    env = dict(NDD_BENCH_BACKEND='SoABackend' if serial else 'ParallelNddBackend',
               NDD_BENCH_CLASSPATH=os.pathsep.join(map(str, classpath)),
               NDD_BENCH_JAVA_LIB=str(engine / 'pndd'), NDD_BENCH_FIELD_WIDTH=str(width),
               LD_LIBRARY_PATH=os.pathsep.join(lib_paths), NDD_BENCH_PARALLEL_LABELS='BDD' if serial else labels,
               NDD_BENCH_WORKERS=str(workers), NDD_BENCH_PARALLEL_GC_INTERVAL='1024' if case == 'apply' else '128',
               NDD_BENCH_PARALLEL_ITE='native', NDD_BENCH_WORKLOAD=case, NDD_GPU_MODE='native')

    def parse(out, err):
        data = document(out)
        if data is None:
            raise ValueError('missing benchmark document')
        b = data['benchmark']
        row = dict(setup_ms=data['bdd package']['init time (ms)'])
        if case == 'game-of-life':
            reach = b['reachable']
            row.update(solutions=b['satcount']['result'], count_ms=b['satcount']['time (ms)'],
                       apply_ms=reach['time[apply] (ms)'], exist_ms=reach['time[exists] (ms)'],
                       diff_ms=b['unreachable']['time (ms)'])
        else:
            op = b[case]
            build = sum(x['time (ms)'] for x in b['rebuild']) if case == 'apply' else sum(
                b[k]['time (ms)'] for k in ('relation', 'states'))
            row.update(solutions=op['satcount'], build_ms=build, apply_ms=op['time (ms)'])
            if case == 'apply':
                row['or_ms'] = row['apply_ms']
        return [row]

    return [NATIVE_BENCH / f'java_{case}', '-M', 2048, '-P', workers, *args], env, parse


def collect(path, workload, scale, expected, configs, repeats, timeout, *, require_ok=True, extra_columns=()):
    log = BUILD / 'logs' / 'mixed' / path.stem
    errors = []
    with path.open('w', newline='') as out:
        writer = csv.DictWriter(out, [*COLUMNS, *extra_columns])
        writer.writeheader()
        for i in range(1, repeats + 1):
            for name, (command, env, parser) in configs if i % 2 else reversed(configs):
                for row in run(command, name, scale, i, log, timeout, environment=env,
                               parse=parser, expected=expected):
                    writer.writerow(dict(workload=workload, expected=expected, environment=json.dumps(env), **row))
                    out.flush()
                    print(workload, name, i, row.get('iteration', 1), row['status'],
                          f"{row['process_wall_ms']:.2f} ms", flush=True)
                    if row['status'] != 'ok':
                        errors.append((name, i, row['status']))
    if require_ok and errors:
        raise RuntimeError(f'{workload} failed: {errors}')
    return errors


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output', required=True, type=Path)
    p.add_argument('--stage', choices=('all', 'life', 'other', 'validate', 'regression'), default='all')
    p.add_argument('--java-home', default=Path(os.environ.get('JAVA_HOME', DEFAULT_JAVA)), type=Path)
    p.add_argument('--repeats', default=5, type=int)
    p.add_argument('--timeout', default=180, type=int)
    args = p.parse_args()
    if min(args.repeats, args.timeout) < 1:
        p.error('repetitions and timeout must be positive')
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    def save(file, workload, scale, expected, configs, repeats=args.repeats, **options):
        return collect(out / f'{file}.csv', workload, scale, expected, configs, repeats, args.timeout, **options)

    def info(argv):
        return subprocess.check_output(argv, cwd=ROOT, text=True).strip()

    metadata = dict(driver_device=info(['nvidia-smi', '--query-gpu=name,driver_version,memory.total', '--format=csv,noheader']),
                    cpu=next(line.split(':', 1)[1].strip() for line in Path('/proc/cpuinfo').read_text().splitlines()
                             if line.startswith('model name')), repository=info(['git', 'rev-parse', 'HEAD']),
                    native_revision=info(['git', '-C', ROOT / 'libraries/ndd-parallel', 'rev-parse', 'HEAD']),
                    parameters=dict(blocks=BLOCKS, threads=128, cutoff=0, order='native default',
                                    life_symmetry='none', cold_repeats=args.repeats),
                    transfers='Synchronous copy API calls during workload; excludes diagnostic verification and '
                              'the separate 16-byte CUDA module layout readback at setup.',
                    digests={str(path.relative_to(ROOT)): sha256(path.read_bytes()).hexdigest()
                             for path in [*APPLY, *REL, *sorted(BUILD.glob('bench*')), *sorted(BUILD.glob('*.cubin'))]},
                    nvrtc=(BUILD / 'build-versions.txt').read_text().splitlines())
    (out / f'metadata-{args.stage}.json').write_text(json.dumps(metadata, indent=2) + '\n')
    apply_files = ['--files', ','.join(map(str, APPLY))]
    rel_files = ['--files', ','.join(map(str, REL))]
    for size in (4, 6):
        if args.stage in ('all', 'life'):
            configs = [('gpu-resident', cuda(f'life{size}', 1))]
            configs += [(f'cpu-{labels.lower()}', cpu('game-of-life', labels, args.java_home,
                                                     '-n', size, '-n', 4, '-s', 'none'))
                        for labels in ('BDD', 'BITSET', 'serial')]
            save(f'cold-life{size}x4', 'game-of-life', size, 0, configs)
    if args.stage in ('all', 'other'):
        configs = [('gpu-resident', cuda('apply64', 8, *apply_files))]
        configs += [(f'cpu-{labels.lower()}', cpu('apply', labels, args.java_home,
                                                 '-o', 'or', '-f', APPLY[0], '-f', APPLY[1]))
                    for labels in ('BDD', 'BITSET')]
        save('cold-apply64', 'apply', 64, 7447876800896896, configs)
        for op in ('next', 'prev'):
            configs = [('gpu-staged', cuda(op, 1, *rel_files)), ('gpu-fused', cuda(op, 1, *rel_files, '--fused')),
                       ('cpu-bitset', cpu('relprod', 'BITSET', args.java_home, '-o', op, '-r', REL[0], '-s', REL[1]))]
            save(f'cold-relprod-{op}', f'relprod-{op}', 44, comb(44, 22), configs)
        save('warm-life6x4', 'game-of-life', 6, 0,
             [('gpu-warm', cuda('life6', 1, '--repeat', 6))], 2)
    if args.stage in ('all', 'validate'):
        for w, n, answer in ((1, 2, 1), (4, 16, 1073), (8, 256, 16887)):
            binary = 'bench-wide-reference' if w == 8 else 'bench'
            save(f'validation-mixed{n}', 'truth-table', n, answer,
                 [('gpu-truth', cuda(f'mixed{n}', w, '--step-log', out / f'operators{n}.csv', binary=binary))], 1)
        save('validation-collisions', 'truth-table', 16, 1073,
             [('gpu-collisions', cuda('mixed16', 4, image='collide16.cubin'))], 1)
        for size in (4, 6):
            save(f'validation-life{size}x4', 'game-of-life', size, 0,
                 [('gpu-verified', cuda(f'life{size}', 1, '--verify', 'sample',
                                        '--prefix-log', out / f'prefix-life{size}x4.csv'))], 1)
        save('validation-apply64', 'apply', 64, 7447876800896896,
             [('gpu-verified', cuda('apply64', 8, *apply_files, '--verify', 'sample'))], 1)
        for op in ('next', 'prev'):
            save(f'validation-relprod-{op}', f'relprod-{op}', 44, comb(44, 22),
                 [('gpu-staged', cuda(op, 1, *rel_files, '--verify', 'sample',
                                      '--step-log', out / f'operators-relprod-{op}-staged.csv',
                                      '--prefix-log', out / f'prefix-relprod-{op}-staged.csv')),
                  ('gpu-fused', cuda(op, 1, *rel_files, '--verify', 'sample', '--fused',
                                     '--step-log', out / f'operators-relprod-{op}-fused.csv',
                                     '--prefix-log', out / f'prefix-relprod-{op}-fused.csv'))], 1)
        for limit, interval in ((1024, 16), (512, 16), (256, 4)):
            save(f'session-{limit}', 'session', 128, 1024,
                 [('gpu-gc', cuda('session', 1, '--node-limit', limit, '--gc', interval, '--retry',
                                  '--gc-log', out / f'gc-{limit}.csv', '--verify', 'sample'))], 1)
        errors = save('session-insufficient-gc', 'session', 128, 1024,
                      [('gpu-gc', cuda('session', 1, '--node-limit', 256, '--gc', 16, '--retry',
                                       '--gc-log', out / 'gc-insufficient.csv'))], 1, require_ok=False)
        if errors != [('gpu-gc', 1, 'capacity')]:
            raise RuntimeError('the infrequently collected bounded control did not hit capacity')
        errors = save('session-no-gc', 'session', 128, 1024,
                      [('gpu-no-gc', cuda('session', 1, '--node-limit', 256))], 1, require_ok=False)
        if errors != [('gpu-no-gc', 1, 'capacity')]:
            raise RuntimeError('the bounded control without collection did not hit capacity')
    if args.stage in ('all', 'regression'):
        save('cold-queens12', 'nqueens', 12, 14200, [('gpu-and', (gpu(12, BLOCKS, 0), {}, None))])
        save('cold-ttt62', 'tic-tac-toe', 62, 56321,
             [(name, (command, {}, None)) for name, command in cube_configs(62, BLOCKS, 0)])


if __name__ == '__main__':
    main()
