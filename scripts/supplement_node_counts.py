#!/usr/bin/env python3
"""Replay successful configurations for missing counters and write a node-only table."""
import argparse
from collections import defaultdict
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
import csv
from dataclasses import replace
import fcntl
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess
from types import SimpleNamespace

from publish_scale_results import NODE_FIELDS, node_counts
from run_benchmarks import MAIN_TARGETS, NDD_TARGETS, configure_tictactoe, run_case
from suite.build import BUILD, DATA, JAVA_TARGETS, ROOT, binary_name, build_java, build_native
from suite.scale import scale_cases

KEYS = ('benchmark', 'instance', 'implementation', 'repeat')
SAMPLE_FIELDS = (*KEYS, *NODE_FIELDS, 'nodes_written', 'result', 'status', 'detail', 'stdout', 'stderr')
TABLE_FIELDS = (*KEYS, *NODE_FIELDS, 'nodes_written', 'created_source', 'alive_source',
                'release_status', 'supplemental_status', 'detail')


def read_rows(path):
    with path.open(newline='') as stream:
        return list(csv.DictReader(stream))


def key(row):
    return tuple(str(row[field]) for field in KEYS)


def missing(row):
    if row['implementation'] == 'Adiar-BDD':
        return True  # External node-file writes are collected in a separate column.
    created = node_counts([row], 'nodes_created', row['implementation'])
    alive = node_counts([row], 'nodes_alive', row['implementation'])
    return created is None or alive is None or created[2] or alive[2]


def table(path, baseline, supplemental):
    temporary = path.with_suffix('.tmp')
    with temporary.open('w', newline='') as stream:
        writer = csv.DictWriter(stream, TABLE_FIELDS)
        writer.writeheader()
        for row in baseline:
            backend = row['implementation']
            sample = supplemental.get(key(row), {})
            out = {field: row[field] for field in (*KEYS, *NODE_FIELDS)}
            out['nodes_written'] = sample.get('nodes_written', '') if sample.get('status') == 'ok' else ''
            out['release_status'] = row['status']
            out['supplemental_status'] = sample.get('status', '')
            out['detail'] = sample.get('detail', row['detail'])
            for metric, label in (('nodes_created', 'created_source'), ('nodes_alive', 'alive_source')):
                before = node_counts([row], metric, backend)
                after = node_counts([sample], metric, backend) if sample.get('status') == 'ok' else None
                use_sample = (before is None or before[2]) and after is not None and not after[2]
                selected = after if use_sample else before
                out[label] = ('supplemental' if use_sample else 'original') if selected else ''
                if selected is None:
                    out[metric] = ''
                    continue
                bdd, outer, partial = selected
                if not partial:
                    out[metric] = int(bdd + outer)
                if use_sample:
                    out[f'bdd_{metric}'] = int(bdd)
                    if backend in NDD_TARGETS:
                        out[f'ndd_{metric}'] = int(outer)
            writer.writerow(out)
    temporary.replace(path)


