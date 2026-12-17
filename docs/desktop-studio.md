# Desktop Studio

Desktop Studio reviews Perception Lab recordings and runs offline processors on the Mac. Images, plots and the 3D trajectory share one acquisition-time timeline. The browser is the interface; Python manages recordings and jobs, and native workers perform inference/replay.

## Start

Connect the development SSD, then run from the repository:

```sh
./desktop/setup.sh    # first install, or after dependency/worker changes
./scripts/desktop    # leave running while using the UI
```

Open **http://127.0.0.1:8787**. The server listens on loopback only. If Safari enforces HTTPS-only for this local HTTP address, use another browser or a user-managed local-site exception. Do not substitute `https://` unless you have actually configured TLS.

Setup requires Node/npm, `uv`, and Xcode with its command-line tools. It places the Python environment, npm dependencies, native Vision binary and processing outputs on the SSD. The small bundled website lives in ignored `desktop/web/dist`. `PERCEPTION_STORAGE`, `PERCEPTION_VIO_STORAGE`, `PERCEPTION_OPENVINS`, `PERCEPTION_PORT` and `DEVELOPER_DIR` allow different storage/tool locations. Stop the server and workers before ejecting the SSD.

## First session

1. Select **MH_01_easy**. Choose **OpenVINS replay**, first frame **0**, end frame **3682**, and run. The end index is exclusive. The default uses the full available benchmark.
2. In processing history, click **View** on the completed job. **Tracks** displays the actual upstream feature-tracking image; **OpenVINS** in the trajectory selector displays the estimator's IMU trajectory and plots. Drag in 3D to orbit; scroll to zoom.
3. Scrub after about **45 seconds** to see initialized estimates. In the verified full-sequence test, initialization occurred at 44.65 s. A shorter 0–400-frame test did not initialize. A job that processes images without initializing is reported as failed, not as a valid trajectory.
4. Select **Foreground segmentation**, range **0–3**, stride **1**. Run, then View. The **Mask** button and opacity control show the resulting foreground mask. Try Body or Hands on a recording containing people or hands.
5. Add your exported iPhone run folder using **Add recording folder**. The folder must contain `manifest.json`, `frames.jsonl`, and referenced images. Keep `sensors.jsonl` for VIO. Downloads and the configured development SSD roots are accepted. Originals stay in place.

The original iPhone run folders referenced in earlier conversations were not present in Downloads during this build. The available library contained two clearly labeled synthetic tests and the EuRoC benchmark. This build was not validated against those missing phone recordings.

**Image**, **LiDAR** and **Neural** display recorded data. They do not run a model retroactively. LiDAR is rendered near-bright over 0–4 m. Neural values are normalized per frame for visualization; that normalization is not metric calibration. Missing maps/predictions remain absent. Stride skips computation and leaves gaps rather than repeating old predictions over new images.

## What is implemented

- Recording library, immutable frame serving, play/pause, step, speed and scrubbing.
- Camera/object world position, camera-relative object position, speed, and an X/Y/Z button. Raw and recorded filtered positions are separate traces. Gaps over 0.5 s and segment changes break the graph.
- Separate ARKit and OpenVINS 3D trajectories; no unmeasured frame alignment.
- Queued offline processing, progress, cancellation, restart interruption status, logs, settings, downloadable trajectory CSV and per-frame JSONL.
- OpenVINS monocular camera + IMU replay through the existing native companion runner.
- Apple Vision foreground instances, 2D body keypoints and 2D hand keypoints, with confidence-filtered skeleton overlays.

Foreground masks are not class-labeled detections. Body/hand observations do not have persistent identities across frames. There is no live phone capture, 3D human pose, YOLO/SAM integration, automatic calibration, splat training, or finished-video export in this version.

## The processing contract

`lab/perception_lab/desktop/store.py` reads the recording and constructs a timeline. `server.py` exposes the local API. `jobs.py` snapshots settings and starts one worker at a time. `desktop/native/VisionWorker.swift` performs Vision requests. `desktop/web/src.js` renders the linked views.

Read these files in that order. Comments explain timestamps, coordinate transforms, calibration boundaries and missing-data behavior.

Each job writes to `$PERCEPTION_STORAGE/desktop/jobs/<id>/`:

```text
job.json            requested frame range, status, worker SHA-256, command
worker.log          native stdout/stderr
config/             copied OpenVINS configuration and calibration
calibration.json    provenance supplied to replay
input/mav0/         replay CSVs and links to original images (no ground truth)
trajectory.csv      initialized and uninitialized estimator rows
visual/frames.jsonl exact input-frame index/timestamp and per-frame predictions
visual/*.jpg        actual OpenVINS tracking visualization
visual/*-mask.png   foreground masks
```

Some files apply only to a particular processor. Interrupted jobs are preserved; start a new job to retry. The worker is external to this repository, and its fingerprint records which executable was used. The existing companion checkout is not edited or rebuilt by Studio setup.

## Coordinate frames and algorithms

A camera pose is a rigid transform `world_from_camera = [R, t]`. If the object has a world position `p_world`, its position in the camera frame is:

