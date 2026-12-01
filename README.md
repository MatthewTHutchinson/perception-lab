# Perception Lab

An iPhone capture app and a Mac algorithm workbench for learning moving-camera
object tracking, depth and visual-inertial estimation. Start modifying code now;
there is no long prerequisite course.

## Start here: three experiments

1. **Change the filter today.** Run `scripts/lab demo --output results/demo`.
   Open `results/demo/index.html`, then change the acceleration noise in
   `lab/perception_lab/estimation.py` and rerun. See [the annotated algorithms](docs/algorithms.md).
2. **Track your book.** Open `ios/PerceptionLab.xcodeproj` in a compatible Xcode,
   choose your signing team and iPhone, and Run. Start camera, drag a box around
   the cover, record a short tripod trial, then try camera motion. Read
   [capture and replay](docs/experiments.md).
3. **Replace Apple's estimate.** Read `odometry.py` and `inertial.py`; run
   `scripts/vio_demo.py` using the SSD Python. Then use the pinned ORB-SLAM3
   checkout for a complete independent mono versus mono-IMU comparison.
   See [open-source path](docs/open-source.md).

## What is available and what isn't verified

- Native SwiftUI/ARKit/RealityKit app source and generated Xcode project.
- Selected-book tracking, LiDAR sampling, filtered surface position/velocity,
  world marker, controls, signal charts, depth previews, and recording export.
- Downloaded Apple Core ML Depth Anything V2 Small model on the SSD.
- Python replay, independent two-frame VO, IMU preintegration, metric VIO
  initialization, book pose from four corners, depth comparison and ATE tools.
- Pinned ORB-SLAM3 source, built M1 mono/mono-IMU executables, paired-run wrapper and calibration-gated phone export.

**The iPhone app has not been compiled or tested on a phone.** This Mac has only
Command Line Tools. Apple's compatibility table lists Xcode 27.2 as requiring
macOS 26.6+, whereas this Mac is on 15.6.1. Xcode has NOT been downloaded or
installed. A compatible Mac/Xcode and signing are needed before device testing.
The ORB-SLAM3 C++ binaries are built in a separate patched macOS worktree and
have run on synthetic inputs. The gentle-motion VIO run reset repeatedly;
a stronger-motion fixture retained 298/300 frames in both modes without resets.
This is not a validated real-world VIO system. The small numerical VIO
initialization experiment is also separate from the complete upstream backend.

`docs/verification.md` records actual checks, remaining work, and hardware tests.

## Storage

Source: `/Users/matthewhutchinson/dev/perception-lab`

SSD root: `/Volumes/Extreme-SSD-APFS/Development/PerceptionLab`

- `venv/`: Python dependencies; `models/`: model package and provenance.
- `recordings/`: copy run folders from iPhone here.
- `build/`: compiled core checks, figures and verification output.
- `upstream/ORB_SLAM3/`: unmodified upstream code and its GPLv3 license.
- `upstream/ORB_SLAM3-macos/`: built compatibility worktree; patch saved in this repo.
- `downloads/`: reserved for developer installers.

The small source repo remains internal. The runner gives a clear error if the
SSD is absent. Stop builds/exports and close applications using the SSD before
ejecting it. The installed phone app records to its own Documents directory.
No automatic upload, remote telemetry, printing or public deployment is used.

## Commands

```sh
scripts/lab demo --output results/demo
scripts/lab validate /path/to/run
scripts/lab replay /path/to/run --acceleration-sigma 0.5 --output results/object.csv
scripts/lab vo /path/to/run --output results/vo.json
scripts/lab depth /path/to/run --calibration-frames 20 --output results/depth.json
scripts/lab compare estimate.tum reference.tum --output results/ate.json
```

Create the output parent folder when using file outputs. `--fit-scale` on
`compare` is for consistently scaled monocular SLAM trajectories, not metric
VIO and not the unit-step teaching VO. ARKit is a reference, not ground truth.

## Development

Python: `PYTHONPATH=lab <SSD>/venv/bin/python -m pytest -q`

Swift core: `swift test --package-path Core` with full Xcode; on Command Line
Tools use `swiftc Core/Sources/EstimationCore/Filter.swift scripts/core_checks.swift -o /tmp/core-checks`.

Generate project: `xcodegen generate --spec ios/project.yml`.
Comments explain units, reference frames, assumptions and failure cases.
See [sources](docs/sources.md) for the official APIs and upstream algorithms.
