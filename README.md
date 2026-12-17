# Perception Lab

**Desktop Studio:** synchronized recording review, native OpenVINS replay, and offline foreground/body/hand processing. See [setup, experiments and algorithm guide](docs/desktop-studio.md).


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

**The signed app has been installed and used on an iPhone 15 Pro.**
Book tracking and exported recordings have been exercised; the user confirmed
that the grayscale depth overlay works. The UI includes tap-to-cycle signal and
position layouts, paired raw/filtered plots, and a camera-first recording view.
Physical accuracy, long-duration performance and the latest chart-spacing revision
still need structured validation. Neural processing currently reduces update rate
and can trigger filter resets after measurement gaps longer than 0.5 seconds.

The development setup uses Xcode 27.2 on an M1 Mac, with large dependencies and
build outputs on an external SSD. Three Swift XCTest tests and 20 Python tests
passed in the recorded checks; see the dated verification record for evidence.

The ORB-SLAM3 C++ binaries are built in a separate patched macOS worktree and
have run on synthetic inputs. The gentle-motion VIO run reset repeatedly;
a stronger-motion fixture retained 298/300 frames in both modes without resets.
This is not a validated real-world VIO system. The small numerical VIO
initialization experiment is also separate from the complete upstream backend.

`docs/verification.md` records actual checks, remaining work, and hardware tests.

## Read and reproduce

- [Algorithm walkthrough](docs/algorithms.md): from image coordinates to world position and filtering.
- [Experiment capture checklist](docs/capture-checklist.md): exact settings, movements and screen recordings.
- [Phone versus object state](docs/state-analysis.md): coordinate frames, offline motion comparisons and depth interpretation.
- [Capture, replay and analysis](docs/experiments.md): run formats and comparison commands.
- [Independent VO/VIO](docs/open-source.md): teaching implementations and the ORB-SLAM3 integration.

For the portable Python workbench, use Python 3.11+ in your own virtual environment:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e . pytest
python -m pytest -q
perception-lab demo --output results/demo
```

For the iPhone app, install Xcode and XcodeGen. `ios/project.yml` currently references
the author's external-SSD Core ML model path. Replace that source path with your
own downloaded model package, or remove that model source entry to build a
LiDAR-only app (a compatible model can be imported later). Generate the project
with `xcodegen generate --spec ios/project.yml`, open it in Xcode, choose your own
signing team and a unique bundle identifier, and run on a compatible iPhone.
LiDAR experiments here use an iPhone 15 Pro. The project does not include signing
credentials, model weights, raw phone captures, or third-party build outputs.

`scripts/lab`, bootstrap and native-build helpers retain the documented local SSD
layout; adapt those paths for another machine. They are not a one-command portable
installer. The package commands above do not require that SSD layout.

## Third-party components

Apple frameworks supply camera world tracking, selected-rectangle tracking and
Core ML inference. Our source connects these to depth sampling, coordinate
transforms, filtering, recording and analysis; it does not reimplement Apple's
internal trackers. The independent teaching VO/VIO modules are separate.

Model/source revisions and upstream licenses are listed in [sources](docs/sources.md)
and [dependencies](docs/dependencies.json). ORB-SLAM3 is a separately downloaded
GPLv3 dependency; the compatibility patch derives from that upstream code.
Model weights and upstream checkouts are not included in this repository.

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
