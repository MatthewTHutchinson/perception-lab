# Verification log

## Current status — December 3, 2026

The signed app has been installed and used on an iPhone 15 Pro. The user confirmed
book tracking and the depth overlay work. Phone recordings have been analyzed.
Structured accuracy, long-duration and calibrated independent VIO tests remain
outstanding. Later dated entries supersede earlier build/device status below.
See [the capture checklist](capture-checklist.md) for the next experiments.

## Original checks — December 1, 2026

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

- December 3 update: Xcode 27.2 (27B52) is installed on the SSD, running on
  macOS 27.2.1. First-run setup completed without optional simulator downloads.
  The unsigned generic iOS device build succeeded, including the Core ML model.
  Logs: SSD `build/ios-build.log`; derived data: SSD `build/DerivedData`.
  No signing change or phone deployment was attempted.
- Camera permissions, image/display alignment,
  inference integration, thermal/recording performance and physical book trials
  remain unverified. Syntax checks are not a substitute for these.
- December 3 update: `swift test` now passes all three XCTest tests with full
  Xcode. Log: SSD `build/swift-tests.log`; scratch output: SSD `build/swift-tests`.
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

## December 3 device and UI follow-up

The signed build installed and launched on the paired iPhone 15 Pro. Two exported
phone recordings were analyzed; both contain tracked object positions and LiDAR.
This establishes capture/tracking operation, not measurement accuracy. The second
run used Tripod mode while the camera moved, so its world-object motion is confounded.

The capture UI now highlights selection, recording and tripod state; experimental
controls are expandable. Signals overlays paired raw and filtered XYZ positions.
Selection events are logged for subsequent diagnosis. Signed build and phone launch
passed; 20 Python tests passed, including gap/reset handling and no-estimate reports.
The new UI was not visually verified on the phone; Xcode interaction was interrupted.
Report: SSD `build/phone-comparison-2026-12-03/index.html`.

## Camera-first layout revision (December 3)

Removed the fixed camera title panel and persistent settings sidebar. Capture
controls sit outside the image. Settings use a dismissible sheet; recordings use
an expanded list with creation dates and short run IDs. Signals are an optional
compact overlay with selectable position/speed/acceleration/rotation. Depth has
Off, Overlay and Split modes, a source picker and opacity control.

Portrait and both landscape orientations are declared in the built app. Camera
viewport changes supply the actual interface orientation to ARKit displayTransform
for selection, tracked boxes and depth rendering. Split mode places depth below
the camera in portrait and beside it in landscape.

Signed build, bundle orientations, code-signature validation and diff checks passed.
Installation was attempted but the paired iPhone was unavailable. On-device layout,
rotation, selection alignment and depth-overlay alignment remain to be verified.
The previously identified neural-processing/filter-reset issue is unchanged.

## Depth preview and chart follow-up (December 3)

The grayscale converter rejected ARKit DepthFloat32/DepthFloat16 buffers while
accepting only generic OneComponent float formats. The actual converter method
was extracted into a native Swift harness with CoreVideo buffers: the prior format
guard failed DepthFloat32; the corrected method passed 12 known samples for all
four supported float/depth formats, honoring padded row strides.

Charts now use shared elapsed seconds and explicit per-axis series with a rolling
10-second domain. Point marks expose isolated observations instead of hiding them.
IMU chart updates are decimated to 10 Hz; every delivered IMU sample is still sent
to the recorder. Depth hints expire after two seconds. Settings include data-use
explanations and chart units. The existing slow neural pipeline and estimator reset
threshold are unchanged.

Signed build, diff checks, device install and launch succeeded. Grayscale rendering
and live chart scrolling still need physical-screen confirmation. Harnesses are on
the SSD under build/depth-pixels-before.swift and build/depth-pixels-check.swift.

### Depth contrast and position layouts — 2026-12-03
- Signed iPhone build succeeded (`ios-depth-layout.log` on the development SSD), and updated app installed on the connected iPhone.
- LiDAR preview maps 0–4 m to bright–dark, with invalid/nonpositive pixels black. Standalone Swift check extracted the actual pixel mapping and passed near/far ordering and invalid/out-of-range checks. This display mapping does not change saved depth or estimates.
- Overlay defaults on at 85% opacity; redraws on viewport layout changes. Depth banners removed. Signals background reduced to 12% black.
- Position supports single axis, combined XYZ (axis color, dashed raw), and stacked XYZ; units share the raw/filter legend row. All use a shared 10-second window and preserve tracking gaps.
- Live depth alignment/visibility and chart appearance still require on-device visual confirmation; compilation and installation do not establish those results.

### Chart controls and spacing — 2026-12-03
- Replaced signal, position-layout, and single-axis menus with compact, one-line cycle buttons. Kept 44-point button height and accessible next-choice hints.
- Increased single/combined and other signal charts to 180 points; stacked axes to 90/90/112 points with three preferred vertical ticks.
- Moved combined XYZ legend alongside elapsed time using the same caption size.
- Signed iPhone build succeeded (`ios-chart-spacing.log`); installed on the connected iPhone. Source whitespace check passed. On-device visual review of this spacing revision remains pending.
- User confirmed the preceding depth overlay revision works.

## December 4 — source selection and offline state separation

- User identified the blank neural overlay as selecting Neural for display while
  neural processing remained off. Selecting that source now opens an explicit
  enable action in Settings; recording must stop before capture changes.
- Removed Stacked from the phone position controls, defaulted to Together, and
  clarified object-world versus phone-sensor units. Signed iOS build succeeded.
- Added offline phone/object/camera-relative state reports and CSV exports. Tests
  cover moving-phone/fixed-object motion, pure camera rotation, missing tracking,
  resets, gaps and reselection. All 23 Python tests pass.
- Generated and inspected a report for the earlier C07 recording (313 usable raw
  object velocity intervals) and the latest 07A recording (zero intervals under
  the 0.5 s derivative-gap limit). Both warn that Tripod was enabled. Reports and
  raw recordings stay on the SSD, outside the public repository.
- These are coordinate/derivative consistency checks, not physical accuracy tests.
