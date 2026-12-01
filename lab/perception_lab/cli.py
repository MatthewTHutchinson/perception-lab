"""Entry points keep experiments reproducible: inputs + settings + saved results."""

import argparse
import json
from pathlib import Path
import numpy as np
import cv2
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from .estimation import CVFilter, align_trajectory
from .recording import read_run, export_euroc
from .odometry import VisualOdometry
from .depth import fit_inverse_depth, metric_from_relative, depth_metrics


def dump(path, value):
    Path(path).write_text(json.dumps(value, indent=2, allow_nan=False) + "\n")


def demo(output):
    """Seeded synthetic truth lets us measure errors without claiming phone data."""
    out = Path(output)
    out.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(7)
    t = np.arange(0, 12, 0.05)
    truth = np.c_[0.4 * np.sin(0.7 * t), np.ones_like(t) * 0.3, 1 + 0.1 * np.cos(t)]
    noisy = truth + rng.normal(0, 0.035, truth.shape)
    noisy[100] += 2
    f = CVFilter()
    estimates = []
    for i, time in enumerate(t):
        estimates.append(f.step(time, None if 150 <= i < 156 else noisy[i])[:3])
    estimates = np.asarray(estimates)
    metrics = dict(
        source="synthetic; not an iPhone validation",
        raw_rmse_m=float(np.sqrt(np.mean((noisy - truth) ** 2))),
        filtered_rmse_m=float(np.sqrt(np.mean((estimates - truth) ** 2))),
        rejected=f.rejections,
    )
    dump(out / "metrics.json", metrics)
    np.savetxt(
        out / "object.csv",
        np.c_[t, truth, noisy, estimates],
        delimiter=",",
        header="t,true_x,true_y,true_z,raw_x,raw_y,raw_z,filtered_x,filtered_y,filtered_z",
        comments="",
    )
    fig, ax = plt.subplots(figsize=(10, 4))
    ax.plot(t, noisy[:, 0], ".", alpha=0.3, label="Measured")
    ax.plot(t, truth[:, 0], label="Truth")
    ax.plot(t, estimates[:, 0], label="Kalman")
    ax.set(
        xlabel="Seconds",
        ylabel="Book surface x (m)",
        title="Synthetic experiment: jitter, outlier and brief occlusion",
    )
    ax.legend()
    fig.tight_layout()
    fig.savefig(out / "filter.png")
    plt.close(fig)
    (out / "index.html").write_text(
        '<!doctype html><meta charset="utf-8"><title>Perception Lab · synthetic experiment</title><style>body{font:18px system-ui;max-width:1000px;margin:40px auto;background:#f4f1e9;color:#19382d}img{width:100%}pre{white-space:pre-wrap}</style><h1>Measurements → estimates</h1><p>Synthetic data, not a hardware validation. Edit acceleration noise in estimation.py and rerun.</p><img src="filter.png"><pre>'
        + json.dumps(metrics, indent=2)
        + "</pre>"
    )
    print(json.dumps(metrics, indent=2))


def replay(folder, output, acceleration_sigma):
    root, _, rows = read_run(folder)
    f = None
    segment = None
    values = []
    for r in rows:
        if r["segment"] != segment:
            f = CVFilter(acceleration_sigma)
            segment = r["segment"]
        x = f.step(r["t"], r.get("raw_position"))
        if x is not None:
            values.append(
                [
                    r["t"],
                    *x,
                    int("raw_position" in r),
                    float(np.sqrt(np.trace(f.P[:3, :3]))),
                ]
            )
    if not values:
        raise ValueError("No metric object observations in recording")
    np.savetxt(
        output,
        values,
        delimiter=",",
        header="t,x,y,z,vx,vy,vz,observed,position_sigma_m",
        comments="",
    )
    print(f"Wrote {len(values)} estimates to {output}")


def vo(folder, output):
    root, _, rows = read_run(folder)
    estimator = None
    segment = None
    result = []
    prev_box = None
    for row in rows:
        if row["segment"] != segment:
            estimator = VisualOdometry(row["K"])
            segment = row["segment"]
            prev_box = None
        gray = cv2.imread(str(root / row["image"]), cv2.IMREAD_GRAYSCALE)
        if gray is None:
            raise ValueError("Unreadable image")
        pose, info = estimator.step(gray, prev_box, row["K"])
        prev_box = row.get("box")
        result.append(
            dict(
                t=row["t"],
                segment=segment,
                position=pose[:3, 3].tolist(),
                rotation=pose[:3, :3].tolist(),
                valid=info is not None,
                units="arbitrary unit steps; not metric and not consistent SLAM scale",
                inliers=0 if info is None else info["inliers"],
            )
        )
    dump(output, result)
    print(f"Wrote {len(result)} independent VO frames")


