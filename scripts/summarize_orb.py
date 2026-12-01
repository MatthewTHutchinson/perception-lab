#!/usr/bin/env python3
"""Report coverage as well as trajectory error so lost frames cannot disappear.

This report is for our SYNTHETIC identity camera/IMU fixture only. For real
EuRoC/phone recordings, transform reference body/camera frames explicitly first.
"""

from pathlib import Path
import json, sys, argparse
import numpy as np
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lab"))
from perception_lab.estimation import align_trajectory

root = Path("/Volumes/Extreme-SSD-APFS/Development/PerceptionLab")
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--run", type=Path, default=root / "build/orb-synthetic-v2")
parser.add_argument("--sequence", type=Path, default=root / "recordings/synthetic-room")
args = parser.parse_args()
run = args.run
if (
    json.loads((args.sequence / "manifest.json").read_text()).get("synthetic")
    is not True
):
    raise SystemExit("This reporter assumes the synthetic identity-extrinsics fixture")
truth = np.loadtxt(args.sequence / "groundtruth.tum")
fig, axes = plt.subplots(1, 2, figsize=(12, 4))
reports = {}
for ax, mode in zip(axes, ["mono", "vio"]):
    trajectory = np.loadtxt(run / mode / "CameraTrajectory.txt")
    trajectory[:, 0] *= 1e-9
    pairs = []
    for row in trajectory:
        j = np.argmin(abs(truth[:, 0] - row[0]))
        if abs(truth[j, 0] - row[0]) < 0.02:
            pairs.append((row[1:4], truth[j, 1:4]))
    a, b = map(np.asarray, zip(*pairs))
    aligned, rmse, scale = align_trajectory(a, b, scale=mode == "mono")
    log = (run / mode / "run.log").read_text()
    resets = log.count("SYSTEM-> Reseting active map")
    reports[mode] = {
        "retained_frames": len(trajectory),
        "input_frames": len(truth),
        "coverage": len(trajectory) / len(truth),
        "alignment": "Sim3" if mode == "mono" else "SE3",
        "fitted_scale": scale,
        "ate_rmse_m_on_retained_frames_only": rmse,
        "active_map_resets": resets,
        "status": "degraded" if resets else "executed",
    }
    ax.plot(truth[:, 1], truth[:, 2], label="All synthetic truth", color="#9baba4")
    ax.plot(
        aligned[:, 0], aligned[:, 1], label="Aligned retained estimate", color="#126653"
    )
    ax.set(
        title=f"{mode}: {len(trajectory)}/{len(truth)} frames retained",
        xlabel="World x (m)",
        ylabel="World y (m)",
    )
    ax.axis("equal")
    ax.legend(fontsize=8)
fig.suptitle(
    "Independent ORB-SLAM3 execution check — synthetic data, not real-world accuracy"
)
fig.tight_layout()
fig.savefig(run / "comparison.png")
plt.close(fig)
report = {
    "source": "synthetic rendered room; identity camera/IMU extrinsics",
    "warning": "Synthetic data only. Inspect resets and coverage; error only covers retained frames.",
    "modes": reports,
}
(run / "report.json").write_text(json.dumps(report, indent=2))
(run / "index.html").write_text(
    '<!doctype html><meta charset="utf-8"><title>Independent VO/VIO check</title><style>body{font:18px system-ui;max-width:1000px;margin:40px auto}img{width:100%}pre{white-space:pre-wrap}</style><h1>Camera only / camera + IMU</h1><p>Synthetic execution check. Inspect retained-frame coverage and resets below. No phone accuracy claim.</p><img src="comparison.png"><pre>'
    + json.dumps(report, indent=2)
    + "</pre>"
)
print(json.dumps(report, indent=2))
