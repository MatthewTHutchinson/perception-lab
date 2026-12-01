#!/usr/bin/env python3
"""Render a calibrated artificial room for execution checks, NOT accuracy claims.

Each card is a fixed textured plane. Camera motion, optical-camera/IMU axes and
noise are explicitly known. This fixture exercises real feature extraction and
IMU ingestion; it does not reproduce rolling shutter, exposure, or real optics.
"""

from pathlib import Path
import json, sys, re, argparse
import numpy as np
import cv2
from scipy.spatial.transform import Rotation

root = Path("/Volumes/Extreme-SSD-APFS/Development/PerceptionLab")
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--vigorous", action="store_true")
args = parser.parse_args()
out = root / (
    "recordings/synthetic-room-vigorous"
    if args.vigorous
    else "recordings/synthetic-room"
)
if out.exists():
    raise SystemExit(
        "Synthetic fixture already exists; choose a new output before regenerating"
    )
images = out / "mav0/cam0/data"
images.mkdir(parents=True)
(out / "mav0/imu0").mkdir(parents=True)
rng = np.random.default_rng(42)
K = np.array([[450.0, 0, 320], [0, 450, 240], [0, 0, 1]])
centers = np.c_[
    rng.uniform(-4, 4, 350), rng.uniform(-3, 3, 350), rng.uniform(3, 10, 350)
]
textures = [
    cv2.resize(
        rng.integers(40, 255, (8, 8), dtype=np.uint8),
        (48, 48),
        interpolation=cv2.INTER_NEAREST,
    )
    for _ in centers
]


def state(t):
    frequencies = (
        np.array([1.1, 1.4, 0.8]) if args.vigorous else np.array([0.55, 0.8, 0.35])
    )
    amplitudes = np.array([0.7, 0.4, 0.25])
    p = amplitudes * np.sin(frequencies * t)
    a = -amplitudes * frequencies**2 * np.sin(frequencies * t)
    rate = 0.9 if args.vigorous else 0.4
    R = Rotation.from_rotvec([0, 0.12 * np.sin(rate * t), 0]).as_matrix()
    w = np.array([0, 0.12 * rate * np.cos(rate * t), 0])
    return p, a, R, w


rows = []
timestamps = []
truth = []
for i, t in enumerate(np.arange(0, 15, 0.05)):
    p, a, R, w = state(t)
    camera = (centers - p) @ R
    image = np.full((480, 640), 25, np.uint8)
    # Paint far-to-near: near cards occlude far cards consistently.
    for j in np.argsort(camera[:, 2])[::-1]:
        c = centers[j]
        corners = c + np.array(
            [[-0.2, -0.2, 0], [0.2, -0.2, 0], [0.2, 0.2, 0], [-0.2, 0.2, 0]]
        )
        q = (corners - p) @ R @ K.T
        if np.min(q[:, 2]) < 0.2:
            continue
        uv = (q[:, :2] / q[:, 2:]).astype(np.float32)
        if (
            uv[:, 0].max() < 0
            or uv[:, 0].min() > 640
            or uv[:, 1].max() < 0
            or uv[:, 1].min() > 480
        ):
            continue
        H = cv2.getPerspectiveTransform(
            np.array([[0, 0], [47, 0], [47, 47], [0, 47]], np.float32), uv
        )
        warped = cv2.warpPerspective(textures[j], H, (640, 480))
        mask = cv2.warpPerspective(np.full((48, 48), 255, np.uint8), H, (640, 480)) > 0
        image[mask] = warped[mask]
    timestamp = t + 1.0
    ns = round(timestamp * 1e9)
    timestamps.append(str(ns))
    cv2.imwrite(str(images / f"{ns}.png"), image)
    T = np.eye(4)
    T[:3, :3] = R @ np.diag([1, -1, -1])
    T[:3, 3] = p
    rows.append(
        dict(
            t=timestamp,
            segment="synthetic",
            image=f"mav0/cam0/data/{ns}.png",
            K=K.tolist(),
            world_from_camera=T.tolist(),
        )
    )
    truth.append([timestamp, *p, *Rotation.from_matrix(R).as_quat()])
    if i % 50 == 0:
        print(f"Rendered {i}/300 frames", flush=True)
(out / "frames.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
(out / "manifest.json").write_text(
    json.dumps(
        {
            "schema": 1,
            "synthetic": True,
            "imu_calibrated": True,
            "purpose": "software execution fixture, not real-world accuracy",
        }
    )
)
(out / "timestamps.txt").write_text("\n".join(timestamps) + "\n")
np.savetxt(out / "groundtruth.tum", truth, fmt="%.9f")
imu = []
for t in np.arange(-0.01, 15.02, 0.005):
    p, a, R, w = state(t)
    acc = R.T @ (a - np.array([0, 9.81, 0]))
    imu.append([round((t + 1) * 1e9), *w, *acc])
with (out / "mav0/imu0/data.csv").open("w") as f:
    f.write("#timestamp [ns],w_x,w_y,w_z,a_x,a_y,a_z\n")
    for row in imu:
        f.write(str(int(row[0])) + "," + ",".join(map(str, row[1:])) + "\n")
base = (root / "upstream/ORB_SLAM3/Examples/Monocular-Inertial/EuRoC.yaml").read_text()
for name, value in {
    "Camera1.fx": 450.0,
    "Camera1.fy": 450.0,
    "Camera1.cx": 320.0,
    "Camera1.cy": 240.0,
    "Camera1.k1": 0.0,
    "Camera1.k2": 0.0,
    "Camera1.p1": 0.0,
    "Camera1.p2": 0.0,
    "Camera.width": 640,
    "Camera.height": 480,
    "Camera.newWidth": 640,
    "Camera.newHeight": 480,
    "ORBextractor.nFeatures": 1500,
}.items():
    base = re.sub(
        r"^" + re.escape(name) + r":.*$", name + ": " + str(value), base, flags=re.M
    )
base = re.sub(
    r"data: \[.*?\]",
    "data: [1.,0.,0.,0.,0.,1.,0.,0.,0.,0.,1.,0.,0.,0.,0.,1.]",
    base,
    flags=re.S,
)
(out / "calibration.yaml").write_text(base)
print(out)
