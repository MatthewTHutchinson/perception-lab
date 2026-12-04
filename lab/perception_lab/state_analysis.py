"""Separate camera, object and camera-relative motion in exported recordings.

All transforms use the recorded frame timestamp. ARKit world axes are shared
within a segment; camera axes are right/up/back. Derivatives are interval-average
finite differences, not independent velocity ground truth. No object orientation
is invented from a bounding rectangle or a single surface point.
"""
import argparse
import csv
import html
import json
from pathlib import Path
import numpy as np
from scipy.spatial.transform import Rotation
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from .recording import read_run


def analyze(rows, max_gap=.5, break_times=()):
    if not rows:
        raise ValueError('Need at least one frame')
    t = np.array([r['t'] for r in rows], float)
    if max_gap <= 0 or not np.isfinite(max_gap) or np.any(np.diff(t) <= 0):
        raise ValueError('Need increasing timestamps and a positive finite gap limit')
    n = len(rows)
    camera = np.full((n, 3), np.nan)
    obj = np.full((n, 3), np.nan)
    relative = np.full((n, 3), np.nan)
    quaternion = np.full((n, 4), np.nan)
    turn = np.full(n, np.nan)
    references = {}
    edges = np.zeros(n, bool)
    for i, r in enumerate(rows):
        pose = np.asarray(r['world_from_camera'], float)
        if pose.shape != (4, 4) or not np.isfinite(pose).all():
            raise ValueError('Invalid camera transform')
        if r.get('tracking', 'normal') != 'normal':
            continue
        rotation = Rotation.from_matrix(pose[:3, :3])
        camera[i] = pose[:3, 3]
        quaternion[i] = rotation.as_quat()  # x,y,z,w; camera-to-world orientation
        reference = references.setdefault(r.get('segment'), rotation)
        turn[i] = np.degrees((reference.inv() * rotation).magnitude())
        if 'raw_position' in r:
            obj[i] = r['raw_position']
            # Invert the rigid transform: p_camera = R^T (p_world - t_world).
            relative[i] = pose[:3, :3].T @ (obj[i] - camera[i])
        if i:
            edges[i] = (t[i] - t[i-1] <= max_gap and
                        r.get('segment') == rows[i-1].get('segment') and
                        rows[i-1].get('tracking', 'normal') == 'normal' and
                        not any(t[i-1] < event <= t[i] for event in break_times))

    def derivative(values):
        result = np.full_like(values, np.nan)
        valid = edges[1:] & np.isfinite(values[:-1]).all(axis=1) & np.isfinite(values[1:]).all(axis=1)
        ids = np.flatnonzero(valid) + 1
        result[ids] = (values[ids] - values[ids-1]) / (t[ids] - t[ids-1])[:, None]
        return result

    camera_v, object_v = derivative(camera), derivative(obj)
    return dict(time_s=t-t[0], camera_world_m=camera, object_world_m=obj,
                object_camera_m=relative, camera_world_mps=camera_v,
                object_world_mps=object_v, relative_world_mps=object_v-camera_v,
                camera_coordinate_rate_mps=derivative(relative),
                camera_quaternion_xyzw=quaternion, camera_turn_deg=turn,
                object_orientation_available=False)


