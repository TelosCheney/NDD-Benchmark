"""Compare equivalent four- and eight-bit constraint chains and persistent label storage."""
import argparse
import csv
import gzip
from hashlib import sha256
import json
from pathlib import Path
from shutil import copyfileobj
from statistics import median
import struct
import subprocess

from experiment import BUILD, GPU_KEYS, ROOT, TICTACTOE_FIXED_O
from mixed_experiment import collect
from projection_experiment import life, read_rows

CASES = {'queens12': ('12', 12, 14200, 78), 'ttt62': ('ttt62', 62, 56321, 77)}


def configuration(case, width, backend='inline', *options):
    workload, _, _, _ = CASES[case]
    image = 'packed16' if width == 4 else 'domain256'
    if backend != 'inline':
        image += '-' + backend
    command = [BUILD / 'bench', BUILD / f'{image}.cubin', workload, 32, 0, '--all-grid',
               '--no-op-events', '--group-width', width, *options]
    if case == 'ttt62':
        command += ['--pins', ','.join(map(str, TICTACTOE_FIXED_O[:2]))]
    columns = GPU_KEYS + ['allocated_edges', 'peak_scratch_edges']
    if '--label-metrics' in options:
        columns += ['distinct_labels', 'value_bytes']
    return command, {}, lambda data, err: [dict(zip(columns, row, strict=True)) for row in csv.reader(data.splitlines())]


def table(path, case, configurations, repeats, timeout):
    _, n, expected, _ = CASES[case]
    collect(path, case, n, expected, configurations, repeats, timeout,
            extra_columns=['distinct_labels', 'value_bytes'])


def compare_prefixes(path):
    rows = read_rows(path)
    return [int(r['satcount']) for r in rows], max(int(r['reachable_edges']) for r in rows), rows[-1]


