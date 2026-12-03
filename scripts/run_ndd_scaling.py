#!/usr/bin/env python3
"""Measure serial, six-worker CPU and resident CUDA NDD in independent processes."""
import argparse
import csv
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
import shutil
from pathlib import Path
import sys
import subprocess

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from suite.ndd_scaling import BUILD, CASES, DEFAULT_JAVA, NODE_COUNTERS, TARGETS, cpu_config, gpu_config, node_counters, run

CPU_BUILD = ROOT / '.build/ndd-performance'
FIELDS = ('benchmark instance implementation repeat workers field_width encoding status detail result expected '
          'wall_sec time_sec max_rss_kb device_bytes setup_ms build_ms apply_ms exist_ms '
          'count_ms command environment stdout stderr').split() + list(NODE_COUNTERS)


def prepare(home):
    from suite import build
    build.BUILD = CPU_BUILD
    os.environ['JAVA_HOME'] = str(home)
    os.environ['PATH'] = str(home/'bin') + os.pathsep + os.environ['PATH']
    if not shutil.which('ninja'):
        os.environ.setdefault('CMAKE_GENERATOR', 'Unix Makefiles')
    for target in TARGETS[:2]:
        build.build_java(target)
    build.build_native(['tic-tac-toe','game-of-life'], TARGETS[:2], 6)
    env = {**os.environ, "PNDD_NATIVE_LIBDIR": str(build.BUILD / "ndd-parallel/pndd")}
    subprocess.run(["bash", ROOT / "experiments/ndd-gpu/resident/multiblock/build.sh"],
                   cwd=ROOT, env=env, check=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output', type=Path, default=ROOT/'.build/ndd-scaling/latest')
    javac = shutil.which('javac')
    default_home = Path(javac).resolve().parents[1] if javac else DEFAULT_JAVA
    p.add_argument('--java-home', type=Path, default=Path(os.environ.get('JAVA_HOME', default_home)))
    p.add_argument('--build', action='store_true')
    p.add_argument('--prepared', type=Path, default=CPU_BUILD, help='Use this CPU build tree')
    p.add_argument('--benchmark', nargs='+', choices=CASES, default=list(CASES))
    p.add_argument('--targets', nargs='+', choices=TARGETS, default=TARGETS)
    p.add_argument('--instance', nargs='+')
    p.add_argument('--repeats', type=int, default=1)
    p.add_argument('--timeout', type=int, default=300)
    args = p.parse_args()
    if min(args.repeats,args.timeout)<1:
        p.error('repeats and timeout must be positive')
    args.java_home = args.java_home.resolve()
    args.prepared = args.prepared.resolve()
    if args.build:
        prepare(args.java_home)
        args.prepared = CPU_BUILD
    out = args.output.resolve()
    out.mkdir(parents=True,exist_ok=True)
    selected = [(task, name, expected) for task in args.benchmark for name, expected in CASES[task].items()
                if not args.instance or name in args.instance]
    if not selected:
        p.error('no configured instances match the selection')
    log_base = ROOT / '.build/ndd-scaling/logs' / datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    completed = 0
    with (out/'metrics.csv').open('w',newline='') as file:
        writer = csv.DictWriter(file, FIELDS, lineterminator='\n')
        writer.writeheader()
        file.flush()
        for task, instance, expected in selected:
            for repeat in range(1,args.repeats+1):
                for target in args.targets if repeat%2 else reversed(args.targets):
                    cmd, env, parse, width, encoding = (gpu_config(task,instance) if target=='NDD-GPU' else
                        cpu_config(task,instance,target,args.java_home,args.prepared))
                    for v in run(cmd,target,instance,repeat,log_base/task/instance,
                                 args.timeout,environment=env,parse=parse,expected=expected):
                        wall=v['process_wall_ms']/1000
                        counts = (node_counters(task, target, (ROOT/v['stdout']).read_text(), (ROOT/v['stderr']).read_text())
                                  if v['status'] == 'ok' else {})
                        writer.writerow(dict(benchmark=task,instance=instance,implementation=target,repeat=repeat,
                            workers={'NDD':1,'NDD-Parallel':6}.get(target,''),field_width=width,encoding=encoding,
                            status=v['status'],detail=(f"exit={v['returncode']}, gpu_error={v.get('error','')}" if v['status']!='ok' else ''),
                            result=v.get('solutions',''),expected=expected,wall_sec=wall,time_sec=wall,
                            max_rss_kb=v.get('rss_kib',''),device_bytes=v.get('device_bytes',''),
                            environment=json.dumps(env),**counts,**{k:v.get(k,'') for k in
                            ('command','stdout','stderr','setup_ms','build_ms','apply_ms','exist_ms','count_ms')}))
                        file.flush()
                        completed += 1
                        print(task,instance,target,repeat,v['status'],f'{wall:.3f} s',flush=True)
    metadata = dict(repeats=args.repeats,timeout_sec=args.timeout,cpu_workers=6, rows=completed,
                    java_home=str(args.java_home),gpu_blocks=32,gpu_threads=128,
                    git_base=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
                    gpu=subprocess.getoutput('nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv,noheader'),
                    cpu=next(s.split(':',1)[1].strip() for s in Path('/proc/cpuinfo').read_text().splitlines() if s.startswith('model name')))
    if 'NDD-GPU' in args.targets:
        metadata['cuda_build'] = (BUILD/'build-versions.txt').read_text().splitlines()
        metadata['gpu_sha256'] = {name: sha256((BUILD/name).read_bytes()).hexdigest()
                                  for name in ('bench','domain2.cubin','domain8.cubin','domain16.cubin','packed16.cubin')}
    (out/'run.json').write_text(json.dumps(metadata,indent=2)+'\n')


if __name__ == '__main__':
    main()
