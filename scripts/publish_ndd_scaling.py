#!/usr/bin/env python3
"""Publish the three-backend NDD scaling matrix and offline explorer."""
import argparse
import csv
import json
import math
from pathlib import Path
import shutil
from statistics import median

import publish_scale_results as gallery
from run_ndd_scaling import CASES, ROOT, TARGETS

gallery.MAIN_TARGETS = TARGETS
gallery.NDD_COLORS['NDD-GPU'] = '#237a61'
gallery.MARKERS['NDD-GPU'] = '^'

CHARTS = [
    ('wall_sec', 'Cold process wall time (s)', 'wall-time', False),
    ('wall_sec', 'Cold process wall time (s)', 'wall-time-log', True),
    ('max_rss_kb', 'Peak host RSS (MiB)', 'host-rss', False),
    ('max_rss_kb', 'Peak host RSS (MiB)', 'host-rss-log', True),
    ('device_mib', 'GPU device reservation (MiB)', 'device-memory', False),
    ('speedup', 'Speedup over serial NDD (×)', 'speedup', False),
]


def draw(task, points, key, title, path, log):
    fig, ax = gallery.plt.subplots(figsize=(8, 4.2))
    x = list(range(len(points)))
    for backend in TARGETS:
        y = [p['values'][backend].get(key, math.nan) for p in points]
        if any(math.isfinite(v) for v in y):
            ax.plot(x, y, **gallery.style(backend))
    if log:
        ax.set_yscale('log')
    else:
        ax.set_ylim(bottom=0)
    if key == 'speedup':
        ax.axhline(1, color='#b3bcc5', linewidth=0.8)
    ax.set_xticks(x, [p['label'] for p in points])
    ax.set_xlabel(gallery.AXES[task][0])
    ax.set_ylabel(title)
    ax.grid(axis='y', color='#e0e5eb', linewidth=0.8)
    ax.set_axisbelow(True)
    for spine in ('top', 'right'):
        ax.spines[spine].set_visible(False)
    ax.legend(frameon=False)
    fig.suptitle(gallery.TITLES[task], x=0.12, ha='left', fontsize=15, fontweight='semibold')
    fig.tight_layout()
    fig.savefig(path, dpi=150, facecolor='white')
    gallery.plt.close(fig)


def dump(path, rows, columns):
    with path.open('w', newline='') as f:
        writer = csv.DictWriter(f, columns, lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('run', type=Path)
    p.add_argument('--output', type=Path, default=ROOT/'results')
    args = p.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    with (args.run/'metrics.csv').open(newline='') as f:
        reader = csv.DictReader(f)
        rows = list(reader)
        columns = reader.fieldnames
    for row in rows:
        for key in ('stdout', 'stderr'):
            source = args.run / row[key]
            if not source.is_file():
                source = ROOT / row[key]
            if source.is_file():
                target = Path('logs') / row['benchmark'] / row['instance'] / source.name
                (out/target).parent.mkdir(parents=True, exist_ok=True)
                if source.resolve() != (out/target).resolve():
                    shutil.copyfile(source, out/target)
                row[key] = str(target)
    dump(out/'metrics.csv', rows, columns)
    if (args.run/'run.json').resolve() != out/'run.json':
        shutil.copyfile(args.run/'run.json', out/'run.json')

    explorer = {}
    comparison = []
    readme = ['# NDD scaling results', '',
              '[Offline explorer](explorer.html) · [Raw measurements](metrics.csv) · '
              '[Comparison CSV](comparison.csv) · [Run manifest](run.json)', '',
              'Figures use medians of successful cold processes. Device memory is explicitly reserved '
              'GPU memory. Host RSS is a separate measurement. Failures appear in the CSV and explorer.', '']
    for task in CASES:
        data = [r for r in rows if r['benchmark']==task]
        if not data:
            continue
        figures = out/task/'figures'
        figures.mkdir(parents=True, exist_ok=True)
        task_rows = [dict(row, **{key: f'../{row[key]}' for key in ('stdout', 'stderr')
                                 if row[key].startswith('logs/')}) for row in data]
        dump(out/task/'metrics.csv', task_rows, columns)
        points = []
        for scale, instance in enumerate(CASES[task], 1):
            if not any(r['instance']==instance for r in data):
                continue
            values = {}
            for target in TARGETS:
                samples = [r for r in data if r['instance']==instance and r['implementation']==target]
                success = [r for r in samples if r['status']=='ok']
                entry = {}
                for column, key, factor in [('wall_sec','wall_sec',1),('max_rss_kb','max_rss_kb',1024),
                                             ('device_bytes','device_mib',2**20)]:
                    numbers = [float(r[column])/factor for r in success if r[column]]
                    if numbers:
                        entry[key] = median(numbers)
                if not success:
                    entry['status'] = ', '.join(sorted({r['status'] for r in samples})) or 'Unmeasured'
                values[target] = entry
            reference = values['NDD'].get('wall_sec')
            for entry in values.values():
                if reference and entry.get('wall_sec'):
                    entry['speedup'] = reference / entry['wall_sec']
            comparison.append(dict(benchmark=task, instance=instance,
                                   **{key: values[name].get('wall_sec','') for key,name in
                                      zip(('serial_sec','parallel_sec','gpu_sec'),TARGETS)},
                                   gpu_speedup_over_serial=values['NDD-GPU'].get('speedup',''),
                                   gpu_status=values['NDD-GPU'].get('status','ok')))
            points.append(dict(size=scale, label=instance.replace('x','×'),values=values))
        explorer[task] = dict(name=gallery.TITLES[task],axis=gallery.AXES[task][0], geometric=False,
                              metrics={'wall_sec':'Cold wall time','max_rss_kb':'Host RSS',
                                       'device_mib':'GPU reservation','speedup':'Speedup over serial'},
                              series={'':points},memoizedOrigin=False)
        readme += [f'## {gallery.TITLES[task]}', '', f'[Measurements]({task}/metrics.csv)', '']
        for key,title,stem,log in CHARTS:
            draw(task,points,key,title,figures/f'{stem}.png',log)
            readme += [f'![{title}]({task}/figures/{stem}.png)', '']
    dump(out/'comparison.csv', comparison, list(comparison[0]))
    gallery.write_explorer(out, explorer)
    html = out/'explorer.html'
    html.write_text(html.read_text().replace('nodes_alive: "nodes"','nodes_alive: "nodes", device_mib: "MiB", speedup: "×"'))
    (out/'README.md').write_text('\n'.join(readme).rstrip()+'\n')


if __name__=='__main__':
    main()
