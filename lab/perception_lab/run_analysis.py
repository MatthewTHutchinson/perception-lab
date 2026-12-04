"""Compare recorded raw and displayed positions without claiming ground truth.

Use the SAME timestamps for both traces. Missing measurements and world resets
break lines: drawing through those gaps would imply motion we did not observe.
"""
import argparse
import csv
import html
import json
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from .recording import read_run


def summarize(rows):
    t = np.array([r['t'] for r in rows], float)
    valid = np.array(['raw_position' in r and 'position' in r for r in rows])
    raw = np.array([r.get('raw_position', [np.nan]*3) for r in rows], float)
    filtered = np.array([r.get('position', [np.nan]*3) for r in rows], float)
    # Each contiguous observation interval is independent for derivatives/plots.
    starts = valid & np.r_[True, (~valid[:-1]) | (np.diff(t) > .5) |
                           np.array([a.get('segment') != b.get('segment') for a,b in zip(rows[:-1], rows[1:])])]
    group = np.cumsum(starts)
    difference = np.linalg.norm(filtered - raw, axis=1)
    intervals = []
    for g in np.unique(group[valid]):
        ids = np.flatnonzero(valid & (group == g))
        intervals.append(ids)
    residual = difference[valid]
    camera = np.array([np.asarray(r['world_from_camera'])[:3,3] for r in rows])
    # Camera displacement is reported per ARKit segment to avoid origin jumps.
    excursion = []
    for seg in dict.fromkeys(r.get('segment') for r in rows):
        pts = camera[[r.get('segment') == seg for r in rows]]
        excursion.append(float(np.max(np.linalg.norm(pts-pts[0],axis=1))))
    metrics = dict(frames=len(rows), duration_s=float(t[-1]-t[0]),
        estimated_frames=int(valid.sum()), coverage_percent=float(valid.mean()*100),
        observed_intervals=len(intervals),
        raw_to_output_rms_cm=float(np.sqrt(np.mean(residual**2))*100) if len(residual) else None,
        raw_to_output_p95_cm=float(np.percentile(residual,95)*100) if len(residual) else None,
        camera_excursion_m=max(excursion),
        median_frame_interval_s=float(np.median(np.diff(t))) if len(t)>1 else None,
        intervals_over_filter_reset_threshold=int(np.sum(np.diff(t) > .5)),
        processing_p50_ms=float(np.median([r.get('processing_ms',np.nan) for r in rows])),
        processing_p95_ms=float(np.percentile([r.get('processing_ms',np.nan) for r in rows],95)))
    return metrics, t-t[0], raw, filtered, intervals


