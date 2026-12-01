"""Portable recording validation: reject bad timing before running estimators."""

import json
from pathlib import Path
import numpy as np
import cv2


def read_run(folder):
    root = Path(folder)
    manifest = json.loads((root / "manifest.json").read_text())
    if manifest.get("schema") != 1:
        raise ValueError("Unsupported recording schema")
    rows = [
        json.loads(s) for s in (root / "frames.jsonl").read_text().splitlines() if s
    ]
    if not rows or np.any(np.diff([r["t"] for r in rows]) <= 0):
        raise ValueError("Frames must have increasing timestamps")
    for row in rows:
        image = (root / row["image"]).resolve()
        if not image.is_relative_to(root.resolve()):
            raise ValueError("Image escapes recording folder")
        if not image.is_file():
            raise ValueError(f"Missing image: {image}")
        if np.asarray(row["K"]).shape != (3, 3) or np.asarray(
            row["world_from_camera"]
        ).shape != (4, 4):
            raise ValueError("Malformed camera matrices")
    return root, manifest, rows


def paired_imu(root):
    """Resample accelerometer onto gyro timestamps inside their shared interval.

    No endpoint extrapolation; source units are m/s^2 and rad/s. This aligns
    samples in time, NOT camera/IMU extrinsics, bias or hardware time offsets.
    """
    records = [
        json.loads(s)
        for s in (Path(root) / "sensors.jsonl").read_text().splitlines()
        if s
    ]

    def stream(kind):
        a = np.array(
            [[r["t"], *r["value"]] for r in records if r.get("type") == kind], float
        )
        if len(a) < 2 or np.any(np.diff(a[:, 0]) <= 0):
            raise ValueError(f"Need ordered {kind} stream")
        if np.max(np.diff(a[:, 0])) > 0.05:
            raise ValueError(f"{kind} gap >50ms")
        return a

    a = stream("accel")
    w = stream("gyro")
    w = w[(w[:, 0] >= a[0, 0]) & (w[:, 0] <= a[-1, 0])]
    if len(w) < 2:
        raise ValueError("No overlapping IMU interval")
    return np.c_[
        w, np.column_stack([np.interp(w[:, 0], a[:, 0], a[:, i]) for i in range(1, 4)])
    ]


def export_euroc(folder, output, calibration):
    """Export phone images/IMU after explicit calibration, never guessed values.

    calibration JSON requires a calibrated=true assertion and an ORB-SLAM3
    YAML path containing measured camera/IMU extrinsics, noise and offset.
    The YAML must describe the raw image size and camera model in this run.
    """
    root, manifest, rows = read_run(folder)
    output = Path(output)
    cal = json.loads(Path(calibration).read_text())
    if cal.get("calibrated") is not True:
        raise ValueError("Camera/IMU calibration required for honest VIO")
    required = ["camera_imu_offset_seconds", "orb_yaml", "description"]
    if any(k not in cal for k in required):
        raise ValueError("Incomplete calibration metadata")
    yaml = (Path(calibration).parent / cal["orb_yaml"]).resolve()
    if not yaml.is_file():
        raise ValueError("Missing calibrated ORB YAML")
    if len(set(r["segment"] for r in rows)) != 1:
        raise ValueError("Export one uninterrupted segment at a time")
    imu = paired_imu(root)
    imu[:, 0] += float(cal["camera_imu_offset_seconds"])
    # ORB expects IMU to bracket the image sequence. Discard unbracketed ends.
    rows = [r for r in rows if imu[0, 0] < r["t"] < imu[-1, 0]]
    if len(rows) < 10:
        raise ValueError("Need >=10 bracketed frames")
    output.mkdir(parents=True, exist_ok=False)
    images = output / "mav0/cam0/data"
    images.mkdir(parents=True)
    inertial = output / "mav0/imu0"
    inertial.mkdir(parents=True)
    timestamps = []
    for row in rows:
        ns = round(row["t"] * 1e9)
        timestamps.append(str(ns))
        image = cv2.imread(str(root / row["image"]), cv2.IMREAD_GRAYSCALE)
        if image is None or not cv2.imwrite(str(images / f"{ns}.png"), image):
            raise ValueError("Cannot write image")
    (output / "timestamps.txt").write_text("\n".join(timestamps) + "\n")
    with (inertial / "data.csv").open("w") as f:
        f.write("#timestamp [ns],w_x,w_y,w_z,a_x,a_y,a_z\n")
        for row in imu:
            f.write(str(round(row[0] * 1e9)) + "," + ",".join(map(str, row[1:])) + "\n")
    (output / "calibration.yaml").write_bytes(yaml.read_bytes())
    (output / "calibration-source.json").write_text(json.dumps(cal, indent=2))
    return output
