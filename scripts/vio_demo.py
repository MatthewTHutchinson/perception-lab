#!/usr/bin/env python3
"""Run the independent metric-initialization algorithm on known synthetic motion.

Change bias below to learn why inertial calibration matters. No ARKit poses,
LiDAR or Core Motion attitude estimates are consumed. Exact synthetic factors
isolate the alignment math; this is not a substitute for a live VIO benchmark.
"""

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lab"))
import numpy as np
from perception_lab.inertial import solve_metric_alignment

t = np.arange(30) * 0.1
p = np.c_[np.sin(t), np.cos(1.3 * t), 0.2 * np.sin(2 * t)]
v = np.c_[np.cos(t), -1.3 * np.sin(1.3 * t), 0.4 * np.cos(2 * t)]
g = np.array([0, 0, -9.81])
acceleration_bias = np.array([0.0, 0.0, 0.0])
increments = []
for i, dt in enumerate(np.diff(t)):
    dp = (
        p[i + 1]
        - p[i]
        - v[i] * dt
        - 0.5 * g * dt * dt
        + 0.5 * acceleration_bias * dt * dt
    )
    dv = v[i + 1] - v[i] - g * dt + acceleration_bias * dt
    increments.append((np.eye(3), dv, dp))
result = solve_metric_alignment(t, p / 2.5, [np.eye(3)] * len(t), increments)
report = {
    "source": "synthetic independent VIO initialization; not full SLAM",
    "true_scale": 2.5,
    "recovered_scale": result["scale"],
    "gravity": result["gravity"].tolist(),
    "residual": result["residual"],
}
output = Path("/Volumes/Extreme-SSD-APFS/Development/PerceptionLab/build/vio-demo.json")
output.write_text(json.dumps(report, indent=2))
print(json.dumps(report, indent=2))
