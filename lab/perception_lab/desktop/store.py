"""Recording adapters: keep immutable input separate from derived results.

A frame always keeps its original acquisition timestamp. The UI uses a second,
relative timeline for scrubbing; estimator input never uses playback time.
"""

import csv
import hashlib
import json
import os
from pathlib import Path
import numpy as np
from PIL import Image

SSD = Path(
    os.environ.get(
        "PERCEPTION_STORAGE", "/Volumes/Extreme-SSD-APFS/Development/PerceptionLab"
    )
)
COMPANION = Path(
    os.environ.get(
        "PERCEPTION_VIO_STORAGE", "/Volumes/Extreme-SSD-APFS/Development/vio-sitl"
    )
)
DATA = SSD / "desktop"
ROOTS = [Path.home() / "Downloads", SSD / "recordings", COMPANION / "datasets"]


def safe_child(root, name):
    path = (Path(root) / name).resolve()
    if not path.is_relative_to(Path(root).resolve()):
        raise ValueError("File leaves the recording folder")
    return path


def allowed_path(value):
    path = Path(value).expanduser().resolve()
    allowed = [Path.home() / "Downloads", SSD, COMPANION]
    if not any(path.is_relative_to(p.resolve()) for p in allowed):
        raise ValueError("Choose a file inside Downloads or the development SSD")
    return path


def read_csv(path):
    with Path(path).open() as f:
        return list(
            csv.reader(line for line in f if line.strip() and not line.startswith("#"))
        )


def load_recording(path):
    root = Path(path).resolve()
    if (root / "manifest.json").is_file() and (root / "frames.jsonl").is_file():
        meta = json.loads((root / "manifest.json").read_text())
        if meta.get("schema") != 1:
            raise ValueError("Unsupported recording schema")
        frames = [
            json.loads(s) for s in (root / "frames.jsonl").read_text().splitlines() if s
        ]
        kind = "synthetic" if root.name.startswith("synthetic-") else "phone"
    else:
        if root.name == "mav0":
            root = root.parent
        camera = root / "mav0/cam0"
        frames = [
            dict(t=int(r[0]) * 1e-9, image="mav0/cam0/data/" + r[1])
            for r in read_csv(camera / "data.csv")
        ]
        meta, kind = {}, "euroc"
    if (
        not frames
        or not all(np.isfinite(f["t"]) for f in frames)
        or any(b["t"] <= a["t"] for a, b in zip(frames, frames[1:]))
    ):
        raise ValueError("Recording needs strictly increasing camera timestamps")
    for frame in frames:
        if "world_from_camera" in frame and (
            np.asarray(frame["world_from_camera"]).shape != (4, 4)
            or not np.isfinite(frame["world_from_camera"]).all()
        ):
            raise ValueError("Invalid camera pose")
        if not safe_child(root, frame["image"]).is_file():
            raise ValueError("Missing recorded image")
    width, height = Image.open(safe_child(root, frames[0]["image"])).size
    times = np.array([f["t"] for f in frames])
    # Folder identity is stable across refresh; derived jobs get independent IDs.
    rid = hashlib.sha256(str(root).encode()).hexdigest()[:16]
    return dict(
        id=rid,
        name=root.name,
        path=str(root),
        kind=kind,
        count=len(frames),
        duration=float(times[-1] - times[0]),
        width=width,
        height=height,
        fps=float(1 / np.median(np.diff(times))) if len(times) > 1 else 0,
        settings=meta.get("settings", {}),
        created=meta.get("created"),
        frames=frames,
        calibrated_profile=(
            "euroc-mh01"
            if kind == "euroc" and root == (COMPANION / "datasets/MH_01_easy").resolve()
            else None
        ),
    )


class Catalog:
    def __init__(self):
        DATA.mkdir(parents=True, exist_ok=True)
        self.records = {}
        self.errors = []
        self.index = DATA / "imports.json"
        self.refresh()

    def refresh(self):
        paths = []
        for root in ROOTS:
            if root.exists():
                paths += [
                    p
                    for p in root.iterdir()
                    if p.is_dir()
                    and (
                        (p / "frames.jsonl").exists()
                        or (p / "mav0/cam0/data.csv").exists()
                    )
                ]
        if self.index.exists():
            paths += [Path(p) for p in json.loads(self.index.read_text())]
        records, errors = {}, []
        for path in sorted(set(paths)):
            try:
                record = load_recording(allowed_path(path))
                records[record["id"]] = record
            except Exception as e:
                errors.append(dict(name=path.name, error=str(e)))
        self.records, self.errors = records, errors

    def add(self, path):
        record = load_recording(allowed_path(path))
        imports = json.loads(self.index.read_text()) if self.index.exists() else []
        imports = sorted(set(imports + [record["path"]]))
        self.index.write_text(json.dumps(imports, indent=2))
        self.records[record["id"]] = record
        return record

    def get(self, rid):
        if rid not in self.records:
            raise ValueError("Recording not found; refresh the library")
        return self.records[rid]

    def listing(self):
        return [
            {k: v for k, v in r.items() if k != "frames"} for r in self.records.values()
        ]


def timeline(record):
    start = record["frames"][0]["t"]
    out = []
    for i, r in enumerate(record["frames"]):
        pose = r.get("world_from_camera")

        def relative(key):
            point = r.get(key)
            if pose is None or point is None:
                return None
            T = np.asarray(pose, float)
            # Inverse rigid transform: subtract camera translation, then rotate
            # world coordinates into the camera's right/up/back frame.
            return (T[:3, :3].T @ (np.asarray(point) - T[:3, 3])).tolist()

        out.append(
            dict(
                index=i,
                t=r["t"],
                time=r["t"] - start,
                segment=r.get("segment"),
                camera=[pose[j][3] for j in range(3)] if pose else None,
                object=r.get("raw_position"),
                filtered=r.get("position"),
                velocity=r.get("velocity"),
                relative=relative("raw_position"),
                filtered_relative=relative("position"),
                box=r.get("box"),
                confidence=r.get("confidence"),
                tracking=r.get("tracking"),
                depth="depth" in r,
                neural="neural" in r,
            )
        )
    return out