def report(folder, output, max_gap=.5):
    root, manifest, rows = read_run(folder)
    events = []
    sensors = root/'sensors.jsonl'
    if sensors.exists():
        events = [json.loads(line) for line in sensors.read_text().splitlines() if line]
    state = analyze(rows, max_gap, [e['t'] for e in events if e.get('type') == 'selection'])
    out = Path(output)
    out.mkdir(parents=True, exist_ok=True)
    columns = {'time_s':state['time_s'], 'segment':np.array([r.get('segment') for r in rows])}
    for key, value in state.items():
        if isinstance(value, np.ndarray) and value.ndim == 2:
            for j, axis in enumerate('xyzw'[:value.shape[1]]):
                columns[f'{key}_{axis}'] = value[:, j]
    columns['camera_turn_deg'] = state['camera_turn_deg']
    with (out/'states.csv').open('w', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(columns)
        for row in zip(*columns.values()):
            writer.writerow(['' if isinstance(v, (float, np.floating)) and not np.isfinite(v) else v for v in row])
    fig, axes = plt.subplots(5, 1, figsize=(12, 14), sharex=True, layout='constrained')
    t = state['time_s']
    # Scatter avoids inventing continuity across resets and tracking gaps.
    for ax, key, title in zip(axes[:3], ['camera_world_m','object_world_m','object_camera_m'],
                             ['Phone position · world','Raw object surface · world','Object surface relative to phone · camera axes']):
        for j, (name, color) in enumerate(zip('XYZ', ['#2673b8','#328447','#a34c99'])):
            ax.scatter(t, state[key][:, j], s=7, color=color, label=name)
        ax.set_title(title, loc='left'); ax.set_ylabel('m'); ax.legend(ncol=3, loc='best')
    for key, name in [('camera_world_mps','Phone'),('object_world_mps','Object'),('relative_world_mps','Object minus phone')]:
        axes[3].scatter(t, np.linalg.norm(state[key], axis=1), s=9, label=name)
    axes[3].set_ylabel('m/s'); axes[3].set_title('Interval-average speed · common world frame', loc='left'); axes[3].legend()
    axes[4].scatter(t, state['camera_turn_deg'], s=7)
    axes[4].set_title('Phone rotation from first valid pose in each segment', loc='left')
    axes[4].set_ylabel('degrees'); axes[4].set_xlabel('Time since recording began (s)')
    for ax in axes: ax.grid(alpha=.2)
    fig.savefig(out/'states.png', dpi=140); plt.close(fig)
    tripod = any(r.get('settings', manifest.get('settings', {})).get('tripod', False) for r in rows)
    valid_velocities = int(np.isfinite(state['object_world_mps']).all(axis=1).sum())
    warning = ('Tripod was enabled. Object-world and reconstructed camera-relative results are valid only if the phone really stayed fixed. A moving-phone run with Tripod ON must be retaken.' if tripod else 'Tripod was off; object-world estimates use the recorded camera motion.')
    summary = dict(run=root.name, frames=len(rows), max_derivative_gap_s=max_gap,
                   object_velocity_intervals=valid_velocities, tripod_enabled=tripod,
                   object_orientation_available=False)
    (out/'summary.json').write_text(json.dumps(summary, indent=2)+'\n')
    (out/'index.html').write_text(f'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Phone and object motion</title>
    <style>body{{font:17px/1.6 system-ui;max-width:1050px;margin:auto;padding:24px;color:#203247;background:#f3f6fa}}img{{width:100%}}.note{{padding:16px;background:#fff3d6}}a{{color:#145a9c}}</style>
    <h1>Phone, object, and relative motion</h1><p>{html.escape(root.name)}</p><p class="note">{warning}</p>
    <p>Positions use matched capture timestamps. World is ARKit's local room frame, not GPS. Camera axes are right/up/back, so visible objects usually have negative camera Z.</p>
    <p>Velocities are raw interval-average differences. Gaps over {max_gap:g} s, world resets, selection events and missing tracking break derivatives. {valid_velocities} object velocity intervals are available; sparse neural recordings may have none.</p>
    <img src="states.png" alt="Phone and object world positions, object position in phone coordinates, speed comparisons and phone rotation">
    <p><a href="states.csv">Download state CSV</a></p><p>CSV includes relative velocity in world axes and the derivative of camera-frame coordinates separately. Rotating the phone can change camera coordinates even when both positions are stationary; these two derivatives are not interchangeable.</p>
    <p>Phone orientation is saved as camera-to-world quaternion x/y/z/w. The rotation chart is an unsigned change angle from the first valid orientation per segment, not yaw/pitch/roll. Object orientation is unavailable: a rectangle and a surface point do not supply a rigid-body pose.</p>
    <p>These estimates share ARKit and depth errors; they are not independent ground truth. The report uses raw object positions so filter lag is not confused with camera motion.</p></html>''')
    return summary


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run'); parser.add_argument('--output', required=True)
    parser.add_argument('--max-gap', type=float, default=.5)
    args = parser.parse_args()
    print(json.dumps(report(args.run, args.output, args.max_gap), indent=2))
