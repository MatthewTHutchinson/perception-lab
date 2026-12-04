#!/usr/bin/env python3
"""Report setup truth without installing software or changing system settings."""

from pathlib import Path
import json, subprocess

ssd = Path("/Volumes/Extreme-SSD-APFS/Development/PerceptionLab")


def command(args):
    r = subprocess.run(args, text=True, capture_output=True)
    return r.stdout.strip() if r.returncode == 0 else r.stderr.strip()


result = {
    "macOS": command(["sw_vers", "-productVersion"]),
    "selected_developer_tools": command(["xcode-select", "-p"]),
    "ssd_connected": ssd.is_dir(),
    "model_downloaded": (
        ssd
        / "models/depth-anything-v2-small/DepthAnythingV2SmallF16.mlpackage/Manifest.json"
    ).is_file(),
    "xcode_candidates": [
        str(p)
        for base in [Path("/Applications"), Path("/Volumes/Extreme-SSD-APFS/Applications"), ssd / "Applications"]
        for p in base.glob("Xcode*.app")
    ],
    "phone_validation": "Requires a physical device, compatible Xcode and signing; not inferred from source checks.",
}
print(json.dumps(result, indent=2))