def compare_depth(folder, output, calibration_frames):
    if calibration_frames < 1:
        raise ValueError("Use at least one calibration frame")
    root, _, rows = read_run(folder)
    paired = [r for r in rows if "neural" in r and "depth" in r and "confidence" in r]
    if len(paired) <= calibration_frames:
        raise ValueError("Need held-out frames after calibration")

    def arrays(r):
        d = np.fromfile(root / r["depth"], dtype="<f4").reshape(r["depth_shape"])
        n = np.fromfile(root / r["neural"], dtype="<f4").reshape(r["neural_shape"])
        n = cv2.resize(n, (d.shape[1], d.shape[0]), interpolation=cv2.INTER_LINEAR)
        c = np.fromfile(root / r["confidence"], dtype="u1").reshape(d.shape)
        return n, d, c >= 1

    train = [arrays(r) for r in paired[:calibration_frames]]
    calibration = fit_inverse_depth(
        np.concatenate([x[0].ravel() for x in train]),
        np.concatenate([x[1].ravel() for x in train]),
        np.concatenate([x[2].ravel() for x in train]),
    )
    evaluation = []
    for row in paired[calibration_frames:]:
        n, d, mask = arrays(row)
        pred = metric_from_relative(n, calibration)
        metrics = depth_metrics(pred, d, mask)
        if "box" in row:
            x, y, w, h = row["box"]
            hh, ww = d.shape
            book = np.zeros_like(mask)
            book[
                max(0, int(y * hh)) : min(hh, int((y + h) * hh)),
                max(0, int(x * ww)) : min(ww, int((x + w) * ww)),
            ] = True
            if (mask & book).any():
                metrics["book"] = depth_metrics(pred, d, mask & book)
        evaluation.append(dict(t=row["t"], **metrics))
    dump(
        output,
        dict(
            reference="LiDAR, not ground truth",
            calibration_frames=calibration_frames,
            calibration=calibration,
            held_out=evaluation,
        ),
    )
    print(f"Compared {len(evaluation)} held-out frames")


def compare_trajectories(estimate, reference, output, scale):
    # TUM format: seconds, x y z, qx qy qz qw. Associate within 20 ms.
    a = np.atleast_2d(np.loadtxt(estimate))
    b = np.atleast_2d(np.loadtxt(reference))
    used = set()
    pairs = []
    for row in a:
        j = int(np.argmin(abs(b[:, 0] - row[0])))
        if j not in used and abs(b[j, 0] - row[0]) <= 0.02:
            pairs.append((row[1:4], b[j, 1:4]))
            used.add(j)
    if len(pairs) < 3:
        raise ValueError("Need >=3 distinct timestamp matches within 20ms")
    x, y = map(np.asarray, zip(*pairs))
    aligned, rmse, k = align_trajectory(x, y, scale)
    dump(
        output,
        dict(
            pairs=len(pairs),
            alignment="Sim3" if scale else "SE3",
            fitted_scale=k,
            ate_rmse_m=rmse,
            reference=str(reference),
        ),
    )


def export_arkit(folder, output):
    """Reference only: ARKit right/up/back -> optical camera right/down/forward.

    This export is never consumed by the independent VO/VIO estimator. It is
    solely a timestamped comparison trajectory, and not ground truth.
    """
    from scipy.spatial.transform import Rotation

    _, _, rows = read_run(folder)
    if len(set(r["segment"] for r in rows)) != 1:
        raise ValueError("Export one world-coordinate segment at a time")
    result = []
    for row in rows:
        T = np.asarray(row["world_from_camera"], float)
        R = T[:3, :3] @ np.diag([1, -1, -1])
        result.append([row["t"], *T[:3, 3], *Rotation.from_matrix(R).as_quat()])
    np.savetxt(output, result, fmt="%.9f")
    print(f"Wrote {len(result)} ARKit reference poses; not ground truth")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("demo")
    p.add_argument("--output", default="results/demo")
    p = sub.add_parser("arkit-reference")
    p.add_argument("run")
    p.add_argument("--output", required=True)
    p = sub.add_parser("validate")
    p.add_argument("run")
    p = sub.add_parser("replay")
    p.add_argument("run")
    p.add_argument("--output", required=True)
    p.add_argument("--acceleration-sigma", type=float, default=1.0)
    p = sub.add_parser("vo")
    p.add_argument("run")
    p.add_argument("--output", required=True)
    p = sub.add_parser("depth")
    p.add_argument("run")
    p.add_argument("--output", required=True)
    p.add_argument("--calibration-frames", type=int, default=20)
    p = sub.add_parser("export-euroc")
    p.add_argument("run")
    p.add_argument("--output", required=True)
    p.add_argument("--calibration", required=True)
    p = sub.add_parser("compare")
    p.add_argument("estimate")
    p.add_argument("reference")
    p.add_argument("--output", required=True)
    p.add_argument("--fit-scale", action="store_true")
    a = parser.parse_args()
    if a.command == "demo":
        demo(a.output)
    elif a.command == "arkit-reference":
        export_arkit(a.run, a.output)
    elif a.command == "validate":
        print(f"Valid schema and {len(read_run(a.run)[2])} frames")
    elif a.command == "replay":
        replay(a.run, a.output, a.acceleration_sigma)
    elif a.command == "vo":
        vo(a.run, a.output)
    elif a.command == "depth":
        compare_depth(a.run, a.output, a.calibration_frames)
    elif a.command == "export-euroc":
        print(export_euroc(a.run, a.output, a.calibration))
    elif a.command == "compare":
        compare_trajectories(a.estimate, a.reference, a.output, a.fit_scale)


if __name__ == "__main__":
    main()