def report(folders, output):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    sections, summaries = [], []
    plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10,'axes.spines.top':False,'axes.spines.right':False})
    for number, folder in enumerate(folders,1):
        root, manifest, rows = read_run(folder)
        m,t,raw,filtered,intervals = summarize(rows)
        m.update(run=root.name, created=manifest.get('created'), settings=manifest.get('settings'))
        summaries.append(m)
        fig, axes = plt.subplots(5,1,figsize=(12,11),sharex=True,layout='constrained',gridspec_kw={'height_ratios':[1,1,1,.8,.6]})
        for axis,name in enumerate('XYZ'):
            for ids in intervals:
                axes[axis].plot(t[ids],raw[ids,axis],color='#BC7832',alpha=.7,lw=1,marker='.' if len(ids)==1 else None)
                axes[axis].plot(t[ids],filtered[ids,axis],color='#2666AC',lw=1.6,marker='.' if len(ids)==1 else None)
            axes[axis].set_ylabel(f'{name} position (m)')
            axes[axis].grid(alpha=.15)
        axes[0].plot([],[],color='#BC7832',label='Raw surface measurement')
        axes[0].plot([],[],color='#2666AC',label='Recorded output (see filter setting)')
        axes[0].legend(loc='best',frameon=False)
        for ids in intervals:
            axes[3].plot(t[ids],100*np.linalg.norm(filtered[ids]-raw[ids],axis=1),color='#80569B',marker='.' if len(ids)==1 else None)
        axes[3].set_ylabel('Difference (cm)')
        axes[4].step(t,np.isfinite(raw[:,0]).astype(int),where='mid',color='#2666AC')
        axes[4].set_yticks([0,1],['Missing','Estimated']);axes[4].set_ylim(-.15,1.15)
        axes[4].set_xlabel('Time since recording began (s)')
        fig.suptitle(f'Run {number}: raw and recorded output on identical frames',fontsize=16)
        png=f'run-{number}.png';fig.savefig(output/png,dpi=140);plt.close(fig)
        with (output/f'run-{number}.csv').open('w',newline='') as f:
            writer=csv.writer(f);writer.writerow(['time_s','segment','raw_x_m','raw_y_m','raw_z_m','output_x_m','output_y_m','output_z_m'])
            for i,r in enumerate(rows):
                writer.writerow([t[i],r.get('segment'),*[float(x) if np.isfinite(x) else '' for x in raw[i]],*[float(x) if np.isfinite(x) else '' for x in filtered[i]]])
        settings=html.escape(json.dumps(m['settings']))
        rms = 'Not available' if m['raw_to_output_rms_cm'] is None else f"{m['raw_to_output_rms_cm']:.2f} cm"
        sections.append(f'''<section><h2>Run {number}</h2><p>{html.escape(root.name)}</p>
        <p>{m['duration_s']:.1f} seconds · {m['estimated_frames']}/{m['frames']} frames estimated ({m['coverage_percent']:.1f}%) · {m['observed_intervals']} continuous intervals</p>
        <p>Raw-to-output RMS difference: {rms}. Camera excursion within ARKit segments: {m['camera_excursion_m']:.3f} m.</p>
        <p>Frame intervals over the 0.5 s filter-reset threshold: {m["intervals_over_filter_reset_threshold"]} of {max(0,m["frames"]-1)}.</p>
        <img src="{png}" alt="Three position traces, raw-to-output difference and measurement availability">
        <p><a href="run-{number}.csv">Download measurements CSV</a></p><details><summary>Recorded settings</summary><pre>{settings}</pre></details></section>''')
    (output/'summary.json').write_text(json.dumps(summaries,indent=2,allow_nan=False))
    (output/'index.html').write_text('''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Perception Lab · Recording comparisons</title>
    <style>body{font:17px/1.55 system-ui;color:#203247;background:#F3F6FA;max-width:1050px;margin:auto;padding:32px}h1{font-size:36px;line-height:1.15}section{background:white;padding:24px;margin:28px 0}img{width:100%;height:auto}a{color:#2666AC}pre{white-space:pre-wrap;font-size:13px}p{max-width:78ch}</style>
    <h1>What changed when we filtered?</h1><p>Blue is the app’s recorded output; amber is its raw surface-point measurement. Both use the same image, selection and depth sample. Missing observations break the traces.</p>
    <p><strong>These are differences, not accuracy errors.</strong> No independent reference trajectory or labelled stationary interval was recorded. A smoother trace can still be biased or delayed. The reported processing time excludes image/depth file writing and is not end-to-end latency.</p>
    <p>Check each run’s recorded settings below. Fixed-camera mode is valid only when the phone remains still. Coverage includes time before selection; it is not a tracker success rate. The current phone filter resets after measurement gaps over 0.5 seconds: isolated points can indicate resets rather than continuous filtering.</p>
    '''+''.join(sections)+'''<h2>Next controlled trial</h2><p>Keep the camera fixed. Hold the selected object still for 5 seconds, slide it along a measured 20 cm line, stop for 5 seconds, then return. Repeat with the camera moving and Tripod off while the object stays fixed. Record which intervals are stationary. Compare stationary spread, endpoint displacement, response delay and tracking gaps separately.</p></html>''')
    return summaries

if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('runs',nargs='+');parser.add_argument('--output',required=True)
    args=parser.parse_args(); print(json.dumps(report(args.runs,args.output),indent=2))
