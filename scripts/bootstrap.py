#!/usr/bin/env python3
"""Recreate SSD-local Python/model/source dependencies from recorded versions.

Run with a working Python + uv + git. This does not install Xcode, upgrade
macOS, or change signing. Homebrew XcodeGen/Boost/GLEW are host prerequisites
for project generation/native builds and are documented separately.
"""

from pathlib import Path
import subprocess, sys, json

repo = Path(__file__).resolve().parents[1]
volume = Path("/Volumes/Extreme-SSD-APFS")
if not volume.is_mount():
    raise SystemExit("Mount Extreme-SSD-APFS before setup")
root = volume / "Development/PerceptionLab"
for folder in ["venv", "models", "recordings", "build", "downloads", "upstream"]:
    (root / folder).mkdir(parents=True, exist_ok=True)


def run(args):
    subprocess.run(list(map(str, args)), check=True)


python = root / "venv/bin/python"
if not python.exists():
    run(["uv", "venv", "--python", "3.12", root / "venv"])
run(["uv", "pip", "install", "--python", python, "-r", repo / "requirements-lock.txt"])
versions = json.loads((repo / "docs/dependencies.json").read_text())
urls = {
    "ORB_SLAM3": "https://github.com/UZ-SLAMLab/ORB_SLAM3.git",
    "opencv": "https://github.com/opencv/opencv.git",
    "Pangolin": "https://github.com/stevenlovegrove/Pangolin.git",
    "eigen": "https://gitlab.com/libeigen/eigen.git",
}
for name, url in urls.items():
    target = root / "upstream" / name
    if target.exists():
        revision = subprocess.check_output(
            ["git", "-C", str(target), "rev-parse", "HEAD"], text=True
        ).strip()
        if revision != versions[name]:
            raise SystemExit(
                f"{target}: revision differs; preserving existing checkout"
            )
    else:
        run(["git", "clone", "--no-checkout", url, target])
        run(["git", "-C", target, "checkout", "--detach", versions[name]])
# Pass repository-controlled values as Python arguments; no shell interpolation.
run(
    [
        python,
        "-c",
        "from huggingface_hub import snapshot_download; import sys; snapshot_download('apple/coreml-depth-anything-v2-small',revision=sys.argv[1],allow_patterns=['DepthAnythingV2SmallF16.mlpackage/*','README.md'],local_dir=sys.argv[2])",
        versions["coreml_depth_revision"],
        root / "models/depth-anything-v2-small",
    ]
)
print("SSD dependencies prepared. Xcode/device setup is separate.")
