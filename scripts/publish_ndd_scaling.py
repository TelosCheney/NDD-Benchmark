#!/usr/bin/env python3
"""Publish the NDD-only matrix with the shared benchmark gallery and explorer."""
import argparse
from collections import defaultdict
import csv
import math
from pathlib import Path
import shutil

import publish_scale_results as gallery
from run_ndd_scaling import CASES, FIELDS, ROOT, TARGETS
from suite.ndd_scaling import NODE_COUNTERS, cube_size, node_counters

gallery.MAIN_TARGETS = gallery.NDD_TARGETS = TARGETS
del gallery.NDD_COLORS['NDD-Origin']
gallery.NDD_COLORS['NDD-GPU'] = '#237a61'
gallery.MARKERS['NDD-GPU'] = '^'
gallery.AXES['tic-tac-toe'] = ('Unfixed cells / crosses', '未固定格数 / X 数', False)

VRAM = 'NDD-GPU VRAM reservation'
VM_STYLE = {**gallery.style('NDD-GPU'), 'label': VRAM, 'marker': 's',
            'linestyle': (0, (4, 2)), 'linewidth': 1.5}


def dump(path, rows, columns):
    with path.open('w', newline='') as f:
        writer = csv.DictWriter(f, columns, lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)


def archive_logs(rows, source, output):
    for row in rows:
        for key in ('stdout', 'stderr'):
            relative = Path(row[key])
            path = next((base / relative for base in (source, ROOT, output) if (base / relative).is_file()), None)
            if path is None:
                raise FileNotFoundError(relative)
            target = Path('logs') / row['benchmark'] / row['instance'] / path.name
            (output / target).parent.mkdir(parents=True, exist_ok=True)
            if path.resolve() != (output / target).resolve():
                shutil.copyfile(path, output / target)
            row[key] = str(target)
        if row['status'] == 'ok' and not all(row.get(key) for key in NODE_COUNTERS):
            row.update(node_counters(row['benchmark'], row['implementation'],
                                     (output / row['stdout']).read_text(), (output / row['stderr']).read_text()))


def plot_points(task, rows):
    samples = defaultdict(list)
    for row in rows:
        if row['instance'] not in CASES[task]:
            raise ValueError(f'Unknown instance {task}/{row["instance"]}')
        device_kib = float(row['device_bytes']) / 1024 if row['device_bytes'] else math.nan
        samples[row['instance'], row['implementation']].append(dict(row, device_kib=device_kib))
    points = []
    for instance in CASES[task]:
        group = {target: samples[instance, target] for target in TARGETS}
        if not any(group.values()):
            continue
        if task == 'game-of-life':
            height, width = map(int, instance.split('x'))
            scale = height * width
        elif task == 'tic-tac-toe':
            cells, crosses = cube_size(instance)
            scale = cells if crosses == 21 else cells + 2
        else:
            scale = int(instance)
        points.append((scale, instance, group))
    return points


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('run', type=Path)
    p.add_argument('--output', type=Path, default=ROOT / 'results')
    args = p.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    with (args.run / 'metrics.csv').open(newline='') as f:
        rows = list(csv.DictReader(f))
    if not rows:
        p.error('metrics.csv is empty')
    archive_logs(rows, args.run, out)
    dump(out / 'metrics.csv', rows, FIELDS)
    if (args.run / 'run.json').resolve() != out / 'run.json':
        shutil.copyfile(args.run / 'run.json', out / 'run.json')

    tasks = [task for task in CASES if any(row['benchmark'] == task for row in rows)]
    links = ' · '.join(f'[{gallery.TITLES[task]}](#{task})' for task in tasks)
    readme = ['# Benchmark figures', '',
              '[Interactive explorer](explorer.html) · [Raw measurements](metrics.csv) · '
              '[Run configuration](run.json) · [English README](../README.md) · [中文说明](../README.zh-CN.md)', '',
              'NDD-Parallel uses 6 workers. Runtime is cold process wall time. Each plotted point is the median '
              'of successful runs. Peak RSS includes initialization and result validation. The dashed GPU line '
              'on both memory figures shows the device reservation in MiB.', '',
              'The node figures show cumulative creation and end-of-run residency. Dark bars show label BDDs '
              'and light bars show outer NDD nodes. GPU labels are inline. The GPU N-Queens 14 creation count '
              'sums its 14 partitions and its residency is measured after the last partition.', '',
              '[Comparison CSV](comparison.csv) · [CPU cache diagnosis](diagnostics/life-cpu-cache/README.md)', '',
              links, '', '| Workload | Axis | Instances | NDD at first and last instance |',
              '| --- | --- | --- | --- |']
    explorer, comparison, sections = {}, [], []
    for task in tasks:
        data = [r for r in rows if r['benchmark'] == task]
        figures = out / task / 'figures'
        figures.mkdir(parents=True, exist_ok=True)
        for name in ('wall-time', 'wall-time-log', 'host-rss', 'host-rss-log', 'device-memory', 'speedup'):
            (figures / f'{name}.png').unlink(missing_ok=True)
        task_rows = [dict(row, stdout=f'../{row["stdout"]}', stderr=f'../{row["stderr"]}') for row in data]
        dump(out / task / 'metrics.csv', task_rows, FIELDS)
        points = plot_points(task, data)
        plotted = {'': points}
        title, axis = gallery.TITLES[task], gallery.AXES[task][0]
        bookends = [gallery.sample_value(points[index][2]['NDD'], 'time_sec') for index in (0, -1)]
        labels = ', '.join(gallery.instance_label(task, scale, name) for scale, name, _ in points)
        durations = '–'.join(f'{sec:.3g} s' if math.isfinite(sec) else '—' for sec in bookends)
        readme.append(f'| {title} | {axis} | {labels} | {durations} |')

        item = gallery.explorer_task(task, plotted, gallery.CHARTS, False)
        item['metrics']['max_rss_kb'] = 'Peak RSS and GPU VRAM'
        for point, (_, name, group) in zip(item['series'][''], points):
            device = gallery.sample_value(group['NDD-GPU'], 'device_kib')
            if math.isfinite(device):
                point['values'][VRAM] = {'max_rss_kb': device / 1024}
            times = [point['values'][target].get('time_sec', '') for target in TARGETS]
            comparison.append(dict(benchmark=task, instance=name, serial_sec=times[0], parallel_sec=times[1],
                                   gpu_sec=times[2], gpu_speedup_over_serial=times[0] / times[2] if times[0] and times[2] else '',
                                   gpu_status=point['values']['NDD-GPU'].get('status', 'ok')))
        explorer[task] = item
        sections += ['', f'## {title}', '', f'[Raw measurements]({task}/metrics.csv)', '']
        for column, caption, _, log in gallery.CHARTS:
            filename = f'{task}_{column}{"_log" if log else ""}.png'
            chart_title = 'Peak RSS and GPU VRAM' if column == 'max_rss_kb' else caption
            gallery.draw(task, plotted, column, chart_title, log, figures / filename,
                         rss_overlay=('NDD-GPU', 'device_kib', VM_STYLE))
            sections.extend([f'![{title} {chart_title}{" (log scale)" if log else ""}]({task}/figures/{filename})', ''])
    dump(out / 'comparison.csv', comparison, list(comparison[0]))
    gallery.write_explorer(out, explorer, {VRAM: dict(color=VM_STYLE['color'], marker=VM_STYLE['marker'],
                           alpha=VM_STYLE['alpha'], focus=False, dash=[4, 2], metric='max_rss_kb')})
    (out / 'README.md').write_text('\n'.join(readme + sections).rstrip() + '\n')


if __name__ == '__main__':
    main()