def measure(row, case, binary, environment, options, output, timeout):
    config = SimpleNamespace(**{**options, 'memory_mib': int(row['manager_memory_mib']),
                               'ndd_parallel_workers': int(row['workers'])})
    result = run_case(case, row['implementation'], int(row['repeat']), binary, environment,
                      config, output, timeout)
    if result['status'] == 'ok':
        compared = ('result', 'input_sha256', 'field_width', 'manager_memory_mib', 'workers')
        if row['result_nodes']:
            compared += ('result_nodes',)
        differences = [field for field in compared
                       if ('' if result.get(field) is None else str(result[field])) != row[field]]
        if differences:
            return {**result, 'status': 'wrong_result', 'detail': 'Differs from release: ' + ', '.join(differences)}
        written = re.search(r'^DD_NODES_WRITTEN (\d+)$', (output / result['stderr']).read_text(), re.M)
        if written:
            result['nodes_written'] = written[1]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=BUILD / 'node-supplement')
    parser.add_argument('--jobs', type=int, default=6)
    parser.add_argument('--memory-mib', type=int, default=12800, help='Total predicted RSS of concurrent cases')
    parser.add_argument('--build-jobs', type=int, default=6)
    parser.add_argument('--targets', nargs='+', choices=MAIN_TARGETS, default=MAIN_TARGETS)
    parser.add_argument('--retry-failed', action='store_true')
    opts = parser.parse_args()
    if min(opts.jobs, opts.memory_mib, opts.build_jobs) <= 0:
        parser.error('Resource limits must be positive')
    output = opts.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    release = ROOT / 'results'
    baseline = read_rows(release / 'metrics.csv')
    metadata = json.loads((release / 'run.json').read_text())
    options = {**metadata['args'], 'life_projection': 'memoized'}
    parallel = metadata.get('implementation_reruns', {}).get('NDD-Parallel')
    if parallel:
        parallel_args = json.loads((release / parallel[0]).read_text())['args']
        options['ndd_parallel_gc_interval'] = parallel_args['ndd_parallel_gc_interval']
    cases = {}
    for task in options['benchmark']:
        for case in scale_cases(task, DATA, metadata['scale_config'].get(task)):
            if task == 'tic-tac-toe':
                case = configure_tictactoe(case, options['ttt_layout'], options['ttt_field_width'])
            if task == 'cnf':
                case = replace(case, field_width=options['cnf_field_width'])
            if task == 'knights-tour':
                case = replace(case, field_width=case.field_width * options['knights_field_steps'])
            cases[task, case.id] = case
    checkpoints = output / 'samples.csv'
    metadata_path = output / 'run.json'
    baseline_sha = hashlib.sha256((release / 'metrics.csv').read_bytes()).hexdigest()
    checkpoint_fields = SAMPLE_FIELDS
    if checkpoints.exists() and json.loads(metadata_path.read_text())['baseline_sha256'] != baseline_sha:
        parser.error('The checkpoints belong to a different performance CSV')
    if checkpoints.exists():
        with checkpoints.open(newline='') as stream:
            checkpoint_fields = tuple(csv.DictReader(stream).fieldnames or SAMPLE_FIELDS)
        if set(checkpoint_fields) != set(SAMPLE_FIELDS):
            parser.error('The checkpoint columns do not match this version of the runner')
    done = {key(row): row for row in read_rows(checkpoints)} if checkpoints.exists() else {}
    table(output / 'node-statistics.csv', baseline, done)
    plan = defaultdict(list)
    for row in baseline:
        previous = done.get(key(row))
        should_run = previous is None or (opts.retry_failed and previous['status'] != 'ok')
        if row['status'] == 'ok' and row['implementation'] in opts.targets and missing(row) and should_run:
            plan[row['implementation']].append(row)
    print(f'{sum(map(len, plan.values()))} supplemental cases across {len(plan)} backends', flush=True)
    metadata_path.write_text(json.dumps({
        'baseline_sha256': baseline_sha,
        'process_timeout': options['timeout'], 'jobs': opts.jobs, 'rss_budget_mib': opts.memory_mib,
        'targets': opts.targets,
        'scope': 'Successful release cases with missing comparable node counters, plus Adiar node-file writes',
    }, indent=2) + '\n')
    environments, binaries, build_failures = {}, {}, {}
    with (BUILD / 'build.lock').open('w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        java_workloads = {r['benchmark'] for backend in plan if backend in JAVA_TARGETS for r in plan[backend]}
        if java_workloads:
            java_binary = build_native(java_workloads, ['JDD'], opts.build_jobs)
        for backend in MAIN_TARGETS:
            if backend not in plan:
                continue
            try:
                if backend in JAVA_TARGETS:
                    environments[backend] = build_java(backend)
                    binaries[backend] = java_binary
                    if backend == 'NDD-Origin' and any(r['benchmark'] == 'game-of-life' for r in plan[backend]):
                        environments['NDD-Origin-memoized'] = build_java(backend, memoized_origin=True)
                else:
                    workloads = {r['benchmark'] for r in plan[backend]}
                    binaries[backend] = build_native(workloads, [backend], opts.build_jobs, node_statistics=True)
            except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError) as exc:
                build_failures[backend] = str(exc)
                print(f'Build failed for {backend}: {exc}', flush=True)

    def execute(row, destination):
        task, instance, backend = key(row)[:3]
        local_options = {**options, 'life_projection': 'memoized' if task == 'game-of-life' else 'native'}
        env_key = 'NDD-Origin-memoized' if backend == 'NDD-Origin' and task == 'game-of-life' else backend
        environment = {**environments.get(env_key, {}), 'NDD_BENCH_NODE_STATS': '1'}
        binary = binaries[backend] / binary_name(task, backend)
        return measure(row, cases[task, instance], binary, environment, local_options, destination, options['timeout'])

    def store(result, writer, stream):
        writer.writerow({field: result.get(field) for field in SAMPLE_FIELDS})
        stream.flush()
        done[key(result)] = result
        if len(done) % 25 == 0:
            table(output / 'node-statistics.csv', baseline, done)
        print(*(result[field] for field in KEYS[:3]), result['status'],
              *(result.get(field, '') for field in ('nodes_created', 'nodes_alive', 'nodes_written')), flush=True)

    pending = []
    with checkpoints.open('a', newline='') as stream:
        writer = csv.DictWriter(stream, checkpoint_fields)
        if not checkpoints.stat().st_size:
            writer.writeheader()
        for backend, rows in plan.items():
            if not rows or backend in build_failures:
                continue
            # Use the smallest and a medium case in the first family with both.
            family = [r for r in baseline if r['status'] == 'ok' and r['implementation'] == backend
                      and r['benchmark'] == rows[0]['benchmark']]
            pilots = list({key(r): r for r in (family[0], family[len(family) // 2])}.values())
            pilot_ok = True
            for row in pilots:
                if key(row) in done and done[key(row)]['status'] == 'ok':
                    continue
                result = execute(row, output / 'pilot')
                valid_counters = ('nodes_written' in result if backend == 'Adiar-BDD' else all(
                    node_counts([result], metric, backend) for metric in ('nodes_created', 'nodes_alive')))
                if result['status'] != 'ok' or not valid_counters:
                    print(f'Pilot failed for {key(row)}: {result.get("detail", "missing counters")}', flush=True)
                    pilot_ok = False
                    break
                print('pilot', backend, row['instance'], 'phase seconds', result.get('time_sec'),
                      result.get('count_sec'), result.get('quantify_sec'), 'RSS KiB', result.get('max_rss_kb'),
                      'release timing/RSS', row['time_sec'], row['count_sec'], row['quantify_sec'], row['max_rss_kb'],
                      'release node counters', *(row[field] for field in NODE_FIELDS),
                      'outer/label created', result.get('ndd_nodes_created'), result.get('bdd_nodes_created'),
                      'outer/label resident', result.get('ndd_nodes_alive'), result.get('bdd_nodes_alive'), flush=True)
                if missing(row):
                    result.update({name: f'pilot/{result[name]}' for name in ('stdout', 'stderr')})
                    store(result, writer, stream)
            if pilot_ok:
                pending.extend(r for r in rows if key(r) not in done or done[key(r)]['status'] != 'ok')

        pending.sort(key=lambda r: float(r['wall_sec']), reverse=True)
        with ThreadPoolExecutor(max_workers=opts.jobs) as pool:
            active = {}
            while pending or active:
                available = opts.memory_mib - sum(active.values())
                index = 0
                while len(active) < opts.jobs and index < len(pending):
                    row = pending[index]
                    reserve = max(512, math.ceil(int(row['max_rss_kb']) * 1.2 / 1024 + 256))
                    if reserve <= available or not active:
                        pending.pop(index)
                        active[pool.submit(execute, row, output)] = reserve
                        available -= reserve
                    else:
                        index += 1
                finished, _ = wait(active, return_when=FIRST_COMPLETED)
                for future in finished:
                    del active[future]
                    store(future.result(), writer, stream)
    table(output / 'node-statistics.csv', baseline, done)


if __name__ == '__main__':
    main()
