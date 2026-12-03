#!/usr/bin/env python3
"""Tune cooperative binary Apply on Life 4x4 and validate on the fixed 6x4 input."""
import argparse
import csv
import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
from shutil import copyfileobj
from statistics import median
import subprocess

from experiment import BUILD, ROOT, cube_configs, gpu
from mixed_experiment import DEFAULT_JAVA, collect, cpu, cuda


def life(rows, mode, cutoff=0, *options):
    command, env, parser = cuda(f'life{rows}', 1, *options)
    command[4] = cutoff
    if mode != 'staged':
        command.append('--compact-life')
    if mode in ('projection', 'all'):
        command.append('--projection-grid' if mode == 'projection' else '--all-grid')
    return command, env, parser


def read_rows(path):
    with path.open(newline='') as source:
        return list(csv.DictReader(source))


def profile_layers(source, step_path, out):
    steps = {r['step']: r for r in read_rows(step_path)}
    counts = {}
    for step in steps.values():
        stats = counts.setdefault(step['operation'], dict(commands=0, submitted_layers=0, empty_layers=0,
                                                         active_1_to_128=0, active_above_128=0, pairs=0, launches=0))
        stats['commands'] += 1
        stats['launches'] += int(step['launches'])
    with source.open(newline='') as layers:
        for layer in csv.DictReader(layers):
            step = steps[layer['step']]
            if not int(step['first_field']) <= int(layer['field']) < int(step['past_last_field']):
                continue
            stats = counts[step['operation']]
            pairs = int(layer['pairs'])
            category = 'active_above_128' if pairs > 128 else 'active_1_to_128' if pairs else 'empty_layers'
            stats[category] += 1
            stats['pairs'] += pairs
            stats['submitted_layers'] += 1
    with (out / 'baseline-layer-summary6x4.csv').open('w', newline='') as summary:
        writer = csv.DictWriter(summary, ['operation', *next(iter(counts.values()))])
        writer.writeheader()
        writer.writerows(dict(operation=op, **stats) for op, stats in sorted(counts.items()))
    with source.open('rb') as layers, gzip.open(out / 'baseline-layers6x4.csv.gz', 'wb') as compressed:
        copyfileobj(layers, compressed)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output', required=True, type=Path)
    p.add_argument('--stage', choices=('all', 'tune', 'profile', 'verify', 'cold', 'warm', 'regression'), default='all')
    p.add_argument('--java-home', type=Path, default=Path(os.environ.get('JAVA_HOME', DEFAULT_JAVA)))
    p.add_argument('--repeats', type=int, default=5)
    p.add_argument('--timeout', type=int, default=150)
    args = p.parse_args()
    if min(args.repeats, args.timeout) < 1:
        p.error('positive repetitions and timeout required')
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    nvrtc = (BUILD / 'build-versions.txt').read_text().splitlines()
    if args.stage != 'regression' and not any('-DPROJECTION_GRID=1' in line for line in nvrtc):
        p.error('rebuild with NDD_CUDA_DEVICE_INCLUDE pointing to complete CUDA headers')

    def save(name, workload, scale, expected, configs, repeats=args.repeats, **options):
        file = out / f'projection-{name}.csv'
        collect(file, workload, scale, expected, configs, repeats, args.timeout, **options)
        return read_rows(file)

    def info(*argv):
        return subprocess.check_output(argv, cwd=ROOT, text=True).strip()

    images = [BUILD / f'domain{domain}.cubin' for domain in (2, 16, 256)]
    digests = {str(path.relative_to(ROOT)): sha256(path.read_bytes()).hexdigest()
               for path in [BUILD / 'bench', *images]}
    selection = out / 'selection.json'
    if args.stage in ('all', 'tune'):
        candidates = [('staged', life(4, 'staged')), ('compact', life(4, 'compact'))]
        grid_modes = {f'{mode}-{cutoff}': (mode, cutoff)
                      for mode in ('projection', 'all') for cutoff in (0, 32, 128, 512)}
        candidates += [(name, life(4, mode, cutoff)) for name, (mode, cutoff) in grid_modes.items()]
        rows = save('tuning4x4', 'game-of-life', 4, 0, candidates)
        times = {name: median(float(r['execution_wall_ms']) for r in rows if r['config'] == name)
                 for name, _ in candidates}
        best_projection = min((k for k in grid_modes if k.startswith('projection-')), key=times.__getitem__)
        best_all = min((k for k in grid_modes if k.startswith('all-')), key=times.__getitem__)
        selection.write_text(json.dumps(dict(selection_grid='4x4', blocks=32, threads=128, repetitions=args.repeats,
                                             criterion='minimum execution-wall median per cooperative mode',
                                             timings_ms=times, projection_cutoff=grid_modes[best_projection][1],
                                             all_cutoff=grid_modes[best_all][1], digests=digests,
                                             compact_arena={'4x4_cache_log2': 23, '6x4_primary_cache_log2': 26,
                                                            '6x4_tight_cache_log2': 25}), indent=2) + '\n')
        if args.stage == 'tune':
            return
    selected = json.loads(selection.read_text())
    if selected['digests'] != digests:
        raise RuntimeError('the executable or CUDA image changed after tuning')
    projection_cutoff = selected['projection_cutoff']
    all_cutoff = selected['all_cutoff']

    def gpu_modes(size):
        return [('gpu-staged', life(size, 'staged')), ('gpu-compact', life(size, 'compact')),
                ('gpu-exist-grid', life(size, 'projection', projection_cutoff)),
                ('gpu-all-grid', life(size, 'all', all_cutoff))]

    metadata = dict(device=info('nvidia-smi', '--query-gpu=name,driver_version,memory.total', '--format=csv,noheader'),
                    repo=info('git', 'rev-parse', 'HEAD'), native=info('git', '-C', ROOT / 'libraries/ndd-parallel', 'rev-parse', 'HEAD'),
                    nvrtc=nvrtc, digests=digests,
                    acceptance=dict(cold_gpu_speedup=1.20, explicit_arena_reduction=0.50,
                                    minimum_speedup_over_fastest_cpu=1.20, repeats=args.repeats),
                    options=dict(symmetry='none', projection_cutoff=projection_cutoff, all_cutoff=all_cutoff))
    (out / f'metadata-{args.stage}.json').write_text(json.dumps(metadata, indent=2) + '\n')

    if args.stage in ('all', 'profile'):
        layer_path = BUILD / 'projection-layers6-current.csv'
        step_path = out / 'baseline-operators6x4.csv'
        save('profile-layers6x4', 'game-of-life', 6, 0,
             [('gpu-staged', life(6, 'staged', 0, '--diag', layer_path))], 1)
        save('profile-commands6x4', 'game-of-life', 6, 0,
             [('gpu-staged', life(6, 'staged', 0, '--step-log', step_path))], 1)
        profile_layers(layer_path, step_path, out)

    if args.stage in ('all', 'verify'):
        for size, instructions in ((4, 248), (6, 348)):
            modes = gpu_modes(size)
            if size == 6:
                modes += [('gpu-all-grid-tight', life(6, 'all', all_cutoff, '--cache-log2', 25))]
            configs = []
            for name, (command, env, parser) in modes:
                configs.append((name, (command + ['--step-log', out / f'operators-{size}x4-{name}.csv',
                                                  '--verify', 'sample', '--prefix-log', out / f'prefix-{size}x4-{name}.csv'],
                                       env, parser)))
            save(f'verified{size}x4', 'game-of-life', size, 0, configs, 1)
            def gpu_prefixes(name):
                path = out / f'prefix-{size}x4-{name}.csv'
                return [tuple(r[key] for key in ('step','operation','quantified_field','gpu_count_high_word','gpu_count_low_word'))
                        for r in read_rows(path)]
            prior = ROOT / 'results/diagnostics/ndd-gpu-resident/mixed' / f'prefix-life{size}x4.csv'
            baseline = gpu_prefixes('gpu-staged')
            assert len(baseline) == instructions
            if prior.is_file():
                assert baseline == [tuple(r[key] for key in ('step','operation','quantified_field','gpu_count_high_word','gpu_count_low_word'))
                                    for r in read_rows(prior)]
            for name, _ in modes[1:]:
                if gpu_prefixes(name) != baseline:
                    raise RuntimeError(f'{name} prefix counts differ from staged {size}x4')
        save('mixed2-grid', 'truth-table', 2, 1, [('gpu-grid', cuda('mixed2', 1, '--all-grid'))], 1)
        capacity = [('gpu-staged', life(4, 'staged', 0, '--node-limit', 1<<20)),
                    ('gpu-grid', cuda('life4', 1, '--all-grid', '--node-limit', 1<<20))]
        failed = save('capacity', 'game-of-life', 4, 0, capacity, 1, require_ok=False)
        if any(r['status'] != 'capacity' or r['error'] != '1' for r in failed) or any(
            failed[0][key] != failed[1][key] for key in ('completed', 'solutions', 'fail_field')
        ):
            raise RuntimeError('the bounded cooperative run did not preserve the same prefix as staged')

    if args.stage in ('all', 'cold'):
        configs = gpu_modes(6) + [('gpu-all-grid-tight', life(6, 'all', all_cutoff, '--cache-log2', 25))]
        configs += [(f'cpu-{mode.lower()}', cpu('game-of-life', mode, args.java_home, '-n', 6, '-n', 4, '-s', 'none'))
                    for mode in ('BDD', 'BITSET', 'serial')]
        rows = save('cold6x4', 'game-of-life', 6, 0, configs)
        groups = {name: [r for r in rows if r['config'] == name] for name, _ in configs}
        walls = {name: median(float(r['process_wall_ms']) for r in group) for name, group in groups.items()}
        fastest_cpu = min((name for name in groups if name.startswith('cpu-')), key=walls.__getitem__)
        staged, candidate = groups['gpu-staged'], groups['gpu-all-grid']
        paired = [float(a['process_wall_ms']) / float(b['process_wall_ms']) for a, b in zip(staged, candidate, strict=True)]
        memory = int(candidate[0]['device_bytes']) / int(staged[0]['device_bytes'])
        versus_cpu = walls[fastest_cpu] / walls['gpu-all-grid']
        speedup = walls['gpu-staged'] / walls['gpu-all-grid']
        (out / 'acceptance.json').write_text(json.dumps(dict(wall_medians_ms=walls, fastest_cpu=fastest_cpu,
                                                            speedup_over_staged=speedup, paired_speedups=paired,
                                                            speedup_over_cpu=versus_cpu, arena_reduction=1-memory,
                                                            passed=args.repeats>=5 and min(speedup, versus_cpu)>=1.20
                                                            and memory<=0.50),
                                                       indent=2) + '\n')
    if args.stage in ('all', 'warm'):
        configs = [('gpu-staged', life(6, 'staged', 0, '--repeat', 6)),
                   ('gpu-all-grid', life(6, 'all', all_cutoff, '--repeat', 6))]
        save('warm6x4', 'game-of-life', 6, 0, configs, 2)
    if args.stage in ('all', 'regression'):
        save('queens12', 'nqueens', 12, 14200, [('gpu-and', (gpu(12, 32, 0), {}, None))])
        save('ttt62', 'tic-tac-toe', 62, 56321,
             [(name, (command, {}, None)) for name, command in cube_configs(62, 32, 0, '--repeat', 1)])


if __name__ == '__main__':
    main()