```text
p_camera = transpose(R) * (p_world - t)
```

Subtracting translation alone would ignore phone rotation. ARKit camera axes are right/up/back; optical image axes are right/down/forward. The calibration contract makes that distinction explicit. A camera-relative position changes when either the camera or object moves. A world position attempts to remove camera motion but still inherits tracking drift and measurement error.

Phone speed is a finite difference of camera world position. The object's velocity comes from the recorded filter, not a second independent measurement. The UI displays recorded filtering results; it does not refit or tune the iPhone filter.

OpenVINS propagates orientation, velocity, position and IMU bias uncertainty with inertial measurements. Feature correspondences across camera frames constrain that prediction through its multi-state constraint Kalman filter. Initialization must establish a usable state before the resulting positions are meaningful. The plotted OpenVINS origin is the **IMU**, while ARKit's pose is the **camera**. Comparison needs time alignment, world-frame alignment and the calibrated camera–IMU lever arm. Showing the two trajectories separately avoids silently assuming those transforms.

Vision produces image-space observations independently for each selected image. Its normalized bottom-left coordinates are converted once to top-left coordinates in the Swift worker. Keypoints below 0.3 confidence are hidden, including skeleton edges attached to those points. Masks are generated at the source image size.

## OpenVINS requirements for iPhone recordings

The built-in benchmark uses the existing EuRoC calibration files under `$PERCEPTION_VIO_STORAGE/runs/euroc-mono/config`. The native binary defaults to `$PERCEPTION_VIO_STORAGE/build/companion/run_euroc_mono`. This runner must support `config.yaml mav0 trajectory.csv --viz-dir visual/` and the output schema consumed by `jobs.py`; an arbitrary stock OpenVINS executable is not a drop-in replacement. See the sibling [vio-sitl-companion](https://github.com/MatthewTHutchinson/vio-sitl-companion) project for the runner source. Docker/Ubuntu/ROS are not required for the currently installed native runner.

An iPhone run requires measured intrinsics/distortion, camera-to-IMU extrinsics, time offset, IMU noise and the recorded image resolution. This is not supplied by ordinary camera video. Put a descriptor beside a measured OpenVINS configuration:

```json
{
  "calibrated": true,
  "description": "Identify the actual device, lens, capture mode and calibration session",
  "image_axes": "right/down/forward",
  "imu_axes": "coremotion-device",
  "time_convention": "t_imu=t_camera+timeshift_cam_imu",
  "estimator_config": "estimator_config.yaml"
}
```

This is a schema example, **not a calibration**. Do not mark guessed values as measured. Configuration must use one camera, reference its IMU and camera-chain YAML files, match image dimensions, and have a rigid `T_imu_cam`. Those checks reject malformed inputs; they cannot prove a calibration is accurate. The adapter interpolates acceleration onto gyro timestamps inside their shared interval, without endpoint extrapolation; gaps over 50 ms are rejected. Images retain their timestamps. The native runner applies the camera–IMU offset. Ground-truth pose files are never supplied to the estimator.

The current phone capture pipeline can drop image frames while inference/writing is busy. Decoupling capture from inference and validating rate, dropped frames and synchronization is required before making accuracy claims about phone VIO.

## Validation performed

- Production web bundle built; desktop and narrow browser layouts inspected, playback and mask overlay exercised.
- EuRoC MH01: 3,682 images processed; 2,789 initialized trajectory rows; first initialized sample at 44.65 s; approximately 38 s wall time on this installed setup, including visualization. This is a smoke test, not an accuracy benchmark.
- Foreground segmentation: masks produced on three real EuRoC frames.
- Body pose: positive detection on OpenCV's `samples/data/basketball1.png`.
- Hand pose: two hands detected on MediaPipe's public `right_hands.jpg` test asset. Test images and generated results remain on the SSD, outside Git.
- Automated tests cover frame/time validation, coordinate transforms, calibration gating, path isolation, partial result files and cross-origin/host rejection, alongside the existing algorithm tests.

## Next extensions

Keep these as distinct job types, reusing the timeline/output contracts:

- [OpenMVIS](https://github.com/openmvis/openmvis): camera and camera–IMU calibration. First add a dedicated calibration capture/export path and residual review. Check simultaneous lens support and synchronization before promising three-camera calibration.
- [OpenMV](https://github.com/openmv/openmv): an embedded vision hardware branch, separate from iPhone calibration.
- [OpenMVS](https://github.com/cdcseacave/openMVS): dense reconstruction, meshes and textures, with the required camera reconstruction inputs.
- [Brush](https://github.com/ArthurBrussee/brush): a Mac-oriented Gaussian-splat experiment. Evaluate reconstruction quality and resource requirements on a small static scene before selecting a longer-term pipeline; no state-of-the-art claim is established here.
- Creative AV: timestamped audio envelopes/FFT, pose trails, masks and offline video rendering for a TV or video projector. A laser scanning projector needs a separate hardware/control workflow; ordinary video output is not equivalent.
