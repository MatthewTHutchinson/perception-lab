"""Bounded offline workers. No shell commands, flight services or input mutation.

Every job owns a directory, settings snapshot, log and results. One worker runs at
once to keep memory bounded on an M1. Cancellation terminates only its subprocess.
"""

from concurrent.futures import ThreadPoolExecutor
import csv
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import threading
import time
import uuid
import numpy as np
import yaml
from .store import DATA, SSD, COMPANION, safe_child, allowed_path, read_csv
from ..recording import paired_imu

BINARY = Path(
    os.environ.get(
        "PERCEPTION_OPENVINS", str(COMPANION / "build/companion/run_euroc_mono")
    )
)
VISION = DATA / "vision-worker"
EUROC_CONFIG = COMPANION / "runs/euroc-mono/config/estimator_config.yaml"


def yaml_read(path):
    # OpenCV's nonstandard first line is metadata, not a YAML directive.
    return yaml.safe_load(
        "\n".join(
            x for x in Path(path).read_text().splitlines() if not x.startswith("%YAML:")
        )
    )


def snapshot_config(config, destination, record):
    config = allowed_path(config)
    settings = yaml_read(config)
    if settings.get("max_cameras") != 1 or settings.get("use_stereo"):
        raise ValueError("This replay adapter currently supports one camera")
    copied = {}
    for key in ["relative_config_imu", "relative_config_imucam"]:
        if not settings.get(key):
            raise ValueError(
                "OpenVINS config must name IMU and camera calibration files"
            )
        source = allowed_path(config.parent / settings[key])
        value = yaml_read(source)
        name = key + ".yaml"
        (destination / name).write_text(source.read_text())
        settings[key] = name
        copied[key] = value
    cam = copied["relative_config_imucam"]["cam0"]
    if list(cam["resolution"]) != [record["width"], record["height"]]:
        raise ValueError("Calibration resolution does not match recorded images")
    transform = np.asarray(cam["T_imu_cam"], float)
    if (
        transform.shape != (4, 4)
        or not np.isfinite(transform).all()
        or not np.allclose(transform[3], [0, 0, 0, 1])
    ):
        raise ValueError("Invalid camera-to-IMU transform")
    rotation = transform[:3, :3]
    if not np.allclose(rotation.T @ rotation, np.eye(3), atol=1e-4) or not np.isclose(
        np.linalg.det(rotation), 1, atol=1e-4
    ):
        raise ValueError("Camera-to-IMU rotation is not rigid")
    # Replay cannot activate flight-controller aiding or an assumed stationary constraint.
    settings["stationary_velocity_sigma_m_s"] = 0
    settings["verbosity"] = "WARNING"
    settings["num_opencv_threads"] = 1
    settings["use_multi_threading_subs"] = False
    settings["use_multi_threading_pubs"] = False
    path = destination / "estimator.yaml"
    # Preserve OpenCV's supported YAML formatting (ordinary PyYAML block
    # sequences are not always accepted by OpenCV FileStorage).
    text = config.read_text()
    for key in [
        "relative_config_imu",
        "relative_config_imucam",
        "stationary_velocity_sigma_m_s",
        "verbosity",
        "num_opencv_threads",
        "use_multi_threading_subs",
        "use_multi_threading_pubs",
    ]:
        value = json.dumps(settings[key])
        line = f"{key}: {value}"
        pattern = rf"^{re.escape(key)}:.*$"
        text = (
            re.sub(pattern, lambda _: line, text, flags=re.MULTILINE)
            if re.search(pattern, text, re.MULTILINE)
            else text + "\n" + line + "\n"
        )
    path.write_text(text)
    return path


