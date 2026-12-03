"""Compare staged, single-command and multi-command scheduling on the same CUDA image."""
import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import subprocess

from experiment import BUILD, GPU_KEYS, ROOT, cube_configs, gpu
from mixed_experiment import PER_OP, collect, cuda
from projection_experiment import life, read_rows


def config(case, size, mode, extra=()):
    options = [*extra, '--time-dispatch']
    if mode != 'staged':
        options += ['--all-grid', '--no-op-events']
    if mode.startswith('chain'):
        options += ['--chain-size', mode.removeprefix('chain')]
    if case == 'life':
        command = life(size, 'compact', 128, *options)[0]
    elif case == 'queens':
        command = gpu(size, 32, 0, *options)
    else:
        command = cube_configs(size, 32, 0, '--threads', 128, *options)[0][1]
    columns = GPU_KEYS + (['allocated_edges', 'peak_scratch_edges'] if case == 'ttt' else [])
    if case == 'life':
        columns += PER_OP
    columns += ['dispatch_ms']
    return command, {}, lambda out, err: [dict(zip(columns, row, strict=True)) for row in csv.reader(out.splitlines())]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    out = parser.parse_args().output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    projection = ROOT / 'results/diagnostics/ndd-gpu-resident/projection'
    summaries = {}
    keys = ['process_wall_ms', 'execution_wall_ms', 'submit_ms', 'apply_ms', 'dispatch_ms']
    for case, size, steps, answer in [('life', 4, 248, 0), ('life', 6, 348, 0),
                                       ('queens', 12, 78, 14200), ('ttt', 62, 77, 56321)]:
        stem = f'{case}{size}'
        full = f'chain{steps}'
        checked = []
        for mode in ['chain16', full]:
            extra = ['--verify', 'sample']
            if case == 'life':
                prefix = out / f'{stem}-{mode}-prefix.csv'
                extra += ['--prefix-log', prefix]
            checked.append((mode, config(case, size, mode, extra)))
        verify = out / f'{stem}-verify.csv'
        collect(verify, case, size, answer, checked, 1, 180, extra_columns=['dispatch_ms'])
        if case == 'life':
            baseline = read_rows(projection / f'prefix-{size}x4-gpu-all-grid.csv')
            for mode, _ in checked:
                if read_rows(out / f'{stem}-{mode}-prefix.csv') != baseline:
                    raise ValueError(f'{stem} per-command counts differ from staged reference')
        completed = {int(r['completed']) for r in read_rows(verify)}
        if completed != {steps}:
            raise ValueError(f'{stem} expected {steps} commands, got {completed}')
        if size == 4:
            continue
        modes = ['command', 'chain16', full]
        if case != 'life':
            modes.insert(0, 'staged')
        cold = out / f'{stem}-cold.csv'
        collect(cold, case, size, answer, [(m, config(case, size, m)) for m in modes], 7, 120, extra_columns=['dispatch_ms'])
        warm = out / f'{stem}-warm.csv'
        collect(warm, case, size, answer, [(m, config(case, size, m, ['--repeat', 5])) for m in modes], 2, 120, extra_columns=['dispatch_ms'])
        summary = {}
        for mode in modes:
            rows = [r for r in read_rows(cold) if r['config'] == mode]
            hot = [r for r in read_rows(warm) if r['config'] == mode and int(r['iteration']) > 1]
            summary[mode] = {k: median(float(r[k]) for r in rows) for k in keys}
            summary[mode]['warm_execution_ms'] = median(float(r['execution_wall_ms']) for r in hot)
        summaries[stem] = summary
        (out / 'medians.json').write_text(json.dumps(summaries, indent=2) + '\n')

    validate_limits(out)


def validate_limits(out):
    for domain, expected in [(2, 1), (16, 1073), (256, 16887)]:
        command = cuda(f'mixed{domain}', domain.bit_length()-1, '--all-grid', '--chain-size', '128',
                       binary='bench-wide-reference' if domain == 256 else 'bench')
        collect(out / f'mixed{domain}.csv', 'truth-table', domain, expected, [('full', command)], 1, 45)
    # Deliberately overflow the node arena; the last committed root must survive.
    cap = out / 'capacity.csv'
    collect(cap, 'life', 4, 0, [(m, cuda('life4', 1, '--node-limit', 1 << 20, '--all-grid', *a))
                                 for m, a in [('command', []), ('chain16', ['--chain-size', 16]),
                                              ('full', ['--chain-size', 248])]], 1, 120, require_ok=False)
    for row in read_rows(cap):
        if (row['status'], row['error'], row['completed'], row['fail_field'], row['solutions']) != (
                'capacity', '1', '224', '17', '2037'):
            raise ValueError('unexpected capacity result')
    files = [BUILD / 'bench', BUILD / 'bench-wide-reference', *[BUILD / f'domain{x}.cubin' for x in (2,16,256)]]
    (out / 'metadata.json').write_text(json.dumps(dict(
        device=subprocess.check_output(['nvidia-smi','--query-gpu=name,driver_version','--format=csv,noheader'], text=True).strip(),
        build=(BUILD / 'build-versions.txt').read_text().splitlines(),
        sha256={p.name: sha256(p.read_bytes()).hexdigest() for p in files}), indent=2) + '\n')


if __name__ == '__main__':
    main()
