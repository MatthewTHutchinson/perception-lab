# A short route into open-source VIO

The independent experiment has two levels:

- Small implementations you can read today: OpenCV VO, midpoint preintegration,
  linear visual-inertial initialization, Kalman filtering and IPPE book pose.
- Complete estimator: ORB-SLAM3's monocular and monocular-inertial modes on the
  same calibrated sequence. ARKit is excluded from both estimators.

Pinned checkout on SSD:
`/Volumes/Extreme-SSD-APFS/Development/PerceptionLab/upstream/ORB_SLAM3`
Commit: `4452a3c4ab75b1cde34e5505a36ec3f9edcdc4c4` (GPLv3).
The original checkout remains unmodified. A separate `ORB_SLAM3-macos` worktree
now builds both example executables on M1. `patches/orb-macos.patch` records the
compatibility changes: C++17, TR1/standard headers, dylib names, explicit support
libraries, headless viewer and explicit preservation of old bool-increment
semantics, and restoring worker shutdown synchronization to fix a reproduced
mutex race after trajectory export. `build_native.py` builds OpenCV/Eigen/Pangolin onto the SSD;
`build_orb.py` prepares/builds the patched worktree. Boost/GLEW are host support
libraries. `orb_compare.py` supplies process-local dynamic-library search paths.

Both modes have executed on a synthetic calibrated room. The gentle-motion
camera-only run retained 296/300 frames; VIO reset four times and retained 138.
A second fixture with stronger acceleration/rotation retained 298/300 frames in
both modes with no resets. The second run completed cleanly after the shutdown fix.
This is an execution check and a useful failure experiment, not proof of physical
accuracy. Raw logs and the comparison report are in SSD `build/orb-synthetic-v2`.
The public ETH dataset landing page was reachable, but its data download was
unavailable in this session; no real EuRoC benchmark is claimed.

Read in this order, while changing the small implementations beside it:

1. `src/Tracking.cc`: feature tracking and pose estimation.
2. `src/ImuTypes.cc`: IMU preintegration and bias Jacobians.
3. `src/Optimizer.cc`: reprojection and inertial constraints.
4. `src/LocalMapping.cc`: visual-inertial initialization and local optimization.

`scripts/orb_compare.py` runs both official EuRoC example binaries
into separate output folders, records the commit and retains logs. Pass separate
mono and mono-inertial YAMLs from upstream. It fails before running if binaries,
vocabulary or configurations are missing. Our patched examples disable the viewer, so these runs do not need a display.

```
python scripts/orb_compare.py /data/MH_01_easy \
  --timestamps /path/to/Examples/Monocular/EuRoC_TimeStamps/MH01.txt \
  --mono-config /path/to/Examples/Monocular/EuRoC.yaml \
  --vio-config /path/to/Examples/Monocular-Inertial/EuRoC.yaml \
  --output /data/results/paired-run
```

Inspect output conventions: upstream's EuRoC trajectory exports use nanoseconds;
our `compare` command expects TUM timestamps in seconds. Use the upstream
provided camera/body ground-truth transforms before comparing modes. Camera-only
SLAM needs Sim(3) alignment; metric VIO uses SE(3), so scale error stays visible.
Do not compare IMU-body and optical-camera trajectories without their extrinsics.

Phone recording export requires a JSON file:

```json
{
  "calibrated": true,
  "camera_imu_offset_seconds": 0.0,
  "orb_yaml": "measured-iphone-calibration.yaml",
  "description": "Describe the actual calibration procedure and date"
}
```

These are contract examples, NOT measured calibration values. The time offset
is added to IMU timestamps to express them in the camera clock. The YAML must
contain actual camera/IMU transform, intrinsics/distortion, noise parameters,
frame size and sample rates. Export preserves raw sensor axes; the YAML must
agree with them. Accelerometer measurements include gravity. Collect calibration
rather than guessing Apple's private camera/IMU geometry.

Future backend candidate: VINS-Mono. It is useful for reading sliding-window
optimization, but has additional ROS/toolchain work; it is not installed here.

Stronger-motion report: SSD `build/orb-vigorous-v2/index.html`. On retained frames,
mono Sim(3) ATE was 0.00266 m and VIO SE(3) ATE was 0.07917 m. These synthetic
figures are not expected phone accuracy; mono also receives fitted scale.
