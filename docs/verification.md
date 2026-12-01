# Verification — December 1, 2026

## Executed successfully on this M1 Mac

- **18 Python tests**: filtering, time ordering/gaps, rejection, covariance,
  camera-motion compensation, depth masks/calibration, trajectory alignment,
  preintegration, VIO scale/gravity initialization and degenerate-motion rejection,
  feature-based VO, planar book pose, IMU interpolation, reference-axis export,
  segment boundaries, and preservation of both estimator logs after a failure.
- **Swift core executable checks**: velocity convergence, positive covariance,
  ARKit camera-axis signs and outlier rejection. Core library compiled natively.
- **Real Core ML model inference**: downloaded pinned Depth Anything V2 Small F16;
  518×392 RGB input, finite 392×518 float depth output. One Mac execution measured
  about 0.207 seconds (CPU/GPU configuration); this is not an iPhone speed or
  depth-accuracy claim. Model/output contract corrected after actual inspection.
- **iOS source checks**: Swift parsing, generated Xcode project, valid plist/project
  syntax. This does NOT establish iOS typechecking, linking or device execution.
- **Native M1 builds**: Eigen 3.4, OpenCV 4.10, Pangolin 0.8; patched ORB-SLAM3
  monocular and monocular-inertial executables. Original upstream checkout preserved.
- **Synthetic full-pipeline runs**: 300 rendered frames + 200 Hz inertial data.
  Gentle motion: mono 296 frames, VIO 138 frames and 4 active-map resets.
  Stronger motion after shutdown synchronization fix: both 298 frames, no resets,
  both processes returned success. ATE on retained frames: mono 0.00266 m with
  fitted Sim(3) scale; VIO 0.07917 m with SE(3). These are synthetic execution
  results, not real-world benchmark accuracy or evidence that VIO beats VO.
- **Notebook**: existing CV task updated, future art branches retained, layout check
  passed. Original Claude clipping retained; edited task/idea originals backed up.

## Concrete limitations / unfinished validation

- Xcode is **not installed/downloaded**. This Mac is macOS 15.6.1 with Command
  Line Tools. Apple's current table lists Xcode 27.2 as requiring macOS 26.6+.
  No macOS upgrade, signing change or phone deployment was attempted.
- Full iPhone app compilation, camera permissions, image/display alignment,
  inference integration, thermal/recording performance and physical book trials
  remain unverified. Syntax checks are not a substitute for these.
- `swift test` could not run because this Command Line Tools installation lacks
  XCTest. Standalone compiled checks ran instead; XCTest tests remain for Xcode.
- Public EuRoC download was unavailable (research link 403; legacy host timed out).
  No real EuRoC or phone VO/VIO benchmark was run.
- Phone VIO requires measured camera/IMU extrinsics, timing and noise calibration.
  Export refuses to label the uncalibrated phone recording as calibrated.
- The educational VO uses unit translation steps, not consistent SLAM scale.
  The small VIO solver is initialization with fixed biases; the full independent
  online estimator is upstream ORB-SLAM3, not a newly written full VIO system.
- Neural metric position requires explicit imported calibration. Model/scene
  transfer and filter uncertainty need held-out measurements; relative output is
  never silently interpreted as meters. Automatic 6D book pose is not in the app;
  the offline IPPE module requires measured dimensions and four image corners.

## Artifacts

SSD root: `/Volumes/Extreme-SSD-APFS/Development/PerceptionLab`

- `build/demo/index.html`: commented-filter synthetic experiment.
- `build/model-smoke.json`: real model inference contract.
- `build/vio-demo.json`: independent initialization math result.
- `build/orb-synthetic-v2/`: gentle-motion logs, patch provenance and comparison.
- `build/orb-vigorous-v2/`: stronger-motion logs, patch provenance and comparison.
- `build/native-build.log`, `build/orb-build.log`: compiler evidence.
- `recordings/synthetic-room*`: artificial input fixtures, explicitly labeled.

The shutdown patch waits for local mapping/loop-closing/global BA before
exporting shared state. It fixes a reproduced macOS mutex abort; both completed
processes are distinguished from mere output-file existence. All patches are
reviewable in `patches/orb-macos.patch`.