def prepare_openvins(record, request, directory):
    if not BINARY.is_file():
        raise ValueError("OpenVINS runner is not installed; see desktop setup guide")
    if record["calibrated_profile"] == "euroc-mh01":
        config = EUROC_CONFIG
        provenance = {"source": "Published EuRoC MH01 calibration", "calibrated": True}
    else:
        if not request.get("calibration"):
            raise ValueError(
                "Measured camera–IMU calibration is required. Use EuRoC MH01 to try replay now."
            )
        descriptor = allowed_path(request["calibration"])
        provenance = json.loads(descriptor.read_text())
        if (
            provenance.get("calibrated") is not True
            or provenance.get("image_axes") != "right/down/forward"
        ):
            raise ValueError(
                "Calibration must confirm measured values and optical image axes"
            )
        if (
            record["kind"] == "phone"
            and provenance.get("imu_axes") != "coremotion-device"
        ):
            raise ValueError(
                "Phone calibration must use the recorded Core Motion device axes"
            )
        if provenance.get("time_convention") != "t_imu=t_camera+timeshift_cam_imu":
            raise ValueError(
                "Confirm camera–IMU offset direction in the calibration descriptor"
            )
        config = descriptor.parent / provenance["estimator_config"]
    config_dir = directory / "config"
    config_dir.mkdir()
    resolved = snapshot_config(config, config_dir, record)
    (directory / "calibration.json").write_text(json.dumps(provenance, indent=2))
    data = directory / "input/mav0"
    images = data / "cam0/data"
    images.mkdir(parents=True)
    (data / "imu0").mkdir()
    frames = record["frames"][request["start"] : request["stop"]]
    if record["kind"] == "euroc":
        original = read_csv(Path(record["path"]) / "mav0/cam0/data.csv")[
            request["start"] : request["stop"]
        ]
        stamps = [r[0] for r in original]
        # Keep original IMU acquisition times and include bracketing samples.
        imu = read_csv(Path(record["path"]) / "mav0/imu0/data.csv")
    else:
        segments = {f.get("segment") for f in frames}
        if len(segments) > 1:
            raise ValueError("Choose a frame range within one ARKit segment")
        stamps = [str(round(f["t"] * 1e9)) for f in frames]
        samples = paired_imu(record["path"])
        imu = [
            [str(round(r[0] * 1e9)), *[format(v, ".17g") for v in r[1:]]]
            for r in samples
        ]
    with (data / "cam0/data.csv").open("w") as out:
        for stamp, frame in zip(stamps, frames):
            source = safe_child(record["path"], frame["image"])
            name = stamp + source.suffix
            # Links keep large immutable images on SSD without duplicating them.
            (images / name).symlink_to(source)
            out.write(f"{stamp},{name}\n")
    cam = yaml_read(config_dir / "relative_config_imucam.yaml")["cam0"]
    offset = float(cam.get("timeshift_cam_imu", 0))
    if not np.isfinite(offset):
        raise ValueError("Nonfinite camera–IMU time offset")
    low, high = frames[0]["t"] + offset - 2, frames[-1]["t"] + offset + 2
    imu = [r for r in imu if low <= int(r[0]) * 1e-9 <= high]
    if not imu:
        raise ValueError("No overlapping IMU data")
    if (
        int(imu[0][0]) * 1e-9 > frames[0]["t"] + offset
        or int(imu[-1][0]) * 1e-9 <= frames[-1]["t"] + offset
    ):
        raise ValueError(
            "IMU data must bracket the complete camera range including its time offset"
        )
    if not np.isfinite(np.asarray(imu, dtype=float)).all():
        raise ValueError("Nonfinite IMU measurement")
    if any(int(b[0]) <= int(a[0]) for a, b in zip(imu, imu[1:])):
        raise ValueError("IMU timestamps are not increasing")
    with (data / "imu0/data.csv").open("w") as out:
        csv.writer(out).writerows(imu)
    return [
        str(BINARY),
        str(resolved),
        str(data),
        str(directory / "trajectory.csv"),
        "--viz-dir",
        str(directory / "visual"),
    ]


