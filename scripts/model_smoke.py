#!/usr/bin/env python3
"""Load the real downloaded Core ML model and check its inference contract.

A synthetic image checks software execution, NOT depth accuracy. Real-image
and LiDAR comparisons use recordings and the `depth` experiment command.
"""

from pathlib import Path
import json, time
import numpy as np
from PIL import Image
import coremltools as ct

root = Path("/Volumes/Extreme-SSD-APFS/Development/PerceptionLab")
path = root / "models/depth-anything-v2-small/DepthAnythingV2SmallF16.mlpackage"
model = ct.models.MLModel(str(path), compute_units=ct.ComputeUnit.CPU_AND_GPU)
spec = model.get_spec()
input = spec.description.input[0]
width = input.type.imageType.width
height = input.type.imageType.height
image = Image.fromarray(
    np.tile(np.linspace(0, 255, width, dtype=np.uint8), (height, 1)), "L"
).convert("RGB")
start = time.perf_counter()
result = model.predict({input.name: image})
report = {
    "input": input.name,
    "size": [width, height],
    "elapsed_seconds": time.perf_counter() - start,
    "outputs": {
        k: {
            "shape": list(np.asarray(v).shape),
            "finite": bool(np.isfinite(np.asarray(v)).all()),
        }
        for k, v in result.items()
    },
    "accuracy_test": False,
}
(root / "build/model-smoke.json").write_text(json.dumps(report, indent=2))
print(json.dumps(report, indent=2))
