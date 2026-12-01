#!/usr/bin/env python3
"""Run the same calibrated EuRoC sequence through independent mono and mono-IMU.

Requires a built upstream ORB-SLAM3 checkout. This wrapper does not use ARKit,
GPS or LiDAR. Use public EuRoC data first; phone VIO needs real calibration.
Upstream viewers require a graphical display unless built with viewer disabled.
"""

import argparse
import json
import os
import hashlib
from pathlib import Path
import subprocess


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("sequence", type=Path)
    p.add_argument("--timestamps", type=Path, required=True)
    p.add_argument(
        "--orb",
        type=Path,
        default=Path(
            "/Volumes/Extreme-SSD-APFS/Development/PerceptionLab/upstream/ORB_SLAM3-macos"
        ),
    )
    p.add_argument("--mono-config", type=Path, required=True)
    p.add_argument("--vio-config", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    modes = {
        "mono": a.orb / "Examples/Monocular/mono_euroc",
        "vio": a.orb / "Examples/Monocular-Inertial/mono_inertial_euroc",
    }
    required = [
        a.timestamps,
        a.mono_config,
        a.vio_config,
        a.orb / "Vocabulary/ORBvoc.txt",
        *modes.values(),
    ]
    missing = [str(x) for x in required if not x.is_file()]
    if missing:
        raise SystemExit(
            "Build/configuration files unavailable:\n" + "\n".join(missing)
        )
    a.output.mkdir(parents=True, exist_ok=False)
    revision = subprocess.check_output(
        ["git", "-C", str(a.orb), "rev-parse", "HEAD"], text=True
    ).strip()
    patch = subprocess.check_output(["git", "-C", str(a.orb), "diff"])
    (a.output / "source.patch").write_bytes(patch)
    (a.output / "manifest.json").write_text(
        json.dumps(
            {
                "upstream_commit": revision,
                "sequence": str(a.sequence.resolve()),
                "arkit_used": False,
                "patch_sha256": hashlib.sha256(patch).hexdigest(),
            },
            indent=2,
        )
    )
    env = os.environ.copy()
    # macOS needs the upstream g2o directory at runtime as well as link time.
    libraries = [
        a.orb / "lib",
        a.orb / "Thirdparty/g2o/lib",
        a.orb / "Thirdparty/DBoW2/lib",
        a.orb.parent.parent / "native/lib",
    ]
    env["DYLD_LIBRARY_PATH"] = ":".join(str(x.resolve()) for x in libraries)
    outcomes = {}
    for mode, binary in modes.items():
        folder = a.output / mode
        folder.mkdir()
        config = a.mono_config if mode == "mono" else a.vio_config
        command = [
            str(binary.resolve()),
            str((a.orb / "Vocabulary/ORBvoc.txt").resolve()),
            str(config.resolve()),
            str(a.sequence.resolve()),
            str(a.timestamps.resolve()),
        ]
        with (folder / "run.log").open("w") as log:
            result = subprocess.run(
                command,
                cwd=folder,
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
                check=False,
            )
        trajectory = folder / "CameraTrajectory.txt"
        count = len(trajectory.read_text().splitlines()) if trajectory.exists() else 0
        outcomes[mode] = {
            "exit_code": result.returncode,
            "retained_frames": count,
            "input_frames": len(a.timestamps.read_text().splitlines()),
        }
    (a.output / "execution.json").write_text(json.dumps(outcomes, indent=2))
    if any(r["exit_code"] != 0 or r["retained_frames"] < 2 for r in outcomes.values()):
        raise SystemExit(
            "One or more estimators failed; both logs and execution.json are retained"
        )
    print(a.output)


if __name__ == "__main__":
    main()
