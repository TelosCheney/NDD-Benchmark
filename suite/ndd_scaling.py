"""Inputs and backend commands for the NDD-only comparison."""
import csv
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments/ndd-gpu/resident/multiblock"))
from experiment import BUILD, GPU_KEYS, NATIVE, run
from mixed_experiment import DEFAULT_JAVA, PER_OP, cpu
from scripts.run_benchmarks import document
from suite.scale import TICTACTOE_FIXED_O

CASES = {
    'nqueens': dict(zip(map(str, range(8, 15)), [92, 352, 724, 2680, 14200, 73712, 365596])),
    'tic-tac-toe': dict(zip(map(str, range(54, 65, 2)), [529, 957, 5293, 13926, 56321, 136288])),
    'game-of-life': dict.fromkeys(['4x4', '5x4', '6x4', '7x4'], 0),
}
TARGETS = ('NDD', 'NDD-Parallel', 'NDD-GPU')


def cpu_config(task, instance, target, home, prepared):
    serial = target == 'NDD'
    workers = 1 if serial else 6
    engine = BUILD.parent
    if prepared:
        java = prepared / 'java'
        native = prepared / 'ndd-parallel'
        executables = prepared / 'native-benchmarks-java/src'
    else:
        java = engine / 'java'
        native = NATIVE
        executables = ROOT / '.build/native-benchmarks-java/src'
    if task == 'nqueens':
        if serial:
            cp = os.pathsep.join(map(str, [java / 'NDD-main', *sorted((java / 'deps').glob('*.jar'))]))
            command = [home / 'bin/java', '-Xmx8192m', '-Xss16m', '-XX:ActiveProcessorCount=1',
                       '-cp', cp, 'application.nqueen.NDDSolution', instance]
        else:
            command = [native / 'ndd_parallel_queens', instance, workers, 8192]

        def parse(out, err):
            line = next(x for x in out.splitlines() if x.startswith('NQUEENS_METRICS '))
            items = dict(w.split('=', 1) for w in line.split()[1:])
            row = {'solutions': items['solutions'], 'nodes': items.get('ndd_nodes_created', ''),
                   'count_ms': float(items.get('count_sec', 0))*1000, 'setup_ms': float(items.get('init_sec', 0))*1000}
            return [row]

        return command, {}, parse, int(instance), 'one-hot rows'

    if task == 'game-of-life':
        side = instance.split('x')[0]
        cmd, env, parse = cpu(task, 'serial' if serial else 'BDD', home, '-n', side, '-n', 4, '-s', 'none')
        width, encoding = 1, 'single-bit fields'
    else:
        pins = [arg for pin in TICTACTOE_FIXED_O[:64-int(instance)] for arg in ('-p', pin)]
        cmd, env, _ = cpu(task, 'serial' if serial else 'BDD', home, '-n', 21, '-l', 'localized', '-g', 8, *pins)
        if not prepared:
            executables = engine / 'ttt/src'
        cmd[2] = 4096
        env.update(NDD_BENCH_FIELD_WIDTH='8', NDD_BENCH_PARALLEL_ITE='scalar', NDD_BENCH_PARALLEL_GC_INTERVAL='1024')
        width, encoding = 8, 'localized, order width 8'

        def parse(out, err):
            data = document(out)
            if data is None:
                raise ValueError('missing benchmark output')
            b = data['benchmark']
            return [dict(solutions=b['satcount']['result'], setup_ms=data['bdd package']['init time (ms)'],
                         build_ms=b['initial']['time (ms)'], apply_ms=b['apply']['time (ms)'],
                         count_ms=b['satcount']['time (ms)'])]

    cmd[0] = executables / f'java_{task}'
    if prepared:
        classpath = [java / ('NDD-main' if serial else 'NDD-Parallel')]
        if serial:
            classpath += sorted((java / 'deps').glob('*.jar'))
        env.update(NDD_BENCH_CLASSPATH=os.pathsep.join(map(str, classpath)), NDD_BENCH_JAVA_LIB=str(native / 'pndd'))
    return cmd, env, parse, width, encoding


def gpu_config(task, instance):
    options = ['--all-grid', '--no-op-events']
    extra = []
    if task == 'nqueens':
        n = int(instance)
        width = 3 if n == 8 else 4
        image, workload, cutoff = f'domain{1<<width}', instance, 0
        encoding = 'binary columns'
        if n == 14:
            options += ['--partition-first-row']
            encoding += ', first-row partitions'
    elif task == 'tic-tac-toe':
        width, image, workload, cutoff = 4, 'packed16', f'ttt{instance}', 0
        pins = ','.join(map(str, TICTACTOE_FIXED_O[:64-int(instance)]))
        options += ['--group-width', 4, '--pins', pins]
        extra = ['allocated_edges', 'peak_scratch_edges']
        encoding = 'localized, order width 8'
    else:
        width, image, workload, cutoff = 1, 'domain2', f'life{instance[0]}', 128
        options += ['--compact-life']
        extra = PER_OP
        encoding = 'single-bit fields'

    def parse(out, err):
        records = [dict(zip(GPU_KEYS + extra, row, strict=True)) for row in csv.reader(out.splitlines())]
        if task != 'nqueens' or instance != '14' or not records:
            return records
        summary = records[-1].copy()
        errors = [r for r in records if int(r['error'])]
        if errors:
            return errors[-1:]
        if len(records) != 14:
            raise ValueError('incomplete first-row partition run')
        summary['solutions'] = sum(int(r['solutions']) for r in records)
        for key in ('nodes', 'build_ms', 'apply_ms', 'count_ms', 'execution_wall_ms'):
            summary[key] = sum(float(r[key]) for r in records)
        return [summary]

    return [BUILD/'bench', BUILD/f'{image}.cubin', workload, 32, cutoff, *options], {}, parse, width, encoding