class Jobs:
    def __init__(self, catalog):
        self.catalog = catalog
        self.root = DATA / "jobs"
        self.root.mkdir(parents=True, exist_ok=True)
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.lock = threading.RLock()
        self.records, self.cancels = {}, {}
        for file in self.root.glob("*/job.json"):
            job = json.loads(file.read_text())
            if job["status"] in ["queued", "running"]:
                job.update(
                    status="interrupted",
                    error="Server stopped; start a new job to retry",
                )
            self.records[job["id"]] = job

    def save(self, job):
        with self.lock:
            path = self.root / job["id"] / "job.json"
            temp = path.with_suffix(".tmp")
            temp.write_text(json.dumps(job, indent=2))
            temp.replace(path)

    def create(self, record, request):
        if request["kind"] not in ["openvins", "segment", "body", "hands"]:
            raise ValueError("Unknown worker")
        if not 0 <= request["start"] < request["stop"] <= record["count"]:
            raise ValueError("Choose a valid frame range")
        if not 1 <= request["stride"] <= 60:
            raise ValueError("Stride must be between 1 and 60")
        if request["kind"] == "openvins" and request["stride"] != 1:
            raise ValueError("OpenVINS uses every frame in the selected range")
        jid = uuid.uuid4().hex[:12]
        directory = self.root / jid
        directory.mkdir()
        job = dict(
            id=jid,
            run=record["id"],
            name=record["name"],
            kind=request["kind"],
            status="queued",
            created=time.time(),
            request=request,
            done=0,
            total=len(range(request["start"], request["stop"], request["stride"])),
        )
        with self.lock:
            self.records[jid] = job
            self.cancels[jid] = threading.Event()
        self.save(job)
        self.executor.submit(self.execute, record, job)
        return job

    def cancel(self, jid):
        if jid not in self.records:
            raise ValueError("Job not found")
        if jid in self.cancels:
            self.cancels[jid].set()

    def execute(self, record, job):
        directory = self.root / job["id"]
        cancel = self.cancels[job["id"]]
        visual = directory / "visual"
        visual.mkdir()
        process = None
        try:
            if cancel.is_set():
                raise InterruptedError("Cancelled")
            job["status"] = "running"
            self.save(job)
            req = job["request"]
            if job["kind"] == "openvins":
                command = prepare_openvins(record, req, directory)
            else:
                if not VISION.is_file():
                    raise ValueError(
                        "Build the native Vision worker with desktop/setup.sh"
                    )
                frames = [
                    dict(
                        index=i,
                        t=record["frames"][i]["t"],
                        image=str(
                            safe_child(record["path"], record["frames"][i]["image"])
                        ),
                    )
                    for i in range(req["start"], req["stop"], req["stride"])
                ]
                spec = directory / "vision-request.json"
                spec.write_text(
                    json.dumps(
                        dict(mode=job["kind"], frames=frames, output=str(visual))
                    )
                )
                command = [str(VISION), str(spec)]
            job["worker_sha256"] = hashlib.sha256(
                Path(command[0]).read_bytes()
            ).hexdigest()
            job["command"] = command
            self.save(job)
            env = dict(os.environ)
            env["DYLD_LIBRARY_PATH"] = ":".join(
                [
                    str(COMPANION / "native/lib"),
                    str(SSD / "native/lib"),
                    str(COMPANION / "build/companion"),
                    "/opt/homebrew/opt/boost/lib",
                ]
            )
            with (directory / "worker.log").open("w") as log:
                process = subprocess.Popen(
                    command, stdout=log, stderr=subprocess.STDOUT, env=env
                )
                while process.poll() is None:
                    if cancel.wait(0.3):
                        process.terminate()
                        try:
                            process.wait(timeout=5)
                        except subprocess.TimeoutExpired:
                            process.kill()
                            process.wait()
                        raise InterruptedError("Cancelled")
                    file = visual / "frames.jsonl"
                    job["done"] = (
                        sum(1 for line in file.open() if line.endswith("\n"))
                        if file.exists()
                        else 0
                    )
                code = process.returncode
            if code:
                raise RuntimeError(
                    "OpenVINS did not initialize on this range"
                    if code == 4 and job["kind"] == "openvins"
                    else f"Worker exited with code {code}; inspect its log"
                )
            rows = self.results(job["id"])["frames"]
            if not rows:
                raise RuntimeError("Worker produced no frame results")
            errors = sum("error" in r for r in rows)
            job.update(
                done=len(rows),
                frame_errors=errors,
                status="completed" if errors == 0 else "completed_with_errors",
            )
            if rows and errors == len(rows):
                job.update(
                    status="failed",
                    error="Vision failed on every frame; inspect frame errors and worker log",
                )
        except InterruptedError as e:
            job.update(status="cancelled", error=str(e))
        except Exception as e:
            job.update(status="failed", error=str(e))
        finally:
            if process and process.poll() is None:
                process.terminate()
                process.wait(timeout=5)
            job["finished"] = time.time()
            self.save(job)

    def results(self, jid):
        if jid not in self.records:
            raise ValueError("Job not found")
        job = self.records[jid]
        directory = self.root / jid
        file = directory / "visual/frames.jsonl"
        frames = []
        if file.exists():
            for i, line in enumerate(file.read_text().splitlines()):
                try:
                    r = json.loads(line)
                    if job["kind"] == "openvins":
                        r["index"] = job["request"]["start"] + i
                    frames.append(r)
                except json.JSONDecodeError:
                    continue  # a worker may still be appending
        trajectory = []
        if (directory / "trajectory.csv").exists():
            with (directory / "trajectory.csv").open() as f:
                for r in csv.DictReader(f):
                    if r.get("initialized") != "1":
                        continue
                    try:
                        xyz = [float(r[k]) for k in ["x", "y", "z"]]
                        if not np.isfinite(xyz).all():
                            continue
                        trajectory.append(
                            dict(
                                t=float(r["t_camera"]),
                                position=xyz,
                                velocity=[float(r[k]) for k in ["vx", "vy", "vz"]],
                            )
                        )
                    except (ValueError, TypeError, KeyError):
                        continue
        return dict(
            frames=frames,
            trajectory=trajectory,
            frame="OpenVINS local world; trajectory is IMU origin, not ARKit camera origin",
        )