def profile(out, timeout):
    layer_file = BUILD / 'fields-life6-layers.csv'
    op_file = out / 'life6-operators.csv'
    runs = [('layers', life(6, 'compact', 128, '--diag', layer_file)),
            ('operators', life(6, 'compact', 128, '--step-log', op_file))]
    collect(out / 'life6-analysis.csv', 'life6', 6, 0, runs, 1, timeout)
    commands = {row['step']: row for row in read_rows(op_file)}
    with layer_file.open('rb') as source, gzip.open(out / 'life6-layers.csv.gz', 'wb') as archive:
        copyfileobj(source, archive)
    wide = []
    for row in read_rows(layer_file):
        op = commands[row['step']]
        if (op['operation'] == 'EXIST' and int(row['pairs']) > 128
                and int(op['first_field']) <= int(row['field']) < int(op['past_last_field'])):
            wide.append(row)
    with (out / 'life6-wide-exist.csv').open('w', newline='') as file:
        writer = csv.DictWriter(file, wide[0].keys())
        writer.writeheader()
        writer.writerows(wide)

    traces = []
    manifest = {}
    for case in CASES:
        layers = out / f'{case}-wide-layers.csv'
        staged = configuration(case, 8, 'inline', '--diag', layers)
        staged[0].remove('--all-grid')
        table(out / f'{case}-wide-profile.csv', case, [('staged', staged)], 1, timeout)
        peak = max(read_rows(layers), key=lambda row: int(row['candidates']))
        trace = BUILD / f'{case}-real-operands.bin'
        config = configuration(case, 8, 'inline', '--capture-layer', f"{peak['step']}:{peak['field']}:{trace}")
        table(out / f'{case}-trace.csv', case, [('captured', config)], 1, timeout)
        traces += ['--device-trace', trace]
        with trace.open('rb') as source:
            edges, parents, requests, candidates = struct.unpack('<4Q', source.read(32))
        manifest[case] = dict(step=int(peak['step']), field=int(peak['field']), edges=edges, parents=parents,
                              requests=requests, candidates=candidates, sampled=min(candidates, 131072), seed=20261202,
                              trace=str(trace.relative_to(ROOT)), sha256=sha256(trace.read_bytes()).hexdigest())
    (out / 'operand-manifest.json').write_text(json.dumps(manifest, indent=2)+'\n')
    subprocess.run(['python3', Path(__file__).with_name('label_experiment.py'), out / 'actual-label-probe.csv', *traces],
                   cwd=ROOT, check=True, timeout=timeout*4)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('output', type=Path)
    p.add_argument('--stage', choices=('groups', 'labels', 'profile'), default='groups')
    p.add_argument('--repeats', type=int, default=5)
    p.add_argument('--timeout', type=int, default=150)
    args = p.parse_args()
    if min(args.repeats, args.timeout) < 1:
        p.error('positive repetitions and timeout are required')
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    if args.stage == 'profile':
        profile(out, args.timeout)
        return
    summarize = {}
    for case, (_, _, expected, steps) in CASES.items():
        modes = [(f'width{w}', w, 'inline') for w in (4, 8)] if args.stage == 'groups' else [
            (mode, 8, mode) for mode in ('inline', 'shared', 'sparse')]
        prefix_files = {name: out / f'{case}-{args.stage}-{name}-prefix.csv' for name, _, _ in modes}
        backend_options = ['--label-metrics'] if args.stage == 'labels' else []
        for label, extra, repeats in [('validate', ['--verify', 'sample'], 1), ('cold', [], args.repeats),
                                      ('warm', ['--repeat', 6], 2)]:
            configurations = []
            for name, width, backend in modes:
                options = extra + backend_options
                if label == 'validate':
                    options += ['--prefix-report', prefix_files[name]]
                    if args.stage == 'labels':
                        options += ['--collect-packed', out / f'{case}-{name}-gc.csv']
                configurations.append((name, configuration(case, width, backend, *options)))
            result = out / f'{case}-{args.stage}-{label}.csv'
            table(result, case, configurations, repeats, args.timeout)
            if label == 'validate':
                prefixes = [compare_prefixes(prefix_files[name])[0] for name, _, _ in modes]
                if any(len(prefix) != steps or prefix[-1] != expected or prefix != prefixes[0] for prefix in prefixes):
                    raise RuntimeError(f'{case} prefix cardinalities differ')
                if args.stage == 'labels' and len({f.read_bytes() for f in prefix_files.values()}) != 1:
                    raise RuntimeError(f'{case} reachable prefix shape differs across label layouts')
        cold = read_rows(out / f'{case}-{args.stage}-cold.csv')
        hot = read_rows(out / f'{case}-{args.stage}-warm.csv')
        summary = {}
        for name, width, mode in modes:
            profiles = [r for r in cold if r['config'] == name]
            warm = [r for r in hot if r['config'] == name and int(r['iteration']) > 1]
            _, max_edges, final = compare_prefixes(prefix_files[name])
            summary[name] = dict(reachable_edges_peak=max_edges, reachable_edges_final=int(final['reachable_edges']),
                                 reachable_nodes_final=int(final['reachable_nodes']),
                                 warm_execution_ms=median(float(r['execution_wall_ms']) for r in warm))
            for key in ('process_wall_ms','build_ms','execution_wall_ms','apply_ms','device_bytes','nodes',
                        'allocated_edges','peak_scratch_edges','distinct_labels','value_bytes'):
                if profiles[0].get(key):
                    summary[name][key] = median(float(r[key]) for r in profiles)
        summarize[case] = summary
    files = [BUILD/'bench', BUILD/'packed16.cubin', BUILD/'domain256.cubin']
    if args.stage == 'labels':
        files += [BUILD/f'domain256-{mode}.cubin' for mode in ('shared', 'sparse')]
    (out/f'{args.stage}-medians.json').write_text(json.dumps(summarize, indent=2) + '\n')
    (out/f'{args.stage}-metadata.json').write_text(json.dumps(dict(
        revision=subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
        device=subprocess.check_output(['nvidia-smi','--query-gpu=name,driver_version,memory.total','--format=csv,noheader'],text=True).strip(),
        repeats=args.repeats, blocks=32, threads=128, cutoff=0, ttt_order_width=8,
        sha256={f.name: sha256(f.read_bytes()).hexdigest() for f in files}), indent=2) + '\n')


if __name__ == '__main__':
    main()
