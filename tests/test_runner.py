"""A failed estimator must not suppress the other experiment or lose its log."""

import json
from pathlib import Path
import subprocess, sys


def test_paired_runner_retains_failure_and_runs_second_mode(tmp_path):
    orb = tmp_path / "orb"
    orb.mkdir()
    subprocess.run(["git", "init", "-q", str(orb)], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(orb),
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.invalid",
            "commit",
            "--allow-empty",
            "-qm",
            "fixture",
        ],
        check=True,
    )
    (orb / "Vocabulary").mkdir()
    (orb / "Vocabulary/ORBvoc.txt").write_text("fixture")
    for mode, name, exit_code in [
        ("Monocular", "mono_euroc", 2),
        ("Monocular-Inertial", "mono_inertial_euroc", 0),
    ]:
        folder = orb / "Examples" / mode
        folder.mkdir(parents=True)
        binary = folder / name
        binary.write_text(
            '#!/bin/sh\nprintf "1 0 0 0 0 0 0 1\\n2 0 0 0 0 0 0 1\\n" > CameraTrajectory.txt\nexit '
            + str(exit_code)
            + "\n"
        )
        binary.chmod(0o755)
    timestamps = tmp_path / "timestamps.txt"
    timestamps.write_text("1\n2\n")
    config = tmp_path / "config.yaml"
    config.write_text("fixture")
    output = tmp_path / "results"
    script = Path(__file__).resolve().parents[1] / "scripts/orb_compare.py"
    result = subprocess.run(
        [
            sys.executable,
            str(script),
            str(tmp_path),
            "--orb",
            str(orb),
            "--timestamps",
            str(timestamps),
            "--mono-config",
            str(config),
            "--vio-config",
            str(config),
            "--output",
            str(output),
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    summary = json.loads((output / "execution.json").read_text())
    assert summary["mono"]["exit_code"] == 2
    assert summary["vio"]["exit_code"] == 0
    assert (output / "vio/run.log").exists()
