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
from suite.ndd_scaling import cube_size

gallery.MAIN_TARGETS = gallery.NDD_TARGETS = TARGETS
del gallery.NDD_COLORS['NDD-Origin']
gallery.NDD_COLORS['NDD-GPU'] = '#237a61'
gallery.MARKERS['NDD-GPU'] = '^'
gallery.AXES['tic-tac-toe'] = ('Unfixed cells / crosses', '未固定格数 / X 数', False)

CHARTS = tuple(chart for chart in gallery.CHARTS if chart[0] in {'time_sec','max_rss_kb'})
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


def plot_points(task, rows):
    samples = defaultdict(list)
    for row in rows:
        if row['instance'] not in CASES[task]:
            raise ValueError(f'Unknown instance {task}/{row["instance"]}')
        device_kib = float(row['device_bytes']) / 1024 if row['device_bytes'] else math.nan
        samples[row['instance'], row['implementation']].append(dict(row, device_kib=device_kib))
    series = defaultdict(list)
    for instance in CASES[task]:
        group = {target: samples[instance, target] for target in TARGETS}
        if not any(group.values()):
            continue
        row = next(group[target][0] for target in TARGETS if group[target])
        if row.get('scale'):
            scale = int(row['scale'])
        elif task == 'game-of-life':
            height, width = map(int, instance.split('x'))
            scale = height * width
        elif task == 'tic-tac-toe':
            cells, crosses = cube_size(instance)
            scale = cells if crosses == 21 else cells + 2
        else:
            scale = int(instance)
        series[row.get('series','')].append((scale, instance, group))
    return dict(series)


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
    rows = [{column: row.get(column, '') for column in FIELDS} for row in rows]
    archive_logs(rows, args.run, out)
    dump(out / 'metrics.csv', rows, FIELDS)
    if (args.run / 'run.json').resolve() != out / 'run.json':
        shutil.copyfile(args.run / 'run.json', out / 'run.json')

    tasks = [task for task in CASES if any(row['benchmark'] == task for row in rows)]
    titles = [gallery.TITLES[task] for task in tasks]
    links = ' · '.join('[{}](#{})'.format(title, title.lower().replace("'", "").replace(' ', '-'))
                       for title in titles)
    readme_path = out / 'README.md'
    limits_section = ''
    if readme_path.is_file():
        _, heading, body = readme_path.read_text().partition('\n## GPU NDD scaling limits\n')
        limits_section = (heading + body).strip()
    readme = ['# Benchmark figures', '',
              '[Interactive explorer](explorer.html) · [Raw measurements](metrics.csv) · '
              '[Run configuration](run.json) · [English README](../README.md) · [中文说明](../README.zh-CN.md)', '',
              'NDD-Parallel uses 6 workers. Runtime is cold process wall time. Each plotted point is the median '
              'of successful runs. Peak RSS includes initialization and result validation. The dashed GPU line '
              'on both memory figures shows the device reservation in MiB.', '',
              'A gap means that no successful sample was available. The CSV preserves the result and status of '
              'each attempt. Each task has four figures using the shared publication style.', '',
              '[Comparison CSV](comparison.csv) · [CPU cache diagnosis](diagnostics/life-cpu-cache/README.md)'
              + (' · [Extended workloads](diagnostics/extended-scales/README.md)'
                 if (out/'diagnostics/extended-scales/README.md').is_file() else '')
              + (' · [Upper-scale campaign](diagnostics/upper-scales/README.md)'
                 if (out/'diagnostics/upper-scales/README.md').is_file() else ''), '',
              *(['[GPU-only scaling limits for N-Queens and Game of Life](#gpu-ndd-scaling-limits)', '']
                if limits_section else []),
              links, '', '| Workload | Axis | Instances | NDD at first and last instance |',
              '| --- | --- | --- | --- |']
    explorer, comparison, sections = {}, [], []
    for task in tasks:
        data = [r for r in rows if r['benchmark'] == task]
        figures = out / task / 'figures'
        figures.mkdir(parents=True, exist_ok=True)
        for metric in gallery.NODE_METRICS:
            (figures / f'{task}_{metric}.png').unlink(missing_ok=True)
        task_rows = [dict(row, stdout=f'../{row["stdout"]}', stderr=f'../{row["stderr"]}') for row in data]
        dump(out / task / 'metrics.csv', task_rows, FIELDS)
        plotted = plot_points(task, data)
        title, axis = gallery.TITLES[task], gallery.AXES[task][0]
        labels, durations = [], []
        for operation, points in plotted.items():
            prefix = f'{operation} ' if operation else ''
            labels.append(prefix + ', '.join(gallery.instance_label(task, n, case) for n, case, _ in points))
            bookends = [gallery.sample_value(points[index][2]['NDD'], 'time_sec') for index in (0, -1)]
            durations.append(prefix + '–'.join(f'{sec:.3g} s' if math.isfinite(sec) else '—' for sec in bookends))
        readme.append(f"| {title} | {axis} | {' / '.join(labels)} | {' / '.join(durations)} |")

        item = gallery.explorer_task(task, plotted, CHARTS, False)
        item['metrics']['max_rss_kb'] = 'Peak RSS and GPU VRAM'
        for operation, points in plotted.items():
            for point, (_, name, group) in zip(item['series'][operation], points, strict=True):
                device = gallery.sample_value(group['NDD-GPU'], 'device_kib')
                if math.isfinite(device):
                    point['values'][VRAM] = {'max_rss_kb': device / 1024}
                entries = [point['values'][target] for target in TARGETS]
                serial, parallel, gpu = [entry.get('time_sec', '') for entry in entries]
                comparison.append(dict(benchmark=task, instance=name, series=operation, serial_sec=serial,
                                       parallel_sec=parallel, gpu_sec=gpu,
                                       gpu_speedup_over_serial=serial/gpu if serial and gpu else '',
                                       serial_status=entries[0].get('status','ok'),
                                       parallel_status=entries[1].get('status','ok'),
                                       gpu_status=entries[2].get('status','ok')))
        explorer[task] = item
        sections += ['', f'## {title}', '', f'[Raw measurements]({task}/metrics.csv)', '']
        for column, caption, _, log in CHARTS:
            filename = f'{task}_{column}{"_log" if log else ""}.png'
            chart_title = 'Peak RSS and GPU VRAM' if column == 'max_rss_kb' else caption
            gallery.draw(task, plotted, column, chart_title, log, figures / filename,
                         rss_overlay=('NDD-GPU', 'device_kib', VM_STYLE))
            sections.extend([f'![{title} {chart_title}{" (log scale)" if log else ""}]({task}/figures/{filename})', ''])
    dump(out / 'comparison.csv', comparison, list(comparison[0]))
    gallery.write_explorer(out, explorer, {VRAM: dict(color=VM_STYLE['color'], marker=VM_STYLE['marker'],
                           alpha=VM_STYLE['alpha'], focus=False, dash=[4, 2], metric='max_rss_kb')})
    publication = '\n'.join(readme + sections).rstrip() + '\n'
    if limits_section:
        publication += '\n' + limits_section + '\n'
    readme_path.write_text(publication)


if __name__ == '__main__':
    main()
